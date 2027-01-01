"""Rooms that aren't rectangles: an L, a U, a wall that steps in and out or one that slants (#994).

The planner takes any room with one outline and no holes. ``check_walls`` says what is wrong with
an outline that isn't one, and ``outside`` gives what the room's bounds take in that the room
doesn't, as boxes. The rows (``planning.floor.rows``) run through the whole of the bounds, and what
is outside takes the positions, the trays and the aisles that would stand in it.

Cabinets and trays stay square to the building where a wall slants. ``outside`` follows such a wall
in steps of up to ``STEP_MM``, always on the room's side of it, and ``clear_spans`` measures exactly
what stays clear of it, which is how cabinets are placed.

>>> room = [(0, 0), (30_000, 0), (30_000, 12_000), (18_000, 12_000), (18_000, 20_000), (0, 20_000)]
>>> check_walls(room)
>>> outside(room)
[(18000, 12000, 30000, 20000)]

The end wall of this one slants in by 3 m. A line of cabinets 1,070 mm deep that keeps 1,200 mm
from it ends where its far corner does:

>>> room = [(0, 0), (30_000, 0), (27_000, 12_000), (0, 12_000)]
>>> [(round(a), round(b)) for a, b in clear_spans(room, 6000, 7070, 1200)]
[(1200, 26996)]
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations, pairwise
from math import ceil, dist, sqrt

from ...geometry.plan import Box, Point, bounding_box, inside, line_spans
from ...precision import fmt
from .rules import RuleError

__all__ = ["STEP_MM", "along_inner_walls", "check_walls", "clear_spans", "inside_parts",
           "outside", "slanted"]  # fmt: skip

STEP_MM = 100.0
"""How far inside a slanted wall the boxes that follow it may reach."""

_MOST_WALLS = 200
_BACK = 0.9999  # the cosine of the sharpest corner: a wall that runs back over the one before
_SQUARE_MM = 1.0  # a wall may be this far off square, as a building model's rounding leaves it


def _at(p: Point) -> str:
    x, y = (fmt(v, "at_mm", commas=True, places=0) for v in p)
    return f"({x}, {y})"


def _walls(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    """The walls in order, without any corner given twice in a row."""
    corners = [p for n, p in enumerate(outline) if p != outline[n - 1]]
    return list(zip(corners, corners[1:] + corners[:1], strict=True))


def slanted(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    """The walls of a room that aren't square to the building.

    Parameters
    ----------
    outline
        The room's corners in order, in millimeters.

    Returns
    -------
    list[tuple[tuple[float, float], tuple[float, float]]]
        Each wall by its two corners; none when all are within a millimeter of square.
    """
    return [(p, q) for p, q in _walls(outline)
            if min(abs(p[0] - q[0]), abs(p[1] - q[1])) > _SQUARE_MM]  # fmt: skip


def check_walls(outline: Sequence[Point]) -> None:
    """Raise a ``RuleError`` for an outline that isn't one closed run of walls.

    Parameters
    ----------
    outline
        The room's corners in order, in millimeters.

    Raises
    ------
    RuleError
        Two walls cross or touch, as they do around a hole. The message names them by their
        corners.
    """
    walls = _walls(outline)
    only = "A room has one outline, whose walls meet only at its corners, and no holes"
    if len(walls) < 3:
        raise RuleError(f"The outline has {len(walls)} walls: give three corners or more.")
    if len(walls) > _MOST_WALLS:
        raise RuleError(f"The outline has {len(walls):,} walls; {_MOST_WALLS} is the most.")
    for (n, one), (m, two) in combinations(enumerate(walls), 2):
        if m == n + 1 or (n == 0 and m == len(walls) - 1):
            # neighbors share a corner, and only that: the second may not run back over the first
            a, b, c = (*one, two[1]) if m == n + 1 else (*two, one[1])
            back = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
            if back > -dist(a, b) * dist(b, c) * _BACK:
                continue
        elif not _meet(one, two):
            continue
        raise RuleError(f"The wall from {_at(one[0])} to {_at(one[1])} meets the wall from "
                        f"{_at(two[0])} to {_at(two[1])}. {only}.")  # fmt: skip


def _meet(one: tuple[Point, Point], two: tuple[Point, Point]) -> bool:
    """Whether two walls share a place."""
    a, b = bounding_box(one), bounding_box(two)
    if any(max(a[k], b[k]) > min(a[k + 2], b[k + 2]) for k in (0, 1)):
        return False

    def sides(wall: tuple[Point, Point], other: tuple[Point, Point]) -> tuple[float, float]:
        """Which side of a wall each end of another is on."""
        (x, y), (x1, y1) = wall
        u, v = (((x1 - x) * (q[1] - y) - (y1 - y) * (q[0] - x)) for q in other)
        return u, v

    return all(u * v <= 0 for u, v in (sides(one, two), sides(two, one)))


def _lines(values: Sequence[float]) -> list[float]:
    """The values in order, those of one wall once."""
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] > _SQUARE_MM:
            out.append(v)
    return out


def outside(outline: Sequence[Point], *, step_mm: float = STEP_MM) -> list[Box]:
    """What a room's bounds take in that the room doesn't.

    Parameters
    ----------
    outline
        The room's corners in order, as ``check_walls`` has them.
    step_mm
        How far inside a slanted wall the boxes that follow it may reach.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Boxes that don't overlap, each as wide as it goes; none for a rectangle. Beside a slanted
        wall they are strips that take in the wall and up to ``step_mm`` of the floor before it.
    """
    walls = slanted(outline)
    xs, ys = (_lines([p[k] for p in outline]) for k in (0, 1))
    out: list[Box] = []
    steps: list[Box] = []
    for b, d in pairwise(ys):
        row: list[Box] = []
        for a, c in pairwise(xs):
            if walls and (cut := _cut((a, b, c, d), walls)):
                steps += _steps((a, b, c, d), cut, outline, step_mm)
                continue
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
    return out + steps


def _cut(box: Box, walls: Sequence[tuple[Point, Point]]) -> list[tuple[Point, Point]]:
    """The pieces of some walls inside a box. No wall ends inside it."""
    out = []
    for p, q in walls:
        lo, hi = 0.0, 1.0  # how far along the wall it goes in and out
        for k in (0, 1):
            far = q[k] - p[k]  # never 0: the wall slants
            a, b = sorted(((box[k] - p[k]) / far, (box[k + 2] - p[k]) / far))
            lo, hi = max(lo, a), min(hi, b)
        if (hi - lo) * dist(p, q) > _SQUARE_MM:
            one, two = ((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])) for t in (lo, hi))
            out.append((one, two))
    return out


def _steps(box: Box, walls: Sequence[tuple[Point, Point]], outline: Sequence[Point],
           step_mm: float) -> list[Box]:  # fmt: skip
    """What is outside the room in a box that slanted walls run through, in strips."""
    # strips across y step along x by what the walls go along x in each, and the other way around
    ways = []
    for axis in (0, 1):
        most = max(abs(q[axis] - p[axis]) / abs(q[1 - axis] - p[1 - axis]) for p, q in walls)
        ways.append((ceil((box[3 - axis] - box[1 - axis]) * most / step_mm), axis))
    count, axis = min(ways)
    lo, long = box[1 - axis], (box[3 - axis] - box[1 - axis]) / count
    out: list[Box] = []
    for n in range(count):
        b, d = lo + n * long, lo + (n + 1) * long
        strip = (box[0], b, box[2], d) if axis == 0 else (b, box[1], d, box[3])
        on = sorted((min(p[axis], q[axis]), max(p[axis], q[axis])) for p, q in _cut(strip, walls))
        at = box[axis]
        gone: list[tuple[float, float]] = []
        for a, c in [*on, (box[axis + 2], box[axis + 2])]:
            if a > at:
                middle = ((at + a) / 2, (b + d) / 2)
                if not inside(middle if axis == 0 else middle[::-1], outline):
                    gone.append((at, a))
            if c > a:
                gone.append((a, c))
            at = max(at, c)
        for a, c in gone:
            last = out[-1] if out else None
            if last and last[axis + 2] >= a and last[1 - axis] == b:
                a = min(last[axis], a)
                c = max(last[axis + 2], c)
                out.pop()
            out.append((a, b, c, d) if axis == 0 else (b, a, d, c))
    return out


def clear_spans(outline: Sequence[Point], near_mm: float, far_mm: float,
                clear_mm: float) -> list[tuple[float, float]]:  # fmt: skip
    """Where a strip of a room along x keeps clear of every wall, measured square to the wall.

    Parameters
    ----------
    outline
        The room's corners in order.
    near_mm, far_mm
        The strip's two sides, such as the front and the rear of a line of cabinets.
    clear_mm
        What to keep clear.

    Returns
    -------
    list[tuple[float, float]]
        From and to along x, in order. Anything as deep as the strip that stands between the two
        keeps clear, and nothing that reaches past them does.
    """
    shut = [s for p, q in _walls(outline) if (s := _reach(p, q, near_mm, far_mm, clear_mm))]
    out = []
    for lo, hi in line_spans(outline, (near_mm + far_mm) / 2, False):
        at = lo
        for a, c in sorted(shut):
            if c > at and a < hi:
                if a > at:
                    out.append((at, a))
                at = c
        if at < hi:
            out.append((at, hi))
    return out


def _reach(p: Point, q: Point, y0: float, y1: float, off: float) -> tuple[float, float] | None:
    """How far along x a wall reaches, with ``off`` all round it, between ``y0`` and ``y1``."""
    if max(p[1], q[1]) + off <= y0 or min(p[1], q[1]) - off >= y1:
        return None
    long = dist(p, q)
    out = []
    for way in (-1, 1):
        x, y = max((p, q), key=lambda e: way * e[0])  # the end that reaches farthest this way
        level = [e[1] for e in (p, q) if e[0] == x]
        if any(y0 <= v <= y1 for v in level) or min(level) < y0 < max(level):
            out.append(x + way * off)
            continue
        at = min((y0, y1), key=lambda v: abs(v - y))  # the side of the strip nearest it
        found = [e[0] + way * sqrt(max(off**2 - (at - e[1]) ** 2, 0)) for e in (p, q)
                 if abs(at - e[1]) <= off]  # fmt: skip
        nx, ny = (q[1] - p[1]) / long, (p[0] - q[0]) / long  # the wall, moved square to itself
        if nx * way < 0:
            nx, ny = -nx, -ny
        (a, b), (c, d) = ((e[0] + off * nx, e[1] + off * ny) for e in (p, q))
        if min(b, d) <= at <= max(b, d) and b != d:
            found.append(a + (c - a) * (at - b) / (d - b))
        out.append(max(found, key=lambda v: way * v))
    return out[0], out[1]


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


def along_inner_walls(gone: Sequence[Box], room: Box, boxes: Sequence[Box],
                      walls: Sequence[tuple[Point, Point]] = ()
                      ) -> list[tuple[str, int, Box]]:  # fmt: skip
    """The strips of floor between cabinets and the walls that stand inside a room's bounds.

    Parameters
    ----------
    gone
        What is ``outside`` the room.
    room
        The room's bounds.
    boxes
        The cabinets' footprints.
    walls
        The room's ``slanted`` walls. A strip before one runs along x or y, whichever is nearer to
        the way the wall goes.

    Returns
    -------
    list[tuple[str, int, tuple[float, float, float, float]]]
        The side of the floor each wall is on, the way its strip runs (0 along x, 1 along y) and
        the strip, for each wall with a cabinet before it.
    """
    out: list[tuple[str, int, Box]] = []
    for g in gone:
        on = next(iter(_cut(g, walls)), None)
        runs = None if on is None else int(
            abs(on[0][1] - on[1][1]) > abs(on[0][0] - on[1][0]))  # fmt: skip
        for side, axis, before in (("east", 0, True), ("west", 0, False),
                                   ("south", 1, True), ("north", 1, False)):  # fmt: skip
            wall, other = g[axis] if before else g[axis + 2], 1 - axis
            if not room[axis] < wall < room[axis + 2] or runs == axis:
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
