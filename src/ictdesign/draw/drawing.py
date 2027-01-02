"""A drawing: its frame, shapes, layers and named styles, and the walk every output shares."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from operator import attrgetter
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM
from .shapes import (
    Arc,
    Circle,
    Component,
    Curve,
    Dim,
    Earth,
    Group,
    Hatch,
    Line,
    Picture,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
    own_style,
)
from .transform import IDENTITY, Transform


class DrawingError(ICTDesignError):
    """A drawing, line type or component the library can't use."""


INK, MUTED, SOIL, PAPER = "#0b0b0b", "#52514e", "#9a9890", "#fcfcfb"
UNITS = ("mm", "in")
PAGE_PARTS = ("title", "scale-bar", "north-arrow", "legend")  # what a sheet has of its own


def hex6(color: str) -> str:
    """A CSS hex color as ``#rrggbb`` (``#abc`` is expanded), for outputs that need six digits.

    Parameters
    ----------
    color
        A CSS hex color, ``#rgb`` or ``#rrggbb``.

    Returns
    -------
    str
        The color as ``#rrggbb``.
    """
    c = color.lstrip("#")
    if len(c) in (3, 4):
        c = "".join(ch * 2 for ch in c[:3])
    return "#" + c[:6].lower()


class LayerError(ICTDesignError):
    """A layer name that the outputs cannot write."""


SEP = "/"  # between a parent layer's name and its sublayer's: "cabling/fiber"
_BAD = set("<>\\\":;?*|='`")  # characters CAD programs refuse in a layer name


@dataclass(frozen=True, slots=True)
class Layer:
    """A layer: shapes shown, hidden, printed and edited together in every output.

    A shape names its layer (``layer="cabling"``); a name with a slash (``"cabling/fiber"``)
    is a sublayer, hidden when its parent is. These settings, declared once in
    ``Drawing.layers``, are what each output understands of them:

    * ``color`` (an AutoCAD color index) and ``linetype``: DXF.
    * ``label``: the name a viewer shows (PDF and Inkscape), the DXF layer's description;
      empty gives the last part of the layer's name.
    * ``visible``: shown when the file is opened. Hidden layers are off in PDF and DXF and
      ``display="none"`` in SVG.
    * ``printable``: printed from PDF (whether shown or not) and plotted from DXF.
    * ``locked``: locked in Inkscape and DXF, and in the PDF viewer's layer panel.
    """

    color: int = 7
    linetype: str = ""
    label: str = ""
    visible: bool = True
    printable: bool = True
    locked: bool = False


# The layers drawings share, bottom to top, so every generated drawing names and stacks its
# content alike: a reader who hides "labels" in one drawing knows what to hide in the next.
STANDARD_LAYERS: dict[str, Layer] = {
    "frame": Layer(7, label="Frame and title block"),
    "spaces": Layer(8, label="Spaces"),
    "grid": Layer(8, label="Grid"),
    "underfloor": Layer(6, label="Underfloor pathways"),
    "equipment": Layer(5, label="Equipment"),
    "pathways": Layer(6, label="Pathways"),
    "power": Layer(1, label="Power"),
    "cabling": Layer(3, label="Cabling"),
    "labels": Layer(7, label="Labels"),
    "dimensions": Layer(2, label="Dimensions"),
    "checks": Layer(1, label="Checks"),
    "notes": Layer(7, label="Notes"),
}


# The layers of each discipline that draws over a plan: a parent layer and its sublayers, so a
# plan carries every overlay and each one switches on and off in PDF, SVG and DXF. They stack
# above the standard "cabling" layer and under "labels" (#419).
DISCIPLINE_LAYERS: dict[str, dict[str, Layer]] = {
    "av": {
        "av": Layer(4, label="Audiovisual"),
        "av/displays": Layer(4, label="Displays and screens"),
        "av/audio": Layer(4, label="Audio"),
        "av/video": Layer(4, label="Video"),
        "av/control": Layer(4, label="Control"),
        "av/infrastructure": Layer(4, label="A/V infrastructure"),
    },
    "security": {
        "security": Layer(1, label="Physical security"),
        "security/doors": Layer(1, label="Doors and hardware"),
        "security/access": Layer(1, label="Access control"),
        "security/video": Layer(1, label="Video surveillance"),
        "security/intrusion": Layer(1, label="Intrusion detection"),
        "security/perimeter": Layer(1, label="Perimeter"),
    },
}
_AFTER = "cabling"  # the standard layer the discipline layers stack above


def discipline_layers(*disciplines: str) -> dict[str, Layer]:
    """``Drawing.layers`` for the named disciplines (``av``, ``security``; all of them when
    none are named): each discipline's parent layer, then its sublayers.

    Parameters
    ----------
    *disciplines
        Disciplines to take, in any order.

    Returns
    -------
    dict[str, Layer]
        The layers by name, in the order of ``DISCIPLINE_LAYERS``.

    Examples
    --------
    >>> list(discipline_layers("security"))
    ['security', 'security/doors', 'security/access', 'security/video', 'security/intrusion']
    """
    unknown = [n for n in disciplines if n not in DISCIPLINE_LAYERS]
    if unknown:
        raise LayerError(f"No discipline {unknown[0]!r}; use one of "
                         f"{', '.join(DISCIPLINE_LAYERS)}.")  # fmt: skip
    out: dict[str, Layer] = {}
    for name, layers in DISCIPLINE_LAYERS.items():
        if not disciplines or name in disciplines:
            out |= layers
    return out


# The kinds of annotation. Each goes on a sublayer of what it annotates ("cabling/labels",
# "equipment/dimensions"), so it shows and hides with it; the top-level "labels", "dimensions"
# and "notes" layers hold what annotates the sheet as a whole (a title, a legend, a scale).
ANNOTATIONS = ("labels", "dimensions", "notes")


def annotation(layer: str, kind: str = "labels") -> str:
    """The sublayer of ``layer`` for its annotations of ``kind`` (labels, dimensions or notes).

    Parameters
    ----------
    layer
        The layer the annotations belong to.
    kind
        ``labels``, ``dimensions`` or ``notes``.

    Returns
    -------
    str
        The sublayer's name.

    Examples
    --------
    >>> annotation("cabling"), annotation("spaces/clearances", "dimensions")
    ('cabling/labels', 'spaces/clearances/dimensions')
    """
    if kind not in ANNOTATIONS:
        raise LayerError(f"No annotation kind {kind!r}; use one of {', '.join(ANNOTATIONS)}.")
    return f"{check_layer_name(layer)}{SEP}{kind}"


