"""Racks laid out in a room by statements: a position said as a person says it, and kept.

A ``RoomPlan`` is a room, its doors, the racks, panels and other boxes in it, and the trays over
them. Each ``Item`` stands where two statements put it, one side to side and one front to back:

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

There are always cases to design around, so a rule can be loosened or dropped. Say why with
``because``, and the reason stays with the plan, on its drawing and in its text:

>>> eased = keep(tight, "R1 front 80 in from south wall", reason="the lift needs 80 in, not 84")
>>> print(to_text(eased).splitlines()[-1])
keep R1 front 80 in from south wall, because the lift needs 80 in, not 84

``set_aside`` lists what was kept against a rule, with its reason. A code requirement also needs
someone's approval: ``approve`` records who gave it, and until then it reads as not approved yet.

>>> near = place(tight, "R1", ["rear 36 in from north wall, because the ladder rack is there"])
>>> for one in set_aside(near):
...     print(one)
R1 front is 69 1/16 in from south wall, 14 15/16 in short of the 84 in you asked to keep. Kept \
because the ladder rack is there.

A ``guide`` is a line to place things from, like a chalk line on the floor. It is placed from a
wall, an item or another guide, and what is placed from it follows it:

>>> lined = guide(plan, "G1, 48 in from north wall")
>>> lined = place(lined, "R1", ["front aligned with G1"])
>>> lined = guide(lined, "G1, 54 in from north wall")
>>> [round(v, 1) for v in positions(lined)["R2"]]
[1434.4, 991.6, 1954.4, 1371.6]

``lay_tiles`` lays floor tiles, named as ``spaces.floor.Grid`` names them, to line things up with.
Say which side of a column or a row of them, or of one tile:

>>> floored = lay_tiles(plan, "24 in x 24 in, AA01 at 0 in from west wall, 6 in from north wall")
>>> floored = place(floored, "R1", ["left aligned with tile AC west", "front aligned with tile 02 \
south"])
>>> [round(v, 1) for v in positions(floored)["R1"]]
[1219.2, 991.6, 1739.2, 1371.6]

``lock`` settles an item or a guide: an edit that would move or change it is refused, even one
to something it is placed from.

>>> try:
...     place(lock(plan, "R2"), "R1", ["left 36 in from west wall"])
... except PlanError as e:
...     print(e)
R2 is locked, and this would move it. Work around it, or unlock it first.

A room that isn't a rectangle has an ``outline``: its corners, east and south of the northwest
corner of the rectangle around it. Its walls are numbered, so that a statement, a door or a rating
can say which. Wall 1 runs from the first corner to the second:

>>> el = from_text('''
... room TR-2, 16 ft x 12 ft
... outline 0 in x 0 in, 16 ft x 0 in, 16 ft x 7 ft, 10 ft x 7 ft, 10 ft x 12 ft, 0 in x 12 ft
... door D1, wall 4, 36 in, 12 in from south end, swings in, hinge south
... rack R1, generic-2-post-45u, facing south, clearance front 36 in
...   front 30 in from wall 3
...   right 0 in from east wall
... ''')
>>> [p.message for p in check(el)]
['R1 has 30 in clear at its front, up to wall 3: 6 in short of the 36 in clearance.']

A ``tray`` is a straight run of ladder rack or cable tray over the floor, facing the way it runs.
It has a statement for each end and one across it, so it gets longer as the racks move apart:

>>> over = add(plan, "tray T1, ladder, 12 in wide, 90 in above floor, facing east",
...            ["rear 0 in from west wall", "front aligned with R2 left",
...             "center aligned with R1 middle"])
>>> [round(v, 1) for v in positions(over)["T1"]]
[0.0, 647.2, 1434.4, 952.0]

``rate`` flags a wall as fire rated, so that nobody runs a cable through it without firestop:

>>> print(to_text(rate(plan, "north", 2, reason="stair behind it")).splitlines()[1])
fire-rated north wall, 2 h, because stair behind it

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

``spaces.snapping`` shows on a web page where a dragged item would stop.
``spaces.placing_layout`` starts a plan from a room of a ``Layout``, such as one read from an
architect's IFC model, with its columns locked where they are.

A plan saves as a record of its own (``ictdesign.serialize``, format ``ictdesign.room-plan``),
which programs read without knowing the text's grammar, and in a ``*.ict`` file with the rest of
its design (``ictdesign.package``).

This module is provisional: names may change before it is released.
"""

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace
from functools import cache
from math import atan2, ceil, degrees, floor, hypot, inf
from textwrap import wrap
from typing import TYPE_CHECKING, Literal

from .. import units
from ..draw import INK, MUTED, Dim, Drawing, Layer, Line, Meta, Polygon, Rect, Text, standard_layers
from ..errors import ICTDesignError
from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    boxes_overlap,
    clip_to_box,
    grow_box,
    inside,
    offset_curve,
    rect,
)
from ..lines import next_name
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .clearances import SIDES, Clearance, clearance, working_space, zones
from .rack_views import frame
from .racks import rack_type
from .walls import Wall, WallOpening, plan_shapes, walls

if TYPE_CHECKING:
    from ..draw.sheets import Table
    from .floor import Grid

__all__ = [
    "Change",
    "Comparison",
    "Door",
    "FireRating",
    "Guide",
    "Inference",
    "Item",
    "Lock",
    "PlanError",
    "Problem",
    "Rule",
    "RoomPlan",
    "SetAside",
    "Statement",
    "Target",
    "Tiles",
    "add",
    "align",
    "approve",
    "assign",
    "check",
    "compare",
    "copy",
    "drawing",
    "edit",
    "explain",
    "extract",
    "fmt",
    "from_text",
    "guide",
    "infer",
    "insert",
    "keep",
    "lay_tiles",
    "length_mm",
    "lock",
    "place",
    "place_together",
    "positions",
    "pull",
    "rate",
    "remove",
    "rename",
    "repeat",
    "set_aside",
    "set_aside_table",
    "snap",
    "space_evenly",
    "statement",
    "swap",
    "targets",
    "to_text",
    "unkeep",
    "unlock",
]

EPS_MM = 0.01
COMPASS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
RIGHT = {"south": "east", "north": "west", "east": "north", "west": "south"}
_OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
EDGES = ("front", "rear", "left", "right", "center", "middle")
KINDS = ("rack", "panel", "box", "tray")
SYSTEMS = {"telecom": "Telecom", "power": "Power", "security": "Security", "av": "A/V"}
_USUAL = {"rack": "telecom", "panel": "power"}  # what an item belongs to unless it says so
MAX_ITEMS = 200
_FIRE = "#b42318"  # as on a floor plan
_MAX_CORNERS = 64
_MAX_RATING_H = 4  # the longest rating building codes ask of a wall
_LEAST_TILE_MM = 100.0
NEC = "nec-110-26"


class PlanError(ICTDesignError):
    """A plan that doesn't read, or an edit that can't apply to it."""


# --- lengths -------------------------------------------------------------------------------


def length_mm(text: str) -> float:
    """A length as people write it, in mm (``units.length_mm``).

    >>> [round(length_mm(t), 1) for t in ("36 in", "3 ft 6 in", "3'-6\\"", "900 mm", "1 1/2 in")]
    [914.4, 1066.8, 1066.8, 900.0, 38.1]
    """
    try:
        return units.length_mm(text)
    except units.UnitError as e:
        raise PlanError(str(e)) from None


def fmt(mm: float, *, exact: bool = False) -> str:
    """A length to read: in inches, to the nearest 1/16, with feet from 10 ft up. ``exact``
    keeps a length that isn't on a 1/16 as mm, so it reads back the same
    (``units.length_text``).

    >>> fmt(914.4), fmt(3657.6), fmt(900), fmt(900, exact=True)
    ('36 in', '12 ft', '35 7/16 in', '900 mm')
    """
    return units.length_text(mm, words=True, exact=exact)


# --- the document --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Statement:
    """Where one of an item's edges is: ``distance_mm`` from an edge of the room or of another
    item, or in line with it when ``distance_mm`` is None.

    ``edge`` is the item's ``front``, ``rear``, ``left`` or ``right``, its ``center`` line (half
    way from left to right) or its ``middle`` (half way from front to rear). ``to`` is ``"north
    wall"`` (or south, east, west), ``"wall 3"`` in a room with an ``outline``, ``"room"`` for its
    center, or an item's name with its edge in ``to_edge``, or a guide's name alone. It can also be
    floor tiles, with the compass side of them in ``to_edge`` or ``center``: ``"tile AC"`` for a
    column, ``"tile 05"`` for a row or ``"tile AC05"`` for one tile. ``reason`` is why, for
    whoever comes next; ``str`` leaves it out."""

    edge: str
    to: str
    to_edge: str = ""
    distance_mm: float | None = None
    reason: str = ""

    def __str__(self) -> str:
        where = " ".join(filter(None, (self.to, self.to_edge)))
        if self.distance_mm is None:
            return f"{self.edge} aligned with {where}"
        return f"{self.edge} {fmt(self.distance_mm, exact=True)} from {where}"


@dataclass(frozen=True, slots=True)
class Item:
    """Something standing on the floor: a ``rack`` of a ``rack_type``, an electrical ``panel``
    or any other ``box``, the last two with their own width and depth. ``clearance`` is a slug of
    ``clearances.toml`` or sides, such as ``front 36 in, rear 24 in``, and ``reason`` says why it
    is that. ``system`` is the one of ``SYSTEMS`` it belongs to, such as ``security``, and is empty
    where that is the usual one for its kind (``belongs_to`` gives either).

    A ``tray`` hangs over the floor instead: one straight run of ladder rack, cable tray or another
    ``carrier`` of ``pathways.components.CARRIERS``, ``width_mm`` wide, its underside
    ``elevation_mm`` above the finished floor. It runs the way it is ``facing``, and has three
    statements: one for its ``front`` end, one for its ``rear`` end and one across it, so its
    length follows from what it runs between. Its left and right are seen from its front end, as a
    rack's are."""

    name: str
    kind: str = "rack"
    rack_type: str = ""
    width_mm: float = 0.0
    depth_mm: float = 0.0
    facing: str = "south"
    clearance: str = ""
    at: tuple[Statement, ...] = ()
    reason: str = ""
    carrier: str = ""
    elevation_mm: float = 0.0
    system: str = ""

    @property
    def belongs_to(self) -> str:
        """The system it is part of: a rack is ``telecom`` and a panel ``power`` unless it says
        otherwise. Empty for a box that doesn't say, and for a tray, which carries any of them."""
        return self.system or _USUAL.get(self.kind, "")

    @property
    def is_tray(self) -> bool:
        """Whether it hangs over the floor."""
        return self.kind == "tray"

    def _places(self, s: Statement) -> str:
        """What a statement settles: where it is along an axis (``x`` or ``y``), or for a tray one
        of its ends."""
        if self.is_tray and s.edge in ("front", "rear"):
            return s.edge
        return "xy"[_axis(self.side(s.edge))]

    @property
    def size_mm(self) -> tuple[float, float]:
        """Its width across the front and its depth. A tray's length is not its own: it is what
        ``positions`` gives."""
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
                return _OPPOSITE[self.facing]
            case "right":
                return RIGHT[self.facing]
            case "left":
                return _OPPOSITE[RIGHT[self.facing]]
            case "center":
                return "east" if self.facing in ("north", "south") else "south"
            case "middle":
                return "south" if self.facing in ("north", "south") else "east"
        raise PlanError(f"“{edge}” is not an edge: use {', '.join(EDGES)}.")


@dataclass(frozen=True, slots=True)
class Door:
    """A door in a wall: its ``wall``, a compass side or, in a room with an ``outline``, ``wall 3``;
    its width, how far it is from the adjoining wall or that end, ``from_wall``, the side its hinges
    are on and whether it swings ``in`` or ``out``."""

    name: str
    wall: str
    width_mm: float
    offset_mm: float
    from_wall: str
    swing: Literal["in", "out"] = "in"
    hinge: str = ""


@dataclass(frozen=True, slots=True)
class Rule:
    """A least distance to keep between an item's edge and something it faces. Why is the
    ``reason`` of its statement."""

    item: str
    statement: Statement

    def __str__(self) -> str:
        return f"{self.item} {self.statement}"


@dataclass(frozen=True, slots=True)
class Guide:
    """A line across the room to place things from. ``at`` says where, as a ``Statement`` with no
    ``edge``: a distance from a wall or an item's edge, or in line with that edge. From another
    guide, ``edge`` is the way to go: ``south`` for ``24 in south of G1``."""

    name: str
    at: Statement

    def __str__(self) -> str:
        s = self.at
        if s.edge:
            return f"{fmt(s.distance_mm or 0.0, exact=True)} {s.edge} of {s.to}"
        return str(s).strip()


@dataclass(frozen=True, slots=True)
class Lock:
    """An item or guide that edits may not move or change, and why."""

    name: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class FireRating:
    """A ``wall`` of the room that is fire rated, named as a ``Door`` has it, for how many hours,
    and why or by what."""

    wall: str
    rating_h: float
    reason: str = ""


@dataclass(frozen=True, slots=True)
class Tiles:
    """Floor tiles in a room: their size east to west and north to south, and one of them,
    ``first``, with its northwest corner ``x_mm`` from the west wall and ``y_mm`` from the north.
    Columns are lettered to the east, ``AA``, ``AB``, ``AC``, and rows numbered to the south from
    ``01``, as ``spaces.floor.Grid`` names them."""

    width_mm: float
    depth_mm: float
    first: str = "AA01"
    x_mm: float = 0.0
    y_mm: float = 0.0

    def __str__(self) -> str:
        w, d, x, y = (
            fmt(v, exact=True) for v in (self.width_mm, self.depth_mm, self.x_mm, self.y_mm)
        )
        return f"{w} x {d}, {self.first} at {x} from west wall, {y} from north wall"

    @property
    def _grid(self) -> "Grid":
        """The tiles as a grid of a layout, from AA01."""
        from .floor import Grid

        m = _TILE.match(self.first)
        if not m or not m[1] or not m[2] or not int(m[2]):
            raise PlanError(f"“{self.first}” is not a tile: use two letters and a number, such as "
                            "AC05.")  # fmt: skip
        i, j = _letter(m[1]), int(m[2]) - 1
        origin = self.x_mm - i * self.width_mm, self.y_mm - j * self.depth_mm
        return Grid("Floor tiles", origin, self.width_mm, self.depth_mm)


@dataclass(frozen=True, slots=True)
class RoomPlan:
    """A room, the ``guides`` across it and what stands in it. ``width_mm`` is east to west and
    ``depth_mm`` north to south. ``dropped`` has the rules that were dropped for a reason: they
    are not checked. ``fire_ratings`` flags the walls that are fire rated, and ``tiles`` are the
    floor tiles to line things up with. ``outline`` has the corners of a room that isn't a
    rectangle, in order, east and south of the northwest corner of the rectangle around it, which
    ``width_mm`` and ``depth_mm`` are the size of; wall 1 runs from the first corner to the second.
    Every edit gives a new plan, one ``revision`` on, and
    can't change what ``locks`` hold."""

    name: str
    width_mm: float
    depth_mm: float
    doors: tuple[Door, ...] = ()
    items: tuple[Item, ...] = ()
    rules: tuple[Rule, ...] = ()
    dropped: tuple[Rule, ...] = ()
    guides: tuple[Guide, ...] = ()
    locks: tuple[Lock, ...] = ()
    revision: int = 1
    fire_ratings: tuple[FireRating, ...] = ()
    tiles: Tiles | None = None
    outline: tuple[Point, ...] = ()

    def item(self, name: str) -> Item:
        for i in self.items:
            if i.name == name:
                return i
        names = ", ".join(i.name for i in self.items) or "none yet"
        raise PlanError(f"There is no item “{name}” in {self.name}; it has {names}.")

    def _check_read(self) -> None:
        """A record holds what a plan's text can say and nothing else, so what reads as text
        reads as a record: the same names, places, clearances and one-line reasons."""
        if not _alike(from_text(to_text(self)), replace(self, revision=1)):
            raise PlanError("This plan has a name, a reason or a value that a plan can't hold.")


@cache
def _rack_size(slug: str) -> tuple[float, float]:
    try:
        f = frame(rack_type(slug))
    except (KeyError, ValueError) as e:
        raise PlanError(f"Unknown rack type “{slug}”.") from e
    return f.width_mm, f.depth_mm


# --- text ----------------------------------------------------------------------------------

