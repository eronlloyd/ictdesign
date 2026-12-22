"""Putting markups on a PDF: the clouds, callouts, notes and status replies a reviewer would
leave, written as real annotations a viewer (Revu, Acrobat, a browser) shows and edits.

For examples and tests that need a marked-up file with known contents, and for the synthetic
marked-up sets planned for training (#444). ``add_markup`` takes the place on the sheet in
millimeters from the top left (y down), as ``Markup.box_mm`` gives it back, and writes the
Revu entries a reviewer's markup carries: ``Subj``, ``NM``, ``IT`` and, when given,
``BSIColumnData``. A ``status`` is written as Revu and Acrobat write one: a reply with
``State`` and ``StateModel`` ``Review``.

Needs ``pypdf`` (``pip install ictdesign[markups]``); ``sample_pdf`` also draws its sheet
with ``reportlab`` (``ictdesign[pdf]``).

>>> from ictdesign.markups import add_markup, read_markups, sample_pdf
>>> pdf = add_markup(sample_pdf(), 0, kind="callout", box_mm=(150, 120, 50, 15),
...                  text="Label the tray.", author="A. Checker", subject="Callout")
>>> [(m.kind, m.text) for m in read_markups(pdf)]
[('cloud', 'Move rack A01 600 mm east, clear of the tray.'), ('callout', 'Label the tray.')]
"""

import hashlib
import io
from datetime import UTC, datetime
from pathlib import Path

from .read import MarkupError, _Frame, _pypdf

__all__ = ["KINDS", "add_markup", "label_pages", "sample_pdf"]

# The kinds add_markup writes: kind -> (PDF Subtype, intent IT).
KINDS = {
    "cloud": ("/Polygon", "/PolygonCloud"),
    "rectangle": ("/Square", ""),
    "ellipse": ("/Circle", ""),
    "callout": ("/FreeText", "/FreeTextCallout"),
    "text": ("/FreeText", ""),
    "note": ("/Text", ""),
    "highlight": ("/Highlight", ""),
}

_COLORS = {
    "red": (1.0, 0.0, 0.0),
    "black": (0.0, 0.0, 0.0),
    "blue": (0.0, 0.0, 1.0),
    "green": (0.0, 0.5, 0.0),
}


def _date(when: datetime) -> str:
    when = when if when.tzinfo else when.replace(tzinfo=UTC)
    off = when.utcoffset()
    minutes = int(off.total_seconds() // 60) if off else 0
    sign = "+" if minutes >= 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return when.strftime("D:%Y%m%d%H%M%S") + (f"{sign}{h:02d}'{m:02d}'" if minutes else "Z")


def _cloud_path(corners: list[tuple[float, float]], arc_pt: float = 10.0) -> str:
    """A closed cloud through ``corners``: a bump of about ``arc_pt`` along each edge, bulging
    out of the polygon (taken counterclockwise, y up)."""
    edges = list(zip(corners, corners[1:] + corners[:1], strict=True))
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in edges)
    out = 1.0 if area > 0 else -1.0
    ops = [f"{corners[0][0]:.2f} {corners[0][1]:.2f} m"]
    for (x0, y0), (x1, y1) in edges:
        length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        n = max(1, round(length / arc_pt))
        dx, dy = (x1 - x0) / n, (y1 - y0) / n
        nx, ny = dy * out * 0.75, -dx * out * 0.75  # outward, scaled to the bump's height
        for i in range(n):
            ax, ay = x0 + dx * i, y0 + dy * i
            bx, by = ax + dx, ay + dy
            ops.append(
                f"{ax + nx:.2f} {ay + ny:.2f} {bx + nx:.2f} {by + ny:.2f} {bx:.2f} {by:.2f} c"
            )
    return "\n".join(ops + ["h S"])


