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

``visibility`` casts a fan of rays from a point, stopped by walls and other occluders, as a
camera's or a viewer's field of view; ``fan_polygon`` turns the fan into the region it covers,
whole or as a band between two distances (a camera's detect, observe, recognize and identify
zones), cut short behind each wall. Angles are degrees counter-clockwise as seen on the page, 0
pointing east, as ``draw.Arc`` takes them.
"""

import itertools
import math
from collections.abc import Iterable, Sequence
from math import atan2, ceil, cos, degrees, inf, radians, sin
from typing import Any

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, EPS

__all__ = [
    "Box", "Point", "area_and_centroid", "bounding_box", "box_covered", "box_inside",
    "boxes_overlap", "clip_to_box", "PlanError", "fan_polygon", "fillet", "grow_box", "inside",
    "line_gap", "line_length", "line_spans", "line_substring", "offset_curve", "point_along",
    "polygon_area", "polygons_overlap", "ray_length", "rect", "signed_area", "visibility",
]  # fmt: skip

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1


class PlanError(ICTDesignError):
    """Plan geometry that cannot be."""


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


def box_covered(b: Box, boxes: Iterable[Box]) -> bool:
    """Whether a box lies wholly within several boxes taken together.

    Parameters
    ----------
    b
        The box.
    boxes
        The boxes that may cover it, each of them in part.

    Returns
    -------
    bool
        Whether they leave none of it out.

    >>> box_covered((0, 0, 1000, 600), [(0, 0, 600, 600), (500, 0, 1200, 600)])
    True
    >>> box_covered((0, 0, 1000, 600), [(0, 0, 600, 600)])
    False
    """
    # cut it at their edges: every piece's middle is inside one of them
    over = list(boxes)
    xs = sorted({b[0], b[2], *(v for o in over for v in (o[0], o[2]) if b[0] < v < b[2])})
    ys = sorted({b[1], b[3], *(v for o in over for v in (o[1], o[3]) if b[1] < v < b[3])})
    middles = [((x0 + x1) / 2, (y0 + y1) / 2) for x0, x1 in itertools.pairwise(xs)
               for y0, y1 in itertools.pairwise(ys)]  # fmt: skip
    return all(any(o[0] <= x <= o[2] and o[1] <= y <= o[3] for o in over) for x, y in middles)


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


def rect(x: float, y: float, w: float, h: float) -> tuple[Point, ...]:
    """A rectangle as an outline (clockwise on the page).

    Parameters
    ----------
    x
        The left edge.
    y
        The top edge.
    w
        The width.
    h
        The height.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The outline's points.

    Examples
    --------
    >>> rect(0, 0, 600, 1200)
    ((0, 0), (600, 0), (600, 1200), (0, 1200))
    """
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def polygon_area(points: Sequence[Point]) -> float:
    """Area of a simple polygon in the units squared (shoelace), whichever way it winds.

    Parameters
    ----------
    points
        The polygon's points.

    Returns
    -------
    float
        The area.

    Examples
    --------
    >>> polygon_area(rect(0, 0, 3000, 2000))
    6000000.0
    """
    return abs(signed_area(list(points)))


def box_inside(b: Box, polygon: Sequence[Point]) -> bool:
    """Whether box ``b`` lies wholly inside ``polygon``: its corners and middle inside (an edge
    counts), and no polygon corner strictly inside the box. That is exact for the orthogonal
    outlines of rooms.

    Parameters
    ----------
    b
        The box.
    polygon
        The outline.

    Returns
    -------
    bool
        Whether it fits.

    Examples
    --------
    >>> room = [(0, 0), (4000, 0), (4000, 3000), (0, 3000)]
    >>> box_inside((0, 0, 600, 1200), room), box_inside((3600, 0, 4200, 1200), room)
    (True, False)
    """
    x0, y0, x1, y1 = b
    pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2))
    if not all(inside(p, polygon) for p in pts):
        return False
    tol = 1e-6
    return not any(x0 + tol < px < x1 - tol and y0 + tol < py < y1 - tol for px, py in polygon)


def line_spans(polygon: Sequence[Point], v: float, vertical: bool) -> list[tuple[float, float]]:
    """The stretches of the line x = ``v`` (``vertical``) or y = ``v`` that lie inside
    ``polygon``, as (start, end) pairs along the line.

    Parameters
    ----------
    polygon
        The outline.
    v
        Where the line crosses its axis.
    vertical
        True for x = ``v``, False for y = ``v``.

    Returns
    -------
    list[tuple[float, float]]
        The spans, in order.

    Examples
    --------
    >>> line_spans([(0, 0), (4000, 0), (4000, 3000), (0, 3000)], 1000, True)
    [(0.0, 3000.0)]
    """
    hits = []
    n = len(polygon)
    for i in range(n):
        (x1, y1), (x2, y2) = polygon[i], polygon[(i + 1) % n]
        a1, b1, a2, b2 = (x1, y1, x2, y2) if vertical else (y1, x1, y2, x2)
        if (a1 <= v < a2) or (a2 <= v < a1):
            hits.append(b1 + (v - a1) * (b2 - b1) / (a2 - a1))
    hits.sort()
    return list(zip(hits[::2], hits[1::2], strict=False))


def _levels(a: Sequence[Point], b: Sequence[Point]) -> list[float]:
    """Every y where a corner of two polygons lies or their edges cross. Between two of them the
    spans of ``line_spans`` keep their order, so one line halfway tells for the whole band."""
    levels = {y for _, y in (*a, *b)}
    for (ax, ay), (bx, by) in zip(a, (*a[1:], a[0]), strict=True):
        for (cx, cy), (dx, dy) in zip(b, (*b[1:], b[0]), strict=True):
            turn = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
            if turn:
                t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / turn
                if 0 < t < 1:
                    levels.add(ay + t * (by - ay))
    return sorted(levels)


def polygon_within(a: Sequence[Point], b: Sequence[Point], *, tol: float = COINCIDENT_MM) -> bool:
    """Whether polygon ``a`` lies wholly in polygon ``b``, convex or not. An edge they share counts
    as inside, and so does a part of ``a`` that reaches no more than ``tol`` (mm) past ``b``.

    Parameters
    ----------
    a
        The polygon that should fit, by its corners in order.
    b
        The polygon to fit in.
    tol
        How far past ``b`` still counts as inside, in mm.

    Returns
    -------
    bool
        Whether it fits.

    Examples
    --------
    >>> ell = [(0, 0), (9000, 0), (9000, 4000), (5000, 4000), (5000, 9000), (0, 9000)]
    >>> polygon_within([(0, 0), (5000, 0), (5000, 9000), (0, 9000)], ell)
    True
    >>> polygon_within([(1000, 1000), (8000, 1000), (8000, 8000), (1000, 8000)], ell)
    False
    """
    past = 0.0  # how high the part of ``a`` outside ``b`` is so far
    for low, high in itertools.pairwise(_levels(a, b)):
        middle = (low + high) / 2
        theirs = line_spans(b, middle, False)
        out = False
        for x0, x1 in line_spans(a, middle, False):
            at = x0
            for q0, q1 in theirs:
                if q1 > at:
                    out |= min(q0, x1) - at > tol
                    at = max(at, q1)
            out |= x1 - at > tol
        past = past + high - low if out else 0.0
        if past > tol:
            return False
    return True


def polygons_overlap(a: Sequence[Point], b: Sequence[Point], *, tol: float = COINCIDENT_MM) -> bool:
    """Whether two polygons, convex or not, share some area. Polygons that only touch, or whose
    shared part is no wider than ``tol`` (mm), don't: an L-shaped room and the room in its corner
    don't overlap, though their bounding boxes do.

    Parameters
    ----------
    a
        One polygon's corners, in order.
    b
        The other polygon's.
    tol
        The width of overlap that does not count, in mm.

    Returns
    -------
    bool
        Whether they overlap.

    Examples
    --------
    >>> ell = [(0, 0), (9000, 0), (9000, 4000), (5000, 4000), (5000, 9000), (0, 9000)]
    >>> polygons_overlap(ell, [(5000, 4000), (9000, 4000), (9000, 9000), (5000, 9000)])
    False
    >>> polygons_overlap(ell, [(4000, 4000), (9000, 4000), (9000, 9000), (4000, 9000)])
    True
    """
    if not boxes_overlap(bounding_box(a), bounding_box(b), tol=tol):
        return False
    for low, high in itertools.pairwise(_levels(a, b)):
        if high - low <= tol:
            continue
        middle = (low + high) / 2
        theirs = line_spans(b, middle, False)
        for x0, x1 in line_spans(a, middle, False):
            if any(min(x1, q1) - max(x0, q0) > tol for q0, q1 in theirs):
                return True
    return False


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


def convex_hull(points: Iterable[Point]) -> tuple[Point, ...]:
    """The outline of a rubber band round some points.

    >>> convex_hull([(0, 0), (4, 0), (2, 1), (4, 3), (0, 3)])
    ((0, 0), (4, 0), (4, 3), (0, 3))

    Parameters
    ----------
    points
        The points.

    Returns
    -------
    tuple[Point, ...]
        The corners, in order; fewer than three when the points are in one line.
    """
    ordered = sorted(set(points))

    def side(ends: Iterable[Point]) -> list[Point]:
        out: list[Point] = []
        for p in ends:
            while len(out) > 1 and cross(out[-2], out[-1], p) <= 0:
                out.pop()
            out.append(p)
        return out

    def cross(a: Point, b: Point, c: Point) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    if len(ordered) < 3:
        return tuple(ordered)
    return (*side(ordered)[:-1], *side(reversed(ordered))[:-1])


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


# Angles in a plan are degrees counter-clockwise as seen on the page, 0 pointing east (+x), as
# draw.Arc takes them; y runs down the page, so 90 degrees points to -y.
def _direction(deg: float) -> Point:
    t = radians(deg)
    return (cos(t), -sin(t))


def _hit(origin: Point, d: Point, seg: tuple[Point, Point]) -> float:
    """How far along the ray from ``origin`` in direction ``d`` it meets ``seg`` (inf if not)."""
    (x1, y1), (x2, y2) = seg
    ox, oy = origin
    ex, ey = x2 - x1, y2 - y1
    den = d[0] * ey - d[1] * ex
    if abs(den) < EPS:
        return inf
    wx, wy = x1 - ox, y1 - oy
    t = (wx * ey - wy * ex) / den
    u = (wx * d[1] - wy * d[0]) / den
    if t < -EPS or u < -EPS or u > 1 + EPS:
        return inf
    return max(t, 0.0)


def _angles(origin: Point, segments, start_deg: float, end_deg: float, step_deg: float):
    """Ray angles from start to end: an even fan, plus a ray either side of every segment end
    inside it, so the region's corners fall where the walls' ends are."""
    sweep = (end_deg - start_deg) % 360 or 360.0
    n = max(1, ceil(sweep / step_deg))
    out = {start_deg + sweep * k / n for k in range(n + 1)}
    nudge = 1e-4
    for seg in segments:
        for x, y in seg:
            a = degrees(atan2(-(y - origin[1]), x - origin[0]))
            off = (a - start_deg) % 360
            for da in (-nudge, 0.0, nudge):
                if 0 <= off + da <= sweep:
                    out.add(start_deg + off + da)
    return sorted(out)


def visibility(
    origin: Point,
    segments: Iterable[tuple[Point, Point]] = (),
    *,
    radius_mm: float,
    start_deg: float = 0.0,
    end_deg: float = 360.0,
    step_deg: float = 1.0,
) -> list[tuple[float, float]]:
    """How far is visible from ``origin`` along each ray of a fan, stopped by ``segments`` (walls
    and other occluders, each two points) and by ``radius_mm``.

    The fan runs counter-clockwise on the page from ``start_deg`` to ``end_deg`` (0 is east),
    a ray every ``step_deg`` or less, with extra rays just either side of every segment end, so
    corners are exact.

    Parameters
    ----------
    origin
        Where the view is from.
    segments
        The occluders, each a pair of points.
    radius_mm
        How far the view reaches.
    start_deg, end_deg
        The fan's edges.
    step_deg
        The widest angle between rays.

    Returns
    -------
    list[tuple[float, float]]
        (angle in degrees, visible distance in mm) for each ray, in angle order.

    >>> wall = ((1000.0, -500.0), (1000.0, 500.0))
    >>> rays = visibility((0, 0), [wall], radius_mm=3000, start_deg=-10, end_deg=10, step_deg=5)
    >>> [(round(a), round(d)) for a, d in rays]
    [(-10, 1015), (-5, 1004), (0, 1000), (5, 1004), (10, 1015)]
    """
    if radius_mm <= 0 or step_deg <= 0:
        raise PlanError("Give a radius and a step above zero.")
    segs = [tuple(s) for s in segments]
    out = []
    for a in _angles(origin, segs, start_deg, end_deg, step_deg):
        out.append((a, ray_length(origin, a, segs, radius_mm)))
    return out


def ray_length(origin: Point, angle_deg: float, segments: Iterable[Any], radius_mm: float) -> float:
    """How far is visible along one ray, as ``visibility`` has it for each of a fan.

    Parameters
    ----------
    origin
        Where the ray starts.
    angle_deg
        Which way it goes, counter-clockwise from east.
    segments
        What stops it: pairs of points.
    radius_mm
        The farthest it goes.

    Returns
    -------
    float
        The distance in millimeters.

    Examples
    --------
    >>> ray_length((0, 0), 0, [((1000, -500), (1000, 500))], 5000)
    1000.0
    """
    d = _direction(angle_deg)
    return min([radius_mm, *(_hit(origin, d, s) for s in segments)])


def fan_polygon(
    origin: Point,
    rays: Sequence[tuple[float, float]],
    *,
    inner_mm: float = 0.0,
    outer_mm: float = inf,
) -> list[Point]:
    """The polygon a fan of ``rays`` (from ``visibility``) covers between ``inner_mm`` and
    ``outer_mm`` from ``origin``: a sector, or a band of one, cut short wherever a ray is.

    Parameters
    ----------
    origin
        Where the rays start.
    rays
        (angle in degrees, distance in mm), in angle order.
    inner_mm, outer_mm
        The band's distances from the origin.

    Returns
    -------
    list[tuple[float, float]]
        The outline: along the outer edge, then back along the inner one (or through the
        origin when ``inner_mm`` is 0).

    >>> rays = visibility((0, 0), radius_mm=1000, start_deg=0, end_deg=90, step_deg=45)
    >>> [(round(x), round(y)) for x, y in fan_polygon((0, 0), rays)]
    [(1000, 0), (707, -707), (0, -1000), (0, 0)]
    >>> round(area_and_centroid(fan_polygon((0, 0), rays, inner_mm=500))[0])
    530330
    """
    if inner_mm < 0 or outer_mm <= inner_mm:
        raise PlanError("Give 0 <= inner_mm < outer_mm.")
    ox, oy = origin

    def at(a: float, r: float) -> Point:
        dx, dy = _direction(a)
        return (ox + dx * r, oy + dy * r)

    outer = [at(a, min(d, outer_mm)) for a, d in rays]
    if inner_mm == 0:
        return [*outer, (float(ox), float(oy))]
    inner = [at(a, min(d, inner_mm)) for a, d in reversed(rays)]
    return outer + inner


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


def line_gap(a: Sequence[Point], b: Sequence[Point]) -> float:
    """The least distance between two lines, each through its points in order: 0 where they meet
    or cross. Close an outline by giving its first point again at the end.

    Parameters
    ----------
    a
        One line's points.
    b
        The other line's points.

    Returns
    -------
    float
        The distance, in their units.

    Examples
    --------
    >>> line_gap([(0, 0), (100, 0)], [(0, 30), (50, 20), (100, 30)])
    20.0
    >>> line_gap([(0, 0), (100, 0)], [(50, -10), (50, 10)])
    0.0
    """
    best = inf
    for p, q in itertools.pairwise(a):
        for r, s in itertools.pairwise(b):
            if _segments_cross(p, q, r, s):
                return 0.0
            best = min(best, _to_segment(p, r, s), _to_segment(q, r, s),
                       _to_segment(r, p, q), _to_segment(s, p, q))  # fmt: skip
    return best


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n <= EPS else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _segments_cross(p: Point, q: Point, r: Point, s: Point) -> bool:
    def side(a: Point, b: Point, c: Point) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0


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
        raise PlanError("A line needs two or more points.")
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


def fillet(points: Sequence[Point], radius: float | Sequence[float], *,
           step_deg: float = 7.5) -> list[Point]:  # fmt: skip
    """A line with each corner swept round a circular arc, as a cable or a tray sweeps round a
    turn instead of meeting it at a point, like CAD's fillet.

    ``radius`` is the arc's radius at every corner, or one for each corner in order (the
    points between the first and the last). An arc's ends lie where it meets the two segments,
    ``radius × tan(turn / 2)`` back from the corner; where a segment is too short for that,
    the arc is made smaller to fit, using at most half of a segment shared with another
    corner. Arcs are drawn as points ``step_deg`` apart or closer. A straight-through corner
    and a radius of 0 keep the corner as it is.

    Parameters
    ----------
    points
        The line's points in order, two or more.
    radius
        The radius, in the points' units, for every corner or for each in turn.
    step_deg
        The largest angle between an arc's points.

    Returns
    -------
    list[tuple[float, float]]
        The swept line's points.

    Examples
    --------
    >>> swept = fillet([(0, 0), (100, 0), (100, 100)], 50)
    >>> swept[0], swept[1], swept[-2], swept[-1]
    ((0.0, 0.0), (50.0, 0.0), (100.0, 50.0), (100.0, 100.0))
    >>> {round(math.dist((50, 50), p), 6) for p in swept[1:-1]}  # on the arc round (50, 50)
    {50.0}
    """
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        raise PlanError("A line needs two or more points.")
    corners = len(pts) - 2
    radii = [float(radius)] * corners if isinstance(radius, int | float) else list(radius)
    if len(radii) != corners:
        raise PlanError(f"Give one radius, or one for each of the {corners} corners, "
                        f"not {len(radii)}.")  # fmt: skip
    if any(r < 0 for r in radii) or not step_deg > 0:
        raise PlanError("A radius can't be negative, and the step must be above 0.")
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        l1, l2 = math.dist(a, b), math.dist(b, c)
        if l1 <= EPS or l2 <= EPS or radii[i - 1] <= 0:
            out.append(b)
            continue
        u1 = ((b[0] - a[0]) / l1, (b[1] - a[1]) / l1)  # in, along the first segment
        u2 = ((c[0] - b[0]) / l2, (c[1] - b[1]) / l2)  # out, along the second
        cross = u1[0] * u2[1] - u1[1] * u2[0]
        turn = math.atan2(cross, u1[0] * u2[0] + u1[1] * u2[1])
        if abs(cross) <= EPS:
            out.append(b)  # straight on, or straight back: no arc to draw
            continue
        half = abs(math.tan(turn / 2))
        room = min(l1 if i == 1 else l1 / 2, l2 if i == len(pts) - 2 else l2 / 2)
        r = min(radii[i - 1], room / half)
        back = r * half
        p1 = (b[0] - u1[0] * back, b[1] - u1[1] * back)
        side = 1.0 if cross > 0 else -1.0  # the center lies on the inside of the turn
        cx, cy = p1[0] - u1[1] * r * side, p1[1] + u1[0] * r * side
        start = math.atan2(p1[1] - cy, p1[0] - cx)
        steps = max(1, ceil(abs(math.degrees(turn)) / step_deg))
        for k in range(steps + 1):
            t = start + turn * k / steps
            p = (cx + r * cos(t), cy + r * sin(t))
            if math.dist(out[-1], p) > EPS:
                out.append(p)
    if math.dist(out[-1], pts[-1]) > EPS:
        out.append(pts[-1])
    return [(round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in out]
