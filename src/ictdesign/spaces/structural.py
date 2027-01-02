"""Where a data hall's columns could stand, estimated before a structural model exists (#981).

A hall is best planned around the room its architect and structural engineer have modeled
(``ifc.site.site_from_ifc`` reads its columns). When there is no model yet, this module gives
a first answer to plan with: a ``ColumnGrid`` of interior column lines, fitted to the floor
layout by ``fit_columns`` and sized roughly by ``estimate``. Every number in it is a
parameter, so a layout that won't fit is answered by changing the spans, the column size or
the rows and trying again. The results are estimates for a structural engineer to replace;
lateral loads, foundations, connections and vibration are not looked at.

The walls carry the ends of the spans, so a grid's lines are its interior ones. Plan
coordinates are mm from the room's north-west corner, x to the east and y to the south, as in
``spaces.floor``.

>>> grid = ColumnGrid.even(36000, 24000, max_span_x_mm=12000, max_span_y_mm=12000)
>>> grid.xs_mm, grid.ys_mm
((12000.0, 24000.0), (12000.0,))
>>> grid.names
('A1', 'A2')

``fit_columns`` moves the lines, within a range of spans each way, until the columns miss the
cabinets and stay off the floor kept clear. Here a row of cabinets lies under the even grid's
line, and the fit steps the line off it:

>>> row = [(x, 11400.0, x + 600.0, 12600.0) for x in range(3000, 33000, 600)]
>>> [grid.names[i] for i in sorted({c for c, _ in hits(grid, row)})]
['A1', 'A2']
>>> fit = fit_columns(36000, 24000, cabinets=row, span_x_mm=(9000, 15000),
...                   span_y_mm=(9000, 15000))
>>> fit.grid.ys_mm, fit.cabinets_hit
((11100.0,), ())

``estimate`` then puts loads on the busiest column and sizes it, with the depth of the
members over it:

>>> roof = Level("Roof", dead_kn_m2=1.5, roof_live_kn_m2=0.96)
>>> e = estimate(fit.grid, [roof], height_mm=6000)
>>> e.combination, e.load_kn
('1.2D + 1.6Lr + 1.0L', 480.4)
>>> e.column.label, e.finished_mm, e.girder_depth_mm
('HSS 152 x 152 x 6.4 mm', 252.4, 1000.0)

A ``Framing`` of ``data/structural.toml`` brings its own members and loads to start from:

>>> e = framing("precast").estimate(fit.grid, height_mm=6000, hung_kn_m2=1.2)
>>> e.load_kn, e.column.label, e.girder_depth_mm, e.beam_depth_mm
(1050.6, '300 mm square concrete', 750.0, 450.0)
"""

from __future__ import annotations

import itertools
import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError
from ..geometry.plan import Box, Point, rect
from ..precision import COINCIDENT_MM, EPS
from .floor import Grid, Keepout

if TYPE_CHECKING:
    from ..draw import Drawing

__all__ = ["StructuralError", "ColumnGrid", "ColumnFit", "fit_columns", "hits", "Level",
           "Member", "members", "member_depth_mm", "factored_kn_m2", "column_load_kn",
           "ColumnSize", "steel_column", "concrete_column", "Estimate", "estimate", "Framing",
           "framings", "framing", "column_plan"]  # fmt: skip

TOUCH_MM = 0.5  # two boxes that overlap by no more than this only touch
_BLOCKED = 1000  # a column on floor kept clear counts as this many cabinets hit
_HIT = 1_000_000.0  # one cabinet hit outweighs any unevenness of the spans
_END = 0.01  # how much an end span's unevenness counts, against an interior span's


class StructuralError(ICTDesignError):
    """A grid, load or member the estimate cannot use."""


# --- the grid ------------------------------------------------------------------------------


def _spans(lines: Sequence[float], length: float) -> tuple[float, ...]:
    edges = (0.0, *lines, length)
    return tuple(round(b - a, 3) for a, b in itertools.pairwise(edges))


