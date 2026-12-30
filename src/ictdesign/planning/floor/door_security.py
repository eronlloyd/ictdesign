"""The hardware, locks, readers and wiring of a planned hall's doors (#994, #980).

A hall's file says what each door is for (``planning.floor.doors``). Its ``[security]`` table
(``DoorSecurity``) adds how each is secured, and ``secure`` works it out:

* a **hardware set** for each door from its use: a reader and an electric lock at the check-in door,
  a push bar, no trim outside and an alarm at an emergency exit. The sets are our own proposal, from
  ``data/hall_door_security.toml``, and the file can name another lock, reader or set for any door;
* the **rules for ways out** (``security.egress``), so that the hall can always be left from inside,
  with the number of people the floor area allows when the file doesn't give one;
* what **doesn't fit** a door (``security.fit``): too narrow, too low, or a door that slides;
* the **camera** at the check-in door (``planning.floor.cameras``): whether it sees a face there in
  enough detail;
* the **controller**, its ports, power supply and battery, and the cable from each door to it.

>>> from ictdesign.planning.floor.doors import DoorUse, with_uses
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> way_in = Keepout("D1", rect(0, 500, 100, 1000), "door")
>>> out = Keepout("D2", rect(19_900, 8500, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 20_000, 10_000), [way_in, out]))
>>> room = with_uses(room, [DoorUse("D1", ("check-in",)), DoorUse("*", ("emergency",))])
>>> found = secure(room, DoorSecurity(camera=""))
>>> [(d.name, d.hardware.name, d.lock, len(d.door.readers)) for d in found.doors]
[('D1', 'CI', 'electrified-lock', 1), ('D2', 'EX', 'exit-only', 0)]
>>> found.people, found.problems
(8, ())
>>> magnet = HallDoor("D2", set="M")
>>> wrong = HardwareSet("M", (Hardware("hinge", quantity=3), Hardware("electromagnetic-lock")))
>>> for p in secure(room, DoorSecurity(camera="", door=(magnet,), set=(wrong,))).problems:
...     print(p.kind, "|", p.message)
... # doctest: +ELLIPSIS
electromagnetic-lock | Door D2: a magnetic lock needs a release: ... (IBC 2021 1010.2.14).
no-power-supply | Set M has electrified hardware but no power supply.

The rules cited still need validation (pending), and the authority having jurisdiction always wins.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from functools import cache
from glob import escape
from typing import TYPE_CHECKING, Any, Literal

from ...data import rows
from ...geometry.plan import Point, bounding_box
from ...precision import at_least, fmt
from ...problems import Problem
from ...security import access, egress, fit, lock_power, schedule, wiring
from ...security.coverage import pixel_density
from ...security.doors import (
    DoorError,
    Hardware,
    HardwareSet,
    Opening,
    handing,
)
from ...security.video import task
from ...spaces.floor import Keepout, Layout
from .doors import CHECK_IN, EMERGENCY, EQUIPMENT, DoorUse
from .hang import Spot, central_rack
from .rules import RuleError
from .walks import _doorstep

if TYPE_CHECKING:
    from .cameras import CameraPlan

__all__ = ["AccessController", "DoorSecurity", "HallDoor", "SecuredDoor", "SecuredHall",
           "secure"]  # fmt: skip

OPEN = "open"
_SWINGS_OUT = 50  # people: from here an egress door swings the way they leave (egress door-swing)
IN_THE_DOORWAY_MM = 300.0  # where a face is seen, inside the wall
_MADE_TO_SWING = ("hinge", "continuous-hinge", "power-transfer", "flush-bolt", "exit-device",
                  "closer")  # fmt: skip
Side = Literal["left", "right"]


@dataclass(frozen=True, slots=True)
class HallDoor:
    """How the doors called ``name`` are secured, where that differs from their use's usual. ``*``
    stands for any letters; a door's own name goes before a name with ``*`` in it, and then the
    first that fits. ``set`` names one of the hall's own hardware sets, which has everything on the
    door; or ``lock`` is one of ``data/hall_door_security.toml``. ``reader`` is ``osdp``,
    ``wiegand`` or ``none``. ``hinge`` is the side its hinges are on, seen from outside the hall."""

    name: str
    set: str = ""
    lock: str = ""
    reader: Literal["", "osdp", "wiegand", "none"] = ""
    hinge: Literal["", "left", "right"] = ""
    leaves: int | None = None
    height_mm: float | None = None
    fire_rating_min: int = 0

    def __post_init__(self) -> None:
        if self.set and self.lock:
            raise RuleError(f"security: door {self.name}: a set has its own lock, so leave lock "
                            "out, or set.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class AccessController:
    """The controller the doors are wired to: its reader ports, inputs and outputs, and the
    ``doors`` it is licensed for (0 for no limit); its power supply, rated ``supply_a`` over
    ``supply_outputs`` fused outputs, one for each door, with a battery of ``battery_ah`` for the
    UL 294 ``standby`` level. It is in one of the cabinets that ``rack`` names, ``*`` standing for
    any letters, the one with the least cable to the doors; or outside the
    hall, at the end of ``outside_m`` of cable from every door."""

    readers: int
    inputs: int
    outputs: int
    supply_a: float
    supply_outputs: int
    battery_ah: float
    name: str = "Access controller"
    doors: int = 0
    rack: tuple[str, ...] = ()
    outside_m: float | None = None
    voltage_v: float = 24.0
    standby: str = "II"
    wire: str = "18 AWG Cu"

    def __post_init__(self) -> None:
        if bool(self.rack) == (self.outside_m is not None):
            raise RuleError("security.controller: say which cabinets it may be in (rack), or how "
                            "much cable there is to it outside the hall (outside_m).")  # fmt: skip


@dataclass(frozen=True, slots=True)
class DoorSecurity:
    """How a hall's doors are secured. ``door`` and ``set`` are what differs from the usual. A set
    named as one of ours (``CI``, ``EX``, ``EQ`` or ``OP``) takes its place everywhere.

    ``occupancy`` is the hall's group in the building code and ``people`` how many it is for; when
    that isn't given, it is the floor's area over ``area_per_person_m2``. A door wider than
    ``widest_leaf_mm`` is a pair, and ``door_height_mm`` stands in where nothing says how high one
    is. ``camera`` is the task (``security.video``) the check-in door's camera has to serve, empty
    for none."""

    door: tuple[HallDoor, ...] = ()
    set: tuple[HardwareSet, ...] = ()
    occupancy: str = "B"
    people: int | None = None
    area_per_person_m2: float = 27.9
    sprinklers: bool = True
    reader: Literal["osdp", "wiegand"] = "osdp"
    hinge: Side = "right"
    door_height_mm: float = 2134
    widest_leaf_mm: float = 1219
    camera: str = "identify"
    controller: AccessController | None = None

    def __post_init__(self) -> None:
        if self.camera:
            task(self.camera)
        if self.occupancy not in egress.OCCUPANCIES:
            raise RuleError(f"security.occupancy: one of {', '.join(egress.OCCUPANCIES)}, "
                            f"not {self.occupancy}.")  # fmt: skip
        if min(self.area_per_person_m2, self.door_height_mm, self.widest_leaf_mm) <= 0:
            raise RuleError("security: every size is over 0.")
        if self.people is not None and self.people < 0:
            raise RuleError("security.people: 0 or more.")

    def mirrored(self, names: Mapping[str, str] | None = None) -> DoorSecurity:
        """The same for a hall that is this one's mirror image: every door keeps its set, and its
        hinges are on the other side.

        Parameters
        ----------
        names
            What each door is called there, by its name here. One that is left out keeps its name.

        Returns
        -------
        DoorSecurity
            The other hall's.
        """
        other: dict[str, Any] = {"left": "right", "right": "left", "": ""}
        doors = tuple(replace(d, name=(names or {}).get(d.name, d.name), hinge=other[d.hinge])
                      for d in self.door)  # fmt: skip
        return replace(self, door=doors, hinge=other[self.hinge])


@dataclass(frozen=True, slots=True)
class SecuredDoor:
    """A door as it is to be built: its ``use``, its ``door`` (the opening, hardware set and
    readers), the ``lock`` its set has when it is one of ours, which way it ``swing``s (``in``,
    ``out`` or ``sliding``), and the names of what was ``assumed``. ``at`` is the middle of its
    opening and ``inward`` the way into the hall. Its cable goes to ``rack``, or outside the hall
    when that is empty, and is ``cable_m`` long; None with no controller."""

    use: str
    door: access.Door
    lock: str
    swing: str
    assumed: tuple[str, ...]
    at: Point
    inward: Point
    rack: str = ""
    cable_m: float | None = None

    @property
    def name(self) -> str:
        """The door's name."""
        return self.door.tag

    @property
    def opening(self) -> Opening:
        """The opening, as a door schedule lists it."""
        return self.door.opening

    @property
    def hardware(self) -> HardwareSet:
        """Its hardware set."""
        return self.door.hardware

    @property
    def hinge_at(self) -> Point:
        """The jamb its hinges are on."""
        (x, y), (ix, iy) = self.at, self.inward
        side = self.opening.width_mm / 2 * (1 if self.opening.hinge == "right" else -1)
        return x - iy * side, y + ix * side

    def cables(self, controller: str) -> list[wiring.Cable]:
        """The cables from the door to the controller.

        Parameters
        ----------
        controller
            The controller's name.

        Returns
        -------
        list[security.wiring.Cable]
            One for each device on the door; none without a controller.
        """
        if self.cable_m is None:
            return []
        end = f"{controller}, {self.rack or 'outside the hall'}"
        return wiring.cables(self.door, length_m=self.cable_m, source_end=end)


