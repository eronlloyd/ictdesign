"""The page every reference sheet is drawn on: a format (a social image size or a paper size),
the sheet's title and lede, its body drawing fitted in, notes, a sources line, a mark while its
standards values are still to be verified, and a footer that credits ictdesign.dev and the
library version that drew it with the sheet's notice (by default © the release's year
ictdesign.dev · CC BY 4.0), as the SVG's and PDF's metadata do. The footer links to
https://www.ictdesign.dev/ in the SVG and the PDF.

A ``ReferenceSheet`` holds what a sheet says; ``page(fmt)`` lays it out on one of ``FORMATS``
and gives a ``Drawing``. The layout depends only on the sheet and the format, so the same
sheet gives the same SVG, byte for byte, every time it is drawn (``digest`` gives its SHA-256
for tests), and ``pdf`` writes a PDF with no timestamp or random id in it.

>>> from ictdesign.draw import Drawing, Rect
>>> body = Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, fill="#257de0"))
>>> s = ReferenceSheet("demo", "A blue box", body, alt="A blue box, twice as wide as tall.",
...                    sources=("Drawn for the example",))
>>> d = s.page("square")
>>> d.view, d.desc
((0.0, 0.0, 270.0, 270.0), 'A blue box, twice as wide as tall.')
>>> FORMATS["wide"].width_px, FORMATS["wide"].height_px
(1920, 1080)
>>> s.digest("square") == s.digest("square")
True
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace

from .. import __release_date__, __version__
from ..draw import (
    INK,
    MUTED,
    PAPER,
    Drawing,
    Group,
    Line,
    Meta,
    Rect,
    Style,
    Text,
    scale,
    translate,
    wrap,
)
from ..draw.drawing import ANNOTATIONS, STANDARD_LAYERS, Layer
from ..draw.parts import leaf_shapes
from ..draw.sheets import fold
from ..errors import ICTDesignError
from ..problems import Problem as BaseProblem
from .data import DataSheetError, DataTable, Row

CREDIT = "ictdesign.dev"  # how the library is credited wherever a sheet goes
CREDIT_URL = "https://www.ictdesign.dev/"  # where the footer's credit links to
_LOGO_UNITS = 34.0  # the footer logo's width in layout units: 27 mm on a letter page
LICENSE = "CC BY 4.0"  # generated sheet content; the code is Apache-2.0 (LICENSE-sheets.md)
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
YEAR = __release_date__[:4]  # the release's year, so a sheet doesn't change with the clock
ACCENT = "#257de0"  # the first hue of draw.chart.PALETTE
WARN = "#a8551a"


def credit(version: str = __version__) -> str:
    """The credit a sheet carries, in its footer and its files' metadata.

    Parameters
    ----------
    version
        The library's version.

    Returns
    -------
    str
        The credit.

    Examples
    --------
    >>> credit("1.0")
    'Drawn with ictdesign.dev 1.0'
    """
    return f"Drawn with {CREDIT} {version}"


def notice(year: str = YEAR, holder: str = CREDIT, *, license: str = LICENSE) -> str:
    """The copyright and license notice a sheet carries by default.

    Parameters
    ----------
    year
        The year.
    holder
        The copyright holder.
    license
        The license.

    Returns
    -------
    str
        The notice.

    Examples
    --------
    >>> notice("2026")
    '© 2026 ictdesign.dev · CC BY 4.0'
    """
    return f"© {year} {holder} · {license}"


def credited(drawing: Drawing) -> Drawing:
    """A drawing with the library's notice under it and in its metadata, for a file of its own.

    Parameters
    ----------
    drawing
        The drawing, which stays as it is. One that shows the notice already gets no second one.

    Returns
    -------
    Drawing
        A copy, a little taller, that says who made it and its license.

    Examples
    --------
    >>> d = credited(Drawing(title="Hall 1").add(Rect(0, 0, 100, 50)).fit())
    >>> d.items[-1].text == d.about["rights"] == notice()
    True
    """
    said = notice()
    about = {"creator": CREDIT, "publisher": CREDIT, "rights": said, "license": LICENSE_URL}
    if drawing.title:
        about["title"] = drawing.title
    d = replace(drawing, items=list(drawing.items), about=about | drawing.about)
    if any(isinstance(s, Text) and said in s.text for s, _ in leaf_shapes(d.items)):
        return d
    x, y, wide, tall = d.view
    size = max(wide, tall) / 200
    d.add(Text(x + size, y + tall + size, said, size, color=MUTED, anchor="start", layer="notes"))
    d.view = (x, y, wide, tall + 2 * size)
    return d


def place_logo(d: Drawing, x: float, middle: float, width: float, styles: dict[str, Style], *,
               dark: bool = False) -> None:  # fmt: skip
    """Add the ictdesign.dev logo to a footer, linking to the site.

    Parameters
    ----------
    d
        The page the logo goes on, on its ``frame`` layer.
    x, middle
        The logo's left edge, and the height it is centered on.
    width
        The logo's width.
    styles
        The page's styles, which take the logo's.
    dark
        The logo's version for a dark ground.
    """
    from ..draw.logos import ictdesign_logo
    from ..draw.sheets import fold

    logo = ictdesign_logo(dark=dark)
    vx, vy, vw, vh = logo.view
    k = width / vw
    place = translate(x, middle - vh * k / 2) @ scale(k) @ translate(-vx, -vy)
    shapes = tuple(replace(it, layer="frame") for it in fold(logo, place, styles))
    d.add(Group(shapes, title=f"{CREDIT}: the library that drew this",
                meta=Meta(href=CREDIT_URL)))  # fmt: skip


class ReferenceSheetError(ICTDesignError, ValueError):
    """A reference sheet that can't be laid out as asked."""


