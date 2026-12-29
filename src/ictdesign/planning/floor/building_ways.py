"""The ways through a building for something that has to move, from one door to another (#994).

``planning.floor.equipment`` finds a load's way inside a hall. This does the same for the rest of
the building: its rooms, corridors, doors and lifts, on every floor. ``planning.floor.way_in`` uses
it to bring equipment from the dock to the hall and to check the floors, ramps and lifts it passes.

It takes two steps. First the building is a network of rooms joined by their doors, and of floors
joined by their lifts. ``Building.ways`` lists the ways through it, the shortest first. Then
``Building.walk`` moves the load along one of them, with every other door shut and the same rules as
in a hall: it goes lengthwise, moves over to one side, and turns on the spot or round a corner where
that fits. When it doesn't get through, the widest way there says each place that is too narrow, too
low or too tight.

A room is what walls and shut doors close off, so an open office and the corridor beside it are one
room here, whatever the model calls them. A gap of 100 mm or less between two walls counts as
closed. Walls that aren't square to the building are taken in strips 100 mm wide.

>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> dock, hall = Space("other", "Dock", rect(0, 0, 6000, 5000)), rect(6200, 0, 9000, 5000)
>>> walls = [Keepout("West", rect(-200, 0, 200, 5000), "wall"),
...          Keepout("North", rect(-200, -200, 15_600, 200), "wall"),
...          Keepout("South", rect(-200, 5000, 15_600, 200), "wall"),
...          Keepout("Between", rect(6000, 0, 200, 5000), "wall")]
>>> doors = [Keepout("D1", rect(-200, 1000, 200, 2400), "door", 0, 3000),
...          Keepout("D2", rect(6000, 2000, 200, 1500), "door", 0, 2100)]
>>> floor = Floor("Level 1", rect(-200, -200, 15_600, 5400), walls + doors)
>>> plan = Layout(floor, [dock, Space("computer-room", "Hall", hall)])
>>> here = Building([BuildingFloor(plan)], "Hall")
>>> way = here.ways("D1", "D2").ways[0]
>>> way.doors
('D1', 'D2')
>>> got = here.walk(way, Load("Crate", 1300, 1000, 2400, 1500, side_mm=100))
>>> got[0].fits, got[0].length_mm
(True, 6800.0)
>>> [(p.name, c.what, c.value, c.limit) for p in got[0].places for c in p.checks if not c.ok]
[('D2', 'height', 2400, 2100)]
"""

from __future__ import annotations

import heapq
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import cached_property
from itertools import pairwise

from ...geometry.plan import (
    Box,
    Point,
    bounding_box,
    box_covered,
    boxes_overlap,
    clip_to_box,
    grow_box,
    inside,
    polygon_area,
)
from ...precision import COINCIDENT_MM
from ...spaces.floor import Keepout, Layout, Space
from .circulation import Grid
from .equipment import (
    Load,
    Named,
    Pose,
    Start,
    _across,
    _less,
    _line,
    _row,
    _Ways,
    _Widest,
)
from .rules import RuleError
from .walks import OPEN_KINDS, _merged, _whole

__all__ = ["Building", "BuildingFloor", "Check", "FloorWay", "Lift", "Place", "Ramp", "Way",
           "WayList", "corner_mm"]  # fmt: skip

GROW_MM = 50.0  # each wall is this much thicker when rooms are told apart, to close its gaps
STRIP_MM = 100.0  # how finely a wall that isn't square to the building is cut
REACH_MM = 650.0  # how far from a door its rooms may start: a thick wall, or a finish
SAMPLE_MM = 100.0  # how often the way is asked which room it is in
TRIED = 20_000  # how many ways through the doors are followed at most, in search of whole ones
_Piece = tuple[int, Point, Point]  # a straight piece of a way: which way the load points, from, to
Region = tuple[str, int]  # a room: "room" and a number, or "lift" and a number


@dataclass(frozen=True, slots=True)
class Lift:
    """A lift on one floor: where its shaft is (``box``), the clear size of its car and what it is
    rated for. What the model doesn't say is None."""

    name: str
    box: Box
    car_width_mm: float | None = None
    car_depth_mm: float | None = None
    car_height_mm: float | None = None
    rated_kg: float | None = None


@dataclass(frozen=True, slots=True)
class Ramp:
    """A ramp on one floor: where it is, how far it rises and over what length along the floor."""

    name: str
    box: Box
    rise_mm: float
    run_mm: float

    @property
    def slope_pct(self) -> float:
        return 100 * self.rise_mm / self.run_mm


@dataclass(frozen=True)
class BuildingFloor:
    """A floor of a building: its ``layout`` with the rooms, walls and doors, the ``lifts`` and
    ``ramps`` on it, and its ``stairs`` with their names. ``called`` is each room's long name, by
    its id in the model, and ``levels_mm`` how high above the floor's own level its floor is.
    ``ifc.ways`` reads them all from a building model."""

    layout: Layout
    lifts: tuple[Lift, ...] = ()
    ramps: tuple[Ramp, ...] = ()
    stairs: tuple[Named, ...] = ()
    called: Mapping[str, str] = field(default_factory=dict)
    levels_mm: Mapping[str, float] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.layout.floor.name

    def room_name(self, s: Space) -> str:
        """What people call a room: its long name, when the model has one.

        Parameters
        ----------
        s
            One of the layout's spaces.

        Returns
        -------
        str
            The name.
        """
        return self.called.get(s.source_id) or s.name

    def level_mm(self, s: Space) -> float:
        """How high a room's floor is above the floor's own level.

        Parameters
        ----------
        s
            One of the layout's spaces.

        Returns
        -------
        float
            The height; below zero for a room that is lower.
        """
        return self.levels_mm.get(s.source_id, s.floor_mm)


@dataclass(frozen=True, slots=True)
class Check:
    """Something a place has to allow: ``what`` it is, the load's own ``value`` and the ``limit`` it
    has to stay within. ``assumed`` is the name of the field its limit was taken from when nobody
    gave one. ``by`` is what sets the limit, such as a duct over a corridor."""

    what: str
    value: float
    limit: float
    unit: str = "mm"
    assumed: str = ""
    by: str = ""

    @property
    def ok(self) -> bool:
        return self.value <= self.limit + COINCIDENT_MM

    @property
    def lacks(self) -> float:
        """How much more the place would have to allow."""
        return max(self.value - self.limit, 0.0)


