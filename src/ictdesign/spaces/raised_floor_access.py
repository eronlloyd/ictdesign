"""How things get onto a raised floor and over it: doors, ramps and the way in (#1140).

``spaces.raised_floor`` frames a floor and checks what stands on it. This module checks what is
rolled over it, and fits the floor to the room's doors and columns:

* ``check_way_in`` follows each cabinet's way from the door, as
  ``planning.floor.equipment.equipment_routes`` finds it, and compares the heaviest wheel with the
  rolling load of every panel it crosses, for as many passes as that panel gets. Only those panels
  have to be stronger, and ``WayIn.strengthen`` lays them.
* ``ramp_at`` puts a ramp inside a door that opens at the slab, with its landing, and
  ``with_ramps`` takes the tiles there out of the floor.
* ``fit_grid`` moves the start of the tile grid so that walls and columns cut few panels, none in a
  doorway where that can be had, and leave no thin strips.

A ``Way`` is a line that the middle of the load follows, square to the building. The wheels may be
anywhere under the load, so every tile the load passes over counts. Where it turns, that is a
square as wide as the load's diagonal. The floor plates or panels laid over a way for the move are
not in the model.

>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.spaces.floor import Grid, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=600)
>>> crate = Load("GPU cabinet", 1200, 600, 2300, 1470, side_mm=100)
>>> way = Way(((0, 900), (3300, 900), (3300, 2100)), place=(3000, 2400, 3600, 3600))
>>> found = check_way_in(floor, crate, [way])
>>> len(found.passes), len(found.weak), len(floor.tiles)
(16, 16, 60)
>>> for part, count in found.strengthen().parts()[:2]:
...     print(count, part)
44 Steel panel filled with concrete, 1,250 lb
16 Steel panel filled with concrete, 2,500 lb
>>> check_way_in(found.strengthen(), crate, [way]).problems
()
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Protocol

from ..geometry.plan import Box, Point, bounding_box, box_inside, boxes_overlap, inside, rect
from ..precision import COINCIDENT_MM, fmt, snap, within
from ..problems import Problem
from .floor import Grid, Keepout
from .raised_floor import (
    _SOURCE,
    FEW_PASSES,
    Panel,
    RaisedFloor,
    RaisedFloorError,
    floor_rule,
    framing_plan,
    load_text,
    panels_for,
)

if TYPE_CHECKING:
    from ..draw import Drawing

__all__ = ["Moving", "Way", "WayIn", "check_way_in", "Ramp", "ramp_at", "with_ramps", "GridFit",
           "fit_grid", "access_plan"]  # fmt: skip


# --- the way in ----------------------------------------------------------------------------


class Moving(Protocol):
    """What is rolled in, such as a ``planning.floor.equipment.Load``: its name, its size as it
    moves and the most one of its wheels brings on the floor."""

    @property
    def name(self) -> str: ...
    @property
    def length_mm(self) -> float: ...
    @property
    def width_mm(self) -> float: ...
    @property
    def wheel_kn(self) -> float: ...


@dataclass(frozen=True, slots=True)
class Way:
    """One load's way over the floor: the ``points`` its middle goes through, square to the
    building, and the ``place`` it ends up in, a box in the plan, whose tiles its wheels cross
    too."""

    points: tuple[Point, ...]
    place: Box | None = None

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise RaisedFloorError("A way needs at least two points.")
        for (ax, ay), (bx, by) in pairwise(self.points):
            if min(abs(ax - bx), abs(ay - by)) > COINCIDENT_MM:
                raise RaisedFloorError(f"The way from ({ax:g}, {ay:g}) to ({bx:g}, {by:g}) isn't "
                                       "square to the building.")  # fmt: skip

    def boxes(self, load: Moving) -> list[Box]:
        """The floor a load passes over on this way.

        Parameters
        ----------
        load
            The load.

        Returns
        -------
        list[Box]
            A box for each leg, each turn, and the place it ends up in.
        """
        long, half = load.length_mm / 2, load.width_mm / 2
        turn = math.hypot(long, half)
        out = [(min(ax, bx) - half, min(ay, by) - half, max(ax, bx) + half, max(ay, by) + half)
               for (ax, ay), (bx, by) in pairwise(self.points)]  # fmt: skip
        out += [(x - turn, y - turn, x + turn, y + turn) for x, y in self.points[1:-1]]
        (px, py), (x, y) = self.points[-2:]
        flat = abs(x - px) >= abs(y - py)  # which way it points where it stops
        dx, dy = (long, half) if flat else (half, long)
        out.append((x - dx, y - dy, x + dx, y + dy))
        if self.place is not None:
            a, b, c, d = self.place
            # and straight in: from where it stops, as wide as its place
            out.append((min(a, x), b, max(c, x), d) if b <= y <= d else
                       (a, min(b, y), c, max(d, y)))  # fmt: skip
        return out


@dataclass(frozen=True)
class WayIn:
    """What ``check_way_in`` found: the ``floor`` and the ``ways`` over it, how many ``passes`` of
    a wheel each tile on them gets, the tiles whose panel is too ``weak`` for one, by name, and the
    ``problems``."""

    floor: RaisedFloor
    load: str
    wheel_kn: float
    ways: tuple[Way, ...]
    passes: Mapping[str, int]
    weak: tuple[str, ...]
    problems: tuple[Problem, ...]

    @property
    def ok(self) -> bool:
        """Every panel on the way takes the wheel, or its rating isn't known."""
        return not any(p.severity == "error" for p in self.problems)

    def strengthen(self, panel_slug: str | None = None) -> RaisedFloor:
        """The floor with a stronger panel at each weak tile.

        Parameters
        ----------
        panel_slug
            The panel to lay; None for the lightest rated one that takes the wheel as often as the
            busiest of those tiles is crossed: a solid one for a solid one, and an airflow one for
            an airflow one, which stays as it is where no airflow panel takes the wheel.

        Returns
        -------
        RaisedFloor
            The floor. Check it again when you name the panel yourself, or where it has airflow
            panels on the way.

        Raises
        ------
        RaisedFloorError
            No solid panel takes the wheel.
        """
        if not self.weak:
            return self.floor
        most = max(self.passes[t] for t in self.weak)
        changed = dict(self.floor.changed)
        for name in self.weak:
            kind = self.floor._by_name[name].panel.kind
            if panel_slug is not None:
                changed[name] = panel_slug
            elif strong := panels_for(rolling_kn=self.wheel_kn, passes=most, kind=kind):
                changed[name] = strong[0].slug
            elif kind == "solid":
                raise RaisedFloorError(f"No panel here takes {load_text(self.wheel_kn)} on one "
                                       f"wheel for {most} passes.")  # fmt: skip
        return replace(self.floor, changed=changed)