_WALL = re.compile(r"^(?:(north|south|east|west) wall|wall ([1-9][0-9]?))$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
_TILE = re.compile(r"^(?:tile )?([A-Z]{2})?([0-9]{2,3})?$")

_COMMENT = re.compile(r"^\s*#.*|\s#(\s.*)?$")
MAX_REASON = 300


def _reason(text: str) -> str:
    """A reason as it is kept: one line, that no comment starts in."""
    text = " ".join(w for w in text.split() if w != "#").rstrip(".").lstrip("#")
    if len(text) > MAX_REASON:
        raise PlanError(f"Keep a reason under {MAX_REASON} characters.")
    return text


def _split_reason(text: str) -> tuple[str, str]:
    """What a line says, and why."""
    said, _, why = text.partition(", because ")
    return said, _reason(why)


def _because(reason: str) -> str:
    return f", because {reason}" if reason else ""


def _wall_said(wall: str) -> str:
    """A door's or a rating's wall as the text says it: ``north wall``, or ``wall 3``."""
    return f"{wall} wall" if wall in COMPASS else wall


def _the_wall(wall: str) -> str:
    """A wall in a sentence: ``the north wall``, or ``wall 3``."""
    return f"the {_wall_said(wall)}" if wall in COMPASS else wall


def _wall_read(text: str) -> str:
    """The wall that ``north wall`` or ``wall 3`` is, as a door or a rating keeps it, or ``""``."""
    m = _WALL.match(text.strip())
    return (m[1] or text.strip()) if m else ""


def _target(text: str) -> tuple[str, str]:
    text = text.strip()
    if _WALL.match(text):
        return text, ""
    if text in ("room", "room center"):
        return "room", "center"
    name, _, edge = text.rpartition(" ")
    if text.startswith("tile "):
        m = _TILE.match(name)
        if not m or not (m[1] or m[2]) or edge not in (*COMPASS, "center"):
            raise PlanError(f"“{text}” is not a side of a tile: use tile AC west, tile 05 north or "
                            "tile AC05 center.")  # fmt: skip
        return name, edge
    if not name and _NAME.match(edge):
        return edge, ""  # a guide
    if edge not in EDGES or not name:
        raise PlanError(f"“{text}” is not a place: use north wall, room center, a guide, or an "
                        "item and its edge, such as R1 right.")  # fmt: skip
    return name, edge


def statement(text: str) -> Statement:
    """Read a statement: ``left 6 in from R1 right`` or ``front aligned with R1 front``. Either
    can end in a reason: ``left 6 in from R1 right, because they share a cable manager``."""
    text, reason = _split_reason(" ".join(text.split()))
    edge, _, rest = text.partition(" ")
    if edge not in EDGES:
        raise PlanError(f"“{text}” should start with an edge: {', '.join(EDGES)}.")
    if rest.startswith("aligned with "):
        return Statement(edge, *_target(rest.removeprefix("aligned with ")), reason=reason)
    distance, found, where = rest.partition(" from ")
    if not found:
        raise PlanError(f"“{text}” should read as “{edge} 6 in from R1 right” or “{edge} aligned "
                        "with R1 front”.")  # fmt: skip
    return Statement(edge, *_target(where), distance_mm=length_mm(distance), reason=reason)


_OF = re.compile(rf"^(.+) ({'|'.join(COMPASS)}) of (\S+)$")


def _guide(text: str) -> Guide:
    said, reason = _split_reason(" ".join(text.split()))
    name, found, where = (p.strip() for p in said.partition(","))
    if not found:
        raise PlanError(f"“{text}” should read as “G1, 48 in from north wall”.")
    if m := _OF.match(where):
        return Guide(name, Statement(m[2], m[3], "", length_mm(m[1]), reason))
    distance, found, to = where.partition(" from ")
    if where.startswith("aligned with "):
        distance, to = "", where.removeprefix("aligned with ")
    elif not found:
        raise PlanError(f"“{where}” should read as “48 in from north wall”, “6 in from R1 right”, "
                        "“aligned with R1 front” or “24 in south of G1”.")  # fmt: skip
    target, edge = _target(to)
    if distance and _TILE.match(target):
        raise PlanError(f"“{where}” doesn't say which way. Use “aligned with”.")
    if edge == "center" and re.match(r"tile [A-Z]{2}[0-9]", target):
        raise PlanError(f"The middle of {target} runs both ways. Use its column or row, such as "
                        "“aligned with tile AC center”.")  # fmt: skip
    if edge in ("center", "middle") and distance:
        raise PlanError(f"“{where}” doesn't say which way. Use “aligned with”.")
    if not edge and not _WALL.match(target):
        raise PlanError(f"“{where}” doesn't say which way. Write it as “24 in south of {target}”.")
    if target == "room":
        raise PlanError("The middle of the room runs both ways: measure a guide from a wall.")
    return Guide(name, Statement("", target, edge, length_mm(distance) if distance else None,
                                 reason))  # fmt: skip


def _by(text: str, least: float | None = None) -> tuple[float, float]:
    a, found, b = text.strip().partition(" x ")
    if not found:
        raise PlanError(f"“{text}” should be two lengths, such as 12 ft x 10 ft.")
    size = length_mm(a), length_mm(b)
    if min(size) <= 0 if least is None else min(size) < least:
        raise PlanError(f"“{text}” should be larger than zero.")
    return size


def _door(name: str, parts: list[str]) -> Door:
    wall = _wall_read(parts[0]) if parts else ""
    if not wall or len(parts) < 3:
        raise PlanError(f"Door {name} should read as “door {name}, south wall, 36 in, 12 in from "
                        "west wall, swings in, hinge west”.")  # fmt: skip
    distance, _, corner = parts[2].partition(" from ")
    corner = corner.removesuffix(" end" if wall not in COMPASS else " wall")
    if corner not in COMPASS or (wall in COMPASS and _axis(corner) == _axis(wall)):
        beside = "a wall beside it" if wall in COMPASS else "one of its ends, such as its west end"
        raise PlanError(f"Door {name}: measure along {_the_wall(wall)} from {beside}.")
    swing: Literal["in", "out"] = "in"
    hinge = corner
    for p in parts[3:]:
        if p in ("swings in", "swings out"):
            swing = "in" if p == "swings in" else "out"
        elif p.startswith("hinge ") and p[6:] in (corner, _OPPOSITE[corner]):
            hinge = p[6:]
        else:
            raise PlanError(f"Door {name}: “{p}” doesn't read.")
    return Door(name, wall, length_mm(parts[1]), length_mm(distance), corner, swing, hinge)


def _tiles(text: str) -> Tiles:
    """Read floor tiles: ``24 in x 24 in, AC05 at 6 in from west wall, 8 in from north wall``, or
    the size alone for tiles that start in the northwest corner."""
    size, *at = (p.strip() for p in " ".join(text.split()).split(","))
    tiles = Tiles(*_by(size))
    if not at:
        return tiles
    first, _, x = at[0].partition(" at ")
    found = [d.partition(" from ") for d in (x, *at[1:])]
    if [w for _, _, w in found] != ["west wall", "north wall"]:
        raise PlanError(f"“{text}” should read as “24 in x 24 in, AC05 at 6 in from west wall, 8 "
                        "in from north wall”.")  # fmt: skip
    return replace(tiles, first=first, x_mm=length_mm(found[0][0]), y_mm=length_mm(found[1][0]))


def _tray(name: str, parts: list[str], reason: str) -> Item:
    from ..pathways.components import CARRIERS

    it = Item(name, "tray", reason=reason)
    for p in parts:
        if p in CARRIERS:
            it = replace(it, carrier=p)
        elif p.endswith(" wide"):
            it = replace(it, width_mm=length_mm(p.removesuffix(" wide")))
        elif p.endswith(" above floor"):
            it = replace(it, elevation_mm=length_mm(p.removesuffix(" above floor")))
        elif p.startswith("facing ") and p[7:] in COMPASS:
            it = replace(it, facing=p[7:])
        else:
            raise PlanError(f"{name}: “{p}” doesn't read. Its carrier is one of "
                            f"{', '.join(CARRIERS)}.")  # fmt: skip
    if not it.carrier or it.width_mm <= 0 or it.elevation_mm <= 0:
        raise PlanError(f"Tray {name} should read as “tray {name}, ladder, 12 in wide, 90 in above "
                        "floor, facing east”, facing the way it runs.")  # fmt: skip
    return it


def _item(kind: str, rest: str) -> Item:
    said, reason = _split_reason(rest)
    name, *parts = [p.strip() for p in said.split(",")]
    if kind == "tray":
        return _tray(name, parts, reason)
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
        elif p in SYSTEMS:
            it = replace(it, system="" if p == _USUAL.get(kind) else p)
        else:
            raise PlanError(f"{name}: “{p}” doesn't read.")
        i += 1
    if kind == "panel" and not it.clearance:
        it = replace(it, clearance=f"{NEC}-150v")
    return replace(it, reason=reason)


def _standing(plan: RoomPlan) -> set[str]:
    """The names of the items and guides."""
    return {i.name for i in plan.items} | {g.name for g in plan.guides}


def _fire_rating(text: str) -> FireRating:
    said, reason = _split_reason(text)
    wall, _, hours = said.partition(",")
    m = re.fullmatch(r"([0-9.]+) h", hours.strip())
    try:
        return FireRating(_wall_read(wall), float(m[1]), reason) if m else FireRating("", 0.0)
    except ValueError:
        return FireRating("", 0.0)


def _names(plan: RoomPlan) -> list[str]:
    return ([i.name for i in plan.items] + [d.name for d in plan.doors]
            + [g.name for g in plan.guides])  # fmt: skip


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _check_outline(plan: RoomPlan) -> None:
    """Refuse an outline that isn't the walls of one room, or that nothing can be placed in."""
    if not (pts := plan.outline):
        return
    if not 3 <= len(pts) <= _MAX_CORNERS:
        raise PlanError(f"An outline has 3 to {_MAX_CORNERS} corners.")
    size = bounding_box(pts)
    if any(abs(a - b) > EPS_MM for a, b in zip(size, (0.0, 0.0, plan.width_mm, plan.depth_mm),
                                               strict=True)):  # fmt: skip
        w, d = fmt(size[2] - size[0], exact=True), fmt(size[3] - size[1], exact=True)
        raise PlanError("The outline's corners are measured from the northwest corner of the "
                        f"rectangle around the room, and the room is that size. It is {w} x {d}, "
                        f"from {fmt(size[0])} east and {fmt(size[1])} south.")  # fmt: skip
    edges = list(zip(pts, (*pts[1:], pts[0]), strict=True))
    if any(hypot(b[0] - a[0], b[1] - a[1]) < EPS_MM for a, b in edges):
        raise PlanError("The outline has the same corner twice in a row. Leave one out.")
    for n, e in enumerate(edges):
        for m in range(n + 1, len(edges)):
            beside = m == n + 1 or (n == 0 and m == len(edges) - 1)
            if not beside and _meet(*e, *edges[m]):
                raise PlanError(f"The outline's walls {n + 1} and {m + 1} cross.")
    if not {0, 1} <= {_square(w) for w in _walls(plan)}:
        raise PlanError("The room needs a wall that runs north to south and one that runs east to "
                        "west, to measure from. Turn it square to the plan.")  # fmt: skip


def _meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Whether two lengths of wall touch."""

    def turn(p: Point, q: Point, at: Point) -> float:
        """How far ``at`` is off the line from ``p`` to ``q``, to its right."""
        off = (q[0] - p[0]) * (at[1] - p[1]) - (q[1] - p[1]) * (at[0] - p[0])
        return off / hypot(q[0] - p[0], q[1] - p[1])

    ways = turn(a, b, c), turn(a, b, d), turn(c, d, a), turn(c, d, b)
    if max(map(abs, ways)) < EPS_MM:  # all on one line
        k = 0 if abs(b[0] - a[0]) > abs(b[1] - a[1]) else 1
        return max(min(a[k], b[k]), min(c[k], d[k])) <= min(max(a[k], b[k]), max(c[k], d[k]))
    (p, q), (u, v) = ways[:2], ways[2:]
    return min(p, q) <= EPS_MM and max(p, q) >= -EPS_MM and (
        min(u, v) <= EPS_MM and max(u, v) >= -EPS_MM)  # fmt: skip


def _valid(plan: RoomPlan) -> RoomPlan:
    names = _names(plan)
    for n in names:
        if not _NAME.match(n) or names.count(n) > 1:
            why = "is used twice" if names.count(n) > 1 else (
                "should be letters, digits, dots and dashes")  # fmt: skip
            raise PlanError(f"The name “{n}” {why}.")
    if len(plan.items) > MAX_ITEMS:
        raise PlanError(f"A room holds up to {MAX_ITEMS} items.")
    if len(plan.guides) > MAX_ITEMS:
        raise PlanError(f"A room holds up to {MAX_ITEMS} guides.")
    if min(plan.width_mm, plan.depth_mm) <= 0:
        raise PlanError("Give the room a width and a depth.")
    _check_outline(plan)
    for o in plan.doors:
        wall = _one_wall(plan, o.wall)
        if _axis(o.from_wall) != _runs(wall) or _axis(o.hinge or o.from_wall) != _runs(wall):
            raise PlanError(f"Door {o.name}: {_the_wall(o.wall)} has no {o.from_wall} end.")
    for i in plan.items:
        _clearance(i)
    if t := plan.tiles:
        if min(t.width_mm, t.depth_mm) < _LEAST_TILE_MM:
            raise PlanError(f"Floor tiles should be {fmt(_LEAST_TILE_MM)} or more each way.")
        if not (0 <= t.x_mm <= plan.width_mm and 0 <= t.y_mm <= plan.depth_mm):
            raise PlanError(f"Tile {t.first} should start inside the room.")
        _ = t._grid
    boxes = positions(plan)
    for g in plan.guides:
        axis, at = _guide_at(plan, boxes, g.name)
        if not -EPS_MM <= at <= (plan.width_mm, plan.depth_mm)[axis] + EPS_MM:
            raise PlanError(f"Guide {g.name} would be outside the room.")
    for r in plan.rules:
        _measure(plan, boxes, r)
    rated = [_one_wall(plan, f.wall) for f in plan.fire_ratings if f.wall]
    for f in plan.fire_ratings:
        if not f.wall or not 0 < f.rating_h <= _MAX_RATING_H:
            raise PlanError("A fire rating should read as “fire-rated north wall, 1 h”, with up to "
                            f"{_MAX_RATING_H} hours.")  # fmt: skip
        if rated.count(_one_wall(plan, f.wall)) > 1:
            raise PlanError(f"{_cap(_the_wall(f.wall))} has two fire ratings.")
    for k in plan.locks:
        if k.name not in _standing(plan):
            raise PlanError(f"There is no item or guide “{k.name}” to lock.")
    return plan


def from_text(text: str) -> RoomPlan:
    """Read a plan. A line indented under an item is a statement about it. An item's line, a
    statement and a rule can end in ``, because`` and a reason. ``#`` starts a comment."""
    plan: RoomPlan | None = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = _COMMENT.sub("", raw).rstrip()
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
            elif word == "outline":
                plan = replace(plan, outline=tuple(_by(c, least=0.0) for c in rest.split(",")))
            elif word == "door":
                plan = replace(plan, doors=(*plan.doors, _door(name, parts)))
            elif word == "tiles":
                if plan.tiles:
                    raise PlanError("A room has one floor of tiles.")
                plan = replace(plan, tiles=_tiles(rest))
            elif word in KINDS:
                plan = replace(plan, items=(*plan.items, _item(word, rest)))
            elif word == "keep":
                plan = replace(plan, rules=(*plan.rules, _rule(rest)))
            elif word == "guide":
                plan = replace(plan, guides=(*plan.guides, _guide(rest)))
            elif word == "lock":
                locked, why = _split_reason(rest)
                plan = replace(plan, locks=(*plan.locks, Lock(locked.strip(), why)))
            elif word == "fire-rated":
                plan = replace(plan, fire_ratings=(*plan.fire_ratings, _fire_rating(rest)))
            elif word == "dropped":
                plan = replace(plan, dropped=(*plan.dropped, _rule(rest)))
            else:
                raise PlanError(f"“{word}” is not one of room, outline, door, tiles, guide, rack, "
                                "panel, box, tray, keep, dropped, fire-rated or lock.")  # fmt: skip
        except PlanError as e:
            raise PlanError(f"Line {n}: {e}") from None
    if plan is None:
        raise PlanError("Start with the room, such as “room TR-1, 12 ft x 10 ft”.")
    return _valid(plan)


def _alike(a: object, b: object) -> bool:
    """The same, but for lengths, which text rounds."""
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= EPS_MM
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(map(_alike, a, b))
    if is_dataclass(a) and type(a) is type(b):
        return all(_alike(getattr(a, f.name), getattr(b, f.name)) for f in fields(a))
    return a == b


def _door_said(d: Door) -> str:
    end = "wall" if d.wall in COMPASS else "end"
    return (f"{_wall_said(d.wall)}, {fmt(d.width_mm, exact=True)}, {fmt(d.offset_mm, exact=True)} "
            f"from {d.from_wall} {end}, swings {d.swing}, hinge {d.hinge}")  # fmt: skip


def _what(it: Item, *, exact: bool = False) -> str:
    """An item's rack type or its size."""
    if it.is_tray:
        return (f"{it.carrier}, {fmt(it.width_mm, exact=exact)} wide, "
                f"{fmt(it.elevation_mm, exact=exact)} above floor")  # fmt: skip
    return it.rack_type or f"{fmt(it.width_mm, exact=exact)} x {fmt(it.depth_mm, exact=exact)}"


def _outline_said(outline: Sequence[Point]) -> str:
    return ", ".join(f"{fmt(x, exact=True)} x {fmt(y, exact=True)}" for x, y in outline)


def to_text(plan: RoomPlan) -> str:
    """The plan as text that ``from_text`` reads back the same (the revision is not in it)."""
    w, d = fmt(plan.width_mm, exact=True), fmt(plan.depth_mm, exact=True)
    out = [f"room {plan.name}, {w} x {d}"]
    if plan.outline:
        out.append(f"outline {_outline_said(plan.outline)}")
    out += [f"door {o.name}, {_door_said(o)}" for o in plan.doors]
    out += [f"fire-rated {_wall_said(f.wall)}, {f.rating_h:g} h{_because(f.reason)}"
            for f in plan.fire_ratings]  # fmt: skip
    out += [f"tiles {plan.tiles}"] if plan.tiles else []
    out += [f"guide {g.name}, {g}{_because(g.at.reason)}" for g in plan.guides]
    for i in plan.items:
        what = _what(i, exact=True) + (f", {i.system}" if i.system else "")
        extra = f", clearance {i.clearance}" if i.clearance else ""
        out.append(f"{i.kind} {i.name}, {what}, facing {i.facing}{extra}{_because(i.reason)}")
        out += [f"  {s}{_because(s.reason)}" for s in i.at]
    out += [f"keep {r}{_because(r.statement.reason)}" for r in plan.rules]
    out += [f"dropped {r}{_because(r.statement.reason)}" for r in plan.dropped]
    out += [f"lock {k.name}{_because(k.reason)}" for k in plan.locks]
    return "\n".join(out)


# --- where things are ----------------------------------------------------------------------


def _axis(side: str) -> int:
    return 0 if COMPASS[side][0] else 1


@cache
def _walls_of(outline: tuple[Point, ...]) -> tuple[Wall, ...]:
    return walls(outline)


def _walls(plan: RoomPlan) -> tuple[Wall, ...]:
    """The room's walls, numbered from 1 as the outline has them."""
    return _walls_of(plan.outline or rect(0, 0, plan.width_mm, plan.depth_mm))


def _runs(wall: Wall) -> int:
    """The axis a wall runs along, or is nearest to."""
    (x0, y0), (x1, y1) = wall.start, wall.end
    return 0 if abs(x1 - x0) >= abs(y1 - y0) else 1


def _square(wall: Wall) -> int | None:
    """The axis a distance from a wall is measured along, or None for one at an angle."""
    run = _runs(wall)
    return 1 - run if abs(wall.start[1 - run] - wall.end[1 - run]) <= EPS_MM else None


def _walls_named(plan: RoomPlan, name: str) -> list[Wall]:
    """The walls that ``north``, ``north wall`` or ``wall 3`` is: more than one where a room has
    several on its north side, which are all on one line."""
    found = _walls(plan)
    if plan.outline:
        m = _WALL.match(name)
        if m and m[2]:
            if int(m[2]) > len(found):
                raise PlanError(f"There is no {name}: {plan.name} has {len(found)} walls.")
            return [found[int(m[2]) - 1]]
    elif name.startswith("wall "):
        raise PlanError(f"{plan.name} is a rectangle: use the north, south, east or west wall.")
    side = name.removesuffix(" wall")
    far = (plan.width_mm, plan.depth_mm)
    axis = _axis(side)
    edge = far[axis] if COMPASS[side][axis] > 0 else 0.0
    found = tuple(w for w in found if w.side == side and _square(w) == axis
                  and abs(w.start[axis] - edge) <= EPS_MM)  # fmt: skip
    if not found:
        raise PlanError(f"{plan.name} has no straight wall all the way {side}. Use a wall's "
                        "number, such as wall 3.")  # fmt: skip
    return list(found)


def _one_wall(plan: RoomPlan, name: str) -> Wall:
    """The wall that a door or a rating is in."""
    found = _walls_named(plan, name)
    if len(found) > 1:
        which = " and ".join(w.name for w in found)
        raise PlanError(f"{plan.name} has more than one {name} wall. Say which: {which}.")
    return found[0]


def _wall_name(plan: RoomPlan, wall: Wall) -> str:
    """What a statement calls a wall: ``north wall`` where it is the only one all the way north,
    else ``wall 3``."""
    if not plan.outline:
        return f"{wall.side} wall"
    try:
        alone = _walls_named(plan, f"{wall.side} wall") == [wall]
    except PlanError:
        alone = False
    return f"{wall.side} wall" if alone else wall.name


def _nearest_wall(plan: RoomPlan, axis: int, low: float, high: float,
                  across: tuple[float, float] | None = None) -> tuple[Wall, float]:  # fmt: skip
    """The wall to measure from along ``axis`` for what is between ``low`` and ``high``, and how
    far it is: the nearest that faces it, and is beside it where ``across`` says how it lies the
    other way."""
    found = []
    for w in _walls(plan):
        if _square(w) != axis:
            continue
        at, after = w.start[axis], COMPASS[w.side][axis] > 0
        off = at - high if after else low - at
        ends = sorted((w.start[1 - axis], w.end[1 - axis]))
        beside = across is None or min(ends[1], across[1]) - max(ends[0], across[0]) > EPS_MM
        found.append(((off < -EPS_MM, not beside, abs(off), after), w, off))
    _, wall, off = min(found, key=lambda row: row[0])
    return wall, off


def _is_guide(plan: RoomPlan, name: str) -> bool:
    return any(g.name == name for g in plan.guides)


def _is_line(plan: RoomPlan, name: str) -> bool:
    """Whether it is something with no face, which is measured from either way: a guide, or the
    edge of a tile."""
    return name.startswith("tile ") or _is_guide(plan, name)


def _letter(letters: str) -> int:
    """The column a tile's letters are, from 0: 27 for ``BB``."""
    return (ord(letters[0]) - 65) * 26 + ord(letters[1]) - 65


def _tile_line(plan: RoomPlan, s: Statement, axis: int) -> float:
    """Where the side of a tile that a statement refers to is along ``axis``."""
    if not plan.tiles:
        raise PlanError(f"“{s}”: {plan.name} has no floor tiles. Lay them first, such as “tiles "
                        "24 in x 24 in”.")  # fmt: skip
    m = _TILE.match(s.to)
    column, row = (m[1], m[2]) if m else (None, None)
    name = (column, row)[axis]
    if name is None or (s.to_edge != "center" and _axis(s.to_edge) != axis):
        raise PlanError(f"“{s}”: {s.to}'s {s.to_edge} runs the other way.")
    grid = plan.tiles._grid
    n = _letter(name) if axis == 0 else int(name) - 1
    pitch = (grid.pitch_mm, grid.py)[axis]
    low = grid.origin_mm[axis] + n * pitch
    if n < 0 or low + pitch <= EPS_MM or low >= (plan.width_mm, plan.depth_mm)[axis] - EPS_MM:
        raise PlanError(f"“{s}”: there is no {'row' if axis else 'column'} {name} of tiles in the "
                        "room.")  # fmt: skip
    if s.to_edge == "center":
        return low + pitch / 2
    return low + pitch if COMPASS[s.to_edge][axis] > 0 else low


def _tile_lines(plan: RoomPlan, axis: int) -> list[tuple[str, float, float]]:
    """The columns (or rows) of tiles in the room: each one's name, and where it starts and ends."""
    if not plan.tiles:
        return []
    grid = plan.tiles._grid
    origin, pitch = grid.origin_mm[axis], (grid.pitch_mm, grid.py)[axis]
    size = (plan.width_mm, plan.depth_mm)[axis]
    first = max(floor((EPS_MM - origin) / pitch), 0)
    last = min(ceil((size - EPS_MM - origin) / pitch), 26 * 26 if axis == 0 else 999)
    label = grid.y_label if axis else grid.x_label
    return [(label(n), origin + n * pitch, origin + (n + 1) * pitch) for n in range(first, last)]


def _root(plan: RoomPlan, name: str) -> str:
    """What a place comes down to: the item or wall that a guide is measured from in the end, or
    the item or wall itself."""
    seen = set()
    guides = {g.name: g for g in plan.guides}
    while name in guides:
        if name in seen:
            raise PlanError(f"Guide {name} is placed from itself.")
        seen.add(name)
        name = guides[name].at.to
    return name


def _guide_at(plan: RoomPlan, boxes: dict[str, Box], name: str) -> tuple[int, float]:
    """The axis a guide is measured along, and where it is."""
    _root(plan, name)  # so that a guide placed from itself is refused, not followed
    s = next(g for g in plan.guides if g.name == name).at
    if s.edge:
        if not _is_guide(plan, s.to):
            raise PlanError(f"There is no guide “{s.to}” to place {name} from.")
        axis, at = _guide_at(plan, boxes, s.to)
        if _axis(s.edge) != axis:
            raise PlanError(f"Guide {s.to} runs the other way, so {name} can't be {s.edge} of it.")
        return axis, at + COMPASS[s.edge][axis] * (s.distance_mm or 0.0)
    m = _WALL.match(s.to)
    if _TILE.match(s.to) and s.to.startswith("tile "):
        across = s.to_edge in ("west", "east") or (
            s.to_edge == "center" and bool(re.match("tile [A-Z]", s.to)))  # fmt: skip
        axis = 0 if across else 1
    else:
        axis = (_axis(plan.item(s.to).side(s.to_edge)) if not m
                else _axis(_walls_named(plan, s.to)[0].side))  # fmt: skip
    at, faces = _line(plan, boxes, s, axis)
    return axis, at + faces * (s.distance_mm or 0.0)


def _line(plan: RoomPlan, boxes: dict[str, Box], s: Statement, axis: int) -> tuple[float, int]:
    """Where the edge a statement refers to is along ``axis``, and which way it faces (0 for a
    center line)."""
    if _WALL.match(s.to):
        wall = _walls_named(plan, s.to)[0]
        if _square(wall) is None:
            raise PlanError(f"“{s}”: {s.to} is at an angle. Measure from a wall that is square to "
                            "the plan, or from a guide.")  # fmt: skip
        if _axis(wall.side) != axis:
            raise PlanError(f"“{s}”: {_the_wall(s.to.removesuffix(' wall'))} is not on that side.")
        return wall.start[axis], -COMPASS[wall.side][axis]  # it faces inward
    if s.to == "room":
        return (plan.width_mm, plan.depth_mm)[axis] / 2, 0
    if s.to.startswith("tile "):
        return _tile_line(plan, s, axis), 0
    if not s.to_edge:
        if not _is_guide(plan, s.to):
            raise PlanError(f"“{s}”: there is no guide “{s.to}”. For an item, give its edge too.")
        runs, at = _guide_at(plan, boxes, s.to)
        if runs != axis:
            raise PlanError(f"“{s}”: {s.to} runs the other way.")
        return at, 0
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
    axis, at, mine = _edge_at(plan, boxes, it, s)
    size = boxes[it.name][axis + 2] - boxes[it.name][axis] if it.name in boxes else (
        it.extent_mm[axis])  # fmt: skip
    return axis, at - {1: size, -1: 0.0, 0: size / 2}[mine]


def _edge_at(plan: RoomPlan, boxes: dict[str, Box], it: Item,
             s: Statement) -> tuple[int, float, int]:  # fmt: skip
    """The axis a statement places ``it`` along, where the edge it is about goes, and which side of
    the item that is: 1 for the high one, -1 for the low one and 0 for its center."""
    side = it.side(s.edge)
    axis = _axis(side)
    at, faces = _line(plan, boxes, s, axis)
    mine = 0 if s.edge in ("center", "middle") else COMPASS[side][axis]
    if s.distance_mm is not None:
        if _is_line(plan, s.to):
            faces = -mine  # a line has no face: the edge looks at it
        # From a wall, into the room. From an item, away from the face that looks at it.
        if not faces or (not _WALL.match(s.to) and mine != -faces):
            raise PlanError(f"{it.name}: “{s}” doesn't say which way. Measure between two faces "
                            "that look at each other, or use “aligned with”.")  # fmt: skip
        at += faces * s.distance_mm
    return axis, at, mine


def _run(plan: RoomPlan, boxes: dict[str, Box], it: Item) -> Box:
    """A tray's footprint, from its two ends and where it is across."""
    found = {it._places(s): _edge_at(plan, boxes, it, s) for s in it.at}
    across = "y" if it.facing in ("east", "west") else "x"
    if len(it.at) != 3 or set(found) != {"front", "rear", across}:
        raise PlanError(f"Tray {it.name} needs three statements: one for its front end, one for "
                        "its rear end and one across it, such as “center aligned "
                        "with G1”.")  # fmt: skip
    front, rear = found["front"][1], found["rear"][1]
    if (front - rear) * sum(COMPASS[it.facing]) < EPS_MM:
        raise PlanError(f"Tray {it.name} would end before it starts: its front is its {it.facing} "
                        "end.")  # fmt: skip
    _, at, mine = found[across]
    low = at - {1: it.width_mm, -1: 0.0, 0: it.width_mm / 2}[mine]
    lo, hi = sorted((front, rear))
    if across == "y":
        return lo, low, hi, low + it.width_mm
    return low, lo, low + it.width_mm, hi


def positions(plan: RoomPlan) -> dict[str, Box]:
    """Every item's footprint (x0, y0, x1, y1), worked out from the statements."""
    out: dict[str, Box] = {}
    left = list(plan.items)
    while left:
        waiting = {i.name for i in left}
        ready = [i for i in left if not any(_root(plan, s.to) in waiting for s in i.at)]
        if not ready:
            names = " and ".join(i.name for i in left)
            raise PlanError(f"{names} are placed from each other in a circle. Place one of them "
                            "from the room.")  # fmt: skip
        for it in ready:
            if it.is_tray:
                out[it.name] = _run(plan, out, it)
                continue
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
    after = _valid(replace(plan, **changes, revision=plan.revision + 1))
    held = {k.name for k in plan.locks} & {k.name for k in after.locks}
    if touched := _touched(plan, after, held):
        name, how = touched[0]
        raise PlanError(f"{name} is locked, and this would {how} it. Work around it, or unlock "
                        "it first.")  # fmt: skip
    return after


def _touched(before: RoomPlan, after: RoomPlan, names: set[str]) -> list[tuple[str, str]]:
    """Which of ``names`` are different, and how: ``remove``, ``move`` or ``change``."""
    if not names:
        return []
    was, now = positions(before), positions(after)
    first, last = ({i.name: i for i in p.items} for p in (before, after))
    out = []
    for n in sorted(names):
        if n in first:
            if n not in last:
                out.append((n, "remove"))
                continue
            a, b = first[n], last[n]
            same = (a.kind, a.size_mm, a.facing, a.carrier, a.elevation_mm) == (
                b.kind, b.size_mm, b.facing, b.carrier, b.elevation_mm)  # fmt: skip
            if not same or _clearance(a) != _clearance(b):
                out.append((n, "change"))
            elif any(abs(x - y) > EPS_MM for x, y in zip(was[n], now[n], strict=True)):
                out.append((n, "move"))
        elif not _is_guide(after, n):
            out.append((n, "remove"))
        elif abs(_guide_at(before, was, n)[1] - _guide_at(after, now, n)[1]) > EPS_MM or (
                _guide_at(before, was, n)[0] != _guide_at(after, now, n)[0]):  # fmt: skip
            out.append((n, "move"))
    return out


def _with(plan: RoomPlan, it: Item) -> tuple[Item, ...]:
    return tuple(it if i.name == it.name else i for i in plan.items)


def add(plan: RoomPlan, line: str, at: Sequence[str]) -> RoomPlan:
    """Add an item: its line, such as ``rack R1, generic-2-post-45u, facing south``, and its
    two statements, or three for a ``tray``."""
    word, _, rest = line.strip().partition(" ")
    if word not in KINDS:
        raise PlanError(f"An item's line starts with {', '.join(KINDS[:-1])} or {KINDS[-1]}.")
    it = replace(_item(word, rest), at=tuple(statement(s) for s in at))
    return _next(plan, items=(*plan.items, it))


def place(plan: RoomPlan, name: str, at: Sequence[str] = (), *, facing: str = "",
          clearance: str | None = None, reason: str = "") -> RoomPlan:  # fmt: skip
    """Change where an item is: a new statement takes the place of the old one along the same
    axis, or of the same end of a tray. ``facing`` turns it, and ``clearance`` changes the space it
    needs. ``reason`` is why: for the clearance when that is given, else for the statements that
    don't say."""
    it = plan.item(name)
    if facing:
        if facing not in COMPASS:
            raise PlanError(f"Facing should be one of {', '.join(COMPASS)}.")
        if facing != it.facing and len(at) < len(it.at):
            every = "all" if it.is_tray else "both"
            raise PlanError(f"Turning {name} turns its edges: give {every} its statements again.")
        it = replace(it, facing=facing)
    reason = _reason(reason)
    if clearance is not None:
        it = replace(it, clearance=clearance, reason=reason)
    kept = {it._places(s): s for s in it.at} if len(at) < len(it.at) else {}
    new: dict[str, Statement] = {}
    for text in at:
        s = statement(text)
        if clearance is None:
            s = replace(s, reason=s.reason or reason)
        if (way := it._places(s)) in new:
            raise PlanError(f"“{new[way]}” and “{s}” both place {name} the same way.")
        new[way] = s
    both = kept | new
    return _next(plan, items=_with(plan, replace(it, at=tuple(both[a] for a in sorted(both)))))


def place_together(plan: RoomPlan, name: str, at: Sequence[str], others: Sequence[str],
                   reason: str = "") -> RoomPlan:  # fmt: skip
    """Move several items as one: ``name`` goes where ``at`` puts it, and the ``others`` go as
    far as it does. What they say about each other stays: of two racks where the second stands
    6 in from the first, only the first gets a new place, and the second follows. An item that
    isn't among them follows too if it is placed from one that is. A tray that runs to a wall still
    does.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u
    ...   left 6 in from R1 right
    ...   front aligned with R1 front
    ... ''')
    >>> moved = place_together(plan, "R2", ["rear 36 in from north wall"], ["R1"])
    >>> print(moved.item("R1").at[0], "/", moved.item("R2").at[1])
    rear 36 in from north wall / front aligned with R1 front

    Parameters
    ----------
    plan
        The room plan.
    name
        The item that is held.
    at
        Its new statements, as for ``place``.
    others
        The items that go with it.
    reason
        Why, for each statement that changes.

    Returns
    -------
    RoomPlan
        The plan with them moved, as one revision.

    Raises
    ------
    PlanError
        If one of them doesn't exist or is locked, or a statement doesn't fit.
    """
    held = dict.fromkeys((name, *others))
    for n in held:
        plan.item(n)
    was = positions(plan)
    alone = place(replace(plan, locks=()), name, at, reason=reason)
    now, asked = positions(alone), {i.name: i for i in alone.items}[name]
    trial = plan

    for axis in (0, 1):
        # A tray that only gets longer moves nothing with it.
        by = min((now[name][k] - was[name][k] for k in (axis, axis + 2)), key=abs)
        for s in _along(asked, axis):
            if not _follows(plan, name, asked._places(s), held):
                trial = _put(trial, name, s)
        for n in held:
            for s in _along(plan.item(n), axis):
                way = plan.item(n)._places(s)
                if _follows(plan, n, way, held):
                    continue  # it follows one that is moved
                if plan.item(n).is_tray and (n == name or (way in SIDES and _WALL.match(s.to))):
                    continue  # its ends are where they were asked to be, or run to a wall
                side = axis if _low(plan.item(n), s) else axis + 2
                if abs(off := was[n][side] + by - positions(trial)[n][side]) > EPS_MM:
                    trial = _put(trial, n, _moved(trial, n, way, off, _reason(reason)))
    return _next(plan, items=trial.items)


def _along(it: Item, axis: int) -> list[Statement]:
    """Its statements along ``axis``: one, or one for each end of a tray."""
    return [s for s in it.at if _axis(it.side(s.edge)) == axis]


def _low(it: Item, s: Statement) -> bool:
    """Whether a statement is best followed by the low side of the item's box: all but one about a
    tray's high end."""
    side = it.side(s.edge)
    return not (it.is_tray and s.edge in ("front", "rear") and sum(COMPASS[side]) > 0)


def _follows(plan: RoomPlan, name: str, way: str, held: Collection[str]) -> bool:
    """Whether one of ``held`` is what the statement of an item for ``way`` comes from, in the
    end."""
    items = {i.name: i for i in plan.items}
    it = items[name]
    left = [(it, s) for s in it.at if it._places(s) == way]
    while left:
        it, s = left.pop()
        axis, at = _axis(it.side(s.edge)), _root(plan, s.to)
        if s.to in held or at in held:
            return True
        if at in items:
            left += [(items[at], o) for o in _along(items[at], axis)]
    return False


def _moved(plan: RoomPlan, name: str, way: str, by_mm: float, reason: str) -> Statement:
    """Its statement for ``way`` for a place ``by_mm`` farther: the same one with another
    distance where that works, else a distance from the nearer wall."""
    it, boxes = plan.item(name), positions(plan)
    s = next(s for s in it.at if it._places(s) == way)
    axis, at, _ = _edge_at(plan, boxes, it, s)
    if s.distance_mm is not None:
        further = replace(s, distance_mm=s.distance_mm + 1.0)
        out = _edge_at(plan, boxes, it, further)[1] - at
        if (mm := round(s.distance_mm + by_mm * out, 6)) >= 0:
            return replace(s, distance_mm=mm, reason=reason)
    x0, y0, x1, y1 = boxes[name]
    box = (x0 + by_mm, y0, x1 + by_mm, y1) if axis == 0 else (x0, y0 + by_mm, x1, y1 + by_mm)
    return replace(_from_walls(plan, it, box, s), reason=reason)


def _put(plan: RoomPlan, name: str, s: Statement) -> RoomPlan:
    """The plan with ``s`` in place of the item's statement for the same, unchecked."""
    it = plan.item(name)
    at = tuple(s if it._places(s) == it._places(o) else o for o in it.at)
    return replace(plan, items=_with(plan, replace(it, at=at)))


def _behind(plan: RoomPlan, name: str) -> set[str]:
    """Every item that ``name`` is placed from, in the end."""
    items, found, left = {i.name: i for i in plan.items}, set(), [name]
    while left:
        for s in items[left.pop()].at:
            if (to := _root(plan, s.to)) in items and to not in found:
                found.add(to)
                left.append(to)
    return found


def _arrange(plan: RoomPlan, low: dict[str, float], axis: int,
             said: Callable[[RoomPlan, str, set[str]], Statement | None], reason: str,
             ) -> RoomPlan:  # fmt: skip
    """Put each item's low side at its place in ``low`` along ``axis``. One that others are
    placed from goes first, so no two are ever placed from each other. ``said`` gives the
    statement for the next, from those already placed, or None to keep to the one it has."""
    now, done = plan, set[str]()
    for n in sorted(low, key=lambda n: len(_behind(plan, n))):
        s = said(now, n, done)
        it = now.item(n)
        off = low[n] - positions(now)[n][axis]
        has = next(o for o in it.at if _axis(it.side(o.edge)) == axis)
        if s is None and abs(off) > EPS_MM:
            s = _moved(now, n, "xy"[axis], off, reason)
        elif s is not None and abs(off) <= EPS_MM and _root(now, has.to) in done:
            s = None  # it is there already, and stands from one of them
        if s is not None:
            now = _put(now, n, s)
        done.add(n)
    return _next(plan, items=now.items)


def _several(plan: RoomPlan, names: Sequence[str], least: int, what: str) -> list[str]:
    held = list(dict.fromkeys(names))
    for n in held:
        if plan.item(n).is_tray and what != "copy":
            raise PlanError(f"{n} is a tray, and its ends stay where its statements put them. Say "
                            f"where it runs with “place” to {what} it.")  # fmt: skip
    if len(held) < least:
        raise PlanError(f"Select {least} or more items to {what}.")
    return held


def align(plan: RoomPlan, name: str, others: Sequence[str], edge: str = "front",
          reason: str = "") -> RoomPlan:  # fmt: skip
    """Line the ``others`` up with an edge of ``name``, which stays where it is. They say so from
    then on, such as ``front aligned with R1 front``, so moving the one moves them all. An item
    that faces the other way lines up its own edge on that side.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u
    ...   rear 31 in from north wall
    ...   left 60 in from west wall
    ... ''')
    >>> print(align(plan, "R1", ["R2"]).item("R2").at[0])
    front aligned with R1 front

    Parameters
    ----------
    plan
        The room plan.
    name
        The item to line up with.
    others
        The items that move.
    edge
        One of its ``EDGES``: ``front``, ``rear``, ``left``, ``right``, or its ``center`` or
        ``middle`` line.
    reason
        Why, for each statement that changes.

    Returns
    -------
    RoomPlan
        The plan with them in line, as one revision. When ``name`` is itself placed from one of
        the others, that one comes into line and the rest say they are in line with it.

    Raises
    ------
    PlanError
        If one of them doesn't exist or is locked and would move, or there is only one.
    """
    held = _several(plan, (name, *others), 2, "line up")
    side, why = plan.item(name).side(edge), _reason(reason)
    axis, boxes = _axis(side), positions(plan)
    line = edge in ("center", "middle")

    def mine(it: Item) -> str:
        edges = ("center", "middle") if line else SIDES
        return next(e for e in edges if it.side(e) == side)

    def low(n: str) -> float:
        a, b = boxes[name], boxes[n]
        size = b[axis + 2] - b[axis]
        if line:
            return (a[axis] + a[axis + 2] - size) / 2
        return a[axis + 2] - size if COMPASS[side][axis] > 0 else a[axis]

    first = name if not _behind(plan, name) & set(held) else min(
        held, key=lambda n: len(_behind(plan, n)))  # fmt: skip

    def said(now: RoomPlan, n: str, done: set[str]) -> Statement | None:
        if n == first or first not in done:
            return None
        return Statement(mine(now.item(n)), first, mine(now.item(first)), reason=why)

    return _arrange(plan, {n: low(n) for n in held}, axis, said, why)


def space_evenly(plan: RoomPlan, names: Sequence[str], gap: str = "", *, along: str = "",
                 reason: str = "") -> RoomPlan:  # fmt: skip
    """Make the space between items the same, in the order they stand. The first and the last
    stay where they are; with a ``gap`` only the first does, and the rest close up or spread out
    to it. Each says how far it is from the one beside it, so the row moves as one.

    >>> plan = from_text('''
    ... room TR-1, 16 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 54 in from west wall
    ... rack R3, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 90 in from west wall
    ... ''')
    >>> [round(positions(space_evenly(plan, ["R1", "R2", "R3"]))[n][0], 1) for n in ("R2", "R3")]
    [1524.0, 2286.0]
    >>> print(space_evenly(plan, ["R1", "R2", "R3"], "6 in").item("R3").at[1])
    left 6 in from R2 right

    Parameters
    ----------
    plan
        The room plan.
    names
        The items, in any order: three or more, or two with a ``gap``.
    gap
        The space to leave between them, such as ``"6 in"``. Empty shares out the space there is.
    along
        ``"east"`` or ``"west"`` for a row from side to side, ``"north"`` or ``"south"`` for one
        from front to back. Empty takes the way they are spread out most.
    reason
        Why, for each statement that changes.

    Returns
    -------
    RoomPlan
        The plan with them spaced, as one revision.

    Raises
    ------
    PlanError
        If there are too few, they don't fit between the first and the last, or one is locked
        and would move.
    """
    held = _several(plan, names, 2 if gap else 3, "space evenly")
    if along and along not in COMPASS:
        raise PlanError(f"Space them along one of {', '.join(COMPASS)}.")
    boxes, why = positions(plan), _reason(reason)

    def mid(n: str, axis: int) -> float:
        return (boxes[n][axis] + boxes[n][axis + 2]) / 2

    def spread(axis: int) -> float:
        at = [mid(n, axis) for n in held]
        return max(at) - min(at)

    axis = _axis(along) if along else int(spread(1) > spread(0))
    row = sorted(held, key=lambda n: (mid(n, axis), held.index(n)))
    size = {n: boxes[n][axis + 2] - boxes[n][axis] for n in row}
    start = boxes[row[0]][axis]
    if gap:
        space = length_mm(gap)
    else:
        space = (boxes[row[-1]][axis + 2] - start - sum(size.values())) / (len(row) - 1)
    if space < -EPS_MM:
        raise PlanError(f"They don't fit between {row[0]} and {row[-1]}: they are "
                        f"{fmt(-space * (len(row) - 1))} too long together.")  # fmt: skip
    space = max(space, 0.0)
    low, at = {}, start
    for n in row:
        low[n] = at
        at += size[n] + space
    before, after = (("west", "east"), ("north", "south"))[axis]

    def said(now: RoomPlan, n: str, done: set[str]) -> Statement | None:
        k = row.index(n)
        for beside, mine, its in ((k - 1, before, after), (k + 1, after, before)):
            if 0 <= beside < len(row) and row[beside] in done:
                near = now.item(row[beside])
                edge = {now.item(n).side(e): e for e in SIDES}[mine]
                to = {near.side(e): e for e in SIDES}[its]
                return Statement(edge, near.name, to, round(space, 6), why)
        return None

    return _arrange(plan, low, axis, said, why)


def _to_walls(plan: RoomPlan, it: Item, box: Box, axis: int) -> Statement:
    """Its place along ``axis`` as a distance from the nearer wall."""
    wall, off = _nearest_wall(plan, axis, box[axis], box[axis + 2], (box[1 - axis], box[3 - axis]))
    edge = next(e for e in SIDES if it.side(e) == wall.side)
    return Statement(edge, _wall_name(plan, wall), "", round(off, 6))


def _from_walls(plan: RoomPlan, it: Item, box: Box, s: Statement) -> Statement:
    """What a statement settles, as a distance from a wall instead: for an end of a tray, the wall
    it runs toward."""
    side = it.side(s.edge)
    axis = _axis(side)
    if it._places(s) not in SIDES:
        return _to_walls(plan, it, box, axis)
    for wall in _walls(plan):
        if wall.side == side and _square(wall) == axis:
            at = box[axis + 2] if COMPASS[side][axis] > 0 else box[axis]
            if (off := (wall.start[axis] - at) * COMPASS[side][axis]) >= -EPS_MM:
                return Statement(s.edge, _wall_name(plan, wall), "", round(max(off, 0.0), 6))
    raise PlanError(f"There is no straight wall {side} of {it.name} to measure its {s.edge} from.")


def guide(plan: RoomPlan, text: str, reason: str = "") -> RoomPlan:
    """Draw a guide, such as ``G1, 48 in from north wall``, ``G2, 6 in from R1 right``, ``G3,
    aligned with R1 front`` or ``G4, 24 in south of G1``. One with that name already is moved,
    keeping its reason unless given another, and what is placed from it goes along."""
    g = _guide(text)
    old = next((o.at.reason for o in plan.guides if o.name == g.name), "")
    g = replace(g, at=replace(g.at, reason=_reason(reason) or g.at.reason or old))
    if _is_guide(plan, g.name):
        return _next(plan, guides=tuple(g if o.name == g.name else o for o in plan.guides))
    return _next(plan, guides=(*plan.guides, g))


def lock(plan: RoomPlan, name: str, reason: str = "") -> RoomPlan:
    """Settle an item or a guide: no edit moves or changes it until it is unlocked."""
    rest = tuple(k for k in plan.locks if k.name != name)
    return _next(plan, locks=(*rest, Lock(name, _reason(reason))))


def unlock(plan: RoomPlan, name: str) -> RoomPlan:
    """Let edits change an item or guide again."""
    rest = tuple(k for k in plan.locks if k.name != name)
    if rest == plan.locks:
        raise PlanError(f"{name} is not locked.")
    return _next(plan, locks=rest)


def assign(plan: RoomPlan, name: str, system: str) -> RoomPlan:
    """Say which system an item belongs to, which decides the layer it is drawn on.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... ''')
    >>> assign(plan, "R1", "security").item("R1").belongs_to
    'security'

    Parameters
    ----------
    plan
        The room plan.
    name
        The item: a rack, a panel or a box.
    system
        One of ``SYSTEMS``: ``telecom``, ``power``, ``security`` or ``av``. Empty for the usual
        one of its kind.

    Returns
    -------
    RoomPlan
        The plan with the item changed.

    Raises
    ------
    PlanError
        There is no such item or system, or the item is a tray, which carries any of them.
    """
    it = plan.item(name)
    if it.is_tray:
        raise PlanError(f"{name} is a tray, which can carry the cables of any system.")
    if system and system not in SYSTEMS:
        raise PlanError(f"“{system}” is not a system: use {', '.join(SYSTEMS)}.")
    kept = "" if system == _USUAL.get(it.kind) else system
    return _next(plan, items=_with(plan, replace(it, system=kept)))


def rate(plan: RoomPlan, wall: str, hours: float, reason: str = "") -> RoomPlan:
    """Flag a wall as fire rated for some ``hours``; 0 takes the flag away. ``reason`` is why, or
    where the rating is from."""
    if (name := wall.removesuffix(" wall")) in COMPASS:
        wall = name
    if not _WALL.match(_wall_said(wall)):
        raise PlanError(f"“{wall}” is not a wall: use north wall, or a wall's number.")
    it = _one_wall(plan, wall)
    rest = tuple(f for f in plan.fire_ratings if _one_wall(plan, f.wall) != it)
    if not hours:
        if rest == plan.fire_ratings:
            raise PlanError(f"{_cap(_the_wall(wall))} has no fire rating.")
        return _next(plan, fire_ratings=rest)
    return _next(plan, fire_ratings=(*rest, FireRating(wall, float(hours), _reason(reason))))


def lay_tiles(plan: RoomPlan, text: str) -> RoomPlan:
    """Lay floor tiles to line things up with, or lay them another way, and what is placed from
    them goes along.

    Parameters
    ----------
    plan
        The room plan.
    text
        Their size, and where one of them is: ``24 in x 24 in, AC05 at 6 in from west wall, 8 in
        from north wall``. With the size alone, AA01 is in the northwest corner. Empty takes the
        tiles away.

    Returns
    -------
    RoomPlan
        The plan with them, one revision on.

    Raises
    ------
    PlanError
        If the text doesn't read, or something is placed from a tile that would no longer be there.
    """
    return _next(plan, tiles=_tiles(text) if text.strip() else None)


def remove(plan: RoomPlan, name: str) -> RoomPlan:
    """Take an item or a guide out. What was placed from it stays where it is, placed from the
    walls now; rules about it go."""
    if not _is_guide(plan, name):
        plan.item(name)
    boxes = positions(plan)
    items = []
    for i in plan.items:
        if i.name != name:
            at = tuple(_from_walls(plan, i, boxes[i.name], s)
                       if s.to == name else s for s in i.at)  # fmt: skip
            items.append(replace(i, at=at))
    guides = tuple(
        replace(g, at=_from_wall(plan, *_guide_at(plan, boxes, g.name))) if g.at.to == name else g
        for g in plan.guides
        if g.name != name
    )
    rules, dropped = (tuple(r for r in rows if name not in (r.item, r.statement.to))
                      for rows in (plan.rules, plan.dropped))  # fmt: skip
    if any(k.name == name for k in plan.locks):
        raise PlanError(f"{name} is locked, and this would remove it. Unlock it first.")
    return _next(plan, items=tuple(items), guides=guides, rules=rules, dropped=dropped)


def rename(plan: RoomPlan, name: str, to: str) -> RoomPlan:
    """Give an item, guide or door another name, everywhere the plan says it: nothing moves, and
    what is placed from it, its rules and their reasons stay.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u, facing south
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u, facing south
    ...   left 6 in from R1 right
    ...   front aligned with R1 front
    ... ''')
    >>> print(to_text(rename(plan, "R1", "S1")).splitlines()[-1])
      front aligned with S1 front
    """
    if name not in _names(plan):
        raise PlanError(f"There is nothing named “{name}”.")
    if to in _names(plan):
        raise PlanError(f"The name “{to}” is in use.")
    if any(k.name == name for k in plan.locks):
        raise PlanError(f"{name} is locked, and this would rename it. Unlock it first.")
    return _next(_named(plan, {name: to}))


def _named(plan: RoomPlan, names: dict[str, str]) -> RoomPlan:
    """The plan with some names changed, wherever it says them."""

    def of(n: str) -> str:
        return names.get(n, n)

    def at(s: Statement) -> Statement:
        return replace(s, to=of(s.to))

    def rules(rows: tuple[Rule, ...]) -> tuple[Rule, ...]:
        return tuple(Rule(of(r.item), at(r.statement)) for r in rows)

    return replace(
        plan,
        items=tuple(replace(i, name=of(i.name), at=tuple(map(at, i.at))) for i in plan.items),
        guides=tuple(Guide(of(g.name), at(g.at)) for g in plan.guides),
        doors=tuple(replace(d, name=of(d.name)) for d in plan.doors),
        locks=tuple(replace(k, name=of(k.name)) for k in plan.locks),
        rules=rules(plan.rules),
        dropped=rules(plan.dropped),
    )


def _renamed(before: RoomPlan, after: RoomPlan) -> dict[str, str]:
    """The items and guides that only have another name now, old to new: one is gone and one like
    it is exactly where it was."""
    was, now = positions(before), positions(after)

    def like(it: Item, boxes: dict[str, Box]) -> tuple:
        return (it.kind, it.rack_type, it.facing, *(round(v, 1) for v in boxes[it.name]))

    def line(plan: RoomPlan, boxes: dict[str, Box], g: Guide) -> tuple:
        axis, at = _guide_at(plan, boxes, g.name)
        return "guide", axis, round(at, 1)

    old, new = _names(before), _names(after)
    came = {like(i, now): i.name for i in after.items if i.name not in old}
    came |= {line(after, now, g): g.name for g in after.guides if g.name not in old}
    out = {}
    for n, key in [(i.name, like(i, was)) for i in before.items] + [
            (g.name, line(before, was, g)) for g in before.guides]:  # fmt: skip
        if n not in new and key in came:
            out[n] = came.pop(key)
    return out


def _from_wall(plan: RoomPlan, axis: int, at: float) -> Statement:
    """A guide's place as a distance from the nearer wall."""
    wall, off = _nearest_wall(plan, axis, at, at)
    return Statement("", _wall_name(plan, wall), "", round(off, 6))


def copy(plan: RoomPlan, name: str, at: Sequence[str], others: Sequence[str] = (),
         reason: str = "") -> RoomPlan:  # fmt: skip
    """Put a copy of an item where ``at`` says, under the next free name, and copies of the
    ``others`` as far from it as they are from ``name``. What they say about each other, the
    copies say too. Rules to ``keep``, locks and approvals stay with the originals.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u
    ...   left 6 in from R1 right
    ...   front aligned with R1 front
    ... ''')
    >>> more = copy(plan, "R1", ["rear 72 in from north wall"], ["R2"])
    >>> [i.name for i in more.items], str(more.item("R4").at[0])
    (['R1', 'R2', 'R3', 'R4'], 'left 6 in from R3 right')

    Parameters
    ----------
    plan
        The room plan.
    name
        The item to copy.
    at
        Where its copy goes, as for ``place``. It can be placed from the original.
    others
        More items to copy with it.
    reason
        Why, for each statement that is new.

    Returns
    -------
    RoomPlan
        The plan with the copies last, in the order given, as one revision.

    Raises
    ------
    PlanError
        If one of them doesn't exist, a statement doesn't fit, or the room holds no more items.
    """
    held = _several(plan, (name, *others), 1, "copy")
    names: dict[str, str] = {}
    for n in held:
        names[n] = next_name(n, {*_names(plan), *names.values()})

    def of(s: Statement) -> Statement:
        return replace(s, to=names.get(s.to, s.to), reason=s.reason.partition(APPROVED)[0])

    new = tuple(replace(plan.item(n), name=names[n], at=tuple(map(of, plan.item(n).at)))
                for n in held)  # fmt: skip
    with_them = replace(plan, items=(*plan.items, *new))
    copies = list(names.values())
    return place_together(_valid(with_them), copies[0], at, copies[1:], reason)


def extract(plan: RoomPlan, names: Sequence[str]) -> RoomPlan:
    """Some items of a room as a plan of their own, to keep and ``insert`` again: a room just large
    enough for them. What they say about each other stays, and the rest is said from its walls.
    Doors, guides, rules and locks are left out.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... rack R2, generic-2-post-45u
    ...   left 6 in from R1 right
    ...   front aligned with R1 front
    ... ''')
    >>> print(to_text(extract(plan, ["R1", "R2"])))
    room R1, 1192.4 mm x 380 mm
    rack R1, generic-2-post-45u, facing south
      rear 0 in from north wall
      left 0 in from west wall
    rack R2, generic-2-post-45u, facing south
      left 6 in from R1 right
      front aligned with R1 front

    Parameters
    ----------
    plan
        The room plan.
    names
        The items, the one to place the rest by first.

    Returns
    -------
    RoomPlan
        The piece.

    Raises
    ------
    PlanError
        One of them doesn't exist, or none is given.
    """
    held, every = _several(plan, names, 1, "copy"), positions(plan)
    boxes = [every[n] for n in held]
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    room = RoomPlan(held[0], max(b[2] for b in boxes) - x, max(b[3] for b in boxes) - y)

    def of(it: Item) -> Item:
        x0, y0, x1, y1 = every[it.name]
        box = (x0 - x, y0 - y, x1 - x, y1 - y)
        return replace(it, at=tuple(
            replace(s, reason=s.reason.partition(APPROVED)[0]) if s.to in held
            else _from_walls(room, it, box, s) for s in it.at))  # fmt: skip

    return _valid(replace(room, items=tuple(of(plan.item(n)) for n in held)))


def insert(plan: RoomPlan, piece: RoomPlan | str, at: Sequence[str], reason: str = "") -> RoomPlan:
    """Put the items of a piece that ``extract`` made into a room, the first where ``at`` says and
    the rest as far from it as they are in the piece. They keep their names, or get the next free
    ones.

    >>> piece = from_text('''
    ... room R1, 4 ft x 2 ft
    ... rack R1, generic-2-post-45u
    ...   left 0 in from west wall
    ...   rear 0 in from north wall
    ... rack R2, generic-2-post-45u
    ...   left 6 in from R1 right
    ...   front aligned with R1 front
    ... ''')
    >>> plan = insert(from_text("room TR-2, 12 ft x 10 ft"), piece,
    ...               ["left 30 in from west wall", "rear 24 in from north wall"])
    >>> [i.name for i in plan.items], str(plan.item("R2").at[0])
    (['R1', 'R2'], 'left 6 in from R1 right')

    Parameters
    ----------
    plan
        The room plan.
    piece
        The piece, or its text.
    at
        Where its first item goes, as for ``place``.
    reason
        Why, for each statement that is new.

    Returns
    -------
    RoomPlan
        The plan with the items last, in the order the piece has them, as one revision.

    Raises
    ------
    PlanError
        The piece holds nothing or doesn't read, a statement doesn't fit, or the room holds no
        more items.
    """
    piece = from_text(piece) if isinstance(piece, str) else piece
    if not piece.items:
        raise PlanError("There is nothing in the piece to put in.")
    names: dict[str, str] = {}
    for it in piece.items:
        taken = {*_names(plan), *names.values()}
        names[it.name] = next_name(it.name, taken) if it.name in taken else it.name
    new = tuple(replace(it, name=names[it.name],
                        at=tuple(replace(s, to=names.get(s.to, s.to)) for s in it.at))
                for it in piece.items)  # fmt: skip
    first, *rest = names.values()
    return place_together(_valid(replace(plan, items=(*plan.items, *new))), first, at, rest, reason)


def swap(plan: RoomPlan, name: str, what: str) -> RoomPlan:
    """Another rack type for a rack, or another size for a panel or a box, in the same place: it
    keeps its name, its statements and its clearance, and so does what is placed from it.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... ''')
    >>> swap(plan, "R1", "generic-4-post-42u").item("R1").rack_type
    'generic-4-post-42u'

    Parameters
    ----------
    plan
        The room plan.
    name
        The item.
    what
        The slug of a rack type, or a size such as ``24 in x 30 in``.

    Returns
    -------
    RoomPlan
        The plan with the item changed.

    Raises
    ------
    PlanError
        There is no such item or rack type, the size doesn't read, or the item is a tray.
    """
    it = plan.item(name)
    if it.is_tray:
        raise PlanError(f"{name} is a tray: remove it and add the other one.")
    if "," in what:
        raise PlanError("Give a rack type or a size alone.")
    new = _item(it.kind, f"{name}, {what}")
    if new.kind == "rack":
        _rack_size(new.rack_type)  # refuses one that isn't listed
    return _next(plan, items=_with(plan, replace(it, rack_type=new.rack_type,
                                                 width_mm=new.width_mm,
                                                 depth_mm=new.depth_mm)))  # fmt: skip


def repeat(plan: RoomPlan, name: str, count: int, *, gap: str = "0 in", side: str = "right",
           ) -> RoomPlan:  # fmt: skip
    """``count`` more like it in a row, each ``gap`` from the last and in line with it."""
    it = plan.item(name)
    if it.is_tray:
        raise PlanError(f"{name} is a tray: copy it to where the next one runs.")
    if side not in ("left", "right"):
        raise PlanError("Repeat to the left or the right.")
    if not 1 <= count <= MAX_ITEMS:
        raise PlanError(f"Repeat an item 1 to {MAX_ITEMS} times.")
    taken = set(_names(plan))
    items, last = list(plan.items), name
    other = "left" if side == "right" else "right"
    for _ in range(count):
        taken.add(new := next_name(last, taken))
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


def _why(rule: Rule, reason: str) -> Rule:
    reason = _reason(reason) or rule.statement.reason
    return replace(rule, statement=replace(rule.statement, reason=reason))


def keep(plan: RoomPlan, text: str, reason: str = "") -> RoomPlan:
    """Ask for a least distance, such as ``R1 front 48 in from south wall``. It is checked after
    every change; nothing is moved to meet it. A rule about the same distance is replaced."""
    rule = _why(_rule(text), reason)
    rules, dropped = (tuple(r for r in rows if _about(r) != _about(rule))
                      for rows in (plan.rules, plan.dropped))  # fmt: skip
    return _next(plan, rules=(*rules, rule), dropped=dropped)


def unkeep(plan: RoomPlan, text: str, reason: str = "") -> RoomPlan:
    """Drop a rule, given as ``keep`` took it. With a ``reason``, the plan remembers that it was
    dropped and why; dropping it again without one forgets that too."""
    rule = _why(_rule(text), reason)
    kept, gone = ({str(r): r for r in rows} for rows in (plan.rules, plan.dropped))
    if str(rule) not in kept and str(rule) not in gone:
        raise PlanError(f"There is no rule “{rule}”.")
    reason = _reason(reason) or _split_reason(text)[1]
    dropped = [r for t, r in gone.items() if t != str(rule)]
    if reason:
        dropped.append(rule)
    rules = tuple(r for t, r in kept.items() if t != str(rule))
    return _next(plan, rules=rules, dropped=tuple(dropped))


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
    if it.is_tray:
        return []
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
    out = []
    for o in plan.doors:
        w = _one_wall(plan, o.wall)
        axis = _axis(o.from_wall)
        # Walls run around the room: does this one start at the end measured from?
        starts = (w.start[axis] - w.end[axis]) * COMPASS[o.from_wall][axis] > 0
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
    if _is_line(plan, s.to):
        faces = -mine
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
    """How far a box goes through each wall it goes through, and infinitely far through ``""`` when
    it isn't in the room at all."""
    if not plan.outline:
        over = {"west": -b[0], "north": -b[1], "east": b[2] - plan.width_mm,
                "south": b[3] - plan.depth_mm}  # fmt: skip
        return {side: mm for side, mm in over.items() if mm > EPS_MM}
    core = grow_box(b, -EPS_MM)
    found: dict[int, float] = {}
    for w in _walls(plan):
        if _within(w.start, w.end, core):
            nx, ny = w.outward
            found[w.number] = max((x - w.start[0]) * nx + (y - w.start[1]) * ny
                                  for x in b[::2] for y in b[1::2])  # fmt: skip
    if not found:
        middle = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return {} if inside(middle, plan.outline) else {"": inf}
    every = _walls(plan)
    for n, w in enumerate(every):
        after = every[(n + 1) % len(every)]
        (ax, ay), (bx, by) = w.outward, after.end
        # Where the two stand out into the room, moving clear of one of them is enough.
        out = (bx - w.end[0]) * ax + (by - w.end[1]) * ay > EPS_MM
        if out and w.number in found and after.number in found:
            del found[max(w.number, after.number, key=lambda k: found[k])]
    return {_wall_name(plan, every[n - 1]).removesuffix(" wall"): mm for n, mm in found.items()}


def _within(a: Point, b: Point, box: Box) -> bool:
    """Whether any of a straight line is inside a box."""
    lo, hi = 0.0, 1.0
    for k in (0, 1):
        by = b[k] - a[k]
        if abs(by) < EPS:
            if not box[k] < a[k] < box[k + 2]:
                return False
            continue
        t0, t1 = sorted(((box[k] - a[k]) / by, (box[k + 2] - a[k]) / by))
        lo, hi = max(lo, t0), min(hi, t1)
    return lo < hi


def _to_wall(plan: RoomPlan, box: Box, side: str) -> tuple[float, str]:
    """How far it is straight out from a ``side`` of a box to the nearest wall there, and which."""
    axis, way = _axis(side), COMPASS[side][_axis(side)]
    face = box[axis + 2] if way > 0 else box[axis]
    if not plan.outline:
        far = (plan.width_mm, plan.depth_mm)[axis] if way > 0 else 0.0
        return (far - face) * way, f"the {side} wall"
    found = []
    lo, hi = box[1 - axis] + EPS_MM, box[3 - axis] - EPS_MM
    for w in _walls(plan):
        if w.outward[axis] * way <= 0:
            continue  # it faces the other way
        (a, at), (b, bt) = ((p[1 - axis], p[axis]) for p in (w.start, w.end))
        if a == b or max(min(a, b), lo) >= min(max(a, b), hi):
            continue
        ends = [(at + (bt - at) * (min(max(v, min(a, b)), max(a, b)) - a) / (b - a) - face) * way
                for v in (lo, hi)]  # fmt: skip
        if min(ends) > -EPS_MM:
            found.append((min(ends), _the_wall(_wall_name(plan, w).removesuffix(" wall"))))
    return min(found, default=(inf, "no wall"))


def _on_floor(plan: RoomPlan, boxes: dict[str, Box]) -> dict[str, Box]:
    """The footprints of what stands on the floor: all but the trays over it."""
    return {i.name: boxes[i.name] for i in plan.items if not i.is_tray}


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """What is wrong with where something stands: the library's ``ictdesign.problems.Problem``,
    with what a drawing needs to show it. Where the rule is about a distance, ``value_mm`` is
    what there is, ``limit_mm`` is what the rule asks for and ``measured_to`` names what the
    distance is measured to. Where a space has to be clear, ``space_mm`` is that whole space in
    plan, as ``(x0, y0, x1, y1)``, and can run past a wall."""

    value_mm: float | None = None
    limit_mm: float | None = None
    measured_to: str = ""
    space_mm: Box | None = None


def _under(plan: RoomPlan, boxes: dict[str, Box]) -> dict[tuple[str, ...], Problem]:
    """The trays that are too low for what is under them: a rack's top, or the height that a
    clearance such as NEC working space needs."""
    out: dict[tuple[str, ...], Problem] = {}
    for tray in (i for i in plan.items if i.is_tray):
        b, low = boxes[tray.name], tray.elevation_mm
        for it in plan.items:
            if it.kind == "rack" and boxes_overlap(b, boxes[it.name]):
                top = frame(rack_type(it.rack_type)).height_mm
                if low < top - EPS_MM:
                    out["overlap", tray.name, it.name] = Problem(
                        "overlap", f"{tray.name} is {fmt(low)} above the floor and runs into "
                        f"{it.name}, which is {fmt(top)} tall.",
                        (tray.name, it.name), value_mm=low, limit_mm=top,
                        measured_to=it.name)  # fmt: skip
            c = _clearance(it)
            hit = [z for _, z in _zones(it, boxes[it.name]) if boxes_overlap(b, z)]
            if c.height_mm and low < c.height_mm - EPS_MM and hit:
                rule = "NEC working space" if c.slug.startswith(NEC) else c.name
                out["headroom", tray.name, it.name] = Problem(
                    "clearance", f"{tray.name} is {fmt(low)} above the floor in front of "
                    f"{it.name}: {fmt(c.height_mm - low)} short of the {fmt(c.height_mm)} height "
                    f"of its {rule}.", (tray.name, it.name),
                    "error" if c.slug.startswith(NEC) else "warning", c.source, value_mm=low,
                    limit_mm=c.height_mm, measured_to="the floor", space_mm=hit[0])  # fmt: skip
    return out


def _short(plan: RoomPlan, boxes: dict[str, Box],
           ) -> dict[tuple[str, str], tuple[float, str, Box]]:  # fmt: skip
    """Each clearance with something in it, by item and side: how much is clear, up to what, and
    the whole space that should be.
    Anything overlapping the item itself is left to the overlap check."""
    out = {}
    floor = _on_floor(plan, boxes)
    for it in plan.items:
        box, c = boxes[it.name], _clearance(it)
        for side, zone in _zones(it, box):
            need, compass = c.side(side), it.side(side)
            mm, wall = _to_wall(plan, box, compass)
            found = [(min(mm, need), wall)]
            found += [(_free(box, compass, b), n) for n, b in floor.items()
                      if n != it.name and boxes_overlap(zone, b)]  # fmt: skip
            have, by = min(found)
            if -EPS_MM < have < need - EPS_MM:
                out[it.name, side] = max(have, 0.0), by, zone
    return out


def check(plan: RoomPlan) -> list[Problem]:
    """What doesn't fit. Overlaps, door swings, walls and NEC working space are errors; other
    clearances and kept distances are warnings. Each says how much is missing.

    Parameters
    ----------
    plan
        The room plan.

    Returns
    -------
    list[Problem]
        The problems, with the distance there is, the limit and the space that has to be clear,
        where the rule has them.

    Examples
    --------
    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
    ...   rear 18 in from north wall
    ...   left 30 in from west wall
    ... ''')
    >>> [p] = check(plan)
    >>> p.refs, p.measured_to, round(p.value_mm), round(p.limit_mm)
    (('R1',), 'the north wall', 457, 610)
    >>> [round(mm) for mm in p.space_mm]  # past the wall, as the rule asks for it
    [762, -152, 1282, 457]
    """
    return list(_found(plan).values())


def _found(plan: RoomPlan) -> dict[tuple[str, ...], Problem]:
    """The problems by what they are about, whatever their size, so that two plans' problems can
    be told apart."""
    boxes = positions(plan)
    out: dict[tuple[str, ...], Problem] = {}

    swings = []
    for o, opening in _openings(plan):
        w = _walls(plan)[opening.wall - 1]
        if not opening.fits(w, 1e9):
            out["door", o.name] = Problem(
                "door", f"{o.name} runs past the end of {_the_wall(o.wall)}.",
                (o.name,))  # fmt: skip
        elif o.swing == "in":
            swings += [(o.name, s) for s in opening.swings(w)]
    names = list(boxes)
    floor = _on_floor(plan, boxes)
    for n, name in enumerate(names):
        b = boxes[name]
        for side, mm in _past(plan, b).items():
            where = f"{fmt(mm)} through {_the_wall(side)}" if side else "outside the room"
            out["room", name, side] = Problem("room", f"{name} is {where}.", (name,))
        if name not in floor:
            continue
        for other in names[n + 1 :]:
            if other in floor and boxes_overlap(b, boxes[other]):
                pair = sorted((name, other))
                out["overlap", *pair] = Problem(
                    "overlap", f"{name} overlaps {other}.", (name, other))  # fmt: skip
        for door, swing in swings:
            if swing.hits(b):
                out["swing", name, door] = Problem(
                    "door", f"{name} is in the swing of {door}.", (name, door))  # fmt: skip
    out |= _under(plan, boxes)
    for (name, side), (have, by, zone) in _short(plan, boxes).items():
        it = plan.item(name)
        c = _clearance(it)
        need, code = c.side(side), c.slug.startswith(NEC)
        rule = "NEC working space" if code else (
            "clearance" if c.name == "the plan" else c.name)  # fmt: skip
        out["clearance", name, side] = Problem(
            "clearance", f"{name} has {fmt(have)} clear at its {side}, up to {by}: "
            f"{fmt(need - have)} short of the {fmt(need)} {rule}.", (name,),
            "error" if code else "warning", c.source, value_mm=have, limit_mm=need,
            measured_to=by, space_mm=zone)  # fmt: skip
    for r in plan.rules:
        d, need = _measure(plan, boxes, r), r.statement.distance_mm or 0.0
        if d < need - EPS_MM:
            out["keep", *_about(r)] = Problem(
                "keep", f"{r.item} {r.statement.edge} is {fmt(d)} from {_place(r.statement)}, "
                f"{fmt(need - d)} short of the {fmt(need)} you asked to keep.",
                (r.item,), "warning", value_mm=d, limit_mm=need,
                measured_to=_place(r.statement))  # fmt: skip
    return out


def _place(s: Statement) -> str:
    return " ".join(filter(None, (s.to, s.to_edge)))


def _about(r: Rule) -> tuple[str, ...]:
    """What a rule is about, whatever its distance."""
    return r.item, r.statement.edge, r.statement.to, r.statement.to_edge


# --- what was set aside --------------------------------------------------------------------


APPROVED = ", approved by "


@dataclass(frozen=True, slots=True)
class SetAside:
    """Something kept against a rule, for a reason: the ``item`` it is about, the ``rule`` as it
    stands now, the ``reason`` and who it was ``approved_by``. ``requirement`` is true for a code
    requirement, which needs that approval; ``source`` is where the rule is from."""

    item: str
    rule: str
    reason: str
    approved_by: str = ""
    requirement: bool = False
    source: str = ""

    @property
    def needs_approval(self) -> bool:
        """Whether it is a code requirement that nobody is said to have approved."""
        return self.requirement and not self.approved_by

    def __str__(self) -> str:
        by = f"{APPROVED}{self.approved_by}" if self.approved_by else (
            "; not approved yet" if self.needs_approval else "")  # fmt: skip
        return f"{self.rule} Kept because {self.reason}{by}."


def _placed_because(plan: RoomPlan, name: str, axis: int) -> tuple[str, Statement] | None:
    """The statement that gives the reason for where an item stands along ``axis``, and whose it
    is: the item's own, or that of what it is placed from."""
    items = {i.name: i for i in plan.items}
    guides = {g.name: g for g in plan.guides}
    while name in items or name in guides:
        if name in guides:
            s = guides[name].at
        else:
            it = items[name]
            s = max(_along(it, axis), key=lambda s: bool(s.reason))
        if s.reason:
            return name, s
        name = s.to
    return None


def set_aside(plan: RoomPlan) -> list[SetAside]:
    """What the plan keeps against a rule and gives a reason for: each problem that ``check``
    finds where the placement has a reason, each rule that was dropped, and each clearance that
    was set with a reason. Code requirements come first, those with no approval before the rest.

    The reason is the one given for where an item stands, or for what it is placed from. A
    problem without one isn't here: it is still to be solved, and ``check`` has it. The rule is
    as it is now, so if something moved since the approval, compare the two.

    Parameters
    ----------
    plan
        The room plan.

    Returns
    -------
    list[SetAside]
        One for each.
    """
    out = [one for one, _, _ in _kept(plan)]
    for r in plan.dropped:
        if r.statement.reason:
            out.append(_aside(r.item, f"The rule to keep {r} was dropped.", r.statement.reason))
    for i in plan.items:
        if i.reason:
            what = f"was set to {i.clearance}" if i.clearance else "was taken off"
            out.append(_aside(i.name, f"{i.name}'s clearance {what}.", i.reason))
    return sorted(out, key=lambda s: (not s.requirement, not s.needs_approval))


def _aside(item: str, rule: str, why: str, requirement: bool = False, source: str = "") -> SetAside:
    reason, _, by = why.partition(APPROVED)
    return SetAside(item, rule, reason, by.strip(), requirement, source)


def _kept(plan: RoomPlan) -> list[tuple[SetAside, str, Statement]]:
    """Each problem that was kept for a reason, and the statement that gives it with whose it
    is."""
    out = []
    short = _short(plan, positions(plan))
    for (kind, *about), p in _found(plan).items():
        names = [str(r) for r in p.refs]
        axis = None
        if kind == "clearance":
            name, side = about
            axis = _axis(plan.item(name).side(side))
            names = [short[name, side][1], name]  # what is in the way first
        elif kind == "keep":
            axis = _axis(plan.item(about[0]).side(about[1]))
            names = [about[0], about[2]]
        elif kind == "room":
            axis = _axis(_one_wall(plan, about[1]).side) if about[1] else None
        said = [] if axis is None else [_placed_because(plan, n, axis) for n in names]
        # Else a reason of their own for where they stand the other way, as a drop in both gives
        # one. Not that of what they follow: it was given for something else.
        said += [(n, s) for n in names for i in plan.items if i.name == n for s in i.at if s.reason]
        if found := next(filter(None, said), None):
            item = names[-1] if kind == "clearance" else names[0]
            out.append((_aside(item, p.message, found[1].reason, p.is_error and bool(p.source),
                               p.source), *found))  # fmt: skip
    return out


def approve(plan: RoomPlan, name: str, by: str) -> RoomPlan:
    """Record who approved the code requirements that are set aside for an item, as ``set_aside``
    lists them. It goes with the reason, in place of an earlier approval.

    Parameters
    ----------
    plan
        The room plan.
    name
        The ``item`` of the ``SetAside``.
    by
        Who approved it, such as ``"J. Ruiz, county inspector"``.

    Returns
    -------
    RoomPlan
        The plan with the approval.

    Raises
    ------
    PlanError
        If ``by`` is empty, or no code requirement is set aside for the item.
    """
    if not (by := _reason(by)):
        raise PlanError("Say who approved it.")
    found = {(whose, s) for one, whose, s in _kept(plan) if one.requirement and one.item == name}
    if not found:
        raise PlanError(f"No code requirement is set aside for {name}, so there is nothing to "
                        "approve. Give the reason for the placement first.")  # fmt: skip

    def signed(whose: str, s: Statement) -> Statement:
        if (whose, s) not in found:
            return s
        return replace(s, reason=_reason(s.reason.partition(APPROVED)[0] + APPROVED + by))

    items = tuple(replace(i, at=tuple(signed(i.name, s) for s in i.at)) for i in plan.items)
    guides = tuple(replace(g, at=signed(g.name, g.at)) for g in plan.guides)
    return _next(plan, items=items, guides=guides)


def set_aside_table(plan: RoomPlan, *, text_mm: float = 2.0,
                    title: str = "Rules set aside") -> "Table":  # fmt: skip
    """What ``set_aside`` finds as a ``draw.sheets.Table``, to place on a sheet of the drawing
    set.

    Parameters
    ----------
    plan
        The room plan.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        A row for each: the item, the rule, the reason, and who approved it.
    """
    from ..draw.sheets import Column, Table

    rows: list[tuple[str, ...]] = [
        (s.item, s.rule, s.reason,
         s.approved_by or ("Not approved yet" if s.requirement else "Not needed"))
        for s in set_aside(plan)
    ]  # fmt: skip
    cols = [Column("Item", 14), Column("Rule", 62), Column("Reason", 44),
            Column("Approved by", 32)]  # fmt: skip
    return Table(title, cols, rows, text_mm, notes=[
        "A code requirement needs approval by the authority having jurisdiction."])  # fmt: skip


# --- comparing two plans -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between two plans, said in ``message``. ``kind`` is ``added``,
    ``removed``, ``renamed``, ``moved``, ``turned``, ``resized``, ``assigned`` (to another
    system), ``placed`` (it now depends on something else), ``guide``, ``relaxed`` (a rule or
    clearance asks for less, or a rule or lock is gone), ``rule`` or ``lock`` (any other change to
    one), ``tighter`` or ``looser`` (the clear space it has), or ``room``.
    ``before_mm`` and ``after_mm`` are the clear distances of ``tighter`` and ``looser``, and
    ``reason`` is why a rule or clearance changed, when the plan says."""

    kind: str
    item: str
    message: str
    before_mm: float | None = None
    after_mm: float | None = None
    reason: str = ""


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
    floor = _on_floor(plan, boxes)
    for it in plan.items:
        box, c = boxes[it.name], _clearance(it)
        for side in SIDES:
            if not c.side(side):
                continue
            compass = it.side(side)
            axis = _axis(compass)
            found = [_to_wall(plan, box, compass)]
            for n, b in floor.items():
                beside = min(box[3 - axis], b[3 - axis]) - max(box[1 - axis], b[1 - axis])
                if n != it.name and beside > EPS_MM and _free(box, compass, b) > -EPS_MM:
                    found.append((_free(box, compass, b), n))
            out[it.name, side] = min(found)
    return out


def _door_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = ({d.name: d for d in p.doors} for p in (before, after))
    out = [Change("room", n, f"Door {n} is removed.") for n in was if n not in now]
    for n, d in now.items():
        if n not in was:
            out.append(Change("room", n, f"Door {n} is added: {_door_said(d)}."))
        elif not _alike(d, was[n]):
            out.append(Change("room", n, f"Door {n} is now {_door_said(d)}. "
                              f"It was {_door_said(was[n])}."))  # fmt: skip
    return out


def _item_changes(a: Item, b: Item) -> list[Change]:
    """How an item itself is different, wherever it stands."""
    out = []
    n = b.name
    if b.is_tray or a.is_tray:
        if (a.kind, _what(a)) != (b.kind, _what(b)):
            out.append(Change("resized", n, f"{n} becomes {b.kind} {_what(b)}."))
    elif a.size_mm != b.size_mm or (a.kind, a.rack_type) != (b.kind, b.rack_type):
        now = b.rack_type or f"a {b.kind} {fmt(b.width_mm)} by {fmt(b.depth_mm)}"
        out.append(Change("resized", n, f"{n} becomes {now}."))
    if a.belongs_to != b.belongs_to:
        now = SYSTEMS.get(b.belongs_to, "no one system")
        out.append(Change("assigned", n, f"{n} belongs to {now} now."))
    if a.facing != b.facing:
        out.append(Change("turned", n, f"{n} turns from facing {a.facing} to {b.facing}."))
    if _clearance(a) != _clearance(b):
        was, now = a.clearance or "none", b.clearance or "none"
        less = any(_clearance(b).side(e) < _clearance(a).side(e) - EPS_MM for e in SIDES)
        text = f"{n}'s clearance goes from {was} to {now}."
        out.append(Change("relaxed" if less else "rule", n, text, reason=b.reason))
    if a.facing == b.facing and a.is_tray == b.is_tray:
        old = {a._places(s): s for s in a.at}
        for s in b.at:
            o = old[b._places(s)]
            if (o.to, o.to_edge) != (s.to, s.to_edge):
                out.append(Change("placed", n, f"{n} is now {s}. It was {o}."))
    return out


def _stands(to: str, names: set[str]) -> bool:
    """Whether what a statement refers to is still there."""
    return bool(_WALL.match(to)) or to == "room" or to.startswith("tile ") or to in names


def _tile_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = before.tiles, after.tiles
    if _alike(was, now):
        return []
    if now is None:
        return [Change("room", "", "The floor tiles are taken away.")]
    it_was = f" They were {was}." if was else ""
    return [Change("room", "", f"The floor tiles are {now}.{it_was}")]


def _guide_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = positions(before), positions(after)
    old = {g.name: g for g in before.guides}
    out = [Change("guide", n, f"Guide {n} is removed.")
           for n in old if not _is_guide(after, n)]  # fmt: skip
    for g in after.guides:
        n, why = g.name, g.at.reason
        if n not in old:
            out.append(Change("guide", n, f"Guide {n} is added: {g}.", reason=why))
            continue
        (a, x), (b, y) = _guide_at(before, was, n), _guide_at(after, now, n)
        by = _shift(*((y - x, 0.0) if b == 0 else (0.0, y - x))) if a == b else ""
        if by:
            out.append(Change("guide", n, f"Guide {n} moves {by}.", reason=why))
        elif str(g) != str(old[n]):
            out.append(Change("guide", n, f"Guide {n} is now {g}. It was {old[n]}.", reason=why))
    return out


def _lock_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = ({k.name: k for k in p.locks} for p in (before, after))
    names = _standing(after)
    touched = dict(_touched(before, after, set(was)))
    out = [Change("relaxed", n, f"{n} was locked, and is {how}d.") for n, how in touched.items()]
    out += [Change("relaxed", n, f"{n} is no longer locked.")
            for n in was if n not in now and n in names and n not in touched]  # fmt: skip
    out += [Change("lock", n, f"{n} is locked.", reason=k.reason)
            for n, k in now.items() if n not in was]  # fmt: skip
    return out


def _rating_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now = ({f.wall: f for f in p.fire_ratings} for p in (before, after))
    out = [Change("relaxed", "", f"{_cap(_the_wall(w))} is no longer flagged as fire rated.")
           for w in was if w not in now]  # fmt: skip
    for w, f in now.items():
        old = was[w].rating_h if w in was else 0.0
        if f.rating_h != old:
            said = f", not {old:g} h" if old else ""
            out.append(Change("relaxed" if f.rating_h < old else "rating", "",
                              f"{_cap(_the_wall(w))} is fire rated for {f.rating_h:g} h{said}.",
                              reason=f.reason))  # fmt: skip
    return out


def _rule_changes(before: RoomPlan, after: RoomPlan) -> list[Change]:
    was, now, gone = ({_about(r): r for r in rows}
                      for rows in (before.rules, after.rules, after.dropped))  # fmt: skip
    names = _standing(after)
    out = []
    for k, r in was.items():
        if k not in now:
            # A rule that went with its item is no longer about anything.
            there = r.item in names and _stands(r.statement.to, names)
            out.append(Change("relaxed" if there else "rule", r.item, f"The rule “{r}” is dropped.",
                              reason=gone[k].statement.reason if k in gone else ""))  # fmt: skip
    for k, r in now.items():
        why = r.statement.reason
        if k not in was:
            out.append(Change("rule", r.item, f"A rule is added: “{r}”.", reason=why))
        elif str(was[k]) != str(r):
            less = (r.statement.distance_mm or 0.0) < (was[k].statement.distance_mm or 0.0)
            out.append(Change("relaxed" if less else "rule", r.item,
                              f"The rule “{was[k]}” becomes “{r}”.", reason=why))  # fmt: skip
    return out


def explain(before: RoomPlan, after: RoomPlan, reason: str) -> RoomPlan:
    """``after`` with ``reason`` given for each rule and clearance it relaxes from ``before``
    that has none, as when someone accepts a change and says why."""
    if not (reason := _reason(reason)):
        return after
    before = _named(before, _renamed(before, after))
    old = {i.name: i for i in before.items}

    def less(i: Item) -> bool:
        a, b = _clearance(old[i.name]), _clearance(i)
        return any(b.side(e) < a.side(e) - EPS_MM for e in SIDES)

    items = tuple(replace(i, reason=reason) if not i.reason and i.name in old and less(i) else i
                  for i in after.items)  # fmt: skip
    was, now = ({_about(r): r for r in p.rules} for p in (before, after))
    rules = tuple(
        _why(r, reason)
        if not r.statement.reason
        and k in was
        and (r.statement.distance_mm or 0.0) < (was[k].statement.distance_mm or 0.0)
        else r
        for k, r in now.items()
    )
    said = {_about(r) for r in after.dropped}
    names = _standing(after)
    dropped = [_why(replace(r, statement=replace(r.statement, reason="")), reason)
               for k, r in was.items() if k not in now and k not in said and r.item in names
               and _stands(r.statement.to, names)]  # fmt: skip
    return replace(after, items=items, rules=rules, dropped=(*after.dropped, *dropped))


def compare(before: RoomPlan, after: RoomPlan) -> Comparison:
    """What is different in ``after``, matching items by name, or by place when only the name is
    different. A change that only got a plan past
    a check, such as a smaller clearance or a dropped rule, shows as ``relaxed``.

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
    names = _renamed(before, after)
    before = _named(before, names)
    old, new = {i.name: i for i in before.items}, {i.name: i for i in after.items}
    was, now = positions(before), positions(after)
    out = [Change("renamed", b, f"{a} is now named {b}.") for a, b in names.items()]
    if (before.width_mm, before.depth_mm) != (after.width_mm, after.depth_mm):
        out.append(Change("room", "", f"The room becomes {fmt(after.width_mm)} by "
                          f"{fmt(after.depth_mm)}."))  # fmt: skip
    if not _alike(before.outline, after.outline):
        corners = f"now goes by {_outline_said(after.outline)}" if after.outline else "is gone"
        out.append(Change("room", "", f"The room's outline {corners}."))
    out += _door_changes(before, after) + _tile_changes(before, after)
    out += [Change("removed", n, f"{n} is removed.") for n in old if n not in new]
    # Centers, so that turning a rack in place is not also a move.
    shift = {n: tuple((now[n][k] + now[n][k + 2] - was[n][k] - was[n][k + 2]) / 2 for k in (0, 1))
             for n in new if n in old}  # fmt: skip
    longer = {}
    for n in shift:
        if new[n].is_tray and old[n].is_tray and new[n].facing == old[n].facing:
            k = _axis(new[n].facing)
            long, before_mm = (b[n][k + 2] - b[n][k] for b in (now, was))
            if abs(long - before_mm) > EPS_MM:  # an end moved, not all of it
                longer[n] = f"{n} is {fmt(long)} long now, not {fmt(before_mm)}."
                ends = [now[n][e] - was[n][e] for e in (k, k + 2)]
                by = min(ends, key=abs) if ends[0] * ends[1] > 0 else 0.0
                shift[n] = (by, shift[n][1]) if k == 0 else (shift[n][0], by)
    moved = {n for n, by in shift.items() if _shift(*by)}
    moved |= {c.item for c in _guide_changes(before, after) if " moves " in c.message}
    for n, it in new.items():
        if n not in old:
            out.append(Change("added", n, f"{n} is added: {' and '.join(map(str, it.at))}."))
            continue
        if n in moved:
            leads = [s.to for s in it.at
                     if s.to in moved
                     and abs(shift[n][_axis(it.side(s.edge))]) > EPS_MM]  # fmt: skip
            follows = (
                f", following {leads[0]}"
                if leads and [*map(str, it.at)] == [*map(str, old[n].at)]
                else ""
            )
            out.append(Change("moved", n, f"{n} moves {_shift(*shift[n])}{follows}."))
        if n in longer:
            out.append(Change("resized", n, longer[n]))
        out += _item_changes(old[n], it)
    out += _guide_changes(before, after)
    out += _rating_changes(before, after)
    out += _lock_changes(before, after) + _rule_changes(before, after)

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


@dataclass(frozen=True, slots=True)
class Target:
    """A place an item could stop at along one ``axis``, wherever it is held: the ``at_mm`` of
    its footprint's low side, the ``statement`` that puts it there and ``why``. ``rank`` tells
    which of two equally near ones to take, the lower first. ``across_mm`` is what it is measured
    from along the other axis, from low to high, and None for a wall, the room or a guide."""

    axis: str
    at_mm: float
    rank: int
    statement: str
    why: str
    across_mm: tuple[float, float] | None = None

    def order(self, x_mm: float, y_mm: float) -> tuple[int, int, float, str]:
        """What to sort by for an item held at (``x_mm``, ``y_mm``), the first being the place it
        would stop: how far it is, to the nearest mm and a half up; its rank; how far off what it
        is measured from is, along the other axis; and its statement's text."""
        along, across = (x_mm, y_mm) if self.axis == "x" else (y_mm, x_mm)
        lo, hi = self.across_mm or (across, across)
        far = max(lo - across, across - hi, 0.0)
        return floor(abs(self.at_mm - along) + 0.5), self.rank, far, self.statement


def targets(plan: RoomPlan, name: str, others: Sequence[str] = ()) -> list[Target]:
    """Every place an item could stop at, for a page that shows them as it is dragged without
    asking again. They stay the same until the plan changes or the item is turned. ``infer`` puts
    them in order for one place, and ``snap`` takes the first.

    >>> plan = from_text('''
    ... room TR-1, 12 ft x 10 ft
    ... rack R1, generic-2-post-45u
    ...   rear 24 in from north wall
    ...   left 30 in from west wall
    ... box B1, 24 in x 24 in
    ...   rear 0 in from north wall
    ...   left 0 in from west wall
    ... ''')
    >>> held = 1400, 640
    >>> first = min((t for t in targets(plan, "B1") if t.axis == "x"),
    ...             key=lambda t: t.order(*held))
    >>> first.at_mm, first.why
    (1282.0, "against R1's right")

    Parameters
    ----------
    plan
        The room plan.
    name
        The item.
    others
        The items that move with it (``place_together``), which give none either.

    Returns
    -------
    list[Target]
        The places, in no particular order. Items placed from this one give none.
    """
    it = plan.item(name)
    boxes = positions(plan)
    # A tray's ends stay where its statements put them, so it is dragged across its run alone.
    edges = ("left", "right") if it.is_tray else SIDES
    lines = ("center",) if it.is_tray else ("center", "middle")
    users = {name, *others}
    roots = {i.name: {_root(plan, s.to) for s in i.at} for i in plan.items}
    while more := {n for n, r in roots.items() if r & users} - users:
        users |= more
    c = _clearance(it)
    found: list[tuple[int, Statement, str]] = []
    for edge in edges:
        side = it.side(edge)
        for w in _walls(plan):
            if w.side != side or _square(w) is None:
                continue
            wall = _wall_name(plan, w)
            the = _the_wall(wall.removesuffix(" wall"))
            found.append((3, Statement(edge, wall, "", 0.0), f"against {the}"))
            if c.side(edge):
                found.append((1, Statement(edge, wall, "", c.side(edge)),
                              f"{fmt(c.side(edge))} {edge} clearance to {the}"))  # fmt: skip
    found += [(4, Statement(e, "room", "center"), "centered in the room")
              for e in lines]  # fmt: skip
    found += [(0 if e in SIDES else 3, Statement(e, g.name), f"on guide {g.name}")
              for g in plan.guides if _root(plan, g.name) not in users
              for e in (*edges, *lines)
              if _axis(it.side(e)) == _guide_at(plan, boxes, g.name)[0]]  # fmt: skip
    for e in edges:  # its west side goes to the west side of a tile
        side = it.side(e)
        axis = _axis(side)
        found += [(3, Statement(e, f"tile {n}", side), f"on the {side} of tile "
                   f"{'row' if axis else 'column'} {n}")
                  for n, *_ in _tile_lines(plan, axis)]  # fmt: skip
    # Its own gap counts too, so an item can go back to the spacing it had.
    gaps = {s.distance_mm for i in plan.items for s in i.at if s.to_edge and s.distance_mm}
    for other in plan.items:
        if other.name in users:
            continue
        o, oc = other.name, _clearance(other)
        for edge in edges if it.is_tray == other.is_tray else ():
            for theirs in SIDES:
                a, b = it.side(edge), other.side(theirs)
                if a == b:
                    rank = 5 if edge != theirs else 0 if edge == "front" else 2
                    why = f"in line with {o}'s {theirs}"
                    found.append((rank, Statement(edge, o, theirs), why))
                elif a == _OPPOSITE[b]:
                    found.append((2, Statement(edge, o, theirs, 0.0), f"against {o}'s {theirs}"))
                    aisle = max(c.side(edge), oc.side(theirs))
                    if aisle:
                        found.append((1, Statement(edge, o, theirs, aisle),
                                      f"{fmt(aisle)} clear between it and {o}"))  # fmt: skip
                    found += [(1, Statement(edge, o, theirs, g), f"{fmt(g)} from {o}, the gap "
                               "used elsewhere") for g in gaps if g != aisle]  # fmt: skip
        for edge in lines:
            theirs = edge if _axis(it.side(edge)) == _axis(other.side(edge)) else (
                "middle" if edge == "center" else "center")  # fmt: skip
            if other.is_tray and theirs != "center":
                continue  # along it, where nothing is centered on purpose
            found.append((4, Statement(edge, o, theirs), f"centered on {o}"))
    out = []
    for rank, s, why in found:
        axis, at = _start(plan, boxes, it, s)
        size = (plan.width_mm, plan.depth_mm)[axis] - (boxes[name][axis + 2] - boxes[name][axis])
        if -EPS_MM <= at <= size + EPS_MM:
            span = (box := boxes.get(s.to)) and (box[1 - axis], box[3 - axis])
            if plan.outline and _WALL.match(s.to):  # one of several walls that face this way
                w = _walls_named(plan, s.to)[0]
                low, high = sorted((w.start[1 - axis], w.end[1 - axis]))
                span = low, high
            out.append(Target("xy"[axis], round(at, 3), rank, str(s), why, span))
    return out


def infer(plan: RoomPlan, name: str, x_mm: float, y_mm: float, *, near: str = "",
          others: Sequence[str] = ()) -> tuple[list[Inference], list[Inference]]:  # fmt: skip
    """The places an item could stop at near (``x_mm``, ``y_mm``), its footprint's north-west
    corner: east to west, then north to south, the nearest first. With ``near``, only those
    measured from that item or wall. Items placed from this one can't be used to place it, nor
    can the ``others`` that move with it."""
    found = sorted(targets(plan, name, others), key=lambda t: t.order(x_mm, y_mm))
    if near:
        found = [t for t in found if statement(t.statement).to == near]
    return tuple([Inference(axis, t.at_mm, round(abs(t.at_mm - at), 3), t.statement, t.why)
                  for t in found if t.axis == axis]
                 for axis, at in (("x", x_mm), ("y", y_mm)))  # type: ignore[return-value]  # fmt: skip


def snap(plan: RoomPlan, name: str, x_mm: float, y_mm: float, *, reach_mm: float = 75.0,
         step_mm: float = 25.4, others: Sequence[str] = (),
         ) -> tuple[Inference, Inference]:  # fmt: skip
    """Where an item dropped at (``x_mm``, ``y_mm``) comes to rest: at the nearest inference
    within ``reach_mm`` on each axis, else a whole ``step_mm`` from the nearer wall. ``others``
    move with it, so it doesn't stop at them."""
    it = plan.item(name)
    boxes = positions(plan)
    w, d = (boxes[name][k + 2] - boxes[name][k] for k in (0, 1))
    room = (plan.width_mm, plan.depth_mm)
    out = []
    for axis, choices in enumerate(infer(plan, name, x_mm, y_mm, others=others)):
        if choices and choices[0].off_mm <= reach_mm:
            out.append(choices[0])
            continue
        size = (w, d)[axis]
        at = min(max((x_mm, y_mm)[axis], 0.0), max(room[axis] - size, 0.0))
        box = (at, y_mm, at + w, y_mm + d) if axis == 0 else (x_mm, at, x_mm + w, at + d)
        if it.is_tray and axis == _axis(it.facing):  # its ends stay where they are
            s = next(s for s in it.at if it._places(s) == "rear")
            low = boxes[name][axis]
            out.append(Inference("xy"[axis], round(low, 3), round(abs(low - (x_mm, y_mm)[axis]), 3),
                                 str(s), "its end stays where it is"))  # fmt: skip
            continue
        s = _to_walls(plan, it, box, axis)
        s = replace(s, distance_mm=round((s.distance_mm or 0.0) / step_mm) * step_mm)
        _, low = _start(plan, boxes, it, s)
        out.append(Inference("xy"[axis], round(low, 3), round(abs(low - (x_mm, y_mm)[axis]), 3),
                             str(s), f"{fmt(s.distance_mm or 0.0)} from the {s.to}"))  # fmt: skip
    return out[0], out[1]


def pull(plan: RoomPlan, start: tuple[float, float], end: tuple[float, float], *,
         name: str = "", step_mm: float = 25.4) -> Guide:  # fmt: skip
    """The guide someone means who presses at ``start`` and drags to ``end``: parallel to the
    wall or item edge nearest ``start``, as far off as ``end`` is, in whole steps. With ``name``,
    that guide moved to ``end``, still measured from what it was. It is not added: give its text
    to ``guide``."""
    boxes = positions(plan)
    if name:
        g = next((g for g in plan.guides if g.name == name), None)
        if g is None:
            raise PlanError(f"There is no guide “{name}”.")
        s = g.at
        if s.edge:
            axis, base = _guide_at(plan, boxes, s.to)
            off = round((end[axis] - base) / step_mm) * step_mm
            low, high = (("west", "east"), ("north", "south"))[axis]
            return replace(g, at=replace(s, edge=high if off >= 0 else low, distance_mm=abs(off)))
        axis = _guide_at(plan, boxes, name)[0]
    else:
        sides = [(_from_line(start, w.start, w.end), _wall_name(plan, w), "")
                 for w in _walls(plan) if _square(w) is not None]  # fmt: skip
        for i in plan.items:
            x0, y0, x1, y1 = boxes[i.name]
            near = start[0] - x0, start[1] - y0
            sides += [(_from_segment(near, 0, x1 - x0, y1 - y0, i.side(e)), i.name, e)
                      for e in SIDES]  # fmt: skip
        _, to, edge = min(sides, key=lambda row: row[0])
        taken = set(_names(plan))
        n = next(n for n in range(1, len(taken) + 2) if f"G{n}" not in taken)
        g = Guide(f"G{n}", Statement("", to, edge))
        side = plan.item(to).side(edge) if edge else _walls_named(plan, to)[0].side
        axis = _axis(side)
    at, faces = _line(plan, boxes, g.at, axis)
    if not faces:
        return g  # on a center line, which has no side to measure from
    size = (plan.width_mm, plan.depth_mm)[axis]
    room = at if faces < 0 else size - at
    off = min(max(round((end[axis] - at) * faces / step_mm) * step_mm, 0.0), max(room, 0.0))
    aligned = off < EPS_MM and bool(g.at.to_edge)
    return replace(g, at=replace(g.at, distance_mm=None if aligned else off))


def _from_line(p: Point, a: Point, b: Point) -> float:
    """How far a point is from a wall that is square to the plan."""
    (x0, x1), (y0, y1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
    return hypot(p[0] - min(max(p[0], x0), x1), p[1] - min(max(p[1], y0), y1))


def _from_segment(p: tuple[float, float], o: float, w: float, d: float, side: str) -> float:
    """How far a point is from one side of a rectangle at the origin."""
    x0, y0, x1, y1 = {"north": (o, o, w, o), "south": (o, d, w, d),
                      "west": (o, o, o, d), "east": (w, o, w, d)}[side]  # fmt: skip
    return hypot(p[0] - min(max(p[0], x0), x1), p[1] - min(max(p[1], y0), y1))


# --- drawing -------------------------------------------------------------------------------


def drawing(plan: RoomPlan, *, was: RoomPlan | None = None) -> Drawing:
    """The plan at full size: walls, those that are fire rated dashed in red with their hours,
    doors with their widths and swings, each item with its size and its front marked, the clear
    space it needs (red where something is in it), and each statement as a dimension. With
    ``was``, an earlier plan, also what is different: a dashed outline where each moved item
    stood and an arrow from there, and what is new or removed. The reasons it keeps are listed
    under it."""
    boxes = positions(plan)
    w, d = plan.width_mm, plan.depth_mm
    layers = standard_layers("spaces", "equipment") | {
        f"equipment/{k}": Layer(5, label=name) for k, name in SYSTEMS.items()
    }
    out = Drawing(title=plan.name, desc=f"Floor plan of {plan.name}, {fmt(w)} by {fmt(d)}.",
                  font=70.0, stroke=8.0, layers=layers)  # fmt: skip
    t = 100.0  # the walls, drawn outside the room so nothing against one is hidden
    if plan.outline:
        out.add(Polygon(tuple(offset_curve(plan.outline, t, closed=True)), fill="#495057",
                        layer="spaces/walls"))  # fmt: skip
        out.add(Polygon(plan.outline, fill="#ffffff", layer="spaces/walls"))
    else:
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
            zone: Polygon | Rect = Rect(x0, y0, x1 - x0, y1 - y0)
            if plan.outline:
                zone = Polygon(tuple(clip_to_box(plan.outline, (x0, y0, x1, y1))))
                if len(zone.points) < 3:
                    continue
            out.add(replace(zone, fill=fill, stroke=color, width=6, dash=True,
                            layer="spaces/clearances", title=what,
                            meta=_goes_with(it)))  # fmt: skip
            if tight:
                text = f"{fmt(short[it.name, side][0])} clear,\n{fmt(c.side(side))} needed"
                out.add(Text(x0 + (x1 - x0) * 0.6, y0 + (y1 - y0) * 0.6, text, 50, color=color,
                             layer="spaces/clearances/labels", meta=_goes_with(it)))  # fmt: skip
    out.add(*_tile_marks(plan))
    outline = _walls(plan)
    for f in plan.fire_ratings:
        wall = _one_wall(plan, f.wall)
        (nx, ny), run = wall.outward, _runs(wall)
        flip = wall.start[run] > wall.end[run]  # the same way along whichever way it runs
        size = wall.length_mm

        def at(along: float, off: float, wall: Wall = wall, flip: bool = flip) -> Point:
            x, y = wall.point_at(wall.length_mm - along if flip else along)
            return x + wall.outward[0] * off, y + wall.outward[1] * off

        parts = _solid(plan, wall, flip)
        for lo, hi in parts:  # along the middle of the wall, but not across its doors
            out.add(Line(*at(lo, t / 2), *at(hi, t / 2), stroke=_FIRE, width=40, dash=True,
                         layer="spaces/fire-rated",
                         title=f"{_wall_said(f.wall)} · {f.rating_h:g} h fire rated"))  # fmt: skip
        lo, hi = max(parts, key=lambda p: p[1] - p[0], default=(0.0, size))
        # A quarter along, clear of the dimensions in the middle.
        out.add(Text(*at(lo + (hi - lo) / 4, t + 50), f"{f.rating_h:g} HR", 70, color=_FIRE,
                     rotate=_turn(wall), halo="#ffffff",
                     layer="spaces/fire-rated/labels"))  # fmt: skip
    fits = [o for _, o in _openings(plan) if o.fits(outline[o.wall - 1], 1e9)]
    for o in fits:
        wall = outline[o.wall - 1]
        (ax, ay), (bx, by) = o.jambs(wall)
        nx, ny = wall.outward
        if _square(wall) is None:
            far = (bx + nx * t, by + ny * t), (ax + nx * t, ay + ny * t)
            out.add(Polygon(((ax, ay), (bx, by), *far), fill="#ffffff", layer="spaces/walls"))
        else:
            xs, ys = sorted((ax, bx + nx * t)), sorted((ay, by + ny * t))
            out.add(Rect(xs[0], ys[0], xs[1] - xs[0], ys[1] - ys[0], fill="#ffffff",
                         layer="spaces/walls"))  # fmt: skip
        x, y = o.tag_point(wall, inset_mm=-170)
        out.add(Text(x, y, f"{o.name}, {fmt(o.width_mm)}", 70, color=INK, layer="spaces/labels"))
    out.add(*(s for s in plan_shapes(outline, fits) if s.layer.endswith("doors")))
    for wall in outline if plan.outline else ():
        (x, y), (nx, ny) = wall.point_at(wall.length_mm * 0.9), wall.outward
        out.add(Text(x + nx * (t + 50), y + ny * (t + 50), wall.name, 55, color=MUTED,
                     rotate=_turn(wall), halo="#ffffff", layer="spaces/labels"))  # fmt: skip
    held = {k.name for k in plan.locks}
    for g in plan.guides:
        out.add(*_guide_marks(plan, boxes, g, g.name in held))
    for it in sorted(plan.items, key=lambda i: i.is_tray):  # what hangs overhead last
        x0, y0, x1, y1 = boxes[it.name]
        data: tuple[tuple[str, str], ...] = (
            ("name", it.name),
            ("facing", it.facing),
            ("item", it.kind),
            *([("system", it.belongs_to)] if it.belongs_to else []),
        )
        if it.name in held:
            data = (*data, ("locked", "yes"))
        if it.is_tray:
            out.add(*_tray_marks(it, boxes[it.name], data, it.name in bad))
            continue
        layer = f"equipment/{it.belongs_to}" if it.belongs_to else "equipment"
        fill = {"rack": "#e9ecef", "panel": "#ffe8cc", "box": "#f1f3f5"}[it.kind]
        line = "#c92a2a" if it.name in bad else INK
        out.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=fill, stroke=line, width=10, layer=layer,
                     title=f"{it.name} · {it.rack_type or it.kind} · facing {it.facing}",
                     meta=Meta(id=f"item-{it.name}", kind="item", data=data)))  # fmt: skip
        dx, dy = COMPASS[it.facing]
        front = {(0, 1): (x0, y1, x1, y1), (0, -1): (x0, y0, x1, y0),
                 (1, 0): (x1, y0, x1, y1), (-1, 0): (x0, y0, x0, y1)}[dx, dy]  # fmt: skip
        out.add(Line(*front, stroke=line, width=34, layer=layer, meta=_goes_with(it)))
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
                layer=f"{layer}/labels",
                halo="#ffffff" if beside else None,
                meta=_goes_with(it),
            )
        )
        wide, deep = it.size_mm
        small = [
            f"{fmt(wide).removesuffix(' in')} x {fmt(deep)}",
            *(["locked"] if it.name in held else []),
        ]
        ly = cy + 60 if beside else cy + size * 0.95
        for n, text in enumerate(small):
            out.add(Text(cx, ly + 50 * n, text, 40, color=MUTED, layer=f"{layer}/labels",
                         halo="#ffffff" if beside else None, meta=_goes_with(it)))  # fmt: skip
    for it in plan.items:
        for s in it.at:
            out.add(*_mark(plan, boxes, it, s))
    if was is not None:
        out.add(*_differences(was, plan, boxes))
    out.add(Dim(0, d + 100, w, d + 100, fmt(w), -330, layer="spaces/dimensions"))
    out.add(Dim(w + 100, 0, w + 100, d, fmt(d), 330, vertical=True, layer="spaces/dimensions"))
    out.add(Text(-250, -200, "N ↑", 90, color=MUTED, layer="notes"))
    if reasons := _reasons(plan):
        size = 70.0
        lines = [part for text in reasons for part in wrap(text, int(w / (size * 0.6)),
                                                           subsequent_indent="   ")]  # fmt: skip
        out.add(Text(0, d + 640, "\n".join(["Reasons", *lines]), size, color=INK, anchor="start",
                     valign="top", layer="notes"))  # fmt: skip
    out.fit(120)
    return out


