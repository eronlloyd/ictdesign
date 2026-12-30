"""Passive optical LAN (POL) on a floor plan, and the switched LAN it replaces.

A POL takes the access switches out of the telecommunications rooms. An OLT and passive
splitters in one room feed single-mode fiber to ONTs at the work areas, and each ONT's
copper ports serve the outlets around it, with PoE from the ONT. ``plan`` lays one out on a
``spaces.floor.Layout`` whose outlets (``cabling.horizontal``) say where the copper ports
are needed and what each serves:

* **ONTs.** The copper jacks of each work area (or of each square ``zone_mm`` on a side, for
  zone cabling) go to ONTs of one type (``data/pol.toml``), as few as hold them. A desk or
  wall ONT stands at the group's first outlet; an enclosure ONT at the group's middle, in
  the ceiling.
* **Splitters.** 1:``split`` splitters in the room, one per OLT port, as few as the ONTs
  need; the OLT ports fill OLT chassis.
* **Lengths.** Each fiber and copper length is estimated as ``cabling.horizontal.links``
  estimates a horizontal link: square across the ceiling, up and down, with the link rules'
  slack at both ends.
* **Attenuators.** A short in-building ODN can lose less than the class's minimum and
  overload the receivers, as XGS-PON's N1 class does under a 1:32 split; each OLT port gets
  the smallest whole-dB fixed attenuator that clears both (``pads_db``).
* **Checks.** Each ONT's power budget against the PON class (``ont_budgets``), each ONT's
  PoE ports and budget (``power.poe.budget``, each port reserving its class's power) and
  each copper link against the link rules' longest permanent link.

``switched`` lays out the switched LAN for the same outlets: a copper cable from the room to
every jack, access switches enough for them, their PoE, and the jacks the room is too far
from. ``compare`` sweeps the POL options and the switched LAN and scores each, as
``planning.sweep`` does, so ``pareto``, ``rank`` and ``table`` from there compare them:

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> tr = Space("telecommunications-room", "TR-3", rect(0, 0, 4000, 4000))
>>> rooms = [Space("work-area", f"Office {i}", rect(4000 + 4000 * i, 0, 4000, 6000))
...          for i in range(10)]
>>> lay = Layout(Floor("Level 3", rect(0, 0, 120000, 30000)), spaces=[tr, *rooms])
>>> for i, room in enumerate(rooms):
...     x = 6000 + 4000 * i
...     lay.outlets.append(Outlet(f"3-{i:02}A", x, 100, served_from="TR-3"))
...     lay.outlets.append(Outlet(f"3-{i:02}W", x, 3000, faceplate="2-port-ceiling",
...                               jacks=(Jack(),), use="wireless", served_from="TR-3"))
>>> p = plan(lay, ont="desktop-4", pon_class="xgs-pon-n1")
>>> len(p.onts), p.splitters, p.olt_ports, p.olts, p.pads_db, p.problems
(10, 1, 1, 1, (1.0,), ())
>>> o = p.onts[0]
>>> o.name, o.space, o.outlets, o.fiber_m, o.poe.demand_w
('ONT-01', 'Office 0', ('3-00A', '3-00W'), 11.7, 30.0)
>>> round(p.fiber_m, 1), round(p.copper_m, 1), p.active_devices, p.room_power_w, p.power_w
(297.0, 57.0, 11, 166.67, 588.89)

The switched LAN for the same floor, and the two side by side:

>>> s = switched(lay)
>>> s.switches, len(s.cables), round(s.copper_m, 1), s.problems
(1, 30, 857.0, ())
>>> for o in compare(lay, onts=("desktop-4", "enclosure-24"), zones_mm=(None, 20000)):
...     print(o.label(), o.feasible, *(o.scores[k] for k in ("cables", "copper_m", "power_w")))
lan=pol, ont=desktop-4, zone_mm=None True 10.0 57.0 588.89
lan=pol, ont=desktop-4, zone_mm=20000 False 8.0 138.0 504.45
lan=pol, ont=enclosure-24, zone_mm=None True 10.0 98.0 888.89
lan=pol, ont=enclosure-24, zone_mm=20000 True 3.0 218.0 616.67
lan=switched True 30.0 857.0 422.22
>>> from ictdesign.planning.sweep import pareto
>>> options = compare(lay, onts=("desktop-4", "enclosure-24"), zones_mm=(None, 20000))
>>> [o.label() for o in pareto(options, ["cables", "power_w"])]
['lan=pol, ont=desktop-4, zone_mm=None', 'lan=pol, ont=enclosure-24, zone_mm=20000', 'lan=switched']

Two desk ONTs grouped into one zone are a problem: each gives 30 W of PoE, too little for
two access points. ``plan(lay, zone_mm=20000).problems`` says so.

A ceiling access point on a long floor is beyond the copper limit from the room, which a POL
ONT next to it is not:

>>> lay.outlets.append(Outlet("3-FAR", 110000, 25000, faceplate="2-port-ceiling",
...                           jacks=(Jack(),), use="wireless", served_from="TR-3"))
>>> [p.kind for p in switched(lay).problems]
['reach']
>>> plan(lay).problems
()
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from ...cabling.horizontal import FIBER_MEDIA, OTHER_MEDIA, Outlet, link_rules
from ...copper.poe import Port, Switch
from ...data import rows
from ...optical.components import pon_splitter
from ...power.poe import BudgetResult, budget
from ...problems import Problem as BaseProblem
from ...spaces.floor import Layout, Space
from .budget import OntBudget, ont_budgets
from .classes import PonError, path_class
from .odn import Odn

if TYPE_CHECKING:
    from ...spaces.site import Site
    from .osp import SitePon

__all__ = [
    "KINDS",
    "MOUNTINGS",
    "OBJECTIVES",
    "Olt",
    "Option",
    "OntType",
    "PolOnt",
    "PolPort",
    "PolPlan",
    "Problem",
    "SwitchType",
    "SwitchedPlan",
    "compare",
    "olt",
    "ont_type",
    "ont_types",
    "plan",
    "switch_type",
    "switched",
    "to_site_pon",
]

KINDS = ("optical", "poe", "ports", "copper", "reach")
MOUNTINGS = ("desk", "wall", "ceiling", "enclosure")
_ROOM_KINDS = ("telecommunications-room", "equipment-room", "telecommunications-enclosure",
              "mda", "hda", "zda", "entrance-room")  # fmt: skip
CORD_M = 3.0  # the equipment cord from an ONT or a switch port to its device or panel


@dataclass(frozen=True, slots=True)
class OntType:
    """A POL ONT type of ``data/pol.toml``: its copper ports, how many give PoE, its PSE type
    and PoE budget, its own draw, where it mounts and the rack units it takes."""

    slug: str
    name: str
    ethernet_ports: int
    poe_ports: int
    pse: str
    poe_budget_w: float
    base_w: float
    mounting: str
    rack_units: int
    source: str


@dataclass(frozen=True, slots=True)
class Olt:
    """An OLT chassis: its PON ports, rack units and own draw."""

    slug: str
    name: str
    pon_ports: int
    rack_units: int
    base_w: float
    source: str


@dataclass(frozen=True, slots=True)
class SwitchType:
    """An access switch: its copper ports, PSE type, PoE budget, own draw, rack units and
    uplink fibers."""

    slug: str
    name: str
    ethernet_ports: int
    pse: str
    poe_budget_w: float
    base_w: float
    rack_units: int
    uplink_fibers: int
    source: str


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a POL or switched LAN plan: its ``kind`` (one of ``KINDS``), a
    ``message`` and what it concerns (``refs``: ONT names, switch names or outlet tags)."""