@dataclass(frozen=True, slots=True)
class ColumnGrid:
    """The interior column lines of a room ``width_mm`` (along x) by ``depth_mm`` (along y):
    a square column of ``column_mm`` a side, finishes included, stands wherever a line of
    ``xs_mm`` crosses a line of ``ys_mm``. The walls carry the ends of the spans."""

    width_mm: float
    depth_mm: float
    xs_mm: tuple[float, ...] = ()
    ys_mm: tuple[float, ...] = ()
    column_mm: float = 600.0

    def __post_init__(self):
        if min(self.width_mm, self.depth_mm, self.column_mm) <= 0:
            raise StructuralError("A grid's room and column sizes are above 0.")
        for lines, length in ((self.xs_mm, self.width_mm), (self.ys_mm, self.depth_mm)):
            if list(lines) != sorted(set(lines)) or any(not 0 < v < length for v in lines):
                raise StructuralError("Column lines run in order, each one inside the room.")
        object.__setattr__(self, "xs_mm", tuple(float(v) for v in self.xs_mm))
        object.__setattr__(self, "ys_mm", tuple(float(v) for v in self.ys_mm))

    @classmethod
    def even(cls, width_mm: float, depth_mm: float, *, max_span_x_mm: float,
             max_span_y_mm: float, column_mm: float = 600.0) -> ColumnGrid:  # fmt: skip
        """The grid of equal spans with the fewest lines whose spans are no longer than the
        maximums.

        Parameters
        ----------
        width_mm
            The room's size along x.
        depth_mm
            The room's size along y.
        max_span_x_mm
            The longest span along x.
        max_span_y_mm
            The longest span along y.
        column_mm
            The side of a column, finishes included.

        Returns
        -------
        ColumnGrid
            The grid.
        """
        if min(max_span_x_mm, max_span_y_mm) <= 0:
            raise StructuralError("A span is above 0.")

        def lines(length: float, span: float) -> tuple[float, ...]:
            n = math.ceil(length / span - EPS)
            return tuple(round(length * k / n, 3) for k in range(1, n))

        return cls(width_mm, depth_mm, lines(width_mm, max_span_x_mm),
                   lines(depth_mm, max_span_y_mm), column_mm)  # fmt: skip

    @property
    def spans_x_mm(self) -> tuple[float, ...]:
        """The spans along x, wall to wall."""
        return _spans(self.xs_mm, self.width_mm)

    @property
    def spans_y_mm(self) -> tuple[float, ...]:
        """The spans along y, wall to wall."""
        return _spans(self.ys_mm, self.depth_mm)

    @property
    def centers(self) -> tuple[Point, ...]:
        """Each column's center, line by line from the north, west to east."""
        return tuple((x, y) for y in self.ys_mm for x in self.xs_mm)

    @property
    def boxes(self) -> tuple[Box, ...]:
        """Each column's footprint, in the order of ``centers``."""
        h = self.column_mm / 2
        return tuple((x - h, y - h, x + h, y + h) for x, y in self.centers)

    @property
    def names(self) -> tuple[str, ...]:
        """Each column's grid name, as a building grid is read: a letter for its line down
        the plan and a number for its line across. The first column lines are A and 1: the walls
        are not grid lines."""
        grid = Grid(kind="columns")
        return tuple(f"{grid.y_label(j)}{grid.x_label(i)}"
                     for j in range(len(self.ys_mm)) for i in range(len(self.xs_mm)))  # fmt: skip

    def tributary_m2(self, column: int) -> float:
        """The floor area one column carries: half of each span around it.

        Parameters
        ----------
        column
            The column, counted as ``centers`` lists them.

        Returns
        -------
        float
            The area in m².
        """
        j, i = divmod(column, len(self.xs_mm))
        sx, sy = self.spans_x_mm, self.spans_y_mm
        return round((sx[i] + sx[i + 1]) / 2 * (sy[j] + sy[j + 1]) / 2 / 1e6, 2)

    @property
    def max_tributary_m2(self) -> float:
        """The largest area any one column carries; 0 with no interior column."""
        return max((self.tributary_m2(c) for c in range(len(self.centers))), default=0.0)

    def keepouts(self) -> list[Keepout]:
        """The columns as ``spaces.floor`` keepouts, to put on a ``Floor``.

        Returns
        -------
        list[Keepout]
            One ``column`` keepout each, named by its grid lines.
        """
        return [Keepout(n, rect(b[0], b[1], self.column_mm, self.column_mm), "column")
                for n, b in zip(self.names, self.boxes, strict=True)]  # fmt: skip

    def columns_table(self, *, rows_along: str = "x") -> dict[str, object]:
        """The grid as the ``[columns]`` table of a hall layout file: the column size and
        the centers along and across the rows of cabinets.

        Parameters
        ----------
        rows_along
            The axis the rows of cabinets run along, ``"x"`` or ``"y"``.

        Returns
        -------
        dict[str, object]
            ``size_mm``, ``along_rows_mm`` and ``across_rows_mm``.
        """
        if rows_along not in ("x", "y"):
            raise StructuralError('Rows run along "x" or "y".')
        along, across = (self.xs_mm, self.ys_mm) if rows_along == "x" else (self.ys_mm, self.xs_mm)
        return {"size_mm": self.column_mm, "along_rows_mm": list(along),
                "across_rows_mm": list(across)}  # fmt: skip


# --- fitting the grid to a layout ----------------------------------------------------------


def _overlap(a: Box, b: Box) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > TOUCH_MM
            and min(a[3], b[3]) - max(a[1], b[1]) > TOUCH_MM)  # fmt: skip


def hits(grid: ColumnGrid, boxes: Sequence[Box], *, gap_mm: float = 0.0) -> list[tuple[int, int]]:
    """The columns that stand on any of ``boxes``, or within ``gap_mm`` of one.

    Parameters
    ----------
    grid
        The column grid.
    boxes
        Cabinets or floor kept clear, each (x0, y0, x1, y1).
    gap_mm
        The clear distance a column keeps from a box.

    Returns
    -------
    list[tuple[int, int]]
        (column, box) pairs, counted as ``grid.centers`` and ``boxes`` list them.
    """
    found = []
    for c, col in enumerate(grid.boxes):
        grown = (col[0] - gap_mm, col[1] - gap_mm, col[2] + gap_mm, col[3] + gap_mm)
        found += [(c, k) for k, b in enumerate(boxes) if _overlap(grown, b)]
    return found


