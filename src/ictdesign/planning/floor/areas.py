"""A hall's floor as a grid of named tiles, and areas of it kept free (#980, #994).

A ``FloorGrid`` names every tile of a floor: rows are letters, from the wall at the top of the plan
down (A to Z, then AA), and columns are numbers from the wall on the left, so ``B2`` is one tile in
from both. ``tile`` is any size, ``start`` is a corner of any real floor tile, so that the names
match what is on the site, and ``split`` cuts each tile into finer units (``B2.1.4``: its first
row of units, the fourth across). None of them moves anything else on the plan.

A ``ReservedArea`` is floor kept for a parked lift, staging, a test bench or later growth. It is
given by tiles (``B2:D3``), by a corner and a size, or by a size ``near`` a door. A length is a
number of millimeters or text in any unit (``"6 ft 3 in"``), and is never rounded to the grid.

``reserve`` puts the areas on a layout, as keepouts of the kind ``reserved``. From then on the
search for a layout, walks and equipment routes go around them. ``check_areas`` says what is wrong
with where they are, and ``place_near`` finds the places near doors, in a layout that has its
cabinets.

>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> hall = Layout(Floor("Hall", rect(0, 0, 6000, 4800)))
>>> grid = FloorGrid.of(hall, tile=600)
>>> grid.tile((650, 700)), grid.box("B2:D3")
('B2', (600.0, 600.0, 1800.0, 2400.0))
>>> lift = ReservedArea("Lift parking", corner=(600, 600), size=("6 ft 3 in", "32 in"))
>>> grid.area(lift)
(600.0, 600.0, 2505.0, 1412.8)
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any

from ...draw import Drawing, Line, Text
from ...geometry.plan import Box, Point, bounding_box, box_inside, boxes_overlap
from ...precision import COINCIDENT_MM, fmt, snap
from ...problems import Problem
from ...spaces.floor import G, Keepout, Layout, PlacedRack, rect
from ...spaces.keys import rack_name
from ...units import UnitError, length_mm
from .open_floor import _corridors, _rectangles
from .outline import outside
from .rules import RuleError
from .walks import _doorstep, _merged, _outside, _whole, walks

__all__ = ["RESERVED", "FloorGrid", "ReservedArea", "add_grid", "check_areas", "place_near",
           "reserve"]  # fmt: skip

RESERVED = "reserved"  # the kind of keepout an area is
NAMES = "reserved-areas"  # the layer of their names
_SMALLEST_TILE_MM = 100.0
Length = float | str
_CELL = re.compile(r"([A-Z]+)([1-9]\d*)(?:\.([1-9]\d*)\.([1-9]\d*))?")


def _mm(value: Length, what: str) -> float:
    """A length in mm, from a number of them or text with its unit."""
    if isinstance(value, str):
        try:
            return length_mm(value)
        except UnitError as e:
            raise RuleError(f"{what}: {e}") from None
    if isinstance(value, bool) or not math.isfinite(value):
        raise RuleError(f"{what}: {value} is not a length.")
    return float(value)


def _letters(n: int) -> str:
    """A row's letters from its number, from 0: A to Z, then AA."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _number(letters: str) -> int:
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n - 1