@dataclass(frozen=True, slots=True)
class SecuredHall:
    """A hall's ``doors`` as they are to be built, how many ``people`` they were checked for,
    whether that number is ``people_assumed``, and the ``problems``."""

    want: DoorSecurity
    doors: tuple[SecuredDoor, ...]
    people: int
    people_assumed: bool
    problems: tuple[Problem, ...]

    @property
    def schedule(self) -> schedule.Schedule:
        """The door schedule and its hardware sets."""
        sets = {d.hardware.name: d.hardware for d in self.doors}
        return schedule.Schedule(tuple(d.opening for d in self.doors), tuple(sets.values()))

    @property
    def points(self) -> access.Points:
        """The reader ports, inputs and outputs the doors take."""
        return sum((d.door.points for d in self.doors), access.Points())

    @property
    def circuits(self) -> tuple[lock_power.Circuit, ...]:
        """The lock supply's circuits: one for each door that draws power. Without a controller,
        their wires have no length."""
        c = self.want.controller
        volts, wire = (c.voltage_v, c.wire) if c else (24.0, "18 AWG Cu")
        loads = [(d, lock_power.door_loads(d.door, voltage_v=volts)) for d in self.doors]
        some = [(d, x) for d, x in loads if any(e.current_a for e in x)]
        return tuple(lock_power.Circuit(n, wire, d.cable_m or 0.0, tuple(x))
                     for n, (d, x) in enumerate(some, 1))  # fmt: skip

    def cables(self) -> list[wiring.Cable]:
        """Every cable from a door to the controller; none without a controller."""
        c = self.want.controller
        return [x for d in self.doors for x in d.cables(c.name)] if c else []


