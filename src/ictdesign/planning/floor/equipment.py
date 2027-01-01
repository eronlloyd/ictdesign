"""How equipment gets from a hall's door to every row of cabinets (#980, #994).

A ``Load`` is what has to move, such as a crated cabinet on a pallet jack or a lift: its length,
width, height and weight, and the room to keep on each side of it. ``equipment_routes`` finds the
best way for it from the doors that equipment may use to the front of every cabinet, square to the
building, and says what stops it where there is none:

* **width**: a door, corridor or aisle narrower than the load with its room on both sides, or what
  a column leaves of one;
* **height**: a door, the ceiling, or a tray, a duct or a contained aisle's roof over the way;
* **turn**: a corner the load is too long to go round;
* **floor**: more weight on a wheel than the floor's rolling load.

A load moves lengthwise. It moves over to one side to line up with a way or to pass a column, but
isn't pushed sideways down a corridor. It turns on the spot where the floor is clear for its
diagonal, or goes round a corner as a ladder does, against the two far walls, between ways of the
widths found there. In the choice of a way, each turn counts as going the length
of that diagonal and a move to the side as three times its own, since both take time;
``length_mm`` is only how far the load goes. What the model doesn't say, such as a door's height or
the floor's rolling load, is listed as unknown.

Walks and equipment look for their ways in the same kind of network
(``planning.floor.circulation``) with the same search (``routing.core``). The sizes, weights and
room to keep are the project's to give, from the maker's data and the people who will move the load.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet, row = Rack(rack_type("generic-cabinet-42u-600x1070")), RackGroup("row-1", "Row 1")
>>> door = Keepout("Dock", rect(0, 1000, 100, 1800), "door", 0, 2500)
>>> racks = [PlacedRack(cabinet, 5000 + 600 * i, 4000, "north", row) for i in range(8)]
>>> room = Layout(Floor("Hall", rect(0, 0, 14_000, 8000), [door]), racks=racks)
>>> crate = Load("Crate", 1300, 1000, 2400, 1500, side_mm=100)
>>> found = equipment_routes(room, crate, "Dock")
>>> found.longest.length_m, found.longest.rack, found.cut_off
(9.5, '#8', ())
>>> [p.message for p in found.problems]
['The floor has no rolling load: Crate puts up to 7.4 kN on one wheel.']
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cached_property, lru_cache
from itertools import pairwise

from ...draw import Circle, Drawing, Layer, Polyline, Text
from ...geometry.plan import Box, Point, bounding_box, boxes_overlap
from ...precision import COINCIDENT_MM
from ...problems import Problem
from ...routing.core import Found, search
from ...spaces.building_joints import BuildingJoint
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout, PlacedRack
from ...spaces.keys import rack_name
from ...units import STANDARD_GRAVITY
from .circulation import Grid, Spot
from .outline import STEP_MM
from .rules import RuleError
from .walks import (
    OPEN_KINDS,
    _doorstep,
    _merged,
    _outside,
    _slope,
    _stands,
    _wall_of,
    _whole,
    _width,
)

__all__ = ["EquipmentRoutes", "Load", "Pinch", "Route", "Stop", "add_route", "check_equipment",
           "equipment_routes"]  # fmt: skip

Pose = tuple[int, int, int]  # which way it points (0 along x, 1 along y), and its spot
Label = tuple[float, float, int]  # how far with its turns counted in, how far, how many turns
Named = tuple[Box, str]
# a door it starts at: its name, which way the load points, where its middle is outside the door,
# and the middle of the door
Start = tuple[str, int, Point, Point]

FAR_MM = 1e6  # how far the outside of the building goes
_SIDEWAYS = 3  # how much farther than it is a move to the side counts, in the choice of a way


@dataclass(frozen=True, slots=True)
class Load:
    """What has to move: its ``name``, its size as it moves (``length_mm`` the way it goes), its
    ``weight_kg`` and the room to keep on each side of it (``side_mm``). One wheel may carry
    ``wheel_share`` of the weight: half of it, unless the maker says, as a load that tips
    crossing a joint stands on fewer wheels than it has. ``slope_pct`` is the steepest ramp it may
    go up, when its maker says."""

    name: str
    length_mm: float
    width_mm: float
    height_mm: float
    weight_kg: float
    side_mm: float
    wheel_share: float = 0.5
    slope_pct: float | None = None

    def __post_init__(self) -> None:
        sizes = self.length_mm, self.width_mm, self.height_mm, self.weight_kg
        if min(sizes) <= 0 or self.side_mm < 0 or not 0 < self.wheel_share <= 1:
            raise RuleError(f"{self.name}: a load has a length, width, height and weight over 0, "
                            "room of 0 or more at its sides, and up to all of its weight on one "
                            "wheel.")  # fmt: skip
        if self.slope_pct is not None and self.slope_pct <= 0:
            raise RuleError(f"{self.name}: slope_pct is above 0.")

    @property
    def way_mm(self) -> float:
        """The narrowest way it goes through: its width and the room on both sides."""
        return self.width_mm + 2 * self.side_mm

    @property
    def turn_mm(self) -> float:
        """The clear floor it turns on the spot in, as wide as it is long: its diagonal, with the
        room at its sides."""
        return math.hypot(self.length_mm, self.way_mm)

    @property
    def wheel_kn(self) -> float:
        """The most one of its wheels brings on the floor."""
        return self.weight_kg * STANDARD_GRAVITY / 1000 * self.wheel_share

    def turns(self, from_mm: float, to_mm: float) -> bool:
        """Whether it can go round a square corner between two ways.

        Parameters
        ----------
        from_mm, to_mm
            The clear widths of the two ways.

        Returns
        -------
        bool
            Whether it stays clear of the inside corner at every angle with its ends against the
            far walls.
        """
        return _round_a_corner(self.length_mm, self.way_mm, *sorted((from_mm, to_mm)))


@lru_cache(maxsize=4096)
def _round_a_corner(long: float, wide: float, a: float, b: float) -> bool:
    if a < wide:
        return False

    def room(t: float) -> float:
        # how far its inner side is from the corner, at an angle, with its ends on the far walls
        return a * math.cos(t) + b * math.sin(t) - wide - long * math.sin(t) * math.cos(t)

    steps = 180
    at = [math.pi / 2 * k / steps for k in range(steps + 1)]
    k = min(range(steps + 1), key=lambda n: room(at[n]))
    lo, hi = at[max(k - 1, 0)], at[min(k + 1, steps)]
    for _ in range(60):  # the least of it, between the two angles around the least one tried
        u, v = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        lo, hi = (lo, v) if room(u) < room(v) else (u, hi)
    return room((lo + hi) / 2) >= -COINCIDENT_MM


@dataclass(frozen=True, slots=True)
class Pinch:
    """The tightest place on a route: its clear ``width_mm``, the ``points`` across it and what
    stands at its sides (``between``)."""

    width_mm: float
    points: tuple[Point, Point]
    between: tuple[str, str]


@dataclass(frozen=True, slots=True)
class Route:
    """A load's way from a ``door`` to the front of a ``rack``: its ``length_mm`` from the door's
    wall, the ``points`` the middle of the load goes through, how many ``turns`` it makes, and its
    tightest place (``pinch``)."""

    load: str
    door: str
    rack: str
    length_mm: float
    points: tuple[Point, ...]
    turns: int
    pinch: Pinch

    @property
    def length_m(self) -> float:
        return self.length_mm / 1000


@dataclass(frozen=True, slots=True)
class Stop:
    """Why no route reaches a ``rack``: the ``kind`` of thing in the way (``door``, ``width``,
    ``height``, ``turn`` or ``way``), what it is (``why``), and where, if at one place."""

    rack: str
    row: str
    kind: str
    why: str
    at: Point | None = None


@dataclass(frozen=True)
class EquipmentRoutes:
    """The routes of one ``load`` through a ``layout``, from the ``doors`` it fits through. Made by
    ``equipment_routes``. ``door_problems`` and ``floor_problems`` say what is wrong, or unknown,
    with its doors and the floor."""

    layout: Layout
    load: Load
    doors: tuple[str, ...]
    door_problems: tuple[Problem, ...]
    floor_problems: tuple[Problem, ...]
    _ways: _Ways = field(repr=False, compare=False)

    @cached_property
    def _reached(self) -> dict[int, tuple[float, Point, Pose]]:
        """By number, the racks the load reaches: how far, where it stands, and the spot before."""
        out = {}
        for n, r in enumerate(self.layout.racks):
            if (got := self._ways.front(r)) is not None:
                out[n] = got
        return out

    def _route(self, n: int) -> Route:
        far, here, pose = self._reached[n]
        return self._ways.route(rack_name(self.layout, self.layout.racks[n]), far, here, pose)

    @property
    def longest(self) -> Route | None:
        """The longest route to any cabinet, or None when the load reaches none."""
        if not self._reached:
            return None
        return self._route(max(self._reached, key=lambda n: (self._reached[n][0], -n)))

    def over(self, joint: BuildingJoint) -> Point | None:
        """Where a route to some cabinet goes over an expansion joint of the building.

        Parameters
        ----------
        joint
            The joint.

        Returns
        -------
        Point | None
            Where the first one found does, in plan; None when no route goes over it.
        """
        for n in self._reached:
            for a, b in pairwise(self._route(n).points):
                if at := joint.crossed(a, b):
                    return at
        return None

    @cached_property
    def cut_off(self) -> tuple[Stop, ...]:
        """The racks no route reaches, each with the first thing in the way on the widest way
        there."""
        left = [r for n, r in enumerate(self.layout.racks) if n not in self._reached]
        if not left:
            return ()
        if not self.doors:
            why = "it fits through no door it may use"
            return tuple(Stop(rack_name(self.layout, r), _row(r), "door", why) for r in left)
        widest = _Widest(self._ways)
        return tuple(Stop(rack_name(self.layout, r), _row(r), *widest.why(r)) for r in left)

    def to_rack(self, rack: str | PlacedRack) -> Route:
        """The route to the front of a rack.

        Parameters
        ----------
        rack
            The rack, or its name.

        Returns
        -------
        Route
            The route.

        Raises
        ------
        RuleError
            No rack has that name, or no route reaches it; the message says what is in the way.
        """
        racks = self.layout.racks
        name = rack if isinstance(rack, str) else rack_name(self.layout, rack)
        n = next((n for n, r in enumerate(racks) if rack_name(self.layout, r) == name), None)
        if n is None:
            raise RuleError(f"No rack is called {name}.")
        if n not in self._reached:
            stop = next(s for s in self.cut_off if s.rack == name)
            raise RuleError(f"{self.load.name} can't get to {name}: {stop.why}.")
        return self._route(n)

    @cached_property
    def problems(self) -> tuple[Problem, ...]:
        """Everything in the load's way: doors, the floor, then the rows it can't get to, one
        problem for each thing that stops it. What isn't known is a warning."""
        out = [*self.door_problems, *self.floor_problems]
        by: dict[tuple[str, str], list[Stop]] = {}
        for s in self.cut_off:
            by.setdefault((s.kind, s.why), []).append(s)
        if not self.doors:  # its doors' own problems say it
            by = {}
        for (kind, why), stops in by.items():
            count: dict[str, int] = {}
            for s in stops:
                count[s.row] = count.get(s.row, 0) + 1
            rows = [f"{row} ({n} {'rack' if n == 1 else 'racks'})" for row, n in count.items()]
            left = len(rows) - 3
            more = f" and {left} more {'row' if left == 1 else 'rows'}" if left > 0 else ""
            out.append(Problem(kind, f"{self.load.name} can't get to {', '.join(rows[:3])}{more}: "
                               f"{why}.", tuple(s.rack for s in stops)))  # fmt: skip
        return tuple(out)


