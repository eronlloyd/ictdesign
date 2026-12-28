"""Signs that a PDF was changed after it was drawn: redactions left unapplied or applied with
the content still underneath, boxes that white out part of a drawing, filled markups that
cover it, layers switched off, parts of the drawing copied and pasted elsewhere, edits after
a signature and backdated dates.

``check_integrity`` reads a PDF and gives a ``Finding`` for each sign, with the page, where
on the sheet (mm from the top left, y down, as ``Markup.box_mm``), what it is and how it was
found. Each check reads what the file holds, not what a viewer shows:

* ``redaction-pending``: a redaction annotation not yet applied; the content is untouched.
* ``redaction-applied``: an opaque black or white box in a form of its own with nothing under
  it, as Revu leaves an applied redaction; only the clean copy shows what it removed.
* ``redaction-residue`` (with ``clean``): text removed from the page that is still in the
  document's metadata, XMP, bookmarks, attachments or markups.
* ``redaction-leak``, ``white-out`` and ``covered-content``: an opaque box in the page's
  content (dark, light or another color) drawn over text, lines or images that are still in
  the file underneath it; the finding names the text that is still there.
* ``covering-markup``: an opaque filled markup over the drawing.
* ``hidden-layer``: content on a layer that is off when the file opens.
* ``pasted-copy``: lines and text that repeat others on the page at an offset, in a form of
  their own (as a flattened snapshot is), in a markup (as a Snapshot stamp is), or anywhere
  when the part map shows no part there.
* ``raster-patch``: a picture on a sheet drawn in lines, and where it was copied from when the
  page shows the same thing elsewhere.
* ``removed-content`` (with ``clean``): text and lines in the clean copy that are gone.
* ``part-hidden`` (with the part map): a part whose box is now blank or solid.
* ``seal-broken`` and ``part-changed`` (with a sealed part map, ``markups.seal``): the page's
  drawing no longer matches the fingerprint ictdesign wrote with it, and the parts whose own
  fingerprint no longer matches.
* ``edited-after-signing`` and ``revision``: a signature that covers less than the file, and
  the pages each later saved revision changed.
* ``metadata``: dates that contradict each other or the markups in the file.

It is tested on synthetic sheets that ``markups.tamper`` changes in known ways; how well it
does on files saved by Revu or other viewers is untested (#739).
Needs ``ictdesign[markups]``.

>>> from ictdesign.markups import check_integrity, tamper
>>> t = tamper(3, kinds=("redaction-leak",))
>>> for f in check_integrity(t.pdf):
...     print(f.kind, "|", f.detail)
seal-broken | Page 1 differs from its seal (138 objects sealed, 139 now); changed: rack-A02.
redaction-leak | A dark box covers text still in the file: A02.
part-changed | Part rack-A02's drawing differs from its seal.
part-hidden | Part rack-A02 is solid where the part map puts it.
"""

import colorsys
import contextlib
import ctypes
import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .read import _Frame, _numbers, _open, _pdfium, _pypdf, pdf_date

__all__ = ["FINDINGS", "Finding", "check_integrity"]

FINDINGS = (
    "redaction-pending",
    "redaction-leak",
    "redaction-applied",
    "redaction-residue",
    "white-out",
    "covered-content",
    "covering-markup",
    "hidden-layer",
    "pasted-copy",
    "raster-patch",
    "removed-content",
    "part-hidden",
    "seal-broken",
    "part-changed",
    "edited-after-signing",
    "revision",
    "metadata",
)
Box = tuple[float, float, float, float]
_TEXT, _PATH, _IMAGE, _SHADING, _FORM = 1, 2, 3, 4, 5


@dataclass(frozen=True, slots=True)
class Finding:
    """One sign of a change: its ``kind`` (one of ``FINDINGS``), ``page`` (from 0, or -1 for
    the whole file), ``box_mm`` on the sheet (x, y, width, height, mm, y down; None when it
    has no place), a ``detail`` in words and the ``evidence`` it rests on, as (name, value)
    pairs."""

    kind: str
    page: int
    box_mm: Box | None
    detail: str
    evidence: tuple[tuple[str, str], ...] = ()


@dataclass(slots=True)
class _Obj:
    """A page object in drawing order, with its box in page points (x0, y0, x1, y1)."""

    n: int
    type: int
    box: tuple[float, float, float, float]
    level: int
    form: int  # the number of the form it is in, -1 on the page itself
    fill: tuple[int, int, int, int] = (0, 0, 0, 0)
    stroke: tuple[int, int, int, int] = (0, 0, 0, 0)
    filled: bool = False
    stroked: bool = False
    text: str = ""
    size: float = 0.0
    shape: tuple = ()  # the path's points, relative to its box's corner, rounded
    origin: tuple[float, float] = (0.0, 0.0)  # where a text starts, or a path's box corner

    def at(self) -> tuple[float, float]:
        return self.origin if self.type == _TEXT else (self.box[0], self.box[1])


def _color(getter, obj) -> tuple[int, int, int, int]:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not getter(obj, *(ctypes.byref(v) for v in (r, g, b, a))):
        return (0, 0, 0, 0)
    return (r.value, g.value, b.value, a.value)


def _mul(a, b):
    return (
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    )


