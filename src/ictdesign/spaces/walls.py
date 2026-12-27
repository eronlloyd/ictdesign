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

``swings`` gives each door leaf in plan: its hinge point, where it closes and where it stands
open at 90 degrees, into the room for ``swing="in"``. This door's hinges are at the north jamb
of the west wall and it opens east, into the room:

>>> [(s.hinge, s.closed, s.open) for s in door.swings(w)]
[((0.0, 1800.0), (0.0, 2700.0), (900.0, 1800.0))]

``plan_shapes`` draws walls with their openings cut out, each door's leaf and its swing arc, on
the ``spaces/walls`` and ``spaces/doors`` layers:

>>> sorted({type(s).__name__ for s in plan_shapes(walls(rect(0, 0, 6000, 4500)), [door])})
['Arc', 'Line']

``shared_run_mm`` is how far two walls run along each other, as two rooms either side of a
partition or a demising wall do:

>>> a, b = walls(rect(0, 0, 4000, 6000))[1], walls(rect(4000, 2000, 4000, 6000))[3]
>>> shared_run_mm(a, b)
4000.0
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import atan2, degrees, hypot
from typing import Literal

from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..precision import snap

__all__ = [
    "OPENING_KINDS",
    "Swing",
    "Wall",
    "WallError",
    "WallOpening",
    "plan_shapes",
    "shared_run_mm",
    "walls",
]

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
    plan, the ``side`` of the room it is on (north, east, south or west, by the direction it
    faces out of the room) and its ``normal``, the unit vector out of the room (``walls`` fills
    it in; without it, the compass ``side`` stands in)."""

    number: int
    start: Point
    end: Point
    side: str
    normal: Point | None = None

    @property
    def outward(self) -> Point:
        """The unit vector out of the room, square to the wall."""
        if self.normal is not None:
            return self.normal
        return {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0),
                "west": (-1.0, 0.0)}[self.side]  # fmt: skip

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
        return (snap(x), snap(y))


def walls(outline: Iterable[Point]) -> tuple[Wall, ...]:
    """The walls of an outline, one per edge, numbered from 1."""
    pts = [(float(x), float(y)) for x, y in outline]
    if len(pts) < 3:
        raise WallError("Give an outline of three or more points.")
    sign = 1.0 if _signed_area(pts) > 0 else -1.0
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = hypot(dx, dy)
        if length == 0:
            raise WallError(f"Points {i + 1} and {(i + 1) % len(pts) + 1} of the outline are one.")
        nx, ny = sign * dy / length, -sign * dx / length
        normal = (round(nx, 12) + 0.0, round(ny, 12) + 0.0)
        out.append(Wall(i + 1, a, b, _side(nx, ny), normal))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Swing:
    """One door leaf in plan: the ``hinge`` point it turns on, the jamb point it ``closed``
    against, and where its edge stands ``open`` at 90 degrees."""

    hinge: Point
    closed: Point
    open: Point

    @property
    def width_mm(self) -> float:
        return round(hypot(self.closed[0] - self.hinge[0], self.closed[1] - self.hinge[1]), 3)

    @property
    def box(self) -> tuple[float, float, float, float]:
        """The square the leaf sweeps, x0, y0, x1, y1: the floor it needs clear."""
        far = (self.open[0] + self.closed[0] - self.hinge[0],
               self.open[1] + self.closed[1] - self.hinge[1])  # fmt: skip
        xs = (self.hinge[0], self.closed[0], self.open[0], far[0])
        ys = (self.hinge[1], self.closed[1], self.open[1], far[1])
        return (min(xs), min(ys), max(xs), max(ys))

    def hits(self, box: tuple[float, float, float, float], tol_mm: float = 0.01) -> bool:
        """Whether the leaf touches a box (x0, y0, x1, y1) anywhere in its swing. It turns
        through a quarter circle, so it can miss a box that is in a corner of ``box``."""
        x0, y0, x1, y1 = self.box
        left, top, right, bottom = (max(x0, box[0]), max(y0, box[1]),
                                    min(x1, box[2]), min(y1, box[3]))  # fmt: skip
        if right - left <= tol_mm or bottom - top <= tol_mm:
            return False
        hx, hy = self.hinge
        near = hypot(max(left - hx, 0.0, hx - right), max(top - hy, 0.0, hy - bottom))
        return near < self.width_mm - tol_mm

    def arc_degrees(self) -> tuple[float, float]:
        """The swing arc's start and end, counter-clockwise on the page as ``draw.Arc`` takes
        them (y down the page, so angles are measured with y flipped)."""

        def angle(p: Point) -> float:
            return degrees(atan2(-(p[1] - self.hinge[1]), p[0] - self.hinge[0])) % 360

        a, b = angle(self.closed), angle(self.open)
        return (a, b) if round((b - a) % 360) == 90 else (b, a)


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

    def tag_point(self, wall: Wall, *, inset_mm: float = 600.0) -> Point:
        """Where its tag goes: square off the middle of the opening, ``inset_mm`` into the room
        (a negative inset puts it outside)."""
        (x1, y1), (x2, y2) = self.jambs(wall)
        nx, ny = wall.outward
        return (round((x1 + x2) / 2 - nx * inset_mm, 3) + 0.0,
                round((y1 + y2) / 2 - ny * inset_mm, 3) + 0.0)  # fmt: skip

    def swings(self, wall: Wall) -> tuple[Swing, ...]:
        """Each leaf of a door in plan, open at 90 degrees: one for a single door, two equal
        leaves for a pair (the leaf hinged at ``hinge`` first). Empty for an opening that is not
        a door or a door without its ``hinge`` and ``swing``."""
        if self.kind != "door" or self.hinge is None or self.swing is None:
            return ()
        near, far = self.jambs(wall)
        nx, ny = wall.outward
        if self.swing == "in":
            nx, ny = -nx, -ny
        mid = ((near[0] + far[0]) / 2, (near[1] + far[1]) / 2)
        ends = [(near, far), (far, near)]
        if self.hinge == "end":
            ends.reverse()
        out = []
        for hinge, other in ends[: self.leaves]:
            closed = other if self.leaves == 1 else mid
            w = hypot(closed[0] - hinge[0], closed[1] - hinge[1])
            open_ = (snap(hinge[0] + nx * w) + 0.0, snap(hinge[1] + ny * w) + 0.0)
            out.append(Swing(hinge, (snap(closed[0]), snap(closed[1])), open_))
        return tuple(out)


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
    return snap(hi - lo) if hi - lo > tol_mm else 0.0


def plan_shapes(
    room_walls: Sequence[Wall],
    openings: Sequence[WallOpening] = (),
    *,
    wall_width: float = 100.0,
    layer: str = "spaces",
) -> list:
    """Walls as lines ``wall_width`` wide (in plan units, mm) with each opening cut out, on the
    ``<layer>/walls`` sublayer, and each door's leaves standing open with their swing arcs on
    ``<layer>/doors``. ``openings`` name their wall by number in ``room_walls``."""
    from ..draw import Arc, Line

    by_number = {w.number: w for w in room_walls}
    cuts: dict[int, list[tuple[float, float]]] = {}
    for o in openings:
        if o.wall not in by_number:
            raise WallError(f"Opening “{o.label}”: there is no wall {o.wall}.")
        w = by_number[o.wall]
        s = o.start_mm(w)
        cuts.setdefault(o.wall, []).append((s, s + o.width_mm))
    out: list = []
    leaf_w = max(wall_width / 4, 1.0)
    for w in room_walls:
        at = 0.0
        for a, b in sorted(cuts.get(w.number, [])) + [(w.length_mm, w.length_mm)]:
            if a > at:
                (x1, y1), (x2, y2) = w.point_at(at), w.point_at(a)
                out.append(Line(x1, y1, x2, y2, stroke="#000", width=wall_width,
                                layer=f"{layer}/walls"))  # fmt: skip
            at = max(at, b)
    for o in openings:
        for sw in o.swings(by_number[o.wall]):
            (hx, hy), (ox, oy) = sw.hinge, sw.open
            out.append(Line(hx, hy, ox, oy, stroke="#000", width=leaf_w,
                            layer=f"{layer}/doors"))  # fmt: skip
            start, end = sw.arc_degrees()
            out.append(Arc(hx, hy, sw.width_mm, start, end, stroke="#000",
                           width=leaf_w / 2, layer=f"{layer}/doors"))  # fmt: skip
    return out
