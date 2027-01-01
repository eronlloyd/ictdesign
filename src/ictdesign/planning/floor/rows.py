"""Rows of cabinets fitted around a room's columns, doors and walls (#994).

The room is fixed and everything else moves. The rows run one way (``Room.of(layout, "x")`` or
``"y"``) and stand in **lines** across the room: a line is cut into rows by the corridors, which
cross every line at the same place. Two exact searches place them, under the sizes of a rule file
(``Spacing.of(rules)``):

1. ``fit_lines``: the most lines of cabinets that fit across the room, for each number of lines
   that columns touch. A line faces the way its neighbors don't. A column may take cabinets'
   places in a line, or stand in an aisle that leaves a clear way beside it, but never in the path
   of the tray over a line. No line stands in front of a door in the walls at the rows' ends.
2. ``fit_rows``: the rows and corridors along the lines that keep the most cabinet positions, with
   a corridor at each door in the walls beside the lines. ``worth`` counts something else, such as
   whole SUs.

``row_plans`` runs both and ranks what they find. A place is a whole millimeter, and no place is
skipped: when a plan is not found, there is none under these sizes. The searches take each line and
row on its own terms; pods, trays and cables come after them. A how-to guide,
[Fit rows of cabinets around a room's columns](https://www.ictdesign.dev/howto/rows-around-columns/),
goes with it. ``planning.floor.mirror`` carries a plan into a second hall, and
``planning.floor.pods`` puts pods, MDAs and trays on it. When pods matter more than cabinets,
``planning.floor.pod_fit`` picks the rows.

>>> room = Room(20_000, 11_000, columns=((9_800, 5_000, 10_200, 5_400),))
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> best = row_plans(room, sizes)[0]
>>> [(x.y_mm, x.front, x.touched) for x in best.lines]
[(1200, 1, False), (4099, -1, True), (6998, 1, False)]
>>> best.rows, best.cabinets
((Row(x_mm=1225, cabinets=26),), 77)

The column stands in the second line's doors' swing. The row starts 25 mm past the way along the
wall, so that the column takes one position and not two.
"""

from __future__ import annotations

import heapq
import math
import re
from bisect import bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache
from itertools import pairwise
from typing import TYPE_CHECKING

from ...geometry.plan import bounding_box
from ...precision import COINCIDENT_MM
from ...spaces.building_joints import sure_joints
from ...spaces.floor import Layout, PlacedRack, RackGroup
from ...spaces.rack_views import frame
from ...spaces.racks import Rack
from .outline import check_walls, clear_spans, outside, slanted
from .rules import RuleError

if TYPE_CHECKING:
    from .rules import RuleSet

__all__ = ["Door", "Line", "Room", "Row", "RowPlan", "Spacing", "fit_lines", "fit_rows",
           "row_plans"]  # fmt: skip

Span = tuple[int, int]  # from, to: both ends included, whole millimeters
Box = tuple[int, int, int, int]
_FAR = 10**12


# --- the room ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Door:
    """A door in the room's wall: its ``name``, the ``span_mm`` of its opening along the wall,
    and whether the wall is at the rows' ends (``at_row_ends``) or runs beside the lines. An
    expansion joint of the building keeps cabinets away as an opening does, right across the room:
    ``joint`` marks one, ``at_row_ends`` when it runs along the rows."""

    name: str
    span_mm: Span
    at_row_ends: bool
    joint: bool = False


