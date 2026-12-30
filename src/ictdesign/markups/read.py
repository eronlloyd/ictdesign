"""Reading the markups on a PDF: each comment, cloud, callout and stamp a reviewer left, with
the sheet it is on, where it is on that sheet, who left it and where its review stands.

Markups are the PDF's annotations (ISO 32000-2, 12.5), so this reads those of any viewer: Revu,
Acrobat, Foxit, a browser. Revu's own entries are kept too: ``Subj`` (Revu's *Subject*
column), ``BSIColumnData`` (the values of its custom columns) and ``IT`` (the tool's intent,
such as ``PolygonCloud`` or ``FreeTextCallout``). A reply is an annotation whose ``IRT``
points at the one it answers; a status change is a reply with ``State`` and ``StateModel``
(Review: Accepted, Rejected, Cancelled, Completed, None; Revu lets a project add its own).
``Markup.status`` is the latest one. Links, form fields and pop-up windows are not markups
and are left out.

Where a markup is comes two ways: ``box_pt``, in PDF points in the page's own coordinates (y
up), and ``box_mm``, on the sheet as a reader sees it (millimeters from the top left of the page
as it is shown, after its crop box, rotation and user unit, y down), the way ``draw.sheets``
places views. Both are the shape itself: its ``Rect`` less the ``RD`` margin some kinds keep
round it, where a cloud's bumps go. ``sheet`` names the page by its sheet number where the file
says one: a named destination on the page, then the page label Revu and Acrobat show, then a
bookmark for the page that starts with a sheet number (``T-101 Floor plan``, as ``SheetSet.pdf``
writes them), then its page number.

Reading needs ``pypdf`` (``pip install ictdesign[markups]``); rendering a markup's region
(``crop_png``) needs ``pypdfium2`` and ``pillow`` from the same extra.

>>> from ictdesign.markups import read_markups, sample_pdf
>>> [m] = read_markups(sample_pdf())
>>> m.sheet, m.kind, m.author, m.status
('T-101', 'cloud', 'J. Reviewer', 'Accepted')
>>> m.text
'Move rack A01 600 mm east, clear of the tray.'
>>> [round(v, 1) for v in m.box_mm]
[30.0, 40.0, 60.0, 30.0]
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError

__all__ = [
    "CLOSED",
    "Markup",
    "MarkupError",
    "Reply",
    "crop_png",
    "markup_kind",
    "page_png",
    "pdf_date",
    "read_markups",
]

PT_TO_MM = 25.4 / 72

# Review states that close a markup; any other status (None, Open, a project's own) leaves it open.
CLOSED = frozenset({"accepted", "rejected", "cancelled", "completed", "closed", "resolved", "void"})

# Annotations that are part of the page's machinery, not a reviewer's markup.
_NOT_MARKUPS = frozenset({"/Link", "/Widget", "/Popup", "/PrinterMark", "/TrapNet", "/Watermark",
                          "/3D", "/RichMedia", "/Screen", "/Movie", "/Sound"})  # fmt: skip

Box = tuple[float, float, float, float]  # x, y, width, height

# Markups whose RD (rectangle differences) insets the drawn shape from its Rect.
_INSET = frozenset({"/Square", "/Circle", "/FreeText", "/Polygon", "/Caret"})


class MarkupError(ICTDesignError):
    """A file that can't be read as a PDF, or a markup that isn't in it."""


def _pypdf() -> Any:
    try:
        import pypdf
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Reading markups needs pypdf: pip install ictdesign[markups]") from e
    return pypdf


def _pdfium() -> Any:
    try:
        import PIL  # noqa: F401 (pypdfium2 renders to PIL images)
        import pypdfium2
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Rendering markups needs pypdfium2 and pillow: "
                          "pip install ictdesign[markups]") from e  # fmt: skip
    return pypdfium2


@dataclass(frozen=True, slots=True)
class Reply:
    """A reply to a markup: who wrote it, when, what it says, and the review state it sets
    (``""`` for a reply that is only a comment). ``id`` is its annotation's name (``NM``)."""

    author: str
    text: str
    created: datetime | None = None
    state: str = ""
    state_model: str = ""
    id: str = ""