def standard_layers(*names: str, **extra: Layer) -> dict[str, Layer]:
    """``Drawing.layers`` for the named standard layers (all of them when none are named), in
    the standard order, then the ``extra`` ones in the order given.

    A discipline's name (``av``, ``security``) takes its layers from ``discipline_layers``,
    stacked above ``cabling`` and under ``labels``; naming no layers takes none of them.

    Parameters
    ----------
    *names
        Standard layers and disciplines to take, in any order; all standard layers when none
        are named.
    **extra
        More layers, by name.

    Returns
    -------
    dict[str, Layer]
        The layers by name.

    Examples
    --------
    >>> list(standard_layers("labels", "cabling"))
    ['cabling', 'labels']
    >>> list(standard_layers("spaces", "av", "labels"))[:3]
    ['spaces', 'av', 'av/displays']
    """
    unknown = [n for n in names if n not in STANDARD_LAYERS and n not in DISCIPLINE_LAYERS]
    if unknown:
        raise LayerError(f"No standard layer {unknown[0]!r}; use one of "
                         f"{', '.join(STANDARD_LAYERS)}, a discipline "
                         f"({', '.join(DISCIPLINE_LAYERS)}) or pass it as a keyword.")  # fmt: skip
    wanted = [n for n in names if n in DISCIPLINE_LAYERS]
    cut = list(STANDARD_LAYERS).index(_AFTER) + 1
    chosen: dict[str, Layer] = {}
    for i, (n, lay) in enumerate(STANDARD_LAYERS.items()):
        if i == cut and wanted:
            chosen |= discipline_layers(*wanted)
        if not names or n in names:
            chosen[n] = lay
    return chosen | extra


def check_layer_name(name: str) -> str:
    """``name`` if every output can write it, else a ``LayerError`` that says why.

    Parameters
    ----------
    name
        A layer's name.

    Returns
    -------
    str
        The name, unchanged.

    Raises
    ------
    LayerError
        If an output can't write it.
    """
    parts = name.split(SEP)
    if not name or not all(p.strip() for p in parts):
        raise LayerError(f"Layer name {name!r} has an empty part; write it as 'parent/child'.")
    bad = sorted(set(name) & _BAD)
    if bad:
        raise LayerError(f"Layer name {name!r} has {''.join(bad)!r}, which CAD programs refuse.")
    return name


@dataclass(frozen=True, slots=True)
class LayerNode:
    """A layer as the outputs write it: its full ``name``, its settings, the content on it in
    drawing order (groups cut down to their parts on this layer) and its sublayers."""

    name: str
    layer: Layer
    items: tuple = ()
    sublayers: tuple[LayerNode, ...] = ()

    @property
    def label(self) -> str:
        """The declared label, else the last part of the name with a capital: "Fiber"."""
        last = self.name.rsplit(SEP, 1)[-1]
        return self.layer.label or last[:1].upper() + last[1:]

    def walk(self) -> Iterator[LayerNode]:
        """This layer and every layer below it, parents first."""
        yield self
        for sub in self.sublayers:
            yield from sub.walk()


@functools.cache
def _linetypes() -> dict[str, tuple[float, ...]]:
    from ..data import rows

    return {r["name"]: tuple(float(v) for v in r["pattern"])
            for r in rows("linetypes", "linetype")}  # fmt: skip


def linetypes() -> tuple[str, ...]:
    """The names of the line types a ``Style`` can take, as in ``data/linetypes.toml``.

    >>> linetypes()[:4]
    ('CONTINUOUS', 'DASHED', 'HIDDEN', 'DASHEDSPACED')
    """
    return tuple(_linetypes())


def linetype_pattern(name: str) -> tuple[float, ...]:
    """The repeat of line type ``name`` in multiples of the line's width: positive lengths
    drawn, negative ones gaps; empty for a continuous line.

    Parameters
    ----------
    name
        A line type from ``linetypes()``, such as ``center`` or ``hidden``.

    Returns
    -------
    tuple[float, ...]
        The pattern, in multiples of the line's width.

    Examples
    --------
    >>> linetype_pattern("center")
    (24.0, -3.0, 0.5, -3.0)
    """
    try:
        return _linetypes()[name.upper()]
    except KeyError:
        raise DrawingError(
            f"No line type {name!r}; use one of {', '.join(_linetypes())}."
        ) from None


@functools.cache
def _linetype_texts() -> dict[str, tuple[str, float]]:
    from ..data import rows

    return {r["name"]: (r["text"], float(r["text_size"]))
            for r in rows("linetypes", "linetype") if r.get("text")}  # fmt: skip


def linetype_text(name: str) -> tuple[str, float] | None:
    """The text a line type draws in each of its gaps, and its height in multiples of the
    line's width; None for a line type of dashes alone. A fence is an X in each gap, a
    detection zone's boundary DZ: DXF writes them as complex line types, SVG and PDF as text
    along the line (``draw.lower``).

    Parameters
    ----------
    name
        A line type from ``linetypes()``.

    Returns
    -------
    tuple[str, float] | None
        The text and its height, or None.

    Examples
    --------
    >>> linetype_text("fence")
    ('X', 4.0)
    >>> linetype_text("center") is None
    True
    """
    linetype_pattern(name)  # an unknown name is an error, not None
    return _linetype_texts().get(name.upper())


def dash_pattern(s: Style, width: float, stroke: float) -> tuple[float, ...]:
    """The lengths, in drawing units, that a line of look ``s`` and ``width`` is drawn in:
    a dash, a gap, a dash, … repeated; empty for a continuous line. A ``pattern`` is used as
    it is. A ``linetype`` is scaled by
    the line's width; ``dash`` alone is the library's short dash, 6 and 4 times ``stroke`` (the
    drawing's line width).

    Parameters
    ----------
    s
        The line's look.
    width
        The line's width.
    stroke
        The drawing's line width.

    Returns
    -------
    tuple[float, ...]
        Dash and gap lengths in drawing units.
    """
    if s.pattern:
        return tuple(s.pattern)
    if s.linetype:
        if width <= 0:
            return ()
        return tuple(abs(v) * width for v in linetype_pattern(s.linetype))
    if s.dash:
        return (stroke * 6, stroke * 4)
    return ()


