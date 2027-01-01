"""Single line diagrams drawn from the library's models, so the diagram and the calculation
cannot disagree.

Each builder lays the diagram out itself and returns a ``Schematic`` to save, restyle or add
to. It draws what the model already worked out, and checks nothing of its own: problems the
model found are written on the *checks* layer, in red, beside what they concern.

* ``from_rack_power``: a rack's power, from ``spaces.racks``: a branch breaker and rack PDU
  for each feed, a bus down each side, and every device with its planned draw, fed from
  each bus; the rack's total against its budget from ``racks.rack_report``.
* ``from_dc_plant``: a −48 V or 380 V plant's single line, from ``power.dc``: its rectifiers and
  battery on the bus, the BDFB, and each fused feed with its conductor, its load and the
  voltage left at the far end; the plant's load against its rectifiers.
* ``from_mv_feed``: a hall's medium-voltage sources, from ``power.ocp.mv_feed``: each source
  from the medium-voltage bus to its own 800 V DC bus and its loads, and the spare ones on a
  reserve bus tied to every DC bus through an open switch.
* ``from_ups``: a UPS one-line, from ``power.ups``: the input, the UPS with its battery,
  the static and maintenance bypasses around it, and its output panel with each load; the
  load against the usable capacity, the power drawn, heat and runtime.
* ``from_circuits``: a voltage drop schedule, from ``power.circuits``: each circuit's
  conductor, length, load, current, drop, far-end voltage and ampacity, with its problems
  numbered beside it and listed below.
* ``from_poe``: a switch's PoE budget, from ``power.poe.budget``: the switch with its
  budget and supply, and each powered device with its class and the power the PSE sends it
  over its cable, the cables routed around the devices in the way.
* ``from_channel``: a cabling channel, from ``cabling.channels``: its equipment, panels,
  splices and cables left to right, each cable drawn by its media and labeled with its
  length, and the channel's loss.
* ``from_bonding``: a building's TIA-607 bonding riser, from ``spaces.bonding``: each room
  on its floor with its busbar and what it bonds, the TBBs rising from the PBB, the BBCs
  between them and the TBC to the electrical service, sized by ``bonding.bonding_report``.
* ``from_backbone``: a building's backbone riser, from ``spaces.backbone``: each space with
  its cross-connect, the backbone cables between them by media, count, length and pathway,
  and each pathway's fill, checked by ``backbone.backbone_report``.
* ``from_topology``: a logical network, from ``network.topology``: each tier as a row of
  switches with its oversubscription, the links between them by speed and count, the
  fibers they light and the VLANs they carry, checked by ``topology.topology_report``.
* ``from_fiber_runs``: a fiber schedule, from ``network.topology.fiber_runs``: the links,
  connectors, fibers lit, strands and trunks between each pair of racks, rows or rooms.
* ``from_plant``: a cross-connect map, from ``cabling.connections``: each room's racks and
  devices, every cable between them numbered and labeled with its ports, a cable schedule,
  and duplex circuits traced for polarity, checked by ``Plant.problems``.
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..cabling.channels import Bulk, Channel, Equipment, Part
from ..cabling.connections import Plant
from ..draw.text import text_width, wrap
from ..errors import UnknownNameError
from ..network.topology import (
    FiberRun,
    NetLink,
    Topology,
    TopologyReport,
    fiber_runs,
    tier_rank,
    topology_report,
)
from ..power.circuits import CircuitResult
from ..power.dc import Plant as DcPlant
from ..power.dc import PlantResult, plant_check
from ..power.dc import window as dc_window
from ..power.fmp import LinkResult, TransmitterResult, transmitter_check
from ..power.fmp import Transmitter as FmpTransmitter
from ..power.ocp import MvFeed
from ..power.poe import BudgetResult
from ..power.ups import Ups, UpsResult, load_w
from ..power.ups import calculate as ups_result
from ..power.ups import mode as ups_mode
from ..precision import fmt
from ..spaces.backbone import BackboneReport, BuildingBackbone, backbone_report
from ..spaces.bonding import BondingReport, Building, bonding_report
from ..spaces.racks import Rack, RackReport, rack_report
from .elements import Box, Dot, Element, Label, Line, SchematicError
from .power import (
    BDFB,
    UPS,
    Battery,
    Breaker,
    Disconnect,
    Feeder,
    FMPReceiver,
    FMPTransmitter,
    Fuse,
    MvSource,
    Panelboard,
    PowerBus,
    RackPDU,
    Rectifier,
    StaticSwitch,
    Utility,
)
from .schematic import Schematic
from .telecom import Link, PatchPanel, Room, Route, SpliceClosure, Switch, media_name

__all__ = ["from_rack_power", "from_dc_plant", "from_mv_feed", "from_fmp", "from_ups",
           "from_circuits", "from_poe", "from_channel", "from_bonding", "from_backbone",
           "from_topology", "from_fiber_runs", "from_plant", "from_av_signal"]  # fmt: skip

CHECKS = "checks"


def _flag(d: Schematic, text: str, at, align: str = "start", size_mm: float | None = None) -> None:
    """A problem the model found, in red on the checks layer."""
    d += Label(text, align=align, layer=CHECKS, style="check", size_mm=size_mm).at(at)


class _Marks:
    """Problems numbered in red where they are, and listed in full below the drawing."""

    def __init__(self, d: Schematic):
        self.d = d
        self.numbered: list[str] = []

    def add(self, at, problems, align: str = "end") -> None:
        if not problems:
            return
        marks = []
        for p in problems:  # a problem met again keeps its number
            if p.message not in self.numbered:
                self.numbered.append(p.message)
            marks.append(str(self.numbered.index(p.message) + 1))
        _flag(self.d, f"({', '.join(marks)})", at, align)

    def list(self, at) -> None:
        x, y = at
        for n, message in enumerate(self.numbered, 1):
            for line in wrap(f"{n}. {message}", self.d.ctx.font_mm, 160.0):
                _flag(self.d, line, (x, y))
                y += 4


def _is_pdu(device) -> bool:
    dt = device.device_type
    return "pdu" in (dt.slug or "").lower() or "pdu" in dt.model.lower()


# --- rack power ---------------------------------------------------------------------------------


def from_rack_power(rack: Rack, feeds: tuple[str, ...] = ("A", "B"), *, circuit: str = "30 A",
                    panels: tuple[str, ...] = (), report: RackReport | None = None,
                    pitch_mm: float = 14.0) -> Schematic:  # fmt: skip
    """A rack's power single line: for each feed (one or two), a branch breaker from its
    panel and a rack PDU, with a bus down the rack; every device with a planned draw, top of
    the rack first, fed from each bus; and the rack's planned draw against its budget.

    Parameters
    ----------
    rack : spaces.racks.Rack
        The rack. Devices whose type is a PDU become the feeds' PDUs (named by them, in
        order); the rest with a planned draw are the loads.
    feeds : tuple of str
        The feeds' names: ``("A", "B")`` for dual-corded loads, ``("A",)`` for one.
    circuit : str
        The branch circuit's rating, as its breakers are labeled.
    panels : tuple of str, optional
        The panel each feed's breaker is in, by feed; by default ``PP-<feed>``.
    report : spaces.racks.RackReport, optional
        The rack's check, if already made; else ``racks.rack_report(rack)``.
    pitch_mm : float
        The space between loads, top to bottom.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
    >>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01", power_budget_w=5000)
    >>> rack.devices.append(Device(device_type("server-1u"), 10, name="srv-01"))
    >>> d = from_rack_power(rack)
    >>> sorted(e.id for e in d.elements if e.id)
    ['pdu-A', 'pdu-B', 'srv-01']
    """
    if not 1 <= len(feeds) <= 2:
        raise SchematicError("A rack has one feed or two (A and B).")
    report = report or rack_report(rack)
    pdus = [dev for dev in rack.devices if _is_pdu(dev)]
    loads = sorted((dev for dev in rack.devices if not _is_pdu(dev) and dev.device_type.draw_w),
                   key=lambda dev: -(dev.top))  # fmt: skip
    d = Schematic(f"{rack.label} power single line")
    width = 110.0 if len(feeds) == 2 else 70.0
    xs = [0.0, width] if len(feeds) == 2 else [0.0]
    top = len(loads) * pitch_mm + 10
    buses = []
    for i, (feed, x) in enumerate(zip(feeds, xs, strict=True)):
        panel = panels[i] if i < len(panels) else f"PP-{feed}"
        name = pdus[i].label if i < len(pdus) else f"PDU-{rack.label}-{feed}"
        d += Breaker().down().at((x, -40)).length(14).label(f"{panel}\n{circuit}")
        d += RackPDU(name, id=f"pdu-{feed}", feed=feed)
        d += Line().length(6)
        start = d.here
        d += Line().length(top)
        buses.append((start, d.here))
    mid = width / 2 if len(feeds) == 2 else 40.0
    for k, dev in enumerate(loads):
        y = buses[0][0][1] + 10 + k * pitch_mm
        box = d.add(Box(f"{dev.label}\n{dev.device_type.draw_w:g} W", w_mm=40,
                        id=dev.label, draw_w=dev.device_type.draw_w).right()
                    .at((mid - 20, y)))  # fmt: skip
        d += Line().left().at(box.west).tox(xs[0])
        d += Dot()
        if len(feeds) == 2:
            d += Line().right().at(box.east).tox(xs[1])
            d += Dot()
    bottom = buses[0][1][1]
    budget = f" of {report.power_budget_w:g} W budget" if report.power_budget_w else ""
    d += Label(f"{rack.label}: planned {report.allocated_w:g} W{budget}, "
               f"{len(loads)} loads").at((mid, bottom + 6))  # fmt: skip
    y = bottom + 11
    for p in report.problems:
        if p.kind == "power":
            _flag(d, p.message, (mid, y), "middle")
            y += 4
    return d


# --- DC plant -----------------------------------------------------------------------------------


def _problems_below(d: Schematic, problems, at, width_mm: float = 160.0) -> None:
    """Problems the model found, listed in red from ``at`` down."""
    x, y = at
    for p in problems:
        for line in wrap(p, d.ctx.font_mm, width_mm):
            _flag(d, line, (x, y))
            y += 4


def from_dc_plant(plant: DcPlant, feeds: list[CircuitResult], *,
                  report: PlantResult | None = None, bdfb: str = "",
                  pitch_mm: float = 40.0) -> Schematic:  # fmt: skip
    """A −48 V or 380 V plant's single line: its AC input and rectifiers, the bus with the battery
    string on it, the BDFB, and each fused feed (``power.dc.feed``) down to its load, with
    the voltage left at the far end; under it the plant's load against its rectifiers, and
    every problem ``plant_check`` found.

    Parameters
    ----------
    plant : power.dc.Plant
        The plant.
    feeds : list of power.circuits.CircuitResult
        Its feeds, as ``power.dc.feed`` checks them.
    report : power.dc.PlantResult, optional
        The plant's check, if already made; else ``plant_check(plant, feeds)``.
    bdfb : str, optional
        The BDFB's name; by default ``BDFB-<plant>``.
    pitch_mm : float
        The space between feeds, left to right.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesign.power.conductors import conductor
    >>> from ictdesign.power.dc import Load, Plant, feed
    >>> p = Plant("PL-1", rectifiers=4, rectifier_a=50)
    >>> f = feed(p, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)])
    >>> d = from_dc_plant(p, [f])
    >>> sorted(e.id for e in d.elements if e.id)
    ['F-12', 'bdfb', 'rectifiers']
    """
    if not feeds:
        raise SchematicError("A plant's single line needs at least one feed.")
    report = report or plant_check(plant, feeds)
    w = len(feeds) * pitch_mm
    d = Schematic(f"{plant.name} DC power single line")
    d += Breaker().down().at((w / 2, -50)).length(12).label("AC input")
    d += Rectifier(plant.name, id="rectifiers", count=plant.rectifiers, amps_a=plant.rectifier_a,
                   redundancy=plant.redundancy).down()  # fmt: skip
    d += Line().length(8)
    bus_y = d.here[1]
    volts = dc_window(plant.system).name.removesuffix(" DC")
    d += PowerBus(volts=volts).right().at((-30, bus_y)).tox(w).main()
    d += Line().down().at((-20, bus_y)).length(4)
    d += (
        Battery()
        .down()
        .length(10)
        .label(f"{plant.cells} cells\n{plant.max_v:g} V float\n{plant.min_v:g} V end", "left")
    )
    d += Dot().at((-20, bus_y))
    d += Dot().at((w / 2, bus_y))
    d += Line().down().at((w / 2, bus_y)).length(8)
    panel = d.add(BDFB(bdfb or f"BDFB-{plant.name}", taps=len(feeds), id="bdfb", w_mm=w,
                       volts=volts).down())  # fmt: skip
    bottom = 0.0
    for i, r in enumerate(feeds):
        c = r.circuit
        tap = panel.anchors[f"tap{i + 1}"]
        d += (
            Fuse(id=c.feed.name, amps_a=c.feed.amperage_a)
            .down()
            .at(tap)
            .length(12)
            .label(c.feed.name, "left")
        )
        d += Feeder(conductors=c.conductor.text, length_m=c.length_m).length(16)
        names = ", ".join(ld.name for ld in c.loads)
        box = d.add(Box(f"{names}\n{r.load_w:g} W\n{r.end_v:g} V", w_mm=pitch_mm - 6).down())
        y = box.south[1] + 4
        for p in r.problems:
            for line in wrap(p, d.ctx.font_mm, pitch_mm - 4):
                _flag(d, line, (box.south[0] - (pitch_mm - 6) / 2, y))
                y += 4
        bottom = max(bottom, y)
    d += Label(f"{plant.name}: {report.load_a:g} A of {plant.capacity_a:g} A with "
               f"{plant.redundancy} spares out, float {plant.max_v:g} V, end of discharge "
               f"{plant.min_v:g} V").at((0, bottom + 4))  # fmt: skip
    own = [p for p in report.problems if not any(p.endswith(q) for r in feeds
                                                  for q in r.problems)]  # fmt: skip
    _problems_below(d, own, (0, bottom + 9))
    return d


# --- medium-voltage sources -----------------------------------------------------------------------


def from_mv_feed(feed: MvFeed, name: str = "Hall", *, utility: str = "Utility",
                 pitch_mm: float = 36.0) -> Schematic:  # fmt: skip
    """A hall's medium-voltage sources as a single line: the medium-voltage bus, each source
    (``schematic.power.MvSource``) between two breakers, and its own 800 V DC bus with its loads.
    Spare sources feed a reserve bus, tied to every DC bus through a switch that is drawn open.
    Under it are the load, every value that was assumed, and every problem ``mv_feed`` found.

    How a spare takes over is for the electrical engineer and the source's maker to settle: the
    reserve bus is one common way to draw it, and is listed with the assumptions.

    Parameters
    ----------
    feed : power.ocp.MvFeed
        The sources and their loads.
    name : str
        The hall's name, for the title.
    utility : str
        The name of what feeds the medium-voltage bus.
    pitch_mm : float
        The space between loads, left to right.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesign.power.ocp import mv_feed, mv_source
    >>> f = mv_feed(mv_source("sst-34.5kv"), {"Pod 1": 3840, "Pod 2": 3840}, rating_mw=5)
    >>> d = from_mv_feed(f, "Hall 1")
    >>> sorted(e.id for e in d.elements if e.id)
    ['Pod 1', 'Pod 2', 'SST-1', 'SST-2', 'SST-R1', 'mv-bus', 'reserve-bus']
    """
    s, slot = feed.source, max(pitch_mm, 52.0)  # a source and its ratings take this much
    volts = f"{s.output_v:g} V DC"
    d = Schematic(f"{name}: medium-voltage sources")
    # left to right: the spare sources, then each source over its loads
    spares = [slot * (i + 0.5) for i in range(feed.spare)]
    left, spans = slot * feed.spare, []
    for b in feed.blocks:
        wide = max(len(b.loads_kw) * pitch_mm, slot)
        spans.append((left, left + wide))
        left += wide
    d += Utility(utility, volts=f"{s.input_kv:g} kV").down().at((left / 2, -24))
    d += Breaker().toy(0)
    d += PowerBus(id="mv-bus").right().at((0, 0)).tox(left)
    d += Dot().at((left / 2, 0))
    d += Label(f"{s.input_kv:g} kV", align="start").at((0, -3))

    def source(x: float, called: str, to_y: float) -> None:
        d.add(Dot().at((x, 0)))
        d.add(Breaker().down().at((x, 0)).length(12))
        d.add(MvSource(called, id=called, mw=feed.rating_mw, input_kv=s.input_kv,
                       output_v=s.output_v).down())  # fmt: skip
        d.add(Breaker().down().length(10))
        d.add(Line().down().toy(to_y))
        d.add(Dot().at((x, to_y)))

    reserve_y, bus_y = 46.0, 62.0
    for i, x in enumerate(spares, 1):
        source(x, f"SST-R{i}", reserve_y)
    if spares:
        d += (PowerBus(id="reserve-bus").right()
              .at((2, reserve_y)).tox(spans[-1][0] + 8))  # fmt: skip
        d += Label(f"{volts}, reserve", align="start").at((2, reserve_y - 3))
    bottom = bus_y
    for b, (x0, x1) in zip(feed.blocks, spans, strict=True):
        source((x0 + x1) / 2, b.name, bus_y)
        d += PowerBus().right().at((x0 + 3, bus_y)).tox(x1 - 3)
        if spares:
            d += Dot().at((x0 + 8, reserve_y))
            d += Disconnect().down().at((x0 + 8, reserve_y)).toy(bus_y)
            d += Dot().at((x0 + 8, bus_y))
        each = (x1 - x0) / len(b.loads_kw)
        for i, (load, kw) in enumerate(b.loads_kw.items()):
            x = x0 + each * (i + 0.5)
            d += Dot().at((x, bus_y))
            d += Breaker().down().at((x, bus_y)).length(12)
            box = d.add(Box(f"{load}\n{fmt(kw, 'load_kw', commas=True)}", id=load,
                            w_mm=pitch_mm - 6).down())  # fmt: skip
            bottom = max(bottom, box.south[1])
        says = (f"{b.name}: {fmt(b.load_kw, 'load_kw', commas=True)}, {b.used_pct:g} %\n"
                f"{b.input_a:g} A at {s.input_kv:g} kV")  # fmt: skip
        d += Label(says, align="start").at((x0 + 3, bottom + 5))
    y = bottom + 17
    sources = "source" if len(feed.blocks) == 1 else "sources"
    lines = [f"{name}: {fmt(feed.load_kw, 'load_kw', commas=True)} of DC load on "
             f"{len(feed.blocks)} {sources} of {feed.rating_mw:g} MW, "
             f"{feed.spare} spare"]  # fmt: skip
    assumed = [*feed.assumed]
    if spares:
        assumed.append("A spare takes over through a reserve bus and open ties")
    if assumed:
        lines += ["Assumed, to be confirmed by the electrical engineer:",
                  *(f"- {a}" for a in assumed)]  # fmt: skip
    for line in lines:
        d += Label(line, align="start").at((0, y))
        y += 4
    _problems_below(d, feed.problems, (0, y + 1))
    return d


# --- fault managed power ----------------------------------------------------------------------


def from_fmp(
    transmitter: FmpTransmitter,
    links: list[LinkResult],
    *,
    name: str = "",
    report: TransmitterResult | None = None,
    pitch_mm: float = 44.0,
) -> Schematic:
    """A fault managed power (NEC Class 4) one-line: the AC input and the transmitter, and
    each link (``power.fmp.link``) down its Class 4 cable to its receiver and load, with the
    cable type, the run, the voltage left at the receiver and the most the link can deliver;
    under it the transmitter's load against its power with the spare module out, and every
    problem ``transmitter_check`` found.

    Parameters
    ----------
    transmitter : power.fmp.Transmitter
        The transmitter.
    links : list of power.fmp.LinkResult
        Its links, as ``power.fmp.link`` checks them.
    name : str, optional
        The transmitter's name in the drawing; by default its model.
    report : power.fmp.TransmitterResult, optional
        The transmitter's check, if already made; else ``transmitter_check(transmitter,
        links)``.
    pitch_mm : float
        The space between links, left to right.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesign.power.conductors import conductor
    >>> from ictdesign.power.fmp import link, receiver, transmitter
    >>> tx = transmitter("voltserver-pcx500e-ac")
    >>> r = link("AP-ROOF", tx, receiver("voltserver-rx54-300"), "CL4R",
    ...          conductor("16 AWG Cu"), 500, load_w=250, space="riser", rated_a=3.0)
    >>> d = from_fmp(tx, [r])
    >>> sorted(e.id for e in d.elements if e.id)
    ['AP-ROOF', 'rx:AP-ROOF', 'transmitter']
    """
    if not links:
        raise SchematicError("A Class 4 one-line needs at least one link.")
    report = report or transmitter_check(transmitter, links)
    w = len(links) * pitch_mm
    label = name or transmitter.model
    d = Schematic(f"{label} fault managed power one-line")
    d += Breaker().down().at((w / 2, -44)).length(12).label("AC input")
    tx = d.add(FMPTransmitter(label, id="transmitter", w_mm=w, volts=f"{transmitter.nominal_v:g} V",
                              kw=transmitter.redundant_kw).down())  # fmt: skip
    top = tx.south[1]
    bottom = 0.0
    for i, r in enumerate(links):
        x = (i + 0.5) * pitch_mm
        pairs = f"{r.channels} pairs" if r.channels > 1 else "1 pair"
        d += (
            Feeder(id=r.name, conductors=f"{r.cable.slug} {r.conductor.text}", length_m=r.length_m)
            .down()
            .at((x, top))
            .length(26)
            .label(f"{r.name}\n{pairs}", "left")
        )
        rx = d.add(FMPReceiver(r.receiver.model, id=f"rx:{r.name}", w_mm=pitch_mm - 6,
                               volts=(f"under {r.receiver.min_v:g} V in" if r.short
                                      else f"{r.receiver_v:g} V in")).down())  # fmt: skip
        d += Line().down().at(rx.south).length(6)
        box = d.add(Box(f"{r.load_w:g} W at {r.receiver.output_v:g} V\n"
                        f"{r.max_w:g} W at most", w_mm=pitch_mm - 6).down())  # fmt: skip
        y = box.south[1] + 4
        for p in r.problems:
            p = p.removeprefix(f"{r.name}: ")
            for line in wrap(p[:1].upper() + p[1:], d.ctx.font_mm, pitch_mm - 4):
                _flag(d, line, (box.south[0] - (pitch_mm - 6) / 2, y))
                y += 4
        bottom = max(bottom, y)
    spare = f"{transmitter.redundant_kw:g} kW with the spare power module out"
    d += Label(f"{label}: {report.load_w:g} W sent of {spare}, {report.channels} of "
               f"{transmitter.channels} channels").at((0, bottom + 4))  # fmt: skip
    own = [p for p in report.problems if not any(p == q for r in links for q in r.problems)]
    _problems_below(d, own, (0, bottom + 9))
    return d


# --- UPS ------------------------------------------------------------------------------------------


def _load_name(item, i: int) -> str:
    from ..spaces.racks import Rack

    if isinstance(item, Rack):
        return item.label
    if isinstance(item, BudgetResult):
        return item.switch.name
    if isinstance(item, CircuitResult):
        return item.circuit.feed.name
    return f"Load {i}"


def from_ups(
    ups: Ups,
    loads: Sequence[float | Rack | BudgetResult | CircuitResult],
    *,
    result: UpsResult | None = None,
    names: tuple[str, ...] = (),
    maintenance_bypass: bool = True,
    panel: str = "",
    pitch_mm: float = 34.0,
) -> Schematic:
    """A UPS one-line: the utility and input breaker, the UPS with its battery, the static
    bypass around it (in a mode that has one) and the maintenance bypass around both, the
    output breaker and panel, and each load with its draw; under it the load against the
    usable capacity, the power drawn, the heat and the runtime, and every problem
    ``power.ups.calculate`` found.

    Parameters
    ----------
    ups : power.ups.Ups
        The UPS.
    loads : list
        Its loads, as ``power.ups.calculate`` takes them: watts, racks, PoE budgets or circuits.
    result : power.ups.UpsResult, optional
        The UPS's check, if already made; else ``check(ups, loads)``.
    names : tuple of str, optional
        The loads' names, in order; by default a rack's name, a switch's or a feed's, or
        ``Load 1`` … for a number.
    maintenance_bypass : bool
        Draw the maintenance bypass breaker.
    panel : str, optional
        The output panel's name; by default ``<UPS>-OUT``.
    pitch_mm : float
        The space between loads, left to right.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> u = Ups("UPS-A01", module_kw=10, module_kva=10, efficiency=((0.5, 0.945), (1.0, 0.95)))
    >>> d = from_ups(u, [6000, 1500], names=("Row A", "Row B"))
    >>> sorted(e.id for e in d.elements if e.id)
    ['Row A', 'Row B', 'bypass', 'maintenance-bypass', 'out', 'ups']
    """
    loads = list(loads)
    if not loads:
        raise SchematicError("A UPS one-line needs at least one load.")
    result = result or ups_result(ups, loads)
    d = Schematic(f"{ups.name} UPS one-line")
    d += Utility().right().at((0, 0))
    d += Breaker().length(16).label("Input").main()
    d += Line().length(6).main()
    node_in = d.here
    d += Dot()
    d += Line().length(6).main()
    u = d.add(UPS(ups.name, id="ups", battery=ups.battery is not None, kw=ups.capacity_kw,
                  kva=ups.capacity_kva, redundancy=ups.redundancy).right())  # fmt: skip
    d += Line().length(6).main()
    node_out = d.here
    d += Dot()
    if ups.battery is not None:
        b = ups.battery
        x, y = u.battery
        for k, line in enumerate((b.name, f"{b.strings} × {b.cells} cells")):
            d += Label(line, align="start").at((x + 4, y - 1 + 3.5 * k))
    m = ups_mode(ups.mode)
    if m.static_bypass:
        y = node_in[1] - 22
        d += Line().up().at(node_in).toy(y)
        d += StaticSwitch(id="bypass").right().tox(node_out).label("Static bypass")
        d += Line().down().toy(node_out)
    if maintenance_bypass:
        y = node_in[1] - 36
        x0, x1 = node_in[0] - 4, node_out[0] + 4
        d += Line().up().at((x0, node_in[1])).toy(y)
        d += Breaker(id="maintenance-bypass").right().tox(x1).label("Maintenance bypass")
        d += Line().down().toy(node_out)
        d += Dot().at((x0, node_in[1]))
        d += Dot().at((x1, node_out[1]))
        d += Line().right().at(node_out).tox(x1).main()
        d.move_to((x1, node_out[1]))
    d += Breaker().right().length(16).label("Output").main()
    d += Line().length(6).main()
    n = len(loads)
    out = d.add(Panelboard(panel or f"{ups.name}-OUT", taps=n, id="out",
                           w_mm=max(n * pitch_mm, 30.0)).down().anchor("west"))  # fmt: skip
    bottom = 0.0
    for i, item in enumerate(loads):
        name = names[i] if i < len(names) else _load_name(item, i + 1)
        tap = out.anchors[f"tap{i + 1}"]
        d += Breaker().down().at(tap).length(12)
        box = d.add(Box(f"{name}\n{load_w(item):g} W", w_mm=pitch_mm - 6, id=name).down())
        bottom = max(bottom, box.south[1])
    eff = f", {result.efficiency:.1%} efficient" if result.efficiency is not None else ""
    heat = f", {fmt(result.heat_w, 'heat_w')} heat" if result.heat_w is not None else ""
    run = (f", {result.runtime_min:.1f} min battery ({result.runtime_aged_min:.1f} min at end "
           "of life)" if result.runtime_min is not None and result.runtime_aged_min is not None
           else "")  # fmt: skip
    d += Label(f"{ups.name}: {fmt(result.load_w / 1000, 'load_kw')} of {ups.capacity_kw:g} kW "
               f"({fmt(result.utilization_pct, 'utilization_pct')}), {m.name} "
               f"({m.iec_class}){eff}{heat}{run}"
               ).at((0, bottom + 6))  # fmt: skip
    _problems_below(d, result.problems, (0, bottom + 11))
    return d


# --- voltage drop schedule ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Text:
    message: str


def from_circuits(results: list[CircuitResult], name: str = "Voltage drop schedule"
                  ) -> Schematic:  # fmt: skip
    """A voltage drop schedule, from ``power.circuits.Circuit.calculate`` (or ``power.dc.feed``):
    a row for each circuit with its protection, conductor, length, load, current, voltage
    drop, far-end voltage and the conductor's ampacity, its problems numbered in red at the
    row's end and listed in full below the table.

    Parameters
    ----------
    results
        The circuits' results.
    name
        The schedule's name.

    Returns
    -------
    Schematic
        The schedule.

    Raises
    ------
    SchematicError
        No circuit is given.

    Examples
    --------
    >>> from ictdesign.power.circuits import Circuit, Feed, Load
    >>> from ictdesign.power.conductors import conductor
    >>> r = Circuit(Feed("PP-1A-12", 208, 30), conductor("10 AWG Cu"), 30,
    ...             [Load("A01", 4200)]).calculate()
    >>> d = from_circuits([r])
    >>> "1.91 %" in [getattr(e, "text", "") for e in d.elements]
    True
    """
    if not results:
        raise SchematicError("A voltage drop schedule needs at least one circuit.")
    d = Schematic(name)
    heads = ("Circuit", "Protection", "Conductor", "Length", "Load", "Current", "Drop",
             "Drop %", "Far end", "Ampacity")  # fmt: skip
    xs = (0, 24, 44, 70, 86, 104, 122, 138, 154, 172)
    for cx, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((cx, 0))
    marks = _Marks(d)
    y = 4.5
    for r in results:
        c = r.circuit
        amp = f"{r.ampacity.allowable_a:g} A" if r.ampacity is not None else "—"
        cols = (c.feed.name, f"{c.feed.amperage_a:g} A", c.conductor.text, f"{c.length_m:g} m",
                f"{r.load_w:g} W", f"{r.current_a:g} A", f"{r.drop_v:g} V",
                f"{r.drop_pct:g} %", f"{r.end_v:g} V", amp)  # fmt: skip
        for cx, text in zip(xs, cols, strict=True):
            d += Label(text, align="start", size_mm=2.0).at((cx, y))
        marks.add((190, y), [_Text(p) for p in r.problems], align="start")
        y += 3.6
    marks.list((0, y + 4))
    return d


# --- PoE ----------------------------------------------------------------------------------------


def from_poe(result: BudgetResult, *, media: str = "cat6a", columns: int = 6,
             pitch_mm: float = 36.0) -> Schematic:  # fmt: skip
    """A switch's PoE single line: the switch, its budget and what its supply draws, and each
    powered device below it with its class, the power the PSE sends it and its cable's
    length. Devices sit in rows of ``columns``, each with its own home run in ``media``:
    straight down to the first row, and down the gap beside the devices above to the rows
    below. Ports that fail, or that the switch would deny for want of budget, are flagged
    under their device.

    Parameters
    ----------
    result
        The switch's PoE budget.
    media
        The home runs' NetBox cable type.
    columns
        The devices in each row.
    pitch_mm
        The space between devices.

    Returns
    -------
    Schematic
        The single line.

    Raises
    ------
    SchematicError
        ``columns`` is under 1.

    Examples
    --------
    >>> from ictdesign.copper.poe import Port, Switch
    >>> from ictdesign.power.poe import budget
    >>> ports = [Port("AP-1", pd_class=4), Port("CAM-1", pd_class=3)]
    >>> r = budget(Switch("SW-1", budget_w=60), ports)
    >>> d = from_poe(r)
    >>> [e.id for e in d.elements if e.id]
    ['SW-1', 'AP-1', 'CAM-1']
    """
    sw_ = result.switch
    n = len(result.ports)
    if columns < 1:
        raise SchematicError("columns must be at least 1.")
    cols = max(1, min(columns, n))
    rows = -(-n // cols) if n else 0
    box_w = pitch_mm - 8.0
    width = cols * pitch_mm
    d = Schematic(f"{sw_.name} PoE single line")
    pse = result.ports[0].pse.name if n else str(sw_.pse)
    sw = d.add(Switch(f"{sw_.name}\nPoE {sw_.budget_w:g} W, {pse}", w_mm=width, id=sw_.name,
                      budget_w=sw_.budget_w)
               .label(f"Demand {result.demand_w:g} W, headroom {result.headroom_w:g} W\n"
                      f"AC input {result.ac_input_w:g} W, {result.ups_va:g} VA", "right")
               .right().at((0, 0)))  # fmt: skip
    notes = {}
    for r in result.ports:
        msgs = list(r.failures) + (["Denied: over budget"] if r.port.name in result.denied
                                   else [])  # fmt: skip
        notes[r.port.name] = [ln for m in msgs for ln in wrap(m, d.ctx.font_mm * 0.8, pitch_mm - 2)]
    row_h = [24.0 + 3.0 * max((len(notes[result.ports[i].port.name])
                               for i in range(rr * cols, min(n, (rr + 1) * cols))), default=0)
             for rr in range(rows)]  # fmt: skip
    tops = [sw.south[1] + 16 + sum(row_h[:rr]) for rr in range(rows)]
    for i, r in enumerate(result.ports):
        row, col = divmod(i, cols)
        p = r.port
        cls = p.power_class.number
        cx = col * pitch_mm + pitch_mm / 2
        length = p.length_m + p.cord_m
        pd = d.add(Box(f"{p.name}\nClass {cls}, {r.pse_w:g} W\n{length:g} m", w_mm=box_w,
                       id=p.name, pd_class=cls, pse_w=r.pse_w, length_m=length)
                   .down().at((cx, tops[row])))  # fmt: skip
        if row == 0:
            d += Link(media).down().at((cx, sw.south[1])).toy(pd.north)
        else:  # down the gap to the right of the column, then across to the device
            gx = cx + box_w / 2 + 1.5 + 1.2 * (row - 1)
            jog = pd.north[1] - 4.0
            d.add(Route([(gx, sw.south[1]), (gx, jog), (cx, jog), pd.north], media))
        for k, line in enumerate(notes[p.name]):
            _flag(
                d, line, (pd.south[0], pd.south[1] + 2.5 + 3.0 * k), "middle", d.ctx.font_mm * 0.8
            )
    return d


# --- channels -----------------------------------------------------------------------------------

_PANEL_MEDIA = {"8p8c": "copper", "mpo": "mpo", "mmc": "mpo"}


def _panel_media(connector: str) -> str:
    return _PANEL_MEDIA.get(connector, "fiber")


def from_channel(ch: Channel, *, wavelength_nm: int = 1310, link_mm: float = 34.0) -> Schematic:
    """A channel's single line, left to right: equipment as switches, adapters and cassettes
    as patch panels (named by their panel), splices as closures, and each cord and cable as a
    link drawn by its media and labeled with its name and length; then the channel's loss at
    ``wavelength_nm`` (fiber) and any problems ``Channel.problems`` finds.

    Parameters
    ----------
    ch
        The channel.
    wavelength_nm
        The wavelength of the loss budget.
    link_mm
        The length each link is drawn.

    Returns
    -------
    Schematic
        The single line.

    Examples
    --------
    >>> from ictdesign.cabling.assemblies import assembly
    >>> from ictdesign.cabling.channels import Channel, Equipment, Part
    >>> cord = assembly("lc-lc-duplex-os2-3m")
    >>> ch = Channel((Equipment("SW-A", "lc", 2), cord, Part("lc-adapter", panel="1MC.AA01"),
    ...               cord, Equipment("SW-B", "lc", 2)), name="A to B")
    >>> [type(e).__name__ for e in from_channel(ch).elements][:4]
    ['Switch', 'Link', 'PatchPanel', 'Link']
    """
    d = Schematic(ch.name or "Channel")
    d.theta = 0.0
    for i, it in enumerate(ch.items):
        if isinstance(it, Equipment):
            d += Switch(it.name, id=f"item-{i}", connector=it.connector, ports=it.ports)
        elif isinstance(it, Part):
            j = it.join
            name = it.panel or it.label or j.name
            if j.splice:
                d += SpliceClosure(name, id=f"item-{i}", join=j.slug)
            elif j.kind == "splitter":
                d += Box(f"{name}\n1 × {j.b_ports}", id=f"item-{i}", join=j.slug)
            else:
                media = _panel_media(j.a if j.a not in ("fiber", "wire") else j.b)
                d += PatchPanel(name, ports=max(1, ch.count(i)), media=media, id=f"item-{i}",
                                join=j.slug)  # fmt: skip
        else:  # a cord (Assembly) or a cable (Bulk)
            length = it.length_m
            kind = "cable" if isinstance(it, Bulk) else "cord"
            text = it.name if f"{length:g} m" in it.name else f"{it.name}\n{length:g} m"
            link = Link(it.type, id=f"item-{i}", length_m=length, part=kind)
            d += link.right().length(link_mm).label(text)
    notes = []
    try:
        rows = ch.loss(wavelength_nm)
        if rows:
            notes.append(f"Loss at {wavelength_nm} nm: {fmt(sum(r.db for r in rows), 'loss_db')}")
    except (ValueError, KeyError):
        pass
    x = d.elements[0].anchors["west"][0] if d.elements else 0.0
    y = max(e.placement.group.transform.f for e in d.elements) + 14 if d.elements else 0.0
    for k, text in enumerate(notes):
        d += Label(text, align="start").at((x, y + 4 * k))
    for k, p in enumerate(ch.problems()):
        _flag(d, p.message, (x, y + 4 * (len(notes) + k)))
    return d


# --- bonding --------------------------------------------------------------------------------------

_ROOM_W, _ROOM_H, FLOOR_MM, COL_MM = 84.0, 34.0, 50.0, 112.0
_RISER_MM = _ROOM_W - 6  # each TBB's riser, from its column's left edge


def _bonded_items(room) -> list[tuple[str, Element, str]]:
    """What a room's busbar bonds, left to right: (what, element, bond conductor), with
    ``element`` None for what is there but not bonded."""
    from .telecom import BondingGrid, BuildingSteel

    items: list[tuple[str, Element, str]] = []
    if room.panel:
        items.append(("panel", Box("ACEG", w_mm=11, h_mm=6), ""))
    if room.steel:
        items.append(("steel", BuildingSteel(), ""))
    if room.racks:
        items.append(("racks", Box(f"{room.racks} racks", w_mm=14, h_mm=6), "RBC"))
    if room.grid:
        items.append(("grid", BondingGrid("SBG", 12, 6), ""))
    return items


def from_bonding(building: Building, report: BondingReport | None = None) -> Schematic:
    """A building's TIA-607 bonding riser, from ``spaces.bonding``: each room on its floor
    with its busbar along the bottom and, above it, what the busbar bonds (the panelboard's
    ACEG, building steel, racks by their RBCs, a bonding grid); each TBB rising from the PBB
    through its rooms, labeled with the size it needs (across, to a room on the PBB's own
    floor, which is drawn beside it); the BBCs joining the TBBs' busbars;
    and the TBC from the PBB down to the electrical service's grounding electrode system.

    What the check found is numbered in red at the room or conductor it concerns and listed
    below the riser, on the *checks* layer. A bond the model says is missing is not drawn.

    Parameters
    ----------
    building : spaces.bonding.Building
        The building.
    report : spaces.bonding.BondingReport, optional
        Its check, if already made; else ``bonding.bonding_report(building)``.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesign.spaces.bonding import Backbone, BondedRoom, Building
    >>> b = Building("HQ", rooms=[BondedRoom("ER-1", 1, busbar="PBB"), BondedRoom("TR-2", 2)],
    ...              backbones=[Backbone("TBB-1", ("ER-1", "TR-2"), length_m=5)])
    >>> d = from_bonding(b)
    >>> sorted(e.id for e in d.elements if e.id)
    ['bus-ER-1', 'bus-TR-2', 'room-ER-1', 'room-TR-2', 'service', 'tbb-TBB-1']
    """
    from .power import Ground
    from .telecom import Bond, Busbar, Room

    report = report or bonding_report(building)
    pbb = building.pbb_room
    floors = sorted({r.floor for r in building.rooms})
    low = floors[0] if floors else 1
    top_y = {f: -(f - low) * FLOOR_MM for f in floors}  # each floor's rooms' top edge

    # Columns: one for each TBB that only rises, then one for each room on no TBB: the PBB's room
    # is as wide as these. Beside it, one for each room on its own floor, with the TBB that goes
    # on up from there over the last of them.
    beside = [r.name for r in building.rooms if pbb and r is not pbb and r.floor == pbb.floor]
    column: dict[str, int] = {}
    riser: dict[str, int] = {}  # each TBB's column
    rising = [t for t in building.backbones if not set(t.rooms) & set(beside)]
    for i, tbb in enumerate(rising):
        riser[tbb.name] = i
        for name in tbb.rooms:
            if pbb is None or name != pbb.name:
                column.setdefault(name, i)
    ncols = len(rising)
    on_side = {n for t in building.backbones if t.name not in riser for n in t.rooms}
    for r in building.rooms:
        if r is not pbb and r.name not in column and r.name not in {*beside, *on_side}:
            column[r.name] = ncols
            ncols += 1
    under = max(ncols, 1)  # the columns over the PBB's room
    ncols = under
    for tbb in building.backbones:
        if tbb.name in riser:
            continue
        for name in tbb.rooms:
            if name in beside and name not in column:
                column[name] = ncols
                ncols += 1
        riser[tbb.name] = max(column[n] for n in tbb.rooms if n in beside)
        for name in tbb.rooms:
            if pbb is None or name != pbb.name:
                column.setdefault(name, riser[tbb.name])
    for name in beside:
        if name not in column:
            column[name] = ncols
            ncols += 1

    d = Schematic(f"{building.name} telecommunications bonding riser")
    marks = _Marks(d)
    mark = marks.add

    bars: dict[str, Busbar] = {}
    for r in building.rooms:
        x = 0.0 if r is pbb else column[r.name] * COL_MM
        w = (under - 1) * COL_MM + _ROOM_W if r is pbb else _ROOM_W
        y = top_y[r.floor]
        d += Room(r.name, w, _ROOM_H, kind=r.kind if r.kind in _space_kinds() else "",
                  id=f"room-{r.name}").anchor("nw").at((x, y))  # fmt: skip
        items = _bonded_items(r)
        if r.busbar:
            bar = Busbar(role=r.busbar, w_mm=w - 8, id=f"bus-{r.name}")
            bar._labels = [(f"{r.busbar} {r.name}", "bottom", 0.0)]
            d += bar.right().anchor("nw").at((x + 4, y + _ROOM_H - 10))
            bars[r.name] = bar
        mark((x + w - 10, y + 4), report.about(r.name))
        bonded = {"panel": r.panel_bonded, "steel": r.steel_bonded, "grid": True,
                  "racks": r.racks_bonded is None or r.racks_bonded > 0}  # fmt: skip
        for k, (what, el, conductor) in enumerate(items):
            if isinstance(el, Box):
                el.anchor("center")
            d += el.at((x + 14 + k * 17, y + 15))
            if r.busbar and bonded[what]:
                d += Bond(conductor, size="#6").down().at(el.south).toy(bars[r.name].north)

    # TBBs: a riser at the right of each column, from the PBB up through its rooms, or across to
    # a room on the same floor; its name and size written once, between the first two rooms.
    for tbb in building.backbones:
        x = riser[tbb.name] * COL_MM + _RISER_MM
        rooms = [building.room(n) for n in tbb.rooms if n in bars]
        size = tbb.size or report.tbb_sizes[tbb.name]
        for k, (a, b) in enumerate(itertools.pairwise(rooms)):
            bond = Bond("TBB", rated=False, id=f"tbb-{tbb.name}" if k == 0 else "")
            if a.floor == b.floor:
                d += bond.right().at(bars[a.name].east).tox(bars[b.name].west)
            else:
                d += bond.up().at((x, bars[a.name].north[1])).toy(bars[b.name].south[1])
        if len(rooms) > 1:
            if rooms[0].floor == rooms[1].floor:  # over the bond, between the two rooms
                east = bars[rooms[0].name].east
                at = (east[0] + 5.5, east[1] - 3)
                flag = (east[0] + 5.5, east[1] + 4)
            else:
                gap = top_y[rooms[1].floor] + _ROOM_H + (FLOOR_MM - _ROOM_H) / 2
                at, flag = (x + 1.5, gap), (x - 1.5, gap)
            d += Label(f"{tbb.name}, {size}", align="start").at(at)
            mark(flag, report.about(tbb.name))

    # BBCs: between the busbars of neighboring TBBs' rooms on each floor that has one.
    for f in building.bbc_floors:
        on_floor = sorted((r for r in building.rooms if r.floor == f and r.name in bars
                           and r is not pbb), key=lambda r: column[r.name])  # fmt: skip
        for a, b in itertools.pairwise(on_floor):
            d += Bond("BBC", size=building.bbc_size or report.bbc_size).right().at(
                bars[a.name].east).tox(bars[b.name].west)  # fmt: skip
    if report.about("BBC") and building.rooms:
        mark((ncols * COL_MM, top_y[floors[-1]] - 4), report.about("BBC"), "start")

    # TBC: from the PBB down to the service's grounding electrode system.
    if pbb is not None:
        bar = bars[pbb.name]
        service = Box(building.service, id="service")
        d += Bond("TBC", size=building.tbc_size or report.tbc_size).down().at(
            (bar.west[0] + 8, bar.south[1])).length(20)  # fmt: skip
        d += service.down()
        d += Line().down().at(service.south).length(4)
        d += Ground()
        mark((service.east[0] + 2, service.east[1]), report.about("TBC"), "start")

    # Floors, and the problems listed.
    for f in floors:
        d += Label(f"Floor {f}", align="end").at((-6, top_y[f] + _ROOM_H / 2))
    y = (top_y[low] if floors else 0.0) + _ROOM_H + 40
    mark((0.0, y - 6), report.about(building.name), "start")
    marks.list((0.0, y))
    return d


def _space_kinds() -> dict:
    from ..spaces.floor import SPACE_KINDS

    return SPACE_KINDS


# --- backbone -------------------------------------------------------------------------------------

_BB_ROOM_W, _BB_ROOM_GAP_MM, _BB_LANE_MM, _BB_TIE_MM = 70.0, 10.0, 3.0, 3.0


def _short_media(media: str) -> str:
    """A cable's media as a label writes it: OS2, OM4, Cat 6A."""
    kind, _, grade = media.partition("-")
    if kind in ("smf", "mmf"):
        return grade.upper() or kind.upper()
    if media.startswith("cat"):
        return f"Cat {media[3:].upper()}"
    return media


