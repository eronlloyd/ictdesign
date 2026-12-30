"""Fiber distribution hub (FDH) and splitter cabinets: what a cabinet holds and its front
elevation.

An FDH is where a PON's feeder fibers meet its splitters and the splitter outputs are
patched to the distribution fibers. ``fdh`` fills a cabinet type of ``data/pon.toml`` (feeder
ports, splitter module slots, distribution ports and parking ports) with the splitters an
``Odn`` puts at one site: one module per splitter, one feeder port per input, one
distribution port per output that serves a leg, and a parking port for each output left
spare. ``check`` says what does not fit, and ``elevation`` draws the cabinet's front with
its fields: the feeder panel, the splitter modules in their slots, the distribution ports
and the parking lot, each port colored by what is on it.

>>> from ictdesign.network.pon import cascaded
>>> odn = cascaded([8, 4], 3000, distribution_m=[600], onts=26)
>>> hub = fdh(odn, "S1-1", fdh_type="fdh-144")
>>> [(m.name, m.split, m.used) for m in hub.modules]
[('s1-1', '1:8', 8)]
>>> hub.feeder_used, hub.distribution_used, hub.parked, check(hub)
(1, 8, 0, [])

The last terminal serves two ONTs, so two of its four outputs wait in the parking lot:

>>> last = fdh(odn, "S2-7")
>>> last.distribution_used, last.parked
(2, 2)

A cabinet of 1:32 modules fed straight from the OLT, one module per OLT port:

>>> from ictdesign.network.pon import Odn
>>> ports = [Odn(f"olt-1/{i}", site="CO") for i in range(1, 11)]
>>> for i, port in enumerate(ports, 1):
...     _ = port.splitter(f"sp-{i}", port.olt, split="1:32", length_m=4000, kind="fdh",
...                       site="FDH 7")
>>> for p in check(fdh(ports, "FDH 7")):
...     print(p)
error (slots): FDH 7 holds 10 splitter modules; its fdh-288 cabinet has 9 slots.
warning (parking): FDH 7 holds 320 spare outputs to park; its fdh-288 cabinet has 64 parking ports.
>>> d = elevation(fdh(ports, "FDH 7", fdh_type="fdh-432"))
>>> d.title
'FDH 7 · FDH cabinet, 432 distribution ports'
"""

import math
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from functools import cache

from ...data import rows
from ...draw import INK, MUTED, Drawing, Rect, Style, Text, standard_layers, truncate
from ...problems import Problem as BaseProblem
from .classes import PonError
from .odn import Odn

__all__ = [
    "KINDS",
    "Fdh",
    "FdhType",
    "Module",
    "Problem",
    "check",
    "elevation",
    "fdh",
    "fdh_type",
    "fdh_types",
]

KINDS = ("slots", "feeder", "distribution", "parking")

COLUMNS = 24  # ports per row on the elevation
CELL_MM = 6.0
_PORT_MM = 4.6
PAD_MM = 6.0
_HEAD_MM = 7.0
_SLOT_MM = 9.0
_MODULE_H_MM = 34.0
_USED, SPARE, _PARKED = "#1c7ed6", "#ffffff", "#f08c00"


@dataclass(frozen=True, slots=True)
class FdhType:
    """An FDH cabinet type of ``data/pon.toml``: its feeder ports, splitter module slots,
    distribution and parking ports, and its outside size."""

    slug: str
    name: str
    feeder_ports: int
    splitter_slots: int
    distribution_ports: int
    parking_ports: int
    width_mm: float
    height_mm: float
    source: str


@cache
def _types() -> dict[str, FdhType]:
    return {r["slug"]: FdhType(**r) for r in rows("pon", "fdh")}


def fdh_types() -> tuple[FdhType, ...]:
    """Every FDH cabinet type.

    Returns
    -------
    tuple[FdhType, ...]
        The types, smallest first.
    """
    return tuple(_types().values())


def _lookup(slug: str) -> FdhType:
    found = _types().get(slug)
    if found is None:
        raise PonError(f"Unknown FDH type {slug!r}; one of {', '.join(_types())}.")
    return found


