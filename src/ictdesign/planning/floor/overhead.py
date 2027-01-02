"""What hangs over a planned hall's rows and aisles, cut through and drawn to scale (#980).

``over_floor`` lists everything over a layout's floor with its heights: trays, busways, busbars and
pipes, the trapezes, wall arms or racking that hold them, closed aisles' roofs, lights, sprinklers,
ducts and beams. Three things are made from that one list:

* ``clear_heights``: what is lowest over each row, each aisle and the rest of the floor, and the
  room left under it;
* ``check_overhead``: what runs into what, and what leaves too little room. It says all that the
  layout's own checks do (``spaces.hall.check_heights``, ``pathways.services.check_services``,
  ``pathways.clashes.check_crossings``, ``pathways.racking.in_the_way``) and tests the pairs that
  none of them does, such as a pipe against a light or a tray's rods against the busway over it;
* ``overhead_section``: a cut across a row and its neighbors, with a number on each thing, the clear
  heights as dimensions, and the names, sizes and heights in a table below.

What the cut goes through is drawn solid. What stands behind it, up to ``beyond_mm``, is drawn pale:
the next trapeze, the next light. ``spaces.hall.section`` draws a whole hall with less over it.

>>> from ictdesign.pathways.services import RowService, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> room = Layout(Floor("Hall", rect(0, 0, 6400, 4200), ceiling_mm=4000))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> _ = room.row([Rack(cabinet, name=f"A{n}") for n in range(1, 5)], (2000, 1500),
...              group=RackGroup("row-1", "Row 1"))
>>> room = over_row(room, "Row 1", [RowService("telecom-tray", 300, 2900),
...                                 RowService("coolant-supply", 740, 2500, "dn100")])
>>> for c in clear_heights(room):
...     print(c.place, c.kind, c.clear_mm, c.lowest)
Row 1 row 408.7 Trapeze under Row 1 coolant supply
Open floor floor 2408.7 Trapeze under Row 1 coolant supply
>>> check_overhead(room)
[]
>>> overhead_section(room).title
'Section A–A: over Row 1'
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise, takewhile
from typing import TYPE_CHECKING, Literal

from ...draw import (
    INK,
    MUTED,
    Circle,
    Dim,
    Drawing,
    Group,
    Layer,
    Line,
    Rect,
    Style,
    Text,
    scale,
    text_width,
    translate,
)
from ...draw.sheets import Column, Table
from ...draw.text import wrap
from ...geometry.plan import Box, bounding_box, box_covered, boxes_overlap, grow_box
from ...pathways.clashes import check_crossings
from ...pathways.components import Component, components, rods
from ...pathways.racking import in_the_way
from ...pathways.services import check_services
from ...pathways.trapezes import TrapezeParts, trapezes
from ...pathways.tray_supports import reach, supports
from ...precision import COINCIDENT_MM, fmt
from ...problems import Problem
from ...spaces.building_joints import JOINT_COLOR, sure_joints
from ...spaces.containment import closures
from ...spaces.hall import ElevationView, Heights, SectionLine, check_heights, top_mm
from ...supports.racking import POST_KIND, tube
from ...supports.strut import profile, rod
from .hang import DEVICE_MM, ROOF_MM
from .outline import outside
from .rules import RuleError

if TYPE_CHECKING:
    from ...spaces.floor import Layout, PlacedRack
    from ...spaces.raised_floor import RaisedFloor

__all__ = ["Clear", "Over", "check_overhead", "clear_heights", "over_floor", "overhead_section",
           "section_across"]  # fmt: skip

BEYOND_MM = 1800.0  # how far behind the cut a section looks: past the next support of most trays
MARGIN_MM = 300.0  # drawn past the outer cabinets
OPEN_MM = 1500.0  # drawn past a row with no row beside it
TEXT_MM = 80.0  # the lettering, at full size: 3.2 mm at 1:25
_DEVICE_HIGH_MM = 150.0  # how tall a camera or access point is drawn
_SIDE_BY_SIDE_MM = 150.0  # things this close, alike and at one height, get one number

RUNS = ("tray", "power", "coolant")  # what carries something along the hall
STEEL = ("post", "beam of racking")
FLOOR = ("door", "working-space", "reserved", POST_KIND)  # keepouts that are floor, not things
_HOLDS_UP = ("beam", "slab")  # what a rod may run up to or past
# over a tray, they keep hands out
_SHUTS_IN = ("power", "tap box", "coolant", "duct", "beam", "plumbing")

_LOOK = {"tray": ("#fff3d6", "#c27c00"), "power": ("#fbe3ea", "#a61e4d"),
         "coolant": ("#dcebfa", "#1c5aa3"), "riser": ("#dcebfa", "#1c5aa3"),
         "valve": ("#ffffff", "#1c5aa3"), "support": ("#c9ced6", "#4a5568"),
         "roof": ("#e3f0fb", "#1c5aa3"), "lighting": ("#fff9c4", "#b08800"),
         "sprinkler": ("#ffe3e3", "#e03131"), "duct": ("#e7f5ff", "#1c7ed6"),
         "device": ("#ebe4fb", "#6250d6"), "tap box": ("#f5c2cf", "#a61e4d")}  # fmt: skip
_OTHER = ("#dee2e6", "#495057")
_BAD = "#b42318"


# --- what is there --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Over:
    """One thing over the floor, or part of one: its ``name``, its ``kind``, its box in plan and
    the heights it fills. A trapeze's strut and rods are one each and ``hold`` the same pathways,
    and a riser or a valve ``holds`` the pipes it is between.
    ``kind`` is ``tray``, ``power`` (a power tray, busway or busbar), ``tap box``,
    ``coolant``, a ``riser`` or a ``valve`` on a pipe, ``support``,
    ``post`` or ``beam of racking``, ``roof`` (of a closed aisle), ``device`` (a camera or an
    access point), or the kind of a ``spaces.floor.Keepout``, such as ``lighting``."""

    name: str
    kind: str
    box_mm: Box
    low_mm: float
    high_mm: float
    holds: tuple[str, ...] = ()


def over_floor(layout: Layout) -> list[Over]:
    """Everything over a layout's floor, with the building's columns and what runs under a
    raised floor (below 0).

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Over]
        The things, pathways first. One that turns a corner is there once for each leg.
    """
    layout = layout.unstacked()
    ceiling = float(layout.floor.ceiling_mm)
    parts = components(layout)
    size = {c.pathway: (c.width_mm, c.depth_mm) for c in parts if c.kind == "segment"}
    out = []
    for w in layout.pathways:
        wide, deep = size.get(w.name, (w.width_mm, w.depth_mm))
        kind = "power" if w.service == "power" else "tray"
        out += [Over(w.name, kind, b, w.elevation_mm, w.elevation_mm + deep)
                for b in replace(w, width_mm=wide).boxes()]  # fmt: skip
    out += [Over(r.name, r.service, r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm)
            for r in layout.service_runs]  # fmt: skip
    out += [Over(b.name, "tap box", b.box_mm, b.elevation_mm, b.elevation_mm + b.height_mm)
            for b in layout.tap_boxes]  # fmt: skip
    out += [Over(f.name, f.kind, f.box_mm, f.elevation_mm, f.elevation_mm + f.height_mm,
                 (f.run, f.main)) for f in layout.service_fittings]  # fmt: skip
    for t in trapezes(layout, parts, share=True):
        holds = tuple(dict.fromkeys(h.pathway for h in t.holds))
        name = f"Trapeze under {_short(holds)}"
        for m in t.frame.members:
            line = t.at.point(*m.start), t.at.point(*m.end)
            box = grow_box(bounding_box(line), m.section.width_mm / 2)
            out.append(Over(name, "support", box, m.underside_mm, m.z_mm, holds))
        for h in t.frame.hangers:
            box = grow_box(bounding_box((t.at.point(h.x_mm, h.y_mm),)), rod(h.size).diameter_mm / 2)
            out.append(Over(name, "support", box, h.bottom_mm, h.top_mm, holds))
    out += _other_supports(parts)
    for r in layout.racking:
        half, side = tube(r.post).side_mm / 2, tube(r.beam).side_mm
        out += [Over(f"{r.name} posts", "post", grow_box((x, y, x, y), half), 0.0, r.levels_mm[-1])
                for x, y in r.posts]  # fmt: skip
        out += [Over(f"{r.name} beams", "beam of racking", grow_box(bounding_box((a, b)), side / 2),
                     z - side, z) for a, b, z in r.pieces]  # fmt: skip
    for c in closures(layout):
        if c.containment.roof:
            z = c.containment.top_mm(layout)
            out.append(Over(c.label, "roof", c.box_mm, z, z + ROOF_MM))
    for k in layout.floor.keepouts:
        if k.kind not in FLOOR and (not k.on_floor or k.kind == "column"):
            high = ceiling if k.z_max_mm is None else k.z_max_mm
            out.append(Over(k.name, k.kind, bounding_box(k.outline), k.z_min_mm, high))
    half = DEVICE_MM / 2
    out += [Over(d.tag, "device", grow_box((d.x_mm, d.y_mm, d.x_mm, d.y_mm), half), d.height_mm,
                 d.height_mm + _DEVICE_HIGH_MM) for d in layout.devices if d.height_mm]  # fmt: skip
    return out


def _other_supports(parts: Iterable[Component]) -> list[Over]:
    """Wall arms, with the braces under them, and center hangers with their one rod."""
    slugs = {s.slug: s.mount for s in supports()}
    deep = profile(TrapezeParts().profile).height_mm
    out = []
    for c in parts:
        if c.kind != "support" or c.mount not in slugs:
            continue
        (size, a, b), z, held = reach(c), c.points[1][2], (c.pathway,)
        what = {"wall": "Wall arm", "center": "Center hanger",
                "rope": "Strut on wire ropes"}.get(slugs[c.mount], "Bracket")  # fmt: skip
        name = f"{what} under {c.pathway}"
        arm = grow_box(bounding_box((a, b)), deep / 2)
        if slugs[c.mount] in ("runway", "cabinet", "roof"):  # between it and what it lies on
            out.append(Over(name, "support", arm, z, c.points[0][2], held))
            continue
        out.append(Over(name, "support", arm, z - max(deep, size.brace_mm), z, held))
        out += [Over(name, "support", grow_box((*at, *at), rod("1/2").diameter_mm / 2), z - deep,
                     c.points[0][2], held) for at in rods(c)]  # fmt: skip
    return out


def _short(names: Sequence[str]) -> str:
    """Several names as one, saying once what they begin with: ``Row 7 tray and busway A1 to D1``
    for a tray and four busways."""
    alike: dict[str, list[str]] = {}
    for n in names:
        start, _, last = n.rpartition(" ")
        alike.setdefault(start, []).append(last)
    out = [f"{start} {_ends(last)}".strip() for start, last in alike.items()]
    words = zip(*(n.split() for n in out), strict=False)
    same = len(" ".join(w[0] for w in takewhile(lambda w: len(set(w)) == 1, words)))
    return _listed([out[0], *(n[same:].strip() or n for n in out[1:])]) if out else ""


def _ends(names: Sequence[str]) -> str:
    return _listed(names) if len(names) < 4 else f"{names[0]} to {names[-1]}"


# --- clear heights --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Clear:
    """The room under the lowest thing over a ``place``. A ``row`` is measured from the top of each
    of its cabinets (``from_mm``), an ``aisle`` and the rest of the ``floor`` from the floor.
    ``lowest`` is the name of the lowest thing, at ``low_mm``."""

    place: str
    kind: Literal["row", "aisle", "floor"]
    from_mm: float
    low_mm: float
    lowest: str

    @property
    def clear_mm(self) -> float:
        """The room between the two; less than 0 when the thing is lower than a cabinet's top."""
        return round(self.low_mm - self.from_mm, 1)


