"""Construction-document sheets: paper sizes, standard scales, views placed at scale, a title
block, revisions, sheet numbering, a cover sheet and a sheet index, put together as one set.

A ``Sheet`` is one page of a drawing set: its number (``T-101``) and title, the ``View``\\s on
it (each a ``Drawing`` placed at a standard ``Scale``, or not to scale), and its notes and
legend. A ``SheetSet`` holds the sheets of a ``Project`` on one ``Paper`` size, with the set's
revisions, and draws each sheet as a page: a border with zone references, the title block down
the right edge, every view with its title, view number, scale and graphic scale, and "sheet 4
of 18". ``SheetSet.pages()`` adds a cover sheet and a sheet index when asked, and
``SheetSet.check()`` finds what would be wrong on paper: sheet numbers out of form, order or
repeated, views that don't fit their scale, and text and lines too small to print.

Views are placed by folding the view's drawing into the sheet: every shape is moved and scaled
onto the paper and takes the look its own drawing gave it (its named style, line width and
dimension text size), so a plan drawn in millimeters at full size prints at 1:100 with the
same lines, and a dashed line has the sheet's dash, not one shrunk with the plan.

**Paper.** ``PAPER`` has the ISO 216 A sizes, ANSI/ASME Y14.1 A to E and the ARCH sizes, in
landscape. The border follows ISO 5457 on ISO paper (20 mm filing margin on the left, 10 mm
elsewhere); on US paper it is 12.7 mm (1/2 in) all round, with a 38.1 mm (1-1/2 in) binding
margin on the left for ARCH and ANSI sizes of C and up. These defaults are provisional:
validate them against the published texts before relying on them (#55).

**Scales.** ``scale("1:50")``, ``scale('1/4" = 1\\'-0"')`` and ``scale("NTS")`` give a
``Scale``; only the standard scales of ``METRIC`` and ``IMPERIAL`` are accepted, and
``fit_scale`` picks the largest one at which a drawing fits a box.

**Numbering.** Sheets are numbered as the US National CAD Standard's Uniform Drawing System
does: a discipline designator (``T`` telecommunications, ``E`` electrical, ``M`` mechanical,
``G`` general), a sheet type digit (0 general, 1 plans, 2 elevations, 3 sections, 4 large-scale
views, 5 details, 6 schedules and diagrams, 7 and 8 user defined, 9 3D) and a two-digit
sequence: ``sheet_number("T", 1, 1)`` is ``"T-101"``. The set is ordered by the UDS discipline
order, then by number.

**Title block.** A vertical strip on the right edge in the order of the UDS title block:
designer (the firm and its ``logo``), professional stamps (RCDD and PE by default), project, the
issue and revision block, management (project number, date, drawn, checked, file), sheet title and
the sheet number, with "sheet n of N". Revisions are ``draw.store.Revision``\\s, so the revision
a sheet was issued at can be the one ``draw.store`` saved and ``draw.diff`` compares.

>>> s = scale("1:100")
>>> s.ratio, s.label, s.paper(12000.0)
(100.0, '1:100', 120.0)
>>> fit_scale(19200, 13200, 700, 500).label
'1:50'
>>> sheet_number("T", 1, 1), parse_number("T-601").type_name
('T-101', 'Schedules and diagrams')
"""

from __future__ import annotations

import contextlib
import copy
import itertools
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, at_least, fmt, within
from ..problems import Problem as BaseProblem
from ..problems import Severity
from ..units import MM_PER_IN, ft_to_m
from .diff import ChangeCloud, cloud, draw_clouds
from .drawing import (
    INK,
    MUTED,
    Drawing,
    Layer,
    arc_points,
    arrow_shaft,
    arrowheads,
    curve_points,
    dim_geometry,
    dim_texts,
    rect_points,
    shape_bounds,
    standard_layers,
)
from .drawing import (
    PAPER as PAPER_COLOR,
)
from .graphics import LAYER as _GRAPHICS
from .graphics import credits, print_ppi, unscaled, with_credits
from .keynotes import (
    Keynote,
    KeynoteRef,
    KeynoteRegister,
    draw_tags,
    keynote_list,
    printable,
    refs_in,
)
from .labels import scale_label
from .lengths import SHEET_UNITS, column_in_feet, dim_text, text_in_units, unitless
from .logos import ictdesign_logo
from .marks import (
    MATCH_STYLE,
    MatchLine,
    Reference,
    bubble,
    draw_match_line,
    draw_reference,
    match_style,
    north_arrow,
)
from .pens import PenTable, repen
from .shapes import (
    Anchor,
    Arc,
    Circle,
    Component,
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
    Use,
)
from .specs import SpecError, find_specs, spec_number
from .stamp import DesignStamp
from .store import Revision
from .symbols import scale_symbol
from .text import text_width, wrap
from .title_block import KEY_SHADE as KEY_SHADE
from .title_block import Fill, Laid, TitleBlock, read_title_block, standard
from .transform import IDENTITY, Transform

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .partmap import PartMap


Box = tuple[float, float, float, float]  # x, y, width, height on the sheet, mm
M = TypeVar("M", Reference, MatchLine)


class SheetError(ICTDesignError):
    """A sheet that can't be drawn as asked: an unknown paper or scale, a view too big."""


# --- paper ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Paper:
    """A sheet size, landscape, in mm, with the border's margins (left, top, right, bottom)."""

    name: str
    width_mm: float
    height_mm: float
    margins_mm: tuple[float, float, float, float]
    system: str = "metric"  # the scales a sheet of this paper picks from: metric or imperial

    @property
    def border(self) -> Box:
        left, top, right, bottom = self.margins_mm
        return (left, top, self.width_mm - left - right, self.height_mm - top - bottom)


def _iso(name: str, w: float, h: float) -> Paper:
    return Paper(name, w, h, (20.0, 10.0, 10.0, 10.0))  # ISO 5457: filing margin left


def _us(name: str, w_in: float, h_in: float) -> Paper:
    left = 38.1 if w_in >= 17 and h_in >= 17 else 12.7
    return Paper(
        name, round(w_in * 25.4, 6), round(h_in * 25.4, 6), (left, 12.7, 12.7, 12.7), "imperial"
    )


PAPER: dict[str, Paper] = {
    **{p.name: p for p in (_iso("A0", 1189, 841), _iso("A1", 841, 594), _iso("A2", 594, 420),
                           _iso("A3", 420, 297), _iso("A4", 297, 210))},
    **{p.name: p for p in (_us("ANSI A", 11, 8.5), _us("ANSI B", 17, 11), _us("ANSI C", 22, 17),
                           _us("ANSI D", 34, 22), _us("ANSI E", 44, 34))},
    **{p.name: p for p in (_us("ARCH A", 12, 9), _us("ARCH B", 18, 12), _us("ARCH C", 24, 18),
                           _us("ARCH D", 36, 24), _us("ARCH E1", 42, 30), _us("ARCH E", 48, 36))},
}  # fmt: skip


def paper(name: str | Paper) -> Paper:
    """The paper named ``name`` (``"ARCH D"``, ``"A1"``), or ``name`` if it is one already.

    Parameters
    ----------
    name
        A paper's name, or a paper.

    Returns
    -------
    Paper
        The paper.

    Raises
    ------
    SheetError
        For a name that isn't a paper.
    """
    if isinstance(name, Paper):
        return name
    try:
        return PAPER[name]
    except KeyError:
        raise SheetError(f"No paper {name!r}; use one of {', '.join(PAPER)}.") from None


# --- scales ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Scale:
    """A drawing scale: 1 on paper to ``ratio`` in the model, named ``label``. A ratio of 0 is
    not to scale (NTS): the view is fitted to its box."""

    ratio: float
    label: str

    @property
    def nts(self) -> bool:
        return self.ratio == 0

    def paper(self, model: float) -> float:
        """A model length on paper, in the same units."""
        if self.nts:
            raise SheetError("A view not to scale has no paper length.")
        return model / self.ratio


NTS = Scale(0.0, "NTS")
METRIC = tuple(Scale(float(r), f"1:{r}") for r in
               (1, 2, 5, 10, 20, 25, 50, 75, 100, 200, 250, 500, 1000, 2000))  # fmt: skip
_FT = "1'-0\""
IMPERIAL = (
    Scale(1.0, "FULL SIZE"), Scale(2.0, f'6" = {_FT}'), Scale(4.0, f'3" = {_FT}'),
    Scale(8.0, f'1-1/2" = {_FT}'), Scale(12.0, f'1" = {_FT}'), Scale(16.0, f'3/4" = {_FT}'),
    Scale(24.0, f'1/2" = {_FT}'), Scale(32.0, f'3/8" = {_FT}'), Scale(48.0, f'1/4" = {_FT}'),
    Scale(64.0, f'3/16" = {_FT}'), Scale(96.0, f'1/8" = {_FT}'), Scale(128.0, f'3/32" = {_FT}'),
    Scale(192.0, f'1/16" = {_FT}'), Scale(240.0, "1\" = 20'-0\""),
    Scale(360.0, "1\" = 30'-0\""), Scale(480.0, "1\" = 40'-0\""),
    Scale(600.0, "1\" = 50'-0\""), Scale(1200.0, "1\" = 100'-0\""),
    Scale(2400.0, "1\" = 200'-0\""),
)  # fmt: skip
_BY_LABEL = {s.label.replace(" ", "").upper(): s for s in (*METRIC, *IMPERIAL, NTS)}


def scale(text: str | Scale) -> Scale:
    """The standard scale written ``text``: ``"1:50"``, ``'1/8" = 1\\'-0"'``, ``"NTS"``.
    Anything else is a ``SheetError``: a construction document uses standard scales only.

    Parameters
    ----------
    text
        A scale as written, or a scale.

    Returns
    -------
    Scale
        The scale.
    """
    if isinstance(text, Scale):
        return text
    key = text.replace(" ", "").upper()
    if key in _BY_LABEL:
        return _BY_LABEL[key]
    raise SheetError(f"{text!r} isn't a standard scale; use one of "
                     f"{', '.join(s.label for s in (*METRIC, *IMPERIAL))} or NTS.")  # fmt: skip


def fit_scale(width: float, height: float, box_w: float, box_h: float,
              *, system: str = "metric", largest: float = 1.0) -> Scale:  # fmt: skip
    """The largest standard scale of ``system`` (``"metric"`` or ``"imperial"``), no larger
    than 1:``largest``, at which a model ``width`` × ``height`` fits a ``box_w`` × ``box_h``
    box (the model in the units of the box, mm on a sheet).

    Parameters
    ----------
    width
        The model's width.
    height
        The model's height.
    box_w
        The box's width, in the same units.
    box_h
        The box's height.
    system
        ``metric`` or ``imperial``.
    largest
        The largest scale allowed, as 1:``largest``.

    Returns
    -------
    Scale
        The scale.
    """
    scales = METRIC if system == "metric" else IMPERIAL
    for s in scales:
        if s.ratio >= largest and width / s.ratio <= box_w and height / s.ratio <= box_h:
            return s
    raise SheetError(f"A {width:g} × {height:g} drawing doesn't fit {box_w:g} × {box_h:g} at "
                     f"any standard {system} scale.")  # fmt: skip


def _nice(target: float) -> float:
    """1, 2 or 5 times a power of ten, at most ``target``."""
    p = 10 ** math.floor(math.log10(target))
    return max(m * p for m in (1, 2, 5) if m * p <= target)


def scale_bar(s: Scale, x: float, y: float, *, units: str = "mm", length_mm: float = 50.0,
              size: float = 1.8) -> list:  # fmt: skip
    """A graphic scale for ``s`` at (x, y), its left end, about ``length_mm`` long on paper:
    four alternating blocks in meters (feet when ``units`` is ``"in"`` or ``"ft-in"``), labeled
    at each division. A graphic scale stays true when a sheet is printed reduced.

    Parameters
    ----------
    s
        The scale.
    x
        Its left end, across.
    y
        Its top, down.
    units
        ``mm`` for meters, ``in`` or ``ft-in`` for feet.
    length_mm
        About how long it is on paper.
    size
        Its text size.

    Returns
    -------
    list
        The shapes.
    """
    if s.nts:
        return []
    block_mm = 1000.0 if units == "mm" else ft_to_m(1.0) * 1000  # a meter or a foot
    word = "m" if units == "mm" else "ft"
    step = _nice(length_mm * s.ratio / block_mm / 4)
    seg = s.paper(step * block_mm)
    out: list = []
    for i in range(4):
        out.append(Rect(x + i * seg, y, seg, 1.2, fill=INK if i % 2 == 0 else PAPER_COLOR,
                        stroke=INK, width=0.18, layer="notes"))  # fmt: skip
    for i in range(5):
        out.append(Text(x + i * seg, y + 1.2 + size * 0.9, f"{step * i:g}", size,
                        color=INK, layer="notes"))  # fmt: skip
    out.append(Text(x + 4 * seg + 2.0, y + 0.6, word, size, color=INK, anchor="start",
                    layer="notes"))  # fmt: skip
    return out


# --- numbering ------------------------------------------------------------------------------

DISCIPLINES = {
    "G": "General", "H": "Hazardous materials", "V": "Survey and mapping", "B": "Geotechnical",
    "C": "Civil", "L": "Landscape", "S": "Structural", "A": "Architectural", "I": "Interiors",
    "Q": "Equipment", "F": "Fire protection", "P": "Plumbing", "D": "Process",
    "M": "Mechanical", "E": "Electrical", "W": "Distributed energy", "T": "Telecommunications",
    "R": "Resource", "X": "Other disciplines", "Z": "Contractor and shop drawings",
    "O": "Operations",
}  # fmt: skip
_SHEET_TYPES = {
    0: "General", 1: "Plans", 2: "Elevations", 3: "Sections", 4: "Large-scale views",
    5: "Details", 6: "Schedules and diagrams", 7: "User defined", 8: "User defined",
    9: "3D representations",
}  # fmt: skip
_NUMBER = re.compile(r"^([A-Z])([A-Z]?)-?(\d)(\d{2})$")


@dataclass(frozen=True, slots=True)
class SheetNumber:
    """A UDS sheet number taken apart: ``T-601`` is discipline ``T``, type 6, sequence 1."""

    text: str
    discipline: str
    modifier: str
    type: int
    sequence: int

    @property
    def type_name(self) -> str:
        return _SHEET_TYPES[self.type]

    @property
    def order(self) -> tuple:
        """Where the sheet goes in a set: by UDS discipline order, then by number."""
        return (list(DISCIPLINES).index(self.discipline), self.modifier, self.type,
                self.sequence)  # fmt: skip


def sheet_number(discipline: str, type: int, sequence: int, *, modifier: str = "") -> str:
    """A UDS sheet number: discipline designator, an optional modifier letter, a hyphen, the
    sheet type digit and a two-digit sequence.

    Parameters
    ----------
    discipline
        The discipline designator, such as ``T``.
    type
        The sheet type digit.
    sequence
        The sequence number.
    modifier
        An optional modifier letter.

    Returns
    -------
    str
        The sheet number, such as ``T-501``.
    """
    if discipline not in DISCIPLINES:
        raise SheetError(f"No UDS discipline {discipline!r}; use one of {', '.join(DISCIPLINES)}.")
    if type not in _SHEET_TYPES or not 0 <= sequence <= 99:
        raise SheetError("A sheet type is 0 to 9 and a sequence 0 to 99.")
    return f"{discipline}{modifier}-{type}{sequence:02d}"


def parse_number(text: str) -> SheetNumber:
    """``text`` as a UDS sheet number, or a ``SheetError`` that says why it isn't one.

    Parameters
    ----------
    text
        A sheet number.

    Returns
    -------
    SheetNumber
        The sheet number's parts.
    """
    m = _NUMBER.match(text)
    if not m or m.group(1) not in DISCIPLINES:
        raise SheetError(f"{text!r} isn't a UDS sheet number such as T-101 (discipline, sheet "
                         "type digit, two-digit sequence).")  # fmt: skip
    return SheetNumber(text, m.group(1), m.group(2), int(m.group(3)), int(m.group(4)))


# --- folding a drawing onto the sheet -------------------------------------------------------


def _unit_mm(src: Drawing) -> float:
    """A drawing's unit in mm: what it takes to put a drawing in inches on a sheet in mm."""
    return MM_PER_IN if src.units == "in" else 1.0


