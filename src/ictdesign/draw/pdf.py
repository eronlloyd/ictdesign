"""PDF output through reportlab, an optional dependency: ``pip install ictdesign[pdf]``.

``to_reportlab`` gives a reportlab ``Drawing`` to place in a document of your own (a platypus
flowable); ``pdf_file`` gives a one-page PDF of the drawing on its own; ``pdf_pages`` a PDF of
drawings that are whole pages already (a sheet with its frame and title block), one a page, at
their own size.

A drawing with layers (see ``Drawing.layer_tree``) is written with PDF optional content: an
optional content group for each layer, named by its label, nested under its parent in the
viewer's layer panel, on or off as the layer is visible, printed or not as it is printable, and
locked as it is locked. A layer of the same name on several pages is one group, so one switch
shows or hides it on every page. The groups are made by whichever reportlab canvas draws the
drawing, so a ``to_reportlab`` drawing placed in a document of your own keeps its layers too.

A part with a link (``Meta.href``, see ``draw.links``) gets a link annotation over it: a URI
action for a web page or an email address, or a jump to a named destination for ``#anchor``,
with the part's title as the annotation's ``Contents``. ``pdf_pages`` makes each page's
``Drawing.anchor`` a named destination of that name and, with ``outline``, adds an outline
(bookmarks) of the pages. A link to an anchor the document doesn't have is left out, so a
plan drawn on its own, with bubbles that name sheets of a set, still writes. Drawings with
no links give the same bytes as before.
"""

from __future__ import annotations

import functools
import hashlib
import io
import math
import re
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError
from ._pdf_page import place_page
from .drawing import SEP, Drawing, Layer, hex6
from .links import LinkError, anchor_of
from .lower import (
    ClipOp,
    GroupOp,
    ImageOp,
    PathOp,
    TextOp,
    arc_curves,
    as_circle,
    as_line,
    as_rect,
    flatten,
    leaves,
    lower,
)
from .shapes import Style
from .text import plain, runs, text_width
from .transform import Transform

CREDIT = "ictdesign.dev"  # how a PDF's Creator and Producer credit the library


def _reportlab():
    try:
        import reportlab  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("PDF output needs reportlab: pip install ictdesign[pdf]") from e


def _font(file: str) -> str:
    """Register a bundled font with reportlab, once, and give the name it has there. PDFs embed
    the glyphs they use."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    class Bundled(TTFont):
        def addObjects(self, doc):  # noqa: N802 (reportlab's name)
            super().addObjects(doc)
            for key, obj in doc.idToObject.items():
                if str(key).startswith("toUnicodeCMap:"):
                    obj.content = _LONG_CODE.sub(_letter, obj.content)

    name = Path(file).stem
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(Bundled(name, file))
    return name


# A character past U+FFFF in a PDF's map of glyphs to text: reportlab writes its code in a form
# readers take for another character. The ones drawn are an equation's italic letters, so the
# map gives the letter, and a formula copies and is found as it reads: "P", not "𝑃".
_LONG_CODE = re.compile(r"<([0-9A-F]{5,6})>")


def _letter(code: re.Match) -> str:
    return f"<{plain(chr(int(code[1], 16))).encode('utf-16-be').hex().upper()}>"


def _strings(op: TextOp) -> list[tuple[str, str, float, float, str]]:
    """Each piece of a label that one font draws: the font's name, the text, how far across and
    below the label's point it goes, and which way it runs from there."""
    out = []
    for row, below in op.rows:
        pieces = runs(row, op.face)
        if len(pieces) == 1:
            out.append((_font(pieces[0][0]), row, 0.0, below, op.anchor))
            continue
        width = text_width(row, op.size, face=op.face)
        x = {"start": 0.0, "middle": -width / 2, "end": -width}[op.anchor]
        for file, piece in pieces:
            out.append((_font(file), piece, x, below, "start"))
            x += text_width(piece, op.size, face=op.face)
    return out


