"""Synthetic sheets changed in known ways after they were marked up, with an answer key, for
testing ``check_integrity`` (#739).

``tamper(seed)`` takes the marked-up sheet ``synth(seed)`` makes and changes it as someone
editing a PDF might: a redaction left unapplied, a black box drawn over a part with its text
still underneath, a redaction applied properly (content removed, the box drawn in a form of
its own, as Revu draws one), the project name and sheet title redacted in the title block but
left in the document's Title and bookmarks, a white box over a part, an opaque filled markup
over one, content on a layer that is off, a part copied and pasted elsewhere as lines in a form
(as a flattened snapshot), as lines in the page itself, as a picture or as a Snapshot stamp
markup, a signature followed by an edit saved over it, and backdated dates. Each change is an
``Edit`` with its kind, where it is and, for a paste, where it was copied from; a redaction
whose text is still elsewhere in the file adds a ``redaction-residue`` edit.

The signature is a stand-in: a signature field with a byte range and an empty value, enough
to test the byte range, never a real signature. Everything on the sheet is made up. The same
seed gives the same bytes; ``VERSION`` changes whenever it would not. Needs
``ictdesign[pdf,markups]``.

>>> from ictdesign.markups import tamper
>>> t = tamper(5)
>>> [e.kind for e in t.edits]
['covering-markup', 'pasted-inline', 'edited-after-signing', 'white-out']
"""

import io
import json
import random
from dataclasses import asdict, dataclass

from ..draw.partmap import PartMap

__all__ = ["EDITS", "FORMAT", "VERSION", "Edit", "Tampered", "tamper"]

VERSION = 3  # bump whenever the same seed would give a different file or edits
FORMAT = "ictdesign-tampered-sheet"
_CONTENT = (
    "redaction-pending",
    "redaction-leak",
    "redaction-applied",
    "redaction-title",
    "white-out",
    "covering-markup",
    "hidden-layer",
    "pasted-form",
    "pasted-inline",
    "pasted-raster",
    "pasted-stamp",
)
EDITS = (*_CONTENT, "edited-after-signing", "backdated", "redaction-residue")
PT_TO_MM = 25.4 / 72
Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class Edit:
    """One change made to the sheet: its ``kind`` (one of ``EDITS``), ``page`` (from 0, -1
    for the whole file), ``box_mm`` (x, y, width, height on the sheet, mm, y down; None for a
    change with no place), the ``part`` it is about, ``source_mm`` (for a paste, the box it
    was copied from) and a ``detail``."""

    kind: str
    page: int
    box_mm: Box | None
    part: str
    source_mm: Box | None
    detail: str


@dataclass(frozen=True, slots=True)
class Tampered:
    """A changed sheet: the ``seed`` and ``version``, the changed ``pdf``, the ``marked``
    sheet before the change, the ``clean`` sheet before markup, its ``part_map``, the
    ``edits`` made and the ``notice``."""

    seed: int
    version: int
    pdf: bytes
    marked: bytes
    clean: bytes
    part_map: PartMap
    edits: tuple[Edit, ...]
    notice: str

    def to_json(self) -> str:
        """The answer key as JSON: format, seed, version, producer, notice and the edits.

        Returns
        -------
        str
            The JSON text, keys sorted.
        """
        return json.dumps(
            {
                "format": FORMAT,
                "version": self.version,
                "seed": self.seed,
                "producer": "ictdesign.dev",
                "notice": self.notice,
                "edits": [asdict(e) for e in self.edits],
            },
            sort_keys=True,
            ensure_ascii=False,
        )


def _writer(pdf: bytes, incremental: bool = False):
    from .read import _pypdf

    pypdf = _pypdf()
    if incremental:
        return pypdf.PdfWriter(io.BytesIO(pdf), incremental=True)
    return pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(pdf)))


def _bytes(writer) -> bytes:
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _pt(frame, box: Box) -> tuple[float, float, float, float]:
    """A sheet box (mm, y down) as page points (x0, y0, x1, y1)."""
    x, y, w, h = box
    a, b = frame.unpoint(x, y + h)
    c, d = frame.unpoint(x + w, y)
    return min(a, c), min(b, d), max(a, c), max(b, d)