@dataclass(frozen=True, slots=True)
class ReservedArea:
    """An area to keep free: its ``name``, and where it is, in one of three ways. ``tiles`` is a
    tile or the first and the last of a block (``"B2:D3"``); ``corner`` and ``size`` are lengths
    from the room's top left corner, across and down the plan; ``near`` names a door, for an area
    with only a ``size``. ``weight_kg`` is what stands on it, if the floor under it is to be
    checked."""

    name: str
    tiles: str = ""
    corner: tuple[Length, Length] | None = None
    size: tuple[Length, Length] | None = None
    near: str = ""
    weight_kg: float | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise RuleError("A reserved area needs a name.")
        ways = [bool(self.tiles), self.corner is not None, bool(self.near)]
        if sum(ways) != 1 or bool(self.tiles) == (self.size is not None):
            raise RuleError(f"{self.name}: give its tiles, or its corner and size, or its size and "
                            "the door it is near.")  # fmt: skip
        if self.weight_kg is not None and not 0 <= self.weight_kg < math.inf:
            raise RuleError(f"{self.name}: weight_kg: {self.weight_kg} is not a weight.")

    def sides_mm(self) -> tuple[float, float]:
        """Its ``size`` in millimeters, across and down.

        Raises
        ------
        RuleError
            It has no size, or one that can't be read or is not more than zero.
        """
        if self.size is None:
            raise RuleError(f"{self.name}: size: its tiles give it.")
        w, d = (_mm(v, f"{self.name}: size") for v in self.size)
        if w <= 0 or d <= 0:
            raise RuleError(f"{self.name}: size: it has to be more than zero.")
        return w, d


