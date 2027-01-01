"""One hall's rows mirrored into another, checked there, or fitted to both at once (#994).

Buildings often have two data halls that mirror each other. The first is laid out, and the second
takes the same layout the other way round. The second hall is seldom a perfect mirror: a door
stands a few meters off, or a column has moved. Three steps:

1. ``mirror(plan, room)`` puts a plan's lines and rows into the second room, reversed along the
   building's x (halls side by side, east and west) or y (north and south). Cabinets are lost to
   the second room's own columns, not the first's. Line 1, row 1 and place 1 stay the mirror image
   of the first hall's.
2. ``misfits(plan)`` lists what a room has against a plan: a line in front of a door, a column in a
   tray's path, an aisle or a corridor too narrow beside a column.
3. ``row_plans_for_both(one, two, spacing)`` fits both rooms at once, around the columns and doors
   of either, so that the two stay true mirrors and nothing stands in a door of the second.

A cabinet itself is not mirrored: its front faces the mirrored way, and its doors, hinges and
ports are where the maker put them.

>>> from ictdesign.planning.floor.rows import Door, Room, Spacing, row_plans
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> west = Room(20_000, 11_000, doors=(Door("1-1", (9000, 10_800), True),))
>>> east = Room(20_000, 11_000, doors=(Door("2-1", (4000, 5800), True),))
>>> first = row_plans(west, sizes)[0]
>>> second = mirror(first, east)
>>> [p.message for p in misfits(second)]
['Line 2 stands 1.07 m into the opening of door 2-1.']
>>> a, b = row_plans_for_both(west, east, sizes)[0]
>>> misfits(a), misfits(b), (first.cabinets, a.cabinets, b.cabinets)
([], [], (78, 52, 52))
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import pairwise

from ...problems import Problem
from .rows import (
    Box,
    Line,
    Room,
    RowPlan,
    Spacing,
    Span,
    _bands,
    _gaps,
    row_plans,
)
from .rules import RuleError

__all__ = ["SAME_SIZE_MM", "mirror", "mirror_room", "misfits", "row_plans_for_both"]

SAME_SIZE_MM = 2
"""How much two rooms' sizes may differ and still mirror each other: what rounding a model's
walls to whole millimeters can add."""


def _along(room: Room, axis: str) -> bool:
    """Whether reversing the building's ``axis`` reverses the rows, not the lines' order."""
    if axis not in ("x", "y"):
        raise RuleError('A layout is mirrored along the building\'s "x" or "y".')
    return (axis == "y") == room.turned


def _back(span: Span, size: int) -> Span:
    return size - span[1], size - span[0]


def mirror_room(room: Room, axis: str = "x") -> Room:
    """A room with its columns, doors and areas reversed along one of the building's axes.

    Parameters
    ----------
    room
        The room.
    axis
        ``"x"`` for halls side by side, east and west; ``"y"`` for halls north and south.

    Returns
    -------
    Room
        The mirrored room, at the same corner of the building.

    Raises
    ------
    RuleError
        ``axis`` is not an axis.
    """
    along = _along(room, axis)
    size = room.length_mm if along else room.width_mm

    def box(c: Box) -> Box:
        if along:
            return size - c[2], c[1], size - c[0], c[3]
        return c[0], size - c[3], c[2], size - c[1]

    doors = [d if d.at_row_ends == along else replace(d, span_mm=_back(d.span_mm, size))
             for d in room.doors]  # fmt: skip
    doors.sort(key=lambda d: (d.at_row_ends, d.span_mm, d.name))
    return replace(room, columns=tuple(sorted(box(c) for c in room.columns)), doors=tuple(doors),
                   areas=tuple(sorted(box(c) for c in room.areas)),
                   missing=tuple(sorted(box(c) for c in room.missing)),
                   outline=tuple((size - x, y) if along else (x, size - y)
                                 for x, y in room.outline))  # fmt: skip


def _alike(one: Room, two: Room) -> None:
    sizes = [(r.length_mm, r.width_mm) for r in (one, two)]
    if any(abs(a - b) > SAME_SIZE_MM for a, b in zip(*sizes, strict=True)):
        said = " and ".join(f"{a / 1000:g} by {b / 1000:g} m" for a, b in sizes)
        raise RuleError(f"Only rooms of one size mirror each other; these are {said}.")
    if one.turned != two.turned:
        raise RuleError("The rows of both rooms have to run along the same axis of the building.")


def _in(room: Room, plan: RowPlan) -> RowPlan:
    """A plan's lines and rows in this room, each line marked as this room's columns have it."""
    swing = plan.spacing.door_swing_mm

    def touched(line: Line) -> bool:
        y, depth = line.y_mm, plan.size_mm(line)[1]
        return any(b < y + depth + swing and d > y - swing for _, b, _, d in room.columns)

    return replace(plan, room=room, lines=tuple(
        replace(line, touched=touched(line)) for line in plan.lines))  # fmt: skip


def mirror(plan: RowPlan, room: Room, axis: str = "x", *, of: str = "") -> RowPlan:
    """A plan's lines and rows, reversed, in another room of the same size.

    Parameters
    ----------
    plan
        The first room's plan.
    room
        The second room.
    axis
        The building's axis to reverse: ``"x"`` for halls side by side, east and west; ``"y"`` for
        halls north and south of each other.
    of
        The name of the first room's layout, for the second one to say what it was mirrored from
        (``Layout.mirrored_from``).

    Returns
    -------
    RowPlan
        The plan in the second room, numbered as the first one's mirror image. For numbers that
        start from the same corner in both halls, ``replace`` its ``rows_from_far`` and
        ``lines_from_far`` with the first plan's. It may not fit there: see ``misfits``.

    Raises
    ------
    RuleError
        The rooms differ in size, their rows run along different axes, or ``axis`` is not an axis.
    """
    _alike(plan.room, room)
    if _along(room, axis):
        rows = tuple(replace(r, x_mm=room.length_mm - r.x_mm - plan.long_mm(r))
                     for r in reversed(plan.rows))  # fmt: skip
        new = replace(plan, rows=rows, rows_from_far=not plan.rows_from_far)
    else:
        lines = tuple(replace(x, y_mm=room.width_mm - x.y_mm - plan.size_mm(x)[1], front=-x.front)
                      for x in reversed(plan.lines))  # fmt: skip
        new = replace(plan, lines=lines, lines_from_far=not plan.lines_from_far)
    return _in(room, replace(new, mirror_of=of or plan.mirror_of))


# --- what a room has against a plan --------------------------------------------------------


def _m(mm: float) -> str:
    return f"{mm / 1000:g} m"


def misfits(plan: RowPlan, *, aisles_mm: Sequence[int] = ()) -> list[Problem]:
    """What a plan's room has against it, under the plan's own sizes. Positions that columns take
    are not misfits: ``RowPlan.lost`` counts those.

    Parameters
    ----------
    plan
        The plan, such as one from ``mirror``.
    aisles_mm
        The narrowest aisle beside each line, in the lines' order, where some lines of a hall that
        mixes blocks need a wider one than the plan's sizes say (``mixed.MixedRacks.aisles_mm``).

    Returns
    -------
    list[Problem]
        One for each line in front of a door (``door``), line or row over an expansion joint of the
        building (``joint``), line whose tray a column stands in
        (``tray``), aisle (``aisle``) or corridor (``corridor``) too narrow, too wide or shut by a
        column, and row outside the lengths allowed (``row``). ``refs`` holds the numbers of the
        lines or rows, from 1 as the plan numbers them. Empty when the plan fits.
    """
    r, s = plan.room, plan.spacing
    count, cuts = len(plan.lines), len(plan.rows)
    line_no = [count - n if plan.lines_from_far else n + 1 for n in range(count)]
    row_no = [cuts - n if plan.rows_from_far else n + 1 for n in range(cuts)]
    ys = [(x.y_mm, x.y_mm + plan.size_mm(x)[1]) for x in plan.lines]
    xs = [(q.x_mm, q.x_mm + plan.long_mm(q)) for q in plan.rows]
    out: list[Problem] = []
    for d in r.doors:
        kind, spans, numbers = ("Line", ys, line_no) if d.at_row_ends else ("Row", xs, row_no)
        for (a, b), n in zip(spans, numbers, strict=True):
            if (over := min(b, d.span_mm[1]) - max(a, d.span_mm[0])) > 0:
                into = f"over {d.name}, an expansion joint" if d.joint else (
                    f"into the opening of door {d.name}")  # fmt: skip
                out.append(Problem("joint" if d.joint else "door",
                                   f"{kind} {n} stands {_m(over)} {into}.", (n,)))  # fmt: skip
    for line, (y0, y1), n in zip(plan.lines, ys, line_no, strict=True):
        near, far = plan.spacing_of(line).tray_mm
        t0, t1 = (y0 + near, y0 + far) if line.front < 0 else (y1 - far, y1 - near)
        hits = [c for c in r.columns if c[1] < t1 + s.tray_gap_mm and c[3] > t0 - s.tray_gap_mm]
        if hits:
            x, y, *_ = r.in_building(hits[0])
            more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
            out.append(Problem("tray", f"Line {n}\'s tray has no clear path: a column stands in it "
                                       f"at x {_m(x)}, y {_m(y)}{more}.", (n,)))  # fmt: skip
    bands, gaps, beside = _bands(r), _gaps(r), s.beside_column_mm

    def past(a: int, b: int) -> int:  # along an aisle, on the wider side of each column
        return min((max(c0 - a, b - c1) for c0, c1 in bands if c0 < b and c1 > a), default=beside)

    def through(a: int, b: int) -> int:  # along a corridor, in the widest strip with no column
        return max((min(b, g1) - max(a, g0) for g0, g1 in gaps), default=0)

    aisles = [s.aisle_mm] * max(count - 1, 0)
    if aisles_mm:
        need = [max(s.aisle_mm[0], *two) for two in pairwise(aisles_mm)]
        aisles = [(n, max(n, s.aisle_mm[1])) for n in need]
    corridors = [s.corridor_mm] * max(cuts - 1, 0)
    out += _ways("aisle", "line", ys, line_no, r.width_mm, aisles, s.wall_mm, past, beside)
    out += _ways("corridor", "row", xs, row_no, r.length_mm, corridors, s.wall_mm, through)
    fewest, most = s.row_cabinets
    out += [Problem("row", f"Row {n} has {q.cabinets} positions; {fewest} to {most} are allowed.",
                    (n,)) for q, n in zip(plan.rows, row_no, strict=True)
            if not fewest <= q.cabinets <= most]  # fmt: skip
    return out


def _ways(kind: str, of: str, spans: list[Span], numbers: list[int], size: int,
          allowed: Sequence[Span],
          wall: int, clear: Callable[[int, int], int],
          beside: int = 0) -> list[Problem]:  # fmt: skip
    """The aisles between lines, or the corridors between rows, that are not as they should be:
    ``allowed`` has the widths of each, ``clear`` is the way left past the columns between two
    places, ``beside`` what it has to be (the way's own least width when 0)."""
    edges = [0, *(v for span in spans for v in span), size]
    out = []
    for i, (a, b) in enumerate(zip(edges[::2], edges[1::2], strict=True)):
        refs = tuple(sorted(numbers[j] for j in (i - 1, i) if 0 <= j < len(spans)))
        between = len(refs) == 2
        least, most = allowed[i - 1] if between else (wall, size)
        name = "The room"
        if refs:
            name = (f"The {kind} between {of}s {refs[0]} and {refs[1]}" if between else
                    f"The way along the wall beside {of} {refs[0]}")  # fmt: skip
        need = beside or least
        if not least <= b - a <= most:
            bound = f"at least {_m(least)}" if b - a < least else f"at most {_m(most)}"
            text = f"{name} is {_m(b - a)} wide; it has to be {bound}."
        elif (left := clear(a, b)) < need:
            text = f"{name} has {_m(max(left, 0))} clear past a column; {_m(need)} is needed."
        else:
            continue
        out.append(Problem(kind, text, refs))
    return out


def row_plans_for_both(one: Room, two: Room, spacing: Spacing, axis: str = "x", *,
                       pairs: bool = False,
                       worth: Callable[[int], float] | None = None,
                       ) -> list[tuple[RowPlan, RowPlan]]:  # fmt: skip
    """Rows that fit two rooms at once, each the other's mirror image, the most cabinets first.

    The search runs in the first room with the second one's columns and doors mirrored into it. So
    every line and row is clear of both rooms' doors, and each room loses only the positions its
    own columns take. As with ``row_plans``, nothing is left out: a line that is not found does not
    fit both.

    Parameters
    ----------
    one, two
        The rooms.
    spacing
        The sizes to keep, in both.
    axis
        The building's axis that is reversed, as ``mirror`` takes it.
    pairs, worth
        As ``fit_rows`` takes them.

    Returns
    -------
    list[tuple[RowPlan, RowPlan]]
        The first room's plan and the second's, for each way ``fit_lines`` finds.

    Raises
    ------
    RuleError
        The rooms can't mirror each other, as for ``mirror``.
    """
    _alike(one, two)
    other = mirror_room(two, axis)
    doors = {(d.span_mm, d.at_row_ends): d for d in (*other.doors, *one.doors)}
    both = replace(one, length_mm=min(one.length_mm, two.length_mm),
                   width_mm=min(one.width_mm, two.width_mm),
                   columns=tuple(sorted({*one.columns, *other.columns})),
                   areas=tuple(sorted({*one.areas, *other.areas})),
                   missing=tuple(sorted({*one.missing, *other.missing})),
                   doors=tuple(doors.values()))  # fmt: skip
    out = []
    for plan in row_plans(both, spacing, pairs=pairs, worth=worth):
        first = _in(one, plan)
        out.append((first, mirror(first, two, axis)))
    return sorted(out, key=lambda p: (-p[0].cabinets - p[1].cabinets, len(p[0].lines)))