@cache
def _sets() -> dict[str, dict[str, Any]]:
    return {r["slug"]: r for r in rows("hall_door_security", "set")}


@cache
def _locks() -> dict[str, dict[str, Any]]:
    return {r["slug"]: r for r in rows("hall_door_security", "lock")}


def secure(layout: Layout, want: DoorSecurity, *, uses: Sequence[DoorUse] = (),
           cameras: CameraPlan | None = None) -> SecuredHall:  # fmt: skip
    """The hardware, readers and wiring of every door, and what is wrong with them.

    Parameters
    ----------
    layout
        The hall as it is to be built, with its doors' uses (``doors.with_uses``).
    want
        How its doors are secured.
    uses
        What its file says of the doors, for the way each one opens.
    cameras
        Its cameras, for the one at the check-in door.

    Returns
    -------
    SecuredHall
        The doors, in the layout's order, and the problems.

    Raises
    ------
    RuleError
        A door has no use, or the file names a door, a set, a lock or a part there is none of. The
        message names every one.
    """
    doors = [k for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]
    _known(doors, want)
    people = want.people
    if people is None:
        people = math.ceil(layout.floor.area_m2 / want.area_per_person_m2)
    kept: dict[tuple[Any, ...], HardwareSet] = {}
    made = _with_cables(layout, [_one(layout, k, want, uses, kept) for k in doors], want)
    found = SecuredHall(want, tuple(made), people, want.people is None, ())
    problems = [*_ways_out(found), *_fits(found), *_sets_wrong(found),
                *_seen(layout, found, cameras), *_wired(found)]  # fmt: skip
    return replace(found, problems=tuple(problems))


