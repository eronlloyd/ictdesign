"""Columns estimated for a room with no building model: a longest span in place of a list (#994).

A ``HallColumnGrid`` gives the longest span the structure may have. ``column_grid`` makes the grid
of equal spans with the fewest lines that keep to it (``spaces.structural``). ``settle`` moves those
lines, within the longest span, to where more pods fit. The columns are assumed either way, for the
structural engineer to confirm.

>>> from ictdesign.planning.floor.columns import HallColumnGrid, column_grid
>>> grid = column_grid(HallColumnGrid(12_000), [(0, 0), (50_000, 0), (50_000, 26_000), (0, 26_000)])
>>> grid.spans_x_mm, grid.spans_y_mm
((10000.0, 10000.0, 10000.0, 10000.0, 10000.0), (8666.667, 8666.666, 8666.667))
>>> grid.names
('A1', 'A2', 'A3', 'A4', 'B1', 'B2', 'B3', 'B4')
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap
from ...precision import fmt
from ...spaces.floor import Keepout, Layout
from ...spaces.structural import ColumnGrid, StructuralError, fit_columns
from .outline import outside
from .pod_fit import fit_pods
from .pods import PodPlan, PodRacks, PodTrays
from .rows import Room, Spacing
from .rules import RuleError

__all__ = ["HallColumnGrid", "assumed_note", "column_grid", "columns_in", "settle"]


@dataclass(frozen=True, slots=True)
class HallColumnGrid:
    """The columns to assume where none are known: square, ``size_mm`` a side with their finishes,
    and no more than ``longest_span_mm`` apart or from a wall. ``move`` lets the planner shift the
    lines within that span to fit more pods; they stand evenly otherwise."""

    longest_span_mm: float
    size_mm: float = 600
    move: bool = False

    def __post_init__(self) -> None:
        if not self.longest_span_mm > self.size_mm > 0:
            raise RuleError("longest_span_mm: give a span longer than a column is wide, and a "
                            "column a size over 0.")  # fmt: skip


def column_grid(want: HallColumnGrid, outline: Sequence[Point]) -> ColumnGrid:
    """The grid of equal spans with the fewest lines, over a room's bounds.

    Parameters
    ----------
    want
        The longest span and the size of a column.
    outline
        The room's corners.

    Returns
    -------
    ColumnGrid
        The grid, measured from the corner of the room's bounds.
    """
    x0, y0, x1, y1 = bounding_box(outline)
    return ColumnGrid.even(x1 - x0, y1 - y0, max_span_x_mm=want.longest_span_mm,
                           max_span_y_mm=want.longest_span_mm, column_mm=want.size_mm)  # fmt: skip


def columns_in(grid: ColumnGrid, outline: Sequence[Point]) -> list[Keepout]:
    """The columns of a grid that stand inside a room's walls, named by their grid lines.

    Parameters
    ----------
    grid
        The grid, from the corner of the room's bounds.
    outline
        The room's corners.

    Returns
    -------
    list[Keepout]
        The columns. One that would stand in a wall is left to the wall.
    """
    x0, y0, *_ = bounding_box(outline)
    walls = outside(outline)
    out = []
    for name, (a, b, c, d) in zip(grid.names, grid.boxes, strict=True):
        box = (a + x0, b + y0, c + x0, d + y0)
        if not any(boxes_overlap(box, w) for w in walls):
            corners = ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3]))
            out.append(Keepout(name, corners, "column"))
    return out


def _with(layout: Layout, grid: ColumnGrid) -> Layout:
    """The room with this grid's columns in place of its own."""
    floor = layout.floor
    others = [k for k in floor.keepouts if k.kind != "column"]
    return replace(layout, floor=replace(
        floor, keepouts=[*columns_in(grid, floor.outline), *others]))  # fmt: skip