@dataclass(frozen=True, slots=True)
class Markup:
    """One markup on a PDF page.

    ``id`` is the annotation's name (``NM``, Revu's markup id) or, without one, ``p<page>-<n>``.
    ``page`` counts from 0. ``kind`` is what the markup is, in plain words (``markup_kind``);
    ``subtype`` and ``intent`` are the PDF's ``Subtype`` and ``IT`` as written. ``points_mm``
    are its vertices, ink strokes or line ends on the sheet, flattened into one list, in the
    same coordinates as ``box_mm``. ``leaders_mm`` are the other leaders of a callout with more
    than one, each from the point it is on. ``columns`` are Revu's custom column values in its
    order. ``number`` counts the page's markups from 1 in the order the file lists them, so a
    markup keeps its number in any list made from some of them. ``flattened`` is True for a
    markup baked into the page's drawing (found by ``find_flattened``, kind ``flattened``) and
    False for one that is still an annotation a reviewer can open, move or reply to. ``raw``
    keeps every other entry the reader doesn't name, as text, so nothing is lost.
    """

    id: str
    page: int
    sheet: str
    kind: str
    subtype: str
    box_pt: Box
    box_mm: Box
    text: str = ""
    subject: str = ""
    author: str = ""
    created: datetime | None = None
    modified: datetime | None = None
    status: str = ""
    layer: str = ""
    color: str = ""
    intent: str = ""
    label: str = ""
    points_mm: tuple[tuple[float, float], ...] = ()
    columns: tuple[str, ...] = ()
    replies: tuple[Reply, ...] = ()
    number: int = 0
    flattened: bool = field(default=False, kw_only=True)
    leaders_mm: tuple[tuple[tuple[float, float], ...], ...] = field(default=(), kw_only=True)
    raw: tuple[tuple[str, str], ...] = field(default=(), repr=False)

    @property
    def open(self) -> bool:
        """Whether the markup still needs action: its status doesn't close it (``CLOSED``)."""
        return self.status.strip().lower() not in CLOSED

    @property
    def center_mm(self) -> tuple[float, float]:
        """The middle of the markup's box on the sheet."""
        x, y, w, h = self.box_mm
        return x + w / 2, y + h / 2


def markup_kind(subtype: str, intent: str = "", cloudy: bool = False, measured: bool = False,
                arrow: bool = False) -> str:  # fmt: skip
    """What a markup is, in the words a reviewer would use, from its PDF ``Subtype`` (with or
    without the slash), its intent ``IT``, whether its border is a cloud, whether it carries a
    measurement and whether a line ends in an arrow.

    Parameters
    ----------
    subtype
        The PDF ``Subtype``.
    intent
        The intent ``IT``.
    cloudy
        Whether its border is a cloud.
    measured
        Whether it carries a measurement.
    arrow
        Whether a line ends in an arrow.

    Returns
    -------
    str
        The kind.

    Examples
    --------
    >>> markup_kind("Polygon", "PolygonCloud"), markup_kind("FreeText", "FreeTextCallout")
    ('cloud', 'callout')
    >>> markup_kind("Line", arrow=True), markup_kind("PolyLine", measured=True)
    ('arrow', 'measurement')
    >>> markup_kind("Square", "SquareImage")
    'image'
    """
    s, it = subtype.lstrip("/"), intent.lstrip("/")
    if cloudy or it == "PolygonCloud":
        return "cloud"
    if measured or it in ("LineDimension", "PolyLineDimension", "PolygonDimension"):
        return "measurement"
    if it in ("SquareImage", "StampImage"):  # Revu's Image markup, a picture pasted on
        return "image"
    kinds = {
        "Text": "note", "FreeText": "callout" if it == "FreeTextCallout" else "text",
        "Line": "arrow" if arrow or it == "LineArrow" else "line", "Square": "rectangle",
        "Circle": "ellipse", "Polygon": "polygon", "PolyLine": "polyline", "Ink": "pen",
        "Highlight": "highlight", "Underline": "underline", "Squiggly": "underline",
        "StrikeOut": "strikeout", "Stamp": "stamp", "Caret": "caret",
        "FileAttachment": "attachment", "Redact": "redaction",
    }  # fmt: skip
    return kinds.get(s, s.lower() or "markup")


