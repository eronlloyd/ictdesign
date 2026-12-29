"""How equipment gets into the building and to the hall: from the dock, along corridors, up ramps
and in lifts, to the hall's own door (#980, #994).

``[way_in]`` in a hall's file names the doors things come in by. ``ways_in`` then looks for the way
to each door of the hall that equipment may use, as ``planning.floor.building_ways`` finds it, and
checks for every load:

* **doors, rooms and turns**: the clear width and height it needs, and the width a corner takes;
* **lifts**: the size of the door and the car, and the weight of the load with what moves it and the
  people who ride along against what the lift is rated for;
* **ramps and steps**: the slope against the load's own limit, and a step with no ramp;
* **floors**: the load on one wheel, with its impact, and the load spread over the floor under,
  before and behind it (``planning.structural_loads``), against what each floor is rated for.

The shortest way that passes every check is the one to use. The others are listed with why not. When
none passes, the way with the fewest changes says what each change is. What neither the building's
model nor the file says is assumed (``data/way_in.toml``) and only warns.

>>> from ictdesign.planning.floor.building_ways import Building, BuildingFloor
>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> def wall(x, y, w, d):
...     return Keepout("Wall", rect(x, y, w, d), "wall")
>>> dock = Space("other", "Dock", rect(0, 0, 6000, 5000))
>>> hall = Space("computer-room", "Hall", rect(6200, 0, 9000, 5000))
>>> walls = [wall(-200, 0, 200, 5000), wall(-200, -200, 15_600, 200),
...          wall(-200, 5000, 15_600, 200), wall(6000, 0, 200, 5000)]
>>> doors = [Keepout("D1", rect(-200, 1000, 200, 2400), "door", 0, 3000),
...          Keepout("D2", rect(6000, 2000, 200, 1100), "door", 0, 2100)]
>>> floor = Floor("Level 1", rect(-200, -200, 15_600, 5400), walls + doors)
>>> building = Building([BuildingFloor(Layout(floor, [dock, hall]))], "Hall")
>>> crate = Load("Crate", 1300, 1000, 2400, 1500, side_mm=100)
>>> found = ways_in(building, crate, "D2", HallWayIn(("D1",)))
>>> found.best is None, found.nearest.doors
(True, ('D1', 'D2'))
>>> for change in found.nearest.changes:
...     print(change)
D2 is 1100 mm wide and Crate needs 1200 mm: 100 mm more
D2 is 2100 mm high and Crate is 2400 mm: 300 mm more
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import cached_property
from itertools import pairwise
from typing import Any

from ...data import by_slug
from ...precision import fmt
from ...problems import Problem
from ...spaces.capacity import Parameter
from ...units import STANDARD_GRAVITY, lbf_to_n
from .building_ways import Building, BuildingFloor, Check, FloorWay, Lift, Place, Way
from .equipment import Load
from .rules import RuleError

__all__ = ["BuildingWay", "HallWayIn", "HallWays", "WayDoor", "WayFloor", "WayLift", "WayRamp",
           "WayStep", "WaysIn", "closed_in", "hall_ways", "said", "ways_in"]  # fmt: skip

MOST = 8  # how many ways to each door are looked at


def _above(what: str, *values: float | None) -> None:
    if any(v is not None and v <= 0 for v in values):
        raise RuleError(f"way_in.{what}: sizes, weights and ratings are above 0.")


@dataclass(frozen=True, slots=True)
class WayDoor:
    """The clear size of a door on the way, by its ``name``, where the model is wrong or doesn't
    say."""

    name: str
    width_mm: float | None = None
    height_mm: float | None = None

    def __post_init__(self) -> None:
        _above(f"door.{self.name}", self.width_mm, self.height_mm)


@dataclass(frozen=True, slots=True)
class WayLift:
    """A lift, by the ``name`` of its shaft or its room: the clear size of its car and what it is
    rated for, where the model is wrong or doesn't say."""

    name: str
    car_width_mm: float | None = None
    car_depth_mm: float | None = None
    car_height_mm: float | None = None
    rated_kg: float | None = None

    def __post_init__(self) -> None:
        _above(f"lift.{self.name}", self.car_width_mm, self.car_depth_mm, self.car_height_mm,
               self.rated_kg)  # fmt: skip


