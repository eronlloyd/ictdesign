"""Plan geometry: points and boxes in the plane of a floor, in millimeters.

A ``Point`` is ``(x, y)``. A ``Box`` is ``(x0, y0, x1, y1)``, its least and greatest corners,
as ``spaces.floor`` and ``spaces.hall`` lay out racks, spaces and keepouts. (``draw.route``
writes a box the way a drawing does, as x, y, width and height.)

>>> from ictdesign.geometry.plan import bounding_box, boxes_overlap, grow_box
>>> rack = bounding_box([(0, 0), (600, 0), (600, 1200), (0, 1200)])
>>> rack
(0, 0, 600, 1200)
>>> boxes_overlap(rack, (600, 0, 1200, 1200))  # side by side: touching is not overlapping
False
>>> grow_box(rack, 1000)  # with 1 m of clearance all round
(-1000, -1000, 1600, 2200)
>>> from ictdesign.geometry.plan import area_and_centroid, clip_to_box
>>> area_and_centroid(clip_to_box([(0, 0), (2000, 0), (0, 2000)], (0, 0, 1000, 1000)))
(1000000.0, (500.0, 500.0))
"""

import itertools
import math
from collections.abc import Iterable, Sequence

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import EPS

__all__ = [
    "Box", "Point", "area_and_centroid", "bounding_box", "boxes_overlap", "clip_to_box",
    "grow_box", "inside", "line_length", "line_substring", "offset_curve", "point_along",
    "signed_area",
]  # fmt: skip

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1


def bounding_box(points: Iterable[Point]) -> Box:
    """The smallest box that holds ``points``.

    Parameters
    ----------
    points
        The points.

    Returns
    -------
    tuple[float, float, float, float]
        (x0, y0, x1, y1).
    """
    pts = list(points)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


@keywords("tol")
def boxes_overlap(a: Box, b: Box, *, tol: float = 1e-6) -> bool:
    """Whether two boxes share some area: boxes that only touch, or overlap by no more than
    ``tol`` (mm), don't.

    Parameters
    ----------
    a
        One box, (x0, y0, x1, y1).
    b
        The other box.
    tol
        The overlap that does not count, in mm.

    Returns
    -------
    bool
        Whether they overlap.
    """
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def grow_box(b: Box, d: float) -> Box:
    """A box grown by ``d`` (mm) on every side, or shrunk where ``d`` is negative.

    Parameters
    ----------
    b
        The box, (x0, y0, x1, y1).
    d
        How far to grow it, in mm.

    Returns
    -------
    tuple[float, float, float, float]
        The grown box.
    """
    return b[0] - d, b[1] - d, b[2] + d, b[3] + d


def inside(p: Point, polygon: Iterable[Point]) -> bool:
    """Whether point ``p`` is inside the closed outline ``polygon`` (on its edge counts as
    inside), by the even-odd rule.

    >>> inside((5, 5), [(0, 0), (10, 0), (10, 10), (0, 10)])
    True
    >>> inside((15, 5), [(0, 0), (10, 0), (10, 10), (0, 10)])
    False
    """
    pts = list(polygon)
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True):
        if (
            min(y1, y2) - EPS <= y <= max(y1, y2) + EPS
            and min(x1, x2) - EPS <= x <= max(x1, x2) + EPS
        ):
            cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
            if abs(cross) <= EPS * max(1.0, abs(x2 - x1) + abs(y2 - y1)):
                return True  # on the edge
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def clip_to_box(poly: Sequence[Point], box: Box) -> list[Point]:
    """The part of the polygon ``poly`` inside ``box`` (Sutherland-Hodgman: the box is convex,
    so any polygon, convex or not, clips correctly; its area is right, though a concave
    polygon's part may run along the box's edge between its pieces).

    Parameters
    ----------
    poly
        The polygon.
    box
        The box, (x0, y0, x1, y1).

    Returns
    -------
    list[tuple[float, float]]
        The clipped polygon's points.
    """
    x0, y0, x1, y1 = box

    def at_x(x: float):
        return lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))

    def at_y(y: float):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y)

    edges = (
        (lambda p: p[0] >= x0, at_x(x0)),
        (lambda p: p[0] <= x1, at_x(x1)),
        (lambda p: p[1] >= y0, at_y(y0)),
        (lambda p: p[1] <= y1, at_y(y1)),
    )
    out = list(poly)
    for keep, cut in edges:
        if not out:
            break
        src, out = out, []
        for i, b in enumerate(src):
            a = src[i - 1]
            if keep(b):
                if not keep(a):
                    out.append(cut(a, b))
                out.append(b)
            elif keep(a):
                out.append(cut(a, b))
    return out