def _tiles_under(floor: RaisedFloor, box: Box) -> Iterator[str]:
    """The tiles a box lies over, by name; touching one is not over it."""
    e, g = COINCIDENT_MM, floor.grid
    x0, y0, x1, y1 = bounding_box(floor.outline)
    lo = g.cell(max(box[0], x0) + e, max(box[1], y0) + e)
    hi = g.cell(min(box[2], x1) - e, min(box[3], y1) - e)
    for j in range(lo[1], hi[1] + 1):
        for i in range(lo[0], hi[0] + 1):
            t = floor._by_name.get(f"{g.x_label(i)}{g.y_label(j)}")
            if t is not None and boxes_overlap(t.box, box, tol=e):
                yield t.name


def _some(names: Sequence[str]) -> str:
    """The first few of a list of tiles."""
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def check_way_in(floor: RaisedFloor, load: Moving, ways: Iterable[Way], *,
                 passes_each: int = 2) -> WayIn:  # fmt: skip
    """Whether the panels on the way in take what is rolled over them. Each way is one load like
    ``load``, so the panels by the door get the passes of all of them.

    The kinds of problem are ``rolling`` (the wheel is over the panel's rolling load for its
    passes) and, as warnings, ``rolling-unknown`` (the maker gives none) and ``cut-panel`` (a cut
    panel is on the way: makers' ratings are for whole ones).

    Parameters
    ----------
    floor
        The floor.
    load
        What is rolled in, such as a ``planning.floor.equipment.Load``.
    ways
        The way of each one.
    passes_each
        How often each load rolls over a tile: twice, as its rear wheels follow its front ones.

    Returns
    -------
    WayIn
        The tiles on the way, their passes, and what is wrong.

    Raises
    ------
    RaisedFloorError
        ``passes_each`` is under 1.
    """
    if passes_each < 1:
        raise RaisedFloorError(f"{load.name}: a load passes over a tile at least once.")
    ways = tuple(ways)
    count: Counter[str] = Counter()
    for way in ways:
        count.update({n for box in way.boxes(load) for n in _tiles_under(floor, box)})
    tiles = [t for t in floor.tiles if t.name in count]
    passes = {t.name: count[t.name] * passes_each for t in tiles}
    groups: dict[tuple[Panel, bool], list[str]] = {}
    for t in tiles:
        groups.setdefault((t.panel, passes[t.name] > FEW_PASSES), []).append(t.name)
    out, weak = [], set()
    for (p, _), names in groups.items():
        most = max(passes[n] for n in names)
        rated = p.rolling_kn(most)
        where = f"{len(names)} {'tile' if len(names) == 1 else 'tiles'} on the way ({_some(names)})"
        if rated is None:
            out.append(Problem("rolling-unknown", f"{load.name}: “{p.label}” has no published "
                               f"rolling load, and is at {where}. One wheel may carry "
                               f"{load_text(load.wheel_kn)}.", tuple(names), "warning",
                               _SOURCE))  # fmt: skip
        elif not within(load.wheel_kn, rated):
            weak.update(names)
            out.append(Problem("rolling", f"{load.name}: one wheel may carry "
                               f"{load_text(load.wheel_kn)}, over the {load_text(rated)} the panel "
                               f"takes for up to {FEW_PASSES if most <= FEW_PASSES else 10_000:,} "
                               f"passes, at {where}.", tuple(names), source=_SOURCE))  # fmt: skip
    if cut := [t.name for t in tiles if t.cut]:
        out.append(Problem("cut-panel", f"{load.name} rolls over {len(cut)} cut "
                           f"{'panel' if len(cut) == 1 else 'panels'} ({_some(cut)}), which no "
                           "rating covers. Ask the floor's maker how to support them.",
                           tuple(cut), "warning", _SOURCE))  # fmt: skip
    return WayIn(floor, load.name, load.wheel_kn, ways, passes,
                 tuple(t.name for t in tiles if t.name in weak), tuple(out))  # fmt: skip


