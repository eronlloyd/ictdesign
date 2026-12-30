"""Framed walls, and the holes bored through them for cable or microducts.

A ``FramedWall`` is a stretch of studs between a bottom plate and a doubled top plate, with a
board on each side. Tubes go in while it is open: ``bore`` finds where they cross a stud or a
plate and gives the holes to drill, and ``check`` says when a hole takes too much of the wood, or
comes so near its edge that a screw through the board could reach the tube. ``ifc.framing`` makes
the parts of a model of it, open or with its boards on.

>>> wall = FramedWall("W1", (0, 0), (3000, 0), 2700)
>>> len(wall.studs), round(wall.depth_mm, 1)
(9, 114.3)
>>> along = ((200, 0, 400), (1000, 0, 400))
>>> holes = bore(wall, {"D1": along})
>>> [(h.member, round(h.along_mm), round(h.dia_mm, 1)) for h in holes]
[('stud 2', 425, 25.4), ('stud 3', 832, 25.4)]
>>> check(wall, holes)
[]

An inch off the middle, the hole is too near the board:

>>> near = bore(wall, {"D1": ((200, 25.4, 400), (1000, 25.4, 400))})
>>> print(check(wall, near[:1])[0].message)
W1, stud 2: the hole for D1 is 6.3 mm from the edge, under 15.9 mm. Bore it nearer the middle.

The rules are for wood studs. Rated walls, and boxes back to back in one, are not checked here.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import Any

from ..data import by_slug
from ..errors import ICTDesignError, pick
from ..precision import EPS, fmt
from ..problems import Problem
from ..units import in_to_mm

__all__ = ["Box", "FramedWall", "FramingError", "Hole", "bore", "check", "framing_rule"]

Point = tuple[float, float]
Point3 = tuple[float, float, float]


class FramingError(ICTDesignError, ValueError):
    """A framed wall that can't be built as described."""


@cache
def _studs() -> dict[str, dict[str, Any]]:
    return by_slug("framing", "stud")


@cache
def _boxes() -> dict[str, dict[str, Any]]:
    return by_slug("framing", "box")


def framing_rule(slug: str) -> float:
    """A number of ``data/framing.toml``, a length in mm.

    Parameters
    ----------
    slug
        The rule's slug.

    Returns
    -------
    float
        Its value: in mm for one given in inches.
    """
    row = pick(by_slug("framing", "rule"), slug, "framing rule")
    value = float(row["value"])
    return in_to_mm(value) if row["unit"] == "in" else value


@dataclass(frozen=True, slots=True)
class Box:
    """An outlet box in a framed wall: the distance of its middle along the wall, the height of its
    middle and the ``side`` it opens to, ``left`` or ``right`` of the wall as it runs."""

    name: str
    along_mm: float
    height_mm: float
    side: str = "left"
    kind: str = "1-gang"

    @property
    def size_mm(self) -> Point3:
        """Its width, height and depth."""
        row = _boxes()[self.kind]
        return in_to_mm(row["wide_in"]), in_to_mm(row["high_in"]), in_to_mm(row["deep_in"])


