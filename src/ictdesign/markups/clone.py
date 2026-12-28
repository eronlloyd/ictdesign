"""Copying the markups on one drawing set onto others: the same comments on the next issue of a
set, on the sets of the other buildings drawn alike, or on a half-size copy.

``clone_markups`` takes the marked-up PDF and the PDF to put its markups on, and pairs their pages
by sheet number (as ``Markup.sheet`` names them), so that a sheet keeps its markups when others were
added before it. Each markup is copied whole, not redrawn: its look, author, dates, custom columns,
layer, measurement, status and replies are those of the first file, and a viewer edits it as before.
It lands at the same place on the sheet. On a page of the same shape in another size it is scaled
with the sheet, and a measurement keeps its real length; on a page turned another way it turns too.

A markup keeps its id (``NM``), so one that a set already has is not copied again. What was not
copied is in ``Clone.left``, with the reason. The place is that on the sheet, not in the design: if
the plan moved between two issues, look at whether the markup still points at what it was about.
Flattened markups are part of the page's drawing and can't be copied.

>>> from ictdesign.markups import clone_markups, read_markups, sample_pdf
>>> other = clone_markups(sample_pdf(), sample_pdf(marked=False))
>>> len(other.copied), other.left
(1, ())
>>> [(m.sheet, m.kind, m.author, m.status) for m in read_markups(other.pdf)]
[('T-101', 'cloud', 'J. Reviewer', 'Accepted')]
>>> [why for _, why in clone_markups(sample_pdf(), other.pdf).left]
['already there']

Needs ``pypdf`` (``pip install ictdesign[markups]``).
"""

import hashlib
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .read import (
    _NOT_MARKUPS,
    Markup,
    MarkupError,
    _Frame,
    _layer,
    _numbers,
    _open,
    _pypdf,
    _sheet_names,
    _str,
    read_markups,
)

__all__ = ["Clone", "clone_markups"]

SAME_SIZE = 0.000001  # a scale this near to 1 is a page of the same size
SHAPE_TOL = 0.01  # how far the width and height of two pages may scale apart: 1 percent
# Entries that point at something else in the first file, made again in the other
_LINKS = ("/P", "/Parent", "/Popup", "/IRT", "/OC", "/StructParent", "/StructParents")
_COORDS = ("/Vertices", "/L", "/QuadPoints", "/CL")

Matrix = tuple[float, float, float, float, float, float]


@dataclass(frozen=True, slots=True)
class Clone:
    """What ``clone_markups`` made: the other set's ``pdf`` with the markups on it, the markups
    ``copied`` (as they are in the first file), and those ``left`` out, each with the reason."""

    pdf: bytes
    copied: tuple[Markup, ...]
    left: tuple[tuple[Markup, str], ...]


def _reader(source: bytes | str | Path) -> Any:
    reader, _ = _open(source)
    if reader.is_encrypted:
        try:
            opened = reader.decrypt("")
        except Exception:  # a cipher that needs another package
            opened = 0
        if not opened:
            raise MarkupError("The PDF is encrypted; save a copy without its password.")
    return reader


def _keys(names: Iterable[str]) -> list[tuple[str, int]]:
    """Each page's sheet name and which of the pages with that name it is."""
    seen: dict[str, int] = {}
    out = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append((name, seen[name]))
    return out


def _fit(a: _Frame, b: _Frame) -> Matrix | None:
    """From a page's own points to another's, for the same place on the sheet as shown; None when
    the pages are of different shapes."""
    (aw, ah), (bw, bh) = a.size_pt, b.size_pt
    sx, sy = bw * b.k / (aw * a.k), bh * b.k / (ah * a.k)
    if abs(sx / sy - 1) > SHAPE_TOL:
        return None

    def to(x: float, y: float) -> tuple[float, float]:
        u, v = a.point(x, y)
        return b.unpoint(u * sx, v * sy)

    (e, f), (px, py), (qx, qy) = to(0, 0), to(1, 0), to(0, 1)
    m = (px - e, py - f, qx - e, qy - f, e, f)
    return (round(m[0], 9), round(m[1], 9), round(m[2], 9), round(m[3], 9),
            round(m[4], 6), round(m[5], 6))  # fmt: skip