@dataclass(frozen=True, slots=True)
class Place:
    """A place on the way: its ``kind`` (``door``, ``room``, ``turn``, ``lift``, ``ramp``, ``step``
    or ``floor``), its ``name``, the floor it is on (``story``) and where, with what it was checked
    for. ``across`` is the line over its narrowest part. ``why`` says what is wrong when no one
    number does."""

    kind: str
    name: str
    story: str
    at: Point
    checks: tuple[Check, ...] = ()
    across: tuple[Point, Point] | None = None
    why: str = ""

    @property
    def failed(self) -> tuple[Check, ...]:
        """The checks it doesn't pass by a size or a rating that somebody gave."""
        return tuple(c for c in self.checks if not c.ok and not c.assumed)

    @property
    def doubtful(self) -> tuple[Check, ...]:
        """The checks it doesn't pass by a size or a rating that is only assumed."""
        return tuple(c for c in self.checks if not c.ok and c.assumed)

    @property
    def ok(self) -> bool:
        return not self.failed and not self.why


@dataclass(frozen=True, slots=True)
class FloorWay:
    """The part of a way on one floor: the ``points`` the middle of the load goes through, how long
    that is, and the ``places`` it passes in their order. ``fits`` says whether the load gets
    through once its doors are wide enough; when it doesn't, the points are the widest way there.
    ``rooms`` are the rooms it goes through, each with its name, where it is entered and the height
    of its floor."""

    story: str
    points: tuple[Point, ...]
    length_mm: float
    places: tuple[Place, ...]
    fits: bool
    rooms: tuple[tuple[str, Point, float], ...]
    ramps: tuple[Ramp, ...] = ()


@dataclass(frozen=True, slots=True)
class _Pass:
    """A door on the way: on which floor, its number there, and the room it leads into."""

    floor: int
    door: int
    into: Region


@dataclass(frozen=True, slots=True)
class Way:
    """A way through a building by its ``doors`` and ``lifts``, in their order. ``about_mm`` is its
    length from door to door, square to the building."""

    doors: tuple[str, ...]
    lifts: tuple[str, ...]
    about_mm: float
    _passes: tuple[_Pass, ...] = field(repr=False)
    _rooms: frozenset[Region] = field(repr=False)


@dataclass(frozen=True, slots=True)
class WayList:
    """The shortest ways between two doors, and whether there are ``more``."""

    ways: tuple[Way, ...]
    more: bool


@dataclass(frozen=True, slots=True)
class _Opening:
    """A door as a hole through its wall. ``h`` is the way through it: 0 along x, 1 along y."""

    door: Keepout
    box: Box
    h: int

    @property
    def middle(self) -> Point:
        a, b, c, d = self.box
        return (a + c) / 2, (b + d) / 2

    @property
    def width_mm(self) -> float:
        return self.box[3 - self.h] - self.box[1 - self.h]

    def face(self, sign: int) -> Point:
        """The middle of its opening on one side of the wall."""
        x, y = self.middle
        at = self.box[self.h + (2 if sign > 0 else 0)]
        return (at, y) if self.h == 0 else (x, at)


def corner_mm(load: Load, from_mm: float) -> float:
    """How wide a way must be for a load to turn into it.

    Parameters
    ----------
    load
        The load.
    from_mm
        The clear width of the way it comes from.

    Returns
    -------
    float
        The least clear width, to the next whole millimeter, or infinity when the way it comes from
        is itself too narrow.

    >>> crate = Load("Crate", 2000, 1000, 2200, 900, side_mm=0)
    >>> corner_mm(crate, 1500), corner_mm(crate, 1700)
    (1334, 1178)
    """
    if from_mm < load.way_mm:
        return math.inf
    lo, hi = math.floor(load.way_mm) - 1, math.ceil(load.length_mm + load.way_mm) + 1
    while hi - lo > 1:
        middle = (lo + hi) // 2
        lo, hi = (lo, middle) if load.turns(from_mm, middle) else (middle, hi)
    return hi


def _boxes(outline: Sequence[Point]) -> list[Box]:
    """What stands on an outline, as boxes: whole, cut at its corners, or in strips when a side
    isn't square to the building."""
    whole = bounding_box(outline)
    wide, deep = whole[2] - whole[0], whole[3] - whole[1]
    if len(outline) == 4 and wide * deep - polygon_area(outline) < COINCIDENT_MM * (wide + deep):
        return [whole]
    sides = [*pairwise(outline), (outline[-1], outline[0])]
    if all(min(abs(p[0] - q[0]), abs(p[1] - q[1])) <= 1 for p, q in sides):
        xs, ys = (sorted({p[k] for p in outline}) for k in (0, 1))
        cells = [(a, b, c, d) for a, c in pairwise(xs) for b, d in pairwise(ys)
                 if inside(((a + c) / 2, (b + d) / 2), outline)]  # fmt: skip
        return _merged(iter(cells))
    k = 0 if whole[2] - whole[0] >= whole[3] - whole[1] else 1
    out = []
    n = math.ceil((whole[k + 2] - whole[k]) / STRIP_MM)
    for i in range(n):
        a = whole[k] + i * STRIP_MM
        z = min(a + STRIP_MM, whole[k + 2])
        strip = (a, whole[1], z, whole[3]) if k == 0 else (whole[0], a, whole[2], z)
        if len(part := clip_to_box(outline, strip)) > 2:
            out.append(bounding_box(part))
    return out


def _is(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(name, p) for p in patterns)