@cache
def _onts() -> dict[str, OntType]:
    return {r["slug"]: OntType(**r) for r in rows("pol", "ont")}


@cache
def _olts() -> dict[str, Olt]:
    return {r["slug"]: Olt(**r) for r in rows("pol", "olt")}


@cache
def _switches() -> dict[str, SwitchType]:
    return {r["slug"]: SwitchType(**r) for r in rows("pol", "switch")}


@cache
def _draws() -> dict[str, float]:
    return {r["slug"]: float(r["draw_w"]) for r in rows("pol", "draw")}


def ont_types() -> tuple[OntType, ...]:
    """Every ONT type of ``data/pol.toml``.

    Returns
    -------
    tuple[OntType, ...]
        The types, in file order.
    """
    return tuple(_onts().values())


def ont_type(slug: str) -> OntType:
    """An ONT type by slug: ``desktop-4``, ``wall-8``, ``enclosure-24``.

    Parameters
    ----------
    slug
        The type's slug.

    Returns
    -------
    OntType
        The type.

    >>> ont_type("wall-8").ethernet_ports
    8
    """
    found = _onts().get(slug)
    if found is None:
        raise PonError(f"Unknown ONT type {slug!r}; one of {', '.join(_onts())}.")
    return found


def olt(slug: str = "olt-16") -> Olt:
    """An OLT chassis by slug.

    Parameters
    ----------
    slug
        The OLT's slug.

    Returns
    -------
    Olt
        The OLT.
    """
    found = _olts().get(slug)
    if found is None:
        raise PonError(f"Unknown OLT {slug!r}; one of {', '.join(_olts())}.")
    return found