@dataclass(frozen=True, slots=True)
class Room:
    """A room in the rows' own frame: ``length_mm`` along the rows (x) and ``width_mm`` across them
    (y), from one corner. ``columns`` are boxes (x0, y0, x1, y1), as are ``areas``, the floor kept
    free of cabinets (``planning.floor.areas``), and ``missing``, what a rectangle of that size
    takes in outside the room's walls (``planning.floor.outline``). A room with slanted walls has
    its corners in ``outline`` too. ``turned`` says the rows run along the building's y."""

    length_mm: int
    width_mm: int
    columns: tuple[Box, ...] = ()
    doors: tuple[Door, ...] = ()
    turned: bool = False
    origin_mm: tuple[float, float] = (0.0, 0.0)
    areas: tuple[Box, ...] = ()
    missing: tuple[Box, ...] = ()
    outline: tuple[tuple[float, float], ...] = ()

    @classmethod
    def of(cls, layout: Layout, rows_along: str = "x") -> Room:
        """The room of a layout: its floor, the columns, doors and reserved areas among its
        keepouts, and the building's expansion joints that run square to its walls. Each of those
        counts right across the room, though it may stop or step aside.

        Parameters
        ----------
        layout
            The room, such as ``ifc.site.site_from_ifc`` reads from a model.
        rows_along
            The building's axis the rows are to run along, ``"x"`` or ``"y"``.

        Returns
        -------
        Room
            The room, its columns and areas rounded outward to whole millimeters.

        Raises
        ------
        RuleError
            The room isn't one outline without holes, or ``rows_along`` is not an axis.
        """
        if rows_along not in ("x", "y"):
            raise RuleError('Rows run along "x" or "y".')
        floor, turned = layout.floor, rows_along == "y"
        x0, y0, x1, y1 = floor.bounds
        missing_mm2 = (x1 - x0) * (y1 - y0) - floor.area_m2 * 1_000_000
        gone: list[tuple[float, ...]] = []
        shape: tuple[tuple[float, float], ...] = ()
        if missing_mm2 > x1 - x0 + y1 - y0:  # more than a millimeter off two walls
            try:
                check_walls(floor.outline)
            except RuleError as e:
                raise RuleError(f"{floor.name}: {e}") from None
            gone = [*outside(floor.outline)]
            if slanted(floor.outline):
                corners = [(x - x0, y - y0) for x, y in floor.outline]
                shape = tuple((y, x) if turned else (x, y) for x, y in corners)

        def framed(at: Sequence[float]) -> Box:
            a, b, c, d = _down(at[0] - x0), _down(at[1] - y0), _up(at[2] - x0), _up(at[3] - y0)
            return (b, a, d, c) if turned else (a, b, c, d)

        def box(outline: Sequence[tuple[float, float]]) -> Box:
            return framed(bounding_box(outline))

        width, length = _down(y1 - y0), _down(x1 - x0)
        if turned:
            width, length = length, width
        on_floor = [k for k in floor.keepouts if k.on_floor]
        columns = tuple(sorted({box(k.outline) for k in on_floor if k.kind == "column"}))
        areas = tuple(sorted({box(k.outline) for k in on_floor if k.kind == "reserved"}))
        missing = tuple(sorted(framed(g) for g in gone))
        # every wall a door can stand in: across the rows' ends, and beside the lines
        ends_at = {0, length, *(v for g in missing for v in (g[0], g[2]))}
        sides_at = {0, width, *(v for g in missing for v in (g[1], g[3]))}
        doors: list[Door] = []
        for k in on_floor:
            if k.kind == "door":
                a, b, c, d = box(k.outline)
                ends = min(abs(a + c - 2 * v) for v in ends_at)
                sides = min(abs(b + d - 2 * v) for v in sides_at)
                doors.append(Door(k.name, (b, d) if ends < sides else (a, c), ends < sides))
        for j in sure_joints(layout):
            if not j.square():
                continue
            for strip, (p, q) in zip(j.strips(), pairwise(j.points), strict=True):
                along = (p[1] == q[1]) != turned  # it runs the way the rows do
                at = framed(strip)
                span = (at[1], at[3]) if along else (at[0], at[2])
                doors.append(Door(j.name, span, along, True))
        doors.sort(key=lambda d: (d.at_row_ends, d.span_mm, d.name))
        return cls(length, width, columns, tuple(doors), turned, (x0, y0), areas, missing, shape)

    def clear(self, box: tuple[float, float, float, float], clear_mm: float) -> bool:
        """Whether a box stands inside slanted walls and ``clear_mm`` off every wall.

        Parameters
        ----------
        box
            The box, in the rows' frame.
        clear_mm
            What to keep clear, measured square to each wall.

        Returns
        -------
        bool
            Whether it does.
        """
        a, b, c, d = box
        return any(lo - COINCIDENT_MM <= a and c <= hi + COINCIDENT_MM
                   for lo, hi in _clear_spans(self.outline, b, d, clear_mm))  # fmt: skip

    def in_building(self, box: tuple[float, float, float, float]) -> tuple[float, ...]:
        """A box of the rows' frame, (x0, y0, x1, y1), in the building's own."""
        a, b, c, d = (box[1], box[0], box[3], box[2]) if self.turned else box
        x, y = self.origin_mm
        return a + x, b + y, c + x, d + y


@lru_cache(maxsize=4096)
def _clear_spans(outline: tuple[tuple[float, float], ...], y0: float, y1: float,
                 clear_mm: float) -> tuple[tuple[float, float], ...]:  # fmt: skip
    return tuple(clear_spans(outline, y0, y1, clear_mm))


def _down(v: float) -> int:
    return math.floor(round(v, 3))


def _up(v: float) -> int:
    return math.ceil(round(v, 3))