def _tray_marks(it: Item, box: Box, data: tuple[tuple[str, str], ...], bad: bool) -> list:
    """A tray overhead: its sides and rungs in dashed lines, see-through, its name and size beside
    it, and an arrow at its front."""
    x0, y0, x1, y1 = box
    ink, layer = "#c92a2a" if bad else "#0b6e4f", "pathways"
    along = _axis(it.facing)
    lo, hi = box[along], box[along + 2]
    out: list = [Rect(x0, y0, x1 - x0, y1 - y0, stroke=ink, width=14, dash=True, layer=layer,
                      title=f"{it.name} · {_what(it)} · runs {it.facing}",
                      meta=Meta(id=f"item-{it.name}", kind="item", data=data))]  # fmt: skip
    rungs = max(int((hi - lo) / 300.0), 1)
    for n in range(1, rungs):
        at = lo + (hi - lo) * n / rungs
        ends = (at, y0, at, y1) if along == 0 else (x0, at, x1, at)
        out.append(Line(*ends, stroke=ink, width=4, layer=layer, meta=_goes_with(it)))
    dx, dy = COMPASS[it.facing]
    tx, ty = (x1 if dx > 0 else x0, (y0 + y1) / 2) if dx else ((x0 + x1) / 2, y1 if dy > 0 else y0)
    head = min(80.0, it.width_mm / 2, (hi - lo) / 2)
    out += [Line(tx, ty, tx - head * (dx - turn * dy), ty - head * (dy + turn * dx), stroke=ink,
                 width=14, layer=layer, meta=_goes_with(it)) for turn in (0.8, -0.8)]  # fmt: skip
    wide, up = fmt(it.width_mm), fmt(it.elevation_mm)
    text = f"{it.name}, {it.carrier}\n{wide} wide, {up} up"
    # In the tray near its rear end, clear of its arrow, or beside one too narrow to write in.
    off = min(420.0, (hi - lo) / 2)
    at = lo + off if sum(COMPASS[it.facing]) > 0 else hi - off
    beside = 0.0 if it.width_mm >= 150 else it.width_mm / 2 + 90
    x, y = (at, (y0 + y1) / 2 - beside) if along == 0 else ((x0 + x1) / 2 - beside, at)
    out.append(Text(x, y, text, 50, color=ink, rotate=0.0 if along == 0 else 90.0, halo="#ffffff",
                    layer=f"{layer}/labels", meta=_goes_with(it)))  # fmt: skip
    return out


