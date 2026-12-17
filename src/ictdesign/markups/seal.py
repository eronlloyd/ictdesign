"""The part map seal: a fingerprint of each page's drawing and of each part's, written into the
part map when ictdesign draws the PDF, so any later change to the drawing is found exactly,
with the parts it touched (#739 phase 3).

The fingerprint is taken from what is drawn, not from the file's bytes, so a viewer that
saves the file again (recompressing or rewriting its streams) keeps it, while an edit to the
drawing breaks it. Each page's seal is a SHA-256 over every line, shape, text and picture on
the page, in any order, each by its kind, its box (to 0.25 pt), its outline, colors and text;
a part's seal is the same over the objects whose middle lies in the part's box. Objects drawn
in a saturated color are taken as markup and left out (``find_flattened`` finds those), so a
reviewer's red cloud burned into the page doesn't break it, while black and white edits do.

The seal is a fingerprint, not a signature: anyone who can write a PDF can write a new part
map with a new seal. It shows that a drawing changed since ictdesign wrote it, not who
changed it. ``draw.pdf.pdf_pages`` seals every part map it embeds unless ``seal=False``, when
``ictdesign[markups]`` is installed; ``check_integrity`` checks it.

>>> from ictdesign.markups import read_part_map, synth
>>> from ictdesign.markups.seal import check_seal
>>> s = synth(7)
>>> page = read_part_map(s.clean).pages[0]
>>> len(page.seal), page.objects > 0, all(p.seal for p in page.parts)
(64, True, True)
>>> check_seal(s.pdf, read_part_map(s.pdf))
[]
"""

import colorsys
import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

from ..draw.partmap import PartMap

__all__ = ["METHOD", "Broken", "check_seal", "fingerprint", "seal"]

METHOD = "ictdesign-seal-1"  # changes whenever the same drawing would give another seal
_Q = 4.0  # quarter points


@dataclass(frozen=True, slots=True)
class Broken:
    """A page whose drawing no longer matches its seal: the ``page`` (from 0), the number of
    objects sealed and found now, and the ids of the ``parts`` whose own seal is broken."""

    page: int
    sealed: int
    now: int
    parts: tuple[str, ...]


def _q(v: float) -> int:
    return round(v * _Q)


def _markup_color(rgba) -> bool:
    _, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgba[:3]))
    return s > 0.4 and v > 0.25


def _key(o) -> str | None:
    """One object's fingerprint, or None for one left out (markup colored, or empty)."""
    from .integrity import _IMAGE, _PATH, _TEXT

    if o.type == _PATH:
        if (o.filled and _markup_color(o.fill)) or (o.stroked and _markup_color(o.stroke)):
            return None
        shape = ";".join(f"{t},{_q(x)},{_q(y)}" for t, x, y in o.shape)
        paint = (f"f{o.fill[:3]}" if o.filled else "") + (f"s{o.stroke[:3]}" if o.stroked else "")
        body = f"p|{paint}|{shape}"
    elif o.type == _TEXT:
        if not o.text.strip() or _markup_color(o.fill):
            return None
        body = f"t|{o.text.strip()}|{_q(o.size)}"
    elif o.type == _IMAGE:
        body = "i"
    else:
        return None
    x0, y0, x1, y1 = (_q(v) for v in o.box)
    return f"{body}|{x0},{y0},{x1},{y1}"


def _hash(keys: list[str]) -> str:
    h = hashlib.sha256(METHOD.encode())
    for k in sorted(keys):
        h.update(k.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def fingerprint(pdf: bytes | str | Path, part_map: PartMap) -> dict:
    """Each page's fingerprint: page index -> (seal, object count, {part id: seal}).

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    part_map
        Its part map, for the parts' boxes.

    Returns
    -------
    dict
        The fingerprints of the pages the map lists.
    """
    from .integrity import _objects
    from .read import _Frame, _open, _pdfium

    reader, data = _open(pdf)
    doc = _pdfium().PdfDocument(data)
    out = {}
    try:
        for page in part_map.pages:
            if not 0 <= page.index < len(doc):
                continue
            frame = _Frame(reader.pages[page.index])
            keyed = [(o, k) for o in _objects(doc[page.index]) if (k := _key(o)) is not None]
            parts = {}
            for part in page.parts:
                x, y, w, h = part.box_mm
                a, b = frame.unpoint(x, y + h)
                c, d = frame.unpoint(x + w, y)
                x0, y0, x1, y1 = min(a, c), min(b, d), max(a, c), max(b, d)
                mine = [k for o, k in keyed if x0 <= (o.box[0] + o.box[2]) / 2 <= x1
                        and y0 <= (o.box[1] + o.box[3]) / 2 <= y1]  # fmt: skip
                parts[part.id] = _hash(mine)
            out[page.index] = (_hash([k for _, k in keyed]), len(keyed), parts)
    finally:
        doc.close()
    return out


def seal(pdf: bytes | str | Path, part_map: PartMap) -> PartMap:
    """The part map with each page and part sealed against the drawing in ``pdf``.

    Parameters
    ----------
    pdf
        The PDF as drawn, its bytes or path.
    part_map
        Its part map.

    Returns
    -------
    PartMap
        The same map, with ``seal`` and ``objects`` on each page and ``seal`` on each part.
    """
    prints = fingerprint(pdf, part_map)
    pages = []
    for p in part_map.pages:
        if p.index not in prints:
            pages.append(p)
            continue
        page_seal, count, parts = prints[p.index]
        sealed = tuple(replace(q, seal=parts.get(q.id, "")) for q in p.parts)
        pages.append(replace(p, seal=page_seal, objects=count, parts=sealed))
    return replace(part_map, pages=tuple(pages))


def check_seal(pdf: bytes | str | Path, part_map: PartMap | None) -> list[Broken]:
    """The pages of ``pdf`` whose drawing no longer matches the seal in ``part_map``, with
    the parts whose own seal is broken. Pages without a seal are skipped.

    Parameters
    ----------
    pdf
        The PDF's bytes or path.
    part_map
        The part map it carries (``read_part_map``), or None.

    Returns
    -------
    list[Broken]
        The broken pages, in order; empty when every sealed page matches.
    """
    if part_map is None or not any(p.seal for p in part_map.pages):
        return []
    prints = fingerprint(pdf, part_map)
    out = []
    for p in part_map.pages:
        if not p.seal or p.index not in prints:
            continue
        page_seal, count, parts = prints[p.index]
        if page_seal == p.seal:
            continue
        changed = tuple(q.id for q in p.parts if q.seal and parts.get(q.id) != q.seal)
        out.append(Broken(p.index, p.objects, count, changed))
    return out
