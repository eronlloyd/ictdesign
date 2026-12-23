"""Racks laid out in a room by statements: a position said as a person says it, and kept.

A ``RoomPlan`` is a rectangular room, its doors, and the racks, panels and other boxes in it.
Each ``Item`` stands where two statements put it, one side to side and one front to back:

>>> plan = from_text('''
... room TR-1, 12 ft x 10 ft
... rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   rear 24 in from north wall
...   left 30 in from west wall
... rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   left 6 in from R1 right
...   front aligned with R1 front
... ''')
>>> [round(v, 1) for v in positions(plan)["R2"]]
[1434.4, 609.6, 1954.4, 989.6]

A statement stays true. Move R1 and R2 goes with it:

>>> moved = place(plan, "R1", ["left 36 in from west wall"])
>>> [round(v, 1) for v in positions(moved)["R2"]]
[1586.8, 609.6, 2106.8, 989.6]

An item can only be placed from the room or from an item that doesn't depend on it, so a plan
always works out in one way, and ``positions`` never moves anything to satisfy a rule. Rules are
checked instead: clearances, NEC working space, door swings, overlaps, and distances a designer
asks to ``keep``. Each problem says how much is missing:

>>> tight = keep(plan, "R1 front 84 in from south wall")
>>> [p.message for p in check(tight)]
['R1 front is 81 1/16 in from south wall, 2 15/16 in short of the 84 in you asked to keep.']

``infer`` works the other way, from a place to the statements that would put an item there, so a
cursor can snap to them and an agent can pick one: standing beside a rack, in line with it,
against a wall, at the clearance an item needs, or in the middle of the room.

>>> x, y = infer(plan, "R2", 1420, 600)
>>> x[0].statement, y[0].statement
('left 6 in from R1 right', 'front aligned with R1 front')

``compare`` says what is different between two plans, for someone deciding whether to accept a
change: what moved, what got tighter, and which problems are new.

>>> [c.message for c in compare(plan, moved).changes]
['R1 moves 6 in east.', 'R2 moves 6 in east, following R1.']

Coordinates are mm in plan, as in ``spaces.floor``: x to the east from the west wall and y to the
south from the north wall. ``left`` and ``right`` are as seen from an item's front.

This module is provisional: names may change before it is released.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import cache
from math import hypot
from typing import Literal

from ..draw import INK, MUTED, Dim, Drawing, Line, Meta, Rect, Text
from ..errors import ICTDesignError
from ..geometry.plan import Box, boxes_overlap, rect
from ..problems import Problem
from .clearances import SIDES, Clearance, clearance, working_space, zones
from .rack_views import frame
from .racks import rack_type
from .walls import WallOpening, plan_shapes, walls

__all__ = [
    "Change",
    "Comparison",
    "Door",
    "Inference",
    "Item",
    "PlanError",
    "Rule",
    "RoomPlan",
    "Statement",
    "add",
    "check",
    "compare",
    "drawing",
    "edit",
    "fmt",
    "from_text",
    "infer",
    "keep",
    "length_mm",
    "place",
    "positions",
    "remove",
    "repeat",
    "snap",
    "statement",
    "to_text",
    "unkeep",
]

EPS_MM = 0.01
COMPASS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
RIGHT = {"south": "east", "north": "west", "east": "north", "west": "south"}
OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
EDGES = ("front", "rear", "left", "right", "center", "middle")
MAX_ITEMS = 200
NEC = "nec-110-26"


class PlanError(ICTDesignError):
    """A plan that doesn't read, or an edit that can't apply to it."""


# --- lengths -------------------------------------------------------------------------------

_NUMBER = r"(?:\d+(?:\.\d+)?(?:[ -]\d+/\d+)?|\d+/\d+)"
_LENGTH = re.compile(
    rf"^(?:(?P<ft>{_NUMBER})\s*(?:ft|'|′)[ -]*)?(?:(?P<inch>{_NUMBER})\s*(?:in|\"|″))?$"
)
_METRIC = re.compile(rf"^({_NUMBER})\s*(mm|cm|m)$")


def _number(text: str) -> float:
    total = 0.0
    for part in re.split(r"[ -]", text):
        top, _, bottom = part.partition("/")
        if bottom and not int(bottom):
            raise PlanError(f"“{text}” divides by zero.")
        total += float(top) / float(bottom or 1)
    return total


def length_mm(text: str) -> float:
    """A length as people write it, in mm.

    >>> [round(length_mm(t), 1) for t in ("36 in", "3 ft 6 in", "3'-6\\"", "900 mm", "1 1/2 in")]
    [914.4, 1066.8, 1066.8, 900.0, 38.1]
    """
    text = text.strip().lower()
    if m := _METRIC.match(text):
        return _number(m[1]) * {"mm": 1, "cm": 10, "m": 1000}[m[2]]
    m = _LENGTH.match(text)
    if not m or not (m["ft"] or m["inch"]):
        raise PlanError(f"“{text}” is not a length. Write it as 36 in, 3 ft 6 in or 900 mm.")
    return (_number(m["ft"] or "0") * 12 + _number(m["inch"] or "0")) * 25.4


def fmt(mm: float, *, exact: bool = False) -> str:
    """A length to read: in inches, to the nearest 1/16, with feet from 10 ft up. ``exact``
    keeps a length that isn't on a 1/16 as mm, so it reads back the same.

    >>> fmt(914.4), fmt(3657.6), fmt(900), fmt(900, exact=True)
    ('36 in', '12 ft', '35 7/16 in', '900 mm')
    """
    sixteenths = round(abs(mm) / 25.4 * 16)
    if exact and abs(sixteenths / 16 * 25.4 - abs(mm)) > EPS_MM / 10:
        return f"{round(mm, 3):g} mm" if abs(mm) < 1e5 else f"{round(mm, 3)} mm"
    whole, part = divmod(sixteenths, 16)
    feet, inches = divmod(whole, 12) if whole >= 120 else (0, whole)
    bits = [f"{feet} ft"] if feet else []
    fraction = ""
    if part:
        bottom = 16
        while part % 2 == 0:
            part, bottom = part // 2, bottom // 2
        fraction = f"{part}/{bottom}"
    if inches or fraction or not feet:
        bits.append(" ".join(b for b in (str(inches) if inches or not fraction else "", fraction)
                             if b) + " in")  # fmt: skip
    return ("-" if mm < 0 and sixteenths else "") + " ".join(bits)


# --- the document --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Statement:
    """Where one of an item's edges is: ``distance_mm`` from an edge of the room or of another
    item, or in line with it when ``distance_mm`` is None.

    ``edge`` is the item's ``front``, ``rear``, ``left`` or ``right``, its ``center`` line (half
    way from left to right) or its ``middle`` (half way from front to rear). ``to`` is ``"north
    wall"`` (or south, east, west), ``"room"`` for its center, or an item's name with its edge in
    ``to_edge``."""

    edge: str
    to: str
    to_edge: str = ""
    distance_mm: float | None = None

    def __str__(self) -> str:
        where = " ".join(filter(None, (self.to, self.to_edge)))
        if self.distance_mm is None:
            return f"{self.edge} aligned with {where}"
        return f"{self.edge} {fmt(self.distance_mm, exact=True)} from {where}"


@dataclass(frozen=True, slots=True)
class Item:
    """Something standing on the floor: a ``rack`` of a ``rack_type``, an electrical ``panel``
    or any other ``box``, the last two with their own width and depth. ``clearance`` is a slug of
    ``clearances.toml`` or sides, such as ``front 36 in, rear 24 in``."""

    name: str
    kind: str = "rack"
    rack_type: str = ""
    width_mm: float = 0.0
    depth_mm: float = 0.0
    facing: str = "south"
    clearance: str = ""
    at: tuple[Statement, ...] = ()

    @property
    def size_mm(self) -> tuple[float, float]:
        """Its width across the front and its depth."""
        return _rack_size(self.rack_type) if self.kind == "rack" else (
            self.width_mm, self.depth_mm)  # fmt: skip

    @property
    def extent_mm(self) -> tuple[float, float]:
        """Its size along x and y."""
        w, d = self.size_mm
        return (w, d) if self.facing in ("north", "south") else (d, w)

    def side(self, edge: str) -> str:
        """The compass side its edge is on; for ``center`` and ``middle``, the axis they are
        measured along, as its positive side."""
        match edge:
            case "front":
                return self.facing
            case "rear":
                return OPPOSITE[self.facing]
            case "right":
                return RIGHT[self.facing]
            case "left":
                return OPPOSITE[RIGHT[self.facing]]
            case "center":
                return "east" if self.facing in ("north", "south") else "south"
            case "middle":
                return "south" if self.facing in ("north", "south") else "east"
        raise PlanError(f"“{edge}” is not an edge: use {', '.join(EDGES)}.")


@dataclass(frozen=True, slots=True)
class Door:
    """A door in a wall: its ``wall``, its width, how far it is from the adjoining wall
    ``from_wall``, the side its hinges are on and whether it swings ``in`` or ``out``."""

    name: str
    wall: str
    width_mm: float
    offset_mm: float
    from_wall: str
    swing: Literal["in", "out"] = "in"
    hinge: str = ""


@dataclass(frozen=True, slots=True)
class Rule:
    """A least distance to keep between an item's edge and something it faces."""

    item: str
    statement: Statement

    def __str__(self) -> str:
        return f"{self.item} {self.statement}"


@dataclass(frozen=True, slots=True)
class RoomPlan:
    """A room and what stands in it. ``width_mm`` is east to west and ``depth_mm`` north to
    south. Every edit gives a new plan, one ``revision`` on."""

    name: str
    width_mm: float
    depth_mm: float
    doors: tuple[Door, ...] = ()
    items: tuple[Item, ...] = ()
    rules: tuple[Rule, ...] = ()
    revision: int = 1

    def item(self, name: str) -> Item:
        for i in self.items:
            if i.name == name:
                return i
        names = ", ".join(i.name for i in self.items) or "none yet"
        raise PlanError(f"There is no item “{name}” in {self.name}; it has {names}.")


@cache
def _rack_size(slug: str) -> tuple[float, float]:
    try:
        f = frame(rack_type(slug))
    except (KeyError, ValueError) as e:
        raise PlanError(f"Unknown rack type “{slug}”.") from e
    return f.width_mm, f.depth_mm


# --- text ----------------------------------------------------------------------------------

_WALL = re.compile(r"^(north|south|east|west) wall$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


def _target(text: str) -> tuple[str, str]:
    text = text.strip()
    if _WALL.match(text):
        return text, ""
    if text in ("room", "room center"):
        return "room", "center"
    name, _, edge = text.rpartition(" ")
    if edge not in EDGES or not name:
        raise PlanError(f"“{text}” is not a place: use north wall, room center, or an item and "
                        "its edge, such as R1 right.")  # fmt: skip
    return name, edge


def statement(text: str) -> Statement:
    """Read a statement: ``left 6 in from R1 right`` or ``front aligned with R1 front``."""
    text = " ".join(text.split())
    edge, _, rest = text.partition(" ")
    if edge not in EDGES:
        raise PlanError(f"“{text}” should start with an edge: {', '.join(EDGES)}.")
    if rest.startswith("aligned with "):
        return Statement(edge, *_target(rest.removeprefix("aligned with ")))
    distance, found, where = rest.partition(" from ")
    if not found:
        raise PlanError(f"“{text}” should read as “{edge} 6 in from R1 right” or “{edge} aligned "
                        "with R1 front”.")  # fmt: skip
    return Statement(edge, *_target(where), distance_mm=length_mm(distance))


def _by(text: str) -> tuple[float, float]:
    a, found, b = text.partition(" x ")
    if not found:
        raise PlanError(f"“{text}” should be two lengths, such as 12 ft x 10 ft.")
    size = length_mm(a), length_mm(b)
    if min(size) <= 0:
        raise PlanError(f"“{text}” should be larger than zero.")
    return size


def _door(name: str, parts: list[str]) -> Door:
    wall = parts[0].removesuffix(" wall") if parts else ""
    if wall not in COMPASS or len(parts) < 3:
        raise PlanError(f"Door {name} should read as “door {name}, south wall, 36 in, 12 in from "
                        "west wall, swings in, hinge west”.")  # fmt: skip
    distance, _, corner = parts[2].partition(" from ")
    corner = corner.removesuffix(" wall")
    if corner not in COMPASS or COMPASS[corner][0] * COMPASS[wall][0] or (
            COMPASS[corner][1] * COMPASS[wall][1]):  # fmt: skip
        raise PlanError(f"Door {name}: measure along the {wall} wall from a wall beside it.")
    swing: Literal["in", "out"] = "in"
    hinge = corner
    for p in parts[3:]:
        if p in ("swings in", "swings out"):
            swing = "in" if p == "swings in" else "out"
        elif p.startswith("hinge ") and p[6:] in (corner, OPPOSITE[corner]):
            hinge = p[6:]
        else:
            raise PlanError(f"Door {name}: “{p}” doesn't read.")
    return Door(name, wall, length_mm(parts[1]), length_mm(distance), corner, swing, hinge)


def _item(kind: str, name: str, parts: list[str]) -> Item:
    if not parts:
        what = "its rack type" if kind == "rack" else "its size, such as 20 in x 6 in"
        raise PlanError(f"{kind.capitalize()} {name}: give {what}.")
    it = Item(name, kind, rack_type=parts[0]) if kind == "rack" else Item(
        name, kind, "", *_by(parts[0]))  # fmt: skip
    i = 1
    while i < len(parts):
        p = parts[i]
        if p.startswith("facing ") and p[7:] in COMPASS:
            it = replace(it, facing=p[7:])
        elif p.startswith("clearance "):
            sides = [p.removeprefix("clearance ")]
            while i + 1 < len(parts) and parts[i + 1].split(" ")[0] in SIDES:
                i += 1
                sides.append(parts[i])
            it = replace(it, clearance=", ".join(sides))
        else:
            raise PlanError(f"{name}: “{p}” doesn't read.")
        i += 1
    if kind == "panel" and not it.clearance:
        it = replace(it, clearance=f"{NEC}-150v")
    return it


def _valid(plan: RoomPlan) -> RoomPlan:
    names = [i.name for i in plan.items] + [d.name for d in plan.doors]
    for n in names:
        if not _NAME.match(n) or names.count(n) > 1:
            why = "is used twice" if names.count(n) > 1 else (
                "should be letters, digits, dots and dashes")  # fmt: skip
            raise PlanError(f"The name “{n}” {why}.")
    if len(plan.items) > MAX_ITEMS:
        raise PlanError(f"A room holds up to {MAX_ITEMS} items.")
    if min(plan.width_mm, plan.depth_mm) <= 0:
        raise PlanError("Give the room a width and a depth.")
    for i in plan.items:
        _clearance(i)
    boxes = positions(plan)
    for r in plan.rules:
        _measure(plan, boxes, r)
    return plan


def from_text(text: str) -> RoomPlan:
    """Read a plan. A line indented under an item is a statement about it; ``#`` starts a
    comment."""
    plan: RoomPlan | None = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#")[0].rstrip()
        if not line.strip():
            continue
        try:
            if line[0] in " \t" and plan and plan.items:
                last = plan.items[-1]
                last = replace(last, at=(*last.at, statement(line)))
                plan = replace(plan, items=(*plan.items[:-1], last))
                continue
            word, _, rest = line.strip().partition(" ")
            name, *parts = [p.strip() for p in rest.split(",")]
            if word == "room" and plan is None and len(parts) == 1:
                plan = RoomPlan(name, *_by(parts[0]))
            elif plan is None:
                raise PlanError("Start with the room, such as “room TR-1, 12 ft x 10 ft”.")
            elif word == "door":
                plan = replace(plan, doors=(*plan.doors, _door(name, parts)))
            elif word in ("rack", "panel", "box"):
                plan = replace(plan, items=(*plan.items, _item(word, name, parts)))
            elif word == "keep":
                plan = replace(plan, rules=(*plan.rules, _rule(rest)))
            else:
                raise PlanError(f"“{word}” is not one of room, door, rack, panel, box or keep.")
        except PlanError as e:
            raise PlanError(f"Line {n}: {e}") from None
    if plan is None:
        raise PlanError("Start with the room, such as “room TR-1, 12 ft x 10 ft”.")
    return _valid(plan)


def to_text(plan: RoomPlan) -> str:
    """The plan as text that ``from_text`` reads back the same (the revision is not in it)."""
    w, d = fmt(plan.width_mm, exact=True), fmt(plan.depth_mm, exact=True)
    out = [f"room {plan.name}, {w} x {d}"]
    out += [
        f"door {o.name}, {o.wall} wall, {fmt(o.width_mm, exact=True)}, "
        f"{fmt(o.offset_mm, exact=True)} from {o.from_wall} wall, swings {o.swing}, "
        f"hinge {o.hinge}"
        for o in plan.doors
    ]
    for i in plan.items:
        what = i.rack_type if i.kind == "rack" else (
            f"{fmt(i.width_mm, exact=True)} x {fmt(i.depth_mm, exact=True)}")  # fmt: skip
        extra = f", clearance {i.clearance}" if i.clearance else ""
        out.append(f"{i.kind} {i.name}, {what}, facing {i.facing}{extra}")
        out += [f"  {s}" for s in i.at]
    out += [f"keep {r}" for r in plan.rules]
    return "\n".join(out)


# --- where things are ----------------------------------------------------------------------


def _axis(side: str) -> int:
    return 0 if COMPASS[side][0] else 1


def _line(plan: RoomPlan, boxes: dict[str, Box], s: Statement, axis: int) -> tuple[float, int]:
    """Where the edge a statement refers to is along ``axis``, and which way it faces (0 for a
    center line)."""
    if m := _WALL.match(s.to):
        if _axis(m[1]) != axis:
            raise PlanError(f"“{s}”: the {s.to} is not on that side.")
        n = COMPASS[m[1]][axis]
        return ((plan.width_mm, plan.depth_mm)[axis] if n > 0 else 0.0), -n  # it faces inward
    if s.to == "room":
        return (plan.width_mm, plan.depth_mm)[axis] / 2, 0
    other = plan.item(s.to)
    side = other.side(s.to_edge)
    if _axis(side) != axis:
        raise PlanError(f"“{s}”: {s.to}'s {s.to_edge} runs the other way.")
    box = boxes[s.to]
    if s.to_edge in ("center", "middle"):
        return (box[axis] + box[axis + 2]) / 2, 0
    n = COMPASS[side][axis]
    return (box[axis + 2] if n > 0 else box[axis]), n


def _start(plan: RoomPlan, boxes: dict[str, Box], it: Item, s: Statement) -> tuple[int, float]:
    """The axis a statement places ``it`` along, and its box's low side there."""
    side = it.side(s.edge)
    axis = _axis(side)
    at, faces = _line(plan, boxes, s, axis)
    mine = 0 if s.edge in ("center", "middle") else COMPASS[side][axis]
    size = it.extent_mm[axis]
    if s.distance_mm is not None:
        # From a wall, into the room. From an item, away from the face that looks at it.
        if not faces or (not _WALL.match(s.to) and mine != -faces):
            raise PlanError(f"{it.name}: “{s}” doesn't say which way. Measure between two faces "
                            "that look at each other, or use “aligned with”.")  # fmt: skip
        at += faces * s.distance_mm
    return axis, at - {1: size, -1: 0.0, 0: size / 2}[mine]


def positions(plan: RoomPlan) -> dict[str, Box]:
    """Every item's footprint (x0, y0, x1, y1), worked out from the statements."""
    out: dict[str, Box] = {}
    left = list(plan.items)
    while left:
        ready = [i for i in left if all(s.to not in {j.name for j in left} for s in i.at)]
        if not ready:
            names = " and ".join(i.name for i in left)
            raise PlanError(f"{names} are placed from each other in a circle. Place one of them "
                            "from the room.")  # fmt: skip
        for it in ready:
            found = [_start(plan, out, it, s) for s in it.at]
            axes = sorted(a for a, _ in found)
            if axes != [0, 1]:
                need = {"[0]": "north to south", "[1]": "east to west"}.get(str(axes))
                raise PlanError(f"{it.name} needs one more statement, to place it {need}." if need
                                else f"{it.name} needs two statements: one that places it east to "
                                "west and one north to south.")  # fmt: skip
            (_, x), (_, y) = sorted(found)
            w, d = it.extent_mm
            out[it.name] = (x, y, x + w, y + d)
        left = [i for i in left if i not in ready]
    return {i.name: out[i.name] for i in plan.items}


# --- edits ---------------------------------------------------------------------------------


def _next(plan: RoomPlan, **changes) -> RoomPlan:
    return _valid(replace(plan, **changes, revision=plan.revision + 1))


def _with(plan: RoomPlan, it: Item) -> tuple[Item, ...]:
    return tuple(it if i.name == it.name else i for i in plan.items)


def add(plan: RoomPlan, line: str, at: Sequence[str]) -> RoomPlan:
    """Add an item: its line, such as ``rack R1, generic-2-post-45u, facing south``, and its
    two statements."""
    word, _, rest = line.strip().partition(" ")
    if word not in ("rack", "panel", "box"):
        raise PlanError("An item's line starts with rack, panel or box.")
    name, *parts = [p.strip() for p in rest.split(",")]
    it = replace(_item(word, name, parts), at=tuple(statement(s) for s in at))
    return _next(plan, items=(*plan.items, it))


def place(plan: RoomPlan, name: str, at: Sequence[str] = (), *, facing: str = "",
          clearance: str | None = None) -> RoomPlan:  # fmt: skip
    """Change where an item is: a new statement takes the place of the old one along the same
    axis. ``facing`` turns it, and ``clearance`` changes the space it needs."""
    it = plan.item(name)
    if facing:
        if facing not in COMPASS:
            raise PlanError(f"Facing should be one of {', '.join(COMPASS)}.")
        if facing != it.facing and len(at) < 2:
            raise PlanError(f"Turning {name} turns its edges: give both its statements again.")
        it = replace(it, facing=facing)
    if clearance is not None:
        it = replace(it, clearance=clearance)
    kept = {_axis(it.side(s.edge)): s for s in it.at} if len(at) < 2 else {}
    new: dict[int, Statement] = {}
    for text in at:
        s = statement(text)
        axis = _axis(it.side(s.edge))
        if axis in new:
            raise PlanError(f"“{new[axis]}” and “{s}” both place {name} the same way.")
        new[axis] = s
    both = kept | new
    return _next(plan, items=_with(plan, replace(it, at=tuple(both[a] for a in sorted(both)))))


def _to_walls(plan: RoomPlan, it: Item, box: Box, axis: int) -> Statement:
    """Its place along ``axis`` as a distance from the nearer wall."""
    size = (plan.width_mm, plan.depth_mm)[axis]
    low = box[axis] <= size - box[axis + 2]
    side = (("west", "east"), ("north", "south"))[axis][0 if low else 1]
    edge = next(e for e in SIDES if it.side(e) == side)
    return Statement(edge, f"{side} wall", "",
                     round(box[axis] if low else size - box[axis + 2], 6))  # fmt: skip


def remove(plan: RoomPlan, name: str) -> RoomPlan:
    """Take an item out. What was placed from it stays where it is, placed from the walls now;
    rules about it go."""
    plan.item(name)
    boxes = positions(plan)
    items = []
    for i in plan.items:
        if i.name != name:
            at = tuple(_to_walls(plan, i, boxes[i.name], _axis(i.side(s.edge)))
                       if s.to == name else s for s in i.at)  # fmt: skip
            items.append(replace(i, at=at))
    rules = tuple(r for r in plan.rules if name not in (r.item, r.statement.to))
    return _next(plan, items=tuple(items), rules=rules)


def repeat(plan: RoomPlan, name: str, count: int, *, gap: str = "0 in", side: str = "right",
           ) -> RoomPlan:  # fmt: skip
    """``count`` more like it in a row, each ``gap`` from the last and in line with it."""
    it = plan.item(name)
    if side not in ("left", "right"):
        raise PlanError("Repeat to the left or the right.")
    if not 1 <= count <= MAX_ITEMS:
        raise PlanError(f"Repeat an item 1 to {MAX_ITEMS} times.")
    m = re.fullmatch(r"(.*?)(\d+)", name)
    stem, number, wide = (m[1], int(m[2]), len(m[2])) if m else (f"{name}-", 1, 1)
    taken = {i.name for i in plan.items} | {d.name for d in plan.doors}
    items, last = list(plan.items), name
    other = "left" if side == "right" else "right"
    for _ in range(count):
        number += 1
        while (new := f"{stem}{number:0{wide}d}") in taken:
            number += 1
        at = (Statement(other, last, side, length_mm(gap)), Statement("front", last, "front"))
        items.append(replace(it, name=new, at=at))
        last = new
    return _next(plan, items=tuple(items))


def _rule(text: str) -> Rule:
    words = text.split()
    if len(words) < 2:
        raise PlanError("Write a rule as “R1 front 48 in from south wall”.")
    s = statement(" ".join(words[1:]))
    if s.distance_mm is None:
        raise PlanError("A rule keeps a distance. To line things up, place one from the other.")
    return Rule(words[0], s)


def keep(plan: RoomPlan, text: str) -> RoomPlan:
    """Ask for a least distance, such as ``R1 front 48 in from south wall``. It is checked after
    every change; nothing is moved to meet it."""
    rule = _rule(text)
    same = [r for r in plan.rules if _about(r) != _about(rule)]
    return _next(plan, rules=(*same, rule))


def unkeep(plan: RoomPlan, text: str) -> RoomPlan:
    """Drop a rule, given as ``keep`` took it."""
    rule = _rule(text)
    if rule not in plan.rules:
        raise PlanError(f"There is no rule “{rule}”.")
    return _next(plan, rules=tuple(r for r in plan.rules if r != rule))


# --- checks --------------------------------------------------------------------------------


def _clearance(it: Item) -> Clearance:
    text = it.clearance
    if not text:
        return Clearance()
    if text.split(" ")[0] not in SIDES:
        volts = {f"{NEC}-150v": 120, f"{NEC}-600v": 277, f"{NEC}-1000v": 1000}
        try:
            return working_space(volts[text]) if text in volts else clearance(text)
        except (KeyError, ICTDesignError):
            raise PlanError(f"{it.name}: unknown clearance “{text}”. Give a clearance's slug or "
                            "sides, such as “front 36 in, rear 24 in”.") from None  # fmt: skip
    sides: dict[str, float] = dict.fromkeys(SIDES, 0.0)
    for part in text.split(","):
        side, _, distance = part.strip().partition(" ")
        if side not in SIDES:
            raise PlanError(f"{it.name}: “{part.strip()}” is not a side and a distance.")
        sides[side] = length_mm(distance)
    return Clearance(sides["front"], sides["rear"], sides["left"], sides["right"], name="the plan")


def _zones(it: Item, box: Box) -> list[tuple[str, Box]]:
    """Its clearance zones in plan, by side."""
    w, d = it.size_mm
    c = _clearance(it)
    out = []
    for z in zones(w, d, c):
        # From the item's own frame (x to its right, y to its rear) to the plan.
        xs, ys = (z.x, z.x + z.w), (z.y, z.y + z.h)
        x0, y0, x1, y1 = box
        out.append((z.side, {
            "south": (x0 + xs[0], y1 - ys[1], x0 + xs[1], y1 - ys[0]),
            "north": (x1 - xs[1], y0 + ys[0], x1 - xs[0], y0 + ys[1]),
            "east": (x1 - ys[1], y1 - xs[1], x1 - ys[0], y1 - xs[0]),
            "west": (x0 + ys[0], y0 + xs[0], x0 + ys[1], y0 + xs[1]),
        }[it.facing]))  # fmt: skip
    return out


def _openings(plan: RoomPlan) -> list[tuple[Door, WallOpening]]:
    """The doors as the openings ``spaces.walls`` draws and swings."""
    by_side = {w.side: w for w in walls(rect(0, 0, plan.width_mm, plan.depth_mm))}
    out = []
    for o in plan.doors:
        w = by_side[o.wall]
        axis = _axis(o.from_wall)
        # Walls run around the room: does this one start at the corner measured from?
        corner = (plan.width_mm, plan.depth_mm)[axis] if COMPASS[o.from_wall][axis] > 0 else 0.0
        starts = abs(w.start[axis] - corner) < EPS_MM
        offset = o.offset_mm if starts else w.length_mm - o.offset_mm - o.width_mm
        near = (o.hinge or o.from_wall) == o.from_wall
        out.append((o, WallOpening(w.number, o.width_mm, 2134.0, name=o.name, offset_mm=offset,
                                   hinge="start" if near == starts else "end",
                                   swing=o.swing)))  # fmt: skip
    return out


def _measure(plan: RoomPlan, boxes: dict[str, Box], rule: Rule) -> float:
    """The distance a rule is about, as it is now."""
    it, s = plan.item(rule.item), rule.statement
    side = it.side(s.edge)
    axis = _axis(side)
    at, faces = _line(plan, boxes, s, axis)
    mine = COMPASS[side][axis]
    if s.edge in ("center", "middle") or not faces or (not _WALL.match(s.to) and mine != -faces):
        raise PlanError(f"“{rule}”: keep a distance between two faces that look at each other.")
    box = boxes[rule.item]
    return ((box[axis + 2] if mine > 0 else box[axis]) - at) * faces


def _free(box: Box, side: str, other: Box) -> float:
    """How far ``other`` is from the ``side`` of ``box``."""
    axis = _axis(side)
    if COMPASS[side][axis] > 0:
        return other[axis] - box[axis + 2]
    return box[axis] - other[axis + 2]


def _past(plan: RoomPlan, b: Box) -> dict[str, float]:
    """How far a box goes through each wall it goes through."""
    over = {"west": -b[0], "north": -b[1], "east": b[2] - plan.width_mm,
            "south": b[3] - plan.depth_mm}  # fmt: skip
    return {side: mm for side, mm in over.items() if mm > EPS_MM}


def _short(plan: RoomPlan, boxes: dict[str, Box]) -> dict[tuple[str, str], tuple[float, str]]:
    """Each clearance with something in it, by item and side: how much is clear, and up to what.
    Anything overlapping the item itself is left to the overlap check."""
    out = {}
    for it in plan.items:
        box, c = boxes[it.name], _clearance(it)
        for side, zone in _zones(it, box):
            need, compass = c.side(side), it.side(side)
            found = [(need - _past(plan, zone).get(compass, 0.0), f"the {compass} wall")]
            found += [(_free(box, compass, b), n) for n, b in boxes.items()
                      if n != it.name and boxes_overlap(zone, b)]  # fmt: skip
            have, by = min(found)
            if -EPS_MM < have < need - EPS_MM:
                out[it.name, side] = max(have, 0.0), by
    return out


def check(plan: RoomPlan) -> list[Problem]:
    """What doesn't fit. Overlaps, door swings, walls and NEC working space are errors; other
    clearances and kept distances are warnings. Each says how much is missing."""
    return list(_found(plan).values())


def _found(plan: RoomPlan) -> dict[tuple[str, ...], Problem]:
    """The problems by what they are about, whatever their size, so that two plans' problems can
    be told apart."""
    boxes = positions(plan)
    out: dict[tuple[str, ...], Problem] = {}

    by_side = {w.number: w for w in walls(rect(0, 0, plan.width_mm, plan.depth_mm))}
    swings = []
    for o, opening in _openings(plan):
        w = by_side[opening.wall]
        if not opening.fits(w, 1e9):
            out["door", o.name] = Problem(
                "door", f"{o.name} runs past the end of the {o.wall} wall.", (o.name,))  # fmt: skip
        elif o.swing == "in":
            swings += [(o.name, s.box) for s in opening.swings(w)]
    names = list(boxes)
    for n, name in enumerate(names):
        b = boxes[name]
        for side, mm in _past(plan, b).items():
            out["room", name, side] = Problem(
                "room", f"{name} is {fmt(mm)} through the {side} wall.", (name,))  # fmt: skip
        for other in names[n + 1 :]:
            if boxes_overlap(b, boxes[other]):
                pair = sorted((name, other))
                out["overlap", *pair] = Problem(
                    "overlap", f"{name} overlaps {other}.", (name, other))  # fmt: skip
        for door, swing in swings:
            if boxes_overlap(b, swing):
                out["swing", name, door] = Problem(
                    "door", f"{name} is in the swing of {door}.", (name, door))  # fmt: skip
    for (name, side), (have, by) in _short(plan, boxes).items():
        it = plan.item(name)
        c = _clearance(it)
        need, code = c.side(side), c.slug.startswith(NEC)
        rule = "NEC working space" if code else (
            "clearance" if c.name == "the plan" else c.name)  # fmt: skip
        out["clearance", name, side] = Problem(
            "clearance", f"{name} has {fmt(have)} clear at its {side}, up to {by}: "
            f"{fmt(need - have)} short of the {fmt(need)} {rule}.", (name,),
            "error" if code else "warning", c.source)  # fmt: skip
    for r in plan.rules:
        d, need = _measure(plan, boxes, r), r.statement.distance_mm or 0.0
        if d < need - EPS_MM:
            out["keep", *_about(r)] = Problem(
                "keep", f"{r.item} {r.statement.edge} is {fmt(d)} from {_place(r.statement)}, "
                f"{fmt(need - d)} short of the {fmt(need)} you asked to keep.",
                (r.item,), "warning")  # fmt: skip
    return out


def _place(s: Statement) -> str:
    return " ".join(filter(None, (s.to, s.to_edge)))


def _about(r: Rule) -> tuple[str, ...]:
    """What a rule is about, whatever its distance."""
    return r.item, r.statement.edge, r.statement.to, r.statement.to_edge


# --- comparing two plans -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between two plans, said in ``message``. ``kind`` is ``added``,
    ``removed``, ``moved``, ``turned``, ``resized``, ``placed`` (it now depends on something
    else), ``rule`` (what it must keep), ``tighter`` or ``looser`` (the clear space it has), or
    ``room``. ``before_mm`` and ``after_mm`` are the clear distances of the last pair."""

    kind: str
    item: str
    message: str
    before_mm: float | None = None
    after_mm: float | None = None


@dataclass(frozen=True, slots=True)
class Comparison:
    """What is different in a plan: its ``changes``, the problems that are ``new``, those it
    ``fixed``, and those that ``remain``."""

    changes: tuple[Change, ...]
    new: tuple[Problem, ...]
    fixed: tuple[Problem, ...]
    remain: tuple[Problem, ...]


def _shift(dx: float, dy: float) -> str:
    ways = (dx, "east", "west"), (dy, "south", "north")
    return " and ".join(f"{fmt(abs(mm))} {more if mm > 0 else less}" for mm, more, less in ways
                        if abs(mm) > EPS_MM)  # fmt: skip


def _clear(plan: RoomPlan, boxes: dict[str, Box]) -> dict[tuple[str, str], tuple[float, str]]:
    """How far it is from each side that needs clearance to the first thing in front of it."""
    out = {}
    size = plan.width_mm, plan.depth_mm
    for it in plan.items:
        box, c = boxes[it.name], _clearance(it)
        for side in SIDES:
            if not c.side(side):
                continue
            compass = it.side(side)
            axis = _axis(compass)
            to_wall = size[axis] - box[axis + 2] if COMPASS[compass][axis] > 0 else box[axis]
            found = [(to_wall, f"the {compass} wall")]
            for n, b in boxes.items():
                beside = min(box[3 - axis], b[3 - axis]) - max(box[1 - axis], b[1 - axis])
                if n != it.name and beside > EPS_MM and _free(box, compass, b) > -EPS_MM:
                    found.append((_free(box, compass, b), n))
            out[it.name, side] = min(found)
    return out


def _item_changes(a: Item, b: Item) -> list[Change]:
    """How an item itself is different, wherever it stands."""
    out = []
    n = b.name
    if a.size_mm != b.size_mm or (a.kind, a.rack_type) != (b.kind, b.rack_type):
        now = b.rack_type or f"a {b.kind} {fmt(b.width_mm)} by {fmt(b.depth_mm)}"
        out.append(Change("resized", n, f"{n} becomes {now}."))
    if a.facing != b.facing:
        out.append(Change("turned", n, f"{n} turns from facing {a.facing} to {b.facing}."))
    if _clearance(a) != _clearance(b):
        was, now = a.clearance or "none", b.clearance or "none"
        out.append(Change("rule", n, f"{n}'s clearance goes from {was} to {now}."))
    if a.facing == b.facing:
        old = {_axis(a.side(s.edge)): s for s in a.at}
        for s in b.at:
            o = old[_axis(b.side(s.edge))]
            if (o.to, o.to_edge) != (s.to, s.to_edge):
                out.append(Change("placed", n, f"{n} is now {s}. It was {o}."))
    return out


def _rule_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = ({_about(r): r for r in p.rules} for p in (before, after))
    out = [Change("rule", r.item, f"The rule “{r}” is dropped.")
           for k, r in was.items() if k not in now]  # fmt: skip
    for k, r in now.items():
        if k not in was:
            out.append(Change("rule", r.item, f"A rule is added: “{r}”."))
        elif was[k] != r:
            out.append(Change("rule", r.item, f"The rule “{was[k]}” becomes “{r}”."))
    return out


def compare(before: RoomPlan, after: RoomPlan) -> Comparison:
    """What is different in ``after``, matching items by name. A change that only got a plan past
    a check, such as a smaller clearance or a dropped rule, shows as a ``rule`` change.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
    ...   rear 36 in from north wall
    ...   left 30 in from west wall
    ... ''')
    >>> c = compare(plan, place(plan, "R1", ["rear 18 in from north wall"]))
    >>> for change in c.changes:
    ...     print(change.kind, "-", change.message)
    moved - R1 moves 18 in north.
    tighter - R1 rear has 18 in clear, down from 36 in. It needs 24 in.
    looser - R1 front has 87 1/16 in clear, up from 69 1/16 in.
    >>> [p.message for p in c.new]
    ['R1 has 18 in clear at its rear, up to the north wall: 6 in short of the 24 in clearance.']
    """
    old, new = {i.name: i for i in before.items}, {i.name: i for i in after.items}
    was, now = positions(before), positions(after)
    out: list[Change] = []
    if (before.width_mm, before.depth_mm) != (after.width_mm, after.depth_mm):
        out.append(Change("room", "", f"The room becomes {fmt(after.width_mm)} by "
                          f"{fmt(after.depth_mm)}."))  # fmt: skip
    if before.doors != after.doors:
        out.append(Change("room", "", "The doors are different."))
    out += [Change("removed", n, f"{n} is removed.") for n in old if n not in new]
    # Centers, so that turning a rack in place is not also a move.
    shift = {n: tuple((now[n][k] + now[n][k + 2] - was[n][k] - was[n][k + 2]) / 2 for k in (0, 1))
             for n in new if n in old}  # fmt: skip
    moved = {n for n, by in shift.items() if _shift(*by)}
    for n, it in new.items():
        if n not in old:
            out.append(Change("added", n, f"{n} is added: {' and '.join(map(str, it.at))}."))
            continue
        if n in moved:
            leads = [s.to for s in it.at if s.to in moved]
            follows = f", following {leads[0]}" if leads and it.at == old[n].at else ""
            out.append(Change("moved", n, f"{n} moves {_shift(*shift[n])}{follows}."))
        out += _item_changes(old[n], it)
    out += _rule_changes(before, after)

    tighter: list[tuple[float, Change]] = []
    looser: list[tuple[float, Change]] = []
    clear = _clear(before, was)
    for (n, side), (mm, _) in _clear(after, now).items():
        if (n, side) not in clear or abs(mm - clear[n, side][0]) < EPS_MM:
            continue
        had, need = clear[n, side][0], _clearance(new[n]).side(side)
        text = f"{n} {side} has {fmt(mm)} clear, {'down' if mm < had else 'up'} from {fmt(had)}."
        if mm < need - EPS_MM:
            text += f" It needs {fmt(need)}."
        kind, into = ("tighter", tighter) if mm < had else ("looser", looser)
        into.append((mm - need, Change(kind, n, text, had, mm)))
    for rows in (tighter, looser):  # the least to spare first
        out += [c for _, c in sorted(rows, key=lambda r: r[0])]

    first, last = _found(before), _found(after)
    return Comparison(
        tuple(out),
        new=tuple(p for k, p in last.items() if k not in first),
        fixed=tuple(p for k, p in first.items() if k not in last),
        remain=tuple(p for k, p in last.items() if k in first),
    )


# --- inferences ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Inference:
    """A place worth stopping at along one axis: the ``statement`` that puts the item there, the
    ``at_mm`` of its footprint's low side, how far that is from where it was asked about, and
    ``why`` in a few words."""

    axis: str
    at_mm: float
    off_mm: float
    statement: str
    why: str


def infer(plan: RoomPlan, name: str, x_mm: float, y_mm: float, *, near: str = "",
          ) -> tuple[list[Inference], list[Inference]]:  # fmt: skip
    """The places an item could stop at near (``x_mm``, ``y_mm``), its footprint's north-west
    corner: east to west, then north to south, the nearest first. With ``near``, only those
    measured from that item or wall. Items placed from this one can't be used to place it."""
    it = plan.item(name)
    boxes = positions(plan)
    users = {name}
    while more := {i.name for i in plan.items if any(s.to in users for s in i.at)} - users:
        users |= more
    c = _clearance(it)
    found: list[tuple[int, Statement, str]] = []
    for edge in SIDES:
        side = it.side(edge)
        wall = f"{side} wall"
        found.append((3, Statement(edge, wall, "", 0.0), f"against the {wall}"))
        if c.side(edge):
            found.append((1, Statement(edge, wall, "", c.side(edge)),
                          f"{fmt(c.side(edge))} {edge} clearance to the {wall}"))  # fmt: skip
    found += [(4, Statement(e, "room", "center"), "centered in the room")
              for e in ("center", "middle")]  # fmt: skip
    # Its own gap counts too, so an item can go back to the spacing it had.
    gaps = {s.distance_mm for i in plan.items for s in i.at if s.to_edge and s.distance_mm}
    for other in plan.items:
        if other.name in users:
            continue
        o, oc = other.name, _clearance(other)
        for edge in SIDES:
            for theirs in SIDES:
                a, b = it.side(edge), other.side(theirs)
                if a == b:
                    rank = 5 if edge != theirs else 0 if edge == "front" else 2
                    why = f"in line with {o}'s {theirs}"
                    found.append((rank, Statement(edge, o, theirs), why))
                elif a == OPPOSITE[b]:
                    found.append((2, Statement(edge, o, theirs, 0.0), f"against {o}'s {theirs}"))
                    aisle = max(c.side(edge), oc.side(theirs))
                    if aisle:
                        found.append((1, Statement(edge, o, theirs, aisle),
                                      f"{fmt(aisle)} clear between it and {o}"))  # fmt: skip
                    found += [(1, Statement(edge, o, theirs, g), f"{fmt(g)} from {o}, the gap "
                               "used elsewhere") for g in gaps if g != aisle]  # fmt: skip
        for edge in ("center", "middle"):
            theirs = edge if _axis(it.side(edge)) == _axis(other.side(edge)) else (
                "middle" if edge == "center" else "center")  # fmt: skip
            found.append((4, Statement(edge, o, theirs), f"centered on {o}"))
    out: tuple[list, list] = ([], [])
    for rank, s, why in found:
        if near and s.to != near:
            continue
        axis, at = _start(plan, boxes, it, s)
        off = abs(at - (x_mm, y_mm)[axis])
        size = (plan.width_mm, plan.depth_mm)[axis] - it.extent_mm[axis]
        if -EPS_MM <= at <= size + EPS_MM:
            # An alignment with something far off along the other axis matters less.
            far = 0.0
            if s.to in boxes:
                box, across = boxes[s.to], (y_mm, x_mm)[axis]
                far = max(box[1 - axis] - across, across - box[3 - axis], 0.0)
            here = Inference("xy"[axis], round(at, 3), round(off, 3), str(s), why)
            out[axis].append((round(off), rank, far, str(s), here))
    return tuple([row[-1] for row in sorted(rows, key=lambda r: r[:4])] for rows in out)  # type: ignore[return-value]


def snap(plan: RoomPlan, name: str, x_mm: float, y_mm: float, *, reach_mm: float = 75.0,
         step_mm: float = 25.4) -> tuple[Inference, Inference]:  # fmt: skip
    """Where an item dropped at (``x_mm``, ``y_mm``) comes to rest: at the nearest inference
    within ``reach_mm`` on each axis, else a whole ``step_mm`` from the nearer wall."""
    it = plan.item(name)
    w, d = it.extent_mm
    room = (plan.width_mm, plan.depth_mm)
    out = []
    for axis, choices in enumerate(infer(plan, name, x_mm, y_mm)):
        if choices and choices[0].off_mm <= reach_mm:
            out.append(choices[0])
            continue
        size = (w, d)[axis]
        at = min(max((x_mm, y_mm)[axis], 0.0), max(room[axis] - size, 0.0))
        box = (at, at, at + size, at + size)
        s = _to_walls(plan, it, box, axis)
        s = replace(s, distance_mm=round((s.distance_mm or 0.0) / step_mm) * step_mm)
        _, low = _start(plan, {}, it, s)
        out.append(Inference("xy"[axis], round(low, 3), round(abs(low - (x_mm, y_mm)[axis]), 3),
                             str(s), f"{fmt(s.distance_mm or 0.0)} from the {s.to}"))  # fmt: skip
    return out[0], out[1]


# --- drawing -------------------------------------------------------------------------------


def drawing(plan: RoomPlan, *, was: RoomPlan | None = None) -> Drawing:
    """The plan at full size: walls, doors and their swings, each item with its front marked, the
    clear space it needs (red where something is in it), and each statement as a dimension. With
    ``was``, an earlier plan, also what is different: a dashed outline where each moved item
    stood and an arrow from there, and what is new or removed."""
    boxes = positions(plan)
    w, d = plan.width_mm, plan.depth_mm
    out = Drawing(title=plan.name, desc=f"Floor plan of {plan.name}, {fmt(w)} by {fmt(d)}.",
                  font=70.0, stroke=8.0)  # fmt: skip
    t = 100.0  # the walls, drawn outside the room so nothing against one is hidden
    out.add(Rect(-t, -t, w + 2 * t, d + 2 * t, fill="#495057", layer="spaces/walls"))
    out.add(Rect(0, 0, w, d, fill="#ffffff", layer="spaces/walls"))
    bad = {r for p in check(plan) if p.severity == "error" for r in p.refs}
    short = _short(plan, boxes)
    for it in plan.items:
        c = _clearance(it)
        for side, z in _zones(it, boxes[it.name]):
            x0, y0 = max(z[0], 0.0), max(z[1], 0.0)
            x1, y1 = min(z[2], w), min(z[3], d)
            if x1 <= x0 or y1 <= y0:
                continue
            tight = (it.name, side) in short
            fill, color = ("#fbdcdc", "#c92a2a") if tight else ("#e7f1fb", "#1c7ed6")
            what = f"{it.name}: {fmt(c.side(side))} {side} clearance"
            out.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=fill, stroke=color, width=6, dash=True,
                         layer="spaces/clearances", title=what))  # fmt: skip
            if tight:
                text = f"{fmt(short[it.name, side][0])} clear,\n{fmt(c.side(side))} needed"
                out.add(Text(x0 + (x1 - x0) * 0.6, y0 + (y1 - y0) * 0.6, text, 50, color=color,
                             layer="spaces/clearances/labels"))  # fmt: skip
    outline = walls(rect(0, 0, w, d))
    fits = [o for _, o in _openings(plan) if o.fits(outline[o.wall - 1], 1e9)]
    for o in fits:
        wall = outline[o.wall - 1]
        (ax, ay), (bx, by) = o.jambs(wall)
        nx, ny = wall.outward
        xs, ys = sorted((ax, bx + nx * t)), sorted((ay, by + ny * t))
        out.add(Rect(xs[0], ys[0], xs[1] - xs[0], ys[1] - ys[0], fill="#ffffff",
                     layer="spaces/walls"))  # fmt: skip
        x, y = o.tag_point(wall, inset_mm=-170)
        out.add(Text(x, y, o.name, 70, color=INK, layer="spaces/labels"))
    out.add(*(s for s in plan_shapes(outline, fits) if s.layer.endswith("doors")))
    for it in plan.items:
        x0, y0, x1, y1 = boxes[it.name]
        data = (("name", it.name), ("facing", it.facing), ("item", it.kind))
        fill = {"rack": "#e9ecef", "panel": "#ffe8cc", "box": "#f1f3f5"}[it.kind]
        line = "#c92a2a" if it.name in bad else INK
        out.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=fill, stroke=line, width=10, layer="equipment",
                     title=f"{it.name} · {it.rack_type or it.kind} · facing {it.facing}",
                     meta=Meta(id=f"item-{it.name}", kind="item", data=data)))  # fmt: skip
        dx, dy = COMPASS[it.facing]
        front = {(0, 1): (x0, y1, x1, y1), (0, -1): (x0, y0, x1, y0),
                 (1, 0): (x1, y0, x1, y1), (-1, 0): (x0, y0, x0, y1)}[dx, dy]  # fmt: skip
        out.add(Line(*front, stroke=line, width=34, layer="equipment"))
        size = min(90.0, max(45.0, min(x1 - x0, y1 - y0) / 3))
        beside = min(x1 - x0, y1 - y0) < 200  # too thin to write in: past its end
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if beside:
            cx, cy = (cx + dx * 80, y1 + 60) if dx else (x1 + 120, cy + dy * 80)
        out.add(
            Text(
                cx,
                cy,
                it.name,
                size,
                color=INK,
                layer="equipment/labels",
                halo="#ffffff" if beside else None,
            )
        )
    for it in plan.items:
        for s in it.at:
            out.add(*_mark(plan, boxes, it, s))
    if was is not None:
        out.add(*_differences(was, plan, boxes))
    out.add(Dim(0, d + 100, w, d + 100, fmt(w), -330, layer="spaces/dimensions"))
    out.add(Dim(w + 100, 0, w + 100, d, fmt(d), 330, vertical=True, layer="spaces/dimensions"))
    out.add(Text(-250, -200, "N ↑", 90, color=MUTED, layer="notes"))
    out.fit(120)
    return out


def _differences(was: RoomPlan, plan: RoomPlan, boxes: dict[str, Box]) -> list:
    """Where moved items stood, with an arrow to where they are, and what is new or gone."""
    out: list = []
    layer, ink = "changes", {"moved": "#d9480f", "removed": "#c92a2a", "added": "#2b8a3e"}
    old = positions(was)

    def outline(box: Box, kind: str, text: str, *, grow: float = 0.0, below: bool = False) -> None:
        x0, y0, x1, y1 = box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow
        out.append(Rect(x0, y0, x1 - x0, y1 - y0, stroke=ink[kind], width=14, dash=not grow,
                        layer=layer, title=text))  # fmt: skip
        out.append(Text((x0 + x1) / 2, y1 + 50 if below else y0 - 45, text, 60, color=ink[kind],
                        halo="#ffffff", layer=f"{layer}/labels"))  # fmt: skip

    for name, box in old.items():
        if name not in boxes:
            outline(box, "removed", f"{name} removed")
            continue
        b = boxes[name]
        dx, dy = ((b[k] + b[k + 2] - box[k] - box[k + 2]) / 2 for k in (0, 1))
        if not (by := _shift(dx, dy)):
            continue
        # The label on the side it left, and the arrow between corners there, clear of names.
        behind = 3 if dy <= 0 else 1
        outline(box, "moved", f"{name} was here", below=behind == 3)
        ahead = 2 if dx >= 0 else 0
        ax, ay, zx, zy = box[ahead], box[behind], b[ahead], b[behind]
        title = f"{name} moves {by}"
        out.append(Line(ax, ay, zx, zy, stroke=ink["moved"], width=16, layer=layer, title=title))
        long = hypot(zx - ax, zy - ay)
        if long < EPS_MM:
            continue
        ux, uy = (zx - ax) / long, (zy - ay) / long
        head = min(80.0, long / 2)
        for turn in (0.5, -0.5):
            out.append(Line(zx, zy, zx - head * (ux - turn * uy), zy - head * (uy + turn * ux),
                            stroke=ink["moved"], width=16, layer=layer, title=title))  # fmt: skip
    for name, box in boxes.items():
        if name not in old:
            outline(box, "added", f"{name} is new", grow=24)
    return out


def _mark(plan: RoomPlan, boxes: dict[str, Box], it: Item, s: Statement) -> list:
    """A statement on the drawing: a dimension for a distance, a thin dashed line for an
    alignment. Nothing for a distance of zero."""
    axis = _axis(it.side(s.edge))
    at, _ = _line(plan, boxes, s, axis)
    b = boxes[it.name]
    title = f"{it.name}: {s}"
    if s.distance_mm is None:
        o = boxes.get(s.to, b)
        lo, hi = min(b[1 - axis], o[1 - axis]) - 60, max(b[3 - axis], o[3 - axis]) + 60
        ends = (at, lo, at, hi) if axis == 0 else (lo, at, hi, at)
        return [Line(*ends, stroke="#862e9c", width=7, dash=True, layer="equipment/statements",
                     title=title)]  # fmt: skip
    if s.distance_mm < EPS_MM:
        return []
    side = it.side(s.edge)
    mine = (b[axis] + b[axis + 2]) / 2 if s.edge in ("center", "middle") else (
        b[axis + 2] if COMPASS[side][axis] > 0 else b[axis])  # fmt: skip
    lo, hi = sorted((at, mine))
    across = b[1 - axis] + (b[3 - axis] - b[1 - axis]) * 0.12
    if b[3 - axis] - b[1 - axis] < 200:  # too thin to dimension over: just in front of it
        front = COMPASS[it.facing][1 - axis]
        across = b[1 - axis] - 60 if front < 0 else b[3 - axis] + 60
    ends = (lo, across, hi, across) if axis == 0 else (across, lo, across, hi)
    return [Dim(*ends, fmt(s.distance_mm), 0, vertical=axis == 1, layer="equipment/dimensions",
                title=title)]  # fmt: skip


# --- edits as data -------------------------------------------------------------------------

EDITS: dict[str, Callable[..., RoomPlan]] = {
    "add": add,
    "place": place,
    "remove": remove,
    "repeat": repeat,
    "keep": keep,
    "unkeep": unkeep,
}


def edit(plan: RoomPlan, edits: Sequence[dict]) -> RoomPlan:
    """Apply edits given as data, all or none, as one revision: each is an ``op`` of ``EDITS``
    and its arguments.

    >>> plan = from_text("room TR-1, 12 ft x 10 ft")
    >>> plan = edit(plan, [
    ...     {"op": "add", "line": "rack R1, generic-2-post-45u",
    ...      "at": ["rear 24 in from north wall", "left 30 in from west wall"]},
    ...     {"op": "repeat", "name": "R1", "count": 2, "gap": "6 in"}])
    >>> [i.name for i in plan.items], plan.revision
    (['R1', 'R2', 'R3'], 2)
    """
    now = plan
    for e in edits:
        args = {k: v for k, v in e.items() if k != "op"}
        fn = EDITS.get(e.get("op", ""))
        if fn is None:
            raise PlanError(f"“{e.get('op')}” is not an edit: use {', '.join(EDITS)}.")
        if isinstance(args.get("at"), str):
            args["at"] = [args["at"]]
        try:
            now = fn(now, **args)
        except (TypeError, AttributeError):
            raise PlanError(f"The {e['op']} edit has a wrong or missing argument.") from None
    return replace(now, revision=plan.revision + 1)
