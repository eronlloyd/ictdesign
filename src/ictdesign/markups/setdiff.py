"""What changed between two issues of a drawing set, from any two PDFs: the sheets that came and
went, and on the others each place that differs, with the words there before and after.

``diff_sets`` pairs the pages by sheet number (as ``Markup.sheet`` names them), so an inserted sheet
does not throw off the rest. A PDF that doesn't name its pages is searched for the number in each
title block, and pages with none are paired by the words on them, in order.
Each pair is compared as it looks, whatever program drew it: ink only on the new sheet was *added*,
ink only on the old one was *removed*, and a place with both is *changed*. Live markups are not
compared, only the drawing under them. ``SetDiff.pdf`` draws the result over the sheets, the old in
blue and the new in red, and ``SetDiff.marked`` puts a cloud on the new set at each change, both as
real annotations that a PDF editor lists.

It compares how the sheets look, so it can't say that a cabinet moved, only that ink went here and
came there. For drawings made with this library, ``draw.diff`` compares the shapes themselves. The
words are compared as well, so a digit or a minus sign is found however small, but not where the
letters are lines or a picture. A whole drawing plotted up to 3 mm out of place is lined up first,
by its words; a plan shifted within its sheet, or a scan, differs everywhere.

>>> from ictdesign.markups import diff_sets
>>> from ictdesign.draw import Drawing, Rect, Text
>>> from ictdesign.draw.pdf import pdf_pages
>>> def sheet(*more):
...     return Drawing(view=(0, 0, 279.4, 215.9), units="mm", anchor="T-101").add(
...         Rect(40, 45, 40, 20, stroke="#000"), *more)
>>> old = pdf_pages([sheet(Text(60, 90, "2 RACKS", 5))])
>>> new = pdf_pages([sheet(Text(60, 90, "3 RACKS", 5), Rect(150, 120, 30, 20, stroke="#000"))])
>>> found = diff_sets(old, new)
>>> [(c.status, c.before, c.after) for c in found.sheets[0].changes]
[('changed', '2 RACKS', '3 RACKS'), ('added', '', '')]

Needs ``ictdesign[markups]``; ``SetDiff.pdf`` also needs ``ictdesign[pdf]``.
"""

import io
import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Literal

from ..draw.diff import CHANGED, NEW, OLD
from .flat import _box_px, _groups
from .read import Box, MarkupError, _Frame, _open, _pdfium, _pypdf, _sheet_names

__all__ = ["Difference", "SetDiff", "SheetDiff", "diff_sets"]

SAME = "#a3a19b"  # what both sheets have, light enough for the changes to stand out
_SHAPE_TOL = 0.01  # how far the width and height of two pages may scale apart: 1 percent
_SAME_WORDS = 0.3  # the share of their words two unnamed pages have in common to be one sheet
BOTH = 0.05  # the share of a region's ink from each side that makes it a change, not a loss or gain
FAR = 50.0  # how many times the size of a change another may be and still take it in
_LARGE_MM2 = 10_000.0  # a change larger than this is split where that leaves out empty paper
_LESS = 0.8  # the most of its area that the two halves of a change may take, to split it
_PLOT_MM = 3.0  # how far a whole drawing may move on its sheet and not be a change
_CLOSE_MM = 0.02  # how near words must move together to say how far that is
_FEW_WORDS = 5  # the fewest words that can say it
MAX_PIXELS = 60_000_000  # the largest page drawn: a wall-size sheet is drawn coarser
# A sheet number as offices write them: T-101, T1.01, TA-101A, E101.2
_NUMBER = re.compile(r"[A-Z]{1,3}[-. ]?\d{1,3}(?:[.-]\d{1,3})?[A-Z]?")
_COLORS = {"added": NEW, "removed": OLD, "changed": CHANGED}

Line = tuple[str, Box]


@dataclass(frozen=True, slots=True)
class Difference:
    """One place on a sheet that differs. ``number`` counts from 1 on its sheet, top to bottom;
    ``status`` is ``added``, ``removed`` or ``changed``; ``box_mm`` is (x, y, width, height) on the
    new sheet as shown, from its top left corner; ``before`` and ``after`` are the lines of text
    there that only the old or only the new sheet has."""

    number: int
    status: str
    box_mm: Box
    before: str = ""
    after: str = ""

    @property
    def message(self) -> str:
        """What happened there, in a line: ``Changed: "2 RACKS" to "3 RACKS"``."""
        said = f'"{self.before}"' if self.before else ""
        if self.after:
            said += (" to " if said else "") + f'"{self.after}"'
        return self.status.capitalize() + (f": {said}" if said else "")


