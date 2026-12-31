"""What each part of a planned hall's floor is for, which way its rows run, and its longest walks,
as sheets of the hall's drawing set (#994).

``floor_parts`` shares out the floor: each area with cabinets, the reserved areas, the aisles, the
columns, and the corridors and open floor that are left. No place counts twice, so the parts add up
to the floor. ``legs`` takes a walk apart where it turns. ``planning.floor.hall_set`` puts both on
sheets of their own, *Areas and orientation* and *Walking distances*. The guide
[Hand a hall plan over](https://www.ictdesign.dev/howto/hand-a-hall-plan-over/#see-the-areas-and-the-walks)
uses it.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> room = Layout(Floor("Hall", rect(0, 0, 10_000, 6_000)))
>>> room.spaces.append(Space("eda", "Pod 1", rect(1000, 1000, 8000, 2000)))
>>> [(p.name, p.area_m2) for p in floor_parts(room)]
[('Pod 1', 16.0), ('Corridors and open floor', 44.0)]
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ...draw import Layer, Polygon, Polyline, Rect
from ...geometry.plan import Box, bounding_box, inside
from ...precision import fmt
from .areas import RESERVED
from .doors import PodWalks, pod_walks
from .handoff import _bare, _colors, _plan, _Sheet, _table
from .rules import RuleError
from .walks import OPEN_KINDS, Walk, walks

if TYPE_CHECKING:
    from ...draw.sheets import Table
    from ...geometry.plan import Point
    from ...spaces.floor import Layout, PlacedRack
    from .hall_file import HallFile
    from .hall_results import Finished

__all__ = ["FloorPart", "WalkLeg", "floor_parts", "legs"]

_REST = "Corridors and open floor"
_WAYS = ("north", "south", "east", "west")
_TURNS = ("east", "southeast", "south", "southwest", "west", "northwest", "north", "northeast")
_AISLES = {"cold": "#dbeafe", "hot": "#fee2e2"}
_FACES = "#111827"
_OUT, _IN = "#c2410c", "#1c5aa3"  # the walk out, and the one from check-in


@dataclass(frozen=True, slots=True)
class FloorPart:
    """A part of the floor by ``name``, with its ``area_m2``. ``kind`` is ``area`` for a place with
    cabinets, ``reserved``, ``aisle``, ``column``, ``kept free`` or ``rest``. ``box`` is where an
    area or a reserved area is, None for the others, which are in many places. ``runs`` says which
    way the rows in it run, such as ``east to west``, and ``faces`` which ways its cabinets face."""

    name: str
    kind: str
    area_m2: float
    box: Box | None = None
    runs: str = ""
    faces: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WalkLeg:
    """A straight piece of a walk between two places: which way it goes and its ``length_mm``."""

    start: Point
    end: Point
    way: str
    length_mm: float


def _turned(racks: Iterable[PlacedRack]) -> tuple[str, tuple[str, ...]]:
    """Which way rows with these cabinets run, and which ways the cabinets face."""
    there = {r.facing for r in racks}
    faces = tuple(w for w in _WAYS if w in there)
    across = [("east to west", {"north", "south"}), ("north to south", {"east", "west"})]
    return " and ".join(says for says, ways in across if there & ways), faces


def floor_parts(layout: Layout) -> list[FloorPart]:
    """What each part of a layout's floor is for.

    Parameters
    ----------
    layout
        The layout. Its walls are square to the axes.

    Returns
    -------
    list[FloorPart]
        Its areas in their own order, its reserved areas, the cold and the hot aisles outside them,
        the columns and places kept free outside all of those, and what is left. A part covered by
        an earlier one counts only the floor that is its own, so they add up to the floor's area.
    """
    named: list[tuple[str, str, list[Box], tuple[str, tuple[str, ...]]]] = []
    racks: dict[int, list[PlacedRack]] = {}
    for r in layout.racks:
        racks.setdefault(id(r.space) if r.space else 0, []).append(r)
    for s in layout.spaces:
        named.append((s.name, "area", [bounding_box(s.outline)], _turned(racks.get(id(s), ()))))
    if loose := racks.get(0):
        named.append(("Cabinets in no area", "area", [r.box_mm for r in loose], _turned(loose)))
    kept = [k for k in layout.floor.keepouts if k.on_floor and k.kind not in OPEN_KINDS]
    no = ("", ())
    named += [(k.name, "reserved", [bounding_box(k.outline)], no)
              for k in kept if k.kind == RESERVED]  # fmt: skip
    aisles = layout.aisles()
    named += [(f"{kind.capitalize()} aisles between the areas", "aisle",
               [a[4] for a in aisles if a[2] == kind], no) for kind in _AISLES]  # fmt: skip
    named += [("Columns", "column",
               [bounding_box(k.outline) for k in kept if k.kind == "column"], no),
              ("Other places kept free", "kept free",
               [bounding_box(k.outline) for k in kept if k.kind not in ("column", RESERVED)],
               no)]  # fmt: skip
    sizes = _shares(layout.floor.outline, [boxes for _, _, boxes, _ in named])
    out = [FloorPart(name, kind, mm2 / 1e6, _whole(boxes) if kind in ("area", RESERVED) else None,
                     *turned)
           for (name, kind, boxes, turned), mm2 in zip(named, sizes, strict=True)
           if mm2 or kind in ("area", RESERVED)]  # fmt: skip
    left = layout.floor.area_m2 - sum(p.area_m2 for p in out)
    return [*out, FloorPart(_REST, "rest", left)]


def _whole(boxes: Sequence[Box]) -> Box | None:
    return boxes[0] if len(boxes) == 1 else None


def _shares(outline: Sequence[Point], wanted: Sequence[Sequence[Box]]) -> list[float]:
    """The floor within ``outline`` that each set of boxes covers and none before it does, in
    mm²."""
    every = [b for boxes in wanted for b in boxes]
    xs, ys = (sorted({p[k] for p in outline} | {b[n] for b in every for n in (k, k + 2)})
              for k in (0, 1))  # fmt: skip
    taken: set[tuple[int, int]] = set()
    out = []
    for boxes in wanted:
        cells = {(i, j) for a, b, c, d in boxes
                 for i in range(bisect_left(xs, a), bisect_left(xs, c))
                 for j in range(bisect_left(ys, b), bisect_left(ys, d))} - taken  # fmt: skip
        taken |= cells
        out.append(math.fsum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) for i, j in cells
                             if inside(((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2),
                                       outline)))  # fmt: skip
    return out


def legs(walk: Walk) -> list[WalkLeg]:
    """A walk's straight pieces, from where it starts to its door.

    Parameters
    ----------
    walk
        The walk, from ``planning.floor.walks`` or ``planning.floor.doors.pod_walks``.

    Returns
    -------
    list[WalkLeg]
        Its pieces, which add up to its length.
    """
    out = []
    for (x0, y0), (x1, y1) in zip(walk.points, walk.points[1:], strict=False):
        turn = round(math.atan2(y1 - y0, x1 - x0) / (math.pi / 4)) % 8  # y runs south
        out.append(WalkLeg((x0, y0), (x1, y1), _TURNS[turn], math.hypot(x1 - x0, y1 - y0)))
    return out


# --- the sheets -----------------------------------------------------------------------------------


def area_sheet(hall: HallFile, made: Finished) -> _Sheet:
    """The areas' sizes, on a plan with the aisles colored and arrows the way the cabinets face."""
    layout = made.layout
    parts = floor_parts(layout)
    placed = [p for p in parts if p.box]
    whole = layout.floor.area_m2

    def m2(v: float) -> str:
        return fmt(v, "area_m2", unit=False, places=2, commas=True)

    def share(v: float) -> str:
        return fmt(v / whole * 100, "share_pct", unit=False, places=2)

    rows = []
    for p in parts:
        n = str(placed.index(p) + 1) if p in placed else ""
        size = "" if p.box is None else " x ".join(
            fmt(v, "size_mm", unit=False, commas=True)
            for v in (p.box[2] - p.box[0], p.box[3] - p.box[1]))  # fmt: skip
        rows.append((n, p.name, size, m2(p.area_m2), share(p.area_m2), p.runs,
                     " and ".join(p.faces)))  # fmt: skip
    rows.append(("", "The whole floor", "", m2(whole), share(whole), "", ""))
    d = _plan(_bare(layout))
    d.layers["orientation"] = Layer(label="Aisles and the way cabinets face")
    shade = [Rect(a, b, c - a, e - b, fill=_AISLES[kind], stroke="none", layer="orientation")
             for _, _, kind, _, (a, b, c, e) in layout.aisles()]  # fmt: skip
    d.add(*shade, *_arrows(layout))
    keys = [(color, f"{kind.capitalize()} aisle") for kind, color in _AISLES.items()]
    return _Sheet(f"{hall.name}: areas and orientation",
                  "What each part of the floor is for. An arrow points the way the cabinets of its "
                  "row face. The aisles between the rows of one area are in that area's size.",
                  d, [_table("The floor", (
                      ("No.", 6), ("Part", 33), ("E-W by N-S, mm", 21, "end"),
                      ("Area, m²", 16, "end"), ("Share, %", 13, "end"), ("Rows run", 19),
                      ("Cabinets face", 20)), rows,
                      "Rounded, so the parts can add up to a little more or less.")],
                  [((p.box[0] + p.box[2]) / 2, (p.box[1] + p.box[3]) / 2) for p in placed if p.box],
                  layout, [*_colors(made), *keys])  # fmt: skip