def switch_type(slug: str = "access-48") -> SwitchType:
    """An access switch by slug.

    Parameters
    ----------
    slug
        The switch's slug.

    Returns
    -------
    SwitchType
        The switch.
    """
    found = _switches().get(slug)
    if found is None:
        raise PonError(f"Unknown switch {slug!r}; one of {', '.join(_switches())}.")
    return found


@dataclass(frozen=True, slots=True)
class PolPort:
    """One copper port of an ONT: the outlet and jack it serves, the outlet's use, the copper
    to it (0 for the outlet the ONT stands at, which a cord reaches) and what its device
    draws (0 for none)."""

    outlet: str
    jack: int
    use: str
    copper_m: float
    draw_w: float


@dataclass(frozen=True, slots=True)
class PolOnt:
    """One ONT of a plan: its ``name``, ``type``, the work area or zone it serves (``space``),
    its point (``x_mm``, ``y_mm``), the outlets it serves and their jacks (``ports``), its
    fiber from the room (``fiber_m``), its power budget (``optical``) and its PoE budget
    (``poe``)."""

    name: str
    type: OntType
    space: str
    x_mm: float
    y_mm: float
    outlets: tuple[str, ...]
    ports: tuple[PolPort, ...]
    fiber_m: float
    optical: OntBudget
    poe: BudgetResult

    @property
    def copper_m(self) -> float:
        """The copper from this ONT to its outlets, without the cords."""
        return round(sum(p.copper_m for p in self.ports), 3)

    @property
    def input_w(self) -> float:
        """What the ONT draws: its own draw and the PoE its ports reserve, within budget."""
        return round(self.type.base_w + min(self.poe.demand_w, self.type.poe_budget_w), 2)


@dataclass(frozen=True, slots=True)
class PolPlan:
    """A POL on one floor: the ``room`` its OLT and splitters stand in, the PON class, the
    ONTs, the ODN of each OLT port (``odns``, for ``ont_budgets``, drawings and schedules), the
    splitters, OLT
    ports and chassis, the fixed attenuator on each OLT port (``pads_db``, 0 for none) and
    the ``problems`` found."""

    room: str
    pon_class: str
    split: int
    olt: Olt
    onts: tuple[PolOnt, ...]
    odns: tuple[Odn, ...]
    splitters: int
    olt_ports: int
    olts: int
    pads_db: tuple[float, ...]
    problems: tuple[Problem, ...]

    @property
    def fiber_m(self) -> float:
        """The fiber from the room to every ONT."""
        return round(sum(o.fiber_m for o in self.onts), 3)

    @property
    def copper_m(self) -> float:
        """The copper from the ONTs to their outlets."""
        return round(sum(o.copper_m for o in self.onts), 3)

    @property
    def active_devices(self) -> int:
        """Powered network devices: the ONTs and the OLT chassis."""
        return len(self.onts) + self.olts

    @property
    def room_rack_units(self) -> int:
        """Rack units in the room: the OLT chassis (splitters go in the fiber panels)."""
        return self.olts * self.olt.rack_units

    @property
    def room_power_w(self) -> float:
        """The room's draw: the OLT chassis, at the supply's input."""
        return round(self.olts * self.olt.base_w / _EFFICIENCY, 2)

    @property
    def power_w(self) -> float:
        """The whole LAN's draw at the supply inputs: the OLTs and every ONT with its PoE."""
        return round(self.room_power_w + sum(o.input_w for o in self.onts) / _EFFICIENCY, 2)