def fdh_type(slug: str = "fdh-288") -> FdhType:
    """An FDH cabinet type by slug: ``fdh-144``, ``fdh-288``, ``fdh-432``.

    Parameters
    ----------
    slug
        The type's slug.

    Returns
    -------
    FdhType
        The type.

    >>> fdh_type("fdh-144").splitter_slots
    5
    """
    return _lookup(slug)


@dataclass(frozen=True, slots=True)
class Module:
    """One splitter module in a slot: the splitter's ``name``, its ``split`` (``1:32``, or
    the ratios of a tap), its inputs and outputs, and how many outputs serve a leg
    (``used``)."""

    name: str
    split: str
    inputs: int
    outputs: int
    used: int

    @property
    def spare(self) -> int:
        """Outputs with nothing on them, parked."""
        return self.outputs - self.used


@dataclass(frozen=True, slots=True)
class Fdh:
    """A cabinet at one site: its ``name``, ``type`` and splitter ``modules``, in slot
    order."""

    name: str
    type: FdhType
    modules: tuple[Module, ...]

    @property
    def feeder_used(self) -> int:
        """Feeder ports in use: one per splitter input."""
        return sum(m.inputs for m in self.modules)

    @property
    def distribution_used(self) -> int:
        """Distribution ports in use: one per splitter output that serves a leg."""
        return sum(m.used for m in self.modules)

    @property
    def parked(self) -> int:
        """Spare splitter outputs, each waiting in a parking port."""
        return sum(m.spare for m in self.modules)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """What does not fit a cabinet: its ``kind`` (one of ``KINDS``) and a ``message``."""


def fdh(odns: Odn | Iterable[Odn], site: str, *, fdh_type: str = "fdh-288",
        name: str = "") -> Fdh:  # fmt: skip
    """The cabinet at ``site``: a module for each splitter whose ``site`` is ``site`` (or whose
    name is, when no splitter names that site), across one ODN or several (one per OLT port,
    as a cabinet of 1:32 modules on many ports has), in the order they were added.

    Parameters
    ----------
    odns
        The ODN, or the ODNs of the OLT ports the cabinet serves.
    site
        The site, as the splitters name it.
    fdh_type
        The cabinet type (``fdh_types``).
    name
        The cabinet's name; ``site`` by default.

    Returns
    -------
    Fdh
        The cabinet.
    """
    kind = _lookup(fdh_type)
    graphs = [odns.graph] if isinstance(odns, Odn) else [o.graph for o in odns]
    modules = []
    for g in graphs:
        splitters = [n for n, a in g.nodes.items() if a.get("role") == "splitter"]
        here: list[Hashable] = [n for n in splitters if g.nodes[n].get("site") == site]
        if not here and site in g.nodes and g.nodes[site].get("role") == "splitter":
            here = [site]
        children: dict[Hashable, int] = {}
        for e in g.edges:
            children[e.u] = children.get(e.u, 0) + 1
        for n in here:
            a = g.nodes[n]
            if "ratios" in a:
                inputs, outputs = 1, len(a["ratios"])
            else:
                inputs, outputs = (int(x) for x in str(a["split"]).split(":"))
            modules.append(Module(str(n), str(a.get("label") or a.get("split", "")), inputs,
                                  outputs, children.get(n, 0)))  # fmt: skip
    if not modules:
        raise PonError(f"No splitter of the ODN stands at {site!r}.")
    return Fdh(name or site, kind, tuple(modules))