def _with_cables(layout: Layout, doors: list[SecuredDoor], want: DoorSecurity
                 ) -> list[SecuredDoor]:  # fmt: skip
    """The doors with how long the cable of each is to the controller."""
    c = want.controller
    if c is None:
        return doors
    rack, long = "", (c.outside_m or 0.0,) * len(doors)
    if c.rack:
        wired = [d for d in doors if d.door.points != access.Points()] or doors
        spots = [Spot(d.at, d.opening.height_mm) for d in doors]
        rack, _ = central_rack(layout, c.rack, [Spot(d.at, d.opening.height_mm) for d in wired])
        if not rack:
            raise RuleError(f"security.controller: no cabinet is called "
                            f"{' or '.join(c.rack)}.")  # fmt: skip
        _, long = central_rack(layout, (escape(rack),), spots)
    return [replace(d, rack=rack, cable_m=m, door=replace(
                d.door, readers=tuple(replace(r, length_m=m) for r in d.door.readers)))
            for d, m in zip(doors, long, strict=True)]  # fmt: skip


def _known(doors: Sequence[Keepout], want: DoorSecurity) -> None:
    """Stop where the file names what there is none of."""
    if blank := [k.name for k in doors if not k.uses]:
        raise RuleError(f"security: say in [doors] what {' and '.join(blank)} "
                        f"{'is' if len(blank) == 1 else 'are'} for.")  # fmt: skip
    names, wrong = [k.name for k in doors], []
    own = [s.name for s in want.set]
    for d in want.door:
        if not any(d.name == n or fnmatchcase(n, d.name) for n in names):
            wrong.append(f"security: no door is called {d.name}; there are: "
                         f"{', '.join(names)}.")  # fmt: skip
        if d.set and d.set not in own:
            there = f"there are: {', '.join(own)}" if own else "the file has none"
            wrong.append(f"security: door {d.name}: no set is called {d.set}; {there}.")
        if d.lock and d.lock not in _locks():
            wrong.append(f"security: door {d.name}: no lock is called {d.lock}; there are: "
                         f"{', '.join(_locks())}.")  # fmt: skip
    wrong += [f"security: two sets are called {n}." for n in dict.fromkeys(own)
              if own.count(n) > 1]  # fmt: skip
    if wrong:
        raise RuleError("\n".join(wrong))


def _use(k: Keepout) -> str:
    """The use of a door that decides its hardware."""
    if k.access == OPEN:
        return OPEN
    return next(u for u in (EMERGENCY, CHECK_IN, EQUIPMENT) if u in k.uses)


def _of(name: str, every: Sequence[Any]) -> Any:
    """What the file says of a door: by its own name, or else by the first name with a ``*``."""
    return next((d for d in every if d.name == name), None) or next(
        (d for d in every if fnmatchcase(name, d.name)), None)  # fmt: skip