def equipment_routes(layout: Layout, load: Load, doors: str | Sequence[str]) -> EquipmentRoutes:
    """The best way for a load from its doors to the front of every cabinet of a layout.

    Parameters
    ----------
    layout
        The layout. Its doors are the keepouts of kind ``"door"``.
    load
        What has to move.
    doors
        The doors that equipment may use, by name, or several names; ``*`` stands for any letters.

    Returns
    -------
    EquipmentRoutes
        The routes, and what is in the way.

    Raises
    ------
    RuleError
        No door is given, the layout has none of that name, or its walls aren't square to the axes.
    """
    asked = [doors] if isinstance(doors, str) else list(doors)
    if not any(asked):
        raise RuleError("No door is marked for equipment, so no route starts anywhere: name the "
                        "doors it may use.")  # fmt: skip
    every = [k for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]
    use = [k for k in every if any(fnmatchcase(k.name, d) for d in asked)]
    if not use:
        there = ", ".join(k.name for k in every) or "none"
        raise RuleError(f"No door is called {', '.join(asked)}; there are: {there}.")
    fit: list[Keepout] = []
    wrong: list[Problem] = []
    for k in use:
        wide = _opening(k, layout)[1]
        ok = True
        if wide < load.way_mm:
            ok = False
            wrong.append(Problem("door", f"{k.name} is {wide:g} mm wide; {load.name} needs "
                                 f"{load.way_mm:g} mm.", (k.name,)))  # fmt: skip
        if k.z_max_mm is None:
            wrong.append(Problem("door", f"{k.name} has no height: {load.name} needs "
                                 f"{load.height_mm:g} mm.", (k.name,), "warning"))  # fmt: skip
        elif k.z_max_mm < load.height_mm:
            ok = False
            wrong.append(Problem("door", f"{k.name} is {k.z_max_mm:g} mm high; {load.name} needs "
                                 f"{load.height_mm:g} mm.", (k.name,)))  # fmt: skip
        if _slope(_wall_of(bounding_box(k.outline), layout.floor.outline)):
            wrong.append(Problem("door", f"{k.name} is in a wall that isn't square to the "
                                 f"building: whether {load.name} can turn through it isn't "
                                 "checked.", (k.name,), "warning"))  # fmt: skip
        if ok:
            fit.append(k)
    floor: list[Problem] = []
    rating = layout.floor.structure.rolling_kn
    if rating is None:
        floor.append(Problem("floor", f"The floor has no rolling load: {load.name} puts up to "
                             f"{load.wheel_kn:.1f} kN on one wheel.", (), "warning"))  # fmt: skip
    elif load.wheel_kn > rating:
        floor.append(Problem("floor", f"{load.name} puts up to {load.wheel_kn:.2f} kN on one "
                             f"wheel; the floor's rolling load is {rating:g} kN."))  # fmt: skip
    names = tuple(dict.fromkeys(k.name for k in fit))
    ways = _Ways(layout, load, fit)
    return EquipmentRoutes(layout, load, names, tuple(wrong), tuple(floor), ways)