def clear_heights(layout: Layout, over: Sequence[Over] | None = None) -> list[Clear]:
    """What is lowest over each row of cabinets, each aisle and the floor outside them, over their
    whole length.

    Parameters
    ----------
    layout
        The layout.
    over
        What is over its floor, when ``over_floor`` was called already.

    Returns
    -------
    list[Clear]
        One for each row, then each aisle, then the open floor. The ceiling counts where nothing
        hangs.
    """
    up = _hanging(over_floor(layout) if over is None else over)
    ceiling = Over("the ceiling", "slab", layout.floor.bounds, layout.floor.ceiling_mm,
                   layout.floor.ceiling_mm)  # fmt: skip

    def least(box: Box) -> Over:
        return next((o for o in up if boxes_overlap(o.box_mm, box)), ceiling)

    out = []
    for name, racks in _rows(layout).items():
        found = [Clear(name, "row", top_mm(p), o.low_mm, o.name)
                 for p in racks for o in [least(p.box_mm)]]  # fmt: skip
        out.append(min(found, key=lambda c: c.clear_mm))
    taken = [p.box_mm for p in layout.racks]
    for name, box, _ in _aisles(layout):
        o = least(box)
        out.append(Clear(name, "aisle", 0.0, o.low_mm, o.name))
        taken.append(box)
    o = next((o for o in up if not box_covered(o.box_mm, [
        b for b in taken if boxes_overlap(b, o.box_mm)])), ceiling)  # fmt: skip
    out.append(Clear("Open floor", "floor", 0.0, o.low_mm, o.name))
    return out