def _axis_aligned(t: Transform) -> bool:
    """Whether a box is still a box: ``t`` turns by quarter turns, if at all."""
    least = 1e-9 * t.scale_factor
    return max(abs(t.b), abs(t.c)) < least or max(abs(t.a), abs(t.d)) < least


def _look(src: Drawing, it) -> Style:
    s = src.style(it)
    if isinstance(it, (Rect, Circle, Polygon, Polyline, Curve, Arc, Line)) and s.width is None:
        s = replace(s, width=src.stroke)
    return s


def _shown_at(src: Drawing, it, k: float) -> bool:
    """Whether a shape's style shows it on a view drawn ``k`` paper units to a model unit."""
    if not getattr(it, "style", "") or k <= 0:
        return True
    scales = src.style(it).scales
    if scales is None:
        return True
    lo, hi = min(scales), max(scales)
    return at_least(1 / k, lo) and within(1 / k, hi)


def _legible(it, size: float):
    """A placed shape with its text, or the text in its group, no smaller than ``size``."""
    if isinstance(it, Text) and it.size < size:
        return replace(it, size=size)
    if isinstance(it, Group):  # folded, so its shapes are in the sheet's units
        return replace(it, items=tuple(_legible(i, size) for i in it.items))
    return it


def fold(src: Drawing, t: Transform, styles: dict[str, Style], *, min_width: float = 0.0,
         units: str = "", min_text: float = 0.0) -> list:  # fmt: skip
    """The shapes of ``src`` placed on a sheet by ``t`` (a similarity: move, scale, turn),
    each with its coordinates, sizes and line widths in sheet units and the look ``src``
    gives it set on the shape. Dimensions become their lines and text at ``src``'s dimension
    text size, arrowheads become shapes, and named styles carry over to ``styles`` (under a new
    name when the sheet already has a different style of that name) for what a shape can't
    hold itself: opacity, CAD hatch and CSS class. ``min_width`` is the thinnest line the
    sheet prints: a line that would come out thinner takes that width, as a CAD plot style's
    pen table does.

    Parameters
    ----------
    src
        The drawing to place.
    t
        The transform that places it.
    styles
        The sheet's named styles, which take ``src``'s.
    min_width
        The thinnest line the sheet prints.
    units
        The units dimensions are shown in, one of ``draw.lengths.SHEET_UNITS``; as drawn when
        empty. With both, the second goes on the other side of a dimension line too short for
        the two in a row.
    min_text
        The size the caller sets smaller text to, for judging what fits a dimension line.

    Returns
    -------
    list
        The placed shapes.
    """
    names: dict[str, str] = {}

    def style_name(name: str) -> str:
        if not name:
            return ""
        if name not in names:
            mine = src.styles.get(name, Style())
            k = t.scale_factor
            if k != 1 and (mine.symbol or mine.pattern):  # drawn to the view's scale
                pattern = mine.pattern and tuple(v * k for v in mine.pattern)
                symbol = mine.symbol and scale_symbol(mine.symbol, k)
                mine = replace(mine, symbol=symbol, pattern=pattern)
            if k != 1:
                mine = scale_label(mine, k)
            if mine.scales:  # settled here, by the view's scale
                mine = replace(mine, scales=None)
            new, i = name, 1
            while new in styles and styles[new] != mine:
                i += 1
                new = f"{name}-{i}"
            styles[new] = mine
            names[name] = new
        return names[name]

    out: list = []
    bar = {(i.text, i.x, i.y) for i in src.page_parts.get("scale-bar", ())
           if isinstance(i, Text)}  # its numbers say how long it is drawn  # fmt: skip
    run: list = []  # the shapes of the linked or clipped group being folded
    linked: Group | Use | None = None  # the linked group (or placed component)
    clipped: Box | None = None  # what shows of the clipped one, on the sheet

    def close() -> None:
        if not run:
            return
        if linked is not None:
            out.append(Group(tuple(run), title=linked.title, meta=linked.meta, clip=clipped))
        else:
            out.append(Group(tuple(run), clip=clipped))

    for it, inner, layer, link, shown in _walk_links(src, src.items, t, "0", None, None):
        if link is not linked or shown != clipped:
            close()
            run, linked, clipped = [], link, shown
        if not _shown_at(src, it, inner.scale_factor / _unit_mm(src)):
            continue
        both = False  # whether this put a second unit in the text
        if units and isinstance(it, Dim):
            text = dim_text(it, units, src.units)
            both = text is not None and "+" in units
            it = replace(it, text=text or it.text)
        elif units and isinstance(it, Text) and (it.text, it.x, it.y) not in bar:
            it = replace(it, text=text_in_units(it.text, units))
        shapes = _fold_one(src, it, inner, layer, style_name, min_width, min_text, both)
        (out if link is None and shown is None else run).extend(shapes)
    close()
    return out


def _shown_box(t: Transform, box: Box, outer: Box | None) -> Box | None:
    """The clip ``box`` of a group placed by ``t``, less what ``outer`` hides; ``outer`` as it
    is where the group is turned, as a clip can't be."""
    if not _axis_aligned(t):
        return outer
    x, y, w, h = box
    (ax, ay), (bx, by) = t.apply(x, y), t.apply(x + w, y + h)
    x0, x1, y0, y1 = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    if outer is not None:
        ox, oy, ow, oh = outer
        x0, x1, y0, y1 = max(x0, ox), min(x1, ox + ow), max(y0, oy), min(y1, oy + oh)
    return (x0, y0, max(x1 - x0, 0.0), max(y1 - y0, 0.0))


def _walk_links(src: Drawing, items, t: Transform, layer: str, link, shown: Box | None):
    """``src.walk()`` with the innermost group or placed component that links somewhere
    (``Meta.href``) or names a part (``Meta.id``) above each shape, so ``fold`` keeps the link
    and the part's id (for the part map) round what it folds, and what the clipped groups above
    it show (``Group.clip``), where ``t`` places it."""
    for it in items:
        if isinstance(it, (Group, Use)):
            inner = it.items if isinstance(it, Group) else it.component.items
            here = it if (it.meta.href or it.meta.id) else link
            at = t @ it.transform
            box = it.clip if isinstance(it, Group) else None
            yield from _walk_links(src, inner, at, src.layer_of(it, layer), here,
                                   _shown_box(at, box, shown) if box else shown)  # fmt: skip
        else:
            yield it, t, src.layer_of(it, layer), link, shown


def _fold_one(
    src: Drawing,
    it,
    t: Transform,
    layer: str,
    style_name,
    min_width: float = 0.0,
    min_text: float = 0.0,
    both: bool = False,
) -> list:
    if isinstance(it, (Anchor, Slot)):  # connection data: it draws nothing
        return []
    k = t.scale_factor
    turn = t.rotation if not t.mirrored else 0.0
    if isinstance(it, Dim):
        line, ext, ticks, _ = dim_geometry(it, src.font)
        w = max(src.stroke * k, min_width)
        look = src.styles.get(it.style) if it.style else None
        stroke = (look and look.stroke) or MUTED
        if look is not None and look.width is not None:
            w = max(look.width * k, min_width)
        parts: list = [Line(*t.apply(a, b), *t.apply(c, d), stroke=stroke, width=w, layer=layer,
                      dash=(look.dash if look else None), meta=it.meta, title=it.title)
                 for a, b, c, d in (line, *ext, *ticks)]  # fmt: skip
        size = (it.size or src.font) * k
        for text, tx, ty, rot in dim_texts(it, src.font, size=max(size, min_text) / k, fit=both):
            parts.append(Text(*t.apply(tx, ty), text, size, color=(look and look.color) or MUTED,
                              rotate=rot + turn, layer=layer, meta=it.meta,
                              title=it.title))  # fmt: skip
        return parts
    s = _look(src, it)
    name = style_name(getattr(it, "style", ""))
    width = max(s.width * k, min_width) if s.width is not None else None
    common = {"layer": layer, "style": name} if hasattr(it, "style") else {"layer": layer}
    if isinstance(it, Line):
        head_size = max((s.width or src.stroke) * 6, src.font * 0.6)
        drawn = arrow_shaft(it, head_size)
        ends = (*t.apply(drawn.x1, drawn.y1), *t.apply(drawn.x2, drawn.y2))
        out: list = [Line(*ends, stroke=s.stroke,
                    width=width, dash=s.dash, meta=it.meta, title=it.title, **common)]  # fmt: skip
        for head in arrowheads(it, head_size):
            out.append(Polygon(tuple(t.apply(*p) for p in head), fill=s.stroke,
                               stroke=s.stroke, width=width, layer=layer))  # fmt: skip
        return out
    if isinstance(it, Rect):
        if _axis_aligned(t):
            x0, y0 = t.apply(it.x, it.y)
            x1, y1 = t.apply(it.x + it.w, it.y + it.h)
            return [Rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0), fill=s.fill,
                         stroke=s.stroke, width=width, rx=it.rx * k, title=it.title,
                         dash=s.dash, meta=it.meta, **common)]  # fmt: skip
        return [Polygon(tuple(t.apply(*p) for p in rect_points(it)), fill=s.fill,
                        stroke=s.stroke, width=width, dash=s.dash, title=it.title, meta=it.meta,
                        **common)]  # fmt: skip
    if isinstance(it, Circle):
        return [Circle(*t.apply(it.cx, it.cy), it.r * k, fill=s.fill, stroke=s.stroke,
                       width=width, title=it.title, dash=s.dash, meta=it.meta,
                       **common)]  # fmt: skip
    if isinstance(it, Ring):
        return [replace(it, cx=t.apply(it.cx, it.cy)[0], cy=t.apply(it.cx, it.cy)[1],
                        r_outer=it.r_outer * k, r_inner=it.r_inner * k, layer=layer)]  # fmt: skip
    if isinstance(it, Polygon):
        return [Polygon(tuple(t.apply(*p) for p in it.points), fill=s.fill, stroke=s.stroke,
                        width=width, dash=s.dash, title=it.title, meta=it.meta,
                        **common)]  # fmt: skip
    if isinstance(it, (Polyline, Curve)):  # a curve moves with its control points
        return [type(it)(tuple(t.apply(*p) for p in it.points), stroke=s.stroke, width=width,
                         dash=s.dash, title=it.title, meta=it.meta, **common)]  # fmt: skip
    if isinstance(it, Arc):
        if t.mirrored:
            return [Polyline(tuple(t.apply(*p) for p in arc_points(it)), stroke=s.stroke,
                             width=width, dash=s.dash, meta=it.meta, title=it.title,
                             **common)]  # fmt: skip
        cx, cy = t.apply(it.cx, it.cy)
        return [Arc(cx, cy, it.r * k, it.start + turn, it.end + turn, stroke=s.stroke,
                    width=width, dash=s.dash, meta=it.meta, title=it.title,
                    **common)]  # fmt: skip
    if isinstance(it, Text):
        x, y = t.apply(it.x, it.y)
        return [replace(it, x=x, y=y, size=it.size * k, color=s.color, rotate=it.rotate + turn,
                        halo_width=it.halo_width * k, **common)]  # fmt: skip
    if isinstance(it, Picture):
        if t.b or t.c or t.a < 0 or t.d < 0:  # turned or mirrored: in a group that turns it
            return [Group((replace(it, layer=layer),), t)]
        return [replace(it, x=t.apply(it.x, it.y)[0], y=t.apply(it.x, it.y)[1], w=it.w * t.a,
                        h=it.h * t.d, layer=layer)]  # fmt: skip
    if isinstance(it, Earth):
        if not _axis_aligned(t):
            raise SheetError("Soil (Earth) can only be placed without turning it.")
        x0, y0 = t.apply(it.x, it.y)
        x1, y1 = t.apply(it.x + it.w, it.y + it.h)
        holes = []
        for hx, hy, hw, hh in it.holes:
            a, b = t.apply(hx, hy)
            c, d = t.apply(hx + hw, hy + hh)
            holes.append((min(a, c), min(b, d), abs(c - a), abs(d - b)))
        return [Earth(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0), tuple(holes),
                      it.tile * k, layer, style_name(it.style), it.title, it.meta)]  # fmt: skip
    if isinstance(it, (Group, Use, Component)):  # pragma: no cover - walk opens them
        return []
    raise SheetError(f"Can't place a {type(it).__name__} on a sheet.")


# --- tables ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Column:
    """A table column: its heading, width on paper (mm) and alignment (start, middle, end).
    ``unit`` is printed with the heading (``Width (mm)``) and kept out of every cell; ``key``
    names the record field the column reads in ``Table.from_records``, and ``format`` the format
    spec its numbers take there (``".0f"``, ``",d"``)."""

    heading: str
    width_mm: float
    align: str = "start"
    unit: str = ""
    key: str = ""
    format: str = ""

    @property
    def label(self) -> str:
        """The heading with its unit."""
        return f"{self.heading} ({self.unit})" if self.unit else self.heading

    def cell(self, value: object) -> str:
        """A record's value as this column prints it: blank for None, numbers in ``format``,
        booleans as yes or blank."""
        if value is None:
            return ""
        if isinstance(value, bool):
            return "yes" if value else ""
        if self.format and isinstance(value, int | float):
            return format(value, self.format)
        if isinstance(value, float):
            return f"{value:g}"
        return str(value)


@dataclass(frozen=True, slots=True)
class Heading:
    """A heading row across a whole table, which groups the rows under it (a hardware set's
    items under the set's name). A split repeats it, continued, over rows it carries to the
    next table."""

    text: str