def _goes_with(it: Item) -> Meta:
    """For a shape that is drawn for an item, and moves with it in an animation."""
    return Meta(part_of=f"item-{it.name}")


def _tile_marks(plan: RoomPlan) -> list:
    """The floor tiles: their joints, and each column's and row's name in the first tile of it."""
    out: list = []
    size = plan.width_mm, plan.depth_mm
    ink, layer = "#ced4da", "spaces/tiles"
    for axis in (0, 1):
        lines = _tile_lines(plan, axis)
        for at in sorted({round(at, 3) for _, lo, hi in lines for at in (lo, hi)}):
            if EPS_MM < at < size[axis] - EPS_MM:
                ends = (at, 0.0, at, size[1]) if axis == 0 else (0.0, at, size[0], at)
                out.append(Line(*ends, stroke=ink, width=6, layer=layer))
        for name, lo, hi in lines:
            lo, hi = max(lo, 0.0), min(hi, size[axis])
            if hi - lo < 120:
                continue  # a sliver, with no room for its name
            x, y = ((lo + hi) / 2, 40.0) if axis == 0 else (45.0, (lo + hi) / 2)
            out.append(Text(x, y, name, 50, color=MUTED, layer=f"{layer}/labels"))
    return out


def _guide_marks(plan: RoomPlan, boxes: dict[str, Box], g: Guide, locked: bool) -> list:
    """A guide: a line across the room, its name on a tag outside the wall, and where it is."""
    axis, at = _guide_at(plan, boxes, g.name)
    ink, title = "#0b7285", f"Guide {g.name}, {g}"
    end = (plan.depth_mm, plan.width_mm)[axis]
    x0, y0, x1, y1 = (at, -110.0, at, end) if axis == 0 else (-110.0, at, end, at)
    x, y = (at, -170) if axis == 0 else (-200, at)
    wide = max(180.0, 45.0 * len(g.name) + 60)
    data: tuple[tuple[str, str], ...] = (
        ("name", g.name),
        ("runs", "north-south" if axis == 0 else "east-west"),
    )
    if locked:
        data = (*data, ("locked", "yes"))
    said = f"{g}, locked" if locked else str(g)
    tx, ty, turn = (at + 40, end - 60, 90.0) if axis == 0 else (60, at - 40, 0.0)
    return [
        Line(x0, y0, x1, y1, stroke=ink, width=7, dash=True, layer="guides", title=title),
        Rect(x - wide / 2, y - 60, wide, 120, fill="#e3fafc", stroke=ink, width=7, layer="guides",
             title=title, meta=Meta(id=f"guide-{g.name}", kind="guide", data=data)),
        Text(x, y, g.name, 70, color=ink, layer="guides/labels"),
        Text(tx, ty, said, 50, color=ink, anchor="start", rotate=turn, halo="#ffffff",
             layer="guides/labels"),
    ]  # fmt: skip