def from_backbone(building: BuildingBackbone, report: BackboneReport | None = None) -> Schematic:
    """A building's backbone riser, from ``spaces.backbone``: each space on its floor with its
    cross-connect, each riser pathway as a shaft beside them, and each backbone cable drawn
    by its media in its pathway, from the main cross-connect to the room it serves; below, a
    schedule of the cables (count, media, length, pathway, path) and each pathway's fill.

    What the check found is numbered in red at the cable, pathway or space it concerns and
    listed below, on the *checks* layer.

    Parameters
    ----------
    building
        The building's backbone.
    report
        Its report; worked out by default.

    Returns
    -------
    Schematic
        The riser.

    Raises
    ------
    UnknownNameError
        A cable ends in a space that is not in the building.

    Examples
    --------
    >>> from ictdesign.spaces.backbone import (BackboneCable, BackboneSpace,
    ...                                             BuildingBackbone)
    >>> b = BuildingBackbone("HQ", spaces=[BackboneSpace("ER-1", 1, kind="entrance-room"),
    ...                                    BackboneSpace("TR-2", 2)],
    ...                      cables=[BackboneCable("BB-2", "ER-1", "TR-2", "smf-os2", 24, 40)])
    >>> d = from_backbone(b)
    >>> sorted(e.id for e in d.elements if e.id)
    ['BB-2', 'xc-ER-1', 'xc-TR-2']
    """
    report = report or backbone_report(building)
    main = building.main_space
    floors = sorted({s.floor for s in building.spaces})
    low = floors[0] if floors else 1
    d = Schematic(f"{building.name} backbone riser")
    marks = _Marks(d)

    # Where each cable meets each of its spaces: a tie, one under another down the room.
    ties: dict[str, list[str]] = {s.name: [] for s in building.spaces}
    for c in building.cables:
        for end in (c.a, c.b):
            if end not in ties:
                raise UnknownNameError(f"{c.name} ends at {end}, which is not in the building.")
            ties[end].append(c.name)
    height = {s.name: max(26.0, 12.0 + _BB_TIE_MM * len(ties[s.name])) for s in building.spaces}
    pitch = max(height.values(), default=26.0) + 24.0

    # Spaces on a floor one under another, so no cable crosses a room on its way out; then, right
    # of them, a shaft for each pathway with a lane in it for each of its cables. The lowest
    # floor's first space is at 0, and each floor stands a pitch over the one below.
    room_at: dict[str, tuple[float, float]] = {}
    top_y: dict[int, float] = {}
    base, below = 0.0, low
    for f in floors:
        mine = [s for s in building.spaces if s.floor == f]
        drop = [sum(height[o.name] + _BB_ROOM_GAP_MM for o in mine[:k]) for k in range(len(mine))]
        top_y[f] = 0.0 if f == low else base - (f - below) * pitch - drop[-1]
        for s, dy in zip(mine, drop, strict=True):
            room_at[s.name] = (0.0, top_y[f] + dy)
        base, below = top_y[f], f
    known = {p.name for p in building.pathways}
    groups = [(p.name, [c for c in building.cables if c.pathways and c.pathways[0] == p.name])
              for p in building.pathways]  # fmt: skip
    groups.append(
        ("", [c for c in building.cables if not c.pathways or c.pathways[0] not in known])
    )
    x = _BB_ROOM_W + 22
    lane: dict[str, float] = {}
    shafts = []
    for name, cables in groups:
        if not cables:
            continue
        w = _BB_LANE_MM * len(cables) + 3
        shafts.append((name, cables, x, w))
        for k, c in enumerate(cables):
            lane[c.name] = x + 3 + _BB_LANE_MM * k
        x += w + 10

    # Order each room's ties so that no cable crosses another's lane on its way in: at a
    # cable's lower end the farther lanes tie in lower, at its upper end higher.
    def lower(c, room: str) -> bool:
        other = c.b if room == c.a else c.a
        return room_at[room][1] >= room_at[other][1]

    by_name = {c.name: c for c in building.cables}
    for room, names in ties.items():
        names.sort(key=lambda n: lane[n] if lower(by_name[n], room) else -lane[n])

    for s in building.spaces:
        x, y = room_at[s.name]
        kind = s.kind if s.kind in _space_kinds() else ""
        d += Room(s.name, _BB_ROOM_W, height[s.name], kind=kind).anchor("nw").at((x, y))
        fibers = any(c.family in ("smf", "mmf") for c in building.cables if s.name in (c.a, c.b))
        panel = PatchPanel("MC" if s is main else "HC", ports=12,
                           media="fiber" if fibers else "copper", id=f"xc-{s.name}")  # fmt: skip
        d += panel.right().anchor("center").at((x + 24, y + height[s.name] / 2 + 3))
        marks.add((x + _BB_ROOM_W - 2, y + 4), report.about(s.name))
        if ties[s.name]:  # a bus at the room's edge gathers the cables into the panel
            bus_x = x + _BB_ROOM_W - 6
            y0 = min(y + 9, panel.east[1])
            y1 = max(y + 9 + _BB_TIE_MM * (len(ties[s.name]) - 1), panel.east[1])
            d += Line().down().at((bus_x, y0)).toy(y1)
            d += Line().right().at(panel.east).tox(bus_x)

    for name, cables, x, w in shafts:
        ys = [room_at[e][1] + 9 + _BB_TIE_MM * ties[e].index(c.name)
              for c in cables for e in (c.a, c.b)]  # fmt: skip
        top, bottom = min(ys) - 6, max(ys) + 4
        if name:
            d += Room("", w, bottom - top).anchor("nw").at((x, top))
            fill = report.fills.get(name)
            d += Label(name, size_mm=2.2).at((x + w / 2, top - 5.5))
            if fill:
                d += Label(fmt(fill.fill_pct, "fill_pct", places=0), size_mm=2.0).at(
                    (x + w / 2, top - 2.5)
                )
            marks.add((x + w / 2, top - 9), report.about(name), "middle")

    for c in building.cables:
        lx = lane[c.name]
        ends = []
        for e in (c.a, c.b):
            rx, ry = room_at[e]
            ends.append((rx + _BB_ROOM_W - 6, ry + 9 + _BB_TIE_MM * ties[e].index(c.name)))
        (xa, ya), (xb, yb) = sorted(ends, key=lambda p: -p[1])  # lower end first
        d += Link(c.media, id=c.name, conductors=c.count, length_m=c.length_m).right().at(
            (xa, ya)).tox(lx)  # fmt: skip
        d += Link(c.media).up().toy(yb)
        d += Link(c.media).left().tox(xb)
        d += Label(c.name, align="end", size_mm=1.8).at((lx - 1.5, yb - 1.2))
        marks.add((lx - 12, yb - 1.2), report.about(c.name))

    for f in floors:
        d += Label(f"Floor {f}", align="end").at((-6, top_y[f] + pitch / 2 - 12))

    # The schedule: each cable, then each pathway's fill.
    y = max((room_at[s.name][1] + height[s.name] for s in building.spaces), default=26.0) + 14
    for c in building.cables:
        unit = "f" if c.family in ("smf", "mmf") else " pr"
        cols = [c.name, f"{c.count}{unit} {_short_media(c.media)}", f"{c.length_m:g} m",
                ", ".join(c.pathways) or "–", f"path {c.path}" if c.path else ""]  # fmt: skip
        for cx, text in zip((0, 22, 50, 70, 92), cols, strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.2).at((cx, y))
        y += 3.8
    y += 2
    for p in building.pathways:
        fill = report.fills.get(p.name)
        text = f"{p.name}: {p.conduit.upper()} {p.size}"
        if fill:
            text += (
                f", {fmt(fill.fill_pct, 'fill_pct', places=0)} full of "
                f"{fmt(fill.limit_pct, 'limit_pct', places=0)} allowed"
            )
        d += Label(text, align="start", size_mm=2.2).at((0.0, y))
        y += 3.8
    marks.add((0.0, y), report.about(building.name), "start")
    marks.list((0.0, y + 6))
    return d