@functools.cache
def _shapes() -> tuple[type, ...]:
    """reportlab's Circle, Group, Line, Path, String and Rect, without the check of every
    attribute as it is set (reportlab's ``shapeChecking``): the writer sets only valid values,
    and the checks took a fifth of the time. They are subclasses, so reportlab draws them as
    its own, and reportlab's own classes keep checking for everyone else."""
    from reportlab.graphics import shapes

    def unchecked(cls):
        return type(cls.__name__, (cls,), {"__setattr__": object.__setattr__})

    names = ("Circle", "Group", "Line", "Path", "String", "Rect")
    return tuple(unchecked(getattr(shapes, n)) for n in names)


def _t(t: Transform) -> tuple[float, ...]:
    return (t.a, t.b, t.c, t.d, t.e, t.f)


def to_reportlab(
    drawing: Drawing,
    max_width: float,
    max_height: float,
    *,
    theme: dict[str, Style] | None = None,
    layers: bool = True,
    anchors: frozenset[str] | set[str] = frozenset(),
) -> Any:
    """A reportlab ``Drawing`` of ``drawing``, scaled to fit ``max_width`` × ``max_height``
    points. ``layers`` writes the drawing's layers as optional content when it is drawn on a
    PDF canvas; ``False`` draws everything, in drawing order, without them.

    Linked parts get link annotations when it is drawn on a PDF canvas: every web and email
    link, and the ``#anchor`` links whose anchor is in ``anchors``, which the document must
    then hold as bookmarks of those names (``canvas.bookmarkPage(name)``).

    Parameters
    ----------
    drawing
        The drawing.
    max_width
        The most width it may take, in points.
    max_height
        The most height it may take, in points.
    theme
        Named styles that override the drawing's.
    layers
        Whether to write its layers as optional content.
    anchors
        The anchors the document holds as bookmarks, which ``#anchor`` links may go to.

    Returns
    -------
    reportlab.graphics.shapes.Drawing
        The drawing for reportlab.
    """
    _reportlab()
    from reportlab.graphics.shapes import Drawing as RDrawing
    from reportlab.lib import colors

    RCircle, RGroup, RLine, Path, String, RRect = _shapes()  # noqa: N806 (classes, named as such)

    vx, vy, vw, vh = drawing.view
    k = min(max_width / vw, max_height / vh)
    out = RDrawing(vw * k, vh * k)
    root = RGroup()
    root.transform = (k, 0, 0, -k, -vx * k, (vh + vy) * k)  # y down, in drawing units
    out.add(root)

    seen = [1.0]  # the opacity of the groups being drawn, innermost last

    def col(c, opacity: float | None = None):
        """A color, with its opacity and its groups' as alpha; "none" is none, as in SVG."""
        if not c or c == "none":
            return None
        c = colors.HexColor(hex6(c))
        if opacity is None and seen[-1] == 1:
            return c
        alpha = seen[-1] * (1.0 if opacity is None else opacity)
        return colors.Color(c.red, c.green, c.blue, alpha=alpha)

    def fill(op: PathOp):
        return col(op.fill, op.opacity)

    def path(op: PathOp):
        """reportlab's own rectangle, circle or line where the path is one, which it draws
        faster than a general path, else a path, its arcs as Bézier curves."""
        segs = op.segments
        if (box := as_rect(segs)) is not None:
            x, y, w, h, r = box
            p = RRect(x, y, w, h, rx=r, ry=r)
        elif (c := as_circle(segs)) is not None:
            p = RCircle(*c)
        elif (ln := as_line(segs)) is not None:
            p = RLine(*ln)
        else:
            p = curves(segs)
        p.fillColor = fill(op) if op.closed else None
        p.strokeColor, p.strokeWidth = col(op.stroke), op.width if op.stroke else 0
        if op.stroke and op.dash:
            p.strokeDashArray = list(op.dash)
        return p

    def curves(segments):
        p = Path()
        pen = None
        for seg in segments:
            kind = seg[0]
            if kind == "M":
                p.moveTo(seg[1], seg[2])
                pen = (seg[1], seg[2])
            elif kind == "L":
                p.lineTo(seg[1], seg[2])
                pen = (seg[1], seg[2])
            elif kind == "A":
                bez = arc_curves(*seg[1:])
                start = bez[0][0]
                if pen is None:
                    p.moveTo(*start)
                elif pen != start:
                    p.lineTo(*start)
                for _p0, c1, c2, p1 in bez:
                    p.curveTo(*c1, *c2, *p1)
                pen = bez[-1][3]
            elif kind == "C":
                p.curveTo(*seg[1:])
                pen = (seg[5], seg[6])
            else:
                p.closePath()
        return p

    def text(op: TextOp):
        place = Transform.translate(op.x, op.y) @ Transform.rotate(op.rotate)
        rows = [(0.0, 0.0, op.color)]
        strings = _strings(op)
        if op.halo:  # the text in the halo color, ringed round under the letters
            r = op.halo_width
            rows = [(r * math.cos(a), r * math.sin(a), op.halo)
                    for a in (i * math.pi / 8 for i in range(16))] + rows  # fmt: skip
        g = RGroup(*(String(dx + x, dy - below, piece, fontName=face, fontSize=op.size,
                            fillColor=col(color), textAnchor=anchor)
                     for dx, dy, color in rows
                     for face, piece, x, below, anchor in strings))  # fmt: skip
        g.transform = _t(place @ Transform.scale(1, -1))
        return g

    def build(ops, group):
        for op in ops:
            link = _link(op, anchors)
            if link is not None:
                group.add(link)
            if isinstance(op, PathOp):
                group.add(path(op))
            elif isinstance(op, TextOp):
                group.add(text(op))
            elif isinstance(op, ImageOp):
                group.add(_picture(op, seen[-1]))
            elif isinstance(op, GroupOp):
                child = RGroup()
                if not op.transform.is_identity:
                    child.transform = _t(op.transform)
                seen.append(seen[-1] * (1.0 if op.opacity is None else op.opacity))
                build(op.items, child)
                seen.pop()
                if op.kind == "layer":
                    child = _marked(op.node.name, op.node.label, op.node.layer, child)
                group.add(child)
            else:  # a ClipOp: the path clips what follows it in its group
                child = RGroup()
                clip = curves(op.segments)
                clip.isClipPath, clip.fillColor, clip.strokeColor = 1, None, None
                child.add(clip)
                build(op.items, child)
                group.add(child)

    build(lower(drawing, theme, layers=layers), root)
    return out