@dataclass(frozen=True, slots=True)
class WayRamp:
    """A ramp the model doesn't have: the room or the door it is ``at``, how far it rises and over
    what length along the floor."""

    at: str
    rise_mm: float
    run_mm: float

    def __post_init__(self) -> None:
        _above(f"ramp.{self.at}", self.rise_mm, self.run_mm)


@dataclass(frozen=True, slots=True)
class WayStep:
    """A step the model doesn't have, such as the one onto a raised floor: the room or the door it
    is ``at``, and how high it is."""

    at: str
    rise_mm: float

    def __post_init__(self) -> None:
        if self.rise_mm < 0:
            raise RuleError(f"way_in.step.{self.at}: rise_mm is 0 or more.")


@dataclass(frozen=True, slots=True)
class WayFloor:
    """What the floor of a ``room`` is rated for: one wheel and a spread load. ``*`` in its name
    stands for any letters; the first that fits counts."""

    room: str
    rolling_kn: float | None = None
    distributed_kn_m2: float | None = None

    def __post_init__(self) -> None:
        _above(f"floor.{self.room}", self.rolling_kn, self.distributed_kn_m2)


@dataclass(frozen=True, slots=True)
class HallWayIn:
    """How equipment comes into the building: the doors of the ``dock``, by name, and the rooms to
    ``avoid``; ``*`` stands for any letters. A ``door``, ``lift``, ``ramp``, ``step`` or ``floor``
    says what the building's model doesn't. ``people`` ride a lift with the load, each
    ``person_kg``, and what moves it adds ``mover_kg`` and ``mover_length_mm`` when the load's own
    size and weight leave it out. ``opens`` and ``shuts`` say from which phase of ``[buildout]`` a
    door or a room can be used, or no longer can.

    The other fields are for whatever has no value of its own; those left out are assumed."""

    dock: tuple[str, ...]
    avoid: tuple[str, ...] = ()
    door: tuple[WayDoor, ...] = ()
    lift: tuple[WayLift, ...] = ()
    ramp: tuple[WayRamp, ...] = ()
    step: tuple[WayStep, ...] = ()
    floor: tuple[WayFloor, ...] = ()
    opens: dict[str, int] = field(default_factory=dict)
    shuts: dict[str, int] = field(default_factory=dict)
    mover_kg: float = 0.0
    mover_length_mm: float = 0.0
    people: int | None = None
    person_kg: float | None = None
    door_height_mm: float | None = None
    slope_pct: float | None = None
    step_mm: float | None = None

    def __post_init__(self) -> None:
        if not self.dock:
            raise RuleError("way_in: say which door things come in by: dock.")
        if self.mover_kg < 0 or self.mover_length_mm < 0 or (self.people or 0) < 0:
            raise RuleError("way_in: what moves the load and the people with it are 0 or more.")
        _above("person_kg", self.person_kg)
        _above("door_height_mm", self.door_height_mm)
        _above("slope_pct", self.slope_pct)
        if self.step_mm is not None and self.step_mm < 0:
            raise RuleError("way_in.step_mm: 0 or more.")

    def value(self, name: str) -> tuple[float, str]:
        """A value of the file or, when it has none, the one assumed.

        Parameters
        ----------
        name
            The field.

        Returns
        -------
        tuple[float, str]
            The value, and the field's name when it is assumed.
        """
        given = getattr(self, name, None)
        return (given, "") if given is not None else (float(ASSUMED[name].value), name)


def _assumed() -> dict[str, Parameter]:
    """What is assumed, by field."""
    keys = ("height_mm", "slope_pct", "step_mm", "people", "weight_kg", "width_mm", "depth_mm")
    out = {slug: Parameter(next(r[k] for k in keys if k in r), r["owner"], "assumed", r["source"])
           for slug, r in by_slug("way_in", "assumed").items()}  # fmt: skip
    rating = by_slug("structural_loads", "rating")
    rolling, spread = rating["rolling"], rating["distributed"]
    out["rolling_kn"] = Parameter(round(lbf_to_n(rolling["rolling_lb"]) / 1000, 1), "structural",
                                  "assumed", rolling["source"])  # fmt: skip
    out["distributed_kn_m2"] = Parameter(spread["distributed_kn_m2"], "structural", "assumed",
                                         spread["source"])  # fmt: skip
    return out


