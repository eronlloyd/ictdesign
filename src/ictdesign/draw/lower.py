"""The lowering pass: a drawing's shapes as four primitives that the outputs draw.

Every kind of shape is worked out here once, into a tree of

* ``PathOp``: segments (move, line, arc, close) with a resolved fill, stroke, width and dash
  pattern; a shape's hatch is a ``PathOp`` of strokes after it;
* ``TextOp``: lines of text on their baselines, with size, anchor, rotation and color;
* ``ImageOp``: a picture of pixels over a rectangle;
* ``ClipOp``: a closed path and the primitives it clips;
* ``GroupOp``: a layer, a ``Group``, a placed component or a shape drawn in several parts,
  with its transform and meta.

so an output draws primitives instead of knowing every kind of shape, and a new kind of shape
is added here. Shapes stay what users build, store and diff; only the outputs see primitives.
Coordinates are drawing units, y down, in the coordinates of the enclosing ``GroupOp``;
``leaves`` gives each primitive with its transform to the drawing.

>>> from ictdesign.draw import Drawing, Rect
>>> d = Drawing().add(Rect(0, 0, 10, 5, stroke="#000"))
>>> [op.segments for op in lower(d)]
[(('M', 0.0, 0.0), ('L', 10.0, 0.0), ('L', 10.0, 5.0), ('L', 0.0, 5.0), ('Z',))]
"""

import functools
import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from ..geometry.plan import line_length, point_along
from ..precision import round_up
from .drawing import (
    MUTED,
    SOIL,
    Drawing,
    LayerNode,
    arrow_shaft,
    arrowheads,
    bezier,
    dash_pattern,
    dim_geometry,
    dim_texts,
    earth_strokes,
    hatch_look,
    hatch_outline,
    hatch_segments,
    linetype_pattern,
    linetype_text,
)
from .shapes import (
    Anchor,
    Arc,
    Circle,
    Curve,
    Dim,
    Earth,
    Group,
    Line,
    Meta,
    Picture,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Slot,
    Style,
    Text,
    TextBackground,
    Use,
)
from .symbols import Pieces, layer_style, shape_points, symbol_parts
from .text import CAP_HEIGHT, DESCENT, LINE_SPACING, baselines, text_width
from .transform import IDENTITY, Transform

_HALO_FRACTION = 0.125  # a text halo's default width, as a fraction of the text size
_PADDING_FRACTION = 0.25  # a text background's default padding, as a fraction of the size
SHADOW_FRACTION = 0.1  # how far a text shadow falls by default, as a fraction of the size

# A segment of a path: ("M", x, y) moves the pen, ("L", x, y) draws a line to a point,
# ("A", cx, cy, r, start, sweep) draws along the circle about (cx, cy) from ``start`` degrees
# through ``sweep`` degrees (both counter-clockwise as seen on the page, 0 pointing right),
# with a line to the arc's first point if the pen is elsewhere, ("C", x1, y1, x2, y2, x, y)
# draws a cubic Bézier curve from the pen to (x, y) with control points (x1, y1) and (x2, y2),
# and ("Z",) closes the subpath.
Segment = tuple
NO_META = Meta()
CLOSE = ("Z",)


@dataclass(frozen=True, slots=True)
class PathOp:
    """A path, filled and stroked. ``width`` is in drawing units and ``dash`` the lengths of
    its dashes and gaps (``draw.drawing.dash_pattern``), both before the enclosing transform.
    ``role`` says what part of its ``source`` shape it draws: ``""`` for the shape itself,
    else ``"hatch"``, ``"arrow"``, ``"bore"``, ``"band"``, ``"edge"``, ``"symbol"``, or a
    label's ``"background"`` or ``"shadow"``; ``hatch`` names the
    pattern a hatch draws; ``element`` gives a ``Rect``, ``Circle`` or ``Line`` as it was made
    (``("rect", x, y, w, h, rx)``, ``("circle", cx, cy, r)``, ``("line", x1, y1, x2, y2)``),
    for an output that has its own element for it."""

    segments: tuple[Segment, ...]
    layer: str = "0"
    fill: str | None = None
    opacity: float | None = None
    stroke: str | None = None
    width: float = 0.0
    dash: tuple[float, ...] = ()
    source: object = None
    role: str = ""
    hatch: str = ""
    element: tuple = ()  # the shape as an SVG element: see above
    hidden: bool = False  # its style isn't ``visible`` (kept only for SVG: ``lower(hidden=)``)

    @property
    def closed(self) -> bool:
        return bool(self.segments) and self.segments[-1][0] == "Z"


@dataclass(frozen=True, slots=True)
class TextOp:
    """Text at (x, y): each of ``rows`` is a line and how far below ``y`` its baseline sits,
    across the turned text (``draw.text.baselines``)."""

    x: float
    y: float
    text: str
    rows: tuple[tuple[str, float], ...]
    size: float
    color: str
    anchor: str = "middle"
    rotate: float = 0.0
    layer: str = "0"
    source: object = None
    hidden: bool = False  # as ``PathOp.hidden``
    halo: str = ""  # a color drawn round the letters, under them, so they read on anything
    halo_width: float = 0.0  # how far the halo reaches past the letters, in drawing units
    face: str = ""  # as ``Text.face``

    def corners(self) -> list[tuple[float, float]]:
        """The corners of the box the text takes, as ``draw.drawing.text_box``."""
        w = text_width(self.text, self.size, face=self.face)
        x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[self.anchor]
        top = self.rows[0][1] - self.size * CAP_HEIGHT
        bottom = self.rows[-1][1] + self.size * DESCENT
        rot = Transform.rotate(self.rotate)
        return [
            (self.x + px, self.y + py)
            for px, py in (rot.vector(x, y) for x in (x0, x0 + w) for y in (top, bottom))
        ]