@dataclass(frozen=True, slots=True)
class SwitchedPlan:
    """A switched LAN on one floor: the ``room`` its access switches stand in, the switch
    type, the copper cable to every jack (``cables``, by outlet tag and jack), each switch's
    PoE budget and the ``problems`` found."""

    room: str
    switch: SwitchType
    cables: tuple[tuple[str, int, float], ...]
    budgets: tuple[BudgetResult, ...]
    problems: tuple[Problem, ...]

    @property
    def switches(self) -> int:
        """The access switches."""
        return len(self.budgets)

    @property
    def copper_m(self) -> float:
        """The copper from the room to every jack."""
        return round(sum(m for _, _, m in self.cables), 3)

    @property
    def uplink_fibers(self) -> int:
        """Fibers from the switches to the distribution switch."""
        return self.switches * self.switch.uplink_fibers

    @property
    def room_rack_units(self) -> int:
        """Rack units in the room: the switches (the patch panels as well, one per 48 jacks)."""
        panels = math.ceil(len(self.cables) / 48)
        return self.switches * self.switch.rack_units + panels

    @property
    def room_power_w(self) -> float:
        """The room's draw at the supply inputs: the switches and the PoE they send."""
        return round(sum(b.ac_input_w for b in self.budgets), 2)


_EFFICIENCY = 0.9  # copper.poe's planning value for a supply's efficiency


def _room(layout: Layout, room: str | None) -> Space:
    if room:
        found = next((s for s in layout.spaces if s.name == room), None)
        if found is None:
            raise PonError(f"The layout has no space named {room!r}.")
        return found
    for kind in _ROOM_KINDS:
        found = next((s for s in layout.spaces if s.kind == kind), None)
        if found is not None:
            return found
    raise PonError("The layout has no telecommunications room; name one with room=.")


def _middle(space: Space) -> tuple[float, float]:
    xs = [p[0] for p in space.outline]
    ys = [p[1] for p in space.outline]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _work_area(layout: Layout, o: Outlet) -> Space | None:
    if o.space:
        return next((s for s in layout.spaces if s.name == o.space), None)
    return next((s for s in layout.spaces
                 if s.kind == "work-area" and s.holds((o.x_mm, o.y_mm, o.x_mm, o.y_mm))),
                None)  # fmt: skip


def _ceiling_mm(layout: Layout, space: Space | None) -> float:
    if space is not None and space.ceiling_mm is not None:
        return float(space.ceiling_mm)
    return float(layout.floor.ceiling_mm)


def _height_mm(layout: Layout, o: Outlet) -> float:
    h = o.center_height_mm
    return _ceiling_mm(layout, _work_area(layout, o)) if h is None else h


def _run_m(layout: Layout, a: tuple[float, float, float], b: tuple[float, float, float],
           slack_m: float) -> float:  # fmt: skip
    """Square across the ceiling from ``a`` to ``b`` (x, y, height), up and down, with slack."""
    ceiling = float(layout.floor.ceiling_mm)
    across = abs(a[0] - b[0]) + abs(a[1] - b[1])
    up = max(0.0, ceiling - a[2]) + max(0.0, ceiling - b[2])
    return round((across + up) / 1000 + slack_m, 1)


def _jacks(layout: Layout) -> list[tuple[Outlet, int]]:
    """Every copper jack, as (outlet, jack number from 1), in outlet order."""
    out = []
    for o in layout.outlets:
        for n, j in enumerate(o.jacks, 1):
            if j.media not in FIBER_MEDIA and j.media not in OTHER_MEDIA:
                out.append((o, n))
    return out


def _groups(layout: Layout, zone_mm: float | None) -> dict[str, list[tuple[Outlet, int]]]:
    groups: dict[str, list[tuple[Outlet, int]]] = {}
    for o, n in _jacks(layout):
        if zone_mm:
            key = f"Zone {int(o.x_mm // zone_mm) + 1}.{int(o.y_mm // zone_mm) + 1}"
        else:
            space = _work_area(layout, o)
            key = space.name if space is not None else o.tag
        groups.setdefault(key, []).append((o, n))
    return groups


def _draw_w(o: Outlet) -> float:
    return _draws().get(o.use, 0.0)


