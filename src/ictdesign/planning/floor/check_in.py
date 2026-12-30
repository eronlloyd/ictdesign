"""Which door people check in at: the best of several, or a new one where a corridor ends (#994).

In a building, the doors stay where they are, but which of them people come in by may be open. In a
room that has no model yet, even the door's place may be. ``HallCheckIn`` is the
``[doors.check_in]`` table of a hall's file: the doors to choose ``among``, or none, for a new door
of ``width_mm`` in the middle of one end of a corridor. ``CheckInChoice`` tries each in a layout:

* it leaves out a door that breaks a rule: one too narrow or too far off its corridor's middle, one
  that a load of equipment doesn't fit through, or one that breaks a limit on a walk;
* it ranks the others: by how many cabinets the equipment can't reach, by any goal on a walk, by the
  walk to the pods on average, and by the longest route of the equipment.

``planning.floor.search`` does so for each layout it measures a walk in, so that every layout is
judged with its own best door.

>>> from ictdesign.planning.floor.hall_file import example, HallDoors
>>> from ictdesign.planning.floor.search import search
>>> hall = replace(example(), doors=HallDoors(check_in=HallCheckIn(among=("Way in", "Exit"))))
>>> found = search(**hall.request(), target_value=8)
>>> choice = hall.check_in_choice()
>>> for t in choice.tried(found.best.layout, hall.ruleset()):
...     print(t.door, "|", t.where, "|", round(t.mean_m, 1), "m |", t.problems)
Way in | west wall | 23.3 m | ()
Exit | east wall | 23.5 m | ()
>>> [k.name for k in found.best.layout.floor.keepouts if "check-in" in k.uses]
['Way in']
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from ...geometry.plan import Box, bounding_box, boxes_overlap
from ...precision import fmt
from ...spaces.floor import Keepout, Layout, rect
from .doors import (
    CHECK_IN,
    EMERGENCY,
    EQUIPMENT,
    DoorLimits,
    DoorUse,
    Use,
    Wall,
    _doors,
    _lanes,
    check_doors,
    door_ways,
    pod_walks,
    with_uses,
)
from .equipment import Load, equipment_routes
from .rows import Spacing
from .rules import RuleError, RuleSet, _take

if TYPE_CHECKING:
    from .rules import Goal, Limit

__all__ = ["CheckInChoice", "HallCheckIn", "TriedDoor", "corridor_ends"]

_WALKS = ("walk_m", "check_in_walk_m")
WALL_MM = 100.0  # how deep a new door's opening is drawn, inside the room


@dataclass(frozen=True, slots=True)
class HallCheckIn:
    """The doors the check-in door may be, by name (``among``), ``*`` standing for any letters; the
    best gets ``use``, and the others keep their own, or are emergency exits. With none, a room
    without a building model gets a new door called ``name``, ``width_mm`` wide."""

    among: tuple[str, ...] = ()
    use: tuple[Use, ...] = ("check-in",)
    name: str = "Check-in"
    width_mm: float = 1200
    height_mm: float | None = None

    def __post_init__(self) -> None:
        if CHECK_IN not in self.use or EMERGENCY in self.use:
            raise RuleError("doors.check_in: its use is check-in, and equipment too if cabinets "
                            "come in by it.")  # fmt: skip
        if not self.width_mm > 0:
            raise RuleError("doors.check_in.width_mm: over 0.")


@dataclass(frozen=True, slots=True)
class TriedDoor:
    """A door that was tried for check-in, and ``where`` it is: the walk to a pod on average
    (``mean_m``) and at most (``longest_m``), the longest route of the equipment that comes in by it
    (``route_m``) and how many cabinets that doesn't reach (``cut_off``), and the ``problems`` that
    rule it out."""

    door: str
    where: str
    mean_m: float
    longest_m: float
    route_m: float
    cut_off: int
    problems: tuple[str, ...]


def corridor_ends(layout: Layout, width_mm: float) -> list[tuple[str, Box]]:
    """The places for a door this wide in the middle of a corridor's end, clear of the doors,
    columns and other things there.

    Parameters
    ----------
    layout
        The layout, with its cabinets.
    width_mm
        How wide the door is.

    Returns
    -------
    list[tuple[str, Box]]
        Which end of which corridor, and the opening.
    """
    taken = [bounding_box(k.outline) for k in layout.floor.keepouts if k.on_floor]
    out: dict[Box, str] = {}
    for lane in _lanes(layout):
        if lane.kind != "corridor":
            continue
        n, box = lane.axis, lane.box
        low, high = box[1 - n], box[3 - n]
        if high - low < width_mm:
            continue
        side = round((low + high - width_mm) / 2)
        for end, name in ((box[n], ("west", "north")[n]),
                          (box[n + 2] - WALL_MM, ("east", "south")[n])):  # fmt: skip
            a, b = (end, side) if n == 0 else (side, end)
            w, d = (WALL_MM, width_mm) if n == 0 else (width_mm, WALL_MM)
            place = a, b, a + w, b + d
            if place not in out and not any(boxes_overlap(place, t) for t in taken):
                out[place] = f"{name} end of {lane.name}"
    return [(where, place) for place, where in out.items()]


@dataclass(frozen=True)
class CheckInChoice:
    """How to choose the check-in door of a layout: what the file ``want``s, what it says of the
    ``uses`` of doors, the walls to have ``no_doors_on``, and the ``loads`` that come in by it."""

    want: HallCheckIn
    uses: tuple[DoorUse, ...] = ()
    no_doors_on: tuple[Wall, ...] = ()
    loads: tuple[Load, ...] = ()

    def base(self, layout: Layout) -> Layout:
        """A layout with no check-in door chosen: every door with its own use, or else an emergency
        exit, and without the new one.

        Parameters
        ----------
        layout
            The layout, chosen in or not.

        Returns
        -------
        Layout
            A copy.

        Raises
        ------
        RuleError
            There is no door of a name in ``among``, or in the uses.
        """
        want, floor = self.want, layout.floor
        kept = [k for k in floor.keepouts
                if want.among or k.kind != "door" or k.name != want.name]  # fmt: skip
        layout = replace(layout, floor=replace(floor, keepouts=kept))
        doors = _doors(layout)
        for name in want.among:
            if not any(name == k.name or fnmatchcase(k.name, name) for k in doors):
                raise RuleError(f"check_in: no door is called {name}; the doors are: "
                                f"{', '.join(k.name for k in doors) or 'none'}.")  # fmt: skip
        said = [u.name for u in self.uses]
        rest = tuple(DoorUse(k.name, ("emergency",)) for k in doors
                     if not any(k.name == n or fnmatchcase(k.name, n) for n in said))  # fmt: skip
        return with_uses(layout, (*self.uses, *rest))

    def _candidates(self, base: Layout) -> list[tuple[str, str, Layout]]:
        """Each door it may be, where it is, and the layout with it."""
        want, floor, out = self.want, base.floor, []

        def with_(keepouts: list[Keepout]) -> Layout:
            return replace(base, floor=replace(floor, keepouts=keepouts))

        if not want.among:
            access = "restricted"
            for where, (a, b, c, d) in corridor_ends(base, want.width_mm):
                new = Keepout(want.name, rect(a, b, c - a, d - b), "door", z_max_mm=want.height_mm,
                              uses=want.use, access=access)  # fmt: skip
                out.append((want.name, where, with_([*floor.keepouts, new])))
            return out
        walls = {w.door: w.wall for w in door_ways(base)}
        for k in _doors(base):
            if any(k.name == n or fnmatchcase(k.name, n) for n in want.among):
                made = [replace(x, uses=want.use) if x is k else x for x in floor.keepouts]
                out.append((k.name, f"{walls[k.name]} wall", with_(made)))
        return out

    def _try(self, door: str, where: str, layout: Layout, rules: RuleSet, quick: bool
             ) -> tuple[tuple[float, ...], TriedDoor]:  # fmt: skip
        """A door's place in the ranking, and what it is like; ``quick`` measures no more of one
        that breaks a rule."""
        wide = Spacing.of(rules).corridor_mm[1]
        wrong = [p.message for p in check_doors(layout, DoorLimits.of(rules), widest_mm=wide,
                                                no_doors_on=self.no_doors_on)
                 if door in p.refs]  # fmt: skip
        mean = longest = route = 0.0
        cut, goals = 0, list[float]()

        def made() -> tuple[tuple[float, ...], TriedDoor]:
            tried = TriedDoor(door, where, mean, longest, route, cut, tuple(dict.fromkeys(wrong)))
            return (len(wrong), cut, *goals, round(mean, 3), route), tried

        if wrong and quick:
            return made()
        try:
            for x in rules.limits:
                if x.measure in _WALKS and not x.met(got := _take(x, layout)):
                    wrong.append(f"{x.name}: {fmt(got, 'walk_m', places=1)} with {door}.")
                    if quick:
                        return made()
            inside = pod_walks(layout)
            mean, longest = inside.mean_m, inside.longest[1].length_m
            goals = [_less(g, _take(g, layout)) for g in rules.goals if g.measure in _WALKS]
        except RuleError as e:
            wrong += str(e).splitlines()
        if EQUIPMENT in self.want.use:
            own = [k.name for k in _doors(layout) if EQUIPMENT in k.uses]
            for load in self.loads:
                ways = equipment_routes(layout, load, own)
                wrong += [p.message for p in ways.door_problems
                          if p.severity == "error" and door in p.refs]  # fmt: skip
                cut += len(ways.cut_off)
                route = max(route, ways.longest.length_m if ways.longest else 0.0)
        return made()

    def _all(self, layout: Layout, rules: RuleSet, quick: bool = False
             ) -> list[tuple[tuple[float, ...], TriedDoor, Layout]]:  # fmt: skip
        base = self.base(layout)
        got = [(*self._try(d, where, made, rules, quick), made)
               for d, where, made in self._candidates(base)]  # fmt: skip
        return sorted(got, key=lambda e: (bool(e[1].problems), e[0]))

    def tried(self, layout: Layout, rules: RuleSet) -> tuple[TriedDoor, ...]:
        """Every door that was tried, best first, and those that break a rule last.

        Parameters
        ----------
        layout
            A layout.
        rules
            Its rules.

        Returns
        -------
        tuple[TriedDoor, ...]
            The doors.
        """
        return tuple(t for _, t, _ in self._all(layout, rules))

    def settle(self, layout: Layout, rules: RuleSet) -> Layout:
        """A layout with its best check-in door. With none that keeps the rules it has no check-in
        door, and ``doors.check_doors`` says so.

        Parameters
        ----------
        layout
            A layout.
        rules
            Its rules.

        Returns
        -------
        Layout
            A copy with the door's use, or with the new door.
        """
        every = self._all(layout, rules, quick=True)
        if every and not every[0][1].problems:
            return every[0][2]
        return self.base(layout)


def _less(rule: Goal | Limit, value: float) -> float:
    """A goal's value, as a number of which less is better."""
    return -value if getattr(rule, "want", "least") == "most" else value