@dataclass(frozen=True, slots=True)
class ImageOp:
    """A picture stretched over a rectangle: ``data`` is a PNG or JPEG file's bytes."""

    x: float
    y: float
    w: float
    h: float
    data: bytes = field(repr=False)
    layer: str = "0"
    source: object = None
    hidden: bool = False  # as ``PathOp.hidden``
    pdf: bytes = field(default=b"", repr=False)  # as ``Picture.pdf``

    def corners(self) -> list[tuple[float, float]]:
        """The corners of its rectangle."""
        return [(x, y) for x in (self.x, self.x + self.w) for y in (self.y, self.y + self.h)]


@dataclass(frozen=True, slots=True)
class ClipOp:
    """``items`` drawn only inside the closed path ``segments``."""

    segments: tuple[Segment, ...]
    items: tuple = ()


@dataclass(frozen=True, slots=True)
class GroupOp:
    """Primitives drawn together. ``kind`` is ``"layer"`` (``node`` is the ``LayerNode``,
    without its sublayers, which follow as ``GroupOp`` in ``items``), ``"group"`` (a
    ``Group``), ``"use"`` (a placed component, named by ``component``), ``"shape"`` (a shape
    drawn in several parts, such as a ``Ring``), or ``"anchor"`` or ``"slot"`` (an ``Anchor``
    or ``Slot``, with no items: data for SVG, nothing for other outputs). ``source`` is the
    shape, group or ``Use``.
    ``state`` is the state its contents are drawn in (``Meta.state``, its own or inherited),
    so an output that draws a component once can tell a placement drawn in a state.
    ``opacity`` is a ``Group``'s own, of all it draws as one picture."""

    kind: str
    items: tuple = ()
    transform: Transform = IDENTITY
    meta: Meta = NO_META
    title: str = ""
    layer: str = "0"
    component: str = ""
    node: LayerNode | None = None
    source: object = None
    state: str = ""
    opacity: float | None = None


def lower(drawing: Drawing, theme: dict[str, Style] | None = None, *, layers: bool = True,
          tree: tuple[LayerNode, ...] | None = None, hidden: bool = False) -> tuple:  # fmt: skip
    """The drawing as primitives, in drawing order: a ``GroupOp`` for each layer, bottom to
    top (``Drawing.layer_tree``), or the content itself when ``layers`` is False or everything
    is on layer "0". Components are drawn where they are placed, in a ``GroupOp`` of kind
    ``"use"``. ``theme`` overrides named styles, as for ``to_svg``. ``tree`` is the drawing's
    ``layer_tree()`` when the caller has it already.

    Each shape takes the look of the state it is in (``Meta.state``, its own or its part's;
    see ``Drawing.style``). A shape whose style isn't ``visible`` is left out, or with
    ``hidden`` kept and marked ``hidden``, for SVG, where a state can show it.

    Parameters
    ----------
    drawing
        The drawing.
    theme
        Named styles that override the drawing's.
    layers
        Whether to group the content by layer.
    tree
        The drawing's ``layer_tree()``, when the caller has it already.
    hidden
        Whether to keep shapes whose style is not visible, marked hidden.

    Returns
    -------
    tuple
        The primitives, in drawing order.
    """
    lowering = _Lowering(drawing, theme, hidden)
    if tree is None:
        tree = drawing.layer_tree() if layers else ()
    if not tree:
        return lowering.items(drawing.items, "0", known=layers and not tree)
    return tuple(lowering.layer(node) for node in tree)


def lower_items(
    drawing: Drawing,
    items: Iterable[Any],
    *,
    theme: dict[str, Style] | None = None,
    layer: str = "0",
    hidden: bool = False,
    state: str = "",
) -> tuple:
    """``items`` of ``drawing`` (a component's, say) as primitives, on ``layer`` unless they
    name their own, in ``state``; ``hidden`` as for ``lower``.

    Parameters
    ----------
    drawing
        The drawing the items belong to.
    items
        The shapes.
    theme
        Named styles that override the drawing's.
    layer
        The layer they are on unless they name their own.
    hidden
        Whether to keep shapes whose style is not visible, marked hidden.
    state
        The state they are drawn in.

    Returns
    -------
    tuple
        The primitives, in drawing order.
    """
    lowering = _Lowering(drawing, theme, hidden)
    lowering.state = state
    return lowering.items(items, layer)


def leaves(
    ops: Iterable[object], transform: Transform = IDENTITY
) -> Iterator[tuple[object, Transform]]:
    """Every ``PathOp``, ``TextOp`` and ``ImageOp`` in ``ops`` with its transform to the drawing, in
    drawing order, through groups and clips.

    Parameters
    ----------
    ops
        The primitives.
    transform
        The transform already applied to them.

    Returns
    -------
    Iterator[tuple[object, Transform]]
        Each path, text and picture with its transform.
    """
    for op in ops:
        if isinstance(op, GroupOp):
            t = transform if op.transform.is_identity else transform @ op.transform
            yield from leaves(op.items, t)
        elif isinstance(op, ClipOp):
            yield from leaves(op.items, transform)
        else:
            yield op, transform


