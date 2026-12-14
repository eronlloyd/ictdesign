"""Symbols: a shape drawn as a stack of layers, as QGIS draws a feature with a symbol.

A ``Style`` with a ``symbol`` draws each shape in that style as its layers, bottom to top,
instead of as one fill and stroke: a tray as a wide dark casing, a pale band and a dash-dot
centerline; a room as a fill, an inner stroke and an outline. Each layer is drawn from the
shape's own geometry, moved sideways by its ``offset``:

* ``SimpleLine``: a stroke along a line, or round a closed shape's outline, with its color,
  width and dashes (a ``pattern`` of lengths, or a named ``linetype``);
* ``SimpleFill``: a closed shape's inside, with its color and opacity, and a stroke of its own
  if it has one.

>>> from ictdesign.draw import Drawing, Polyline, Style
>>> from ictdesign.draw.lower import lower
>>> tray = (SimpleLine("#6b5a17", 4.2), SimpleLine("#f3d36b", 3.4),
...         SimpleLine("#6b5a17", 0.25, pattern=(3, 1, 0.5, 1)))
>>> d = Drawing(styles={"tray": Style(symbol=tray)})
>>> d = d.add(Polyline(((0, 0), (40, 0)), style="tray"))
>>> [(op.stroke, op.width, op.dash) for op in lower(d)[0].items]
[('#6b5a17', 4.2, ()), ('#f3d36b', 3.4, ()), ('#6b5a17', 0.25, (3, 1, 0.5, 1))]

Every output draws them: SVG, PDF and PNG from the lowering pass, DXF as one entity per layer
(a polyline of the layer's width and color, a solid hatch for a fill), with a ``pattern`` as
a line type of its own. A symbol replaces the shape's fill and stroke; the shape's hatch, an
arrowhead and its meta and title stay. Text, dimensions, rings and earth don't take symbols.
Later steps of #540 add marker, hash and arrow lines, pattern fills and geometry generators
as more layer kinds.
"""

import functools
import math
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..geometry.plan import offset_curve
from .drawing import arc_points, curve_points, rect_points
from .shapes import Arc, Circle, Curve, Line, Polygon, Polyline, Rect, Style

__all__ = ["SimpleFill", "SimpleLine", "SymbolError", "layer_style", "scale_symbol",
           "shape_points", "symbol_parts"]  # fmt: skip


class SymbolError(ICTDesignError):
    """A symbol layer that can't draw the shape it was given, or a value it can't use."""


def _check_pattern(pattern: tuple[float, ...]) -> None:
    if pattern and (len(pattern) % 2 or any(v < 0 for v in pattern) or not any(pattern)):
        raise SymbolError(f"A dash pattern is pairs of dash and gap lengths, none negative and "
                          f"not all zero, not {pattern!r}.")  # fmt: skip


def _check_opacity(opacity: float | None) -> None:
    if opacity is not None and not 0 <= opacity <= 1:
        raise SymbolError(f"Opacity is from 0 to 1, not {opacity!r}.")


@dataclass(frozen=True, slots=True)
class SimpleLine:
    """A stroke along a line, or round a closed shape's outline.

    ``stroke`` is its color and ``width`` its width in drawing units (None takes the
    drawing's line width). ``pattern`` gives its dashes as lengths in drawing units, a dash
    then a gap, repeated (``(6, 2, 1, 2)`` is a dash-dot); ``linetype`` names one of
    ``draw.linetypes()`` instead, scaled by the width as ``Style.linetype`` is. ``offset``
    moves it sideways: to the left of a line's direction, outward from a closed outline, with
    a negative value the other way (``geometry.plan.offset_curve``).
    """

    stroke: str = "#0b0b0b"
    width: float | None = None
    pattern: tuple[float, ...] = ()
    linetype: str = ""
    offset: float = 0.0

    def __post_init__(self):
        _check_pattern(self.pattern)
        if self.width is not None and self.width < 0:
            raise SymbolError(f"A line's width can't be negative, not {self.width!r}.")


@dataclass(frozen=True, slots=True)
class SimpleFill:
    """A closed shape's inside, in ``fill`` at ``opacity`` (0 to 1), with a ``stroke`` round it
    of ``width`` (None takes the drawing's line width) if one is given. ``offset`` grows it
    outward, or shrinks it with a negative value, before it is drawn.
    """

    fill: str | None = "#e2e8f0"
    stroke: str | None = None
    width: float | None = None
    offset: float = 0.0
    opacity: float | None = None

    def __post_init__(self):
        _check_opacity(self.opacity)


SymbolLayer = SimpleLine | SimpleFill
SAME = None  # a part drawn on the shape's own geometry, unmoved


Points = list[tuple[float, float]]