def _bounds(box, m):
    x0, y0, x1, y1 = box
    pts = [
        (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x in (x0, x1) for y in (y0, y1)
    ]
    return (
        min(p[0] for p in pts),
        min(p[1] for p in pts),
        max(p[0] for p in pts),
        max(p[1] for p in pts),
    )


def _text_of(raw, obj, textpage) -> str:
    n = raw.FPDFTextObj_GetText(obj, textpage, None, 0)
    if n <= 2:
        return ""
    buf = (ctypes.c_ushort * (n // 2))()
    raw.FPDFTextObj_GetText(obj, textpage, buf, n)
    return bytes(buf)[: n - 2].decode("utf-16-le", "replace")


def _shape(raw, obj, m) -> tuple:
    """The path's points in page space (after the object's and its forms' matrices)."""
    pts = []
    for i in range(raw.FPDFPath_CountSegments(obj)):
        seg = raw.FPDFPath_GetPathSegment(obj, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        raw.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y))
        pts.append((raw.FPDFPathSegment_GetType(seg), x.value, y.value))
    om = tuple(raw_matrix(raw, obj))
    full = _mul(om, m)
    return tuple(
        (t, full[0] * x + full[2] * y + full[4], full[1] * x + full[3] * y + full[5])
        for t, x, y in pts
    )


def raw_matrix(raw: Any, obj: Any) -> tuple[float, ...]:
    fs = raw.FS_MATRIX()
    if not raw.FPDFPageObj_GetMatrix(obj, ctypes.byref(fs)):
        return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    return (fs.a, fs.b, fs.c, fs.d, fs.e, fs.f)


def _objects(page) -> list[_Obj]:
    """Every object on the page in the order it is drawn, forms opened, with page-space
    boxes."""
    import pypdfium2.raw as raw

    textpage = page.get_textpage()
    out: list[_Obj] = []
    forms = 0

    def walk(objs, m, level, form):
        nonlocal forms
        for o in objs:
            t = raw.FPDFPageObj_GetType(o)
            left, bottom, right, top = (ctypes.c_float() for _ in range(4))
            raw.FPDFPageObj_GetBounds(o, *(ctypes.byref(v) for v in (left, bottom, right, top)))
            box = _bounds((left.value, bottom.value, right.value, top.value), m)
            ob = _Obj(len(out), t, box, level, form)
            if t == _PATH:
                fm, st = ctypes.c_int(), ctypes.c_int()
                raw.FPDFPath_GetDrawMode(o, ctypes.byref(fm), ctypes.byref(st))
                ob.filled, ob.stroked = fm.value != 0, bool(st.value)
                ob.fill = _color(raw.FPDFPageObj_GetFillColor, o)
                ob.stroke = _color(raw.FPDFPageObj_GetStrokeColor, o)
                pts = _shape(raw, o, m)
                ob.shape = tuple(
                    (t_, round(x - box[0], 1), round(y - box[1], 1)) for t_, x, y in pts
                )
            elif t == _TEXT:
                ob.text = _text_of(raw, o, textpage)
                size = ctypes.c_float()
                raw.FPDFTextObj_GetFontSize(o, ctypes.byref(size))
                om = _mul(raw_matrix(raw, o), m)
                ob.size = round(size.value * (om[0] ** 2 + om[1] ** 2) ** 0.5, 1)
                ob.origin = (om[4], om[5])
                ob.fill = _color(raw.FPDFPageObj_GetFillColor, o)
            out.append(ob)
            if t == _FORM:
                forms += 1
                here = forms
                fm_ = _mul(raw_matrix(raw, o), m)
                kids = [
                    raw.FPDFFormObj_GetObject(o, i) for i in range(raw.FPDFFormObj_CountObjects(o))
                ]
                walk(kids, fm_, level + 1, here)

    n = raw.FPDFPage_CountObjects(page.raw)
    walk([raw.FPDFPage_GetObject(page.raw, i) for i in range(n)], (1, 0, 0, 1, 0, 0), 0, -1)
    textpage.close()
    return out


def _mm(frame: _Frame, box) -> Box:
    return tuple(round(v, 2) for v in frame.box(*box))  # type: ignore[return-value]


def _inside(inner, outer, slack=0.5) -> bool:
    return (
        inner[0] >= outer[0] - slack
        and inner[1] >= outer[1] - slack
        and inner[2] <= outer[2] + slack
        and inner[3] <= outer[3] + slack
    )


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _is_rect(shape) -> bool:
    """A path of one closed box with edges along the axes."""
    pts = {(x, y) for _, x, y in shape}
    return 4 <= len(shape) <= 6 and len({x for x, _ in pts}) == 2 and len({y for _, y in pts}) == 2


def _covered(objs: list[_Obj], frame: _Frame, page: int) -> list[Finding]:
    """Opaque boxes drawn over content that is still in the file."""
    out = []
    for o in objs:
        if o.type != _PATH or not o.filled or o.fill[3] < 250 or not _is_rect(o.shape):
            continue
        if _area(o.box) < (5 / 25.4 * 72) ** 2:
            continue
        under = [
            p
            for p in objs[: o.n]
            if p.type in (_TEXT, _PATH, _IMAGE)
            and _inside(p.box, o.box)
            and _area(p.box) < _area(o.box) * 0.98
            and not (p.type == _PATH and p.filled and p.fill[:3] == o.fill[:3])
        ]
        if not under:
            continue
        r, g, b = (v / 255 for v in o.fill[:3])
        _, s, v = colorsys.rgb_to_hsv(r, g, b)
        kind, what = (
            ("redaction-leak", "A dark box")
            if v < 0.25
            else ("white-out", "A white box")
            if v > 0.85 and s < 0.15
            else ("covered-content", "An opaque box")
        )
        if s >= 0.15 and v >= 0.25:  # a colored fill is a markup's, seen through
            continue
        words = [p.text.strip() for p in under if p.type == _TEXT and p.text.strip()]
        lines = sum(p.type == _PATH for p in under)
        said = (
            f"text still in the file: {' '.join(words)}."
            if words
            else f"{lines} line{'s' * (lines != 1)} still in the file."
        )
        out.append(
            Finding(
                kind,
                page,
                _mm(frame, o.box),
                f"{what} covers {said}",
                (
                    ("fill", "#{:02x}{:02x}{:02x}".format(*o.fill[:3])),
                    ("objects under", str(len(under))),
                    ("in a form", "yes" if o.form >= 0 else "no"),
                    ("text", " | ".join(words)),
                ),
            )
        )
    return out


def _signature(o: _Obj):
    if o.type == _TEXT:
        return ("t", o.text.strip(), o.size) if o.text.strip() else None
    if o.type == _PATH and o.shape:
        return ("p", o.shape, o.filled, o.stroked)
    return None


def _pasted(objs: list[_Obj], frame: _Frame, page: int, parts_pt) -> list[Finding]:
    """Groups of objects that repeat others at one offset."""
    sig = _signatures(objs)
    out: list[Finding] = []
    # 1. a form whose objects repeat ones outside it
    forms = sorted({o.form for o in objs if o.form >= 0})
    out += _form_copies(objs, sig, forms, frame, page, "in a form of its own")
    # 2. anywhere, where the part map shows no part
    if parts_pt is None:
        return out
    done = {o.n for o in objs if o.form >= 0}
    votes: dict[tuple[float, float], list[_Obj]] = {}
    for group in sig.values():
        if len(group) < 2:
            continue
        for o in group:
            for p in group:
                if p.n >= o.n or o.n in done:
                    continue
                d = _offset(o, p)
                votes.setdefault(d, []).append(o)
    for d, hit in votes.items():
        free = [o for o in hit if not any(_overlaps(o.box, q) for q in parts_pt) and o.form < 0]
        for cluster in _clusters(free, 15.0):
            if len(cluster) < 2 or not any(o.type == _TEXT for o in cluster):
                continue
            if any(o.n in done for o in cluster):
                continue
            done |= {o.n for o in cluster}
            out.append(_paste_finding(cluster, d, frame, page, "where the part map has no part"))
    return out


def _signatures(objs: list[_Obj]) -> dict[tuple, list[_Obj]]:
    sig: dict[tuple, list[_Obj]] = {}
    for o in objs:
        s = _signature(o)
        if s is not None:
            sig.setdefault(s, []).append(o)
    return sig


def _form_copies(objs, sig, forms, frame, page, how) -> list[Finding]:
    """The ``forms`` whose objects repeat ones outside them, at one offset."""
    out = []
    for f in forms:
        inner = [o for o in objs if o.form == f]
        votes: dict[tuple[float, float], list[_Obj]] = {}
        for o in inner:
            s = _signature(o)
            for p in sig.get(s, ()) if s is not None else ():
                d = _offset(o, p)
                if p.form == f or abs(d[0]) + abs(d[1]) < 3:  # in place: drawn twice, not moved
                    continue
                votes.setdefault(d, []).append(o)
        if not votes:
            continue
        d, hit = max(votes.items(), key=lambda kv: len({o.n for o in kv[1]}))
        hit_n = len({o.n for o in hit})
        if hit_n < 2 or hit_n < 0.5 * len([o for o in inner if _signature(o)]):
            continue
        out.append(_paste_finding(hit, d, frame, page, how))
    return out


def _offset(o: _Obj, p: _Obj) -> tuple[float, float]:
    (ox, oy), (px, py) = o.at(), p.at()
    return (round(ox - px, 0), round(oy - py, 0))


def _clusters(objs: list[_Obj], gap: float) -> list[list[_Obj]]:
    left = list(objs)
    groups = []
    while left:
        group = [left.pop()]
        grew = True
        while grew:
            grew = False
            for o in list(left):
                if any(
                    o.box[0] - gap < g.box[2]
                    and g.box[0] - gap < o.box[2]
                    and o.box[1] - gap < g.box[3]
                    and g.box[1] - gap < o.box[3]
                    for g in group
                ):
                    group.append(o)
                    left.remove(o)
                    grew = True
        groups.append(group)
    return groups


def _paste_finding(hit, d, frame, page, how) -> Finding:
    box = (
        min(o.box[0] for o in hit),
        min(o.box[1] for o in hit),
        max(o.box[2] for o in hit),
        max(o.box[3] for o in hit),
    )
    src = (box[0] - d[0], box[1] - d[1], box[2] - d[0], box[3] - d[1])
    sx, sy, _, _ = _mm(frame, src)
    words = sorted({o.text.strip() for o in hit if o.type == _TEXT and o.text.strip()})
    say = f" ({' '.join(words)})" if words else ""
    return Finding(
        "pasted-copy",
        page,
        _mm(frame, box),
        f"{len({o.n for o in hit})} objects{say} repeat ones at {sx:.0f}, {sy:.0f} mm, {how}.",
        (
            ("source_mm", f"{sx:.1f},{sy:.1f}"),
            ("offset_pt", f"{d[0]:.0f},{d[1]:.0f}"),
            ("how", how),
        ),
    )


def _search(full, tmpl, skip, step: int, around=None):
    """The best places (score, x, y) for ``tmpl`` in ``full``, every ``step`` pixels, or
    only near the places ``around``; places overlapping ``skip`` (x, y, w, h) are left out."""
    from PIL import ImageChops, ImageStat

    w, h = tmpl.size
    sx, sy, sw, sh = skip
    if around is None:
        spots = [
            (x, y)
            for y in range(0, full.size[1] - h, step)
            for x in range(0, full.size[0] - w, step)
        ]
    else:
        spots = list(
            {(x + dx, y + dy) for _, x, y in around for dx in range(-3, 4) for dy in range(-3, 4)}
        )
    out = []
    for x, y in spots:
        if x < 0 or y < 0 or x + w > full.size[0] or y + h > full.size[1]:
            continue
        if x < sx + sw and sx < x + w and y < sy + sh and sy < y + h:
            continue
        diff = ImageStat.Stat(ImageChops.difference(full.crop((x, y, x + w, y + h)), tmpl))
        out.append((diff.mean[0], x, y))
    return sorted(out)[:10]


def _raster(objs, frame, page, doc_page) -> list[Finding]:
    """Pictures on a page drawn in lines, and where each was copied from: the place on the
    page that looks most like it (blurred, so a copy rendered at another resolution still
    matches), searched coarsely and then at 1 px/mm."""
    vector = sum(o.type == _PATH for o in objs)
    images = [o for o in objs if o.type == _IMAGE and _area(o.box) > (5 / 25.4 * 72) ** 2]
    if not images or vector < 20:
        return []
    from PIL import ImageFilter, ImageStat

    def render(px_mm):
        img = doc_page.render(scale=px_mm * 25.4 / 72, draw_annots=False).to_pil()
        return img.convert("L").filter(ImageFilter.GaussianBlur(1.5 * px_mm))

    coarse, fine = render(0.5), render(1.0)
    out = []
    for o in images:
        box = _mm(frame, o.box)
        ev = [("size_mm", f"{box[2]:.0f}x{box[3]:.0f}")]
        detail = "A picture on a sheet drawn in lines"
        t_fine = fine.crop(
            tuple(round(v) for v in (box[0], box[1], box[0] + box[2], box[1] + box[3]))
        )
        ink = 255 - ImageStat.Stat(t_fine).mean[0]
        if ink > 3 and box[2] > 4 and box[3] > 4:
            c = tuple(round(v * 0.5) for v in box)
            t_coarse = coarse.crop((c[0], c[1], c[0] + c[2], c[1] + c[3]))
            near = _search(coarse, t_coarse, c, 1)
            best = _search(
                fine,
                t_fine,
                tuple(round(v) for v in box),
                1,
                around=[(m, x * 2, y * 2) for m, x, y in near],
            )
            if best and best[0][0] < 0.4 * ink:
                score, sx, sy = best[0]
                ev += [("source_mm", f"{sx:.1f},{sy:.1f}"), ("score", f"{score / ink:.2f}")]
                detail += f", the same as the drawing at {sx:.0f}, {sy:.0f} mm"
        out.append(Finding("raster-patch", page, box, detail + ".", tuple(ev)))
    return out


def _annots(reader, frames, objs_by_page) -> list[Finding]:
    out = []
    for i, page in enumerate(reader.pages):
        annots = page.get("/Annots")
        for ref in annots.get_object() if annots is not None else []:
            a = ref.get_object()
            sub = a.get("/Subtype")
            if "/Rect" not in a:
                continue
            r = _numbers(a["/Rect"])
            box_pt = (min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3]))
            box = _mm(frames[i], box_pt)
            who = str(a.get("/T", "") or "")
            if sub == "/Redact":
                text = " ".join(
                    o.text.strip()
                    for o in objs_by_page[i]
                    if o.type == _TEXT and _inside(o.box, box_pt, 1.0)
                )
                said = f" over text: {text}" if text.strip() else ""
                out.append(
                    Finding(
                        "redaction-pending",
                        i,
                        box,
                        f"A redaction not yet applied{said}.",
                        (("author", who), ("subtype", "Redact"), ("text", text.strip())),
                    )
                )
                continue
            if sub not in ("/Square", "/Circle", "/Polygon"):
                continue
            ic = _numbers(a.get("/IC")) if a.get("/IC") is not None else []
            ca = float(a.get("/CA", 1.0))
            if len(ic) != 3 or ca < 0.9:
                continue
            _, s, _ = colorsys.rgb_to_hsv(*ic)
            if s >= 0.15:
                continue
            under = [
                o
                for o in objs_by_page[i]
                if _overlaps(o.box, box_pt)
                and o.type in (_TEXT, _PATH, _IMAGE)
                and _area(o.box) < _area(box_pt)
            ]
            if not under:
                continue
            words = " ".join(
                o.text.strip() for o in under if o.type == _TEXT and _inside(o.box, box_pt, 1.0)
            )
            said = f": {words}" if words.strip() else ""
            out.append(
                Finding(
                    "covering-markup",
                    i,
                    box,
                    f"An opaque filled {sub[1:].lower()} markup covers the drawing{said}.",
                    (
                        ("author", who),
                        ("fill", ",".join(f"{c:g}" for c in ic)),
                        ("opacity", f"{ca:g}"),
                        ("text", words.strip()),
                    ),
                )
            )
    return out


