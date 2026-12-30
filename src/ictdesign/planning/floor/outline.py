"""Rooms that aren't rectangles: an L, a U or a wall that steps in and out (#994).

The planner takes any room whose walls are square to the building. ``check_walls`` says what is
wrong with an outline that isn't, and ``outside`` gives what the room's bounds take in that the room
doesn't, as boxes. The rows (``planning.floor.rows``) run through the whole of the bounds, and what
is outside takes the positions, the trays and the aisles that would stand in it.

>>> room = [(0, 0), (30_000, 0), (30_000, 12_000), (18_000, 12_000), (18_000, 20_000), (0, 20_000)]
>>> check_walls(room)
>>> outside(room)
[(18000, 12000, 30000, 20000)]
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations, pairwise
from math import dist

from ...geometry.plan import Box, Point, bounding_box, inside
from ...precision import fmt
from .rules import RuleError

__all__ = ["along_inner_walls", "check_walls", "inside_parts", "outside"]

_MOST_WALLS = 200
_SQUARE_MM = 1.0  # a wall may be this far off square, as a building model's rounding leaves it


def _at(p: Point) -> str:
    x, y = (fmt(v, "at_mm", commas=True, places=0) for v in p)
    return f"({x}, {y})"


def _walls(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    """The walls in order, without any corner given twice in a row."""
    corners = [p for n, p in enumerate(outline) if p != outline[n - 1]]
    return list(zip(corners, corners[1:] + corners[:1], strict=True))


def check_walls(outline: Sequence[Point]) -> None:
    """Raise a ``RuleError`` for an outline that isn't one closed run of square walls.

    Parameters
    ----------
    outline
        The room's corners in order, in millimeters.

    Raises
    ------
    RuleError
        A wall is slanted, or two walls cross or touch, as they do around a hole. The message
        names the walls by their corners.
    """
    walls = _walls(outline)
    only = "Only rooms with square walls are planned"
    if len(walls) < 4:
        raise RuleError(f"The outline has {len(walls)} walls. {only}: give four corners or more.")
    if len(walls) > _MOST_WALLS:
        raise RuleError(f"The outline has {len(walls):,} walls; {_MOST_WALLS} is the most.")
    for p, q in walls:
        if min(abs(p[0] - q[0]), abs(p[1] - q[1])) > _SQUARE_MM:
            raise RuleError(f"The wall from {_at(p)} to {_at(q)} is slanted. {only}.")
    for (n, one), (m, two) in combinations(enumerate(walls), 2):
        if m == n + 1 or (n == 0 and m == len(walls) - 1):
            # neighbors share a corner, and only that: the second may not run back over the first
            a, b, c = (*one, two[1]) if m == n + 1 else (*two, one[1])
            back = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
            if back > -dist(a, b) * dist(b, c) / 2:
                continue
        elif not _meet(one, two):
            continue
        raise RuleError(f"The wall from {_at(one[0])} to {_at(one[1])} meets the wall from "
                        f"{_at(two[0])} to {_at(two[1])}. {only}, with one outline and no "
                        "holes.")  # fmt: skip


def _meet(one: tuple[Point, Point], two: tuple[Point, Point]) -> bool:
    """Whether two square walls share a place."""
    a, b = bounding_box(one), bounding_box(two)
    return all(max(a[k], b[k]) <= min(a[k + 2], b[k + 2]) for k in (0, 1))


def _lines(values: Sequence[float]) -> list[float]:
    """The values in order, those of one wall once."""
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > _SQUARE_MM:
            out.append(v)
    return out


def outside(outline: Sequence[Point]) -> list[Box]:
    """What a room's bounds take in that the room doesn't.

    Parameters
    ----------
    outline
        The room's corners in order, square as ``check_walls`` has them.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Boxes that don't overlap, each as wide as it goes; none for a rectangle.
    """
    xs, ys = (_lines([p[k] for p in outline]) for k in (0, 1))
    out: list[Box] = []
    for b, d in pairwise(ys):
        row: list[Box] = []
        for a, c in pairwise(xs):
            if inside(((a + c) / 2, (b + d) / 2), outline):
                continue
            if row and row[-1][2] == a:
                row[-1] = (row[-1][0], b, c, d)
            else:
                row.append((a, b, c, d))
        for box in row:  # one that goes on down from the strip above is the same box
            above = next((n for n, o in enumerate(out)
                          if o[3] == b and (o[0], o[2]) == (box[0], box[2])), None)  # fmt: skip
            if above is None:
                out.append(box)
            else:
                out[above] = (out[above][0], out[above][1], box[2], d)
    return out


def inside_parts(box: Box, gone: Sequence[Box], axis: int) -> list[Box]:
    """The parts of a strip of floor that are inside a room's walls.

    Parameters
    ----------
    box
        The strip, within the room's bounds.
    gone
        What is ``outside`` the room.
    axis
        The way the strip runs: 0 along x, 1 along y.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Its parts in order along it, each as wide as the walls leave it. The box itself in a
        rectangle.
    """
    other = 1 - axis
    lo, hi = box[axis], box[axis + 2]
    cuts = sorted({lo, hi, *(v for g in gone for v in (g[axis], g[axis + 2]) if lo < v < hi)})
    out: list[Box] = []
    for a, b in pairwise(cuts):
        ends = [box[other], box[other + 2]]
        open_, at = [], ends[0]
        for g in sorted((g for g in gone if g[axis] < b and g[axis + 2] > a),
                        key=lambda g: g[other]):  # fmt: skip
            open_.append((at, min(g[other], ends[1])))
            at = max(at, g[other + 2])
        open_.append((at, ends[1]))
        c, d = max(open_, key=lambda s: s[1] - s[0])
        if d <= c:
            continue
        part = (a, c, b, d) if axis == 0 else (c, a, d, b)
        last = out[-1] if out else None
        if last and last[axis + 2] == a and (last[other], last[other + 2]) == (c, d):
            out[-1] = (*last[:2], *part[2:])
        else:
            out.append(part)
    return out


def along_inner_walls(gone: Sequence[Box], room: Box,
                      boxes: Sequence[Box]) -> list[tuple[str, int, Box]]:  # fmt: skip
    """The strips of floor between cabinets and the walls that stand inside a room's bounds.

    Parameters
    ----------
    gone
        What is ``outside`` the room.
    room
        The room's bounds.
    boxes
        The cabinets' footprints.

    Returns
    -------
    list[tuple[str, int, tuple[float, float, float, float]]]
        The side of the floor each wall is on, the way its strip runs (0 along x, 1 along y) and
        the strip, for each wall with a cabinet before it.
    """
    out: list[tuple[str, int, Box]] = []
    for g in gone:
        for side, axis, before in (("east", 0, True), ("west", 0, False),
                                   ("south", 1, True), ("north", 1, False)):  # fmt: skip
            wall, other = g[axis] if before else g[axis + 2], 1 - axis
            if not room[axis] < wall < room[axis + 2]:
                continue
            facing = [b for b in boxes if b[other] < g[other + 2] and b[other + 2] > g[other]]
            near = [b[axis + 2] for b in facing if b[axis + 2] <= wall] if before else [
                b[axis] for b in facing if b[axis] >= wall]  # fmt: skip
            if not near:
                continue
            lo, hi = (max(near), wall) if before else (wall, min(near))
            box = (lo, g[1], hi, g[3]) if axis == 0 else (g[0], lo, g[2], hi)
            if lo < hi:
                out.append((side, other, box))
    return out
