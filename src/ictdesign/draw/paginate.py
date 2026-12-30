"""A long drawing spread over pages of one size at a set scale, with continuation marks.

A cable channel, a trunk or a row of racks drawn to scale is often far wider than a page.
``paginate`` keeps the scale and cuts the drawing across its length into strips that fit the
page, as many strips to a page as fit one under another, so a landscape page carries the run
in one strip and a portrait page wraps it into rows. Every strip ends at a cut on a matching
continuation mark: a thin gray phantom line with a lettered bubble (A, B, ...), the page the drawing
goes on to (or comes from), and, when ``at`` is given, how far along the run the cut is. On
SVG and PDF the mark links to its partner's page. The next strip starts a little before the
cut (``overlap_mm``) so the reader sees where they came from.

A cut never falls through something small enough to fit on a page: a plug, a label, a part,
a bend, the text of a dimension (``keep_spans``). Long lines (a cable, a dimension's line) are
the only things cut, and ``keep`` adds spans of the drawing's own that must stay whole. Among
the cuts that need the fewest pages, the pages are balanced: each strip is as close to the
same length as the spans allow.

Each page repeats the drawing's title, ``n of N``, the scale and the credit, and draws a key
of the whole drawing with this page's part of it outlined.

>>> spans = cut_spans(0, 1000, 400, keep=[(380, 420)])
>>> [(round(a), round(b)) for a, b in spans]
[(0, 337), (331, 669), (663, 1000)]
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from .. import __release_date__
from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, fmt
from ..problems import Problem
from .drawing import INK, MUTED, PAPER, Drawing, shape_bounds, walk
from .shapes import Circle, Dim, Group, Line, Meta, Polyline, Rect, Style, Text, Use
from .sheets import PAPER as PAPERS
from .sheets import Paper, paper
from .text import text_width, truncate
from .transform import Transform

Span = tuple[float, float]

CREDIT = "ictdesign.dev"
NOTICE = f"© {__release_date__[:4]} ictdesign.dev · CC BY 4.0"
ALIASES = {"letter": "ANSI A", "tabloid": "ANSI B", "ledger": "ANSI B"}
_ORIENTATIONS = ("landscape", "portrait")
_HEADER_MM = 9.0  # the title line at the top of a page
_KEY_MM = 18.0  # the key of the whole drawing, under the title
_FOOTER_MM = 5.0  # the credit line at the foot of a page
_BODY_TOP_MM = 9.0  # under the key, room for the first strip's bubbles
GAP_MM = 14.0  # between strips on a page: a mark's words under one, the bubble over the next
_WORDS_MM = 3.2  # a line of the words under a strip
BUBBLE_MM = 2.4  # a continuation mark's bubble radius
CLEAR_MM = 3.0  # a cut stays this far from what it must not cut
_MIN_TEXT_MM = 1.8  # the smallest text to print, as ``sheets.SheetSet`` has it
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # I and O left out, as grid lines leave them out


class PaginateError(ICTDesignError, ValueError):
    """A drawing that can't be spread over pages as asked: a part wider than the page, a
    strip taller than it, an unknown paper or orientation."""


@dataclass(frozen=True, slots=True)
class Strip:
    """One piece of the drawing: the span ``x0`` to ``x1`` of the drawing (its units), on
    ``page`` (from 1) in ``row`` (from 0)."""

    x0: float
    x1: float
    page: int
    row: int


def page_size(name: str | Paper, orientation: str = "landscape") -> tuple[float, float, Paper]:
    """The width and height in mm of paper ``name`` turned to ``orientation``, and the paper.

    ``name`` is any ``draw.sheets`` paper (``"ANSI B"``, ``"A3"``, ``"ARCH D"``), ``"letter"``,
    ``"tabloid"`` or ``"ledger"``, or a ``Paper``.

    Parameters
    ----------
    name
        The paper.
    orientation
        ``landscape`` or ``portrait``.

    Returns
    -------
    (float, float, Paper)
        The page's width and height in mm, and the paper.

    Raises
    ------
    PaginateError
        For an unknown paper or orientation.

    Examples
    --------
    >>> page_size("letter", "portrait")[:2]
    (215.9, 279.4)
    """
    if orientation not in _ORIENTATIONS:
        raise PaginateError(f"orientation is landscape or portrait, not {orientation!r}.")
    if isinstance(name, str):
        name = ALIASES.get(name.lower(), name)
    try:
        p = paper(name)
    except ICTDesignError as e:
        raise PaginateError(f"{e} Or letter, tabloid or ledger.") from None
    w, h = p.width_mm, p.height_mm  # papers are landscape
    return (w, h, p) if orientation == "landscape" else (h, w, p)


def _merge(spans: Iterable[Span]) -> list[Span]:
    out: list[list[float]] = []
    for a, b in sorted((min(s), max(s)) for s in spans):
        if out and a < out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _greedy(x0: float, x1: float, room: float, keep: list[Span], overlap: float,
            first: float) -> list[Span] | None:  # fmt: skip
    """Strips from x0 to x1, each as long as ``room`` allows (``first`` for the first),
    cut only outside ``keep``; None when a kept span is too long to fit."""
    out: list[Span] = []
    s = x0
    limit = first
    while s + limit < x1:
        cut = s + limit
        for a, b in keep:  # merged and sorted: at most one holds the cut
            if a < cut < b:
                cut = a
                break
        if cut - overlap <= s + COINCIDENT_MM or cut <= s:
            return None
        out.append((s, cut))
        s = cut - overlap
        for a, b in keep:  # the overlap shows nothing cut short: start past a kept span
            if a < s < b:
                s = min(b, cut)
                break
        limit = room
    out.append((s, x1))
    return out


@keywords("keep", "overlap", "first")
def cut_spans(x0: float, x1: float, room: float, *, keep: Sequence[Span] = (),
              overlap: float = 6.0, first: float | None = None) -> list[Span]:  # fmt: skip
    """The spans of a drawing from ``x0`` to ``x1`` that strips ``room`` long show: as few as
    can be cut outside the ``keep`` spans, then as near the same length as those allow. Each
    strip after the first starts ``overlap`` before the last one's cut. ``first`` is the room
    on the first strip, when it differs.

    Parameters
    ----------
    x0, x1
        Where the drawing starts and ends, in its units.
    room
        How much of the drawing one strip shows, in its units.
    keep
        Spans no cut may fall inside.
    overlap
        How far each strip after the first reaches back past the cut.
    first
        The first strip's room, ``room`` when None.

    Returns
    -------
    list of (float, float)
        Each strip's span, left to right; the cuts are each span's end but the last.

    Raises
    ------
    PaginateError
        When a kept span is too long to fit a strip, or the overlap leaves no room.
    """
    if x1 <= x0:
        raise PaginateError("The drawing has no width to spread over pages.")
    if room <= overlap:
        raise PaginateError(f"A strip of {room:g} shows nothing past an overlap of {overlap:g}.")
    kept = [(a, b) for a, b in _merge(keep) if b > x0 and a < x1]
    first = room if first is None else first
    found = _greedy(x0, x1, room, kept, overlap, first)
    if found is None:
        wide = max(kept, key=lambda s: s[1] - s[0])
        raise PaginateError(f"The drawing from {wide[0]:.1f} to {wide[1]:.1f} can't be cut and is "
                            f"wider than a strip ({room:g}): use larger paper or a smaller "
                            "scale.")  # fmt: skip
    if len(found) == 1:
        return found
    # The fewest strips found, make them even: the shortest room that still needs no more.
    lo, hi = 0.0, 1.0
    for _ in range(40):
        k = (lo + hi) / 2
        trial = _greedy(x0, x1, room * k, kept, overlap, first * k)
        if trial is not None and len(trial) <= len(found):
            hi = k
        else:
            lo = k
    return _greedy(x0, x1, room * hi, kept, overlap, first * hi) or found


def _leaf_boxes(d: Drawing, it) -> list[tuple[float, float, float, float]]:
    return [b for sh, t, _ in walk([it], drawing=d) if (b := shape_bounds(sh, t, d.font))]


def keep_spans(d: Drawing, room: float) -> list[Span]:
    """The spans of ``d`` across the page that a cut must not fall in: every shape (or
    group, or placed part, as a whole) narrower than half of ``room``, every label, and the
    text of every dimension. A line along the run (a cable), a long polyline and a
    dimension's line may be cut.

    Parameters
    ----------
    d
        The drawing.
    room
        How much of the drawing one strip shows, in its units.

    Returns
    -------
    list of (float, float)
        The spans, merged and in order.
    """
    out: list[Span] = []
    for it in d.items:
        if isinstance(it, Dim):
            size = it.size or d.font
            w = text_width(it.text, size) / 2 + size
            if it.vertical:
                out.append((it.x1 - abs(it.offset) - 2 * size, it.x1 + abs(it.offset) + 2 * size))
            else:
                mid = (it.x1 + it.x2) / 2
                out.append((mid - w, mid + w))
            continue
        if isinstance(it, Line) and abs(it.y2 - it.y1) < abs(it.x2 - it.x1) / 10:
            continue  # a line along the run: cut anywhere, it reads straight on both pages
        boxes = _leaf_boxes(d, it)
        if not boxes:
            continue
        a, b = min(x[0] for x in boxes), max(x[2] for x in boxes)
        if isinstance(it, Text) or b - a < room / 2:
            out.append((a - CLEAR_MM, b + CLEAR_MM))
        elif isinstance(it, (Group, Use)) and not isinstance(it, (Line, Polyline)):
            # a wide group: keep its small parts whole, as if they were drawn on their own
            for x0, _, x1, _ in boxes:
                if x1 - x0 < room / 2:
                    out.append((x0 - CLEAR_MM, x1 + CLEAR_MM))
    return _merge(out)


@dataclass(frozen=True, slots=True)
class Plan:
    """How a drawing goes onto pages: the page's size (``page_mm``) and border, the strips
    and the rows to a page, and a strip's height on paper."""

    page_mm: tuple[float, float]
    border: tuple[float, float, float, float]
    strips: tuple[Strip, ...]
    rows: int
    strip_h: float

    @property
    def pages(self) -> int:
        """How many pages the strips take."""
        return self.strips[-1].page