@dataclass(frozen=True, slots=True)
class Spacing:
    """The sizes the search keeps to, in millimeters: the least and the widest ``aisle_mm`` and
    ``corridor_mm``, and the fewest and the most cabinets in a row (``row_cabinets``).

    ``beside_column_mm`` is the clear way kept beside a column in an aisle, and ``wall_mm`` the
    clear way along the walls. A column within ``door_swing_mm`` of a cabinet's front or rear takes
    its place, as one within ``column_gap_mm`` beside it does. The tray over a line runs
    ``tray_mm`` behind the cabinets' fronts (its near and far edge) and keeps ``tray_gap_mm`` from
    any column. A cabinet is ``cabinet_mm`` wide and deep, and keeps ``beside_area_mm`` from a
    reserved area before and behind it.

    Racking that stands on the floor (``planning.floor.racking``) needs places for its posts: with
    ``post_gap_mm``, every row keeps a gap that wide at each end and between bays of up to
    ``bay_cabinets`` cabinets, the same from either end of the row.

    Every line keeps ``behind_mm`` behind its cabinets for rear-door coolers. Aisles, the way along
    the walls and the clear way beside a column are measured from there, not from the cabinets."""

    aisle_mm: Span
    corridor_mm: Span
    row_cabinets: tuple[int, int]
    beside_column_mm: int = 1200
    wall_mm: int = 1200
    door_swing_mm: int = 610
    column_gap_mm: int = 25
    tray_mm: Span = (100, 710)
    tray_gap_mm: int = 50
    cabinet_mm: tuple[int, int] = (600, 1070)
    beside_area_mm: int = 1200
    post_gap_mm: int = 0
    bay_cabinets: int = 4
    behind_mm: int = 0

    def __post_init__(self):
        if self.behind_mm < 0:
            raise RuleError("The space kept behind the cabinets is not below zero.")
        if self.post_gap_mm < 0 or self.bay_cabinets < 1:
            raise RuleError("A gap for posts is not below zero, and a bay has a cabinet or more.")
        for name in ("aisle_mm", "corridor_mm", "row_cabinets", "tray_mm"):
            a, b = getattr(self, name)
            if not 0 <= a <= b:
                raise RuleError(f"{name}: {a} to {b} is not a range.")
        if min(*self.cabinet_mm, self.row_cabinets[0]) <= 0 or min(
            self.beside_column_mm, self.wall_mm, self.door_swing_mm, self.column_gap_mm,
            self.tray_gap_mm, self.beside_area_mm) < 0:  # fmt: skip
            raise RuleError("A cabinet and a row have a size, and no clearance is below zero.")

    @property
    def deep_mm(self) -> int:
        """How much floor a line takes across: its cabinets and what is kept behind them."""
        return self.cabinet_mm[1] + self.behind_mm

    def bays(self, cabinets: int) -> tuple[int, ...]:
        """How many cabinets stand in each bay of a row, between the gaps for posts: one bay when
        there are no gaps.

        >>> s = Spacing((1829, 2440), (1830, 3050), (10, 26), post_gap_mm=120, bay_cabinets=4)
        >>> s.bays(8), s.bays(10), s.bays(13), s.long_mm(10)
        ((4, 4), (3, 4, 3), (3, 2, 3, 2, 3), 6480)
        """
        return _bays(cabinets, self.bay_cabinets) if self.post_gap_mm else (cabinets,)

    def gaps_mm(self, cabinets: int) -> tuple[int, ...]:
        """How far along a row each of its gaps for posts starts; none when it keeps no gaps."""
        if not self.post_gap_mm:
            return ()
        out = [0]
        for n in self.bays(cabinets):
            out.append(out[-1] + self.post_gap_mm + n * self.cabinet_mm[0])
        return tuple(out)

    def places_mm(self, cabinets: int) -> tuple[int, ...]:
        """How far along a row each of its cabinets starts."""
        return _places(self.cabinet_mm[0], self.post_gap_mm, self.bays(cabinets))

    def long_mm(self, cabinets: int) -> int:
        """How long a row of so many cabinets is, with its gaps for posts."""
        gaps = len(self.bays(cabinets)) + 1 if self.post_gap_mm else 0
        return cabinets * self.cabinet_mm[0] + gaps * self.post_gap_mm

    def fits(self, long_mm: int) -> int:
        """The most cabinets that stand in a row of this length, with its gaps for posts."""
        k = max(0, long_mm) // self.cabinet_mm[0]
        while k and self.long_mm(k) > long_mm:
            k -= 1
        return k

    def of_size(self, cabinet_mm: tuple[int, int]) -> Spacing:
        """The same sizes to keep for cabinets of another size. A bay between two gaps for posts
        then has as many as fit where ``bay_cabinets`` of the first stood, and one at least: beams
        stay about as long, and posts line up from one size to the next where they can.

        >>> s = Spacing((1829, 2440), (1830, 3050), (10, 26), post_gap_mm=120, bay_cabinets=4)
        >>> wide = s.of_size((800, 1200))
        >>> wide.bay_cabinets, s.gaps_mm(12), wide.gaps_mm(9)
        (3, (0, 2520, 5040, 7560), (0, 2520, 5040, 7560))
        """
        if cabinet_mm == self.cabinet_mm:
            return self
        bay = max(1, self.bay_cabinets * self.cabinet_mm[0] // cabinet_mm[0])
        return replace(self, cabinet_mm=cabinet_mm, bay_cabinets=bay if self.post_gap_mm
                       else self.bay_cabinets)  # fmt: skip

    @classmethod
    def of(cls, rules: RuleSet, rack: Rack | None = None) -> Spacing:
        """The sizes a rule file sets. ``aisle-min``, ``aisle-max``, ``corridor-min``,
        ``corridor-max``, ``row-min`` and ``row-max`` must be there; ``beside-column``, ``wall``,
        ``door-swing``, ``column-gap``, ``tray-gap`` and ``beside-area`` may be.

        Parameters
        ----------
        rules
            The rules, from ``rules.load``.
        rack
            The cabinet for every place; one of 600 by 1070 mm by default.

        Returns
        -------
        Spacing
            The sizes.

        Raises
        ------
        RuleError
            A setting is missing, in another unit, or not one whole number; or the cabinet's size
            isn't whole millimeters.
        """
        have = {s.id: s for s in rules.settings}
        needed = {"aisle-min", "aisle-max", "corridor-min", "corridor-max", "row-min", "row-max"}
        more = {"beside-column": "beside_column_mm", "wall": "wall_mm",
                "door-swing": "door_swing_mm", "column-gap": "column_gap_mm",
                "tray-gap": "tray_gap_mm", "beside-area": "beside_area_mm"}  # fmt: skip
        bad = [f"{i}: missing; the search for rows needs it" for i in sorted(needed - have.keys())]
        got: dict[str, int] = {}
        for i in sorted((needed | more.keys()) & have.keys()):
            s = have[i]
            unit = "cabinets" if i.startswith("row-") else "mm"
            if s.unit != unit:
                bad.append(f"{i}: give it in {unit}, not {s.unit}")
            elif isinstance(s.value, tuple) or s.value != int(s.value):
                bad.append(f"{i}: give one whole number")
            else:
                got[i] = int(s.value)
        size = {}
        if rack:
            f = frame(rack.rack_type)
            wide, deep = int(f.width_mm), int(f.depth_mm)
            if (wide, deep) != (f.width_mm, f.depth_mm):
                bad.append(f"{rack.label}: the rows need a cabinet of whole millimeters, not "
                           f"{f.width_mm:g} by {f.depth_mm:g} mm")  # fmt: skip
            size["cabinet_mm"] = (wide, deep)
        if bad:
            raise RuleError("\n".join(bad))
        return cls((got["aisle-min"], got["aisle-max"]), (got["corridor-min"], got["corridor-max"]),
                   (got["row-min"], got["row-max"]), **size,  # type: ignore[arg-type]
                   **{name: got[i] for i, name in more.items() if i in got})  # type: ignore[arg-type]  # fmt: skip


# --- sets of places ------------------------------------------------------------------------


@cache
def _bays(cabinets: int, most: int) -> tuple[int, ...]:
    """Bays of at most ``most``, as few and as even as they come and the same from either end."""
    count = max(1, -(-cabinets // most))
    if count % 2 == 0 and cabinets % 2:
        count += 1  # an odd row has a bay in its middle
    half, middle = count // 2, 0
    if count % 2:
        sizes = [n for n in range(1, most + 1) if (cabinets - n) % 2 == 0
                 and half <= (cabinets - n) // 2 <= half * most] or [cabinets]  # fmt: skip
        middle = min(sizes, key=lambda n: (abs(n - cabinets / count), -n))
    side, more = divmod((cabinets - middle) // 2, half) if half else (0, 0)
    near = tuple(side + (i < more) for i in range(half))
    return (*near, *((middle,) if middle else ()), *reversed(near))


@cache
def _places(wide: int, gap: int, bays: tuple[int, ...]) -> tuple[int, ...]:
    out, x = [], 0
    for n in bays:
        x += gap
        out += [x + i * wide for i in range(n)]
        x += n * wide
    return tuple(out)


def _join(spans: Iterable[Span]) -> list[Span]:
    """The same places as few spans, in order."""
    out: list[Span] = []
    for a, b in sorted(s for s in spans if s[0] <= s[1]):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _less(spans: Iterable[Span], cut: Iterable[Span]) -> list[Span]:
    """The places in ``spans`` outside every cut."""
    out = list(spans)
    for a, b in cut:
        if a <= b:
            out = [p for x, y in out for p in ((x, min(y, a - 1)), (max(x, b + 1), y))
                   if p[0] <= p[1]]  # fmt: skip
    return _join(out)


def _both(one: Iterable[Span], two: Sequence[Span]) -> list[Span]:
    return _join((max(a, c), min(b, d)) for a, b in one for c, d in two)


# --- lines across the room -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Line:
    """A line of cabinets across the room: the near side of its cabinets at ``y_mm``, their
    ``front`` toward lower y (-1) or higher (1), and whether a column stands in it or in its
    doors' swing (``touched``). In a hall that mixes blocks (``planning.floor.mixed``), it has the
    width and depth of its cabinets (``cabinet_mm``) and the number of its ``band``."""

    y_mm: int
    front: int
    touched: bool = False
    cabinet_mm: Span | None = field(default=None, repr=False)
    band: int = field(default=0, repr=False)


def _bands(room: Room) -> list[Span]:
    """Where columns stand across the lines. Those that overlap are one."""
    out: list[Span] = []
    for a, b in sorted({(c[1], c[3]) for c in room.columns}):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _standing(room: Room, s: Spacing, bands: list[Span]) -> dict[tuple[int, bool], list[Span]]:
    """Where the floor of a line may start, by its front and whether a column touches it. What is
    kept behind the cabinets counts with them: ``_line`` says where those stand."""
    depth, last = s.deep_mm, room.width_mm - s.wall_mm - s.deep_mm
    # in front of a door: the line and the opening overlap
    doors = [(a - depth + 1, b - 1) for d in room.doors if d.at_row_ends for a, b in [d.span_mm]]
    free = _less([(s.wall_mm, last)], doors)
    near = [(a - depth - s.door_swing_mm + 1, b + s.door_swing_mm - 1) for a, b in bands]
    out = {}
    for front in (-1, 1):
        t0, t1 = s.tray_mm if front < 0 else (depth - s.tray_mm[1], depth - s.tray_mm[0])
        path = [(a - t1 - s.tray_gap_mm + 1, b - t0 + s.tray_gap_mm - 1) for a, b in bands]
        may = _less(free, path)
        out[front, False] = _less(may, near)
        out[front, True] = _both(may, _join(near))
    return out


def _line(s: Spacing, at: int, front: int, touched: bool) -> Line:
    """The line whose floor starts at a place: one that faces up has its cabinets beyond what is
    kept behind them."""
    return Line(at + s.behind_mm * (front > 0), front, touched)


def _aisles_from(spans: Iterable[Span], bands: list[Span], beside: int, least: int,
                 most: int) -> list[Span]:  # fmt: skip
    """Where an aisle that starts somewhere in ``spans`` may end: ``least`` to ``most`` wide,
    with ``beside`` clear on one side of any column in it."""
    cuts = sorted({c for a, b in bands for c in (a - beside + 1, b)})
    out: list[Span] = []
    for a, b in spans:
        at = [a, *(c for c in cuts if a < c <= b), b + 1]
        for lo, nxt in pairwise(at):
            # all of these starts see the same columns too close behind them
            shut = [(c0 + 1, c1 + beside - 1) for c0, c1 in bands if c0 - beside < lo < c1]
            out += _less([(lo + least, nxt - 1 + most)], shut)
    return _join(out)


def _aisle_starts(end: int, bands: list[Span], beside: int, least: int, most: int) -> list[Span]:
    """The other way around: where an aisle that ends at ``end`` may start."""
    shut = [(c0 - beside + 1, c1 - 1) for c0, c1 in bands if c0 < end < c1 + beside]
    return _less([(end - most, end - least)], shut)


def fit_lines(room: Room, spacing: Spacing) -> list[tuple[Line, ...]]:
    """The most lines of cabinets that fit across the room.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep.

    Returns
    -------
    list[tuple[Line, ...]]
        The most lines with no column touching any, then the most with one touched, and so on, as
        long as each gives more lines than the one before. Empty when not even one line fits.
    """
    s, bands, depth = spacing, _bands(room), spacing.deep_mm
    stand = _standing(room, s, bands)
    first = _aisles_from([(0, 0)], bands, s.beside_column_mm, s.wall_mm, room.width_mm)
    behind = _aisle_starts(room.width_mm, bands, s.beside_column_mm, s.wall_mm, room.width_mm)
    last = [(a - depth, b - depth) for a, b in behind]
    # reach[n]: where the line numbered n may stand, by its front and the lines touched so far
    reach: list[dict[tuple[int, int], list[Span]]] = [{}]
    for (front, touched), may in stand.items():
        if got := _both(first, may):
            reach[0][front, int(touched)] = got
    if not reach[0]:
        return []
    while True:
        new: dict[tuple[int, int], list[Span]] = {}
        for (front, hits), at in reach[-1].items():
            to = _aisles_from([(a + depth, b + depth) for a, b in at], bands,
                              s.beside_column_mm, *s.aisle_mm)  # fmt: skip
            for touched in (False, True):
                if got := _both(to, stand[-front, touched]):
                    k = (-front, hits + touched)
                    new[k] = _join([*new.get(k, ()), *got])
        if not new:
            break
        reach.append(new)
    best: dict[int, tuple[int, int, int]] = {}  # lines touched: how many lines, -place, front
    for n, states in enumerate(reach, 1):
        for (front, hits), at in states.items():
            if got := _both(at, last):
                best[hits] = max(best.get(hits, (0, 0, 0)), (n, -got[0][0], -front))
    out, most = [], 0
    for hits in sorted(best):
        n, place, front = best[hits]
        if n > most:
            most = n
            out.append(_trace(reach, stand, bands, s, n, -front, hits, -place))
    return out


def _trace(reach, stand, bands, s: Spacing, n: int, front: int, hits: int,
           at: int) -> tuple[Line, ...]:  # fmt: skip
    """The lines that lead to this last one, each aisle as narrow as it may be."""
    depth, out = s.deep_mm, []
    while True:
        touched = not _holds(stand[front, False], at)
        out.append(_line(s, at, front, touched))
        n, front, hits = n - 1, -front, hits - touched
        if not n:
            return tuple(reversed(out))
        starts = _aisle_starts(at, bands, s.beside_column_mm, *s.aisle_mm)
        at = _both([(a - depth, b - depth) for a, b in starts], reach[n - 1][front, hits])[-1][1]


def _holds(spans: Sequence[Span], v: int) -> bool:
    i = bisect_right(spans, (v, _FAR)) - 1
    return i >= 0 and spans[i][1] >= v


# --- rows along the lines ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Row:
    """The same stretch of every line, from one corridor to the next: it starts at ``x_mm`` and
    is ``cabinets`` positions long, with any gaps for posts (``Spacing.long_mm``). Where lines
    have cabinets of several widths, it says its length (``long_mm``), and ``cabinets`` counts
    those of the hall's own width."""

    x_mm: int
    cabinets: int
    long_mm: int | None = field(default=None, repr=False)


Step = tuple[int, int, float]  # from, to, and the most anything there is worth


def _over(steps: Iterable[Step]) -> list[Step]:
    """The best value at each place, as steps in order."""
    todo = sorted(steps)
    marks = sorted({x for a, b, _ in todo for x in (a, b + 1)})
    out: list[Step] = []
    live: list[tuple[float, int]] = []
    i = 0
    for a, b in pairwise(marks):
        while i < len(todo) and todo[i][0] <= a:
            heapq.heappush(live, (-todo[i][2], todo[i][1]))
            i += 1
        while live and live[0][1] < a:
            heapq.heappop(live)
        if live:
            v = -live[0][0]
            if out and out[-1][1] == a - 1 and out[-1][2] == v:
                out[-1] = (out[-1][0], b - 1, v)
            else:
                out.append((a, b - 1, v))
    return out


def _gaps(room: Room) -> list[Span]:
    """The clear strips between the columns, seen along the lines."""
    out, x = [], 0
    for a, b in sorted({(c[0], c[2]) for c in room.columns}):
        if a > x:
            out.append((x, a))
        x = max(x, b)
    return [*out, (x, room.length_mm)] if x < room.length_mm else out


def _taken(columns: Sequence[Span], s: Spacing, x: int, k: int) -> frozenset[int]:
    """The positions of a row of ``k`` cabinets from ``x`` that columns take."""
    wide, gap = s.cabinet_mm[0], s.column_gap_mm
    if s.post_gap_mm:
        at = s.places_mm(k)
        near = [(a - gap - x, b + gap - x) for a, b in columns]
        return frozenset(
            i for i, p in enumerate(at) if any(a < p + wide and b > p for a, b in near)
        )
    return frozenset(i for a, b in columns if b + gap > x and a - gap < x + k * wide
                     for i in range(max(0, (a - gap - x) // wide), min(k, -((x - b - gap) // wide)))
                     if a - gap < x + (i + 1) * wide and b + gap > x + i * wide)  # fmt: skip


class _Lost(dict[int, int]):
    """How many positions of a row of ``k`` cabinets columns take, by where the row starts: each
    worked out the first time it is asked for."""

    def __init__(self, columns: Sequence[Span], s: Spacing, k: int):
        super().__init__()
        self.of = columns, s, k

    def __missing__(self, x: int) -> int:
        columns, s, k = self.of
        self[x] = n = len(_taken(columns, s, x, k))
        return n


@lru_cache(maxsize=256)  # a room tried at many lengths keeps its columns
def _lost(columns: tuple[Span, ...], s: Spacing, k: int) -> _Lost:
    return _Lost(columns, s, k)


def _turns(room: Room, columns: Sequence[Span], s: Spacing, k: int) -> list[int]:
    """The places where a row's start changes which of its ``k`` positions a column takes."""
    wide, gap = s.cabinet_mm[0], s.column_gap_mm
    if s.post_gap_mm:
        return sorted({at for p in s.places_mm(k) for a, b in columns
                       for at in (a - gap - p - wide + 1, b + gap - p)
                       if 0 < at <= room.length_mm})  # fmt: skip
    turns = sorted({t % wide for a, b in columns for t in (a - gap + 1, b + gap)})
    return [m * wide + t for m in range(room.length_mm // wide + 1) for t in turns]


def fit_rows(room: Room, spacing: Spacing, *, clean: int = 1, touched: int = 0,
             pairs: bool = False,
             worth: Callable[[int], float] | None = None) -> tuple[Row, ...]:  # fmt: skip
    """The rows and corridors along the lines that keep the most.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep.
    clean, touched
        How many lines no column touches, and how many one does. Every column takes its
        positions from each touched line.
    pairs
        Only an even number of rows, so that each has a main corridor at one end.
    worth
        What a row with so many cabinets is worth; the number of cabinets by default. It must
        depend on nothing else.

    Returns
    -------
    tuple[Row, ...]
        The rows, in order. Empty when none fits or none is worth anything.
    """
    s = spacing
    value = worth or float
    columns, gaps = sorted({(c[0], c[2]) for c in room.columns}), _gaps(room)
    doors = [d.span_mm for d in room.doors if not d.at_row_ends]
    least, most = s.corridor_mm
    each = [value(k) for k in range(s.row_cabinets[1] + 1)]
    lengths = range(max(1, s.row_cabinets[0]), s.row_cabinets[1] + 1)
    turns = {k: _turns(room, columns, s, k) for k in lengths}
    lost = {k: _lost(tuple(columns), s, k) for k in lengths} if touched else {}
    kept: dict[tuple[int, int], float] = {}

    def worth_at(x: int, k: int) -> float:
        if (x, k) not in kept:
            left = k - lost[k][x] if touched else k
            kept[x, k] = clean * each[k] + touched * each[left]
        return kept[x, k]

    wall = s.wall_mm
    # the way along each end wall is clear, beside any column on it
    first = [(max(g0 + wall, wall), room.length_mm) for g0, g1 in gaps if g1 - g0 >= wall][:1]
    after = [min(g1, room.length_mm) - wall for g0, g1 in gaps if g1 - g0 >= wall][-1:]
    if not first or not after:
        return ()
    starts: list[Step] = [(a, b, 0.0) for a, b in first]
    layers: list[tuple[list[Step], list[Step]]] = []
    while starts:
        ends: list[Step] = []
        for k in lengths:
            long, cuts = s.long_mm(k), turns[k]
            shut = [(a - long + 1, b - 1) for a, b in doors]
            for a, b, v in starts:
                for lo, hi in _less([(a, min(b, after[0] - long))], shut):
                    at = [lo, *cuts[bisect_right(cuts, lo) : bisect_right(cuts, hi)], hi + 1]
                    ends += [(p + long, q - 1 + long, v + worth_at(p, k))
                             for p, q in pairwise(at)]  # fmt: skip
        ends = _over(ends)
        layers.append((starts, ends))
        starts = _over((max(a + least, g0 + least), min(b, g1 - least) + most, v)
                       for a, b, v in ends for g0, g1 in gaps
                       if g1 - g0 >= least and a <= g1 - least
                       and max(a + least, g0 + least) <= min(b, g1 - least) + most)  # fmt: skip
    best = max(((v, -n, -a) for n, (_, ends) in enumerate(layers) if n % 2 or not pairs
                for a, _, v in ends), default=(0.0, 0, 0))  # fmt: skip
    if best[0] <= 0:
        return ()
    v, n, end = best[0], -best[1], -best[2]
    out: list[Row] = []
    while True:
        begin, _ = layers[n]
        x, k, v = next((x, k, u) for k in reversed(lengths)
                       for x in [end - s.long_mm(k)]
                       if (u := _value(begin, x)) is not None
                       and not any(a < end and b > x for a, b in doors)
                       and u + worth_at(_cut(turns[k], x), k) == v)  # fmt: skip
        out.append(Row(x, k))
        if not n:
            return tuple(reversed(out))
        n -= 1
        # the narrowest corridor before it that leaves a clear way between its columns
        stops: list[int] = []
        for a, b, u in layers[n][1]:
            for g0, g1 in gaps:
                hi = min(b, g1 - least, x - least)
                if u == v and g1 - g0 >= least and g0 + least <= x and max(a, x - most) <= hi:
                    stops.append(hi)
        end = max(stops)


def _cut(cuts: Sequence[int], x: int) -> int:
    """A place where a row takes the same positions as one from ``x``."""
    i = bisect_right(cuts, x) - 1
    return cuts[i] if i >= 0 else x


def _value(steps: Sequence[Step], x: int) -> float | None:
    i = bisect_right(steps, (x, _FAR, 0.0)) - 1
    return steps[i][2] if i >= 0 and steps[i][1] >= x else None


# --- both ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RowPlan:
    """The ``lines`` and ``rows`` of cabinet positions in a ``room``, at one ``spacing``. Lines,
    rows and places are numbered from the room's corner, or from the other side
    (``lines_from_far``) or the other end (``rows_from_far``), as in a mirrored hall
    (``planning.floor.mirror``). ``mirror_of`` names the layout such a plan was mirrored from, and
    ``place`` writes it on the layout."""

    room: Room
    spacing: Spacing
    lines: tuple[Line, ...]
    rows: tuple[Row, ...]
    lines_from_far: bool = False
    rows_from_far: bool = False
    mirror_of: str = ""

    def positions(self) -> list[tuple[int, int, int, Box]]:
        """Every position a cabinet can stand in: its line, its row and its place in the row, each
        from 0 as the plan numbers them, and its footprint in the rows' frame. In the order of
        those numbers. A position on a reserved area, or whose working floor is, isn't one; nor is
        one that would narrow a corridor beside an area, or stands outside the room's walls or in
        the way along them."""
        out = []
        long: list[list[int]] = []  # how many positions each row has, in each line
        for n, line in enumerate(self.lines):
            s = self.spacing_of(line)
            wide, depth = s.cabinet_mm
            at = [self.stretch(line, m) for m in range(len(self.rows))]
            long.append([k for _, k in at])
            along = [[x + p for p in s.places_mm(k)] for x, k in at]
            y0, y1 = line.y_mm, line.y_mm + depth
            lo, hi = self.floor_mm(line)
            near = [(a, c) for a, b, c, d in self.room.columns
                    if b < hi + s.door_swing_mm and d > lo - s.door_swing_mm]  # fmt: skip
            for m, (x0, k) in enumerate(at):
                taken = _taken(near, s, x0, k)
                out += [(n, m, i, (x, y0, x + wide, y1))
                        for i, x in enumerate(along[m]) if i not in taken]  # fmt: skip
        if self.room.missing:
            out = self._in_the_walls(out)
        for area in self.room.areas:
            out = self._clear_of(area, out)
        if self.lines_from_far:
            out = [(len(self.lines) - 1 - n, m, i, box) for n, m, i, box in out]
        if self.rows_from_far:
            if self.lines_from_far:
                long.reverse()
            out = [(n, len(self.rows) - 1 - m, long[n][m] - 1 - i, box)
                   for n, m, i, box in out]  # fmt: skip
        return sorted(out)

    @property
    def numbered(self) -> tuple[Line, ...]:
        """The lines in the order the plan numbers them."""
        return self.lines[::-1] if self.lines_from_far else self.lines

    def size_mm(self, line: Line) -> Span:
        """The width and depth of a line's cabinets."""
        return line.cabinet_mm or self.spacing.cabinet_mm

    def floor_mm(self, line: Line) -> Span:
        """The floor a line takes across the room, from and to: its cabinets and what is kept behind
        them (``Spacing.behind_mm``)."""
        behind, y = self.spacing.behind_mm, line.y_mm
        end = y + self.size_mm(line)[1]
        return (y, end + behind) if line.front < 0 else (y - behind, end)

    def spacing_of(self, line: Line) -> Spacing:
        """The sizes to keep in a line: the plan's, with the line's own cabinets."""
        return self.spacing.of_size(line.cabinet_mm) if line.cabinet_mm else self.spacing

    def long_mm(self, row: Row) -> int:
        """How long a row is, with its gaps for posts."""
        return self.spacing.long_mm(row.cabinets) if row.long_mm is None else row.long_mm

    def stretch(self, line: Line, row: int) -> Span:
        """Where the cabinets of one line start in a row, which is numbered from the room's corner,
        and how many positions there are. Where they don't fill its length, they stand at the end
        by the row's main corridor."""
        r = self.rows[row]
        if r.long_mm is None:
            return r.x_mm, r.cabinets
        s = self.spacing_of(line)
        k = s.fits(r.long_mm)
        return (r.x_mm if row % 2 else r.x_mm + r.long_mm - s.long_mm(k)), k

    def _in_the_walls(self, spots: list[tuple[int, int, int, Box]]
                      ) -> list[tuple[int, int, int, Box]]:  # fmt: skip
        """The positions inside the room's walls that leave the way along them clear. Where rows
        keep gaps for posts, a wall takes whole bays, so that a post stands at the row's new end."""
        s = self.spacing
        wall, end = s.wall_mm, s.wall_mm + s.post_gap_mm
        keep = [(a - end, b - wall, c + end, d + wall) for a, b, c, d in self.room.missing]
        # the floor behind the cabinets, for their rear doors, is inside the walls too
        at = [self.floor_mm(x) for x in self.lines]
        if self.room.outline:
            post = s.post_gap_mm
            gone = {(n, m, i) for n, m, i, (x0, _, x1, _) in spots
                    if not self.room.clear((x0 - post, at[n][0], x1 + post, at[n][1]),
                                           wall)}  # fmt: skip
        else:
            gone = {(n, m, i) for n, m, i, (x0, _, x1, _) in spots for a, b, c, d in keep
                    if x0 < c and x1 > a and at[n][0] < d and at[n][1] > b}  # fmt: skip
        if s.post_gap_mm:
            bay = {(n, m): [b for b, long in enumerate(self.spacing_of(line).bays(k))
                            for _ in range(long)]
                   for n, line in enumerate(self.lines) for m in range(len(self.rows))
                   for _, k in [self.stretch(line, m)]}  # fmt: skip
            shut = {(n, m, bay[n, m][i]) for n, m, i in gone}
            return [x for x in spots if (*x[:2], bay[x[:2]][x[2]]) not in shut]
        return [x for x in spots if x[:3] not in gone]

    def _clear_of(self, area: Box, spots: list[tuple[int, int, int, Box]]
                  ) -> list[tuple[int, int, int, Box]]:  # fmt: skip
        """The positions that leave an area free, and each corridor its width beside it."""
        a, b, c, d = area
        work, least = self.spacing.beside_area_mm, self.spacing.corridor_mm[0]
        least += self.spacing.post_gap_mm  # a post may stand at the row's end
        at = [self.floor_mm(x) for x in self.lines]
        spots = [s for s in spots if s[3][0] >= c or s[3][2] <= a
                 or at[s[0]][0] - work >= d or at[s[0]][1] + work <= b]  # fmt: skip
        if not (any(s[3][3] <= b for s in spots) and any(s[3][1] >= d for s in spots)):
            return spots  # the corridors end at it
        for one, two in pairwise(self.rows):
            if a >= two.x_mm or c <= one.x_mm + self.long_mm(one):
                continue
            level = [s for s in spots if s[3][1] < d and s[3][3] > b]
            before = [s for s in level if s[3][2] <= a and s[3][2] > a - least]
            after = [s for s in level if s[3][0] >= c and s[3][0] < c + least]
            if before and after:  # the side that takes fewer makes way
                gone = {s[:3] for s in min((after, before), key=len)}
                spots = [s for s in spots if s[:3] not in gone]
        return spots

    def row_number(self, line: int, row: int) -> int:
        """The number a row goes by on the floor, from 1, counted line by line: ``line`` and
        ``row`` are from 0, as ``positions`` gives them."""
        return line * len(self.rows) + row + 1

    @property
    def cabinets(self) -> int:
        """How many cabinets it holds."""
        return len(self.positions())

    @property
    def lost(self) -> int:
        """How many positions columns and reserved areas take."""
        every = sum(self.stretch(x, m)[1] for x in self.lines for m in range(len(self.rows)))
        return every - self.cabinets

    def place(self, layout: Layout, rack: Rack, *, prefix: str = "") -> Layout:
        """The layout with a rack in every position, each row a group of its own, numbered line
        by line, to draw or check with ``spaces.floor``.

        Parameters
        ----------
        layout
            The layout the room came from. It is left as it is.
        rack
            The rack to stand in each position.
        prefix
            What goes before each row's name, such as ``"H2 "`` for *H2 Row 1*, to tell the rows of
            two halls on one layout apart.

        Returns
        -------
        Layout
            A copy of the layout with these racks after its own.

        Raises
        ------
        RuleError
            The rack is not the size the rows were fitted for, or the layout already has rows of
            these names.
        """
        f = frame(rack.rack_type)
        if any((f.width_mm, f.depth_mm) != self.size_mm(x) for x in self.lines):
            wide, depth = self.spacing.cabinet_mm
            raise RuleError(f"The rows are for cabinets of {wide} by {depth} mm; {rack.label} is "
                            f"{f.width_mm:g} by {f.depth_mm:g} mm.")  # fmt: skip
        ways = ("west", "east") if self.room.turned else ("north", "south")
        lines = self.numbered
        there = {p.group.slug for p in layout.racks if p.group}
        racks = []
        for n, m, _, box in self.positions():
            row = self.row_number(n, m)
            x, y, *_ = self.room.in_building(box)
            name = f"{prefix}Row {row}"
            if _slug(name) in there:
                raise RuleError(f"The layout already has a {name}: pass a prefix for these rows.")
            racks.append(PlacedRack(rack, x, y, ways[lines[n].front > 0],
                                    RackGroup(_slug(name), name)))  # fmt: skip
        return replace(layout, racks=[*layout.racks, *racks],
                       mirrored_from=self.mirror_of or layout.mirrored_from)  # fmt: skip


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def row_plans(room: Room, spacing: Spacing, *, pairs: bool = False,
              worth: Callable[[int], float] | None = None) -> list[RowPlan]:  # fmt: skip
    """Rows for each way ``fit_lines`` finds to fill the room, the most cabinets first.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep.
    pairs, worth
        As ``fit_rows`` takes them.

    Returns
    -------
    list[RowPlan]
        The plans that hold a cabinet. Empty when the room has no space for one row.
    """
    out = []
    for lines in fit_lines(room, spacing):
        hits = sum(x.touched for x in lines)
        rows = fit_rows(room, spacing, clean=len(lines) - hits, touched=hits, pairs=pairs,
                        worth=worth)  # fmt: skip
        if rows:
            out.append(RowPlan(room, spacing, lines, rows))
    return sorted(out, key=lambda p: (-p.cabinets, len(p.lines)))