def area_and_centroid(poly: Sequence[Point]) -> tuple[float, Point]:
    """A polygon's area (mm², whichever way it winds) and centroid; (0, (0, 0)) if it has
    none.

    Parameters
    ----------
    poly
        The polygon.

    Returns
    -------
    tuple[float, tuple[float, float]]
        (area, centroid).
    """
    a = cx = cy = 0.0
    for i, (x2, y2) in enumerate(poly):
        x1, y1 = poly[i - 1]
        k = x1 * y2 - x2 * y1
        a += k
        cx += (x1 + x2) * k
        cy += (y1 + y2) * k
    if abs(a) < 1e-9:
        return 0.0, (0.0, 0.0)
    return abs(a) / 2, (cx / (3 * a), cy / (3 * a))


def signed_area(poly: Sequence[Point]) -> float:
    """A polygon's area with a sign for the way it winds: positive when it runs clockwise as
    drawn (x right, y down, as a plan and a drawing are), negative when anticlockwise.

    Parameters
    ----------
    poly
        The polygon's corners, without repeating the first.

    Returns
    -------
    float
        The signed area, mm².

    Examples
    --------
    >>> signed_area([(0, 0), (10, 0), (10, 5), (0, 5)]), signed_area([(0, 0), (0, 5), (10, 5)])
    (50.0, -25.0)
    """
    a = 0.0
    for i, (x2, y2) in enumerate(poly):
        x1, y1 = poly[i - 1]
        a += x1 * y2 - x2 * y1
    return a / 2


