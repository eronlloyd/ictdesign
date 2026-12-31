"""Closing a floor's hot or cold aisles, and what that takes (#994).

``close_aisles`` puts a ``hall.Containment`` on every hot, or every cold, aisle of a
``floor.Layout``. Nothing is contained unless it is asked for. ``closures`` says what each one
needs: the ``Blank`` panels where a position in its rows is open, the racks that stand past its
doors and the columns its roof goes round. ``open_rows`` names the rows whose aisle can't be closed,
because no row faces them across it, and ``uneven_rows`` says when the rows on the two sides of an
aisle are too different in height for one roof.

``check_containment`` looks at the floor: the corridor left at each end with a door swung open, the
room's doors, and the way beside a column. The heights, against trays, the ceiling, sprinklers and
lights, are part of ``Layout.check``.

A roof can keep a sprinkler's water from the aisle, and doors stand on the way out. The fire
protection engineer and the authority having jurisdiction decide what is allowed there.

>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> one, two = RackGroup("row-1", "Row 1"), RackGroup("row-2", "Row 2")
>>> racks = [PlacedRack(rack, 3000 + 600 * i, 2000, "south", one) for i in (0, 1, 3)]
>>> racks += [PlacedRack(rack, 3000 + 600 * i, 4900, "north", two) for i in range(4)]
>>> room = Layout(Floor("Room", rect(0, 0, 9000, 8000)), racks=racks)
>>> closed = close_aisles(room, "cold")
>>> [(c.label, c.rows, [b.width_mm for b in c.blanks]) for c in closures(closed)]
[('Cold aisle 1', ('Row 1', 'Row 2'), [600.0])]
>>> check_containment(closed, corridor_mm=1200)
[]
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap
from ..precision import EPS, within
from ..problems import Problem
from .hall import Containment, HallError
from .keys import rack_name

if TYPE_CHECKING:
    from .floor import Keepout, Layout, PlacedRack

__all__ = ["Blank", "Closure", "check_containment", "close_aisles", "closures", "open_rows",
           "uneven_rows"]  # fmt: skip

KINDS = ("cold", "hot")
SAME_HEIGHT_MM = 10.0  # rows no more than this apart in height carry one roof
_SEAM_MM = 1.0  # racks this near stand side by side


@dataclass(frozen=True, slots=True)
class Blank:
    """A panel that closes one open position of the ``row`` it stands in, from ``start`` to
    ``end`` along the side of the aisle."""

    row: str
    start: Point
    end: Point

    @property
    def width_mm(self) -> float:
        """How wide the panel is."""
        return math.dist(self.start, self.end)


@dataclass(frozen=True, slots=True)
class Closure:
    """What closing one aisle takes: its ``containment``, the names of its two ``rows``, the
    aisle's box, the ``blanks`` along it, the racks of its rows ``outside`` its doors and the
    ``columns`` inside it, which its roof goes round. ``upright`` is whether it runs north to
    south."""

    containment: Containment
    rows: tuple[str, str]
    box_mm: Box
    blanks: tuple[Blank, ...]
    outside: tuple[str, ...]
    columns: tuple[str, ...]
    upright: bool = False

    @property
    def label(self) -> str:
        """The containment's name."""
        return self.containment.label

    @property
    def leaf_mm(self) -> float:
        """How far a door reaches out of the aisle when it swings open: half its width, as it has
        two leaves. Nothing for sliding doors, or none."""
        if not (self.containment.doors and self.containment.swing):
            return 0.0
        return self.door_mm / 2

    @property
    def door_mm(self) -> float:
        """How wide its doors are: the aisle's width, or less if the containment says so."""
        x0, y0, x1, y1 = self.box_mm
        wide = (x1 - x0) if self.upright else (y1 - y0)
        return min(wide, self.containment.door_mm or wide)

    def ends(self) -> tuple[tuple[Point, Point, int], tuple[Point, Point, int]]:
        """The line across each end, where a door stands in the middle of it, and which way is out:
        -1 is west or north, 1 east or south."""
        x0, y0, x1, y1 = self.box_mm
        wide = (x1 - x0) if self.upright else (y1 - y0)
        beside = (wide - self.door_mm) / 2
        if self.upright:
            x0, x1 = x0 + beside, x1 - beside
            return ((x0, y0), (x1, y0), -1), ((x0, y1), (x1, y1), 1)
        y0, y1 = y0 + beside, y1 - beside
        return ((x0, y0), (x0, y1), -1), ((x1, y0), (x1, y1), 1)

    def barriers(self) -> list[tuple[Box, str]]:
        """What it puts in the way of people and equipment, each with what it is: the wall beside
        its doors, where they are narrower than the aisle, and its blanking."""
        x0, y0, x1, y1 = self.box_mm
        thick, out = 10.0, []
        if self.containment.doors:
            for (ax, ay), (bx, by), way in self.ends():
                if self.upright:
                    lo, hi = sorted((ay, ay - way * thick))
                    parts = (x0, lo, ax, hi), (bx, lo, x1, hi)
                else:
                    lo, hi = sorted((ax, ax - way * thick))
                    parts = (lo, y0, hi, ay), (lo, by, hi, y1)
                out += [(p, f"the door of {self.label}") for p in parts
                        if p[0] < p[2] and p[1] < p[3]]  # fmt: skip
        for b in self.blanks:
            (ax, ay), (bx, by) = b.start, b.end
            if self.upright:
                u0, u1 = (ax - thick, ax) if ax == x0 else (ax, ax + thick)
                out.append(((u0, ay, u1, by), f"the blanking of {self.label}"))
            else:
                v0, v1 = (ay - thick, ay) if ay == y0 else (ay, ay + thick)
                out.append(((ax, v0, bx, v1), f"the blanking of {self.label}"))
        return out


