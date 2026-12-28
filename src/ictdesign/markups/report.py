"""The markups on a drawing set as a punch list: one row a markup, as CSV, JSON or a text
table, a count by sheet and status, and a PDF report a team can work through.

``report_pdf`` writes, for each sheet with markups, a key plan (the sheet, small, with a
numbered bubble on each markup) and a table: number, a crop of the marked region, kind and
subject, author and date, status, and the comment with its replies. Its producer is
``ictdesign.dev``; the content is the reviewers', so it carries no license notice of ours.

>>> from ictdesign.markups import punch_list, read_markups, sample_pdf, to_csv
>>> ms = read_markups(sample_pdf())
>>> print(punch_list(ms))
Sheet  No.  Kind   Author       Status    Comment
-----  ---  -----  -----------  --------  ---------------------------------------------
T-101  1    cloud  J. Reviewer  Accepted  Move rack A01 600 mm east, clear of the tray.
>>> print(to_csv(ms).splitlines()[0])
sheet,page,number,id,kind,subject,author,created,status,open,flattened,layer,color,text,replies,x_mm,y_mm,width_mm,height_mm,columns
"""

import csv
import io
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .read import Markup, crop_png, page_png

__all__ = ["COLUMNS", "punch_list", "report_pdf", "rows", "summary", "to_csv", "to_json"]

COLUMNS = ("sheet", "page", "number", "id", "kind", "subject", "author", "created", "status",
           "open", "flattened", "layer", "color", "text", "replies", "x_mm", "y_mm", "width_mm",
           "height_mm", "columns")  # fmt: skip


def _when(d: datetime | None) -> str:
    return d.isoformat() if d else ""


def rows(markups: list[Markup]) -> list[dict[str, object]]:
    """One flat row a markup, keyed by ``COLUMNS``, numbered as the file numbers them on each
    sheet (``Markup.number``; in order from 1 for markups made without one). ``replies`` joins
    each reply as ``author: text``; ``columns`` joins
    Revu's custom column values with ``" | "``. The place is empty for a markup read without its
    PDF (``read_xfdf``).

    Parameters
    ----------
    markups
        The markups.

    Returns
    -------
    list[dict[str, object]]
        One row per markup.
    """
    out: list[dict[str, object]] = []
    seen: Counter[int] = Counter()
    for m in markups:
        seen[m.page] += 1
        x, y, w, h = (round(v, 1) for v in m.box_mm) if any(m.box_mm) else ("",) * 4
        out.append({
            "sheet": m.sheet, "page": m.page + 1, "number": m.number or seen[m.page], "id": m.id,
            "kind": m.kind, "subject": m.subject, "author": m.author,
            "created": _when(m.created or m.modified), "status": m.status or "Open",
            "open": m.open, "flattened": m.flattened, "layer": m.layer, "color": m.color,
            "text": m.text,
            "replies": " / ".join(f"{r.author}: {r.text}" for r in m.replies if r.text),
            "x_mm": x, "y_mm": y, "width_mm": w, "height_mm": h,
            "columns": " | ".join(m.columns),
        })  # fmt: skip
    return out


def to_csv(markups: list[Markup]) -> str:
    """The punch list as CSV, a header of ``COLUMNS`` and one row a markup, for a spreadsheet
    or a tracker's import.

    Parameters
    ----------
    markups
        The markups.

    Returns
    -------
    str
        The CSV text.
    """
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows(markups))
    return buf.getvalue()


def to_json(markups: list[Markup]) -> list[dict[str, object]]:
    """Every markup in full, replies and all, as JSON-ready dicts (dates as ISO 8601).

    Parameters
    ----------
    markups
        The markups.

    Returns
    -------
    list[dict[str, object]]
        The markups as dicts.
    """

    def plain(v):
        if isinstance(v, datetime):
            return v.isoformat()
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [plain(x) for x in v]
        return v

    out = []
    for m in markups:
        d = plain(asdict(m))
        d["raw"] = dict(m.raw)
        d["open"] = m.open
        out.append(d)
    return out