@keywords("closed", "miter_limit")
def offset_curve(points: Sequence[Point], distance: float, *, closed: bool = False,
                 miter_limit: float = 4.0) -> list[Point]:  # fmt: skip
    """A line or outline moved sideways by ``distance``, as PostGIS's ``ST_OffsetCurve`` and a
    QGIS symbol layer's offset do: each segment moved parallel, and neighbors met at a miter.

    An open line moves to the left of its direction of travel as drawn (x right, y down) for a
    positive ``distance``, to the right for a negative one. A ``closed`` outline moves outward
    for a positive ``distance`` and inward for a negative one, whichever way it winds. Where a
    miter would reach more than ``miter_limit`` times ``distance`` from the corner (a sharp
    turn), the corner is cut square instead (a bevel), with a point at the end of each
    segment. Repeated points are dropped; the result can cross itself where an inward offset
    is wider than a narrow part, as an offset curve does.

    Parameters
    ----------
    points
        The line's points in order, or the outline's corners without repeating the first.
    distance
        How far to move it, in the points' units.
    closed
        Whether the points are a closed outline.
    miter_limit
        The longest miter, in multiples of ``distance``.

    Returns
    -------
    list[tuple[float, float]]
        The moved points.

    Examples
    --------
    A run east 10 then south 10, moved 2 to its left (north, then east): the corner's miter
    is at (12, -2).

    >>> offset_curve([(0, 0), (10, 0), (10, 10)], 2)
    [(0.0, -2.0), (12.0, -2.0), (12.0, 10.0)]
    >>> offset_curve([(0, 0), (10, 0), (10, 5), (0, 5)], -1, closed=True)  # 1 inward
    [(1.0, 1.0), (9.0, 1.0), (9.0, 4.0), (1.0, 4.0)]
    """
    pts: list[Point] = []
    for p in points:
        q = (float(p[0]), float(p[1]))
        if not pts or math.dist(pts[-1], q) > EPS:
            pts.append(q)
    if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) <= EPS:
        pts.pop()
    if len(pts) < 2 or distance == 0:
        return pts
    if closed and signed_area(pts) < 0:  # left of travel is inside: turn the sign round
        distance = -distance
    n = len(pts)

    def normal(a: Point, b: Point) -> Point:  # the unit vector to the left of a -> b
        dx, dy = b[0] - a[0], b[1] - a[1]
        k = math.hypot(dx, dy)
        return dy / k, -dx / k

    segments = [(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1)]
    normals = [normal(a, b) for a, b in segments]
    out: list[Point] = []
    for i, p in enumerate(pts):
        before = normals[i - 1] if (i > 0 or closed) else None
        after = normals[i] if (i < len(normals)) else None
        if before is None or after is None:
            m = before or after
            assert m is not None
            out.append((p[0] + m[0] * distance, p[1] + m[1] * distance))
            continue
        bx, by = before[0] + after[0], before[1] + after[1]
        k = math.hypot(bx, by)
        cos = k / 2  # of half the turn: the bisector against either normal
        if k < EPS or 1 / cos > miter_limit:  # doubling back, or too sharp: bevel
            out.append((p[0] + before[0] * distance, p[1] + before[1] * distance))
            out.append((p[0] + after[0] * distance, p[1] + after[1] * distance))
            continue
        reach = distance / cos
        out.append((p[0] + bx / k * reach, p[1] + by / k * reach))
    return [(round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in out]


def line_length(points: Sequence[Point]) -> float:
    """The length of a line through ``points``, in their units.

    Parameters
    ----------
    points
        The line's points in order.

    Returns
    -------
    float
        Its length.

    Examples
    --------
    >>> line_length([(0, 0), (30, 0), (30, 40)])
    70.0
    """
    return sum(math.dist(a, b) for a, b in itertools.pairwise(points))


def point_along(points: Sequence[Point], distance: float) -> tuple[Point, float]:
    """The point ``distance`` along a line from its start, and the line's direction there in
    degrees as drawn (0 pointing right, 90 pointing down the page, as x right and y down
    give), like PostGIS's ``ST_LineInterpolatePoint``. A distance past either end gives that
    end; at a corner, the direction of the segment that starts there.

    Parameters
    ----------
    points
        The line's points in order, two or more.
    distance
        How far along it.

    Returns
    -------
    tuple[tuple[float, float], float]
        The point and the direction.

    Examples
    --------
    >>> point_along([(0, 0), (30, 0), (30, 40)], 50)
    ((30.0, 20.0), 90.0)
    """
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        raise ICTDesignError("A line needs two or more points.")
    run = 0.0
    last = len(pts) - 2
    for i, (a, b) in enumerate(itertools.pairwise(pts)):
        seg = math.dist(a, b)
        if seg <= EPS and i < last:
            continue
        if distance < run + seg or i == last:
            t = 0.0 if seg <= EPS else min(max((distance - run) / seg, 0.0), 1.0)
            angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + 0.0
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), angle
        run += seg
    raise AssertionError("unreachable")


def line_substring(points: Sequence[Point], start: float, end: float) -> list[Point]:
    """The part of a line from ``start`` to ``end`` along it (clamped to the line), like
    PostGIS's ``ST_LineSubstring`` with distances instead of fractions.

    Parameters
    ----------
    points
        The line's points in order.
    start, end
        Distances along it, ``start`` before ``end``.

    Returns
    -------
    list[tuple[float, float]]
        The part's points; empty if it has no length.

    Examples
    --------
    >>> line_substring([(0, 0), (30, 0), (30, 40)], 10, 50)
    [(10.0, 0.0), (30.0, 0.0), (30.0, 20.0)]
    """
    out: list[Point] = []
    run = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        lo, hi = max(start - run, 0.0), min(end - run, seg)
        if hi > lo and seg > EPS:
            p = (a[0] + (b[0] - a[0]) * lo / seg, a[1] + (b[1] - a[1]) * lo / seg)
            q = (a[0] + (b[0] - a[0]) * hi / seg, a[1] + (b[1] - a[1]) * hi / seg)
            if not out or math.dist(out[-1], p) > EPS:
                out.append(p)
            out.append(q)
        run += seg
    return [(x + 0.0, y + 0.0) for x, y in out]
