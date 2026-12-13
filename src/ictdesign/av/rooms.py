"""A/V rooms: the room a system is designed for, its type, walls and surfaces, how many people
the building code lets it hold, and divisible rooms with their partition states.

A ``Room`` is an outline on the floor with a ceiling height, a room type from
``data/av_rooms.toml`` and the seats it is designed for. Plan coordinates are mm, x to the east
and y to the south (down the page), as in ``spaces.floor``. Walls are numbered from 1, one per
edge of the outline, and each knows the side of the room it is on. The front wall, where the
displays go, is wall 1 unless the room says otherwise.

>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 4500), type="conference", seats=12)
>>> room.area_m2, room.volume_m3
(27.0, 72.9)
>>> [(w.number, w.side, w.length_mm) for w in room.walls]
[(1, 'north', 6000.0), (2, 'east', 4500.0), (3, 'south', 6000.0), (4, 'west', 4500.0)]
>>> room.front.side
'north'

The occupant load is the floor area over the occupancy's area allowance per person (IBC 2021
Table 1004.5), rounded up: a conference room is assembly with tables and chairs, 15 ft² net
per person, so 27 m² (290.6 ft²) holds 20 people:

>>> room.occupancy.slug, room.occupant_load
('assembly-unconcentrated', 20)

Surfaces are what the acoustics will be worked from: the floor, the ceiling, each wall less its
openings, and each opening. ``finishes`` names the material of each, by surface name, by kind
(``"walls"`` for every wall) or both, the more specific winning:

>>> room = Room("Conference 2.104", rect(0, 0, 6000, 4500), type="conference", seats=12,
...             openings=(Opening(4, 900, 2100, name="Door"),),
...             finishes={"floor": "carpet", "walls": "gypsum board", "wall 1": "glass"})
>>> [(s.name, s.area_m2, s.material) for s in room.surfaces]  # doctest: +NORMALIZE_WHITESPACE
[('floor', 27.0, 'carpet'), ('ceiling', 27.0, ''), ('wall 1', 16.2, 'glass'),
 ('wall 2', 12.15, 'gypsum board'), ('wall 3', 16.2, 'gypsum board'),
 ('wall 4', 10.26, 'gypsum board'), ('Door', 1.89, '')]

``check`` finds more seats than the occupant load allows (an error) and seats outside the
room type's usual range (a warning):

>>> [str(p) for p in check(Room("Huddle", rect(0, 0, 2400, 3000), type="huddle", seats=8))]
... # doctest: +NORMALIZE_WHITESPACE
['error (occupancy): Huddle: 8 seats, but 7.2 m² at 15 ft² net per person holds 6.',
 'warning (room-type): Huddle: 8 seats; a huddle room usually seats 2 to 6.']

A ``DivisibleRoom`` is made of rooms joined by operable ``Partition``\\s. Each partition must
stand on a wall the two rooms share, and every way of opening the partitions gives a
``Configuration``, the rooms it makes:

>>> a = Room("Ballroom A", rect(0, 0, 9000, 12000), type="multipurpose", seats=60)
>>> b = Room("Ballroom B", rect(9000, 0, 9000, 12000), type="multipurpose", seats=60)
>>> hall = DivisibleRoom("Ballroom", (a, b), (Partition("AB", ("Ballroom A", "Ballroom B")),))
>>> [[(r.name, r.seats, r.occupant_load) for r in c.rooms] for c in hall.configurations()]
[[('Ballroom A', 60, 78), ('Ballroom B', 60, 78)], [('Ballroom A + Ballroom B', 120, 156)]]
>>> hall.shared_wall(hall.partitions[0])[2]
12000.0

Every value from the building code is pending validation (#411).
"""

from dataclasses import dataclass, field
from functools import cache
from itertools import combinations
from math import ceil, hypot

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..spaces.floor import Floor, Space, polygon_area
from ..units import M_PER_FT
from .problems import Problem

__all__ = [
    "CombinedRoom",
    "Configuration",
    "DivisibleRoom",
    "Occupancy",
    "Opening",
    "Partition",
    "Room",
    "RoomError",
    "RoomType",
    "Surface",
    "Wall",
    "check",
    "check_divisible",
    "occupancies",
    "occupancy",
    "room_type",
    "room_types",
]

M2_PER_FT2 = M_PER_FT**2
OPENING_KINDS = ("door", "window", "glazing", "opening")


class RoomError(ICTDesignError):
    """A room, room type, opening or partition that cannot be."""


