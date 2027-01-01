"""The structural grid through the columns a floor has: lines with names, to show over its plan.

``spaces.structural`` makes a grid and puts columns on it, for a room with no model. This goes the
other way: the columns are known, from an architect's model or a hall's file, and ``column_lines``
finds the lines they stand on. ``add_column_lines`` draws them on a floor plan, each with its name
in a bubble, on a layer of its own that a reader can hide and show.

A line passes through the middle half of every column on it, so a column set a little off still
counts as on its line, and every column is on one line each way. Lines are square to the plan.

The names come from the columns' own, where those read as places on a grid (``B2``, ``C-4``) and
all agree. ``C1``, ``C2`` and so on count the columns instead, so they name no line. Otherwise the
lines are numbered from the west and lettered from the north. The names are then ours, not the
structural engineer's.

>>> from ictdesign.spaces.floor import Floor, Keepout, rect
>>> floor = Floor("Hall 1", rect(0, 0, 36000, 20000), [
...     Keepout(name, rect(x, y, 400, 400), "column")
...     for name, x, y in (("C 101", 11800, 9800), ("C 102", 23800, 9850))])
>>> lines = column_lines(floor)
>>> [(line.name, line.at_mm) for line in lines.xs]
[('1', 12000.0), ('2', 24000.0)]
>>> [(line.name, line.at_mm, line.columns) for line in lines.ys]
[('A', 10025.0, ('C 101', 'C 102'))]
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ..geometry.plan import Box, bounding_box
from ..precision import fmt
from .floor import Floor, Grid, Layout

if TYPE_CHECKING:
    from ..draw import Drawing

__all__ = ["LAYER", "ColumnLine", "ColumnLines", "add_column_lines", "column_lines"]

LAYER = "column-lines"
_NAME = re.compile(r"([A-Z]{1,2})[-. /]?(\d{1,3})")
_BUBBLE_MM = (250.0, 500.0)  # the radius on a small floor and a large one


@dataclass(frozen=True, slots=True)
class ColumnLine:
    """One line of the grid: its ``name``, where it crosses the plan (``at_mm``, along x for a line
    that runs north to south and along y for one that runs west to east) and the names of the
    ``columns`` on it."""

    name: str
    at_mm: float
    columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ColumnLines:
    """The lines through a floor's columns: ``xs`` run north to south, from the west, and ``ys``
    west to east, from the north. Both are empty on a floor with no columns."""

    xs: tuple[ColumnLine, ...] = ()
    ys: tuple[ColumnLine, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.xs)


def _shared(boxes: Sequence[Box], axis: int) -> list[tuple[float, list[int]]]:
    """The columns that one line can pass through, in order: where the line is, and which."""

    def center(i: int) -> float:
        return (boxes[i][axis] + boxes[i][axis + 2]) / 2

    lines: list[list[int]] = []
    for i in sorted(range(len(boxes)), key=center):
        if lines:
            group = [*lines[-1], i]
            at = sum(map(center, group)) / len(group)
            if all(abs(center(k) - at) <= (boxes[k][axis + 2] - boxes[k][axis]) / 4 for k in group):
                lines[-1] = group
                continue
        lines.append([i])
    return [(round(sum(map(center, g)) / len(g), 1), sorted(g)) for g in lines]


def _own_names(names: Sequence[str], xs: Sequence[Sequence[int]],
               ys: Sequence[Sequence[int]]) -> tuple[list[str], list[str]] | None:  # fmt: skip
    """The lines' names as the columns' own names give them, or None where those don't agree."""
    read = [_NAME.fullmatch(n.strip().upper()) for n in names]
    if not all(read) or {m[1] for m in read if m} == {"C"}:
        return None
    for x_part, y_part in ((2, 1), (1, 2)):  # numbers go with x on most plans, and y on some
        said = [[{m[part] for i in line if (m := read[i])} for line in lines]
                for part, lines in ((x_part, xs), (y_part, ys))]  # fmt: skip
        if all(len(s) == 1 for way in said for s in way):
            across, down = ([next(iter(s)) for s in way] for way in said)
            if len(set(across)) == len(across) and len(set(down)) == len(down):
                return across, down
    return None