@dataclass(frozen=True, slots=True)
class ColumnFit:
    """A grid fitted to a layout: the ``grid``, the cabinets its columns stand on
    (``cabinets_hit``, counted as the cabinets were given) and the centers of the columns left
    on floor kept clear (``blocked``). ``ok`` when there is neither."""

    grid: ColumnGrid
    cabinets_hit: tuple[int, ...] = ()
    blocked: tuple[Point, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.cabinets_hit and not self.blocked


class _Cost:
    """What a column centered on a point would hit, looked up from the boxes' edges.

    Each box is grown by half a column, so a column overlaps it when its center is inside.
    The grown edges cut each axis into stretches, counted 0, 2, 4 … with the edges between
    them 1, 3, 5 …; a center on an edge only touches the box, which is not a hit."""

    def __init__(self, cabinets: Sequence[Box], keep_clear: Sequence[Box], half_mm: float,
                 gap_mm: float, clear_gap_mm: float):  # fmt: skip
        grown = [(b[0] - g, b[1] - g, b[2] + g, b[3] + g, w)
                 for boxes, g, w in ((cabinets, half_mm + gap_mm, 1),
                                     (keep_clear, half_mm + clear_gap_mm, _BLOCKED))
                 for b in boxes]  # fmt: skip
        self.xe = sorted({round(v, 3) for b in grown for v in (b[0], b[2])})
        self.ye = sorted({round(v, 3) for b in grown for v in (b[1], b[3])})
        xi = {v: k for k, v in enumerate(self.xe)}
        yi = {v: k for k, v in enumerate(self.ye)}
        self.cells = [[0] * (2 * len(self.ye) + 1) for _ in range(2 * len(self.xe) + 1)]
        for x0, y0, x1, y1, w in grown:
            j0, j1 = 2 * yi[round(y0, 3)] + 2, 2 * yi[round(y1, 3)]
            for i in range(2 * xi[round(x0, 3)] + 2, 2 * xi[round(x1, 3)] + 1):
                row = self.cells[i]
                for j in range(j0, j1 + 1):
                    row[j] += w

    @staticmethod
    def _index(edges: list[float], v: float) -> int:
        k = bisect_left(edges, v - TOUCH_MM)
        return 2 * k + 1 if k < len(edges) and edges[k] <= v + TOUCH_MM else 2 * k

    def ix(self, x: float) -> int:
        return self._index(self.xe, x)

    def iy(self, y: float) -> int:
        return self._index(self.ye, y)

    def along(self, axis: int, fixed: Sequence[float]) -> list[int]:
        """For every stretch of ``axis``, what a line of columns there hits, the lines on the
        other axis being ``fixed``. With none fixed yet, what it hits anywhere."""
        if axis == 0:
            js = [self.iy(y) for y in fixed] or range(len(self.cells[0]))
            return [sum(row[j] for j in js) for row in self.cells]
        rws = [self.cells[self.ix(x)] for x in fixed] or self.cells
        return [sum(r[j] for r in rws) for j in range(len(self.cells[0]))]


def _candidates(length: float, edges: list[float], step: float) -> list[float]:
    """Where a line may stand: every ``step``, and flush against each box."""
    at = {round(k * step, 3) for k in range(1, math.ceil(length / step))}
    at |= {e for e in edges if 0 < e < length}
    return sorted(v for v in at if 0 < v < length)


def _vary(length: float, at: list[float], cost: list[float], span: tuple[float, float],
          end: tuple[float, float]) -> tuple[float, ...]:  # fmt: skip
    """The lines of least cost with every span in range, by a shortest path from wall to
    wall. Unevenness of the spans breaks ties, the end spans counting for little."""
    lo, hi = span
    if length <= hi:
        return ()
    prefer = length / math.ceil(length / hi - EPS)
    inf = math.inf
    best, back = [inf] * len(at), [-1] * len(at)
    for i, p in enumerate(at):
        b, bj = (inf, -1)
        if end[0] - COINCIDENT_MM <= p <= end[1] + COINCIDENT_MM:
            b = _END * ((p - prefer) / 1000) ** 2
        for j in range(
            bisect_left(at, p - hi - COINCIDENT_MM), bisect_right(at, p - lo + COINCIDENT_MM)
        ):
            if best[j] < inf:
                v = best[j] + ((p - at[j] - prefer) / 1000) ** 2
                if v < b:
                    b, bj = v, j
        if b < inf:
            best[i], back[i] = b + cost[i], bj
    ends = [
        i
        for i, p in enumerate(at)
        if best[i] < inf and end[0] - COINCIDENT_MM <= length - p <= end[1] + COINCIDENT_MM
    ]
    if not ends:
        raise StructuralError(
            f"No column lines fit {length:g} mm with spans of {lo:g} to "
            f"{hi:g} mm and end spans of {end[0]:g} to {end[1]:g} mm."
        )
    i = min(ends, key=lambda k: best[k] + _END * ((length - at[k] - prefer) / 1000) ** 2)
    out = []
    while i >= 0:
        out.append(at[i])
        i = back[i]
    return tuple(reversed(out))


def _equal(length: float, at: list[float], cost_at, span: tuple[float, float],
           end: tuple[float, float], step: float) -> tuple[float, ...]:  # fmt: skip
    """The lines of least cost with one span between them all: the fewest lines, then the
    most even end spans, break ties."""
    lo, hi = span
    if length <= hi:
        return ()
    best: tuple[tuple[float, int, float], tuple[float, ...]] | None = None
    spans = [lo + k * step for k in range(int((hi - lo) / step + EPS) + 1)]
    for first in (p for p in at if end[0] - COINCIDENT_MM <= p <= end[1] + COINCIDENT_MM):
        for s in spans:
            n = int((length - end[0] - first) / s + EPS)
            lines = tuple(round(first + k * s, 3) for k in range(n + 1))
            last = length - lines[-1]
            if not end[0] - COINCIDENT_MM <= last <= end[1] + COINCIDENT_MM:
                continue
            key = (sum(cost_at(v) for v in lines), len(lines), abs(first - last))
            if best is None or key < best[0]:
                best = (key, lines)
    if best is None:
        raise StructuralError(f"No equal spans of {lo:g} to {hi:g} mm fit {length:g} mm with "
                              f"end spans of {end[0]:g} to {end[1]:g} mm.")  # fmt: skip
    return best[1]


def fit_columns(width_mm: float, depth_mm: float, *, cabinets: Sequence[Box] = (),
                keep_clear: Sequence[Box] = (),
                span_x_mm: tuple[float, float] = (9000.0, 15000.0),
                span_y_mm: tuple[float, float] = (9000.0, 15000.0),
                end_span_x_mm: tuple[float, float] | None = None,
                end_span_y_mm: tuple[float, float] | None = None,
                column_mm: float = 600.0, gap_mm: float = 0.0, clear_gap_mm: float = 0.0,
                step_mm: float = 50.0, equal_spans: bool = False) -> ColumnFit:  # fmt: skip
    """Column lines, within a range of spans each way, whose columns hit the fewest cabinets
    and stay off the floor kept clear.

    The lines along x are chosen for the lines along y and then the other way about, until
    neither moves, from a few starting grids; the best is returned. A column on floor kept
    clear counts as a thousand cabinets, so a grid gives up cabinet positions before it
    stands in a corridor. The search is not exhaustive: a result with hits says to change a
    parameter, not that no grid exists.

    Parameters
    ----------
    width_mm
        The room's size along x.
    depth_mm
        The room's size along y.
    cabinets
        Each cabinet's footprint, (x0, y0, x1, y1). A column may take an open position
        between them.
    keep_clear
        Floor no column may stand on: corridors, aisles, the paths of trays, door swings.
    span_x_mm
        The shortest and longest span between column lines along x.
    span_y_mm
        The shortest and longest span along y.
    end_span_x_mm
        The shortest and longest span from a wall to the first line along x; without it,
        from half the shortest span to the longest.
    end_span_y_mm
        The same along y.
    column_mm
        The side of a column, finishes included.
    gap_mm
        The clear distance a column keeps from a cabinet.
    clear_gap_mm
        The clear distance a column keeps from floor kept clear.
    step_mm
        How finely positions are tried. Positions flush against every cabinet are tried too.
    equal_spans
        True holds the spans between lines equal each way, leaving only the end spans free.

    Returns
    -------
    ColumnFit
        The grid, the cabinets it hits and the columns left on floor kept clear.
    """
    if min(width_mm, depth_mm, column_mm, step_mm) <= 0 or min(gap_mm, clear_gap_mm) < 0:
        raise StructuralError("Sizes and the step are above 0, and gaps are not negative.")
    ranges = []
    for span, end in ((span_x_mm, end_span_x_mm), (span_y_mm, end_span_y_mm)):
        end = end or (span[0] / 2, span[1])
        if not 0 < span[0] <= span[1] or not 0 < end[0] <= end[1]:
            raise StructuralError("A span range runs from a shortest span above 0 to a longest.")
        ranges.append((span, end))
    cost = _Cost(cabinets, keep_clear, column_mm / 2, gap_mm, clear_gap_mm)
    length = (width_mm, depth_mm)
    at = (_candidates(width_mm, cost.xe, step_mm), _candidates(depth_mm, cost.ye, step_mm))
    index = (cost.ix, cost.iy)

    def lines(axis: int, fixed: Sequence[float]) -> tuple[float, ...]:
        by_stretch = cost.along(axis, fixed)
        span, end = ranges[axis]
        if equal_spans:
            return _equal(length[axis], at[axis], lambda v: by_stretch[index[axis](v)], span,
                          end, step_mm)  # fmt: skip
        weighed = [by_stretch[index[axis](v)] * _HIT for v in at[axis]]
        return _vary(length[axis], at[axis], weighed, span, end)

    def score(xs: Sequence[float], ys: Sequence[float]) -> int:
        return sum(cost.cells[cost.ix(x)][cost.iy(y)] for x in xs for y in ys)

    even = ColumnGrid.even(width_mm, depth_mm, max_span_x_mm=span_x_mm[1],
                           max_span_y_mm=span_y_mm[1])  # fmt: skip
    best: tuple[int, tuple[float, ...], tuple[float, ...]] | None = None
    for first, fixed in ((0, even.ys_mm), (1, even.xs_mm), (0, ()), (1, ())):
        found = [even.xs_mm, even.ys_mm]
        found[first] = lines(first, fixed)
        for _ in range(12):
            before = tuple(found)
            found[1 - first] = lines(1 - first, found[first])
            found[first] = lines(first, found[1 - first])
            if tuple(found) == before:
                break
        s = score(*found)
        if best is None or s < best[0]:
            best = (s, found[0], found[1])
    xs, ys = (best[1], best[2]) if best else (even.xs_mm, even.ys_mm)
    grid = ColumnGrid(width_mm, depth_mm, xs, ys, column_mm)
    struck = sorted({k for _, k in hits(grid, cabinets, gap_mm=gap_mm)})
    blocked = sorted({c for c, _ in hits(grid, keep_clear, gap_mm=clear_gap_mm)})
    return ColumnFit(grid, tuple(struck), tuple(grid.centers[c] for c in blocked))


# --- loads and first sizes -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Level:
    """What one level puts on the columns under it, in kN/m² of floor: its ``dead`` load
    (structure, roofing or slab), its ``live`` load (a floor's equipment and people), its
    ``roof_live`` load (a roof's), what is ``hung`` from it (trays, piping, busways), and the
    ``snow`` on it.

    What is hung stays there, so it is factored as dead load is. Snow is the roof's own snow load
    at the strength level ASCE 7-22 gives it; one worked out with an older edition is lower."""

    name: str
    dead_kn_m2: float
    live_kn_m2: float = 0.0
    roof_live_kn_m2: float = 0.0
    hung_kn_m2: float = 0.0
    snow_kn_m2: float = 0.0

    def __post_init__(self):
        if min(self.dead_kn_m2, self.live_kn_m2, self.roof_live_kn_m2, self.hung_kn_m2,
               self.snow_kn_m2) < 0:  # fmt: skip
            raise StructuralError(f"{self.name}: a load is not negative.")


def factored_kn_m2(levels: Iterable[Level]) -> tuple[float, str]:
    """The factored gravity load of all the levels on a column, by the strength combination
    of ``data/structural.toml`` that gives the most. Live loads are not reduced for area.

    Parameters
    ----------
    levels
        Every level the column carries.

    Returns
    -------
    tuple[float, str]
        The load in kN/m² and the combination's name.
    """
    levels = list(levels)
    if not levels:
        raise StructuralError("A column carries at least one level.")
    d = sum(v.dead_kn_m2 + v.hung_kn_m2 for v in levels)
    live = sum(v.live_kn_m2 for v in levels)
    lr = sum(v.roof_live_kn_m2 for v in levels)
    snow = sum(v.snow_kn_m2 for v in levels)
    found = [(round(r["d"] * d + r["l"] * live + r["lr"] * lr + r["s"] * snow, 3), r["slug"])
             for r in rows("structural", "combination")]  # fmt: skip
    return max(found, key=lambda f: f[0])


def column_load_kn(tributary_m2: float, levels: Iterable[Level]) -> float:
    """The factored axial load on a column carrying ``tributary_m2`` of each level. The
    column's own weight is left out.

    Parameters
    ----------
    tributary_m2
        The floor area the column carries on each level.
    levels
        Every level the column carries.

    Returns
    -------
    float
        The load in kN.
    """
    if tributary_m2 < 0:
        raise StructuralError("A tributary area is not negative.")
    return round(tributary_m2 * factored_kn_m2(levels)[0], 1)


@dataclass(frozen=True, slots=True)
class Member:
    """A horizontal member of ``data/structural.toml``: its depth is about its span over
    ``span_depth_ratio``, a rule given for spans from ``min_span_mm`` to ``max_span_mm``."""

    slug: str
    label: str
    span_depth_ratio: float
    min_span_mm: float
    max_span_mm: float
    source: str


@cache
@read_only
def members() -> dict[str, Member]:
    """The members of ``data/structural.toml``, by slug.

    Returns
    -------
    dict[str, Member]
        The members.
    """
    return {r["slug"]: Member(r["slug"], r["label"], float(r["span_depth_ratio"]),
                              float(r["min_span_mm"]), float(r["max_span_mm"]), r["source"])
            for r in rows("structural", "member")}  # fmt: skip


def _member(slug: str) -> Member:
    try:
        return members()[slug]
    except KeyError:
        raise StructuralError(f"Unknown member {slug!r}; one of {', '.join(members())}.") from None


def member_depth_mm(span_mm: float, member: str = "joist-girder") -> float:
    """About how deep a member of ``span_mm`` is, by its span-to-depth rule of thumb, to the
    next 50 mm. The rule is used past the spans it was given for; ``estimate`` notes that.

    Parameters
    ----------
    span_mm
        The member's span.
    member
        Its slug in ``data/structural.toml``.

    Returns
    -------
    float
        The depth in mm.
    """
    if span_mm <= 0:
        raise StructuralError("A span is above 0.")
    return math.ceil(span_mm / _member(member).span_depth_ratio / 50 - EPS) * 50.0


@dataclass(frozen=True, slots=True)
class ColumnSize:
    """A first column size: a square of ``side_mm`` (a hollow steel section with a
    ``wall_mm`` wall, or concrete when that is 0) that carries ``capacity_kn`` at the height
    it was sized for."""

    label: str
    side_mm: float
    wall_mm: float
    capacity_kn: float


def _hss_capacity_kn(side: float, wall: float, height_mm: float, k: float,
                     steel: dict) -> float | None:  # fmt: skip
    """The design compressive strength of a square HSS by flexural buckling, or None when
    its wall is slender or the column too slender."""
    fy, e = float(steel["fy_mpa"]), float(steel["e_mpa"])
    t = wall * float(steel["wall_factor"])
    inner = side - 2 * t
    area = side**2 - inner**2
    r = math.sqrt((side**4 - inner**4) / 12 / area)
    slenderness = k * height_mm / r
    if (side - 3 * t) / t > 1.40 * math.sqrt(e / fy) or slenderness > steel["max_slenderness"]:
        return None
    fe = math.pi**2 * e / slenderness**2
    fcr = 0.658 ** (fy / fe) * fy if slenderness <= 4.71 * math.sqrt(e / fy) else 0.877 * fe
    return float(steel["phi"]) * fcr * area / 1000


def _row(table: str, slug: str) -> dict:
    found = {r["slug"]: r for r in rows("structural", table)}
    if slug not in found:
        raise StructuralError(f"Unknown {table} {slug!r}; one of {', '.join(found)}.")
    return found[slug]


def steel_column(load_kn: float, height_mm: float, *, k: float = 1.0,
                 steel: str = "a500-c", min_side_mm: float = 0.0) -> ColumnSize:  # fmt: skip
    """The lightest square HSS of ``data/structural.toml`` that carries an axial load, by
    flexural buckling alone: no bending, and its section worked out with square corners.

    Parameters
    ----------
    load_kn
        The factored axial load.
    height_mm
        The column's unbraced height.
    k
        Its effective length factor: 1 for a column held at both ends and free to turn.
    steel
        The steel's slug in ``data/structural.toml``.
    min_side_mm
        The smallest side to take, to leave room for bending and knocks.

    Returns
    -------
    ColumnSize
        The section and what it carries.
    """
    if load_kn < 0 or height_mm <= 0 or k <= 0:
        raise StructuralError("A load is not negative, and a height and k are above 0.")
    grade = _row("steel", steel)
    found = []
    for r in rows("structural", "hss"):
        if r["side_mm"] < min_side_mm - TOUCH_MM:
            continue
        for wall in r["walls_mm"]:
            cap = _hss_capacity_kn(float(r["side_mm"]), float(wall), height_mm, k, grade)
            if cap is not None and cap >= load_kn:
                weight = float(r["side_mm"]) ** 2 - (float(r["side_mm"]) - 2 * wall) ** 2
                found.append((weight, float(r["side_mm"]), float(wall), cap))
    if not found:
        raise StructuralError(
            f"No square HSS in the table"
            f"{f' of {min_side_mm:g} mm or more' if min_side_mm else ''} carries "
            f"{load_kn:,.0f} kN at {height_mm:,.0f} mm; try a concrete column or shorter spans."
        )
    _, side, wall, cap = min(found)
    return ColumnSize(
        f"HSS {side:.0f} x {side:.0f} x {round(wall + EPS, 1)} mm", side, wall, round(cap, 1)
    )


def concrete_column(load_kn: float, *, concrete: str = "tied-35",
                    round_mm: float = 50.0,
                    min_side_mm: float = 0.0) -> ColumnSize:  # fmt: skip
    """The smallest tied square concrete column that carries an axial load at its greatest
    axial strength, with the concrete, bars and steel ratio of its row. Slenderness and
    bending are not looked at.

    Parameters
    ----------
    load_kn
        The factored axial load.
    concrete
        The column's slug in ``data/structural.toml``.
    round_mm
        The step its side is rounded up to.
    min_side_mm
        The smallest side to take, to leave room for bending and knocks. The row's own least side
        holds as well.

    Returns
    -------
    ColumnSize
        The section and what it carries.
    """
    if load_kn < 0 or round_mm <= 0:
        raise StructuralError("A load is not negative, and the rounding step is above 0.")
    c = _row("concrete", concrete)
    rho = float(c["steel_ratio"])
    stress = (float(c["phi"]) * float(c["max_axial_factor"])
              * (0.85 * float(c["fc_mpa"]) * (1 - rho) + float(c["fy_mpa"]) * rho))  # fmt: skip
    side = max(math.sqrt(load_kn * 1000 / stress), min_side_mm)
    side = max(math.ceil(side / round_mm - EPS) * round_mm, float(c["min_side_mm"]))
    return ColumnSize(f"{side:.0f} mm square concrete", side, 0.0,
                      round(stress * side**2 / 1000, 1))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Estimate:
    """A grid's first structural sizes: the busiest column's ``tributary_m2``, the governing
    ``combination`` and its ``factored_kn_m2``, the ``load_kn`` it puts on the column, the
    ``column`` that carries it and its ``finished_mm`` side with cover, the depths of the
    girders and of the beams or joists on them, how many interior ``columns`` there are, and
    ``notes`` on what to look at."""

    tributary_m2: float
    factored_kn_m2: float
    combination: str
    load_kn: float
    column: ColumnSize
    finished_mm: float
    girder_depth_mm: float
    beam_depth_mm: float
    columns: int
    notes: tuple[str, ...] = ()


def estimate(grid: ColumnGrid, levels: Iterable[Level], *, height_mm: float,
             column: str = "steel", girder: str = "joist-girder",
             beam: str = "steel-joist-roof", girders_along: str = "x",
             cover_mm: float = 50.0, k: float = 1.0,
             min_column_mm: float = 0.0) -> Estimate:  # fmt: skip
    """First sizes for a grid: the load on its busiest column, a column for it, and the depth
    of the members that span between the lines.

    Parameters
    ----------
    grid
        The column grid.
    levels
        Every level the columns carry: the roof alone for a one-story hall.
    height_mm
        The columns' unbraced height.
    column
        ``"steel"`` for a square HSS or ``"concrete"`` for a tied square column.
    girder
        The slug of the members on the column lines, in ``data/structural.toml``.
    beam
        The slug of the members that span between the girders.
    girders_along
        The axis the girders run along, ``"x"`` or ``"y"``. The beams run the other way.
    cover_mm
        What is added to each face of the column: fireproofing, enclosure or guards.
    k
        A steel column's effective length factor.
    min_column_mm
        The smallest side of the column itself, before its cover. The load check looks at axial load
        alone, so give one to leave room for bending and knocks.

    Returns
    -------
    Estimate
        The sizes, with notes.
    """
    if column not in ("steel", "concrete") or girders_along not in ("x", "y"):
        raise StructuralError('A column is "steel" or "concrete"; girders run along "x" or "y".')
    if min(cover_mm, min_column_mm) < 0:
        raise StructuralError("Cover and a least column size are not negative.")
    levels = list(levels)
    per_m2, combination = factored_kn_m2(levels)
    area = grid.max_tributary_m2
    load = column_load_kn(area, levels)
    size = (steel_column(load, height_mm, k=k, min_side_mm=min_column_mm) if column == "steel"
            else concrete_column(load, min_side_mm=min_column_mm))  # fmt: skip
    finished = round(size.side_mm + 2 * cover_mm, 1)
    along, across = ((grid.spans_x_mm, grid.spans_y_mm) if girders_along == "x"
                     else (grid.spans_y_mm, grid.spans_x_mm))  # fmt: skip
    notes = []
    for slug, spans in ((girder, along), (beam, across)):
        m = _member(slug)
        if not m.min_span_mm <= max(spans) <= m.max_span_mm:
            notes.append(f"A {m.label} of {max(spans) / 1000:g} m is outside the "
                         f"{m.min_span_mm / 1000:g} to {m.max_span_mm / 1000:g} m its depth "
                         "rule was given for.")  # fmt: skip
    if finished > grid.column_mm + TOUCH_MM:
        notes.append(f"The column finishes at {finished:g} mm, larger than the "
                     f"{grid.column_mm:g} mm the grid was fitted with: give it that size and fit "
                     "it again.")  # fmt: skip
    return Estimate(area, per_m2, combination, load, size, finished,
                    member_depth_mm(max(along), girder), member_depth_mm(max(across), beam),
                    len(grid.centers), tuple(notes))  # fmt: skip


# --- the drawing ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Framing:
    """A framing system of ``data/structural.toml``: the ``girder`` on the column lines and the
    ``beam`` between them (slugs of ``members``), the kind of ``column``, how many ``floors_above``
    a hall it usually has, and the loads to start from. The dead loads leave out what hangs."""

    slug: str
    label: str
    girder: str
    beam: str
    column: str
    floors_above: int
    roof_dead_kn_m2: float
    roof_live_kn_m2: float
    floor_dead_kn_m2: float
    floor_live_kn_m2: float
    source: str

    def levels(self, *, floors_above: int | None = None, hung_kn_m2: float = 0.0,
               snow_kn_m2: float = 0.0, live_kn_m2: float | None = None
               ) -> tuple[Level, ...]:  # fmt: skip
        """The levels over a hall, the roof first, with this system's loads.

        Parameters
        ----------
        floors_above
            The floors between the hall and the roof, or None for the system's usual number.
        hung_kn_m2
            What hangs from each level.
        snow_kn_m2
            The snow on the roof.
        live_kn_m2
            The live load on each floor above, or None for the system's own.

        Returns
        -------
        tuple[Level, ...]
            The levels.
        """
        n = self.floors_above if floors_above is None else floors_above
        if n < 0:
            raise StructuralError("The number of floors above is not negative.")
        live = self.floor_live_kn_m2 if live_kn_m2 is None else live_kn_m2
        roof = Level("Roof", self.roof_dead_kn_m2, roof_live_kn_m2=self.roof_live_kn_m2,
                     hung_kn_m2=hung_kn_m2, snow_kn_m2=snow_kn_m2)  # fmt: skip
        return (roof, *(Level(f"Floor {k} above", self.floor_dead_kn_m2, live,
                              hung_kn_m2=hung_kn_m2) for k in range(n, 0, -1)))  # fmt: skip

    def estimate(self, grid: ColumnGrid, *, height_mm: float, floors_above: int | None = None,
                 hung_kn_m2: float = 0.0, snow_kn_m2: float = 0.0, live_kn_m2: float | None = None,
                 girders_along: str = "x", min_column_mm: float = 0.0) -> Estimate:  # fmt: skip
        """First sizes for a grid framed this way: ``estimate`` with this system's members and
        ``levels``.

        Parameters
        ----------
        grid
            The column grid.
        height_mm
            The columns' unbraced height.
        floors_above, hung_kn_m2, snow_kn_m2, live_kn_m2
            As ``levels`` takes them.
        girders_along, min_column_mm
            As ``estimate`` takes them.

        Returns
        -------
        Estimate
            The sizes, with notes.
        """
        levels = self.levels(floors_above=floors_above, hung_kn_m2=hung_kn_m2,
                             snow_kn_m2=snow_kn_m2, live_kn_m2=live_kn_m2)  # fmt: skip
        return estimate(grid, levels, height_mm=height_mm, column=self.column, girder=self.girder,
                        beam=self.beam, girders_along=girders_along,
                        min_column_mm=min_column_mm)  # fmt: skip


@cache
@read_only
def framings() -> dict[str, Framing]:
    """The framing systems of ``data/structural.toml``, by slug.

    Returns
    -------
    dict[str, Framing]
        The systems.
    """
    return {r["slug"]: Framing(**r) for r in rows("structural", "framing")}


def framing(slug: str) -> Framing:
    """One framing system.

    Parameters
    ----------
    slug
        Its slug in ``data/structural.toml``, such as ``"joist-roof"``.

    Returns
    -------
    Framing
        The system.
    """
    try:
        return framings()[slug]
    except KeyError:
        known = ", ".join(framings())
        raise StructuralError(f"Unknown framing {slug!r}; one of {known}.") from None


def column_plan(fit: ColumnFit | ColumnGrid, *, cabinets: Sequence[Box] = (),
                keep_clear: Sequence[Box] = (), title: str = "") -> Drawing:  # fmt: skip
    """The grid over the layout: the floor kept clear, the cabinets, the column lines with
    their spans in meters, and the columns. A cabinet under a column and a column on floor
    kept clear are drawn in red.

    Parameters
    ----------
    fit
        A fitted grid, or a grid alone.
    cabinets
        Each cabinet's footprint.
    keep_clear
        Floor no column may stand on.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Drawing, Line, Rect, Text

    grid = fit.grid if isinstance(fit, ColumnFit) else fit
    struck = {k for _, k in hits(grid, cabinets)}
    blocked = {c for c, _ in hits(grid, keep_clear)}
    w, h = grid.width_mm, grid.depth_mm
    em = max(w, h) / 90
    bad, ink, line = "#c53030", "#1a202c", max(w, h) / 1500
    d = Drawing(title=title or "Column grid", stroke=line, font=em)
    d.add(Rect(0, 0, w, h, fill="#ffffff", stroke=ink, width=2 * line, layer="frame"))
    for b in keep_clear:
        d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], fill="#ebf4ff", stroke="none",
                   layer="spaces"))  # fmt: skip
    for k, b in enumerate(cabinets):
        d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], fill=bad if k in struck else "#cbd5e0",
                   stroke="#ffffff", width=line / 2, layer="equipment"))  # fmt: skip
    for i, x in enumerate(grid.xs_mm):
        d.add(Line(x, -1.5 * em, x, h, stroke="#718096", width=line, dash=True, layer="grid"),
              Text(x, -2.5 * em, str(i + 1), em, color=ink, layer="grid"))  # fmt: skip
    for j, y in enumerate(grid.ys_mm):
        d.add(Line(-1.5 * em, y, w, y, stroke="#718096", width=line, dash=True, layer="grid"),
              Text(-2.5 * em, y, Grid(kind="columns").y_label(j), em, color=ink,
                   layer="grid"))  # fmt: skip
    at = 0.0
    for s in grid.spans_x_mm:
        d.add(Text(at + s / 2, h + 1.5 * em, f"{s / 1000:.2f}", em * 0.8, color="#4a5568",
                   layer="dimensions"))  # fmt: skip
        at += s
    at = 0.0
    for s in grid.spans_y_mm:
        d.add(Text(w + 1.5 * em, at + s / 2, f"{s / 1000:.2f}", em * 0.8, color="#4a5568",
                   rotate=-90, layer="dimensions"))  # fmt: skip
        at += s
    for c, (b, name) in enumerate(zip(grid.boxes, grid.names, strict=True)):
        d.add(Rect(b[0], b[1], grid.column_mm, grid.column_mm, fill=bad if c in blocked else ink,
                   stroke="#ffffff", width=line / 2, layer="frame", title=name))  # fmt: skip
    if title:
        d.add(Text(0, -5 * em, title, em * 1.2, color=ink, anchor="start", layer="notes"))
    return d.fit(em)
