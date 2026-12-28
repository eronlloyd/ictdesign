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
from collections.abc import Sequence
from datetime import UTC, datetime
from math import atan2, cos, dist, pi, sin
from pathlib import Path
from typing import Any

from ..draw.drawing import hex6
from .read import MarkupError, Reply, _Frame, _pypdf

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
    "line": ("/Line", ""),
    "arrow": ("/Line", "/LineArrow"),
    "dimension": ("/Line", "/LineDimension"),  # read back as a measurement
    "polyline": ("/PolyLine", ""),
    "polygon": ("/Polygon", ""),
    "pen": ("/Ink", ""),
    "stamp": ("/Stamp", ""),
}
_LEAST = {"line": 2, "arrow": 2, "dimension": 2, "polyline": 2, "polygon": 3, "pen": 2}  # points
_ENDS = {"arrow": ("/None", "/OpenArrow"), "dimension": ("/OpenArrow", "/OpenArrow")}

_COLORS = {
    "red": (1.0, 0.0, 0.0),
    "black": (0.0, 0.0, 0.0),
    "blue": (0.0, 0.0, 1.0),
    "green": (0.0, 0.5, 0.0),
}


def _rgb(color: str) -> tuple[float, ...]:
    """A color by its name or as ``#1257a8``, each part from 0 to 1."""
    if color.startswith("#"):
        code = hex6(color).lstrip("#")
        return tuple(round(int(code[i : i + 2], 16) / 255, 4) for i in (0, 2, 4))
    return _COLORS.get(color, (1.0, 0.0, 0.0))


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


def _head(at: tuple[float, float], away: tuple[float, float], size_pt: float) -> str:
    """An open arrowhead at a point, on a line that comes from ``away``."""
    turn = atan2(at[1] - away[1], at[0] - away[0])
    (ax, ay), (bx, by) = ((at[0] - size_pt * cos(turn + d), at[1] - size_pt * sin(turn + d))
                          for d in (pi / 7, -pi / 7))  # fmt: skip
    return f"{ax:.2f} {ay:.2f} m {at[0]:.2f} {at[1]:.2f} l {bx:.2f} {by:.2f} l S"


def _path(kind: str, points: list[tuple[float, float]], width_pt: float, filled: bool) -> str:
    """The lines of a markup that goes through points, in page coordinates."""
    (x0, y0), *rest = points
    ops = [f"{x0:.2f} {y0:.2f} m", *(f"{x:.2f} {y:.2f} l" for x, y in rest)]
    ops.append(("h /Fl gs B" if filled else "h S") if kind == "polygon" else "S")
    size = 5 + 3 * width_pt
    if kind in ("arrow", "dimension"):
        ops.append(_head(points[-1], points[-2], size))
    if kind in ("callout", "dimension"):
        ops.append(_head(points[0], points[1], size))
    return "\n".join(ops)