def check_equipment(layout: Layout, loads: Iterable[Load],
                    doors: str | Sequence[str]) -> list[Problem]:  # fmt: skip
    """What is in the way of each load, from its doors to every cabinet.

    Parameters
    ----------
    layout
        The layout.
    loads
        What has to move.
    doors
        The doors that equipment may use, as ``equipment_routes`` has them.

    Returns
    -------
    list[Problem]
        Each load's problems, by load. A rack only some loads reach is named by the others.

    Raises
    ------
    RuleError
        As ``equipment_routes``.
    """
    return [p for load in loads for p in equipment_routes(layout, load, doors).problems]


def add_route(d: Drawing, route: Route, *, color: str = "#7c3aed",
              layer: str = "equipment-routes") -> Drawing:  # fmt: skip
    """Draw a route on a floor plan: its path, a ring where the load stops, its length, and a bar
    across its tightest place with the width there.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``.
    route
        The route.
    color
        The color.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the route added.
    """
    d.layers.setdefault(layer, Layer(label="Equipment routes"))
    said = f"{route.load}: {route.length_m:.1f} m from {route.door}"
    x, y = route.points[-1]
    box = d.bounds() or (x, y, x, y)
    size = min(max(0.012 * (box[2] - box[0]), 150), 300)
    # another load that stops here has its label already: this one goes past it
    here = sum(isinstance(i, Circle) and i.layer == layer
               and math.hypot(i.cx - x, i.cy - y) < size for i in d.items)  # fmt: skip
    d.add(Polyline(route.points, stroke=color, width=size / 5, dash=True, layer=layer, title=said))
    d.add(Circle(x, y, 180, fill="#ffffff", stroke=color, width=size / 5, layer=layer, title=said))
    side = 1 if x < (box[0] + box[2]) / 2 - size * 5 else -1
    px, py = route.points[-2]
    over = py == y and (px - x) * side > 0  # the way in runs along the label: keep above it
    down = -size * (0.8 + 1.3 * here) if over else size * (1.2 + 1.3 * here)
    d.add(Text(x + side * (180 + size / 2), y + down, said, size, color=color, layer=layer,
               anchor="start" if side > 0 else "end", halo="#ffffff"))  # fmt: skip
    (ax, ay), (bx, by) = route.pinch.points
    tight = f"{route.pinch.width_mm:g}"
    d.add(Polyline(((ax, ay), (bx, by)), stroke=color, width=size / 3, layer=layer,
                   title=f"Tightest place for {route.load}: {tight} mm"))  # fmt: skip
    tx, ty = (ax + bx) / 2 + size / 2, (ay + by) / 2 + size * 1.2
    if route.pinch.between == (route.door, route.door):  # beside the door, clear of its own tag
        inside = route.points[1]
        if ax == bx:
            tx, ty = ax + (size / 2 if inside[0] > ax else -size / 2), max(ay, by) + size
        else:
            tx, ty = max(ax, bx) + size / 2, ay + (size * 1.2 if inside[1] > ay else -size / 2)
    left = ax == bx and tx < ax
    d.add(Text(tx, ty, tight, size, color=color, layer=layer, anchor="end" if left else "start",
               halo="#ffffff"))  # fmt: skip
    return d


