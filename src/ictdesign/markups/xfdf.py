"""PDF comments as XFDF, the XML form that Acrobat, Open PDF Studio and other editors import and
export (ISO 19444-1): the comments alone, without the drawing they are on.

``read_xfdf`` reads a file into the same ``Markup`` records as ``read_markups``. Give it the PDF
the comments are on as well: XFDF says only which page a comment is on and where in the page's own
points, so the sheet's name and the place on the sheet as shown come from the PDF. Without it,
``box_pt`` is still right, ``sheet`` is the page number, and ``box_mm`` and ``points_mm`` are empty.

``to_xfdf`` writes markups for a reviewer to import, such as their own with an answer added.
``compare_xfdf`` lists what an XFDF file and a PDF don't both have.

>>> from dataclasses import replace
>>> from ictdesign.markups import Reply, read_markups, read_xfdf, sample_pdf, to_xfdf
>>> pdf = sample_pdf()
>>> [cloud] = read_markups(pdf)
>>> done = Reply("E. Designer", "Moved on T-101, issue 2.", state="Completed", state_model="Review")
>>> answered = replace(cloud, replies=(*cloud.replies, done))
>>> [m] = read_xfdf(to_xfdf([answered], pdf), pdf)
>>> m.sheet, m.kind, m.status, m.replies[-1].text
('T-101', 'cloud', 'Completed', 'Moved on T-101, issue 2.')

XFDF has no place for Revu's custom columns or a markup's layer, so those are not written, and a
markup's exact look is left to the program that reads it. A file is read as untrusted: one with a
document type, which is where XML hides its entities, or over ``MAX_BYTES`` is refused.

Needs ``pypdf`` (``pip install ictdesign[markups]``).
"""

import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .read import Markup, MarkupError, Reply, _Frame, _markups, _open, _rich_text, _sheet_names

__all__ = ["MAX_BYTES", "XfdfChanges", "compare_xfdf", "read_xfdf", "to_xfdf"]

NS = "http://ns.adobe.com/xfdf/"
MAX_BYTES = 64 * 1024 * 1024
MOVED_MM = 0.5  # nearer than this, a markup is where it was
_MADE_ID = re.compile(r"p\d+-\d+$")  # an id the reader gave to a markup without one

# The elements, by the PDF Subtype each stands for
_SUBTYPES = {name.lower(): name for name in (
    "Text", "FreeText", "Line", "Square", "Circle", "Polygon", "PolyLine", "Highlight", "Underline",
    "Squiggly", "StrikeOut", "Stamp", "Caret", "Ink", "FileAttachment", "Redact")}  # fmt: skip
_TEXTS = {"title": "/T", "subject": "/Subj", "name": "/NM", "date": "/M", "state": "/State",
          "creationdate": "/CreationDate", "statemodel": "/StateModel"}  # fmt: skip
_NUMBERS = {"rect": "/Rect", "fringe": "/RD", "callout": "/CL", "coords": "/QuadPoints"}


class _Builder(ET.TreeBuilder):
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise MarkupError("The XFDF file has a document type, which none needs; it is not read.")


def _root(source: bytes | str | Path) -> ET.Element:
    if isinstance(source, (str, Path)):
        try:
            if Path(source).stat().st_size > MAX_BYTES:
                raise MarkupError(f"The XFDF file is over {MAX_BYTES // 2**20} MB.")
            data = Path(source).read_bytes()
        except OSError as e:
            raise MarkupError(f"Cannot read {source}: {e.strerror}.") from None
    else:
        data = bytes(source)
    if len(data) > MAX_BYTES:
        raise MarkupError(f"The XFDF file is over {MAX_BYTES // 2**20} MB.")
    try:
        root = ET.fromstring(data, ET.XMLParser(target=_Builder()))
    except (ET.ParseError, LookupError, ValueError) as e:
        raise MarkupError(f"Not an XFDF file that can be read: {e}") from None
    if _tag(root) != "xfdf":
        raise MarkupError(f"Not an XFDF file: it starts with <{_tag(root)}>.")
    return root


def _tag(e: ET.Element) -> str:
    return e.tag.rpartition("}")[2].lower() if isinstance(e.tag, str) else ""


def _child(e: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in e if _tag(c) == name), None)


def _floats(text: str | None) -> list[float]:
    try:
        return [float(v) for v in re.split(r"[\s,;]+", (text or "").strip()) if v]
    except ValueError:
        raise MarkupError(f"The XFDF file has a place that isn't numbers: {text!r:.60}.") from None