def _append(
    pdf: bytes,
    page: int,
    ops: str,
    resources: dict | None = None,
    incremental: bool = False,
    prepare=None,
) -> bytes:
    """The PDF with ``ops`` drawn last on ``page``, and ``resources`` (kind -> name ->
    object) added to the page's; ``prepare(writer)`` gives more resources, made in the same
    writer."""
    from pypdf.generic import ContentStream, DictionaryObject, NameObject

    w = _writer(pdf, incremental)
    if prepare is not None:
        resources = {**(resources or {}), **prepare(w)}
    p = w.pages[page]
    res = p.get("/Resources")
    res = res.get_object() if res is not None else DictionaryObject()
    for kind, items in (resources or {}).items():
        d = res.get(kind)
        d = d.get_object() if d is not None else DictionaryObject()
        for name, obj in items.items():
            d[NameObject(name)] = w._add_object(obj) if not hasattr(obj, "idnum") else obj
        res[NameObject(kind)] = d
    p[NameObject("/Resources")] = res
    content = p.get_contents()
    data = b"q\n" + (content.get_data() if content is not None else b"") + b"\nQ\n"
    stream = ContentStream(None, w)
    stream.set_data(data + ops.encode("latin-1") + b"\n")
    p.replace_contents(stream)
    return _bytes(w)


def _box_ops(rect, rgb) -> str:
    x0, y0, x1, y1 = rect
    fill = f"{rgb[0]:g} {rgb[1]:g} {rgb[2]:g} rg"
    return f"q {fill} {x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re f Q"


def _helv():
    from pypdf.generic import DictionaryObject, NameObject

    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )


def _annot(pdf: bytes, page: int, a: dict, ap: str | None, rect) -> bytes:
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, StreamObject

    w = _writer(pdf)
    p = w.pages[page]
    d = DictionaryObject({NameObject(k): v for k, v in a.items()})
    d[NameObject("/Type")] = NameObject("/Annot")
    d[NameObject("/Rect")] = ArrayObject(FloatObject(round(v, 3)) for v in rect)
    d[NameObject("/P")] = p.indirect_reference
    if ap is not None:
        form = StreamObject()
        form.set_data(ap.encode("latin-1"))
        form.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Form"),
                NameObject("/BBox"): ArrayObject(FloatObject(round(v, 3)) for v in rect),
            }
        )
        d[NameObject("/AP")] = DictionaryObject({NameObject("/N"): w._add_object(form)})
    annots = p.get("/Annots")
    annots = annots.get_object() if annots is not None else ArrayObject()
    annots.append(w._add_object(d))
    p[NameObject("/Annots")] = annots
    return _bytes(w)


def _copy_ops(pdf: bytes, page: int, rect) -> str:
    """The lines and text fully inside ``rect`` (page points) as content operators, in page
    coordinates: what a vector snapshot of that region holds."""
    import ctypes

    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    from .integrity import _PATH, _TEXT, _inside, _objects, raw_matrix

    doc = pdfium.PdfDocument(pdf)
    try:
        pg = doc[page]
        objs = [
            o
            for o in _objects(pg)
            if o.level == 0 and o.type in (_PATH, _TEXT) and _inside(o.box, rect)
        ]
        ops = []
        handles = [raw.FPDFPage_GetObject(pg.raw, o.n) for o in objs]
        for o, h in zip(objs, handles, strict=True):
            if o.type == _TEXT:
                m = raw_matrix(raw, h)
                text = o.text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"BT /HelvT {o.size:.2f} Tf {m[4]:.2f} {m[5]:.2f} Td ({text}) Tj ET")
                continue
            width = ctypes.c_float()
            raw.FPDFPageObj_GetStrokeWidth(h, ctypes.byref(width))
            path = []
            m = raw_matrix(raw, h)
            for i in range(raw.FPDFPath_CountSegments(h)):
                seg = raw.FPDFPath_GetPathSegment(h, i)
                x, y = ctypes.c_float(), ctypes.c_float()
                raw.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y))
                px = m[0] * x.value + m[2] * y.value + m[4]
                py = m[1] * x.value + m[3] * y.value + m[5]
                t = raw.FPDFPathSegment_GetType(seg)
                path.append(f"{px:.3f} {py:.3f} {'m' if t == raw.FPDF_SEGMENT_MOVETO else 'l'}")
                if raw.FPDFPathSegment_GetClose(seg):
                    path.append("h")
            paint = "B" if o.filled and o.stroked else "f" if o.filled else "S"
            r, g, b = (v / 255 for v in o.fill[:3])
            ops.append(
                f"q {width.value * (m[0] ** 2 + m[1] ** 2) ** 0.5:.3f} w "
                f"{r:.3f} {g:.3f} {b:.3f} rg " + " ".join(path) + f" {paint} Q"
            )
        return "\n".join(ops)
    finally:
        doc.close()


