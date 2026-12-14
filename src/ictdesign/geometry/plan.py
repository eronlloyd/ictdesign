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

from collections.abc import Iterable, Sequence
from math import atan2, ceil, cos, degrees, inf, radians, sin

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import EPS

__all__ = [
    "Box", "Point", "area_and_centroid", "bounding_box", "boxes_overlap", "clip_to_box",
    "PlanError", "fan_polygon", "grow_box", "inside", "visibility",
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
        d = _direction(a)
        reach = min([radius_mm, *(_hit(origin, d, s) for s in segs)])  # type: ignore[arg-type]
        out.append((a, reach))
    return out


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