def _meta(op):
    if isinstance(op, GroupOp):
        return op.meta
    if isinstance(op, PathOp) and op.role:  # a hatch or arrowhead: its shape carries the link
        return None
    return getattr(getattr(op, "source", None), "meta", None)


def _extent(op) -> tuple[float, float, float, float] | None:
    """The box (x0, y0, x1, y1) a primitive takes in its group's coordinates, a path's with
    half its line width round it."""
    pts: list[tuple[float, float]] = []
    pad = 0.0
    if isinstance(op, (GroupOp, ClipOp)):
        inner = op.transform if isinstance(op, GroupOp) else Transform()
        for leaf, t in leaves(op.items, inner):
            box = _extent(leaf)
            if box is not None:
                x0, y0, x1, y1 = box
                pts += [t.apply(x, y) for x in (x0, x1) for y in (y0, y1)]
    elif isinstance(op, PathOp):
        pts = [p for sub, _ in flatten(op.segments) for p in sub]
        pad = op.width / 2 if op.stroke else 0.0
    elif isinstance(op, (TextOp, ImageOp)):
        pts = op.corners()
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def _link(op, anchors):
    """A link annotation over ``op`` when it carries a link (``Meta.href``) that the
    document can follow, drawn where ``op`` is: on a PDF canvas, an annotation of the box it
    takes on the page; on any other canvas, nothing."""
    meta = _meta(op)
    href = meta.href if meta is not None else ""
    if not href:
        return None
    anchor = anchor_of(href)
    if anchor and anchor not in anchors:
        return None
    box = _extent(op)
    if box is None:
        return None
    title = op.title if isinstance(op, GroupOp) else getattr(op.source, "title", "")
    from reportlab.graphics.shapes import DirectDraw
    from reportlab.pdfbase.pdfdoc import PDFString
    from reportlab.pdfgen.canvas import Canvas

    class Link(DirectDraw):
        def drawDirectly(self, renderer):  # noqa: N802 (reportlab's name)
            canvas = getattr(renderer, "_canvas", None)
            if not isinstance(canvas, Canvas):
                return
            if anchor:
                canvas.linkRect(title or anchor, anchor, box, relative=1, thickness=0)
            else:
                extra = {"Contents": PDFString(title)} if title else {}
                canvas.linkURL(href, box, relative=1, thickness=0, **extra)

    return Link()