# --- ramps ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ramp:
    """A straight ramp from the slab to the floor, inside a door: the ``landing`` at slab level by
    the door, the ``run`` up from it, any level landings on the way included, and which way it
    goes ``up`` (a step of 1 along x or y)."""

    name: str
    landing: Box
    run: Box
    up: tuple[int, int]
    rise_mm: float
    run_ratio: float

    @property
    def box(self) -> Box:
        """All the floor it takes."""
        return bounding_box((self.landing[:2], self.landing[2:], self.run[:2], self.run[2:]))

    @property
    def length_mm(self) -> float:
        """From the door to where it meets the floor."""
        return self.box[2] - self.box[0] if self.up[0] else self.box[3] - self.box[1]

    @property
    def width_mm(self) -> float:
        """How wide it is."""
        return self.box[3] - self.box[1] if self.up[0] else self.box[2] - self.box[0]

    def rails(self) -> tuple[Keepout, Keepout]:
        """Its two sides, as keepouts for a layout, so that equipment routes go up it and don't
        turn on it or step off its side.

        Returns
        -------
        tuple[Keepout, Keepout]
            A strip of the ``ramp-rail-mm`` rule along each side, outside the ramp.
        """
        a, b, c, d = self.box
        w = floor_rule("ramp-rail-mm")
        if self.up[0]:
            sides = rect(a, b - w, c - a, w), rect(a, d, c - a, w)
        else:
            sides = rect(a - w, b, w, d - b), rect(c, b, w, d - b)
        one, two = (Keepout(f"Rail at {self.name}, side {n}", side, "other", 0, 1000)
                    for n, side in enumerate(sides, 1))  # fmt: skip
        return one, two

    def problems(self, floor: RaisedFloor) -> list[Problem]:
        """What keeps it from fitting the room.

        Parameters
        ----------
        floor
            The floor it leads to.

        Returns
        -------
        list[Problem]
            ``ramp-room`` where it, or the level floor at its top, goes past a wall, and
            ``ramp-column`` where a column stands in it.
        """
        top = floor_rule("ramp-landing-mm")
        a, b, c, d = self.box
        need = (a + min(0, self.up[0]) * top, b + min(0, self.up[1]) * top,
                c + max(0, self.up[0]) * top, d + max(0, self.up[1]) * top)  # fmt: skip
        out = []
        if not box_inside(need, floor.outline):
            long, level = (fmt(v, "length_mm", commas=True) for v in (self.length_mm, top))
            out.append(Problem("ramp-room", f"The ramp at {self.name} takes {long}, and {level} "
                               "of level floor at its top; the room is too short for it. Put the "
                               "ramp outside the room, or use a lift.", (self.name,),
                               source=_SOURCE))  # fmt: skip
        if any(boxes_overlap(need, k) for k in floor.columns):
            out.append(Problem("ramp-column", f"A column stands in the ramp at {self.name}, or on "
                               "the level floor at its top.", (self.name,)))  # fmt: skip
        return out