# --- data ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Occupancy:
    """A function of space and its occupant load factor: the floor area allowed per person
    (``area_m2_per_person``, on ``basis`` "net" or "gross" floor area), or ``fixed_seats``
    when the load is the number of fixed seats."""

    slug: str
    name: str
    area_m2_per_person: float | None
    basis: str
    fixed_seats: bool
    source: str

    @property
    def area_ft2_per_person(self) -> float | None:
        """The allowance in square feet, as the code gives it."""
        if self.area_m2_per_person is None:
            return None
        return round(self.area_m2_per_person / M2_PER_FT2, 6)

    def load(self, area_m2: float, seats: int | None = None) -> int | None:
        """The occupant load of ``area_m2`` of floor: the area over the allowance, rounded up;
        for fixed seating, the ``seats`` (None when not given)."""
        if self.fixed_seats or self.area_m2_per_person is None:
            return seats
        return ceil(round(area_m2 / self.area_m2_per_person, 6))


@dataclass(frozen=True, slots=True)
class RoomType:
    """A kind of A/V room with its planning defaults: the usual range of people
    (``min_people`` to ``max_people``), its ``occupancy`` and its default seat ``layout``."""

    slug: str
    name: str
    min_people: int
    max_people: int
    occupancy: Occupancy
    layout: str
    source: str


def _occupancy(row: dict) -> Occupancy:
    ft2 = row.get("area_ft2_per_person")
    return Occupancy(
        slug=row["slug"],
        name=row["name"],
        area_m2_per_person=None if ft2 is None else ft2 * M2_PER_FT2,
        basis=row.get("basis", ""),
        fixed_seats=bool(row.get("fixed_seats", False)),
        source=row["source"],
    )


@cache
def _occupancies() -> dict[str, Occupancy]:
    return {r["slug"]: _occupancy(r) for r in data.rows("av_rooms", "occupancy")}


@cache
def _room_types() -> dict[str, RoomType]:
    out = {}
    for r in data.rows("av_rooms", "room_type"):
        out[r["slug"]] = RoomType(
            slug=r["slug"],
            name=r["name"],
            min_people=r["min_people"],
            max_people=r["max_people"],
            occupancy=occupancy(r["occupancy"]),
            layout=r["layout"],
            source=r["source"],
        )
    return out


def occupancies() -> list[Occupancy]:
    """Every occupancy in ``data/av_rooms.toml``."""
    return list(_occupancies().values())


def occupancy(slug: str) -> Occupancy:
    """An occupancy by its slug, such as ``"assembly-unconcentrated"``."""
    try:
        return _occupancies()[slug]
    except KeyError:
        known = ", ".join(_occupancies())
        raise RoomError(f"Unknown occupancy “{slug}”; one of {known}.") from None


def room_types() -> list[RoomType]:
    """Every room type in ``data/av_rooms.toml``."""
    return list(_room_types().values())


def room_type(slug: str) -> RoomType:
    """A room type by its slug, such as ``"conference"``."""
    try:
        return _room_types()[slug]
    except KeyError:
        known = ", ".join(_room_types())
        raise RoomError(f"Unknown room type “{slug}”; one of {known}.") from None


# --- walls, openings and surfaces -------------------------------------------------------------


def _signed_area(points) -> float:
    s = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
        s += x1 * y2 - x2 * y1
    return s / 2


def _side(nx: float, ny: float) -> str:
    """The compass side a wall is on, from its outward normal (y to the south)."""
    if abs(nx) >= abs(ny):
        return "east" if nx > 0 else "west"
    return "south" if ny > 0 else "north"


@dataclass(frozen=True, slots=True)
class Wall:
    """One wall of a room: its ``number`` (from 1, one per edge of the outline), its ends in
    plan, and the ``side`` of the room it is on (north, east, south or west, by the direction
    it faces out of the room)."""

    number: int
    start: Point
    end: Point
    side: str

    @property
    def name(self) -> str:
        return f"wall {self.number}"

    @property
    def length_mm(self) -> float:
        return round(hypot(self.end[0] - self.start[0], self.end[1] - self.start[1]), 3)


@dataclass(frozen=True, slots=True)
class Opening:
    """A door, window or other opening in a wall: the ``wall`` number it is in, its
    ``width_mm`` and ``height_mm``, its ``sill_mm`` above the floor and, for drawing, its
    ``offset_mm`` along the wall from the wall's start (None: centered)."""

    wall: int
    width_mm: float
    height_mm: float
    kind: str = "door"
    name: str = ""
    sill_mm: float = 0.0
    offset_mm: float | None = None

    def __post_init__(self):
        if self.kind not in OPENING_KINDS:
            kinds = ", ".join(OPENING_KINDS)
            raise RoomError(f"Unknown opening kind “{self.kind}”; one of {kinds}.")
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise RoomError(f"Opening “{self.label}”: give a width and height above zero.")

    @property
    def label(self) -> str:
        return self.name or f"{self.kind} in wall {self.wall}"

    @property
    def area_m2(self) -> float:
        return round(self.width_mm * self.height_mm / 1e6, 3)