def _rows(layout: Layout) -> dict[str, list[PlacedRack]]:
    rows: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group:
            rows.setdefault(p.group.slug, []).append(p)
    return rows


def _name(row: Sequence[PlacedRack]) -> str:
    group = row[0].group
    return (group.name or group.slug) if group else ""


def _checked(kind: str) -> str:
    if kind not in KINDS:
        raise HallError(f"An aisle is hot or cold, not “{kind}”.")
    return kind


def close_aisles(layout: Layout, kind: str = "cold", *, rows: str = "*",
                 height_mm: float | None = None, roof: bool = True, doors: bool = True,
                 swing: bool = False, door_mm: float | None = None) -> Layout:  # fmt: skip
    """The layout with every hot, or every cold, aisle closed.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    kind
        ``cold`` or ``hot``.
    rows
        Only aisles between rows whose names match, such as ``"H2 *"``.
    height_mm
        The roof's height above the floor; each aisle's tallest rack when left out.
    roof, doors
        Whether it has a roof, and doors at its ends.
    swing
        Whether the doors swing out into the corridor rather than slide.
    door_mm
        How wide the doors at each end are; as wide as the aisle when left out.

    Returns
    -------
    Layout
        A copy, with a containment for each such aisle that had none, named by number.

    Raises
    ------
    HallError
        The kind is neither.
    """
    _checked(kind)
    names = {slug: _name(row) for slug, row in _rows(layout).items()}
    have = {(c.a, c.b) for c in layout.containment}
    new = [(a, b) for a, b, k, _, _ in layout.aisles() if k == kind and (a, b) not in have
           and fnmatchcase(names[a], rows) and fnmatchcase(names[b], rows)]  # fmt: skip
    title = f"{kind.capitalize()} aisle "
    first = 1 + sum(c.label.startswith(title) for c in layout.containment)
    made = [Containment(a, b, kind, height_mm, roof, doors, f"{title}{i}", swing, door_mm)
            for i, (a, b) in enumerate(new, first)]  # fmt: skip
    return replace(layout, containment=[*layout.containment, *made])


def uneven_rows(layout: Layout, a: str, b: str) -> tuple[str, str, float] | None:
    """Whether the cabinets on the two sides of an aisle are too different in height for one roof:
    it can't rest on both rows, and the shorter one leaves a gap under it.

    Parameters
    ----------
    layout
        The layout.
    a, b
        The slugs of the two rows, as a ``Containment`` has them.

    Returns
    -------
    tuple[str, str, float] | None
        The shorter row's name, the taller one's, and how much shorter it is in millimeters; None
        when both suit. A row is as high as most of its cabinets are.
    """
    rows = _rows(layout)
    high = {}
    for slug in (a, b):
        tops = Counter(p.rack.rack_type.outer_height_mm or 0.0 for p in rows[slug])
        high[slug] = max(tops, key=lambda h: (tops[h], h))
    low, tall = sorted((a, b), key=lambda s: high[s])
    if within(gap := high[tall] - high[low], SAME_HEIGHT_MM):
        return None
    return _name(rows[low]), _name(rows[tall]), gap