def _arrows(layout: Layout) -> list[Polygon]:
    """An arrow before every row, a third of the way along, the way its cabinets face."""
    rows: dict[tuple[str, str], list[PlacedRack]] = {}
    for r in layout.racks:
        rows.setdefault((r.group.name if r.group else "", r.facing), []).append(r)
    out = []
    for (_, facing), there in rows.items():
        boxes = sorted(r.box_mm for r in there)
        a, b, c, d = boxes[len(boxes) // 3]
        ux, uy = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[facing]
        x, y = (a + c + ux * (c - a)) / 2, (b + d + uy * (d - b)) / 2  # the middle of its front
        ends = ((0, 90), (400, 90), (400, 260), (800, 0), (400, -260), (400, -90), (0, -90))
        out.append(Polygon(tuple((x + ux * f - uy * s, y + uy * f + ux * s) for f, s in ends),
                           fill=_FACES, stroke="#ffffff", width=20, layer="orientation",
                           title=f"faces {facing}"))  # fmt: skip
    return out


def walk_sheet(hall: HallFile, made: Finished) -> _Sheet | None:
    """The longest walk out and the longest from check-in, leg by leg, or None when the hall's file
    doesn't say what its doors are for or no walk leads to one."""
    if not hall.doors:
        return None
    layout = made.layout
    try:
        out = walks(layout)
        blocked = [(door, out.without(door).longest)
                   for door in (out.doors if len(out.doors) > 1 else ())]  # fmt: skip
    except RuleError:  # the notes say why
        return None
    try:
        inside_: PodWalks | None = pod_walks(layout)
    except RuleError:
        inside_ = None
    shown = [(f"The longest walk out, to {out.longest.door}", out.longest, _OUT, "out")]
    if inside_:
        pod, far = inside_.longest
        far = replace(far, points=far.points[::-1])  # people walk it from the door
        shown.append((f"The longest walk from check-in, {far.door} to {pod}", far, _IN, "check-in"))
    d = _plan(_bare(layout))
    d.layers["walks"] = Layer(label="Walks")
    marks: list[Point] = []
    tables = []
    for title, walk, color, layer in shown:
        d.layers[f"walks/{layer}"] = Layer(label=title)
        d.add(Polyline(walk.points, stroke=color, width=90, layer=f"walks/{layer}", title=title))
        tables.append(_legs(title, walk, len(marks)))
        marks += walk.points
    if blocked:
        tables.append(_table("The longest walk out with a door blocked", (
            ("Blocked", 50), ("To", 50), ("Length, m", 28, "end")),
            [(door, w.door, _m(w.length_mm)) for door, w in blocked]))  # fmt: skip
    if inside_:
        tables.append(_table("From check-in to each area's nearest cabinet", (
            ("Area", 50), ("From", 50), ("Length, m", 28, "end")),
            [(name, w.door, _m(w.length_mm)) for name, w in inside_.walks.items()]))  # fmt: skip
    keys = [(_OUT, "Longest walk out"), *([(_IN, "Longest walk from check-in")] if inside_ else [])]
    return _Sheet(f"{hall.name}: walking distances",
                  "The longest walks, along ways at least "
                  f"{fmt(out.way_mm, 'way_mm', commas=False)} wide. The numbers are the places "
                  "where a walk starts, turns and ends.",
                  d, tables, marks, layout, keys)  # fmt: skip


def _m(length_mm: float) -> str:
    return fmt(length_mm / 1000, "walk_m", unit=False, places=2)


def _legs(title: str, walk: Walk, before: int) -> Table:
    """A walk's legs between its numbered places, of which ``before`` come before its first."""
    rows = [(str(before + n), str(before + n + 1), leg.way, _m(leg.length_mm))
            for n, leg in enumerate(legs(walk), 1)]  # fmt: skip
    rows.append(("", "", "In all", _m(walk.length_mm)))
    return _table(title, (("From", 20), ("To", 20), ("Way", 60), ("Length, m", 28, "end")), rows)
