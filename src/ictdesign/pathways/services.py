"""Everything that runs over or under a row of cabinets: trays, busways, DC busbars and coolant
pipes.

Where each one goes is the design's to say. A ``RowService`` names what runs over a row, how far
behind the cabinets' front it is and how high, and ``over_row`` puts it there. Trays become
pathways of the layout, as any tray is; the rest become its ``service_runs``:

>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> row = RackGroup("row-1", "Row 1")
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [PlacedRack(Rack(cabinet, name=f"A{n}"), 1000 + 600 * n, 1000, "south", row)
...          for n in range(1, 5)]
>>> lay = Layout(Floor("Hall", rect(0, 0, 6000, 4000), ceiling_mm=4500), racks=racks)
>>> lay = over_row(lay, "Row 1", [
...     RowService("telecom-tray", 300, 3000, "generic:ladder-12x4"),
...     RowService("dc-busbar", 600, 2600),
...     RowService("coolant-supply", 800, 2600, "dn100"),
...     RowService("coolant-return", 980, 2600, "dn100")])
>>> [w.name for w in lay.pathways], [r.name for r in lay.service_runs]
(['Row 1 telecom tray'], ['Row 1 DC busbar', 'Row 1 coolant supply', 'Row 1 coolant return'])
>>> pipe = lay.service_runs[1]
>>> pipe.width_mm, pipe.kg_per_m, pipe.points
(114.3, 17.9, ((1500.0, 1270.0), (4100.0, 1270.0)))

``check_services`` finds services that run into each other or are too close to work on, and
pipes over electrical or telecom ones with no drip pan:

>>> check_services(lay)
[]

Each one weighs what its run says, a pipe full of coolant, and ``pathways.trapezes`` hangs them with
the trays, or racking holds them:

>>> from ictdesign.pathways.trapezes import trapezes
>>> [[h.pathway for h in t.holds] for t in trapezes(lay, share=True)][2]
['Row 1 DC busbar', 'Row 1 coolant supply', 'Row 1 coolant return']

On a raised floor, a service with an elevation below 0 runs under the row instead
(``pathways.underfloor.services_between_posts`` keeps it off the pedestals).

``pathways.connections`` joins each one to the cabinets under or over it. Sizes are in
``data/row_services.toml`` and ``data/busway.toml``; the DC busbar's is a stand-in, since no
data sheet with sizes for one was found.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import combinations
from typing import TYPE_CHECKING

from ..data import LENGTH_MM, WEIGHT_KG_PER_M, by_slug, required
from ..errors import ICTDesignError, pick
from ..geometry.plan import Point, boxes_overlap, grow_box
from ..precision import fmt
from ..problems import Problem

if TYPE_CHECKING:
    from ..geometry.plan import Box
    from ..spaces.floor import Layout, Pathway, PlacedRack

__all__ = ["SERVICES", "ServiceError", "RowService", "ServiceRun", "service_rule", "run_of",
           "over_row", "as_pathways", "service_parts", "check_services"]  # fmt: skip

SERVICES = {"telecom-tray": "telecom", "power-tray": "power", "ac-busway": "power",
            "dc-busbar": "power", "coolant-supply": "coolant",
            "coolant-return": "coolant"}  # fmt: skip
"""Each kind of service over a row, and what it carries: telecom, power or coolant."""

_NAMES = {"dc-busbar": "DC busbar", "ac-busway": "AC busway"}
_USUAL = {"telecom-tray": "generic:ladder-24x4", "power-tray": "generic:ladder-12x4",
          "ac-busway": "track-400a", "dc-busbar": "dc-busbar", "coolant-supply": "dn100",
          "coolant-return": "dn100"}  # fmt: skip


class ServiceError(ICTDesignError):
    """A service that can't be placed as it is given."""


@cache
def service_rule(slug: str) -> float:
    """A number of ``data/row_services.toml``, by its slug."""
    return float(pick(by_slug("row_services", "rule"), slug, "row service rule")["value"])


