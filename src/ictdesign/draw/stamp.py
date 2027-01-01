"""The design stamp: a small QR code and a printed id on a sheet, the one part of a smart
drawing (``draw.embed``) that survives printing and scanning (#964, phase 3).

Printing to a new PDF or scanning a sheet drops everything a file carries unseen, and leaves
what is drawn. ``DesignStamp.of(design, url)`` makes a stamp that says which design a sheet was
drawn from: its **id**, twelve hexadecimal digits of the design's hash, printed as
``ict-3f9a-12cd-88e0``, and a QR code that holds your link with the id after it
(``https://files.example.com/hall-2#ict=3f9a12cd88e0``). The link is yours: any address you give
it, public or private. The code never holds the design itself, so whoever answers at that
address decides who may open it.

``SheetSet(stamp=…)`` puts it in every title block; ``draw`` gives its shapes for any other
drawing. ``read_stamps`` finds the stamps in a PDF, an SVG, a scan or a photo, and the ``id`` of
an embedded design (``Embedded.id``) or ``design_id`` says whether a file is the one a sheet
names.

Drawing a stamp needs ``ictdesign[qr]``, as reading a code does; the printed id is read from a
PDF's text or an SVG without it.

>>> from ictdesign.design import Design
>>> s = DesignStamp.of(Design("Level 1"), "https://files.example.com/hall-2")
>>> s.id == design_id(Design("Level 1")), s.label.startswith("ict-"), len(s.label)
(True, True, 18)
>>> s.link == f"https://files.example.com/hall-2#ict={s.id}"
True
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError
from .embed import _id, _is_pdf, _source
from .links import LinkError, check_href
from .shapes import Group, Meta, Rect, Text

__all__ = ["MIN_MODULE_MM", "SIZE_MM", "DesignStamp", "FoundStamp", "StampError", "design_id",
           "read_stamps"]  # fmt: skip

SIZE_MM = 22.0  # the code's side, with its margin
MIN_MODULE_MM = 0.4  # the smallest square of the code that still reads from an office scan
QUIET = 4  # the clear margin round the code, in squares, that ISO/IEC 18004 asks for
_ID = re.compile(r"[0-9a-f]{12}")
_PRINTED = re.compile(r"\bict-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{4})\b")
_LINKED = re.compile(r"[#&]ict=([0-9a-f]{12})(?![0-9a-f])")
_HREF = re.compile(r"""href=["']([^"'<>]*[#&](?:amp;)?ict=[0-9a-f]{12})["']""")


class StampError(ICTDesignError):
    """A stamp that can't be drawn so it reads, or a file stamps can't be read from."""


def design_id(design: Any) -> str:
    """The id of a design: the first twelve hexadecimal digits of the hash that
    ``draw.embed`` records with it. Any change to the design gives another id, and so may a new
    version of the library that writes the model differently: for a design read from a file, use
    ``Embedded.id``, which is the id it was written with. With a version among the models
    (``versions.for_drawing``), it is the version's id, the same on every sheet of an issue.

    Parameters
    ----------
    design
        A model ``ictdesign.serialize`` writes, or a list or tuple of them.

    Returns
    -------
    str
        The id.
    """
    from ..serialize import to_dict

    models = list(design) if isinstance(design, list | tuple) else [design]
    if not models:
        raise StampError("Give at least one model to stamp.")
    return _id([to_dict(m) for m in models])


@dataclass(frozen=True, slots=True)
class DesignStamp:
    """A stamp for one design: its ``id`` and the ``url`` its code links to, or ``""`` for a
    code that holds only the id."""

    id: str
    url: str = ""

    def __post_init__(self):
        if not _ID.fullmatch(self.id):
            raise StampError(f"A design id is 12 hexadecimal digits, not {self.id!r}.")
        if self.url:
            try:
                check_href(self.url)
            except LinkError as e:
                raise StampError(str(e)) from e
            if not self.url.lower().startswith(("http://", "https://")):
                raise StampError(f"A stamp links to an http or https address, not {self.url!r}.")

    @classmethod
    def of(cls, design: Any, url: str = "") -> DesignStamp:
        """The stamp of ``design``, linking to ``url``."""
        return cls(design_id(design), url)

    @property
    def label(self) -> str:
        """The id as it is printed: ``ict-3f9a-12cd-88e0``."""
        return f"ict-{self.id[:4]}-{self.id[4:8]}-{self.id[8:]}"

    @property
    def link(self) -> str:
        """What the code holds: the address with the id after ``#``, which a browser keeps to
        itself and never sends to the server; the printed id when there is no address."""
        if not self.url:
            return self.label
        return f"{self.url}{'&' if '#' in self.url else '#'}ict={self.id}"

    def draw(self, x: float = 0.0, y: float = 0.0, size: float = SIZE_MM, *,
             layer: str = "0") -> list:  # fmt: skip
        """The code's shapes, ``size`` on a side with its clear margin, its top left at
        (``x``, ``y``), black on white whatever the drawing's theme. The code is a link too, in
        a PDF or an SVG.

        Parameters
        ----------
        x
            Its left edge.
        y
            Its top edge.
        size
            Its side, in the drawing's units: mm on a sheet.
        layer
            The layer its shapes go on.

        Returns
        -------
        list
            The shapes.

        Raises
        ------
        StampError
            The code's squares would be smaller than ``MIN_MODULE_MM``: the link is too long
            for the size.
        """
        rows = _matrix(self.link)
        n = len(rows) + 2 * QUIET
        m = size / n
        if m < MIN_MODULE_MM:
            raise StampError(f"A code for this {len(self.link)}-character link needs "
                             f"{n * MIN_MODULE_MM:.1f} mm to read from a scan, not {size:g} mm: "
                             "use a shorter link or a larger stamp.")  # fmt: skip
        look: dict[str, Any] = {"stroke": "none", "layer": layer}
        dark = [Rect(x + (c + QUIET) * m, y + (r + QUIET) * m, w * m, h * m, fill="#000000", **look)
                for c, r, w, h in _runs(rows)]  # fmt: skip
        meta = Meta(id="design-stamp", kind="design-stamp", href=self.link if self.url else "")
        return [Group((Rect(x, y, size, size, fill="#ffffff", **look), *dark),
                      title=f"Design {self.label}", meta=meta)]  # fmt: skip

    def block(self, x: float, y: float, width: float, size: float = SIZE_MM, *,
              layer: str = "0") -> list:  # fmt: skip
        """The code with its id printed beside it, as a title block shows it.

        Parameters
        ----------
        x
            The left edge.
        y
            The top edge.
        width
            The room for the code and the text beside it, in mm.
        size
            The code's side, in mm.
        layer
            The layer its shapes go on.

        Returns
        -------
        list
            The shapes.

        Raises
        ------
        StampError
            The printed id doesn't fit beside the code, or as ``draw``.
        """
        from .text import text_width

        left = x + size + 1.5
        text = 2.0
        if left + text_width(self.label, text) > x + width:
            raise StampError(f"The stamp needs more than {width:g} mm: its id doesn't fit "
                             "beside the code.")  # fmt: skip
        host = re.sub(r"^https?://", "", self.url).split("/", 1)[0].split("@")[-1]
        out = self.draw(x, y, size, layer=layer)
        out.append(Text(left, y + 4.0, "DESIGN", 1.8, color="#52514e", anchor="start", layer=layer))
        out.append(Text(left, y + 7.6, self.label, text, color="#000000", anchor="start",
                        layer=layer))  # fmt: skip
        if host and left + text_width(host, 1.8) <= x + width:
            out.append(Text(left, y + 11.0, host, 1.8, color="#52514e", anchor="start",
                            layer=layer))  # fmt: skip
        return out


def _matrix(text: str) -> list[list[bool]]:
    try:
        import segno
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Drawing a QR code needs segno: pip install ictdesign[qr]") from e
    try:
        code = segno.make(text, error="m", micro=False, boost_error=False)
    except segno.DataOverflowError as e:
        raise StampError(f"A {len(text)}-character link is too long for a QR code.") from e
    return [[bool(c) for c in row] for row in code.matrix]


def _runs(rows: list[list[bool]]) -> list[tuple[int, int, int, int]]:
    """The dark squares as (column, row, width, height) runs: every run across, then every run
    down of two or more, which covers the hairline a viewer can leave between two rows."""
    out = []
    n = len(rows)

    def along(cell, make, least: int) -> None:
        for i in range(n):
            start = None
            for j in range(n + 1):
                on = j < n and cell(i, j)
                if on and start is None:
                    start = j
                elif not on and start is not None:
                    if j - start >= least:
                        out.append(make(i, start, j - start))
                    start = None

    along(lambda r, c: rows[r][c], lambda r, c, k: (c, r, k, 1), 1)
    along(lambda c, r: rows[r][c], lambda c, r, k: (c, r, 1, k), 2)
    return out


# --- reading -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FoundStamp:
    """A stamp read from a file: the design's ``id``, the ``url`` its code links to (without the
    id; ``""`` when only the printed id was read), the ``page`` it is on, from 0, and whether it
    was read from the ``code``. The link comes from the paper: look at it before you open it."""

    id: str
    url: str = ""
    page: int = 0
    code: bool = False


def _parse(text: str) -> tuple[str, str] | None:
    """What a code or a link holds, as (id, url), or None when it is no design stamp."""
    if (m := _PRINTED.fullmatch(text)) is not None:
        return "".join(m.groups()), ""
    if (m := _LINKED.search(text)) is not None and text.lower().startswith(("http://", "https://")):
        return m.group(1), text[: m.start()]
    return None


def _codes(image) -> list[tuple[str, str]]:
    try:
        import zxingcpp
    except ImportError as e:
        raise ImportError("Reading a QR code needs zxing-cpp: pip install ictdesign[qr]") from e
    found = zxingcpp.read_barcodes(image.convert("L"))
    return [hit for b in found if (hit := _parse(b.text)) is not None]


def _merge(page: int, codes: list[tuple[str, str]], printed: list[str]) -> list[FoundStamp]:
    out = {id_: FoundStamp(id_, "", page) for id_ in printed}
    for id_, url in codes:
        out[id_] = FoundStamp(id_, url, page, True)
    return list(out.values())


def read_stamps(source: bytes | str | Path, *, dpi: float = 200.0) -> list[FoundStamp]:
    """The design stamps in a PDF, an SVG or a picture (a scan, a photo): from their codes, and
    from the printed id where the file still holds it, as text or in its metadata.
    Only design stamps are given; any other code on the sheet is passed over.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.
    dpi
        The resolution a PDF's pages are drawn at to look for codes.

    Returns
    -------
    list[FoundStamp]
        The stamps, page by page, each id once a page; empty when there are none.

    Raises
    ------
    StampError
        The file is no PDF, SVG or picture that can be read.
    """
    data = _source(source)
    if _is_pdf(data):
        return _in_pdf(data, dpi)
    if b"<svg" in data[:4096]:
        text = data.decode("utf-8", "replace")
        links = [hit for href in _HREF.findall(text)
                 if (hit := _parse(html.unescape(href))) is not None]  # fmt: skip
        printed = ["".join(m) for m in _PRINTED.findall(re.sub(r"<[^>]*>", " ", text))]
        found = {id_: FoundStamp(id_) for id_ in printed}
        found.update({id_: FoundStamp(id_, url) for id_, url in links})
        return list(found.values())
    try:
        from PIL import Image, ImageOps
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Reading a picture needs pillow: pip install ictdesign[qr]") from e
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise StampError(f"Not a PDF, an SVG or a picture that can be read: {e}") from e
    return _merge(0, _codes(image), [])


def _in_pdf(data: bytes, dpi: float) -> list[FoundStamp]:
    try:
        import pypdfium2
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Reading a PDF needs pypdfium2: pip install ictdesign[qr]") from e
    try:
        doc = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as e:
        raise StampError(f"Not a PDF that can be read: {e}") from e
    out: list[FoundStamp] = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            text = page.get_textpage().get_text_bounded()
            printed = ["".join(m) for m in _PRINTED.findall(text)]
            try:
                codes = _codes(page.render(scale=dpi / 72).to_pil())
            except ImportError:
                if not printed:  # nothing read either way: say what is missing
                    raise
                codes = []
            out += _merge(i, codes, printed)
        # A drawing with an identifier (``Drawing.about``) has it in the file's keywords.
        words = _PRINTED.findall(doc.get_metadata_dict().get("Keywords", ""))
        drawn = {s.id for s in out}
        out += [FoundStamp(i) for i in dict.fromkeys("".join(m) for m in words) if i not in drawn]
    finally:
        doc.close()
    return out