def _row(r: PlacedRack) -> str:
    return (r.group.name or r.group.slug) if r.group else "racks in no row"


def _opening(k: Keepout, layout: Layout) -> tuple[int, float]:
    """Which way a door faces (0 along x, 1 along y), and how wide it is."""
    step, wall = _doorstep(bounding_box(k.outline), layout.floor.outline, 1)
    return 0 if step[1] == wall[1] else 1, _width(k, layout.floor.outline)


def _less(boxes: Iterable[Named], hole: Box) -> list[Named]:
    """Boxes with a hole cut through them."""
    out: list[Named] = []
    for box, name in boxes:
        if not boxes_overlap(box, hole):
            out.append((box, name))
            continue
        a, b, c, d = box
        x0, y0, x1, y1 = max(a, hole[0]), max(b, hole[1]), min(c, hole[2]), min(d, hole[3])
        parts = ((a, b, x0, d), (x1, b, c, d), (x0, b, x1, y0), (x0, y1, x1, d))
        out += [(p, name) for p in parts if p[0] < p[2] and p[1] < p[3]]
    return out


class _Ways:
    """The floor a load can stand on, pointing along x and along y, and where it turns from one to
    the other."""

    def __init__(self, layout: Layout, load: Load, doors: Sequence[Keepout]):
        self.layout, self.load = layout, load
        starts = []
        for k in doors:
            step, wall = _doorstep(
                bounding_box(k.outline), layout.floor.outline, load.length_mm / 2
            )
            start = 2 * wall[0] - step[0], 2 * wall[1] - step[1]
            starts.append((k.name, 0 if step[1] == wall[1] else 1, start, wall))
        self._net(self._standing(doors), self._over(), bounding_box(layout.floor.outline), starts)

    def _net(self, solid: list[Named], low: list[Named], bounds: Box, starts: Sequence[Start],
             ends: Iterable[Point] = ()) -> None:  # fmt: skip
        """The lines the load can go along between what is ``solid`` and what is too ``low``, with
        those through the ``ends`` it may have to stop at."""
        load = self.load
        self.long, self.wide, self.turn = load.length_mm, load.way_mm, load.turn_mm
        self.solid, self.low, self.doors = solid, low, starts
        every = [box for box, _ in (*self.solid, *self.low)]
        x0, y0, x1, y1 = bounds
        r = max(self.long, self.turn)
        self.bounds = x0 - r, y0 - r, x1 + r, y1 + r
        corners = list(self._corners(every))
        half, over = self.wide / 2, self.turn / 2
        # the same lines for every grid: where it stops when it points either way, and where it
        # turns on the spot
        off = {self.long / 2, half, over}
        xs = {v for a, _, c, _ in every for o in off for v in (a - o, c + o)}
        ys = {v for _, b, _, d in every for o in off for v in (b - o, d + o)}
        for x, y in [*ends, *(start for *_, start, _ in self.doors),
                     *(p for pair in corners for p in pair)]:  # fmt: skip
            xs.add(x)
            ys.add(y)

        def grid(x: float, y: float) -> Grid:
            return Grid(self.bounds, [_grown(b, x, y) for b in every], xs, ys)

        self.grid = [grid(self.long / 2, half), grid(half, self.long / 2)]
        self.clear = grid(over, over)
        self.beside = [self._sideways(h) for h in (0, 1)]
        self.around: dict[Pose, list[tuple[Pose, float]]] = {}
        for p, q in corners:
            a, b = self.grid[0].find(p), self.grid[1].find(q)
            if a and b:
                far = abs(p[0] - q[0]) + abs(p[1] - q[1])
                self.around.setdefault((0, *a), []).append(((1, *b), far))
                self.around.setdefault((1, *b), []).append(((0, *a), far))

    def _standing(self, doors: Sequence[Keepout]) -> list[Named]:
        """All that stands on the floor, and the building around it, open at the doors."""
        layout = self.layout
        outline = layout.floor.outline
        x0, y0, x1, y1 = bounding_box(outline)
        f = FAR_MM
        walls: list[Named] = [
            (box, "the wall")
            for box in ((x0 - f, y0 - f, x0, y1 + f), (x1, y0 - f, x1 + f, y1 + f),
                        (x0, y0 - f, x1, y0), (x0, y1, x1, y1 + f), *_outside(outline))
        ]  # fmt: skip
        walls += [(b, k.name) for k in layout.floor.keepouts
                  if k.on_floor and k.kind == "wall" for b in _stands(k)]  # fmt: skip
        ours = [k.name for k in doors]
        for k in layout.floor.keepouts:
            if k.kind != "door" or not k.on_floor:
                continue
            a, b, c, d = bounding_box(k.outline)
            if k.name in ours:  # and out through the wall it stands in
                step, (wx, wy) = _doorstep((a, b, c, d), outline, 1)
                if _slope(_wall_of((a, b, c, d), outline)):  # clear of the steps the wall is in
                    half = _opening(k, layout)[1] / 2
                    if step[0] != wx:
                        a, b, c, d = a - STEP_MM, wy - half, c + STEP_MM, wy + half
                    else:
                        a, b, c, d = wx - half, b - STEP_MM, wx + half, d + STEP_MM
                if step[0] != wx:
                    a, c = (min(a, wx - f), c) if step[0] > wx else (a, max(c, wx + f))
                else:
                    b, d = (min(b, wy - f), d) if step[1] > wy else (b, max(d, wy + f))
            elif self._at_the_edge((a, b, c, d)):
                continue
            walls = _less(walls, (a, b, c, d))
        rows: dict[str, list[Box]] = {}
        for r in layout.racks:
            rows.setdefault(_row(r), []).append(_whole(r.box_mm))
        out = [(box, name) for name, boxes in rows.items() for box in _merged(iter(boxes))]
        out += [(bounding_box(k.outline), k.name) for k in layout.floor.keepouts
                if k.on_floor and k.kind not in (*OPEN_KINDS, "wall")]  # fmt: skip
        out += [b for c in closures(layout) for b in c.barriers()]
        return [*walls, *out]

    def _at_the_edge(self, box: Box) -> bool:
        x0, y0, x1, y1 = bounding_box(self.layout.floor.outline)
        return box[0] <= x0 or box[1] <= y0 or box[2] >= x1 or box[3] >= y1

    def _over(self) -> list[Named]:
        """All that hangs over the floor lower than the load is high."""
        layout, high = self.layout, self.load.height_mm
        out: list[Named] = []
        if layout.floor.ceiling_mm < high:
            out.append((bounding_box(layout.floor.outline),
                        f"the ceiling is {layout.floor.ceiling_mm:g} mm high"))  # fmt: skip
        out += [(box, f"{w.name} runs at {w.elevation_mm:g} mm")
                for w in layout.pathways if w.kind == "overhead" and w.elevation_mm < high
                for box in w.boxes()]  # fmt: skip
        out += [(bounding_box(k.outline), f"{k.name} hangs at {k.z_min_mm:g} mm")
                for k in layout.floor.keepouts
                if not k.on_floor and 0 < k.z_min_mm < high]  # fmt: skip
        for c in closures(layout):
            top = c.containment.top_mm(layout)
            if c.containment.roof and top < high:
                out.append((c.box_mm, f"the roof of {c.label} is {top:g} mm high"))
        return out

    def _corners(self, boxes: Sequence[Box]) -> Iterator[tuple[Point, Point]]:
        """Each inside corner the load can go round: where its middle is when it points along x,
        and when it points along y."""
        long, half, most = self.long, self.wide / 2, self.turn
        for box in boxes:
            for sx, cx in ((-1, box[0]), (1, box[2])):
                for sy, cy in ((-1, box[1]), (1, box[3])):
                    near = [_seen(b, cx, cy, sx, sy) for b in boxes if boxes_overlap(
                        b, (cx - most, cy - most, cx + most, cy + most))]  # fmt: skip
                    # how far the two far walls may stand, the farthest first
                    far_x = {most, *(b[0] for b in near if 0 < b[0] < most)}
                    far_y = {most, *(b[1] for b in near if 0 < b[1] < most)}
                    fits = ((a, b) for a in sorted(far_x, reverse=True)
                            for b in sorted(far_y, reverse=True))  # fmt: skip
                    for a, b in fits:
                        legs = (0, b - most, a, b), (a - most, 0, a, b)
                        if any(boxes_overlap(n, leg) for n in near for leg in legs):
                            continue
                        if self.load.turns(a, b):
                            yield ((cx + sx * (a - long / 2), cy + sy * (b - half)),
                                   (cx + sx * (a - half), cy + sy * (b - long / 2)))  # fmt: skip
                            break

    def _sideways(self, h: int) -> list[list[bool]]:
        """Which pieces of the lines across the way it points it may move along sideways: those
        with room to turn on the spot, and those no farther from what stands at its side than such
        room is wide."""
        g, slack = self.grid[h], self.turn - self.wide
        lines, places = (g.xs, g.ys) if h == 0 else (g.ys, g.xs)
        shut = (lambda i, j: g.along[i][j]) if h == 0 else (lambda i, j: g.across[j][i])
        room = self.clear
        out = []
        for i in range(len(lines)):
            may = [False] * len(places)
            j = 0
            while j < len(places) - 1:
                if shut(i, j):
                    j += 1
                    continue
                k = j
                while k < len(places) - 1 and not shut(i, k):
                    k += 1
                lo, hi = places[j], places[k]
                for m in range(j, k):
                    turns = not (room.along[i][m] if h == 0 else room.across[m][i])
                    near = (
                        places[m + 1] <= lo + slack + COINCIDENT_MM
                        or places[m] >= hi - slack - COINCIDENT_MM
                    )
                    may[m] = turns or near
                j = k
            out.append(may)
        return out

    @cached_property
    def found(self) -> Found:
        """The way from the doors to every pose."""
        starts = []
        for _, h, start, _ in self.doors:
            if spot := self.grid[h].find(start):
                far = -self.long / 2
                starts.append(((h, *spot), (far, far, 0)))
        return search(starts, self._steps)

    def _steps(self, pose: Pose, label: Label) -> Iterator[tuple[Pose, Label, None]]:
        h, i, j = pose
        cost, far, turns = label
        for (u, v), long, _ in self.grid[h].steps((i, j), far):
            across = v != j if h == 0 else u != i
            if across and not (self.beside[0][i][min(j, v)] if h == 0
                               else self.beside[1][j][min(i, u)]):  # fmt: skip
                continue
            more = (long - far) * (_SIDEWAYS if across else 1)
            yield (h, u, v), (cost + more, long, turns), None
        if not self.clear.spot[i][j]:
            yield (1 - h, i, j), (cost + self.turn, far, turns + 1), None
        for other, more in self.around.get(pose, ()):
            yield other, (cost + more + self.turn, far + more, turns + 1), None

    def front(self, r: PlacedRack) -> tuple[float, Point, Pose] | None:
        """Where the load stands before a rack, along its front, as near to its middle as it can
        and then the best way there: how far that is, the place, and the spot it came by."""
        h, zone = _before(r, self.solid, self.turn)
        g, far = self.grid[h], self.found.labels
        lines, places = (g.ys, g.xs) if h == 0 else (g.xs, g.ys)
        lo, hi, near, off = (zone[h], zone[h + 2], zone[1 - h], zone[3 - h])
        middle, best = (lo + hi) / 2, None
        for n in range(bisect_left(lines, near), bisect_right(lines, off)):
            for m in range(max(bisect_left(places, lo) - 1, 0), bisect_right(places, hi)):
                a = (h, m, n) if h == 0 else (h, n, m)
                b = (h, m + 1, n) if h == 0 else (h, n, m + 1)
                open_ = m + 1 < len(places) and not (g.across[m][n] if h == 0 else g.along[n][m])
                here = min(max(middle, places[m], lo), places[m + 1] if open_ else places[m], hi)
                for pose in (a, b) if open_ else (a,):
                    if pose not in far or not lo <= here <= hi:
                        continue
                    more = abs(places[pose[1 + h]] - here)
                    cost, long, _ = far[pose]
                    at = (here, lines[n]) if h == 0 else (lines[n], here)
                    got = (abs(here - middle), cost + more, long + more, at, pose)
                    best = got if best is None else min(best, got)
        return best and best[2:]

    def route(self, name: str, far: float, here: Point, pose: Pose) -> Route:
        """The route to a place, by the spot before it."""
        door, wall, legs = self._legs(here, pose)
        line = _line([wall, *(p for _, p in legs[1:])])
        turns = self.found.labels[pose][2]
        return Route(self.load.name, door, name, far, line, turns, self._pinch(legs, door, wall))

    def _legs(self, here: Point, pose: Pose) -> tuple[str, Point, list[tuple[int, Point]]]:
        """The door the route to a place starts at, its middle, and the points on the way, each with
        the way the load pointed on its way there."""
        poses = self.found.path(pose)
        points = [self.grid[h].at((i, j)) for h, i, j in poses]
        legs = [(poses[0][0], points[0])]  # which way it pointed on its way to each point
        for (h, *_), (k, *_), p, q in zip(poses, poses[1:], points, points[1:], strict=False):
            if h != k and p != q:  # round a corner: straight on, then along the new way
                legs.append((h, (q[0], p[1]) if h == 0 else (p[0], q[1])))
            legs.append((k, q))
        legs.append((poses[-1][0], here))
        door, _, _, wall = next(d for d in self.doors if d[2] == points[0])
        # from just outside the door's wall, to measure the door too
        k, out = legs[0]
        sign = 1 if out[k] > wall[k] else -1
        legs[0] = k, ((wall[0] + sign, wall[1]) if k == 0 else (wall[0], wall[1] + sign))
        while len(legs) > 2 and (legs[1][1][k] - wall[k]) * sign >= 0:
            del legs[1]
        return door, wall, legs

    def _pinch(self, legs: Sequence[tuple[int, Point]], door: str, wall: Point) -> Pinch:
        """The tightest place across the way it points, from the door to where it stops."""
        best: Pinch | None = None
        for n, ((_, p), (h, q)) in enumerate(pairwise(legs)):
            if p[1 - h] != q[1 - h] or p == q:
                continue
            for at, lo, hi, between in _across(self.solid, h, p, q):
                if best is None or hi - lo < best.width_mm:
                    if n == 0 and abs(at - wall[h]) < 1:
                        at, between = wall[h], (door, door)
                    ends = ((at, lo), (at, hi)) if h == 0 else ((lo, at), (hi, at))
                    best = Pinch(hi - lo, ends, between)
        assert best is not None
        return best