# --- logical network ------------------------------------------------------------------------------

_NET_COL_MM, _NET_ROW_MM, _NET_SW_W, _NET_SW_H = 48.0, 46.0, 38.0, 12.0


def _rate(gbps: float) -> str:
    """A capacity as a label writes it: ``40G``, ``12.8T``."""
    return f"{gbps / 1000:.4g}T" if gbps >= 10000 else f"{gbps:g}G"


def _fiber(link: NetLink) -> str:
    """The fibers a link lights, for its label: ``, 2,048 f``; nothing without an optic."""
    return f", {link.lit_fibers:,} f" if link.optic else ""


def _fiber_table(d: Schematic, runs, y: float, head: str, trunk_fibers: int = 144,
                 capitalize: bool = False) -> float:  # fmt: skip
    """Fiber runs as a table from ``y`` down: where, links, connectors, fibers lit, strands
    and trunks; returns the ``y`` under it."""
    heads = (head, "Links", "Connectors", "Fibers lit", "Strands", f"{trunk_fibers}f trunks")
    xs = (0, 44, 62, 84, 106, 126)
    for cx, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    y += 4.5
    for r in runs:
        a = r.a.capitalize() if capitalize else r.a
        cols = (f"{a} to {r.b}" if r.a != r.b else f"Within {a}", f"{r.links:,}",
                f"{r.connectors:,}", f"{r.lit_fibers:,}", f"{r.strands:,}",
                f"{r.trunks(trunk_fibers):,}")  # fmt: skip
        for cx, text in zip(xs, cols, strict=True):
            d += Label(text, align="start", size_mm=2.0).at((cx, y))
        y += 3.6
    return y