@dataclass(frozen=True, slots=True)
class SheetDiff:
    """One sheet of the two sets. ``status`` is ``added``, ``removed``, ``changed``, ``same`` or
    ``not compared`` (the two are of different shapes); ``old_page`` and ``new_page`` count from 0,
    None where that set lacks the sheet; ``was`` is its name in the old set, if another."""

    sheet: str
    status: str
    old_page: int | None
    new_page: int | None
    changes: tuple[Difference, ...] = ()
    was: str = ""


@dataclass(frozen=True, slots=True)
class SetDiff:
    """What ``diff_sets`` found: ``sheets`` holds every sheet of both sets, in the new set's order,
    a removed one after the sheet it followed."""

    sheets: tuple[SheetDiff, ...]
    old: bytes = field(repr=False)
    new: bytes = field(repr=False)

    @property
    def changed(self) -> tuple[SheetDiff, ...]:
        """The sheets that are not the same in both sets."""
        return tuple(s for s in self.sheets if s.status != "same")

    def summary(self) -> str:
        """The result as text: a line of counts, then each sheet that differs with its changes."""
        n = {k: sum(s.status == k for s in self.sheets)
             for k in ("changed", "added", "removed", "same", "not compared")}  # fmt: skip
        head = f"Sheets: {n['changed']} changed, {n['added']} added, {n['removed']} removed"
        head += f", {n['same']} the same"
        lines = [head + (f", {n['not compared']} not compared" if n["not compared"] else "")]
        for s in self.changed:
            name = s.sheet + (f" (was {s.was})" if s.was else "")
            if s.status == "not compared":
                lines.append(f"{name}: not compared, the two are of different shapes")
                continue
            lines.append(f"{name}: {s.status}")
            lines += [f"  {c.number}. {c.message}" for c in s.changes]
        return "\n".join(lines)

    def rows(self) -> list[dict[str, object]]:
        """A row for each change, and for each sheet added, removed or not compared, for a table."""
        out: list[dict[str, object]] = []
        for s in self.changed:
            at: dict[str, object] = {
                "sheet": s.sheet, "was": s.was,
                "old_page": None if s.old_page is None else s.old_page + 1,
                "new_page": None if s.new_page is None else s.new_page + 1}  # fmt: skip
            blank = dict.fromkeys(("x_mm", "y_mm", "w_mm", "h_mm"))
            if not s.changes:
                out.append({**at, "number": None, "change": f"sheet {s.status}", **blank,
                            "before": "", "after": ""})  # fmt: skip
            for c in s.changes:
                box = dict(zip(blank, (round(v, 1) for v in c.box_mm), strict=True))
                out.append({**at, "number": c.number, "change": c.status, **box,
                            "before": c.before, "after": c.after})  # fmt: skip
        return out

    def pdf(self, *, dpi: float = 150.0, old_name: str = "the old set",
            new_name: str = "the new set") -> bytes:  # fmt: skip
        """The sheets that differ, each as a picture with the old set's ink in blue, the new set's
        in red and what both have in gray, and a cloud annotation around each change. An added sheet
        is all red and a removed one all blue. Needs ``ictdesign[pdf,markups]``.

        Parameters
        ----------
        dpi
            The pictures' resolution.
        old_name
            What the key under each sheet calls the old set.
        new_name
            What it calls the new set.

        Returns
        -------
        bytes
            The PDF.
        """
        return _overlay_pdf(self, dpi, old_name, new_name)

    def marked(self, *, author: str = "ictdesign.dev") -> bytes:
        """The new set with a cloud on each change, the change as its comment: red for added, blue
        for removed and purple for changed. The drawing itself is not touched.

        Parameters
        ----------
        author
            Whom the clouds are from.

        Returns
        -------
        bytes
            The PDF.
        """
        pypdf = _pypdf()
        writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(self.new)))
        for s in self.sheets:
            if s.new_page is not None:
                _clouds(writer, s.new_page, s, _Frame(writer.pages[s.new_page]), author)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


def _read(source: bytes | str | Path) -> tuple[Any, bytes]:
    reader, data = _open(source)
    if reader.is_encrypted:
        try:
            opened = reader.decrypt("")
        except Exception:  # a cipher that needs another package
            opened = 0
        if not opened:
            raise MarkupError("The PDF is encrypted; save a copy without its password.")
    return reader, data


# --- which page goes with which -----------------------------------------------------------------