@dataclass
class Table:
    """A schedule or index: columns, rows of text (wrapped to the column width) and a title.
    ``draw`` gives its shapes with the top-left at (x, y); ``height`` how tall it draws;
    ``split`` cuts it into tables that each fit a height, for a schedule over several sheets.
    ``links`` gives a link for each row (``Meta.href``; ``""`` for none), so a row of a sheet
    index jumps to its sheet. A ``Heading`` among the rows groups those after it. ``from_records``
    builds one from records (dicts) by each column's ``key`` and ``format``, and ``csv`` writes
    it as CSV, with each column's unit in its heading. ``marks`` gives a revision for each row
    (``""`` for none): a marked row is drawn in a revision cloud with a delta holding the
    revision, as ``compare_tables`` marks the rows that changed since the last issue."""

    title: str
    columns: list[Column]
    rows: Sequence[tuple[str, ...] | Heading] = field(default_factory=list)
    size: float = 2.0  # text height, mm
    notes: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    marks: list[str] = field(default_factory=list)  # a revision per row, "" for none

    @classmethod
    def from_records(
        cls,
        title: str,
        columns: list[Column],
        records: Iterable[Mapping[str, Any] | Heading],
        *,
        size: float = 2.0,
        notes: Iterable[str] = (),
    ) -> Table:
        """A table of ``records``: dicts read by each column's ``key``, and ``Heading`` rows."""
        for c in columns:
            if not c.key:
                raise SheetError(f"Column {c.heading!r} needs a key to read records by.")
        rows: list[tuple[str, ...] | Heading] = []
        for r in records:
            if isinstance(r, Heading):
                rows.append(r)
            else:
                rows.append(tuple(c.cell(r.get(c.key)) for c in columns))
        return cls(title, list(columns), rows, size, list(notes))

    def csv(self) -> str:
        """The table as CSV: a heading row with units, then its rows; a ``Heading`` fills the
        first cell of a leading ``Group`` column for the rows under it."""
        import csv as _csv
        import io

        grouped = any(isinstance(r, Heading) for r in self.rows)
        buf = io.StringIO()
        out = _csv.writer(buf, lineterminator="\n")
        out.writerow((["Group"] if grouped else []) + [c.label for c in self.columns])
        group = ""
        for r in self.rows:
            if isinstance(r, Heading):
                group = r.text
                continue
            out.writerow(([group] if grouped else []) + list(r))
        return buf.getvalue()

    def in_units(self, units: str) -> Table:
        """This table with its lengths in feet and inches (``"ft-in"``): each column whose
        ``unit``, or whose heading's (``Length (m)``), is mm, m or m². ``"ft-in+mm"`` and
        ``"mm+ft-in"`` show both, in two columns side by side, which makes the table wider. Any
        other ``units``, or a column with a cell that isn't a number, a size (``600 × 1200``) or
        a range, is left as it is. See ``draw.lengths.column_in_feet`` for how each is rounded.
        """
        if units not in SHEET_UNITS or units == "mm":
            return self
        columns: list[Column] = []
        body = [r for r in self.rows if not isinstance(r, Heading)]
        shown: list[list[str]] = [[] for _ in body]  # the new rows
        for i, c in enumerate(self.columns):
            head = re.fullmatch(r"(.+) \((mm|m|m²)\)", c.heading) if not c.unit else None
            unit = head[2] if head else c.unit
            new = column_in_feet([str(r[i]) for r in body], unit)
            both = [(c, [r[i] for r in body])]
            if new is not None:
                feet = replace(c, heading=head[1] if head else c.heading, unit=new[1])
                both.append((feet, new[0]))
                order = {"ft-in": (1,), "ft-in+mm": (1, 0), "mm+ft-in": (0, 1)}[units]
                both = [both[j] for j in order]
            for column, cells in both:
                columns.append(column)
                for row, cell in zip(shown, cells, strict=True):
                    row.append(cell)
        new_rows = iter(shown)
        return replace(self, columns=columns,
                       rows=[r if isinstance(r, Heading) else tuple(next(new_rows))
                             for r in self.rows])  # fmt: skip

    @property
    def width(self) -> float:
        return sum(c.width_mm for c in self.columns)

    def _lines(self, row) -> list[list[str]]:
        if isinstance(row, Heading):
            return [wrap(row.text, self.size, self.width - 2.0) or [""]]
        return [wrap(str(cell), self.size, c.width_mm - 2.0) or [""]
                for cell, c in zip(row, self.columns, strict=True)]  # fmt: skip

    def _row_h(self, row) -> float:
        return max(len(c) for c in self._lines(row)) * self.size * 1.35 + self.size * 0.9

    def _head_h(self) -> float:
        return self._row_h(tuple(c.label.upper() for c in self.columns))  # set in capitals

    def _notes_h(self) -> float:
        lines = sum(len(wrap(n, self.size * 0.9, self.width)) for n in self.notes)
        return lines * self.size * 1.3 + (self.size if self.notes else 0)

    def height(self) -> float:
        return (self.size * 2.4 + self._head_h() + sum(self._row_h(r) for r in self.rows)
                + self._notes_h())  # fmt: skip

    def split(self, height: float) -> list[Table]:
        """This table cut into tables of whole rows that each fit ``height``, titled
        "(continued)" after the first; the notes go with the last."""
        out: list[Table] = []
        room = height - self.size * 2.4 - self._head_h()
        rows: list = []
        links: list[str] = []
        marks: list[str] = []
        used = 0.0
        group: Heading | None = None
        for i, r in enumerate(self.rows):
            h = self._row_h(r)
            if rows and used + h > room and not all(isinstance(x, Heading) for x in rows):
                last_is_heading = isinstance(rows[-1], Heading)
                carry = [rows.pop()] if last_is_heading else []  # no heading left alone
                if carry and self.links:
                    links.pop()
                if carry and self.marks:
                    marks.pop()
                out.append(Table(self.title if not out else f"{self.title} (continued)",
                                 self.columns, rows, self.size, links=links,
                                 marks=marks))  # fmt: skip
                rows, links, marks, used = [], [], [], 0.0
                if carry:
                    rows, used = carry, self._row_h(carry[0])
                    if self.links:
                        links.append("")
                    if self.marks:
                        marks.append("")
                elif group is not None and not isinstance(r, Heading):
                    cont = Heading(f"{group.text} (continued)")
                    rows, used = [cont], self._row_h(cont)
                    if self.links:
                        links.append("")
                    if self.marks:
                        marks.append("")
                h = self._row_h(r)
            if isinstance(r, Heading):
                group = r
            rows.append(r)
            if self.links:
                links.append(self.links[i] if i < len(self.links) else "")
            if self.marks:
                marks.append(self.marks[i] if i < len(self.marks) else "")
            used += h
        title = self.title if not out else f"{self.title} (continued)"
        out.append(Table(title, self.columns, rows, self.size, self.notes, links, marks))
        return out

    def draw(self, x: float, y: float) -> list:
        sz = self.size
        out: list = [Text(x, y + sz * 0.8, self.title.upper(), sz * 1.25, color=INK,
                          anchor="start", layer="notes")]  # fmt: skip
        y += sz * 2.4
        top = y
        spans: list[tuple[float, float]] = []  # rows the column rules cross (not headings)
        marked: list[tuple[str, float, float]] = []  # revision, top and bottom of marked rows
        for i, row in enumerate([tuple(c.label.upper() for c in self.columns), *self.rows]):
            h = self._row_h(row)
            mark = self.marks[i - 1] if 0 < i <= len(self.marks) else ""
            if mark:
                if marked and marked[-1][0] == mark and abs(marked[-1][2] - y) < COINCIDENT_MM:
                    marked[-1] = (mark, marked[-1][1], y + h)
                else:
                    marked.append((mark, y, y + h))
            if i == 0:
                out.append(Rect(x, y, self.width, h, fill="#e9e8e3", stroke=INK, width=0.25,
                                layer="notes"))  # fmt: skip
            if not isinstance(row, Heading):
                spans.append((y, y + h))
            if isinstance(row, Heading):
                out.append(Rect(x, y, self.width, h, fill="#f3f2ee", layer="notes"))
                for j, line in enumerate(self._lines(row)[0]):
                    out.append(Text(x + 1.0, y + sz * 0.45 + sz * 0.7 + j * sz * 1.35, line, sz,
                                    color=INK, anchor="start", layer="notes"))  # fmt: skip
                y += h
                out.append(Line(x, y, x + self.width, y, stroke=INK, width=0.13, layer="notes"))
                continue
            href = self.links[i - 1] if 0 < i <= len(self.links) else ""
            cells: list = [Rect(x, y, self.width, h, layer="notes")] if href else []
            cx = x
            for lines, col in zip(self._lines(row), self.columns, strict=True):
                tx = {"start": cx + 1.0, "middle": cx + col.width_mm / 2,
                      "end": cx + col.width_mm - 1.0}[col.align]  # fmt: skip
                for j, line in enumerate(lines):
                    cells.append(Text(tx, y + sz * 0.45 + sz * 0.7 + j * sz * 1.35,
                                      line, sz, color=INK,
                                      anchor=col.align, layer="notes"))  # fmt: skip
                cx += col.width_mm
            if href:  # the whole row, under an unpainted box, so a click anywhere on it works
                out.append(Group(tuple(cells), title=", ".join(str(c) for c in row[:2] if c),
                                 meta=Meta(href=href)))  # fmt: skip
            else:
                out += cells
            y += h
            out.append(Line(x, y, x + self.width, y, stroke=INK,
                            width=0.25 if i == 0 else 0.13, layer="notes"))  # fmt: skip
        merged: list[list[float]] = []
        for a, b in spans:
            if merged and abs(merged[-1][1] - a) < 1e-9:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        cx = x
        for col in self.columns:
            for a, b in merged:
                out.append(Line(cx, a, cx, b, stroke=INK, width=0.13, layer="notes"))
            cx += col.width_mm
        out.append(Rect(x, top, self.width, y - top, stroke=INK, width=0.35, layer="notes"))
        for rev, y0, y1 in marked:
            pad, inset = sz * 0.5, sz * 0.12  # scallops bulge out: keep them off the next rows
            c = cloud((x - pad, y0 + inset, x + self.width + pad, y1 - inset), sz * 1.0)
            out.append(replace(c, stroke=INK, width=0.35, layer="notes"))
            out += _revision_delta(x - pad - sz * 2.2, (y0 + y1) / 2 + sz * 0.9, sz * 2.6, rev)
        y += sz
        for n in self.notes:
            for line in wrap(n, sz * 0.9, self.width):
                out.append(Text(x, y + sz * 0.6, line, sz * 0.9, color=MUTED, anchor="start",
                                layer="notes"))  # fmt: skip
                y += sz * 1.3
        return out


def _revision_delta(x: float, y: float, size: float, revision: str) -> list:
    """A revision delta: a triangle ``size`` wide holding ``revision``, its base centered
    under (x, y)."""
    h = size * math.sqrt(3) / 2
    tri = ((x - size / 2, y), (x + size / 2, y), (x, y - h))
    return [Polygon(tri, fill=PAPER_COLOR, stroke=INK, width=0.35, layer="notes"),
            Text(x, y - h * 0.36, revision, size * 0.42, color=INK, layer="notes")]  # fmt: skip


@dataclass(frozen=True, slots=True)
class RowChange:
    """One row that changed between two issues of a table: ``kind`` (``"added"``,
    ``"changed"`` or ``"removed"``), its ``key`` (the cells of the key columns) and, for a
    changed row, the headings of the columns that changed."""

    kind: str
    key: tuple[str, ...]
    columns: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TableDiff:
    """The new issue of a table with its changed rows marked (``table``), and the
    ``changes``, in the new table's order, then the removed rows in the old one's."""

    table: Table
    changes: tuple[RowChange, ...]

    def counts(self) -> dict[str, int]:
        """How many rows were added, changed and removed."""
        out = {"added": 0, "changed": 0, "removed": 0}
        for c in self.changes:
            out[c.kind] += 1
        return out


def flow(
    tables: Sequence[Table], box: Box, *, gap: float = 10.0
) -> list[list[tuple[Table, float, float]]]:
    """``tables`` laid out in ``box`` (x, y, width, height in sheet mm) as a newspaper sets
    columns: each table below the one before, a new column to the right when the next one
    doesn't fit below, and a new sheet when the columns are full. A table taller than the box
    is cut into parts that fit (``Table.split``). Gives each sheet's ``(table, x, y)`` placings,
    for ``Sheet.tables``; no sheets for no tables.

    >>> t = Table("Spans", [Column("Span", 20), Column("Length (m)", 25)], [("S-1", 60)] * 30)
    >>> [[(p.title, x, y) for p, x, y in sheet] for sheet in flow([t, t], (0, 0, 100, 80))]
    ... # doctest: +NORMALIZE_WHITESPACE
    [[('Spans', 0, 0), ('Spans (continued)', 55.0, 0)],
     [('Spans', 0, 0), ('Spans (continued)', 55.0, 0)]]
    """
    x0, y0, w, h = box
    pages: list[list[tuple[Table, float, float]]] = [[]]
    x, y, col_w = x0, y0, 0.0
    for t in tables:
        for part in t.split(h) if t.height() > h else [t]:
            if part.width > w:
                raise SheetError(f"table {part.title!r} is {part.width:.0f} mm wide; the box is "
                                 f"{w:.0f} mm")  # fmt: skip
            if y > y0 and y + part.height() > y0 + h:  # the next column
                x, y, col_w = x + col_w + gap, y0, 0.0
            if x + part.width > x0 + w:  # the next sheet
                pages.append([])
                x, y, col_w = x0, y0, 0.0
            pages[-1].append((part, x, y))
            y += part.height() + gap
            col_w = max(col_w, part.width)
    return [p for p in pages if p]


def compare_tables(old: Table, new: Table, revision: str, keys: Sequence[int | str] = (0,),
                   removed_note: bool = True) -> TableDiff:  # fmt: skip
    """What changed in a schedule since its last issue: ``new`` with every added or changed
    row marked with ``revision`` (a revision cloud and a delta when drawn), the changes, and,
    with ``removed_note``, a note under the table naming the rows removed. Rows are matched by
    their ``keys`` columns (indexes or headings), so a row that moved keeps its identity;
    ``Heading`` rows are not compared. Both tables must have the same columns."""
    if [c.label for c in old.columns] != [c.label for c in new.columns]:
        raise SheetError("compare_tables needs both tables to have the same columns.")
    names = [c.heading for c in new.columns]
    idx = [k if isinstance(k, int) else names.index(k) for k in keys]

    def key(row) -> tuple[str, ...]:
        return tuple(row[i] for i in idx)

    before: dict[tuple[str, ...], tuple] = {}
    for r in old.rows:
        if not isinstance(r, Heading):
            if key(r) in before:
                raise SheetError(f"Two rows of the old {old.title!r} share the key {key(r)}.")
            before[key(r)] = r
    marks: list[str] = []
    changes: list[RowChange] = []
    seen: set[tuple[str, ...]] = set()
    for r in new.rows:
        if isinstance(r, Heading):
            marks.append("")
            continue
        k = key(r)
        if k in seen:
            raise SheetError(f"Two rows of the new {new.title!r} share the key {k}.")
        seen.add(k)
        was = before.get(k)
        if was is None:
            changes.append(RowChange("added", k))
            marks.append(revision)
        elif tuple(was) != tuple(r):
            cols = tuple(n for n, a, b in zip(names, was, r, strict=True) if a != b)
            changes.append(RowChange("changed", k, cols))
            marks.append(revision)
        else:
            marks.append("")
    gone = [k for k in before if k not in seen]
    changes += [RowChange("removed", k) for k in gone]
    notes = list(new.notes)
    if removed_note and gone:
        listed = ", ".join(" ".join(k) for k in gone)
        notes.append(f"Removed in revision {revision}: {listed}.")
    table = replace(new, notes=notes, marks=marks)
    return TableDiff(table, tuple(changes))


# --- views, legends and notes ---------------------------------------------------------------