def _appearance(kind: str, rect: tuple[float, float, float, float], inner, rgb, text: str,
                wrap: bool = False) -> str:  # fmt: skip
    """The content of a markup's normal appearance, in page coordinates, so a viewer that
    draws only what a file gives (as PDFium does) shows it as Revu would."""
    r, g, b = rgb
    x0, y0, x1, y1 = inner
    stroke = f"{r} {g} {b} RG 1.5 w 1 J 1 j"
    if kind == "cloud":
        return stroke + "\n" + _cloud_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    if kind == "rectangle":
        return f"{stroke}\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re S"
    if kind == "ellipse":
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        k = 0.5523  # four Bézier quarters make a circle
        quarters = [((1, k), (k, 1), (0, 1)), ((-k, 1), (-1, k), (-1, 0)),
                    ((-1, -k), (-k, -1), (0, -1)), ((k, -1), (1, -k), (1, 0))]  # fmt: skip
        ops = [f"{cx + rx:.2f} {cy:.2f} m"]
        for q in quarters:
            ops.append(" ".join(f"{cx + u * rx:.2f} {cy + v * ry:.2f}" for u, v in q) + " c")
        return stroke + "\n" + "\n".join(ops) + " S"
    if kind == "highlight":
        return f"/Hl gs 1 1 0 rg\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re f"
    if kind == "note":
        return (f"1 0.9 0.3 rg {r} {g} {b} RG 0.75 w\n"
                f"{x0:.2f} {y1 - 14:.2f} 14 14 re B")  # fmt: skip

    def esc(v: str) -> str:
        v = v.encode("latin-1", "replace").decode("latin-1")
        return v.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines = _wrap(text, x1 - x0 - 6) if wrap else [text]
    body = " ".join(f"({esc(t)}) Tj 0 -11 Td" for t in lines)
    return (
        f"1 1 1 rg {stroke}\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re B\n"
        f"BT /Helv 9 Tf {r} {g} {b} rg {x0 + 3:.2f} {y1 - 11:.2f} Td "
        f"{body.removesuffix(' 0 -11 Td')} ET"
    )


HELV_EM = 0.52  # Helvetica's mean character width, in ems


def _wrap(text: str, width_pt: float, size_pt: float = 9.0) -> list[str]:
    """``text`` broken at spaces into lines no wider than ``width_pt`` at ``size_pt``."""
    most = max(int(width_pt / (HELV_EM * size_pt)), 8)
    lines: list[str] = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= most:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines or [""]


