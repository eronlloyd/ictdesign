"""Move a row of a planned hall, and see what the rules say of it (#980).

``planning.floor.search`` finds layouts. A designer then wants a row a little further from a
column, or the spare floor in one aisle. ``move_rows`` gives the same layout with rows at other
places: its pods, MDAs and trays go along, its cables are laid again, and every limit and goal is
measured again. What a rule doesn't allow is not refused but listed, with who has to agree to it.

The rows that stand in one line across the hall are moved together, since a pod's trays and the
aisles on either side run past all of them. So they move toward a wall or the next line, never
along themselves.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> request = hall.request()
>>> design = search(**request).best
>>> moved = move_rows(design, {5: 5603}, request)
>>> moved.by_mm
{5: -100, 6: -100, 7: -100, 8: -100}
>>> print(moved.problems[0].message)
The aisle from rows 1 to 4 to rows 5 to 8 is 1,729 mm wide; the least is 1,829 mm. To change it, \
ask: owner.

``row_places`` gives the places worth stopping at, for a page that shows them while a row is
dragged, in the form of ``spaces.placing.targets``.

Places are in the building's coordinates, in millimeters: y to the south for rows that run east to
west, and x to the east for rows that run north to south. A row's place is the low side of its
cabinets.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from itertools import pairwise
from typing import Any

from ...problems import Problem
from ...spaces.placing import Target
from .pods import PodPlan, PodTrays, _centers, _holds, _laid_out, _mda_spots, _spots
from .rows import RowPlan, Spacing, _bands
from .rules import FIXED, RuleError, RuleSet, _broken
from .search import PAST_COLUMNS, Design, _Ask, _Try

__all__ = ["Moved", "move_rows", "row_places"]


@dataclass(frozen=True, slots=True)
class Moved:
    """A layout with rows moved: the ``design``, how far each row that moved went (``by_mm``, by
    its number, toward higher coordinates), and the ``problems``: each rule that the layout now
    breaks."""

    design: Design
    by_mm: Mapping[int, int]
    problems: tuple[Problem, ...]


def move_rows(design: Design, to_mm: Mapping[int, float], request: Mapping[str, Any]) -> Moved:
    """A layout with rows moved across the hall.

    Parameters
    ----------
    design
        The layout, from a search.
    to_mm
        Where each row goes, by the number in its name (5 for *Row 5*): the low side of its
        cabinets in the building's coordinates. The rows in line with it go along.
    request
        What the search was asked (``HallFile.request``), or the same with other rules.

    Returns
    -------
    Moved
        The new layout, and what is wrong with it. The layout given is left as it is.

    Raises
    ------
    RuleError
        There is no such row, two rows of one line go to different places, a line would stand in
        or past another or outside the room, or a pod, an MDA or a cross tray no longer has the
        room it takes.
    """
    plan, ask = design.plan, _ask(request)
    rows = _moved(plan.rows, to_mm)
    made = _again(plan, rows)
    t = _Try(ask, made, design.left_out)
    while t.next_goal():
        pass
    problems = [*_spaced(rows, Spacing.of(ask.rules, ask.rack), ask.rules)]
    for x in ask.rules.limits:
        try:
            got = t._take(x, t.limits)
        except RuleError as e:  # a rack no walk reaches, say
            problems.append(Problem(x.id, str(e), (x.id,), "error"))
            continue
        if not x.met(got):
            problems.append(_broken(x, got))
    if ask.over_rows and (said := ask.over_rows.stopped(made, t.layout, t.cabling)):
        problems.append(Problem(PAST_COLUMNS, said, (), "error"))
    new = Design(ask.cabling(made, t.doors), dict(t.limits), dict(t.goals), design.start,
                 design.left_out)  # fmt: skip
    by = {_row(rows, i, m): b.y_mm - a.y_mm
          for i, (a, b) in enumerate(zip(plan.rows.lines, rows.lines, strict=True))
          if a.y_mm != b.y_mm for m in range(len(rows.rows))}  # fmt: skip
    return Moved(new, dict(sorted(by.items())), tuple(problems))


def row_places(design: Design, row: int, rules: RuleSet) -> list[Target]:
    """The places where a row could stop between the rows on either side: where it stands, at the
    least and the widest aisle, at an aisle as wide as another one in the hall, clear of a column,
    and halfway.

    Parameters
    ----------
    design
        The layout.
    row
        The number in the row's name.
    rules
        The rules, for the sizes to keep.

    Returns
    -------
    list[Target]
        The places, from low to high, with ``why`` for each. ``move_rows`` takes their ``at_mm``
        and refuses none of them, though one may break a rule.

    Raises
    ------
    RuleError
        There is no such row.
    """
    rows = design.plan.rows
    i, s = _line(rows, row), Spacing.of(rules)
    line = rows.lines[i]
    low_mm, high_mm = rows.floor_mm(line)
    deep = high_mm - low_mm
    ahead = line.y_mm - low_mm  # how far the cabinets stand from the low side of their floor
    edges = _edges(rows)
    start, end = edges[i][0], edges[i + 1][1]  # all the floor it could stand on
    first, last = i == 0, i == len(rows.lines) - 1
    low = "the wall" if first else _name(rows, i - 1).lower()
    high = "the wall" if last else _name(rows, i + 1).lower()
    found = [(0, low_mm, "where it stands")]

    def beside(rank: int, gap: int, why: str, *, wall: bool = False) -> None:
        """The places with this much floor on one side, toward a wall or toward other rows."""
        if first == wall:
            found.append((rank, start + gap, f"{why} to {low}"))
        if last == wall:
            found.append((rank, end - gap - deep, f"{why} to {high}"))

    beside(1, s.wall_mm, f"{s.wall_mm:,} mm, the least way,", wall=True)
    beside(1, s.aisle_mm[0], f"{s.aisle_mm[0]:,} mm, the least aisle,")
    beside(3, s.aisle_mm[1], f"{s.aisle_mm[1]:,} mm, the widest aisle,")
    for gap in sorted({b - a for a, b in edges[1:-1]}):
        beside(2, gap, f"{gap:,} mm, as wide as another aisle,")
    for a, b in _bands(rows.room):
        if start <= a and b <= end:
            found.append((1, b + s.beside_column_mm, f"{s.beside_column_mm:,} mm past a column"))
            found.append((1, a - s.beside_column_mm - deep,
                          f"{s.beside_column_mm:,} mm before a column"))  # fmt: skip
    found.append((4, (start + end - deep) // 2, f"halfway from {low} to {high}"))
    axis, off = _across(rows)
    off += ahead

    def fits(at: int) -> bool:
        """Whether every pod, MDA and cross tray still has its room with the line there."""
        try:
            _again(design.plan, _moved(rows, {row: at + off}))
        except RuleError:
            return False
        return True

    best: dict[int, tuple[int, str]] = {}
    for rank, at, why in sorted(found):
        if start <= at <= end - deep:
            best.setdefault(at, (rank, why))
    return [Target(axis, at + off, rank, f"{_name(rows, i)} at {at + off:g} mm", why)
            for at, (rank, why) in sorted(best.items()) if fits(at)]  # fmt: skip


# --- the rows ------------------------------------------------------------------------------


def _ask(request: Mapping[str, Any]) -> _Ask:
    """What a layout is judged by, from what a search is asked."""
    known = {f.name for f in fields(_Ask)}
    usual = {"mda_lines": (), "slack_mm": 0, "standard": "tia", "keep": 1}
    had = {k: v for k, v in request.items() if k in known}
    had |= {"cables": tuple(had["cables"]), "fabrics": tuple(had.get("fabrics", ())),
            "trays": had.get("trays") or PodTrays()}  # fmt: skip
    return _Ask(**{**usual, **had})


def _across(rows: RowPlan) -> tuple[str, float]:
    """The building's axis that rows move along, and where the room starts on it."""
    return ("x", rows.room.origin_mm[0]) if rows.room.turned else ("y", rows.room.origin_mm[1])