def _layers(reader, data, frames) -> list[Finding]:
    """Content on layers that are off when the file opens: rendered with them on and off."""
    root = reader.trailer["/Root"]
    ocp = root.get("/OCProperties")
    if ocp is None:
        return []
    d = ocp.get_object().get("/D")
    off = d.get_object().get("/OFF") if d is not None else None
    off = [o.get_object() for o in off.get_object()] if off is not None else []
    if not off:
        return []
    names = [str(o.get("/Name", "")) for o in off]
    pypdf = _pypdf()
    from pypdf.generic import ArrayObject, NameObject

    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    wd = writer._root_object["/OCProperties"].get_object()["/D"].get_object()
    wd[NameObject("/OFF")] = ArrayObject()
    buf = io.BytesIO()
    writer.write(buf)
    pdfium = _pdfium()
    from .flat import _mask, _regions

    shown, hidden = pdfium.PdfDocument(buf.getvalue()), pdfium.PdfDocument(data)
    out = []
    try:
        px_mm = 1.0
        for i in range(len(hidden)):
            a = shown[i].render(scale=px_mm * 25.4 / 72, draw_annots=False).to_pil()
            b = hidden[i].render(scale=px_mm * 25.4 / 72, draw_annots=False).to_pil()
            mask = _mask(a, b, threshold=48, saturation=0.45)
            for x0, y0, x1, y1 in _regions(mask, 1, 5):
                if x1 - x0 < 2 and y1 - y0 < 2:
                    continue
                out.append(
                    Finding(
                        "hidden-layer",
                        i,
                        (x0 / px_mm, y0 / px_mm, (x1 - x0) / px_mm, (y1 - y0) / px_mm),
                        f"Content on a layer that is off: {', '.join(names)}.",
                        (("layers off", ", ".join(names)),),
                    )
                )
    finally:
        shown.close()
        hidden.close()
    return out