def open_rows(layout: Layout, kind: str = "cold") -> list[str]:
    """The rows with no contained aisle on their hot, or their cold, side: most often the outer
    ones, which face a wall.

    Parameters
    ----------
    layout
        The layout.
    kind
        ``cold`` or ``hot``.

    Returns
    -------
    list[str]
        Their names, in the order the layout has them.
    """
    _checked(kind)
    closed = {slug for c in layout.containment if c.kind == kind for slug in (c.a, c.b)}
    return [_name(row) for slug, row in _rows(layout).items() if slug not in closed]


def closures(layout: Layout) -> list[Closure]:
    """What each of the layout's containments takes. One between rows with no aisle is left out:
    ``Layout.check`` says so.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Closure]
        Them, in the layout's order.
    """
    if not layout.containment:
        return []
    boxes = {(a, b): box for a, b, _, _, box in layout.aisles()}
    rows = _rows(layout)
    columns = [k for k in layout.floor.keepouts if k.on_floor and k.kind == "column"]
    out = []
    for c in layout.containment:
        box = boxes.get((c.a, c.b))
        if box is None:
            continue
        upright = rows[c.a][0].facing in ("east", "west")
        along = 1 if upright else 0
        lo, hi = box[along], box[along + 2]
        blanks: list[Blank] = []
        outside: list[str] = []
        for slug, side in ((c.a, box[1 - along]), (c.b, box[3 - along])):
            row = sorted(rows[slug], key=lambda p: p.box_mm[along])
            outside += [rack_name(layout, p) for p in row if p.box_mm[along] >= hi - EPS
                        or p.box_mm[along + 2] <= lo + EPS]  # fmt: skip
            for u, v in _open_places(row, along, lo, hi):
                ends = ((side, u), (side, v)) if upright else ((u, side), (v, side))
                blanks.append(Blank(_name(row), *ends))
        inside = tuple(k.name for k in columns if boxes_overlap(bounding_box(k.outline), box))
        out.append(Closure(c, (_name(rows[c.a]), _name(rows[c.b])), box, tuple(blanks),
                           tuple(outside), inside, upright))  # fmt: skip
    return out


def _open_places(row: Iterable[PlacedRack], along: int, lo: float,
                 hi: float) -> list[tuple[float, float]]:  # fmt: skip
    """The open positions of a row between two places along it, each as wide as the rack before it.
    What is left over beside them is a narrower one."""
    out = []
    for p, q in pairwise(row):
        at, wide = p.box_mm[along + 2], p.box_mm[along + 2] - p.box_mm[along]
        end = q.box_mm[along]
        while end - at > _SEAM_MM:
            to = at + wide if end - at >= wide - _SEAM_MM else end
            to = min(to, end)
            if at < hi - EPS and to > lo + EPS:
                out.append((max(at, lo), min(to, hi)))
            at = to
    return out