@dataclass(frozen=True, slots=True)
class RowService:
    """One service over a row: its ``kind`` (``SERVICES``), how far its center is behind the
    front of the cabinets (``back_mm``, less than 0 for in front of them), the height of its
    underside above the floor, below 0 for one under a raised floor, and its ``size``: a
    tray's product, or a slug of ``data/busway.toml`` or ``data/row_services.toml``; "" for a
    usual one. ``name`` is its name, by default the row's and what it is. ``drip_pan`` says that a
    pipe has one."""

    kind: str
    back_mm: float
    elevation_mm: float
    size: str = ""
    name: str = ""
    drip_pan: bool = False

    def __post_init__(self) -> None:
        if self.kind not in SERVICES:
            raise ServiceError(f"No service is called {self.kind!r}: one of {', '.join(SERVICES)}.")


@dataclass(frozen=True, slots=True)
class ServiceRun:
    """A busway, busbar or pipe, overhead or under a raised floor: its centerline in plan, along x
    or y, the height of its underside, and its size across, up and per meter, full of coolant for a
    pipe."""

    name: str
    kind: str
    points: tuple[Point, Point]
    elevation_mm: float
    width_mm: float
    height_mm: float
    kg_per_m: float
    size: str = ""
    wall_mm: float = 0.0  # of a pipe
    drip_pan: bool = False

    def __post_init__(self) -> None:
        (ax, ay), (bx, by) = self.points
        if (ax == bx) == (ay == by):
            raise ServiceError(f"{self.name}: it runs straight, along x or y.")
        if self.kind not in SERVICES or self.kind.endswith("tray"):
            raise ServiceError(f"{self.name}: {self.kind!r} is not a busway, a busbar or a pipe.")
        if min(self.width_mm, self.height_mm) <= 0 or self.kg_per_m < 0:
            raise ServiceError(f"{self.name}: give its size, and a weight of 0 or more.")

    @property
    def service(self) -> str:
        """What it carries: power or coolant."""
        return SERVICES[self.kind]

    @property
    def box_mm(self) -> Box:
        """The box it covers in plan."""
        (ax, ay), (bx, by) = self.points
        h = self.width_mm / 2
        if ay == by:
            return min(ax, bx), ay - h, max(ax, bx), ay + h
        return ax - h, min(ay, by), ax + h, max(ay, by)


def run_of(name: str, s: RowService, points: tuple[Point, Point]) -> ServiceRun:
    """A busway, a busbar or a pipe of a ``RowService``'s size and height, between two points.

    Parameters
    ----------
    name
        Its name.
    s
        What it is. Its ``back_mm`` isn't used.
    points
        Its ends.

    Returns
    -------
    ServiceRun
        The run, with its size and weight.

    Raises
    ------
    ServiceError
        There is no such size.
    """
    size = s.size or _USUAL[s.kind]
    table = {"ac-busway": ("busway", "busway"), "dc-busbar": ("row_services", "busbar")}.get(
        s.kind, ("row_services", "pipe"))  # fmt: skip
    known = by_slug(*table)
    if size not in known:
        raise ServiceError(f"{name}: no size {size!r}; one of {', '.join(known)}.")
    row = known[size]
    if table[1] != "pipe":
        return ServiceRun(name, s.kind, points, s.elevation_mm,
                          round(required(row, "width", LENGTH_MM), 1),
                          round(required(row, "height", LENGTH_MM), 1),
                          round(required(row, "weight", WEIGHT_KG_PER_M), 1), size)  # fmt: skip
    od, wall = required(row, "od", LENGTH_MM), required(row, "wall", LENGTH_MM)
    bore_m2 = math.pi / 4 * ((od - 2 * wall) / 1000) ** 2
    steel_m2 = math.pi / 4 * (od / 1000) ** 2 - bore_m2
    kg = steel_m2 * service_rule("steel-kg-m3") + bore_m2 * service_rule("coolant-kg-m3")
    return ServiceRun(name, s.kind, points, s.elevation_mm, round(od, 1), round(od, 1),
                      round(kg, 1), size, round(wall, 2), s.drip_pan)  # fmt: skip


def _row(layout: Layout, row: str) -> list[PlacedRack]:
    racks = [p for p in layout.racks if p.group and row in (p.group.name, p.group.slug)]
    if not racks:
        raise ServiceError(f"The layout has no row named {row!r}.")
    if len({p.facing for p in racks}) > 1:
        raise ServiceError(f"The cabinets of {row} do not all face the same way.")
    return racks