def _inward(outline: Sequence[Point], door: Box) -> tuple[int, int, float]:
    """The way into the room from a door (a step along x or y), and where its wall is."""
    cx, cy = (door[0] + door[2]) / 2, (door[1] + door[3]) / 2
    best = None
    for (ax, ay), (bx, by) in pairwise((*outline, outline[0])):
        flat = abs(ay - by) <= COINCIDENT_MM
        if not flat and abs(ax - bx) > COINCIDENT_MM:
            continue
        lo, hi, at = (min(ax, bx), max(ax, bx), cx) if flat else (min(ay, by), max(ay, by), cy)
        if not lo <= at <= hi:
            continue
        # the door's opening runs along its wall
        off = abs(cy - ay) if flat else abs(cx - ax)
        along = door[2] - door[0] >= door[3] - door[1]
        for s in (1, -1):
            step = (0, s) if flat else (s, 0)
            spot = (at, ay + s) if flat else (ax + s, at)
            if inside(spot, outline):
                got = (off + (0 if along == flat else 1e9), step, ay if flat else ax)
                best = got if best is None else min(best, got)
    if best is None or best[0] > 1000:
        raise RaisedFloorError("The door isn't in a wall of the room that is square to the plan.")
    return *best[1], best[2]


def ramp_at(floor: RaisedFloor, name: str, door: Box, *, width_mm: float | None = None,
            run_ratio: float | None = None) -> Ramp:  # fmt: skip
    """A ramp straight into the room from a door that opens at the slab. Where the slab under the
    raised floor is set down so that the floor is level with the corridor, no ramp is needed. Its
    landing is made long enough for the top to meet the floor on a tile line.

    Parameters
    ----------
    floor
        The floor: its height is what the ramp rises.
    name
        The door's name.
    door
        The door, as a box in the plan, its long side along its wall.
    width_mm
        How wide the ramp is; None for as wide as the door.
    run_ratio
        How far it runs for each 1 it rises; None for the ``ramp-slope`` rule, 12.

    Returns
    -------
    Ramp
        The ramp. ``Ramp.problems`` says whether it fits the room.

    Raises
    ------
    RaisedFloorError
        The door is in no wall of the room, or the width or slope isn't over 0.
    """
    sx, sy, wall = _inward(floor.outline, door)
    run_ratio = floor_rule("ramp-slope") if run_ratio is None else run_ratio
    wide = (door[3] - door[1] if sx else door[2] - door[0]) if width_mm is None else width_mm
    if run_ratio <= 0 or wide <= 0:
        raise RaisedFloorError(f"{name}: a ramp needs a width and a slope over 0.")
    level = floor_rule("ramp-landing-mm")
    rests = math.ceil(floor.height_mm / floor_rule("ramp-rise-mm") - COINCIDENT_MM) - 1
    long = floor.height_mm * run_ratio + rests * level
    # a longer landing brings its top to a tile line, where no panel has to be cut
    g, s = floor.grid, sx or sy
    start, pitch = (g.origin_mm[0], g.pitch_mm) if sx else (g.origin_mm[1], g.py)
    past = s * (wall + s * (level + long) - start) % pitch
    level += pitch - past if min(past, pitch - past) > COINCIDENT_MM else 0
    mid = (door[1] + door[3]) / 2 if sx else (door[0] + door[2]) / 2

    def box(near: float, far: float) -> Box:
        lo, hi = sorted((wall + s * near, wall + s * far))
        side = snap(mid - wide / 2), snap(mid + wide / 2)
        return (snap(lo), side[0], snap(hi), side[1]) if sx else (side[0], snap(lo), side[1],
                                                                  snap(hi))  # fmt: skip

    return Ramp(name, box(0, level), box(level, level + long), (sx, sy), floor.height_mm, run_ratio)