class _Story:
    """One floor: what stands on it, its doors, and the rooms they join."""

    def __init__(self, floor: BuildingFloor, hall: Space | None, avoid: Collection[str],
                 shut: Collection[str], lifts: Mapping[str, int]):  # fmt: skip
        self.floor, self.hall = floor, hall
        layout = floor.layout
        keepouts = [k for k in layout.floor.keepouts if k.on_floor]
        self.lifts = floor.lifts
        self.walls: list[Named] = [(b, k.name) for k in keepouts if k.kind == "wall"
                                   for b in _boxes(k.outline)]  # fmt: skip
        self.things: list[Named] = [
            (bounding_box(k.outline), k.name) for k in keepouts
            if k.kind not in (*OPEN_KINDS, "wall") and not self._is_lift(k)]  # fmt: skip
        rows: dict[str, list[Box]] = defaultdict(list)
        for r in layout.racks:
            rows[_row(r)].append(_whole(r.box_mm))
        self.things += [(b, name) for name, boxes in rows.items() for b in _merged(iter(boxes))]
        self.things += floor.stairs
        self.closed: list[Named] = []  # rooms nothing goes through
        for s in layout.spaces:
            name = floor.room_name(s)
            other = s.kind == "computer-room" and s.parent is None
            if s is not hall and (other or _is(name, avoid) or _is(s.name, avoid)):
                self.closed += [(b, name) for b in _boxes(s.outline)]
        self.openings = [self._opening(k) for k in keepouts if k.kind == "door"]
        self.shut = [_is(o.door.name, shut) for o in self.openings]
        self.number = lifts
        self._tell_apart()

    def _is_lift(self, k: Keepout) -> bool:
        x, y = _middle(bounding_box(k.outline))
        return k.kind == "shaft" and any(_holds(e.box, (x, y)) for e in self.lifts)

    def _opening(self, k: Keepout) -> _Opening:
        """A door's hole, right through the wall it stands in."""
        box = bounding_box(k.outline)
        near = [w for w, _ in self.walls if boxes_overlap(w, box)]
        h = 0 if box[2] - box[0] <= box[3] - box[1] else 1
        if near:

            def shared(w: Box) -> float:
                return (min(w[2], box[2]) - max(w[0], box[0])) * (
                    min(w[3], box[3]) - max(w[1], box[1]))  # fmt: skip

            w = max(near, key=shared)
            wide, deep = w[2] - w[0], w[3] - w[1]
            if max(wide, deep) > 1.5 * min(wide, deep):
                h = 0 if wide < deep else 1
            across = [b for b in near if b[h + 2] - b[h] <= 1.5 * (w[h + 2] - w[h])]
            lo = min(box[h], *(b[h] for b in across))
            hi = max(box[h + 2], *(b[h + 2] for b in across))
            box = (lo, box[1], hi, box[3]) if h == 0 else (box[0], lo, box[2], hi)
        return _Opening(k, box, h)

    def _tell_apart(self) -> None:
        """Numbers every room: the open cells that no wall or shut door lies between."""
        solid = [grow_box(b, GROW_MM) for b, _ in self.walls]
        solid += [grow_box(o.box, GROW_MM) for o in self.openings]
        solid += [b for b, _ in self.closed]
        for e in self.lifts:  # its shaft, also where the model draws no walls round it
            a, b, c, d = e.box
            solid += [(a, b, a + 10, d), (c - 10, b, c, d), (a, b, c, b + 10), (a, d - 10, c, d)]
        if self.hall:
            solid += _boxes(self.hall.outline)
        every = [bounding_box(self.floor.layout.floor.outline), *solid]
        x0, y0 = min(b[0] for b in every) - 1000, min(b[1] for b in every) - 1000
        x1, y1 = max(b[2] for b in every) + 1000, max(b[3] for b in every) + 1000
        self.grid = g = Grid((x0, y0, x1, y1), solid)
        nx, ny = len(g.xs) - 1, len(g.ys) - 1
        self.room = room = [[0] * ny for _ in range(nx)]
        self.spans: dict[int, Box] = {}
        n = 0
        for i0 in range(nx):
            for j0 in range(ny):
                if room[i0][j0] or g.cell[i0][j0]:
                    continue
                n += 1
                room[i0][j0] = n
                queue, boxes = deque([(i0, j0)]), []
                while queue:
                    i, j = queue.popleft()
                    boxes.append((g.xs[i], g.ys[j], g.xs[i + 1], g.ys[j + 1]))
                    for u, v in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                        if 0 <= u < nx and 0 <= v < ny and not room[u][v] and not g.cell[u][v]:
                            room[u][v] = n
                            queue.append((u, v))
                self.spans[n] = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                 max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip
        self.of_lift = {self._number(_middle(e.box)): self.number[e.name] for e in self.lifts}

    def _number(self, at: Point) -> int:
        i, j = bisect_right(self.grid.xs, at[0]) - 1, bisect_right(self.grid.ys, at[1]) - 1
        return self.room[i][j] if 0 <= i < len(self.room) and 0 <= j < len(self.room[0]) else 0

    def region(self, floor: int, o: _Opening, sign: int) -> Region | None:
        """The room on one side of a door."""
        x, y = o.face(sign)
        step = GROW_MM + 5
        while step < REACH_MM:
            at = (x + sign * step, y) if o.h == 0 else (x, y + sign * step)
            if any(_holds(b, at) for b, _ in self.closed):
                return None
            if n := self._number(at):
                if n in self.of_lift:
                    return "lift", self.of_lift[n]
                return "room", floor * 1_000_000 + n
            step += 50
        return None

    def into_hall(self, o: _Opening) -> int:
        """Which side of a door the hall is on: 1 or -1, or 0 when neither is."""
        assert self.hall
        for sign in (1, -1):
            x, y = o.face(sign)
            for step in (10.0, 200.0, 400.0):
                at = (x + sign * step, y) if o.h == 0 else (x, y + sign * step)
                if inside(at, self.hall.outline):
                    return sign
        return 0

    def by(self, box: Box, rooms: Collection[int]) -> bool:
        """Whether a box touches one of the rooms."""
        a, b, c, d = grow_box(box, GROW_MM + 1)
        if not any(boxes_overlap((a, b, c, d), self.spans[n]) for n in rooms):
            return False
        g = self.grid
        i0, i1 = max(bisect_right(g.xs, a) - 1, 0), min(bisect_left(g.xs, c), len(self.room))
        j0, j1 = max(bisect_right(g.ys, b) - 1, 0), min(bisect_left(g.ys, d), len(self.room[0]))
        return any(n in rooms for i in range(i0, i1) for n in self.room[i][j0:j1])

    def space_at(self, at: Point) -> Space | None:
        """The smallest space a point is in."""
        here = [s for s, b in self._spaces if _holds(b, at) and inside(at, s.outline)]
        return min(here, key=lambda s: s.area_m2, default=None)

    @cached_property
    def _spaces(self) -> list[tuple[Space, Box]]:
        return [(s, bounding_box(s.outline)) for s in self.floor.layout.spaces]

    @cached_property
    def over(self) -> list[tuple[Box, float, str]]:
        """All that hangs over the floor: where, how high, and what."""
        layout = self.floor.layout
        out = [(box, w.elevation_mm, w.name) for w in layout.pathways if w.kind == "overhead"
               for box in w.boxes()]  # fmt: skip
        out += [(bounding_box(k.outline), k.z_min_mm, k.name) for k in layout.floor.keepouts
                if not k.on_floor and k.z_min_mm > 0]  # fmt: skip
        return out

    def ceiling_mm(self, s: Space | None) -> float:
        """The clear height of a room, from its own floor."""
        top = self.floor.layout.floor.ceiling_mm
        if s is None:
            return top
        return (top if s.ceiling_mm is None else s.ceiling_mm) - self.floor.level_mm(s)