ASSUMED = _assumed()
_LIFT = (("car width", "car_width_mm", "lift_car_width_mm"),
         ("car depth", "car_depth_mm", "lift_car_depth_mm"),
         ("car height", "car_height_mm", "lift_car_height_mm"),
         ("weight", "rated_kg", "lift_rated_kg"))  # fmt: skip


def _much(value: float, unit: str) -> str:
    """A number of a check in words."""
    if unit == "mm":
        return f"{value:g} mm" if value == round(value) else f"{value:.0f} mm"
    names = {"kg": "x_kg", "%": "x_pct"}
    if unit in names:
        return fmt(value, names[unit], places={"kg": 0, "%": 1}[unit], commas=False)
    return f"{value:.1f} {unit}"


def said(place: Place, check: Check, load: str) -> str:
    """What a place lacks for a load, in words.

    Parameters
    ----------
    place
        The place.
    check
        A check it doesn't pass.
    load
        The load's name.

    Returns
    -------
    str
        Such as ``D2 is 1100 mm wide and Crate needs 1200 mm: 100 mm more``.
    """
    need, have = _much(check.value, check.unit), _much(check.limit, check.unit)
    more = f"{_much(check.lacks, check.unit)} more"
    name, by = place.name, f" ({check.by})" if check.by else ""
    if check.assumed:
        have += " (assumed)"
    if check.what == "width":
        return f"{name} is {have} wide{by} and {load} needs {need}: {more}"
    if check.what == "height":
        return f"{name} is {have} high{by} and {load} is {need}: {more}"
    if check.what == "turn":
        return f"the turn in {name} is {have} wide{by} and {load} needs {need}: {more}"
    if check.what == "weight":
        return (f"{name} is rated for {have} and {load} with what moves it and the people is "
                f"{need}: {more}")  # fmt: skip
    if check.what.startswith("car "):
        return f"the {check.what} of {name} is {have} and {load} needs {need}: {more}"
    if check.what == "slope":
        return f"{name} rises {need} and {load} can go up {have}"
    if check.what == "step":
        return f"{name} has a step of {need} with no ramp, and {load} rolls over {have}"
    where = "one wheel" if check.what == "wheel" else "a spread load"
    return f"the floor of {name} is rated for {have} on {where} and {load} puts {need} on it"


@dataclass(frozen=True, slots=True)
class BuildingWay:
    """One way of a ``load`` from the dock's door to the hall's: the ``doors`` and ``lifts`` in
    their order, its part on each floor (``floors``), and the ``places`` it passes with what each
    allows."""

    load: str
    doors: tuple[str, ...]
    lifts: tuple[str, ...]
    floors: tuple[FloorWay, ...]
    places: tuple[Place, ...]

    @property
    def dock(self) -> str:
        return self.doors[0]

    @property
    def hall_door(self) -> str:
        return self.doors[-1]

    @property
    def length_mm(self) -> float:
        """From the outside of the dock's door to the hall's side of its own, along the floors."""
        return sum(f.length_mm for f in self.floors)

    @property
    def length_m(self) -> float:
        return self.length_mm / 1000

    @property
    def ok(self) -> bool:
        return all(p.ok for p in self.places)

    @property
    def by(self) -> str:
        """The doors and lifts it goes by, in words."""
        names, rides = [], list(self.lifts)
        for n, f in enumerate(self.floors):
            names += [p.name for p in f.places if p.kind == "door"]
            if n < len(self.floors) - 1:
                names.append(rides.pop(0))
        return ", ".join(names)

    @property
    def through(self) -> str:
        """What it goes by between the first door and the last, in words."""
        names = self.by.split(", ")[1:-1]
        return f" by {', '.join(names)}" if names else ""

    @property
    def changes(self) -> tuple[str, ...]:
        """What has to change for the load to get through, one for each check that fails."""
        return tuple(what for p in self.places for what in _failures(p, self.load))

    @property
    def doubts(self) -> tuple[str, ...]:
        """What fails only by a value that is assumed."""
        return tuple(said(p, c, self.load) for p in self.places for c in p.doubtful)

    @property
    def worst_floor(self) -> tuple[Place, Check] | None:
        """The floor on the way that is nearest to its rating, or farthest over it."""
        every = [(c.value / c.limit, n, p, c) for n, p in enumerate(self.places)
                 if p.kind == "floor" for c in p.checks]  # fmt: skip
        if not every:
            return None
        _, _, place, check = max(every, key=lambda x: (x[0], -x[1]))
        return place, check