@dataclass(frozen=True, slots=True)
class FloorGrid:
    """The named tiles of a floor whose bounds are ``bounds_mm``: ``tile_mm`` square, with a
    corner of one at ``start_mm`` from the floor's own top left corner, each ``split`` ways across
    and down. The first tile, A1, is the one in that corner, whole or cut by the walls. ``of`` makes
    one from a layout, and reads lengths in any unit."""

    bounds_mm: Box
    tile_mm: float = 600
    start_mm: Point = (0.0, 0.0)
    split: int = 1

    def __post_init__(self) -> None:
        if not _SMALLEST_TILE_MM <= self.tile_mm < math.inf:
            raise RuleError(f"tile: {self.tile_mm:g} mm is no floor tile; from "
                            f"{_SMALLEST_TILE_MM:g} mm up. For finer units, split it.")  # fmt: skip
        if isinstance(self.split, bool) or self.split != int(self.split) or self.split < 1:
            raise RuleError("split: a tile splits into a whole number of units, 1 or more.")

    @classmethod
    def of(cls, layout: Layout, tile: Length = 600, start: tuple[Length, Length] = (0, 0),
           split: int = 1) -> FloorGrid:  # fmt: skip
        """The grid of a layout's floor.

        Parameters
        ----------
        layout
            The layout.
        tile
            The side of a tile: a number of millimeters, or text such as ``"2 ft"``.
        start
            A corner of any real tile, across and down from the room's top left corner.
        split
            How many units each side of a tile is cut into.

        Returns
        -------
        FloorGrid
            The grid.

        Raises
        ------
        RuleError
            A length can't be read, or a tile is too small.
        """
        x, y = (_mm(v, "start") for v in start)
        return cls(layout.floor.bounds, _mm(tile, "tile"), (x, y), split)

    @property
    def unit_mm(self) -> float:
        """The side of the smallest square it names."""
        return self.tile_mm / self.split

    @property
    def origin_mm(self) -> Point:
        """The corner of the first tile, A1, whole or cut: at the walls, or behind them."""
        return snap(self._origin(0)), snap(self._origin(1))

    def _origin(self, axis: int) -> float:
        """Where the first row or column of tiles begins: at the wall, or behind it."""
        off = math.fmod(self.start_mm[axis], self.tile_mm)
        if off > COINCIDENT_MM:
            off -= self.tile_mm
        if off <= COINCIDENT_MM - self.tile_mm:
            off = 0.0
        return self.bounds_mm[axis] + off

    def _edge(self, axis: int, tile: int, unit: int = 0) -> float:
        """Where a tile, or a unit of it, begins."""
        return snap(self._origin(axis) + (tile + unit / self.split) * self.tile_mm)

    def _count(self, axis: int) -> int:
        long = self.bounds_mm[axis + 2] - self._origin(axis)
        return max(1, math.ceil((long - COINCIDENT_MM) / self.tile_mm))

    @property
    def columns(self) -> int:
        """How many tiles there are across, cut ones too."""
        return self._count(0)

    @property
    def rows(self) -> int:
        """How many tiles there are down, cut ones too."""
        return self._count(1)

    def _at(self, axis: int, v: float) -> tuple[int, int]:
        """The tile a place is in, and the unit of it. A shared edge is the next tile's, but for
        the wall's."""
        if not self.bounds_mm[axis] - COINCIDENT_MM <= v <= (
                self.bounds_mm[axis + 2] + COINCIDENT_MM):  # fmt: skip
            raise RuleError(f"{v:g} mm is outside the floor.")
        n = math.floor((v - self._origin(axis)) / self.unit_mm)
        # the edges are held to the micrometer, so the place may be a unit further on, or back
        n += v + COINCIDENT_MM >= self._edge(axis, *divmod(n + 1, self.split))
        n -= v + COINCIDENT_MM < self._edge(axis, *divmod(n, self.split))
        return divmod(min(max(n, 0), self._count(axis) * self.split - 1), self.split)

    def tile(self, place: Point) -> str:
        """The name of the tile a place is in.

        Parameters
        ----------
        place
            The place, as the layout has it. On an edge two tiles share, it is in the one to the
            right or below.

        Returns
        -------
        str
            The name, such as ``B2``.

        Raises
        ------
        RuleError
            The place is outside the floor.
        """
        return f"{_letters(self._at(1, place[1])[0])}{self._at(0, place[0])[0] + 1}"

    def unit(self, place: Point) -> str:
        """The name of the unit a place is in: its tile, then the unit's row and column in it.

        Parameters
        ----------
        place
            The place, as for ``tile``.

        Returns
        -------
        str
            The name, such as ``B2.1.4``, or the tile's own when tiles aren't split.

        Raises
        ------
        RuleError
            The place is outside the floor.
        """
        if self.split == 1:
            return self.tile(place)
        return f"{self.tile(place)}.{self._at(1, place[1])[1] + 1}.{self._at(0, place[0])[1] + 1}"

    def box(self, tiles: str) -> Box:
        """Where a tile, a unit or a block of them is.

        Parameters
        ----------
        tiles
            One name, or the first and the last with a colon between: ``B2:D3``, ``B2.1.1:B2.2.4``.

        Returns
        -------
        tuple[float, float, float, float]
            The box, (x0, y0, x1, y1) in mm. A tile at a wall ends there.

        Raises
        ------
        RuleError
            A name can't be read, or there is no such tile on the floor.
        """
        ends = tiles.replace(" ", "").upper().split(":")
        spans: list[list[float]] = [[], [], [], []]
        for name in ends:
            m = _CELL.fullmatch(name)
            if not m or len(ends) > 2:
                raise RuleError(f"“{tiles}” is not a tile or two of them: write B2, B2:D3 or, in "
                                "split tiles, B2.1.4.")  # fmt: skip
            for axis, tile, unit, count in ((0, int(m[2]) - 1, m[4], self.columns),
                                            (1, _number(m[1]), m[3], self.rows)):  # fmt: skip
                if tile >= count:
                    raise RuleError(f"{name} is not on the floor, which ends at "
                                    f"{_letters(self.rows - 1)}{self.columns}.")  # fmt: skip
                if unit and int(unit) > self.split:
                    raise RuleError(f"{name}: a tile has {self.split} units each way.")
                first, last = (int(unit) - 1, int(unit)) if unit else (0, self.split)
                spans[axis].append(self._edge(axis, tile, first))
                spans[axis + 2].append(self._edge(axis, tile, last))
        x0, y0, x1, y1 = spans[0][0], spans[1][0], spans[2][-1], spans[3][-1]
        if x1 <= x0 or y1 <= y0:
            raise RuleError(f"“{tiles}”: the last tile comes before the first.")
        a, b, c, d = self.bounds_mm
        x0, y0, x1, y1 = max(x0, a), max(y0, b), min(x1, c), min(y1, d)
        if x1 - x0 <= COINCIDENT_MM or y1 - y0 <= COINCIDENT_MM:
            raise RuleError(f"“{tiles}” is behind the wall.")
        return x0, y0, x1, y1

    def around(self, box: Box) -> str:
        """The names of the tiles, or units, a box touches.

        Parameters
        ----------
        box
            The box, (x0, y0, x1, y1) in mm.

        Returns
        -------
        str
            One name, or the first and the last with a colon between.

        Raises
        ------
        RuleError
            The box reaches outside the floor.
        """
        just = 2 * COINCIDENT_MM  # the far edges belong to the tiles before them
        one, two = self.unit(box[:2]), self.unit((box[2] - just, box[3] - just))
        return one if one == two else f"{one}:{two}"

    def lines(self) -> tuple[list[float], list[float]]:
        """The edges between tiles, across and down, with the walls at either end."""
        out = []
        for axis in (0, 1):
            inner = [self._edge(axis, k) for k in range(1, self._count(axis))]
            out.append([self.bounds_mm[axis], *inner, self.bounds_mm[axis + 2]])
        return out[0], out[1]

    def area(self, area: ReservedArea) -> Box:
        """Where a reserved area is.

        Parameters
        ----------
        area
            The area, given by its tiles or its corner.

        Returns
        -------
        tuple[float, float, float, float]
            Its box, (x0, y0, x1, y1) in mm, exactly as given.

        Raises
        ------
        RuleError
            It can't be read, or is only ``near`` a door. The message names the area and the field.
        """
        if area.tiles:
            try:
                return self.box(area.tiles)
            except RuleError as e:
                raise RuleError(f"{area.name}: tiles: {e}") from None
        if area.corner is None:
            raise RuleError(f"{area.name}: near: it has no place until place_near finds it one.")
        x, y = (_mm(v, f"{area.name}: corner") for v in area.corner)
        w, d = area.sides_mm()
        x, y = x + self.bounds_mm[0], y + self.bounds_mm[1]
        return x, y, x + w, y + d