def _grown(b: Box, x: float, y: float) -> Box:
    return b[0] - x, b[1] - y, b[2] + x, b[3] + y


def _seen(b: Box, cx: float, cy: float, sx: int, sy: int) -> Box:
    """A box from a corner, with the open side of the corner toward higher x and y."""
    xs, ys = sorted((sx * (b[0] - cx), sx * (b[2] - cx))), sorted((sy * (b[1] - cy),
                                                                  sy * (b[3] - cy)))  # fmt: skip
    return xs[0], ys[0], xs[1], ys[1]


def _before(r: PlacedRack, solid: Sequence[Named], turn: float) -> tuple[int, Box]:
    """Which way a load points along a rack's front, and the floor before it: as wide as the rack,
    out to the row or the wall across from it, or to twice the load's diagonal."""
    a, b, c, d = _whole(r.box_mm)
    out = 2 * turn
    h, zone = {"south": (0, (a, d, c, d + out)), "north": (0, (a, b - out, c, b)),
               "east": (1, (c, b, c + out, d)),
               "west": (1, (a - out, b, a, d))}[r.facing]  # fmt: skip
    across = 1 - h
    ahead = r.facing in ("south", "east")
    middle = ((a + c) / 2, (b + d) / 2)[h]
    lo, hi = zone[across], zone[across + 2]
    for box, _ in solid:
        # what is as long as the rack is wide, or longer, ends the aisle; a column doesn't
        if box[h] < middle < box[h + 2] and box[h + 2] - box[h] >= zone[h + 2] - zone[h]:
            if ahead and box[across] >= lo:
                hi = min(hi, box[across])
            elif not ahead and box[across + 2] <= hi:
                lo = max(lo, box[across + 2])
    return h, (a, lo, c, hi) if h == 0 else (lo, b, hi, d)