def flatten(
    segments: Sequence[Segment], steps_per_turn: int = 72, *, tolerance: float = 0.0
) -> list[tuple[list[tuple[float, float]], bool]]:
    """A path's subpaths as points, each with whether it is closed. An arc takes
    ``steps_per_turn`` straight steps a full turn (at least two), as ``arc_points``; given a
    ``tolerance`` (in drawing units) it takes as few as keep its segments within that of the
    curve, so a large circle stays round and a small one doesn't waste points.

    Parameters
    ----------
    segments
        The path's segments.
    steps_per_turn
        Straight steps for a full turn of an arc.
    tolerance
        The most a step may stray from the curve, in drawing units; 0 to use ``steps_per_turn``.

    Returns
    -------
    list[tuple[list[tuple[float, float]], bool]]
        Each subpath's points and whether it is closed.

    Examples
    --------
    >>> flatten((("M", 0, 0), ("L", 4, 0), ("L", 4, 3), ("Z",)))
    [([(0, 0), (4, 0), (4, 3)], True)]
    """
    out: list[tuple[list[tuple[float, float]], bool]] = []
    pts: list[tuple[float, float]] = []
    for seg in segments:
        op = seg[0]
        if op == "M":
            if len(pts) > 1:
                out.append((pts, False))
            pts = [(seg[1], seg[2])]
        elif op == "L":
            pts.append((seg[1], seg[2]))
        elif op == "A":
            _, cx, cy, r, start, sweep = seg
            n = _steps(r, sweep, steps_per_turn, tolerance)
            for i in range(n + 1):
                t = math.radians(start + sweep * i / n)
                p = (cx + r * math.cos(t), cy - r * math.sin(t))
                if i == 0 and pts and _near(pts[-1], p):
                    continue
                pts.append(p)
        elif op == "C":
            p0, p1, p2, p3 = pts[-1], (seg[1], seg[2]), (seg[3], seg[4]), (seg[5], seg[6])
            n = _curve_steps(p0, p1, p2, p3, steps_per_turn, tolerance)
            pts += [bezier(p0, p1, p2, p3, i / n) for i in range(1, n + 1)]
        elif op == "Z":
            if len(pts) > 1 and _near(pts[0], pts[-1]):
                pts.pop()
            if pts:
                out.append((pts, True))
            pts = []
    if len(pts) > 1:
        out.append((pts, False))
    return out


def _steps(r: float, sweep: float, steps_per_turn: int, tolerance: float) -> int:
    """The straight steps an arc of radius ``r`` and ``sweep`` degrees is drawn in."""
    if tolerance > 0 and r > tolerance:
        # a chord across angle a lies r(1 - cos(a/2)) from the circle
        per_step = 2 * math.acos(1 - tolerance / r)
        return max(4 if abs(sweep) >= 360 else 2, math.ceil(math.radians(abs(sweep)) / per_step))
    return max(2, math.ceil(steps_per_turn * abs(sweep) / 360))