def settle(layout: Layout, want: HallColumnGrid, spacings: Sequence[Spacing], racks: PodRacks,
           trays: PodTrays, *, rows_along: str = "xy",
           mda_lines: Sequence[int] = (1, 2)) -> Layout:  # fmt: skip
    """A room with its assumed columns where the most pods fit.

    The most pods are found with no columns at all, and the lines are then moved, no span longer
    than the longest, to miss those cabinets and trays (``spaces.structural.fit_columns``). The even
    grid stays unless a moved one holds more pods. Pods are counted before any cable is laid.

    Parameters
    ----------
    layout
        The empty room, with its even grid.
    want
        The longest span and the size of a column.
    spacings
        The sizes the search will try, the rules' own first. The lines are moved to suit those.
    racks, trays, mda_lines
        As ``pod_fit.fit_pods`` takes them.
    rows_along
        The ways the rows may run, ``"x"``, ``"y"`` or ``"xy"``.

    Returns
    -------
    Layout
        The room, with the columns to plan around.
    """

    def plans(room: Layout, some: Sequence[Spacing]) -> Iterator[PodPlan]:
        for axis in rows_along:
            for s in some:
                try:
                    yield fit_pods(Room.of(room, axis), s, racks, trays, mda_lines=mda_lines).best
                except RuleError:
                    continue

    def most(room: Layout, some: Sequence[Spacing]) -> int:
        return max((len(p.pods) for p in plans(room, some)), default=0)

    own = spacings[:1]
    count = most(layout, own)
    others = [k for k in layout.floor.keepouts if k.kind != "column"]
    bare = replace(layout, floor=replace(layout.floor, keepouts=others))
    best = layout
    for plan in plans(bare, own):
        if len(plan.pods) > count:
            for grid in _moved(plan, bare, want):
                room = _with(layout, grid)
                if (got := most(room, own)) > count:
                    best, count = room, got
    return best if best is not layout and count > most(layout, spacings) else layout


def _moved(plan: PodPlan, room: Layout, want: HallColumnGrid) -> Iterator[ColumnGrid]:
    """Grids that miss what they can of a plan made with no columns: its cabinets and the working
    floor before and behind them, then only the cabinets."""
    x0, y0, x1, y1 = bounding_box(room.floor.outline)
    s = plan.rows.spacing

    def here(box: Sequence[float]) -> Box:
        a, b, c, d = plan.rows.room.in_building((box[0], box[1], box[2], box[3]))
        return a - x0, b - y0, c - x0, d - y0

    lines = [plan.rows.floor_mm(x) for x in plan.rows.numbered]
    cabinets = [here((a, lines[n][0], c, lines[n][1]))
                for n, *_, (a, _, c, _) in plan.rows.positions()]  # fmt: skip
    swing = [here((a, lines[n][0] - s.door_swing_mm, c, lines[n][1] + s.door_swing_mm))
             for n, *_, (a, _, c, _) in plan.rows.positions()]  # fmt: skip
    over = [(a - x0, b - y0, c - x0, d - y0) for w in plan.pathways()
            for t in w.tray_tiers() for a, b, c, d in t.boxes()]  # fmt: skip
    span = (want.longest_span_mm / 2, want.longest_span_mm)
    for boxes in (swing, cabinets):
        try:
            yield fit_columns(x1 - x0, y1 - y0, cabinets=boxes, keep_clear=over, span_x_mm=span,
                              span_y_mm=span, column_mm=want.size_mm, gap_mm=s.column_gap_mm,
                              clear_gap_mm=s.tray_gap_mm).grid  # fmt: skip
        except StructuralError:  # no lines keep to the spans
            continue


def assumed_note(layout: Layout) -> str:
    """What to say of a room whose columns are assumed: how many there are, how far apart, and who
    confirms them.

    Parameters
    ----------
    layout
        The room, empty or laid out.

    Returns
    -------
    str
        The words.
    """
    boxes = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "column"]
    if not boxes:
        return ("the room is taken to need no columns, since no span is over the longest: the "
                "structural engineer has to confirm it.")  # fmt: skip
    bounds = layout.floor.bounds
    longest = []
    for k in (0, 1):
        at = sorted({round((b[k] + b[k + 2]) / 2, 3) for b in boxes})
        stops = [bounds[k], *at, bounds[k + 2]]
        longest.append(max(b - a for a, b in pairwise(stops)))
    x, y = (fmt(v / 1000, "span_m", places=2) for v in longest)
    many = f"{len(boxes)} column{'s are' if len(boxes) > 1 else ' is'}"
    return (f"{many} assumed, with spans of up to {x} by {y}: the structural engineer has to "
            "confirm where they stand and their size.")  # fmt: skip