def _line(rows: RowPlan, row: int) -> int:
    """Which of the plan's ``lines`` a row stands in."""
    n = (row - 1) // len(rows.rows)
    if row < 1 or n >= len(rows.lines):
        raise RuleError(f"There is no Row {row}: the rows are 1 to "
                        f"{len(rows.lines) * len(rows.rows)}.")  # fmt: skip
    return len(rows.lines) - 1 - n if rows.lines_from_far else n


def _row(rows: RowPlan, line: int, m: int) -> int:
    n = len(rows.lines) - 1 - line if rows.lines_from_far else line
    return rows.row_number(n, m)


def _name(rows: RowPlan, line: int) -> str:
    """A line by its rows."""
    first, last = _row(rows, line, 0), _row(rows, line, len(rows.rows) - 1)
    return f"Row {first}" if first == last else f"Rows {first} to {last}"


def _edges(rows: RowPlan) -> list[tuple[int, int]]:
    """The strips of floor before the first line, between each two and after the last."""
    at = [(0, 0), *(rows.floor_mm(x) for x in rows.lines),
          (rows.room.width_mm, rows.room.width_mm)]  # fmt: skip
    return [(a[1], b[0]) for a, b in pairwise(at)]


def _moved(rows: RowPlan, to_mm: Mapping[int, float]) -> RowPlan:
    """The rows at their new places."""
    off, go = _across(rows)[1], dict[int, int]()
    for row, at in to_mm.items():
        i, y = _line(rows, row), round(at - off)
        if go.setdefault(i, y) != y:
            raise RuleError(f"{_name(rows, i)} stand in one line: give them one place.")
    bands, lines = _bands(rows.room), []
    for i, x in enumerate(rows.lines):
        y, s = go.get(i, x.y_mm), rows.spacing_of(x)
        new = replace(x, y_mm=y)
        lo, hi = rows.floor_mm(new)
        hit = any(a < hi + s.door_swing_mm and lo - s.door_swing_mm < b for a, b in bands)
        lines.append(x if y == x.y_mm else replace(new, touched=hit))
    moved = replace(rows, lines=tuple(lines))
    for i, (a, b) in enumerate(_edges(moved)):
        if a <= b:
            continue
        if i == 0 or i == len(lines):
            raise RuleError(f"{_name(moved, min(i, len(lines) - 1))} would stand outside the room.")
        raise RuleError(f"{_name(moved, i - 1)} and {_name(moved, i).lower()} would stand in each "
                        "other, or change places.")  # fmt: skip
    return moved


