"""Columns estimated for a room with no building model: a longest span in place of a list (#994).

A ``HallColumnGrid`` gives the longest span the structure may have. ``column_grid`` makes the grid
of equal spans with the fewest lines that keep to it (``spaces.structural``). ``settle`` moves those
lines, within the longest span, to where more pods fit. The columns are assumed either way, for the
structural engineer to confirm. Name the ``framing`` that carries the building and ``column_sizes``
also works out first sizes for the grid, with ``spaces.structural``'s load and depth checks.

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

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap
from ...precision import fmt
from ...spaces.floor import Keepout, Layout
from ...spaces.structural import (
    ColumnGrid,
    Estimate,
    Framing,
    StructuralError,
    fit_columns,
    framing,
)
from .outline import outside
from .pod_fit import fit_pods
from .pods import PodPlan, PodRacks, PodTrays
from .rows import Room, Spacing
from .rules import RuleError

__all__ = ["HallColumnGrid", "assumed_note", "column_grid", "column_sizes", "columns_in",
           "grid_of", "settle", "sizes_note"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallColumnGrid:
    """The columns to assume where none are known: square, ``size_mm`` a side with their finishes,
    and no more than ``longest_span_mm`` apart or from a wall. ``move`` lets the planner shift the
    lines within that span to fit more pods; they stand evenly otherwise.

    ``framing`` names the system that carries the building (``spaces.structural.framings``), such as
    ``joist-roof``, and has first sizes worked out for the columns and the members over them. The
    rest is for those sizes alone: ``floors_above`` the hall and the live load on each,
    ``floor_live_kn_m2``, both the system's own when left out; ``snow_kn_m2`` on the roof, none when
    left out; ``height_mm``, the height of a column between floors, the room's ceiling when left
    out; and ``min_column_mm``, the smallest column to take before its finishes."""

    longest_span_mm: float
    size_mm: float = 600
    move: bool = False
    framing: str = ""
    floors_above: int | None = None
    floor_live_kn_m2: float | None = None
    snow_kn_m2: float | None = None
    height_mm: float | None = None
    min_column_mm: float | None = None

    def __post_init__(self) -> None:
        if not self.longest_span_mm > self.size_mm > 0:
            raise RuleError("longest_span_mm: give a span longer than a column is wide, and a "
                            "column a size over 0.")  # fmt: skip
        loads = {"floors_above": self.floors_above, "floor_live_kn_m2": self.floor_live_kn_m2,
                 "snow_kn_m2": self.snow_kn_m2, "height_mm": self.height_mm,
                 "min_column_mm": self.min_column_mm}  # fmt: skip
        given = [k for k, v in loads.items() if v is not None]
        if given and not self.framing:
            raise RuleError(f"{given[0]}: only the sizes of a framing use it: name one in framing.")
        if any(v is not None and v < 0 for v in loads.values()) or self.height_mm == 0:
            raise RuleError("column_grid: loads, floors and sizes are not negative, and a height "
                            "is above 0.")  # fmt: skip
        if self.framing:
            self.system()

    def system(self) -> Framing:
        """The framing system it names.

        Returns
        -------
        Framing
            The system, from ``data/structural.toml``.

        Raises
        ------
        RuleError
            There is none of that name.
        """
        try:
            return framing(self.framing)
        except StructuralError as e:
            raise RuleError(f"framing: {e}") from None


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


def grid_of(layout: Layout) -> ColumnGrid:
    """The grid a room's assumed columns stand on, measured from the corner of the room's bounds.

    Parameters
    ----------
    layout
        The room, empty or laid out.

    Returns
    -------
    ColumnGrid
        The grid. A line whose every column is in a wall is left out.
    """
    x0, y0, x1, y1 = layout.floor.bounds
    boxes = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "column"]
    xs = sorted({round((b[0] + b[2]) / 2 - x0, 3) for b in boxes})
    ys = sorted({round((b[1] + b[3]) / 2 - y0, 3) for b in boxes})
    size = {"column_mm": boxes[0][2] - boxes[0][0]} if boxes else {}
    return ColumnGrid(x1 - x0, y1 - y0, tuple(xs), tuple(ys), **size)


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
    grid = grid_of(layout)
    many = sum(k.kind == "column" for k in layout.floor.keepouts)
    if not many:
        return ("the room is taken to need no columns, since no span is over the longest: the "
                "structural engineer has to confirm it.")  # fmt: skip
    x, y = (fmt(max(v) / 1000, "span_m", places=2) for v in (grid.spans_x_mm, grid.spans_y_mm))
    said = f"{many} column{'s are' if many > 1 else ' is'}"
    return (f"{said} assumed, with spans of up to {x} by {y}: the structural engineer has to "
            "confirm where they stand and their size.")  # fmt: skip


def column_sizes(layout: Layout, want: HallColumnGrid, *, ceiling_mm: float,
                 hung_kn_m2: float) -> Estimate | None:  # fmt: skip
    """First sizes for a room's assumed columns and the members over them.

    Parameters
    ----------
    layout
        The room, empty or laid out.
    want
        What its file says of the columns.
    ceiling_mm
        The room's ceiling, the columns' height when ``want`` gives none.
    hung_kn_m2
        What may hang from the structure above, counted under every level.

    Returns
    -------
    Estimate | None
        The sizes, or None when no framing is named. The girders run along the shorter spans.

    Raises
    ------
    StructuralError
        No column in the tables carries the load.
    """
    if not want.framing:
        return None
    grid = grid_of(layout)
    return want.system().estimate(
        grid, height_mm=want.height_mm or ceiling_mm, floors_above=want.floors_above,
        hung_kn_m2=hung_kn_m2, snow_kn_m2=want.snow_kn_m2 or 0.0,
        live_kn_m2=want.floor_live_kn_m2, min_column_mm=want.min_column_mm or 0.0,
        girders_along="x" if max(grid.spans_x_mm) <= max(grid.spans_y_mm) else "y",
    )  # fmt: skip


def sizes_note(found: Estimate, want: HallColumnGrid) -> str:
    """What to say of those sizes.

    Parameters
    ----------
    found
        The sizes.
    want
        What the hall's file says of the columns.

    Returns
    -------
    str
        The words.
    """
    deep = (f"the girders are about {found.girder_depth_mm:g} mm deep and the members between "
            f"them {found.beam_depth_mm:g} mm")  # fmt: skip
    column = (f"the busiest column carries {found.load_kn:,.0f} kN, which takes a "
              f"{found.column.label}, {found.finished_mm:g} mm with its finishes; "
              if found.columns else "")  # fmt: skip
    return (f"with {want.system().label} assumed, {column}{deep}. These are first sizes, from the "
            "loads straight down alone: the structural engineer has to design them.")  # fmt: skip