def _appearance(kind: str, inner, rgb, text: str, wrap: bool = False, *, width_pt: float = 1.5,
                fill=None, points: list[tuple[float, float]] | None = None) -> str:  # fmt: skip
    """The content of a markup's normal appearance, in page coordinates, so a viewer that
    draws only what a file gives (as PDFium does) shows it as Revu would."""
    r, g, b = rgb
    x0, y0, x1, y1 = inner
    stroke = f"{r} {g} {b} RG {width_pt:g} w 1 J 1 j"
    if fill and kind in ("rectangle", "ellipse", "polygon"):
        stroke += " {} {} {} rg".format(*fill)
    paint = "/Fl gs B" if fill else "S"
    if kind in _LEAST:
        assert points
        path = f"{stroke}\n{_path(kind, points, width_pt, bool(fill))}"
        if kind != "dimension" or not text:
            return path
        # Its length stands on the middle of the line,
        text = text.partition("\n")[0]
        (ax, ay), (bx, by) = points[0], points[-1]
        wide = len(text) * HELV_EM * 9 + 8
        x0, y0 = (ax + bx - wide) / 2, (ay + by) / 2 - 7
        flat = abs(bx - ax) >= abs(by - ay)
        if (abs(bx - ax) - wide if flat else abs(by - ay) - 14) < 30:  # or beside a short one
            x0, y0 = (x0, y0 + 14) if flat else (x0 + wide / 2 + 8, y0)
        inner = (x0, y0, x0 + wide, y0 + 14)
        return f"{path}\n" + _appearance("text", inner, rgb, text, width_pt=0.5)
    if kind == "cloud":
        return stroke + "\n" + _cloud_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    if kind == "rectangle":
        return f"{stroke}\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re {paint}"
    if kind == "ellipse":
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        k = 0.5523  # four Bézier quarters make a circle
        quarters = [((1, k), (k, 1), (0, 1)), ((-k, 1), (-1, k), (-1, 0)),
                    ((-1, -k), (-k, -1), (0, -1)), ((k, -1), (1, -k), (1, 0))]  # fmt: skip
        ops = [f"{cx + rx:.2f} {cy:.2f} m"]
        for q in quarters:
            ops.append(" ".join(f"{cx + u * rx:.2f} {cy + v * ry:.2f}" for u, v in q) + " c")
        return stroke + "\n" + "\n".join(ops) + (f" h {paint}" if fill else " S")
    if kind == "highlight":
        return f"/Hl gs 1 1 0 rg\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re f"
    if kind == "note":
        return (f"1 0.9 0.3 rg {r} {g} {b} RG 0.75 w\n"
                f"{x0:.2f} {y1 - 14:.2f} 14 14 re B")  # fmt: skip

    def esc(v: str) -> str:
        v = v.encode("cp1252", "replace").decode("latin-1")
        return v.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    if kind == "stamp":  # one line, as large as fits
        size = min((y1 - y0) * 0.6, (x1 - x0 - 8) / max(len(text) * 0.62, 1))
        x, y = (x0 + x1 - len(text) * 0.62 * size) / 2, (y0 + y1) / 2 - 0.36 * size
        return (f"{stroke}\n{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re S\n"
                f"BT /Helv {size:.2f} Tf {r} {g} {b} rg {x:.2f} {y:.2f} Td "
                f"({esc(text)}) Tj ET")  # fmt: skip
    leader = f"{stroke}\n{_path(kind, points, width_pt, False)}\n" if points else ""
    lines = _wrap(text, x1 - x0 - 6) if wrap else text.split("\n")
    lines = lines if wrap else lines[: max(1, int((y1 - y0 - 2) / 11))]  # those with room
    body = " ".join(f"({esc(t)}) Tj 0 -11 Td" for t in lines)
    return leader + (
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


def _measure(m_per_pt: float, scale: float) -> Any:
    """The scale a measurement carries (ISO 32000-2, 12.9): meters for each point of the page."""
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    def steps(unit: str, factor: float) -> ArrayObject:
        return ArrayObject([DictionaryObject({
            NameObject("/Type"): NameObject("/NumberFormat"),
            NameObject("/U"): TextStringObject(unit),
            NameObject("/C"): FloatObject(f"{factor:.9f}"),
            NameObject("/D"): NumberObject(100)})])  # fmt: skip

    return DictionaryObject({
        NameObject("/Type"): NameObject("/Measure"), NameObject("/Subtype"): NameObject("/RL"),
        NameObject("/R"): TextStringObject(f"1:{scale:g}"), NameObject("/X"): steps("m", m_per_pt),
        NameObject("/D"): steps("m", 1), NameObject("/A"): steps("m\u00b2", 1)})  # fmt: skip


def add_markup(pdf: bytes | str | Path, page: int = 0, *, kind: str = "cloud",
               box_mm: tuple[float, float, float, float] | None = None, text: str = "",
               author: str = "", subject: str = "", status: str = "", status_by: str = "",
               color: str = "red", columns: tuple[str, ...] = (), id: str = "",
               created: datetime | None = None, wrap: bool = False,
               points_mm: Sequence[tuple[float, float]] = (), weight: float = 1.0,
               fill: str = "", opacity: float = 0.25, replies: Sequence[Reply] = (),
               scale: float = 0.0) -> bytes:  # fmt: skip
    """The PDF with one markup added on ``page`` (from 0), over ``box_mm`` (x, y, width, height
    on the sheet as shown, mm, y down), of ``kind`` (one of ``KINDS``), saying ``text``, in
    ``color``. A line, arrow, dimension, polyline, polygon or pen goes through ``points_mm``
    instead, and a callout's first point is what its leader points at. A ``status`` (``Accepted``,
    ``Rejected``, ``Completed``…) adds a reply by ``status_by`` (default: the author) that sets
    it. ``id`` is the markup's ``NM``; without one it is made from its page, place and text, so
    the same call gives the same file.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    page
        The page, from 0.
    kind
        The markup's kind, one of ``KINDS``.
    box_mm
        (x, y, width, height) on the sheet, in mm, y down. For a kind that goes through
        ``points_mm``, left out.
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
        ``red``, ``blue``, ``green`` or ``black``, or a color as ``#1257a8``.
    columns
        Custom column values.
    id
        The markup's ``NM``; made from its page, place and text by default.
    created
        Its creation time.
    wrap
        For a text box, whether its appearance breaks the text into lines that fit the box
        (a viewer that redraws the box wraps it anyway).
    points_mm
        The points it goes through, on the sheet in mm, y down: from the tail of an arrow to its
        head. For a callout, the point its leader is on.
    weight
        How many times as heavy as usual its lines are.
    fill
        The fill of a rectangle, ellipse or polygon, as a color; none by default.
    opacity
        The opacity of the fill, from 0 to 1.
    replies
        The replies to it, in order. One with a ``state`` sets the review status.
    scale
        For a dimension, how many times larger the real thing is than on the sheet: 50 on a sheet
        at 1:50. The dimension then carries its scale, as a viewer's own measurement does, and
        says its length in meters when it has no ``text``.

    Returns
    -------
    bytes
        The PDF with the markup.

    Raises
    ------
    MarkupError
        If the kind isn't one of ``KINDS``, the page isn't in the file, the box is empty, there
        are too few points, or ``scale`` is negative or given for another kind.

    Examples
    --------
    >>> from ictdesign.markups import read_markups
    >>> pdf = add_markup(sample_pdf(marked=False), kind="arrow", points_mm=[(60, 55), (90, 55)],
    ...                  text="Move it here", color="#1257a8")
    >>> [(m.kind, m.text, m.color) for m in read_markups(pdf)]
    [('arrow', 'Move it here', '#1257a8')]
    """
    pypdf = _pypdf()
    data = Path(pdf).read_bytes() if isinstance(pdf, (str, Path)) else bytes(pdf)
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    add_to(writer, page, kind=kind, box_mm=box_mm, text=text, author=author, subject=subject,
           status=status, status_by=status_by, color=color, columns=columns, id=id,
           created=created, wrap=wrap, points_mm=points_mm, weight=weight, fill=fill,
           opacity=opacity, replies=replies, scale=scale)  # fmt: skip
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def add_to(writer: Any, page: int = 0, *, kind: str = "cloud",
           box_mm: tuple[float, float, float, float] | None = None, text: str = "",
           author: str = "", subject: str = "", status: str = "", status_by: str = "",
           color: str = "red", columns: tuple[str, ...] = (), id: str = "",
           created: datetime | None = None, wrap: bool = False,
           points_mm: Sequence[tuple[float, float]] = (), weight: float = 1.0, fill: str = "",
           opacity: float = 0.25, replies: Sequence[Reply] = (), scale: float = 0.0
           ) -> None:  # fmt: skip
    """`add_markup` on a page of an open ``pypdf.PdfWriter``, for a file that gets many."""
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
    if len(points_mm) < (least := _LEAST.get(kind, 0)):
        raise MarkupError(f"A {kind} needs {least} points or more, not {len(points_mm)}.")
    if kind in _LEAST:  # a flat line has a box with no height
        xs_mm, ys_mm = zip(*points_mm, strict=True)
        box_mm = (min(xs_mm), min(ys_mm), max(xs_mm) - min(xs_mm), max(ys_mm) - min(ys_mm))
    elif box_mm is None or box_mm[2] <= 0 or box_mm[3] <= 0:
        raise MarkupError(f"A markup needs a box with width and height, not {box_mm}.")
    if scale < 0 or (scale and kind != "dimension"):
        raise MarkupError(f"Only a dimension takes a scale, above 0, not a {kind} of {scale:g}.")
    if scale and not text:
        text = f"{dist(points_mm[0], points_mm[-1]) * scale / 1000:.2f} m"
    x, y, w, h = box_mm
    if not 0 <= page < len(writer.pages):
        raise MarkupError(f"The PDF has no page {page + 1}.")
    target = writer.pages[page]
    frame = _Frame(target)
    corners = [frame.unpoint(cx, cy) for cx, cy in ((x, y), (x + w, y), (x + w, y + h),
                                                      (x, y + h))]  # fmt: skip
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    rect = ArrayObject(FloatObject(round(v, 3)) for v in (min(xs), min(ys), max(xs), max(ys)))
    when = _date(created or datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    rgb, width_pt = _rgb(color), 1.5 * weight
    inside = _rgb(fill) if fill else None
    through = [frame.unpoint(*p) for p in points_mm] if kind in (*_LEAST, "callout") else []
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

    def flat(points) -> ArrayObject:
        return ArrayObject(FloatObject(round(v, 3)) for p in points for v in p)

    if weight != 1.0:
        a[NameObject("/BS")] = DictionaryObject({NameObject("/W"): FloatObject(width_pt)})
    if inside and kind in ("rectangle", "ellipse", "polygon"):
        a[NameObject("/IC")] = ArrayObject(FloatObject(c) for c in inside)
        a[NameObject("/FillOpacity")] = FloatObject(opacity)  # as Revu names it
    if subtype == "/Line":
        a[NameObject("/L")] = flat((through[0], through[-1]))
        ends = _ENDS.get(kind)
        if ends:
            a[NameObject("/LE")] = ArrayObject(NameObject(e) for e in ends)
        if scale:
            a[NameObject("/Measure")] = _measure(frame.k * scale / 1000, scale)
    elif kind in ("polyline", "polygon"):
        a[NameObject("/Vertices")] = flat(through)
    elif kind == "pen":
        a[NameObject("/InkList")] = ArrayObject([flat(through)])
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
    if kind == "callout" and through:  # its leader, from the point to the nearest side
        tip = through[0]
        near = (min(max(tip[0], min(xs)), max(xs)), min(max(tip[1], min(ys)), max(ys)))
        through = [tip, near] if near != tip else []
        if through:
            a[NameObject("/CL")] = flat(through)
            a[NameObject("/LE")] = NameObject("/OpenArrow")
    pad = 8.0 if kind == "cloud" else 0.0 if kind == "highlight" else 1.0
    if kind in _LEAST or through:
        pad = 5 + 4 * width_pt  # room for an arrowhead
    pads = [pad] * 4
    if kind == "callout" and through:  # the box is the text's, in a Rect with room for the leader
        (tx, ty), _ = through
        pads = [pad + max(min(xs) - tx, 0), pad + max(min(ys) - ty, 0),
                pad + max(tx - max(xs), 0), pad + max(ty - max(ys), 0)]  # fmt: skip
    if kind == "dimension":  # and for its length
        pads = [max(pad, len(text.partition("\n")[0]) * HELV_EM * 9 + 18), pad + 16] * 2
    outer = (min(xs) - pads[0], min(ys) - pads[1], max(xs) + pads[2], max(ys) + pads[3])
    rect = ArrayObject(FloatObject(round(v, 3)) for v in outer)
    a[NameObject("/Rect")] = rect
    if subtype in ("/Square", "/Circle", "/FreeText", "/Polygon"):
        a[NameObject("/RD")] = ArrayObject(FloatObject(round(v, 3)) for v in pads)
    helv = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })  # fmt: skip
    form = StreamObject()
    inner = (min(xs), min(ys), max(xs), max(ys))
    bbox = rect
    if frame.rot and kind in ("callout", "text", "stamp") and not through:
        # Lettering stands upright on a page the viewer turns: drawn as it is read, then turned
        # back by the form's matrix, which the viewer fits to the markup's Rect.
        across, up = inner[2] - inner[0], inner[3] - inner[1]
        if frame.rot in (90, 270):
            across, up = up, across
        outer, inner = (-pad, -pad, across + pad, up + pad), (0.0, 0.0, across, up)
        bbox = ArrayObject(FloatObject(round(v, 3)) for v in outer)
        c, d = {90: (0, 1), 180: (-1, 0), 270: (0, -1)}[frame.rot]
        form[NameObject("/Matrix")] = ArrayObject(NumberObject(v) for v in (c, d, -d, c, 0, 0))
    form.set_data(
        _appearance(
            kind, inner, rgb, text, wrap, width_pt=width_pt, fill=inside, points=through
        ).encode("latin-1")
    )
    form.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): bbox,
        NameObject("/Resources"): DictionaryObject({NameObject("/Font"): DictionaryObject({
            NameObject("/Helv"): helv})}),
    })  # fmt: skip
    if inside:
        resources = form["/Resources"]
        assert isinstance(resources, DictionaryObject)
        resources[NameObject("/ExtGState")] = DictionaryObject({
            NameObject("/Fl"): DictionaryObject({
                NameObject("/Type"): NameObject("/ExtGState"),
                NameObject("/ca"): FloatObject(opacity),
            })})  # fmt: skip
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
    answers = [(r.id or f"{nm}-{n}", r.author, r.text or r.state, r.state, r.created)
               for n, r in enumerate(replies, 1)]  # fmt: skip
    if status:
        answers.append((nm + "-S", status_by or author, status, status, None))
    for name, by, said, state, at in answers:
        then = _date(at) if at else when
        reply = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Text"),
            NameObject("/Rect"): rect, NameObject("/IRT"): ref, NameObject("/RT"): NameObject("/R"),
            NameObject("/T"): s(by), NameObject("/Contents"): s(said),
        })  # fmt: skip
        if state:
            reply |= {NameObject("/State"): s(state), NameObject("/StateModel"): s("Review")}
        reply |= {
            NameObject("/NM"): s(name), NameObject("/M"): s(then),
            NameObject("/CreationDate"): s(then), NameObject("/F"): NumberObject(30),
            NameObject("/P"): target.indirect_reference,
        }  # fmt: skip
        annots.append(writer._add_object(reply))
    target[NameObject("/Annots")] = annots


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