def _across(solid: Sequence[Named], h: int, p: Point, q: Point
            ) -> Iterator[tuple[float, float, float, tuple[str, str]]]:  # fmt: skip
    """The clear width across a straight leg along x (``h`` 0) or y, at every place where what
    stands beside it changes: where, from where to where, and what is at both sides."""
    lo, hi = sorted((p[h], q[h]))
    y = p[1 - h]
    by = [(b, n) for b, n in solid if b[h] < hi and b[h + 2] > lo]
    marks = sorted({lo, hi, *(v for b, _ in by for v in (b[h], b[h + 2]) if lo < v < hi)})
    for u, v in pairwise(marks):
        at = (u + v) / 2
        here = [(b[1 - h], b[3 - h], n) for b, n in by if b[h] < at < b[h + 2]]
        below = max(((d, n) for _, d, n in here if d <= y + COINCIDENT_MM), default=(-FAR_MM, ""))
        above = min(((a, n) for a, _, n in here if a >= y - COINCIDENT_MM), default=(FAR_MM, ""))
        yield at, below[0], above[0], (below[1], above[1])


def _line(points: Iterable[Point]) -> tuple[Point, ...]:
    """A line's points, without the ones it goes straight through."""
    out: list[Point] = []
    for q in points:
        if out and q == out[-1]:
            continue
        if len(out) > 1 and (out[-2][0] == out[-1][0] == q[0] or out[-2][1] == out[-1][1] == q[1]):
            out.pop()
        out.append(q)
    return tuple(out)


