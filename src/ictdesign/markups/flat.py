"""Finding markups that were flattened: burned into the page, as Revu's *Flatten* does, or
printed and scanned. They are no longer annotations, so ``read_markups`` can't see them; what
is left is lines, shapes and text in the page itself, without author, dates or status.

``find_flattened`` finds them two ways, and gives each region as a ``Markup`` of kind
``flattened`` (its ``raw`` says how it was found), so the punch list and report take them as
they take any other:

* **Against a clean copy** (``clean=``): the same set before it was marked up, such as the
  PDF ictdesign wrote, which it writes the same every time. Each page is rendered from both
  files and compared; what differs is markup. This finds markups in any color.
* **By color** (no ``clean``): reviewers mark up in color on drawings that are black and gray.
  Saturated color on the page is taken as markup, and so is a filled patch of highlighter
  yellow, however pale. A sheet drawn in color of its own needs the
  clean copy.

Either way the pixels found are grouped into regions (pieces within ``gap_mm`` of each other
are one markup), and the text in each region is read from the page: with a clean copy, the
text that isn't in it; by color, the text set in color. Both work on a scan rendered into a
PDF too, though a scan's text is only read where the file has a text layer.

>>> from ictdesign.markups import find_flattened, flatten, sample_pdf
>>> [m] = find_flattened(flatten(sample_pdf()))
>>> m.kind, m.sheet, [round(v) for v in m.box_mm]
('flattened', 'T-101', [28, 38, 64, 35])
>>> [m] = find_flattened(flatten(sample_pdf()), clean=sample_pdf(marked=False))
>>> m.raw
(('found', 'against the clean copy'),)
"""

import colorsys
import io
from collections import deque
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .read import Markup, MarkupError, _Frame, _numbers, _open, _pdfium, _pypdf

__all__ = ["find_flattened", "flatten"]

# What a highlighter leaves on white paper, found by its color
_HIGHLIGHT_HUE_DEG = (50, 70)  # yellow
_HIGHLIGHT_SATURATION = 0.3  # a room tinted for its use on a plan is paler
_HIGHLIGHT_FILLED = 0.6  # of its box: the drawing under it takes some away