def _one(layout: Layout, k: Keepout, want: DoorSecurity, uses: Sequence[DoorUse],
         kept: dict[tuple[Any, ...], HardwareSet]) -> SecuredDoor:  # fmt: skip
    mine: HallDoor = _of(k.name, want.door) or HallDoor(k.name)
    inside_, wall = _doorstep(bounding_box(k.outline), layout.floor.outline, 1)
    inward = round(inside_[0] - wall[0]) + 0.0, round(inside_[1] - wall[1]) + 0.0
    a, b, c, d = bounding_box(k.outline)
    wide = d - b if inward[0] else c - a
    assumed = []
    high = k.z_max_mm or mine.height_mm
    if not high:
        high, assumed = want.door_height_mm, ["height"]
    leaves = mine.leaves
    if leaves is None:
        leaves = 1 if at_least(want.widest_leaf_mm, wide) else 2
        assumed.append("leaves")
    said = _of(k.name, uses)
    swing = said.swing if said else ""
    if not swing:
        swing = "out"
        assumed.append("swing")
    if not mine.hinge and swing != "sliding":
        assumed.append("hinge")
    hinge: Side = mine.hinge or want.hinge
    use = _use(k)
    ours = _sets()[use]
    own = {s.name: s for s in want.set}
    lock = ""
    if mine.set:
        hardware = own[mine.set]
    elif ours["name"] in own and not mine.lock:
        hardware = own[ours["name"]]
    else:
        lock = mine.lock or ours["lock"]
        if not mine.lock:
            assumed.append("hardware")
        hardware = _usual(use, lock, leaves, high, kept)
    try:
        opening = Opening(k.name, width_mm=wide, height_mm=high, leaves=leaves,
                          fire_rating_min=mine.fire_rating_min,
                          handing=handing(hinge, "away" if swing == "in" else "toward"),
                          from_space="outside", to_space=layout.floor.name,
                          hardware_set=hardware.name)  # fmt: skip
    except DoorError as e:
        raise RuleError(f"security: door {e}") from None
    asked = mine.reader or (want.reader if ours["reader"] else "none")
    if not mine.reader and asked != "none":
        assumed.append("reader")
    readers = () if asked == "none" else (access.Reader(asked, length_m=0.0),)
    return SecuredDoor(use, access.Door(opening, hardware, readers), lock, swing, tuple(assumed),
                       wall, inward)  # fmt: skip


def _usual(use: str, lock: str, leaves: int, high_mm: float,
           kept: dict[tuple[Any, ...], HardwareSet]) -> HardwareSet:  # fmt: skip
    """The set of a use with a lock, for leaves of a height. Doors that take the same share it, and
    others get a number after its name."""
    ours, how = _sets()[use], _locks()[lock]
    hinges = schedule.hinges_for(high_mm)
    key = use, lock, leaves, hinges
    if key in kept:
        return kept[key]
    items = []
    for x in (*ours["items"], *how["items"], *(ours["pair"] if leaves > 1 else ())):
        x = dict(x)
        if x["category"] == "hinge":
            x["quantity"] = hinges * leaves
        elif x["category"] in ("exit-device", "closer", "door-position-switch"):
            x["quantity"] = leaves
        items.append(Hardware(**x))
    n = sum(k[0] == use for k in kept)
    kept[key] = HardwareSet(ours["name"] + (f"-{n + 1}" if n else ""), tuple(items),
                            fire_alarm_release=how["fire_alarm_release"])  # fmt: skip
    return kept[key]


def _said(p: Problem) -> Problem:
    """A problem of ``security``, as one of the hall's: with the clause it rests on."""
    text = p.message.replace("Opening ", "Door ", 1)
    if p.source.startswith(("IBC", "NFPA")):
        text = f"{text.removesuffix('.')} ({p.source})."
    return Problem(p.kind, text, p.refs, p.severity, p.source)


