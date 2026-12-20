"""Elevations: a wall or a door drawn flat, x along it and z up from the finished floor, with
what is mounted on it at its height, heights dimensioned from the floor, and bands of height
shaded (a reach range, an accessible hardware band).

An elevation is a ``draw.section.Section`` with no vertical stretch, so the same coordinates
serve a section view and an elevation, and the A/V wall elevations and the security door
elevations share one view with two symbol sets. ``wall`` draws the floor, the ceiling and the
wall's ends; ``mounted`` an item by its center height; ``height`` dimensions a height from the
floor; ``band`` shades a range of heights with its name:

>>> from ictdesign.draw.section import Section
>>> e = Section()
>>> shapes = wall(e, 4000, 2700)
>>> [type(s).__name__ for s in shapes]
['Line', 'Line', 'Line', 'Line', 'Dim']
>>> box, label = mounted(e, 1000, 1220, 300, 200, "CP-1")
>>> box.y, box.h
(-1320.0, 200)
>>> height(e, 1150, 1320).text
'1320 mm AFF'
>>> b = band(e, 0, 4000, 380, 1220, "Forward reach")
>>> b[0].title, b[1].text
('Forward reach', 'Forward reach\\n380 to 1220 mm')
"""

from .drawing import INK
from .section import Section
from .shapes import Dim, Line, Polygon, Rect, Style, Text

__all__ = ["BAND", "band", "height", "mounted", "wall"]

#: The look of a band of height: a light translucent fill.
BAND = Style(fill="#2e7d32", stroke="#2e7d32", opacity=0.12, dash=True)


def wall(e: Section, length_mm: float, height_mm: float, *, layer: str = "spaces",
         dimension: bool = True) -> list:  # fmt: skip
    """The floor and the ceiling ``height_mm`` above it, ``length_mm`` long, closed at both
    ends, and (``dimension``) the floor-to-ceiling height dimensioned at the start.

    Parameters
    ----------
    e
        The elevation's coordinates.
    length_mm
        The wall's length.
    height_mm
        Floor to ceiling.
    layer
        The layer of the lines.
    dimension
        Whether to dimension the height.

    Returns
    -------
    list
        The shapes.
    """
    (x0, fy), (x1, _) = e.page(0, 0), e.page(length_mm, 0)
    _, cy = e.page(0, height_mm)
    w = max(length_mm, height_mm) / 400
    out: list = [
        Line(x0, fy, x1, fy, stroke=INK, width=w * 2, layer=layer),
        Line(x0, cy, x1, cy, stroke=INK, width=w, layer=layer),
        Line(x0, fy, x0, cy, stroke=INK, width=w, layer=layer),
        Line(x1, fy, x1, cy, stroke=INK, width=w, layer=layer),
    ]
    if dimension:
        out.append(e.level(0, 0, height_mm, offset=-height_mm / 6))
    return out


def mounted(e: Section, x_mm: float, z_mm: float, w_mm: float, h_mm: float, label: str = "",
            *, style: str = "", layer: str = "0", dash: bool | None = None,
            text_mm: float | None = None) -> tuple[Rect, Text | None]:  # fmt: skip
    """An item ``w_mm`` wide and ``h_mm`` high centered on (``x_mm``, ``z_mm``), with its
    ``label`` in it.

    Parameters
    ----------
    e
        The elevation's coordinates.
    x_mm, z_mm
        The item's center, along the wall and above the floor.
    w_mm, h_mm
        Its size.
    label
        Text in it; none when empty.
    style, layer, dash
        Its look and layer.
    text_mm
        The label's size; a third of the item's smaller side when None.

    Returns
    -------
    tuple[Rect, Text | None]
        The item and its label.
    """
    x, y = e.page(x_mm - w_mm / 2, z_mm + h_mm / 2)
    box = Rect(x, y, w_mm, h_mm, style=style, layer=layer, dash=dash, title=label)
    if not label:
        return box, None
    cx, cy = e.page(x_mm, z_mm)
    size = text_mm if text_mm is not None else min(w_mm, h_mm) / 3
    return box, Text(cx, cy, label, size, color=INK, layer=layer)


def height(e: Section, x_mm: float, z_mm: float, *, offset: float = 250.0,
           text: str = "{:g} mm AFF") -> Dim:  # fmt: skip
    """``z_mm`` dimensioned from the finished floor at ``x_mm``, its text the height
    (``text`` formats it; AFF: above finished floor).

    Parameters
    ----------
    e
        The elevation's coordinates.
    x_mm
        Where along the wall.
    z_mm
        The height.
    offset
        How far to the right the dimension line is drawn (negative: to the left).
    text
        The format of its text.

    Returns
    -------
    Dim
        The dimension.
    """
    return e.level(x_mm, 0, z_mm, offset=offset, text=text)


def band(e: Section, x0_mm: float, x1_mm: float, low_mm: float, high_mm: float, name: str, *,
         style: str = "band", layer: str = "dimensions",
         text_mm: float | None = None) -> list:  # fmt: skip
    """A range of heights shaded from ``x0_mm`` to ``x1_mm``, titled ``name``, with its name
    and range written at its start.

    Parameters
    ----------
    e
        The elevation's coordinates.
    x0_mm, x1_mm
        Where along the wall it runs.
    low_mm, high_mm
        The heights it spans.
    name
        What it is.
    style
        The style of the band; give the drawing ``BAND`` under this name, or a look of its own.
    layer
        The layer.
    text_mm
        The label's size; a sixth of the band's height when None.

    Returns
    -------
    list
        The band and its label.
    """
    pts = (e.page(x0_mm, low_mm), e.page(x1_mm, low_mm), e.page(x1_mm, high_mm),
           e.page(x0_mm, high_mm))  # fmt: skip
    size = text_mm if text_mm is not None else (high_mm - low_mm) / 6
    x, y = e.page(x0_mm + size / 2, high_mm - size / 2)
    label = Text(x, y, f"{name}\n{low_mm:g} to {high_mm:g} mm", size, color="#2e7d32",
                 anchor="start", valign="top", layer=layer)  # fmt: skip
    return [Polygon(pts, style=style, layer=layer, title=name), label]