def _hanging(over: Iterable[Over]) -> list[Over]:
    """What is overhead, the lowest first."""
    return sorted((o for o in over if o.low_mm > 0), key=lambda o: (o.low_mm, o.name))


def _rows(layout: Layout) -> dict[str, list[PlacedRack]]:
    out = defaultdict(list)
    for p in layout.racks:
        if p.group:
            out[p.group.name].append(p)
    return dict(out)


def _aisles(layout: Layout) -> list[tuple[str, Box, str]]:
    """Each aisle's name, its box and its kind."""
    names = {p.group.slug: p.group.name for p in layout.racks if p.group}
    return [(f"{kind.capitalize()} aisle, {names[a]} to {names[b]}", box, kind)
            for a, b, kind, _, box in layout.aisles()]  # fmt: skip


# --- the check ------------------------------------------------------------------------------


def check_overhead(layout: Layout, over: Sequence[Over] | None = None) -> list[Problem]:
    """What over the floor runs into something else or leaves too little room.

    Parameters
    ----------
    layout
        The layout. Its ``heights`` say what room to keep; the usual when it has none.
    over
        What is over its floor, when ``over_floor`` was called already.

    Returns
    -------
    list[Problem]
        What the layout's own checks of heights, services, crossings and racking say, then
        ``overhead-clash`` for the pairs they leave out and ``tray-access`` where something over a
        tray is too close to reach its cables. A trapeze in the way is a warning, as it can hang
        elsewhere, or hold both. Cameras and access points are not tested, as their sizes are not
        known here.
    """
    over = over_floor(layout) if over is None else over
    layout = layout.unstacked()
    out: list[Problem] = [*check_heights(layout), *check_services(layout)]
    out += check_crossings(w for w in layout.pathways if w.kind == "overhead")
    for r in layout.racking:
        out += in_the_way(layout, r)
    said = [p.message for p in out]

    def told(*names: str) -> bool:
        return any(all(n in m for n in names) for m in said)

    things = [o for o in over if o.high_mm > 0]
    runs = [o for o in things if o.kind in RUNS]
    fixed = [o for o in things if o.kind not in (*RUNS, *STEEL, "support", "device")]
    pairs = dict.fromkeys((a.name, b.name) for a in runs for b in fixed
                          if a.name not in b.holds and _hits(a, b))  # fmt: skip
    out += [Problem("overhead-clash", f"{a} runs into {b}.", (a, b)) for a, b in pairs
            if not told(a, b)]  # fmt: skip
    solid = [*runs, *(o for o in fixed if o.kind not in _HOLDS_UP)]
    met: dict[str, dict[str, set[Box]]] = defaultdict(lambda: defaultdict(set))
    for s in things:
        if s.kind == "support":
            for o in solid:
                if o.name not in s.holds and _hits(s, o):
                    met[s.name][o.name].add(s.box_mm)
    for name, others in met.items():
        out.append(Problem("overhead-clash", f"{name} runs into {_listed(list(others))}. Hang it "
                           "elsewhere, or hold them from one.", (name, *others),
                           "warning"))  # fmt: skip
    keep = (layout.heights or Heights()).above_pathway_mm
    for tray in dict.fromkeys(o.name for o in runs if o.kind == "tray"):
        legs = [o for o in runs if o.name == tray]
        near = [(o.low_mm - t.high_mm, o.name) for o in things for t in legs
                if o.kind in _SHUTS_IN and o.low_mm >= t.high_mm - COINCIDENT_MM
                and boxes_overlap(o.box_mm, t.box_mm)]  # fmt: skip
        if near and min(near)[0] < keep - COINCIDENT_MM and not told(tray, min(near)[1]):
            gap, what = min(near)
            out.append(Problem("tray-access", f"{what} leaves {fmt(gap, 'length_mm', places=0)} "
                               f"over {tray}; keep {fmt(keep, 'length_mm', places=0)} to reach its "
                               "cables.", (what, tray), "warning"))  # fmt: skip
    return out