_EOF = re.compile(rb"%%EOF[ \t\r\n]*")


def _revisions(data: bytes) -> list[int]:
    """The end of each saved revision: after each ``%%EOF`` that a ``startxref`` precedes."""
    ends: list[int] = []
    for m in _EOF.finditer(data):
        if data.rfind(b"startxref", 0, m.start()) > (ends[-1] if ends else -1):
            ends.append(m.end())
    return ends or [len(data)]


def _page_hashes(data: bytes) -> list[str]:
    import hashlib

    reader = _pypdf().PdfReader(io.BytesIO(data))
    out = []
    for p in reader.pages:
        c = p.get_contents()
        annots = p.get("/Annots")
        n = len(annots.get_object()) if annots is not None else 0
        out.append(
            hashlib.sha256((c.get_data() if c is not None else b"") + str(n).encode()).hexdigest()
        )
    return out


def _signed(reader, data) -> list[Finding]:
    out = []
    ends = _revisions(data)
    hashes = None
    for m in re.finditer(rb"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]", data):
        a, b, c, d = (int(v) for v in m.groups())
        covered = c + d
        if covered >= len(data.rstrip()) - 2:
            continue
        hashes = hashes or _page_hashes(data)
        try:
            before = _page_hashes(data[:covered])
        except Exception:  # the signed part doesn't read on its own
            before = []
        changed = [i for i, h in enumerate(hashes) if i >= len(before) or before[i] != h]
        later = sum(e > covered for e in ends)
        pages = ", ".join(str(i + 1) for i in changed) or "none"
        out.append(
            Finding(
                "edited-after-signing",
                -1,
                None,
                f"A signature covers the first {covered} of {len(data)} bytes; "
                f"{later} revision{'s' * (later != 1)} saved after it; pages "
                f"changed since: {pages}.",
                (
                    ("byte range", f"{a} {b} {c} {d}"),
                    ("pages changed", pages),
                    ("note", "the signature's cryptography is not checked"),
                ),
            )
        )
    return out