@dataclass(frozen=True, slots=True)
class Surface:
    """A surface of a room, for acoustics and finishes: its ``name`` (``"floor"``,
    ``"ceiling"``, ``"wall 1"`` or an opening's name), its ``kind`` (floor, ceiling, wall or an
    opening kind), its ``area_m2`` and ``material``, and the ``wall`` it is on (None for the
    floor and ceiling)."""

    name: str
    kind: str
    area_m2: float
    material: str = ""
    wall: int | None = None


# --- rooms ------------------------------------------------------------------------------------


@dataclass
class Room:
    """A room for A/V design: its ``name``, an ``outline`` in plan (mm), the clear
    ``ceiling_mm`` above its floor, its ``type`` (a slug from ``room_types``), the ``seats`` it
    is designed for, the ``front_wall`` number (where the displays go), its ``openings`` and
    the ``finishes`` of its surfaces. ``occupancy_slug`` overrides the room type's occupancy.
    ``space`` is the ``spaces.floor.Space`` it came from, if any; ``number`` is its room
    number, and ``source_id`` its id in the model it came from."""

    name: str
    outline: tuple[Point, ...]
    ceiling_mm: float = 2700.0
    type: str = "conference"
    seats: int | None = None
    front_wall: int = 1
    openings: tuple[Opening, ...] = ()
    finishes: dict[str, str] = field(default_factory=dict)
    occupancy_slug: str = ""
    number: str = ""
    space: Space | None = None
    source_id: str = ""

    def __post_init__(self):
        self.outline = tuple((float(x), float(y)) for x, y in self.outline)
        if len(self.outline) < 3 or polygon_area(list(self.outline)) <= 0:
            raise RoomError(f"Room “{self.name}”: give an outline of three or more points.")
        if self.ceiling_mm <= 0:
            raise RoomError(f"Room “{self.name}”: give a ceiling height above zero.")
        if self.seats is not None and self.seats < 0:
            raise RoomError(f"Room “{self.name}”: seats cannot be negative.")
        room_type(self.type)
        if self.occupancy_slug:
            occupancy(self.occupancy_slug)
        n = len(self.outline)
        if not 1 <= self.front_wall <= n:
            raise RoomError(
                f"Room “{self.name}”: front wall {self.front_wall} is not one of 1 to {n}."
            )
        for o in self.openings:
            if not 1 <= o.wall <= n:
                raise RoomError(
                    f"Room “{self.name}”: {o.label} is on wall {o.wall}, not one of 1 to {n}."
                )

    @classmethod
    def from_space(
        cls, space: Space, type: str = "conference", floor: Floor | None = None, **kw
    ) -> Room:
        """A room from a ``spaces.floor.Space``: its name, outline and source id, and the height
        from its floor to its ceiling (the ``floor``'s ceiling when the space gives none)."""
        ceiling = space.ceiling_mm
        if ceiling is None and floor is not None:
            ceiling = floor.ceiling_mm
        kw.setdefault("ceiling_mm", (ceiling if ceiling is not None else 2700.0) - space.floor_mm)
        kw.setdefault("source_id", space.source_id)
        return cls(space.name, space.outline, type=type, space=space, **kw)

    @property
    def room_type(self) -> RoomType:
        return room_type(self.type)

    @property
    def occupancy(self) -> Occupancy:
        """The room's occupancy: its own, or its room type's."""
        return occupancy(self.occupancy_slug) if self.occupancy_slug else self.room_type.occupancy

    @property
    def area_m2(self) -> float:
        return round(polygon_area(list(self.outline)) / 1e6, 3)

    @property
    def volume_m3(self) -> float:
        return round(polygon_area(list(self.outline)) * self.ceiling_mm / 1e9, 3)

    @property
    def perimeter_m(self) -> float:
        return round(sum(w.length_mm for w in self.walls) / 1000, 3)

    @property
    def occupant_load(self) -> int | None:
        """The most people the building code lets the room hold (for fixed seating, its seats)."""
        return self.occupancy.load(self.area_m2, self.seats)

    @property
    def walls(self) -> tuple[Wall, ...]:
        pts = self.outline
        sign = 1.0 if _signed_area(list(pts)) > 0 else -1.0
        out = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            out.append(Wall(i + 1, a, b, _side(sign * dy, -sign * dx)))
        return tuple(out)

    @property
    def front(self) -> Wall:
        """The front wall, where the displays go."""
        return self.walls[self.front_wall - 1]

    def wall(self, number: int) -> Wall:
        """A wall by its number, from 1."""
        if not 1 <= number <= len(self.outline):
            raise RoomError(f"Room “{self.name}” has walls 1 to {len(self.outline)}, not {number}.")
        return self.walls[number - 1]

    def _finish(self, name: str, kind: str) -> str:
        return self.finishes.get(name, self.finishes.get(kind + "s", self.finishes.get(kind, "")))

    @property
    def surfaces(self) -> tuple[Surface, ...]:
        """The floor, the ceiling, each wall less its openings, then each opening."""
        out = [
            Surface("floor", "floor", self.area_m2, self._finish("floor", "floor")),
            Surface("ceiling", "ceiling", self.area_m2, self._finish("ceiling", "ceiling")),
        ]
        for w in self.walls:
            cut = sum(o.width_mm * o.height_mm for o in self.openings if o.wall == w.number)
            area = round(max(w.length_mm * self.ceiling_mm - cut, 0.0) / 1e6, 3)
            out.append(Surface(w.name, "wall", area, self._finish(w.name, "wall"), w.number))
        for o in self.openings:
            material = self.finishes.get(o.label, self.finishes.get(o.kind, ""))
            out.append(Surface(o.label, o.kind, o.area_m2, material, o.wall))
        return tuple(out)