_DEFAULT_STYLE = Style(
    dash=False, color=INK, cad_color=False
)  # closed shapes: no stroke unless set


@functools.lru_cache(maxsize=4096)
def _resolve(own: Style, named: Style | None, themed: Style | None, line: bool) -> Style:
    """A shape's look from its own values, its named style (the theme's over the drawing's)
    and the defaults. Drawings hold many shapes but few distinct looks, so each is worked out
    once: styles are frozen, so the answer can't go stale."""
    base = named or Style()
    if themed is not None:
        base = themed.over(base)
    s = own.over(base).over(_DEFAULT_STYLE)
    if s.stroke is None and line:  # lines are always inked
        s = Style(stroke=INK).over(s)
    return s


STATE_SEP = ":"  # between a style's name and a state's: "led:up"


@functools.lru_cache(maxsize=1024)
def _over(top: Style | None, base: Style | None) -> Style | None:
    """``top`` over ``base``, either of which may be missing; the same answer (by identity)
    for the same styles, so ``Drawing.style``'s cache keeps working in a state."""
    if top is None or base is None:
        return top or base
    return top.over(base)


_LINES = (Line, Polyline, Curve, Arc)
_FILLED = (attrgetter("fill", "stroke", "width", "dash"), lambda v: Style(*v))
_OWN: dict[type, tuple] = {
    Rect: _FILLED, Circle: _FILLED, Polygon: _FILLED,
    Polyline: (attrgetter("stroke", "width", "dash"),
               lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Curve: (attrgetter("stroke", "width", "dash"),
            lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Arc: (attrgetter("stroke", "width", "dash"),
          lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Line: (attrgetter("stroke", "width", "dash"),
           lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Text: (attrgetter("color"), lambda v: Style(color=v)),
}  # fmt: skip
# The looks resolved so far, by shape kind, own values and the identity of the named styles
# (kept alive with the answer, so an id can't be reused while it is a key).
_LOOKS: dict[tuple, tuple] = {}


def _place(i: Any) -> Any:
    """What tells a page part from the other shapes: a text by its words and where they are, as a
    plan's labels are given a halo or a larger size after it is drawn."""
    return (i.text, i.x, i.y) if isinstance(i, Text) else i


def _less(items: Iterable[Any], parts: list[Any], looks: set[tuple[type, str]]) -> list[Any]:
    """The items without those at the ``parts``' places (``_place``), also in the groups;
    ``looks`` are the parts' types and styles, so few shapes are compared."""
    out = []
    for i in items:
        if isinstance(i, Group):
            inner = _less(i.items, parts, looks)
            out.append(i if len(inner) == len(i.items) else replace(i, items=tuple(inner)))
        elif (type(i), getattr(i, "style", "")) not in looks or _place(i) not in parts:
            out.append(i)
    return out


@dataclass
class Drawing:
    """A drawing in ``units`` (``"mm"``, the default, or ``"in"``), framed by ``view``
    (x, y, width, height; ``fit()`` sets it from the content). ``anchor`` names the drawing
    as a page that links can go to (``Meta(href="#T-101")``): the SVG's ``id``, and a named
    destination in a PDF of several pages (``draw.links``).

    ``page_parts`` are the shapes among ``items`` that only a page of the drawing's own needs, by
    what they are (``PAGE_PARTS``): its title, scale bar, north arrow and legend, a sample and its
    label in turn. ``add_page_part`` adds them. A titled ``draw.sheets.View`` leaves them out, as
    its sheet has its own.

    ``about`` is what a file of the drawing says of it: Dublin Core terms and ``license``, as
    ``draw.svg.svg_file``'s ``metadata`` has them. A page of a sheet set has its project's."""

    view: tuple[float, float, float, float] = (0.0, 0.0, 100.0, 100.0)
    items: list = field(default_factory=list)
    title: str = ""
    desc: str = ""
    units: str = "mm"
    stroke: float = 0.35  # default line width
    font: float = 2.5  # dimension text size
    layers: dict[str, Layer] = field(default_factory=dict)
    styles: dict[str, Style] = field(default_factory=dict)
    anchor: str = ""
    page_parts: dict[str, tuple] = field(default_factory=dict)
    about: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if self.units not in UNITS:
            raise DrawingError(f"units must be one of {', '.join(UNITS)}")
        if self.anchor:
            from .links import check_anchor

            check_anchor(self.anchor)

    def _repr_svg_(self) -> str:
        """The drawing as SVG, which is how a notebook shows it."""
        from .svg import to_svg

        return to_svg(self)

    def add(self, *items: Any) -> Drawing:
        self.items.extend(items)
        return self

    def add_page_part(self, part: str, *items: Any) -> Drawing:
        """Add shapes that only a page of the drawing's own needs.

        Parameters
        ----------
        part
            What they are, one of ``PAGE_PARTS``.
        *items
            The shapes; for the legend, a sample and its label in turn.

        Returns
        -------
        Drawing
            The drawing.

        Raises
        ------
        DrawingError
            For a part that isn't one of ``PAGE_PARTS``.

        >>> d = Drawing().add_page_part("title", Text(0, 0, "Hall 1", 300))
        >>> len(d.items), list(d.page_parts)
        (1, ['title'])
        """
        if part not in PAGE_PARTS:
            raise DrawingError(f"{part!r} isn't one of {', '.join(PAGE_PARTS)}.")
        self.page_parts[part] = (*self.page_parts.get(part, ()), *items)
        return self.add(*items)

    def without_page_parts(self, keep: Iterable[str] = ()) -> Drawing:
        """The drawing without its ``page_parts``, and its frame drawn in by the room they took.

        Parameters
        ----------
        keep
            The parts to leave in.

        Returns
        -------
        Drawing
            A copy, or the drawing itself when it has none.
        """
        kept = {k: v for k, v in self.page_parts.items() if k in keep}
        parts = [i for k, its in self.page_parts.items() if k not in kept for i in its]
        if not parts:
            return self
        looks = {(type(i), i.style) for i in parts}
        there = [_place(i) for i in parts]
        out = replace(self, items=_less(self.items, there, looks), page_parts=kept)
        was, now = self.bounds(), out.bounds()
        x, y, w, h = self.view
        if was and now and x <= was[0] and y <= was[1] and x + w >= was[2] and y + h >= was[3]:
            left, top = now[0] - was[0], now[1] - was[1]
            out.view = (x + left, y + top, w - left - (was[2] - now[2]),
                        h - top - (was[3] - now[3]))  # fmt: skip
        return out

    def style(self, it: Any, theme: dict[str, Style] | None = None, *, state: str = "") -> Style:
        """The look of a shape: its own values, then its named style (from ``theme`` first,
        then the drawing's), then the defaults.

        In a ``state`` (the shape's own ``meta.state``, else the one given, its part's), the
        style ``"<name>:<state>"``, where there is one in ``theme`` or the drawing, goes over
        the named style: ``styles={"led": Style(fill=GRAY), "led:up": Style(fill=GREEN)}``."""
        name = getattr(it, "style", "")
        named = self.styles.get(name) if name else None
        themed = theme.get(name) if name and theme else None
        meta = getattr(it, "meta", None)
        state = (meta.state if meta is not None and meta.state else "") or state
        if state and name:
            key = name + STATE_SEP + state
            look, themed_look = self.styles.get(key), theme.get(key) if theme else None
            if look is not None or themed_look is not None:
                named = _over(look, _over(themed, named))
                themed = themed_look
        kind = type(it)
        spec = _OWN.get(kind)
        if spec is None:  # a shape of some other kind: the general way
            return _resolve(own_style(it), named, themed, isinstance(it, _LINES))
        key = (kind, spec[0](it), id(named), id(themed))
        found = _LOOKS.get(key)
        if found is None:
            if len(_LOOKS) > 8192:
                _LOOKS.clear()
            style = _resolve(spec[1](spec[0](it)), named, themed, kind in _LINES)
            found = _LOOKS[key] = (style, named, themed)  # the styles kept alive, so ids hold
        return found[0]

    def components(self) -> list[Component]:
        """Every component placed, inner ones first, each once."""
        found: dict[str, Component] = {}

        def visit(items):
            for it in items:
                if isinstance(it, Group):
                    visit(it.items)
                elif isinstance(it, Use):
                    c = it.component
                    if c.name in found:
                        if found[c.name] is not c and found[c.name] != c:
                            raise DrawingError(f"Two different components are named {c.name!r}.")
                        continue
                    visit(c.items)
                    found[c.name] = c

        visit(self.items)
        return list(found.values())

    def layer_of(self, it: Any, inherited: str = "0") -> str:
        """The layer a shape is on: its own ``layer`` unless that is "0", else its named
        style's ``layer`` (the drawing's styles), else ``inherited``, its group's. A group or
        a placed component is on its own layer, else ``inherited``."""
        if isinstance(it, (Group, Use)):
            return it.layer or inherited
        own = getattr(it, "layer", "0")
        if own != "0":
            return own
        name = getattr(it, "style", "")
        styled = self.styles[name].layer if name in self.styles else None
        return styled or inherited

    def layer(self, name: str) -> Layer:
        """The settings of layer ``name``: as declared, else its nearest declared parent's
        (without that parent's label), else the defaults."""
        if name in self.layers:
            return self.layers[name]
        parts = name.split(SEP)
        for i in range(len(parts) - 1, 0, -1):
            parent = SEP.join(parts[:i])
            if parent in self.layers:
                return replace(self.layers[parent], label="")
        return Layer()

    def layer_tree(self) -> tuple[LayerNode, ...]:
        """The drawing's content by layer, bottom to top, for the outputs that write layers;
        empty when everything is on layer "0".

        Layers stack in the order of ``layers``, with layer "0" (unless declared) first, then
        standard layers used but not declared, in their standard order, then any others in the
        order they first appear. Among sublayers, annotation sublayers ("labels", "dimensions",
        "notes") come last, so a part's annotations sit over it and its other sublayers.
        Content keeps its order within a layer. A group whose parts are on several layers is
        written once in each, with its transform and meta; a placed component (``Use``) sits
        whole on its own layer, or the layer it inherits."""
        parts: dict[str, list] = {}
        for name, it in _split(self, self.items, "0"):
            parts.setdefault(name, []).append(it)
        if set(parts) <= {"0"}:
            return ()
        for name in [*parts, *self.layers]:
            check_layer_name(name)

        def used(name: str) -> bool:
            return any(n == name or n.startswith(name + SEP) for n in parts)

        order = ["0"] if "0" in parts and "0" not in self.layers else []
        order += [n for n in self.layers if used(n)]
        order += [n for n in STANDARD_LAYERS if used(n) and n not in order]
        order += [n for n in parts if n not in order]
        nodes: dict[str, dict] = {}
        top: list[str] = []
        for name in order:
            chain = name.split(SEP)
            for i in range(1, len(chain) + 1):
                path = SEP.join(chain[:i])
                if path in nodes:
                    continue
                nodes[path] = {"subs": []}
                (nodes[SEP.join(chain[: i - 1])]["subs"] if i > 1 else top).append(path)

        def last(path: str) -> int:  # annotations above the parts they annotate, in kind order
            kind = path.rsplit(SEP, 1)[-1]
            return ANNOTATIONS.index(kind) + 1 if kind in ANNOTATIONS else 0

        def freeze(path: str) -> LayerNode:
            subs = tuple(freeze(p) for p in sorted(nodes[path]["subs"], key=last))
            return LayerNode(path, self.layer(path), tuple(parts.get(path, ())), subs)

        return tuple(freeze(p) for p in top)

    def walk(self) -> Iterator[tuple[object, Transform, str]]:
        """Every shape with its transform to the drawing and its layer, components expanded."""
        yield from walk(self.items, drawing=self)

    def bounds(self) -> tuple[float, float, float, float] | None:
        """The content's extent (x0, y0, x1, y1), or None when empty. A group with a ``clip``
        reaches no further than its clip."""
        boxes = list(_boxes(self, self.items, IDENTITY))
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip

    def fit(self, margin: float = 0.0) -> Drawing:
        """Frame the content with ``margin`` around it."""
        b = self.bounds()
        if b:
            self.view = (b[0] - margin, b[1] - margin, b[2] - b[0] + 2 * margin,
                         b[3] - b[1] + 2 * margin)  # fmt: skip
        return self

    def save(self, path: str | Path) -> None:
        """Write the drawing to a file. The name's ending says which kind: ``.svg``, ``.pdf``,
        ``.png`` or ``.dxf``, each as ``svg_file``, ``pdf_file``, ``png_file`` or ``to_dxf`` writes
        it by default; call those for their options. A PNG of a drawing at real size, such as a
        floor plan, is scaled to ``png.LONGEST_PX`` along its longer side instead, since at
        ``png_file``'s own scale it would be too large. A file already there is replaced. A DXF's
        pictures (``draw.Picture``) go beside it, as files it names.

        Parameters
        ----------
        path
            Where to write it, such as ``"plan.svg"``.

        Raises
        ------
        DrawingError
            When the name ends in anything else.

        >>> Drawing().save("room.jpg")
        Traceback (most recent call last):
            ...
        ictdesign.draw.drawing.DrawingError: Can't save “room.jpg”: use .svg, .pdf, .png or .dxf.
        """
        from .dxf import dxf_pictures, to_dxf
        from .pdf import pdf_file
        from .png import page_png
        from .svg import svg_file

        writers: dict[str, Callable[[Drawing], bytes]]
        writers = {".svg": svg_file, ".pdf": pdf_file, ".png": page_png, ".dxf": to_dxf}
        path = Path(path)
        write = writers.get(path.suffix.lower())
        if write is None:
            raise DrawingError(f"Can't save “{path.name}”: use .svg, .pdf, .png or .dxf.")
        path.write_bytes(write(self))
        if write is to_dxf:
            for name, data in dxf_pictures(self).items():
                (path.parent / name).write_bytes(data)


def _boxes(d: Drawing, items, t: Transform):
    """The bounding box of each shape in ``items`` after ``t``, a clipped group's cut to its
    clip."""
    for it in items:
        if isinstance(it, Group) and it.clip:
            inner = list(_boxes(d, it.items, t @ it.transform))
            if not inner:
                continue
            cx, cy, cw, ch = it.clip
            c = shape_bounds(Rect(cx, cy, cw, ch), t @ it.transform, d.font)
            if c is None:
                continue
            x0, y0 = max(min(b[0] for b in inner), c[0]), max(min(b[1] for b in inner), c[1])
            x1, y1 = min(max(b[2] for b in inner), c[2]), min(max(b[3] for b in inner), c[3])
            if x0 <= x1 and y0 <= y1:
                yield (x0, y0, x1, y1)
        elif isinstance(it, Group):
            yield from _boxes(d, it.items, t @ it.transform)
        elif isinstance(it, Use):
            yield from _boxes(d, it.component.items, t @ it.transform)
        elif b := shape_bounds(it, t, d.font):
            yield b


def walk(
    items: Iterable[Any],
    transform: Transform = IDENTITY,
    *,
    layer: str = "0",
    drawing: Drawing | None = None,
) -> Iterator[tuple[Any, Transform, str]]:
    """Every shape in ``items`` with its transform and layer (by ``drawing.layer_of`` when a
    drawing is given, which knows its styles' layers).

    Parameters
    ----------
    items
        The shapes to walk, groups and placed components included.
    transform
        The transform already applied to them.
    layer
        The layer they are on unless they name their own.
    drawing
        The drawing they are in, which knows its styles' layers.

    Returns
    -------
    Iterator
        Each shape with its transform and layer.
    """
    d = drawing or Drawing()
    for it in items:
        if isinstance(it, Group):
            yield from walk(
                it.items, transform @ it.transform, layer=d.layer_of(it, layer), drawing=drawing
            )
        elif isinstance(it, Use):
            inner = it.component.items
            yield from walk(
                inner, transform @ it.transform, layer=d.layer_of(it, layer), drawing=drawing
            )
        else:
            yield it, transform, d.layer_of(it, layer)


def _split(d: Drawing, items, inherited: str) -> Iterator[tuple[str, object]]:
    """(layer, item) for each item, groups cut into one copy for each layer they reach."""
    for it in items:
        if isinstance(it, Group):
            here = d.layer_of(it, inherited)
            byname: dict[str, list] = {}
            for name, sub in _split(d, it.items, here):
                byname.setdefault(name, []).append(sub)
            if not byname:
                yield here, it
            for name, subs in byname.items():
                yield name, replace(it, items=tuple(subs))
        else:
            yield d.layer_of(it, inherited), it


# --- derived geometry, shared by the outputs ---------------------------------------------------


def arrowheads(it: Line, size: float) -> list[tuple[tuple[float, float], ...]]:
    """Filled triangles at a line's ends, ``size`` long.

    Parameters
    ----------
    it
        The line.
    size
        Each arrowhead's length.

    Returns
    -------
    list[tuple[tuple[float, float], ...]]
        The arrowheads as triangles, one at each end that has one.
    """
    heads: list[tuple[tuple[float, float], ...]] = []
    length = math.hypot(it.x2 - it.x1, it.y2 - it.y1)
    if not it.arrow or length == 0:
        return heads
    ux, uy = (it.x2 - it.x1) / length, (it.y2 - it.y1) / length
    for end in ("start", "end"):
        if it.arrow not in (end, "both"):
            continue
        tip, d = ((it.x1, it.y1), -1) if end == "start" else ((it.x2, it.y2), 1)
        bx, by = tip[0] - d * ux * size, tip[1] - d * uy * size
        px, py = -uy * size / 3, ux * size / 3
        heads.append((tip, (bx + px, by + py), (bx - px, by - py)))
    return heads


def arrow_shaft(it: Line, size: float) -> Line:
    """The line as it is drawn with its arrowheads, which end at the line's own ends.

    A line's end is square and as wide as the line, so drawn to the tip it shows on both sides of
    the point. The shaft stops halfway into each arrowhead instead.

    Parameters
    ----------
    it
        The line.
    size
        Each arrowhead's length, as given to ``arrowheads``.

    Returns
    -------
    Line
        The line, shorter at each end that has an arrowhead; the line itself when none has.
    """
    length = math.hypot(it.x2 - it.x1, it.y2 - it.y1)
    if not it.arrow or length == 0:
        return it
    back = min(size / 2, length / 4)  # a line shorter than its arrowheads keeps some shaft
    dx, dy = (it.x2 - it.x1) / length * back, (it.y2 - it.y1) / length * back
    start, end = it.arrow in ("start", "both"), it.arrow in ("end", "both")
    return replace(it, x1=it.x1 + dx * start, y1=it.y1 + dy * start,
                   x2=it.x2 - dx * end, y2=it.y2 - dy * end)  # fmt: skip


def bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    t: float,
) -> tuple[float, float]:
    """The point at ``t`` (0 to 1) along the cubic Bézier curve from ``p0`` to ``p3`` with
    control points ``p1`` and ``p2``.

    Parameters
    ----------
    p0
        The start point.
    p1
        The first control point.
    p2
        The second control point.
    p3
        The end point.
    t
        How far along, 0 to 1.

    Returns
    -------
    tuple[float, float]
        The point.
    """
    u = 1 - t
    a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
            a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])  # fmt: skip


def curve_points(
    points: Sequence[tuple[float, float]], steps: int = 24
) -> list[tuple[float, float]]:
    """A ``Curve``'s points (1 + 3n) as ``steps`` straight steps a piece.

    Parameters
    ----------
    points
        The curve's points: a start, then three for each piece.
    steps
        Straight steps for each piece.

    Returns
    -------
    list[tuple[float, float]]
        The points of the straight steps.

    Examples
    --------
    >>> curve_points(((0, 0), (0, 10), (10, 10), (10, 0)), steps=2)
    [(0, 0), (5.0, 7.5), (10.0, 0.0)]
    """
    out = [points[0]]
    for i in range(0, len(points) - 1, 3):
        p0, p1, p2, p3 = points[i : i + 4]
        out += [bezier(p0, p1, p2, p3, k / steps) for k in range(1, steps + 1)]
    return out


def arc_points(it: Arc, steps_per_turn: int = 72) -> list[tuple[float, float]]:
    """Points along an arc, for outlines and bounds.

    Parameters
    ----------
    it
        The arc.
    steps_per_turn
        Points for a whole turn; an arc gets its share, at least two segments.

    Returns
    -------
    list of (x, y)
        From its start to its end.
    """
    n = max(2, math.ceil(steps_per_turn * it.sweep / 360))
    return [it.point(it.start + it.sweep * i / n) for i in range(n + 1)]


def _clip(a: float, b: float, cuts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Parts of the interval [a, b] outside every cut interval."""
    parts = [(a, b)]
    for lo, hi in cuts:
        nxt = []
        for p, q in parts:
            if hi <= p or lo >= q:
                nxt.append((p, q))
                continue
            if lo > p:
                nxt.append((p, lo))
            if hi < q:
                nxt.append((hi, q))
        parts = nxt
    return [(p, q) for p, q in parts if q - p > COINCIDENT_MM]


def earth_strokes(e: Earth) -> list[tuple[float, float, float, float]]:
    """The EARTH pattern as line segments, clipped to the area and around the holes.

    Parameters
    ----------
    e
        The earth shape.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Each stroke as (x1, y1, x2, y2).
    """
    t = e.tile
    gap = t / 4
    segs = []
    nx, ny = math.ceil(e.w / t), math.ceil(e.h / t)
    for i in range(nx):
        for j in range(ny):
            x0, y0 = e.x + i * t, e.y + j * t
            for k in (1, 2, 3):
                if (i + j) % 2 == 0:  # three horizontal strokes
                    y = y0 + k * gap
                    if y >= e.y + e.h:
                        continue
                    a, b = x0 + gap * 0.5, min(x0 + t - gap * 0.5, e.x + e.w)
                    cuts = [(hx, hx + hw) for hx, hy, hw, hh in e.holes if hy <= y <= hy + hh]
                    segs += [(p, y, q, y) for p, q in _clip(a, b, cuts)]
                else:  # three vertical strokes
                    x = x0 + k * gap
                    if x >= e.x + e.w:
                        continue
                    a, b = y0 + gap * 0.5, min(y0 + t - gap * 0.5, e.y + e.h)
                    cuts = [(hy, hy + hh) for hx, hy, hw, hh in e.holes if hx <= x <= hx + hw]
                    segs += [(x, p, x, q) for p, q in _clip(a, b, cuts)]
    return segs


def earth_pieces(e: Earth) -> list[tuple[float, float, float, float]]:
    """The earth rectangle cut into rectangles that leave out its holes (bands above and below
    each hole, and pieces either side of it).

    Parameters
    ----------
    e
        The earth shape.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Each rectangle as (x, y, width, height).
    """
    pieces = [(e.x, e.y, e.w, e.h)]
    for hx, hy, hw, hh in e.holes:
        nxt = []
        for x, y, w, h in pieces:
            if hx >= x + w or hx + hw <= x or hy >= y + h or hy + hh <= y:
                nxt.append((x, y, w, h))
                continue
            top, bottom = max(y, hy), min(y + h, hy + hh)
            right = min(hx + hw, x + w)
            nxt += [(x, y, w, top - y), (x, bottom, w, y + h - bottom),
                    (x, top, max(hx, x) - x, bottom - top),
                    (right, top, x + w - right, bottom - top)]  # fmt: skip
        pieces = [pc for pc in nxt if pc[2] > COINCIDENT_MM and pc[3] > COINCIDENT_MM]
    return pieces


def dim_geometry(
    d: Dim, font: float
) -> tuple[
    tuple[float, float, float, float],
    list[tuple[float, float, float, float]],
    list[tuple[float, float, float, float]],
    tuple[float, float, float],
]:
    """Dimension line, extension lines, tick marks and text position (x, y, rotation); the
    dimension's own ``size`` replaces ``font``.

    Parameters
    ----------
    d
        The dimension.
    font
        The drawing's text size, unless the dimension gives its own.

    Returns
    -------
    tuple
        The dimension line, the extension lines, the ticks and the text's (x, y, rotation).
    """
    font = d.size or font
    s = 1.0 if d.offset >= 0 else -1.0
    if d.vertical:
        x = d.x1 + d.offset
        line = (x, d.y1, x, d.y2)
        ext = [(d.x1, d.y1, x + font * 0.3 * s, d.y1), (d.x2, d.y2, x + font * 0.3 * s, d.y2)]
        ticks = [(x - font * 0.25, y - font * 0.25, x + font * 0.25, y + font * 0.25)
                 for y in (d.y1, d.y2)]  # fmt: skip
        text = (x + s * font * 0.75, (d.y1 + d.y2) / 2, 90.0)
    else:
        y = d.y1 - d.offset
        line = (d.x1, y, d.x2, y)
        ext = [(d.x1, d.y1, d.x1, y - font * 0.3 * s), (d.x2, d.y2, d.x2, y - font * 0.3 * s)]
        ticks = [(x - font * 0.25, y + font * 0.25, x + font * 0.25, y - font * 0.25)
                 for x in (d.x1, d.x2)]  # fmt: skip
        text = ((d.x1 + d.x2) / 2, y - s * font * 0.75, 0.0)
    return line, ext, ticks, text


def dim_texts(d: Dim, font: float, *, size: float | None = None,
              fit: bool = False) -> list[tuple[str, float, float, float]]:  # fmt: skip
    """A dimension's text, in one row or, with a second unit that doesn't fit along its line
    (``Dim.stack``), in two: the first above the line as the text reads, the second below.

    Parameters
    ----------
    d
        The dimension.
    font
        The drawing's text size, unless the dimension gives its own.
    size
        The size the text prints at, to judge what fits and to space two rows; the dimension's
        own when None.
    fit
        Whether any text in parentheses at the end may take the second row, not only the same
        length in another unit.

    Returns
    -------
    list[tuple[str, float, float, float]]
        Each row's text and its (x, y, rotation).
    """
    from .lengths import both_units, second_part
    from .text import text_width

    line, _, _, (tx, ty, rot) = dim_geometry(d, font)
    one = [(d.text, tx, ty, rot)]
    if d.stack is False:
        return one
    rows = second_part(d.text) if d.stack or fit else both_units(d.text)
    if rows is None:
        return one
    size = size or d.size or font
    long = math.hypot(line[2] - line[0], line[3] - line[1])
    if not d.stack and text_width(d.text, size) <= long - size:
        return one
    x, y = (line[0] + line[2]) / 2, (line[1] + line[3]) / 2
    dx, dy = (size * 0.75, 0.0) if d.vertical else (0.0, size * 0.75)  # down, as it reads
    return [(rows[0], x - dx, y - dy, rot), (rows[1], x + dx, y + dy, rot)]


def rect_points(it: Rect, steps: int = 8) -> list[tuple[float, float]]:
    """The outline of a rectangle, its corners rounded to ``rx`` with ``steps`` per corner.

    Parameters
    ----------
    it
        The rectangle.
    steps
        Points along each rounded corner.

    Returns
    -------
    list[tuple[float, float]]
        The outline's points.
    """
    r = min(it.rx, it.w / 2, it.h / 2)
    x0, y0, x1, y1 = it.x, it.y, it.x + it.w, it.y + it.h
    if r <= 0:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, 0), (x0 + r, y0 + r, 90), (x0 + r, y1 - r, 180),
                       (x1 - r, y1 - r, 270)):  # fmt: skip
        for i in range(steps + 1):
            t = math.radians(a0 + 90 * i / steps)
            pts.append((cx + r * math.cos(t), cy - r * math.sin(t)))
    return pts


def text_box(it: Text) -> list[tuple[float, float]]:
    """The corners of the box a ``Text`` takes: its widest line across, and from the top of
    the capitals on its first line to below the descenders of its last.

    Parameters
    ----------
    it
        The text.

    Returns
    -------
    list[tuple[float, float]]
        The four corners.
    """
    from .text import CAP_HEIGHT, DESCENT, baselines, text_width

    w = text_width(it.text, it.size, face=it.face)
    x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[it.anchor]
    rows = baselines(it.text, it.size, valign=it.valign, line_spacing=it.line_spacing)
    top, bottom = rows[0][1] - it.size * CAP_HEIGHT, rows[-1][1] + it.size * DESCENT
    rot = Transform.rotate(it.rotate)
    return [
        (it.x + px, it.y + py)
        for px, py in (rot.vector(x, y) for x in (x0, x0 + w) for y in (top, bottom))
    ]


def outline(it: Any, font: float) -> list[tuple[float, float]]:
    """Points that bound a shape in its own coordinates (circles as their bounding square).

    Parameters
    ----------
    it
        Any shape.
    font
        The drawing's text size, for text.

    Returns
    -------
    list[tuple[float, float]]
        The points, in the shape's own coordinates.
    """
    if isinstance(it, (Rect, Picture)):
        return [(it.x, it.y), (it.x + it.w, it.y + it.h), (it.x + it.w, it.y), (it.x, it.y + it.h)]
    if isinstance(it, (Circle, Ring)):
        r = it.r if isinstance(it, Circle) else it.r_outer
        return [(it.cx + dx * r, it.cy + dy * r) for dx in (-1, 1) for dy in (-1, 1)]
    if isinstance(it, (Polygon, Polyline)):
        return list(it.points)
    if isinstance(it, Arc):
        return arc_points(it)
    if isinstance(it, Curve):
        return curve_points(it.points)
    if isinstance(it, Line):
        return [(it.x1, it.y1), (it.x2, it.y2)]
    if isinstance(it, Text):
        return text_box(it)
    if isinstance(it, Dim):
        line, ext, ticks, _ = dim_geometry(it, font)
        pts = [(s[0], s[1]) for s in (line, *ext, *ticks)]
        pts += [(s[2], s[3]) for s in (line, *ext, *ticks)]
        half = font * 0.6
        for _, tx, ty, _ in dim_texts(it, font):
            pts += [(tx - half, ty - half), (tx + half, ty + half)]
        return pts
    if isinstance(it, Earth):
        return [(it.x, it.y), (it.x + it.w, it.y + it.h)]
    return []


def shape_bounds(it: Any, t: Transform, font: float) -> tuple[float, float, float, float] | None:
    """The bounding box of a shape after a transform.

    Parameters
    ----------
    it
        Any shape a drawing holds.
    t
        The transform to apply first.
    font
        The font size, for text.

    Returns
    -------
    (x0, y0, x1, y1) or None
        None for a shape with no outline.
    """
    pts = [t.apply(x, y) for x, y in outline(it, font)]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# --- hatches -------------------------------------------------------------------------------------

_MAX_HATCH_STROKES = 200_000  # in one shape: past it the scale is surely wrong for the drawing
# The AutoCAD Color Index's standard colors, for a hatch that names one; others take the line's.
ACI = {1: "#ff0000", 2: "#ffff00", 3: "#00ff00", 4: "#00ffff", 5: "#0000ff", 6: "#ff00ff",
       7: INK, 8: "#808080", 9: "#c0c0c0"}  # fmt: skip


@functools.cache
def _hatches() -> dict[str, tuple]:
    from ..data import rows

    return {r["name"]: tuple((float(f["angle"]), tuple(f["base"]), tuple(f["offset"]),
                              tuple(float(v) for v in f["dashes"])) for f in r["lines"])
            for r in rows("hatches", "hatch")}  # fmt: skip


def hatches() -> tuple[str, ...]:
    """The names of the hatch patterns every output draws (``SOLID`` and those in
    ``data/hatches.toml``); DXF also takes any other name a CAD program knows.

    >>> hatches()[:3]
    ('SOLID', 'ANSI31', 'ANSI32')
    """
    return ("SOLID", *_hatches())


def hatch_outline(it: Any) -> list[tuple[float, float]]:
    """The closed outline a hatch fills, for the shapes that take one.

    Parameters
    ----------
    it
        A rectangle, circle or polygon; any other shape gives no outline.

    Returns
    -------
    list[tuple[float, float]]
        The outline's points.
    """
    if isinstance(it, Rect):
        return rect_points(it)
    if isinstance(it, Circle):
        return [(it.cx + it.r * math.cos(2 * math.pi * i / 72),
                 it.cy + it.r * math.sin(2 * math.pi * i / 72)) for i in range(72)]  # fmt: skip
    if isinstance(it, Polygon):
        return list(it.points)
    return []


def hatch_segments(
    points: Sequence[tuple[float, float]], h: Hatch, *, units: str = "mm", dot: float = 0.1
) -> list[tuple[float, float, float, float]]:
    """The strokes of hatch ``h`` across the closed outline ``points`` (drawing coordinates,
    y down), cut to it: each (x1, y1, x2, y2). Inside is by the even-odd rule. A pattern's dots
    are strokes ``dot`` long. ``SOLID``, and a name not in ``hatches()``, give none: the fill
    draws a solid hatch, and only DXF knows other patterns.

    The pattern is AutoCAD's metric definition at ``h.scale`` (millimeters, so a drawing in
    inches takes it at 1/25.4) turned by ``h.angle``, counter-clockwise as seen on the page,
    with its origin at the drawing's: as in DXF, so the outputs line up.

    Parameters
    ----------
    points
        The closed outline, in drawing coordinates.
    h
        The hatch.
    units
        The drawing's units, ``mm`` or ``in``.
    dot
        The length of a pattern's dots.

    Returns
    -------
    list[tuple[float, float, float, float]]
        Each stroke as (x1, y1, x2, y2).

    Examples
    --------
    >>> square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    >>> len(hatch_segments(square, Hatch("ANSI31")))  # 45° lines 3.175 mm apart
    5

    Raises
    ------
    ValueError
        The pattern would take more than ``_MAX_HATCH_STROKES`` strokes in this outline.
    """
    families = _hatches().get(h.pattern.upper())
    if not families or len(points) < 3 or h.scale <= 0:
        return []
    k = h.scale / (25.4 if units == "in" else 1.0)
    turn = math.radians(h.angle)
    cos_t, sin_t = math.cos(turn), math.sin(turn)

    def rotated(x: float, y: float) -> tuple[float, float]:  # y up, then down for the page
        return k * (x * cos_t - y * sin_t), -k * (x * sin_t + y * cos_t)

    edges = list(zip(points, [*points[1:], points[0]], strict=True))
    out: list[tuple[float, float, float, float]] = []
    for angle, base, offset, dashes in families:
        a = math.radians(angle + h.angle)
        ux, uy = math.cos(a), -math.sin(a)  # along the lines, on the page
        nx, ny = -uy, ux
        bx, by = rotated(*base)
        ox, oy = rotated(*offset)
        gap = ox * nx + oy * ny  # between lines, across them
        if abs(gap) < 1e-12:
            continue
        across = [(x - bx) * nx + (y - by) * ny for x, y in points]
        first, last = sorted((min(across) / gap, max(across) / gap))
        lengths = [abs(v) * k for v in dashes]
        period = sum(lengths)
        for i in range(math.ceil(first), math.floor(last) + 1):
            qx, qy = bx + i * ox, by + i * oy
            hits = []
            for (x1, y1), (x2, y2) in edges:
                d1 = (x1 - qx) * nx + (y1 - qy) * ny
                d2 = (x2 - qx) * nx + (y2 - qy) * ny
                if (d1 > 0) != (d2 > 0):
                    t1 = (x1 - qx) * ux + (y1 - qy) * uy
                    t2 = (x2 - qx) * ux + (y2 - qy) * uy
                    hits.append(t1 + (t2 - t1) * d1 / (d1 - d2))
            hits.sort()
            for t0, t1 in zip(hits[::2], hits[1::2], strict=False):
                for p, q in _dashed(t0, t1, dashes, lengths, period, dot):
                    out.append((qx + p * ux, qy + p * uy, qx + q * ux, qy + q * uy))
            if len(out) > _MAX_HATCH_STROKES:
                raise DrawingError(f"Hatch {h.pattern} at scale {h.scale:g} takes over "
                                 f"{_MAX_HATCH_STROKES:,} strokes in one shape; raise its "
                                 "scale.")  # fmt: skip
    return out


def _dashed(t0: float, t1: float, dashes, lengths, period: float, dot: float):
    """The drawn parts of [t0, t1] along a line whose dash pattern starts at 0."""
    if not dashes or period <= 0:
        yield t0, t1
        return
    pos = math.floor(t0 / period) * period
    while pos < t1:
        for raw, length in zip(dashes, lengths, strict=True):
            if raw > 0 and pos + length > t0 and pos < t1:
                yield max(pos, t0), min(pos + length, t1)
            elif raw == 0 and t0 <= pos <= t1:
                yield pos, min(pos + dot, t1)
            pos += length
            if pos >= t1:
                return


def hatch_look(drawing: Drawing, s: Style) -> tuple[str, float]:
    """The color and line width of a hatch's strokes: the hatch's AutoCAD color if it is one of
    the standard nine, else the outline's color, else ink; half the drawing's line width.

    Parameters
    ----------
    drawing
        The drawing, for its line width and ink.
    s
        The hatched shape's look.

    Returns
    -------
    tuple[str, float]
        The strokes' color and width.
    """
    h = s.hatch
    color = ACI.get(h.color) if h is not None and h.color is not None else None
    return color or s.stroke or INK, drawing.stroke * 0.5