def _picture(op: ImageOp, opacity: float):
    """A picture on a PDF canvas, a JPEG as the file it is; on any other canvas, nothing."""
    from reportlab.graphics.shapes import DirectDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    class Placed(DirectDraw):
        def drawDirectly(self, renderer):  # noqa: N802 (reportlab's name)
            canvas = getattr(renderer, "_canvas", None)
            if not isinstance(canvas, Canvas):
                return
            canvas.saveState()
            canvas.setFillAlpha(opacity)
            canvas.translate(op.x, op.y + op.h)
            canvas.scale(1, -1)  # the page is y down here
            if op.pdf:
                canvas.scale(op.w, op.h)
                place_page(canvas, op.pdf, f"page-{hashlib.sha256(op.pdf).hexdigest()[:16]}")
                canvas.restoreState()
                return
            canvas.drawImage(ImageReader(io.BytesIO(op.data)), 0, 0, op.w, op.h, mask="auto")
            canvas.restoreState()

    return Placed()


def _marked(name: str, label: str, settings: Layer, group):
    """``group`` as one layer's marked content: ``/OC /name BDC … EMC`` around it on a PDF
    canvas, the group alone on any other."""
    from reportlab.graphics.shapes import DirectDraw
    from reportlab.pdfgen.canvas import Canvas

    class Marked(DirectDraw):
        def drawDirectly(self, renderer):  # noqa: N802 (reportlab's name)
            canvas = getattr(renderer, "_canvas", None)
            if not isinstance(canvas, Canvas):
                renderer.drawNode(group)
                return
            key = _OptionalContent.of(canvas).use(name, label, settings)
            canvas._code.append(f"/OC /{key} BDC")
            renderer.drawNode(group)
            canvas._code.append("EMC")

    return Marked()