def over_row(layout: Layout, row: str, services: Sequence[RowService], *,
             past_mm: float = 100.0) -> Layout:  # fmt: skip
    """The layout with these services over one row of cabinets.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    row
        The row, by its rack group's name.
    services
        What runs over it, and where.
    past_mm
        How far each reaches past the row's ends.

    Returns
    -------
    Layout
        A copy with them: trays in its ``pathways``, the rest in its ``service_runs``.

    Raises
    ------
    ServiceError
        No such row, a size nobody knows, or a name that is taken.
    """
    from ..spaces.floor import Pathway

    racks = _row(layout, row)
    boxes = [p.box_mm for p in racks]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    facing = racks[0].facing
    ways, runs = [], []
    taken = {w.name for w in layout.pathways} | {r.name for r in layout.service_runs}
    for s in services:
        name = s.name or f"{row} {_NAMES.get(s.kind, s.kind.replace('-', ' '))}"
        if name in taken:
            raise ServiceError(f"The layout already has {name!r}: give this one a name.")
        taken.add(name)
        if facing in ("south", "north"):
            y = y1 - s.back_mm if facing == "south" else y0 + s.back_mm
            ends = (x0 - past_mm, y), (x1 + past_mm, y)
        else:
            x = x1 - s.back_mm if facing == "east" else x0 + s.back_mm
            ends = (x, y0 - past_mm), (x, y1 + past_mm)
        if s.kind.endswith("tray"):
            ways.append(
                Pathway(
                    name,
                    ends,
                    product=s.size or _USUAL[s.kind],
                    kind="overhead" if s.elevation_mm >= 0 else "underfloor",
                    elevation_mm=s.elevation_mm,
                    service=SERVICES[s.kind],
                )
            )
        else:
            runs.append(run_of(name, s, ends))
    return replace(layout, pathways=[*layout.pathways, *ways],
                   service_runs=[*layout.service_runs, *runs])  # fmt: skip


def as_pathways(layout: Layout) -> list[Pathway]:
    """A layout's ``service_runs`` as pathways, for working out what holds them: each has the
    product ``pathways.components.product`` knows its size and weight by.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Pathway]
        One for each run, of the same name. They are not to be drawn or bought as pathways.
    """
    from ..spaces.floor import Pathway

    catalog = {"ac-busway": "busway", "dc-busbar": "busbar"}
    return [Pathway(r.name, r.points, r.width_mm, r.elevation_mm,
                    "overhead" if r.elevation_mm >= 0 else "underfloor", service=r.service,
                    product=f"{catalog.get(r.kind, 'pipe')}:{r.size or _USUAL[r.kind]}",
                    depth_mm=r.height_mm) for r in layout.service_runs]  # fmt: skip


def service_parts(layout: Layout) -> list[tuple[float, str, str, str, str]]:
    """What a layout's ``service_runs`` take, and the hoses and whips that join its services to
    their cabinets, as lines of a bill of materials.

    Bundles of cables aren't parts: their cables are counted with the cabling. Fittings, valves and
    joints aren't counted.

    Parameters
    ----------
    layout
        The layout, after ``pathways.connections.connect`` when its hoses and whips are to be
        counted.

    Returns
    -------
    list[tuple[float, str, str, str, str]]
        Quantity, unit, part, name and level, as ``parts.assembly.bom`` gives them.
    """
    length: dict[tuple[str, str], float] = {}
    for w in as_pathways(layout):
        length[w.product, w.name] = math.dist(*w.points) / 1000
    out: list[tuple[float, str, str, str, str]] = []
    for product in dict.fromkeys(k for k, _ in length):
        catalog, _, slug = product.partition(":")
        table = ("busway", "busway") if catalog == "busway" else ("row_services", catalog)
        name = by_slug(*table)[slug]["name"]
        m = sum(v for (k, _), v in length.items() if k == product)
        out.append((round(m, 3), "m", product, name, "element"))
    joins: dict[tuple[str, float, bool], list[float]] = {}
    for c in layout.connections:
        if c.service != "telecom":
            joins.setdefault((c.service, c.od_mm, c.points[0][2] < 0), []).append(c.length_mm)
    for (service, od, below), each in sorted(joins.items()):
        what = "Coolant hose" if service == "coolant" else "Power whip"
        size = fmt(od, "od_mm", places=0)
        long = fmt(max(each) / 1000, "length_m", places=1)
        slug = f"generic:{what.lower().replace(' ', '-')}-{od:.0f}{'-underfloor' * below}"
        out.append((len(each), "each", slug, f"{what} to a cabinet, {size} outside, up to {long} "
                    f"{'under the floor' if below else 'overhead'}",
                    "accessory"))  # fmt: skip
    return out


