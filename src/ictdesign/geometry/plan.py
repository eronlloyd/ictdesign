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
"""

from collections.abc import Iterable

from ..precision import EPS

__all__ = ["Box", "Point", "bounding_box", "boxes_overlap", "grow_box", "inside"]

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1


def bounding_box(points: Iterable[Point]) -> Box:
    """The smallest box that holds ``points``."""
    pts = list(points)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def boxes_overlap(a: Box, b: Box, tol: float = 1e-6) -> bool:
    """Whether two boxes share some area: boxes that only touch, or overlap by no more than
    ``tol`` (mm), don't."""
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def grow_box(b: Box, d: float) -> Box:
    """A box grown by ``d`` (mm) on every side, or shrunk where ``d`` is negative."""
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