class _OptionalContent:
    """The optional content groups of one canvas's document: the groups, which page uses
    which, and the catalog's ``/OCProperties``. reportlab has no optional content of its own,
    so this adds each page's ``/Properties`` resource and the catalog entry as they are
    written."""

    def __init__(self, canvas):
        from reportlab.pdfbase.pdfdoc import PDFCatalog, PDFPage

        self.canvas, self.doc = canvas, canvas._doc
        self.groups: dict[str, tuple[str, object, Layer]] = {}  # name: key, group, settings
        self.order: list[str] = []  # every page's layers merged, in drawing order
        self.last = ""  # the layer drawn last on this page
        self.page: dict[str, object] = {}  # key: reference, for the page being drawn
        oc = self

        class Page(PDFPage):
            def check_format(self, document):
                super().check_format(document)
                if self.Resources is not None and getattr(self, "_oc", None):
                    self.Resources.Properties.update(self._oc)

        class Catalog(PDFCatalog):
            __NoDefault__ = (*PDFCatalog.__NoDefault__, "OCProperties")

            def format(self, document):
                self.OCProperties = oc.properties()
                return super().format(document)

        self.page_class = Page
        self.doc.Catalog.__class__ = Catalog
        show = canvas.showPage

        def show_page():
            pages = self.doc.Pages.pages
            before = len(pages)
            show()
            if self.page and len(pages) > before:
                pages[-1].__class__ = Page
                pages[-1]._oc = dict(self.page)
            self.page, self.last = {}, ""

        canvas.showPage = show_page

    @classmethod
    def of(cls, canvas) -> _OptionalContent:
        oc = getattr(canvas, "_ict_optional_content", None)
        if oc is None:
            oc = canvas._ict_optional_content = cls(canvas)
        return oc

    def use(self, name: str, label: str, settings: Layer) -> str:
        """The resource name of layer ``name``'s group on this page, made on first use."""
        from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFName, PDFString

        if name not in self.groups:
            key = f"OC{len(self.groups) + 1}"
            state = {True: PDFName("ON"), False: PDFName("OFF")}
            group = PDFDictionary({
                "Type": PDFName("OCG"),
                "Name": PDFString(label),
                "Usage": PDFDictionary({
                    "View": PDFDictionary({"ViewState": state[settings.visible]}),
                    "Print": PDFDictionary({"PrintState": state[settings.printable]}),
                }),
            })  # fmt: skip
            self.doc.Reference(group, f"ictOCG.{key}")
            self.groups[name] = (key, group, settings)
            # After the layer drawn before it on this page, so the panel keeps each page's order.
            at = self.order.index(self.last) + 1 if self.last else 0
            self.order.insert(at, name)
        self.last = name
        key, group, _ = self.groups[name]
        self.page[key] = self.doc.Reference(group)
        return key

    def properties(self):
        """The catalog's ``/OCProperties``: every group, the default configuration with the
        panel's nesting, which groups start off and are locked, and print by ``PrintState``."""
        from reportlab.pdfbase.pdfdoc import PDFArray, PDFDictionary, PDFName, PDFString

        ref = {name: self.doc.Reference(self.groups[name][1]) for name in self.order}

        def order(names: list[str]) -> list:
            out: list = []
            for name in names:
                out.append(ref[name])
                subs = [n for n in ref if SEP in n and n.rsplit(SEP, 1)[0] == name]
                if subs:
                    out.append(PDFArray(order(subs)))
            return out

        settings = {name: s for name, (_, _, s) in self.groups.items()}
        everything = PDFArray(list(ref.values()))
        config = {
            "Name": PDFString("Layers"),
            "Order": PDFArray(order([n for n in ref if n.rsplit(SEP, 1)[0] not in ref
                                     or SEP not in n])),
            "ON": PDFArray([ref[n] for n, s in settings.items() if s.visible]),
            "OFF": PDFArray([ref[n] for n, s in settings.items() if not s.visible]),
            "AS": PDFArray([PDFDictionary({
                "Event": PDFName("Print"), "OCGs": everything,
                "Category": PDFArray([PDFName("Print")]),
            })]),
        }  # fmt: skip
        locked = [ref[n] for n, s in settings.items() if s.locked]
        if locked:
            config["Locked"] = PDFArray(locked)
        return PDFDictionary({"OCGs": everything, "D": PDFDictionary(config)})


def pdf_file(drawing: Drawing, page: tuple[float, float] = (612.0, 792.0), *, margin: float = 36.0,
             theme: dict[str, Style] | None = None, layers: bool = True,
             design: Any = None, compress: bool = True) -> bytes:  # fmt: skip
    """A one-page PDF (US letter unless ``page`` says otherwise, in points) with the drawing
    fitted inside the margins, its layers as optional content unless ``layers`` is False. Its
    author and keywords are the drawing's ``about``: its creator, and its rights, license and
    identifier (the design it was made from, see ``provenance``).

    Parameters
    ----------
    drawing
        The drawing.
    page
        The page's width and height, in points.
    margin
        The margin, in points.
    theme
        Named styles that override the drawing's.
    layers
        Whether to write its layers as optional content.
    design
        The design it was drawn from, to embed in the file, as ``pdf_pages`` does.
    compress
        Whether to compress the embedded design.

    Returns
    -------
    bytes
        The PDF file's bytes.
    """

    def write(files: dict[str, tuple[str, str]]) -> bytes:
        return _one_page(drawing, page, margin, theme, layers, files, compress)

    return write(_design_file(write({}), design) if design is not None else {})