def _again(plan: PodPlan, rows: RowPlan) -> PodPlan:
    """The same pods and MDAs on the moved rows, with their cross trays beside them again."""
    spots, center = _spots(rows), _centers(rows)
    for p in plan.pods:
        if not _holds(plan.racks.of(p.block), spots, p.corridor, p.lines):
            raise RuleError(f"Pod {p.number} no longer has room for its cabinets: a column, a wall "
                            "or a reserved area takes their places.")  # fmt: skip
    for m in plan.mdas:
        at = (m.corridor, m.lines)
        if len(_mda_spots(rows, plan.racks, spots, center, m.letter, at)) < plan.racks.mda:
            raise RuleError(f"MDA {m.letter} no longer has room for its cabinets: a column, a wall "
                            "or a reserved area takes their places.")  # fmt: skip
    choice = ([(m.corridor, m.lines) for m in plan.mdas],
              [(p.corridor, p.lines, p.block) for p in plan.pods])  # fmt: skip
    return _laid_out(rows, plan.racks, plan.trays, [choice], one_side=True)[0]


# --- what the rules say --------------------------------------------------------------------


def _spaced(rows: RowPlan, s: Spacing, rules: RuleSet) -> list[Problem]:
    """What is wrong with where the lines stand, by the settings that the search keeps to."""
    out: list[Problem] = []
    have = {x.id: x for x in rules.settings}

    def wrong(rule: str, said: str) -> None:
        x = have.get(rule)
        who = "" if x is None else " It is fixed." if x.ask == FIXED else (
            f" To change it, ask: {x.ask}.")  # fmt: skip
        source = (x.source or f"{x.basis}, tied to {x.tied_to}") if x else ""
        out.append(Problem(rule, said + who, (rule,), "error", source))

    edges, bands, last = _edges(rows), _bands(rows.room), len(rows.lines)
    for i, (a, b) in enumerate(edges):
        if 0 < i < last:
            where = f"The aisle from {_name(rows, i - 1).lower()} to {_name(rows, i).lower()}"
            if b - a < s.aisle_mm[0]:
                wrong("aisle-min", f"{where} is {b - a:,} mm wide; the least is "
                                   f"{s.aisle_mm[0]:,} mm.")  # fmt: skip
            elif b - a > s.aisle_mm[1]:
                wrong("aisle-max", f"{where} is {b - a:,} mm wide; the widest is "
                                   f"{s.aisle_mm[1]:,} mm.")  # fmt: skip
        else:
            where = f"The way from {_name(rows, max(i - 1, 0)).lower()} to the wall"
            if b - a < s.wall_mm:
                wrong("wall", f"{where} is {b - a:,} mm wide; the least is {s.wall_mm:,} mm.")
        for c0, c1 in bands:
            if c0 - s.beside_column_mm < a < c1 and c0 < b < c1 + s.beside_column_mm:
                clear = max(c0 - a, b - c1, 0)
                wrong("beside-column", f"{where} has {clear:,} mm clear beside a column; the least "
                                       f"is {s.beside_column_mm:,} mm.")  # fmt: skip
    for i, x in enumerate(rows.lines):
        deep, (lo, hi) = rows.size_mm(x)[1], rows.floor_mm(x)
        near, far = s.tray_mm if x.front < 0 else (deep - s.tray_mm[1], deep - s.tray_mm[0])
        if any(c0 - s.tray_gap_mm < x.y_mm + far and x.y_mm + near < c1 + s.tray_gap_mm
               for c0, c1 in bands):  # fmt: skip
            wrong("tray-gap", f"The trays over {_name(rows, i).lower()} would run into a column "
                              f"or within {s.tray_gap_mm:,} mm of one.")  # fmt: skip
        out += [Problem("door", f"{_name(rows, i)} would stand in front of {d.name}.", (d.name,),
                        "error") for d in rows.room.doors if d.at_row_ends
                and d.span_mm[0] < hi and lo < d.span_mm[1]]  # fmt: skip
    return out