def _failures(p: Place, load: str) -> list[str]:
    return ([p.why] if p.why else []) + [said(p, c, load) for c in p.failed]


@dataclass(frozen=True)
class WaysIn:
    """The ways of one ``load`` into a ``hall``, the shortest first, to the doors of the hall it may
    use (``hall_doors``). ``more`` says that there are others, longer than those looked at.
    ``phase`` is the phase of the buildout the building is in, or 0."""

    load: Load
    hall: str
    hall_doors: tuple[str, ...]
    ways: tuple[BuildingWay, ...]
    more: bool
    assumptions: Mapping[str, Parameter] = field(repr=False)
    phase: int = 0

    def to(self, door: str) -> BuildingWay | None:
        """The way to use to one of the hall's doors.

        Parameters
        ----------
        door
            The door's name.

        Returns
        -------
        BuildingWay | None
            The shortest that passes every check, or None.
        """
        return next((w for w in self.ways if w.ok and w.hall_door == door), None)

    @cached_property
    def best(self) -> BuildingWay | None:
        """The shortest way that passes every check, or None."""
        return next((w for w in self.ways if w.ok), None)

    @cached_property
    def nearest(self) -> BuildingWay | None:
        """The way that needs the fewest changes; the ``best`` when one passes."""
        return self.best or min(self.ways, key=lambda w: (len(w.changes), w.length_mm),
                                default=None)  # fmt: skip

    @property
    def others(self) -> tuple[BuildingWay, ...]:
        """Every way but the one to use, or but the one that needs the fewest changes."""
        return tuple(w for w in self.ways if w is not self.nearest)

    @cached_property
    def problems(self) -> tuple[Problem, ...]:
        """What is wrong: no way passes, with each change the nearest one needs; a door of the hall
        with no way to it; and what passes only if a value nobody gave is better than assumed."""
        name, use, when = self.load.name, self.nearest, f" in phase {self.phase}" * bool(self.phase)
        if use is None:
            return (Problem("way-in", f"No way leads from the dock to {self.hall}{when} for "
                            f"{name}: no door, corridor or lift joins them."),)  # fmt: skip
        out = []
        if self.best is None:
            n = len(use.changes)
            out.append(Problem("way-in", f"{name} can't get to {self.hall}{when}. The way by "
                               f"{use.by} needs the fewest changes: {n}.", use.doors))  # fmt: skip
            out += [Problem(p.kind, f"{what[0].upper()}{what[1:]}.", (p.name,))
                    for p in use.places for what in _failures(p, name)]  # fmt: skip
        else:
            out += [Problem("way-in", f"{name} has no way to {self.hall}'s door {d}{when}.",
                            (d,), "warning")
                    for d in self.hall_doors if self.to(d) is None]  # fmt: skip
        floors: dict[str, list[tuple[float, Place, Check]]] = {}
        for p in use.places:
            for c in p.doubtful:
                if p.kind == "floor":
                    floors.setdefault(c.what, []).append((c.value / c.limit, p, c))
                    continue
                what = said(p, c, name)
                out.append(Problem(p.kind, f"{what[0].upper()}{what[1:]}. Nobody has given that "
                                   "value yet.", (p.name,), "warning"))  # fmt: skip
        for some in floors.values():  # nobody has rated them: one is enough to say it
            _, p, c = max(some, key=lambda x: x[0])
            what, left = said(p, c, name), len({x.name for _, x, _ in some}) - 1
            more = f", and so for {left} more on the way" if left else ""
            out.append(
                Problem(
                    "floor",
                    f"{what[0].upper()}{what[1:]}{more}. Nobody has given that rating yet.",
                    tuple(x.name for _, x, _ in some),
                    "warning",
                )
            )
        return tuple(out)