@dataclass(frozen=True, slots=True)
class FramedWall:
    """A framed wall.

    Attributes
    ----------
    name
        Its name.
    start, end
        The ends of its middle line on the plan, in mm.
    height_mm
        From the bottom of its bottom plate to the top of its top one.
    stud
        A slug of ``data/framing.toml``.
    spacing_mm
        From the middle of one stud to the next; 16 in by default.
    base_mm
        The height its bottom plate stands at.
    bearing
        Whether it carries load, which lets less of a stud be bored away.
    boxes
        The outlet boxes in it.
    """

    name: str
    start: Point
    end: Point
    height_mm: float
    stud: str = "2x4"
    spacing_mm: float | None = None
    base_mm: float = 0.0
    bearing: bool = False
    boxes: tuple[Box, ...] = ()

    def __post_init__(self) -> None:
        if self.stud not in _studs():
            raise FramingError(f"{self.name}: use a stud of {', '.join(_studs())}.")
        if self.length_mm < 2 * self.thick_mm or self.height_mm < 6 * self.thick_mm:
            raise FramingError(f"{self.name} is too small to frame.")
        if self.pitch_mm < 2 * self.thick_mm:
            raise FramingError(f"{self.name}: its studs stand too near each other.")
        for box in self.boxes:
            wide = box.size_mm[0]
            if box.side not in ("left", "right"):
                raise FramingError(f"{box.name} opens to the left or the right of {self.name}.")
            for at in self.studs:
                if abs(box.along_mm - at) < (wide + self.thick_mm) / 2 - EPS:
                    raise FramingError(f"{box.name} runs into a stud of {self.name}: move it "
                                       "along to between two.")  # fmt: skip

    @property
    def length_mm(self) -> float:
        """Its length."""
        return math.dist(self.start, self.end)

    @property
    def pitch_mm(self) -> float:
        """From the middle of one stud to the next."""
        return self.spacing_mm or framing_rule("stud-spacing-in")

    @property
    def thick_mm(self) -> float:
        """How thick a stud or plate is."""
        return in_to_mm(_studs()[self.stud]["thick_in"])

    @property
    def deep_mm(self) -> float:
        """How deep the studs are, which is the space between the boards."""
        return in_to_mm(_studs()[self.stud]["deep_in"])

    @property
    def depth_mm(self) -> float:
        """How thick the wall is with a board on each side."""
        return self.deep_mm + 2 * framing_rule("board-in")

    @property
    def studs(self) -> tuple[float, ...]:
        """How far along the wall the middle of each stud is: one at each end and one at every
        spacing from the start."""
        t = self.thick_mm
        first, last = t / 2, self.length_mm - t / 2
        out = [first]
        while out[-1] + self.pitch_mm < last - t:
            out.append(out[-1] + self.pitch_mm)
        return *out, last

    def at(self, along_mm: float, off_mm: float = 0.0) -> Point:
        """The point on the plan a distance along the wall and to the right of its middle line.

        Parameters
        ----------
        along_mm
            How far from its start.
        off_mm
            How far to the right of its middle, as it runs.

        Returns
        -------
        tuple[float, float]
            The point.
        """
        (x, y), (u, v) = self.start, self.way
        return x + u * along_mm - v * off_mm, y + v * along_mm + u * off_mm

    @property
    def way(self) -> Point:
        """The direction it runs in on the plan."""
        n = self.length_mm
        return (self.end[0] - self.start[0]) / n, (self.end[1] - self.start[1]) / n


@dataclass(frozen=True, slots=True)
class Hole:
    """A hole through a member of a wall (``stud 3``, ``top plate`` or ``bottom plate``): its
    middle along the wall, to the right of the wall's middle line and in height, its diameter and
    what goes through it."""

    member: str
    along_mm: float
    off_mm: float
    height_mm: float
    dia_mm: float
    names: tuple[str, ...]


def _in_wall(wall: FramedWall, p: Point3) -> Point3:
    """A point as a distance along the wall, to the right of its middle, and up from its foot."""
    (x, y), (u, v) = wall.start, wall.way
    dx, dy = p[0] - x, p[1] - y
    return dx * u + dy * v, dy * u - dx * v, p[2] - wall.base_mm