def _turn(wall: Wall) -> float:
    """How far to turn text that runs along a wall, so that it reads from the south or the east."""
    (x0, y0), (x1, y1) = wall.start, wall.end
    turn = degrees(atan2(y0 - y1, x1 - x0))
    return round((turn + 90 - EPS_MM) % 180 - 90 + EPS_MM, 6) + 0.0


def _solid(plan: RoomPlan, wall: Wall, flip: bool) -> list[tuple[float, float]]:
    """The parts of a wall between its doors, along it from its start, or from its end with
    ``flip``."""
    size = wall.length_mm
    out, at = [], 0.0
    spans = []
    for _, o in _openings(plan):
        if o.wall == wall.number:
            start = o.start_mm(wall)
            if flip:
                start = size - start - o.width_mm
            spans.append((start, start + o.width_mm))
    for lo, hi in [*sorted(spans), (size, size)]:
        if lo - at > EPS_MM:
            out.append((at, lo))
        at = max(at, hi)
    return out


def _reasons(plan: RoomPlan) -> list[str]:
    """What the plan gives a reason for, and the reason."""
    out = []
    for i in plan.items:
        if i.reason:
            what = f"clearance {i.clearance}" if i.clearance else "no clearance"
            out.append(f"{i.name}, {what}: {i.reason}")
        out += [f"{i.name} {s}: {s.reason}" for s in i.at if s.reason]
    out += [f"{_cap(_wall_said(f.wall))}, {f.rating_h:g} h fire rated: {f.reason}"
            for f in plan.fire_ratings if f.reason]  # fmt: skip
    out += [f"Guide {g.name}, {g}: {g.at.reason}" for g in plan.guides if g.at.reason]
    out += [f"{k.name} locked: {k.reason}" for k in plan.locks if k.reason]
    out += [f"Keep {r}: {r.statement.reason}" for r in plan.rules if r.statement.reason]
    out += [f"Dropped {r}: {r.statement.reason}" for r in plan.dropped if r.statement.reason]
    return out