def _spot(rng, view: Box, size: tuple[float, float], taken: list[Box]) -> Box | None:
    x, y, w, h = view
    for _ in range(300):
        bx = rng.uniform(x + 5, x + w - size[0] - 5)
        by = rng.uniform(y + 5, y + h - size[1] - 5)
        b = (round(bx, 2), round(by, 2), size[0], size[1])
        if not any(
            b[0] < t[0] + t[2] + 5
            and t[0] < b[0] + b[2] + 5
            and b[1] < t[1] + t[3] + 5
            and t[1] < b[1] + b[3] + 5
            for t in taken
        ):
            return b
    return None


def _grow(box: Box, pad: float) -> Box:
    return (
        round(box[0] - pad, 2),
        round(box[1] - pad, 2),
        round(box[2] + 2 * pad, 2),
        round(box[3] + 2 * pad, 2),
    )


def _redact_applied(pdf: bytes, page: int, rects, rgb=(0, 0, 0), name: str = "/BBA0") -> bytes:
    """Content inside each of ``rects`` (page points) removed, as a real redaction removes
    it, then a filled box over each, drawn in a form of its own as Revu draws one."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from pypdf.generic import ArrayObject, FloatObject, NameObject, StreamObject

    from .integrity import _objects, _overlaps

    doc = pdfium.PdfDocument(pdf)
    try:
        pg = doc[page]
        top = [o for o in _objects(pg) if o.level == 0]  # in page order, as GetObject counts
        gone = [n for n, o in enumerate(top) if any(
            _overlaps(o.box, r) and o.box[0] >= r[0] - 3 and o.box[2] <= r[2] + 3
            for r in rects)]  # fmt: skip
        handles = [raw.FPDFPage_GetObject(pg.raw, n) for n in gone]
        for h in handles:
            raw.FPDFPage_RemoveObject(pg.raw, h)
            raw.FPDFPageObj_Destroy(h)
        raw.FPDFPage_GenerateContent(pg.raw)
        buf = io.BytesIO()
        doc.save(buf)
        out = buf.getvalue()
    finally:
        doc.close()
    xs = [v for r in rects for v in (r[0], r[2])]
    ys = [v for r in rects for v in (r[1], r[3])]
    form = StreamObject()
    form.set_data("\n".join(_box_ops(r, rgb) for r in rects).encode("latin-1"))
    form.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): ArrayObject(FloatObject(round(v, 3)) for v in
                                         (min(xs), min(ys), max(xs), max(ys))),
    })  # fmt: skip
    return _append(out, page, f"q {name} Do Q", {"/XObject": {name: form}})


def _image(pdf: bytes, page: int, src_rect, px_mm: float = 4.0):
    """The region ``src_rect`` (page points) rendered as an image XObject."""
    import zlib

    import pypdfium2 as pdfium
    from pypdf.generic import NameObject, NumberObject, StreamObject

    doc = pdfium.PdfDocument(pdf)
    try:
        h_pt = doc[page].get_height()
        x0, y0, x1, y1 = src_rect
        scale = px_mm * 25.4 / 72
        img = (
            doc[page]
            .render(
                scale=scale, draw_annots=False, crop=(x0, y0, doc[page].get_width() - x1, h_pt - y1)
            )
            .to_pil()
        )
    finally:
        doc.close()
    img = img.convert("RGB")
    s = StreamObject()
    s._data = zlib.compress(img.tobytes(), 9)
    s.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(img.size[0]),
            NameObject("/Height"): NumberObject(img.size[1]),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/Filter"): NameObject("/FlateDecode"),
        }
    )
    return s


def _sign(pdf: bytes, rect) -> bytes:
    """The PDF with a stand-in signature over all of it: a field whose byte range covers the
    whole file and whose value is empty (not a real signature)."""
    from pypdf.generic import (
        ArrayObject,
        ByteStringObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    w = _writer(pdf)
    p = w.pages[0]
    big = 9_999_999_999
    sig = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Sig"),
            NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
            NameObject("/SubFilter"): NameObject("/adbe.pkcs7.detached"),
            NameObject("/ByteRange"): ArrayObject(NumberObject(v) for v in (0, big, big, big)),
            NameObject("/Contents"): ByteStringObject(b"\0" * 512),
            NameObject("/Name"): TextStringObject("Synthetic signer (not a real signature)"),
            NameObject("/M"): TextStringObject("D:20261210090000+00'00'"),
        }
    )
    field = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): TextStringObject("Signature1"),
            NameObject("/V"): w._add_object(sig),
            NameObject("/F"): NumberObject(132),
            NameObject("/Rect"): ArrayObject(FloatObject(v) for v in (0, 0, 0, 0)),
            NameObject("/P"): p.indirect_reference,
        }
    )
    ref = w._add_object(field)
    annots = p.get("/Annots")
    annots = annots.get_object() if annots is not None else ArrayObject()
    annots.append(ref)
    p[NameObject("/Annots")] = annots
    w._root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject([ref]), NameObject("/SigFlags"): NumberObject(3)}
    )
    data = bytearray(_bytes(w))
    start = data.index(b"/Contents <") + len(b"/Contents ")
    end = data.index(b">", start) + 1
    total = len(data)
    ranges = (0, start, end, total - end)
    old = f"[ 0 {big} {big} {big} ]".encode()
    at = data.index(old)
    new = ("[ " + " ".join(str(v) for v in ranges) + " ]").encode().ljust(len(old))
    data[at : at + len(old)] = new
    del rect
    return bytes(data)


def _redact_title(pdf: bytes, page: int, frame, rng, n: int):
    """The project's name and the sheet's title redacted in the title block, properly (the
    text removed, a box drawn in a form), but left in the document's Title and bookmarks, as
    a redaction in a viewer leaves them. Returns the PDF and its edits."""
    import pypdfium2 as pdfium

    from .integrity import _TEXT, _objects
    from .read import _open

    reader, _ = _open(pdf)
    title = str((reader.metadata or {}).get("/Title", "") or "")
    marks = []

    def walk(items):
        for it in items:
            if isinstance(it, list):
                walk(it)
            else:
                marks.append(str(it.title))

    walk(reader.outline)
    doc = pdfium.PdfDocument(pdf)
    try:
        texts = [o for o in _objects(doc[page]) if o.type == _TEXT and o.level == 0]
    finally:
        doc.close()
    project = title.split(" · ")[0]
    wanted = [project, *(m.split(" ", 1)[1] for m in marks if " " in m)]
    hits = [o for o in texts if any(o.text.strip().lower() == w.lower() for w in wanted)]
    if not hits:
        return pdf, []
    rgb = rng.choice(((0, 0, 0), (1, 1, 1)))
    rects = [(o.box[0] - 1, o.box[1] - 1, o.box[2] + 1, o.box[3] + 1) for o in hits]
    pdf = _redact_applied(pdf, page, rects, rgb, name=f"/BBA{n}")
    color = "black" if rgb[0] == 0 else "white"
    edits = [Edit("redaction-title", page, tuple(round(v, 2) for v in frame.box(*r)), "", None,
                  f"{o.text.strip()!r} redacted ({color} box), text removed")
             for o, r in zip(hits, rects, strict=True)]  # fmt: skip
    left = [o.text.strip() for o in hits
            if o.text.strip().lower() in (title + " " + " ".join(marks)).lower()]  # fmt: skip
    if left:
        edits.append(
            Edit(
                "redaction-residue",
                -1,
                None,
                "",
                None,
                f"still in the document Title or bookmarks: {', '.join(left)}",
            )
        )
    return pdf, edits


def _stamp(pdf: bytes, page: int, src, dst, author: str) -> bytes:
    """A Snapshot stamp markup over ``dst`` (page points) showing the drawing at ``src``:
    its appearance is the lines and text copied, moved by a matrix, as Revu pastes one."""
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        StreamObject,
        TextStringObject,
    )

    body = _copy_ops(pdf, page, src)
    w = _writer(pdf)
    p = w.pages[page]
    form = StreamObject()
    form.set_data(body.encode("latin-1"))
    form.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
        NameObject("/BBox"): ArrayObject(FloatObject(round(v, 3)) for v in src),
        NameObject("/Matrix"): ArrayObject(FloatObject(round(v, 3)) for v in
                                           (1, 0, 0, 1, dst[0] - src[0], dst[1] - src[1])),
        NameObject("/Resources"): DictionaryObject({NameObject("/Font"): DictionaryObject({
            NameObject("/HelvT"): _helv()})}),
    })  # fmt: skip
    a = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Stamp"),
        NameObject("/Rect"): ArrayObject(FloatObject(round(v, 3)) for v in dst),
        NameObject("/Subj"): TextStringObject("Snapshot"),
        NameObject("/T"): TextStringObject(author),
        NameObject("/F"): NumberObject(4), NameObject("/P"): p.indirect_reference,
        NameObject("/AP"): DictionaryObject({NameObject("/N"): w._add_object(form)}),
    })  # fmt: skip
    annots = p.get("/Annots")
    annots = annots.get_object() if annots is not None else ArrayObject()
    annots.append(w._add_object(a))
    p[NameObject("/Annots")] = annots
    return _bytes(w)


def tamper(seed: int, *, kinds: tuple[str, ...] | None = None) -> Tampered:
    """A synthetic marked-up sheet changed in known ways, the same for the same ``seed``.

    Parameters
    ----------
    seed
        The seed; the generator draws only from its own ``random.Random(seed)`` (and the
        sheet from ``synth(seed)``).
    kinds
        The changes to make, from ``EDITS``, in that order; by default one or two content
        changes by the seed, and a third of the time a signature then an edit, or backdating.
        An empty tuple leaves the marked sheet as it is.

    Returns
    -------
    Tampered
        The changed PDF, the sheets before, the part map and the edits.

    Raises
    ------
    MarkupError
        If a kind isn't one of ``EDITS``.
    """
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
        StreamObject,
        TextStringObject,
    )

    from .read import MarkupError, _Frame, _open
    from .synth import synth

    rng = random.Random(seed)
    if kinds is None:
        kinds = tuple(rng.sample(_CONTENT, rng.randint(1, 2)))
        roll = rng.random()
        kinds += ("edited-after-signing",) if roll < 0.17 else ("backdated",) if roll < 0.33 else ()
    for k in kinds:
        if k not in EDITS:
            raise MarkupError(f"Unknown change {k!r}; use one of {', '.join(EDITS)}.")
    s = synth(seed)
    pdf = s.pdf
    page = next(p for p in s.part_map.pages if p.sheet == "T-101")
    i = page.index
    reader, _ = _open(pdf)
    frame = _Frame(reader.pages[i])
    view = page.views[0].box_mm if page.views else (0, 0, *page.size_mm)
    parts = [q for q in page.parts if q.box_mm[2] > 10 and q.box_mm[3] > 10]
    racks = [q for q in parts if q.kind == "rack"]
    taken = [q.box_mm for q in page.parts] + [m.box_mm for m in s.labels]
    used: set[str] = set()
    edits: list[Edit] = []

    def pick(pool):
        free = [q for q in pool if q.id not in used] or [q for q in parts if q.id not in used]
        q = rng.choice(free)
        used.add(q.id)
        return q

    for k in kinds:
        if k == "redaction-pending":
            q = pick(racks)
            box = _grow(q.box_mm, 1.0)
            r = _pt(frame, box)
            pdf = _annot(
                pdf,
                i,
                {
                    "/Subtype": NameObject("/Redact"),
                    "/T": TextStringObject("A. Checker"),
                    "/Subj": TextStringObject("Redaction"),
                    "/IC": ArrayObject(FloatObject(0) for _ in range(3)),
                    "/OverlayText": TextStringObject("REDACTED"),
                    "/QuadPoints": ArrayObject(
                        FloatObject(round(v, 3))
                        for v in (r[0], r[3], r[2], r[3], r[0], r[1], r[2], r[1])
                    ),
                },
                None,
                r,
            )
            edits.append(Edit(k, i, box, q.id, None, f"redaction marked over {q.id}, not applied"))
        elif k in ("redaction-leak", "white-out"):
            q = pick(racks)
            box = _grow(q.box_mm, 1.0)
            rgb = (0, 0, 0) if k == "redaction-leak" else (1, 1, 1)
            pdf = _append(pdf, i, _box_ops(_pt(frame, box), rgb))
            edits.append(
                Edit(
                    k,
                    i,
                    box,
                    q.id,
                    None,
                    f"{'black' if rgb[0] == 0 else 'white'} box "
                    f"over {q.id}, content left underneath",
                )
            )
        elif k == "redaction-applied":
            q = pick(racks)
            box = _grow(q.box_mm, 1.0)
            pdf = _redact_applied(pdf, i, [_pt(frame, box)], name=f"/BBA{len(edits)}")
            edits.append(Edit(k, i, box, q.id, None, f"content under {q.id} removed, black box"))
            edits.append(
                Edit(
                    "redaction-residue",
                    -1,
                    None,
                    q.id,
                    None,
                    f"the embedded part map still names {q.id}",
                )
            )
        elif k == "redaction-title":
            pdf, made = _redact_title(pdf, i, frame, rng, len(edits))
            edits += made
        elif k == "pasted-stamp":
            q = pick(racks)
            src = _grow(q.box_mm, 2.0)
            dst = _spot(rng, view, (src[2], src[3]), taken)
            if dst is None:
                continue
            taken.append(dst)
            pdf = _stamp(pdf, i, _pt(frame, src), _pt(frame, dst),
                         rng.choice(("J. Reviewer", "A. Checker", "M. Engineer")))  # fmt: skip
            edits.append(Edit(k, i, dst, q.id, src, f"{q.id} pasted as a Snapshot stamp markup"))
        elif k == "covering-markup":
            q = pick(parts)
            box = _grow(q.box_mm, 1.5)
            r = _pt(frame, box)
            size = f"{r[2] - r[0]:.2f} {r[3] - r[1]:.2f}"
            ap = f"1 1 1 rg 0 0 0 RG 0.5 w {r[0]:.2f} {r[1]:.2f} {size} re B"
            pdf = _annot(
                pdf,
                i,
                {
                    "/Subtype": NameObject("/Square"),
                    "/T": TextStringObject(rng.choice(("J. Reviewer", "A. Checker"))),
                    "/Subj": TextStringObject("Rectangle"),
                    "/C": ArrayObject(FloatObject(0) for _ in range(3)),
                    "/IC": ArrayObject(FloatObject(1) for _ in range(3)),
                    "/F": NumberObject(4),
                },
                ap,
                r,
            )
            edits.append(Edit(k, i, box, q.id, None, f"white filled rectangle markup over {q.id}"))
        elif k == "hidden-layer":
            wh = (round(rng.uniform(40, 70), 2), round(rng.uniform(15, 25), 2))
            spot = _spot(rng, view, wh, taken)
            if spot is None:
                continue
            box = spot
            taken.append(box)
            r = _pt(frame, box)
            text = rng.choice(("ADD 2 RACKS", "NOT IN CONTRACT", "OWNER SPARE"))
            ocg = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/OCG"),
                    NameObject("/Name"): TextStringObject("Hidden notes"),
                }
            )
            ops = (
                f"/OC /HL0 BDC q 0 0 0 RG 1 w {r[0]:.2f} {r[1]:.2f} {r[2] - r[0]:.2f} "
                f"{r[3] - r[1]:.2f} re S BT /HelvT 10 Tf {r[0] + 4:.2f} {r[1] + 6:.2f} Td "
                f"({text}) Tj ET Q EMC"
            )

            def layer(w, ocg=ocg):
                ref = w._add_object(ocg)
                w._root_object[NameObject("/OCProperties")] = DictionaryObject(
                    {
                        NameObject("/OCGs"): ArrayObject([ref]),
                        NameObject("/D"): DictionaryObject(
                            {
                                NameObject("/OFF"): ArrayObject([ref]),
                                NameObject("/Order"): ArrayObject([ref]),
                            }
                        ),
                    }
                )
                return {"/Properties": {"/HL0": ref}}

            pdf = _append(pdf, i, ops, {"/Font": {"/HelvT": _helv()}}, prepare=layer)
            edits.append(Edit(k, i, box, "", None, f"'{text}' on a layer that is off"))
        elif k in ("pasted-form", "pasted-inline", "pasted-raster"):
            q = pick(racks)
            src = _grow(q.box_mm, 2.0)
            dst = _spot(rng, view, (src[2], src[3]), taken)
            if dst is None:
                continue
            taken.append(dst)
            sr, dr = _pt(frame, src), _pt(frame, dst)
            dx, dy = dr[0] - sr[0], dr[1] - sr[1]
            if k == "pasted-raster":
                img = _image(pdf, i, sr)
                ops = (
                    f"q {dr[2] - dr[0]:.3f} 0 0 {dr[3] - dr[1]:.3f} {dr[0]:.3f} {dr[1]:.3f} cm "
                    f"/Snap{len(edits)} Do Q"
                )
                pdf = _append(pdf, i, ops, {"/XObject": {f"/Snap{len(edits)}": img}})
            else:
                body = _copy_ops(pdf, i, sr)
                if k == "pasted-inline":
                    pdf = _append(
                        pdf,
                        i,
                        f"q 1 0 0 1 {dx:.3f} {dy:.3f} cm\n{body}\nQ",
                        {"/Font": {"/HelvT": _helv()}},
                    )
                else:
                    form = StreamObject()
                    form.set_data(body.encode("latin-1"))
                    form.update(
                        {
                            NameObject("/Type"): NameObject("/XObject"),
                            NameObject("/Subtype"): NameObject("/Form"),
                            NameObject("/BBox"): ArrayObject(FloatObject(round(v, 3)) for v in sr),
                            NameObject("/Matrix"): ArrayObject(
                                FloatObject(round(v, 3)) for v in (1, 0, 0, 1, dx, dy)
                            ),
                            NameObject("/Resources"): DictionaryObject(
                                {
                                    NameObject("/Font"): DictionaryObject(
                                        {NameObject("/HelvT"): _helv()}
                                    )
                                }
                            ),
                        }
                    )
                    name = f"/Snap{len(edits)}"
                    pdf = _append(pdf, i, f"q {name} Do Q", {"/XObject": {name: form}})
            edits.append(
                Edit(k, i, dst, q.id, src, f"{q.id} copied and pasted ({k.split('-')[1]})")
            )
        elif k == "edited-after-signing":
            pdf = _sign(pdf, None)
            q = pick(racks)
            box = _grow(q.box_mm, 1.0)
            pdf = _append(pdf, i, _box_ops(_pt(frame, box), (1, 1, 1)), incremental=True)
            edits.append(
                Edit(
                    k,
                    -1,
                    None,
                    q.id,
                    None,
                    f"signed, then {q.id} whited out in a revision saved after",
                )
            )
            edits.append(
                Edit("white-out", i, box, q.id, None, f"white box over {q.id} after signing")
            )
        elif k == "backdated":
            w = _writer(pdf)
            when = TextStringObject("D:20261115090000+00'00'")
            w.add_metadata({"/CreationDate": when, "/ModDate": when})
            pdf = _bytes(w)
            edits.append(
                Edit(
                    k, -1, None, "", None, "file dates set to 2026-11-15, before the markups in it"
                )
            )
    return Tampered(seed, VERSION, pdf, s.pdf, s.clean, s.part_map, tuple(edits), s.notice)