def _hits(a: Over, b: Over) -> bool:
    return (a.low_mm < b.high_mm - COINCIDENT_MM and b.low_mm < a.high_mm - COINCIDENT_MM
            and boxes_overlap(a.box_mm, b.box_mm))  # fmt: skip


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# --- where to cut ---------------------------------------------------------------------------


def section_across(layout: Layout, row: str = "", *, name: str = "A") -> SectionLine:
    """A cut straight across a row, through the middle of one of its cabinets, as far as the rows
    on both sides of it. No column stands in line with the cabinet, and cabinets of the rows across
    the aisles do, where there is one like that; of those it is the nearest to the row's middle.

    Parameters
    ----------
    layout
        The layout.
    row
        The row, by its rack group's name; the one with the most over it when left out.
    name
        The section's letter.

    Returns
    -------
    SectionLine
        The cut. ``spaces.floor.floor_plan(layout, sections=[line])`` marks it on the plan.

    Raises
    ------
    RuleError
        The layout has no rows, or none by that name.
    """
    rows, row = _rows(layout), _row(layout, row)
    racks = rows[row]
    along = 0 if racks[0].facing in ("north", "south") else 1
    across = 1 - along
    middle = _middle(_around(p.box_mm for p in racks), along)
    columns = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "column"]
    room, gone = layout.floor.bounds, outside(layout.floor.outline)
    names = {p.group.slug: p.group.name for p in layout.racks if p.group}
    beside = {names[n] for a, b, *_ in layout.aisles() for n in (a, b)
              if row in (names[a], names[b])} - {row}  # fmt: skip
    found = []
    for p in racks:
        at = _middle(p.box_mm, along)
        met = sorted((q for q in layout.racks if q.box_mm[along] < at < q.box_mm[along + 2]),
                     key=lambda q: q.box_mm[across])  # fmt: skip
        n = met.index(p)
        before, after = met[n - 1 : n] if n else [], met[n + 1 : n + 2]
        lo = before[0].box_mm[across] - MARGIN_MM if before else p.box_mm[across] - OPEN_MM
        hi = (after[0].box_mm[across + 2] + MARGIN_MM if after
              else p.box_mm[across + 2] + OPEN_MM)  # fmt: skip
        walls = [g for g in gone if g[along] < at < g[along + 2]]
        lo = max(
            [lo, room[across], *(g[across + 2] for g in walls if g[across] < p.box_mm[across])]
        )
        hi = min(
            [hi, room[across + 2], *(g[across] for g in walls if g[across] > p.box_mm[across])]
        )
        ends = lo, hi
        a, b = ((v, at) if along else (at, v) for v in ends)
        column = any(boxes_overlap(bounding_box((a, b)), c) for c in columns)
        missed = len(beside - {q.group.name for q in (*before, *after) if q.group})
        found.append((column, missed, abs(at - middle), SectionLine(name, a, b)))
    return min(found, key=lambda x: x[:3])[3]


def _row(layout: Layout, row: str) -> str:
    """The row asked for, or the one with the most over it: of those alike, one with an aisle on
    both sides, then the longest."""
    rows = _rows(layout)
    if not rows:
        raise RuleError("The layout has no rows of cabinets to cut across.")
    if row and row not in rows:
        raise RuleError(f"The layout has no row named {row!r}.")
    if row:
        return row
    up = [w.boxes() for w in layout.pathways if w.kind == "overhead"]
    up += [[r.box_mm] for r in layout.service_runs if r.elevation_mm >= 0]
    beside = [box for _, box, _ in _aisles(layout)]

    def worth(name: str) -> tuple[int, int, int]:
        b = _around(p.box_mm for p in rows[name])
        return (sum(any(boxes_overlap(leg, b) for leg in w) for w in up),
                sum(boxes_overlap(grow_box(b, 1), a) for a in beside), len(rows[name]))  # fmt: skip

    return max(rows, key=worth)


def _around(boxes: Iterable[Box]) -> Box:
    return bounding_box([(b[i], b[i + 1]) for b in boxes for i in (0, 2)])


def _middle(b: Box, axis: int) -> float:
    return (b[axis] + b[axis + 2]) / 2


# --- the drawing ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Seen:
    """Something in the view, from ``a`` to ``b`` across it: ``cut`` or behind the cut."""

    of: Over
    a: float
    b: float
    cut: bool

    @property
    def page(self) -> Box:
        return self.a, -self.of.high_mm, self.b, -self.of.low_mm


def _ahead(line: SectionLine, b: Box) -> tuple[float, float]:
    """How far behind the cut a box starts and ends; less than 0 is in front of it."""
    (px, py), (lx, ly) = line.start, line.look
    away = [(x - px) * lx + (y - py) * ly for x in (b[0], b[2]) for y in (b[1], b[3])]
    return min(away), max(away)