def check(cabinet: Fdh) -> list[Problem]:
    """What does not fit the cabinet: more modules than slots, or more feeder or
    distribution ports than it has (errors), or more spare outputs than parking ports (a
    warning: the spares can wait coiled until homes connect).

    Parameters
    ----------
    cabinet
        The cabinet.

    Returns
    -------
    list[Problem]
        The problems, empty when it all fits.
    """
    t, out = cabinet.type, []
    for kind, need, have, what in (
        ("slots", len(cabinet.modules), t.splitter_slots, "splitter modules"),
        ("feeder", cabinet.feeder_used, t.feeder_ports, "feeder fibers"),
        ("distribution", cabinet.distribution_used, t.distribution_ports, "distribution legs"),
        ("parking", cabinet.parked, t.parking_ports, "spare outputs to park"),
    ):
        if need > have:
            unit = {"slots": "slots"}.get(kind, f"{kind} ports")
            out.append(Problem(kind, f"{cabinet.name} holds {need} {what}; its {t.slug} cabinet "
                               f"has {have} {unit}.", (cabinet.name,),
                               "warning" if kind == "parking" else "error",
                               source=t.source))  # fmt: skip
    return out


def _grid(d: Drawing, top: float, ports: int, fills: list[tuple[str, str]], x0: float) -> float:
    """A field of ``ports`` port cells, ``COLUMNS`` to a row, each with its style and tip;
    returns the y below it."""
    rows_ = max(1, math.ceil(ports / COLUMNS))
    for k in range(ports):
        r, c = divmod(k, COLUMNS)
        style, tip = fills[k] if k < len(fills) else ("port-spare", f"Port {k + 1}: spare")
        x = x0 + c * CELL_MM + (CELL_MM - _PORT_MM) / 2
        y = top + r * CELL_MM + (CELL_MM - _PORT_MM) / 2
        d.add(Rect(x, y, _PORT_MM, _PORT_MM, style=style, title=tip))
    return top + rows_ * CELL_MM


