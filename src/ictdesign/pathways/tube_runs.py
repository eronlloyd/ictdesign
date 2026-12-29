"""Where a tube cable runs in space, and where some of its microducts leave it.

A ``TubeRun`` is a tube cable, or a single microduct, along a line of points, turned round the
bend radius its maker supports. ``peel`` opens the oversheath over a short length and takes some of
the microducts out to a place of their own. The others go on through the opening untouched, in one
piece, which is the point: nothing is joined that doesn't have to be. ``ifc.tubes.tube_elements``
draws both.

>>> from ictdesign.pathways.microducts import Product
>>> seven = Product.make("fp", 7, microduct="8.5-6", jacket="riser")
>>> main = TubeRun("T1", seven, ((0, 0, 2700), (6000, 0, 2700)))
>>> main, drops = peel(main, 3000, (2, 3), ((3400, 0, 2700), (3400, 0, 1200)))
>>> [d.name for d in drops], [o.tubes for o in main.openings]
(['T1:2', 'T1:3'], [(2, 3)])
>>> round(length_mm(drops[0]))  # 400 along and 1,500 down, less the corner of its turn
1869
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from ..precision import EPS, fmt
from .blown_fiber import BlownFiberError, Stop, Tube
from .microducts import MICRODUCTS, Product
from .tube_shapes import places

__all__ = ["Opening", "TubeRun", "as_tube", "between", "centerline", "frames", "length_mm",
           "peel", "tube_line"]  # fmt: skip

Point3 = tuple[float, float, float]  # x, y on the plan and height, in mm
OPEN_MM = 450.0  # how much oversheath is slit back to reach a tube: ours, long enough for its turn
_TURN_DEG = 7.5  # between two points of a drawn bend


@dataclass(frozen=True, slots=True)
class Opening:
    """A length of oversheath taken off, ``at_mm`` along a run, and the ``tubes`` cut there and led
    away."""

    at_mm: float
    length_mm: float
    tubes: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class TubeRun:
    """A tube cable along ``points`` (x, y and height of its middle).

    Attributes
    ----------
    name
        Its name.
    product
        What it is.
    points
        The corners of its line, with its two ends.
    bend_radius_mm
        The radius it turns round; the maker's supported one when None.
    openings
        Where its oversheath is off.
    bare_mm
        How much oversheath is off at its start and at its end.
    tube
        For a microduct that left a tube cable, its number there, which gives its color.
    out_of
        The product it left.
    """

    name: str
    product: Product
    points: tuple[Point3, ...]
    bend_radius_mm: float | None = None
    openings: tuple[Opening, ...] = ()
    bare_mm: tuple[float, float] = (0.0, 0.0)
    tube: int = 0
    out_of: Product | None = None

    def __post_init__(self) -> None:
        if len(self.points) < 2 or any(math.dist(a, b) < EPS for a, b in pairwise(self.points)):
            raise BlownFiberError(f"{self.name}: give two or more points, none twice in a row.")

    @property
    def radius_mm(self) -> float:
        """The radius its middle turns round."""
        if self.bend_radius_mm is not None:
            return self.bend_radius_mm
        spec = self.product.spec
        return spec.bend_supported_mm if spec else 10 * self.product.size_mm[0]


def centerline(run: TubeRun) -> tuple[Point3, ...]:
    """The run's line with its corners turned round its bend radius.

    Parameters
    ----------
    run
        The run.

    Returns
    -------
    tuple[Point3, ...]
        Points along it, close together in a bend.

    Raises
    ------
    BlownFiberError
        When two corners are too near each other to turn round that radius.
    """
    pts, r = run.points, run.radius_mm
    legs = [math.dist(a, b) for a, b in pairwise(pts)]
    ways = [_unit(a, b) for a, b in pairwise(pts)]
    turns = [math.acos(max(-1.0, min(1.0, _dot(u, v)))) for u, v in pairwise(ways)]
    takes = [0.0, *(r * math.tan(t / 2) if t < math.pi - EPS else math.inf for t in turns), 0.0]
    for i, leg in enumerate(legs):
        if takes[i] + takes[i + 1] > leg + EPS:
            raise BlownFiberError(
                f"{run.name} can't turn round {fmt(r, 'mm')} at both ends of a stretch of "
                f"{fmt(leg, 'mm')}: it takes {fmt(takes[i] + takes[i + 1], 'mm')}."
            )
    out: list[Point3] = [pts[0]]
    for i, turn in enumerate(turns, 1):
        if turn < EPS:
            continue
        u, v = ways[i - 1], ways[i]
        start = _along(pts[i], u, -takes[i])
        side = _scaled(_minus(v, _scaled(u, _dot(u, v))), 1 / math.sin(turn))  # to the inside
        steps = max(1, math.ceil(math.degrees(turn) / _TURN_DEG))
        for k in range(steps + 1):
            a = turn * k / steps
            out.append(_along(_along(start, u, r * math.sin(a)), side, r * (1 - math.cos(a))))
    out.append(pts[-1])
    return tuple(p for i, p in enumerate(out) if i == 0 or math.dist(p, out[i - 1]) > EPS)


def length_mm(run: TubeRun) -> float:
    """The run's length along its line, in mm.

    Parameters
    ----------
    run
        The run.

    Returns
    -------
    float
        The length.
    """
    return sum(math.dist(a, b) for a, b in pairwise(centerline(run)))


def as_tube(run: TubeRun, a: str, b: str, *, space: str = "general",
            stops: Mapping[str, float] | None = None) -> Tube:  # fmt: skip
    """The run as a ``blown_fiber.Tube`` between two places, for a network: its length, its turns
    and the radius of the tightest.

    Parameters
    ----------
    run
        The run.
    a, b
        The places at its start and its end.
    space
        The space it runs in.
    stops
        The places on the way where it is opened: how far along it each is, in mm.

    Returns
    -------
    Tube
        The tube cable.
    """
    line = centerline(run)
    end = length_mm(run)
    on_way = tuple(Stop(place, at / 1000, _turned(between(line, 0.0, at)))
                   for place, at in (stops or {}).items())  # fmt: skip
    turns = _turned(line)
    return Tube(run.name, run.product, a, b, end / 1000, space, turns,
                run.radius_mm if turns else None, on_way)  # fmt: skip


def _turned(line: Sequence[Point3]) -> float:
    """How far a line turns in all, in degrees."""
    ways = [_unit(a, b) for a, b in pairwise(line)]
    return round(sum(math.degrees(math.acos(max(-1.0, min(1.0, _dot(u, v)))))
                     for u, v in pairwise(ways)), 1)  # fmt: skip


def between(line: Sequence[Point3], start_mm: float, end_mm: float) -> tuple[Point3, ...]:
    """The part of a line from one distance along it to another.

    Parameters
    ----------
    line
        The line's points.
    start_mm, end_mm
        How far along it the part starts and ends.

    Returns
    -------
    tuple[Point3, ...]
        The part's points.
    """
    out: list[Point3] = []
    done = 0.0
    for a, b in pairwise(line):
        leg = math.dist(a, b)
        s, t = max(start_mm, done), min(end_mm, done + leg)
        if t - s > EPS:
            u = _unit(a, b)
            if not out:
                out.append(_along(a, u, s - done))
            out.append(_along(a, u, t - done))
        done += leg
    return tuple(out)


def frames(line: Sequence[Point3]) -> list[tuple[Point3, Point3]]:
    """At each point of a line, the directions to the right of it and up from it, looking along it.
    They start level and are carried round each bend without a twist, as a tube cable is.

    Parameters
    ----------
    line
        The line's points.

    Returns
    -------
    list[tuple[Point3, Point3]]
        The two directions at each point.
    """
    ways = [_unit(a, b) for a, b in pairwise(line)]
    at = [ways[0], *(_unit((0, 0, 0), _plus(u, v)) for u, v in pairwise(ways)), ways[-1]]
    right = _level_side(at[0])
    out = []
    for t in at:
        right = _unit((0, 0, 0), _minus(right, _scaled(t, _dot(right, t))))
        out.append((right, _cross(t, right)))
    return out


def tube_line(run: TubeRun, tube: int, line: Sequence[Point3]) -> tuple[Point3, ...]:
    """The middle of one of a run's microducts along ``line``, a part of the run's own.

    Parameters
    ----------
    run
        The run.
    tube
        The microduct's number.
    line
        The part of the run's line.

    Returns
    -------
    tuple[Point3, ...]
        The microduct's own line.
    """
    x, y = places(run.product)[tube]
    return tuple(_plus(p, _plus(_scaled(r, x), _scaled(u, -y)))
                 for p, (r, u) in zip(line, frames(line), strict=True))  # fmt: skip


def peel(run: TubeRun, at_mm: float, tubes: Sequence[int],
         to: Sequence[Point3] | Mapping[int, Sequence[Point3]], *,
         open_mm: float = OPEN_MM) -> tuple[TubeRun, tuple[TubeRun, ...]]:  # fmt: skip
    """Take some of a run's microducts out of its oversheath and lead them elsewhere, next to each
    other. The oversheath is slit back from ``at_mm``; the microducts led away are cut at the far
    end of the opening, and the rest are not touched.

    Parameters
    ----------
    run
        The tube cable, straight where it is opened.
    at_mm
        How far along it the opening starts.
    tubes
        The numbers of the microducts to lead away.
    to
        The corners of their way, from the first turn out of the opening to its end; or each
        one's own way, by its number.
    open_mm
        How much oversheath comes off.

    Returns
    -------
    tuple[TubeRun, tuple[TubeRun, ...]]
        The run with its opening, and a run for each microduct, named after both.

    Raises
    ------
    BlownFiberError
        For a microduct that isn't there or has left already, or an opening off the run's end or in
        a bend.
    """
    gone = {t for o in run.openings for t in o.tubes}
    wrong = [t for t in tubes if t not in places(run.product) or t in gone]
    if not tubes or wrong or not to:
        which = ", ".join(map(str, wrong)) or "None"
        raise BlownFiberError(f"{run.name}: name microducts that are still in it, and where they "
                              f"go. {which} can't leave.")  # fmt: skip
    line = centerline(run)
    if at_mm < 0 or at_mm + open_mm > length_mm(run) + EPS:
        raise BlownFiberError(f"{run.name} is {fmt(length_mm(run), 'mm')} long: open it sooner.")
    part = between(line, at_mm, at_mm + open_mm)
    if len(part) > 2:
        raise BlownFiberError(f"{run.name} turns where it is opened: open a straight stretch.")
    od = MICRODUCTS[run.product.microduct].od_mm
    one = Product.make("md", microduct=run.product.microduct, jacket=run.product.jacket
                    if run.product.jacket != "armored" else "hdpe")  # fmt: skip
    ahead = _unit(*part)
    out = []
    for i, tube in enumerate(tubes):
        start = tube_line(run, tube, part)[0]
        off = (i - (len(tubes) - 1) / 2) * od
        way = [start, *(to[tube] if isinstance(to, Mapping) else _beside(to, off, ahead))]
        lead = _dot(_minus(way[1], start), ahead)
        if lead > open_mm + EPS:
            raise BlownFiberError(f"{run.name}: microduct {tube} would turn away "
                                  f"{fmt(lead, 'mm')} from the start of an opening of "
                                  f"{fmt(open_mm, 'mm')}.")  # fmt: skip
        out.append(TubeRun(f"{run.name}:{tube}", one, tuple(way), tube=tube,
                           out_of=run.product))  # fmt: skip
    opened = (*run.openings, Opening(at_mm, open_mm, tuple(tubes)))
    return replace(run, openings=tuple(sorted(opened, key=lambda o: o.at_mm))), tuple(out)


def _beside(points: Sequence[Point3], off: float, came: Point3) -> list[Point3]:
    """A line of corners moved ``off`` to one side, so that every stretch stays parallel to its own
    and that far from it: how microducts lie next to each other round a turn. The first point is a
    corner too, come to from the direction ``came``."""
    out = []
    d, w = came, None
    for i, p in enumerate(points):
        ahead = _unit(p, points[i + 1]) if i + 1 < len(points) else d
        bend = _cross(d, ahead)
        if math.hypot(*bend) < EPS:  # straight on, or the end
            w = w or _level_side(d)
            out.append(_along(p, w, off))
            continue
        b = _unit((0, 0, 0), bend)  # what it turns about
        w = w or b
        turn = math.acos(max(-1.0, min(1.0, _dot(d, ahead))))
        inside = _cross(b, d)
        e = off * _dot(w, inside)
        moved = _plus(_scaled(inside, e), _scaled(d, -e * math.tan(turn / 2)))
        out.append(_plus(p, _plus(moved, _scaled(b, off * _dot(w, b)))))
        w = _plus(_scaled(b, _dot(w, b)), _scaled(_cross(b, ahead), _dot(w, inside)))
        d = ahead
    return out


def _level_side(d: Point3) -> Point3:
    side = (-d[1], d[0], 0.0)  # y runs down the plan
    return _unit((0, 0, 0), side) if math.hypot(*side) > EPS else (1.0, 0.0, 0.0)


def _dot(u: Point3, v: Point3) -> float:
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def _cross(u: Point3, v: Point3) -> Point3:
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def _plus(u: Point3, v: Point3) -> Point3:
    return u[0] + v[0], u[1] + v[1], u[2] + v[2]


def _minus(u: Point3, v: Point3) -> Point3:
    return u[0] - v[0], u[1] - v[1], u[2] - v[2]


def _scaled(u: Point3, k: float) -> Point3:
    return u[0] * k, u[1] * k, u[2] * k


def _along(p: Point3, u: Point3, k: float) -> Point3:
    return p[0] + u[0] * k, p[1] + u[1] * k, p[2] + u[2] * k


def _unit(a: Point3, b: Point3) -> Point3:
    n = math.dist(a, b)
    return (b[0] - a[0]) / n, (b[1] - a[1]) / n, (b[2] - a[2]) / n