def _middle(b: Box) -> Point:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _holds(b: Box, p: Point) -> bool:
    return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


class Building:
    """The floors of a building, with the ways through it to one of its halls.

    Parameters
    ----------
    floors
        The floors. A lift joins those where a shaft stands at the same place.
    hall
        The hall the ways lead to: its space, or its name or id in the model.
    avoid
        Rooms nothing goes through, by name; ``*`` stands for any letters. Other data halls are
        among them already.
    shut
        Doors that stay shut, by name.

    Raises
    ------
    RuleError
        The building has no such hall, or more than one.
    """

    def __init__(self, floors: Sequence[BuildingFloor], hall: str, *, avoid: Collection[str] = (),
                 shut: Collection[str] = ()):  # fmt: skip
        found = [(n, s) for n, f in enumerate(floors) for s in f.layout.spaces
                 if hall in (s.name, s.source_id, f.room_name(s))]  # fmt: skip
        if len(found) != 1:
            many = "no room" if not found else f"{len(found)} rooms"
            raise RuleError(f"The building has {many} called {hall}.")
        self.hall_floor, self.hall = found[0]
        self.floors = tuple(floors)
        self.lifts = self._same_lifts()
        number = [{e.name: n for n, by in enumerate(self.lifts) for e in [by.get(f)] if e}
                  for f in range(len(floors))]  # fmt: skip
        self._stories = [_Story(f, self.hall if n == self.hall_floor else None, avoid, shut,
                                number[n]) for n, f in enumerate(floors)]  # fmt: skip

    def _same_lifts(self) -> list[dict[int, Lift]]:
        """Each lift by the number of every floor it stops at."""
        out: list[dict[int, Lift]] = []
        for n, f in enumerate(self.floors):
            for e in f.lifts:
                same = next((by for by in out if n not in by and any(
                    _holds(o.box, _middle(e.box)) for o in by.values())), None)  # fmt: skip
                if same is None:
                    out.append({n: e})
                else:
                    same[n] = e
        return out

    def doors(self) -> list[tuple[int, Keepout]]:
        """Every door, with the number of its floor.

        Returns
        -------
        list[tuple[int, Keepout]]
            The doors, floor by floor.
        """
        return [(n, o.door) for n, s in enumerate(self._stories) for o in s.openings]

    def _hall_doors(self, name: str) -> list[tuple[int, int, int]]:
        story = self._stories[self.hall_floor]
        return [
            (self.hall_floor, n, side)
            for n, o in enumerate(story.openings)
            if name in (o.door.name, o.door.source_id) and (side := story.into_hall(o))
        ]

    def ways(self, start: str, end: str, *, most: int = 12,
             keep: Collection[str] | None = None) -> WayList:  # fmt: skip
        """The shortest ways from a door into the building to one of the hall's.

        Parameters
        ----------
        start
            The door that things come in by, such as the dock's, by name or id.
        end
            The hall's door, by name or id.
        most
            How many ways to list.
        keep
            The doors and lifts a way may use, by name; any when left out.

        Returns
        -------
        WayList
            The ways, the shortest first. A way passes no room twice.

        Raises
        ------
        RuleError
            The building has no such door, or the hall has no such door.
        """
        begins = [(f, n) for f, s in enumerate(self._stories) for n, o in enumerate(s.openings)
                  if start in (o.door.name, o.door.source_id)]  # fmt: skip
        if not begins:
            raise RuleError(f"The building has no door called {start}.")
        targets = self._hall_doors(end)
        if not targets:
            raise RuleError(f"{self._name(self.hall)} has no door called {end}.")
        tf, tn, side = targets[0]
        out: list[Way] = []

        def open_(f: int, n: int) -> bool:
            s = self._stories[f]
            return not s.shut[n] and (keep is None or s.openings[n].door.name in keep)

        if not open_(tf, tn):
            return WayList((), False)
        goal = self._stories[tf].region(tf, self._stories[tf].openings[tn], -side)
        rooms: dict[Region, list[tuple[int, int, Region]]] = defaultdict(list)
        for f, s in enumerate(self._stories):
            for n, o in enumerate(s.openings):
                if not open_(f, n) or (f, n) == (tf, tn):
                    continue
                a, b = s.region(f, o, -1), s.region(f, o, 1)
                if a and b and a != b:
                    rooms[a].append((f, n, b))
                    rooms[b].append((f, n, a))
        left = self._left(rooms, goal, (tf, tn))
        heap: list[tuple[float, int, float, tuple[_Pass, ...], frozenset[Region]]] = []
        count = 0
        for f, n in begins:
            if not open_(f, n):
                continue
            s = self._stories[f]
            into = s.region(f, s.openings[n], self._inward(f, n))
            if into and (f, n, into) in left:
                heapq.heappush(heap, (left[f, n, into], count, 0.0, (_Pass(f, n, into),),
                                      frozenset({into})))  # fmt: skip
                count += 1
        tried = 0
        while heap and len(out) <= most and tried < TRIED:
            _, _, far, passes, seen = heapq.heappop(heap)
            tried += 1
            at = passes[-1]
            if (at.floor, at.door) == (tf, tn):
                out.append(self._way(passes, far, seen))
                continue
            after = [(f, n, r) for f, n, r in rooms[at.into] if r not in seen]
            if at.into == goal:
                after.append((tf, tn, ("hall", 0)))
            for f, n, r in after:
                if (at.into[0] == "lift" and f == at.floor) or (f, n, r) not in left:
                    continue
                more = far + self._apart((at.floor, at.door), (f, n))
                count += 1
                heapq.heappush(heap, (more + left[f, n, r], count, more, (*passes, _Pass(f, n, r)),
                                      seen | {r}))  # fmt: skip
        return WayList(tuple(out[:most]), len(out) > most or tried >= TRIED)

    def _apart(self, a: tuple[int, int], b: tuple[int, int]) -> float:
        """How far one door is from another on its floor; nothing in a lift."""
        if a[0] != b[0]:
            return 0.0
        p, q = (self._stories[f].openings[n].middle for f, n in (a, b))
        return abs(p[0] - q[0]) + abs(p[1] - q[1])

    def _left(self, rooms: Mapping[Region, list[tuple[int, int, Region]]], goal: Region | None,
              end: tuple[int, int]) -> dict[tuple[int, int, Region], float]:  # fmt: skip
        """How far it is at least from every door, by the room it leads into, to the last one."""
        last = (*end, ("hall", 0))
        found = {last: 0.0}
        into: dict[Region, list[tuple[int, int]]] = defaultdict(list)  # the doors into each room
        for out in rooms.values():
            for f, n, r in out:
                into[r].append((f, n))
        for f, s in enumerate(self._stories):  # and those from outside
            for n, o in enumerate(s.openings):
                for side in (1, -1):
                    beyond = s.region(f, o, side)
                    if beyond and (f, n) not in into[beyond]:
                        into[beyond].append((f, n))
        # the rooms each door leads out of: one it shares with the next door
        heap: list[tuple[float, int, int, Region]] = [(0.0, *last)]
        while heap:
            far, f, n, r = heapq.heappop(heap)
            if far > found[f, n, r]:
                continue
            if (f, n, r) == last:
                sides = [goal] if goal else []
            else:
                s = self._stories[f]
                both = [s.region(f, s.openings[n], side) for side in (1, -1)]
                sides = [x for x in both if x and x != r]
            for x in sides:
                for g, m in into[x]:
                    if (g, m) == (f, n):
                        continue
                    more = far + self._apart((g, m), (f, n))
                    if more < found.get((g, m, x), math.inf):
                        found[g, m, x] = more
                        heapq.heappush(heap, (more, g, m, x))
        return found

    def _inward(self, f: int, n: int) -> int:
        """Which side of an outside door the building is on."""
        s = self._stories[f]
        o = s.openings[n]

        def indoors(side: int) -> bool:
            x, y = o.face(side)
            return any(s.space_at((x + side * d, y) if o.h == 0 else (x, y + side * d))
                       for d in (60.0, 300.0, 600.0))  # fmt: skip

        there = [side for side in (1, -1) if indoors(side)]
        if len(there) == 1:
            return there[0]
        a, b, c, d = bounding_box(s.floor.layout.floor.outline)
        return 1 if o.middle[o.h] < ((a + c) / 2, (b + d) / 2)[o.h] else -1

    def _name(self, s: Space) -> str:
        return self.floors[self.hall_floor].room_name(s)

    def _way(self, passes: tuple[_Pass, ...], far: float, seen: frozenset[Region]) -> Way:
        doors = tuple(self._stories[p.floor].openings[p.door].door.name for p in passes)
        lifts = tuple(self.lift_of(p.into[1], p.floor).name for p in passes if p.into[0] == "lift")
        return Way(doors, lifts, round(far, 1), passes, seen)

    def lift_of(self, n: int, floor: int) -> Lift:
        """A lift on one of its floors.

        Parameters
        ----------
        n
            Its number.
        floor
            The number of the floor.

        Returns
        -------
        Lift
            The lift.
        """
        return self.lifts[n][floor]

    def rides(self, way: Way) -> list[tuple[Lift, str, str, Point]]:
        """The lifts of a way.

        Parameters
        ----------
        way
            One of the building's ways.

        Returns
        -------
        list[tuple[Lift, str, str, Point]]
            Each lift, the floors it goes between, and where it is.
        """
        out = []
        for p, q in pairwise(way._passes):
            if p.into[0] == "lift":
                e = self.lift_of(p.into[1], p.floor)
                other = self.lift_of(p.into[1], q.floor)
                known = {
                    k: getattr(e, k) if getattr(e, k) is not None else getattr(other, k)
                    for k in ("car_width_mm", "car_depth_mm", "car_height_mm", "rated_kg")
                }
                out.append((replace(e, **known), self.floors[p.floor].name,
                            self.floors[q.floor].name, _middle(e.box)))  # fmt: skip
        return out

    def walk(self, way: Way, load: Load, sizes: Mapping[str, tuple[float | None, float | None]]
             | None = None, door_height_mm: float | None = None) -> list[FloorWay]:  # fmt: skip
        """Moves a load along a way.

        Parameters
        ----------
        way
            One of the building's ways.
        load
            What has to move.
        sizes
            The clear width and height of a door, by name, where the model is wrong or says nothing.
        door_height_mm
            The clear height of a door nobody gives one for.

        Returns
        -------
        list[FloorWay]
            The part of the way on each floor, in order.
        """
        legs: list[list[_Pass]] = [[]]
        for p in way._passes:
            legs[-1].append(p)
            if p.into[0] == "lift":
                legs.append([])
        return [self._leg(leg, load, sizes or {}, door_height_mm) for leg in legs]

    def _leg(self, leg: Sequence[_Pass], load: Load,
             sizes: Mapping[str, tuple[float | None, float | None]],
             door_height_mm: float | None) -> FloorWay:  # fmt: skip
        s, f = self._stories[leg[0].floor], leg[0].floor
        doors = [s.openings[p.door] for p in leg]
        rooms = {p.into[1] % 1_000_000 for p in leg if p.into[0] == "room"}
        toward = []
        for p, o in zip(leg, doors, strict=True):
            if p.into[0] == "hall":
                toward.append(s.into_hall(o))
            else:
                toward.append(1 if s.region(f, o, 1) == p.into else -1)
        return _Leg(s, load, doors, toward, rooms, sizes, door_height_mm).way()