@dataclass
class View:
    """A drawing placed on a sheet, in ``box`` (x, y, width, height in mm, from the sheet's
    top-left), at ``scale`` (a ``Scale``, a standard scale's label, ``"fit"`` for the largest
    standard scale that fits, or ``"NTS"`` to fit it without one). ``title`` and ``number``
    make the view title under it: a bubble with the view number over the sheet number, the
    title and the scale with a graphic scale. ``crop`` (x, y, width, height in the drawing's
    units) shows part of the drawing: an enlarged plan of a room. ``min_text_mm`` makes the
    view's text annotative, as CAD does: text that would print smaller is set at that size,
    so a plan's labels stay legible at 1:100.

    ``ref`` names the view for the reference marks that point to it (``draw.marks``), and
    ``marks`` are the marks placed on it: section cuts, detail callouts and elevation markers
    whose bubbles the set fills in with the target's view and sheet numbers. ``north_deg``
    draws a north arrow in the view's top right corner, turned that many degrees
    counterclockwise from straight up the page.

    ``keynotes`` tags keynotes of the set's register on the view (``draw.keynotes``), placed
    in the drawing's units; with ``model_keynotes`` (the default) every part of the drawing
    whose ``Meta`` data names a keynote is tagged too. ``match_lines`` mark where a plan cut
    into views continues (``draw.marks.MatchLine``).

    ``turn_deg`` turns the drawing that many degrees counterclockwise, with its marks and its north
    arrow. Its text turns too, and stays the right way up: none reads upside down. ``box`` and the
    view's title stay straight, and at an angle a ``crop`` shows what its corners reach.

    ``changes`` are the places that changed since the last issue (``DrawingDiff.clouds``), each
    drawn in a revision cloud with its revision in a triangle, over the plan in its own colors.

    A view with a ``title`` leaves out what its drawing has for a page of its own
    (``Drawing.page_parts``). The sheet draws the title, the graphic scale and a north arrow at the
    right end of the view's title. It has a legend of its own, or lists the drawing's in its notes
    column when that is free. ``as_drawn`` names the parts to keep on the drawing."""

    drawing: Drawing
    box: Box
    scale: Scale | str = "fit"
    title: str = ""
    number: str = ""
    crop: tuple[float, float, float, float] | None = None
    graphic_scale: bool = True
    min_text_mm: float = 0.0  # annotative text: text smaller on paper is set at this size
    ref: str = ""  # the name reference marks elsewhere in the set point to this view by
    marks: tuple[Reference, ...] = ()
    north_deg: float | None = None  # a north arrow, turned from straight up the page
    keynotes: tuple[KeynoteRef, ...] = ()
    model_keynotes: bool = True
    match_lines: tuple[
        MatchLine, ...
    ] = ()  # where the plan continues in other views  # tag parts whose Meta data names a keynote
    turn_deg: float = 0.0  # how far the drawing is turned, counterclockwise as seen on the page
    changes: tuple[ChangeCloud, ...] = ()  # what changed since the last issue, clouded
    as_drawn: tuple[str, ...] = ()  # the drawing's own page parts to keep: draw.drawing.PAGE_PARTS

    TITLE_MM = 12.0  # the room the view title takes under the view

    def _credit_lines(self) -> list[str]:
        """The credits of the static graphics in the view (``draw.graphics``), as lines under it."""
        words = " ".join(c.text for c in credits(self.drawing) if c.text)
        return wrap(words, _CREDIT_MM, self.box[2]) if words else []

    def _foot_mm(self) -> float:
        """The room its title and credits take under the drawing."""
        return (self.TITLE_MM if self.title else 0.0) + len(self._credit_lines()) * _CREDIT_ROW_MM

    def _credits(self) -> list[Text]:
        """Its credits, on the sheet."""
        x, y, _, h = self.box
        top = y + h - self._foot_mm()
        return [Text(x, top + (i + 0.5) * _CREDIT_ROW_MM, line, _CREDIT_MM, color=MUTED,
                     anchor="start", layer="notes")
                for i, line in enumerate(self._credit_lines())]  # fmt: skip

    def content(self) -> Drawing:
        """The drawing as the sheet shows it: without its ``page_parts``, but those ``as_drawn``,
        when the view has a title."""
        return self.drawing.without_page_parts(self.as_drawn) if self.title else self.drawing

    def left_to_sheet(self, part: str) -> tuple:
        """The shapes of one of the drawing's ``page_parts`` that the sheet stands in for: none
        when the view keeps them or its ``crop`` hides them."""
        shapes = self.drawing.page_parts.get(part, ())
        if part in self.as_drawn or not self.title or not shapes:
            return ()
        if self.crop:
            x, y, w, h = self.crop
            b = Drawing(items=list(shapes)).bounds()
            if not b or b[0] >= x + w or b[2] <= x or b[1] >= y + h or b[3] <= y:
                return ()
        return shapes

    def legend_entries(self, min_width: float = 0.0) -> list[tuple[list, str]]:
        """The drawing's own legend, as entries for the sheet's (``Legend.entries``), with no line
        thinner than ``min_width``."""
        shapes = self.left_to_sheet("legend")
        out = []
        for sample, label in itertools.batched(shapes, 2):
            k = 3.0 / sample.h
            t = Transform(k, 0, 0, k, 2.0 - sample.x * k, 1.0 - sample.y * k)
            one = replace(self.drawing, items=[sample], page_parts={})
            out.append((fold(one, t, {}, min_width=min_width), label.text))
        return out

    def frame(self) -> tuple[float, float, float, float]:
        """The part of the drawing shown (x, y, width, height in its units): the crop, else
        the drawing's ``view`` when it has framed itself, else everything drawn."""
        if self.crop:
            return self.crop
        shown = self.content()
        if shown.view != (0.0, 0.0, 100.0, 100.0):
            return shown.view
        b = shown.bounds()
        if not b:
            return shown.view
        return (b[0], b[1], b[2] - b[0], b[3] - b[1])

    def across(self) -> tuple[float, float]:
        """How wide and high what is shown is on the page, in the drawing's units, turned as the
        view turns it."""
        _, _, w, h = self.frame()
        if not self.turn_deg:
            return w, h
        t = math.radians(self.turn_deg)
        cos, sin = abs(math.cos(t)), abs(math.sin(t))
        return w * cos + h * sin, w * sin + h * cos

    def resolved(self, system: str) -> Scale:
        _, _, w, h = self.box
        room = h - self._foot_mm()
        fw, fh = self.across()
        nts = isinstance(self.scale, str) and self.scale.upper() == "NTS"
        if unscaled(self.drawing) and not nts:
            if self.scale == "fit":
                return NTS
            raise SheetError("a static graphic with no size in life has no scale: give it "
                             'width_mm, or the view "NTS".')  # fmt: skip
        if self.scale == "fit":
            u = _unit_mm(self.drawing)
            return fit_scale(fw * u, fh * u, w, room, system=system)
        if nts:
            return NTS
        return scale(self.scale)

    def place(
        self, system: str, styles: dict[str, Style], *, min_width: float = 0.0, units: str = ""
    ) -> tuple[list, Scale, Box]:
        """The view's shapes on the sheet, its scale, and the box the drawing takes, with its
        dimensions in ``units`` (``draw.lengths.SHEET_UNITS``; as drawn when empty). A cropped
        view's shapes reach past its box: draw them in a ``Group`` with ``clip=box`` (``clip``
        cuts them to it where there is no clip)."""
        t, s, placed = self.transform(system)
        items = fold(self.content(), t, styles, min_width=min_width, units=units,
                     min_text=self.min_text_mm)  # fmt: skip
        if self.min_text_mm:
            items = [_legible(it, self.min_text_mm) for it in items]
        if self.turn_deg:
            items = [_upright(it) for it in items]
        return items, s, placed

    def keynote_refs(self) -> list[KeynoteRef]:
        """The keynotes tagged on this view: its own ``keynotes``, then those its drawing's
        parts name (with ``model_keynotes``)."""
        return [*self.keynotes, *(refs_in(self.drawing) if self.model_keynotes else ())]

    def transform(self, system: str) -> tuple[Transform, Scale, Box]:
        """How the view's drawing goes onto the sheet: the transform from its units to sheet
        mm, its scale, and the box the drawing takes, centered in the room over the title."""
        x, y, w, h = self.box
        room = h - self._foot_mm()
        fx, fy, fw, fh = self.frame()
        s = self.resolved(system)
        wide, high = self.across()
        k = min(w / wide, room / high) if s.nts else _unit_mm(self.drawing) / s.ratio
        pw, ph = wide * k, high * k
        ox, oy = x + (w - pw) / 2, y + (room - ph) / 2
        box = (ox, oy, pw, ph)
        if self.turn_deg:
            middle = Transform.translate(x + w / 2, y + room / 2)
            turned = Transform.rotate(self.turn_deg) @ Transform.scale(k)
            return middle @ turned @ Transform.translate(-fx - fw / 2, -fy - fh / 2), s, box
        return Transform(k, 0, 0, k, ox - fx * k, oy - fy * k), s, box


def _upright(it: Any) -> Any:
    """A placed shape whose text reads left to right or upward: one that a turned view leaves upside
    down is turned over where it is."""
    if isinstance(it, Group):
        return replace(it, items=tuple(_upright(i) for i in it.items))
    if not isinstance(it, Text):
        return it
    angle = (it.rotate + 180) % 360 - 180
    if -90 + _TURN_DEG < angle <= 90 + _TURN_DEG:
        return it
    b = shape_bounds(it, IDENTITY, it.size)
    if b is None:
        return it
    return replace(it, x=b[0] + b[2] - it.x, y=b[1] + b[3] - it.y, rotate=(it.rotate + 180) % 360)


_CREDIT_MM = 2.0  # the text of a static graphic's credit
_CREDIT_ROW_MM = 3.2  # and a line of it
_TURN_DEG = 0.01  # angles this close are the same