@dataclass(frozen=True, slots=True)
class Format:
    """A page a sheet is drawn on: ``width_mm`` by ``height_mm``, written to PNG at ``dpi``
    (so a social format comes out at exactly its size in pixels), what it is for, the
    smallest text it allows, in pixels at that dpi (``ReferenceSheet.check``), and whether it
    is a paper size, printed from a PDF."""

    name: str
    width_mm: float
    height_mm: float
    dpi: float
    use: str
    min_text_px: float = 11.0
    paper: bool = False

    @property
    def width_px(self) -> int:
        return round(self.width_mm * self.dpi / 25.4)

    @property
    def height_px(self) -> int:
        return round(self.height_mm * self.dpi / 25.4)

    @property
    def unit_mm(self) -> float:
        """The layout's unit: 1 mm on a 270 mm square, scaled with the page's short side, so
        every format has the same proportions of type to page."""
        return min(self.width_mm, self.height_mm) / 270.0


_PX = 101.6  # 4 pixels to the millimeter


FORMATS: dict[str, Format] = {
    "square": Format("square", 270.0, 270.0, _PX, "1080 × 1080 px: Instagram, LinkedIn, X"),
    "portrait": Format("portrait", 270.0, 337.5, _PX, "1080 × 1350 px (4:5): Instagram, LinkedIn"),
    "wide": Format("wide", 480.0, 270.0, _PX, "1920 × 1080 px (16:9): docs, slides, X, LinkedIn",
                   9.0),
    "card": Format("card", 300.0, 157.5, _PX, "1200 × 630 px: link previews (Open Graph)"),
    "letter": Format("letter", 279.4, 215.9, 200.0, "US Letter, landscape: print and PDF",
                     paper=True),
    "a4": Format("a4", 297.0, 210.0, 200.0, "ISO A4, landscape: print and PDF", paper=True),
    "letter-portrait": Format("letter-portrait", 215.9, 279.4, 200.0,
                              "US Letter, portrait: print and PDF", paper=True),
    "a4-portrait": Format("a4-portrait", 210.0, 297.0, 200.0, "ISO A4, portrait: print and PDF",
                          paper=True),
}  # fmt: skip


def format_of(fmt: str | Format) -> Format:
    """A format by name, or the one given.

    Parameters
    ----------
    fmt
        A format's name, or a format.

    Returns
    -------
    Format
        The format.
    """
    if isinstance(fmt, Format):
        return fmt
    try:
        return FORMATS[fmt]
    except KeyError:
        raise ReferenceSheetError(
            f"No format {fmt!r}; use one of {', '.join(FORMATS)}, or make a Format."
        ) from None


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something that would be wrong with a sheet on its page (``kind`` ``"text"``: text too
    small to read), with the sheet's slug and the format (``refs``)."""


