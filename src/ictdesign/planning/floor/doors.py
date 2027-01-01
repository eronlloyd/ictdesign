"""What a hall's doors are for, who may use them, and how far the pods are from the way in (#994).

The building says where the doors are. ``with_uses`` adds what each one is for (``DoorUse``):

* ``check-in``: the one way in and out for people;
* ``emergency``: a way out only;
* ``equipment``: where cabinets come in, which the check-in door may be too;

and its access: ``restricted``, locked from outside and free to leave from inside, unless told
otherwise. Every door stays a way out, so ``planning.floor.walks`` goes to all of them.

``check_doors`` says what is wrong: no check-in door or more than one, a door that doesn't open onto
a corridor or stands too far off its middle, a door in a wall that should have none, and a check-in
door too narrow for the cabinets that come in through it. A door opens onto what is straight ahead
of it, beyond any corridor along its own wall. ``pod_walks`` gives the walk from the check-in door
to every pod.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> way_in = Keepout("D1", rect(0, 500, 100, 1500), "door")
>>> out = Keepout("D2", rect(19_900, 8500, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 20_000, 10_000), [way_in, out]))
>>> uses = [DoorUse("D1", ("check-in", "equipment")), DoorUse("*", ("emergency",))]
>>> known = with_uses(room, uses)
>>> [(k.name, k.uses, k.access) for k in known.floor.keepouts][1]
('D2', ('emergency',), 'restricted')
>>> check_doors(known)
[]
>>> print(check_doors(known, DoorLimits(check_in_mm=1600))[0].message)
D1 is 1500 mm wide; a check-in door that cabinets come in through needs 1600 mm.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from functools import cached_property
from glob import escape
from typing import Literal

from ...geometry.plan import Box, Point, bounding_box
from ...precision import at_least, fmt, within
from ...problems import Problem
from ...spaces.floor import Keepout, Layout, PlacedRack
from ...spaces.keys import rack_name
from .open_floor import _corridors
from .outline import along_inner_walls, inside_parts, outside, slanted
from .rules import RuleError, RuleSet
from .walks import Walk, _doorstep, _whole, _width, walks

__all__ = ["DoorLimits", "DoorUse", "DoorWay", "PodWalks", "Use", "Wall", "check_doors",
           "check_in_doors", "door_ways", "pod_walks", "with_uses"]  # fmt: skip

Use = Literal["check-in", "emergency", "equipment"]
Wall = Literal["north", "south", "east", "west"]
CHECK_IN, EMERGENCY, EQUIPMENT = "check-in", "emergency", "equipment"


@dataclass(frozen=True, slots=True)
class DoorUse:
    """What the doors called ``name`` are for, and who may use them. ``*`` stands for any letters;
    a door's own name goes before a name with ``*`` in it. ``swing`` is which way it opens, for the
    architect's sheet (``planning.floor.handoff``); the plan keeps no floor for it."""

    name: str
    use: tuple[Use, ...]
    access: Literal["restricted", "open"] = "restricted"
    swing: Literal["", "in", "out", "sliding"] = ""

    def __post_init__(self) -> None:
        if not self.use:
            raise RuleError(f"door {self.name}: say what it is for: check-in, emergency or "
                            "equipment.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class DoorLimits:
    """How far the middle of a door may stand off the middle of its corridor (``off_middle_mm``),
    and the least width of a check-in door that cabinets come in through (``check_in_mm``). What is
    None isn't checked."""

    off_middle_mm: float | None = None
    check_in_mm: float | None = None

    @classmethod
    def of(cls, rules: RuleSet) -> DoorLimits:
        """The limits a rule file sets, both optional: ``door-off-middle`` and ``check-in-door``.

        Parameters
        ----------
        rules
            The rules, from ``rules.load``.

        Returns
        -------
        DoorLimits
            The limits.

        Raises
        ------
        RuleError
            A setting isn't one number of millimeters.
        """
        got: dict[str, float] = {}
        for s in rules.settings:
            if s.id in ("door-off-middle", "check-in-door"):
                if s.unit != "mm" or isinstance(s.value, tuple):
                    raise RuleError(f"{s.id}: give one number in mm")
                got[s.id] = s.value
        return cls(got.get("door-off-middle"), got.get("check-in-door"))


@dataclass(frozen=True, slots=True)
class DoorWay:
    """What a door opens onto: ``onto`` is a ``corridor``, an ``aisle``, ``cabinets`` or ``open
    floor``, with its ``name``. ``wall`` is the side of the hall it is in, ``width_mm`` how wide it
    is, and ``off_mm`` how far its middle is from the corridor's middle, when it has one."""

    door: str
    wall: Wall
    width_mm: float
    onto: Literal["corridor", "aisle", "cabinets", "open floor"]
    name: str = ""
    off_mm: float | None = None


@dataclass(frozen=True)
class PodWalks:
    """The walk between the check-in ``doors`` and each pod: to the front of its nearest cabinet, by
    the pod's name."""

    doors: tuple[str, ...]
    walks: dict[str, Walk]

    @cached_property
    def longest(self) -> tuple[str, Walk]:
        """The farthest pod, and the walk to it."""
        return max(self.walks.items(), key=lambda e: e[1].length_mm)

    @property
    def mean_m(self) -> float:
        """The walk to a pod, on average."""
        return sum(w.length_m for w in self.walks.values()) / len(self.walks)


def _doors(layout: Layout) -> list[Keepout]:
    return [k for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]


def with_uses(layout: Layout, uses: Sequence[DoorUse]) -> Layout:
    """A layout whose doors say what they are for and who may use them.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    uses
        What the doors are for.

    Returns
    -------
    Layout
        A copy with ``uses`` and ``access`` on each door, or the layout itself when there are no
        uses.

    Raises
    ------
    RuleError
        A name is no door's, a door has two uses or accesses that exclude each other, or a door has
        no use. The message names every one, and the doors there are.
    """
    if not uses:
        return layout
    doors, wrong = _doors(layout), []
    there = ", ".join(k.name for k in doors) or "none"
    wrong += [f"No door is called {u.name}." for u in uses
              if not any(u.name == k.name or fnmatchcase(k.name, u.name)
                         for k in doors)]  # fmt: skip
    made: dict[int, Keepout] = {}
    for k in doors:
        mine = [u for u in uses if u.name == k.name]
        mine = mine or [u for u in uses if fnmatchcase(k.name, u.name)]
        use = tuple(dict.fromkeys(x for u in mine for x in u.use))
        access = tuple(dict.fromkeys(u.access for u in mine))
        if not use:
            wrong.append(f"{k.name} has no use, and other doors do.")
        elif EMERGENCY in use and len(use) > 1:
            others = " and ".join(x for x in use if x != EMERGENCY)
            wrong.append(
                f"{k.name} can't be for {others} too: an emergency exit is a way out only."
            )
        elif len(access) > 1:
            wrong.append(f"{k.name} is given two kinds of access: {' and '.join(access)}.")
        else:
            made[id(k)] = replace(k, uses=use, access=access[0])
    if wrong:
        raise RuleError("\n".join([*wrong, f"The doors are: {there}."]))
    keepouts = [made.get(id(k), k) for k in layout.floor.keepouts]
    return replace(layout, floor=replace(layout.floor, keepouts=keepouts))


def check_in_doors(layout: Layout) -> tuple[str, ...]:
    """The names of the doors that are for check-in."""
    return tuple(k.name for k in _doors(layout) if CHECK_IN in k.uses)


def door_ways(layout: Layout, *, widest_mm: float | None = None) -> list[DoorWay]:
    """What each door opens onto.

    Parameters
    ----------
    layout
        The layout, with its cabinets.
    widest_mm
        The widest a corridor may be; a wider strip is open floor. Any width by default.

    Returns
    -------
    list[DoorWay]
        One for each door, in the layout's order.
    """
    lanes, outline = _lanes(layout), layout.floor.outline
    steps = slanted(outline)
    most = math.inf if widest_mm is None else widest_mm
    out = []
    for k in _doors(layout):
        box = bounding_box(k.outline)
        step, at = _doorstep(box, outline, 1)
        axis = 0 if step[1] == at[1] else 1  # the way it faces
        ahead = step[axis] > at[axis]
        walls: tuple[Wall, Wall] = ("west", "east") if axis == 0 else ("north", "south")
        wall, wide = walls[not ahead], _width(k, outline)
        met = [(_far(e.box, axis, at, ahead), n) for n, e in enumerate(lanes)
               if e.axis == axis and _in_line(e.box, axis, at)]  # fmt: skip
        if not met:
            out.append(DoorWay(k.name, wall, wide, "open floor"))
            continue
        first, n = min(met)
        lane = lanes[n]
        if steps and lane.kind == "corridor":  # cut up by the wall: as wide as it soon gets
            same = [lanes[m] for far, m in met if far <= first + _SOON_MM
                    and (lanes[m].kind, lanes[m].name) == (lane.kind, lane.name)]  # fmt: skip
            lane = max(same, key=lambda e: e.box[3 - axis] - e.box[1 - axis])
        low, high = lane.box[1 - axis], lane.box[3 - axis]
        if lane.kind != "corridor":
            out.append(DoorWay(k.name, wall, wide, lane.kind, lane.name))
        elif high - low > most:
            out.append(DoorWay(k.name, wall, wide, "open floor"))
        else:
            off = abs(at[1 - axis] - (low + high) / 2)
            out.append(DoorWay(k.name, wall, wide, "corridor", lane.name, off))
    return out


_SOON_MM = 2000.0  # how far past a door a corridor beside a slanted wall is measured


@dataclass(frozen=True, slots=True)
class _Lane:
    """What a door can open onto, seen along one axis: 0 for x and 1 for y."""

    kind: Literal["corridor", "aisle", "cabinets"]
    name: str
    axis: int
    box: Box


def _lanes(layout: Layout) -> list[_Lane]:
    """The corridors from wall to wall, along the walls and between the rows, along the axis each
    runs; the aisles, along theirs; and the cabinets, along both."""
    if not layout.racks:
        return []
    x0, y0, x1, y1 = room = _whole(layout.floor.bounds, out=False)
    boxes = [r.box_mm for r in layout.racks]
    a, b = min(r[0] for r in boxes), min(r[1] for r in boxes)
    c, d = max(r[2] for r in boxes), max(r[3] for r in boxes)
    every: list[tuple[str, int, Box]] = [
        ("the north wall", 0, (x0, y0, x1, b)), ("the south wall", 0, (x0, d, x1, y1)),
        ("the west wall", 1, (x0, y0, a, y1)), ("the east wall", 1, (c, y0, x1, y1))]  # fmt: skip
    gone = outside(layout.floor.outline)
    walls = slanted(layout.floor.outline)
    inner = "" if walls else "inner "
    every += [(f"the {inner}{side} wall", axis, box)
              for side, axis, box in along_inner_walls(gone, room, boxes, walls)]  # fmt: skip
    out = [_Lane("corridor", f"the corridor along {name}", axis, part)
           for name, axis, box in every if box[3 - axis] > box[1 - axis]
           for part in inside_parts(box, gone, axis)]  # fmt: skip
    for n, box in enumerate(dict.fromkeys(_corridors(layout, room, math.inf)), 1):
        # one between rows side by side along x runs along y
        axis = 1 if box[1] == y0 and box[3] == y1 else 0
        out += [_Lane("corridor", f"corridor {n}", axis, part)
                for part in inside_parts(box, gone, axis)]  # fmt: skip
    rows = {r.group.slug: (r.group.name, 0 if r.facing in ("north", "south") else 1)
            for r in layout.racks if r.group}  # fmt: skip
    out += [_Lane("aisle", f"{rows[p][0]} and {rows[q][0]}", rows[p][1], box)
            for p, q, _, _, box in layout.aisles()]  # fmt: skip
    for r in layout.racks:
        out += [_Lane("cabinets", rack_name(layout, r), axis, r.box_mm) for axis in (0, 1)]
    return out


def _in_line(box: Box, axis: int, at: Point) -> bool:
    """Whether a box is straight ahead of a place, or behind it."""
    return box[1 - axis] < at[1 - axis] < box[3 - axis]


def _far(box: Box, axis: int, at: Point, ahead: bool) -> float:
    """How far a box starts from a place, the way a door there faces."""
    return max(box[axis] - at[axis] if ahead else at[axis] - box[axis + 2], 0.0)


def check_doors(layout: Layout, limits: DoorLimits | None = None, *,
                no_doors_on: Sequence[Wall] = (),
                widest_mm: float | None = None) -> list[Problem]:  # fmt: skip
    """What is wrong with a layout's doors.

    Parameters
    ----------
    layout
        A layout from ``with_uses``. With no uses, there is nothing to check.
    limits
        The limits, such as ``DoorLimits.of`` reads from a rule file.
    no_doors_on
        The hall's sides that should have no door.
    widest_mm
        The widest a corridor may be, as for ``door_ways``.

    Returns
    -------
    list[Problem]
        The problems, each naming its door.
    """
    uses = {k.name: k.uses for k in _doors(layout)}
    if not any(uses.values()):
        return []
    limits = limits or DoorLimits()
    least = limits.check_in_mm
    out: list[Problem] = []
    ways_in = check_in_doors(layout)
    if len(ways_in) != 1:
        said = (f"{' and '.join(ways_in)} are all for check-in: people have one way in."
                if ways_in else f"No door is for check-in: {', '.join(uses)}.")  # fmt: skip
        out.append(Problem("door", said, ways_in or tuple(uses)))
    for w in door_ways(layout, widest_mm=widest_mm):

        def wrong(text: str, name: str = w.door) -> None:
            out.append(Problem("door", f"{name} {text}", (name,)))

        if w.wall in no_doors_on:
            wrong(f"is in the {w.wall} wall, which should have no door.")
        if w.onto in ("aisle", "cabinets"):
            what = f"{'the aisle between' if w.onto == 'aisle' else 'cabinet'} {w.name}"
            wrong(f"opens onto {what}, not onto a corridor.")
        most = limits.off_middle_mm
        if w.off_mm is not None and most is not None and not within(w.off_mm, most):
            wrong(
                f"stands {fmt(w.off_mm, 'off_mm')} off the middle of {w.name}; "
                f"the most is {most:g} mm."
            )
        through = {CHECK_IN, EQUIPMENT} <= set(uses[w.door])
        if through and least is not None and not at_least(w.width_mm, least):
            wrong(f"is {w.width_mm:g} mm wide; a check-in door that cabinets come in through "
                  f"needs {least:g} mm.")  # fmt: skip
    return out


def pod_walks(layout: Layout, *, name: str = "Pod *", way_mm: float = 915) -> PodWalks:
    """The walk between the check-in door and every pod.

    Parameters
    ----------
    layout
        A layout with its pods and with ``uses`` on its doors.
    name
        The areas to walk to, by name; ``*`` stands for any letters.
    way_mm
        The narrowest way people walk through, as for ``walks``.

    Returns
    -------
    PodWalks
        The walks. With several check-in doors, each is to the nearest.

    Raises
    ------
    RuleError
        No door is for check-in, there is no such area, or no walk reaches one.
    """
    doors = check_in_doors(layout)
    if not doors:
        raise RuleError("No door is for check-in, so no walk starts there.")
    ways = [walks(layout, escape(d), way_mm=way_mm) for d in doors]
    pods: dict[str, list[PlacedRack]] = {}
    for r in layout.racks:
        if r.space is not None and fnmatchcase(r.space.name, name):
            pods.setdefault(r.space.name, []).append(r)
    if not pods:
        raise RuleError(f"No area is called {name}, so there is nothing to walk to.")
    out = {}
    for pod, racks in pods.items():
        near = [w for way in ways if (w := way.nearest(racks)) is not None]
        if not near:
            raise RuleError(f"No walk from {' or '.join(doors)} reaches {pod}.")
        out[pod] = min(near, key=lambda w: w.length_mm)
    return PodWalks(doors, out)