def with_ramps(floor: RaisedFloor, ramps: Iterable[Ramp]) -> RaisedFloor:
    """The floor without the tiles its ramps take. A tile a ramp takes part of is cut, and a
    cabinet with a foot on a ramp is off the floor in ``raised_floor.check_loads``.

    Parameters
    ----------
    floor
        The floor.
    ramps
        The ramps.

    Returns
    -------
    RaisedFloor
        The floor, its other tiles named and laid as they were.
    """
    columns = (*floor.columns, *(r.box for r in ramps))
    left = {t.name for t in replace(floor, columns=columns, changed={}).tiles}
    changed = {n: slug for n, slug in floor.changed.items() if n in left}
    return replace(floor, columns=columns, changed=changed)


# --- where the grid starts -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GridFit:
    """Where ``fit_grid`` starts the tiles: the ``floor`` on that grid, how many panels are
    ``cut``, how many of those are in a doorway (``cut_at_doors``), and the narrowest strip a wall
    leaves (``narrowest_mm``, a whole panel where none is cut)."""

    floor: RaisedFloor
    cut: int
    cut_at_doors: int
    narrowest_mm: float


def _doorways(floor: RaisedFloor, doors: Iterable[Box]) -> list[Box]:
    """The floor just inside each door, one tile deep."""
    out = []
    for d in doors:
        sx, sy, wall = _inward(floor.outline, d)
        deep = floor.grid.pitch_mm if sx else floor.grid.py
        lo, hi = sorted((wall, wall + (sx or sy) * deep))
        out.append((lo, d[1], hi, d[3]) if sx else (d[0], lo, d[2], hi))
    return out


def _strips(outline: Sequence[Point], grid: Grid) -> float:
    """The narrowest strip of a tile that a wall square to the plan leaves."""
    least = min(grid.pitch_mm, grid.py)
    for (ax, ay), (bx, by) in pairwise((*outline, outline[0])):
        if (flat := abs(ay - by) <= COINCIDENT_MM) == (abs(ax - bx) <= COINCIDENT_MM):
            continue
        at, start, pitch = ((ay, grid.origin_mm[1], grid.py) if flat else
                            (ax, grid.origin_mm[0], grid.pitch_mm))  # fmt: skip
        before = (at - start) % pitch
        if min(before, pitch - before) <= COINCIDENT_MM:
            continue
        spot = ((ax + bx) / 2, ay - 1) if flat else (ax - 1, (ay + by) / 2)
        least = min(least, before if inside(spot, outline) else pitch - before)
    return snap(least)


def _starts(edges: Iterable[float], lo: float, hi: float, pitch: float) -> list[float]:
    """Where a grid may start along one axis, within a tile of ``lo``: with a line on each edge,
    or with equal strips at both walls."""
    middle = (lo + hi) / 2
    at = {snap((v - lo) % pitch) % pitch for v in (lo, *edges, middle, middle + pitch / 2)}
    return sorted(lo + v for v in at)