def _one_page(drawing: Drawing, page, margin: float, theme, layers: bool,
              files: dict[str, tuple[str, str]], compress: bool) -> bytes:  # fmt: skip
    """``pdf_file``'s page, with ``files`` attached."""
    _reportlab()
    import io

    from reportlab.graphics import renderPDF
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=page)
    canvas.setTitle(drawing.title or "Drawing")
    canvas.setCreator(CREDIT)
    canvas.setProducer(CREDIT)
    if author := drawing.about.get("creator"):
        canvas.setAuthor(author)
    if words := [drawing.about[k] for k in ("rights", "license", "identifier")
                 if k in drawing.about]:  # fmt: skip
        canvas.setKeywords(words)
    anchors = {drawing.anchor} if drawing.anchor else set()
    if anchors:
        canvas.bookmarkPage(drawing.anchor)
    rd = to_reportlab(drawing, page[0] - 2 * margin, page[1] - 2 * margin, theme=theme,
                      layers=layers, anchors=anchors)  # fmt: skip
    renderPDF.draw(rd, canvas, (page[0] - rd.width) / 2, page[1] - margin - rd.height)
    canvas.showPage()
    _attach(canvas, files, compress)
    canvas.save()
    return buffer.getvalue()


_MM_TO_PT = 72 / 25.4


def pdf_pages(drawings: list[Drawing], title: str = "",
              theme: dict[str, Style] | None = None, layers: bool = True, *,
              invariant: bool = False, creator: str = CREDIT, author: str = "",
              producer: str = CREDIT, subject: str = "", keywords: tuple[str, ...] = (),
              outline: bool = False, part_map: Any = False, seal: bool = True, design: Any = None,
              compress: bool = True) -> bytes:  # fmt: skip
    """A PDF with each drawing on a page of its own size: a drawing in millimeters (or inches)
    whose ``view`` is the page prints at 1:1, as vector graphics. Layers of the same name on
    several pages share one switch in the viewer. ``invariant`` leaves out the creation date
    and random file id, so the same drawings give the same bytes every time; ``creator`` is
    the file's Creator, what made it, and ``author``, ``producer``, ``subject`` and
    ``keywords`` fill the document information of those names (a notice and its license, for
    example). Creator and Producer credit ictdesign.dev unless given.

    A drawing's ``anchor`` names its page, so a part on any page that links to ``#anchor``
    jumps to it. ``outline`` adds an outline of the pages by their titles, which the viewer
    shows when the file opens.

    ``part_map`` embeds where every part landed (``draw.partmap``): ``True`` for the map of
    these drawings, or a ``PartMap`` (``SheetSet.part_map`` adds the views). It is written
    twice, as an embedded file named ``ictdesign-parts.json`` and as each page's own entries
    in its ``PieceInfo``, so a viewer that keeps either keeps the map;
    ``markups.read_part_map`` reads it back. With ``seal`` (the default) and
    ``ictdesign[markups]`` installed, the map also carries a seal: a fingerprint of each page's
    drawing and of each part's (``markups.seal``), so ``markups.check_integrity`` can tell
    whether the drawing was changed since, and which parts. The map names every part and its
    title, even after a viewer redacts the part from the page: pass ``part_map=False`` for a
    copy to share without it.

    ``design`` embeds the design the pages were drawn from, so ``draw.embed.read_design`` opens
    the PDF as a design again: any model ``ictdesign.serialize`` writes, or several, as an
    attachment named ``ictdesign-design.json``. It says more than the pages show, so nothing is
    embedded unless given; ``draw.embed.strip_design`` takes it out of a copy to share.
    ``compress=False`` writes the attachments as plain text inside the file.

    Parameters
    ----------
    drawings
        The drawings, a page each.
    title
        The document's title.
    theme
        Named styles that override the drawings'.
    layers
        Whether to write their layers as optional content.
    invariant
        Whether to leave out the creation date and file id, for the same bytes every time.
    creator
        The file's Creator, ictdesign.dev by default.
    author
        The document's Author.
    producer
        The document's Producer, ictdesign.dev by default; ReportLab's own when empty.
    subject
        The document's Subject.
    keywords
        The document's Keywords. The drawings' identifiers (``Drawing.about``) follow them.
    outline
        Whether to add an outline of the pages by their titles.
    part_map
        ``True`` to embed the drawings' part map, or the ``PartMap`` to embed.
    seal
        Whether to seal the embedded part map with a fingerprint of the drawing; skipped
        without ``ictdesign[markups]``.
    design
        The design to embed: a model, or a list of them.
    compress
        Whether to compress the embedded design and part map.

    Returns
    -------
    bytes
        The PDF file's bytes.

    Raises
    ------
    LinkError
        If two pages have the same anchor.
    """
    if not drawings:
        raise ICTDesignError("A PDF needs at least one page.")
    pmap = None
    if part_map is not False and part_map is not None:
        from .partmap import part_map as make_map

        pmap = make_map(drawings) if part_map is True else part_map

    def write(pmap, files: dict[str, tuple[str, str]]) -> bytes:
        return _pages(drawings, title, theme, layers, invariant, creator, author, producer,
                      subject, keywords, outline, pmap, files, compress)  # fmt: skip

    # What goes in the file can include a fingerprint of its pages, so they are drawn first.
    if design is None and (pmap is None or not seal):
        return write(pmap, {})
    first = write(pmap, {})
    if seal and pmap is not None:
        try:
            from ..markups.seal import seal as seal_map

            pmap = seal_map(first, pmap)
        except ImportError:  # no ictdesign[markups]: the map goes in unsealed
            if design is None:
                return first
    return write(pmap, _design_file(first, design) if design is not None else {})