def _matrix_mul(a, b):
    """``a`` then ``b``, PDF matrices as (a, b, c, d, e, f)."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])  # fmt: skip


def _apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def flatten(pdf: bytes | str | Path) -> bytes:
    """The PDF with every markup burned into its page, as Revu's *Flatten* (without markup
    recovery) leaves it: each markup's appearance drawn into the page content, and the
    annotations, replies with them, removed. Links and form fields stay. Markups with no
    appearance of their own leave nothing. For tests, and for the flattened copies of the
    synthetic sets planned in #444.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.

    Returns
    -------
    bytes
        The flattened PDF.
    """
    pypdf = _pypdf()
    from pypdf.generic import ArrayObject, ContentStream, DictionaryObject, NameObject

    from .read import _NOT_MARKUPS

    _, data = _open(pdf)
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    for page in writer.pages:
        annots = page.get("/Annots")
        if annots is None:
            continue
        kept, ops = ArrayObject(), []
        resources = page.get("/Resources")
        resources = resources.get_object() if resources is not None else DictionaryObject()
        xobjects = resources.get("/XObject")
        xobjects = xobjects.get_object() if xobjects is not None else DictionaryObject()
        for n, ref in enumerate(annots.get_object()):
            a = ref.get_object()
            if a.get("/Subtype") in _NOT_MARKUPS and a.get("/Subtype") != "/Popup":
                kept.append(ref)
                continue
            if a.get("/IRT") is not None or a.get("/Subtype") == "/Popup":
                continue
            ap = a.get("/AP")
            form = ap.get_object().get("/N") if ap is not None else None
            if form is None or "/BBox" not in form.get_object():
                continue
            f = form.get_object()
            matrix = tuple(_numbers(f.get("/Matrix"))) or (1, 0, 0, 1, 0, 0)
            bx0, by0, bx1, by1 = _numbers(f["/BBox"])
            pts = [_apply(matrix, x, y) for x in (bx0, bx1) for y in (by0, by1)]
            tx0, ty0 = min(p[0] for p in pts), min(p[1] for p in pts)
            tx1, ty1 = max(p[0] for p in pts), max(p[1] for p in pts)
            rx0, ry0, rx1, ry1 = _numbers(a["/Rect"])
            sx = (rx1 - rx0) / (tx1 - tx0) if tx1 > tx0 else 1.0
            sy = (ry1 - ry0) / (ty1 - ty0) if ty1 > ty0 else 1.0
            fit = (sx, 0, 0, sy, rx0 - tx0 * sx, ry0 - ty0 * sy)
            name = f"/Flat{n}"
            xobjects[NameObject(name)] = form if hasattr(form, "idnum") else writer._add_object(f)
            cm = " ".join(f"{v:.4f}" for v in fit)  # the form applies its own Matrix in Do
            ops.append(f"q {cm} cm {name} Do Q")
        if ops:
            resources[NameObject("/XObject")] = xobjects
            page[NameObject("/Resources")] = resources
            content = page.get_contents()
            extra = ("\nQ\n" + "\n".join(ops) + "\n").encode()
            data_ = b"q\n" + (content.get_data() if content is not None else b"") + extra
            stream = ContentStream(None, writer)
            stream.set_data(data_)
            page.replace_contents(stream)
        if kept:
            page[NameObject("/Annots")] = kept
        else:
            del page["/Annots"]
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _mask(image, clean_image, *, threshold: int, saturation: float):
    """A 1-bit image of the pixels that are markup: different from the clean copy, or, with
    no clean copy, saturated color."""
    from PIL import ImageChops

    if clean_image is not None:
        diff = ImageChops.difference(image.convert("RGB"), clean_image.convert("RGB"))
        r, g, b = diff.split()  # the largest channel: a pale yellow highlight differs in blue
        most = ImageChops.lighter(ImageChops.lighter(r, g), b)
        return most.point(lambda v: 255 if v > threshold else 0).convert("1")
    hsv = image.convert("RGB").convert("HSV")
    _, s, v = hsv.split()
    s_mask = s.point(lambda x: 255 if x >= saturation * 255 else 0)
    v_mask = v.point(lambda x: 255 if x >= 60 else 0)
    return ImageChops.multiply(s_mask, v_mask).convert("1")


def _highlighted(image, cell_px: int):
    """A 1-bit image of the patches of pale yellow, as a see-through highlighter leaves: filled
    ones only, so that a thin yellow line or a smudge in a scan isn't one."""
    from PIL import Image, ImageChops

    h, s, v = image.convert("RGB").convert("HSV").split()
    low, high = (round(d / 360 * 255) for d in _HIGHLIGHT_HUE_DEG)
    pale = ImageChops.multiply(
        h.point(lambda x: 255 if low <= x <= high else 0),
        ImageChops.multiply(s.point(lambda x: 255 if x >= _HIGHLIGHT_SATURATION * 255 else 0),
                            v.point(lambda x: 255 if x >= 230 else 0)))  # fmt: skip
    out = Image.new("L", image.size, 0)
    for box in _regions(pale.convert("1"), cell_px, 1):
        patch = pale.crop(box)
        if min(patch.size) >= 2 * cell_px and (
            patch.histogram()[255] >= _HIGHLIGHT_FILLED * patch.width * patch.height
        ):
            out.paste(patch, box[:2])
    return out.convert("1")


def _regions(mask: Any, cell_px: int, gap_cells: int) -> list[tuple[int, int, int, int]]:
    """Boxes (x0, y0, x1, y1, in pixels) of the ``_groups`` of set pixels."""
    boxes = (_box_px(mask, cells, cell_px) for cells in _groups(mask, cell_px, gap_cells))
    return [box for box in boxes if box]


def _box_px(mask: Any, cells: Iterable[tuple[int, int]], cell_px: int
            ) -> tuple[int, int, int, int] | None:  # fmt: skip
    """The box (x0, y0, x1, y1, in pixels) round what is set in and between ``cells``."""
    rows, cols = zip(*cells, strict=True)
    x, y = min(cols) * cell_px, min(rows) * cell_px
    box = (x, y, min(mask.width, (max(cols) + 1) * cell_px),
           min(mask.height, (max(rows) + 1) * cell_px))  # fmt: skip
    tight = mask.crop(box).getbbox()
    return (x + tight[0], y + tight[1], x + tight[2], y + tight[3]) if tight else None