def _in_view(line: SectionLine, v: ElevationView, over: Sequence[Over], span: tuple[float, float],
             beyond_mm: float) -> list[_Seen]:  # fmt: skip
    """What the cut goes through, and the nearest of each thing behind it."""
    lo, hi = span
    near: dict[tuple[str, int, int, int], tuple[float, _Seen]] = {}
    held: dict[tuple[str, ...], float] = {}
    for o in over:
        a, b = v.span(o.box_mm)
        start, end = _ahead(line, o.box_mm)
        if b <= lo or a >= hi or end < 0 or start > beyond_mm:
            continue
        cut = start <= 0
        if o.kind in ("roof", "column") and not cut:
            continue  # the next aisle's roof and a far column say nothing about this row
        seen = _Seen(o, max(a, lo), min(b, hi), cut)
        key = (o.name if o.kind not in STEEL else o.kind, round(a), round(b), round(o.low_mm))
        if key not in near or start < near[key][0]:
            near[key] = start, seen
        if o.kind == "support":
            held[o.holds] = min(held.get(o.holds, math.inf), end)
    cuts = {s.of.name for _, s in near.values() if s.cut}
    out = []
    for start, s in near.values():
        if s.of.kind == "support" and _ahead(line, s.of.box_mm)[1] > held[s.of.holds] + 50:
            continue  # only the next trapeze of each tray
        if s.cut or s.of.name not in cuts:
            out.append((start, s))
    out.sort(key=lambda x: (not x[1].cut, x[0]))  # the cut first, then the nearest
    clear: list[_Seen] = []
    for _, s in out:
        if not any(o.of.kind in RUNS and not s.cut and _behind(s.page, o.page) for o in clear):
            clear.append(s)
    return clear[::-1]


def _behind(a: Box, b: Box) -> bool:
    """Whether a box in the view is wholly behind another."""
    return a[0] >= b[0] - 1 and a[1] >= b[1] - 1 and a[2] <= b[2] + 1 and a[3] <= b[3] + 1


def overhead_section(layout: Layout, line: SectionLine | None = None, *, row: str = "",
                     beyond_mm: float = BEYOND_MM, problems: bool = True, title: str = "",
                     floor: RaisedFloor | None = None) -> Drawing:  # fmt: skip
    """A cut across a row of cabinets and its neighbors, with all that hangs over them.

    Parameters
    ----------
    layout
        The layout.
    line
        Where to cut, and which way to look: from its start on the left to its end on the right.
        ``section_across(layout, row)`` when left out.
    row
        The row to cut across when there is no ``line``, by its rack group's name.
    beyond_mm
        How far behind the cut to look.
    problems
        Whether to run ``check_overhead``, outline what it names in red and list it.
    title
        The drawing's title.
    floor
        The raised floor, to draw its pedestals where they stand. The lines of the layout's tiles
        when left out, or a tile apart when it has none.

    Returns
    -------
    Drawing
        The section at full size, in mm, over a table of what it shows and one of clear heights.

    Raises
    ------
    RuleError
        There is no such row, or both a ``line`` and a ``row`` are given.
    """
    if line and row:
        raise RuleError("Give the line to cut along or the row to cut across, not both.")
    if line is None:
        row = _row(layout, row)
        line = section_across(layout, row)
    v = ElevationView(line.start, line.direction)
    lo, hi = sorted((v.u(line.start), v.u(line.end)))
    (x0, y0), (x1, y1) = line.start, line.end
    strip = min(x0, x1) - 1, min(y0, y1) - 1, max(x0, x1) + 1, max(y0, y1) + 1
    racks = sorted((p for p in layout.racks if boxes_overlap(p.box_mm, strip)),
                   key=lambda p: v.span(p.box_mm)[0])  # fmt: skip
    names = list(dict.fromkeys(p.group.name for p in racks if p.group))
    said = f"over {_listed(names)}" if names else f"through {layout.floor.name}"
    if row:
        said = f"over {row}"
    d = Drawing(title=title or f"Section {line.name}–{line.name}: {said}", units="mm",
                font=TEXT_MM, stroke=5.0,
                desc=f"Section {line.name}–{line.name}, {said}: what hangs there, its heights and "
                "the room left under it.")  # fmt: skip
    over = over_floor(layout)
    found = check_overhead(layout, over) if problems else []
    seen = _in_view(line, v, over, (lo, hi), beyond_mm)
    here = [p for p in found if any(_names(s.of.name, p) for s in seen)]
    bad = {s.of.name for s in seen if any(_names(s.of.name, p) for p in here)}
    _building(d, layout, lo, hi, _pedestals(layout, line, v, lo, hi, floor))
    _joints(d, layout, line, v, (lo, hi))
    raised = layout.floor.structure.raised_floor_mm or 0.0
    taken = _cabinets(d, racks, v, -raised - TEXT_MM * 5)
    for s in seen:
        _thing(d, s, s.of.name in bad)
    spots, taken_too = _clear_dims(d, layout, seen, racks, v, strip, (lo, hi))
    groups = _numbered(seen, [v.span(p.box_mm) for p in racks])
    _numbers(d, groups, [*taken, *taken_too], (lo, hi), layout.floor.ceiling_mm)
    y = raised + TEXT_MM * 11
    d.add(Text(lo, -layout.floor.ceiling_mm - TEXT_MM * 7, d.title, TEXT_MM * 1.7, color=INK,
               anchor="start", layer="notes"))  # fmt: skip
    _tables(d, groups, clear_heights(layout, over), spots, here, len(found) - len(here), problems,
            line, beyond_mm, (lo, y))  # fmt: skip
    return d.fit(TEXT_MM * 2)


def _names(name: str, p: Problem) -> bool:
    """Whether a problem is about the thing with this name: by its ``refs`` or, for a check that
    gives none by name, by its message."""
    if any(isinstance(r, str) for r in p.refs):
        return name in p.refs
    at = p.message.find(name)
    while at >= 0:
        after = p.message[at + len(name) :][:1]
        if not after.isalnum() and not p.message[:at][-1:].isalnum():
            return True
        at = p.message.find(name, at + 1)
    return False