def _pairs(old: Sequence[str], new: Sequence[str], by: str, sheets: Mapping[str, str],
           words: Callable[[int, int], set[str]]) -> dict[int, int]:  # fmt: skip
    """New page to old page. ``words(side, page)`` gives the words on a page of the old (0) or the
    new (1) set."""
    if by == "page":
        return {i: i for i in range(min(len(old), len(new)))}
    places: dict[str, list[int]] = defaultdict(list)
    for i, name in enumerate(old):
        places[sheets.get(name, name)].append(i)
    unnamed = ([name == str(i + 1) and name not in sheets for i, name in enumerate(old)],
               [name == str(j + 1) and name not in sheets.values()
                for j, name in enumerate(new)])  # fmt: skip
    out = {}
    for j, name in enumerate(new):
        if not unnamed[1][j] and (here := places[name]) and not unnamed[0][here[0]]:
            out[j] = here.pop(0)
    rest = ([i for i in range(len(old)) if i not in out.values()],
            [j for j in range(len(new)) if j not in out])  # fmt: skip

    def alike(i: int, j: int) -> float:
        if not (unnamed[0][i] or unnamed[1][j]):
            return 0.0  # two sheets with different numbers
        a, b = words(0, i), words(1, j)
        if not a and not b:
            return _SAME_WORDS  # nothing to go by, as on a scan: the order they come in
        share = len(a & b) / len(a | b)
        return share if share >= _SAME_WORDS else 0.0

    out |= _aligned(*rest, alike)
    # what is left between two pairs, if it is as many pages in both sets, is those pages redrawn
    back = {i: j for j, i in out.items()}
    gaps: dict[int, tuple[list[int], list[int]]] = defaultdict(lambda: ([], []))
    last = -1
    for i in range(len(old)):
        last = back.get(i, last)
        if i not in back and unnamed[0][i]:
            gaps[last][0].append(i)
    last = -1
    for j in range(len(new)):
        last = j if j in out else last
        if j not in out and unnamed[1][j]:
            gaps[last][1].append(j)
    for was, now in gaps.values():
        if len(was) == len(now):
            out |= dict(zip(now, was, strict=True))
    return out


