"""Fans and their bands drawn on a plan: a camera's field of view split into the zones of
distance it serves a task in, or a display's viewing area, cut short behind walls, translucent
so overlapping fans still read.

The geometry is ``geometry.plan.visibility`` (the fan of rays, stopped by occluders) and
``geometry.plan.fan_polygon`` (the region between two distances). ``fan_bands`` draws one
polygon a band, nearest first, each with its own named ``Style``:

>>> from ictdesign.geometry.plan import visibility
>>> rays = visibility((0, 0), radius_mm=20000, start_deg=-45, end_deg=45, step_deg=5)
>>> shapes, styles = fan_bands((0, 0), rays, [(4000, "Identify", "#b2182b"),
...                                          (8000, "Recognize", "#ef8a62")])
>>> [(s.title, s.style, s.layer) for s in shapes]
[('Identify', 'fan-identify', 'coverage'), ('Recognize', 'fan-recognize', 'coverage')]
>>> styles["fan-identify"].opacity
0.35

Fill opacity is drawn in SVG and PDF, and in DXF as a solid hatch with that transparency.

``sectors`` draws a plain sector, with nothing in its way: a display's viewing cone, a
speaker's coverage in plan or in section, a whole circle of coverage. Each band is an annular
sector (from the band before it out to its own distance), translucent, and the angle is
labeled at the middle of the outer edge:

>>> shapes, styles = sectors((0, 0), 60, 120, [(3000, "Coverage", "#1f5fa8")])
>>> [type(s).__name__ for s in shapes], shapes[1].text
(['Polygon', 'Text'], '60°')
>>> ring = sector_points((0, 0), 1000, 0, 360, inner_mm=500)
>>> len(ring) > 100, max(abs(x) for x, _ in ring)
(True, 1000.0)
"""

from collections.abc import Sequence
from math import cos, radians, sin

from ..errors import ICTDesignError
from ..geometry.plan import Point, fan_polygon
from .shapes import Polygon, Style, Text

__all__ = ["SectorError", "fan_bands", "sector_points", "sectors"]


class SectorError(ICTDesignError, ValueError):
    """A sector the library cannot draw."""


def _slug(name: str) -> str:
    return "-".join("".join(c if c.isalnum() else " " for c in name.lower()).split())


def fan_bands(
    origin: Point,
    rays: Sequence[tuple[float, float]],
    bands: Sequence[tuple[float, str, str]],
    *,
    start_mm: float = 0.0,
    opacity: float = 0.35,
    layer: str = "coverage",
    prefix: str = "fan",
) -> tuple[list[Polygon], dict[str, Style]]:
    """The bands of a fan as polygons, and the styles they name.

    Parameters
    ----------
    origin
        Where the fan's rays start.
    rays
        (angle in degrees, distance in mm) from ``geometry.plan.visibility``.
    bands
        (outer distance in mm, name, color) for each band, nearest first: each band runs from
        the one before's outer distance (``start_mm`` for the first) to its own.
    start_mm
        Where the first band starts.
    opacity
        The fill opacity of every band.
    layer
        The layer the bands are on.
    prefix
        The start of each band's style name (``fan-identify``), so two fans can style their
        bands apart.

    Returns
    -------
    tuple[list[Polygon], dict[str, Style]]
        One polygon a band, titled with its name, and a style for each.
    """
    shapes: list[Polygon] = []
    styles: dict[str, Style] = {}
    inner = start_mm
    for outer, name, color in bands:
        style = f"{prefix}-{_slug(name)}"
        styles[style] = Style(fill=color, stroke=color, width=None, opacity=opacity, layer=layer)
        pts = tuple(fan_polygon(origin, rays, inner_mm=inner, outer_mm=outer))
        shapes.append(Polygon(pts, layer=layer, style=style, title=name))
        inner = outer
    return shapes, styles