def _apart(a: Box, b: Box, up: float) -> float:
    """The gap between two boxes, ``up`` apart in height."""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy, max(up, 0.0))


def check_services(layout: Layout, *, gap_mm: float | None = None) -> list[Problem]:
    """Services that run into each other, into cabinets or the ceiling, or are too close to work
    on, and pipes over power or telecom.

    Parameters
    ----------
    layout
        The layout.
    gap_mm
        The least gap between two services side by side or one above another; by default the
        ``service-gap-mm`` of ``data/row_services.toml``.

    Returns
    -------
    list[Problem]
        ``service-clash`` errors, and ``service-gap`` and ``pipe-above`` warnings.
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name
    from .components import components

    gap = service_rule("service-gap-mm") if gap_mm is None else gap_mm
    out: list[Problem] = []
    if not layout.service_runs:
        return out
    carriers = {c.pathway: c for c in components(layout) if c.kind == "segment"}
    things: list[tuple[str, str, list[Box], float, float, ServiceRun | None]] = [
             (r.name, r.service, [r.box_mm], r.elevation_mm, r.elevation_mm + r.height_mm, r)
              for r in layout.service_runs]  # fmt: skip
    for w in layout.pathways:
        if w.kind in ("overhead", "underfloor"):
            c = carriers.get(w.name)
            wide, deep = (c.width_mm, c.depth_mm) if c else (w.width_mm, w.depth_mm)
            boxes = replace(w, width_mm=wide).boxes()
            things.append((w.name, w.service, boxes, w.elevation_mm, w.elevation_mm + deep, None))
    for a, b in combinations(things, 2):
        if a[5] is None and b[5] is None:
            continue  # two trays: ``pathways.components`` checks those
        beside = any(boxes_overlap(p, q) for p in a[2] for q in b[2])
        if beside and a[3] < b[4] and b[3] < a[4]:
            out.append(Problem("service-clash", f"{a[0]} runs into {b[0]}.", (a[0], b[0])))
            continue
        near = any(boxes_overlap(grow_box(p, gap - 0.01), q) for p in a[2] for q in b[2])
        if near and a[3] - gap < b[4] - 0.01 and b[3] - gap < a[4] - 0.01:
            up = max(a[3] - b[4], b[3] - a[4])
            there = min(_apart(p, q, up) for p in a[2] for q in b[2])
            out.append(Problem("service-gap", f"{a[0]} is {fmt(there, 'gap_mm', places=0)} from "
                               f"{b[0]}; keep {fmt(gap, 'gap_mm', places=0)}.",
                               (a[0], b[0]), "warning"))  # fmt: skip
        for over, low in ((a, b), (b, a)):
            if (beside and over[1] == "coolant" and low[1] != "coolant" and over[3] >= low[4]
                    and over[5] is not None and not over[5].drip_pan):  # fmt: skip
                out.append(Problem("pipe-above", f"{over[0]} runs over {low[0]} with no drip pan.",
                                   (over[0], low[0]), "warning"))  # fmt: skip
    for run in layout.service_runs:
        name, bottom = run.name, run.elevation_mm
        high = bottom + run.height_mm
        if high > layout.floor.ceiling_mm:
            out.append(Problem("service-clash", f"{name} reaches {high:g} mm, over the ceiling at "
                               f"{layout.floor.ceiling_mm:g} mm.", (name,)))  # fmt: skip
        for p in layout.racks:
            if high > 0 and top_mm(p) > bottom and boxes_overlap(run.box_mm, p.box_mm):
                rack = rack_name(layout, p)
                out.append(Problem("service-clash", f"{name} runs into {rack}.", (name, rack)))
    return out