def _box(m: Matrix, box: Iterable[float]) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = box
    a, b, c, d, e, f = m
    pts = [(a * x + c * y + e, b * x + d * y + f) for x in (x0, x1) for y in (y0, y1)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


class _Move:
    """Puts copied annotations where they go on a page, by a matrix from the first page's points."""

    def __init__(self, m: Matrix) -> None:
        a, b, c, d, _, _ = self.m = m
        self.scale = abs(a * d - b * c) ** 0.5
        self.still = m == (1, 0, 0, 1, 0, 0)
        self.turn = tuple(round(v / self.scale) for v in m[:4])
        self.turned: set[int] = set()  # appearances done, as two markups may share one

    def _flat(self, values: Any) -> Any:
        from pypdf.generic import ArrayObject, FloatObject

        a, b, c, d, e, f = self.m
        n = _numbers(values)
        out = []
        for x, y in zip(n[::2], n[1::2], strict=False):
            out += [a * x + c * y + e, b * x + d * y + f]
        return ArrayObject(FloatObject(round(v, 4)) for v in out)

    def __call__(self, annot: Any) -> None:
        from pypdf.generic import (
            ArrayObject,
            DictionaryObject,
            FloatObject,
            NameObject,
            TextStringObject,
        )

        if self.still:
            return
        rect = _numbers(annot.get("/Rect"))
        if len(rect) == 4:
            x0, x1 = sorted((rect[0], rect[2]))
            y0, y1 = sorted((rect[1], rect[3]))
            outer = _box(self.m, (x0, y0, x1, y1))
            annot[NameObject("/Rect")] = ArrayObject(FloatObject(round(v, 4)) for v in outer)
            rd = _numbers(annot.get("/RD"))
            if len(rd) == 4:
                inner = _box(self.m, (x0 + rd[0], y0 + rd[1], x1 - rd[2], y1 - rd[3]))
                gaps = (inner[0] - outer[0], inner[1] - outer[1],
                        outer[2] - inner[2], outer[3] - inner[3])  # fmt: skip
                annot[NameObject("/RD")] = ArrayObject(FloatObject(round(v, 4)) for v in gaps)
        for key in _COORDS:
            if key in annot:
                annot[NameObject(key)] = self._flat(annot[key])
        if "/InkList" in annot:
            strokes = annot["/InkList"].get_object()
            annot[NameObject("/InkList")] = ArrayObject(self._flat(s) for s in strokes)
        if self.turn != (1, 0, 0, 1) and "/AP" in annot:
            for look in annot["/AP"].get_object().values():
                self._turn(look.get_object())
        if abs(self.scale - 1) < SAME_SIZE:
            return
        for key in ("/LL", "/LLE", "/LLO"):  # a dimension's extension lines
            if key in annot:
                annot[NameObject(key)] = FloatObject(round(float(annot[key]) * self.scale, 4))
        style = annot.get("/BS")
        if style is not None:
            style = style.get_object()
            width = float(style.get("/W", 1))
            style = DictionaryObject(style)  # a style may be shared with another markup
            style[NameObject("/W")] = FloatObject(round(width * self.scale, 4))
            annot[NameObject("/BS")] = style
        if "/DA" in annot:  # the size a viewer sets the text in when it is edited
            text = re.sub(r"([\d.]+)(\s+Tf)", lambda t: f"{float(t[1]) * self.scale:g}{t[2]}",
                          _str(annot["/DA"]))  # fmt: skip
            annot[NameObject("/DA")] = TextStringObject(text)
        if "/Measure" in annot:
            annot[NameObject("/Measure")] = self._measure(annot["/Measure"].get_object())

    def _turn(self, look: Any) -> None:
        """Turns an appearance: a viewer only fits its box to the ``Rect``. One with states holds
        an appearance for each."""
        from pypdf.generic import ArrayObject, FloatObject, NameObject

        if "/BBox" not in look:
            for state in look.values():
                if hasattr(state := state.get_object(), "values"):
                    self._turn(state)
            return
        if id(look) in self.turned:
            return
        self.turned.add(id(look))
        a, b, c, d, e, f = _numbers(look.get("/Matrix")) or (1, 0, 0, 1, 0, 0)
        p, q, r, s = self.turn
        look[NameObject("/Matrix")] = ArrayObject(FloatObject(v) for v in (
            a * p + b * r, a * q + b * s, c * p + d * r, c * q + d * s, e * p + f * r,
            e * q + f * s))  # fmt: skip

    def _measure(self, measure: Any) -> Any:
        """The measurement's scale for a page of another size: the first factor along each axis
        turns points into a real length."""
        from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject

        out = DictionaryObject(measure)
        for axis in ("/X", "/Y"):
            steps = measure.get(axis)
            steps = steps.get_object() if steps is not None else None
            if not steps:
                continue
            first = DictionaryObject(steps[0].get_object())
            first[NameObject("/C")] = FloatObject(float(first.get("/C", 1)) / self.scale)
            out[NameObject(axis)] = ArrayObject([first, *steps[1:]])
        return out


def _on_layer(writer: Any, name: str) -> Any:
    """The layer of a name in a file, made when it has none."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    root = writer._root_object
    if "/OCProperties" not in root:
        root[NameObject("/OCProperties")] = DictionaryObject({
            NameObject("/OCGs"): ArrayObject(), NameObject("/D"): DictionaryObject()})  # fmt: skip
    layers = root["/OCProperties"].get_object()
    if "/OCGs" not in layers:
        layers[NameObject("/OCGs")] = ArrayObject()
    groups = layers["/OCGs"].get_object()
    for ref in groups:
        if _str(ref.get_object().get("/Name")) == name:
            return ref
    ref = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/OCG"), NameObject("/Name"): TextStringObject(name),
    }))  # fmt: skip
    groups.append(ref)
    if "/D" not in layers:
        layers[NameObject("/D")] = DictionaryObject()
    shown = layers["/D"].get_object()
    if "/Order" not in shown:
        shown[NameObject("/Order")] = ArrayObject()
    shown["/Order"].get_object().append(ref)  # so that a viewer lists it
    return ref


def _name(annot: Any, page: int, nth: int) -> str:
    """A markup's id, or one made from what it is, so that it is known again the next time."""
    if name := _str(annot.get("/NM")):
        return name
    said = "|".join(_str(annot.get(k)) for k in ("/Subtype", "/Rect", "/Contents", "/T", "/M"))
    return hashlib.sha256(f"{page}|{nth}|{said}".encode()).hexdigest()[:16].upper()


def _is_answer(annot: Any) -> bool:
    """Whether an annotation on another is a reply, not a piece of the same markup."""
    return bool(annot.get("/RT", "/R") == "/R" and annot.get("/Subtype") == "/Text")


def clone_markups(source: bytes | str | Path, target: bytes | str | Path, *,
                  markups: Iterable[Markup] | None = None, by: Literal["sheet", "page"] = "sheet",
                  sheets: Mapping[str, str] | None = None, replies: bool = True
                  ) -> Clone:  # fmt: skip
    """The PDF ``target`` with the markups of ``source`` on it, at the same places on the same
    sheets. Neither file is changed.

    Parameters
    ----------
    source
        The marked-up PDF's bytes or path.
    target
        The bytes or path of the PDF to put them on. The markups it has stay.
    markups
        The markups to copy, from ``read_markups(source)``; all of them by default.
    by
        Which pages belong together: those with the same ``sheet`` number, or the same ``page``
        counted from the start, for files that don't say their sheet numbers.
    sheets
        The sheets that have another number in ``target``, as ``{"T-101": "T-201"}``. The
        others keep theirs.
    replies
        Whether to copy the replies and the review status. Without them each markup starts open.

    Returns
    -------
    Clone
        The PDF, the markups copied, and those left out with the reason.

    Raises
    ------
    MarkupError
        If a file can't be read or is encrypted, ``by`` is something else, or ``sheets`` names a
        sheet that isn't in its file.

    Examples
    --------
    >>> from ictdesign.markups import label_pages, sample_pdf
    >>> second_floor = label_pages(sample_pdf(marked=False), ["T-201"])
    >>> done = clone_markups(sample_pdf(), second_floor)
    >>> [(m.sheet, why) for m, why in done.left]
    [('T-101', 'no sheet T-101 in the other set')]
    >>> done = clone_markups(sample_pdf(), second_floor, sheets={"T-101": "T-201"})
    >>> [m.sheet for m in read_markups(done.pdf)]
    ['T-201']
    """
    from pypdf.generic import ArrayObject, NameObject, TextStringObject

    if by not in ("sheet", "page"):
        raise MarkupError(f"Pages are paired by sheet or by page, not {by!r}.")
    first, other = _reader(source), _reader(target)
    names, other_names = _sheet_names(first), _sheet_names(other)
    renamed = dict(sheets or {})
    for name, there in renamed.items():
        for one, known in ((name, names), (there, other_names)):
            if one not in known:
                raise MarkupError(f"There is no sheet {one}; there are {', '.join(known)}.")
    pages = {key: i for i, key in enumerate(_keys(other_names))}
    wanted = None if markups is None else {(m.page, m.number) for m in markups}
    todo = [m for m in read_markups(source) if wanted is None or (m.page, m.number) in wanted]
    writer = _pypdf().PdfWriter(clone_from=other)
    copied: list[Markup] = []
    left: list[tuple[Markup, str]] = []
    keys = _keys(names)
    for i in sorted({m.page for m in todo}):
        here = [m for m in todo if m.page == i]
        name, nth = keys[i]
        there = renamed.get(name, name)
        j = pages.get((there, nth)) if by == "sheet" else i if i < len(writer.pages) else None
        if j is None:
            what = f"sheet {there}" if by == "sheet" else f"page {i + 1}"
            left += [(m, f"no {what} in the other set") for m in here]
            continue
        page = writer.pages[j]
        fit = _fit(_Frame(first.pages[i]), _Frame(page))
        if fit is None:
            left += [(m, f"sheet {other_names[j]} has another shape in the other set")
                     for m in here]  # fmt: skip
            continue
        move = _Move(fit)
        on_page = page.get("/Annots")
        on_page = on_page.get_object() if on_page is not None else ArrayObject()
        have = {_str(a.get_object().get("/NM")) for a in on_page} - {""}
        refs = list(first.pages[i]["/Annots"].get_object())
        on: dict[object, list[Any]] = {}  # annotations by the one they answer or belong to
        roots = []
        for ref in refs:
            a = ref.get_object()
            if a.get("/Subtype") in _NOT_MARKUPS:
                continue
            irt = a.raw_get("/IRT") if "/IRT" in a else None
            if irt is None:
                roots.append(ref)
            else:
                on.setdefault(getattr(irt, "idnum", None), []).append(ref)

        def put(ref: Any, parent: Any, page: Any = page, on_page: Any = on_page,
                move: _Move = move, on: dict[object, list[Any]] = on, name: str = ""
                ) -> None:  # fmt: skip
            """One annotation, its pop-up window and those on it."""
            a = ref.get_object()
            new = a.clone(writer, ignore_fields=_LINKS)
            at = new.indirect_reference or writer._add_object(new)
            move(new)
            new[NameObject("/P")] = page.indirect_reference
            if name:
                new[NameObject("/NM")] = TextStringObject(name)
            if parent is not None:
                new[NameObject("/IRT")] = parent
            if layer := _layer(a.get("/OC")):
                new[NameObject("/OC")] = _on_layer(writer, layer)
            on_page.append(at)
            window = a.get("/Popup")
            window = window.get_object() if window is not None else None
            if window:
                shown = window.clone(writer, ignore_fields=_LINKS)
                shown_at = shown.indirect_reference or writer._add_object(shown)
                move(shown)
                shown[NameObject("/P")] = page.indirect_reference
                shown[NameObject("/Parent")] = at
                new[NameObject("/Popup")] = shown_at
                on_page.append(shown_at)
            for answer in on.pop(getattr(ref, "idnum", None), []):
                if replies or not _is_answer(answer.get_object()):
                    put(answer, at)

        for m in here:
            ref = roots[m.number - 1]
            name = _name(ref.get_object(), i, m.number)
            if name in have:
                left.append((m, "already there"))
                continue
            put(ref, None, name=name)
            copied.append(m)
        page[NameObject("/Annots")] = on_page
    out = io.BytesIO()
    writer.write(out)
    return Clone(out.getvalue(), tuple(copied), tuple(left))