def check_containment(layout: Layout, *, corridor_mm: float = 0.0, beside_column_mm: float = 0.0,
                      door_way_mm: float = 915.0) -> list[Problem]:  # fmt: skip
    """What a layout's containments get in the way of on the floor.

    Parameters
    ----------
    layout
        The layout.
    corridor_mm
        The least clear way past each end with a door swung open (``corridor``). Doors that slide
        take nothing from the corridor.
    beside_column_mm
        The least clear way beside a column inside (``column``).
    door_way_mm
        How far in front of a door of the room has to stay clear of a containment and its doors
        (``door``).

    Returns
    -------
    list[Problem]
        The problems, each with the containment's name first in its ``refs``.
    """
    out = []
    shut = [bounding_box(k.outline) for k in layout.floor.keepouts
            if k.on_floor and k.kind not in ("door", "working-space")]  # fmt: skip
    ways_out = [(k.name, _before(k, layout.floor.outline, door_way_mm))
                for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]  # fmt: skip
    columns = {k.name: bounding_box(k.outline) for k in layout.floor.keepouts}
    closed = closures(layout)
    for c in closed:
        along = 1 if c.upright else 0
        # the floor it takes: the aisle, and a door swung open at either end
        taken = list(c.box_mm)
        taken[along] -= c.leaf_mm
        taken[along + 2] += c.leaf_mm
        for name, way in ways_out:
            if boxes_overlap(way, (taken[0], taken[1], taken[2], taken[3])):
                what = "is" if boxes_overlap(way, c.box_mm) else "has a door that swings"
                out.append(Problem("door", f"{c.label} {what} in front of {name}.",
                                   (c.label, name)))  # fmt: skip
        if c.leaf_mm:
            # the rows across a corridor stand level with these, so they bound the way as well
            others = [
                _wider(p.box_mm, 1 - along)
                for p in layout.racks
                if not p.group or p.group.slug not in (c.containment.a, c.containment.b)
            ]
            others += [q.box_mm for q in closed if q is not c]  # fmt: skip
            for a, _, way_out in c.ends():
                room = _room(c, a[along], way_out, layout.floor.outline, [*shut, *others])
                left = room - c.leaf_mm
                if left < corridor_mm - EPS:
                    side = (("north", "south") if c.upright else ("west", "east"))[way_out > 0]
                    out.append(Problem("corridor", f"{c.label} leaves {left:g} mm at its {side} "
                                       f"end with its door open; keep {corridor_mm:g} mm.",
                                       (c.label, side)))  # fmt: skip
        across = 1 - along
        for name in c.columns:
            box = columns[name]
            clear = max(box[across] - c.box_mm[across], c.box_mm[across + 2] - box[across + 2])
            if clear < beside_column_mm - EPS:
                out.append(Problem("column", f"{c.label} has {max(clear, 0):g} mm beside {name}; "
                                   f"keep {beside_column_mm:g} mm.", (c.label, name)))  # fmt: skip
    return out


def _wider(box: Box, across: int) -> Box:
    """A box a little wider one way, so that it overlaps what it only touched."""
    out = list(box)
    out[across] -= _SEAM_MM
    out[across + 2] += _SEAM_MM
    return out[0], out[1], out[2], out[3]


def _room(c: Closure, at: float, way: int, outline: Sequence[Point], shut: Iterable[Box]) -> float:
    """How far it is from an end of an aisle, straight out, to whatever stands there first."""
    along = 1 if c.upright else 0
    lo, hi = c.box_mm[1 - along], c.box_mm[3 - along]
    far = math.inf
    for p, q in _walls(outline):
        if p[along] == q[along] and min(p[1 - along], q[1 - along]) < hi and (
                max(p[1 - along], q[1 - along]) > lo):  # fmt: skip
            gap = (p[along] - at) * way
            if gap >= -EPS:
                far = min(far, gap)
    for box in shut:
        if box[1 - along] < hi - EPS and box[3 - along] > lo + EPS:
            gap = box[along] - at if way > 0 else at - box[along + 2]
            if gap >= -EPS:
                far = min(far, gap)
    return max(far, 0.0)


def _walls(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    return list(zip(outline, (*outline[1:], outline[0]), strict=True))


def _before(door: Keepout, outline: Sequence[Point], way_mm: float) -> Box:
    """A door and the floor in front of it, out from the wall it is in."""
    box = bounding_box(door.outline)

    def off(wall: tuple[Point, Point]) -> tuple[float, float]:
        (ax, ay), (_, by) = wall
        flat = 1 if ay == by else 0  # which of x and y the wall keeps
        at = (ax, ay)[flat]
        lo, hi = sorted((wall[0][1 - flat], wall[1][1 - flat]))
        past = max(lo - box[1 - flat], box[3 - flat] - hi, 0.0)
        reach = box[flat + 2] - box[flat]  # a door is flat against its wall when it is shut
        return past + min(abs(box[flat] - at), abs(box[flat + 2] - at)), reach

    square = [w for w in _walls(outline) if w[0][0] == w[1][0] or w[0][1] == w[1][1]]
    if not square:
        return box
    wall = min(square, key=off)
    flat = 1 if wall[0][1] == wall[1][1] else 0
    at = wall[0][flat]
    out = list(box)
    if box[flat + 2] - at > at - box[flat]:
        out[flat + 2] = max(box[flat + 2], at + way_mm)
    else:
        out[flat] = min(box[flat], at - way_mm)
    return out[0], out[1], out[2], out[3]