_DATE = re.compile(
    r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([Zz+\-])?(\d{2})?'?(\d{2})?"
)


def pdf_date(text: str) -> datetime | None:
    """A PDF date string (``D:20261213143000-05'00'``) as a datetime, with its time zone when
    the string gives one; None when it can't be read.

    Parameters
    ----------
    text
        The PDF date string.

    Returns
    -------
    datetime | None
        The datetime, or None.

    Examples
    --------
    >>> pdf_date("D:20261213143000-05'00'").isoformat()
    '2026-12-13T14:30:00-05:00'
    >>> pdf_date("garbage") is None
    True
    """
    m = _DATE.match((text or "").strip())
    if not m:
        return None
    y, mo, d, h, mi, s, sign, tzh, tzm = m.groups()
    try:
        tz = None
        if sign in ("Z", "z"):
            tz = UTC
        elif sign:
            off = timedelta(hours=int(tzh or 0), minutes=int(tzm or 0))
            tz = timezone(off if sign == "+" else -off)
        return datetime(int(y), int(mo or 1), int(d or 1), int(h or 0), int(mi or 0),
                        int(s or 0), tzinfo=tz)  # fmt: skip
    except ValueError:
        return None


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "div") and self.parts:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def _rich_text(rc: str) -> str:
    """The text of a rich-text (XHTML) value, without its markup."""
    p = _Text()
    p.feed(rc)
    return re.sub(r"[ \t]+", " ", "".join(p.parts)).strip()


def _str(v: Any) -> str:
    if v is None:
        return ""
    v = v.get_object() if hasattr(v, "get_object") else v
    if isinstance(v, bytes):
        return v.decode("latin-1")
    return str(v)