# --- on a layout ---------------------------------------------------------------------------


def reserve(layout: Layout, grid: FloorGrid, areas: Iterable[ReservedArea]) -> Layout:
    """A layout with its areas reserved. Those only ``near`` a door wait for ``place_near``.

    Parameters
    ----------
    layout
        The layout, with its cabinets or before them. It is left as it is.
    grid
        Its grid, for the areas given by tiles.
    areas
        The areas.

    Returns
    -------
    Layout
        A copy, with a keepout of the kind ``reserved`` for each area with a place.

    Raises
    ------
    RuleError
        An area can't be read or is not wholly on the floor, or two have one name. The message
        names every such area and its field.
    """
    names, wrong, new = {k.name for k in _reserved(layout)}, [], []
    for area in areas:
        if area.name in names:
            wrong.append(f"{area.name}: name: there is already an area called that.")
            continue
        names.add(area.name)
        try:
            if area.near:
                area.sides_mm()
                _door(layout, area)
                continue
            box = grid.area(area)
        except RuleError as e:
            wrong.append(str(e))
            continue
        if not _on(layout, box):
            field = "tiles" if area.tiles else "corner"
            wrong.append(f"{area.name}: {field}: it reaches outside the room.")
        new.append(_keepout(area, box))
    if wrong:
        raise RuleError("\n".join(wrong))
    return _with(layout, new) if new else layout


def _with(layout: Layout, more: Iterable[Keepout]) -> Layout:
    floor = layout.floor
    return replace(layout, floor=replace(floor, keepouts=[*floor.keepouts, *more]))


def _keepout(area: ReservedArea, box: Box) -> Keepout:
    a, b, c, d = box
    return Keepout(area.name, rect(a, b, c - a, d - b), RESERVED)


def _reserved(layout: Layout) -> list[Keepout]:
    return [k for k in layout.floor.keepouts if k.kind == RESERVED]


def _on(layout: Layout, box: Box) -> bool:
    e = COINCIDENT_MM
    return box_inside((box[0] + e, box[1] + e, box[2] - e, box[3] - e), layout.floor.outline)