def column_lines(floor: Floor) -> ColumnLines:
    """The grid lines the columns of a floor stand on.

    Parameters
    ----------
    floor
        The floor. Its columns are the keepouts of kind ``column``.

    Returns
    -------
    ColumnLines
        The lines each way, in order, with their names and the columns on them.
    """
    columns = [k for k in floor.keepouts if k.kind == "column"]
    boxes, names = [bounding_box(k.outline) for k in columns], [k.name for k in columns]
    xs, ys = _shared(boxes, 0), _shared(boxes, 1)
    grid = Grid(kind="columns")
    called = _own_names(names, [on for _, on in xs], [on for _, on in ys])
    across, down = called or ([grid.x_label(i) for i in range(len(xs))],
                              [grid.y_label(j) for j in range(len(ys))])  # fmt: skip

    def made(called: list[str], lines: list[tuple[float, list[int]]]) -> tuple[ColumnLine, ...]:
        return tuple(ColumnLine(name, at, tuple(names[i] for i in on))
                     for name, (at, on) in zip(called, lines, strict=True))  # fmt: skip

    return ColumnLines(made(across, xs), made(down, ys))


def _says(line: ColumnLine, before: ColumnLine | None) -> str:
    many = f"{len(line.columns)} column{'s' if len(line.columns) != 1 else ''}"
    if before is None:
        return f"Line {line.name}: {many}"
    far = fmt((line.at_mm - before.at_mm) / 1000, "span_m", places=2)
    return f"Line {line.name}: {many}, {far} from line {before.name}"


def add_column_lines(d: Drawing, layout: Layout, *, layer: str = LAYER,
                     visible: bool = True) -> Drawing:  # fmt: skip
    """Draw the structural grid over a floor plan: a dashed line through each line of columns, with
    its name in a bubble outside the walls, north and west of the plan.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``, with anything drawn over it already.
    layout
        The layout it shows.
    layer
        The layer for the grid, labeled *Structural grid*, over everything else.
    visible
        Whether the layer shows when the drawing is opened. Hidden, it is still in an SVG, PDF or
        DXF file for the reader to turn on.

    Returns
    -------
    Drawing
        The plan, with the grid added. It is unchanged when the floor has no columns, or has a
        column ``Grid`` of its own, which ``floor_plan`` draws.
    """
    from ..draw import Circle, Group, Layer, Line, Meta, Text
    from ..draw.drawing import shape_bounds

    lines = column_lines(layout.floor)
    if not lines or any(g.kind == "columns" for g in layout.floor.grids):
        return d
    x0, y0, x1, y1 = layout.floor.bounds
    outside = [bounding_box(k.outline) for k in layout.floor.keepouts if k.on_floor]
    outside += [b for it, t, on in d.walk()  # the floor tiles' letters and numbers
                if on.startswith("grid") and (b := shape_bounds(it, t, d.font))]  # fmt: skip
    r = min(max(0.008 * (x1 - x0), _BUBBLE_MM[0]), _BUBBLE_MM[1])
    left = min([x0, *(b[0] for b in outside)]) - 3 * r
    top = min([y0, *(b[1] for b in outside)]) - 3 * r

    d.layers[layer] = Layer(8, label="Structural grid", visible=visible)
    for way, along in ((lines.xs, True), (lines.ys, False)):
        before = None
        for line in way:
            at = line.at_mm
            bx, by = (at, top) if along else (left, at)
            ends = (at, top + r, at, y1) if along else (left + r, at, x1, at)
            d.add(Group((Line(*ends, stroke="#8a3b12", width=r / 10, dash=True, layer=layer),
                         Circle(bx, by, r, fill="#ffffff", stroke="#8a3b12", width=r / 10,
                                layer=layer),
                         Text(bx, by, line.name, 0.9 * r, color="#8a3b12", layer=layer)),
                        title=_says(line, before),
                        meta=Meta.of(f"column-line:{line.name}", "column-line")))  # fmt: skip
            before = line
    clear = top - 2 * r  # the plan's title goes over the bubbles

    def lifted(items: Sequence[Any]) -> list[Any]:
        return [replace(i, y=min(i.y, clear)) if isinstance(i, Text) and i.style == "title"
                and i.text == d.title else i for i in items]  # fmt: skip

    d.items[:] = lifted(d.items)
    if own := d.page_parts.get("title"):
        d.page_parts["title"] = tuple(lifted(own))
    return d.fit(300) if d.view else d