def _annotation(e: ET.Element) -> Any:
    """An element of the file as the PDF annotation it stands for."""
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        TextStringObject,
    )

    def numbers(values: Iterable[float]) -> ArrayObject:
        return ArrayObject(FloatObject(v) for v in values)

    a = DictionaryObject({NameObject("/Subtype"): NameObject("/" + _SUBTYPES[_tag(e)])})
    has = {k.rpartition("}")[2].lower(): v for k, v in e.attrib.items()}
    for name, key in _TEXTS.items():
        if has.get(name):
            a[NameObject(key)] = TextStringObject(has[name])
    for name, key in _NUMBERS.items():
        if has.get(name):
            a[NameObject(key)] = numbers(_floats(has[name]))
    if re.fullmatch(r"#[0-9a-fA-F]{6}", has.get("color", "")):
        code = has["color"]
        a[NameObject("/C")] = numbers(int(code[i : i + 2], 16) / 255 for i in (1, 3, 5))
    if intent := has.get("it") or has.get("intent"):
        a[NameObject("/IT")] = NameObject("/" + intent.lstrip("/"))
    if has.get("style") == "cloudy":
        a[NameObject("/BE")] = DictionaryObject({NameObject("/S"): NameObject("/C")})
    if "start" in has and "end" in has:
        a[NameObject("/L")] = numbers(_floats(has["start"]) + _floats(has["end"]))
    if "head" in has or "tail" in has:
        ends = (has.get("head") or "None", has.get("tail") or "None")
        a[NameObject("/LE")] = ArrayObject(NameObject("/" + v) for v in ends)
    if has.get("replytype", "").lower() == "group":
        a[NameObject("/RT")] = NameObject("/Group")
    for name, key in (("opacity", "/CA"), ("icon", "/Name")):
        if has.get(name):
            a[NameObject(key)] = TextStringObject(has[name])
    if (vertices := _child(e, "vertices")) is not None:
        a[NameObject("/Vertices")] = numbers(_floats(vertices.text))
    if (strokes := _child(e, "inklist")) is not None:
        a[NameObject("/InkList")] = ArrayObject(numbers(_floats(g.text)) for g in strokes)
    if _child(e, "measure") is not None:
        a[NameObject("/Measure")] = DictionaryObject()
    said, rich = _child(e, "contents"), _child(e, "contents-richtext")
    text = "".join(said.itertext()) if said is not None else ""
    if not text.strip() and rich is not None:
        text = _rich_text(ET.tostring(rich, encoding="unicode").replace("ns0:", ""))
    if text:
        a[NameObject("/Contents")] = TextStringObject(text)
    return a


def read_xfdf(source: bytes | str | Path, pdf: bytes | str | Path | None = None) -> list[Markup]:
    """The markups in an XFDF file, in its order, each with its replies and review status.

    Parameters
    ----------
    source
        The XFDF file's bytes or path.
    pdf
        The bytes or path of the PDF they are on, for the sheets' names and the place on the
        sheet. ``crop_png`` and ``read_part_map`` take that PDF as they do for its own markups.

    Returns
    -------
    list[Markup]
        The markups, page by page.

    Raises
    ------
    MarkupError
        If a file can't be read, the XFDF file is too large or has a document type, or it has a
        markup on a page that the PDF doesn't have.
    """
    top = _child(_root(source), "annots")
    found: list[tuple[Any, int, object, object]] = []
    for n, e in enumerate(top if top is not None else ()):
        if _tag(e) not in _SUBTYPES:  # links, pop-ups, sounds
            continue
        try:
            page = int(e.get("page", ""))
        except ValueError:
            page = -1
        if page < 0:
            raise MarkupError("The XFDF file has a markup that doesn't say which page it is on.")
        found.append((_annotation(e), page, e.get("name") or n, e.get("inreplyto") or None))
    found = _threads(found)
    found.sort(key=lambda f: f[1])
    last = max((f[1] for f in found), default=-1)
    if pdf is None:
        return _markups(found, [str(i + 1) for i in range(last + 1)], None)
    reader, _ = _open(pdf)
    if last >= len(reader.pages):
        raise MarkupError(f"The XFDF file has a markup on page {last + 1}, and the PDF has "
                          f"{len(reader.pages)}: they don't belong together.")  # fmt: skip
    return _markups(found, _sheet_names(reader), [_Frame(p) for p in reader.pages])