def fit_grid(floor: RaisedFloor, doors: Iterable[Box] = ()) -> GridFit:
    """Move the start of the tile grid to suit the walls, columns and doors. First, no wall leaves
    a strip narrower than the ``least-cut-mm`` rule; then the fewest cut panels in doorways, where
    everything rolls over them; then the fewest cut panels; then the widest strips. It tries the
    grids with a line on an edge of a wall, a column or a door, or centered between the walls.

    A floor that is already there keeps its grid: give that to ``RaisedFloor``.

    Parameters
    ----------
    floor
        The floor, before any tile gets another panel.
    doors
        The doors, as boxes in the plan, their long sides along their walls.

    Returns
    -------
    GridFit
        The floor on its best grid. The one it had is kept where none is better.

    Raises
    ------
    RaisedFloorError
        Tiles are changed already, by names that would move, or a door is in no wall.
    """
    if floor.changed:
        raise RaisedFloorError("Fit the grid before any tile gets another panel: its tiles' "
                               "names would move.")  # fmt: skip
    doors = tuple(doors)
    ways = _doorways(floor, doors)
    x0, y0, x1, y1 = bounding_box(floor.outline)
    boxes = (*floor.columns, *doors)
    g = floor.grid
    xs = _starts([*(p[0] for p in floor.outline), *(v for b in boxes for v in b[::2])],
                 x0, x1, g.pitch_mm)  # fmt: skip
    ys = _starts([*(p[1] for p in floor.outline), *(v for b in boxes for v in b[1::2])],
                 y0, y1, g.py)  # fmt: skip
    least = floor_rule("least-cut-mm")

    def score(grid: Grid) -> tuple[bool, int, int, float]:
        cut = _cut_cells(floor, grid)
        strip = _strips(floor.outline, grid)
        at_doors = sum(any(boxes_overlap(c, w, tol=COINCIDENT_MM) for w in ways) for c in cut)
        return strip < least - COINCIDENT_MM, at_doors, len(cut), -strip

    tried = [g, *(replace(g, origin_mm=(x, y)) for x in xs for y in ys)]
    best = min(tried, key=score)  # the first of equals, so the grid it had
    _, at_doors, cut, strip = score(best)
    return GridFit(replace(floor, grid=best), cut, at_doors, -strip)


def _cut_cells(floor: RaisedFloor, grid: Grid) -> list[Box]:
    """The grid's tiles that a wall or a column cuts, each as a whole tile."""
    e = COINCIDENT_MM
    found: dict[tuple[int, int], None] = {}

    def cell(i: int, j: int) -> Box:
        x, y = grid.origin_mm[0] + i * grid.pitch_mm, grid.origin_mm[1] + j * grid.py
        return x, y, x + grid.pitch_mm, y + grid.py

    def over(box: Box) -> Iterator[tuple[int, int]]:
        (i0, j0), (i1, j1) = grid.cell(box[0] + e, box[1] + e), grid.cell(box[2] - e, box[3] - e)
        yield from ((i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1))

    def on_line(v: float, start: float, pitch: float) -> bool:
        off = (v - start) % pitch
        return min(off, pitch - off) <= e

    for (ax, ay), (bx, by) in pairwise((*floor.outline, floor.outline[0])):
        box = min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
        if box[2] - box[0] <= e:
            if on_line(ax, grid.origin_mm[0], grid.pitch_mm):
                continue
            box = ax - 2 * e, box[1], ax + 2 * e, box[3]
        elif box[3] - box[1] <= e:
            if on_line(ay, grid.origin_mm[1], grid.py):
                continue
            box = box[0], ay - 2 * e, box[2], ay + 2 * e
        for n in over(box):
            if _crosses((ax, ay), (bx, by), cell(*n)):
                found[n] = None
    for k in floor.columns:
        for n in over(k):
            c = cell(*n)
            whole = k[0] <= c[0] and k[1] <= c[1] and c[2] <= k[2] and c[3] <= k[3]
            if whole:
                found.pop(n, None)
            elif inside(((max(c[0], k[0]) + min(c[2], k[2])) / 2,
                         (max(c[1], k[1]) + min(c[3], k[3])) / 2), floor.outline):  # fmt: skip
                found[n] = None
    return [cell(*n) for n in found]


def _crosses(a: Point, b: Point, box: Box) -> bool:
    """Whether a line goes through the inside of a box."""
    t0, t1 = 0.0, 1.0
    for v, w, lo, hi in ((a[0], b[0], box[0], box[2]), (a[1], b[1], box[1], box[3])):
        lo, hi = lo + COINCIDENT_MM, hi - COINCIDENT_MM
        if abs(w - v) <= COINCIDENT_MM:
            if not lo < v < hi:
                return False
            continue
        s, t = sorted(((lo - v) / (w - v), (hi - v) / (w - v)))
        t0, t1 = max(t0, s), min(t1, t)
    return t1 - t0 > 0


