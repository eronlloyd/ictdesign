"""One page of somebody else's PDF: cut out of its file, pictured, and drawn into a PDF of ours as
the page itself, its lines and letters still lines and letters."""

import io
import math
import zlib
from collections.abc import Callable
from typing import Any

from ..errors import ICTDesignError

_PPI = 200  # the page's picture, for outputs that can't hold a PDF page
_MOST_PX = 20_000_000
_KEPT = frozenset(("/Type", "/Parent", "/MediaBox", "/CropBox", "/Resources", "/Contents",
                   "/Rotate", "/UserUnit", "/Group"))  # fmt: skip
# What programs note beside the drawing: whole working files, and a document's structure.
_NOTES = ("/Metadata", "/PieceInfo", "/StructParent", "/StructParents", "/LastModified")


class PageError(ICTDesignError):
    """A PDF page that can't be read, or that shows something its page content doesn't hold."""


def _libraries() -> tuple[Any, Any]:
    try:
        import pypdf
        import pypdfium2
        from PIL import Image  # noqa: F401 (the page's picture needs it)
    except ImportError:
        raise PageError("a PDF page needs ictdesign[markups]") from None
    return pypdf, pypdfium2


def read_page(data: bytes, number: int) -> tuple[bytes, bytes, tuple[float, float]]:
    """Page ``number`` (from 1) of a PDF: a PDF of that page alone, without links, notes and
    private data; its picture, a PNG; and its width and height in points."""
    pypdf, pdfium = _libraries()
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PageError("the PDF is protected: ask its owner for an open copy")
        count = len(reader.pages)
        if not 1 <= number <= count:
            raise PageError(
                f"the PDF has {count} page{'' if count == 1 else 's'}, not page {number}"
            )
        page = reader.pages[number - 1]
        _refuse_annotations(page)
        for key in [k for k in page if k not in _KEPT]:
            del page[key]
        _tidy(page, _hidden(reader))
        writer = pypdf.PdfWriter()
        writer.add_page(page)
        writer.metadata = None
        out = io.BytesIO()
        writer.write(out)
    except PageError:
        raise
    except RecursionError:
        raise PageError("the PDF is nested too deep to read") from None
    except Exception as exc:  # pypdf raises several types for a broken file
        raise PageError(f"the PDF can't be read: {exc}") from None
    alone = out.getvalue()
    doc = pdfium.PdfDocument(alone)
    try:
        sheet = doc[0]
        wide, high = sheet.get_size()
        if min(wide, high) <= 0:
            raise PageError("the PDF page has no size")
        scale = min(_PPI / 72, math.sqrt(_MOST_PX / (wide * high)))
        image = sheet.render(scale=scale, draw_annots=False, may_draw_forms=False,
                             fill_color=(255, 255, 255, 0), force_bitmap_format=_BGRA,
                             rev_byteorder=True).to_pil()  # fmt: skip
        picture = io.BytesIO()
        image.save(picture, "PNG")
    finally:
        doc.close()
    return alone, picture.getvalue(), (wide, high)


_BGRA = 4  # PDFium's bitmap format with an alpha channel, so the page's paper is clear


def _refuse_annotations(page: Any) -> None:
    """Markups, stamps and form fields lie over the page's own content, and would be lost."""
    kinds = set()
    for ref in page.get("/Annots") or ():
        note = ref.get_object()
        kind = str(note.get("/Subtype", ""))[1:]
        if kind not in ("Link", "Popup") and not int(note.get("/F", 0)) & 2:  # 2: hidden
            kinds.add("form field" if kind == "Widget" else kind)
    if kinds:
        raise PageError(f"the PDF page has markups or fields on it ({', '.join(sorted(kinds))}): "
                        "flatten it first, or take them off")  # fmt: skip


def _hidden(reader: Any) -> set[int]:
    """The object numbers of the PDF's layers that are off when it opens."""
    props = reader.trailer["/Root"].get("/OCProperties")
    if props is None:
        return set()
    props = props.get_object()
    config = props.get("/D", {}).get_object()

    def numbers(holder: Any, key: str) -> set[int]:
        return {r.idnum for r in holder.get(key, []) if hasattr(r, "idnum")}

    off = numbers(config, "/OFF")
    if config.get("/BaseState") == "/OFF":
        off |= numbers(props, "/OCGs") - numbers(config, "/ON")
    return off