def _pedestals(layout: Layout, line: SectionLine, v: ElevationView, lo: float, hi: float,
               floor: RaisedFloor | None) -> list[float]:  # fmt: skip
    """Where the raised floor's pedestals are across the section: on the lines of its tiles, or a
    tile apart when the layout has no such grid."""
    if g := floor.grid if floor else layout.floor.tiles:
        k = 1 if line.direction[1] else 0
        ats = [v.u((at, at)) for _, at in g.lines(layout.floor.bounds)[k]]
        return [u for u in ats if lo < u < hi]
    tile = layout.floor.structure.tile_mm or 600.0
    return [lo + tile * (i + 0.5) for i in range(int((hi - lo) // tile))]


def _building(d: Drawing, layout: Layout, lo: float, hi: float, posts: Sequence[float]) -> None:
    ceiling, t = layout.floor.ceiling_mm, TEXT_MM
    raised = layout.floor.structure.raised_floor_mm or 0.0
    d.add(Rect(lo, raised, hi - lo, 120, fill="#d6d5cf", stroke=INK, width=5, layer="spaces",
               title="Slab"))  # fmt: skip
    levels = [(0.0, "Floor 0"), (ceiling, f"Ceiling +{fmt(ceiling, 'mm', unit=False)}")]
    if raised:
        d.add(Rect(lo, 0, hi - lo, 40, fill="#ffffff", stroke=INK, width=5, layer="spaces",
                   title="Raised floor panels"))  # fmt: skip
        d.add(*(Line(u, 40, u, raised, stroke="#9b9a93", width=20, layer="spaces",
                     title="Pedestal") for u in posts))  # fmt: skip
        levels.append((-raised, f"Slab −{fmt(raised, 'mm', unit=False)}"))
    d.add(Line(lo, -ceiling, hi, -ceiling, stroke=INK, width=10, layer="spaces"))
    for z, says in levels:
        d.add(Line(lo - t * 2, -z, lo, -z, stroke=INK, width=4, layer="dimensions"),
              Text(lo - t * 2.4, -z, says, t, color=INK, anchor="end",
                   layer="dimensions"))  # fmt: skip


def _joints(d: Drawing, layout: Layout, line: SectionLine, v: ElevationView,
            span: tuple[float, float]) -> None:  # fmt: skip
    """The building's expansion joints where the cut goes over one: the gap in the slab, and a line
    up to the ceiling that everything over it is let move at."""
    raised, t = layout.floor.structure.raised_floor_mm or 0.0, TEXT_MM
    for j in sure_joints(layout):
        at = j.crossed(line.start, line.end)
        if at is None or not span[0] < (u := v.u(at)) < span[1]:
            continue
        d.layers.setdefault("spaces/joints", Layer(label="Expansion joints"))
        d.styles.setdefault("joint-cut", Style(fill="#ffffff", stroke=JOINT_COLOR, width=8,
                                               layer="spaces/joints"))  # fmt: skip
        d.styles.setdefault("joint-line", Style(stroke=JOINT_COLOR, width=10, dash=True,
                                                layer="spaces/joints"))  # fmt: skip
        d.add(Rect(u - j.wide_mm / 2, raised, j.wide_mm, 120, style="joint-cut", title=j.name),
              Line(u, raised, u, -layout.floor.ceiling_mm, style="joint-line", title=j.name),
              Text(u - t * 0.7, -layout.floor.ceiling_mm / 2,
                   f"{j.name}: expansion joint, moves {fmt(j.movement_mm, 'moves_mm')}", t,
                   rotate=-90, color=JOINT_COLOR, halo="#ffffff", layer="spaces/joints")
              )  # fmt: skip


def _cabinets(d: Drawing, racks: Sequence[PlacedRack], v: ElevationView, below: float
              ) -> list[Box]:  # fmt: skip
    """Each cabinet from the side: gray, its top in its role's color, its name and its row's. The
    aisles between them are dimensioned ``below`` the floor."""
    t, out = TEXT_MM, []
    for p in racks:
        (a, b), high = v.span(p.box_mm), top_mm(p)
        role = p.role.color if p.role else MUTED
        d.add(Rect(a, -high, b - a, high, fill="#eeeeea", stroke=INK, width=8, layer="equipment",
                   title=p.rack.name),
              Rect(a, -high, b - a, 60, fill=role, stroke=INK, width=5, layer="equipment",
                   title=p.role.name if p.role else ""))  # fmt: skip
        says = [p.group.name if p.group else "", p.rack.name, p.role.name if p.role else "",
                f"{fmt(high, 'mm')} high"]  # fmt: skip
        for i, text in enumerate(s for s in says if s):
            size = min(
                t * (1.2 if not i else 0.9), 0.75 * (b - a) * t / max(text_width(text, t), 1)
            )
            d.add(Text((a + b) / 2, -high * 0.62 + i * t * 1.5, text, size, color=INK,
                       layer="equipment"))  # fmt: skip
        front = v.u(p.front_edge[0])
        inward = 1 if abs(front - a) < abs(front - b) else -1
        d.add(Text(front + inward * t, -high * 0.25, "Front", t * 0.85, color=MUTED, rotate=90,
                   layer="equipment"))  # fmt: skip
        out.append((a, -high, b, 0.0))
    for left, right in pairwise(out):
        if right[0] - left[2] > 1:
            d.add(Dim(left[2], 0, right[0], 0, fmt(right[0] - left[2], "mm"), below))
    return out


def _thing(d: Drawing, s: _Seen, bad: bool) -> None:
    fill, stroke = _LOOK.get(s.of.kind, _OTHER)
    x0, y0, x1, y1 = s.page
    look = f"{s.of.kind.replace(' ', '-')}-{'cut' if s.cut else 'behind'}"
    d.styles.setdefault(look, Style(fill=fill, stroke=stroke, width=11 if s.cut else 4,
                                    opacity=None if s.cut else 0.45))  # fmt: skip
    layer = {"tray": "pathways", "power": "power", "roof": "equipment/containment"}.get(
        s.of.kind, "spaces/overhead")  # fmt: skip
    note = s.of.name if s.cut else f"{s.of.name}, behind the cut"
    round_ = s.of.kind == "coolant" and x1 - x0 < 1.5 * (y1 - y0)
    if round_:
        d.add(Circle((x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) / 2, style=look, layer=layer,
                     title=note))  # fmt: skip
    elif s.of.kind == "tray" and s.cut and x1 - x0 < 2000:  # open at the top
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=fill, layer=layer, title=note))
        d.add(Line(x0, y0, x0, y1, stroke=stroke, width=16, layer=layer),
              Line(x0, y1, x1, y1, stroke=stroke, width=16, layer=layer),
              Line(x1, y1, x1, y0, stroke=stroke, width=16, layer=layer))  # fmt: skip
    else:
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=look, layer=layer, title=note))  # fmt: skip
    if bad and s.of.kind == "support":
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, stroke=_BAD, width=8, layer="checks",
                   title=f"{s.of.name}: see the problems"))  # fmt: skip
    elif bad:
        d.add(Rect(x0 - 12, y0 - 12, x1 - x0 + 24, y1 - y0 + 24, fill="none", stroke=_BAD, width=14,
                   layer="checks", title=f"{s.of.name}: see the problems"))  # fmt: skip


