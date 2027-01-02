"""What a drawing is made of: shapes, groups, and components placed with ``Use``.

Coordinates are drawing units (millimeters unless the drawing says otherwise), x to the right
and y down from the top-left, as in SVG. Each shape's look comes from its named ``style`` in the
drawing, overridden by any of ``fill``, ``stroke``, ``width`` and ``dash`` set on the shape.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any, Literal

from ..errors import ICTDesignError
from .transform import IDENTITY, Transform

ArrowEnds = Literal["", "start", "end", "both"]  # which ends of a line take an arrowhead


@dataclass(frozen=True, slots=True, repr=False)
class Meta:
    """What a part is, for interactive pages and cross-references: an ``id`` unique in the
    drawing, a ``kind`` (``"port"``, ``"conduit"``, …) and string ``data``. The SVG output
    writes them as ``data-id``, ``data-kind`` and ``data-<key>`` attributes.

    ``state`` is the state the part is drawn in (``"up"``, ``"off"``, ``"pressed"``): the
    shapes in it take their named style's look for that state, ``"<style>:<state>"`` in the
    drawing's styles (see ``draw.states``), in every output. SVG writes it as ``data-state``,
    so a page's stylesheet (``draw.states.state_css``) can show another state without a
    redraw. ``state_label`` says the state in words (``"Link up"``), so it is never told by
    color alone: SVG adds it to the part's title and writes it as ``data-state-label``; it
    defaults to the state's name.

    ``href`` links the part somewhere: a web page, an email address or another page of the
    document (``"#T-101"``, a page's ``Drawing.anchor``). SVG wraps the part in ``<a>`` and PDF
    puts a link annotation over it; ``draw.links.check_href`` says what is allowed, and a
    ``LinkError`` is raised here for anything else.

    ``part_of`` is the id of the part that this one is drawn for, in the same group: a device's
    ports and its name are part of the device. ``joins`` are the ids of the parts that a line runs
    between, as a cord's ports. An animation that moves a part takes its own along, and shows a
    cord while all that it joins is in place (``draw.animate``). No output writes them."""

    id: str = ""
    kind: str = ""
    data: tuple[tuple[str, str], ...] = ()
    state: str = ""
    state_label: str = ""
    href: str = ""
    part_of: str = ""
    joins: tuple[str, ...] = ()

    def __post_init__(self):
        if self.href:
            from .links import check_href

            check_href(self.href)

    @staticmethod
    def of(id: str = "", kind: str = "", **data: object) -> Meta:
        """A meta with ``data`` given as keywords, each value written as a string; the
        keywords ``state``, ``state_label`` and ``href`` set those fields instead."""
        state, label = str(data.pop("state", "")), str(data.pop("state_label", ""))
        href = str(data.pop("href", ""))
        return Meta(id, kind, tuple([(k, str(v)) for k, v in data.items()]), state, label, href)

    def __bool__(self) -> bool:
        return bool(self.id or self.kind or self.data or self.state or self.href)

    def __repr__(self) -> str:  # the state and link only when there are some
        state = (f", state={self.state!r}" if self.state else "") + (
            f", state_label={self.state_label!r}" if self.state_label else "")  # fmt: skip
        link = f", href={self.href!r}" if self.href else ""
        ties = (f", part_of={self.part_of!r}" if self.part_of else "") + (
            f", joins={self.joins!r}" if self.joins else "")  # fmt: skip
        return f"Meta(id={self.id!r}, kind={self.kind!r}, data={self.data!r}{state}{link}{ties})"


@dataclass(frozen=True, slots=True)
class Hatch:
    """How a closed shape (a ``Rect``, ``Circle`` or ``Polygon``) is hatched: ``"SOLID"`` or a
    named pattern such as ``"ANSI31"``, ``"AR-CONC"`` or ``"EARTH"``, at ``scale`` (1 is
    AutoCAD's metric size, in millimeters) and turned by ``angle`` degrees, with an AutoCAD
    color index (None: the layer's color in CAD, the outline's elsewhere).

    DXF writes a native, editable HATCH. SVG, PDF and PNG draw the patterns
    ``draw.hatches()`` lists as strokes over the shape's fill, lined up with the DXF; a solid
    hatch is the fill there."""

    pattern: str = "SOLID"
    scale: float = 1.0
    color: int | None = None
    angle: float = 0.0
    outline: bool = False  # also draw the boundary, e.g. so CAD can snap to a bar's center


_BACKGROUNDS = ("rect", "round", "ellipse")


@dataclass(frozen=True, slots=True)
class TextBackground:
    """A shape behind a label, as a QGIS text background is: a ``"rect"``, a ``"round"``ed
    rectangle or an ``"ellipse"`` round the text's box, ``padding`` past it (None: a quarter of
    the text's size), in ``fill`` at ``opacity`` with a ``stroke`` of ``width`` if one is given.
    It turns with the text."""

    shape: str = "rect"
    fill: str | None = "#ffffff"
    stroke: str | None = None
    width: float | None = None
    padding: float | None = None
    opacity: float | None = None

    def __post_init__(self):
        if self.shape not in _BACKGROUNDS:
            raise ICTDesignError(f"A text background is one of {', '.join(_BACKGROUNDS)}, "
                             f"not {self.shape!r}.")  # fmt: skip
        if self.padding is not None and self.padding < 0:
            raise ICTDesignError(f"A text background's padding can't be negative, not "
                             f"{self.padding!r}.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class TextShadow:
    """A drop shadow under a label: the label's background, or its letters when it has none,
    drawn again in ``color``, moved ``dx`` across and ``dy`` down the page (None: a tenth of
    the text's size each way)."""

    color: str = "#a0aec0"
    dx: float | None = None
    dy: float | None = None


@dataclass(frozen=True, slots=True)
class Material:
    """How a style's parts look in 3D: their surface ``color`` (CSS hex, or red, green and blue
    from 0 to 1 as IFC writes them: ``(0.82, 0.86, 0.9)``), ``transparency``
    (0 opaque to 1 clear) and the color of their ``edges`` in a model view (None: the surface
    color, darkened). One style file then colors the 2D drawings, ``ifc.view.model_view`` and
    the IFC writer's ``IfcSurfaceStyle``."""

    color: str | tuple[float, float, float] = "#999999"
    transparency: float = 0.0
    edges: str | None = None

    def __post_init__(self):
        if not 0 <= self.transparency <= 1:
            raise ICTDesignError(f"A material's transparency is from 0 to 1, not "
                                 f"{self.transparency!r}.")  # fmt: skip
        c = self.color
        if isinstance(c, list | tuple):
            if not (len(c) == 3 and all(isinstance(v, int | float) and 0 <= v <= 1 for v in c)):
                raise ICTDesignError(f"A material's color as numbers is red, green and blue "
                                     f"from 0 to 1, not {c!r}.")  # fmt: skip
            object.__setattr__(self, "color", tuple(float(v) for v in c))
        elif not (isinstance(c, str) and c.startswith("#") and len(c) in (4, 7)):
            raise ICTDesignError(f"A material's color is a CSS hex color, or red, green and "
                                 f"blue from 0 to 1, not {c!r}.")  # fmt: skip

    def rgb(self) -> tuple[float, float, float]:
        """The color as red, green and blue from 0 to 1, as IFC takes them.

        Returns
        -------
        tuple[float, float, float]
            The channels.

        Examples
        --------
        >>> Material("#ff8000").rgb()
        (1.0, 0.502, 0.0)
        """
        if isinstance(self.color, tuple):
            r, g, b = self.color
            return r, g, b
        h = self.color.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (round(int(h[i : i + 2], 16) / 255, 3) + 0.0 for i in (0, 2, 4))
        return r, g, b


@dataclass(frozen=True, slots=True)
class Style:
    """A named look. ``None`` leaves a value to the next style down (the drawing's, then the
    built-in default); colors are CSS hex strings. ``layer`` puts the shapes drawn in this style
    on a layer, as a CAD layer carries a look: a shape's own ``layer`` comes first, then its
    style's, then its group's (see ``Drawing.layer_of``).

    ``linetype`` draws a line in a named line type, by its AutoCAD name (``"DASHED"``,
    ``"CENTER"``, ``"PHANTOM"``, …; ``draw.linetypes()`` lists them) and to ISO 128-2
    proportions: its dashes and gaps are multiples of the line's width, so a thicker line has
    longer dashes, as on a drawing to standard. It wins over ``dash``, which draws the library's
    own short dash, scaled by the drawing's ``stroke``.

    ``visible`` False leaves the shapes out of every output, or in SVG writes them hidden, so
    a state can show them (a seated transceiver, a pressed button's glow). ``animation`` names
    one of ``draw.states.animations()`` (``"blink"``, ``"pulse"``): SVG pages run it from
    ``draw.states.state_css``; PDF, DXF and PNG draw the still look.
    ``pattern`` gives a line's dashes as lengths in drawing units, a dash then a gap, repeated
    (``(6, 2, 1, 2)``), and wins over ``linetype`` and ``dash``; DXF writes it as a line type
    of its own. ``symbol`` draws each shape in this style as a stack of symbol layers instead
    of one fill and stroke (``draw.symbols``: a casing under a band under a centerline).

    For text, ``halo`` and ``halo_width`` give every label in the style a halo, as
    ``Text.halo`` gives one label (the label's own wins); ``background`` puts a shape behind
    each (``TextBackground``) and ``shadow`` a drop shadow under it (``TextShadow``).

    ``scales`` (``(a, b)``) shows the shapes on a sheet view only at scales from 1:a to 1:b
    (``(1, 100)``: at 1:100 and larger, as detail that would clutter a 1:200 plan), as
    QGIS's scale-dependent visibility does. On a page the interactive script does the same as a
    person zooms, at 96 pixels to an inch of paper; any other drawing shows them always.
    ``material`` (``Material``) gives the parts their look in 3D."""

    fill: str | None = None
    stroke: str | None = None
    width: float | None = None  # stroke width, drawing units; None: the drawing's stroke
    dash: bool | None = None
    color: str | None = None  # text color
    hatch: Hatch | None = None  # CAD fill for closed shapes
    cad_color: bool | None = (
        None  # carry the stroke, or a solid hatch's fill, into CAD as a true color
    )
    opacity: float | None = None  # of the fill, 0 to 1; a transparent solid hatch in DXF
    layer: str | None = None  # the layer of shapes in this style that name none of their own
    linetype: str | None = None  # a named line type ("CENTER"); see ``draw.linetypes()``
    visible: bool | None = None  # False: not drawn (SVG: written hidden, for a state to show)
    animation: str | None = None  # a CSS animation for SVG pages: ``draw.states.animations()``
    pattern: tuple[float, ...] | None = None  # dash, gap, … in drawing units; wins over linetype
    symbol: tuple | None = None  # symbol layers, bottom to top: see ``draw.symbols``
    halo: str | None = None  # text: a color round the letters, under them
    halo_width: float | None = None  # text: how far the halo reaches; None for an eighth of size
    background: TextBackground | None = None  # text: a shape behind each label
    shadow: TextShadow | None = None  # text: a drop shadow under each label
    scales: tuple[float, float] | None = None  # shown from 1:a to 1:b only
    material: Material | None = None  # 3D: model views and IFC surface styles

    def over(self, base: Style) -> Style:
        """This style with ``base`` filling what it leaves unset."""
        pairs = zip(_fields(self), _fields(base), strict=True)
        return Style(*(mine if mine is not None else theirs for mine, theirs in pairs))


def _fields(s: Style) -> tuple:
    return (s.fill, s.stroke, s.width, s.dash, s.color, s.hatch, s.cad_color, s.opacity, s.layer,
            s.linetype, s.visible, s.animation, s.pattern, s.symbol, s.halo, s.halo_width,
            s.background, s.shadow, s.scales, s.material)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Rect:
    """A rectangle from its top-left corner (``x``, ``y``), width ``w`` and height ``h``, with
    rounded corners of radius ``rx``, its fill, stroke and stroke width (None takes the
    theme's), layer, title (a tooltip in SVG), style class, dash and metadata."""

    x: float
    y: float
    w: float
    h: float
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    rx: float = 0.0
    layer: str = "0"
    title: str = ""
    style: str = ""
    dash: bool | None = None
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Circle:
    """A circle centered at (``cx``, ``cy``) with radius ``r``, with its fill, stroke and stroke
    width (None takes the theme's), layer, title (a tooltip in SVG), style class, dash and
    metadata."""

    cx: float
    cy: float
    r: float
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    dash: bool | None = None
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Ring:
    """A tube wall between two radii, with its bore filled: a conduit, duct or tube in
    section. ``stroke`` is the color of the wall (``color`` is its old name); ``edge`` outlines
    both radii so a light wall still shows; ``cad_color`` carries the wall color into CAD."""

    cx: float
    cy: float
    r_outer: float
    r_inner: float
    stroke: str
    bore: str = "#fcfcfb"
    layer: str = "0"
    title: str = ""
    edge: str | None = None
    cad_color: bool = False
    meta: Meta = Meta()
    style: str = ""  # only names a CSS class (``to_svg(classes=True)``); colors are above


@dataclass(frozen=True, slots=True)
class Polygon:
    """A closed outline through ``points``."""

    points: tuple[tuple[float, float], ...]
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Polyline:
    """An open path through ``points``, e.g. a cable's route or a leader."""

    points: tuple[tuple[float, float], ...]
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Curve:
    """A smooth open path of cubic Bézier pieces: a cord, a cable's sweep into a manager.
    ``points`` is its start, then each piece's two control points and its end, so 1 + 3n
    points for n pieces. SVG and PDF draw the curves as they are, PNG through many short
    lines, and DXF as a spline through the same control points."""

    points: tuple[tuple[float, float], ...]
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    meta: Meta = Meta()

    def __post_init__(self):
        if len(self.points) < 4 or (len(self.points) - 1) % 3:
            raise ICTDesignError(f"A Curve takes 1 + 3n points (a start, then two control points "
                             f"and an end for each piece), not {len(self.points)}.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Arc:
    """Part of a circle from ``start`` to ``end`` degrees, counter-clockwise as seen on the
    page, with 0 pointing right."""

    cx: float
    cy: float
    r: float
    start: float
    end: float
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    style: str = ""
    meta: Meta = Meta()
    title: str = ""

    def point(self, degrees: float) -> tuple[float, float]:
        t = math.radians(degrees)
        return self.cx + self.r * math.cos(t), self.cy - self.r * math.sin(t)

    @property
    def sweep(self) -> float:
        return (self.end - self.start) % 360 or 360.0


@dataclass(frozen=True, slots=True)
class Line:
    """A straight line; ``stroke`` is its color (``color`` is its old name)."""

    x1: float
    y1: float
    x2: float
    y2: float
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    arrow: ArrowEnds = ""
    style: str = ""
    meta: Meta = Meta()
    title: str = ""


@dataclass(frozen=True, slots=True)
class Text:
    """Text set in IBM Plex Sans, or IBM Plex Math with a ``face`` of ``"math"``, as equations
    are (``draw.text``). A newline starts a new line, ``line_spacing``
    times ``size`` below. ``anchor`` places the lines across from ``x``; ``valign`` places
    them up and down from ``y``: by the top of the capitals on the first line (``top``), the
    middle of the text from there to the last baseline (``middle``), the last baseline
    (``bottom``) or the first baseline (``baseline``). A ``halo`` color draws a band round
    the letters, under them, ``halo_width`` wide (an eighth of ``size`` when 0), so a label
    reads over a busy drawing, as a text buffer does in QGIS."""

    x: float
    y: float
    text: str
    size: float  # drawing units, the em height
    color: str | None = None
    anchor: str = "middle"  # start, middle, end
    rotate: float = 0.0  # degrees, counter-clockwise as read on the page
    layer: str = "0"
    style: str = ""
    meta: Meta = Meta()
    valign: str = "middle"  # top, middle, bottom, baseline
    line_spacing: float = 1.2  # baseline to baseline, in multiples of size
    title: str = ""
    halo: str | None = None  # a color round the letters, e.g. "#ffffff"
    halo_width: float = 0.0  # drawing units past the letters; 0 for an eighth of size
    face: str = ""  # the font: "" for text, "math" for an equation


@dataclass(frozen=True, slots=True)
class Dim:
    """A linear dimension between two points, drawn offset to one side. Its text is ``size``
    (the drawing's ``font`` when not set). A named ``style`` gives its lines and text a look
    like a ``Line`` and ``Text`` have; without one they are muted. It goes on the standard
    ``dimensions`` layer.

    A text with a second unit in parentheses, ``3'-6" (1067 mm)``, takes two rows, one on each
    side of the line, when it is too long for the line. ``stack`` decides it for this dimension:
    True for two rows, False for one. A DXF dimension always has one."""

    x1: float
    y1: float
    x2: float
    y2: float
    text: str
    offset: float  # positive is up (horizontal) or right (vertical)
    vertical: bool = False
    layer: str = "dimensions"
    style: str = ""
    title: str = ""
    meta: Meta = Meta()
    size: float | None = None  # the text's em height; None is the drawing's font
    stack: bool | None = None  # a second unit across the line; None is when it doesn't fit


@dataclass(frozen=True, slots=True)
class Earth:
    """Soil in the CAD "EARTH" style over a rectangle, leaving out the holes (rectangles):
    alternating tiles of three horizontal and three vertical strokes. In DXF it is a native
    EARTH hatch, so CAD users can edit it. It goes on the standard ``spaces`` layer. A named
    ``style`` can set its stroke color and width."""

    x: float
    y: float
    w: float
    h: float
    holes: tuple[tuple[float, float, float, float], ...] = ()
    tile: float = 25.0
    layer: str = "spaces"
    style: str = ""
    title: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Group:
    """Shapes moved, turned or scaled together. ``layer``, when set, is given to children
    left on layer "0".

    ``clip`` (x, y, width, height, in the group's own coordinates) shows only what is inside
    that rectangle, as a cropped view on a sheet does. SVG, PDF and PNG clip the shapes as
    they are, so a shape cut by the edge keeps its title and meta; DXF has no clip, so it
    cuts the geometry there.

    ``opacity``, from 0 to 1, shows the group see-through as one picture, so shapes in it that
    lie on each other don't show through each other. PDF gives it to each shape by itself, and
    DXF draws the group solid."""

    items: tuple = ()
    transform: Transform = IDENTITY
    title: str = ""
    layer: str = ""
    meta: Meta = Meta()
    clip: tuple[float, float, float, float] | None = None
    opacity: float | None = None

    def __post_init__(self) -> None:
        if self.opacity is not None and not 0 <= self.opacity <= 1:
            raise ICTDesignError(f"A group's opacity is from 0 to 1, not {self.opacity!r}.")


@dataclass(frozen=True, slots=True)
class Component:
    """A part drawn once, in its own coordinates, and placed many times with ``Use``: a 1U
    panel, a connector, a duct bundle. SVG writes it once in ``<defs>``; DXF makes it a block.
    ``name`` must be unique in the drawing."""

    name: str
    items: tuple = ()
    title: str = ""


@dataclass(frozen=True, slots=True)
class Use:
    """A component placed by ``transform``."""

    component: Component
    transform: Transform = IDENTITY
    title: str = ""
    layer: str = ""
    meta: Meta = Meta()


Gender = Literal["", "female", "male"]  # a port or jack is female, a plug male


@dataclass(frozen=True, slots=True)
class Anchor:
    """A connection point on a part: where a plug, cord or mating part connects. It draws
    nothing; SVG writes it as data for a page (``data-anchor`` and the rest), and
    ``draw.anchors`` lists anchors in drawing coordinates and checks a proposed connection.

    ``direction`` is the way a plug leaves it, in degrees counter-clockwise on the page with 0
    pointing right (a port on a front panel faces the viewer; draw it 270, down the page, for
    the cord to drop). ``connector`` is what it is, by NetBox port type (``"lc"``,
    ``"lc-apc"``, ``"8p8c"``, ``"sfp28"``); ``accepts`` the connectors it mates with, where
    that is more than its own; ``gender`` ``"female"`` for a port or jack and ``"male"`` for a
    plug; ``polarity`` a duplex position, ``"A"`` or ``"B"``, which meets the other one, as
    transmit meets receive in TIA-568."""

    name: str
    x: float
    y: float
    direction: float = 0.0
    connector: str = ""
    gender: Gender = ""
    accepts: tuple[str, ...] = ()
    polarity: str = ""
    layer: str = "0"
    title: str = ""


@dataclass(frozen=True, slots=True)
class Slot:
    """A place on a part that takes another part: a rack unit, a transceiver cage, a cassette
    bay. ``accepts`` names the kinds of part that fit (their ``Meta.kind``, or a form factor
    such as ``"1u"`` or ``"sfp"``); empty takes any. It draws nothing; SVG writes it as an
    unfilled rectangle with ``data-slot`` and ``data-accepts``, for a page to drop on."""

    name: str
    x: float
    y: float
    w: float
    h: float
    accepts: tuple[str, ...] = ()
    layer: str = "0"
    title: str = ""


@dataclass(frozen=True, slots=True)
class Picture:
    """A photo or other picture made of pixels, stretched over the rectangle from its top-left
    corner. ``data`` is a PNG or JPEG file's bytes: ``draw.graphics.read_graphic`` reads one
    from a file and keeps its credit with it.

    SVG and PDF carry the file, and PNG draws it. A DXF can't hold a picture, so it names a file
    beside it (``draw.dxf.dxf_pictures``), which ``Drawing.save`` writes too."""

    x: float
    y: float
    w: float
    h: float
    data: bytes = field(repr=False)
    layer: str = "0"
    title: str = ""
    meta: Meta = Meta()

    def __post_init__(self):
        from .pictures import size_px

        size_px(self.data)  # refuses what isn't a picture

    @property
    def size_px(self) -> tuple[int, int]:
        """Its width and height in pixels."""
        from .pictures import size_px

        return size_px(self.data)

    @property
    def media_type(self) -> str:
        """``image/png`` or ``image/jpeg``."""
        from .pictures import media_type

        return media_type(self.data)

    @property
    def sha256(self) -> str:
        """What tells its file from any other: the SHA-256 of its bytes, in hexadecimal."""
        return hashlib.sha256(self.data).hexdigest()


SHAPES = (Rect, Circle, Ring, Polygon, Polyline, Curve, Arc, Line, Text, Dim, Earth, Picture)
MARKS = (Anchor, Slot)  # parts of a drawing that are data for a page, drawn by no output
STYLED = (Rect, Circle, Polygon, Polyline, Curve, Arc, Line, Text)


def own_style(it: Any) -> Style:
    """The look set on the shape itself.

    Parameters
    ----------
    it
        The shape.

    Returns
    -------
    Style
        Its look.
    """
    if isinstance(it, Line):
        return Style(stroke=it.stroke, width=it.width, dash=it.dash)
    if isinstance(it, Text):
        return Style(color=it.color)
    if isinstance(it, Ring):  # its colors are its own; ``style`` only names a CSS class
        return Style()
    return Style(fill=getattr(it, "fill", None), stroke=getattr(it, "stroke", None),
                 width=getattr(it, "width", None), dash=getattr(it, "dash", None))  # fmt: skip