def _differences(was: RoomPlan, plan: RoomPlan, boxes: dict[str, Box]) -> list:
    """Where moved items stood, with an arrow to where they are, and what is new or gone."""
    out: list = []
    names = {b: a for a, b in _renamed(was, plan).items()}
    was = _named(was, {a: b for b, a in names.items()})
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
            if name in names:
                outline(box, "moved", f"{name}, was {names[name]}", grow=24)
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
    ends_on = [n for n in (it.name, s.to) if n in boxes]
    between = Meta(joins=tuple(f"item-{n}" for n in ends_on))  # gone while one of them is away
    if s.distance_mm is None:
        if _is_line(plan, s.to):
            return []  # the guide or the tile is there to see
        o = boxes.get(s.to, b)
        lo, hi = min(b[1 - axis], o[1 - axis]) - 60, max(b[3 - axis], o[3 - axis]) + 60
        ends = (at, lo, at, hi) if axis == 0 else (lo, at, hi, at)
        return [Line(*ends, stroke="#862e9c", width=7, dash=True, layer="equipment/statements",
                     title=title, meta=between)]  # fmt: skip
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
                title=title, meta=between)]  # fmt: skip


# --- edits as data -------------------------------------------------------------------------

EDITS: dict[str, Callable[..., RoomPlan]] = {
    "add": add,
    "place": place,
    "place-together": place_together,
    "align": align,
    "space-evenly": space_evenly,
    "copy": copy,
    "insert": insert,
    "swap": swap,
    "remove": remove,
    "rename": rename,
    "repeat": repeat,
    "keep": keep,
    "unkeep": unkeep,
    "approve": approve,
    "assign": assign,
    "guide": guide,
    "lock": lock,
    "unlock": unlock,
    "rate": rate,
    "lay-tiles": lay_tiles,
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