def _history(data: bytes) -> list[Finding]:
    ends = _revisions(data)
    if len(ends) < 2:
        return []
    out = []
    try:
        prev = _page_hashes(data[: ends[0]])
    except Exception:
        return []
    for n, end in enumerate(ends[1:], 2):
        try:
            now = _page_hashes(data[:end])
        except Exception:
            continue
        changed = [i for i, h in enumerate(now) if i >= len(prev) or prev[i] != h]
        out.append(
            Finding(
                "revision",
                -1,
                None,
                f"Revision {n} of {len(ends)} (saved over the one before) changes "
                f"page{'s' * (len(changed) != 1)} "
                f"{', '.join(str(i + 1) for i in changed) or 'none'}.",
                (("ends at byte", str(end)),),
            )
        )
        prev = now
    return out


def _date(text) -> datetime | None:
    """A PDF date, or None for none and for 2000-01-01 00:00, the date ictdesign's
    invariant files carry in place of one."""
    d = pdf_date(str(text or ""))
    return (
        None if d is None or (d.year, d.month, d.day, d.hour, d.minute) == (2000, 1, 1, 0, 0) else d
    )


def _metadata(reader) -> list[Finding]:
    info = reader.metadata or {}
    created = _date(info.get("/CreationDate"))
    modified = _date(info.get("/ModDate"))
    out = []
    if created and modified and modified < created:
        out.append(
            Finding(
                "metadata",
                -1,
                None,
                f"The file says it was modified ({modified:%Y-%m-%d}) before it "
                f"was created ({created:%Y-%m-%d}).",
                (("CreationDate", str(created)), ("ModDate", str(modified))),
            )
        )
    latest: datetime | None = None
    for page in reader.pages:
        annots = page.get("/Annots")
        for ref in annots.get_object() if annots is not None else []:
            a = ref.get_object()
            for key in ("/M", "/CreationDate"):
                d = pdf_date(str(a.get(key, "") or ""))
                if d and (latest is None or d > latest):
                    latest = d
    stamp = modified or created
    if latest and stamp and latest > stamp and (latest - stamp).total_seconds() > 3600:
        out.append(
            Finding(
                "metadata",
                -1,
                None,
                f"The file's date ({stamp:%Y-%m-%d}) is before a markup in it "
                f"({latest:%Y-%m-%d}): backdated, or the date was never updated.",
                (("file date", str(stamp)), ("latest markup", str(latest))),
            )
        )
    ids = reader.trailer.get("/ID")
    if (
        ids is not None
        and len(ids) == 2
        and bytes(ids[0].original_bytes) != bytes(ids[1].original_bytes)
        and created
        and modified
        and created == modified
    ):
        out.append(
            Finding(
                "metadata",
                -1,
                None,
                "The file's ID says it was changed since it was made, but its dates say not.",
                (("ID", "differs"),),
            )
        )
    return out