def check(room: Room) -> list[Problem]:
    """What is wrong with a room: more seats than its occupant load, openings that do not fit
    their wall (errors), and seats outside its room type's usual range (a warning)."""
    out: list[Problem] = []
    occ = room.occupancy
    load = room.occupant_load
    if room.seats is not None and load is not None and room.seats > load:
        allowance = f"{occ.area_ft2_per_person:g} ft² {occ.basis} per person"
        out.append(Problem(
            "occupancy",
            f"{room.name}: {room.seats} seats, but {room.area_m2:g} m² at {allowance} holds "
            f"{load}.",
            refs=(room.name,),
            source=occ.source,
        ))  # fmt: skip
    for o in room.openings:
        w = room.wall(o.wall)
        if o.width_mm > w.length_mm or o.sill_mm + o.height_mm > room.ceiling_mm:
            out.append(Problem(
                "opening",
                f"{room.name}: {o.label} ({o.width_mm:g} × {o.height_mm:g} mm) does not fit "
                f"wall {w.number} ({w.length_mm:g} mm long, {room.ceiling_mm:g} mm high).",
                refs=(room.name, w.name),
            ))  # fmt: skip
    t = room.room_type
    if room.seats is not None and not t.min_people <= room.seats <= t.max_people:
        out.append(Problem(
            "room-type",
            f"{room.name}: {room.seats} seats; a {t.name.lower()} usually seats "
            f"{t.min_people} to {t.max_people}.",
            refs=(room.name,),
            severity="warning",
            source=t.source,
        ))  # fmt: skip
    return out


# --- divisible rooms --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Partition:
    """An operable partition between two rooms of a divisible room, named by ``between`` (the
    two rooms' names). ``stc`` is its sound transmission class rating, when known."""

    name: str
    between: tuple[str, str]
    stc: int | None = None
    source_id: str = ""


@dataclass(frozen=True, slots=True)
class CombinedRoom:
    """One room of a configuration: the ``parts`` opened into one, with their total area,
    volume, seats (None when a part gives none) and occupant load (the sum of the parts')."""

    parts: tuple[Room, ...]

    @property
    def name(self) -> str:
        return " + ".join(p.name for p in self.parts)

    @property
    def area_m2(self) -> float:
        return round(sum(p.area_m2 for p in self.parts), 3)

    @property
    def volume_m3(self) -> float:
        return round(sum(p.volume_m3 for p in self.parts), 3)

    @property
    def seats(self) -> int | None:
        seats = [p.seats for p in self.parts]
        return None if None in seats else sum(s for s in seats if s is not None)

    @property
    def occupant_load(self) -> int | None:
        loads = [p.occupant_load for p in self.parts]
        return None if None in loads else sum(n for n in loads if n is not None)


@dataclass(frozen=True, slots=True)
class Configuration:
    """A state of a divisible room: the partitions ``open`` (by name) and the ``rooms`` that
    makes."""

    open: tuple[str, ...]
    rooms: tuple[CombinedRoom, ...]

    @property
    def name(self) -> str:
        return " | ".join(r.name for r in self.rooms)