@dataclass(frozen=True)
class HallWays:
    """The ways into a hall (``ways``), one for each load and, when the hall opens in phases, for
    each phase in which they differ from the one before. ``floors`` are the building's, to draw them
    on, and ``phases`` the numbers of the phases each of the ``ways`` stays the same for."""

    floors: tuple[BuildingFloor, ...] = field(repr=False)
    ways: tuple[WaysIn, ...]
    phases: tuple[tuple[int, ...], ...]

    @property
    def ok(self) -> bool:
        return all(w.best for w in self.ways)

    @property
    def problems(self) -> tuple[Problem, ...]:
        """What is wrong, each once."""
        return tuple({p.message: p for w in self.ways for p in w.problems}.values())

    @property
    def assumptions(self) -> dict[str, Parameter]:
        """The values nobody gave that a check rests on."""
        return {k: v for w in self.ways for k, v in w.assumptions.items()}


def hall_ways(
    floors: Sequence[BuildingFloor],
    hall: str,
    loads: Sequence[Load],
    want: HallWayIn,
    doors: Sequence[Sequence[str]],
    *,
    confirmed: Collection[str] = (),
) -> HallWays:
    """The ways of every load into a hall, in every phase it opens in.

    Parameters
    ----------
    floors
        The building's floors.
    hall
        The hall, by its name or id in the model.
    loads
        What has to move.
    want
        The hall's ``[way_in]``.
    doors
        The hall's doors that equipment may use, by name or id: those of each phase, or one list for
        a hall that opens at once.
    confirmed
        The assumed values that somebody has confirmed since, by name: what fails by one then fails.

    Returns
    -------
    HallWays
        The ways.

    Raises
    ------
    RuleError
        As ``ways_in``, or a phase has none of the hall's doors.
    """
    many = len(doors) > 1
    every = Building(floors, hall)
    _known(every, want)
    made: list[tuple[WaysIn, list[int]]] = []
    for load in loads:
        last = None
        for n, ends in enumerate(doors, 1):
            shut = closed_in(want, n if many else 0)
            key = (shut, tuple(ends))
            if key != last:
                building = Building(floors, hall, avoid=(*want.avoid, *shut), shut=shut)
                made.append(
                    (
                        ways_in(
                            building, load, ends, want, phase=n if many else 0, confirmed=confirmed
                        ),
                        [],
                    )
                )
                last = key
            made[-1][1].append(n)
    return HallWays(tuple(floors), tuple(w for w, _ in made), tuple(tuple(n) for _, n in made))


def closed_in(want: HallWayIn, phase: int) -> tuple[str, ...]:
    """The doors and rooms nothing goes through while a phase is built.

    Parameters
    ----------
    want
        The hall's ``[way_in]``.
    phase
        The phase, from 1; 0 for a hall that opens at once.

    Returns
    -------
    tuple[str, ...]
        Their names.
    """
    if not phase:
        return ()
    late = [name for name, n in want.opens.items() if n > phase]
    return tuple(dict.fromkeys(late + [name for name, n in want.shuts.items() if n <= phase]))


def _known(building: Building, want: HallWayIn) -> None:
    """Every place the file names has to be in the building."""
    doors = {k.name for _, k in building.doors()} | {k.source_id for _, k in building.doors()}
    rooms = {n for f in building.floors for s in f.layout.spaces for n in (s.name, f.room_name(s))}
    lifts = {e.name for by in building.lifts for e in by.values()}
    for what, names, there in (
        ("dock", want.dock, doors),
        ("avoid", want.avoid, rooms),
        ("door", [d.name for d in want.door], doors),
        ("lift", [e.name for e in want.lift], lifts),
        ("ramp", [r.at for r in want.ramp], rooms | doors),
        ("step", [s.at for s in want.step], rooms | doors),
        ("floor", [f.room for f in want.floor], rooms),
        ("opens", want.opens, rooms | doors),
        ("shuts", want.shuts, rooms | doors),
    ):
        for name in names:
            if not any(fnmatchcase(x, name) for x in there):
                kind = {"dock": "door", "avoid": "room", "floor": "room", "door": "door",
                        "lift": "lift"}.get(what, "room or door")  # fmt: skip
                some = ", ".join(sorted(x for x in there if x and not x.startswith("ifc:"))[:20])
                raise RuleError(f"way_in.{what}: the building has no {kind} called {name}. "
                                f"It has {some or 'none'}.")  # fmt: skip