def _removed(objs, clean_objs, frame, page) -> list[Finding]:
    def key(o):
        s = _signature(o)
        return None if s is None else (s, round(o.box[0]), round(o.box[1]))

    have = {key(o) for o in objs}
    gone = [o for o in clean_objs if o.level == 0 and key(o) is not None and key(o) not in have]
    out = []
    for group in _clusters(gone, 10.0):
        box = (
            min(o.box[0] for o in group),
            min(o.box[1] for o in group),
            max(o.box[2] for o in group),
            max(o.box[3] for o in group),
        )
        words = " ".join(o.text.strip() for o in group if o.type == _TEXT)
        said = f": {words}" if words.strip() else ""
        out.append(
            Finding(
                "removed-content",
                page,
                _mm(frame, box),
                f"{len(group)} object{'s' * (len(group) != 1)} in the clean copy "
                f"{'are' if len(group) != 1 else 'is'} gone{said}.",
                (
                    ("objects", str(len(group))),
                    ("text", " | ".join(o.text.strip() for o in group if o.type == _TEXT)),
                ),
            )
        )
    return out


def _applied(objs: list[_Obj], frame: _Frame, page: int) -> list[Finding]:
    """Opaque black or white boxes in a form of their own with nothing under them, as Revu
    draws an applied redaction: the content is gone, so only the box is left to see."""
    out = []
    for f in sorted({o.form for o in objs if o.form >= 0}):
        inner = [o for o in objs if o.form == f]
        boxes = [o for o in inner if o.type == _PATH and o.filled and not o.stroked
                 and o.fill[3] >= 250 and _is_rect(o.shape)]  # fmt: skip
        if not boxes or any(o.type not in (_PATH, _TEXT, _FORM) for o in inner):
            continue
        if any(o.type == _PATH and o not in boxes for o in inner):
            continue
        for o in boxes:
            _, sat, v = colorsys.rgb_to_hsv(*(c / 255 for c in o.fill[:3]))
            if sat >= 0.15 or 0.25 <= v <= 0.85 or _area(o.box) < (3 / 25.4 * 72) ** 2:
                continue
            if any(p.type in (_TEXT, _PATH, _IMAGE) and p.form != f and _inside(p.box, o.box)
                   and _area(p.box) < _area(o.box) * 0.98 for p in objs[: o.n]):  # fmt: skip
                continue  # content underneath: _covered reports it
            color = "black" if v < 0.25 else "white"
            out.append(Finding(
                "redaction-applied", page, _mm(frame, o.box),
                f"A {color} box in a form of its own with nothing under it, as an applied "
                "redaction leaves; what it removed needs the clean copy.",
                (("fill", "#{:02x}{:02x}{:02x}".format(*o.fill[:3])), ("form", str(f))),
            ))  # fmt: skip
    return out


