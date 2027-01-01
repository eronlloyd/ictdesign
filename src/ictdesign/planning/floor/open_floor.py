"""The largest open floor left in a laid-out hall: room for a lift, staging or a test bench (#994).

``open_floor`` gives the largest rectangle, square to the building, that nothing in a
``spaces.floor.Layout`` needs: not a rack or the working floor around it, a column or any other
keepout, the way in at a door, or a corridor. A corridor is a gap between racks that runs clear
across the floor, and is no wider than ``corridor_mm``; a wider one is open floor with racks on both
sides. Every rectangle is looked at, to the millimeter, so nothing larger is missed.
``floor_left_m2`` adds up all of the open floor.

A rule file reads its area as the measure ``open_floor_m2`` (``planning.floor.rules``).

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> column = Keepout("A1", rect(6000, 2000, 400, 400), "column")
>>> hall = Layout(Floor("Hall", rect(0, 0, 10_000, 5000), [column]))
>>> open_floor(hall)
(0, 0, 6000, 5000)
>>> open_floor(hall, shortest_side_mm=5500) is None
True
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from itertools import pairwise

from ...geometry.plan import Box, bounding_box, grow_box
from ...spaces.floor import Layout
from .rules import RuleError
from .walks import _doorstep, _merged, _outside, _stands, _whole

__all__ = ["floor_left_m2", "open_floor"]


def open_floor(layout: Layout, *, shortest_side_mm: float = 0, work_mm: float = 1200,
               door_mm: float = 3000, corridor_mm: float = 3050) -> Box | None:  # fmt: skip
    """The largest rectangle of floor nothing needs.

    Parameters
    ----------
    layout
        The layout.
    shortest_side_mm
        The least either side may be, such as the length of a lift and the room to turn it.
    work_mm
        The floor kept clear on every side of a rack.
    door_mm
        How far the way in at a door reaches into the room, over the door's width.
    corridor_mm
        The widest gap between racks, all the way across the floor, that counts as a corridor.

    Returns
    -------
    tuple[float, float, float, float] | None
        The rectangle, (x0, y0, x1, y1) in mm, the first from the top left of those as large. None
        when there is none.

    Raises
    ------
    RuleError
        A size is negative.
    """
    if min(shortest_side_mm, work_mm, door_mm, corridor_mm) < 0:
        raise RuleError("The sizes of open floor can't be negative.")
    room = _whole(layout.floor.bounds, out=False)
    best, most = None, 0.0
    for a, b, c, d in _rectangles(room, _needed(layout, room, work_mm, door_mm, corridor_mm)):
        area = (c - a) * (d - b)
        if min(c - a, d - b) < shortest_side_mm or area < most:
            continue
        if best is None or area > most or (b, a) < (best[1], best[0]):
            best, most = (a, b, c, d), area
    return best


def floor_left_m2(layout: Layout, *, work_mm: float = 1200, door_mm: float = 3000,
                  corridor_mm: float = 3050) -> float:  # fmt: skip
    """All the floor nothing needs, in every piece of it, however small.

    Parameters
    ----------
    layout
        The layout.
    work_mm, door_mm, corridor_mm
        As ``open_floor`` has them.

    Returns
    -------
    float
        The floor in m². A reserved area is needed, so it isn't counted; nor is up to
        ``outline.STEP_MM`` of it beside a wall that isn't square to the building.

    Raises
    ------
    RuleError
        As ``open_floor``.
    """
    if min(work_mm, door_mm, corridor_mm) < 0:
        raise RuleError("The sizes of open floor can't be negative.")
    room = _whole(layout.floor.bounds, out=False)
    x0, y0, x1, y1 = room
    boxes = sorted((b for b in _needed(layout, room, work_mm, door_mm, corridor_mm)
                    if b[0] < x1 and b[2] > x0), key=lambda b: b[0])  # fmt: skip
    ys = sorted({y0, y1, *(min(max(v, y0), y1) for b in boxes for v in b[1::2])})
    left = 0.0
    for low, high in pairwise(ys):
        open_, x = 0.0, x0
        for a, b, c, d in boxes:
            if b < high and d > low:
                open_ += max(a - x, 0)
                x = max(x, c)
        left += (open_ + max(x1 - x, 0)) * (high - low)
    return left / 1e6


def _needed(layout: Layout, room: Box, work_mm: float, door_mm: float,
            corridor_mm: float) -> list[Box]:  # fmt: skip
    """The floor something needs: racks, the floor around them, keepouts, ways in, corridors."""
    floor = layout.floor
    racks = _merged(_whole(r.box_mm) for r in layout.racks)
    taken = _outside(floor.outline)
    taken += [_whole(grow_box(b, work_mm)) for b in racks]
    taken += _corridors(layout, room, corridor_mm)
    for k in floor.keepouts:
        if not k.on_floor:
            continue
        box = _whole(bounding_box(k.outline))
        taken += [box] if k.kind == "door" else [_whole(b) for b in _stands(k)]
        if k.kind == "door":
            (x, y), (wx, wy) = _doorstep(box, floor.outline, door_mm)
            taken.append((box[0], min(y, wy), box[2], max(y, wy)) if x == wx
                         else (min(x, wx), box[1], max(x, wx), box[3]))  # fmt: skip
    return taken


def _corridors(layout: Layout, room: Box, widest_mm: float) -> list[Box]:
    """The gaps between racks that run clear across the floor, along either axis the racks'
    rows take."""
    out: list[Box] = []
    for facing, k in ((("north", "south"), 0), (("east", "west"), 1)):
        if not any(r.facing in facing for r in layout.racks):
            continue
        end = None
        for b in sorted(_whole(r.box_mm) for r in layout.racks) if k == 0 else sorted(
                (_whole(r.box_mm) for r in layout.racks), key=lambda b: b[1]):  # fmt: skip
            if end is not None and 0 < b[k] - end <= widest_mm:
                out.append((end, room[1], b[k], room[3]) if k == 0
                           else (room[0], end, room[2], b[k]))  # fmt: skip
            end = b[k + 2] if end is None else max(end, b[k + 2])
    return out


def _rectangles(room: Box, taken: Iterable[Box]) -> Iterator[Box]:
    """Every open rectangle that can't grow on any side (and some that can)."""
    x0, y0, x1, y1 = room
    boxes = [b for b in taken if b[0] < x1 and b[2] > x0 and b[1] < y1 and b[3] > y0]
    xs = sorted({x0, x1, *(min(max(v, x0), x1) for b in boxes for v in b[::2])})
    ys = sorted({y0, y1, *(min(max(v, y0), y1) for b in boxes for v in b[1::2])})
    top = [y0] * (len(xs) - 1)  # for each column of cells, how far up it is open from here
    for low, high in pairwise(ys):
        for a, b, c, d in boxes:
            if b < high and d > low:
                for i, (s, e) in enumerate(pairwise(xs)):
                    if a < e and c > s:
                        top[i] = high
        standing: list[tuple[float, float]] = []  # where each run begins, and its top
        for x, up in zip(xs, [*top, high], strict=True):
            begin = x
            while standing and standing[-1][1] <= up:
                begin, y = standing.pop()
                if y < high and begin < x:
                    yield begin, y, x, high
            standing.append((begin, up))
