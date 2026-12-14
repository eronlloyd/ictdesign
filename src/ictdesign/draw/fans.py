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

Fill opacity is drawn in SVG and PDF; DXF fills stay opaque (#419), so a CAD user sees the
bands by their outlines.
"""

from collections.abc import Sequence

from ..geometry.plan import Point, fan_polygon
from .shapes import Polygon, Style

__all__ = ["fan_bands"]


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