def _door(layout: Layout, area: ReservedArea) -> Keepout:
    doors = [k for k in layout.floor.keepouts if k.kind == "door"]
    found = next((k for k in doors if k.name == area.near), None)
    if found is None:
        there = ", ".join(k.name for k in doors) or "none"
        raise RuleError(f"{area.name}: near: no door is called {area.near}; there are: {there}.")
    return found


def _swing(layout: Layout, door: Keepout) -> Box:
    """The floor a door swings over: as deep as it is wide, whichever way it opens."""
    a, b, c, d = bounding_box(door.outline)
    _, (wx, wy) = _doorstep((a, b, c, d), layout.floor.outline, 1)
    (sx, sy), _ = _doorstep((a, b, c, d), layout.floor.outline, max(c - a, d - b))
    if sy == wy:
        return min(sx, wx, a), b, max(sx, wx, c), d
    return a, min(sy, wy, b), c, max(sy, wy, d)


def _working(r: PlacedRack, work_mm: float) -> Box:
    """A cabinet with the floor people work on before and behind it."""
    a, b, c, d = r.box_mm
    if r.facing in ("north", "south"):
        return a, b - work_mm, c, d + work_mm
    return a - work_mm, b, c + work_mm, d


def _into(a: Box, b: Box) -> float:
    """How far one box reaches into another: the least it would have to move to be out."""
    return min(a[2] - b[0], b[2] - a[0], a[3] - b[1], b[3] - a[1])


def _said(mm: float) -> str:
    return f"{round(mm, 1):g} mm"


def _more(n: int) -> str:
    return f" and {n} more" if n else ""


def _beside(area: Box, strip: Box, across: int, solid: Sequence[Box], racks: Sequence[Box],
            bounds: Box) -> float | None:  # fmt: skip
    """The widest clear way beside an area in a corridor, or None when the corridor ends at it.
    ``across`` is the axis across the corridor."""
    along = 1 - across
    if not (any(r[along + 2] <= area[along] for r in racks)
            and any(r[along] >= area[along + 2] for r in racks)):  # fmt: skip
        return None
    level = [b for b in solid if b[along] < area[along + 2] and b[along + 2] > area[along]]
    before = max((b[across + 2] for b in level if b[across + 2] <= area[across]),
                 default=bounds[across])  # fmt: skip
    after = min((b[across] for b in level if b[across] >= area[across + 2]),
                default=bounds[across + 2])  # fmt: skip
    return max(area[across] - before, after - area[across + 2])


def check_areas(layout: Layout, areas: Iterable[ReservedArea] = (), *, work_mm: float = 1200,
                corridor_mm: tuple[float, float] = (1830, 3050), way_mm: float = 915,
                distributed_kn_m2: float | None = None) -> list[Problem]:  # fmt: skip
    """What is wrong with where a layout's reserved areas are.

    Parameters
    ----------
    layout
        The layout, with its cabinets and its areas (``reserve``).
    areas
        The areas as they were asked for: their weights are read from here.
    work_mm
        The floor people work on, before and behind each cabinet.
    corridor_mm
        The least width a corridor keeps beside an area, and the widest gap between rows that is
        a corridor.
    way_mm
        The narrowest way people walk through.
    distributed_kn_m2
        The load the floor is rated for, spread evenly. Without it an area's weight can't be
        checked, and a warning says so.

    Returns
    -------
    list[Problem]
        One for each thing an area is in the way of, by area, each of the kind ``area``. What
        equipment can't get past an area is in ``equipment.check_equipment``.
    """
    out: list[Problem] = []
    kept = _reserved(layout)
    if not kept:
        return out
    room = _whole(layout.floor.bounds, out=False)
    racks = _merged(_whole(r.box_mm) for r in layout.racks)
    strips = _strips(layout, room, corridor_mm[1])
    others = [k for k in layout.floor.keepouts if k.on_floor and k.kind != RESERVED]
    weights = {a.name: a.weight_kg for a in areas}
    for n, k in enumerate(kept):
        box = bounding_box(k.outline)

        said: list[str] = []
        if not _on(layout, box):
            said.append("reaches outside the room.")
        on_racks = _on_racks(layout, k.name, box, work_mm)
        for o in others:
            if o.kind == "door":
                hit = boxes_overlap(box, _swing(layout, o))
                what = f"stands where the door {o.name} swings."
            else:
                hit, what = boxes_overlap(box, bounding_box(o.outline)), f"stands on {o.name}."
            if hit:
                said.append(what)
        for o in kept[n + 1 :]:
            if boxes_overlap(box, bounding_box(o.outline)):
                said.append(f"overlaps {o.name}.")
        solid = [*racks, *(bounding_box(o.outline) for o in others if o.kind != "door"),
                 *(bounding_box(o.outline) for o in kept if o is not k)]  # fmt: skip
        tight = [w for strip, across in strips if boxes_overlap(box, strip)
                 and (w := _beside(box, strip, across, solid, racks, room)) is not None
                 and w < corridor_mm[0] - COINCIDENT_MM]  # fmt: skip
        if tight:
            said.append(f"leaves {_said(min(tight))} of a corridor; keep {corridor_mm[0]:g} mm.")
        out += [*on_racks, *(Problem("area", f"{k.name} {x}", (k.name,)) for x in said)]
        if (kg := weights.get(k.name)) is not None:
            out += _load(k.name, kg, box, distributed_kn_m2)
    return out + _cut_off(layout, way_mm)