def ways_in(building: Building, load: Load, doors: str | Sequence[str], want: HallWayIn, *,
            phase: int = 0, confirmed: Collection[str] = ()) -> WaysIn:  # fmt: skip
    """The ways of a load from the dock to a hall, each checked place by place.

    Parameters
    ----------
    building
        The building with its hall, made with the rooms and doors to keep out of.
    load
        What has to move.
    doors
        The hall's doors it may use, by name or id in the model.
    want
        The dock's doors, and what the model doesn't say.
    phase
        The phase the building is in, for the messages.
    confirmed
        The assumed values that somebody has confirmed since, by name.

    Returns
    -------
    WaysIn
        The ways, the shortest first.

    Raises
    ------
    RuleError
        The file names a place the building doesn't have, or the hall has no such door.
    """
    _known(building, want)
    ends = [doors] if isinstance(doors, str) else list(doors)
    sizes = {d.name: (d.width_mm, d.height_mm) for d in want.door}
    high, _ = want.value("door_height_mm")
    fit = set()
    for _, k in building.doors():
        wide, top = sizes.get(k.name, (None, None))
        top = top if top is not None else k.z_max_mm
        a, b, c, d = _box(k)
        if (wide or max(c - a, d - b)) >= load.way_mm and (top is None or top >= load.height_mm):
            fit.add(k.name)
    outside = {k.name for _, k in building.doors() if any(fnmatchcase(k.name, d)
                                                         for d in want.dock)}  # fmt: skip
    found: dict[tuple[str, ...], Way] = {}
    more = False
    for start in sorted(outside):
        for end in ends:
            for keep, most in ((fit, MOST), (None, MOST)):  # what fits first, then what is shorter
                got = building.ways(start, end, most=most, keep=keep)
                more = more or got.more
                for w in got.ways:
                    found.setdefault((*w.doors, *w.lifts), w)
    checked = [_checked(building, w, load, want, sizes, high) for w in found.values()]
    used = {name for w in checked for name in _relied(w, want)}
    ways = tuple(sorted((_settled(w, confirmed) for w in checked), key=lambda w: w.length_mm))
    names = {k.source_id: k.name for _, k in building.doors()}
    return WaysIn(load, building.floors[building.hall_floor].room_name(building.hall),
                  tuple(names.get(e, e) for e in ends), ways, more,
                  {f"way in: {k}": v for k, v in ASSUMED.items() if k in used}, phase)  # fmt: skip


def _settled(way: BuildingWay, confirmed: Collection[str]) -> BuildingWay:
    """A way whose confirmed values count like those somebody gave."""
    if not confirmed:
        return way
    places = tuple(replace(p, checks=tuple(replace(c, assumed="" if c.assumed in confirmed
                                                   else c.assumed) for c in p.checks))
                   for p in way.places)  # fmt: skip
    return replace(way, places=places)


def _box(k: Any) -> tuple[float, float, float, float]:
    from ...geometry.plan import bounding_box

    return bounding_box(k.outline)


def _relied(way: BuildingWay, want: HallWayIn) -> Iterable[str]:
    """The assumed values a way's checks rest on."""
    for p in way.places:
        yield from (c.assumed for c in p.checks if c.assumed)
        if p.kind == "lift":
            yield from (k for k in ("people", "person_kg") if getattr(want, k) is None)
        if p.kind == "step" and want.step_mm is None:
            yield "step_mm"


def _checked(building: Building, way: Way, load: Load, want: HallWayIn,
             sizes: Mapping[str, tuple[float | None, float | None]], high: float
             ) -> BuildingWay:  # fmt: skip
    floors = building.walk(way, load, sizes, high)
    given = want.door_height_mm is not None
    places: list[Place] = []
    rides = building.rides(way)
    for n, f in enumerate(floors):
        if n:
            places.append(_lift(*rides[n - 1], load, want))
        some = f.places
        if given:
            some = tuple(replace(p, checks=tuple(replace(c, assumed="") for c in p.checks))
                         for p in some)  # fmt: skip
        floors[n] = replace(f, places=some)
        places += [*some, *_slopes(f, load, want), *_floors(f, load, want)]
    return BuildingWay(load.name, way.doors, way.lifts, tuple(floors), tuple(places))