def _stamps(data: bytes, reader, frames, objs_by_page) -> list[Finding]:
    """Pasted copies inside markups not yet flattened, such as Snapshot stamps: each
    markup's appearance drawn into a copy of the page, then checked as a form."""
    from .flat import flatten

    pages = [i for i, p in enumerate(reader.pages) if p.get("/Annots") is not None]
    if not pages:
        return []
    try:
        flat = flatten(data)
    except Exception:  # a markup whose appearance can't be drawn into the page
        return []
    doc = _pdfium().PdfDocument(flat)
    out = []
    try:
        for i in pages:
            before = len({o.form for o in objs_by_page[i] if o.form >= 0})
            objs = _objects(doc[i])
            forms = sorted({o.form for o in objs if o.form > before})
            if not forms:
                continue
            found = _form_copies(objs, _signatures(objs), forms, frames[i], i, "in a markup")
            annots = reader.pages[i].get("/Annots").get_object()
            for f in found:
                x, y, w, h = f.box_mm  # type: ignore[misc]
                ev = list(f.evidence)
                for ref in annots:
                    a = ref.get_object()
                    if "/Rect" not in a:
                        continue
                    ax, ay, aw, ah = _mm(frames[i], _norm(_numbers(a["/Rect"])))
                    if ax <= x + w / 2 <= ax + aw and ay <= y + h / 2 <= ay + ah:
                        ev += [("markup", str(a.get("/Subtype", ""))[1:]),
                               ("subject", str(a.get("/Subj", "") or "")),
                               ("author", str(a.get("/T", "") or ""))]  # fmt: skip
                        break
                what = dict(ev).get("subject") or dict(ev).get("markup") or "markup"
                out.append(Finding(f.kind, i, f.box_mm,
                                   f.detail.replace("in a markup.", f"in a {what} markup."),
                                   tuple(ev)))  # fmt: skip
    finally:
        doc.close()
    return out


def _norm(r):
    return (min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3]))


def _places(reader) -> list[tuple[str, str]]:
    """Every place outside the page content that holds text: (where, text)."""
    out: list[tuple[str, str]] = []
    for k, v in (reader.metadata or {}).items():
        out.append((f"document {k[1:]}", str(v)))
    meta = reader.trailer["/Root"].get("/Metadata")
    if meta is not None:
        out.append(("XMP metadata", meta.get_object().get_data().decode("utf-8", "replace")))

    def walk(items):
        for it in items:
            if isinstance(it, list):
                walk(it)
            else:
                out.append(("bookmarks", str(it.title)))

    with contextlib.suppress(Exception):  # a broken outline
        walk(reader.outline)
    try:
        for name, contents in reader.attachments.items():
            out.append(("attachment name", name))
            for c in contents:
                if len(c) < 5_000_000:
                    out.append((f"attachment {name}", c.decode("utf-8", "replace")))
    except Exception:  # a broken attachment tree
        pass
    for i, page in enumerate(reader.pages):
        annots = page.get("/Annots")
        for ref in annots.get_object() if annots is not None else []:
            a = ref.get_object()
            for key in ("/Contents", "/T", "/Subj", "/RC", "/OverlayText"):
                if a.get(key):
                    out.append((f"markup {key[1:]} on page {i + 1}", str(a[key])))
    for name in getattr(reader, "named_destinations", {}) or {}:
        out.append(("named destination", str(name)))
    return out


def _residue(reader, removed: list[Finding]) -> list[Finding]:
    """Text removed from a page (by a redaction) that is still elsewhere in the file."""
    texts = []
    for f in removed:
        for t in dict(f.evidence).get("text", "").split(" | "):
            t = t.strip()
            if len(t) >= 3 and not t.isdigit() and t not in texts:
                texts.append(t)
    if not texts:
        return []
    out = []
    places = _places(reader)
    for t in texts:
        low = t.lower()
        hits = sorted({where for where, text in places if low in text.lower()})
        if hits:
            out.append(Finding(
                "redaction-residue", -1, None,
                f"Text removed from the page is still in the file: {t!r}, in "
                f"{', '.join(hits)}.",
                (("text", t), ("where", "; ".join(hits))),
            ))  # fmt: skip
    return out