def summary(markups: list[Markup]) -> dict[str, Any]:
    """Counts: all markups, those still open, and by sheet, status, author and kind.

    Parameters
    ----------
    markups
        The markups.

    Returns
    -------
    dict[str, Any]
        The counts.
    """
    return {
        "markups": len(markups),
        "open": sum(m.open for m in markups),
        "by_sheet": dict(Counter(m.sheet for m in markups)),
        "by_status": dict(Counter(m.status or "Open" for m in markups)),
        "by_author": dict(Counter(m.author or "(none)" for m in markups)),
        "by_kind": dict(Counter(m.kind for m in markups)),
    }


def _short(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def punch_list(markups: list[Markup], width: int = 60) -> str:
    """The punch list as a plain text table: sheet, number, kind, author, status and the
    comment, cut to ``width`` characters.

    Parameters
    ----------
    markups
        The markups.
    width
        The most characters of each comment.

    Returns
    -------
    str
        The table's text.
    """
    rs = rows(markups)
    head = ("Sheet", "No.", "Kind", "Author", "Status", "Comment")
    cells = [head] + [(str(r["sheet"]), str(r["number"]), str(r["kind"]), str(r["author"]),
                       str(r["status"]), _short(str(r["text"]), width)) for r in rs]  # fmt: skip
    widths = [max(len(c[i]) for c in cells) for i in range(len(head))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip()
             for row in cells]  # fmt: skip
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


# --- the PDF report ------------------------------------------------------------------------


_FONT = "IBMPlexSans-Regular"


def _reportlab() -> None:
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("The markup report needs reportlab: pip install ictdesign[pdf]") from e
    from ..draw.text import FONT_FILE

    if _FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(_FONT, FONT_FILE))


def _image(png: bytes, max_w: float, max_h: float):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image

    reader = ImageReader(io.BytesIO(png))
    w, h = reader.getSize()
    k = min(max_w / w, max_h / h, 1.0 if w > max_w else max_w / w)
    return Image(io.BytesIO(png), width=w * k, height=h * k)


def _key_plan(png: bytes, page_mm: tuple[float, float], marks, max_w: float, max_h: float):
    """The sheet as an image with a numbered bubble on each markup's top right corner."""
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Flowable

    reader = ImageReader(io.BytesIO(png))
    iw, ih = reader.getSize()
    k = min(max_w / iw, max_h / ih)
    w, h = iw * k, ih * k

    class KeyPlan(Flowable):
        def wrap(self, *_):
            return w, h

        def draw(self):
            c = self.canv
            c.drawImage(reader, 0, 0, w, h)
            c.setStrokeColorRGB(0.4, 0.4, 0.4)
            c.setLineWidth(0.5)
            c.rect(0, 0, w, h)
            for n, (x_mm, y_mm), is_open in marks:
                x, y = x_mm / page_mm[0] * w, h - y_mm / page_mm[1] * h
                c.setFillColorRGB(*((0.8, 0.1, 0.1) if is_open else (0.2, 0.5, 0.2)))
                c.setStrokeColorRGB(1, 1, 1)
                c.circle(x, y, 6, stroke=1, fill=1)
                c.setFillColorRGB(1, 1, 1)
                c.setFont(_FONT, 7)
                c.drawCentredString(x, y - 2.5, str(n))

    return KeyPlan()