def _strips(layout: Layout, room: Box, widest_mm: float) -> list[tuple[Box, int]]:
    """The corridors, each with the axis across it."""
    return [(s, 0 if s[1] == room[1] and s[3] == room[3] else 1)
            for s in _corridors(layout, room, widest_mm)]  # fmt: skip


def _on_racks(layout: Layout, name: str, box: Box, work_mm: float) -> list[Problem]:
    """The cabinets an area stands on, and those whose working floor it does, the worst first."""
    on, near = [], []
    for r in layout.racks:
        if boxes_overlap(box, r.box_mm):
            on.append((-_into(box, r.box_mm), rack_name(layout, r)))
        elif boxes_overlap(box, floor := _working(r, work_mm)):
            near.append((-_into(box, floor), rack_name(layout, r)))
    out = []
    for hits, what in ((on, "the cabinet {}"), (near, "the working floor of {}")):
        if hits:
            far, rack = min(hits)
            out.append(Problem("area", f"{name} reaches {_said(-far)} into "
                               f"{what.format(rack)}{_more(len(hits) - 1)}.", (name,)))  # fmt: skip
    return out


def _load(name: str, kg: float, box: Box, rating: float | None) -> list[Problem]:
    """An area's weight, spread over it, against what the floor is rated for."""
    m2 = (box[2] - box[0]) * (box[3] - box[1]) / 1e6
    load = kg * G / 1000 / m2
    if rating is None:
        return [Problem("area", f"{name} brings {load:.2f} kN/m²; the floor's rating is unknown, "
                        "so this isn't checked.", (name,), "warning")]  # fmt: skip
    if load <= rating * (1 + COINCIDENT_MM):
        return []
    return [Problem("area", f"{name} brings {load:.2f} kN/m², more than the floor's "
                    f"{rating:g} kN/m²: it may weigh "
                    f"{fmt(rating * m2 * 1000 / G, 'mass_kg', commas=True, places=0)}.",
                    (name,))]  # fmt: skip


def _unreached(layout: Layout, way_mm: float) -> set[str]:
    return set(walks(layout, way_mm=way_mm).cut_off)