def _color(c) -> str:
    vals = [float(x) for x in (c or [])]
    if len(vals) == 1:
        vals *= 3
    elif len(vals) == 4:
        c_, m, y, k = vals
        vals = [(1 - c_) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    if len(vals) != 3:
        return ""
    return "#" + "".join(f"{round(max(0.0, min(1.0, v)) * 255):02x}" for v in vals)


def _layer(oc: Any) -> str:
    if oc is None:
        return ""
    oc = oc.get_object()
    if oc.get("/Type") == "/OCMD":
        ocgs = oc.get("/OCGs")
        ocgs = ocgs.get_object() if ocgs is not None else None
        if ocgs is None:
            return ""
        first = ocgs[0] if isinstance(ocgs, list) else ocgs
        return _str(first.get_object().get("/Name"))
    return _str(oc.get("/Name"))


class _Frame:
    """From the page's own coordinates (points, y up) to the sheet as shown (mm, y down)."""

    def __init__(self, page: Any) -> None:
        box = page.cropbox
        self.x0, self.y0 = float(box.left), float(box.bottom)
        self.w, self.h = float(box.width), float(box.height)
        self.rot = int(page.get("/Rotate", 0) or 0) % 360
        unit = page.get("/UserUnit")
        self.k = (float(unit) if unit else 1.0) * PT_TO_MM

    @property
    def size_pt(self) -> tuple[float, float]:
        return (self.h, self.w) if self.rot in (90, 270) else (self.w, self.h)

    def point(self, x: float, y: float) -> tuple[float, float]:
        u, v = x - self.x0, y - self.y0
        if self.rot == 90:
            u, v = v, self.w - u
        elif self.rot == 180:
            u, v = self.w - u, self.h - v
        elif self.rot == 270:
            u, v = self.h - v, u
        height = self.size_pt[1]
        return u * self.k, (height - v) * self.k

    def unpoint(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        """Back from the sheet as shown (mm, y down) to the page's own coordinates."""
        u, v = x_mm / self.k, self.size_pt[1] - y_mm / self.k
        if self.rot == 90:
            u, v = self.w - v, u
        elif self.rot == 180:
            u, v = self.w - u, self.h - v
        elif self.rot == 270:
            u, v = v, self.h - u
        return u + self.x0, v + self.y0

    def box(self, x0: float, y0: float, x1: float, y1: float) -> Box:
        pts = [self.point(x, y) for x in (x0, x1) for y in (y0, y1)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _numbers(v: Any) -> list[float]:
    out = []
    for x in v.get_object() if v is not None else []:
        x = x.get_object()
        if isinstance(x, list):
            out += _numbers(x)
        else:
            out.append(float(x))
    return out


def _points(a, frame: _Frame) -> tuple[tuple[float, float], ...]:
    for key in ("/Vertices", "/InkList", "/L", "/QuadPoints", "/CL"):
        if key in a:
            n = _numbers(a[key])
            return tuple(frame.point(n[i], n[i + 1]) for i in range(0, len(n) - 1, 2))
    return ()


def _open(source: bytes | str | Path) -> tuple[Any, bytes]:
    pypdf = _pypdf()
    import io

    if isinstance(source, (str, Path)):
        try:
            data = Path(source).read_bytes()
        except OSError as e:
            raise MarkupError(f"Cannot read {source}: {e.strerror}.") from None
    else:
        data = bytes(source)
    try:
        return pypdf.PdfReader(io.BytesIO(data)), data
    except Exception as e:  # pypdf raises several types for a broken file
        raise MarkupError(f"Not a PDF that can be read: {e}") from None


def _sheet_names(reader: Any) -> list[str]:
    """Each page's name: a named destination on it, then its page label, then an outline
    entry for it that starts with a UDS sheet number, then its number."""
    from ..draw.links import LinkError, check_anchor
    from ..draw.sheets import parse_number

    n = len(reader.pages)
    names = [""] * n
    try:
        dests = reader.named_destinations
    except Exception:
        dests = {}
    for name, dest in sorted(dests.items()):
        try:
            i = reader.get_destination_page_number(dest)
            name = check_anchor(str(name).lstrip("/"))
        except (LinkError, Exception):
            continue
        if 0 <= i < n and not names[i]:
            names[i] = name
    labels = list(reader.page_labels) if reader.page_labels else []
    for i in range(n):
        label = labels[i] if i < len(labels) else ""
        if not names[i] and label and label != str(i + 1):
            names[i] = label
    try:
        outline = [o for o in reader.outline if not isinstance(o, list)]
    except Exception:
        outline = []
    for o in outline:
        word = (str(o.get("/Title", "")).split() or [""])[0]
        try:
            parse_number(word)
            i = reader.get_destination_page_number(o)
        except Exception:
            continue
        if 0 <= i < n and not names[i]:
            names[i] = word
    return [name or str(i + 1) for i, name in enumerate(names)]


_NAMED = {"/Type", "/Subtype", "/Rect", "/Contents", "/RC", "/Subj", "/T", "/NM", "/M",
          "/CreationDate", "/C", "/IC", "/OC", "/IT", "/Label", "/BSIColumnData", "/P",
          "/Popup", "/AP", "/RD", "/IRT", "/RT", "/State", "/StateModel", "/Vertices", "/InkList",
          "/L", "/QuadPoints", "/CL"}  # fmt: skip


def _raw(a) -> tuple[tuple[str, str], ...]:
    out = []
    for k, v in a.items():
        if k in _NAMED:
            continue
        try:
            text = _str(v)
        except Exception:
            text = "?"
        out.append((k.lstrip("/"), text[:500]))
    return tuple(sorted(out))


def _reply(r) -> Reply:
    return Reply(
        author=_str(r.get("/T")),
        text=_str(r.get("/Contents")).strip() or _rich_text(_str(r.get("/RC"))),
        created=pdf_date(_str(r.get("/CreationDate") or r.get("/M"))),
        state=_str(r.get("/State")),
        state_model=_str(r.get("/StateModel")),
        id=_str(r.get("/NM")),
    )


def _is_answer(a: Any) -> bool:
    """Whether an annotation on another (``IRT``) is a reply, not a piece of the same markup: one
    grouped with it, or a shape that says nothing, such as the second leader that Open PDF Studio
    draws for a callout."""
    if a.get("/RT", "/R") != "/R":
        return False
    return a.get("/Subtype") == "/Text" or any(_str(a.get(k)).strip()
                                               for k in ("/Contents", "/RC", "/State"))  # fmt: skip


def _leaders(kind: str, box: Box, pieces: list[Any], frame: _Frame
             ) -> tuple[tuple[tuple[float, float], ...], ...]:  # fmt: skip
    """The further leaders of a callout, each from the end away from its text box."""
    x, y, w, h = box
    out = []
    for a in pieces if kind == "callout" else ():
        pts = _points(a, frame) if a.get("/Subtype") in ("/Line", "/PolyLine") else ()
        if len(pts) < 2:
            continue
        first, last = (max(x - px, px - x - w, 0) + max(y - py, py - y - h, 0)
                       for px, py in (pts[0], pts[-1]))  # fmt: skip
        out.append(pts if first >= last else pts[::-1])
    return tuple(out)


def read_markups(source: bytes | str | Path) -> list[Markup]:
    """The markups on every page of a PDF, page by page in the order the file lists them,
    each with its replies and its latest review status.

    ``source`` is the file's bytes or its path. Annotations that aren't markups (links, form
    fields, pop-ups) and replies, which come with the markup they answer, are left out of the
    list.

    Parameters
    ----------
    source
        The PDF's bytes or path.

    Returns
    -------
    list[Markup]
        The markups.

    Raises
    ------
    MarkupError
        If the file can't be read or isn't a PDF.
    """
    reader, _ = _open(source)
    names = _sheet_names(reader)
    found: list[tuple[Any, int, object, object]] = []
    for i, page in enumerate(reader.pages):
        for ref in page.get("/Annots") or []:
            a = ref.get_object()
            if a.get("/Subtype") in _NOT_MARKUPS:
                continue
            irt = a.raw_get("/IRT") if "/IRT" in a else None
            on = None if irt is None else getattr(irt, "idnum", "")
            found.append((a, i, getattr(ref, "idnum", None), on))
    return _markups(found, names, [_Frame(page) for page in reader.pages])


def _markups(found: list[tuple[Any, int, object, object]], names: list[str],
             frames: list[_Frame] | None) -> list[Markup]:  # fmt: skip
    """Markups from annotations, each with its page, its key and the key of the one it is on (None
    for a markup itself). Without ``frames`` their place on the sheet isn't known: a box with no
    size, and no points."""
    replies: dict[object, list[Any]] = {}
    pieces: dict[object, list[Any]] = {}
    for a, _, _, on in found:
        if on is not None:
            (replies if _is_answer(a) else pieces).setdefault(on, []).append(a)
    out: list[Markup] = []
    counts: dict[int, int] = {}
    for a, i, ref, on in found:
        if on is not None:
            continue
        frame = frames[i] if frames else None
        rect = _numbers(a.get("/Rect")) or [0.0, 0.0, 0.0, 0.0]
        x0, y0, x1, y1 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), \
            max(rect[1], rect[3])  # fmt: skip
        rd = _numbers(a.get("/RD")) if a.get("/Subtype") in _INSET else []
        if len(rd) == 4 and rd[0] + rd[2] < x1 - x0 and rd[1] + rd[3] < y1 - y0:
            x0, y0, x1, y1 = x0 + rd[0], y0 + rd[1], x1 - rd[2], y1 - rd[3]
        subtype = _str(a.get("/Subtype"))
        intent = _str(a.get("/IT")).lstrip("/")
        border = a.get("/BE")
        cloudy = border is not None and _str(border.get_object().get("/S")) == "/C"
        ends = [_str(e) for e in (a.get("/LE") or [])]
        kind = markup_kind(subtype, intent, cloudy=cloudy, measured="/Measure" in a,
                           arrow=any("Arrow" in e for e in ends))  # fmt: skip
        text = _str(a.get("/Contents")).strip() or _rich_text(_str(a.get("/RC")))
        thread = [_reply(r) for r in replies.get(ref, [])]
        thread.sort(key=lambda r: (r.created is None, r.created and r.created.timestamp()))
        states = [r.state for r in thread if r.state and r.state_model != "Marked"]
        counts[i] = counts.get(i, 0) + 1
        box = frame.box(x0, y0, x1, y1) if frame else (0.0, 0.0, 0.0, 0.0)
        leaders = _leaders(kind, box, pieces.get(ref, []), frame) if frame else ()
        out.append(Markup(
            id=_str(a.get("/NM")) or f"p{i + 1}-{counts[i]}", page=i, sheet=names[i],
            kind=kind, subtype=subtype.lstrip("/"), box_pt=(x0, y0, x1, y1),
            box_mm=box, text=text, subject=_str(a.get("/Subj")),
            author=_str(a.get("/T")), created=pdf_date(_str(a.get("/CreationDate"))),
            modified=pdf_date(_str(a.get("/M"))), status=states[-1] if states else "",
            layer=_layer(a.get("/OC")), color=_color(a.get("/C")), intent=intent,
            label=_str(a.get("/Label")), points_mm=_points(a, frame) if frame else (),
            columns=tuple(_str(c) for c in (a.get("/BSIColumnData") or [])),
            replies=tuple(thread), number=counts[i], leaders_mm=leaders, raw=_raw(a),
        ))  # fmt: skip
    return out


def _render(source, page: int, scale: float, crop_pt: tuple[float, float, float, float]):
    pdfium = _pdfium()
    data = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    doc = pdfium.PdfDocument(data)
    try:
        if not 0 <= page < len(doc):
            raise MarkupError(f"The PDF has no page {page + 1}.")
        return doc[page].render(scale=scale, crop=crop_pt, may_draw_forms=False).to_pil()
    finally:
        doc.close()


def _png(image) -> bytes:
    import io

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def page_png(source: bytes | str | Path, page: int, *, dpi: float = 72.0) -> bytes:
    """A page of the PDF as a PNG at ``dpi``, as a reader sees it, markups and all
    (``ictdesign[markups]``).

    Parameters
    ----------
    source
        The PDF's bytes or path.
    page
        The page, from 0.
    dpi
        The resolution.

    Returns
    -------
    bytes
        The PNG.

    Raises
    ------
    MarkupError
        The page is not in the file.
    """
    return _png(_render(source, page, dpi / 72, (0, 0, 0, 0)))


def crop_png(source: bytes | str | Path, markup: Markup, *, dpi: float = 150.0,
             pad_mm: float = 10.0) -> bytes:  # fmt: skip
    """The region of the sheet a markup covers, with ``pad_mm`` round it, as a PNG at ``dpi``,
    markups and all: for a report, or to hand to a vision model (``ictdesign[markups]``).

    Parameters
    ----------
    source
        The PDF's bytes or path.
    markup
        The markup.
    dpi
        The resolution.
    pad_mm
        The margin around the markup.

    Returns
    -------
    bytes
        The PNG.

    Raises
    ------
    MarkupError
        If the markup's page isn't in the file.
    """
    reader, _ = _open(source)
    if not 0 <= markup.page < len(reader.pages):
        raise MarkupError(f"The PDF has no page {markup.page + 1}.")
    w_pt, h_pt = _Frame(reader.pages[markup.page]).size_pt
    k = PT_TO_MM
    x, y, w, h = markup.box_mm
    left = max(0.0, (x - pad_mm) / k)
    top = max(0.0, (y - pad_mm) / k)
    right = max(0.0, w_pt - (x + w + pad_mm) / k)
    bottom = max(0.0, h_pt - (y + h + pad_mm) / k)
    if left + right >= w_pt or top + bottom >= h_pt:
        left = right = top = bottom = 0.0
    return _png(_render(source, markup.page, dpi / 72, (left, bottom, right, top)))