def _segment(a, b, box: Box):
    """The part of segment a-b inside ``box`` (Liang-Barsky), or None."""
    x, y, w, h = box
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - x), (dx, x + w - x0), (-dy, y0 - y), (dy, y + h - y0)):
        if p == 0:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def _clip_polygon(points, box: Box) -> list:
    """``points`` cut to ``box`` (Sutherland-Hodgman)."""
    x, y, w, h = box
    edges = ((lambda p: p[0] >= x, lambda a, b: _at_x(a, b, x)),
             (lambda p: p[0] <= x + w, lambda a, b: _at_x(a, b, x + w)),
             (lambda p: p[1] >= y, lambda a, b: _at_y(a, b, y)),
             (lambda p: p[1] <= y + h, lambda a, b: _at_y(a, b, y + h)))  # fmt: skip
    out = list(points)
    for inside, cut in edges:
        if not out:
            break
        src, out = out, []
        for i, cur in enumerate(src):
            prev = src[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
    return out


def _at_x(a, b, x):
    t = (x - a[0]) / (b[0] - a[0])
    return (x, a[1] + t * (b[1] - a[1]))


def _at_y(a, b, y):
    t = (y - a[1]) / (b[1] - a[1])
    return (a[0] + t * (b[0] - a[0]), y)


def clip(it: Any, box: Box) -> list:
    """A placed shape cut to ``box`` (x, y, width, height): lines and outlines are cut at its
    edges, and anything else is kept whole when its anchor is inside and left out when not.
    What a cropped view shows.

    Parameters
    ----------
    it
        The placed shape.
    box
        The box, (x, y, width, height).

    Returns
    -------
    list
        What shows inside the box.
    """
    x, y, w, h = box

    def inside(px, py):
        return (
            x - COINCIDENT_MM <= px <= x + w + COINCIDENT_MM
            and y - COINCIDENT_MM <= py <= y + h + COINCIDENT_MM
        )

    if isinstance(it, Line):
        seg = _segment((it.x1, it.y1), (it.x2, it.y2), box)
        if not seg:
            return []
        (a, b), (c, d) = seg
        return [replace(it, x1=a, y1=b, x2=c, y2=d)]
    if isinstance(it, Curve):  # cut as the line it is drawn as
        line = Polyline(tuple(curve_points(it.points)), it.stroke, it.width, it.dash, it.layer,
                        it.title, it.style, it.meta)  # fmt: skip
        return clip(line, box)
    if isinstance(it, Polyline):
        out: list = []
        run: list = []
        for p, q in itertools.pairwise(it.points):
            seg = _segment(p, q, box)
            if seg and run and math.dist(run[-1], seg[0]) < COINCIDENT_MM:
                run.append(seg[1])
            else:
                if len(run) > 1:
                    out.append(replace(it, points=tuple(run)))
                run = list(seg) if seg else []
        if len(run) > 1:
            out.append(replace(it, points=tuple(run)))
        return out
    if isinstance(it, Rect):
        x0, y0 = max(it.x, x), max(it.y, y)
        x1, y1 = min(it.x + it.w, x + w), min(it.y + it.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return []
        return [replace(it, x=x0, y=y0, w=x1 - x0, h=y1 - y0)]
    if isinstance(it, Polygon):
        pts = _clip_polygon(it.points, box)
        return [replace(it, points=tuple(pts))] if len(pts) >= 3 else []
    if isinstance(it, (Circle, Ring, Arc)):
        return [it] if inside(it.cx, it.cy) else []
    if isinstance(it, Text):
        return [it] if inside(it.x, it.y) else []
    if isinstance(it, Earth):
        x0, y0 = max(it.x, x), max(it.y, y)
        x1, y1 = min(it.x + it.w, x + w), min(it.y + it.h, y + h)
        return [replace(it, x=x0, y=y0, w=x1 - x0, h=y1 - y0)] if x1 > x0 and y1 > y0 else []
    return [it]


def _view_title(x: float, y: float, title: str, number: str, sheet: str, s: Scale,
               units: str, *, graphic: bool = True) -> list:  # fmt: skip
    """A view title at (x, y), its top-left: the view bubble (number over sheet number), the
    title underlined, and the scale under it with a graphic scale.

    Parameters
    ----------
    x
        Its left edge.
    y
        Its top edge.
    title
        The view's title.
    number
        The view's number.
    sheet
        The number of the sheet it is on.
    s
        The view's scale.
    units
        ``mm`` for a graphic scale in meters, ``in`` or ``ft-in`` for one in feet, and
        ``ft-in+mm`` or ``mm+ft-in`` for one of each.
    graphic
        Whether to add a graphic scale.

    Returns
    -------
    list
        The shapes.
    """
    r = 4.5
    out: list = [Circle(x + r, y + r + 0.5, r, fill=PAPER_COLOR, stroke=INK, width=0.35,
                        layer="notes"),
                 Line(x, y + r + 0.5, x + 2 * r, y + r + 0.5, stroke=INK, width=0.25,
                      layer="notes"),
                 Text(x + r, y + r - 1.6, number or "–", 2.8, color=INK, layer="notes"),
                 Text(x + r, y + r + 2.6, sheet, 1.9, color=INK, layer="notes")]  # fmt: skip
    tx = x + 2 * r + 3
    head = title.upper()
    w = text_width(head, 3.2)
    out += [Text(tx, y + 3.0, head, 3.2, color=INK, anchor="start", layer="notes"),
            Line(tx, y + 5.4, tx + max(w, 40), y + 5.4, stroke=INK, width=0.5, layer="notes"),
            Text(tx, y + 8.2, f"SCALE: {s.label}", 2.2, color=INK, anchor="start",
                 layer="notes")]  # fmt: skip
    if graphic and not s.nts:
        each = units.split("+")
        for i, unit in enumerate(each):
            top = y + (2.0 if len(each) == 1 else 0.6 + 4.8 * i)
            out += scale_bar(s, tx + max(w, 40) + 6, top, units=unit, length_mm=40.0)
    return out


@dataclass
class Legend:
    """A legend: entries of (sample shapes in a 12 × 5 mm box from (0, 0), description)."""

    title: str
    entries: list[tuple[list, str]]
    size: float = 2.0

    def height(self) -> float:
        return self.size * 2.4 + len(self.entries) * self.size * 3.0

    def draw(self, x: float, y: float, width: float) -> list:
        sz = self.size
        out: list = [Text(x, y + sz * 0.8, self.title.upper(), sz * 1.25, color=INK,
                          anchor="start", layer="notes")]  # fmt: skip
        y += sz * 2.4
        for sample, text in self.entries:
            t = Transform.translate(x, y + (sz * 3.0 - 5.0) / 2)
            out += [_moved(it, t) for it in sample]
            out.append(Text(x + 16, y + sz * 1.5, text, sz, color=INK, anchor="start",
                            layer="notes"))  # fmt: skip
            y += sz * 3.0
        return out


def _moved(it, t: Transform):
    styles: dict[str, Style] = {}
    folded = fold(Drawing(items=[it], stroke=0.25), t, styles)
    return folded[0] if len(folded) == 1 else Group(tuple(folded))


def swatch(fill: str, stroke: str = INK, *, dash: bool = False) -> list:
    """A legend sample: a filled box.

    Parameters
    ----------
    fill
        The box's fill.
    stroke
        Its outline.
    dash
        Whether the outline is dashed.

    Returns
    -------
    list
        The shapes.
    """
    return [Rect(0, 0.5, 12, 4, fill=fill, stroke=stroke, width=0.25, dash=dash)]


def stroke_sample(color: str, width: float = 0.5, *, dash: bool = False) -> list:
    """A legend sample: a line.

    Parameters
    ----------
    color
        The line's color.
    width
        Its width.
    dash
        Whether it is dashed.

    Returns
    -------
    list
        The shapes.
    """
    return [Line(0, 2.5, 12, 2.5, stroke=color, width=width, dash=dash)]


def notes_block(title: str, notes: list[str], x: float, y: float, width: float,
                *, size: float = 2.0, numbered: bool = True) -> tuple[list, float]:  # fmt: skip
    """Numbered notes wrapped to ``width``, under a title; with the height they take.

    Parameters
    ----------
    title
        The block's title.
    notes
        The notes.
    x
        Its left edge.
    y
        Its top edge.
    width
        The width to wrap to.
    size
        The text size.
    numbered
        Whether to number the notes.

    Returns
    -------
    tuple[list, float]
        The shapes, and the height they take.
    """
    out: list = [Text(x, y + size * 0.8, title.upper(), size * 1.25, color=INK, anchor="start",
                      layer="notes")]  # fmt: skip
    yy = y + size * 2.6
    hang = size * 2.6 if numbered else 0.0
    for i, n in enumerate(notes, 1):
        if numbered:
            out.append(Text(x, yy, f"{i}.", size, color=INK, anchor="start", layer="notes"))
        for line in wrap(n, size, width - hang):
            out.append(Text(x + hang, yy, line, size, color=INK, anchor="start", layer="notes"))
            yy += size * 1.35
        yy += size * 0.45
    return out, yy - y


def _keynotes_block(notes: list[Keynote], x: float, y: float, width: float,
                   size: float = 2.0, shape: str = "hexagon") -> tuple[list, float]:  # fmt: skip
    """A sheet's keynote list under a title: each key in its tag ``shape`` (a hexagon unless
    the set says otherwise), its text wrapped beside it and its spec section after it; with
    the height it takes."""
    from .tags import Placed, Tag, _half

    out: list = [Text(x, y + size * 0.8, "KEYNOTES", size * 1.25, color=INK, anchor="start",
                      layer="notes")]  # fmt: skip
    yy = y + size * 2.6
    hang = size * 6.0
    for n in notes:
        tag = Tag((0, 0), n.key, shape, "notes")
        hw, hh = _half(tag, size)
        out += printable(Placed(tag, (x + hw, yy), hw, hh, size, False).shapes())
        text = f"{n.text} (Section {n.spec})" if n.spec else n.text
        lines = wrap(text, size, width - hang)
        for i, line in enumerate(lines):
            out.append(Text(x + hang, yy + i * size * 1.35, line, size, color=INK,
                            anchor="start", layer="notes"))  # fmt: skip
        yy += max(len(lines) * size * 1.35, hh * 2) + size * 0.6
    return out, yy - y


def _symbols_block(entries: list[tuple[list, str]], x: float, y: float, width: float,
                   size: float = 2.0) -> list:  # fmt: skip
    """Symbols under a title: each sample at its own size in a column as wide as the widest,
    its description wrapped beside it, with a gap between rows."""
    out: list = [Text(x, y + size * 0.8, "SYMBOLS", size * 1.25, color=INK, anchor="start",
                      layer="notes")]  # fmt: skip
    boxes = [Drawing(items=list(sample)).bounds() or (0.0, 0.0, 12.0, 5.0)
             for sample, _ in entries]  # fmt: skip
    col = max([12.0, *(b[2] - b[0] for b in boxes)]) + size * 2
    yy = y + size * 2.6
    for (sample, text), (x0, y0, _x1, y1) in zip(entries, boxes, strict=True):
        lines = wrap(text, size, width - col)
        h = max(y1 - y0, len(lines) * size * 1.35)
        t = Transform.translate(x - x0, yy + (h - (y1 - y0)) / 2 - y0)
        out += [_moved(it, t) for it in sample]
        top = yy + (h - len(lines) * size * 1.35) / 2 + size * 0.7
        for i, line in enumerate(lines):
            out.append(Text(x + col, top + i * size * 1.35, line, size, color=INK,
                            anchor="start", layer="notes"))  # fmt: skip
        yy += h + size * 1.5
    return out


def pen_table(pens: PenTable, size: float = 2.0) -> Table:
    """``pens`` as a table to print on a sheet: each pen, its width and the layers that take
    it."""
    rows = []
    for name, w in sorted(pens.pens.items(), key=lambda p: p[1]):
        on = ", ".join(lay for lay, pen in pens.layers.items() if pen == name)
        rows.append((name, f"{w:g}", on))
    cols = [Column("Pen", 26), Column("Width", 16, "end", "mm"), Column("Layers", 64)]
    return Table("Pen table", cols, rows, size, notes=[pens.name] if pens.name else [])


def key_outlines(drawing: Drawing, area: str | Box) -> list[tuple[tuple[float, float], ...]]:
    """The outlines a key plan shades for ``area``, in the drawing's units: a box (x, y, width,
    height) as is, or every rectangle and polygon whose ``Meta`` id is ``area``, or that sits in
    a group with that id. Empty when no shape has the id."""
    if not isinstance(area, str):
        x, y, w, h = area
        return [((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
    out: list[tuple[tuple[float, float], ...]] = []

    def visit(items, t: Transform, hit: bool) -> None:
        for it in items:
            here = hit or getattr(getattr(it, "meta", None), "id", "") == area
            if isinstance(it, Group):
                visit(it.items, t @ it.transform, here)
            elif here and isinstance(it, Rect):
                corners = ((it.x, it.y), (it.x + it.w, it.y), (it.x + it.w, it.y + it.h),
                           (it.x, it.y + it.h))  # fmt: skip
                out.append(tuple(t.apply(*p) for p in corners))
            elif here and isinstance(it, Polygon):
                out.append(tuple(t.apply(*p) for p in it.points))

    visit(drawing.items, IDENTITY, False)
    return out


# --- the project, the sheet and the set ------------------------------------------------------


def _following(number: str, taken: Iterable[str]) -> list[str]:
    """The free sheet numbers after ``number`` in its series."""
    try:
        parse_number(number)
    except SheetError:
        return []
    digits = len(number) - len(number.rstrip("0123456789"))
    head, n = number[: len(number) - digits], int(number[len(number) - digits :])
    last = min((n // 100 + 1) * 100, 10**digits)
    out = [f"{head}{i:0{digits}d}" for i in range(n + 1, last)]
    return [i for i in out if i not in set(taken)]


def _anchor(number: str) -> str:
    """A sheet number as the page's anchor (``Drawing.anchor``), or ``""`` when a page can't
    be named by it."""
    from .links import LinkError, check_anchor

    try:
        return check_anchor(number)
    except LinkError:
        return ""


@dataclass
class Project:
    """What every title block says of the project and who drew it.

    ``notice`` is the copyright notice over the sheet's title and in the files' metadata. Without
    one it is ``refsheets.layout.notice()``, "© <year> ictdesign.dev · CC BY 4.0" with the year of
    the library's release: a firm that issues a set gives its own, or ``""`` for none."""

    name: str
    number: str = ""
    client: str = ""
    address: str = ""
    firm: str = ""
    firm_address: str = ""
    issue: str = "Issued for construction"
    date: str = ""
    drawn: str = ""
    checked: str = ""
    approved: str = ""
    stamps: tuple[str, ...] = ("RCDD", "PE")
    division: str = "Division 27 · Communications"
    notice: str | None = None  # None is the library's
    url: str = ""  # the designer's web page: the firm's name in the title block links to it
    # Over the firm's name in the title block: yours, from ``draw.logos.read_logo``. None shows
    # the ictdesign.dev logo as an example until there is a firm; False shows none.
    logo: Drawing | Literal[False] | None = None
    # Your own fields, for a title block of your own that names them (``draw.title_block``)
    fields: dict[str, str] = field(default_factory=dict)

    def notice_text(self) -> str:
        """The notice the sheets carry: the project's own, else the library's.

        Returns
        -------
        str
            The notice; empty when the project wants none.

        >>> Project("Hall 1", firm="Example Co.", notice="© 2026 Example Co.").notice_text()
        '© 2026 Example Co.'
        """
        from ..refsheets.layout import notice

        return notice() if self.notice is None else self.notice

    def about(self, title: str) -> dict[str, str]:
        """What the files say of a page or a set (``Drawing.about``): who drew it, the notice and
        the license that names.

        Parameters
        ----------
        title
            The page's or the set's title.

        Returns
        -------
        dict[str, str]
            The terms.
        """
        from ..refsheets.layout import CREDIT, LICENSE, LICENSE_URL

        out = {"title": title, "creator": self.firm or CREDIT, "publisher": CREDIT}
        if rights := self.notice_text():
            out["rights"] = rights
        if rights.endswith(LICENSE):
            out["license"] = LICENSE_URL
        return out

    def title_logo(self) -> Drawing | None:
        """The logo the title block shows: the project's own; the ictdesign.dev logo, as an
        example, when the project names no firm; otherwise none."""
        if self.logo is None:
            return None if self.firm else ictdesign_logo()
        return self.logo or None


@dataclass
class Sheet:
    """One sheet: its UDS ``number`` and ``title``, the views on it, its ``notes`` (numbered,
    in the sheet notes area above the title block's left edge), ``legend``, ``tables`` and
    other placed shapes (``items``, in sheet mm). ``revisions`` names the set's revisions this
    sheet was issued at; empty means all of them. ``key_areas`` are what the title block's key
    plan shades on this sheet: ``Meta`` ids of the key plan's areas, or boxes (x, y, width,
    height) in its units, such as a view's ``crop`` (``key_outlines``). ``fields`` are what this
    sheet's title block says instead of the project: a field of your own, or one such as
    ``drawn``. ``paper`` is a size of its own, and ``keyplan`` a key plan of its own."""

    number: str
    title: str
    views: list[View] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    notes_title: str = "Sheet notes"
    legend: Legend | None = None
    tables: list[tuple[Table, float, float]] = field(default_factory=list)  # table, x, y
    items: list = field(default_factory=list)
    revisions: tuple[str, ...] = ()
    key_areas: tuple[str | Box, ...] = ()  # what the key plan shades: Meta ids or boxes
    fields: dict[str, str] = field(default_factory=dict)  # the title block's, over the project's
    paper: Paper | str = ""  # its own size; the set's when empty
    keyplan: Drawing | None = None  # its own key plan; the set's when None


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong on a sheet: the kind of problem, what is wrong and the sheet's number
    (``refs``)."""


def _on(number: str, kind: str, message: str) -> Problem:
    return Problem(kind, message, (number,))


def _check_graphics(page: Drawing, number: str) -> list[Problem]:
    """Static graphics that nobody may be allowed to use, and pictures too coarse to print."""
    from ..data import by_slug

    out = [Problem("credit", f"{c.title or c.id}: say what lets you use it "
                   "(read_graphic's license), so the sheet can be issued.", (number,),
                   severity="warning")
           for c in credits(page) if not c.license]  # fmt: skip
    rule = by_slug("legibility", "picture")["print"]
    least = float(rule["min_ppi"])
    out += [Problem("picture", f"{title} has {ppi:.0f} pixels per inch at its size on the sheet, "
                    f"under {least:g}: use a larger picture or a smaller view.", (number,),
                    severity="warning", source=rule["source"])
            for title, ppi in print_ppi(page) if ppi < least]  # fmt: skip
    return out


def _quoted(texts: list[str]) -> str:
    """The first three of ``texts`` in quotes, and how many more there are."""
    more = f" and {len(texts) - 3} more" if len(texts) > 3 else ""
    return ", ".join(f"“{t if len(t) <= 48 else t[:45] + '…'}”" for t in texts[:3]) + more


_PAST_MM = 0.5  # content this far past the drawing space is reported, as for a view and its box
_VIEW_OVERLAP_MM = 0.5  # and views that share a strip wider than this
LOGO_MM = 16.0  # the tallest a logo is drawn in it, on ARCH D and larger
_INDEX_GAP_MM = 10.0  # between parts of a sheet index side by side
_MAX_LAID = 16  # layouts of the index kept
_SENT = "●"  # a sheet sent at an issue, in the index
NOTES_MM = 120.0  # the sheet notes column, left of the title block


@dataclass(frozen=True, slots=True)
class OtherSheet:
    """A sheet of the project that another firm issues (``SheetSet.others``): the sheet index names
    it under the firm, and marks on the set's own sheets can point to it. ``views`` are the views on
    it that they point to: the name a mark gives as its ``target``, and the view's number there.
    ``revision`` is the one it was last seen at.

    >>> stairs = OtherSheet("A-301", "Stair sections", "Example Architects", {"stair-2": "4"})
    >>> stairs.views["stair-2"]
    '4'
    """

    number: str
    title: str
    by: str
    views: Mapping[str, str] = field(default_factory=dict)
    revision: str = ""

    def __post_init__(self) -> None:
        if not self.number or not self.by:
            raise SheetError("A sheet by others needs its number and who issues it (by).")


@dataclass
class SheetSet:
    """The sheets of ``project`` on ``paper``, with the set's ``revisions`` (oldest first).
    ``cover`` and ``index`` add a cover sheet and a sheet index (``index_number``, which may
    also carry general notes and a legend of its own: pass a ``Sheet`` with that number and it
    gets the index added). An index too long for its sheet goes on over sheets of its own, at the
    next free numbers. It names the sheets ``others`` issue after the set's, and with
    ``index_issues`` it has a column for each revision that marks the sheets sent at it.

    ``units`` shows the set's lengths in feet and inches (``"ft-in"``) or in millimeters
    (``"mm"``), or in both, the first one first (``"ft-in+mm"``, ``"mm+ft-in"``),
    whatever its drawings and tables were made in: every dimension that states the
    length it is drawn at, the graphic scales, and, with ``ft-in``, a table's columns in mm, m
    and m² (``Table.in_units``). The drawings themselves are not changed. ``check`` names the
    dimensions left as they were."""

    project: Project
    sheets: list[Sheet]
    paper: Paper | str = "ARCH D"
    revisions: list[Revision] = field(default_factory=list)
    cover: bool = True
    cover_number: str = "T-000"
    index_number: str = "T-001"
    min_text_mm: float = 1.8
    min_line_mm: float = 0.13
    keyplan: Drawing | None = None  # drawn in every title block, shading each sheet's key_areas
    system: str = ""  # the scales views pick from; the paper's when empty
    order: str = ""  # disciplines first, in this order (``"TEM"``); then the UDS order
    keynotes: KeynoteRegister | None = None  # the set's keynotes (draw.keynotes)
    keynote_shape: str = "hexagon"  # the frame of every keynote tag: a draw.tags.SHAPES name
    pens: PenTable | None = None  # the pens lines print in (draw.pens); widths as drawn if None
    general_number: str = ""  # the general notes, symbols and abbreviations sheet; none if ""
    general_notes: list[str] = field(default_factory=list)  # notes that hold on every sheet
    abbreviations: dict[str, str] = field(default_factory=dict)  # the project's, all of them
    specs: dict[str, str] = field(default_factory=dict)  # spec sections: number -> title
    units: str = ""  # one of lengths.SHEET_UNITS; lengths as drawn when empty
    stamp: DesignStamp | None = None  # in every title block: a QR link and id (draw.stamp)
    # the title block's layout, or its file (draw.title_block); None is the library's
    title_block: TitleBlock | str | Path | None = None
    others: list[OtherSheet] = field(default_factory=list)  # sheets of the project by other firms
    index_issues: bool = False  # a column in the sheet index for each revision
    _whole: SheetSet | None = field(default=None, init=False, repr=False, compare=False)
    # the index as laid out, by what is in it: every page and every mark asks for it
    _laid_index: dict[Any, list[list[tuple[Table, float, float]]]] = field(
        default_factory=dict, init=False, repr=False, compare=False)  # fmt: skip

    GENERAL_TITLE = "General notes, symbols and abbreviations"

    def __post_init__(self):
        self.paper = paper(self.paper)
        self.system = self.system or self._paper.system
        self.specs = {spec_number(n): t for n, t in self.specs.items()}
        if self.units not in ("", *SHEET_UNITS):
            raise SheetError(f"units must be one of {', '.join(SHEET_UNITS)}, or empty for "
                             f"lengths as drawn, not {self.units!r}.")  # fmt: skip
        if isinstance(self.title_block, str | Path):
            self.title_block = read_title_block(self.title_block)
        meant = [paper(p).name for p in self._block.papers]
        if meant and self._paper.name not in meant:
            raise SheetError(f"The title block {self._block.name} is for {', '.join(meant)}, not "
                             f"{self._paper.name}.")  # fmt: skip
        from .tags import SHAPES

        if self.keynote_shape not in SHAPES:
            raise SheetError(f"keynote_shape must be one of {', '.join(SHAPES)}, not "
                                 f"{self.keynote_shape!r}.")  # fmt: skip

    # geometry of a page
    @property
    def _paper(self) -> Paper:
        """``paper`` as a ``Paper``, also after it was set to a size's name."""
        return paper(self.paper)

    def on(self, sheet: Sheet) -> SheetSet:
        """The set as it is for ``sheet``: with the sheet's own ``paper`` and ``keyplan``, when it
        has them. Its ``area``, ``split`` and ``notes_box`` are where that sheet has room.

        Parameters
        ----------
        sheet
            The sheet.

        Returns
        -------
        SheetSet
            The set itself when the sheet has neither, else a copy to measure with.
        """
        if not sheet.paper and sheet.keyplan is None:
            return self
        out = copy.copy(self)
        out._whole = self._whole or self
        if sheet.paper:
            out.paper = paper(sheet.paper)
        out.keyplan = sheet.keyplan or self.keyplan
        return out

    @property
    def _block(self) -> TitleBlock:
        if isinstance(self.title_block, str | Path):  # set after the set was made
            return read_title_block(self.title_block)
        return self.title_block or standard()

    @property
    def _strip(self) -> Box:
        """Where the title block is: a strip down the right edge, or along the bottom."""
        x, y, w, h = self._paper.border
        size = self._block.strip_mm(self._paper.width_mm, self._paper.height_mm)
        if self._block.side == "right":
            return (x + w - size, y, size, h)
        return (x, y + h - size, w, size)

    @property
    def _open(self) -> Box:
        """The border less the title block."""
        x, y, w, h = self._paper.border
        _, _, sw, sh = self._strip
        return (x, y, w - sw, h) if self._block.side == "right" else (x, y, w, h - sh)

    @property
    def area(self) -> Box:
        """The drawing area of a sheet: inside the border, clear of the title block."""
        x, y, w, h = self._open
        return (x + 6, y + 6, w - 12, h - 12)

    def split(self, box: Box | None = None, cols: int = 1, *, rows: int = 1, gap: float = 10.0,
              notes: bool = False) -> list[Box]:  # fmt: skip
        """``box`` (the drawing area when None, less the sheet notes column with ``notes``)
        cut into ``cols`` × ``rows`` boxes, left to right, top to bottom."""
        x, y, w, h = box or self.area
        if notes and box is None:
            w -= NOTES_MM + gap
        cw, rh = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        return [(x + c * (cw + gap), y + r * (rh + gap), cw, rh)
                for r in range(rows) for c in range(cols)]  # fmt: skip

    def notes_box(self) -> Box:
        x, y, w, h = self.area
        return (x + w - NOTES_MM, y, NOTES_MM, h)

    def _views(self, sheet: Sheet) -> tuple[list[View], Legend | None]:
        """A sheet's views and its legend: the one it was given, else what the views' drawings have
        in theirs. Those keep their legends where something is in the notes column, and on the
        cover, which has none."""
        if sheet.legend:
            return sheet.views, sheet.legend
        own = [e for v in sheet.views for e in v.legend_entries(self.min_line_mm)]
        if not own:
            return sheet.views, None
        legend = Legend("Legend", [(sample, text) for text, sample in
                                   {text: sample for sample, text in own}.items()])  # fmt: skip
        x, y, w, h = self.on(sheet).notes_box()
        taken = [v.box for v in sheet.views]
        taken += [(tx, ty, t.in_units(self.units).width, 1.0) for t, tx, ty in sheet.tables]
        if b := Drawing(items=list(sheet.items)).bounds():
            taken.append((b[0], b[1], b[2] - b[0], b[3] - b[1]))
        notes = notes_block("", sheet.notes, x, y, w - 4)[1] + 6 if sheet.notes else 0.0
        full = notes + legend.height() > h or any(bx < x + w and bx + bw > x + _VIEW_OVERLAP_MM
                                                  for bx, _, bw, _ in taken)  # fmt: skip
        if full or (self.cover and sheet.number == self.cover_number):
            keep = [replace(v, as_drawn=(*v.as_drawn, "legend")) for v in sheet.views]
            return keep, None
        return sheet.views, legend

    # the set
    def ordered(self) -> list[Sheet]:
        """Every sheet in set order: the cover, the index and the sheets it goes on over, the
        general sheet, then by discipline and number."""
        whole = self._whole or self
        sheets = whole._given()
        at = next((i for i, s in enumerate(sheets) if s.number == self.index_number), None)
        if at is None:
            return sheets
        index = sheets[at]
        free = _following(index.number, {s.number for s in sheets})
        more: list[Sheet] = []
        while True:  # a sheet more of index is a row more in it
            table = whole._index([*sheets, *more])
            need = len(whole._index_boxes(index, table)) - 1
            if need <= len(more) or not free:
                return [*sheets[: at + 1], *more, *sheets[at + 1 :]]
            more.append(Sheet(free.pop(0), f"{index.title} (continued)", revisions=index.revisions,
                              fields=index.fields, paper=index.paper))  # fmt: skip

    def _given(self) -> list[Sheet]:
        """The sheets in set order, with the index as one sheet."""
        given = {s.number: s for s in self.sheets}
        out = []
        if self.cover:
            out.append(given.pop(self.cover_number, Sheet(self.cover_number, "Cover sheet")))
        if self.index_number:
            out.append(given.pop(self.index_number, Sheet(self.index_number, "Sheet index")))
        if self.general_number:
            n = self.general_number
            out.append(given.pop(n) if n in given else Sheet(n, self.GENERAL_TITLE))
        rest = list(given.values())

        return out + sorted(rest, key=self._place)

    def _place(self, sheet: Sheet | OtherSheet) -> tuple[Any, ...]:
        """What sheets are sorted by: discipline, then number."""
        try:
            n = parse_number(sheet.number)
        except SheetError:
            return (2, 0, (sheet.number,))
        first = self.order.find(n.discipline)
        return (0, first, n.order) if first >= 0 else (1, 0, n.order)

    # keynotes
    def sheet_keynotes(self, sheet: Sheet) -> list[str]:
        """The keys tagged on ``sheet``, once each, in the order first tagged."""
        return list(dict.fromkeys(r.key for v in sheet.views for r in v.keynote_refs()))

    def keynote_usage(self) -> dict[str, list[str]]:
        """Every keynote of the register, and every key tagged but not in it, with the sheets
        that tag it in set order; an empty list is a keynote no sheet uses."""
        out: dict[str, list[str]] = {k: [] for k in (self.keynotes.keys() if self.keynotes
                                                      else [])}  # fmt: skip
        for s in self.ordered():
            for key in self.sheet_keynotes(s):
                out.setdefault(key, []).append(s.number)
        return out

    def unused_keynotes(self) -> list[str]:
        """The register's keynotes no sheet tags."""
        return [k for k, on in self.keynote_usage().items() if not on and self.keynotes
                and k in self.keynotes]  # fmt: skip

    def rename_keynote(self, old: str, new: str) -> None:
        """Key keynote ``old`` as ``new`` in the register and in every view's ``keynotes``.
        Parts that name ``old`` in their ``Meta`` data come from the design: change them there,
        or ``check`` reports their tags."""
        if self.keynotes is None:
            raise SheetError("The set has no keynote register.")
        self.keynotes = self.keynotes.rename(old, new)
        for s in self.sheets:
            for v in s.views:
                v.keynotes = tuple(replace(r, key=new) if r.key == old else r
                                   for r in v.keynotes)  # fmt: skip

    def _check_keynotes(self) -> list[Problem]:
        out: list[Problem] = []
        reg = self.keynotes
        for p in reg.check() if reg else []:
            out.append(Problem(p.kind, p.message, p.refs))
        for key, on in self.keynote_usage().items():
            if reg is None or key not in reg:
                out.extend(_on(n, "keynote", f"Keynote {key} is tagged but not in the set's "
                               "keynote register.") for n in on)  # fmt: skip
            elif not on:
                out.append(Problem("keynote-unused", f"Keynote {key} is in the register but "
                                   "no sheet tags it: tag it or remove it.", (key,),
                                   severity="warning"))  # fmt: skip
        return out

    def targets(self) -> dict[str, tuple[str, str]]:
        """Every view with a ``ref``, as the view number and sheet number its reference
        marks read: ``{"S1": ("3", "T-301")}``. The first view of a ref wins; ``check``
        reports the rest."""
        out: dict[str, tuple[str, str]] = {}
        for s in self._given():
            for v in s.views:
                if v.ref and v.ref not in out:
                    out[v.ref] = (v.number, s.number)
        for other in self.others:
            for ref, number in other.views.items():
                out.setdefault(ref, (number, other.number))
        return out

    def _led(self, mark: M) -> tuple[M, str, str, str]:
        """A mark, the view and sheet number it reads, and its link: none to a sheet by others,
        which isn't in the file, so its hover text says whose it is."""
        number, on = self.targets().get(mark.target, ("", ""))
        if any(s.number == on for s in self._given()):
            return mark, number, on, f"#{on}" if _anchor(on) else ""
        by = next((o.by for o in self.others if o.number == on), "")
        if by and not mark.title:
            what = "Match line, continued on" if isinstance(mark, MatchLine) else mark.kind.title()
            mark = replace(mark, title=f"{what} {number or '?'}/{on}, by {by}")
        return mark, number, on, ""

    def index_rows(self) -> list[tuple[str, ...]]:
        """The rows of the sheet index for the set's own sheets, in set order."""
        return self._rows(self.ordered())

    def _rows(self, sheets: list[Sheet]) -> list[tuple[str, ...]]:
        whole = self._whole or self
        names = tuple(r.name for r in self.revisions)
        mixed = whole._mixed(sheets)
        rows: list[tuple[str, ...]] = []
        for s in sheets:
            sent = s.revisions or names
            rows.append((s.number, s.title, sent[-1] if sent else "",
                         *([whole.on(s)._paper.name] if mixed else []),
                         *([_SENT if n in sent else "" for n in names]
                           if self.index_issues else [])))  # fmt: skip
        return rows

    def _mixed(self, sheets: list[Sheet]) -> bool:
        """Whether the sheets are on more than one size of paper."""
        return len({self.on(s)._paper.name for s in sheets}) > 1

    def index_table(self, size: float = 2.2) -> Table:
        """The sheet index, each row linked to its sheet (``#<number>``) where the number is
        one a page can be named by. The sheets by others follow, under a heading for each firm.

        Parameters
        ----------
        size
            The text height (mm).

        Returns
        -------
        Table
            The whole index, however many sheets it takes.
        """
        return self._index(self.ordered(), size)

    def _index(self, sheets: list[Sheet], size: float = 2.2) -> Table:
        whole = self._whole or self
        cols = [Column("Sheet", 22), Column("Sheet title", 86), Column("Rev", 12, "middle")]
        if whole._mixed(sheets):
            cols.append(Column("Paper", 20))
        notes: list[str] = []
        if self.index_issues:
            for r in self.revisions:
                wide = max(8.0, math.ceil(text_width(r.name.upper(), size) + 3.0))
                cols.append(Column(r.name, wide, "middle"))
                if said := " · ".join(t for t in (r.issued, r.note) if t):
                    notes.append(f"{r.name}: {said}")
        rows: list[tuple[str, ...] | Heading] = [*self._rows(sheets)]
        links = [f"#{s.number}" if _anchor(s.number) else "" for s in sheets]
        for by in dict.fromkeys(o.by for o in self.others):
            rows.append(Heading(f"By others: {by}"))
            for o in sorted((o for o in self.others if o.by == by), key=self._place):
                rows.append((o.number, o.title, o.revision, *[""] * (len(cols) - 3)))
        links += [""] * (len(rows) - len(links))
        return Table("Sheet index", cols, rows, size, notes, links)

    def _index_on(self, sheet: Sheet) -> list[tuple[Table, float, float]]:
        """What a sheet has of the sheet index."""
        whole = self._whole or self
        sheets = whole.ordered()
        at = next((i for i, s in enumerate(sheets) if s.number == self.index_number), None)
        mine = next((i for i, s in enumerate(sheets) if s.number == sheet.number), None)
        if at is None or mine is None or mine < at:
            return []
        boxes = whole._index_boxes(sheets[at], whole._index(sheets))
        more = len(sheets) - len(whole._given())
        if mine == at + more and boxes[more:]:  # with no free number left, the rest runs off it
            x, y = boxes[more][0][1:]
            rest = [t for page in boxes[more:] for t, _, _ in page]
            return [(t, x + i * (t.width + _INDEX_GAP_MM), y) for i, t in enumerate(rest)]
        return boxes[mine - at] if mine < at + more else []

    def _index_boxes(self, index: Sheet, table: Table) -> list[list[tuple[Table, float, float]]]:
        """The sheet index on its sheets: on each, the parts of it side by side."""
        here = self.on(index)
        x, y, wide, high = here.area
        # its own notes column, on the first sheet
        first = here.notes_box()[0] - x if index.notes or index.legend else wide
        key = (tuple(table.rows), tuple(table.columns), tuple(table.links), tuple(table.notes),
               table.size, here.area, first)  # fmt: skip
        if key in self._laid_index:
            return self._laid_index[key]
        parts = [table]
        if table.height() > high:
            parts = table.split(high - table._notes_h())
        step = table.width + _INDEX_GAP_MM
        out: list[list[tuple[Table, float, float]]] = []
        while parts:
            fit = max(1, int(((wide if out else first) + _INDEX_GAP_MM) / step))
            out.append([(t, x + i * step, y) for i, t in enumerate(parts[:fit])])
            parts = parts[fit:]
        if len(self._laid_index) >= _MAX_LAID:
            self._laid_index.clear()
        self._laid_index[key] = out
        return out

    def pages(self) -> list[Drawing]:
        """Every sheet as a page, in set order, numbered n of N. The general sheet is drawn
        last, so it lists the abbreviations the other pages use."""
        sheets = self.ordered()
        out: dict[int, Drawing] = {}
        later = []
        for i, s in enumerate(sheets):
            if self.general_number and s.number == self.general_number:
                later.append(i)
            else:
                out[i] = self._page(s, i + 1, len(sheets))
        for i in later:
            used = self.abbreviations_used(list(out.values()))
            cited = self.specs_used(list(out.values()))
            out[i] = self._page(sheets[i], i + 1, len(sheets), used, cited)
        return [out[i] for i in range(len(sheets))]

    # the general sheet
    def symbols(self) -> list[tuple[list, str]]:
        """The symbols the set uses, as legend entries (sample shapes, description): the
        reference marks, north arrow and keynote tag its views draw, the plan symbols of
        ``draw.families`` they place, then every sheet's legend entries, once for each
        description."""
        views = [v for s in self.ordered() for v in s.views]
        kinds = {m.kind for v in views for m in v.marks}
        found: dict[str, list] = {}
        if "section" in kinds:
            cut = Reference("section", "-", (0.0, 0.0), (14.0, 0.0))
            found["Section mark: the cut and the way it looks; view number over sheet"] = (
                draw_reference(cut, lambda x, y: (x, y), 1.0, "1", "T-301"))  # fmt: skip
        if "detail" in kinds:
            det = Reference("detail", "-", (0.0, 0.0), radius=4.0, bubble_deg=0.0)
            found["Detail mark: the area enlarged; view number over sheet"] = draw_reference(
                det, lambda x, y: (x, y), 1.0, "1", "T-501"
            )
        if "elevation" in kinds:
            found["Elevation mark: the way it looks; view number over sheet"] = bubble(
                0.0, 0.0, "1", "T-401", look=(1.0, 0.0)
            )
        if any(v.north_deg is not None for v in views):
            found["North arrow"] = north_arrow(0.0, 0.0, 0.0, 10.0)
        if self.keynotes and any(v.keynote_refs() for v in views):
            from .tags import Placed, Tag, _half

            tag = Tag((0, 0), "T1", self.keynote_shape, "notes")
            hw, hh = _half(tag, 2.0)
            found["Keynote: see the keynotes on the sheet"] = printable(
                Placed(tag, (hw, 0.0), hw, hh, 2.0, False).shapes())  # fmt: skip
        from .families import legend_entries

        for v in views:  # the plan symbols of the draw.families the views place
            for sample, text in legend_entries(v.drawing):
                found.setdefault(text, sample)
        for s in self.ordered():
            for sample, text in s.legend.entries if s.legend else []:
                found.setdefault(text, sample)
        return [(sample, text) for text, sample in found.items()]

    def abbreviations_used(self, pages: list[Drawing] | None = None) -> dict[str, str]:
        """The set's ``abbreviations`` that some text on ``pages`` (every page but the general
        sheet's when None) or a general note uses, as a whole word, in alphabetical order."""
        if pages is None:
            pages = [p for p in self.pages() if p.title.split(" ", 1)[0] != self.general_number]
        texts = [it.text for p in pages for it, _, _ in p.walk() if isinstance(it, Text)]
        text = "\n".join(texts + self.general_notes)
        return {a: self.abbreviations[a] for a in sorted(self.abbreviations, key=str.casefold)
                if re.search(rf"(?<!\w){re.escape(a)}(?!\w)", text)}  # fmt: skip

    def specs_used(self, pages: list[Drawing] | None = None) -> dict[str, str]:
        """The specification sections that some text on ``pages`` (every page but the general
        sheet's when None), a general note or a keynote cites, in section order, each with
        its title from ``specs`` (``""`` for a section the project's ``specs`` don't name)."""
        if pages is None:
            pages = [p for p in self.pages() if p.title.split(" ", 1)[0] != self.general_number]
        texts = [it.text for p in pages for it, _, _ in p.walk() if isinstance(it, Text)]
        texts += self.general_notes
        found = {n for t in texts for n in find_specs(t)}
        for k in self.keynotes.notes if self.keynotes else ():
            if k.spec:
                with contextlib.suppress(SpecError):  # check() reports it
                    found.add(spec_number(k.spec))
        return {n: self.specs.get(n, "") for n in sorted(found)}

    def specs_table(self, cited: dict[str, str], width: float, size: float = 2.2) -> Table:
        """The specification sections ``cited``, as a table at most ``width`` wide."""
        cols = [Column("Section", 26), Column("Title", min(width - 26, 110))]
        return Table("Specification sections", cols, list(cited.items()), size)

    def _check_specs(self) -> list[Problem]:
        """Keynotes whose spec section is no MasterFormat number (errors), and, when the
        project lists its ``specs``, sections cited that it doesn't list (warnings)."""
        out: list[Problem] = []
        for k in self.keynotes.notes if self.keynotes else ():
            if k.spec:
                try:
                    spec_number(k.spec)
                except SpecError as e:
                    out.append(Problem("specs", f"Keynote {k.key}: {e}", (k.key,)))
        if self.specs:
            for n in self.specs_used():
                if n not in self.specs:
                    out.append(Problem("specs", f"Section {n} is cited but is not in the "
                                       "project's specification sections.", (n,),
                                       severity="warning"))  # fmt: skip
        return out

    def abbreviations_table(self, used: dict[str, str], width: float,
                            size: float = 2.2) -> Table:  # fmt: skip
        """The abbreviations ``used``, as a table at most ``width`` wide."""
        cols = [Column("Abbreviation", 30), Column("Meaning", min(width - 30, 110))]
        return Table("Abbreviations", cols, list(used.items()), size)

    def _general(self, used: dict[str, str], cited: dict[str, str] | None = None) -> list:
        """The general sheet's content: general notes and the specification sections cited,
        symbols, then the abbreviations flowing down and across the columns left."""
        boxes = self.split(cols=4)
        out: list = []
        x, y, w, _ = boxes[0]
        if self.general_notes:
            shapes, taken = notes_block("General notes", self.general_notes, x, y, w)
            out += shapes
            y += taken + 8
        if cited:
            out += self.specs_table(cited, w).draw(x, y)
        x, y, w, _ = boxes[1]
        found = self.symbols()
        if found:
            out += _symbols_block(found, x, y, w)
        if used:
            x, y, w, h = boxes[2]
            for part in self.abbreviations_table(used, w).split(h):
                out += part.draw(x, y)
                x += w + 10
        return out

    def _page(self, sheet: Sheet, n: int, total: int, abbreviations: dict[str, str] | None = None,
              specs: dict[str, str] | None = None) -> Drawing:  # fmt: skip
        """A sheet as a page, on its own paper."""
        d = self.on(sheet)._drawn(sheet, n, total, abbreviations, specs)
        d.about = with_credits(d.about, credits(d))
        return d

    def _drawn(self, sheet: Sheet, n: int, total: int, abbreviations: dict[str, str] | None,
               specs: dict[str, str] | None) -> Drawing:  # fmt: skip
        p = self._paper
        styles: dict[str, Style] = {}
        about = self.project.about(f"{sheet.number} {sheet.title}")
        if self.stamp is not None:
            about["identifier"] = self.stamp.label
        d = Drawing(view=(0, 0, p.width_mm, p.height_mm), units="mm", stroke=0.25, font=2.5,
                    title=f"{sheet.number} {sheet.title}", styles=styles,
                    layers=standard_layers(), anchor=_anchor(sheet.number),
                    about=about,
                    desc=f"{self.project.name}: sheet {n} of {total}.")  # fmt: skip
        d.layers["frame"] = Layer(7, label="Frame and title block", locked=True)
        d.add(*self._border())
        d.add(*self._title_block(sheet, n, total, styles).shapes)
        if n == 1 and self.cover:
            d.add(*self._cover(sheet, styles))
            return self._snapped(d)
        for table, tx, ty in self._index_on(sheet):
            d.add(*table.draw(tx, ty))
        if self.general_number and sheet.number == self.general_number:
            d.add(*self._general(abbreviations or {}, specs or {}))
        views, legend = self._views(sheet)
        for v in views:
            for name, lay in v.drawing.layers.items():  # the view's layers, as it declared them
                d.layers.setdefault(name, lay)
            items, s, box = v.place(self.system, styles, min_width=self.min_line_mm,
                                    units=self.units)  # fmt: skip
            if self.pens is not None:
                items = repen(items, d, self.pens)
            d.add(Group(tuple(items), title=v.title, clip=box if v.crop else None))
            d.add(*v._credits())
            if v.changes:
                vt, _, _ = v.transform(self.system)
                words = [b for i, t, _ in Drawing(items=items).walk() if isinstance(i, Text)
                         if (b := shape_bounds(i, t, i.size))]  # fmt: skip
                x, y, w, h = box
                d.add(*draw_clouds(v.changes, vt.apply, words,
                                   (x, y, x + w, y + h) if v.crop else None))  # fmt: skip
            refs = v.keynote_refs()
            if refs:
                vt, _, _ = v.transform(self.system)
                notes = {n.key: n.text for n in self.keynotes} if self.keynotes else None
                d.add(*draw_tags(refs, vt.apply, notes=notes, shape=self.keynote_shape))
            if v.marks:
                vt, _, _ = v.transform(self.system)
                for mark in v.marks:
                    m, number, on, href = self._led(mark)
                    if v.turn_deg:
                        m = replace(m, look_deg=m.look_deg + v.turn_deg,
                                    bubble_deg=m.bubble_deg + v.turn_deg)  # fmt: skip
                    d.add(*draw_reference(m, vt.apply, vt.scale_factor, number, on, href))
            if v.match_lines:
                vt, _, _ = v.transform(self.system)
                styles.setdefault(MATCH_STYLE, match_style())
                for line in v.match_lines:
                    ml, number, on, href = self._led(line)
                    d.add(*draw_match_line(ml, vt.apply, number, on, href))
            if v.north_deg is not None:
                bx, by, bw, _ = v.box
                d.add(*north_arrow(bx + bw - 10, by + 12, v.north_deg + v.turn_deg))
            elif v.left_to_sheet("north-arrow"):  # clear of the plan, by the view's title
                bx, by, bw, bh = v.box
                d.add(*north_arrow(bx + bw - 5, by + bh - 4, v.turn_deg, 6.0))
            if v.title:
                bx, by, _, bh = v.box
                d.add(*_view_title(bx, by + bh - View.TITLE_MM + 2, v.title, v.number,
                                  sheet.number, s, self.units or v.drawing.units,
                                  graphic=v.graphic_scale))  # fmt: skip
        nx, ny, nw, _ = self.notes_box()
        if sheet.notes:
            shapes, h = notes_block(sheet.notes_title, sheet.notes, nx, ny, nw - 4)
            d.add(*shapes)
            ny += h + 6
        used = keynote_list(self.keynotes, self.sheet_keynotes(sheet)) if self.keynotes else []
        if used:
            shapes, h = _keynotes_block(used, nx, ny, nw - 4, shape=self.keynote_shape)
            d.add(*shapes)
            ny += h + 6
        if legend:
            d.add(*legend.draw(nx, ny, nw))
        for table, tx, ty in sheet.tables:
            d.add(*table.in_units(self.units).draw(tx, ty))
        d.add(*sheet.items)
        return self._snapped(d)

    def _snapped(self, d: Drawing) -> Drawing:
        """``d`` with every line at the nearest pen at or above its width, when the set has a
        pen table; views were already put in their layers' pens."""
        if self.pens is not None:
            d.items = repen(d.items, d, self.pens, by_layer=False)
        return d

    def _border(self) -> list:
        p = self._paper
        x, y, w, h = p.border
        out: list = [Rect(x, y, w, h, stroke=INK, width=0.7, layer="frame")]
        # zone references along the border (ISO 5457): numbers across, letters down
        cols = max(4, round(w / 100) // 2 * 2)
        rows = max(4, round(h / 100) // 2 * 2)
        for i in range(cols + 1):
            xx = x + w * i / cols
            out += [Line(xx, y, xx, y - 3, stroke=INK, width=0.35, layer="frame"),
                    Line(xx, y + h, xx, y + h + 3, stroke=INK, width=0.35,
                         layer="frame")]  # fmt: skip
            if i < cols:
                label = str(cols - i)
                cx = x + w * (i + 0.5) / cols
                out += [Text(cx, y - 2.6, label, 2.0, color=INK, layer="frame"),
                        Text(cx, y + h + 2.6, label, 2.0, color=INK, layer="frame")]  # fmt: skip
        for j in range(rows + 1):
            yy = y + h * j / rows
            out += [Line(x, yy, x - 3, yy, stroke=INK, width=0.35, layer="frame"),
                    Line(x + w, yy, x + w + 3, yy, stroke=INK, width=0.35,
                         layer="frame")]  # fmt: skip
            if j < rows:
                label = "ABCDEFGHJKLMNP"[rows - 1 - j]
                cy = y + h * (j + 0.5) / rows
                out += [Text(x - 2.6, cy, label, 2.0, color=INK, layer="frame"),
                        Text(x + w + 2.6, cy, label, 2.0, color=INK, layer="frame")]  # fmt: skip
        return out

    def _title_block(self, sheet: Sheet, n: int, total: int, styles: dict[str, Style]) -> Laid:
        """A sheet's title block: what the set's layout makes of the project and the sheet."""
        wanted = set(sheet.revisions)
        shown = tuple(r for r in self.revisions if not wanted or r.name in wanted)
        pr = self.project
        own = {**pr.fields, **sheet.fields}
        latest = shown[-1] if shown else None
        values = {
            **{k: getattr(pr, k) for k in ("name", "number", "client", "address", "firm",
                                           "firm_address", "issue", "date", "drawn", "checked",
                                           "approved", "division", "url")},
            "notice": pr.notice_text(), "sheet_number": sheet.number, "sheet_title": sheet.title,
            "page": str(n), "pages": str(total), "scale": self._scale_words(sheet),
            "paper": self._paper.name, "revision": latest.name if latest else "",
            "revision_date": latest.issued if latest else "",
            **own,
        }  # fmt: skip
        rings = tuple(ring for area in sheet.key_areas for ring in key_outlines(self.keyplan, area)
                      ) if self.keyplan is not None else ()  # fmt: skip
        fill = Fill(values, frozenset(own), pr.title_logo(), tuple(pr.stamps), shown, self.keyplan,
                    rings, self.stamp, styles)  # fmt: skip
        return self._block.draw(self._strip, fill)

    def _scale_words(self, sheet: Sheet) -> str:
        """The scale of a sheet's views for its title block: "As noted" when they have several."""
        found = set()
        for v in sheet.views:
            try:
                found.add(v.resolved(self.system).label)
            except SheetError:  # reported by check
                continue
        return "As noted" if len(found) > 1 else "".join(found)

    def _cover(self, sheet: Sheet, styles: dict[str, Style]) -> list:
        pr = self.project
        x, y, w, h = self.area
        out: list = [
            Text(x + 10, y + 30, pr.name.upper(), 12.0, color=INK, anchor="start"),
            Text(x + 10, y + 44, pr.division.upper(), 6.0, color=INK, anchor="start"),
            Text(x + 10, y + 54, pr.client, 4.0, color=MUTED, anchor="start"),
            Text(x + 10, y + 61, pr.address, 3.2, color=MUTED, anchor="start"),
            Text(x + 10, y + 74, " · ".join(t for t in (pr.issue.upper(), pr.date) if t), 4.0,
                 color=INK, anchor="start"),
            Line(x + 10, y + 80, x + w * 0.55, y + 80, stroke=INK, width=0.7),
            Text(x + 10, y + 88, f"PROJECT NO. {pr.number}" if pr.number else "", 3.2, color=INK,
                 anchor="start"),
            Text(x + 10, y + 95, pr.firm, 3.2, color=INK, anchor="start"),
        ]  # fmt: skip
        for v in self._views(sheet)[0]:  # a rendering, a location map or a key plan
            items, s, box = v.place(self.system, styles, min_width=self.min_line_mm,
                                    units=self.units)  # fmt: skip
            out.append(Group(tuple(items), title=v.title, clip=box if v.crop else None))
            out += v._credits()
            if v.title:
                bx, by, _, bh = v.box
                out += _view_title(bx, by + bh - View.TITLE_MM + 2, v.title, v.number,
                                  sheet.number, s, self.units or v.drawing.units,
                                  graphic=v.graphic_scale)  # fmt: skip
        t = self.index_table(2.4)
        tx = x + w - t.width - 4
        if self.index_number and t.height() > h - 110:  # it is on sheets of its own
            words = Text(tx, y + 113, f"SHEET INDEX: SEE {self.index_number}", 3.2, color=INK,
                         anchor="start")  # fmt: skip
            href = f"#{self.index_number}" if _anchor(self.index_number) else ""
            out.append(Group((words,), title="Sheet index", meta=Meta(href=href)))
        else:
            out += t.draw(tx, y + 110)
        if sheet.notes:
            shapes, _ = notes_block(sheet.notes_title, sheet.notes, x + 10, y + 110,
                                    min(260.0, tx - x - 30))  # fmt: skip
            out += shapes
        out += sheet.items
        return out

    # checks
    def check(self, pages: list[Drawing] | None = None) -> list[Problem]:
        """What would be wrong on paper: sheet numbers that aren't UDS numbers, repeated or
        given out of order; views whose drawing doesn't fit their box at their scale, or whose
        scale is on no scale rule (``scale-nonstandard``, a warning); text smaller than
        ``min_text_mm`` and lines thinner than ``min_line_mm`` at print size; and reference marks
        (``View.marks``) whose target view isn't in the set, two views with one ``ref``, or a
        target with no view number for its bubble to read; and, with a pen table (``pens``),
        lines that print at a width on no pen; and keynotes whose spec section is no MasterFormat
        number, and sections cited that the project's ``specs`` don't list (``specs_used``); and,
        with ``units``, dimensions that name no unit and can't be shown in it, and tables that a
        second unit makes too wide for their place; and a design stamp that had no room in a
        title block.

        Each finished page is read as a reviewer would: content past the drawing space or the
        title block (``off-page``), text that overlaps or is cut off (``draw.legibility``), and
        revision notes cut short. So are its views: two over each other, or with one number;
        and a sheet issued at a revision the set doesn't have."""
        out: list[Problem] = (self._check_references() + self._check_keynotes()
                              + self._check_specs() + self._check_layout())  # fmt: skip
        for s in self.sheets:
            keyplan = self.on(s).keyplan
            if s.key_areas and keyplan is None:
                out.append(_on(s.number, "keyplan", "The sheet shades key areas but the set "
                                   "has no key plan."))  # fmt: skip
                continue
            for area in s.key_areas:
                if keyplan is not None and not key_outlines(keyplan, area):
                    out.append(_on(s.number, "keyplan", f"Key area {area!r} is no rectangle "
                                       "or polygon of the key plan."))  # fmt: skip
        seen: set[str] = set()
        for s in self.sheets:
            if s.number in seen:
                out.append(_on(s.number, "numbering", f"Sheet {s.number} is in the set "
                                   "twice."))  # fmt: skip
            seen.add(s.number)
            out += [_on(s.number, "units", f"{title}: with its lengths in {self.units} it is "
                        f"{width:.0f} mm wide and runs into what is to its right.")
                    for title, width in self._too_wide(s)]  # fmt: skip
            try:
                parse_number(s.number)
            except SheetError as e:
                out.append(_on(s.number, "numbering", str(e)))
            for v in self._views(s)[0]:
                left = self._left_as_drawn(v)
                if left:
                    out.append(_on(s.number, "units", f"{v.title or 'A view'}: no unit says what "
                                       f"these dimensions are in, and they can't be shown in "
                                       f"{self.units}: {', '.join(left)}."))  # fmt: skip
                try:
                    sc = v.resolved(self.system)
                except SheetError as e:
                    out.append(_on(s.number, "scale", f"{v.title or 'A view'}: {e}"))
                    continue
                if sc.nts:
                    continue
                if sc.label != NTS.label and all(sc.ratio != x.ratio for x in (*METRIC, *IMPERIAL)):
                    near = min(
                        (
                            x
                            for x in (METRIC if self.on(s).system == "metric" else IMPERIAL)
                            if x.ratio >= sc.ratio
                        ),
                        key=lambda x: x.ratio,
                        default=None,
                    )
                    use = f" Use {near.label}, the next smaller." if near else ""
                    out.append(Problem(
                        "scale-nonstandard", f"{v.title or 'A view'} is at {sc.label}, which no "
                        f"scale rule has.{use}", (s.number,), "warning"))  # fmt: skip
                fw, fh = (side * _unit_mm(v.drawing) for side in v.across())
                _, _, w, h = v.box
                room = h - v._foot_mm()
                if sc.paper(fw) > w + 0.5 or sc.paper(fh) > room + 0.5:
                    out.append(_on(s.number, "scale", f"{v.title or 'A view'} at {sc.label} is "
                                       f"{fmt(sc.paper(fw), 'length_mm', unit=False, places=0)} × "
                                       f"{fmt(sc.paper(fh), 'length_mm', places=0)}, more "
                                       f"than its {fmt(w, 'length_mm', unit=False, places=0)} × "
                                       f"{fmt(room, 'length_mm', places=0)} box."))  # fmt: skip
        if pages is None:
            try:
                pages = self.pages()
            except SheetError:  # a view that can't be drawn: reported above
                pages = []
        for page in pages:
            number = page.title.split(" ", 1)[0]
            if self.stamp is not None and not any(
                    getattr(it, "meta", None) is not None and it.meta.kind == "design-stamp"
                    for it in page.items):  # fmt: skip
                out.append(_on(number, "stamp", "The design stamp has no room in the title "
                                   "block, so it is left out."))  # fmt: skip
            sheet = next((s for s in self.ordered() if s.number == number), None)
            out += _check_graphics(page, number)
            out += (self.on(sheet) if sheet else self)._check_page(page, number)
            small, thin, off = 0, 0, 0
            smallest, thinnest = math.inf, math.inf
            for it, t, layer in page.walk():
                if layer.split("/")[0] == _GRAPHICS:  # artwork, drawn as it came
                    continue
                k = t.scale_factor
                if isinstance(it, Text) and it.text.strip():
                    size = it.size * k
                    if size < self.min_text_mm - COINCIDENT_MM:
                        small += 1
                        smallest = min(smallest, size)
                elif isinstance(it, (Line, Polyline, Curve, Rect, Polygon, Circle, Arc)):
                    look = page.style(it)
                    if look.stroke is None:
                        continue
                    wdt = (look.width if look.width is not None else page.stroke) * k
                    if 0 < wdt < self.min_line_mm - COINCIDENT_MM:
                        thin += 1
                        thinnest = min(thinnest, wdt)
                    if self.pens is not None and wdt > 0 and not self.pens.on_table(wdt):
                        off += 1
            if small:
                out.append(_on(number, "text", f"{small} texts smaller than "
                                   f"{self.min_text_mm:g} mm at print size, the smallest "
                                   f"{fmt(smallest, 'length_mm', places=2)}."))  # fmt: skip
            if off and self.pens is not None:
                out.append(_on(number, "pens", f"{off} lines print at widths on no pen of "
                                   f"the pen table ({', '.join(f'{w:g}' for w in self.pens.widths)}"
                                   " mm)."))  # fmt: skip
            if thin:
                out.append(_on(number, "lines", f"{thin} lines thinner than "
                                   f"{self.min_line_mm:g} mm at print size, the thinnest "
                                   f"{fmt(thinnest, 'length_mm', places=3)}."))  # fmt: skip
        return out

    def _check_layout(self) -> list[Problem]:
        """Views over each other or with one number on a sheet, and revisions a sheet names
        that the set doesn't have."""
        out: list[Problem] = []
        known = {r.name for r in self.revisions}
        for s in self.sheets:
            out += [_on(s.number, "revision", f"The sheet is issued at revision {name}, which is "
                        "not one of the set's revisions.")
                    for name in s.revisions if name not in known]  # fmt: skip
            here = self.on(s)
            meant = [paper(p).name for p in self._block.papers]
            if meant and here._paper.name not in meant:
                out.append(_on(s.number, "title-block", f"The title block {self._block.name} is "
                               f"for {', '.join(meant)}, not {here._paper.name}."))  # fmt: skip
            laid = here._title_block(s, 1, len(self.sheets), {})
            out += [_on(s.number, "title-block", e) for e in laid.errors]
            out += [Problem("title-block", e, (s.number,), severity="warning")
                    for e in laid.warnings]  # fmt: skip
            count = Counter(v.number for v in s.views if v.number)
            out += [_on(s.number, "view-number", f"{n} views on the sheet are numbered {number}: "
                        "a mark that points to one could mean another.")
                    for number, n in count.items() if n > 1]  # fmt: skip
            placed = []
            for v in s.views:
                try:
                    placed.append((v.title or "a view", v.transform(self.system)[2]))
                except SheetError:  # its scale can't be found: reported by check
                    continue
            for (a, (ax, ay, aw, ah)), (b, (bx, by, bw, bh)) in itertools.combinations(placed, 2):
                over = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
                if min(over) > _VIEW_OVERLAP_MM:
                    out.append(Problem("view-overlap", "Two views overlap by "
                                       f"{fmt(over[0], 'w_mm', unit=False, places=0)} × "
                                       f"{fmt(over[1], 'h_mm', places=0)}: "
                                       f"{a} and {b}.", (s.number,),
                                       severity="warning"))  # fmt: skip
        return out

    def _check_page(self, page: Drawing, number: str) -> list[Problem]:
        """What a reader would trip over on a finished page."""
        from .legibility import _shown
        from .legibility import check as legible

        x, y, w, h = self._paper.border
        ox, oy, ow, oh = self._open
        edge, foot = ox + ow, oy + oh  # where the title block starts
        if all(s.number != number for s in self.ordered()):  # a transmittal, say: no title block
            x, y, w, h = page.view
            edge, foot = x + w, y + h
        zones = [it for it in self._border() if isinstance(it, Text)]  # lie outside the border
        past: dict[str, tuple[float, str]] = {}  # side: how far, and the first text out there
        block, short, cropped = [], [], []  # texts past the title block, cut short, cut by a crop
        for it, t, layer, window in _shown(page, page.items):
            words = it.text if isinstance(it, Text) else ""
            b = shape_bounds(it, t, page.font)
            if b is None or (isinstance(it, Text) and (not words.strip() or it in zones)):
                continue
            if window is not None:
                seen = (max(b[0], window[0]), max(b[1], window[1]),
                        min(b[2], window[2]), min(b[3], window[3]))  # fmt: skip
                if seen[0] >= seen[2] or seen[1] >= seen[3]:
                    continue  # outside the crop, or a line along its edge
                if words and max(abs(p - q) for p, q in zip(b, seen, strict=True)) > COINCIDENT_MM:
                    cropped.append(words)
                b = seen
            if layer.split("/")[0] == "frame":
                if words and (b[2] > x + w + _PAST_MM or b[3] > y + h + _PAST_MM):
                    block.append(words)
                elif words.endswith("…"):
                    short.append(words)
                continue
            sides = {"left": x - b[0], "top": y - b[1], "right": b[2] - edge,
                     "bottom": b[3] - foot}  # fmt: skip
            for side, by in sides.items():
                if by > _PAST_MM:
                    far, first = past.get(side, (0.0, ""))
                    past[side] = (max(far, by), first or words)
        out: list[Problem] = []

        def add(kind: str, message: str, severity: Severity = "error") -> None:
            out.append(Problem(kind, message, (number,), severity=severity))

        for side, (far, first) in past.items():
            add("off-page", f"Content runs {fmt(far, 'past_mm', places=0)} past the "
                f"{side} of the drawing space"
                f"{f', from {_quoted([first])}' if first else ''}: split it over more sheets, or "
                "make it smaller.")  # fmt: skip
        if block:
            add("title-block", f"Texts that run past the title block: {_quoted(block)}.")
        if short:
            add("title-block", "Revision notes cut short to fit the title block: "
                f"{_quoted(short)}.", "warning")  # fmt: skip
        if cropped:
            add("text-clipped", f"Texts cut through by the edge of a cropped view: "
                f"{_quoted(cropped)}. Move the crop or the text.", "warning")  # fmt: skip
        pairs = [p.refs for p in legible(page) if p.kind == "text-overlap"]
        if pairs:
            some = "; ".join(f"{_quoted([str(a)])} and {_quoted([str(b)])}" for a, b in pairs[:3])
            more = f"; and {len(pairs) - 3} more" if len(pairs) > 3 else ""
            add("text-overlap", f"Pairs of texts that overlap: {some}{more}.", "warning")
        return out

    def _too_wide(self, sheet: Sheet) -> list[tuple[str, float]]:
        """The tables, with their widths, that ``units`` widens past the drawing area or into a
        view or another table."""
        ax, _, aw, _ = self.on(sheet).area
        shown = [(t.in_units(self.units), x, y) for t, x, y in sheet.tables]
        boxes = [v.box for v in sheet.views] + [(x, y, t.width, t.height()) for t, x, y in shown]
        out = []
        for (was, x, y), (now, _, _) in zip(sheet.tables, shown, strict=True):
            old, new = x + was.width, x + now.width
            hits = any(old <= bx < new and by < y + now.height() and y < by + bh
                       for bx, by, _, bh in boxes)  # fmt: skip
            if hits or old <= ax + aw < new:
                out.append((now.title or "A table", now.width))
        return out

    def _left_as_drawn(self, view: View) -> list[str]:
        """The texts of a view's dimensions that ``units`` leaves as they are and that name no
        unit, so they would be read in the set's."""
        if not self.units:
            return []
        left = []
        for it, _, _ in view.drawing.walk():
            if (isinstance(it, Dim) and unitless(it.text)
                    and dim_text(it, self.units, view.drawing.units) is None):  # fmt: skip
                left.append(it.text)
        return list(dict.fromkeys(left))

    def _check_references(self) -> list[Problem]:
        out: list[Problem] = []
        where: dict[str, str] = {}
        for s in self.sheets:
            for v in s.views:
                if not v.ref:
                    continue
                if v.ref in where:
                    out.append(_on(s.number, "reference", f"View ref {v.ref!r} is used twice, "
                                       f"on {where[v.ref]} and {s.number}: marks point to "
                                       f"the first."))  # fmt: skip
                    continue
                where[v.ref] = s.number
        listed = {s.number: "in the set" for s in self._given()}
        for o in self.others:
            if o.number in listed:
                out.append(_on(o.number, "numbering", f"Sheet {o.number} by {o.by} is also "
                               f"{listed[o.number]}."))  # fmt: skip
            listed.setdefault(o.number, f"listed as by {o.by}")
            for ref in o.views:
                if ref in where:
                    out.append(_on(o.number, "reference", f"View ref {ref!r} is used twice, on "
                                   f"{where[ref]} and {o.number}: marks point to the "
                                   "first."))  # fmt: skip
                where.setdefault(ref, o.number)
        targets = self.targets()
        shown = {v.ref: v for s in reversed(self.sheets) for v in s.views if v.ref}
        for s in self.sheets:
            for v in s.views:
                for ml in v.match_lines:
                    if (there := shown.get(ml.target)) and (said := self._unlike(v, there)):
                        name = f"Match line on {v.title or 'a view'}"
                        out.append(_on(s.number, "match-line", f"{name}: the plan continues "
                                       f"{said}, so the two don't meet."))  # fmt: skip
                named = [(f"{m.kind.title()} mark", m.target) for m in v.marks]
                named += [("Match line", ml.target) for ml in v.match_lines]
                for what, target in named:
                    name = f"{what} on {v.title or 'a view'}"
                    if target not in targets:
                        out.append(_on(s.number, "reference", f"{name} points to view "
                                           f"{target!r}, which no sheet in the set, or by "
                                           "others, has."))  # fmt: skip
                    elif not targets[target][0]:
                        out.append(_on(s.number, "reference", f"{name} points to view "
                                           f"{target!r}, which has no view number for "
                                           "it to show."))  # fmt: skip
        return out

    def _unlike(self, v: View, there: View) -> str:
        """How the view a match line leads to differs from the one it is on, if they don't meet."""
        if abs((v.turn_deg - there.turn_deg + 180) % 360 - 180) > _TURN_DEG:
            return "turned another way"
        try:
            scales = v.resolved(self.system), there.resolved(self.system)
        except SheetError:  # reported by check
            return ""
        return "" if scales[0] == scales[1] else f"at {scales[1].label}"

    def part_map(self, pages: list[Drawing] | None = None) -> PartMap:
        """Where every part landed on every sheet (``draw.partmap``), with each sheet's views:
        their boxes, scales and the transform from each view's drawing to the sheet, so a
        markup on the PDF can be traced back to a point in the plan.

        Parameters
        ----------
        pages
            The pages, if already drawn (``pages()``).

        Returns
        -------
        PartMap
            The map, a page a sheet in set order.
        """
        from .partmap import View as MapView
        from .partmap import part_map

        sheets = self.ordered()
        views = []
        for sheet in sheets:
            here = []
            for i, v in enumerate(sheet.views, 1):
                t, s, (x, y, w, h) = v.transform(self.system)
                here.append(MapView(
                    v.number or str(i), (round(x, 2), round(y, 2), round(w, 2), round(h, 2)),
                    s.label, s.ratio, (t.a, t.b, t.c, t.d, t.e, t.f), v.title,
                    v.drawing.units, v.ref,
                ))  # fmt: skip
            views.append(tuple(here))
        drawn = pages if pages is not None else self.pages()
        return part_map(drawn, sheets=[s.number for s in sheets], views=views)

    def pdf(self, pages: list[Drawing] | None = None, *, parts: bool = True,
            design: Any = None, compress: bool = True) -> bytes:  # fmt: skip
        """The set as one PDF, a page a sheet at its paper size, layers switchable across it,
        that opens with an outline of its sheets. Each page is a destination named by its
        sheet number, so the sheet index rows, and any part linked to ``#<number>`` (a
        section bubble, a detail reference), jump to it. With ``parts`` it carries the set's
        part map (``part_map``), so markups made on it can be tied to parts and views
        (``markups.locate``). ``design`` embeds the design the set was drawn from, so
        ``draw.embed.read_design`` opens the PDF as a design again; ``compress=False`` writes
        both as plain text inside the file. The PDF's author is the project's firm, or
        ictdesign.dev; its subject is the project's number, client, address, issue and date; its
        keywords are the project's notice and license (``Project.about``). It carries no time of
        its own, so the same set gives the same bytes. Needs ``ictdesign[pdf]``. Raises
        ``SheetError`` when the set's ``stamp`` names another design than the one embedded."""
        from .pdf import pdf_pages

        if design is not None and self.stamp is not None:
            from .stamp import design_id

            if design_id(design) != self.stamp.id:
                raise SheetError("The set's stamp names another design than the one to embed: "
                                 "make it with DesignStamp.of(design, url).")  # fmt: skip

        drawn = pages if pages is not None else self.pages()
        pr = self.project
        about = with_credits(pr.about(f"{pr.name} · {pr.division}"),
                             dict.fromkeys(c for d in drawn for c in credits(d)))  # fmt: skip
        number = f"Project no. {pr.number}" if pr.number else ""
        subject = " · ".join(t for t in (number, pr.client, pr.address, pr.issue, pr.date) if t)
        return pdf_pages(drawn, title=about["title"], outline=True, invariant=True,
                         author=about["creator"], subject=subject,
                         keywords=tuple(about[k] for k in ("rights", "license") if k in about),
                         part_map=self.part_map(drawn) if parts else False,
                         design=design, compress=compress)  # fmt: skip

    def save(self, path: str | Path) -> None:
        """Write the whole set to one PDF file, as ``pdf`` makes it by default; call that for its
        options. A file already there is replaced.

        Parameters
        ----------
        path
            Where to write it, such as ``"drawings.pdf"``.

        Raises
        ------
        SheetError
            When the name doesn't end in ``.pdf``. A page of ``pages`` is a drawing, which saves
            as ``.svg``, ``.png`` or ``.dxf`` too.
        """
        path = Path(path)
        if path.suffix.lower() != ".pdf":
            raise SheetError(f"Can't save “{path.name}”: a sheet set is saved as .pdf.")
        path.write_bytes(self.pdf())