def report_pdf(source: bytes | str | Path, markups: list[Markup] | None = None, *,
               title: str = "", crops: bool = True, dpi: float = 110.0,
               created: datetime | None = None) -> bytes:  # fmt: skip
    """A PDF punch list of the markups on ``source`` (all of them, or ``markups``): a cover
    with the counts by sheet and status, then for each sheet with markups its key plan and a
    table with a crop of each marked region (left out with ``crops=False``). ``created``
    dates the report (default: no date, so the same input gives the same bytes). Needs
    ``ictdesign[pdf,markups]``.

    Parameters
    ----------
    source
        The PDF's bytes or path.
    markups
        The markups to report; all on the file by default.
    title
        The report's title.
    crops
        Whether to add a crop of each marked region.
    dpi
        The crops' resolution.
    created
        The report's date; none by default.

    Returns
    -------
    bytes
        The PDF.
    """
    _reportlab()
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    from .read import _Frame, _open, read_markups

    data = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    ms = read_markups(data) if markups is None else markups
    reader, _ = _open(data)
    name = title or (Path(source).name if isinstance(source, (str, Path)) else "Markups")
    base = ParagraphStyle("body", fontName=_FONT, fontSize=8, leading=10)
    small = ParagraphStyle("small", parent=base, fontSize=7, leading=9, textColor=colors.gray)
    h1 = ParagraphStyle("h1", parent=base, fontSize=16, leading=20, spaceAfter=8)
    h2 = ParagraphStyle("h2", parent=base, fontSize=12, leading=15, spaceAfter=6)

    def p(text: str, style=base) -> Paragraph:
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    page = landscape(letter)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=0.5 * inch, rightMargin=0.5 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.6 * inch, title=name,
                            author="", subject="Markup punch list", creator="ictdesign.dev",
                            producer="ictdesign.dev", invariant=1)  # fmt: skip
    width = page[0] - inch

    def footer(c, d):
        c.saveState()
        c.setFont(_FONT, 7)
        c.setFillColor(colors.gray)
        c.drawString(0.5 * inch, 0.35 * inch, f"{name} · markup punch list")
        c.drawRightString(page[0] - 0.5 * inch, 0.35 * inch,
                          f"Page {d.page} · made with ictdesign.dev")  # fmt: skip
        c.restoreState()

    s = summary(ms)
    counts = f"{s['markups']} markups, {s['open']} open"
    counts += f" · {created:%Y-%m-%d}" if created else ""
    story = [p(name, h1), p(counts, base), Spacer(1, 8)]
    grid = [["Sheet", "Markups", "Open"]]
    sheets: dict[int, list[Markup]] = {}
    for m in ms:
        sheets.setdefault(m.page, []).append(m)
    for _, group in sorted(sheets.items()):
        grid.append([group[0].sheet, str(len(group)), str(sum(m.open for m in group))])
    statuses = [["Status", "Markups"]] + [[k, str(v)] for k, v in sorted(s["by_status"].items())]
    style = TableStyle([("FONT", (0, 0), (-1, -1), _FONT, 8),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                        ("VALIGN", (0, 0), (-1, -1), "TOP")])  # fmt: skip
    story += [Table([[Table(grid, style=style), Table(statuses, style=style)]],
                    hAlign="LEFT", style=[("VALIGN", (0, 0), (-1, -1), "TOP"),
                                          ("RIGHTPADDING", (0, 0), (-1, -1), 24)])]  # fmt: skip
    for i, group in sorted(sheets.items()):
        frame = _Frame(reader.pages[i])
        w_pt, h_pt = frame.size_pt
        page_mm = (w_pt * frame.k, h_pt * frame.k)
        story += [PageBreak(), p(f"Sheet {group[0].sheet} (page {i + 1})", h2)]
        numbers = [m.number or n for n, m in enumerate(group, 1)]
        marks = [(n, (m.box_mm[0] + m.box_mm[2], m.box_mm[1]), m.open)
                 for n, m in zip(numbers, group, strict=True)]  # fmt: skip
        story.append(_key_plan(page_png(data, i, dpi=60), page_mm, marks, width, 3.6 * inch))
        story.append(Spacer(1, 8))
        head = ["No.", "Region" if crops else "", "Kind / subject", "Author / date", "Status",
                "Comment and replies"]  # fmt: skip
        table: list[list[Any]] = [head]
        for n, m in zip(numbers, group, strict=True):
            crop = _image(crop_png(data, m, dpi=dpi), 1.9 * inch, 1.4 * inch) if crops else ""
            when = m.created or m.modified
            thread = [p(m.text or "(no comment)")]
            for r in m.replies:
                state = f" [{r.state}]" if r.state and r.state != r.text else ""
                thread.append(p(f"{r.author}: {r.text}{state}", small))
            table.append([p(str(n)), crop, [p(m.kind), p(m.subject, small)],
                          [p(m.author), p(f"{when:%Y-%m-%d %H:%M}" if when else "", small)],
                          p(m.status or "Open"), thread])  # fmt: skip
        cols = [0.4 * inch, 2.0 * inch if crops else 0.1 * inch, 1.1 * inch, 1.3 * inch,
                0.8 * inch]  # fmt: skip
        cols.append(width - sum(cols))
        story.append(Table(table, colWidths=cols, repeatRows=1, style=TableStyle([
            ("FONT", (0, 0), (-1, 0), _FONT, 8),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.Color(0.83, 0.83, 0.83)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ])))  # fmt: skip
    if not sheets:
        story.append(p("No markups found.", base))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