def _overlap_mm(a: Wall, b: Wall, tol_mm: float = 1.0) -> float:
    """How far two walls run along each other, in mm (0 when they are not on one line)."""
    (x1, y1), (x2, y2) = a.start, a.end
    length = hypot(x2 - x1, y2 - y1)
    if length == 0:
        return 0.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    ts = []
    for qx, qy in (b.start, b.end):
        rx, ry = qx - x1, qy - y1
        if abs(ux * ry - uy * rx) > tol_mm:
            return 0.0
        ts.append(ux * rx + uy * ry)
    lo, hi = max(0.0, min(ts)), min(length, max(ts))
    return round(hi - lo, 3) if hi - lo > tol_mm else 0.0


@dataclass
class DivisibleRoom:
    """A room made of ``parts`` joined by operable ``partitions``, such as a ballroom or a
    training room that opens into one."""

    name: str
    parts: tuple[Room, ...]
    partitions: tuple[Partition, ...] = ()

    def __post_init__(self):
        names = [p.name for p in self.parts]
        if len(set(names)) != len(names):
            raise RoomError(f"Divisible room “{self.name}”: give its parts different names.")
        if len({p.name for p in self.partitions}) != len(self.partitions):
            raise RoomError(f"Divisible room “{self.name}”: give its partitions different names.")
        for p in self.partitions:
            for n in p.between:
                if n not in names:
                    raise RoomError(
                        f"Partition “{p.name}” joins “{n}”, not a part of “{self.name}”."
                    )
            if p.between[0] == p.between[1]:
                raise RoomError(f"Partition “{p.name}” must join two different parts.")

    def part(self, name: str) -> Room:
        """A part by its name."""
        for p in self.parts:
            if p.name == name:
                return p
        raise RoomError(f"“{name}” is not a part of “{self.name}”.")

    def shared_wall(self, partition: Partition) -> tuple[Wall, Wall, float] | None:
        """The wall of each room the partition stands on, and how long the two share (mm), or
        None when the rooms share no wall."""
        a, b = (self.part(n) for n in partition.between)
        best = None
        for wa in a.walls:
            for wb in b.walls:
                run = _overlap_mm(wa, wb)
                if run and (best is None or run > best[2]):
                    best = (wa, wb, run)
        return best

    def configuration(self, *open_partitions: str) -> Configuration:
        """The rooms made with the named partitions open and the rest closed."""
        known = {p.name for p in self.partitions}
        for n in open_partitions:
            if n not in known:
                raise RoomError(f"“{n}” is not a partition of “{self.name}”.")
        group = {p.name: i for i, p in enumerate(self.parts)}
        parent = list(range(len(self.parts)))

        def root(i: int) -> int:
            while parent[i] != i:
                i = parent[i]
            return i

        for p in self.partitions:
            if p.name in open_partitions:
                i, j = root(group[p.between[0]]), root(group[p.between[1]])
                parent[max(i, j)] = min(i, j)
        rooms: dict[int, list[Room]] = {}
        for i, part in enumerate(self.parts):
            rooms.setdefault(root(i), []).append(part)
        opened = tuple(p.name for p in self.partitions if p.name in open_partitions)
        return Configuration(opened, tuple(CombinedRoom(tuple(r)) for r in rooms.values()))

    def configurations(self) -> list[Configuration]:
        """Every distinct state, from all partitions closed to all open: two configurations
        that make the same rooms are listed once, by the fewer partitions open."""
        seen: set[tuple[tuple[str, ...], ...]] = set()
        out = []
        names = [p.name for p in self.partitions]
        for k in range(len(names) + 1):
            for opened in combinations(names, k):
                c = self.configuration(*opened)
                key = tuple(sorted(tuple(p.name for p in r.parts) for r in c.rooms))
                if key not in seen:
                    seen.add(key)
                    out.append(c)
        return out


def check_divisible(room: DivisibleRoom) -> list[Problem]:
    """What is wrong with a divisible room: each part's problems (``check``), a partition
    between rooms that share no wall. A combined room's seats and occupant load are its
    parts' sums, so it passes when they do."""
    out = [p for part in room.parts for p in check(part)]
    for p in room.partitions:
        if room.shared_wall(p) is None:
            a, b = p.between
            out.append(Problem(
                "partition",
                f"{room.name}: partition {p.name} joins {a} and {b}, which share no wall.",
                refs=(room.name, p.name),
            ))  # fmt: skip
    return out