def _cut_off(layout: Layout, way_mm: float) -> list[Problem]:
    """The cabinets nobody can walk to because of an area."""
    if not layout.racks or not any(k.kind == "door" for k in layout.floor.keepouts):
        return []
    kept = _reserved(layout)

    def only(*names: str) -> Layout:
        floor = layout.floor
        return replace(layout, floor=replace(floor, keepouts=[
            k for k in floor.keepouts if k.kind != RESERVED or k.name in names]))  # fmt: skip

    def cut(at: Layout) -> set[str]:
        try:
            return _unreached(at, way_mm)
        except RuleError:  # no way out is left at all
            return {rack_name(layout, r) for r in layout.racks}

    every = cut(layout)
    if not every or not (new := every - cut(only())):
        return []
    said: list[tuple[str, tuple[str, ...], set[str]]] = [
        (f"{k.name} cuts", (k.name,), hit) for k in kept if (hit := cut(only(k.name)) & new)
    ]
    if not said:
        names = tuple(k.name for k in kept)
        said = [(f"{' and '.join(names)} together cut", names, new)]
    order = [rack_name(layout, r) for r in layout.racks]
    return [Problem("area", f"{text} off {next(r for r in order if r in hit)}"
                    f"{_more(len(hit) - 1)}: no walk reaches the front.", names)
            for text, names, hit in said]  # fmt: skip


# --- a place near a door -------------------------------------------------------------------


def place_near(layout: Layout, areas: Iterable[ReservedArea], *, work_mm: float = 1200,
               corridor_mm: tuple[float, float] = (1830, 3050), way_mm: float = 915,
               distributed_kn_m2: float | None = None,
               keeps: Callable[[Layout], bool] | None = None,
               ) -> tuple[Layout, list[Problem]]:  # fmt: skip
    """Find each area that is only ``near`` a door a place, in the order given.

    An area takes the nearest place to its door that is off every cabinet's working floor,
    column, door's swing, corridor and other area, and that cuts no cabinet off. Every open
    rectangle of the floor is looked at, so the same layout always gives the same place.

    Parameters
    ----------
    layout
        The layout, with its cabinets. It is left as it is.
    areas
        The areas. Those with a place of their own are passed over.
    work_mm, corridor_mm, way_mm, distributed_kn_m2
        As ``check_areas`` has them.
    keeps
        Whether a layout still keeps the hall's other rules, such as its longest walk. A place that
        doesn't is passed over.

    Returns
    -------
    tuple[Layout, list[Problem]]
        The layout with the areas that have a place, and a problem for each that has none.

    Raises
    ------
    RuleError
        An area names a door the room doesn't have, or its size can't be read.
    """
    out: list[Problem] = []
    for area in areas:
        if not area.near:
            continue
        door, (w, d) = _door(layout, area), area.sides_mm()
        before = {p.message for p in check_areas(layout, work_mm=work_mm, corridor_mm=corridor_mm,
                                                 way_mm=way_mm)}  # fmt: skip
        _, wall = _doorstep(bounding_box(door.outline), layout.floor.outline, 1)
        weight = area.weight_kg
        heavy = weight is not None and distributed_kn_m2 is not None and _load(
            area.name, weight, (0, 0, w, d), distributed_kn_m2)  # fmt: skip
        for box in () if heavy else _places(layout, wall, w, d, work_mm, corridor_mm[1]):
            made = _with(layout, [_keepout(area, box)])
            wrong = check_areas(made, work_mm=work_mm, corridor_mm=corridor_mm, way_mm=way_mm)
            if {p.message for p in wrong} <= before and (keeps is None or keeps(made)):
                layout = made
                break
        else:
            why = heavy[0].message if heavy else (
                f"{area.name} has no place near {area.near}: no open floor of {w:g} by {d:g} mm "
                "keeps every rule.")  # fmt: skip
            out.append(Problem("area", why, (area.name,)))
    return layout, out


