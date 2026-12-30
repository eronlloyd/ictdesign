"""Tie a markup to what it is about: its sheet, the view it falls in, the point in that view's
plan, and the parts it covers, points at or names (#444 phase 2).

``read_part_map`` reads the part map a PDF carries (``draw.partmap``), written by
``draw.pdf.pdf_pages(part_map=...)`` and ``SheetSet.pdf``: from the embedded file
``ictdesign-parts.json``, or, when a viewer dropped that, from the pages' ``PieceInfo``.
``locate`` ranks the parts for one markup:

- **covered**: how much of the part's box the markup's box covers (a cloud round a rack: 1);
- **pointed at**: an arrow's or callout's end point inside the part's box (0.9);
- **named**: the markup's text names the part's id, or its last piece (``"A01"`` for
  ``rack-A01``) (0.8).

A part's score is the highest of the three. Needs ``ictdesign[markups]``.

>>> from ictdesign.markups import locate, read_markups, read_part_map, sample_pdf
>>> pdf = sample_pdf()
>>> spot = locate(read_markups(pdf)[0], read_part_map(pdf))
>>> spot.sheet, spot.parts[0]
('T-101', ('rack-A01', 1.0))
"""

import io
import re
from dataclasses import dataclass
from pathlib import Path

from ..draw.partmap import FILE_NAME, PIECE, Page, PartMap, PartMapError, View
from .read import Markup, MarkupError, _pypdf

__all__ = ["Located", "locate", "read_part_map"]

_COVERED_MIN = 0.05  # less of a part covered than this, and the markup isn't about it by its box
_POINTED = 0.9
_NAMED = 0.8


@dataclass(frozen=True, slots=True)
class Located:
    """Where a markup is and what it is about: its ``sheet``, the ``view`` it falls in (or
    None), the point it marks in that view's drawing (``at``, in the drawing's units, or None),
    and the parts it concerns as ``(id, score)``, best first."""

    markup: Markup
    sheet: str = ""
    view: View | None = None
    at: tuple[float, float] | None = None
    parts: tuple[tuple[str, float], ...] = ()

    @property
    def part(self) -> str:
        """The part it is most likely about, or ``""``."""
        return self.parts[0][0] if self.parts else ""


def _source(source) -> bytes:
    if isinstance(source, (str, Path)):
        try:
            return Path(source).read_bytes()
        except OSError as e:
            raise MarkupError(f"Can't read {source}: {e.strerror}.") from e
    return bytes(source)


def read_part_map(source: bytes | str | Path) -> PartMap | None:
    """The part map a PDF carries, or None when it carries none: the embedded file, else each
    page's ``PieceInfo`` entries put together.

    Parameters
    ----------
    source
        The PDF's bytes or path.

    Returns
    -------
    PartMap | None
        The map.
    """
    pypdf = _pypdf()
    reader = pypdf.PdfReader(io.BytesIO(_source(source)))
    try:
        files = reader.attachments
    except Exception:
        files = {}
    if files.get(FILE_NAME):
        try:
            return PartMap.from_json(files[FILE_NAME][-1])
        except (PartMapError, ValueError, KeyError):
            pass
    pages: list[Page] = []
    producer = ""
    for i, page in enumerate(reader.pages):
        info = page.get("/PieceInfo")
        info = info.get_object() if info is not None else None
        entry = info.get("/" + PIECE) if info is not None else None
        if entry is None:
            continue
        data = entry.get_object().get("/Private")
        if data is None:
            continue
        data = data.get_object()
        text = data.get_data() if hasattr(data, "get_data") else str(data).encode("utf-8")
        try:
            one = PartMap.from_json(text)
        except (PartMapError, ValueError, KeyError):
            continue
        producer = producer or one.producer
        pages += [Page(i, p.sheet, p.size_mm, p.views, p.parts) for p in one.pages]
    return PartMap(tuple(pages), producer or "ictdesign.dev") if pages else None


