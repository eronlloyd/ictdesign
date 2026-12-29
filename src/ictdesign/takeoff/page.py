"""A PDF page as bare linework and words: what is left of a drawing when nothing says what any
line belongs to (#717).

``read_sheet(pdf, page)`` gives a page the way it is read, turned upright when the PDF carries
a ``/Rotate``, in millimeters from its top left, y down (as ``markups.Markup.box_mm`` and the
part map measure). Every straight piece is a ``Segment`` with its line weight and color; curves
come as short pieces; words keep their place, size and angle. It reads no layer, name or id.

``strip(pdf)`` makes such a file from one of our own: markups flattened, and the part map,
attachments, layers, document structure and metadata taken out, so a test can compare what is
found on the bare page with what the original says.

Needs ``ictdesign[markups]``.

>>> from ictdesign.takeoff import revit_sheet
>>> page = read_sheet(revit_sheet(3, rotate=90).pdf)
>>> [round(v, 1) for v in page.size_mm]
[914.4, 609.6]
>>> next((round(w.x_mm), round(w.y_mm)) for w in page.words if w.text == "T-401")
(848, 505)
"""

import io
import itertools
import math
from dataclasses import dataclass
from pathlib import Path

from ..draw.text import text_width
from ..underlay.linework import page_size, read_linework, read_words

__all__ = ["Label", "Segment", "Sheet", "read_sheet", "strip"]

Point = tuple[float, float]
Box = tuple[float, float, float, float]
PT_MM = 25.4 / 72


@dataclass(frozen=True, slots=True)
class Segment:
    """A straight stroked piece: its ends (mm on the sheet, y down), line weight and color."""

    a: Point
    b: Point
    width_mm: float
    color: str

    @property
    def length_mm(self) -> float:
        """Its length on paper."""
        return math.dist(self.a, self.b)

    @property
    def style(self) -> tuple[float, str]:
        """Its look: line weight to a hundredth of a mm, and color."""
        return (round(self.width_mm, 2), self.color)


@dataclass(frozen=True, slots=True)
class Label:
    """A word or run of words: its text, where its baseline starts (mm on the sheet, y down),
    its size and its angle, counter-clockwise."""

    text: str
    x_mm: float
    y_mm: float
    size_mm: float
    angle_deg: float

    @property
    def center_mm(self) -> Point:
        """About the middle of it: its width is measured in the library's own font, since the
        page's may not be known."""
        w, h = text_width(self.text, self.size_mm) / 2, self.size_mm * 0.36
        c, s = math.cos(math.radians(self.angle_deg)), math.sin(math.radians(self.angle_deg))
        return self.x_mm + w * c - h * s, self.y_mm - w * s - h * c


@dataclass(frozen=True, slots=True)
class Sheet:
    """A page read upright: its size (mm), its segments, its filled shapes without an outline,
    its words, and the triangles and quads filled in a color (``solids``), as a CAD program plots
    a solid wall."""

    size_mm: tuple[float, float]
    segments: tuple[Segment, ...]
    fills: tuple[tuple[Point, ...], ...]
    words: tuple[Label, ...]
    solids: tuple[tuple[Point, ...], ...] = ()


def _rotation(pdf, page: int) -> int:
    import pypdf

    source = io.BytesIO(pdf) if isinstance(pdf, bytes) else str(pdf)
    return int(pypdf.PdfReader(source).pages[page].rotation) % 360


def read_sheet(pdf: bytes | str | Path, page: int = 0) -> Sheet:
    """A page's linework and words, upright, in mm.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    page
        The page, from 0.

    Returns
    -------
    Sheet
        The page; empty of segments when it is a scan.

    Raises
    ------
    LineworkError
        If the file can't be read or has no such page.
    """
    paths = read_linework(pdf, page)
    w, h = page_size(pdf, page)
    turn = _rotation(pdf, page)
    size = (h, w) if turn in (90, 270) else (w, h)

    def up(p: Point) -> Point:
        x, y = p
        x, y = {0: (x, h - y), 90: (y, x), 180: (w - x, y), 270: (h - y, w - x)}[turn]
        return x * PT_MM, y * PT_MM

    segments, fills, solids = [], [], []
    for path in paths:
        pts = [up(p) for p in path.points]
        if path.fill not in ("", "#ffffff") and 3 <= len(set(pts)) <= 4:
            solids.append(tuple(pts))
        if path.fill and not path.stroke:
            fills.append(tuple(pts))
            continue
        ring = [*pts, pts[0]] if path.closed else pts
        segments += [Segment(a, b, path.width_pt * PT_MM, path.stroke)
                     for a, b in itertools.pairwise(ring) if a != b]  # fmt: skip
    words = []
    for t in read_words(pdf, page):
        x, y = up((t.x_pt, t.y_pt))
        words.append(Label(t.text, x, y, t.size_pt * PT_MM,
                           (t.angle_deg - turn + 180) % 360 - 180))  # fmt: skip
    return Sheet((size[0] * PT_MM, size[1] * PT_MM), tuple(segments), tuple(fills),
                 tuple(words), tuple(solids))  # fmt: skip


_CATALOG = ("/OCProperties", "/StructTreeRoot", "/MarkInfo", "/Metadata", "/AF", "/Outlines",
            "/PieceInfo", "/PageLabels", "/Names")  # fmt: skip
_PAGE = ("/PieceInfo", "/StructParents", "/Metadata", "/AF", "/VP", "/Annots", "/Group")


def strip(pdf: bytes | str | Path) -> bytes:
    """The PDF as another firm might send it: markups burned in, and everything that says what
    the lines are removed (part map and other attachments, layers, marked content, structure,
    viewports, links, outline and metadata). What is drawn does not change, except that layers
    that were switched off show.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.

    Returns
    -------
    bytes
        The bare PDF.
    """
    import pypdf
    from pypdf.generic import ContentStream, NameObject

    from ..markups.flat import flatten

    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(flatten(pdf))))
    root = writer.root_object
    for key in _CATALOG:
        if key in root:
            del root[key]
    writer.metadata = None
    for page in writer.pages:
        for key in _PAGE:
            if key in page:
                del page[key]
        contents = page.get_contents()
        if contents is None:
            continue
        stream = ContentStream(contents, writer)
        stream.operations = [(args, op) for args, op in stream.operations
                             if op not in (b"BDC", b"BMC", b"EMC", b"DP", b"MP")]  # fmt: skip
        page.replace_contents(stream)
        resources = page.get("/Resources")
        resources = resources.get_object() if resources is not None else {}
        if "/Properties" in resources:
            del resources[NameObject("/Properties")]
    out = io.BytesIO()
    writer.write(out)
    # Read back and copied, so nothing that lost its last reference stays in the file.
    copy = pypdf.PdfWriter(clone_from=pypdf.PdfReader(out))
    copy.metadata = None
    clean = io.BytesIO()
    copy.write(clean)
    return clean.getvalue()
