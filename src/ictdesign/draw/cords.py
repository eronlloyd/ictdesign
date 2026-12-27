"""Cords drawn as cords: curves from a port, through cable managers, to another port, with
slack to the cord's real length and its bend radius checked.

A schematic routes connectors square (``draw.route``); a front-of-rack view needs them to
look as they hang. ``cord`` draws one as a ``Curve``: it leaves each end the way a plug leaves
its port (an ``Anchor``'s direction), passes through any points it is dressed through (a
manager's rings, a tray's edge), and, given the cord's length, sags between them until it is
that long. It reports the tightest bend it draws, and a problem when that is tighter than the
cord's minimum bend radius or the route is longer than the cord.

Lengths are in drawing units: millimeters in a view drawn full size, as rack views are.

>>> c = cord((0, 0, 270), (100, 0, 270), length_mm=220, bend_radius_mm=10)
>>> round(c.length_mm), c.problems
(220, ())
>>> c.curve.points[0], c.curve.points[-1]
((0.0, 0.0), (100.0, 0.0))
"""

import itertools
import math
from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, fmt
from ..problems import Problem as BaseProblem
from .anchors import PlacedAnchor
from .drawing import bezier, curve_points
from .shapes import Curve, Meta

__all__ = ["Cord", "Problem", "ProblemKind", "cord"]

ProblemKind = Literal["length", "bend"]
End = PlacedAnchor | tuple[float, float, float]  # an anchor, or (x, y, direction in degrees)
Point = tuple[float, float]
NO_META = Meta()


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """What is wrong with a cord as drawn: its ``kind`` and a ``message`` saying what to
    change."""

    kind: ProblemKind


@dataclass(frozen=True, slots=True)
class Cord:
    """A cord as drawn: its ``curve``, its ``length_mm`` along the curve, the radius of its
    tightest bend (``min_radius_mm``, where it is, ``tightest``) and its ``problems``."""

    curve: Curve
    length_mm: float
    min_radius_mm: float
    tightest: Point
    problems: tuple[Problem, ...] = ()

    @property
    def passes(self) -> bool:
        return not self.problems


def cord(a: End, b: End, via: tuple[Point, ...] = (), *, length_mm: float | None = None,
         bend_radius_mm: float = 0.0, lead_mm: float | None = None, style: str = "",
         stroke: str | None = None, width: float | None = None, layer: str = "0",
         title: str = "", meta: Meta = NO_META) -> Cord:  # fmt: skip
    """A cord from ``a`` to ``b`` (anchors, or (x, y, direction) each), through the points
    ``via`` in order.

    It leaves each end straight along the end's direction for ``lead_mm`` (by default twice
    the bend radius, and at least 10), then runs straight through ``via``, each turn rounded
    to twice the bend radius where there is room.
    Given ``length_mm`` (a catalog cord's length), its slack hangs from the longest span it
    is dressed along (between the points ``via`` when there are two or more, so the slack lies
    in the manager), down the page, until it is that long. ``bend_radius_mm`` is
    the cord's minimum bend radius (``optical.media`` has fibers'), checked along the curve.

    Parameters
    ----------
    a
        The first end: an anchor placed in a drawing, or (x, y, direction in degrees).
    b
        The other end, the same way.
    via
        Points the cord is dressed through, in order.
    length_mm
        The cord's length, from a catalog; its slack hangs so the cord is that long.
    bend_radius_mm
        The cord's minimum bend radius, checked along the curve.
    lead_mm
        How far each end runs straight along its direction (twice the bend radius, at least 10,
    by default).
    style
        A named style for the cord.
    stroke
        Its color, over the style's.
    width
        Its line width, over the style's.
    layer
        The layer it is drawn on.
    title
        A tooltip, in SVG.
    meta
        The cord's id, kind and data.

    Returns
    -------
    Cord
        The cord, with its path, length and the problems found.

    Raises
    ------
    ValueError
        If ``length_mm`` or ``bend_radius_mm`` is negative.
    """
    if (length_mm is not None and length_mm < 0) or bend_radius_mm < 0:
        raise ICTDesignError("A cord's length and bend radius can't be negative.")
    (ax, ay, ad), (bx, by, bd) = _end(a), _end(b)
    lead = lead_mm if lead_mm is not None else max(2 * bend_radius_mm, 10.0)
    (ux, uy), (vx, vy) = _unit(ad), _unit(bd)
    route = [(ax, ay), (ax + ux * lead, ay + uy * lead),
             *((float(x), float(y)) for x, y in via),
             (bx + vx * lead, by + vy * lead), (bx, by)]  # fmt: skip
    # the slack goes in the longest span it is dressed along: between the points it is
    # dressed through when there are two or more, else between its leads
    first, last = (2, len(route) - 3) if len(via) >= 2 else (1, len(route) - 2)
    sag_at = max(range(first, last), key=lambda i: math.dist(route[i], route[i + 1]),
                 default=1)  # fmt: skip
    turn = max(2 * bend_radius_mm, 5.0)

    def build(depth: float) -> tuple[tuple[Point, ...], float]:
        pts = list(route)
        rounded: set[int] = set()
        if depth > 0:
            p, q = pts[sag_at], pts[sag_at + 1]
            dx, dy = q[0] - p[0], q[1] - p[1]
            n = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / n, dx / n  # across the span, the way that hangs down
            if ny < 0 or (ny == 0 and nx < 0):
                nx, ny = -nx, -ny
            pts.insert(sag_at + 1, ((p[0] + q[0]) / 2 + nx * depth,
                                    (p[1] + q[1]) / 2 + ny * depth))  # fmt: skip
            rounded.add(sag_at + 1)
        return _fillet(pts, turn, rounded)

    points = build(0.0)[0]
    natural = _length(points)
    problems: list[Problem] = []
    if length_mm is not None and length_mm > natural:
        lo, hi = 0.0, max(length_mm, 1.0)
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if _length(build(mid)[0]) < length_mm else (lo, mid)
        points = build((lo + hi) / 2)[0]
    elif length_mm is not None and natural - length_mm > COINCIDENT_MM:
        problems.append(Problem("length", f"The route takes {fmt(natural, 'mm')} and the cord is "
                                          f"{fmt(length_mm, 'mm')}: use a longer cord, or dress it "
                                          "a shorter way."))  # fmt: skip
    radius, at = _tightest(points)
    if radius < bend_radius_mm - COINCIDENT_MM:
        problems.append(Problem("bend", f"It bends to a {fmt(radius, 'mm')} radius near "
                                        f"({at[0]:.0f}, {at[1]:.0f}), tighter than its "
                                        f"{bend_radius_mm:g} mm minimum: give it more room "
                                        "there."))  # fmt: skip
    curve = Curve(tuple((round(x, 6), round(y, 6)) for x, y in points), stroke, width,
                  None, layer, title, style, meta)  # fmt: skip
    return Cord(curve, _length(points), radius, at, tuple(problems))