def from_fiber_runs(
    runs: Sequence[FiberRun], name: str = "Fiber runs", *, trunk_fibers: int = 144
) -> Schematic:
    """A fiber schedule, from ``network.topology.fiber_runs``: each run between two places
    (racks, rows or rooms) with its links, the connectors at each end, the fibers lit, the
    strands they take, and the trunks of ``trunk_fibers`` that carry them; and the totals.

    Parameters
    ----------
    runs
        The fiber runs.
    name
        The schedule's name.
    trunk_fibers
        The fibers in each trunk.

    Returns
    -------
    Schematic
        The schedule.

    Examples
    --------
    >>> from ictdesign.network.topology import FiberRun
    >>> d = from_fiber_runs([FiberRun("R01", "NET", 32, 32, 256, 384)])
    >>> "3" in [getattr(e, "text", "") for e in d.elements]
    True
    """
    d = Schematic(name)
    y = _fiber_table(d, runs, 0.0, "Run", trunk_fibers)
    total = FiberRun("All runs", "", *(sum(getattr(r, f) for r in runs)
                     for f in ("links", "connectors", "lit_fibers", "strands")))  # fmt: skip
    trunks = sum(r.trunks(trunk_fibers) for r in runs)
    y += 1.5
    for cx, text in zip((0, 44, 62, 84, 106, 126),
                        ("Total", f"{total.links:,}", f"{total.connectors:,}",
                         f"{total.lit_fibers:,}", f"{total.strands:,}", f"{trunks:,}"),
                        strict=True):  # fmt: skip
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    return d