@dataclass(frozen=True, slots=True)
class ReferenceSheet:
    """A reference sheet: what it says, independent of the page it's drawn on.

    Parameters
    ----------
    slug
        Its name in ``refsheets.SHEETS`` and in file names (``rj45-pinouts``).
    title
        The heading.
    body
        The drawing the sheet explains, fitted into the page.
    alt
        Alt text: what the sheet shows and its key values, for the docs page and a post.
    lede
        A sentence or two under the title.
    notes
        Short notes under the drawing.
    sources
        Where the values come from, from the ``source`` of the data rows drawn.
    verify
        The published standards whose values on the sheet are still to be checked against
        them (with their validation issue); while any are listed, the sheet says so.
    formats
        The formats the sheet is made for, best first.
    notice
        The copyright and license notice, by default ``notice()``: © the release's year
        ictdesign.dev · CC BY 4.0.
    license_url
        The license's URL, written in the SVG's and PDF's metadata.
    data
        The items the sheet shows, as ``DataTable``\\ s (``refsheets.data``): written by
        ``data_json`` and ``data_csv``, and drawn one item a page by ``item_sheet``.
    kind
        What the footer calls the sheet: a reference sheet, or an item's data sheet.
    category
        The topic the sheet is listed under on the docs' Reference sheets page, such as
        ``Fiber and optical`` (``scripts/refsheet_data.py`` lists the categories in order).
        It is not drawn on the sheet.
    revision
        The sheet's own revision, from 1, raised whenever what it shows changes (a new
        value, a fix, a new layout), so a printed copy can be dated: the footer reads
        ``r<revision>``. ``tests/test_refsheets.py`` fails when a sheet's drawing changes and
        its revision doesn't.
    more
        The bodies of the sheet's further pages, for a topic that needs more than one: each is
        drawn on a page of its own under the same title, notes and sources, and the PDF holds
        them all (``pages``).
    """

    slug: str
    title: str
    body: Drawing
    alt: str
    lede: str = ""
    notes: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    verify: tuple[str, ...] = ()
    formats: tuple[str, ...] = ("wide", "square", "letter")
    notice: str = ""
    license_url: str = LICENSE_URL
    styles: dict[str, Style] = field(default_factory=dict, compare=False)
    data: tuple[DataTable, ...] = ()
    kind: str = "Reference sheet"
    category: str = ""
    revision: int = 1
    more: tuple[Drawing, ...] = ()

    def __post_init__(self):
        if not self.alt.strip():
            raise ReferenceSheetError(f"Sheet {self.slug!r} needs alt text.")
        if not self.sources:
            raise ReferenceSheetError(f"Sheet {self.slug!r} needs at least one source.")
        if self.revision < 1:
            raise ReferenceSheetError(f"Sheet {self.slug!r}: revisions count from 1.")
        for f in self.formats:
            format_of(f)
        ids = [i for t in self.data for i in t.ids()]
        if len(set(ids)) != len(ids):
            raise DataSheetError(f"Sheet {self.slug!r} repeats an item id across its tables.")

    @property
    def pages(self) -> int:
        """How many pages the sheet has: its body's, and one for each of ``more``."""
        return 1 + len(self.more)

    def _number(self, number: int) -> int:
        if not 1 <= number <= self.pages:
            raise ReferenceSheetError(
                f"Sheet {self.slug!r} has {self.pages} page(s); there is no page {number}."
            )
        return number

    def notice_text(self, year: str = YEAR) -> str:
        """The sheet's notice: its own, or the default for ``year``."""
        return self.notice or notice(year)

    def metadata(self, version: str = __version__, year: str = YEAR) -> dict[str, str]:
        """What the SVG's and PDF's metadata say of the sheet: its title, credit, notice and
        license, and its sources."""
        return {"title": self.title, "creator": credit(version), "publisher": CREDIT,
                "date": year, "rights": self.notice_text(year), "license": self.license_url,
                "source": "; ".join(self.sources)}  # fmt: skip

    def page(self, fmt: str | Format = "", *, version: str = __version__, year: str = YEAR,
             number: int = 1) -> Drawing:  # fmt: skip
        """Page ``number`` of the sheet laid out on ``fmt`` (its first format when not given),
        with the library ``version`` that drew it and the notice for ``year`` in the footer,
        beside the sheet's slug, its revision and, on a sheet of several pages, the page."""
        number = self._number(number)
        body = self.body if number == 1 else self.more[number - 2]
        f = format_of(fmt or self.formats[0])
        u = f.unit_mm
        w, h = f.width_mm, f.height_mm
        m = 12 * u
        inner = w - 2 * m
        text_w = inner * 0.97  # rasterized text runs a little wider than its measure
        styles: dict[str, Style] = {}
        d = Drawing(view=(0.0, 0.0, w, h), units="mm", stroke=0.3 * u, font=3 * u,
                    title=self.title, desc=self.alt, styles=styles,
                    layers={"frame": Layer(7, label="Page"), "0": Layer(7, label="Drawing"),
                            "labels": Layer(7, label="Title"),
                            "notes": Layer(7, label="Notes and sources")})  # fmt: skip
        # Layer "0" is declared so the body's shapes on it stack over the page's background:
        # undeclared, it would stack first, under the frame (#350).
        d.add(Rect(0, 0, w, h, fill=PAPER, stroke=PAPER, layer="frame"))
        d.add(Rect(0, 0, w, 2.2 * u, fill=ACCENT, stroke=ACCENT, layer="frame"))
        # Header: the title and lede, wrapped.
        y = m + 2 * u
        for line in wrap(self.title, 10 * u, text_w):
            d.add(Text(m, y, line, 10 * u, color=INK, anchor="start", valign="top",
                       layer="labels"))  # fmt: skip
            y += 12 * u
        if self.lede and number == 1:
            y += 1 * u
            for line in wrap(self.lede, 4.6 * u, text_w):
                d.add(Text(m, y, line, 4.6 * u, color=MUTED, anchor="start", valign="top",
                           layer="labels"))  # fmt: skip
                y += 6.2 * u
        top = y + 4 * u
        # Footer, from the bottom up: footer line, sources, the verify mark, notes.
        foot = h - m + 3 * u
        d.add(Line(m, foot - 5.5 * u, w - m, foot - 5.5 * u, stroke="#d6d5cf", width=0.3 * u,
                   layer="frame"))  # fmt: skip
        place_logo(d, m, foot + 0.95 * u, _LOGO_UNITS * u, styles)
        said = foot + 2.4 * u  # the footer's text stands on the logo's baseline
        d.add(Text(m + (_LOGO_UNITS + 4) * u, said, f"{version}  ·  {self.notice_text(year)}",
                   3.2 * u, color=MUTED, anchor="start", valign="bottom",
                   layer="frame"))  # fmt: skip
        label = f"{self.kind}: {self.slug} · r{self.revision}"
        if self.pages > 1:
            label += f" · page {number} of {self.pages}"
        d.add(Text(w - m, said, label, 3.2 * u, color=MUTED, anchor="end", valign="bottom",
                   layer="frame"))  # fmt: skip
        y = foot - 9 * u
        blocks: list[tuple[str, str, float]] = []  # text, color, size, from the bottom up
        blocks.append(("Sources: " + "; ".join(self.sources), MUTED, 3.2 * u))
        if self.verify:
            blocks.append(("To be verified against " + "; ".join(self.verify) + ".", WARN,
                           3.2 * u))  # fmt: skip
        blocks += [(n, INK, 3.8 * u) for n in reversed(self.notes)]
        for text, color, size in blocks:
            for line in reversed(wrap(text, size, text_w)):
                d.add(Text(m, y, line, size, color=color, anchor="start", valign="bottom",
                           layer="notes"))  # fmt: skip
                y -= size * 1.35
            y -= size * 0.5
        bottom = y - 2 * u
        if bottom - top < 0.25 * h:
            raise ReferenceSheetError(
                f"Sheet {self.slug!r} leaves too little room for its drawing on {f.name}: "
                "shorten its title, lede, notes or sources, or use a taller format."
            )
        d.add(*self._fitted(body, m, top, inner, bottom - top, styles, d))
        return d

    def _fitted(self, body: Drawing, x: float, y: float, bw: float, bh: float, styles,
                page: Drawing) -> list:  # fmt: skip
        vx, vy, vw, vh = body.view
        k = min(bw / vw, bh / vh)
        ox = x + (bw - vw * k) / 2
        oy = y + (bh - vh * k) / 2
        # The body's layers, then the standard ones it may use undeclared, all under the
        # annotation layers, so no shape stacks over a label in the SVG and PDF.
        notes = {n: page.layers.pop(n) for n in ANNOTATIONS if n in page.layers}
        for name, lay in [*body.layers.items(), *STANDARD_LAYERS.items()]:
            if name not in ANNOTATIONS:
                page.layers.setdefault(name, lay)
        for n in ANNOTATIONS:
            page.layers[n] = notes.get(n) or body.layers.get(n) or STANDARD_LAYERS[n]
        return fold(body, translate(ox, oy) @ scale(k) @ translate(-vx, -vy), styles)

    def check(self, fmt: str | Format = "", smallest_px: float | None = None) -> list[Problem]:
        """Text on the page smaller than ``smallest_px`` pixels, by default the format's
        ``min_text_px``: an em of 11 px reads on a phone, 9 px on a screen at 1920 px across,
        and at 200 dpi on paper 11 px is 1.4 mm, about 4 pt."""
        f = format_of(fmt or self.formats[0])
        if smallest_px is None:
            smallest_px = f.min_text_px
        px_per_mm = f.dpi / 25.4
        small = [it for n in range(1, self.pages + 1) for it, _, _ in self.page(f, number=n).walk()
                 if isinstance(it, Text) and it.size * px_per_mm < smallest_px - 1e-9]  # fmt: skip
        if not small:
            return []
        least = min(small, key=lambda t: t.size)
        msg = (f"{len(small)} text item(s) under {smallest_px:g} px, the smallest "
               f"{least.size * px_per_mm:.1f} px ({least.text!r}).")  # fmt: skip
        return [Problem("text", msg, (self.slug, f.name))]

    def svg(self, fmt: str | Format = "", *, version: str = __version__, year: str = YEAR,
            number: int = 1) -> bytes:  # fmt: skip
        """Page ``number`` of the sheet on ``fmt`` as a standalone SVG file, with its
        ``metadata()`` in RDF."""
        from ..draw import svg_file

        return svg_file(self.page(fmt, version=version, year=year, number=number),
                        metadata=self.metadata(version, year))  # fmt: skip

    def png(self, fmt: str | Format = "", *, version: str = __version__, year: str = YEAR,
            width_px: int | None = None, number: int = 1) -> bytes:  # fmt: skip
        """Page ``number`` of the sheet on ``fmt`` as a PNG at the format's size in pixels, or
        ``width_px`` across (needs Pillow)."""
        from ..draw.png import png_file

        f = format_of(fmt or self.formats[0])
        return png_file(self.page(f, version=version, year=year, number=number), dpi=f.dpi,
                        width_px=width_px or f.width_px)  # fmt: skip

    def pdf(self, fmt: str | Format = "letter", *, version: str = __version__,
            year: str = YEAR) -> bytes:  # fmt: skip
        """The sheet on ``fmt`` as a PDF at full size, a page for each of its ``pages``,
        written without a timestamp or random id, so the same sheet gives the same bytes, with
        ictdesign.dev as its Producer and Author, its notice as the Subject and its notice and
        license URL as Keywords (needs reportlab)."""
        from ..draw.pdf import pdf_pages

        meta = self.metadata(version, year)
        pages = [self.page(fmt, version=version, year=year, number=n)
                 for n in range(1, self.pages + 1)]  # fmt: skip
        return pdf_pages(pages, title=self.title, invariant=True, creator=meta["creator"],
                         author=CREDIT, producer=CREDIT, subject=meta["rights"],
                         keywords=(meta["rights"], self.license_url))  # fmt: skip

    def digest(self, fmt: str | Format = "", *, version: str = __version__,
               year: str = YEAR) -> str:  # fmt: skip
        """The SHA-256 of the sheet's SVG on ``fmt``, every page of it: equal for equal
        sheets, so a test can pin a sheet's exact output (give a fixed ``version`` and
        ``year`` so a release doesn't change it)."""
        h = hashlib.sha256(self.svg(fmt, version=version, year=year))
        for n in range(2, self.pages + 1):
            h.update(self.svg(fmt, version=version, year=year, number=n))
        return h.hexdigest()

    # --- the data behind the sheet -----------------------------------------------------------

    def items(self) -> list[str]:
        """The ids of every item in the sheet's data, table by table."""
        return [i for t in self.data for i in t.ids()]

    def item(self, item_id: str) -> tuple[DataTable, Row]:
        """The table an item is in, and its row."""
        for t in self.data:
            for row in t.rows:
                if row["id"] == item_id:
                    return t, row
        raise DataSheetError(f"Sheet {self.slug!r} has no item {item_id!r}; use one of "
                             f"{', '.join(self.items())}.")  # fmt: skip

    def item_path(self, item_id: str) -> str:
        """An item's stable path, ``<sheet>/<item>``, to link to it."""
        self.item(item_id)
        return f"{self.slug}/{item_id}"

    def table(self, name: str = "") -> DataTable:
        """One of the sheet's tables by name, or its first."""
        for t in self.data:
            if not name or t.name == name:
                return t
        raise DataSheetError(f"Sheet {self.slug!r} has no table {name or 'at all'!r}.")

    def data_json(self, *, version: str = __version__, year: str = YEAR) -> bytes:
        """The sheet's data as JSON: what the sheet is, who drew it with which version, its
        notice and license, what is still to be verified, and every table with its fields
        (name, label, unit) and items (id, path, values, source). Keys keep their order and
        nothing depends on the clock, so the same data gives the same bytes."""
        doc = {"sheet": self.slug, "title": self.title, "revision": self.revision,
               "pages": self.pages, "version": version, "year": year,
               "creator": credit(version), "rights": self.notice_text(year),
               "license": self.license_url, "sources": list(self.sources),
               "verify": list(self.verify),
               "tables": [t.as_dict(self.slug) for t in self.data]}  # fmt: skip
        return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()

    def data_csv(self, table: str = "") -> bytes:
        """One of the sheet's tables as CSV (its first when not named); the notice is in the
        JSON and the sheet."""
        return self.table(table).csv()

    def item_sheet(self, item_id: str) -> ReferenceSheet:
        """A one-page data sheet for one item: every field it has with its unit, its source,
        and what is still to be verified, footed with its path for print and PDF."""
        from ..draw.sheets import Column, Table

        t, row = self.item(item_id)
        name = t.text(row, next(f for f in t.fields if f.name == t.name_field))
        rows: list[tuple[str, ...]] = [(f.label, t.text(row, f)) for f in t.fields
                if f.name != t.name_field and row.get(f.name) is not None]  # fmt: skip
        table = Table(t.title, [Column("Field", 70), Column("Value", 130)], rows, size=4.0)
        body = Drawing(view=(0, 0, table.width, table.height()), units="mm", stroke=0.25,
                       font=4.0, title=name).add(*table.draw(0, 0))  # fmt: skip
        return ReferenceSheet(
            slug=f"{self.slug}/{item_id}",
            title=name,
            lede=f"{t.title} on the reference sheet “{self.title}” ({self.slug}).",
            body=body,
            alt=f"Data sheet for {name}: " + "; ".join(f"{k}: {v}" for k, v in rows) + ".",
            sources=(str(row["source"]),),
            verify=self.verify,
            formats=("letter", "a4"),
            notice=self.notice,
            license_url=self.license_url,
            data=(DataTable(t.name, t.title, t.name_field, t.fields, (row,)),),
            kind="Data sheet",
            category=self.category,
            revision=self.revision,
        )