def _clear_dims(d: Drawing, layout: Layout, seen: Sequence[_Seen], racks: Sequence[PlacedRack],
                v: ElevationView, strip: Box, span: tuple[float, float]
                ) -> tuple[dict[str, float], list[Box]]:  # fmt: skip
    """The clear height over each cabinet and in each aisle at the cut, dimensioned at its middle.
    Returns them by place, and where the dimensions are."""
    t, ceiling = TEXT_MM, layout.floor.ceiling_mm
    places = [(p.group.name if p.group else p.rack.name, *v.span(p.box_mm), top_mm(p), "")
              for p in racks]  # fmt: skip
    for name, box, kind in _aisles(layout):
        a, b = v.span(box)
        if boxes_overlap(box, strip) and a >= span[0] and b <= span[1]:
            places.append((name, a, b, 0.0, kind))
    out, taken = {}, []
    for name, a, b, z, kind in places:
        up = [s for s in seen if s.of.low_mm > 0 and s.a < b - 1 and s.b > a + 1]
        low = min((s.of.low_mm for s in up), default=ceiling)
        out[name] = low - z
        x = (a + b) / 2
        if low - z > 1:
            d.add(Dim(x, -z, x, -low, fmt(low - z, "mm", places=0), 0, vertical=True))
        taken.append((x - t * 1.6, -low, x + t * 0.6, -z))
        if kind:
            color = "#1c5aa3" if kind == "cold" else _BAD
            d.add(Text(x + t * 0.8, -t * 9, f"{kind.capitalize()} aisle", t * 1.1, color=color,
                       anchor="start", layer="spaces"))  # fmt: skip
    return out, taken


def _numbered(seen: Sequence[_Seen], racks: Sequence[tuple[float, float]]
              ) -> list[list[_Seen]]:  # fmt: skip
    """What gets one number: a trapeze with its rods, one racking's posts or beams, and things
    alike side by side at one height. From left to right over the cabinets and the aisles between
    them, each from the top down."""
    out: list[list[_Seen]] = []
    for s in sorted(seen, key=lambda s: (s.of.kind, s.a, -s.of.high_mm)):
        for g in out:
            o = g[-1].of
            alike = (s.of.kind == o.kind and s.cut == g[-1].cut
                     and s.of.kind not in ("column", "support")
                     and (s.of.low_mm, s.of.high_mm) == (o.low_mm, o.high_mm)
                     and s.a - max(e.b for e in g) <= _SIDE_BY_SIDE_MM
                     and abs((s.b - s.a) - (g[-1].b - g[-1].a)) < 1)  # fmt: skip
            if s.of.name == o.name or alike:
                g.append(s)
                break
        else:
            out.append([s])
    edges = sorted(e for r in racks for e in r)

    def place(g: list[_Seen]) -> tuple[int, float, float]:
        middle = (min(s.a for s in g) + max(s.b for s in g)) / 2
        return (sum(e < middle for e in edges), -max(s.of.low_mm for s in g), middle)

    return sorted(out, key=place)