def _pages(drawings: list[Drawing], title: str, theme, layers: bool, invariant: bool,
           creator: str, author: str, producer: str, subject: str, keywords: tuple[str, ...],
           outline: bool, pmap, files: dict[str, tuple[str, str]],
           compress: bool) -> bytes:  # fmt: skip
    """``pdf_pages``'s file, with the part map ``pmap`` and ``files`` attached."""
    _reportlab()
    import io

    from reportlab.graphics import renderPDF
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, invariant=1 if invariant else None)
    canvas.setTitle(title or drawings[0].title or "Drawings")
    canvas.setCreator(creator)
    if author:
        canvas.setAuthor(author)
    if producer:
        canvas.setProducer(producer)
    if subject:
        canvas.setSubject(subject)
    ids = (d.about["identifier"] for d in drawings if "identifier" in d.about)
    if words := list(dict.fromkeys((*keywords, *ids))):
        canvas.setKeywords(words)
    anchors: set[str] = set()
    for d in drawings:
        if d.anchor in anchors:
            raise LinkError(f"Two pages have the anchor {d.anchor!r}; give each its own.")
        if d.anchor:
            anchors.add(d.anchor)
    for i, d in enumerate(drawings, 1):
        k = _MM_TO_PT if d.units == "mm" else 72.0
        w, h = d.view[2] * k, d.view[3] * k
        canvas.setPageSize((w, h))
        key = d.anchor or (f"_page{i}" if outline else "")  # "_" never starts an anchor
        if key:
            canvas.bookmarkPage(key)
        if outline:
            canvas.addOutlineEntry(d.title or f"Page {i}", key, 0)
        renderPDF.draw(
            to_reportlab(d, w, h, theme=theme, layers=layers, anchors=anchors), canvas, 0, 0
        )
        canvas.showPage()
    if outline:
        canvas.showOutline()
    if pmap is not None:
        from .partmap import FILE_NAME

        what = "Where each part landed on each page (ictdesign part map)"
        files = {**files, FILE_NAME: (pmap.to_json(), what)}
    _attach(canvas, files, compress)
    if pmap is not None:
        _piece_info(canvas, pmap, compress)
    canvas.save()
    return buffer.getvalue()