# --- drawing -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Look:
    label: str
    fill: str
    tiles: frozenset[str] = field(default_factory=frozenset)


def access_plan(floor: RaisedFloor, way_in: WayIn | None = None, ramps: Iterable[Ramp] = (), *,
                places: Iterable[Box] = (), title: str = "") -> Drawing:  # fmt: skip
    """The floor's framing with the way in over it: the tiles the load crosses, in violet, those too
    weak for its wheel in red, the ways as dashed lines, and the ramps with an arrow up.

    Parameters
    ----------
    floor
        The floor, such as ``WayIn.strengthen`` or ``with_ramps`` returns.
    way_in
        What ``check_way_in`` found.
    ramps
        The ramps.
    places
        Boxes to outline, such as the cabinets.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Polygon, Polyline, Rect, Text

    d = framing_plan(floor, title=title)
    x0, y0, x1, y1 = bounding_box(floor.outline)
    em = min(floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line, ink, violet = em / 14, "#1a202c", "#6d28d9"
    looks = []
    if way_in is not None:
        weak = frozenset(way_in.weak)
        looks = [_Look("On the way in", "#e9d8fd", frozenset(way_in.passes) - weak),
                 _Look("On the way in, too weak for one wheel", "#fed7d7", weak)]  # fmt: skip
    for t in floor.tiles:
        for look in looks:
            if t.name in look.tiles and t.panel == floor.panel:
                n = way_in.passes[t.name] if way_in else 0
                a, b, c, e = t.box
                d.add(Rect(a, b, c - a, e - b, fill=look.fill, stroke="none",
                           layer="spaces/panels",
                           title=f"{t.name}: {t.panel.label}, {n} passes"))  # fmt: skip
    for a, b, c, e in places:
        d.add(Rect(a, b, c - a, e - b, fill="none", stroke="#2b6cb0", width=3 * line,
                   layer="equipment"))  # fmt: skip
    for way in way_in.ways if way_in else ():
        d.add(Polyline(way.points, stroke=violet, width=2.5 * line, dash=True, layer="equipment"))
    for r in ramps:
        for box, fill in ((r.landing, "#e2e8f0"), (r.run, "#cbd5e0")):
            d.add(Rect(box[0], box[1], box[2] - box[0], box[3] - box[1], fill=fill, stroke=ink,
                       width=line, layer="underfloor/columns",
                       title=f"Ramp at {r.name}"))  # fmt: skip
        (sx, sy), (a, b, c, e) = r.up, r.run
        # the arrow on one side of the middle, where the ways go, and its words on the other
        cx, cy = (a + c) / 2 - abs(sy) * r.width_mm / 4, (b + e) / 2 - abs(sx) * r.width_mm / 4
        tip = (c if sx > 0 else a if sx else cx, e if sy > 0 else b if sy else cy)
        back = tip[0] - 1.2 * em * sx, tip[1] - 1.2 * em * sy
        tail = (a + c - tip[0] if sx else cx, b + e - tip[1] if sy else cy)
        wing = 0.5 * em
        d.add(Polyline((tail, back), stroke=ink, width=2 * line, layer="underfloor/columns"),
              Polygon((tip, (back[0] - wing * sy, back[1] - wing * sx),
                       (back[0] + wing * sy, back[1] + wing * sx)),
                      fill=ink, stroke="none", layer="underfloor/columns"))  # fmt: skip
        words = ((a + c) / 2, b + e - cy) if sx else (a + c - cx, (b + e) / 2)
        d.add(Text(*words, f"Up 1:{r.run_ratio:g}", 0.8 * em, color=ink, halo="#cbd5e0",
                   layer="underfloor/columns"))  # fmt: skip
    x, y = x0, y1 + 2.8 * em
    plain = {t.name for t in floor.tiles if t.panel == floor.panel}
    for look in looks:
        if not look.tiles & plain:
            continue
        d.add(Rect(x, y, em, em, fill=look.fill, stroke="#4a5568", width=line, layer="notes"),
              Text(x + 1.4 * em, y + em / 2, look.label, em * 0.8, color=ink, anchor="start",
                   layer="notes"))  # fmt: skip
        x += (len(look.label) * 0.5 + 3) * em
    return d.fit(em)