def _ways_out(found: SecuredHall) -> list[Problem]:
    """What keeps people from leaving."""
    want, out = found.want, []
    use = egress.Use(want.occupancy, found.people, sprinklers=want.sprinklers)
    swing = egress.rule("door-swing")
    for d in found.doors:
        out += [_said(p) for p in egress.check(d.opening, d.hardware, use)]
        if d.swing == "in" and (found.people >= _SWINGS_OUT or want.occupancy == "H"):
            out.append(Problem("door-swing", f"Door {d.name} swings into the hall; with "
                               f"{found.people} people it has to swing the way they leave "
                               f"({swing.cite}).", (d.name,), source=swing.cite))  # fmt: skip
    return out


def _fits(found: SecuredHall) -> list[Problem]:
    """What doesn't fit a door."""
    low = next(r for r in rows("hall_door_security", "limit") if r["slug"] == "min-clear-height")
    out = []
    for d in found.doors:
        out += [_said(p) for p in fit.check(d.opening, d.hardware)
                if p.kind != "clear-width" or d.swing != "sliding"]  # fmt: skip
        if not at_least(d.opening.height_mm, low["value_mm"]):
            out.append(Problem("door-height", f"Door {d.name} is "
                               f"{fmt(d.opening.height_mm, 'height_mm', commas=False)} high; a "
                               f"way out needs {low['value_mm']} mm ({low['clause']}).",
                               (d.name,), source=low["source"]))  # fmt: skip
        if d.swing == "sliding":
            wrong = [h.kind.name.lower() for h in d.hardware.ordered
                     if h.category in _MADE_TO_SWING]  # fmt: skip
            if wrong:
                out.append(Problem("door-kind", f"Door {d.name} slides, and its set "
                                   f"{d.hardware.name} has parts for a door that swings: "
                                   f"{', '.join(wrong)}.", (d.name,)))  # fmt: skip
    return out


def _sets_wrong(found: SecuredHall) -> list[Problem]:
    """What is missing from a set, or wrong in it. A door that slides has no hinges to count."""
    slides = {d.name for d in found.doors if d.swing == "sliding"}
    return [_said(p) for p in schedule.check(found.schedule)
            if not (p.kind == "hinges" and p.refs[0] in slides)]  # fmt: skip


def _seen(layout: Layout, found: SecuredHall, cameras: CameraPlan | None) -> list[Problem]:
    """What is wrong with the check-in door's camera."""
    slug = found.want.camera
    if not slug:
        return []
    need, out = task(slug), []
    for k in layout.floor.keepouts:
        if k.kind != "door" or CHECK_IN not in k.uses:
            continue
        there = [c for c in cameras.cameras if c.job == k.name] if cameras else []
        if not there:
            out.append(Problem("door-camera", f"No camera watches {k.name}, where people check "
                               "in: give the hall [cameras].", (k.name,)))  # fmt: skip
            continue
        person, _ = _doorstep(bounding_box(k.outline), layout.floor.outline, IN_THE_DOORWAY_MM)
        got = pixel_density([c.placement for c in there], person) or 0.0
        if not at_least(got, need.px_per_m):
            out.append(Problem("door-camera", f"{there[0].name} sees a face at {k.name} at "
                               f"{got:.0f} pixels per meter; to {slug} someone takes "
                               f"{need.px_per_m:g}.", (there[0].name, k.name),
                               source=need.source))  # fmt: skip
    return out


def _wired(found: SecuredHall) -> list[Problem]:
    """What the controller, its supply and its wires can't do."""
    c = found.want.controller
    if c is None:
        return []
    try:
        panel = access.Controller(c.name, readers=c.readers, inputs=c.inputs, outputs=c.outputs,
                                  doors=c.doors)  # fmt: skip
        supply = lock_power.Supply(f"{c.name} supply", voltage_v=c.voltage_v, rated_a=c.supply_a,
                                   outputs=c.supply_outputs, battery_ah=c.battery_ah)  # fmt: skip
        controlled = [d.door for d in found.doors if d.door.points != access.Points()]
        wrong = [*access.check(panel, controlled),
                 *lock_power.check(supply, found.circuits, standby=c.standby)]  # fmt: skip
    except (DoorError, ValueError) as e:
        raise RuleError(f"security.controller: {e}") from None
    return [_said(p) for p in wrong]