def _vlan_list(vlans) -> str:
    return "VLAN " + ", ".join(str(v) for v in vlans) if vlans else ""


def from_topology(topology: Topology, report: TopologyReport | None = None) -> Schematic:
    """A logical network diagram, from ``network.topology``: each tier as a row of switches,
    the core or spines at the top, each switch with its oversubscription, and the links
    between them labeled with their speed and count, and with the VLANs they allow where
    those differ from what the switch below carries; the VLANs each access switch carries
    under it, and below, the VLANs by name and subnet.

    What the check found is numbered in red at the switch or link it concerns and listed
    below, on the *checks* layer.

    Parameters
    ----------
    topology
        The network.
    report
        Its report; worked out by default.

    Returns
    -------
    Schematic
        The diagram.

    Examples
    --------
    >>> from ictdesign.network.topology import Device, NetLink, Topology
    >>> t = Topology("Campus", devices=[Device("CORE-1", "core"),
    ...                                 Device("ACC-1", "access", access_ports=24)],
    ...              links=[NetLink("ACC-1", "CORE-1", gbps=10)])
    >>> d = from_topology(t)
    >>> sorted(e.id for e in d.elements if e.id)
    ['ACC-1', 'ACC-1-CORE-1', 'CORE-1']
    """
    t = topology
    report = report or topology_report(t)
    d = Schematic(f"{t.name} logical network")
    marks = _Marks(d)
    ranks = sorted({tier_rank(dev.tier) for dev in t.devices})
    rows = [[dev for dev in t.devices if tier_rank(dev.tier) == r] for r in ranks]

    # Order each row under the switches it uplinks to, so that few links cross.
    x_of: dict[str, float] = {}
    widest = max((len(row) for row in rows), default=0)
    for i, row in enumerate(rows):
        if i:

            def under(dev):
                xs = [x_of[t.upper(k)] for k in t.uplinks(dev.name) if t.upper(k) in x_of]
                return (sum(xs) / len(xs) if xs else 1e9, t.devices.index(dev))

            row.sort(key=under)
        left = (widest - len(row)) * _NET_COL_MM / 2
        for k, dev in enumerate(row):
            x_of[dev.name] = left + k * _NET_COL_MM
    y_of = {dev.name: i * _NET_ROW_MM for i, row in enumerate(rows) for dev in row}

    for dev in t.devices:
        cap = report.capacity[dev.name]
        lines = [f"{dev.name} ×{dev.quantity}" if dev.quantity > 1 else dev.name]
        if dev.access_ports:
            lines.append(f"{dev.access_ports}×{dev.access_gbps:g}G ports")
        if cap.up_gbps and cap.down_gbps:
            lines.append(f"{cap.ratio:g}:1 ({_rate(cap.down_gbps)}/{_rate(cap.up_gbps)})")
        elif cap.up_gbps:
            lines.append(f"{_rate(cap.up_gbps)} to the fabric")
        kind = Box if dev.tier == "server" else Switch
        sw = kind("\n".join(lines), w_mm=_NET_SW_W, h_mm=_NET_SW_H, id=dev.name, tier=dev.tier)
        x, y = x_of[dev.name], y_of[dev.name]
        d += sw.anchor("nw").at((x, y))
        marks.add((x + _NET_SW_W + 1, y + 2), report.about(dev.name), "start")
        if not any(t.upper(k) == dev.name for k in t.links if t._up(k)[1]):
            vlans = _vlan_list(report.carried.get(dev.name, ()))
            for j, line in enumerate(wrap(vlans, 2.0, _NET_SW_W)):
                d += Label(line, size_mm=2.0).at((x + _NET_SW_W / 2, y + _NET_SW_H + 3.5 + 3 * j))

    # Where each link meets a switch: spread along its top (uplinks) or bottom (downlinks),
    # in the order of the switches at their other ends.
    ends: dict[tuple[str, str], list[NetLink]] = {}
    for ln in t.links:
        low, is_up = t._up(ln)
        if is_up:
            ends.setdefault((low, "top"), []).append(ln)
            ends.setdefault((t.upper(ln), "bottom"), []).append(ln)

    def attach(dev: str, side: str, link: NetLink) -> tuple[float, float]:
        links = ends[(dev, side)]
        links.sort(key=lambda ln: x_of[ln.a if ln.b == dev else ln.b])
        n = links.index(link)
        x = x_of[dev] + _NET_SW_W * (n + 1) / (len(links) + 1)
        return x, y_of[dev] + (0.0 if side == "top" else _NET_SW_H)

    # Where every uplink from a row runs at one speed, the speed is written once, beside it.
    row_of = {dev.name: i for i, row in enumerate(rows) for dev in row}
    speeds: dict[int, set[str]] = {}
    for ln in t.links:
        low, is_up = t._up(ln)
        if is_up:
            speeds.setdefault(row_of[low], set()).add(ln.speed)
    for i, found in speeds.items():
        optics = any(ln.optic for ln in t.links if t._up(ln)[1] and row_of[t._up(ln)[0]] == i)
        if len(found) == 1 and i and not optics:
            y = i * _NET_ROW_MM - (_NET_ROW_MM - _NET_SW_H) / 2
            d += Label(f"{next(iter(found))} links", align="end", size_mm=2.2).at((-6, y))

    for ln in t.links:
        low, is_up = t._up(ln)
        # A link's VLANs are written only where they differ from what its lower end carries.
        differs = ln.vlans is not None and set(ln.vlans) != set(report.carried.get(low, ()))
        vlans = f", {_vlan_list(ln.vlans)}" if differs else ""
        if is_up:
            (x0, y0), (x1, y1) = attach(low, "top", ln), attach(t.upper(ln), "bottom", ln)
            d += Link(ln.media, id=ln.name, speed=ln.speed, lag=ln.lag or None).at((x0, y0)).to(
                (x1, y1))  # fmt: skip
            f = (0.16, 0.34)[ends[(low, "top")].index(ln) % 2]  # neighbors' labels staggered
            at = (x0 + (x1 - x0) * f + 1.0, y0 + (y1 - y0) * f)
            uniform = len(speeds[row_of[low]]) == 1 and row_of[low] and not ln.optic
            text = vlans[2:] if uniform else f"{ln.speed}{_fiber(ln)}{vlans}"
            if text:
                d += Label(text, align="start", size_mm=2.0).at(at)
            marks.add((at[0] - 2, at[1]), report.about(ln.name))
        else:  # peers in a tier: side by side
            a, b = sorted((ln.a, ln.b), key=lambda n: x_of[n])
            y = y_of[a] + _NET_SW_H / 2
            link = Link(ln.media, id=ln.name, speed=ln.speed).right()
            d += link.at((x_of[a] + _NET_SW_W, y)).tox(x_of[b])
            mid = (x_of[a] + _NET_SW_W + x_of[b]) / 2
            d += Label(f"{ln.speed}{_fiber(ln)}{vlans}", size_mm=2.0).at((mid, y - 2))
            marks.add((mid, y + 4), report.about(ln.name), "middle")

    for i in range(len(ranks)):
        names = sorted({dev.tier.capitalize() for dev in rows[i]})
        d += Label(" / ".join(names), align="end").at((-6, i * _NET_ROW_MM + _NET_SW_H / 2))

    # The VLANs, the fiber between tiers, and the problems listed.
    y = (len(rows) - 1) * _NET_ROW_MM + _NET_SW_H + 16 if rows else 0.0
    runs = fiber_runs(t, by=lambda dev: dev.tier)
    if runs:
        runs = [r if tier_rank(r.a) >= tier_rank(r.b) else
                FiberRun(r.b, r.a, r.links, r.connectors, r.lit_fibers, r.strands)
                for r in runs]  # fmt: skip
        y = _fiber_table(d, runs, y, "Between tiers", capitalize=True) + 4
    for v in sorted(t.vlans, key=lambda v: v.id):
        for cx, text in zip((0, 16, 56), (f"VLAN {v.id}", v.name, v.subnet), strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.2).at((cx, y))
        y += 3.8
    marks.add((0.0, y), report.about(t.name), "start")
    marks.list((0.0, y + 6))
    return d


