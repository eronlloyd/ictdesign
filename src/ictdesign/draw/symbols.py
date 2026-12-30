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

Lines take more kinds of layer, drawn along them (round a closed shape's outline too):

* ``MarkerLine``: a marker (``markers()``: a circle, square, diamond, triangle, chevron,
  cross, bar) at an interval, on each vertex, at the first or last point or at the middle,
  turned to the line's direction: direction chevrons along a cable route, a dot on every bend;
* ``HashLine``: short strokes across the line at an interval or on each vertex, both sides or
  one: the rungs of a ladder rack, the ticks of a fence or a wall;
* ``ArrowLine``: the line drawn as a filled arrow of its own width, with a head at its end.

Closed shapes take more kinds of fill, drawn inside them:

* ``LinePatternFill``: parallel lines at a spacing and angle, cut at the outline (two at right
  angles make a crosshatch);
* ``PointPatternFill``: markers on a grid, staggered or not, whole markers only;
* ``GradientFill``: one color to another across the shape, in even bands;
* ``ShapeburstFill``: one color at the outline to another inside, in bands that follow it;
* ``CrossOut``: an X across it.

Fill layers draw nothing on an open line, so one symbol can serve lines and areas alike.

A ``Generator`` layer makes new geometry from the shape (an offset clearance zone, the
centroid, the vertices, points along it, its hull or envelope, a stretch of it) and draws it
with a symbol of its own, as a QGIS geometry generator does; ``SimpleMarker`` draws a marker
on each point a generator makes.

Every output draws them: SVG, PDF and PNG from the lowering pass, DXF as one entity per layer
(a polyline of the layer's width and color, a solid hatch for a fill), with a ``pattern`` as
a line type of its own. A symbol replaces the shape's fill and stroke; the shape's hatch, an
arrowhead and its meta and title stay. Text, dimensions, rings and earth don't take symbols.

"""

from __future__ import annotations

import functools
import itertools
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..geometry.plan import (
    clip_to_box,
    inside,
    line_length,
    line_substring,
    offset_curve,
    point_along,
    signed_area,
)
from ..precision import round_down, round_up
from .drawing import arc_points, curve_points, rect_points
from .shapes import Arc, Circle, Curve, Line, Polygon, Polyline, Rect, Style

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from . import Drawing


__all__ = ["GENERATORS", "ArrowLine", "CrossOut", "DropShadow", "Generator", "GradientFill",
           "HashLine", "LinePatternFill", "MarkerLine", "OuterGlow", "Pieces", "PointPatternFill",
           "ShapeburstFill", "SimpleFill", "SimpleLine", "SimpleMarker", "SymbolError",
           "layer_style", "marker_outline", "markers", "scale_symbol", "shape_points",
           "symbol_levels", "symbol_parts"]  # fmt: skip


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


@dataclass(frozen=True, slots=True)
class CrossOut:
    """An X across a closed shape: the two diagonals of its bounding box, in ``stroke`` of
    ``width``, dashed by ``pattern`` if given, as a drawing marks equipment to be removed.
    Like a fill, it draws nothing on an open line.
    """

    stroke: str = "#0b0b0b"
    width: float | None = None
    pattern: tuple[float, ...] = ()

    def __post_init__(self):
        _check_pattern(self.pattern)


def _cross(points: Points) -> Pieces:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    return Pieces(((((x0, y0), (x1, y1)), False), (((x0, y1), (x1, y0)), False)))


def _check_positive(value: float, what: str) -> None:
    if not value > 0:
        raise SymbolError(f"A fill's {what} must be above zero, not {value!r}.")


def _check_steps(steps: int) -> None:
    if not isinstance(steps, int) or steps < 1:
        raise SymbolError(f"A fill's steps is a whole number, 1 or more, not {steps!r}.")


@dataclass(frozen=True, slots=True)
class LinePatternFill:
    """A closed shape filled with parallel lines ``spacing`` apart, turned ``angle`` degrees
    counterclockwise as seen (0 runs across the page, 45 rises to the right, as a CAD hatch's
    angle does), in ``stroke`` of ``width``. The lines are laid from the drawing's origin, moved
    ``shift`` across them, so neighboring areas line up; they stop at the outline, holes and
    notches included.
    """

    stroke: str = "#0b0b0b"
    width: float | None = None
    spacing: float = 2.0
    angle: float = 45.0
    shift: float = 0.0

    def __post_init__(self):
        _check_positive(self.spacing, "spacing")


@dataclass(frozen=True, slots=True)
class PointPatternFill:
    """A closed shape filled with markers (``markers()``) ``size`` across on a grid, ``spacing``
    apart across and ``spacing_y`` down (None: the same), every other row moved half a step
    when ``stagger``, each turned ``angle`` degrees as drawn. The grid is laid from the
    drawing's origin, so neighboring areas line up; a marker is drawn where it lies wholly
    inside the shape.
    """

    marker: str = "circle"
    size: float = 0.6
    fill: str | None = "#0b0b0b"
    stroke: str | None = None
    width: float | None = None
    spacing: float = 3.0
    spacing_y: float | None = None
    stagger: bool = False
    angle: float = 0.0

    def __post_init__(self):
        if self.marker not in _UNIT_MARKERS:
            raise SymbolError(f"A marker is one of {', '.join(_UNIT_MARKERS)}, "
                              f"not {self.marker!r}.")  # fmt: skip
        _check_positive(self.spacing, "spacing")
        if self.spacing_y is not None:
            _check_positive(self.spacing_y, "spacing_y")


@dataclass(frozen=True, slots=True)
class GradientFill:
    """A closed shape filled from ``start`` to ``end`` color along ``angle`` degrees
    counterclockwise as seen (0: left to right, 90: bottom to top), in ``steps`` bands of
    even color, at ``opacity``. Bands, not a native gradient, so every output (DXF too)
    draws the same thing.
    """

    start: str = "#ffffff"
    end: str = "#4a5568"
    angle: float = 0.0
    steps: int = 16
    opacity: float | None = None

    def __post_init__(self):
        _check_steps(self.steps)
        _check_opacity(self.opacity)


@dataclass(frozen=True, slots=True)
class ShapeburstFill:
    """A closed shape filled from ``start`` color at its outline to ``end`` color inside, as
    QGIS's shapeburst fill is: ``steps`` bands, each its outline moved in by an even share of
    ``distance`` (None: as far as the shape goes, to its middle), at ``opacity``. Inside
    ``distance`` it is ``end``. Best on simple shapes (rooms, racks, zones): a deep notch in a
    concave one can fold the inner bands.
    """

    start: str = "#4a5568"
    end: str = "#ffffff"
    distance: float | None = None
    steps: int = 12
    opacity: float | None = None

    def __post_init__(self):
        _check_steps(self.steps)
        _check_opacity(self.opacity)
        if self.distance is not None:
            _check_positive(self.distance, "distance")


def _turn(points, deg: float):
    """Points turned ``deg`` counterclockwise as seen about the origin (y runs down)."""
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return [(x * c + y * s, -x * s + y * c) for x, y in points]


def _rounded(points) -> tuple[tuple[float, float], ...]:
    return tuple((round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in points)


def _crossings(poly, y: float) -> list[float]:
    """Where the horizontal line at ``y`` crosses a closed outline, in order (even-odd)."""
    xs = []
    for (x1, y1), (x2, y2) in itertools.pairwise([*poly, poly[0]]):
        if (y1 <= y < y2) or (y2 <= y < y1):
            xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    return sorted(xs)


def _line_pattern(layer: LinePatternFill, points: Points) -> Pieces:
    flat = _turn(points, -layer.angle)  # the lines run along x here
    ys = [y for _, y in flat]
    k0 = round_up((min(ys) - layer.shift) / layer.spacing)
    k1 = round_down((max(ys) - layer.shift) / layer.spacing)
    runs = []
    for k in range(k0, k1 + 1):
        y = layer.shift + k * layer.spacing
        xs = _crossings(flat, y)
        for a, b in zip(xs[::2], xs[1::2], strict=False):
            if b - a > 1e-9:
                runs.append((_rounded(_turn([(a, y), (b, y)], layer.angle)), False))
    return Pieces(tuple(runs))


def _point_pattern(layer: PointPatternFill, points: Points) -> Pieces:
    dx, dy = layer.spacing, layer.spacing_y or layer.spacing
    xs, ys = [x for x, _ in points], [y for _, y in points]
    runs = []
    for j in range(math.floor(min(ys) / dy), math.ceil(max(ys) / dy) + 1):
        x_shift = dx / 2 if layer.stagger and j % 2 else 0.0
        i0 = math.floor((min(xs) - x_shift) / dx)
        for i in range(i0, math.ceil((max(xs) - x_shift) / dx) + 1):
            x, y = i * dx + x_shift, j * dy
            if not inside((x, y), points):
                continue
            pts, closed = marker_outline(layer.marker, x, y, layer.size, layer.angle)
            if all(inside(p, points) for p in pts):  # whole markers only, none over the edge
                runs.append((tuple(pts), closed))
    return Pieces(tuple(runs))


def _bands_color(start: str, end: str, steps: int) -> list[str]:
    from .styles import ramp  # styles imports this module

    return [ramp((start, end), i / (steps - 1) if steps > 1 else 0.0) for i in range(steps)]


def _gradient(layer: GradientFill, points: Points) -> list:
    flat = _turn(points, -layer.angle)  # the gradient runs along +x here
    xs, ys = [x for x, _ in flat], [y for _, y in flat]
    x0, x1 = min(xs), max(xs)
    w = (x1 - x0) / layer.steps
    out = []
    for i, color in enumerate(_bands_color(layer.start, layer.end, layer.steps)):
        # each band reaches into the next, which covers it, so no seam shows between them
        hi = x1 if i == layer.steps - 1 else x0 + (i + 1.5) * w
        band = clip_to_box(flat, (x0 + i * w, min(ys), hi, max(ys)))
        if len(band) >= 3:
            out.append(
                (SimpleFill(color, opacity=layer.opacity), list(_rounded(_turn(band, layer.angle))))
            )
    return out


def _burst_depth(points: Points) -> float:
    """How far in an outline can move before it turns inside out (its middle)."""
    area = abs(signed_area(points))
    perimeter = line_length([*points, points[0]])
    lo, hi = 0.0, 2 * area / perimeter if perimeter else 0.0  # the inradius is at most 2A/P
    sign = math.copysign(1.0, signed_area(points))
    for _ in range(40):
        mid = (lo + hi) / 2
        inner = offset_curve(points, -mid, closed=True)
        a = signed_area(inner)
        if a * sign > 0 and abs(a) < area:
            lo = mid
        else:
            hi = mid
    return round(lo, 6)  # to a millionth, so a 10 wide room reaches 5 in, not 4.99999997


def _shapeburst(layer: ShapeburstFill, points: Points) -> list:
    depth = _burst_depth(points)
    reach = depth if layer.distance is None else min(layer.distance, depth)
    out = []
    sign = signed_area(points)
    for i, color in enumerate(_bands_color(layer.start, layer.end, layer.steps)):
        d = reach * i / layer.steps
        ring = points if i == 0 else offset_curve(points, -d, closed=True)
        if i and signed_area(ring) * sign <= 0:
            break
        out.append((SimpleFill(color, opacity=layer.opacity), list(_rounded(ring))))
    return out


# Markers, each an outline in a unit square about the origin, pointing right (0 degrees);
# "open" ones (a cross, a bar) are strokes, not filled.
_UNIT_MARKERS: dict[str, tuple[tuple[tuple[float, float], ...], bool]] = {
    "circle": (
        tuple(
            (0.5 * math.cos(math.radians(a)), 0.5 * math.sin(math.radians(a)))
            for a in range(0, 360, 15)
        ),
        True,
    ),  # fmt: skip
    "square": (((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)), True),
    "diamond": (((0.0, -0.5), (0.5, 0.0), (0.0, 0.5), (-0.5, 0.0)), True),
    "triangle": (((0.5, 0.0), (-0.5, -0.5), (-0.5, 0.5)), True),
    "chevron": (((0.5, 0.0), (-0.5, -0.5), (-0.2, 0.0), (-0.5, 0.5)), True),
    "cross": (((-0.5, -0.5), (0.5, 0.5), (0.0, 0.0), (-0.5, 0.5), (0.5, -0.5)), False),
    "bar": (((0.0, -0.5), (0.0, 0.5)), False),
}
_MARKER_FILLED = {name: closed for name, (_, closed) in _UNIT_MARKERS.items()}
PLACEMENTS = ("interval", "vertices", "first", "last", "center")


def markers() -> tuple[str, ...]:
    """The names of the markers a ``MarkerLine`` can draw.

    Returns
    -------
    tuple[str, ...]
        The names.

    Examples
    --------
    >>> markers()
    ('circle', 'square', 'diamond', 'triangle', 'chevron', 'cross', 'bar')
    """
    return tuple(_UNIT_MARKERS)


def marker_outline(name: str, x: float, y: float, size: float,
                   angle: float = 0.0) -> tuple[list[tuple[float, float]], bool]:  # fmt: skip
    """A marker's outline, ``size`` across, centered on (``x``, ``y``) and turned ``angle``
    degrees as drawn (90 points it down the page), and whether it is a closed, filled shape.

    Parameters
    ----------
    name
        One of ``markers()``.
    x, y
        Its center.
    size
        Its size across, in drawing units.
    angle
        Its direction, degrees as drawn.

    Returns
    -------
    tuple[list[tuple[float, float]], bool]
        The points, and whether they close a filled shape.

    Examples
    --------
    >>> marker_outline("square", 10, 10, 2)
    ([(9.0, 9.0), (11.0, 9.0), (11.0, 11.0), (9.0, 11.0)], True)
    """
    if name not in _UNIT_MARKERS:
        raise SymbolError(f"No marker {name!r}; use one of {', '.join(_UNIT_MARKERS)}.")
    unit, closed = _UNIT_MARKERS[name]
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts = [(round(x + size * (u * c - v * s), 9) + 0.0, round(y + size * (u * s + v * c), 9) + 0.0)
           for u, v in unit]  # fmt: skip
    return pts, closed


def _check_placement(placement: str, interval: float) -> None:
    if placement not in PLACEMENTS:
        raise SymbolError(f"placement is one of {', '.join(PLACEMENTS)}, not {placement!r}.")
    if placement == "interval" and not interval > 0:
        raise SymbolError(f"An interval must be more than 0, not {interval!r}.")


@dataclass(frozen=True, slots=True)
class MarkerLine:
    """Markers along a line: ``marker`` (one of ``markers()``), ``size`` across, in ``fill``
    with a ``stroke`` of ``width`` round it (a cross or a bar is drawn in ``stroke`` alone).

    ``placement`` says where: every ``interval`` along the line starting ``start`` from its
    beginning (half an interval when None), on each ``vertices``, at the ``first`` or ``last``
    point, or at the ``center`` of its length. ``rotate`` turns each marker to the line's
    direction there (a chevron points the way the line runs); ``angle`` turns it further.
    ``offset`` moves the line they are placed on sideways first, as ``SimpleLine``'s does.
    """

    marker: str = "chevron"
    size: float = 2.0
    fill: str | None = "#0b0b0b"
    stroke: str | None = None
    width: float | None = None
    placement: str = "interval"
    interval: float = 10.0
    start: float | None = None
    rotate: bool = True
    angle: float = 0.0
    offset: float = 0.0

    def __post_init__(self):
        if self.marker not in _UNIT_MARKERS:
            raise SymbolError(f"No marker {self.marker!r}; use one of "
                              f"{', '.join(_UNIT_MARKERS)}.")  # fmt: skip
        if not self.size > 0:
            raise SymbolError(f"A marker's size must be more than 0, not {self.size!r}.")
        _check_placement(self.placement, self.interval)


@dataclass(frozen=True, slots=True)
class HashLine:
    """Short strokes across a line: ``length`` long, in ``stroke`` of ``width``, at
    ``angle`` degrees to the line (90 is square across it), on ``side`` ``"both"``,
    ``"left"`` or ``"right"`` of it (as its direction runs), placed as a ``MarkerLine``'s
    markers are (``placement``, ``interval``, ``start``), after an ``offset``.
    """

    length: float = 2.0
    stroke: str = "#0b0b0b"
    width: float | None = None
    angle: float = 90.0
    side: str = "both"
    placement: str = "interval"
    interval: float = 3.0
    start: float | None = None
    offset: float = 0.0

    def __post_init__(self):
        if not self.length > 0:
            raise SymbolError(f"A hash's length must be more than 0, not {self.length!r}.")
        if self.side not in ("both", "left", "right"):
            raise SymbolError(f"side is both, left or right, not {self.side!r}.")
        _check_placement(self.placement, self.interval)


@dataclass(frozen=True, slots=True)
class ArrowLine:
    """The line drawn as a filled arrow: a band ``width`` across, in ``fill`` with a
    ``stroke`` of ``stroke_width`` round it, ending in a head ``head_length`` long and
    ``head_width`` across at the line's last point (and at its first too when ``double``).
    A line shorter than its head (or two) is drawn as a head alone.
    """

    width: float = 1.5
    head_length: float = 4.0
    head_width: float = 4.5
    fill: str | None = "#0b0b0b"
    stroke: str | None = None
    stroke_width: float | None = None
    double: bool = False
    offset: float = 0.0

    def __post_init__(self):
        if not (self.width > 0 and self.head_length > 0 and self.head_width > 0):
            raise SymbolError("An arrow's width, head length and head width must be more than 0.")


@dataclass(frozen=True, slots=True)
class SimpleMarker:
    """A marker (``markers()``) ``size`` across on each point it is given, turned ``angle``
    degrees as drawn: the points a ``Generator`` makes (a centroid, the vertices, points
    along a line), or a shape's own vertices when used on the shape directly."""

    marker: str = "circle"
    size: float = 1.0
    fill: str | None = "#0b0b0b"
    stroke: str | None = None
    width: float | None = None
    angle: float = 0.0

    def __post_init__(self):
        if self.marker not in _UNIT_MARKERS:
            raise SymbolError(f"A marker is one of {', '.join(_UNIT_MARKERS)}, "
                              f"not {self.marker!r}.")  # fmt: skip
        if not self.size > 0:
            raise SymbolError(f"A marker's size must be above zero, not {self.size!r}.")


@dataclass(frozen=True, slots=True)
class DropShadow:
    """A shadow under the shape: an area filled, or a line stroked ``width`` wide (None: as
    wide as the symbol's widest line), in ``color``, moved ``dx`` across and ``dy`` down. Put
    it first, so the symbol's other layers lie over it. A plain color, not a blur, so every
    output (DXF too) draws the same thing."""

    color: str = "#a0aec0"
    dx: float = 0.6
    dy: float = 0.6
    width: float | None = None


@dataclass(frozen=True, slots=True)
class OuterGlow:
    """A glow round the shape: ``steps`` bands out to ``width`` past it (round an area's
    outline, or either side of a line), from ``color`` at the shape fading to white at the
    edge. Put it first. Bands of plain color, not a blur, so every output draws the same."""

    color: str = "#f6e05e"
    width: float = 1.5
    steps: int = 4

    def __post_init__(self):
        _check_steps(self.steps)
        if not self.width > 0:
            raise SymbolError(f"A glow's width must be above zero, not {self.width!r}.")


def _widest(symbol: tuple) -> float:
    widths = [layer.width for layer in symbol
              if isinstance(layer, SimpleLine) and layer.width is not None]  # fmt: skip
    return max(widths, default=1.0)


def _shadow(layer: DropShadow, symbol: tuple, points: Points, closed: bool) -> list:
    moved = [(x + layer.dx, y + layer.dy) for x, y in points]
    if closed:
        return [(SimpleFill(layer.color), moved)]
    width = _widest(symbol) if layer.width is None else layer.width
    return [(SimpleLine(layer.color, width), moved)]


def _glow(layer: OuterGlow, symbol: tuple, points: Points, closed: bool) -> list:
    colors = _bands_color(layer.color, "#ffffff", layer.steps + 1)[:-1]  # the last is white
    out: list = []
    for i in range(layer.steps, 0, -1):  # widest and palest first
        reach = layer.width * i / layer.steps
        color = colors[i - 1]
        if closed:
            out.append((SimpleFill(color), offset_curve(points, reach, closed=True)))
        else:
            out.append((SimpleLine(color, _widest(symbol) + 2 * reach), list(points)))
    return out


GENERATORS = ("offset", "centroid", "vertices", "start", "end", "points", "hull", "envelope",
              "substring")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Generator:
    """New geometry made from the shape, drawn with a ``symbol`` of its own, as a QGIS
    geometry generator layer does: the shape stays as it is, and this layer adds to it.

    ``op`` says what it makes (``GENERATORS``), from the helpers in ``geometry.plan``:

    * ``"offset"``: the line or outline moved ``distance`` sideways (out from an area; to the
      left of a line), as a clearance zone or a parallel run;
    * ``"centroid"``: a point at an area's centroid, or a line's middle;
    * ``"vertices"``, ``"start"``, ``"end"``: the shape's points, its first, its last;
    * ``"points"``: points every ``distance`` along the line or outline, from ``start``;
    * ``"hull"``: the convex outline round the shape (an area, even from a line);
    * ``"envelope"``: the shape's bounding box, grown ``distance`` all round;
    * ``"substring"``: the part of the line from ``start`` to ``end`` along it (a negative
      ``end`` counts back from the end), as one run's highlight.

    Points take ``SimpleMarker`` layers; lines and areas take any layer, fills on areas.
    """

    op: str
    symbol: tuple = ()
    distance: float = 0.0
    start: float = 0.0
    end: float | None = None

    def __post_init__(self):
        if self.op not in GENERATORS:
            raise SymbolError(f"A generator's op is one of {', '.join(GENERATORS)}, "
                              f"not {self.op!r}.")  # fmt: skip
        if self.op == "points" and not self.distance > 0:
            raise SymbolError("A points generator needs a distance above zero.")
        for layer in self.symbol:
            if not isinstance(layer, _LAYERS):
                raise SymbolError(f"A generator's symbol is made of symbol layers, not "
                                  f"{type(layer).__name__}.")  # fmt: skip


def _generate(layer: Generator, points: Points, closed: bool) -> tuple[Points, str]:
    """The generator's geometry and what it is: ``"points"``, ``"line"`` or ``"area"``."""
    from ..geometry.plan import area_and_centroid
    from .layout import convex_hull

    op = layer.op
    path = [*points, points[0]] if closed and len(points) > 1 else list(points)
    if op == "offset":
        return offset_curve(points, layer.distance, closed=closed), "area" if closed else "line"
    if op == "centroid":
        if closed:
            return [area_and_centroid(points)[1]], "points"
        return [point_along(path, line_length(path) / 2)[0]], "points"
    if op == "vertices":
        return list(points), "points"
    if op == "start":
        return [points[0]], "points"
    if op == "end":
        return [path[-1]], "points"
    if op == "points":
        total = line_length(path)
        n = round_down((total - layer.start) / layer.distance) + 1
        return [point_along(path, layer.start + i * layer.distance)[0]
                for i in range(max(n, 0))], "points"  # fmt: skip
    if op == "hull":
        return [(x + 0.0, y + 0.0) for x, y in convex_hull(points)], "area"
    if op == "envelope":
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        g = layer.distance
        x0, y0, x1, y1 = min(xs) - g, min(ys) - g, max(xs) + g, max(ys) + g
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "area"
    total = line_length(path)  # substring
    end = total if layer.end is None else (layer.end if layer.end >= 0 else total + layer.end)
    return line_substring(path, layer.start, end), "line"


def _generated(layer: Generator, points: Points, closed: bool, kind: str) -> list:
    """The generator's symbol drawn on its geometry, each part as ``Pieces``, which carry
    whether they are closed."""
    geom, what = _generate(layer, points, closed)
    out: list = []
    if what == "points":
        for sub in layer.symbol:
            if isinstance(sub, SimpleMarker):
                out.append((sub, _marker_points(sub, geom)))
        return out
    if len(geom) < 2:
        return out
    shut = what == "area"
    for sub, moved in symbol_parts(layer.symbol, geom, shut, kind):
        if isinstance(moved, Pieces):
            out.append((sub, moved))
        else:
            pts = geom if moved is None else moved
            out.append((sub, Pieces(((tuple(pts), shut),))))
    return out


def _marker_points(layer: SimpleMarker, points) -> Pieces:
    runs = []
    for x, y in points:
        pts, shut = marker_outline(layer.marker, x, y, layer.size, layer.angle)
        runs.append((tuple(pts), shut))
    return Pieces(tuple(runs))


SymbolLayer = (
    SimpleLine
    | SimpleFill
    | MarkerLine
    | HashLine
    | ArrowLine
    | CrossOut
    | LinePatternFill
    | PointPatternFill
    | GradientFill
    | ShapeburstFill
    | SimpleMarker
    | Generator
    | DropShadow
    | OuterGlow
)
_LAYERS = (
    SimpleLine,
    SimpleFill,
    MarkerLine,
    HashLine,
    ArrowLine,
    CrossOut,
    LinePatternFill,
    PointPatternFill,
    GradientFill,
    ShapeburstFill,
    SimpleMarker,
    Generator,
    DropShadow,
    OuterGlow,
)
_AREA_ONLY = (SimpleFill, CrossOut, LinePatternFill, PointPatternFill, GradientFill, ShapeburstFill)
SAME = None  # a part drawn on the shape's own geometry, unmoved


@dataclass(frozen=True, slots=True)
class Pieces:
    """What a layer that draws apart from the line draws: ``runs`` of points, each with
    whether it is closed (a marker, an arrow) or open (a hash, a cross)."""

    runs: tuple[tuple[tuple[tuple[float, float], ...], bool], ...]

    @property
    def closed(self) -> bool:
        """Whether every run is closed, so a fill fills them."""
        return all(c for _, c in self.runs)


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
        if not isinstance(layer, _LAYERS):
            raise SymbolError(f"A symbol is made of symbol layers "
                              f"({', '.join(k.__name__ for k in _LAYERS)}), not "
                              f"{type(layer).__name__}.")  # fmt: skip
        if isinstance(layer, _AREA_ONLY) and not closed:
            continue  # a fill has nothing to fill on a line: one symbol serves both kinds
        if isinstance(layer, CrossOut):
            out.append((layer, _cross(points)))
            continue
        if isinstance(layer, LinePatternFill):
            out.append((layer, _line_pattern(layer, points)))
            continue
        if isinstance(layer, PointPatternFill):
            out.append((layer, _point_pattern(layer, points)))
            continue
        if isinstance(layer, GradientFill):  # bands, each a plain fill
            out += _gradient(layer, points)
            continue
        if isinstance(layer, ShapeburstFill):
            out += _shapeburst(layer, points)
            continue
        if isinstance(layer, Generator):
            out += _generated(layer, points, closed, kind)
            continue
        if isinstance(layer, DropShadow):
            out += _shadow(layer, symbol, points, closed)
            continue
        if isinstance(layer, OuterGlow):
            out += _glow(layer, symbol, points, closed)
            continue
        if isinstance(layer, SimpleMarker):  # on a shape itself: at each of its vertices
            out.append((layer, _marker_points(layer, points)))
            continue
        moved = points
        if layer.offset and not math.isclose(layer.offset, 0.0):
            moved = offset_curve(points, layer.offset, closed=closed)
        if isinstance(layer, SimpleLine | SimpleFill):
            out.append((layer, SAME if moved is points else moved))
            continue
        path = [*moved, moved[0]] if closed and len(moved) > 1 else list(moved)
        if len(path) < 2 or line_length(path) <= 0:
            out.append((layer, Pieces(())))
        elif isinstance(layer, MarkerLine):
            out.append((layer, _markers(layer, path)))
        elif isinstance(layer, HashLine):
            out.append((layer, _hashes(layer, path)))
        else:
            out.append((layer, _arrow(layer, path)))
    return out


def _places(placement: str, interval: float, start: float | None,
            path: Points) -> list[tuple[tuple[float, float], float]]:  # fmt: skip
    """Points along ``path`` and the direction there, by a layer's placement."""
    total = line_length(path)
    if placement == "interval":
        first = interval / 2 if start is None else start
        n = round_down((total - first) / interval) + 1 if total >= first else 0
        return [point_along(path, first + i * interval) for i in range(n)]
    if placement == "first":
        return [point_along(path, 0.0)]
    if placement == "last":
        (p, _), (_, a) = point_along(path, total), point_along(path, total - 1e-9 * total)
        return [(p, a)]
    if placement == "center":
        return [point_along(path, total / 2)]
    out: list[tuple[tuple[float, float], float]] = []
    run = 0.0  # vertices: each, turned as the segment that leaves it (the last, ends)
    for i, p in enumerate(path):
        if i:
            run += math.dist(path[i - 1], p)
        if i < len(path) - 1 or not out or math.dist(out[-1][0], p) > 1e-9:
            angle = point_along(path, min(run, total - 1e-9 * total))[1]
            out.append(((float(p[0]), float(p[1])), angle))
    return out


def _markers(layer: MarkerLine, path: Points) -> Pieces:
    runs = []
    for (x, y), direction in _places(layer.placement, layer.interval, layer.start, path):
        angle = (direction if layer.rotate else 0.0) + layer.angle
        pts, closed = marker_outline(layer.marker, x, y, layer.size, angle)
        runs.append((tuple(pts), closed))
    return Pieces(tuple(runs))


def _hashes(layer: HashLine, path: Points) -> Pieces:
    a = {"both": -layer.length / 2, "left": -layer.length, "right": 0.0}[layer.side]
    runs = []
    for (x, y), direction in _places(layer.placement, layer.interval, layer.start, path):
        t = math.radians(direction + layer.angle)  # 90 more than the line's: to its right
        c, s = math.cos(t), math.sin(t)
        b = a + layer.length
        runs.append((((round(x + a * c, 9) + 0.0, round(y + a * s, 9) + 0.0),
                      (round(x + b * c, 9) + 0.0, round(y + b * s, 9) + 0.0)), False))  # fmt: skip
    return Pieces(tuple(runs))


def _arrow(layer: ArrowLine, path: Points) -> Pieces:
    total = line_length(path)
    heads = 2 if layer.double else 1
    head = min(layer.head_length, total / heads)
    body = line_substring(path, head if layer.double else 0.0, total - head)
    hw, bw = layer.head_width / 2, layer.width / 2

    def head_at(tip_d: float, base_d: float) -> list[tuple[float, float]]:
        (tx, ty), _ = point_along(path, tip_d)
        (bx, by), d = point_along(path, base_d)
        t = math.radians(d)
        nx, ny = math.sin(t), -math.cos(t)  # left of the line's direction
        return [(bx + nx * hw, by + ny * hw), (tx, ty), (bx - nx * hw, by - ny * hw)]

    end = head_at(total, total - head)
    if len(body) >= 2:
        left, right = offset_curve(body, bw), offset_curve(body, -bw)
        tip = end[1]
        ring = [*right, (end[2][0], end[2][1]), tip, (end[0][0], end[0][1]), *left[::-1]]
        if layer.double:
            start = head_at(0.0, head)
            ring += [start[0], start[1], start[2]]  # the start head, round the back
        pts = ring
    else:
        pts = end
    return Pieces(((tuple((round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in pts), True),))


def shape_points(it: Any) -> list[tuple[float, float]]:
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

    lengths = {MarkerLine: ("size", "interval", "start"), HashLine: ("length", "interval",
               "start"), ArrowLine: ("head_length", "head_width", "stroke_width"),
               LinePatternFill: ("spacing", "shift"),
               PointPatternFill: ("size", "spacing", "spacing_y"),
               ShapeburstFill: ("distance",), SimpleMarker: ("size",), DropShadow: ("dx", "dy"),
               OuterGlow: ()}  # fmt: skip
    out = []
    for layer in symbol:
        if isinstance(layer, Generator):  # its geometry is the shape's; only its look scales
            out.append(replace(layer, symbol=scale_symbol(layer.symbol, k)))
            continue
        kw: dict = {"offset": layer.offset * k} if hasattr(layer, "offset") else {}
        for name in (*(("width",) if hasattr(layer, "width") else ()),
                     *lengths.get(type(layer), ())):  # fmt: skip
            v = getattr(layer, name)
            if v is not None:
                kw[name] = v * k
        if isinstance(layer, SimpleLine | CrossOut) and layer.pattern:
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
    >>> s = layer_style(SimpleLine("#c53030", 0.5, pattern=(4, 1)))
    >>> s.stroke, s.width, s.pattern
    ('#c53030', 0.5, (4, 1))
    """
    if isinstance(layer, MarkerLine):
        return Style(fill=layer.fill, stroke=layer.stroke if _MARKER_FILLED[layer.marker]
                     else layer.stroke or layer.fill, width=layer.width)  # fmt: skip
    if isinstance(layer, HashLine):
        return Style(stroke=layer.stroke, width=layer.width)
    if isinstance(layer, CrossOut):
        return Style(stroke=layer.stroke, width=layer.width, pattern=layer.pattern or None)
    if isinstance(layer, LinePatternFill):
        return Style(stroke=layer.stroke, width=layer.width)
    if isinstance(layer, SimpleMarker):
        return Style(fill=layer.fill, stroke=layer.stroke if _MARKER_FILLED[layer.marker]
                     else layer.stroke or layer.fill, width=layer.width)  # fmt: skip
    if isinstance(layer, PointPatternFill):
        return Style(fill=layer.fill, stroke=layer.stroke if _MARKER_FILLED[layer.marker]
                     else layer.stroke or layer.fill, width=layer.width)  # fmt: skip
    if isinstance(layer, ArrowLine):
        return Style(fill=layer.fill, stroke=layer.stroke, width=layer.stroke_width)
    if isinstance(layer, SimpleFill):
        return Style(fill=layer.fill, stroke=layer.stroke, width=layer.width,
                     opacity=layer.opacity)  # fmt: skip
    if isinstance(layer, Generator | DropShadow | OuterGlow):  # drawn as other layers
        return Style()
    if isinstance(layer, GradientFill | ShapeburstFill):  # drawn as plain fills, band by band
        return Style(fill=layer.start, opacity=layer.opacity)
    return Style(stroke=layer.stroke, width=layer.width, pattern=layer.pattern or None,
                 linetype=layer.linetype or None)  # fmt: skip


def symbol_levels(drawing: Drawing) -> Drawing:
    """A copy of ``drawing`` drawn in symbol levels, as QGIS's symbol levels draw it: where
    shapes in a row (the items of the drawing, or of one group) have symbols, every shape's
    first layer is drawn, then every shape's second, and so on, so crossing trays join (both
    casings under both bands) instead of one tray lying over the other.

    Each symbolized shape becomes a copy per layer, in a style of its own named
    ``"<style>@<n>"``; its meta and title go on its top copy, so a link or a state reaches
    it once. The level block is drawn where the row's first symbolized shape was; other shapes
    keep their places. The drawing is left unchanged.

    Parameters
    ----------
    drawing
        The drawing.

    Returns
    -------
    Drawing
        The copy, drawn in levels.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Line, Style
    >>> tray = Style(symbol=(SimpleLine("#6b5a17", 4), SimpleLine("#f3d36b", 3)))
    >>> d = Drawing(styles={"tray": tray}).add(Line(0, 5, 20, 5, style="tray"),
    ...                                        Line(10, 0, 10, 20, style="tray"))
    >>> [it.style for it in symbol_levels(d).items]  # both casings, then both bands
    ['tray@0', 'tray@0', 'tray@1', 'tray@1']
    """
    from dataclasses import replace

    from .shapes import Group, Meta

    styles = dict(drawing.styles)

    def levels(items) -> tuple:
        out: list = []
        rows: dict[int, list] = {}
        at = None
        for it in items:
            if isinstance(it, Group):
                out.append(replace(it, items=levels(it.items)))
                continue
            name = getattr(it, "style", "")
            look = drawing.styles.get(name) if name else None
            if look is None or not look.symbol or not hasattr(it, "meta"):
                out.append(it)
                continue
            if at is None:
                at = len(out)
                out.append(None)  # the level block goes here
            top = len(look.symbol) - 1
            for i, layer in enumerate(look.symbol):
                level = f"{name}@{i}"
                styles.setdefault(level, replace(look, symbol=(layer,)))
                keep = {} if i == top else {"meta": Meta(), "title": ""}
                if not hasattr(it, "title"):
                    keep.pop("title", None)
                rows.setdefault(i, []).append(replace(it, style=level, **keep))
        if at is None:
            return tuple(out)
        block = [c for i in sorted(rows) for c in rows[i]]
        return tuple(out[:at]) + tuple(block) + tuple(out[at + 1 :])

    items = list(levels(drawing.items))
    return replace(drawing, styles=styles, items=items)