def symbol_parts(symbol: tuple, points: Points, closed: bool,
                 kind: str = "shape") -> list[tuple[SymbolLayer, Points | None]]:  # fmt: skip
    """What each layer of a symbol draws for one shape: the layer, and the points it is drawn
    on, or None for the shape's own geometry where the layer doesn't move it (so a circle
    stays a circle in the outputs that have one).

    Parameters
    ----------
    symbol
        The symbol's layers, bottom to top.
    points
        The shape's points: a line's in order, or a closed shape's outline.
    closed
        Whether the shape is closed.
    kind
        The shape's kind, for errors.

    Returns
    -------
    list[tuple[SimpleLine | SimpleFill, list[tuple[float, float]] | None]]
        Each layer with the points it draws.

    Raises
    ------
    SymbolError
        If a fill layer is given a line, or a layer isn't a symbol layer.
    """
    out: list = []
    for layer in symbol:
        if not isinstance(layer, SimpleLine | SimpleFill):
            raise SymbolError(f"A symbol is made of symbol layers (SimpleLine, SimpleFill), not "
                              f"{type(layer).__name__}.")  # fmt: skip
        if isinstance(layer, SimpleFill) and not closed:
            raise SymbolError(f"A SimpleFill can't fill a {kind}, which is open; draw it with "
                              "SimpleLine layers, or close it as a Polygon.")  # fmt: skip
        if layer.offset and not math.isclose(layer.offset, 0.0):
            out.append((layer, offset_curve(points, layer.offset, closed=closed)))
        else:
            out.append((layer, SAME))
    return out


def shape_points(it) -> list[tuple[float, float]]:
    """The points a symbol layer is drawn on for a shape: a line's in order (curves and arcs
    as many short steps), or a closed shape's outline (a circle as 72 corners, a rounded
    rectangle with its corners rounded).

    Parameters
    ----------
    it
        A ``Rect``, ``Circle``, ``Polygon``, ``Polyline``, ``Curve``, ``Arc`` or ``Line``.

    Returns
    -------
    list[tuple[float, float]]
        The points.

    Raises
    ------
    SymbolError
        For any other kind of shape.
    """
    if isinstance(it, Rect):
        return rect_points(it)
    if isinstance(it, Circle):
        return [(it.cx + it.r * math.cos(math.radians(a)), it.cy - it.r * math.sin(math.radians(a)))
                for a in range(0, 360, 5)]  # fmt: skip
    if isinstance(it, Polygon | Polyline):
        return [(float(x), float(y)) for x, y in it.points]
    if isinstance(it, Line):
        return [(float(it.x1), float(it.y1)), (float(it.x2), float(it.y2))]
    if isinstance(it, Curve):
        return curve_points(it.points)
    if isinstance(it, Arc):
        return arc_points(it)
    raise SymbolError(f"A {type(it).__name__} doesn't take a symbol.")


def scale_symbol(symbol: tuple, k: float) -> tuple:
    """A symbol drawn ``k`` times the size: its widths, dash patterns and offsets scaled, as a
    view at a scale on a sheet draws it.

    Parameters
    ----------
    symbol
        The symbol's layers.
    k
        The scale factor.

    Returns
    -------
    tuple
        The scaled layers.

    Examples
    --------
    >>> scale_symbol((SimpleLine("#000", 4.0, pattern=(3, 1), offset=2.0),), 0.5)
    (SimpleLine(stroke='#000', width=2.0, pattern=(1.5, 0.5), linetype='', offset=1.0),)
    """
    from dataclasses import replace

    out = []
    for layer in symbol:
        kw: dict = {"offset": layer.offset * k}
        if layer.width is not None:
            kw["width"] = layer.width * k
        if isinstance(layer, SimpleLine) and layer.pattern:
            kw["pattern"] = tuple(v * k for v in layer.pattern)
        out.append(replace(layer, **kw))
    return tuple(out)


@functools.lru_cache(maxsize=1024)
def layer_style(layer: SymbolLayer) -> Style:
    """A symbol layer as the ``Style`` of the one path it draws, for the outputs.

    Parameters
    ----------
    layer
        A symbol layer.

    Returns
    -------
    Style
        Its look: fill, opacity, stroke, width and dashes.

    Examples
    --------
    >>> layer_style(SimpleLine("#c53030", 0.5, pattern=(4, 1)))
    Style(fill=None, stroke='#c53030', width=0.5, dash=None, color=None, hatch=None, \
cad_color=None, opacity=None, layer=None, linetype=None, visible=None, animation=None, \
pattern=(4, 1), symbol=None)
    """
    if isinstance(layer, SimpleFill):
        return Style(fill=layer.fill, stroke=layer.stroke, width=layer.width,
                     opacity=layer.opacity)  # fmt: skip
    return Style(stroke=layer.stroke, width=layer.width, pattern=layer.pattern or None,
                 linetype=layer.linetype or None)  # fmt: skip