def _groups(mask: Any, cell_px: int, gap_cells: int) -> list[list[tuple[int, int]]]:
    """The groups of set pixels, each as its cells (row, column): cells of ``cell_px`` with any
    pixel set, joined when within ``gap_cells`` of each other."""
    w, h = mask.size
    cols, rows = (w + cell_px - 1) // cell_px, (h + cell_px - 1) // cell_px
    grid = _any_cells(mask, cell_px, cols, rows)
    seen = [[False] * cols for _ in range(rows)]
    groups = []
    for r in range(rows):
        for c in range(cols):
            if not grid[r][c] or seen[r][c]:
                continue
            q = deque([(r, c)])
            seen[r][c] = True
            cells = []
            while q:
                y, x = q.popleft()
                cells.append((y, x))
                for yy in range(max(0, y - gap_cells), min(rows, y + gap_cells + 1)):
                    for xx in range(max(0, x - gap_cells), min(cols, x + gap_cells + 1)):
                        if grid[yy][xx] and not seen[yy][xx]:
                            seen[yy][xx] = True
                            q.append((yy, xx))
            groups.append(cells)
    return groups


def _together(a, b):
    from PIL import ImageChops

    return ImageChops.lighter(a.convert("L"), b.convert("L")).convert("1")


def _any_cells(mask: Any, cell_px: int, cols: int, rows: int) -> list[list[bool]]:
    from PIL import Image

    padded = Image.new("L", (cols * cell_px, rows * cell_px), 0)
    padded.paste(mask.convert("L"), (0, 0))
    small = padded.reduce(cell_px)  # the mean of each cell: above 0 when any pixel is set
    data = list(small.tobytes())
    return [[data[r * cols + c] > 0 for c in range(cols)] for r in range(rows)]


def _texts(page, frame: _Frame) -> list[tuple[str, float, float, bool]]:
    """The page's text as (text, x mm, y mm, set in color), at each run's start."""
    out: list[tuple[str, float, float, bool]] = []
    color = [(0.0, 0.0, 0.0)]

    def before(op, args, cm, tm):
        try:
            vals = [float(a) for a in args]
        except (TypeError, ValueError):
            return
        if op == b"q":
            color.append(color[-1])
        elif op == b"Q" and len(color) > 1:
            color.pop()
        elif op == b"rg" and len(vals) == 3:
            color[-1] = (vals[0], vals[1], vals[2])
        elif op == b"g" and len(vals) == 1:
            color[-1] = (vals[0],) * 3
        elif op == b"k" and len(vals) == 4:
            c, m, y, k = vals
            color[-1] = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
        elif op in (b"sc", b"scn") and len(vals) == 3:
            color[-1] = (vals[0], vals[1], vals[2])

    def visit(text, cm, tm, font, size):
        if not text.strip():
            return
        x, y = _apply(_matrix_mul(tm, cm), 0, 0)
        _, s, v = colorsys.rgb_to_hsv(*color[-1])
        out.append((text, *frame.point(x, y), s > 0.4 and v > 0.25))

    try:
        page.extract_text(visitor_operand_before=before, visitor_text=visit)
    except Exception:
        return []
    return out


def _inside(x, y, box, slack_mm=1.0) -> bool:
    bx, by, bw, bh = box
    return bx - slack_mm <= x <= bx + bw + slack_mm and by - slack_mm <= y <= by + bh + slack_mm


def _rotation(page) -> int:
    return int(page.get("/Rotate", 0) or 0) % 360