def _threads(found: list[tuple[Any, int, object, object]]
             ) -> list[tuple[Any, int, object, object]]:  # fmt: skip
    """A reply to a reply goes with the markup its thread starts from; one whose markup isn't in
    the file stands by itself."""
    on = {name: parent for _, _, name, parent in found}
    out = []
    for a, page, name, parent in found:
        seen = {name}
        while parent is not None and on.get(parent) is not None and parent not in seen:
            seen.add(parent)
            parent = on[parent]
        out.append((a, page, name, parent if parent in on and parent not in seen else None))
    return out


def _clean(text: str) -> str:
    """The text without the control characters that XML can't write."""
    return re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text)


def _list(values: Iterable[float]) -> str:
    return ",".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in values)


def _element(annots: ET.Element, m: Markup, frame: _Frame) -> dict[str, str]:
    """Writes one markup, and gives the attributes its replies share."""
    from .write import _date

    subtype = m.subtype if m.subtype.lower() in _SUBTYPES else "Square"
    raw = dict(m.raw)
    points = [frame.unpoint(*p) for p in m.points_mm]
    x0, y0, x1, y1 = m.box_pt
    xs, ys = [x0, x1, *(p[0] for p in points)], [y0, y1, *(p[1] for p in points)]
    rect = (min(xs), min(ys), max(xs), max(ys))
    shared = {"page": str(m.page), "rect": _list(rect)}
    has = {**shared, "name": m.id, "title": m.author, "subject": m.subject, "flags": "print",
           "color": m.color}  # fmt: skip
    if m.created:
        has["creationdate"] = _date(m.created)
    if when := m.modified or m.created:
        has["date"] = _date(when)
    intent = m.intent
    if m.kind == "measurement" and not intent:
        intent = {"Line": "LineDimension", "PolyLine": "PolyLineDimension",
                  "Polygon": "PolygonDimension"}.get(subtype, "")  # fmt: skip
    has["IT"] = intent
    if m.kind == "cloud":
        has |= {"style": "cloudy", "intensity": "1"}
    if re.fullmatch(r"[\d.]+", raw.get("CA", "")):
        has["opacity"] = raw["CA"]
    if width := re.search(r"'/W': ([\d.]+)", raw.get("BS", "")):
        has["width"] = width[1]
    ends = re.findall(r"/(\w+)", raw.get("LE", ""))
    if m.kind == "arrow" and not ends:
        ends = ["None", "OpenArrow"]
    if subtype == "FreeText":
        gaps = (x0 - rect[0], y0 - rect[1], rect[2] - x1, rect[3] - y1)
        if max(gaps) > 0:
            has["fringe"] = _list(gaps)
        if points:
            has["callout"] = _list(v for p in points for v in p)
            has["head"] = (ends or ["OpenArrow"])[0]
    elif len(ends) == 2:
        has["head"], has["tail"] = ends
    if subtype == "Line" and len(points) >= 2:
        has["start"], has["end"] = _list(points[0]), _list(points[-1])
    if subtype in ("Highlight", "Underline", "Squiggly", "StrikeOut"):
        corners = points or [(x0, y1), (x1, y1), (x0, y0), (x1, y0)]
        has["coords"] = _list(v for p in corners for v in p)
    e = ET.SubElement(annots, subtype.lower(), {k: _clean(v) for k, v in has.items() if v})
    if m.text:
        ET.SubElement(e, "contents").text = _clean(m.text)
    if subtype in ("Polygon", "PolyLine") and points:
        ET.SubElement(e, "vertices").text = ";".join(_list(p) for p in points)
    if subtype == "Ink" and points:
        strokes = ET.SubElement(e, "inklist")
        ET.SubElement(strokes, "gesture").text = ";".join(_list(p) for p in points)
    if subtype == "FreeText" and raw.get("DA"):
        ET.SubElement(e, "defaultappearance").text = _clean(raw["DA"])
    return shared