@keywords("orientation", "scale", "keep", "overlap_mm")
def plan(d: Drawing, paper_name: str | Paper = "letter", *, orientation: str = "landscape",
         scale: float = 1.0, keep: Sequence[Span] = (),
         overlap_mm: float = 6.0) -> Plan:  # fmt: skip
    """Where ``paginate`` cuts ``d`` and which page and row each strip goes on, without
    drawing the pages: to see how many pages a scale or a paper takes, or where the cuts
    fall. The arguments are ``paginate``'s.

    Parameters
    ----------
    d
        The drawing, framed (its ``view``) round what is to be shown.
    paper_name
        The paper.
    orientation
        ``landscape`` or ``portrait``.
    scale
        Paper mm per unit of the drawing.
    keep
        Spans of the drawing no cut may fall in, with those found.
    overlap_mm
        How far, on paper, each strip reaches back past the cut it continues from.

    Returns
    -------
    Plan
        The pages' layout.

    Raises
    ------
    PaginateError
        When the drawing is taller than a page at this scale, or a part of it that can't be
        cut is wider than a page.
    """
    if scale <= 0:
        raise PaginateError(f"scale is paper mm per unit of the drawing, more than 0, not {scale}.")
    pw, ph, p = page_size(paper_name, orientation)
    left, top, right, bottom = p.margins_mm
    if orientation == "portrait":  # no wide filing margin on the short side
        left = right = min(left, right)
    bx, by, bw, bh = left, top, pw - left - right, ph - top - bottom
    vx, _, vw, vh = d.view
    strip_h = vh * scale
    body_h = bh - _HEADER_MM - _KEY_MM - _FOOTER_MM - _BODY_TOP_MM - 6.0
    if strip_h > body_h:
        raise PaginateError(f"At this scale the drawing is {fmt(strip_h, 'mm')} tall, and a "
                            f"{orientation} {p.name} page has {fmt(body_h, 'mm')} for it: use "
                            "a smaller scale, larger paper or the other orientation.")  # fmt: skip
    rows = max(1, int((body_h + GAP_MM) // (strip_h + GAP_MM)))
    room = (bw - 8.0) / scale  # 4 mm in from the border each side
    spans = cut_spans(vx, vx + vw, room, keep=[*keep_spans(d, room), *keep],
                      overlap=overlap_mm / scale)  # fmt: skip
    strips = tuple(Strip(a, b, k // rows + 1, k % rows) for k, (a, b) in enumerate(spans))
    return Plan((pw, ph), (bx, by, bw, bh), strips, rows, strip_h)


def fit_problems(d: Drawing, paper_name: str | Paper = "letter", *,
                 orientation: str = "landscape",
                 min_text_mm: float = _MIN_TEXT_MM) -> list[Problem]:  # fmt: skip
    """What becomes too small to read when ``d``, in mm, is scaled down to fit one page: a
    warning when its smallest text would print under ``min_text_mm``, saying at what scale and
    which larger paper would do. A drawing that already fits isn't scaled up.

    Parameters
    ----------
    d
        The drawing, framed (its ``view``) round what is to be shown.
    paper_name
        The paper.
    orientation
        ``landscape`` or ``portrait``.
    min_text_mm
        The least height text may print at; a ``SheetSet``'s own least by default.

    Returns
    -------
    list of Problem
        One warning, of kind ``small-text``, or none.

    Examples
    --------
    >>> long = Drawing(view=(0, 0, 900, 40)).add(Text(20, 20, "Panel A", 3.0))
    >>> print(fit_problems(long)[0].message)
    On one landscape ANSI A page the drawing prints at 28% and its smallest text at 0.8 mm, under 1.8 mm: use ANSI D, or spread it over pages with paginate.
    >>> fit_problems(long, "ANSI D")
    []
    """  # noqa: E501 (exact output)

    def percent(p: Paper) -> float:
        pw, ph, _ = page_size(p, orientation)
        left, top, right, bottom = p.margins_mm
        _, _, vw, vh = d.view
        return min(1.0, (pw - left - right) / vw, (ph - top - bottom) / vh)

    sizes = [(sh.size or d.font) * t.scale_factor for sh, t, _ in walk(d.items, drawing=d)
             if isinstance(sh, Text) and sh.text.strip()]  # fmt: skip
    if not sizes:
        return []
    p, least = page_size(paper_name, orientation)[2], min(sizes)
    k = percent(p)
    if least * k >= min_text_mm - COINCIDENT_MM:
        return []
    series = p.name.split()[0].rstrip("0123456789")  # ANSI, ARCH or A
    family = [q for q in PAPERS.values() if q.name.split()[0].rstrip("0123456789") == series]
    larger = next((q for q in sorted(family, key=lambda q: q.width_mm)
                   if least * percent(q) >= min_text_mm - COINCIDENT_MM), None)  # fmt: skip
    shrunk = fmt(k * 100, "pct", places=0, unit=False)
    fix = f"use {larger.name}, or spread" if larger else "spread"
    return [Problem("small-text", f"On one {orientation} {p.name} page the drawing prints at "
                    f"{shrunk}% and its smallest text at {fmt(least * k, 'mm')}, under "
                    f"{fmt(min_text_mm, 'mm')}: {fix} it over pages with paginate.",
                    severity="warning")]  # fmt: skip


def _letter(k: int) -> str:
    n = len(LETTERS)
    return LETTERS[k] if k < n else LETTERS[k // n - 1] + LETTERS[k % n]


@keywords("orientation", "scale", "keep", "overlap_mm", "at", "title", "scale_label",
          "anchor", "notice")  # fmt: skip
def paginate(d: Drawing, paper_name: str | Paper = "letter", *, orientation: str = "landscape",
             scale: float = 1.0, keep: Sequence[Span] = (), overlap_mm: float = 6.0,
             at: Callable[[float], str] | None = None, title: str = "", scale_label: str = "",
             anchor: str = "page", notice: str = NOTICE,
             sheets: Sequence[str] = ()) -> list[Drawing]:  # fmt: skip
    """``d`` spread across pages of ``paper_name`` turned to ``orientation`` at ``scale``
    (paper mm per unit of the drawing: 1 for a drawing already in paper mm), each a
    ``Drawing`` whose ``view`` is the page in mm, ready for ``draw.pdf.pdf_pages``.

    The drawing is cut across its length (``cut_spans``) only where nothing small would be
    cut (``keep_spans``, and the drawing's own ``keep`` spans), into strips as wide as the
    page allows, as many to a page as fit one under another. Each cut is a lettered
    continuation mark on both strips that names the page the other is on; ``at`` gives the
    words for how far along the run a cut is (``at(x)``, x in the drawing's units, such as
    ``"18.2 m"``). Each page carries the title, its number of the pages, ``scale_label``, a
    key of the whole drawing with its part outlined, and ``notice``. Pages are anchored
    ``anchor-1``, ``anchor-2`` and so on, which the marks link to.

    Parameters
    ----------
    d
        The drawing, framed (its ``view``) round what is to be shown.
    paper_name
        The paper: a ``draw.sheets`` paper's name, ``letter``, ``tabloid`` or a ``Paper``.
    orientation
        ``landscape`` or ``portrait``.
    scale
        Paper mm per unit of the drawing.
    keep
        Spans of the drawing (its units) no cut may fall in, with those found.
    overlap_mm
        How far, on paper, each strip reaches back past the cut it continues from.
    at
        Words for how far along the run a cut at x is; none when None.
    title
        The title on each page, the drawing's when empty.
    scale_label
        The scale as each page states it, such as ``Cable 1:50, parts 1:1``.
    anchor
        The start of each page's anchor.
    notice
        The credit at the foot of each page.
    sheets
        The number of the sheet each page goes on in a ``sheets.SheetSet``, in order, such as
        ``["T-601", "T-602"]``: the marks and the key then name those sheets, and link to them.

    Returns
    -------
    list of Drawing
        The pages, in order.

    Raises
    ------
    PaginateError
        When the drawing is taller than a page at this scale, or a part of it that can't be
        cut is wider than a page, or there are fewer ``sheets`` than pages.
    """
    pl = plan(d, paper_name, orientation=orientation, scale=scale, keep=keep,
              overlap_mm=overlap_mm)  # fmt: skip
    if sheets and len(sheets) < pl.pages:
        raise PaginateError(f"The drawing takes {pl.pages} pages, and sheets names "
                            f"{len(sheets)}.")  # fmt: skip
    names = list(sheets) or [str(n) for n in range(1, pl.pages + 1)]
    anchors = list(sheets) or [f"{anchor}-{n}" for n in names]
    pw, ph = pl.page_mm
    bx, by, bw, bh = pl.border
    _, vy, _, vh = d.view
    strips, rows, pages, strip_h = list(pl.strips), pl.rows, pl.pages, pl.strip_h
    inner_w = bw - 8.0
    body_y = by + _HEADER_MM + _KEY_MM + _BODY_TOP_MM
    body_h = bh - _HEADER_MM - _KEY_MM - _FOOTER_MM - _BODY_TOP_MM - 6.0
    title = title or d.title or "Drawing"
    styles = {
        **d.styles,
        "page-match": Style(stroke=MUTED, width=0.25, linetype="PHANTOM"),
        "page-frame": Style(stroke=INK, width=0.35, fill=None),
        "page-rule": Style(stroke=MUTED, width=0.2),
        "page-title": Style(color=INK),
        "page-quiet": Style(color=MUTED),
        "page-key-number": Style(color=INK),
        "page-key": Style(stroke=INK, width=0.5, fill=None),
        "page-key-other": Style(stroke=MUTED, width=0.15, fill=None),
        "page-key-part": Style(fill=MUTED),
        "page-bubble": Style(fill=PAPER, stroke=MUTED, width=0.25),
    }
    out = []
    for n in range(1, pages + 1):
        page = Drawing(view=(0.0, 0.0, pw, ph), units="mm", stroke=d.stroke, font=d.font,
                       title=f"{title}, {n} of {pages}", desc=d.desc, layers=dict(d.layers),
                       styles=styles, anchor=anchors[n - 1])  # fmt: skip
        _frame(page, (bx, by, bw, bh), title, n, pages, scale_label, notice)
        _key(page, d, strips, n, names, (bx + 4, by + _HEADER_MM + 1, inner_w, _KEY_MM - 5))
        here = [s for s in strips if s.page == n]
        used = len(here) * strip_h + (len(here) - 1) * GAP_MM
        y = body_y + (body_h - used) / 2 if len(here) < rows else body_y
        for s in here:
            ox = bx + 4 - s.x0 * scale
            oy = y - vy * scale
            t = Transform(scale, 0, 0, scale, ox, oy)
            page.add(Group(tuple(d.items), t, title=f"{title}, {s.x0:.0f} to {s.x1:.0f}",
                           clip=(s.x0, vy, s.x1 - s.x0, vh)))  # fmt: skip
            k = strips.index(s)
            left = bx + 2.0  # how far left the words under the strip may reach
            if k > 0:  # continued from the strip before, at its cut
                prev = strips[k - 1]
                left = _mark(page, ox + prev.x1 * scale, y, strip_h, _letter(k - 1), "from", prev,
                             s, at(prev.x1) if at else "", names, anchors)  # fmt: skip
            if k + 1 < len(strips):
                _mark(page, ox + s.x1 * scale, y, strip_h, _letter(k), "on", strips[k + 1], s,
                      at(s.x1) if at else "", names, anchors, left=left, edge=bx + 2.0)  # fmt: skip
            y += strip_h + GAP_MM
        out.append(page)
    return out


def _frame(page: Drawing, box, title: str, n: int, pages: int, scale_label: str,
           notice: str) -> None:  # fmt: skip
    bx, by, bw, bh = box
    page.add(Rect(bx, by, bw, bh, style="page-frame", layer="frame"))
    page.add(Line(bx, by + _HEADER_MM, bx + bw, by + _HEADER_MM, style="page-rule", layer="frame"))
    right = f"{n} of {pages}"
    words = (f"{scale_label}  ·  " if scale_label else "") + right
    room = bw - 8 - text_width(words, 2.8) - 6
    page.add(Text(bx + 4, by + 6, truncate(title, 3.5, room), 3.5, anchor="start",
                  style="page-title", layer="frame"))  # fmt: skip
    page.add(Text(bx + bw - 4, by + 6, words, 2.8, anchor="end", style="page-quiet",
                  layer="frame"))  # fmt: skip
    page.add(Text(bx + bw - 4, by + bh - 1.8, notice, 2.0, anchor="end", style="page-quiet",
                  layer="frame"))  # fmt: skip


def _key(page: Drawing, d: Drawing, strips: Sequence[Strip], n: int, names: Sequence[str],
         box) -> None:  # fmt: skip
    """The whole drawing small, without its words, each strip's span outlined (this page's
    heavy, the others light) and numbered under it with its page."""
    kx, ky, kw, kh = box
    vx, vy, vw, vh = d.view
    k = min(kw / vw, kh / vh)
    ox, oy = kx + (kw - vw * k) / 2 - vx * k, ky + (kh - vh * k) / 2 - vy * k
    shapes = []
    for it in d.items:
        if isinstance(it, (Text, Dim)):
            continue
        if any(isinstance(sh, Text) for sh, _, _ in walk([it], drawing=d)):
            boxes = _leaf_boxes(d, it)  # words this small can't be read: its outline instead
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
            it = Rect(x0, y0, x1 - x0, y1 - y0, style="page-key-part")
        shapes.append(it)
    page.add(Group(tuple(shapes), Transform(k, 0, 0, k, ox, oy), title="Key", layer="frame"))
    for s in strips:
        style = "page-key" if s.page == n else "page-key-other"
        page.add(Rect(ox + s.x0 * k, oy + vy * k - 0.6, (s.x1 - s.x0) * k, vh * k + 1.2,
                      style=style, layer="frame"))  # fmt: skip
        page.add(Text(ox + (s.x0 + s.x1) / 2 * k, oy + (vy + vh) * k + 3.0, names[s.page - 1], 2.2,
                          style="page-key-number" if s.page == n else "page-quiet",
                          title=f"Page {names[s.page - 1]}", layer="frame"))  # fmt: skip


def _mark(page: Drawing, x: float, y: float, h: float, letter: str, way: str, other: Strip,
          this: Strip, where: str, names: Sequence[str], anchors: Sequence[str], *,
          left: float = 0.0, edge: float = 0.0) -> float:  # fmt: skip
    """A continuation mark at x down the strip from y: the match line, its lettered bubble
    over the strip and the words under it, linked to the page ``other`` is on; returns where the
    words end. An ``on`` mark's words end at the match line. On a strip too short for them beside
    the words that end at ``left``, they go on a line of their own, from ``edge`` when they are
    wider than the strip."""
    same = other.page == this.page
    if way == "on":
        words = "continues below" if same else f"continues on {names[other.page - 1]}"
    else:
        words = "continued from above" if same else f"continued from {names[other.page - 1]}"
    if where:
        words += f", at {where}"
    href = "" if same else f"#{anchors[other.page - 1]}"
    r = BUBBLE_MM
    cy = y - r - 0.6
    size = 2.4
    tx, ty, side, wide = x + 1.5, y + h + _WORDS_MM, "start", text_width(words, size)
    if way == "on":
        tx, side = x - 1.5, "end"
        if tx - wide < left + size:
            ty += _WORDS_MM
        if tx - wide < edge:
            tx, side = edge, "start"
    shapes = (
        Line(x, y - 0.6, x, y + h, style="page-match"),
        Circle(x, cy, r, style="page-bubble"),
        Text(x, cy, letter, 2.4, style="page-quiet"),
        Text(tx, ty, words, size, anchor=side, style="page-quiet"),
    )  # fmt: skip
    title = f"Match line {letter}, {words}"
    meta = Meta(kind="match-line", href=href, data=(("letter", letter),))
    page.add(Group(shapes, title=title, layer="notes", meta=meta))
    return tx + wide if side == "start" else tx


__all__ = ["NOTICE", "PaginateError", "Plan", "Strip", "cut_spans", "fit_problems",
           "keep_spans", "page_size", "paginate", "plan"]  # fmt: skip