def _places(layout: Layout, door: Point, w: float, d: float, work_mm: float,
            widest_mm: float) -> Iterator[Box]:  # fmt: skip
    """The nearest place to a door in each open rectangle, the nearest first."""
    room = _whole(layout.floor.bounds, out=False)
    taken = _outside(layout.floor.outline)
    taken += _merged(_whole(_working(r, work_mm)) for r in layout.racks)
    taken += [s for s, _ in _strips(layout, room, widest_mm)]
    for k in layout.floor.keepouts:
        if k.on_floor:
            taken.append(_whole(_swing(layout, k) if k.kind == "door"
                                else bounding_box(k.outline)))  # fmt: skip
    found = set()
    for a, b, c, e in _rectangles(room, taken):
        if c - a >= w and e - b >= d:
            x = min(max(door[0] - w / 2, a), c - w)
            y = min(max(door[1] - d / 2, b), e - d)
            far = math.hypot(max(x - door[0], 0, door[0] - x - w),
                             max(y - door[1], 0, door[1] - y - d))  # fmt: skip
            found.add((round(far, 3), y, x))
    for _, y, x in sorted(found):
        yield x, y, x + w, y + d


# --- drawing -------------------------------------------------------------------------------


def add_grid(d: Drawing, layout: Layout, grid: FloorGrid | None = None, *,
             layer: str = "grid/floor-tiles") -> Drawing:  # fmt: skip
    """Draw the floor's grid under a floor plan, and put its reserved areas' names on top.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``, with anything drawn over it already.
    layout
        The layout it shows.
    grid
        The grid to draw, its letters on the left and its numbers above. None for the names only.
    layer
        The layer for the grid, so that a reader can hide it. The areas are on ``spaces/reserved``
        and their names on ``reserved-areas``.

    Returns
    -------
    Drawing
        The plan, with the grid added.
    """
    if NAMES in d.layers:  # over anything drawn since the plan was made
        d.layers[NAMES] = d.layers.pop(NAMES)
    if grid is None:
        return d
    x0, y0, x1, y1 = layout.floor.bounds
    size = min(max(0.008 * (x1 - x0), 140), 300)
    xs, ys = grid.lines()
    look: dict[str, Any] = {"stroke": "#c9ccd2", "width": 6, "layer": layer}
    gone = outside(layout.floor.outline)

    def pieces(at: float, axis: int, lo: float, hi: float) -> list[tuple[float, float]]:
        """A line of the grid, across at ``at`` and along ``axis``, where there is floor."""
        out, begin = [], lo
        for g in sorted((g for g in gone if g[1 - axis] < at < g[3 - axis]), key=lambda g: g[axis]):
            out.append((begin, g[axis]))
            begin = g[axis + 2]
        return [(a, b) for a, b in (*out, (begin, hi)) if a < b]

    d.add(*(Line(x, a, x, b, **look) for x in xs[1:-1] for a, b in pieces(x, 1, y0, y1)))
    d.add(*(Line(a, y, b, y, **look) for y in ys[1:-1] for a, b in pieces(y, 0, x0, x1)))
    step = next((n for n in (1, 2, 5, 10, 20, 50) if n * grid.tile_mm >= 2.6 * size), 100)
    text: dict[str, Any] = {"color": "#52514e", "layer": layer}
    walls = [bounding_box(k.outline) for k in layout.floor.keepouts if k.on_floor]
    left, top = (min([edge, *(b[n] for b in walls)]) for n, edge in enumerate((x0, y0)))
    clear = top - 2.2 * size  # the plan's title goes over the numbers

    def lifted(items: Iterable[Any]) -> list[Any]:
        return [replace(i, y=min(i.y, clear)) if isinstance(i, Text) and i.style == "title"
                and i.text == d.title else i for i in items]  # fmt: skip

    d.items[:] = lifted(d.items)
    if own := d.page_parts.get("title"):
        d.page_parts["title"] = tuple(lifted(own))
    for i, (a, b) in enumerate(pairwise(xs)):
        if i % step == 0:
            d.add(Text((a + b) / 2, top - size, str(i + 1), size, **text))
    for i, (a, b) in enumerate(pairwise(ys)):
        if i % step == 0:
            d.add(Text(left - size * 0.8, (a + b) / 2 + size * 0.35, _letters(i), size,
                       anchor="end", **text))  # fmt: skip
    return d.fit(size * 1.5) if d.view else d