def plan(layout: Layout, *, ont: str = "desktop-4", pon_class: str = "xgs-pon-n1",
         split: int = 32, room: str | None = None, zone_mm: float | None = None,
         feeder_m: float = 0.0, olt_type: str = "olt-16", attenuators: bool = True,
         rules: str = "commercial") -> PolPlan:  # fmt: skip
    """A POL for the copper jacks of a floor layout, served from one room.

    Parameters
    ----------
    layout
        The floor layout, with its outlets.
    ont
        The ONT type (``ont_types``).
    pon_class
        The PON class whose power budget each ONT is checked against.
    split
        The splitters' outputs (a power of 2, 2 to 128).
    room
        The space the OLT and splitters stand in; the layout's first telecommunications room
        by default.
    zone_mm
        Group the jacks into squares this size on a side (zone cabling) instead of by work
        area.
    feeder_m
        Fiber from the OLT to the splitters (0 when they share the room).
    olt_type
        The OLT chassis.
    attenuators
        Put the smallest fixed attenuator, in whole dB, on each OLT port whose ONTs would
        lose less than the class minimum or overload a receiver (a short in-building ODN
        usually does on XGS-PON); without, those ONTs are problems.
    rules
        The ``link_rules`` row for the copper limit and the slack.

    Returns
    -------
    PolPlan
        The plan.
    """
    kind = ont_type(ont)
    cls = path_class(pon_class)
    if split < 2 or split > 128 or split & (split - 1):
        raise PonError(f"A splitter has 2 to 128 outputs, a power of 2, not {split}.")
    chassis = olt(olt_type)
    lr = link_rules(rules)
    hub = _room(layout, room)
    hx, hy = _middle(hub)
    at_room = (hx, hy, _ceiling_mm(layout, hub))
    problems: list[Problem] = []
    placed: list[tuple[str, str, float, float, list[tuple[Outlet, int]]]] = []
    for key, jacks in _groups(layout, zone_mm).items():
        for batch in itertools.batched(jacks, kind.ethernet_ports):
            outlets = [o for o, _ in batch]
            if kind.mounting in ("desk", "wall"):
                x, y = outlets[0].x_mm, outlets[0].y_mm
            else:
                x = sum(o.x_mm for o in outlets) / len(outlets)
                y = sum(o.y_mm for o in outlets) / len(outlets)
            placed.append((f"ONT-{len(placed) + 1:02}", key, x, y, list(batch)))
    splitters = math.ceil(len(placed) / split) if placed else 0
    fibers = {}
    for name, _key, x, y, chunk in placed:
        h = (_ceiling_mm(layout, None) if kind.mounting in ("ceiling", "enclosure")
             else _height_mm(layout, chunk[0][0]))  # fmt: skip
        fibers[name] = _run_m(layout, at_room, (x, y, h), lr.slack_room_m + lr.slack_outlet_m)

    limits = pon_splitter(split)
    waves = (*cls.downstream_nm, *cls.upstream_nm)
    il_max = max(limits.il_db(nm)[1] for nm in waves)
    il_min = min(limits.il_db(nm)[0] for nm in waves)

    def build(pads: Sequence[float]) -> list[Odn]:
        odns = []
        for i in range(splitters):
            root = f"olt-{i // chassis.pon_ports + 1}/{i % chassis.pon_ports + 1}"
            odn = Odn(root, site=hub.name, kind="telecom-room")
            name = odn.splitter(f"sp-{i + 1}", root, split=f"1:{split}", length_m=feeder_m,
                                kind="telecom-room", site=hub.name)  # fmt: skip
            if pads[i]:
                # A fixed attenuator on the OLT port, counted with its splitter: G.671's most
                # and least over the class's wavelengths, plus the pad.
                odn.graph.nodes[name].update(
                    insertion_loss_db=round(il_max + pads[i], 3),
                    min_insertion_loss_db=round(il_min + pads[i], 3), pad_db=pads[i],
                    label=f"1:{split} + {pads[i]:g} dB pad")  # fmt: skip
            for ont_name, *_rest in placed[i * split : (i + 1) * split]:
                odn.ont(ont_name, name, length_m=fibers[ont_name])
            odns.append(odn)
        return odns

    def budgets_of(odns: list[Odn]) -> dict:
        out: dict = {}
        for odn in odns:
            out |= ont_budgets(odn.graph, odn.olt, pon_class=cls.slug, write=False)
        return out

    pads = [0.0] * splitters
    odns = build(pads)
    budgets = budgets_of(odns)
    if attenuators and placed:
        low = cls.range_db[0]
        for j, (name, *_rest) in enumerate(placed):
            b = budgets[name]
            short = max(low - b.min_loss_db, -b.downstream.overload_headroom_db,
                        -b.upstream.overload_headroom_db, 0.0)  # fmt: skip
            pads[j // split] = max(pads[j // split], float(math.ceil(short)))
        if any(pads):
            odns = build(pads)
            budgets = budgets_of(odns)
    onts = []
    for name, key, x, y, chunk in placed:
        ports = []
        for o, n in chunk:
            if kind.mounting in ("desk", "wall") and o is chunk[0][0]:
                copper = 0.0
            else:
                ceiling = _ceiling_mm(layout, None)
                start = (x, y, ceiling if kind.mounting in ("ceiling", "enclosure")
                         else _height_mm(layout, chunk[0][0]))  # fmt: skip
                copper = _run_m(layout, start, (o.x_mm, o.y_mm, _height_mm(layout, o)),
                                lr.slack_outlet_m)  # fmt: skip
                if copper > lr.max_permanent_link_m:
                    problems.append(Problem(
                        "copper", f"{name} is about {copper:g} m from {o.tag} jack {n}; a "
                        f"permanent link is at most {lr.max_permanent_link_m:g} m.",
                        (name, o.tag), source=lr.source))  # fmt: skip
            ports.append(PolPort(o.tag, n, o.use, copper, _draw_w(o)))
        powered = [Port(f"{q.outlet}:{q.jack}", draw_w=q.draw_w, length_m=q.copper_m,
                        cord_m=CORD_M) for q in ports if q.draw_w > 0]  # fmt: skip
        if len(powered) > kind.poe_ports:
            problems.append(Problem(
                "ports", f"{name} ({kind.name}) has {len(powered)} powered devices; it gives PoE "
                f"on {kind.poe_ports} ports.", (name,), source=kind.source))  # fmt: skip
        sw = Switch(name, budget_w=kind.poe_budget_w, pse=kind.pse, base_w=kind.base_w)
        poe = budget(sw, powered)
        for f in poe.failures:
            f = f.replace("the switch would deny", "the ONT would deny")
            problems.append(Problem("poe", f"{name}: {f}", (name,), source=kind.source))
        b = budgets[name]
        for f in b.problems:
            problems.append(Problem("optical", f"{name}: {f}", (name,), source=cls.source))
        onts.append(PolOnt(name, kind, key, x, y, tuple(dict.fromkeys(o.tag for o, _ in chunk)),
                           tuple(ports), fibers[name], b, poe))  # fmt: skip
    chassis_count = math.ceil(splitters / chassis.pon_ports) if splitters else 0
    return PolPlan(hub.name, cls.slug, split, chassis, tuple(onts), tuple(odns), splitters,
                   splitters, chassis_count, tuple(pads), tuple(problems))  # fmt: skip


def switched(layout: Layout, *, switch: str = "access-48", room: str | None = None,
             rules: str = "commercial") -> SwitchedPlan:  # fmt: skip
    """The switched LAN for the copper jacks of a floor layout: a cable from the room to every
    jack, the access switches for them and their PoE, filled in jack order.

    Parameters
    ----------
    layout
        The floor layout, with its outlets.
    switch
        The access switch (``switch_type``).
    room
        The telecommunications room; the layout's first by default.
    rules
        The ``link_rules`` row for the copper limit and the slack.

    Returns
    -------
    SwitchedPlan
        The plan.
    """
    kind = switch_type(switch)
    lr = link_rules(rules)
    hub = _room(layout, room)
    hx, hy = _middle(hub)
    at_room = (hx, hy, _ceiling_mm(layout, hub))
    cables = []
    ports = []
    problems: list[Problem] = []
    for o, n in _jacks(layout):
        m = _run_m(layout, at_room, (o.x_mm, o.y_mm, _height_mm(layout, o)),
                   lr.slack_room_m + lr.slack_outlet_m)  # fmt: skip
        cables.append((o.tag, n, m))
        if m > lr.max_permanent_link_m:
            problems.append(Problem(
                "reach", f"{o.tag} jack {n} is about {m:g} m from {hub.name}; a permanent link "
                f"is at most {lr.max_permanent_link_m:g} m: it needs another telecommunications "
                "room.", (o.tag,), source=lr.source))  # fmt: skip
        if _draw_w(o) > 0:
            ports.append((len(cables) - 1, Port(f"{o.tag}:{n}", draw_w=_draw_w(o), length_m=m,
                                                cord_m=CORD_M)))  # fmt: skip
    count = math.ceil(len(cables) / kind.ethernet_ports)
    budgets = []
    for s in range(count):
        name = f"SW-{s + 1:02}"
        lo, hi = s * kind.ethernet_ports, (s + 1) * kind.ethernet_ports
        mine = [p for i, p in ports if lo <= i < hi]
        sw = Switch(name, budget_w=kind.poe_budget_w, pse=kind.pse, base_w=kind.base_w)
        b = budget(sw, mine)
        budgets.append(b)
        for f in b.failures:
            problems.append(Problem("poe", f"{name}: {f}", (name,), source=kind.source))
    return SwitchedPlan(hub.name, kind, tuple(cables), tuple(budgets), tuple(problems))


@dataclass(frozen=True, slots=True)
class Option:
    """One LAN of a ``compare``: the ``settings`` it was built with, its POL ``pol`` or
    switched ``lan`` plan, its ``problems`` and ``scores``, as ``planning.sweep.Option``
    gives them, so ``pareto``, ``rank`` and ``table`` from there read it."""

    settings: dict
    pol: PolPlan | None
    lan: SwitchedPlan | None
    problems: tuple[Problem, ...] = ()
    scores: dict[str, float] = field(default_factory=dict)
    error: str = ""

    @property
    def feasible(self) -> bool:
        """Built, with no problem of severity ``error``."""
        return not self.error and not any(p.severity == "error" for p in self.problems)

    def label(self) -> str:
        """The settings as ``key=value`` pairs."""
        return ", ".join(f"{k}={v}" for k, v in self.settings.items())


OBJECTIVES = ("cables", "copper_m", "fiber_m", "active_devices", "room_rack_units",
              "room_power_w", "power_w")  # fmt: skip


def _scores_pol(p: PolPlan) -> dict[str, float]:
    return {"cables": float(len(p.onts)), "copper_m": p.copper_m, "fiber_m": p.fiber_m,
            "active_devices": float(p.active_devices),
            "room_rack_units": float(p.room_rack_units), "room_power_w": p.room_power_w,
            "power_w": p.power_w}  # fmt: skip


def _scores_lan(s: SwitchedPlan) -> dict[str, float]:
    return {"cables": float(len(s.cables)), "copper_m": s.copper_m,
            "fiber_m": 0.0, "active_devices": float(s.switches),
            "room_rack_units": float(s.room_rack_units), "room_power_w": s.room_power_w,
            "power_w": s.room_power_w}  # fmt: skip


def compare(layout: Layout, *, onts: Iterable[str] = ("desktop-4", "wall-8", "enclosure-24"),
            splits: Sequence[int] = (32,), zones_mm: Sequence[float | None] = (None,),
            pon_class: str = "xgs-pon-n1", switch: str = "access-48", room: str | None = None,
            rules: str = "commercial") -> list[Option]:  # fmt: skip
    """POL options for a floor (every ONT type, split and zone size given) and its switched
    LAN, each scored on ``OBJECTIVES``: cables from the room, copper and fiber meters, active
    devices, rack units and draw in the room, and the whole LAN's draw. Every score is a number
    to make smaller, as in ``planning.sweep``. A setting that is the default (one split, no
    zones) is left out of the labels.

    Parameters
    ----------
    layout
        The floor layout, with its outlets.
    onts
        The ONT types to try.
    splits
        The split ratios to try.
    zones_mm
        The zone sizes to try (None groups by work area).
    pon_class
        The PON class.
    switch
        The switched LAN's access switch.
    room
        The telecommunications room; the layout's first by default.
    rules
        The ``link_rules`` row.

    Returns
    -------
    list[Option]
        The POL options in order, then the switched LAN.
    """
    out = []
    for kind, split, zone in itertools.product(onts, splits, zones_mm):
        settings: dict = {"lan": "pol", "ont": kind}
        if len(splits) > 1:
            settings["split"] = split
        if len(zones_mm) > 1:
            settings["zone_mm"] = zone
        try:
            p = plan(layout, ont=kind, pon_class=pon_class, split=split, room=room,
                     zone_mm=zone, rules=rules)  # fmt: skip
        except PonError as e:
            out.append(Option(settings, None, None, error=str(e)))
            continue
        out.append(Option(settings, p, None, p.problems, _scores_pol(p)))
    s = switched(layout, switch=switch, room=room, rules=rules)
    out.append(Option({"lan": "switched"}, None, s, s.problems, _scores_lan(s)))
    return out


def to_site_pon(layout: Layout, p: PolPlan, *, cable: str = "drop-flat-12",
                building: str = "Building") -> tuple[Site, SitePon]:  # fmt: skip
    """A POL plan carried over to the site model, as a ``spaces.site.Site`` and a
    ``network.pon.osp.SitePon``, so it reaches the PON's drawings
    (``network.pon.osp_views``: the tree per OLT port, the loss ladder per ONT, the fiber
    assignments) and its ``budgets`` and ``check``.

    The site has one building, ``building``, holding a copy of the layout: its spaces are the
    rooms the parts stand in (``Site.rooms``). The OLTs and splitters stand in the plan's
    room, each splitter patched to its OLT port with that port's attenuator
    (``attenuator_db``); each ONT stands in its work area, fed over its own fiber cable
    ``F-<ONT>`` of type ``cable``, measured at its two ends (``Placement.from_length``) with
    the plan's ``fiber_m``. A zone (``zone_mm``) or an outlet outside a work area becomes a
    small space of its own at the ONT: a zone distribution area or a work area. As in the
    plan, each leg counts its two splices and no connectors, so the budgets are the plan's.

    Parameters
    ----------
    layout
        The floor layout the plan was made for.
    p
        The plan (``plan``), made with no feeder (``feeder_m`` 0).
    cable
        The fiber cable type of each ONT's run (``data/osp_cables.toml``), which sets the
        fiber colors of the assignments.
    building
        The building's name.

    Returns
    -------
    tuple[Site, SitePon]
        The site and the PON on it.

    Raises
    ------
    PonError
        A plan whose splitters are fed over a feeder.

    Examples
    --------
    >>> from ictdesign.cabling.horizontal import Outlet
    >>> from ictdesign.network.pon.osp import budgets, check
    >>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
    >>> lay = Layout(Floor("Level 2", rect(0, 0, 40000, 10000)), spaces=[
    ...     Space("telecommunications-room", "TR-2", rect(0, 0, 4000, 4000)),
    ...     Space("work-area", "Office 1", rect(4000, 0, 6000, 6000))])
    >>> lay.outlets.append(Outlet("2-01A", 7000, 100, served_from="TR-2"))
    >>> p = plan(lay)
    >>> site, pon = to_site_pon(lay, p)
    >>> check(site, pon)
    []
    >>> [(s.name, s.feed, s.attenuator_db) for s in pon.splitters]
    [('SP-1', 'OLT-1/1', 1.0)]
    >>> b = budgets(site, pon)["ONT-01"]
    >>> b.max_loss_db == p.onts[0].optical.max_loss_db
    True
    """
    import copy

    from ...cabling.osp import Placement
    from ...spaces.floor import rect
    from ...spaces.site import Site, SiteBuilding
    from .osp import Olt as SiteOlt
    from .osp import Ont, SitePon, Splitter

    lay = copy.deepcopy(layout)
    names = {s.name for s in lay.spaces}
    for o in p.onts:
        if o.space not in names:
            kind = "zda" if o.space.startswith("Zone ") else "work-area"
            lay.spaces.append(Space(kind, o.space, rect(o.x_mm - 500, o.y_mm - 500, 1000, 1000)))
            names.add(o.space)
    outline = lay.floor.outline
    site = Site(building, buildings=[SiteBuilding(building, outline, layouts=[lay])])
    ports = p.olt.pon_ports
    pon = SitePon()
    pon.olts = [SiteOlt(f"OLT-{k + 1}", p.room, ports=ports, pon_class=p.pon_class,
                        connectors=0) for k in range(p.olts)]  # fmt: skip
    for i, odn in enumerate(p.odns):
        legs = {e.v: e.attrs for e in odn.graph.edges}
        sp = next(e.v for e in odn.graph.edges if e.u == odn.olt)
        if legs[sp]["length_m"]:
            raise PonError("to_site_pon draws splitters in the room, patched to their OLT "
                           "ports: plan with no feeder (feeder_m 0).")  # fmt: skip
        name = f"SP-{i + 1}"
        feed = f"OLT-{i // ports + 1}/{i % ports + 1}"
        pon.splitters.append(Splitter(name, p.room, feed, (), split=f"1:{p.split}",
                                      attenuator_db=p.pads_db[i]))  # fmt: skip
        for ont in sorted((e.v for e in odn.graph.edges if e.u == sp),
                          key=lambda n: legs[n]["port"]):  # fmt: skip
            port = legs[ont]["port"] + 1
            o = next(q for q in p.onts if q.name == ont)
            cables: tuple[str, ...] = ()
            if o.space != p.room:
                site.cables.append(Placement.from_length(f"F-{o.name}", cable, p.room, o.space,
                                                         o.fiber_m))  # fmt: skip
                cables = (f"F-{o.name}",)
            pon.onts.append(Ont(o.name, o.space, f"{name}/{port}", cables, connectors=0))
    return site, pon