def to_xfdf(markups: Iterable[Markup], pdf: bytes | str | Path, *, name: str = "") -> bytes:
    """Markups as an XFDF file, with their replies and statuses, for a program that has the same
    PDF open to import. To answer a reviewer, add a ``Reply`` to their markup and write it back:
    its id tells their program which markup the reply is on.

    Parameters
    ----------
    markups
        The markups, from ``read_markups`` or ``read_xfdf`` with the same PDF.
    pdf
        The bytes or path of the PDF they are on, which places them on its pages.
    name
        The PDF's file name, which some programs open the file with; from ``pdf`` when it is a
        path.

    Returns
    -------
    bytes
        The XFDF file.

    Raises
    ------
    MarkupError
        If the PDF can't be read or has no page for a markup.
    """
    from .write import _date

    reader, _ = _open(pdf)
    frames = [_Frame(p) for p in reader.pages]
    name = name or (Path(pdf).name if isinstance(pdf, (str, Path)) else "")
    root = ET.Element("xfdf", {"xmlns": NS, "xml:space": "preserve"})
    annots = ET.SubElement(root, "annots")
    for m in markups:
        if not 0 <= m.page < len(frames):
            raise MarkupError(f"The PDF has no page {m.page + 1}.")
        shared = _element(annots, m, frames[m.page])
        for n, r in enumerate(m.replies, 1):
            has = {**shared, "name": r.id or f"{m.id}-{n}", "title": r.author, "inreplyto": m.id,
                   "replyType": "reply", "flags": "hidden,print,nozoom,norotate", "state": r.state,
                   "statemodel": r.state_model or ("Review" if r.state else "")}  # fmt: skip
            if r.created:
                has |= {"date": _date(r.created), "creationdate": _date(r.created)}
            e = ET.SubElement(annots, "text", {k: _clean(v) for k, v in has.items() if v})
            if r.text:
                ET.SubElement(e, "contents").text = _clean(r.text)
    if name:
        ET.SubElement(root, "f", {"href": _clean(name)})
    ET.ElementTree(root).write(out := io.BytesIO(), encoding="utf-8", xml_declaration=True)
    return out.getvalue()


@dataclass(frozen=True, slots=True)
class XfdfChanges:
    """What an XFDF file and a PDF don't both have: the markups only in the XFDF file (``added``),
    those only in the PDF (``missing``), and those in both that differ, as the PDF has them and as
    the XFDF file does (``changed``)."""

    added: tuple[Markup, ...]
    missing: tuple[Markup, ...]
    changed: tuple[tuple[Markup, Markup], ...]


def _reply_key(r: Reply) -> tuple[str, str, str]:
    return r.author, r.text, r.state


def _differs(a: Markup, b: Markup) -> bool:
    if (a.page, a.kind, a.text, a.author, a.status) != (b.page, b.kind, b.text, b.author, b.status):
        return True
    if sorted(map(_reply_key, a.replies)) != sorted(map(_reply_key, b.replies)):
        return True
    return any(abs(p - q) > MOVED_MM for p, q in zip(a.center_mm, b.center_mm, strict=True))


def compare_xfdf(xfdf: bytes | str | Path, pdf: bytes | str | Path) -> XfdfChanges:
    """What an XFDF file has that the PDF's own comments don't, and the other way round. A markup is
    known by its id; without one, by its page, kind, author, words and place.

    Parameters
    ----------
    xfdf
        The XFDF file's bytes or path.
    pdf
        The PDF's bytes or path.

    Returns
    -------
    XfdfChanges
        The markups that are only in one, and those that differ.

    Raises
    ------
    MarkupError
        If a file can't be read, or they don't belong together.

    Examples
    --------
    >>> from ictdesign.markups import add_markup, read_markups, sample_pdf
    >>> pdf = sample_pdf()
    >>> later = add_markup(pdf, kind="note", box_mm=(200, 30, 6, 6), text="And this one?")
    >>> found = compare_xfdf(to_xfdf(read_markups(later), later), pdf)
    >>> [m.text for m in found.added], found.missing, found.changed
    (['And this one?'], (), ())
    """
    from .read import read_markups

    def key(m: Markup) -> object:
        if m.id and not _MADE_ID.match(m.id):
            return m.id
        return m.page, m.kind, m.author, m.text, *(round(v) for v in m.center_mm)

    theirs = {key(m): m for m in read_xfdf(xfdf, pdf)}
    ours = {key(m): m for m in read_markups(pdf)}
    return XfdfChanges(
        tuple(m for k, m in theirs.items() if k not in ours),
        tuple(m for k, m in ours.items() if k not in theirs),
        tuple((m, theirs[k]) for k, m in ours.items() if k in theirs and _differs(m, theirs[k])),
    )