def bore(wall: FramedWall, lines: Mapping[str, Sequence[Point3]], *, od_mm: float = 8.5,
         hole_mm: float | None = None) -> list[Hole]:  # fmt: skip
    """The holes a wall needs for tubes or cables: one where a line crosses the middle of a stud or
    of a plate. Lines that cross a member next to each other share a hole.

    Parameters
    ----------
    wall
        The wall.
    lines
        The points of each line (x and y on the plan and height) by its name.
    od_mm
        The outside diameter of a tube or cable.
    hole_mm
        The diameter of the bit; 1 in by default, or larger when a group needs it.

    Returns
    -------
    list[Hole]
        The holes, stud by stud and then the plates.
    """
    t = wall.thick_mm
    members = [(f"stud {i}", 0, at) for i, at in enumerate(wall.studs, 1)]
    members += [("bottom plate", 2, t / 2), ("top plate", 2, wall.height_mm - t)]
    own = {name: [_in_wall(wall, p) for p in line] for name, line in lines.items()}
    out: list[Hole] = []
    for member, axis, at in members:
        met: list[tuple[str, Point3]] = []
        for name, line in own.items():
            for a, b in pairwise(line):
                if (a[axis] - at) * (b[axis] - at) < 0:
                    k = (at - a[axis]) / (b[axis] - a[axis])
                    x, y, z = (p + (q - p) * k for p, q in zip(a, b, strict=True))
                    if abs(y) < wall.deep_mm / 2 and 0 < z < wall.height_mm \
                            and 0 < x < wall.length_mm:  # fmt: skip
                        met.append((name, (x, y, z)))
        for group in _groups(met, 2 * od_mm):
            low = [min(p[i] for _, p in group) for i in range(3)]
            high = [max(p[i] for _, p in group) for i in range(3)]
            mid = [(a + b) / 2 for a, b in zip(low, high, strict=True)]
            needs = 2 * max(math.dist(mid, p) for _, p in group) + od_mm
            out.append(Hole(member, mid[0], mid[1], mid[2],
                            max(needs, hole_mm or framing_rule("hole-in")),
                            tuple(name for name, _ in group)))  # fmt: skip
    return out


def _groups(met: list[tuple[str, Point3]], near: float) -> list[list[tuple[str, Point3]]]:
    """Crossings that are near each other, each group a hole."""
    out: list[list[tuple[str, Point3]]] = []
    for one in met:
        close = [g for g in out if any(math.dist(one[1], p) <= near for _, p in g)]
        out = [g for g in out if g not in close]
        out.append([one, *(m for g in close for m in g)])
    return [sorted(g) for g in out]


def check(wall: FramedWall, holes: Iterable[Hole]) -> list[Problem]:
    """What the holes would do to the wall.

    Parameters
    ----------
    wall
        The wall.
    holes
        Its holes, as ``bore`` gives them.

    Returns
    -------
    list[Problem]
        Of these kinds: ``hole-size``, ``hole-edge`` and, as a warning, ``nail-plate``.
    """
    out: list[Problem] = []
    kind = "hole-share-bearing" if wall.bearing else "hole-share-partition"
    most = framing_rule(kind) * wall.deep_mm
    edge, plate = framing_rule("hole-edge-in"), framing_rule("plate-edge-in")
    source = {r: str(by_slug("framing", "rule")[r]["source"])
              for r in (kind, "hole-edge-in", "plate-edge-in")}  # fmt: skip
    for h in holes:
        where, what = f"{wall.name}, {h.member}", _names(h.names)
        left = wall.deep_mm / 2 - abs(h.off_mm) - h.dia_mm / 2
        refs = (h.member, *h.names)
        if h.dia_mm > most + EPS:
            out.append(Problem("hole-size", f"{where}: a hole of {fmt(h.dia_mm, 'mm')} for {what} "
                               f"is over the {fmt(most, 'mm')} that may be bored out of it. Use "
                               "more, smaller holes or a deeper stud.", refs,
                               source=source[kind]))  # fmt: skip
        if left < edge - EPS:
            out.append(Problem("hole-edge", f"{where}: the hole for {what} is {fmt(left, 'mm')} "
                               f"from the edge, under {fmt(edge, 'mm')}. Bore it nearer the "
                               "middle.", refs, source=source["hole-edge-in"]))  # fmt: skip
        elif left < plate - EPS:
            out.append(Problem("nail-plate", f"{where}: the hole for {what} is {fmt(left, 'mm')} "
                               f"from the edge, under {fmt(plate, 'mm')}. Put a steel plate over "
                               "it before the board goes on.", refs, "warning",
                               source["plate-edge-in"]))  # fmt: skip
    return out


def _names(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