def _numbers(d: Drawing, groups: Sequence[Sequence[_Seen]], taken: Sequence[Box],
             span: tuple[float, float], ceiling: float) -> None:  # fmt: skip
    """A numbered bubble beside each group, clear of the rest, with a line to it."""
    r = TEXT_MM * 0.95
    solid = [*taken, *(s.page for g in groups for s in g)]
    rings: list[Box] = []
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for n, g in enumerate(groups, 1):
        # a trapeze is pointed at by its strut, the widest part, not by a rod
        x0, y0, x1, y1 = max((s.page for s in g), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        if g[0].of.kind != "support":
            x0, y0, x1, y1 = _around(s.page for s in g)
        best = None
        for steps in range(2, 15):
            off = steps * TEXT_MM
            for px, ways in ((x0, (-1,)), (x1, (1,)), ((x0 + x1) / 2, (0,))):
                for way in ways:
                    for turn in (-1.0, -0.6, -0.3, 0.0, 0.3, 0.6, 1.0):
                        if way == 0 and abs(turn) < 1:
                            continue
                        x = px + way * off * (1 - abs(turn) / 3)
                        base = y0 if turn < 0 else y1 if turn > 0 else (y0 + y1) / 2
                        y = base + turn * off
                        box = (x - r, y - r, x + r, y + r)
                        if x - r < span[0] or x + r > span[1] or y - r < -ceiling or y + r > 0:
                            continue
                        if any(boxes_overlap(grow_box(box, r * 0.2), b) for b in (*solid, *rings)):
                            continue
                        to = min(max(x, x0), x1), min(max(y, y0), y1)
                        cost = math.dist(to, (x, y))
                        way_ = ((x, y), to)
                        cost += 600 * sum(_through(way_, b) for b in rings)
                        cost += 250 * sum(_through(way_, b) for b in solid)
                        cost += 600 * sum(_through(o, box) for o in lines)
                        if best is None or cost < best[0]:
                            best = cost, (x, y), to
        if best is None:
            best = 0.0, ((x0 + x1) / 2, (y0 + y1) / 2), ((x0 + x1) / 2, (y0 + y1) / 2)
        _, (x, y), to = best
        rings.append((x - r, y - r, x + r, y + r))
        lines.append(((x, y), to))
        color = _LOOK.get(g[0].of.kind, _OTHER)[1]
        d.add(Line(x, y, *to, stroke=color, width=5, layer="notes"),
              Circle(*to, 14, fill=color, layer="notes"),
              Circle(x, y, r, fill="#ffffff", stroke=color, width=7, layer="notes"),
              Text(x, y, str(n), TEXT_MM, color=INK, layer="notes"))  # fmt: skip


def _through(line: tuple[tuple[float, float], tuple[float, float]], box: Box) -> bool:
    """Whether a line runs through a box, past its edge."""
    (ax, ay), (bx, by) = line
    inner = grow_box(box, -3.0)
    return any(inner[0] < ax + (bx - ax) * k / 24 < inner[2]
               and inner[1] < ay + (by - ay) * k / 24 < inner[3] for k in range(24))  # fmt: skip


def _called(g: Sequence[_Seen]) -> str:
    return _short(list(dict.fromkeys(s.of.name for s in g)))


def _tables(d: Drawing, groups: Sequence[Sequence[_Seen]], clear: Iterable[Clear],
            here: dict[str, float], found: Sequence[Problem], elsewhere: int, checked: bool,
            line: SectionLine, beyond_mm: float, at: tuple[float, float]) -> None:  # fmt: skip
    def whole(v: float) -> str:
        return fmt(v, "mm", places=0, unit=False)

    rows = []
    for n, g in enumerate(groups, 1):
        lead = g[0]
        low, high = min(s.of.low_mm for s in g), max(s.of.high_mm for s in g)
        size = (
            ""
            if lead.of.kind in ("support", "roof", *STEEL) or lead.b - lead.a > 2000
            else f"{whole(lead.b - lead.a)} × {whole(lead.of.high_mm - lead.of.low_mm)}"
        )
        rows.append((str(n), _called(g), size, whole(low), whole(high),
                     "cut" if any(s.cut for s in g) else "behind"))  # fmt: skip
    note = (f"Heights are in mm over the floor. Pale things stand behind the cut, up to "
            f"{fmt(beyond_mm / 1000, 'length_m')} back.")  # fmt: skip
    first = Table(f"Section {line.name}–{line.name}: what is there", [
        Column("No.", 9, "middle"), Column("What", 58), Column("Size", 22, "end", "mm"),
        Column("Underside", 22, "end", "mm"), Column("Top", 16, "end", "mm"), Column("View", 14)],
        rows, notes=[note])  # fmt: skip
    under = [(c.place, whole(here[c.place]) if c.place in here else "", whole(c.clear_mm), c.lowest)
             for c in clear if c.place in here or c.kind == "floor"]  # fmt: skip
    second = Table("Clear heights", [
        Column("Place", 48), Column("Here", 14, "end", "mm"), Column("Least", 15, "end", "mm"),
        Column("Under", 44)], under,
        notes=["Over a row: from the cabinets' tops. Elsewhere: from the floor. Least is over the "
               "whole length of the row or aisle, and Under is what is lowest there."])  # fmt: skip
    k, (x, y) = TEXT_MM / 2.0, at
    d.add(Group(tuple(first.draw(0, 0)), translate(x, y) @ scale(k), layer="notes"))
    x2 = x + (first.width + 8) * k
    d.add(Group(tuple(second.draw(0, 0)), translate(x2, y) @ scale(k), layer="notes"))
    if not checked:
        return
    y2 = y + (second.height() + 6) * k
    says = [f"{'Error' if p.severity == 'error' else 'Warning'}: {p.message}" for p in found]
    if elsewhere:
        says.append(f"{elsewhere}{' more' if found else ''} elsewhere in the hall.")
    head = "Problems here" if found else "No problems found here"
    d.add(Text(x2, y2, head, TEXT_MM * 1.25, color=_BAD if found else INK, anchor="start",
               layer="checks"))  # fmt: skip
    y2 += TEXT_MM * 1.8
    for text in says:
        for part in wrap(text, TEXT_MM, second.width * k):
            d.add(Text(x2, y2, part, TEXT_MM, color=INK, anchor="start", layer="checks"))
            y2 += TEXT_MM * 1.35
        y2 += TEXT_MM * 0.4