def add_markup(pdf: bytes | str | Path, page: int = 0, *, kind: str = "cloud",
               box_mm: tuple[float, float, float, float], text: str = "", author: str = "",
               subject: str = "", status: str = "", status_by: str = "",
               color: str = "red", columns: tuple[str, ...] = (), id: str = "",
               created: datetime | None = None, wrap: bool = False) -> bytes:  # fmt: skip
    """The PDF with one markup added on ``page`` (from 0), over ``box_mm`` (x, y, width, height
    on the sheet as shown, mm, y down), of ``kind`` (one of ``KINDS``), saying ``text``, in
    ``color`` (red, blue, green or black). A ``status`` (``Accepted``, ``Rejected``,
    ``Completed``…) adds a reply by ``status_by`` (default: the author) that sets it. ``id`` is
    the markup's ``NM``; without one it is made from its page, place and text, so the same call
    gives the same file.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    page
        The page, from 0.
    kind
        The markup's kind, one of ``KINDS``.
    box_mm
        (x, y, width, height) on the sheet, in mm, y down.
    text
        What it says.
    author
        Its author.
    subject
        Its subject.
    status
        A review status to set.
    status_by
        Who set the status; the author by default.
    color
        ``red``, ``blue``, ``green`` or ``black``.
    columns
        Custom column values.
    id
        The markup's ``NM``; made from its page, place and text by default.
    created
        Its creation time.
    wrap
        For a text box, whether its appearance breaks the text into lines that fit the box
        (a viewer that redraws the box wraps it anyway).

    Returns
    -------
    bytes
        The PDF with the markup.

    Raises
    ------
    MarkupError
        If the kind isn't one of ``KINDS``, the page isn't in the file or the box is empty.
    """
    pypdf = _pypdf()
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        StreamObject,
        TextStringObject,
    )

    if kind not in KINDS:
        raise MarkupError(f"Unknown markup kind {kind!r}; use one of {', '.join(KINDS)}.")
    x, y, w, h = box_mm
    if w <= 0 or h <= 0:
        raise MarkupError(f"A markup needs a box with width and height, not {box_mm}.")
    data = Path(pdf).read_bytes() if isinstance(pdf, (str, Path)) else bytes(pdf)
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    if not 0 <= page < len(writer.pages):
        raise MarkupError(f"The PDF has no page {page + 1}.")
    target = writer.pages[page]
    frame = _Frame(target)
    corners = [frame.unpoint(cx, cy) for cx, cy in ((x, y), (x + w, y), (x + w, y + h),
                                                      (x, y + h))]  # fmt: skip
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    rect = ArrayObject(FloatObject(round(v, 3)) for v in (min(xs), min(ys), max(xs), max(ys)))
    when = _date(created or datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    rgb = _COLORS.get(color, (1.0, 0.0, 0.0))
    subtype, intent = KINDS[kind]
    nm = id or hashlib.sha1(f"{page}{box_mm}{kind}{text}".encode()).hexdigest()[:16].upper()

    def s(v: str) -> TextStringObject:
        return TextStringObject(v)

    a = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(subtype),
        NameObject("/Rect"): rect, NameObject("/Contents"): s(text),
        NameObject("/T"): s(author), NameObject("/Subj"): s(subject or kind.title()),
        NameObject("/NM"): s(nm), NameObject("/M"): s(when), NameObject("/CreationDate"): s(when),
        NameObject("/C"): ArrayObject(FloatObject(c) for c in rgb),
        NameObject("/F"): NumberObject(4), NameObject("/P"): target.indirect_reference,
    })  # fmt: skip
    if intent:
        a[NameObject("/IT")] = NameObject(intent)
    if kind == "cloud":
        a[NameObject("/Vertices")] = ArrayObject(FloatObject(round(v, 3)) for c in corners
                                                 for v in c)  # fmt: skip
        a[NameObject("/BE")] = DictionaryObject({NameObject("/S"): NameObject("/C"),
                                                 NameObject("/I"): NumberObject(1)})  # fmt: skip
    if subtype == "/FreeText":
        a[NameObject("/DA")] = s(f"{rgb[0]} {rgb[1]} {rgb[2]} rg /Helv 10 Tf")
    if kind == "highlight":  # a text markup: its QuadPoints run tl, tr, bl, br
        a[NameObject("/C")] = ArrayObject(FloatObject(c) for c in (1.0, 1.0, 0.0))
        a[NameObject("/CA")] = FloatObject(0.4)
        tl, tr, br, bl = corners
        quad = (v for c in (tl, tr, bl, br) for v in c)
        a[NameObject("/QuadPoints")] = ArrayObject(FloatObject(round(v, 3)) for v in quad)
    if columns:
        a[NameObject("/BSIColumnData")] = ArrayObject(s(c) for c in columns)
    pad = 8.0 if kind == "cloud" else 0.0 if kind == "highlight" else 1.0
    outer = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    rect = ArrayObject(FloatObject(round(v, 3)) for v in outer)
    a[NameObject("/Rect")] = rect
    if subtype in ("/Square", "/Circle", "/FreeText", "/Polygon"):
        a[NameObject("/RD")] = ArrayObject(FloatObject(pad) for _ in range(4))
    helv = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })  # fmt: skip
    form = StreamObject()
    inner = (min(xs), min(ys), max(xs), max(ys))
    bbox = rect
    if frame.rot and subtype == "/FreeText":
        # Lettering stands upright on a page the viewer turns: drawn as it is read, then turned
        # back by the form's matrix, which the viewer fits to the markup's Rect.
        across, up = inner[2] - inner[0], inner[3] - inner[1]
        if frame.rot in (90, 270):
            across, up = up, across
        outer, inner = (-pad, -pad, across + pad, up + pad), (0.0, 0.0, across, up)
        bbox = ArrayObject(FloatObject(round(v, 3)) for v in outer)
        c, d = {90: (0, 1), 180: (-1, 0), 270: (0, -1)}[frame.rot]
        form[NameObject("/Matrix")] = ArrayObject(NumberObject(v) for v in (c, d, -d, c, 0, 0))
    form.set_data(_appearance(kind, outer, inner, rgb, text, wrap).encode("latin-1"))
    form.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): bbox,
        NameObject("/Resources"): DictionaryObject({NameObject("/Font"): DictionaryObject({
            NameObject("/Helv"): helv})}),
    })  # fmt: skip
    if kind == "highlight":  # see-through, multiplied over the sheet, as a highlighter is
        resources = form["/Resources"]
        assert isinstance(resources, DictionaryObject)
        resources[NameObject("/ExtGState")] = DictionaryObject({
            NameObject("/Hl"): DictionaryObject({
                NameObject("/Type"): NameObject("/ExtGState"),
                NameObject("/BM"): NameObject("/Multiply"), NameObject("/ca"): FloatObject(0.4),
            })})  # fmt: skip
    a[NameObject("/AP")] = DictionaryObject({NameObject("/N"): writer._add_object(form)})
    ref = writer._add_object(a)
    annots = target.get("/Annots")
    annots = annots.get_object() if annots is not None else ArrayObject()
    annots.append(ref)
    if status:
        reply = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Text"),
            NameObject("/Rect"): rect, NameObject("/IRT"): ref, NameObject("/RT"): NameObject("/R"),
            NameObject("/T"): s(status_by or author), NameObject("/Contents"): s(status),
            NameObject("/State"): s(status), NameObject("/StateModel"): s("Review"),
            NameObject("/NM"): s(nm + "-S"), NameObject("/M"): s(when),
            NameObject("/CreationDate"): s(when), NameObject("/F"): NumberObject(30),
            NameObject("/P"): target.indirect_reference,
        })  # fmt: skip
        annots.append(writer._add_object(reply))
    target[NameObject("/Annots")] = annots
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def label_pages(pdf: bytes | str | Path, labels: list[str]) -> bytes:
    """The PDF with its pages labeled, the first ``len(labels)`` of them, as Revu labels
    pages by sheet number: the names a viewer shows for them, and ``Markup.sheet`` reads
    back. An empty label, and every page after the last label, keeps its page number.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    labels
        The labels, from the first page.

    Returns
    -------
    bytes
        The labeled PDF.

    Raises
    ------
    MarkupError
        There are more labels than pages.

    Examples
    --------
    >>> from ictdesign.markups import label_pages, read_markups, sample_pdf
    >>> [m.sheet for m in read_markups(label_pages(sample_pdf(), ["E-101"]))]
    ['E-101']
    """
    pypdf = _pypdf()
    data = Path(pdf).read_bytes() if isinstance(pdf, (str, Path)) else bytes(pdf)
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    if len(labels) > len(writer.pages):
        raise MarkupError(f"{len(labels)} labels for {len(writer.pages)} pages.")
    for i, label in enumerate(labels):
        if label:
            writer.set_page_label(i, i, prefix=label)
        else:
            writer.set_page_label(i, i, style="/D", start=i + 1)
    if len(labels) < len(writer.pages):  # the rest keep their page numbers
        writer.set_page_label(len(labels), len(writer.pages) - 1, style="/D",
                              start=len(labels) + 1)  # fmt: skip
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def sample_pdf(marked: bool = True) -> bytes:
    """A one-sheet PDF (US letter, landscape), its page labeled ``T-101``, with a rack ``A01``
    drawn on it and one reviewer's cloud over the rack, accepted: the file the examples in the
    docs read. It carries its part map (``read_part_map``). ``marked=False`` gives the same
    sheet before review: the clean copy ``find_flattened`` compares against. Needs
    ``ictdesign[pdf,markups]``.

    Parameters
    ----------
    marked
        Whether to add the reviewer's cloud.

    Returns
    -------
    bytes
        The PDF.
    """
    from ..draw import Drawing, Meta, Rect, Text
    from ..draw.pdf import pdf_pages

    sheet = Drawing(view=(0, 0, 279.4, 215.9), units="mm", title="T-101 Telecom room plan",
                    anchor="T-101")  # fmt: skip
    sheet.add(
        Rect(10, 10, 259.4, 195.9, stroke="#000000", width=0.5),
        Rect(40, 45, 40, 20, stroke="#000000", width=0.35, meta=Meta(id="rack-A01", kind="rack")),
        Text(60, 55, "A01", 4),
        Rect(30, 80, 200, 8, stroke="#000000", width=0.35, meta=Meta(id="tray-1", kind="tray")),
        Text(130, 84, "CABLE TRAY", 3),
        Text(240, 195, "T-101", 6),
    )  # fmt: skip
    pdf = pdf_pages([sheet], invariant=True, part_map=True)
    pdf = label_pages(pdf, ["T-101"])
    if not marked:
        return pdf
    return add_markup(pdf, 0, kind="cloud", box_mm=(30, 40, 60, 30),
                      text="Move rack A01 600 mm east, clear of the tray.",
                      author="J. Reviewer", subject="Cloud", status="Accepted",
                      status_by="E. Designer", columns=("Open", "Telecom"))  # fmt: skip