def _curve_steps(p0, p1, p2, p3, steps_per_turn: int, tolerance: float) -> int:
    """The straight steps a cubic Bézier curve is drawn in: within ``tolerance`` of it when
    given (from how far its control points stray from the chord), else ``steps_per_turn / 3``.
    """
    if tolerance <= 0:
        return max(2, steps_per_turn // 3)
    # the flatness bound: n steps stray at most 3/4 * max|p0 - 2p1 + p2|, |p1 - 2p2 + p3| / n²
    d = max(math.hypot(p0[0] - 2 * p1[0] + p2[0], p0[1] - 2 * p1[1] + p2[1]),
            math.hypot(p1[0] - 2 * p2[0] + p3[0], p1[1] - 2 * p2[1] + p3[1]))  # fmt: skip
    return max(2, min(512, math.ceil(math.sqrt(0.75 * d / tolerance))))


def as_line(segments: Sequence[Segment]) -> tuple[float, float, float, float] | None:
    """(x1, y1, x2, y2) if the path is one straight line, for outputs with a line element.

    Parameters
    ----------
    segments
        The path's segments.

    Returns
    -------
    tuple[float, float, float, float] | None
        The line, or None.
    """
    if len(segments) == 2 and segments[0][0] == "M" and segments[1][0] == "L":
        return segments[0][1], segments[0][2], segments[1][1], segments[1][2]
    return None


def as_circle(segments: Sequence[Segment]) -> tuple[float, float, float] | None:
    """(cx, cy, r) if the path is a whole circle, as ``circle`` makes it.

    Parameters
    ----------
    segments
        The path's segments.

    Returns
    -------
    tuple[float, float, float] | None
        The circle, or None.
    """
    if len(segments) == 3 and segments[1][0] == "A" and abs(segments[1][5]) == 360:
        return segments[1][1], segments[1][2], segments[1][3]
    return None


def as_rect(segments: Sequence[Segment]) -> tuple[float, float, float, float, float] | None:
    """(x, y, w, h, rx) if the path is an upright rectangle as ``rect`` makes it, its corners
    rounded to ``rx``, for outputs with a rectangle element.

    Parameters
    ----------
    segments
        The path's segments.

    Returns
    -------
    tuple[float, float, float, float, float] | None
        The rectangle, or None.

    Examples
    --------
    >>> as_rect(rect(1, 2, 30, 20, 4)), as_rect(rect(0, 0, 3, 2)), as_rect(circle(0, 0, 1))
    ((1.0, 2.0, 30.0, 20.0, 4.0), (0.0, 0.0, 3.0, 2.0, 0.0), None)
    """
    kinds = "".join(seg[0] for seg in segments)
    if kinds == "MLLLZ":
        (_, x0, y0), (_, x1, y1a), (_, x1b, y1), (_, x0b, y1b) = segments[:4]
        if y1a == y0 and x1b == x1 and x0b == x0 and y1b == y1 and x1 > x0 and y1 > y0:
            return x0, y0, x1 - x0, y1 - y0, 0.0
        return None
    if kinds == "MAAAAZ":
        tr, tl, bl, br = segments[1:5]
        r = tr[3]
        if any(a[3] != r or a[5] != 90.0 or a[4] != 90.0 * i for i, a in enumerate(segments[1:5])):
            return None
        if tl[2] != tr[2] or bl[1] != tl[1] or br[1] != tr[1] or br[2] != bl[2]:
            return None
        x0, y0 = tl[1] - r, tl[2] - r
        return x0, y0, tr[1] + r - x0, bl[2] + r - y0, r
    return None


def arc_curves(cx: float, cy: float, r: float, start: float,
               sweep: float) -> list[tuple[tuple[float, float], ...]]:  # fmt: skip
    """An arc segment as cubic Bézier curves, a quarter turn at most each, for outputs that
    draw curves but not arcs (PDF): each (start, control, control, end). A quarter turn's
    curve strays from the circle by under 0.03% of its radius.

    Parameters
    ----------
    cx
        The arc's center, across.
    cy
        The arc's center, down.
    r
        Its radius.
    start
        The angle it starts at, in degrees.
    sweep
        How far it turns, in degrees.

    Returns
    -------
    list[tuple[tuple[float, float], ...]]
        The curves.

    Examples
    --------
    >>> [tuple(round(v, 3) for v in p) for p in arc_curves(0, 0, 1, 0, 90)[0]]
    [(1.0, 0.0), (1.0, -0.552), (0.552, -1.0), (0.0, -1.0)]
    """
    return [
        tuple((cx + r * x, cy + r * y) for x, y in curve) for curve in _unit_curves(start, sweep)
    ]


@functools.lru_cache(maxsize=1024)
def _unit_curves(start: float, sweep: float) -> tuple[tuple[tuple[float, float], ...], ...]:
    """``arc_curves`` on the unit circle about the origin: a drawing's arcs mostly start and
    turn by the same few angles (rounded corners, circles), so these are worked out once."""
    n = max(1, round_up(abs(sweep) / 90))
    step = math.radians(sweep / n)
    k = 4 / 3 * math.tan(step / 4)
    out = []
    a = math.radians(start)
    for _ in range(n):
        b = a + step
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        out.append(((ca, -sa), (ca - k * sa, -sa - k * ca), (cb + k * sb, -sb + k * cb), (cb, -sb)))
        a = b
    return tuple(out)


def _near(p: tuple[float, float], q: tuple[float, float]) -> bool:
    return abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9


def label_box(op: TextOp, background: TextBackground) -> list[tuple[float, float]]:
    """The outline of a text background round a placed label: its box, padded, as a rectangle,
    a rounded rectangle or an ellipse, turned with the text.

    Parameters
    ----------
    op
        The label, placed.
    background
        The background.

    Returns
    -------
    list[tuple[float, float]]
        The outline's points.
    """
    w = text_width(op.text, op.size, face=op.face)
    x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[op.anchor]
    top = op.rows[0][1] - op.size * CAP_HEIGHT
    bottom = op.rows[-1][1] + op.size * DESCENT
    pad = op.size * _PADDING_FRACTION if background.padding is None else background.padding
    left, right, top, bottom = x0 - pad, x0 + w + pad, top - pad, bottom + pad
    if background.shape == "ellipse":  # through the padded box's corners
        cx, cy = (left + right) / 2, (top + bottom) / 2
        a, b = (right - left) / 2 * math.sqrt(2), (bottom - top) / 2 * math.sqrt(2)
        local = [(cx + a * math.cos(math.radians(t)), cy + b * math.sin(math.radians(t)))
                 for t in range(0, 360, 10)]  # fmt: skip
    elif background.shape == "round":  # half the height round: a pill on one line
        r = min((bottom - top) / 2, (right - left) / 2)
        local = []
        for cx, cy, start in ((right - r, top + r, 270), (right - r, bottom - r, 0),
                              (left + r, bottom - r, 90), (left + r, top + r, 180)):  # fmt: skip
            local += [(cx + r * math.cos(math.radians(t)), cy + r * math.sin(math.radians(t)))
                      for t in range(start, start + 91, 15)]  # fmt: skip
    else:
        local = [(left, top), (right, top), (right, bottom), (left, bottom)]
    rot = Transform.rotate(op.rotate)
    return [(op.x + px + 0.0, op.y + py + 0.0) for px, py in (rot.vector(x, y) for x, y in local)]


def polyline(points: Iterable[tuple[float, float]], closed: bool = False) -> tuple[Segment, ...]:
    """The segments through ``points``, closed back to the first if ``closed``.

    Parameters
    ----------
    points
        The points.
    closed
        Whether to close it back to the first point.

    Returns
    -------
    tuple[tuple, ...]
        The segments.
    """
    pts = [(float(x), float(y)) for x, y in points]
    if not pts:
        return ()
    segs = [("M", *pts[0]), *(("L", x, y) for x, y in pts[1:])]
    return (*segs, CLOSE) if closed else tuple(segs)


def circle(cx: float, cy: float, r: float) -> tuple[Segment, ...]:
    """A full circle from its rightmost point, clockwise as seen on the page (y down, as
    ``hatch_outline`` goes round it).

    Parameters
    ----------
    cx
        The center, across.
    cy
        The center, down.
    r
        The radius.

    Returns
    -------
    tuple[tuple, ...]
        The segments.
    """
    return (("M", cx + r, cy), ("A", cx, cy, r, 0.0, -360.0), CLOSE)


def rect(x: float, y: float, w: float, h: float, *, rx: float = 0.0) -> tuple[Segment, ...]:
    """A rectangle, its corners rounded to ``rx`` (at most half its width or height), drawn
    from the top right counter-clockwise as seen on the page, as ``rect_points``.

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
    rx
        The corners' radius.

    Returns
    -------
    tuple[tuple, ...]
        The segments.
    """
    r = float(min(rx, w / 2, h / 2))
    x0, y0, x1, y1 = float(x), float(y), float(x + w), float(y + h)
    if r <= 0:
        return (("M", x0, y0), ("L", x1, y0), ("L", x1, y1), ("L", x0, y1), ("Z",))
    return (
        ("M", x1, y0 + r),
        ("A", x1 - r, y0 + r, r, 0.0, 90.0),
        ("A", x0 + r, y0 + r, r, 90.0, 90.0),
        ("A", x0 + r, y1 - r, r, 180.0, 90.0),
        ("A", x1 - r, y1 - r, r, 270.0, 90.0),
        ("Z",),
    )


class _Lowering:
    """One pass over a drawing: the drawing, theme and line width it lowers with, and the
    components it has lowered, so each placement of one reuses its primitives."""

    def __init__(self, drawing: Drawing, theme: dict[str, Style] | None, hidden: bool = False):
        self.d, self.theme, self.sw = drawing, theme, drawing.stroke
        self.components: dict[tuple[int, str, str], tuple] = {}
        self.looks: dict[int, tuple] = {}  # by id()
        self.keep_hidden = hidden
        self.state = ""  # the state of the part being lowered (``Meta.state``)

    def layer(self, node: LayerNode) -> GroupOp:
        bare = LayerNode(node.name, node.layer, node.items)
        items = (*self.items(node.items, node.name, known=True),
                 *(self.layer(s) for s in node.sublayers))  # fmt: skip
        return GroupOp("layer", items, layer=node.name, node=bare)

    def items(self, items, inherited: str, known: bool = False) -> tuple:
        """``items`` on layer ``inherited`` unless they name another. ``known`` says that they
        are the content a layer node holds, which is all on that layer already, so a shape
        needn't be asked which layer it is on."""
        out: list = []
        draw = _DRAW
        for it in items:
            kind = type(it)
            fn = draw.get(kind)
            if fn is None:
                fn = next((f for k, f in draw.items() if isinstance(it, k)), None)
                if fn is None:
                    raise TypeError(f"Cannot draw {kind.__name__}.")
            layer = inherited if known and kind is not Group and kind is not Use else (
                self.d.layer_of(it, inherited))  # fmt: skip
            if kind in _STYLED:
                s = self.d.style(it, self.theme, state=self.state)
                if s.symbol and kind in _SYMBOLIZED:
                    fn = _Lowering.symbolized
                if s.visible is False:
                    if self.keep_hidden:
                        mine: list = []
                        fn(self, it, layer, mine)
                        out.extend(_hide(op) for op in mine)
                    continue
            fn(self, it, layer, out)
        return tuple(out)

    def inside(self, meta: Meta, fn):
        """``fn()`` with the state of a part whose meta is ``meta``: its own, else the one
        it is inside."""
        outer = self.state
        self.state = meta.state or outer
        try:
            return fn()
        finally:
            self.state = outer

    def group(self, it: Group, layer: str, out: list) -> None:
        items = self.inside(it.meta, lambda: self.items(it.items, layer))
        if it.clip is not None:
            items = (ClipOp(rect(*it.clip), items),)
        out.append(GroupOp("group", items, it.transform, it.meta, it.title, layer,
                           source=it, state=it.meta.state or self.state,
                           opacity=it.opacity))  # fmt: skip

    def use(self, it: Use, layer: str, out: list) -> None:
        c = it.component
        state = it.meta.state or self.state
        key = (id(c), layer, state)
        if key not in self.components:
            self.components[key] = self.inside(it.meta, lambda: self.items(c.items, layer))
        out.append(GroupOp("use", self.components[key], it.transform, it.meta,
                           it.title or c.title, layer, c.name, source=it,
                           state=state))  # fmt: skip

    def earth(self, it: Earth, layer: str, out: list) -> None:
        segs = tuple(s for a, b, c, e in earth_strokes(it) for s in (("M", a, b), ("L", c, e)))
        base = self.named(it)
        stroke = (base and base.stroke) or SOIL
        width = base.width if base and base.width is not None else self.sw * 0.5
        out.append(PathOp(segs, layer, stroke=stroke, width=width, source=it))

    def rect(self, it: Rect, layer: str, out: list) -> None:
        self.closed(it, rect(it.x, it.y, it.w, it.h, rx=it.rx), layer, out,
                    ("rect", it.x, it.y, it.w, it.h, it.rx))  # fmt: skip

    def circle(self, it: Circle, layer: str, out: list) -> None:
        self.closed(it, circle(it.cx, it.cy, it.r), layer, out, ("circle", it.cx, it.cy, it.r))

    def polygon(self, it: Polygon, layer: str, out: list) -> None:
        self.closed(it, polyline(it.points, closed=True), layer, out)
        if it.points:
            s = self.d.style(it, self.theme, state=self.state)
            self.gap_text(it, (*it.points, it.points[0]), s, layer, out)

    def polyline(self, it: Polyline, layer: str, out: list) -> None:
        s = self.d.style(it, self.theme, state=self.state)
        out.append(self.path(it, polyline(it.points), layer, s))
        self.gap_text(it, it.points, s, layer, out)

    def gap_text(self, it, points, s: Style, layer: str, out: list) -> None:
        """The text of a line type such as ``FENCE`` (``linetype_text``), in each gap along
        the line, in its stroke; a DXF file has it in the line type instead."""
        if not (s.linetype and s.stroke and not s.pattern):
            return
        found = linetype_text(s.linetype)
        width = s.width if s.width is not None else self.sw
        if found is None or width <= 0:
            return
        text, size = found
        for x, y, turn in gap_stations(points, linetype_pattern(s.linetype), width):
            out.append(self.text(x, y, text, size * width, s.stroke, "middle", turn, layer, it))

    def curve(self, it: Curve, layer: str, out: list) -> None:
        p = [(float(x), float(y)) for x, y in it.points]
        segs = (("M", *p[0]), *(("C", *p[i], *p[i + 1], *p[i + 2]) for i in range(1, len(p), 3)))
        out.append(self.path(it, segs, layer, self.d.style(it, self.theme, state=self.state)))

    def arc(self, it: Arc, layer: str, out: list) -> None:
        x, y = it.point(it.start)
        segs = (("M", x, y), ("A", float(it.cx), float(it.cy), float(it.r), float(it.start),
                              it.sweep))  # fmt: skip
        out.append(self.path(it, segs, layer, self.d.style(it, self.theme, state=self.state)))

    def line(self, it: Line, layer: str, out: list) -> None:
        s = self.d.style(it, self.theme, state=self.state)
        width = s.width if s.width is not None else self.sw
        size = max(width * 6, self.d.font * 0.6)  # an arrowhead's length
        a = arrow_shaft(it, size)
        segs = (("M", float(a.x1), float(a.y1)), ("L", float(a.x2), float(a.y2)))
        out.append(self.path(it, segs, layer, s, element=("line", a.x1, a.y1, a.x2, a.y2)))
        self.gap_text(it, ((it.x1, it.y1), (it.x2, it.y2)), s, layer, out)
        for head in arrowheads(it, size):
            out.append(PathOp(polyline(head, closed=True), layer, fill=s.stroke, source=it,
                              role="arrow"))  # fmt: skip

    def ring(self, it: Ring, layer: str, out: list) -> None:
        mid, band = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
        cx, cy = it.cx, it.cy

        def part(r: float, role: str, **look) -> PathOp:
            return PathOp(circle(cx, cy, r), layer, source=it, role=role,
                          element=("circle", cx, cy, r), **look)  # fmt: skip

        parts = [part(it.r_inner, "bore", fill=it.bore),
                 part(mid, "band", stroke=it.stroke, width=band)]  # fmt: skip
        if it.edge:
            parts += [part(r, "edge", stroke=it.edge, width=self.sw * 0.6)
                      for r in (it.r_outer, it.r_inner)]  # fmt: skip
        out.append(GroupOp("shape", tuple(parts), meta=it.meta, title=it.title, layer=layer,
                           source=it))  # fmt: skip

    def picture(self, it: Picture, layer: str, out: list) -> None:
        box = (float(it.x), float(it.y), float(it.w), float(it.h))
        out.append(ImageOp(*box, it.data, layer, source=it, pdf=it.pdf))

    def label(self, it: Text, layer: str, out: list) -> None:
        s = self.d.style(it, self.theme, state=self.state)
        op = self.text(it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate, layer, it,
                       it.valign, it.line_spacing, it.face)  # fmt: skip
        halo = it.halo or s.halo  # the label's own halo first, then its style's
        if halo:
            width = it.halo_width if it.halo else s.halo_width
            op = replace(op, halo=halo, halo_width=width or it.size * _HALO_FRACTION)
        bg, shadow = s.background, s.shadow
        box = label_box(op, bg) if bg is not None else None
        if shadow is not None:  # under the background, or under the letters with none
            dx = it.size * SHADOW_FRACTION if shadow.dx is None else shadow.dx
            dy = it.size * SHADOW_FRACTION if shadow.dy is None else shadow.dy
            if box is not None and bg is not None:
                moved = [(x + dx, y + dy) for x, y in box]
                out.append(PathOp(polyline(moved, closed=True), layer, shadow.color, bg.opacity,
                                  source=it, role="shadow"))  # fmt: skip
            else:
                out.append(replace(op, x=op.x + dx, y=op.y + dy, color=shadow.color, halo="",
                                   source=None))  # fmt: skip
        if box is not None and bg is not None:
            width = (bg.width if bg.width is not None else self.sw) if bg.stroke else 0.0
            out.append(PathOp(polyline(box, closed=True), layer, bg.fill, bg.opacity, bg.stroke,
                              width, source=it, role="background"))  # fmt: skip
        out.append(op)

    def symbolized(self, it, layer: str, out: list) -> None:
        """A shape whose style has a symbol: each of its layers, bottom to top, then the
        shape's hatch and arrowheads, as one shape drawn in parts."""
        s = self.d.style(it, self.theme, state=self.state)
        closed = isinstance(it, (Rect, Circle, Polygon))
        width = s.width if s.width is not None else self.sw
        size = max(width * 6, self.d.font * 0.6)  # an arrowhead's length
        shaft = arrow_shaft(it, size) if isinstance(it, Line) else it
        own, element = _segments(shaft)
        points = shape_points(shaft)
        parts: list = []
        for sym, moved in symbol_parts(s.symbol or (), points, closed, type(it).__name__):
            fill, opacity, stroke, width, dash, _ = self.look(layer_style(sym))
            if isinstance(moved, Pieces):  # markers, hashes, an arrow: one path of them all
                if moved.runs:
                    segs = tuple(g for run, shut in moved.runs for g in polyline(run, closed=shut))
                    filled = moved.closed
                    parts.append(PathOp(segs, layer, fill if filled else None,
                                        opacity if filled else None, stroke, width, dash, it,
                                        "symbol"))  # fmt: skip
                continue
            elem: tuple
            segs, elem = (own, element) if moved is None else (polyline(moved, closed=closed), ())
            if moved is not None and isinstance(it, Circle):  # a circle moved is a circle
                r = max(it.r + getattr(sym, "offset", 0.0), 0.0)
                segs, elem = circle(it.cx, it.cy, r), ("circle", it.cx, it.cy, r)
            parts.append(PathOp(segs, layer, fill if closed else None, opacity if closed else None,
                                stroke, width, dash, it, "symbol", "", elem))  # fmt: skip
        if closed:
            self.hatch(it, s, layer, parts)
        if isinstance(it, Line) and it.arrow:
            tip = _top_stroke(s.symbol) or s.stroke
            for head in arrowheads(it, size):
                parts.append(PathOp(polyline(head, closed=True), layer, fill=tip, source=it,
                                    role="arrow"))  # fmt: skip
        out.append(GroupOp("shape", tuple(parts), meta=getattr(it, "meta", NO_META),
                           title=getattr(it, "title", ""), layer=layer, source=it))  # fmt: skip

    def named(self, it) -> Style | None:
        """What a shape's named style sets (the theme's over the drawing's), or None."""
        name = getattr(it, "style", "")
        if not name:
            return None
        base, themed = self.d.styles.get(name), self.theme.get(name) if self.theme else None
        return themed.over(base or Style()) if themed is not None else base

    def dim(self, it: Dim, layer: str, out: list) -> None:
        font = it.size or self.d.font
        line, ext, ticks, _ = dim_geometry(it, self.d.font)
        strokes = (line, *ext, *ticks)
        segs = tuple(s for a, b, c, e in strokes for s in (("M", a, b), ("L", c, e)))
        base = self.named(it)
        if base is None:
            stroke, width, color = MUTED, self.sw, MUTED
            dash: tuple[float, ...] = ()
        else:
            stroke = base.stroke or MUTED
            width = base.width if base.width is not None else self.sw
            dash = dash_pattern(base, width, self.sw) if base.dash or base.linetype else ()
            color = base.color or MUTED
        out.append(PathOp(segs, layer, stroke=stroke, width=width, dash=dash, source=it))
        for text, tx, ty, rot in dim_texts(it, self.d.font):
            out.append(self.text(tx, ty, text, font, color, "middle", rot, layer, it))

    def look(self, s: Style) -> tuple:
        """A style as a path draws it: fill, opacity, stroke, width and dash pattern; drawings
        hold many shapes in few styles, so each is worked out once (by identity: styles come
        from ``Drawing.style``'s cache, and the one kept here can't be freed and its id reused)."""
        found = self.looks.get(id(s))
        if found is None:
            width = s.width if s.width is not None else self.sw
            dash = dash_pattern(s, width, self.sw) if s.stroke else ()
            found = self.looks[id(s)] = (s.fill, s.opacity, s.stroke, width, dash, s)
        return found

    def path(self, it, segments, layer: str, s: Style, closed: bool = False,
             element: tuple = ()) -> PathOp:  # fmt: skip
        fill, opacity, stroke, width, dash, _ = self.looks.get(id(s)) or self.look(s)
        if not closed:
            fill = opacity = None
        return PathOp(segments, layer, fill, opacity, stroke, width, dash, it, "", "", element)

    def closed(self, it, segments, layer: str, out: list, element: tuple = ()) -> None:
        """A closed shape and, after it, its hatch's strokes."""
        s = self.d.style(it, self.theme, state=self.state)
        out.append(self.path(it, segments, layer, s, closed=True, element=element))
        self.hatch(it, s, layer, out)

    def hatch(self, it, s: Style, layer: str, out: list) -> None:
        """A closed shape's hatch strokes, if its look has a hatch."""
        if s.hatch is None:
            return
        segs = hatch_segments(hatch_outline(it), s.hatch, units=self.d.units, dot=self.sw * 0.5)
        if segs:
            color, width = hatch_look(self.d, s)
            strokes = tuple(p for a, b, c, e in segs for p in (("M", a, b), ("L", c, e)))
            out.append(PathOp(strokes, layer, stroke=color, width=width, source=it, role="hatch",
                              hatch=s.hatch.pattern.upper()))  # fmt: skip

    @staticmethod
    def text(x, y, value, size, color, anchor, rotate, layer, source, valign="middle",
             line_spacing=LINE_SPACING, face="") -> TextOp:  # fmt: skip
        rows = tuple(baselines(value, size, valign=valign, line_spacing=line_spacing))
        return TextOp(x, y, value, rows, size, color or "#000000", anchor, rotate, layer, source,
                      face=face)  # fmt: skip


def gap_stations(
    points: Sequence[tuple[float, float]], pattern: tuple[float, ...], width: float
) -> list[tuple[float, float, float]]:
    """Where a line type's text goes along a line: the middle of the first gap of each repeat
    of ``pattern`` (in multiples of ``width``) that the line holds whole, as x, y and the
    text's turn (counter-clockwise, as ``Text.rotate``), kept upright.

    Parameters
    ----------
    points
        The line's points in order, two or more.
    pattern
        The line type's repeat, as ``linetype_pattern`` gives it.
    width
        The line's width.

    Returns
    -------
    list[tuple[float, float, float]]
        Each text's center and turn.

    Examples
    --------
    >>> gap_stations([(0, 0), (100, 0)], (24.0, -8.0), 1.0)
    [(28.0, 0.0, 0.0), (60.0, 0.0, 0.0), (92.0, 0.0, 0.0)]
    """
    gaps = [i for i, v in enumerate(pattern) if v < 0]
    if not gaps or len(points) < 2:
        return []
    first = gaps[0]
    repeat = sum(abs(v) for v in pattern) * width
    half = abs(pattern[first]) * width / 2
    middle = sum(abs(v) for v in pattern[:first]) * width + half
    total = line_length(points)
    out = []
    n = 0
    while middle + n * repeat + half <= total:
        (x, y), heading = point_along(points, middle + n * repeat)
        turn = -heading % 360  # page degrees run clockwise, a text's turn counter-clockwise
        if 90 < turn <= 270:  # upright, never upside down
            turn -= 180
        elif turn > 270:
            turn -= 360
        out.append((round(x, 9) + 0.0, round(y, 9) + 0.0, turn + 0.0))  # no float dust
        n += 1
    return out


def _hide(op):
    """A primitive, or a shape drawn in parts, marked hidden."""
    if isinstance(op, GroupOp):
        return replace(op, items=tuple(_hide(o) for o in op.items))
    return replace(op, hidden=True)


_STYLED = frozenset((Rect, Circle, Polygon, Polyline, Curve, Arc, Line, Text))
_SYMBOLIZED = frozenset((Rect, Circle, Polygon, Polyline, Curve, Arc, Line))


def _top_stroke(symbol) -> str | None:
    """The color of a symbol's top line, for a line's arrowheads."""
    return next((lay.stroke for lay in reversed(symbol) if lay.stroke), None)


def _segments(it) -> tuple[tuple, tuple]:
    """A shape's own path segments, and its element (a rect, circle or line as made)."""
    if isinstance(it, Rect):
        return rect(it.x, it.y, it.w, it.h, rx=it.rx), ("rect", it.x, it.y, it.w, it.h, it.rx)
    if isinstance(it, Circle):
        return circle(it.cx, it.cy, it.r), ("circle", it.cx, it.cy, it.r)
    if isinstance(it, Polygon):
        return polyline(it.points, closed=True), ()
    if isinstance(it, Polyline):
        return polyline(it.points), ()
    if isinstance(it, Line):
        segs = (("M", float(it.x1), float(it.y1)), ("L", float(it.x2), float(it.y2)))
        return segs, ("line", it.x1, it.y1, it.x2, it.y2)
    if isinstance(it, Curve):
        p = [(float(x), float(y)) for x, y in it.points]
        return (("M", *p[0]), *(("C", *p[i], *p[i + 1], *p[i + 2])
                                for i in range(1, len(p), 3))), ()  # fmt: skip
    x, y = it.point(it.start)  # an Arc
    return (("M", x, y), ("A", float(it.cx), float(it.cy), float(it.r), float(it.start),
                          it.sweep)), ()  # fmt: skip


def _mark(self: _Lowering, it, layer: str, out: list) -> None:
    """An anchor or slot: a group of nothing, which SVG writes as data and other outputs skip."""
    out.append(GroupOp("anchor" if isinstance(it, Anchor) else "slot", (), layer=layer,
                       title=it.title, source=it))  # fmt: skip


# How each kind of shape is lowered: the one place that knows them all.
_DRAW = {Anchor: _mark, Slot: _mark, Group: _Lowering.group, Use: _Lowering.use,
         Earth: _Lowering.earth, Rect: _Lowering.rect, Circle: _Lowering.circle,
         Polygon: _Lowering.polygon, Polyline: _Lowering.polyline, Curve: _Lowering.curve,
         Arc: _Lowering.arc, Line: _Lowering.line,
         Ring: _Lowering.ring, Text: _Lowering.label, Dim: _Lowering.dim,
         Picture: _Lowering.picture}  # fmt: skip
