"""Reading the linework and text of a vector PDF page (#743, phase 3).

A civil plan exported from Civil 3D or AutoCAD as a vector PDF keeps every curb, property line
and utility as a path in the page's content stream, and, when it was plotted with layers, each
inside the optional content group of its CAD layer. ``read_linework(pdf, page)`` walks the
content stream (pypdf, through form XObjects too) and gives every subpath that is stroked or
filled as a ``Path``: its points on the page (points, y up, curves flattened), whether it is
closed, its stroke and fill colors, line width and dash, and the layer it was drawn on (the
optional content group's name, or ``""``). ``read_words`` gives the text on the page with its
place, size and angle, through pypdf's text extraction; text a CAD program wrote as linework
(SHX fonts) is not text in the PDF, and reads as paths.

A scanned page has no paths and no words: it can still be an underlay, calibrated by hand, but
nothing on it can be read. Needs ``ictdesign[markups]``.

>>> from ictdesign.underlay import synth
>>> s = synth(3)
>>> paths = read_linework(s.pdf)
>>> sorted({p.layer for p in paths if p.layer.startswith("C-")})[:4]
['C-BLDG', 'C-COMM-DUCT', 'C-COMM-STRC', 'C-NGAS']
>>> any(w.text.startswith("D-2:") for w in read_words(s.pdf))
True
"""

import itertools
import math
from dataclasses import dataclass
from typing import Any

from ..errors import ICTDesignError
from ..precision import EPS

__all__ = ["LineworkError", "Path", "Word", "read_linework", "read_words", "page_size"]

Point = tuple[float, float]
Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_CURVE_STEPS = 8  # straight pieces each Bézier curve is flattened into


@dataclass(frozen=True, slots=True)
class Path:
    """One subpath on a page: its ``points`` (page points, y up), whether it is ``closed``,
    its ``stroke`` and ``fill`` (hex colors, or ``""`` for none), its ``width_pt`` as drawn,
    its ``dash`` pattern (points, empty for a solid line) and the ``layer`` it is on (the name
    of its optional content group, or ``""``)."""

    points: tuple[Point, ...]
    closed: bool
    stroke: str
    fill: str
    width_pt: float
    dash: tuple[float, ...]
    layer: str

    @property
    def length_pt(self) -> float:
        """Its length along its points, closing segment included when closed."""
        pts = (*self.points, self.points[0]) if self.closed else self.points
        return sum(math.dist(a, b) for a, b in itertools.pairwise(pts))


@dataclass(frozen=True, slots=True)
class Word:
    """A run of text on a page: what it says, where it starts (page points, y up), its size in
    points and its angle in degrees counter-clockwise from the page's x axis."""

    text: str
    x_pt: float
    y_pt: float
    size_pt: float
    angle_deg: float


def _mul(m: Matrix, n: Matrix) -> Matrix:
    """``m`` then ``n``, as PDF concatenates matrices (m × n)."""
    a, b, c, d, e, f = m
    p, q, r, s, t, u = n
    return (a * p + b * r, a * q + b * s, c * p + d * r, c * q + d * s,
            e * p + f * r + t, e * q + f * s + u)  # fmt: skip