def _aligned(a: Sequence[int], b: Sequence[int], alike: Callable[[int, int], float]
             ) -> dict[int, int]:  # fmt: skip
    """The pairs, in order in both, that are most alike in all: each of ``b`` to one of ``a``."""
    if not a or not b:
        return {}
    score = [[alike(i, j) for j in b] for i in a]
    best = [[0.0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for m in range(len(a) - 1, -1, -1):
        for n in range(len(b) - 1, -1, -1):
            pair = score[m][n] + best[m + 1][n + 1] if score[m][n] else 0.0
            best[m][n] = max(pair, best[m + 1][n], best[m][n + 1])
    out, m, n = {}, 0, 0
    while m < len(a) and n < len(b):
        if score[m][n] and best[m][n] == score[m][n] + best[m + 1][n + 1]:
            out[b[n]] = a[m]
            m, n = m + 1, n + 1
        elif best[m][n] == best[m + 1][n]:
            m += 1
        else:
            n += 1
    return out


def _numbered(names: Sequence[str], doc: Any) -> list[str]:
    """The names, with the pages that have only their page number named by the sheet number drawn
    on them: the tallest there is, or of several the one nearest the bottom right corner."""
    out = list(names)
    for i, name in enumerate(names):
        if name != str(i + 1):
            continue
        found = []
        text = doc[i].get_textpage()
        try:
            for n in range(text.count_rects()):
                x0, y0, x1, y1 = text.get_rect(n)
                said = text.get_text_bounded(x0, y0, x1, y1).strip()
                if _NUMBER.fullmatch(said):  # the lesser side: a turned page's text is on its side
                    found.append((round(min(x1 - x0, y1 - y0)), x1 - y0, said))
        finally:
            text.close()
        if found:
            out[i] = max(found)[2]
    many = {name for name in out if out.count(name) > 1}  # not a title block's, or not a set's
    return [was if now in many else now for was, now in zip(names, out, strict=True)]


# --- one sheet against the other ------------------------------------------------------------------


@dataclass(slots=True)
class _Page:
    """A page as the comparison draws it: turned and scaled to the new sheet."""

    page: Any
    frame: _Frame
    turn: int = 0  # degrees added to the page's own rotation
    scale: tuple[float, float] = (1.0, 1.0)  # from its millimeters to the new sheet's
    shift_mm: tuple[float, float] = (0.0, 0.0)  # and then moved by this, to lie on its drawing

    @property
    def size_mm(self) -> tuple[float, float]:
        w, h = self.frame.size_pt
        return w * self.frame.k, h * self.frame.k

    def image(self, dpi: float, size_mm: tuple[float, float]) -> Any:
        """The page without its annotations, on white, at ``dpi`` of a sheet of ``size_mm``."""
        from PIL import Image

        px = dpi / 25.4
        size = (max(1, round(size_mm[0] * px)), max(1, round(size_mm[1] * px)))
        if self.shift_mm != (0.0, 0.0):
            return self._shifted(size, (self.shift_mm[0] * px, self.shift_mm[1] * px))
        drawn = self.page.render(
            scale=size[0] / self.frame.size_pt[0], rotation=self.turn, draw_annots=False,
            may_draw_forms=False).to_pil().convert("RGB")  # fmt: skip
        if abs(drawn.height - size[1]) > 2:  # a shape a little off: make it fit
            drawn = drawn.resize(size)
        out = Image.new("RGB", size, "white")
        out.paste(drawn, (0, 0))
        return out

    def _shifted(self, size: tuple[int, int], by_px: tuple[float, float]) -> Any:
        """The page drawn a part of a pixel out of place, which moving its picture can't do."""
        pdfium = _pdfium()
        w, h = self.page.get_size()
        x, y = size[0] / self.frame.size_pt[0], size[1] / self.frame.size_pt[1]
        (a, b), (c, d), (e, f) = {
            0: ((1, 0), (0, 1), (0, 0)), 90: ((0, 1), (-1, 0), (h, 0)),
            270: ((0, -1), (1, 0), (0, w))}[self.turn]  # fmt: skip
        dx, dy = by_px
        bitmap = pdfium.PdfBitmap.new_native(*size, pdfium.raw.FPDFBitmap_BGR)
        pdfium.raw.FPDFBitmap_FillRect(bitmap, 0, 0, *size, 0xFFFFFFFF)
        matrix = pdfium.raw.FS_MATRIX(a * x, b * y, c * x, d * y, e * x + dx, f * y + dy)
        pdfium.raw.FPDF_RenderPageBitmapWithMatrix(
            bitmap, self.page, matrix, pdfium.raw.FS_RECTF(0, 0, *size), 0)  # fmt: skip
        return bitmap.to_pil().convert("RGB")

    def lines(self) -> list[Line]:
        """The lines of text and where each is on the new sheet."""
        text = self.page.get_textpage()
        out = []
        (sx, sy), (dx, dy) = self.scale, self.shift_mm
        try:
            for n in range(text.count_rects()):
                rect = text.get_rect(n)
                said = " ".join(text.get_text_bounded(*rect).split())
                if said:
                    x, y, w, h = self.frame.box(*rect)
                    out.append((said, (x * sx + dx, y * sy + dy, w * sx, h * sy)))
        finally:
            text.close()
        return out


def _fitted(old: _Page, new: _Page) -> bool:
    """Whether the old page has the new one's shape; it is turned, scaled and moved to fit if so."""

    def fits() -> bool:
        (aw, ah), (bw, bh) = old.size_mm, new.size_mm
        old.scale = (bw / aw, bh / ah)
        return abs(old.scale[0] / old.scale[1] - 1) <= _SHAPE_TOL

    if not fits():
        old.turn = (new.frame.rot - old.frame.rot) % 360  # as one turned in a viewer is
        old.frame.rot = new.frame.rot
        if not fits():
            return False
    old.shift_mm = _offset(old.lines(), new.lines())
    return True


def _offset(was: list[Line], now: list[Line]) -> tuple[float, float]:
    """How far the whole drawing moved on its sheet, as another plotter or margin moves it: what
    most of the words that both sheets have once agree on, if it is little."""

    def once(lines: list[Line]) -> dict[str, Box]:
        many = Counter(said for said, _ in lines)
        return {said: box for said, box in lines if many[said] == 1}

    a, b = once(was), once(now)
    moves = [(b[said][0] - a[said][0], b[said][1] - a[said][1]) for said in a if said in b]
    if len(moves) < _FEW_WORDS:
        return 0.0, 0.0
    dx, dy = (median(m[axis] for m in moves) for axis in (0, 1))
    agree = sum(abs(x - dx) < _CLOSE_MM and abs(y - dy) < _CLOSE_MM for x, y in moves)
    far = math.hypot(dx, dy)
    return (dx, dy) if _CLOSE_MM / 2 < far <= _PLOT_MM and agree > len(moves) / 2 else (0.0, 0.0)


def _around(image: Any, pick: Callable[[Any, Any], Any]) -> Any:
    """Each pixel's lightest or darkest (``pick``) of itself and its eight neighbors."""
    from PIL import ImageChops

    for dx, dy in ((1, 0), (0, 1)):
        image = pick(pick(image, ImageChops.offset(image, dx, dy)),
                     ImageChops.offset(image, -dx, -dy))  # fmt: skip
    return image


def _extra(a: Any, b: Any, threshold: int) -> Any:
    """Where ``a`` has ink that ``b`` doesn't have there or a pixel away, as a mask (0 or 255)."""
    from PIL import ImageChops, ImageFilter

    # a line between two pixels is drawn in both, paler: softened, it matches one drawn in one
    a, b = (im.filter(ImageFilter.BoxBlur(1)) for im in (a, b))
    more = ImageChops.subtract(_around(b, ImageChops.darker), a)  # darker than all b has there
    return _darkest(more, threshold)


def _darkest(more: Any, threshold: int) -> Any:
    """Where any color of a picture is over ``threshold``, as a mask (0 or 255)."""
    from PIL import ImageChops

    r, g, b = more.split()
    most = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return most.point(lambda v: 255 if v > threshold else 0)


def _reworded(was: list[Line], now: list[Line]) -> list[Box]:
    """Where the two sheets say something else at the same place. The same words cut into lines in
    another way, as another program may write them, are not a change."""
    out = []
    for lines, others in ((was, now), (now, was)):
        for _, box in _only(lines, others):
            near = [b for _, b in (*lines, *others) if _touch(box, b)]
            x0, y0 = min(b[0] for b in near), min(b[1] for b in near)
            around = (x0, y0, max(b[0] + b[2] for b in near) - x0,
                      max(b[1] + b[3] for b in near) - y0)  # fmt: skip
            said = [sorted("".join(s for s, b in side if _touch(around, b)).replace(" ", ""))
                    for side in (lines, others)]  # fmt: skip
            if said[0] != said[1]:
                out.append(box)
    return out


def _only(lines: list[Line], others: list[Line]) -> list[Line]:
    """The lines that the other sheet doesn't have at the same place, to a millimeter."""
    there: dict[str, list[Box]] = defaultdict(list)
    for said, box in others:
        there[said].append(box)
    return [(said, box) for said, box in lines
            if not any(abs(box[0] - x) <= 1 and abs(box[1] - y) <= 1 for x, y, _, _ in there[said])
            ]  # fmt: skip


def _px(box: Box, px: float, size: tuple[int, int]) -> tuple[int, int, int, int]:
    x, y, w, h = box
    return (max(0, int(x * px)), max(0, int(y * px)),
            min(size[0], int((x + w) * px) + 1), min(size[1], int((y + h) * px) + 1))  # fmt: skip


def _touch(a: Box, b: Box) -> bool:
    return (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
            and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])  # fmt: skip


def _changes(old: _Page, new: _Page, dpi: float, threshold: int, gap_mm: float, min_mm: float,
             ignore: Sequence[Box]) -> tuple[Difference, ...]:  # fmt: skip
    from PIL import ImageChops

    size_mm = new.size_mm
    dpi = _dpi(dpi, size_mm)
    a, b = old.image(dpi, size_mm), new.image(dpi, size_mm)
    if ImageChops.difference(a, b).getbbox() is None:
        return ()
    gone, came = _extra(a, b, threshold), _extra(b, a, threshold)
    px = dpi / 25.4
    was, now = old.lines(), new.lines()
    reworded = _reworded(was, now)
    for box in reworded:  # a lost minus sign is too little ink to find as a drawing's
        at = _px(box, px, a.size)
        if at[0] < at[2] and at[1] < at[3]:
            one, two = a.crop(at), b.crop(at)
            for mask, ink, other in ((gone, one, two), (came, two, one)):
                more = _darkest(ImageChops.subtract(other, ink), threshold)
                mask.paste(ImageChops.lighter(mask.crop(at), more), at)
    for x, y, w, h in ignore:
        left = x if x >= 0 else size_mm[0] + x
        top = y if y >= 0 else size_mm[1] + y
        for mask in (gone, came):
            mask.paste(0, _px((left, top, w, h), px, a.size))
    both = ImageChops.lighter(gone, came)
    if both.getbbox() is None:
        return ()
    was, now = _only(was, now), _only(now, was)
    whole = both.copy()  # with the whole of each line where some of it changed
    for _, box in (*was, *now):
        at = _px(box, px, a.size)
        if at[0] < at[2] and at[1] < at[3] and both.crop(at).getbbox():
            whole.paste(255, at)
    cell = max(1, round(px))
    found = []
    mask = whole.convert("1")
    groups = _groups(mask, cell, max(1, round(gap_mm * px / cell)))
    for part in (p for cells in groups for p in _split(cells, _LARGE_MM2 * (px / cell) ** 2)):
        box_px = _box_px(mask, part, cell)
        if not box_px:
            continue
        x0, y0, x1, y1 = box_px
        box = (x0 / px, y0 / px, (x1 - x0) / px, (y1 - y0) / px)
        if max(box[2], box[3]) < min_mm and not any(_touch(box, line) for line in reworded):
            continue
        lost, gained = (m.crop(box_px).histogram()[255] for m in (gone, came))
        few = BOTH * (lost + gained)
        status = "added" if lost <= few else "removed" if gained <= few else "changed"
        found.append((status, box))
    found = _merged(found)
    found.sort(key=lambda f: (round(f[1][1]), f[1][0]))
    said = [[_said(lines, [box for _, box in found], n) for lines in (was, now)]
            for n in range(len(found))]  # fmt: skip
    return tuple(Difference(n, status, box, *words) for n, ((status, box), words)
                 in enumerate(zip(found, said, strict=True), 1))  # fmt: skip


def _split(cells: list[tuple[int, int]], large: float) -> list[list[tuple[int, int]]]:
    """A change's cells (row, column) in parts, cut straight across, while its box is over ``large``
    cells and a cut leaves out enough empty paper: a long tray and the cabinets it runs into, say.
    A frame stays whole, as no one cut helps it."""

    def boxes(along: list[tuple[int, int]]) -> list[int]:
        """The area of the box round the first cells, up to each one."""
        r0, c0 = r1, c1 = along[0]
        out = []
        for r, c in along:
            r0, r1, c0, c1 = min(r0, r), max(r1, r), min(c0, c), max(c1, c)
            out.append((r1 - r0 + 1) * (c1 - c0 + 1))
        return out

    best = (_LESS * boxes(cells)[-1], 0, cells)
    if best[0] <= _LESS * large:
        return [cells]
    for axis in (0, 1):
        along = sorted(cells, key=lambda cell: cell[axis])
        before, after = boxes(along), boxes(along[::-1])[::-1]
        for n in range(1, len(along)):
            if along[n][axis] != along[n - 1][axis] and before[n - 1] + after[n] < best[0]:
                best = (before[n - 1] + after[n], n, along)
    _, n, along = best
    return [*_split(along[:n], large), *_split(along[n:], large)] if n else [cells]


def _merged(found: list[tuple[str, Box]]) -> list[tuple[str, Box]]:
    """The changes with those of one kind that overlap as one, such as a new rack's outline and the
    label inside it; but not what is inside a far larger one, such as a new border."""
    todo, out = sorted(found, key=lambda f: f[1][2] * f[1][3]), []
    while todo:
        status, box = todo.pop(0)
        for n, (other, big) in enumerate(todo):
            x, y = min(box[0], big[0]), min(box[1], big[1])
            w = max(box[0] + box[2], big[0] + big[2]) - x
            h = max(box[1] + box[3], big[1] + big[3]) - y
            small, large = box[2] * box[3], big[2] * big[3]
            if other == status and _touch(box, big) and large <= FAR * small and (
                    w * h <= _LARGE_MM2 or w * h <= small + large):  # fmt: skip
                todo[n] = (status, (x, y, w, h))
                break
        else:
            out.append((status, box))
    return out


def _said(lines: list[Line], boxes: list[Box], n: int) -> str:
    """The lines at change ``n``: each is said once, at the smallest change it is in."""
    out = []
    for said, at in lines:
        here = [k for k, box in enumerate(boxes) if _touch(at, box)]
        if here and min(here, key=lambda k: boxes[k][2] * boxes[k][3]) == n:
            out.append(said)
    return " / ".join(out)


def _dpi(dpi: float, size_mm: tuple[float, float]) -> float:
    """``dpi``, or less for a sheet so large that its picture would not fit in memory."""
    pixels = size_mm[0] * size_mm[1] * (dpi / 25.4) ** 2
    return dpi * min(1.0, math.sqrt(MAX_PIXELS / pixels))


def diff_sets(old: bytes | str | Path, new: bytes | str | Path, *,
              by: Literal["sheet", "page"] = "sheet", sheets: Mapping[str, str] | None = None,
              ignore_mm: Iterable[Box] | Mapping[str, Iterable[Box]] = (), dpi: float = 150.0,
              threshold: int = 24,
              gap_mm: float = 5.0, min_mm: float = 0.5) -> SetDiff:  # fmt: skip
    """What changed from one issue of a drawing set to the next, sheet by sheet.

    A difference of one pixel sideways is not a change, so at the default ``dpi`` nothing that
    moved by less than 0.2 mm on the sheet is found. A sheet reissued in another size of the same
    shape is scaled to compare.

    Parameters
    ----------
    old
        The earlier set, as a PDF's bytes or path.
    new
        The later set.
    by
        ``sheet`` pairs pages by sheet number, and those without one by their words; ``page``
        pairs the first page with the first, and so on.
    sheets
        Sheets that were renumbered, the old number to the new: ``{"T-101": "T-201"}``.
    ignore_mm
        Places not to compare, each (x, y, width, height) from the top left corner, such as a
        title block with a date. A negative x or y is from the right or bottom edge. A list is for
        every sheet; ``{"T-101": [...], "": [...]}`` gives each sheet its own, by its name in the
        new set, with those under ``""`` for every sheet as well.
    dpi
        The resolution compared.
    threshold
        How much darker a pixel must be to count as ink the other sheet lacks, of 255. The pictures
        are softened by a pixel first, so a thin line counts for about a third of its darkness.
    gap_mm
        The distance under which pieces are one change.
    min_mm
        The size under which a change is left out, both ways.

    Returns
    -------
    SetDiff
        The sheets and their changes.

    Raises
    ------
    MarkupError
        A file can't be read, or ``sheets`` or ``ignore_mm`` names a sheet its set doesn't have.
    """
    if by not in ("sheet", "page"):
        raise MarkupError(f"Pair the pages by 'sheet' or 'page', not {by!r}.")
    if dpi <= 0:
        raise MarkupError(f"The resolution must be above 0, not {dpi:g} dpi.")
    pdfium = _pdfium()
    (reader_a, data_a), (reader_b, data_b) = _read(old), _read(new)
    renamed = dict(sheets or {})
    ignore = {k: tuple(v) for k, v in (ignore_mm.items() if isinstance(ignore_mm, Mapping)
                                       else [("", ignore_mm)])}  # fmt: skip
    docs: tuple[Any, ...] = ()
    try:
        docs = tuple(pdfium.PdfDocument(d) for d in (data_a, data_b))
        names = (_numbered(_sheet_names(reader_a), docs[0]),
                 _numbered(_sheet_names(reader_b), docs[1]))  # fmt: skip
        asked = {*renamed.values(), *ignore} - {""}
        for which, side, wanted in (("old", names[0], {*renamed}), ("new", names[1], asked)):
            if missing := sorted(wanted - set(side)):
                raise MarkupError(f"The {which} set has no sheet {', '.join(missing)}.")

        def words(side: int, page: int) -> set[str]:
            text = docs[side][page].get_textpage()
            try:
                return set(text.get_text_range().split())
            finally:
                text.close()

        pairs = _pairs(*names, by, renamed, words)
        done: list[tuple[tuple[int, int], SheetDiff]] = []
        for j, name in enumerate(names[1]):
            i = pairs.get(j)
            if i is None:
                done.append(((j, 0), SheetDiff(name, "added", None, j)))
                continue
            was = names[0][i] if names[0][i] != name else ""
            a, b = _Page(docs[0][i], _Frame(reader_a.pages[i])), _Page(
                docs[1][j], _Frame(reader_b.pages[j]))  # fmt: skip
            if not _fitted(a, b):
                done.append(((j, 0), SheetDiff(name, "not compared", i, j, (), was)))
                continue
            here = (*ignore.get("", ()), *ignore.get(name, ()))
            found = _changes(a, b, dpi, threshold, gap_mm, min_mm, here)
            done.append(((j, 0), SheetDiff(name, "changed" if found else "same", i, j, found, was)))
        after = {i: j for j, i in pairs.items()}
        last = -1
        for i, name in enumerate(names[0]):
            if i in after:
                last = after[i]
            else:
                done.append(((last, i + 1), SheetDiff(name, "removed", i, None)))
    finally:
        for doc in docs:
            doc.close()
    done.sort(key=lambda d: d[0])
    return SetDiff(tuple(s for _, s in done), data_a, data_b)


# --- the result on paper --------------------------------------------------------------------------


def _clouds(writer: Any, page: int, sheet: SheetDiff, frame: _Frame, author: str) -> None:
    """A cloud on a page for each change on its sheet, with a little room around it."""
    from .write import add_to

    w_mm, h_mm = (v * frame.k for v in frame.size_pt)
    for c in sheet.changes:
        x, y, w, h = c.box_mm
        x0, y0 = max(0.0, x - 2), max(0.0, y - 2)
        x1, y1 = min(w_mm, x + w + 2), min(h_mm, y + h + 2)
        add_to(writer, page, kind="cloud", box_mm=(x0, y0, x1 - x0, y1 - y0), text=c.message,
               author=author, subject=f"Change {c.number}", color=_COLORS[c.status],
               id=f"diff-{sheet.sheet}-{c.number}")  # fmt: skip


def _tinted(old: Any, new: Any) -> Any:
    """Two pictures of a sheet over each other: ink both have in gray, the old's in blue and the
    new's in red. None stands for a sheet that isn't there."""
    from PIL import Image, ImageChops, ImageOps

    size = (new or old).size
    a, b = (ImageOps.invert(im.convert("L")) if im else Image.new("L", size, 0)
            for im in (old, new))  # fmt: skip
    both = ImageChops.darker(a, b)
    out = Image.new("RGB", size, "white")
    for ink, color in ((both, SAME), (ImageChops.subtract(a, both), OLD),
                       (ImageChops.subtract(b, both), NEW)):  # fmt: skip
        out = ImageChops.multiply(out, ImageOps.colorize(ink, "white", color))
    return out


def _overlay_pdf(diff: SetDiff, dpi: float, old_name: str, new_name: str) -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from .report import _FONT, _reportlab

    _reportlab()
    pdfium, pypdf = _pdfium(), _pypdf()
    readers = [pypdf.PdfReader(io.BytesIO(d)) for d in (diff.old, diff.new)]
    pt = 72 / 25.4
    buf = io.BytesIO()
    canvas = Canvas(buf, invariant=1)
    canvas.setTitle("What changed")
    canvas.setAuthor("")
    canvas.setCreator("ictdesign.dev")
    canvas.setProducer("ictdesign.dev")
    pages: list[tuple[str, SheetDiff | None]] = []

    def page(sheet: SheetDiff, old: _Page | None, new: _Page | None, said: str) -> None:
        shown = new or old
        assert shown is not None
        size_mm = shown.size_mm
        at = _dpi(dpi, size_mm)
        picture = _tinted(*(p.image(at, size_mm) if p else None for p in (old, new)))
        w, h = size_mm[0] * pt, size_mm[1] * pt
        font = max(7.0, h / 90)
        strip = font * 2.4
        canvas.setPageSize((w, h + strip))
        canvas.drawImage(ImageReader(picture), 0, strip, w, h)
        canvas.setStrokeColor(SAME)
        canvas.line(0, strip, w, strip)
        canvas.setFont(_FONT, font)
        x = font
        for color, text in (("#000000", f"{sheet.sheet}: {said}"), (OLD, f"Only in {old_name}"),
                            (NEW, f"Only in {new_name}"), ("#6b6963", "In both")):  # fmt: skip
            canvas.setFillColor(color)
            canvas.drawString(x, font * 0.85, text)
            x += canvas.stringWidth(text, _FONT, font) + 2 * font
        canvas.setFillColor("#6b6963")
        canvas.drawRightString(w - font, font * 0.85, "Made with ictdesign.dev")
        canvas.showPage()
        pages.append((sheet.sheet, sheet if old and new else None))

    docs = [pdfium.PdfDocument(d) for d in (diff.old, diff.new)]
    try:
        for s in diff.changed:
            old, new = (None if n is None else _Page(doc[n], _Frame(reader.pages[n]))
                        for doc, reader, n in zip(docs, readers, (s.old_page, s.new_page),
                                                  strict=True))  # fmt: skip
            if s.status == "not compared":
                page(s, old, None, "not compared, as it was")
                page(s, None, new, "not compared, as it is")
                continue
            if old and new:
                _fitted(old, new)
            n = len(s.changes)
            page(s, old, new, f"{n} change{'' if n == 1 else 's'}" if n else f"sheet {s.status}")
        if not pages:
            canvas.setFont(_FONT, 12)
            canvas.drawString(72, 700, "No sheet changed.")
            canvas.showPage()
        canvas.save()
    finally:
        for doc in docs:
            doc.close()
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(buf.getvalue())))
    for i, (name, sheet) in enumerate(pages):
        writer.set_page_label(i, i, prefix=name)
        if sheet:
            _clouds(writer, i, sheet, _Frame(writer.pages[i]), "ictdesign.dev")
    writer.add_metadata({"/Producer": "ictdesign.dev", "/Creator": "ictdesign.dev"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