def _tidy(page: Any, off: set[int]) -> None:
    """Take the private notes off all that a page draws with, and refuse a layer that is off:
    outside its document it would show."""
    seen: set[int] = set()
    todo = [page.raw_get("/Resources")] if "/Resources" in page else []
    while todo:
        it = todo.pop()
        if hasattr(it, "idnum"):
            if it.idnum in off:
                raise PageError("the PDF page has layers that are off: print it to a new PDF as it "
                                "should look")  # fmt: skip
            if it.idnum in seen:
                continue
            seen.add(it.idnum)
            it = it.get_object()
        if isinstance(it, dict):
            for key in _NOTES:
                if key in it:
                    del it[key]
            todo += [it.raw_get(k) for k in it if k != "/Parent"]  # type: ignore[attr-defined]
        elif isinstance(it, list):
            todo += list(it)


def place_page(canvas: Any, data: bytes, name: str) -> None:
    """Draw a one-page PDF over the unit square of a ReportLab canvas, as a form that the document
    holds once under ``name``."""
    if not canvas.hasForm(name):
        _add_form(canvas._doc, data, name)
    canvas.doForm(name)


def _add_form(doc: Any, data: bytes, name: str) -> None:
    from reportlab.pdfbase.pdfdoc import PDFObject, xObjectName

    pypdf, _ = _libraries()
    page = pypdf.PdfReader(io.BytesIO(data)).pages[0]

    def refer(write: Callable[[], bytes], key: str) -> bytes:
        """A reference to an object of our file, which ``write`` writes when the file is made."""
        if key not in doc.idToObject:
            held = PDFObject()
            held.format = lambda _document: write()
            doc.Reference(held, key)
        return b"%d %d R" % doc.idToObjectNumberAndVersion[key]

    def copy(it: Any) -> bytes:
        """An object of the page's file, written for ours with what it refers to."""
        if hasattr(it, "idnum"):
            return refer(lambda: copy(it.get_object()), f"{name}-{it.idnum}")
        if isinstance(it, dict):
            pairs = [
                _written(pypdf.generic.NameObject(k)) + b" " + copy(it.raw_get(k))  # type: ignore[attr-defined]
                for k in it
                if k != "/Length"
            ]
            body = getattr(it, "_data", None)  # a stream's bytes, as they were compressed
            if body is None:
                return b"<< " + b" ".join(pairs) + b" >>"
            return _stream(pairs, body if isinstance(body, bytes) else body.encode("latin-1"))
        if isinstance(it, list):
            return b"[ " + b" ".join(copy(v) for v in it) + b" ]"
        return _written(it)

    def form() -> bytes:
        content = page.get_contents()
        drawn = zlib.compress(content.get_data() if content is not None else b"", 9)
        box, matrix = _unit_square(page)
        group = copy(page.raw_get("/Group")) if "/Group" in page else b"<< /S /Transparency >>"
        pairs = [
            b"/Type /XObject /Subtype /Form /Filter /FlateDecode",
            b"/BBox [ " + _numbers(box) + b" ]",
            b"/Matrix [ " + _numbers(matrix) + b" ]",
            b"/Group " + group,
        ]
        if "/Resources" in page:
            pairs.append(b"/Resources " + copy(page.raw_get("/Resources")))
        return _stream(pairs, drawn)

    refer(form, xObjectName(name))


def _stream(pairs: list[bytes], body: bytes) -> bytes:
    head = b"<< " + b" ".join([*pairs, b"/Length %d" % len(body)]) + b" >>"
    return head + b"\nstream\n" + body + b"\nendstream"


def _written(it: Any) -> bytes:
    out = io.BytesIO()
    it.write_to_stream(out)
    return out.getvalue()


def _numbers(values: tuple[float, ...]) -> bytes:
    return " ".join(f"{v:.10f}".rstrip("0").rstrip(".") for v in values).encode()


def _unit_square(page: Any) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """What shows of a page, and the matrix that takes it, turned as the page says, to (0, 0) at
    its bottom left and (1, 1) at its top right."""
    media, crop = page.mediabox, page.cropbox
    x0, y0 = max(float(media.left), float(crop.left)), max(float(media.bottom), float(crop.bottom))
    x1, y1 = min(float(media.right), float(crop.right)), min(float(media.top), float(crop.top))
    w, h = x1 - x0, y1 - y0
    matrix = {
        0: (1 / w, 0.0, 0.0, 1 / h, -x0 / w, -y0 / h),
        90: (0.0, -1 / w, 1 / h, 0.0, -y0 / h, x1 / w),
        180: (-1 / w, 0.0, 0.0, -1 / h, x1 / w, y1 / h),
        270: (0.0, 1 / w, -1 / h, 0.0, y1 / h, -x0 / w),
    }[int(page.get("/Rotate", 0)) % 360]
    return (x0, y0, x1, y1), matrix