def _end(e: End) -> tuple[float, float, float]:
    if isinstance(e, PlacedAnchor):
        return e.x, e.y, e.direction
    x, y, d = e
    return float(x), float(y), float(d)


def _unit(degrees: float) -> Point:
    a = math.radians(degrees)
    return math.cos(a), -math.sin(a)


def _fillet(pts: list[Point], radius: float,
            rounded: set[int]) -> tuple[tuple[Point, ...], float]:  # fmt: skip
    """The polyline through ``pts`` as cubic pieces, each corner rounded to ``radius`` where
    its sides leave room (to the most they leave at the corners in ``rounded``), as a dressed
    cord turns. Returns the points and the tightest corner's radius."""
    out: list[Point] = [pts[0]]
    tightest = math.inf
    bent = [0 < i < len(pts) - 1 and _turns(pts[i - 1], pts[i], pts[i + 1])
            for i in range(len(pts))]  # fmt: skip

    def line(to: Point) -> None:
        p = out[-1]
        dx, dy = (to[0] - p[0]) / 3, (to[1] - p[1]) / 3
        out.extend(((p[0] + dx, p[1] + dy), (p[0] + 2 * dx, p[1] + 2 * dy), to))

    for i in range(1, len(pts) - 1):
        a, p, b = pts[i - 1], pts[i], pts[i + 1]
        la, lb = math.dist(a, p), math.dist(p, b)
        if la < 1e-9 or lb < 1e-9:
            continue
        u1 = ((a[0] - p[0]) / la, (a[1] - p[1]) / la)
        u2 = ((b[0] - p[0]) / lb, (b[1] - p[1]) / lb)
        cos = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        theta = math.acos(cos)  # between the sides: pi is straight on
        if math.pi - theta < 1e-6:
            continue
        half = math.tan(theta / 2)
        # a side is all this corner's to use, or half when it turns at its other end too
        room = min(la / 2 if bent[i - 1] else la, lb / 2 if bent[i + 1] else lb)
        r = room * half if i in rounded else min(radius, room * half)
        t = r / half
        t1 = (p[0] + u1[0] * t, p[1] + u1[1] * t)
        t2 = (p[0] + u2[0] * t, p[1] + u2[1] * t)
        k = 4 / 3 * math.tan((math.pi - theta) / 4) * r
        line(t1)
        out.extend(((t1[0] - u1[0] * k, t1[1] - u1[1] * k), (t2[0] - u2[0] * k, t2[1] - u2[1] * k),
                    t2))  # fmt: skip
        tightest = min(tightest, r)
    line(pts[-1])
    return tuple(out), tightest


def _turns(a: Point, p: Point, b: Point) -> bool:
    """Whether the path turns at ``p`` on its way from ``a`` to ``b``."""
    cross = (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0])
    return abs(cross) > 1e-9 * max(math.dist(a, p) * math.dist(p, b), 1e-12)


def _length(points) -> float:
    pts = curve_points(points, steps=64)
    return sum(math.dist(p, q) for p, q in itertools.pairwise(pts))


def _tightest(points) -> tuple[float, Point]:
    """The smallest radius of curvature along the pieces, and where it is."""
    best, where = math.inf, points[0]
    for i in range(0, len(points) - 1, 3):
        p0, p1, p2, p3 = points[i : i + 4]
        for k in range(65):
            t = k / 64
            u = 1 - t
            dx, dy = (3 * (u * u * (p1[j] - p0[j]) + 2 * u * t * (p2[j] - p1[j])
                           + t * t * (p3[j] - p2[j])) for j in (0, 1))  # fmt: skip
            ddx, ddy = (6 * (u * (p2[j] - 2 * p1[j] + p0[j]) + t * (p3[j] - 2 * p2[j] + p1[j]))
                        for j in (0, 1))  # fmt: skip
            cross = abs(dx * ddy - dy * ddx)
            speed = math.hypot(dx, dy)
            if cross < 1e-12 or speed < 1e-9:
                continue
            r = speed**3 / cross
            if r < best:
                best, where = r, bezier(p0, p1, p2, p3, t)
    return best, where