class _Leg(_Ways):
    """The floor a load can stand on between the doors of one floor's part of a way."""

    def __init__(self, story: _Story, load: Load, doors: Sequence[_Opening], toward: Sequence[int],
                 rooms: set[int], sizes: Mapping[str, tuple[float | None, float | None]],
                 door_height_mm: float | None):  # fmt: skip
        self.story, self.load, self.layout = story, load, story.floor.layout
        self.used, self.toward, self.rooms = doors, toward, rooms
        self.sizes, self.door_height_mm = sizes, door_height_mm
        # Each door it uses counts as wide enough, so that what else is in the way shows too.
        self.holes = [self._wide(o) for o in doors]
        first, last = self.holes[0], self.holes[-1]
        deep = load.turn_mm + 1  # far enough to turn into a door
        ends = [self._beyond(first, -toward[0], deep), self._beyond(last, toward[-1], deep)]
        solid = [(b, n) for b, n in (*story.walls, *story.closed) if story.by(b, rooms)]
        walls = [b for b, _ in story.walls]
        ours = {id(o.door) for o in doors}
        solid += [(o.box, o.door.name) for o in story.openings
                  if id(o.door) not in ours and story.by(o.box, rooms)
                  and not box_covered(o.box, walls)]  # fmt: skip
        solid += [(e.box, e.name) for e in story.lifts if story.by(e.box, rooms)]
        if story.hall:
            solid += [(b, story.floor.room_name(story.hall)) for b in _boxes(story.hall.outline)
                      if story.by(b, rooms)]  # fmt: skip
        solid += [(b, n) for b, n in story.things if story.by(b, rooms)]
        for hole in (*(o.box for o in self.holes), *ends):
            solid = _less(solid, hole)
        for (a, b, c, d), o in zip(ends, (first, last), strict=True):
            walls = [(a, b - 10, c, b), (a, d, c, d + 10), (a - 10, b, a, d), (c, b, c + 10, d)]
            # shut on the three sides that aren't the door
            solid += [(w, o.door.name) for w in walls if not boxes_overlap(w, grow_box(o.box, -1))]
        high = load.height_mm
        low = [(b, f"{n} hangs at {z:g} mm") for b, z, n in story.over
               if z < high and story.by(b, rooms)]  # fmt: skip
        low += [(b, f"the ceiling of {story.floor.room_name(s)} is {top:g} mm high")
                for s in self.layout.spaces if s is not story.hall
                and (top := story.ceiling_mm(s)) < high
                for b in _boxes(s.outline) if story.by(b, rooms)]  # fmt: skip
        if self.layout.floor.ceiling_mm < high and not low:
            low = [(story.spans[n], f"the ceiling is {self.layout.floor.ceiling_mm:g} mm high")
                   for n in rooms]  # fmt: skip
        for hole in (*(o.box for o in self.holes), *ends):
            low = _less(low, hole)
        spans = [story.spans[n] for n in rooms] + ends
        bounds = (min(b[0] for b in spans), min(b[1] for b in spans),
                  max(b[2] for b in spans), max(b[3] for b in spans))  # fmt: skip
        wall = first.face(-toward[0])
        back = toward[0] * load.length_mm / 2
        start = (wall[0] - back, wall[1]) if first.h == 0 else (wall[0], wall[1] - back)
        begin: Start = (first.door.name, first.h, start, wall)
        self.end = last.face(toward[-1])
        self._net(solid, low, bounds, [begin], [self.end])

    def _size(self, o: _Opening) -> tuple[float, float, str]:
        """A door's clear width and height, and the field they come from when they are assumed."""
        wide, high = self.sizes.get(o.door.name, (None, None))
        high = high if high is not None else o.door.z_max_mm
        said = ""
        if high is None:
            high, said = self.door_height_mm, "door_height_mm"
        return wide or o.width_mm, high if high is not None else math.inf, said

    def _wide(self, o: _Opening) -> _Opening:
        wide = max(self._size(o)[0], self.load.way_mm)
        a, b, c, d = o.box
        x, y = o.middle
        box = (a, y - wide / 2, c, y + wide / 2) if o.h == 0 else (x - wide / 2, b, x + wide / 2, d)
        return replace(o, box=box)

    @staticmethod
    def _beyond(o: _Opening, side: int, deep: float) -> Box:
        a, b, c, d = o.box
        if o.h == 0:
            return (c, b, c + deep, d) if side > 0 else (a - deep, b, a, d)
        return (a, d, c, d + deep) if side > 0 else (a, b - deep, c, b)

    def _arrives(self) -> tuple[float, Pose, Point] | None:
        """How far it is to the far side of the last door, and where in it the load ends up."""
        o, k = self.holes[-1], self.holes[-1].h
        lo, hi = o.box[1 - k] + self.wide / 2, o.box[3 - k] - self.wide / 2
        g = self.grid[k]
        lines, places = (g.xs, g.ys) if k == 0 else (g.ys, g.xs)
        at, best = bisect_left(lines, self.end[k]), None
        for n in range(bisect_left(places, lo - COINCIDENT_MM), len(places)):
            if places[n] > hi + COINCIDENT_MM:
                break
            pose = (k, at, n) if k == 0 else (k, n, at)
            if label := self.found.labels.get(pose):
                got = (label[0], abs(places[n] - self.end[1 - k]), label[1], pose)
                best = got if best is None else min(best, got)
        return best and (best[2], best[3], self.grid[k].at(best[3][1:]))

    def way(self) -> FloorWay:
        """The best way through, or the widest one with all that is in the way on it."""
        doors = [self._door(o) for o in self.used]
        if got := self._arrives():
            far = got[0]
            straight, points = self._moves(got)
            places = self._rooms(straight, fits=True) + self._turns(straight, fits=True)
        elif self.low and (got := (flat := self._flat())._arrives()):
            far = got[0]  # only something overhead stops it
            straight, points = flat._moves(got)
            places = self._rooms(straight, fits=True) + self._turns(straight, fits=True)
            got = None
        else:
            straight, far = self._widest()
            points = _line([straight[0][1], *(q for _, _, q in straight)])
            places = self._rooms(straight, fits=False) + self._turns(straight, fits=False)
            points, far = self._drawn(places) or (points, far)
            if all(p.ok for p in places):
                x, y = points[len(points) // 2]
                places.append(Place("turn", self._called((x, y)), self.story.floor.name, (x, y),
                                    why=f"{self.load.name} can't make the turns here"))  # fmt: skip
        along = _Along(points)
        places = sorted([*doors, *places], key=lambda p: along.at(p.at))
        steps = list(self._entered(points))
        ramps = tuple(r for r in self.story.floor.ramps
                      if any(_holds(r.box, at) for _, at, _ in self._samples(points)))  # fmt: skip
        fits, name = got is not None, self.story.floor.name
        return FloorWay(name, points, round(far, 1), tuple(places), fits, tuple(steps), ramps)

    def _flat(self) -> _Leg:
        """The same for a load that goes under everything."""
        return _Leg(self.story, replace(self.load, height_mm=1), self.used, self.toward, self.rooms,
                    self.sizes, self.door_height_mm)  # fmt: skip

    def _moves(self, got: tuple[float, Pose, Point]) -> tuple[list[_Piece], tuple[Point, ...]]:
        """The straight pieces of the way to where the load ends up, and its line."""
        _, wall, legs = self._legs(got[2], got[1])
        legs = self._straighter(legs)
        straight = [(h, p, q) for (_, p), (h, q) in pairwise(legs) if p != q
                    and p[1 - h] == q[1 - h]]  # fmt: skip
        return straight, _line([wall, *(p for _, p in legs[1:])])

    def _straighter(self, legs: list[tuple[int, Point]]) -> list[tuple[int, Point]]:
        """The same way with its small moves to one side made at once, where the floor is open."""
        out, n = legs[:1], 1
        while n < len(legs):
            h, m = legs[n][0], n
            while m + 1 < len(legs) and legs[m + 1][0] == h:
                m += 1
            p, q = out[-1][1], legs[m][1]
            run = [p, *(x for _, x in legs[n : m + 1])]
            over = [a[h] for a, b in pairwise(run) if a[1 - h] != b[1 - h]]
            onward = all(sorted(x) in (x, x[::-1]) for x in ([a[k] for a in run] for k in (0, 1)))
            for at in dict.fromkeys(over) if len(over) > 1 and onward else ():
                a, b = ((at, p[1]), (at, q[1])) if h == 0 else ((p[0], at), (q[0], at))
                if self._free(h, p, a) and self._free(None, a, b) and self._free(h, b, q):
                    out += [(h, x) for x in (a, b, q)]
                    break
            else:
                out += legs[n : m + 1]
            n = m + 1
        return out

    def _free(self, h: int | None, p: Point, q: Point) -> bool:
        """Whether nothing is in the way from one place to another: of the load as it points, or of
        one that turns as it goes when ``h`` is None."""
        half = [self.turn / 2] * 2 if h is None else [self.wide / 2] * 2
        if h is not None:
            half[h] = self.long / 2
        box = (min(p[0], q[0]) - half[0], min(p[1], q[1]) - half[1],
               max(p[0], q[0]) + half[0], max(p[1], q[1]) + half[1])  # fmt: skip
        return not any(boxes_overlap(b, box) for b, _ in (*self.solid, *self.low))

    def _widest(self) -> tuple[list[_Piece], float]:
        """The widest way through, whatever fits there."""
        found = _Widest(self, [self.end])
        spot = found.grid.find(self.end)
        if spot is None or spot not in found.found.labels:
            raise RuleError(f"{self.used[-1].door.name} can't be reached from "
                            f"{self.used[0].door.name}: something stands before it.")  # fmt: skip
        points = _line([found.grid.at(s) for s in found.found.path(spot)])
        far = found.found.labels[spot][1]
        return [(0 if p[1] == q[1] else 1, p, q) for p, q in pairwise(points)], far

    def _drawn(self, places: Sequence[Place]) -> tuple[tuple[Point, ...], float] | None:
        """The way something smaller takes, which keeps off the walls more than the widest does."""
        widths = [c.limit for p in places for c in p.checks if c.what in ("width", "turn")]
        side = 0.7 * min([self.load.width_mm, *widths])
        if side < 100 or self.load.height_mm <= 1:
            return None
        small = replace(self.load, length_mm=side, width_mm=side, height_mm=1, side_mm=0)
        way = _Leg(self.story, small, self.used, self.toward, self.rooms, self.sizes,
                   self.door_height_mm).way()  # fmt: skip
        return (way.points, way.length_mm) if way.fits else None

    def _called(self, at: Point) -> str:
        s = self.story.space_at(at)
        return self.story.floor.room_name(s) if s else self.story.floor.name

    def _hole_at(self, at: Point) -> bool:
        return any(_holds(grow_box(o.box, 1), at) for o in self.holes)

    def _door(self, o: _Opening) -> Place:
        wide, high, said = self._size(o)
        checks = [Check("width", self.load.way_mm, wide)]
        if high < math.inf:
            checks.append(Check("height", self.load.height_mm, high, assumed=said))
        x, y = o.middle
        half = wide / 2
        ends = ((x, y - half), (x, y + half)) if o.h == 0 else ((x - half, y), (x + half, y))
        return Place("door", o.door.name, self.story.floor.name, o.middle, tuple(checks), ends)

    def _rooms(self, straight: Sequence[_Piece], fits: bool) -> list[Place]:
        """Each room it passes, with its narrowest and its lowest place on the way."""
        narrow: dict[str, tuple[float, Point, tuple[Point, Point], str]] = {}
        lowest: dict[str, tuple[float, Point, str]] = {}
        for h, p, q in straight:
            for at, lo, hi, between in _across(self.solid, h, p, q):
                here = (at, p[1]) if h == 0 else (p[0], at)
                if self._hole_at(here) or self._ends(here):
                    continue
                wide = hi - lo
                lo, hi = self._inside(here, h, lo, hi)
                ends = ((at, lo), (at, hi)) if h == 0 else ((lo, at), (hi, at))
                name = self._called(here)
                if name not in narrow or hi - lo < narrow[name][0]:
                    by = " and ".join(sorted({*between} - {""})) if hi - lo == wide else ""
                    narrow[name] = hi - lo, here, ends, by
            half = self.wide / 2 if fits else 1.0
            a, b, c, d = min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])
            swath = (a, b - half, c, d + half) if h == 0 else (a - half, b, c + half, d)
            for box, z, what in self.story.over:
                if boxes_overlap(box, swath):
                    here = (min(max((box[0] + box[2]) / 2, a), c),
                            min(max((box[1] + box[3]) / 2, b), d))  # fmt: skip
                    name = self._called(here)
                    if not self._ends(here) and (name not in lowest or z < lowest[name][0]):
                        lowest[name] = z, here, what
        points = _line([straight[0][1], *(q for _, _, q in straight)])
        for name, spot, _ in self._entered(points):
            top = self.story.ceiling_mm(self.story.space_at(spot))
            if name not in lowest or top < lowest[name][0]:
                lowest[name] = top, spot, "the ceiling"
        out = []
        for name, (wide, here, ends, by) in narrow.items():
            checks = [Check("width", self.wide, wide, by=by)]
            if name in lowest:
                high, _, what = lowest[name]
                checks.append(Check("height", self.load.height_mm, high, by=what))
            out.append(Place("room", name, self.story.floor.name, here, tuple(checks), ends))
        for name, (high, here, what) in lowest.items():
            if name not in narrow and high < self.load.height_mm:
                out.append(
                    Place(
                        "room",
                        name,
                        self.story.floor.name,
                        here,
                        (Check("height", self.load.height_mm, high, by=what),),
                    )
                )
        return out

    def _inside(self, at: Point, h: int, lo: float, hi: float) -> tuple[float, float]:
        """A clear width without what lies past the room, such as the corridor it opens into."""
        s = self.story.space_at(at)
        if s is None:
            return lo, hi
        box = bounding_box(s.outline)
        a, b = max(lo, box[1 - h]), min(hi, box[3 - h])
        return (a, b) if b - a >= self.wide else (lo, hi)

    def _ends(self, at: Point) -> bool:
        """Whether a place is outside the first door or past the last one."""
        first, last = self.holes[0], self.holes[-1]
        for o, side in ((first, -self.toward[0]), (last, self.toward[-1])):
            if _holds(self._beyond(o, side, 1e6), at):
                return True
        return False

    def _turns(self, straight: Sequence[_Piece], fits: bool) -> list[Place]:
        """Each corner it goes round, with the widths of its two ways."""
        out = []
        for n, ((h, _, q), (k, r, _)) in enumerate(pairwise(straight)):
            corner = (r[0], q[1]) if h == 0 else (q[0], r[1])
            if h == k or self._ends(corner):
                continue
            a, one = self._near([(h, q, p) for h, p, q in reversed(straight[: n + 1])])
            b, two = self._near(straight[n + 1 :])
            if min(a, b) < self.wide:
                continue  # its ways are too narrow, which their own places say
            if min(a, b) >= self.turn:  # it turns on the spot
                check = Check("turn", math.ceil(self.turn), min(a, b))
            else:
                need = corner_mm(self.load, max(a, b))
                check = Check("turn", need, min(a, b), by=f"from a way {max(a, b):g} mm wide")
            if fits and not check.ok:  # there is more room at the corner than its ways have
                check = replace(check, value=check.limit)
            if fits or not check.ok:
                out.append(Place("turn", self._corner(corner, one if a < b else two),
                                 self.story.floor.name, corner, (check,)))  # fmt: skip
        return out

    def _corner(self, corner: Point, into: Point) -> str:
        """What a corner is called: the rooms or the door its two ways are in."""
        door = next((o.door.name for o in self.holes if _holds(grow_box(o.box, 1), into)), "")
        room = self._called(corner)
        return f"{room}, into {door}" if door else room

    def _near(self, pieces: Sequence[_Piece]) -> tuple[float, Point]:
        """The width of a way close to a corner, and where. The ``pieces`` lead away from it."""
        h, corner, _ = pieces[0]
        left, best = self.turn, (math.inf, corner)
        for k, p, q in pieces:
            if k != h or left <= 0:
                break
            reach = min(abs(q[h] - p[h]), left)
            to = p[h] + math.copysign(reach, q[h] - p[h])
            left -= abs(q[h] - p[h])
            end = (to, p[1]) if h == 0 else (p[0], to)
            for at, lo, hi, _ in _across(self.solid, h, p, end):
                best = min(best, (hi - lo, (at, p[1]) if h == 0 else (p[0], at)))
        return best

    def _samples(self, points: Sequence[Point]) -> Iterator[tuple[Space | None, Point, float]]:
        far = 0.0
        for p, q in pairwise(points):
            long = math.dist(p, q)
            n = max(math.ceil(long / SAMPLE_MM), 1)
            for i in range(n + 1):
                at = (p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n)
                yield self.story.space_at(at), at, far + long * i / n
            far += long

    def _entered(self, points: Sequence[Point]) -> Iterator[tuple[str, Point, float]]:
        """The rooms it goes through, in order, with the height of each one's floor."""
        last = None
        for s, at, _ in self._samples(points):
            if s is None or s is last or s is self.story.hall or self._hole_at(at) or any(
                    _holds(e.box, at) for e in self.story.lifts):  # fmt: skip
                continue
            last = s
            yield self.story.floor.room_name(s), at, self.story.floor.level_mm(s)


class _Along:
    """How far along a line the point nearest to a place is."""

    def __init__(self, points: Sequence[Point]):
        self.points = points

    def at(self, place: Point) -> float:
        best, far = (math.inf, 0.0), 0.0
        for p, q in pairwise(self.points):
            long = math.dist(p, q)
            t = ((place[0] - p[0]) * (q[0] - p[0]) + (place[1] - p[1]) * (q[1] - p[1])) / long**2
            t = min(max(t, 0.0), 1.0)
            near = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            best = min(best, (round(math.dist(near, place), 3), far + t * long))
            far += long
        return best[1]
