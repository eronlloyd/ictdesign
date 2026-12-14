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

from collections.abc import Iterable, Sequence

from .._compat import keywords
from ..precision import EPS

__all__ = [
    "Box", "Point", "area_and_centroid", "bounding_box", "boxes_overlap", "clip_to_box",
    "grow_box", "inside",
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