class _Widest:
    """The widest way from the doors to each place, whatever fits there: what is too narrow, too
    low or too tight to turn on it is what stops a load."""

    def __init__(self, ways: _Ways, ends: Sequence[Point] = ()):
        self.ways, self.need = ways, ways.wide
        boxes = [b for b, _ in ways.solid]
        at = [*(w for *_, w in ways.doors), *ends]
        self.grid = g = Grid(ways.bounds, boxes, [p[0] for p in at], [p[1] for p in at])
        nx, ny = len(g.xs), len(g.ys)
        # how wide the open floor is at each cell, across x and across y
        self.high = [[0.0] * ny for _ in range(nx)]
        self.broad = [[0.0] * ny for _ in range(nx)]
        for i in range(nx - 1):
            for j0, j1 in _runs([g.cell[i][j] for j in range(ny - 1)]):
                for j in range(j0, j1):
                    self.high[i][j] = g.ys[j1] - g.ys[j0]
        for j in range(ny - 1):
            for i0, i1 in _runs([g.cell[i][j] for i in range(nx - 1)]):
                for i in range(i0, i1):
                    self.broad[i][j] = g.xs[i1] - g.xs[i0]
        starts = [(s, (0.0, 0.0)) for *_, w in ways.doors if (s := g.find(w))]
        self.found = search(starts, self._steps)

    def _clear(self, a: Spot, b: Spot) -> float:
        """The clear width across the piece of line from one spot to the next."""
        i, j = min(a, b)
        if a[1] == b[1]:
            return max(self.high[i][j], self.high[i][j - 1] if j else 0.0)
        return max(self.broad[i][j], self.broad[i - 1][j] if i else 0.0)

    def _steps(self, at: Spot, label: tuple[float, float]
               ) -> Iterator[tuple[Spot, tuple[float, float], None]]:  # fmt: skip
        for q, far, _ in self.grid.steps(at, label[1]):
            if clear := self._clear(at, q):
                yield q, (max(label[0], self.need - clear), far), None

    def why(self, r: PlacedRack) -> tuple[str, str, Point | None]:
        """What stops the load on the widest way to a rack: its kind, what it is, and where."""
        ways, g = self.ways, self.grid
        h, zone = _before(r, ways.solid, ways.turn)
        lines, places = (g.ys, g.xs) if h == 0 else (g.xs, g.ys)
        middle = (zone[h] + zone[h + 2]) / 2
        m = bisect_right(places, middle) - 1
        near = []
        for n in range(bisect_left(lines, zone[1 - h]), bisect_right(lines, zone[3 - h])):
            ends = ((m, n), (m + 1, n)) if h == 0 else ((n, m), (n, m + 1))
            if g.across[m][n] if h == 0 else g.along[n][m]:
                continue
            here = (middle, lines[n]) if h == 0 else (lines[n], middle)
            for spot in ends:
                if (label := self.found.labels.get(spot)) and (clear := self._clear(*ends)):
                    near.append((max(label[0], self.need - clear), label[1], here, spot))
        if not near:
            return "way", "there is no way there from its doors", None
        *_, here, spot = min(near)
        points = _line([*(g.at(s) for s in self.found.path(spot)), here])
        legs = []
        for p, q in pairwise(points):
            k = 0 if p[1] == q[1] else 1
            legs.append((k, p, q, min(_across(ways.solid, k, p, q), key=lambda c: c[2] - c[1])))
        for k, p, q, (at, lo, hi, between) in legs:
            if hi - lo < self.need:
                rows = {_row(x) for x in ways.layout.racks}
                name = min(between, key=lambda n: (n == "the wall", n in rows, n))
                return ("width", f"the way is {hi - lo:g} mm wide by {name}; the load "
                        f"needs {self.need:g} mm",
                        (at, p[1]) if k == 0 else (p[0], at))  # fmt: skip
            start, end = min(p, q), max(p, q)
            for box, what in ways.low:
                if boxes_overlap(box, (start[0] - 1, start[1] - 1, end[0] + 1, end[1] + 1)):
                    return ("height", f"{what}, and the load is {ways.load.height_mm:g} mm high",
                            ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))  # fmt: skip
        for (_, _, q, one), (k, _, s, two) in pairwise(legs):
            if self._gets(k, q, s):
                continue
            a, b = one[2] - one[1], two[2] - two[1]
            where = f"at ({q[0]:g}, {q[1]:g})"
            if ways.load.turns(a, b):  # by the widths, but something stands in the turn
                return "turn", f"the load can't make the turn {where}", q
            return ("turn", f"the load is {ways.long:g} mm long and can't turn between ways {a:g} "
                    f"and {b:g} mm wide {where}", q)  # fmt: skip
        return "turn", "the load can't make the turns on the way there", None

    def _gets(self, k: int, p: Point, q: Point) -> bool:
        """Whether the load gets to point along a leg of the way, somewhere on it."""
        lo, hi = sorted((p[k], q[k]))
        for h, i, j in self.ways.found.labels:
            if h == k:
                at = self.ways.grid[h].at((i, j))
                if lo <= at[k] <= hi and abs(at[1 - k] - p[1 - k]) <= self.need:
                    return True
        return False


def _runs(shut: Sequence[bool]) -> Iterator[tuple[int, int]]:
    """The stretches of a line that are open, from where to where."""
    start = None
    for n, x in enumerate((*shut, True)):
        if x and start is not None:
            yield start, n
            start = None
        elif not x and start is None:
            start = n