def _lift(e: Lift, one: str, other: str, at: tuple[float, float], load: Load, want: HallWayIn
          ) -> Place:  # fmt: skip
    """A lift with its car and what it is rated for."""
    said = next((x for x in want.lift if fnmatchcase(e.name, x.name)), WayLift(e.name))
    people, _ = want.value("people")
    each, _ = want.value("person_kg")
    needs = {"car_width_mm": load.way_mm, "car_depth_mm": load.length_mm + want.mover_length_mm,
             "car_height_mm": load.height_mm,
             "rated_kg": load.weight_kg + want.mover_kg + people * each}  # fmt: skip
    checks = []
    for what, name, field_ in _LIFT:
        given = getattr(said, name)
        limit = given if given is not None else getattr(e, name)
        checks.append(Check(what, needs[name],
                            float(ASSUMED[field_].value) if limit is None else limit,
                            "kg" if what == "weight" else "mm",
                            field_ if limit is None else ""))  # fmt: skip
    return Place("lift", e.name, f"{one} to {other}", at, tuple(checks))


def _slopes(f: FloorWay, load: Load, want: HallWayIn) -> list[Place]:
    """The ramps on a floor's part of the way, and each step that no ramp takes up."""
    limit, assumed = (load.slope_pct, "") if load.slope_pct else want.value("slope_pct")
    most, _ = want.value("step_mm")
    out = []

    def ramp(name: str, at: tuple[float, float], rise: float, run: float) -> None:
        slope = Check("slope", round(100 * rise / run, 2), limit, "%", assumed)
        out.append(Place("ramp", name, f.story, at, (slope,)))

    for r in f.ramps:
        ramp(r.name, ((r.box[0] + r.box[2]) / 2, (r.box[1] + r.box[3]) / 2), r.rise_mm, r.run_mm)
    spots = {p.name: p.at for p in f.places if p.kind == "door"}
    spots |= {name: at for name, at, _ in f.rooms if name not in spots}
    taken: dict[str, float] = {}
    for x in want.ramp:
        if x.at in spots:
            ramp(f"Ramp at {x.at}", spots[x.at], x.rise_mm, x.run_mm)
            taken[x.at] = taken.get(x.at, 0.0) + x.rise_mm
    up = sum(r.rise_mm for r in f.ramps)

    def step(name: str, at: tuple[float, float], rise: float, near: Iterable[str]) -> None:
        nonlocal up
        for k in near:
            used = min(taken.get(k, 0.0), rise)
            taken[k] = taken.get(k, 0.0) - used
            rise -= used
        used = min(up, rise)
        up, rise = up - used, rise - used
        out.append(Place("step", name, f.story, at, (Check("step", round(rise, 1), most),)))

    doors = [p for p in f.places if p.kind == "door"]
    for (a, _, low), (b, at, high) in pairwise(f.rooms):
        if abs(high - low) > 0.5:
            step(b, at, abs(high - low), (a, b, *(d.name for d in doors if _near(d.at, at))))
    for e in want.step:
        if e.at in spots:
            step(e.at, spots[e.at], e.rise_mm, (e.at,))
    return out


def _near(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) < 2000


def _floors(f: FloorWay, load: Load, want: HallWayIn) -> list[Place]:
    """Each room's floor under one wheel and under the load, with the floor before and behind it
    that helps to carry it, as ``planning.structural_loads`` has it for a row of cabinets."""
    rule = by_slug("structural_loads", "rule")
    impact, share_mm = rule["impact"]["value"], rule["aisle-share-mm"]["value"]
    wheel = round(load.wheel_kn * impact, 2)
    spread = round(load.weight_kg * STANDARD_GRAVITY / 1000
                   / ((load.length_mm + 2 * share_mm) * load.width_mm / 1e6), 2)  # fmt: skip
    out, seen = [], set()
    for name, at, _ in f.rooms:
        if name in seen:
            continue
        seen.add(name)
        said = next((x for x in want.floor if fnmatchcase(name, x.room)), WayFloor(name))
        checks = []
        for what, value, given, field_, unit in (
            ("wheel", wheel, said.rolling_kn, "rolling_kn", "kN"),
            ("spread", spread, said.distributed_kn_m2, "distributed_kn_m2", "kN/m²"),
        ):
            limit = given if given is not None else float(ASSUMED[field_].value)
            checks.append(Check(what, value, limit, unit, field_ if given is None else ""))
        out.append(Place("floor", name, f.story, at, tuple(checks)))
    return out