def sector_points(center: Point, radius_mm: float, start_deg: float, end_deg: float, *,
                  inner_mm: float = 0.0, step_deg: float = 2.0) -> tuple[Point, ...]:  # fmt: skip
    """The outline of a sector: from ``start_deg`` to ``end_deg`` (counter-clockwise on the
    page from east) out to ``radius_mm``, and back along ``inner_mm`` for an annular sector, or
    through the center when ``inner_mm`` is 0. A sweep of 360° is a whole circle (a ring with
    ``inner_mm``).

    Parameters
    ----------
    center
        The apex.
    radius_mm
        The outer radius.
    start_deg, end_deg
        The edges; the sector runs counter-clockwise from ``start_deg``.
    inner_mm
        The inner radius of an annular sector.
    step_deg
        The largest angle between two points of an arc.

    Returns
    -------
    tuple[Point, ...]
        The outline, closed by the polygon.
    """
    if radius_mm <= 0 or not 0 <= inner_mm < radius_mm:
        raise SectorError(f"A sector needs 0 <= inner ({inner_mm:g}) < radius ({radius_mm:g}).")
    sweep = (end_deg - start_deg) % 360 or 360.0
    n = max(2, int(-(-sweep // step_deg)))
    cx, cy = center

    def arc(r: float) -> list[Point]:
        return [(round(cx + r * cos(radians(start_deg + sweep * i / n)), 3) + 0.0,
                 round(cy - r * sin(radians(start_deg + sweep * i / n)), 3) + 0.0)
                for i in range(n + 1)]  # fmt: skip

    outer = arc(radius_mm)
    if inner_mm > 0:
        return tuple(outer + arc(inner_mm)[::-1])
    if sweep >= 360:
        return tuple(outer[:-1])
    return ((float(cx), float(cy)), *outer)


def sectors(center: Point, start_deg: float, end_deg: float,
            bands: Sequence[tuple[float, str, str]], *, start_mm: float = 0.0,
            opacity: float = 0.25, layer: str = "coverage", prefix: str = "sector",
            label: bool = True, text_mm: float | None = None,
            step_deg: float = 2.0) -> tuple[list, dict[str, Style]]:  # fmt: skip
    """A sector in bands of distance, each an annular sector, translucent, with its angle
    labeled.

    Parameters
    ----------
    center
        The apex: a display's image, a speaker, a camera.
    start_deg, end_deg
        The edges, counter-clockwise on the page from east.
    bands
        (outer distance in mm, name, color) for each band, nearest first.
    start_mm
        Where the first band starts (0 for a sector from its apex).
    opacity
        The fill opacity of every band.
    layer
        The layer.
    prefix
        The start of each band's style name.
    label
        Label the angle (``60°``) at the middle of the outer edge.
    text_mm
        The label's size; a twentieth of the outer radius when None.
    step_deg
        The largest angle between two points of an arc.

    Returns
    -------
    tuple[list, dict[str, Style]]
        A polygon a band, titled with its name, then the label; and a style for each band.
    """
    if not bands:
        raise SectorError("A sector needs at least one band.")
    shapes: list = []
    styles: dict[str, Style] = {}
    inner = start_mm
    for outer, name, color in bands:
        if outer <= inner:
            raise SectorError(f"Band {name!r} ends at {outer:g} mm, inside {inner:g} mm.")
        style = f"{prefix}-{_slug(name)}"
        styles[style] = Style(fill=color, stroke=color, width=None, opacity=opacity, layer=layer)
        pts = sector_points(center, outer, start_deg, end_deg, inner_mm=inner, step_deg=step_deg)
        shapes.append(Polygon(pts, layer=layer, style=style, title=name))
        inner = outer
    sweep = (end_deg - start_deg) % 360 or 360.0
    if label and sweep < 360:
        far = bands[-1][0]
        size = text_mm if text_mm is not None else far / 20
        mid = radians(start_deg + sweep / 2)
        r = far + size
        shapes.append(Text(round(center[0] + r * cos(mid), 3) + 0.0,
                           round(center[1] - r * sin(mid), 3) + 0.0, f"{sweep:g}°", size,
                           layer=layer))  # fmt: skip
    return shapes, styles