def _hidden_parts(doc_page, frame, page_map, page) -> list[Finding]:
    """Parts whose box is blank or solid now, against the other parts of their kind."""
    px_mm = 2.0
    img = doc_page.render(scale=px_mm * 25.4 / 72, draw_annots=False).to_pil().convert("RGB")
    hsv = img.convert("HSV")
    ink = {}
    for part in page_map.parts:
        x, y, w, h = part.box_mm
        if w < 3 or h < 3:
            continue
        box = tuple(round(v * px_mm) for v in (x + 0.5, y + 0.5, x + w - 0.5, y + h - 0.5))
        rgb, hs = img.crop(box).get_flattened_data(), hsv.crop(box).get_flattened_data()
        dark = sum(1 for p, q in zip(rgb, hs, strict=True) if sum(p) < 300 and q[1] < 60)
        ink[part.id] = (part, dark / max(1, len(rgb)))
    out = []
    kinds: dict[str, list[float]] = {}
    for part, f in ink.values():
        kinds.setdefault(part.kind, []).append(f)
    for part, f in ink.values():
        others = sorted(kinds[part.kind])
        mid = others[len(others) // 2]
        if len(others) >= 3 and f < 0.25 * mid:
            how = "blank"
        elif f > 0.6 and mid < 0.4:
            how = "solid"
        else:
            continue
        out.append(
            Finding(
                "part-hidden",
                page,
                part.box_mm,
                f"Part {part.id} is {how} where the part map puts it.",
                (("ink", f"{f:.3f}"), (f"median {part.kind}", f"{mid:.3f}")),
            )
        )
    return out


def _sealed(data: bytes, pm) -> list[Finding]:
    """The pages whose drawing no longer matches the part map's seal, and their parts."""
    from .seal import check_seal

    out = []
    for b in check_seal(data, pm):
        page = pm.page(b.page)
        out.append(Finding(
            "seal-broken", b.page, None,
            f"Page {b.page + 1} differs from its seal "
            f"({b.sealed} objects sealed, {b.now} now); changed: "
            f"{', '.join(b.parts) or 'none'}.",
            (("objects sealed", str(b.sealed)), ("objects now", str(b.now)),
             ("parts changed", ", ".join(b.parts))),
        ))  # fmt: skip
        for pid in b.parts:
            q = page.part(pid) if page is not None else None
            if q is not None:
                out.append(Finding("part-changed", b.page, q.box_mm,
                                   f"Part {pid}'s drawing differs from its seal.",
                                   (("part", pid), ("kind", q.kind))))  # fmt: skip
    return out


_SECRET = ("redaction-leak", "white-out", "covered-content", "redaction-pending",
           "covering-markup", "removed-content", "redaction-residue")  # fmt: skip


def _masked(f: Finding) -> Finding:
    """The finding with the text it names replaced, for a report to share."""
    if f.kind not in _SECRET:
        return f
    ev = dict(f.evidence)
    pieces = [t for t in ev.get("text", "").split(" | ") if t.strip()]
    if not pieces:
        return f
    detail = f.detail
    joined = " ".join(pieces)
    hide = [joined, *sorted(pieces, key=len, reverse=True)]
    for t in hide:
        detail = detail.replace(t, f"[masked, {len(t)} characters]")
    evidence = tuple((k, "[masked]" if k == "text" else v) for k, v in f.evidence)
    return Finding(f.kind, f.page, f.box_mm, detail, evidence)


def check_integrity(
    pdf: bytes | str | Path,
    *,
    clean: bytes | str | Path | None = None,
    part_map: bool = True,
    mask: bool = False,
) -> list[Finding]:
    """The signs that ``pdf`` was changed after it was drawn, page by page, then those about
    the whole file.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    clean
        The same set as drawn, before any markup; adds ``removed-content``, and
        ``redaction-residue`` for removed text still in the file elsewhere.
    part_map
        Whether to use the part map the file carries (``draw.partmap``): it adds
        ``part-hidden``, finds pasted copies outside forms and checks the map's seal.
    mask
        Whether to leave the text under redactions and covers out of the findings, for a
        report to share: each piece becomes ``[masked, N characters]``.

    Returns
    -------
    list[Finding]
        The findings.

    Raises
    ------
    MarkupError
        If a file can't be read.
    """
    from .partmap import read_part_map

    pdfium = _pdfium()
    reader, data = _open(pdf)
    pm = read_part_map(data) if part_map else None
    frames = [_Frame(p) for p in reader.pages]
    doc = pdfium.PdfDocument(data)
    clean_doc = None
    if clean is not None:
        _, clean_data = _open(clean)
        clean_doc = pdfium.PdfDocument(clean_data)
    found: list[Finding] = []
    objs_by_page = []
    try:
        for i in range(len(doc)):
            frame = frames[i]
            objs = _objects(doc[i])
            objs_by_page.append(objs)
            found += _covered(objs, frame, i)
            found += _applied(objs, frame, i)
            pm_page = next((p for p in pm.pages if p.index == i), None) if pm else None
            parts_pt = None
            if pm_page is not None:
                parts_pt = []
                for q in pm_page.parts:
                    x, y, w, h = q.box_mm
                    a, b = frame.unpoint(x, y + h)
                    c, d = frame.unpoint(x + w, y)
                    parts_pt.append((min(a, c) - 2, min(b, d) - 2, max(a, c) + 2, max(b, d) + 2))
            found += _pasted(objs, frame, i, parts_pt)
            found += _raster(objs, frame, i, doc[i])
            if clean_doc is not None and i < len(clean_doc):
                found += _removed(objs, _objects(clean_doc[i]), frame, i)
            if pm_page is not None:
                found += _hidden_parts(doc[i], frame, pm_page, i)
    finally:
        doc.close()
        if clean_doc is not None:
            clean_doc.close()
    found += _annots(reader, frames, objs_by_page)
    found += _stamps(data, reader, frames, objs_by_page)
    found += _residue(reader, [f for f in found if f.kind == "removed-content"])
    found += _layers(reader, data, frames)
    found += _signed(reader, data)
    found += _history(data)
    found += _metadata(reader)
    if pm is not None:
        found += _sealed(data, pm)
    if mask:
        found = [_masked(f) for f in found]
    found.sort(key=lambda f: (f.page < 0, f.page, f.box_mm or (0, 0, 0, 0), f.kind))
    return found
