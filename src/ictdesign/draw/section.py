"""Section views: a vertical cut drawn flat, distance across the page and elevation up it, with
rays that stop at what is in their way and dimensions that read their value off the geometry.

A ``Section`` maps section coordinates (``x`` along the cut, ``z`` up, both in mm) to the page
(y down), with an optional ``vertical_scale`` that stretches heights so a shallow rake reads.
Its shapes take section coordinates: ``profile`` draws a floor or ground line, ``ray`` a line
of sight clipped at the first obstruction it meets, ``level`` a vertical dimension whose text
is the real height between two points (whatever the vertical scale), and ``mark`` a point such
as an eye.

>>> from ictdesign.draw import Drawing
>>> s = Section(vertical_scale=2)
>>> s.page(1000, 500)
(1000.0, -1000.0)
>>> head = (1900, 1250, 2100, 1350)  # a box in the way, x0, z0, x1, z1
>>> line, hit = s.ray((3000, 1200), (0, 1400), obstacles=[head])
>>> hit.index, hit.point
(0, (2100.0, 1260.0))
>>> s.level(2100, 1200, 1260).text
'60 mm'

``clip_ray`` is the geometry on its own, for a check that needs only the answer: where a ray
from ``start`` to ``end`` first meets a segment or box, or None when nothing is in its way.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..precision import EPS, PARALLEL
from .shapes import Circle, Dim, Line, Polyline

__all__ = ["Hit", "Section", "SectionError", "clip_ray"]

Point = tuple[float, float]
Obstacle = tuple[float, float, float, float]  # a box: x0, z0, x1, z1


class SectionError(ICTDesignError):
    """A section the library cannot draw."""


@dataclass(frozen=True, slots=True)
class Hit:
    """Where a ray first meets an obstruction: the ``point`` (section mm), the ``index`` of the
    obstruction in the list given, and how far along the ray it is (``t``, 0 to 1)."""

    point: Point
    index: int
    t: float


def _segments(box: Obstacle) -> list[tuple[Point, Point]]:
    x0, z0, x1, z1 = box
    x0, x1 = min(x0, x1), max(x0, x1)
    z0, z1 = min(z0, z1), max(z0, z1)
    return [((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)), ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))]


def _cross(a: Point, b: Point, c: Point, d: Point) -> tuple[float, float] | None:
    """Where segments ab and cd meet, as (t along ab, u along cd), or None."""
    rx, rz = b[0] - a[0], b[1] - a[1]
    sx, sz = d[0] - c[0], d[1] - c[1]
    den = rx * sz - rz * sx
    if abs(den) < PARALLEL:
        return None
    qx, qz = c[0] - a[0], c[1] - a[1]
    t = (qx * sz - qz * sx) / den
    u = (qx * rz - qz * rx) / den
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
        return t, u
    return None


def clip_ray(start: Point, end: Point, obstacles: Sequence[Obstacle] = ()) -> Hit | None:
    """The first obstruction (a box ``x0, z0, x1, z1``) a ray from ``start`` to ``end`` meets,
    leaving its start (an obstruction the ray starts inside is not counted), or None."""
    best: Hit | None = None
    for i, box in enumerate(obstacles):
        x0, z0, x1, z1 = box
        inside = min(x0, x1) < start[0] < max(x0, x1) and min(z0, z1) < start[1] < max(z0, z1)
        if inside:
            continue
        for c, d in _segments(box):
            found = _cross(start, end, c, d)
            if found is None or found[0] <= EPS:
                continue
            t = found[0]
            if best is None or t < best.t:
                x = start[0] + t * (end[0] - start[0])
                z = start[1] + t * (end[1] - start[1])
                best = Hit((round(x, 3) + 0.0, round(z, 3) + 0.0), i, round(t, 6))
    return best


@dataclass(frozen=True, slots=True)
class Section:
    """A section view: section ``x`` (mm along the cut) and ``z`` (mm up) to the page, with
    ``origin`` the page point of x = 0, z = 0 and heights stretched by ``vertical_scale``."""

    vertical_scale: float = 1.0
    origin: Point = (0.0, 0.0)

    def __post_init__(self):
        if self.vertical_scale <= 0:
            raise SectionError("A section's vertical scale is above zero.")

    def page(self, x: float, z: float) -> Point:
        """The page point of a section point."""
        return (
            round(self.origin[0] + x, 3) + 0.0,
            round(self.origin[1] - z * self.vertical_scale, 3) + 0.0,
        )

    def profile(self, points: Sequence[Point], *, style: str = "", layer: str = "0") -> Polyline:
        """A floor, ground or riser line through section points."""
        return Polyline(tuple(self.page(x, z) for x, z in points), style=style, layer=layer)

    def ray(
        self,
        start: Point,
        end: Point,
        obstacles: Sequence[Obstacle] = (),
        *,
        style: str = "",
        layer: str = "0",
    ) -> tuple[Line, Hit | None]:
        """A line of sight from ``start`` toward ``end``, stopped at the first obstruction in
        its way, and where it stopped (None when it reaches ``end``)."""
        hit = clip_ray(start, end, obstacles)
        stop = hit.point if hit else end
        (x1, y1), (x2, y2) = self.page(*start), self.page(*stop)
        return Line(x1, y1, x2, y2, style=style, layer=layer), hit

    def level(
        self,
        x: float,
        z1: float,
        z2: float,
        *,
        offset: float = 0.0,
        text: str = "{:g} mm",
        layer: str = "dimensions",
        style: str = "",
    ) -> Dim:
        """A vertical dimension at ``x`` from ``z1`` to ``z2``, its text the real height
        between them (``text`` formats it), drawn ``offset`` to the right."""
        (px, p1), (_, p2) = self.page(x, z1), self.page(x, z2)
        value = round(abs(z2 - z1), 1) + 0.0
        return Dim(
            px, p1, px, p2, text.format(value), offset, vertical=True, layer=layer, style=style
        )

    def mark(
        self, x: float, z: float, r: float = 40.0, *, style: str = "", layer: str = "0"
    ) -> Circle:
        """A point marked as a small circle of page radius ``r``."""
        cx, cy = self.page(x, z)
        return Circle(cx, cy, r, style=style, layer=layer)