def elevation(cabinet: Fdh) -> Drawing:
    """The cabinet's front elevation, doors open, as a schematic in mm (the port pitch is
    drawn for legibility, not to scale; the cabinet's outside size is in the title block).
    From the top: the feeder panel, one port per feeder fiber in use; the splitter modules in
    their slots, empty slots dashed; the distribution ports, filled in module order with the
    outputs that serve a leg; and the parking lot with the spare outputs. Each port's
    tooltip says what is on it.

    Parameters
    ----------
    cabinet
        The cabinet.

    Returns
    -------
    Drawing
        The elevation, in mm.
    """
    t = cabinet.type
    inner = COLUMNS * CELL_MM
    width = inner + 2 * PAD_MM
    styles = {
        "cabinet": Style(layer="equipment", fill="#f4f3ef", stroke=INK, width=0.5),
        "field": Style(layer="equipment", fill="#ffffff", stroke=MUTED, width=0.3),
        "head": Style(layer="equipment/labels", color=INK),
        "note": Style(layer="notes", color=MUTED),
        "port-used": Style(layer="equipment", fill=_USED, stroke="#1864ab", width=0.25),
        "port-spare": Style(layer="equipment", fill=SPARE, stroke=MUTED, width=0.25),
        "port-parked": Style(layer="equipment", fill=_PARKED, stroke="#d9480f", width=0.25),
        "module": Style(layer="equipment", fill="#dbe9f8", stroke="#1864ab", width=0.35),
        "slot-empty": Style(
            layer="equipment", fill="#efeeea", stroke="#b5b4ad", width=0.3, dash=True
        ),  # fmt: skip
        "module-label": Style(layer="equipment/labels", color=INK),
        "legend": Style(layer="notes", color=INK),
    }
    title = f"{cabinet.name} · {t.name}"
    d = Drawing(view=(-2, -2, width + 4, 10), units="mm", stroke=0.3, font=2.4, title=title,
                desc=(f"{len(cabinet.modules)} of {t.splitter_slots} splitter slots, "
                      f"{cabinet.feeder_used} of {t.feeder_ports} feeder ports, "
                      f"{cabinet.distribution_used} of {t.distribution_ports} distribution "
                      f"ports and {cabinet.parked} of {t.parking_ports} parking ports used."),
                styles=styles, layers=standard_layers())  # fmt: skip
    y = _HEAD_MM + 2

    def header(text: str, note: str = "") -> None:
        nonlocal y
        d.add(Text(PAD_MM, y + 3.2, text, 2.6, anchor="start", style="head"))
        if note:
            d.add(Text(width - PAD_MM, y + 3.2, note, 2.2, anchor="end", style="note"))
        y += _HEAD_MM

    # Feeder panel.
    header("Feeder", f"{cabinet.feeder_used} of {t.feeder_ports} in use")
    feeds: list[tuple[str, str]] = []
    for m in cabinet.modules:
        for k in range(1, m.inputs + 1):
            port = "in" if m.inputs == 1 else f"in {k}"
            feeds.append(("port-used", f"Feeder {len(feeds) + 1}: {m.name} {port}"))
    y = _grid(d, y, t.feeder_ports, feeds, PAD_MM) + PAD_MM / 2

    # Splitter modules.
    header("Splitter modules", f"{len(cabinet.modules)} of {t.splitter_slots} slots")
    pitch = min(inner / max(t.splitter_slots, 1), 2 * _SLOT_MM)
    for s in range(max(t.splitter_slots, len(cabinet.modules))):
        x = PAD_MM + s * pitch
        if s < len(cabinet.modules):
            m = cabinet.modules[s]
            d.add(Rect(x + 0.5, y, pitch - 1, _MODULE_H_MM, style="module",
                       title=f"Slot {s + 1}: {m.name}, {m.split}, {m.used} of {m.outputs} "
                       "outputs in use"))  # fmt: skip
            for i, line in enumerate((m.split, truncate(m.name, 1.8, pitch - 2),
                                      f"{m.used}/{m.outputs}")):  # fmt: skip
                d.add(Text(x + pitch / 2, y + 5 + 4 * i, line, 1.8, style="module-label"))
        else:
            d.add(Rect(x + 0.5, y, pitch - 1, _MODULE_H_MM, style="slot-empty",
                       title=f"Slot {s + 1}: empty"))  # fmt: skip
        d.add(Text(x + pitch / 2, y + _MODULE_H_MM + 3, str(s + 1), 1.8, style="note"))
    y += _MODULE_H_MM + 5 + PAD_MM / 2

    # Distribution ports and the parking lot.
    header("Distribution", f"{cabinet.distribution_used} of {t.distribution_ports} in use")
    dist: list[tuple[str, str]] = []
    park: list[tuple[str, str]] = []
    for m in cabinet.modules:
        for k in range(1, m.outputs + 1):
            if k <= m.used:
                dist.append(("port-used", f"Distribution {len(dist) + 1}: {m.name} out {k}"))
            else:
                park.append(("port-parked", f"Parking {len(park) + 1}: {m.name} out {k}"))
    y = _grid(d, y, t.distribution_ports, dist, PAD_MM) + PAD_MM / 2
    header("Parking", f"{cabinet.parked} of {t.parking_ports} in use")
    y = _grid(d, y, t.parking_ports, park, PAD_MM) + PAD_MM / 2

    # Legend.
    for i, (style, text) in enumerate((("port-used", "in use"), ("port-parked", "parked"),
                                       ("port-spare", "spare"))):  # fmt: skip
        x = PAD_MM + i * 32
        d.add(Rect(x, y, _PORT_MM, _PORT_MM, style=style))
        d.add(Text(x + _PORT_MM + 1.5, y + _PORT_MM / 2, text, 2.2, anchor="start",
                   style="legend"))  # fmt: skip
    y += _PORT_MM + PAD_MM / 2
    d.add(Text(width - PAD_MM, y, f"Cabinet {t.width_mm:g} × {t.height_mm:g} mm; ports not to "
               "scale", 2.0, anchor="end", style="note"))  # fmt: skip
    y += 3

    # The cabinet and the title, under everything else.
    body = [
        Rect(0, 0, width, y, style="cabinet"),
        Rect(0, 0, width, _HEAD_MM, style="field"),
        Text(width / 2, _HEAD_MM / 2, truncate(title, 2.6, width - 4), 2.6, style="head"),
    ]
    d.items[:0] = body
    d.view = (-2, -2, width + 4, y + 4)
    return d