# --- cross-connect map ----------------------------------------------------------------------------

_XC_DEV_W, _XC_SIDE_MM, _XC_GAP_MM, _XC_TIE_MM = 56.0, 24.0, 7.0, 4.0
_XC_LOOP_MM, _XC_LANE_MM = 26.0, 3.0  # cables within a column loop out past their labels


def _ports(terms) -> str:
    """Terminations on one device as a label writes them: ``front 1–2``, ``rear MPO 1``."""
    side = terms[0].side
    names = [t.port for t in terms]
    if len(names) > 2 and all(n.isdigit() for n in names):
        nums = [int(n) for n in names]
        if nums == list(range(nums[0], nums[0] + len(nums))):
            return f"{side} {nums[0]}–{nums[-1]}"
    return f"{side} {', '.join(names)}"


def _ends(terms) -> str:
    by_device: dict[str, list] = {}
    for t in terms:
        by_device.setdefault(t.device, []).append(t)
    return "; ".join(f"{dev} {_ports(ts)}" for dev, ts in by_device.items())


def from_plant(
    plant: Plant,
    rooms: dict[str, list[Rack]] | None = None,
    *,
    circuits: "Sequence[tuple[Termination, Termination]]" = (),
    name: str = "Cross-connect map",
) -> Schematic:
    """A cross-connect map, from ``cabling.connections``: each room as a column of its
    racks' devices, and every cable of the plant between them, drawn by its media, numbered
    and labeled at each end with the ports it lands on; below, a schedule of the cables
    (ends, assembly or type, length, status) and of the ``circuits`` asked for.

    ``rooms`` names the room each rack is in; devices in no rack go in a column of their own.
    ``circuits`` are duplex pairs to trace, each a pair of ``Termination``\\ s (transmit,
    receive): the schedule gives where each pair ends, and a pair that does not cross, so
    that transmit meets transmit, is a problem. What ``Plant.problems`` finds is numbered in
    red at the cables it concerns and listed below, on the *checks* layer.

    Parameters
    ----------
    plant
        The plant.
    rooms
        The racks in each room; devices in no rack get a column of their own.
    circuits
        Duplex pairs to trace, each a pair of ``Termination`` objects.
    name
        The map's name.

    Returns
    -------
    Schematic
        The cross-connect map.

    Examples
    --------
    >>> from ictdesign.cabling.assemblies import assembly
    >>> from ictdesign.cabling.connections import Plant
    >>> from ictdesign.spaces.racks import device_type
    >>> panel = device_type("fiber-enclosure-1u")
    >>> plant = Plant({"P1": panel, "P2": panel})
    >>> _ = plant.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 1")],
    ...                   assembly("mpo12-trunk-om4-15m"))
    >>> d = from_plant(plant)
    >>> sorted(e.id for e in d.elements if e.id)
    ['C1', 'P1', 'P2']
    """
    from ..cabling.connections import Termination

    d = Schematic(name)
    marks = _Marks(d)
    rooms = rooms or {}
    cabled = {t.device for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}

    # Columns: each room's racks, their cabled devices in order; then what is in no rack.
    columns: list[tuple[str, list[tuple[str, list[str]]]]] = []
    placed: set[str] = set()
    for room, racks in rooms.items():
        groups = []
        for rack in racks:
            names = [dev.label for dev in rack.devices if dev.label in cabled]
            placed.update(names)
            if names:
                groups.append((rack.label, names))
        columns.append((room, groups))
    rest = [n for n in plant.devices if n in cabled and n not in placed]
    rest += sorted(cabled - set(plant.devices) - placed)
    if rest:
        columns.append(("" if not rooms else "Not in a room", [("", rest)]))
    col_of = {n: k for k, (_, groups) in enumerate(columns) for _, names in groups for n in names}

    # Which side of its device each cable end is on, and how many ends each side takes.
    def side(here: str, there: str) -> str:
        return "west" if col_of.get(there, 0) < col_of.get(here, 0) else "east"

    ends: dict[tuple[str, str], list[int]] = {}
    for i, c in enumerate(plant.cables):
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        ends.setdefault((a, side(a, b)), []).append(i)
        ends.setdefault((b, side(b, a)), []).append(i)

    def height(dev: str) -> float:
        n = max(len(ends.get((dev, "east"), [])), len(ends.get((dev, "west"), [])))
        return max(10.0, 4.0 + _XC_TIE_MM * n)

    # Each room is wide enough for the labels at its west side, and at its east side for the
    # lanes of the cables that stay in it.
    within = [0] * len(columns)
    for c in plant.cables:
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        if a in col_of and col_of.get(a) == col_of.get(b):
            within[col_of[a]] += 1
    edges, x0 = [], 0.0
    for k in range(len(columns)):
        w = _XC_SIDE_MM + _XC_DEV_W + _XC_LOOP_MM + _XC_LANE_MM * within[k] + 4
        edges.append((x0, x0 + w))
        x0 += w + 40

    box: dict[str, tuple[float, float, float]] = {}  # x, y, h
    bottom = 0.0
    for k, (room, groups) in enumerate(columns):
        x0 = edges[k][0]
        y = 8.0
        for rack_name, names in groups:
            if rack_name:
                d += Label(rack_name, align="start", size_mm=2.2).at((x0 + _XC_SIDE_MM, y + 2))
                y += 5
            for n in names:
                h = height(n)
                box[n] = (x0 + _XC_SIDE_MM, y, h)
                y += h + _XC_GAP_MM
            y += 2
        if room:
            d += Room(room, edges[k][1] - x0, y - _XC_GAP_MM + 2).anchor("nw").at(
                (x0, 0.0))  # fmt: skip
        bottom = max(bottom, y)
    for n, (x, y, h) in box.items():
        dt = plant.devices.get(n)
        role = dt.role.slug if dt and dt.role else ""
        passive = bool(dt and dt.port_mappings)
        text = n if dt is None else f"{n}\n{dt.model}"
        if passive or role == "patching":
            media = "fiber" if dt and any(
                p.type in ("lc", "sc", "mpo", "sn") for p in dt.front_ports) \
                else "copper"  # fmt: skip
            el: Element = PatchPanel(text, ports=12, media=media, id=n, w_mm=_XC_DEV_W, h_mm=h)
        elif role == "network" or (dt and "switch" in dt.model.lower()):
            el = Switch(text, w_mm=_XC_DEV_W, h_mm=h, id=n)
        else:
            el = Box(text, w_mm=_XC_DEV_W, h_mm=h, id=n)
        d += el.anchor("nw").at((x, y))

    # Each cable: from its A end to its B end, ends spread down the side in the order of the
    # device at the other end, numbered and labeled with its ports.
    def attach(dev: str, s: str, i: int) -> tuple[float, float]:
        x, y, h = box[dev]
        order = ends[(dev, s)]
        k = order.index(i)
        return (x + _XC_DEV_W if s == "east" else x), y + (h - _XC_TIE_MM * (len(order) - 1)) / 2 \
            + _XC_TIE_MM * k  # fmt: skip

    def far(dev: str, i: int) -> float:
        c = plant.cables[i]
        other = c.b_terminations[0].device if c.a_terminations[0].device == dev \
            else c.a_terminations[0].device  # fmt: skip
        return box[other][1] if other in box else 0.0

    for (dev, _), order in ends.items():
        order[:] = [i for _, i in sorted((far(dev, i), i) for i in order)]
    by_cable: dict[int, list] = {}
    for p in plant.problems():
        for i in p.refs:
            by_cable.setdefault(i, []).append(p)
    lanes: dict[int, int] = {}
    for i, c in enumerate(plant.cables):
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        if a not in box or b not in box:
            continue
        sa, sb = side(a, b), side(b, a)
        pa, pb = attach(a, sa, i), attach(b, sb, i)
        media, cid = c.cable_type, f"C{i + 1}"
        if col_of.get(a) == col_of.get(b):  # out past the labels, along a lane, and back
            k = lanes[col_of[a]] = lanes.get(col_of[a], -1) + 1
            lane_x = pa[0] + _XC_LOOP_MM + _XC_LANE_MM * k
            d += Link(media, id=cid, cable=i + 1).right().at(pa).tox(lane_x)
            d += Link(media).down().toy(pb[1]) if pb[1] > pa[1] else Link(media).up().toy(pb[1])
            d += Link(media).left().tox(pb[0])
        else:  # straight out of each room, and routed between

            def out(dev, s, p):
                left, right = edges[col_of[dev]]
                return (right + 3 if s == "east" else left - 3), p[1]

            ea, eb = out(a, sa, pa), out(b, sb, pb)
            d += Link(media, id=cid, cable=i + 1).at(pa).to(ea)
            try:
                d.route(ea, eb, media)
            except SchematicError:
                d += Link(media).at(ea).to(eb)
            d += Link(media).at(eb).to(pb)
        for (dev, s, (px, py), terms) in ((a, sa, pa, c.a_terminations),
                                          (b, sb, pb, c.b_terminations)):  # fmt: skip
            here = [t for t in terms if t.device == dev]
            text = f"C{i + 1} {_ports(here)}"
            east = s == "east"
            d += Label(text, align="start" if east else "end", size_mm=1.8).at(
                (px + (1.2 if east else -1.2), py - 0.9))  # fmt: skip
            if dev == a:  # what is wrong with the cable, beside its A end's label
                gap = 2.4 + text_width(text, 1.8)
                marks.add((px + (gap if east else -gap), py - 0.9), by_cable.get(i, []),
                          "start" if east else "end")  # fmt: skip

    # The schedule: each cable, then each circuit traced end to end.
    y = bottom + 10
    heads = ("Cable", "A end", "B end", "Assembly or type", "Length", "Status")
    xs = (0, 12, 62, 112, 162, 178)
    for cx, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    y += 4.5
    for i, c in enumerate(plant.cables):
        length = c.cable_length
        cols = (f"C{i + 1}", _ends(c.a_terminations), _ends(c.b_terminations),
                c.assembly.name if c.assembly else media_name(c.cable_type),
                f"{length[0]:g} {length[1]}" if length else "", c.status)  # fmt: skip
        for cx, text in zip(xs, cols, strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.0).at((cx, y))
        y += 3.6
    if circuits:
        y += 3
        d += Label("Circuits, traced", align="start", size_mm=2.2).at((0.0, y))
        y += 4.5
    for tx, rx in circuits:
        tx, rx = (t if isinstance(t, Termination) else Termination(*t) for t in (tx, rx))
        far_tx, far_rx, crossed = plant.duplex(tx, rx)
        text = (f"{tx.device} {tx.side} {tx.port}/{rx.port} to {far_tx}/{far_rx.port.port}"
                if far_tx.port.device == far_rx.port.device
                else f"{tx}/{rx.port} to {far_tx} and {far_rx}")  # fmt: skip
        text += ", crossed" if crossed else ", not crossed"
        d += Label(text, align="start", size_mm=2.0).at((0.0, y))
        if not crossed:
            message = (f"{tx}/{rx.port} does not cross: transmit meets transmit at "
                       f"{far_tx.port.device}.")  # fmt: skip
            marks.add((-2.0, y), [_Note(message)])
        y += 3.6
    unflagged = [p for p in plant.problems() if not p.refs]
    marks.add((0.0, y + 2), unflagged, "start")
    marks.list((0.0, y + 8))
    return d


class _Note:
    """A problem a builder finds itself, for ``_Marks``."""

    def __init__(self, message: str):
        self.message = message


from .av import from_av_signal  # noqa: E402 (schematic.av imports this module's _Marks lazily)

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.connections import Termination