def _overlap(a, b) -> float:
    """How much of box ``b`` box ``a`` covers, 0 to 1."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    if w <= 0 or h <= 0:
        return 0.0
    area = bw * bh
    return min(1.0, (w * h) / area) if area > 0 else 1.0


def _inside(p, box) -> bool:
    x, y, w, h = box
    return x <= p[0] <= x + w and y <= p[1] <= y + h


def _names(text: str, part_id: str) -> bool:
    if not text:
        return False
    names = {part_id}
    last = re.split(r"[-:/]", part_id)[-1]
    if len(last) >= 2 and any(ch.isdigit() for ch in last):
        names.add(last)
    return any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text, re.I) for n in names)


def _tips(markup: Markup) -> tuple[tuple[float, float], ...]:
    """The points an arrow or a callout's leader points at, on the sheet in mm.

    A callout's leader (``CL``) starts at what it points to and ends at its text box, so its
    tip is the first point, and so are those of its other leaders. A line's arrowheads are
    where its line endings (``LE``, start then end) aren't ``None``; with none recorded, the
    last point, as ``add_markup`` draws arrows.

    Parameters
    ----------
    markup
        The markup.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The tips; empty for any other kind, or a markup with no points.
    """
    pts = markup.points_mm
    if not pts or markup.kind not in ("arrow", "callout"):
        return ()
    if markup.kind == "callout":
        return (pts[0], *(q[0] for q in markup.leaders_mm))
    ends = str(dict(markup.raw).get("LE", ""))
    names = [e.strip(" '[]/") for e in ends.split(",")] if ends else []
    if len(names) == 2 and len(pts) >= 2:
        out = tuple(p for p, e in zip((pts[0], pts[-1]), names, strict=True)
                    if e and e != "None")  # fmt: skip
        if out:
            return out
    return (pts[-1],)


def _turned(box_pt, w_pt: float, h_pt: float, rot: int) -> tuple[float, float, float, float]:
    """``box_pt`` (x0, y0, x1, y1 in page points, y up) as a viewer turned by ``rot`` shows
    it, in points from the top left: what ``read._Frame.box`` gives, before mm."""
    pts = []
    for x in (box_pt[0], box_pt[2]):
        for y in (box_pt[1], box_pt[3]):
            u, v = x, y
            if rot == 90:
                u, v = v, w_pt - u
            elif rot == 180:
                u, v = w_pt - u, h_pt - v
            elif rot == 270:
                u, v = h_pt - v, u
            pts.append((u, (w_pt if rot in (90, 270) else h_pt) - v))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _upright(markup: Markup, page: Page) -> Markup:
    """The markup in the drawing's own frame. A page turned in a viewer (``/Rotate``, as Revu
    sets when a sheet is rotated) shows markups turned, while the part map stays as drawn; the
    turn is the one that maps the markup's page points onto its box as shown."""
    from dataclasses import replace

    from .read import PT_TO_MM

    w_mm, h_mm = page.size_mm
    if not (w_mm and h_mm) or len(markup.box_pt) != 4:
        return markup
    w_pt, h_pt = w_mm / PT_TO_MM, h_mm / PT_TO_MM
    shown = tuple(v / PT_TO_MM for v in markup.box_mm)
    for rot in (90, 180, 270):
        if all(abs(a - b) < 1.0 for a, b in zip(_turned(markup.box_pt, w_pt, h_pt, rot), shown,
                                                strict=True)):  # fmt: skip
            break
    else:
        return markup  # upright already, or a turn we can't tell

    def back(x_mm: float, y_mm: float) -> tuple[float, float]:
        u, v = x_mm / PT_TO_MM, (w_pt if rot in (90, 270) else h_pt) - y_mm / PT_TO_MM
        if rot == 90:
            u, v = w_pt - v, u
        elif rot == 180:
            u, v = w_pt - u, h_pt - v
        else:
            u, v = v, h_pt - u
        return u * PT_TO_MM, (h_pt - v) * PT_TO_MM

    x0, y0, x1, y1 = markup.box_pt
    box = (x0 * PT_TO_MM, (h_pt - y1) * PT_TO_MM, (x1 - x0) * PT_TO_MM, (y1 - y0) * PT_TO_MM)
    return replace(markup, box_mm=box, points_mm=tuple(back(*q) for q in markup.points_mm),
                   leaders_mm=tuple(tuple(back(*q) for q in one)
                                    for one in markup.leaders_mm))  # fmt: skip


def locate(markup: Markup, part_map: PartMap | None) -> Located:
    """Where ``markup`` is and which parts it is about, by the part map of its PDF.

    Parameters
    ----------
    markup
        The markup.
    part_map
        The PDF's part map (``read_part_map``); without one only the sheet is known.

    Returns
    -------
    Located
        Its sheet, view, point in the view's drawing and parts, best first.
    """
    page = part_map.page(markup.page) if part_map is not None else None
    if page is None:
        return Located(markup, markup.sheet)
    shown, markup = markup, _upright(markup, page)  # a page turned in a viewer
    cx, cy = markup.center_mm
    view = page.view_at(cx, cy)
    at = view.to_model(cx, cy) if view is not None and view.transform[0] else None
    ends = _tips(markup)
    scored = []
    for part in page.parts:
        covered = _overlap(markup.box_mm, part.box_mm)
        score = covered if covered >= _COVERED_MIN else 0.0
        if any(_inside(p, part.box_mm) for p in ends):
            score = max(score, _POINTED)
        if _names(markup.text, part.id):
            score = max(score, _NAMED)
        if score > 0:
            scored.append((part.id, round(score, 3)))
    scored.sort(key=lambda s: (-s[1], s[0]))
    return Located(shown, page.sheet or markup.sheet, view, at, tuple(scored))