def _apply(m: Matrix, x: float, y: float) -> Point:
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _hex(values, space: str) -> str:
    try:
        v = [float(x) for x in values]
    except (TypeError, ValueError):
        return "#000000"
    if space == "gray" and len(v) >= 1:
        r = g = b = v[0]
    elif space == "rgb" and len(v) >= 3:
        r, g, b = v[:3]
    elif space == "cmyk" and len(v) >= 4:
        c, m, y, k = v[:4]
        r, g, b = (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    elif len(v) == 1:
        r = g = b = v[0]
    elif len(v) == 3:
        r, g, b = v
    else:
        return "#000000"
    return "#" + "".join(f"{round(max(0.0, min(1.0, x)) * 255):02x}" for x in (r, g, b))


def _bezier(p0: Point, p1: Point, p2: Point, p3: Point) -> list[Point]:
    out = []
    for i in range(1, _CURVE_STEPS + 1):
        t = i / _CURVE_STEPS
        u = 1 - t
        out.append(
            (
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
            )
        )
    return out


def _oc_name(props, tag, operand) -> str:
    """The name of the optional content group a ``/OC /name BDC`` opens, or ``""``."""
    if str(tag) != "/OC":
        return ""
    try:
        group = props[operand].get_object() if props is not None else operand.get_object()
    except (KeyError, AttributeError, TypeError):
        return ""
    name = group.get("/Name", "")
    return str(name)


class _Walker:
    """Walks one content stream, keeping the graphics state, and collects paths."""

    def __init__(self, reader):
        self.reader = reader
        self.out: list[Path] = []

    def walk(self, contents, resources, ctm: Matrix, layers: list[str]) -> None:
        from pypdf.generic import ContentStream

        if contents is None:
            return
        stream = ContentStream(contents, self.reader)
        props = resources.get("/Properties") if resources is not None else None
        props = props.get_object() if props is not None else None
        xobjects = resources.get("/XObject") if resources is not None else None
        xobjects = xobjects.get_object() if xobjects is not None else None
        state: dict[str, Any] = {"ctm": ctm, "stroke": "#000000", "fill": "#000000", "width": 1.0,
                 "dash": (), "sspace": "gray", "fspace": "gray"}  # fmt: skip
        stack: list[dict[str, Any]] = []
        marks: list[str] = []  # the layer each open marked-content section opened, or ""
        subpaths: list[tuple[list[Point], bool]] = []
        current: list[Point] = []
        closed = False
        start: Point = (0.0, 0.0)

        def layer() -> str:
            names = [*layers, *(m for m in marks if m)]
            return names[-1] if names else ""

        def finish():
            nonlocal current, closed
            if len(current) >= 2:
                subpaths.append((current, closed))
            current, closed = [], False

        def paint(stroke: bool, fill: bool):
            finish()
            m = state["ctm"]
            scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            for pts, c in subpaths:
                self.out.append(Path(tuple((round(x, 4), round(y, 4)) for x, y in pts), c,
                                     state["stroke"] if stroke else "",
                                     state["fill"] if fill else "",
                                     round(state["width"] * scale, 4),
                                     tuple(round(float(v) * scale, 4) for v in state["dash"]),
                                     layer()))  # fmt: skip
            subpaths.clear()

        for operands, raw in stream.operations:
            op = raw.decode("latin-1") if isinstance(raw, bytes) else str(raw)
            m = state["ctm"]
            if op == "q":
                stack.append(dict(state))
            elif op == "Q":
                if stack:
                    state = stack.pop()
            elif op == "cm":
                state["ctm"] = _mul(tuple(float(v) for v in operands), m)  # type: ignore[arg-type]
            elif op == "w":
                state["width"] = float(operands[0])
            elif op == "d":
                state["dash"] = tuple(operands[0]) if operands else ()
            elif op in ("RG", "rg", "G", "g", "K", "k"):
                space = {"RG": "rgb", "rg": "rgb", "G": "gray", "g": "gray", "K": "cmyk",
                         "k": "cmyk"}[op]  # fmt: skip
                key = "stroke" if op.isupper() else "fill"
                state[key] = _hex(operands, space)
            elif op in ("SC", "SCN", "sc", "scn"):
                nums = [v for v in operands if not str(v).startswith("/")]
                key = "stroke" if op.isupper() else "fill"
                if nums:
                    state[key] = _hex(nums, "")
            elif op == "m":
                finish()
                start = _apply(m, float(operands[0]), float(operands[1]))
                current = [start]
            elif op == "l":
                current.append(_apply(m, float(operands[0]), float(operands[1])))
            elif op in ("c", "v", "y") and current:
                v = [float(x) for x in operands]
                p0 = current[-1]
                if op == "c":
                    p1, p2, p3 = (_apply(m, v[0], v[1]), _apply(m, v[2], v[3]),
                                  _apply(m, v[4], v[5]))  # fmt: skip
                elif op == "v":
                    p1, p2, p3 = p0, _apply(m, v[0], v[1]), _apply(m, v[2], v[3])
                else:
                    p1, p2 = _apply(m, v[0], v[1]), _apply(m, v[2], v[3])
                    p3 = p2
                current.extend(_bezier(p0, p1, p2, p3))
            elif op == "re":
                finish()
                x, y, w, h = (float(v) for v in operands)
                current = [_apply(m, x, y), _apply(m, x + w, y), _apply(m, x + w, y + h),
                           _apply(m, x, y + h)]  # fmt: skip
                closed = True
                finish()
            elif op == "h":
                if current and math.dist(current[0], current[-1]) < EPS and len(current) > 2:
                    current.pop()
                closed = True
                finish()
            elif op in ("S", "s"):
                if op == "s":
                    closed = True
                paint(True, False)
            elif op in ("f", "F", "f*"):
                paint(False, True)
            elif op in ("B", "B*", "b", "b*"):
                if op.startswith("b"):
                    closed = True
                paint(True, True)
            elif op == "n":
                finish()
                subpaths.clear()
            elif op == "BDC":
                marks.append(_oc_name(props, operands[0], operands[1]) if len(operands) > 1
                             else "")  # fmt: skip
            elif op == "BMC":
                marks.append("")
            elif op == "EMC":
                if marks:
                    marks.pop()
            elif op == "Do" and xobjects is not None:
                try:
                    xo = xobjects[operands[0]].get_object()
                except KeyError:
                    continue
                if xo.get("/Subtype") != "/Form":
                    continue
                inner = tuple(float(v) for v in xo.get("/Matrix", IDENTITY))
                oc = xo.get("/OC")
                extra = [str(oc.get_object().get("/Name", ""))] if oc is not None else []
                self.walk(
                    xo,
                    xo.get("/Resources"),
                    _mul(inner, m),  # type: ignore[arg-type]
                    [*layers, *(x for x in marks if x), *extra],
                )


class LineworkError(ICTDesignError):
    """A file that isn't a PDF that can be read, or a page it doesn't have."""


def _page(pdf, page: int):
    import io
    from pathlib import Path as FilePath

    try:
        import pypdf
    except ImportError:
        raise LineworkError(
            "Reading a PDF needs pypdf: pip install 'ictdesign[markups]'."
        ) from None
    try:
        data = FilePath(pdf).read_bytes() if isinstance(pdf, (str, FilePath)) else bytes(pdf)
        reader = pypdf.PdfReader(io.BytesIO(data))
        pages = reader.pages
    except OSError as e:
        raise LineworkError(f"Cannot read {pdf}: {e.strerror}.") from None
    except Exception as e:  # pypdf raises several types for a broken file
        raise LineworkError(f"Not a PDF that can be read: {e}") from None
    if not 0 <= page < len(pages):
        raise LineworkError(f"The PDF has no page {page + 1}.")
    return reader, pages[page]


def page_size(pdf: Any, page: int = 0) -> tuple[float, float]:
    """A page's width and height, in points.

    Parameters
    ----------
    pdf
        The PDF: bytes or a path.
    page
        The page, from 0.

    Returns
    -------
    tuple[float, float]
        Its size.
    """
    _, p = _page(pdf, page)
    box = p.mediabox
    return (float(box.width), float(box.height))


def read_linework(pdf: Any, page: int = 0) -> list[Path]:
    """Every stroked or filled subpath on a page, in drawing order.

    Parameters
    ----------
    pdf
        The PDF: bytes or a path.
    page
        The page, from 0.

    Returns
    -------
    list[Path]
        The paths; none on a scanned page.
    """
    reader, p = _page(pdf, page)
    w = _Walker(reader)
    box = p.mediabox
    ctm = (1.0, 0.0, 0.0, 1.0, -float(box.left), -float(box.bottom))
    w.walk(p.get_contents(), p.get("/Resources"), ctm, [])
    return w.out


def read_words(pdf: Any, page: int = 0) -> list[Word]:
    """The text on a page, a run at a time, with where each starts.

    Parameters
    ----------
    pdf
        The PDF: bytes or a path.
    page
        The page, from 0.

    Returns
    -------
    list[Word]
        The words, in the order the page draws them; none where text was drawn as linework.
    """
    _, p = _page(pdf, page)
    out: list[Word] = []

    def visit(text, cm, tm, font, size):
        s = text.strip()
        if not s:
            return
        m = _mul(tuple(tm), tuple(cm))
        x, y = m[4], m[5]
        sx = math.hypot(m[0], m[1])
        angle = math.degrees(math.atan2(m[1], m[0]))
        out.append(Word(s, round(x, 3), round(y, 3), round(size * sx, 3), round(angle, 3)))

    p.extract_text(visitor_text=visit)
    return out