def _design_file(pdf: bytes, design) -> dict[str, tuple[str, str]]:
    """The attachment that carries ``design``, with the fingerprint of the pages in ``pdf``."""
    from .embed import FILE_NAME, document, pdf_fingerprint

    what = "The design this file was drawn from (ictdesign.dev)"
    return {FILE_NAME: (document(design, pdf_fingerprint(pdf)), what)}


def _stream(doc, text: str, entries: dict, compress: bool):
    """A reference to a new stream of ``text``, compressed (Flate) or as it is."""
    from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFStream, PDFStreamFilterZCompress

    filters = [PDFStreamFilterZCompress()] if compress else []
    return doc.Reference(PDFStream(PDFDictionary(entries), text.encode("utf-8"), filters=filters))


def _attach(canvas, files: dict[str, tuple[str, str]], compress: bool = True) -> None:
    """Attach JSON files to the document (``/Names /EmbeddedFiles``): name -> (text,
    description). Every page points to the design's own stream as well, so a page taken out
    into another file still carries it."""
    from reportlab.pdfbase.pdfdoc import PDFArray, PDFDictionary, PDFName, PDFString

    from .embed import FILE_NAME, PIECE

    if not files:
        return
    doc = canvas._doc
    names: list = []
    for name, (text, what) in sorted(files.items()):  # a name tree is in order
        file = _stream(doc, text, {
            "Type": PDFName("EmbeddedFile"), "Subtype": PDFName("application#2Fjson"),
            "Params": PDFDictionary({"Size": len(text.encode("utf-8"))}),
        }, compress)  # fmt: skip
        if name == FILE_NAME:
            _on_pages(doc, lambda _i, file=file: file, PIECE)
        names += [PDFString(name), doc.Reference(PDFDictionary({
            "Type": PDFName("Filespec"), "F": PDFString(name), "UF": PDFString(name),
            "Desc": PDFString(what), "AFRelationship": PDFName("Data"),
            "EF": PDFDictionary({"F": file}),
        }))]  # fmt: skip
    doc.Catalog.Names = PDFDictionary({
        "EmbeddedFiles": PDFDictionary({"Names": PDFArray(names)})
    })  # fmt: skip


def _on_pages(doc, private, key: str) -> None:
    """Give each page private data in its ``/PieceInfo`` under ``key``: what ``private(i)``
    gives, a reference to a stream, or None for no entry. Dated 2000-01-01 in an invariant
    document (as ReportLab dates one), so its bytes stay the same."""
    import datetime

    from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFString

    when = (datetime.datetime(2000, 1, 1, tzinfo=datetime.UTC) if doc.invariant
            else datetime.datetime.now(datetime.UTC))  # fmt: skip
    stamp = PDFString(when.strftime("D:%Y%m%d%H%M%SZ"))
    for i, page in enumerate(doc.Pages.pages):
        data = private(i)
        if data is None:
            continue
        entry = PDFDictionary({"LastModified": stamp, "Private": data})
        page.PieceInfo = PDFDictionary({**getattr(page, "_ict_piece", {}), key: entry})
        page._ict_piece = page.PieceInfo.dict
        page.LastModified = stamp


def _piece_info(canvas, pmap, compress: bool = True) -> None:
    """Write each page's own entries of ``pmap`` as private data in its ``/PieceInfo``."""
    from .partmap import PIECE, PartMap

    def own(i: int):
        page = pmap.page(i)
        if page is None:
            return None
        text = PartMap((page,), pmap.producer, pmap.version).to_json()
        return _stream(canvas._doc, text, {}, compress)

    _on_pages(canvas._doc, own, PIECE)
