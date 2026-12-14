"""Walls and the openings in them: the one plan model of a room's boundary that every discipline
shares (A/V rooms, security door openings, and the drawings of both).

``walls`` turns an outline into numbered ``Wall``\\s, one per edge, from 1, each knowing the
side of the room it is on, whichever way round the outline runs. Plan coordinates are mm, x to
the east and y to the south (down the page), as in ``spaces.floor``.

>>> from ictdesign.spaces.floor import rect
>>> [(w.number, w.side, w.length_mm) for w in walls(rect(0, 0, 6000, 4500))]
[(1, 'north', 6000.0), (2, 'east', 4500.0), (3, 'south', 6000.0), (4, 'west', 4500.0)]

A ``WallOpening`` is a door, window or other opening in a wall, by wall number. A door says
which end of the opening its hinges are at (``hinge``, toward the wall's ``start`` or ``end``)
and whether it swings into the room or out of it, which is what a plan draws its swing from.
``tag`` links it to its entry in a door schedule (``security.doors.Opening``):

>>> door = WallOpening(4, 900, 2100, name="Door", tag="2.104A", hinge="end", swing="in")
>>> w = walls(rect(0, 0, 6000, 4500))[3]
>>> door.jambs(w)
((0.0, 2700.0), (0.0, 1800.0))

``shared_run_mm`` is how far two walls run along each other, as two rooms either side of a
partition or a demising wall do:

>>> a, b = walls(rect(0, 0, 4000, 6000))[1], walls(rect(4000, 2000, 4000, 6000))[3]
>>> shared_run_mm(a, b)
4000.0
"""

from dataclasses import dataclass
from math import hypot
from typing import Literal

from ..errors import ICTDesignError
from ..geometry.plan import Point

__all__ = ["OPENING_KINDS", "Wall", "WallError", "WallOpening", "shared_run_mm", "walls"]

OPENING_KINDS = ("door", "window", "glazing", "opening")


class WallError(ICTDesignError):
    """A wall or opening that cannot be."""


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

    def point_at(self, distance_mm: float) -> Point:
        """The point ``distance_mm`` along the wall from its start."""
        length = hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])
        t = distance_mm / length
        x = self.start[0] + t * (self.end[0] - self.start[0])
        y = self.start[1] + t * (self.end[1] - self.start[1])
        return (round(x, 3), round(y, 3))


def walls(outline) -> tuple[Wall, ...]:
    """The walls of an outline, one per edge, numbered from 1."""
    pts = [(float(x), float(y)) for x, y in outline]
    if len(pts) < 3:
        raise WallError("Give an outline of three or more points.")
    sign = 1.0 if _signed_area(pts) > 0 else -1.0
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        out.append(Wall(i + 1, a, b, _side(sign * dy, -sign * dx)))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class WallOpening:
    """A door, window or other opening in a wall: the ``wall`` number it is in, its
    ``width_mm`` and ``height_mm``, its ``sill_mm`` above the floor and its ``offset_mm`` along
    the wall from the wall's start to its near jamb (None: centered). A door also gives its
    ``leaves`` (1, or 2 for a pair), the end its hinges are at (``hinge``: toward the wall's
    ``start`` or ``end``; for a pair, the active leaf's), which way it ``swing``\\s, and the
    ``tag`` of its door schedule entry."""

    wall: int
    width_mm: float
    height_mm: float
    kind: str = "door"
    name: str = ""
    sill_mm: float = 0.0
    offset_mm: float | None = None
    leaves: int = 1
    hinge: Literal["start", "end"] | None = None
    swing: Literal["in", "out"] | None = None
    tag: str = ""

    def __post_init__(self):
        if self.kind not in OPENING_KINDS:
            kinds = ", ".join(OPENING_KINDS)
            raise WallError(f"Unknown opening kind “{self.kind}”; one of {kinds}.")
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise WallError(f"Opening “{self.label}”: give a width and height above zero.")
        if self.leaves not in (1, 2):
            raise WallError(f"Opening “{self.label}”: leaves must be 1 or 2.")
        if self.hinge not in (None, "start", "end"):
            raise WallError(f"Opening “{self.label}”: hinge must be 'start' or 'end'.")
        if self.swing not in (None, "in", "out"):
            raise WallError(f"Opening “{self.label}”: swing must be 'in' or 'out'.")

    @property
    def label(self) -> str:
        return self.name or self.tag or f"{self.kind} in wall {self.wall}"

    @property
    def area_m2(self) -> float:
        return round(self.width_mm * self.height_mm / 1e6, 3)

    def fits(self, wall: Wall, height_mm: float) -> bool:
        """The opening fits along ``wall`` and under a ceiling ``height_mm`` above the floor."""
        start = self.start_mm(wall)
        return (
            start >= 0
            and start + self.width_mm <= wall.length_mm
            and self.sill_mm + self.height_mm <= height_mm
        )

    def start_mm(self, wall: Wall) -> float:
        """How far along ``wall`` its near jamb is."""
        if self.offset_mm is not None:
            return self.offset_mm
        return (wall.length_mm - self.width_mm) / 2

    def jambs(self, wall: Wall) -> tuple[Point, Point]:
        """Its two jambs in plan, the one nearer the wall's start first."""
        s = self.start_mm(wall)
        return (wall.point_at(s), wall.point_at(s + self.width_mm))


def shared_run_mm(a: Wall, b: Wall, tol_mm: float = 1.0) -> float:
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