def find_flattened(pdf: bytes | str | Path, clean: bytes | str | Path | None = None, *,
                   dpi: float = 72.0, gap_mm: float = 5.0, min_mm: float = 2.0,
                   threshold: int = 48, saturation: float = 0.45,
                   pages: list[int] | None = None) -> list[Markup]:  # fmt: skip
    """The flattened markups on a PDF, a ``Markup`` of kind ``flattened`` for each region
    found, page by page, top to bottom.

    With ``clean``, the same set before markup, a region is where the page differs from it
    (by more than ``threshold`` of 255 in any channel); without, where the page is in color
    (``saturation`` from 0 to 1) or highlighted in yellow. Pieces closer than
    ``gap_mm`` are one markup; regions smaller than ``min_mm`` both ways are left
    out. ``dpi`` is the resolution compared.
    ``pages`` (from 0) limits the search. Markups that are still annotations are not drawn
    in the comparison, so only flattened ones are found. Needs ``ictdesign[markups]``.

    Parameters
    ----------
    pdf
        The marked PDF's bytes or path.
    clean
        The same set before markup.
    dpi
        The resolution compared.
    gap_mm
        The distance under which pieces are one markup.
    min_mm
        The size under which a region is left out, both ways.
    threshold
        The difference from the clean copy that counts, of 255.
    saturation
        The color that counts without a clean copy, 0 to 1.
    pages
        The pages to search, from 0; all by default.

    Returns
    -------
    list[Markup]
        The markups found.

    Raises
    ------
    MarkupError
        If a file can't be read, or the clean copy has fewer pages or pages of another size.
    """
    pdfium = _pdfium()
    from .read import _sheet_names

    reader, data = _open(pdf)
    names = _sheet_names(reader)
    clean_reader, clean_data = _open(clean) if clean is not None else (None, b"")
    doc = pdfium.PdfDocument(data)
    clean_doc = pdfium.PdfDocument(clean_data) if clean_reader is not None else None
    scale = dpi / 72
    px_mm = dpi / 25.4
    found: list[Markup] = []
    try:
        for i in pages if pages is not None else range(len(doc)):
            if not 0 <= i < len(doc):
                raise MarkupError(f"The PDF has no page {i + 1}.")
            frame = _Frame(reader.pages[i])
            image = doc[i].render(scale=scale, draw_annots=False).to_pil()
            clean_image = None
            if clean_doc is not None and clean_reader is not None:
                if i >= len(clean_doc):
                    raise MarkupError(f"The clean copy has no page {i + 1}.")
                # a sheet turned in a viewer (/Rotate) is compared with the clean copy turned
                # the same way
                turn = (_rotation(reader.pages[i]) - _rotation(clean_reader.pages[i])) % 360
                clean_image = clean_doc[i].render(scale=scale, draw_annots=False,
                                                  rotation=turn).to_pil()  # fmt: skip
                if clean_image.size != image.size:
                    raise MarkupError(f"Page {i + 1} of the clean copy is another size.")
            mask = _mask(image, clean_image, threshold=threshold, saturation=saturation)
            cell = max(1, round(px_mm * 1.0))
            if clean_image is None:
                mask = _together(mask, _highlighted(image, cell))
            boxes = _regions(mask, cell, max(1, round(gap_mm * px_mm / cell)))
            texts = _texts(reader.pages[i], frame)
            clean_texts = set()
            if clean_reader is not None:
                page = clean_reader.pages[i]
                # placed as the marked page shows them, turned as it is
                clean_texts = {(t.strip(), round(x), round(y)) for t, x, y, _ in
                               _texts(page, frame)}  # fmt: skip
            kept = []
            for x0, y0, x1, y1 in boxes:
                box = (x0 / px_mm, y0 / px_mm, (x1 - x0) / px_mm, (y1 - y0) / px_mm)
                if box[2] < min_mm and box[3] < min_mm:
                    continue
                kept.append(box)
            kept.sort(key=lambda b: (round(b[1]), b[0]))
            for n, box in enumerate(kept, 1):
                words = [t.strip() for t, x, y, colored in texts if _inside(x, y, box)
                         and (colored if clean_reader is None
                              else (t.strip(), round(x), round(y)) not in clean_texts)]  # fmt: skip
                x, y, w, h = box
                # back to the page's own points, as read_markups gives box_pt
                corners = [frame.unpoint(px, py) for px in (x, x + w) for py in (y, y + h)]
                xs, ys = [c[0] for c in corners], [c[1] for c in corners]
                found.append(Markup(
                    id=f"p{i + 1}-f{n}", page=i, sheet=names[i], kind="flattened",
                    subtype="", box_pt=(min(xs), min(ys), max(xs), max(ys)), box_mm=box,
                    text=" ".join(words), number=n, flattened=True,
                    raw=(("found", "against the clean copy" if clean_reader else "by color"),),
                ))  # fmt: skip
    finally:
        doc.close()
        if clean_doc is not None:
            clean_doc.close()
    return found
