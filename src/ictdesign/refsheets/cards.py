"""Link preview cards: the 1200 × 630 px picture a page shows when it is shared on LinkedIn,
X, Slack or Mastodon (its Open Graph ``og:image``).

A ``LinkCard`` holds a page's title, a short kicker above it and, when the page has one, its
lead drawing, fitted on white beside the title; without a drawing the title fills the card,
with the lede under it. Its footer carries the notice (by default © the year given
ictdesign.dev · CC BY 4.0), which the SVG and PNG record in their metadata too. Like a
reference sheet, a card depends only on what it says, so the same card gives the same bytes.
The docs site draws one for every blog post (``scripts/docs_cards.py``).

A ``ReleaseCard`` is the card of a release announcement: like a video's thumbnail, it says
what the release brings at a glance, with the version large, a short headline and two to four
``Highlight`` tiles, each a drawing the release makes with a label of a few words. It has
three ``_LAYOUTS``: ``grid`` (the version beside a 2 × 2 grid of tiles; an odd tile out takes
the last row), ``hero`` (one tile large, the others small beside the version) and ``strip``
(the headline across the top, the tiles in a row under it). Its deep blue ground stands apart
in light and dark feeds alike.

>>> from ictdesign.draw import Drawing, Rect
>>> body = Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, fill="#257de0"))
>>> card = LinkCard("A blue box", body, kicker="ictdesign blog", year="2026")
>>> d = card.page()
>>> d.view, FORMATS["card"].width_px, FORMATS["card"].height_px
((0.0, 0.0, 300.0, 157.5), 1200, 630)
>>> card.metadata()["rights"]
'© 2026 ictdesign.dev · CC BY 4.0'
>>> tiles = [Highlight("Blue boxes", body), Highlight("More blue boxes", body)]
>>> release = ReleaseCard("0.6", "Boxes, drawn blue", tiles, year="2026")
>>> release.page().view, release.metadata()["title"]
((0.0, 0.0, 300.0, 157.5), '0.6: Boxes, drawn blue')
"""

from dataclasses import dataclass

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
    text_width,
    translate,
    wrap,
)
from ..draw.drawing import Layer
from .layout import (
    ACCENT,
    CREDIT,
    CREDIT_URL,
    FORMATS,
    LICENSE,
    LICENSE_URL,
    YEAR,
    ReferenceSheetError,
    place_logo,
)
from .layout import notice as default_notice

CARD = FORMATS["card"]  # 300 × 157.5 mm at 4 px to the mm: 1200 × 630 px
EDGE = "#d6d5cf"  # the rule over the footer and the drawing's frame
MARGIN_MM = 12.0


def _fit(d: Drawing, body: Drawing, box: tuple[float, float, float, float],
         styles: dict[str, Style], *, pad: float = 3.0, fill: str = "#ffffff",
         edge: str | None = EDGE, rx: float = 0.0,
         crop: tuple[float, float, float, float] | None = None) -> None:  # fmt: skip
    """``body`` scaled to fit, centered, on a white tile at ``box`` (x, y, w, h) in ``d``.
    ``crop`` (x, y, width, height, as fractions of the drawing's view) fits that part of it
    instead, and shows what else of the drawing falls on the tile."""
    from ..draw.sheets import fold

    bx, by, bw, bh = box
    d.add(Rect(bx, by, bw, bh, fill=fill, stroke=edge or fill, width=0.3, rx=rx, layer="frame"))
    vx, vy, vw, vh = body.view
    if crop is not None:
        fx, fy, fw, fh = crop
        vx, vy, vw, vh = vx + fx * vw, vy + fy * vh, fw * vw, fh * vh
    k = min((bw - 2 * pad) / vw, (bh - 2 * pad) / vh)
    ox = bx + (bw - vw * k) / 2
    oy = by + (bh - vh * k) / 2
    for name, lay in body.layers.items():
        d.layers.setdefault(name, lay)
    items = fold(body, translate(ox, oy) @ scale(k) @ translate(-vx, -vy), styles)
    if crop is None:
        d.add(*items)
    else:
        d.add(Group(tuple(items), clip=(bx + 0.4, by + 0.4, bw - 0.8, bh - 0.8)))


LOGO_MM = 30.0  # the footer logo's width: 120 px of the card's 1200
_MASTHEAD_LOGO_MM = 50.0  # the logo's width over a release card's version: 200 px


@dataclass(frozen=True, slots=True)
class LinkCard:
    """A link preview card for a page.

    Parameters
    ----------
    title
        The page's title, wrapped to at most four lines.
    body
        The page's lead drawing, fitted on white to the right of the title; None for a card
        of the title alone.
    kicker
        A short line over the title: where the page is (``ictdesign blog · Milestones``).
    lede
        A sentence under the title, shown when there is no drawing.
    alt
        What the card shows, for its metadata; by default its title.
    year
        The notice's year: the page's, so a card doesn't change with the clock.
    notice
        The copyright and license notice, by default ``notice(year)``.
    """

    title: str
    body: Drawing | None = None
    kicker: str = ""
    lede: str = ""
    alt: str = ""
    year: str = YEAR
    notice: str = ""

    def __post_init__(self):
        if not self.title.strip():
            raise ReferenceSheetError("A link card needs a title.")

    def notice_text(self) -> str:
        return self.notice or default_notice(self.year)

    def metadata(self) -> dict[str, str]:
        """What the SVG's and PNG's metadata say of the card."""
        return {"title": self.title, "creator": CREDIT, "publisher": CREDIT, "date": self.year,
                "rights": self.notice_text(), "license": LICENSE_URL}  # fmt: skip

    def _title(self, d: Drawing, x: float, y: float, width: float, sizes) -> float:
        """The title set at the largest of ``sizes`` (mm) that takes four lines or fewer
        across ``width``; the y under it."""
        for size in sizes:
            lines = wrap(self.title, size, width * 0.97)
            if len(lines) <= 4:
                break
        else:
            raise ReferenceSheetError(f"The title {self.title!r} is too long for a link card.")
        for line in lines:
            d.add(Text(x, y, line, size, color=INK, anchor="start", valign="top",
                       layer="labels"))  # fmt: skip
            y += size * 1.22
        return y

    def page(self) -> Drawing:
        """The card as a drawing, 300 × 157.5 mm (1200 × 630 px in ``png``)."""
        w, h, m = CARD.width_mm, CARD.height_mm, MARGIN_MM
        styles: dict[str, Style] = {}
        d = Drawing(view=(0.0, 0.0, w, h), units="mm", stroke=0.2, font=2.0, title=self.title,
                    desc=self.alt or self.title, styles=styles,
                    layers={"frame": Layer(7, label="Card"), "0": Layer(7, label="Drawing"),
                            "labels": Layer(7, label="Title")})  # fmt: skip
        d.add(Rect(0, 0, w, h, fill=PAPER, stroke=PAPER, layer="frame"))
        d.add(Rect(0, 0, w, 2.0, fill=ACCENT, stroke=ACCENT, layer="frame"))
        foot = h - 8.0  # the footer's baseline
        rule = foot - 7.0
        d.add(Line(m, rule, w - m, rule, stroke=EDGE, width=0.3, layer="frame"))
        d.add(Text(m, foot, self.notice_text(), 4.0, color=MUTED, anchor="start",
                   valign="baseline", layer="frame"))  # fmt: skip
        place_logo(d, w - m - LOGO_MM, (rule + h) / 2, LOGO_MM, styles)
        top = m + 1.0
        text_w = w - 2 * m if self.body is None else 0.4 * (w - 2 * m)
        y = top
        if self.kicker:
            d.add(Text(m, y, self.kicker, 5.0, color=ACCENT, anchor="start", valign="top",
                       layer="labels"))  # fmt: skip
            y += 10.0
        sizes = (13.0, 11.0, 9.5) if self.body is None else (9.0, 8.0, 7.0, 6.0)
        y = self._title(d, m, y, text_w, sizes)
        if self.body is None:
            if self.lede:
                y += 3.0
                for line in wrap(self.lede, 5.5, text_w * 0.97)[:3]:
                    d.add(Text(m, y, line, 5.5, color=MUTED, anchor="start", valign="top",
                               layer="labels"))  # fmt: skip
                    y += 7.5
            return d
        # The drawing, fitted on white in the rest of the card.
        bx = m + text_w + 8.0
        _fit(d, self.body, (bx, top, w - m - bx, rule - 5.0 - top), styles)
        return d

    def svg(self) -> bytes:
        """The card as a standalone SVG file, with its ``metadata()`` in RDF."""
        from ..draw import svg_file

        return svg_file(self.page(), metadata=self.metadata())

    def png(self) -> bytes:
        """The card as a 1200 × 630 px PNG, with its title, credit, notice and license in the
        file's text fields (needs Pillow)."""
        from ..draw.png import png_file

        meta = self.metadata()
        text = {"Title": meta["title"], "Author": CREDIT, "Software": CREDIT,
                "Copyright": meta["rights"], "Description": self.alt or self.title,
                "Source": CREDIT_URL, "Comment": f"{LICENSE}: {meta['license']}"}  # fmt: skip
        return png_file(self.page(), dpi=CARD.dpi, width_px=CARD.width_px, palette=True,
                        text=text)  # fmt: skip


_GROUND = "#0e2a47"  # a release card's ground: a deep blue, apart from light and dark feeds
_GROUND_TEXT = "#ffffff"
_GROUND_MUTED = "#a9bdd3"
_GROUND_ACCENT = "#6aaef5"  # ACCENT, lightened to read on the ground
_LAYOUTS = ("grid", "hero", "strip")


@dataclass(frozen=True, slots=True)
class Highlight:
    """One thing a release brings, for its ``ReleaseCard``: a label of a few words (two
    lines at most on the card) and a drawing the release makes. ``crop`` (x, y, width,
    height, as fractions of the drawing's view) zooms the tile in on part of the drawing,
    such as a plan inside its sheet's frame."""

    label: str
    body: Drawing
    crop: tuple[float, float, float, float] | None = None

    def __post_init__(self):
        if not self.label.strip():
            raise ReferenceSheetError("A highlight needs a label.")
        if self.crop is not None:
            x, y, w, h = self.crop
            if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 - x and 0 < h <= 1 - y):
                raise ReferenceSheetError(
                    f"A highlight's crop is fractions of its drawing, not {self.crop}."
                )


def _bold(d: Drawing, x: float, y: float, text: str, size: float, color: str, **kw) -> None:
    """Text set bold: the bundled face has one weight, so the letters are set three times,
    a hair apart."""
    for dx in (-0.025, 0.0, 0.025):
        d.add(Text(x + dx * size, y, text, size, color=color, layer="labels", **kw))


@dataclass(frozen=True, slots=True)
class ReleaseCard:
    """The link preview card of a release announcement: what the release brings, at a glance.

    Parameters
    ----------
    version
        The release's version, set large (``"0.6"``).
    headline
        A few words on what it brings (``"IFC, pathways in 3D, security and A/V"``), at most
        three lines; set on a line of its own, it starts with a capital.
    highlights
        Two to four ``Highlight`` tiles, the lead first: the ``hero`` layout draws it large.
    layout
        One of ``_LAYOUTS``: ``grid``, ``hero`` or ``strip``.
    kicker
        A short line over the version, in place of the logo, which then goes in the footer.
    alt
        What the card shows, for its metadata; by default the version, headline and labels.
    year
        The notice's year: the release's.
    notice
        The copyright and license notice, by default ``notice(year)``.
    """

    version: str
    headline: str
    highlights: tuple[Highlight, ...] | list[Highlight]
    layout: str = "grid"
    kicker: str = ""
    alt: str = ""
    year: str = YEAR
    notice: str = ""

    def __post_init__(self):
        if not self.version.strip() or not self.headline.strip():
            raise ReferenceSheetError("A release card needs a version and a headline.")
        if not 2 <= len(self.highlights) <= 4:
            raise ReferenceSheetError(
                f"A release card shows 2 to 4 highlights, not {len(self.highlights)}."
            )
        if self.layout not in _LAYOUTS:
            raise ReferenceSheetError(
                f"No release card layout {self.layout!r}; use one of {', '.join(_LAYOUTS)}."
            )
        object.__setattr__(self, "highlights", tuple(self.highlights))

    def _shown(self) -> str:
        return self.headline[:1].upper() + self.headline[1:]

    @property
    def title(self) -> str:
        return f"{self.version}: {self.headline}"

    def notice_text(self) -> str:
        return self.notice or default_notice(self.year)

    def alt_text(self) -> str:
        labels = "; ".join(h.label for h in self.highlights)
        return self.alt or f"{self.kicker or 'ictdesign'} {self.title}. Highlights: {labels}."

    def metadata(self) -> dict[str, str]:
        """What the SVG's and PNG's metadata say of the card."""
        return {"title": self.title, "creator": CREDIT, "publisher": CREDIT, "date": self.year,
                "rights": self.notice_text(), "license": LICENSE_URL}  # fmt: skip

    # -- the parts every layout shares

    def _ground(self) -> tuple[Drawing, dict[str, Style], float]:
        """The dark card with its footer; the y of the rule over the footer."""
        w, h, m = CARD.width_mm, CARD.height_mm, MARGIN_MM
        styles: dict[str, Style] = {}
        d = Drawing(view=(0.0, 0.0, w, h), units="mm", stroke=0.2, font=2.0, title=self.title,
                    desc=self.alt_text(), styles=styles,
                    layers={"frame": Layer(7, label="Card"), "0": Layer(7, label="Drawing"),
                            "labels": Layer(7, label="Title")})  # fmt: skip
        d.add(Rect(0, 0, w, h, fill=_GROUND, stroke=_GROUND, layer="frame"))
        d.add(Rect(0, 0, w, 2.0, fill=ACCENT, stroke=ACCENT, layer="frame"))
        foot = h - 6.0
        d.add(Text(m, foot, self.notice_text(), 3.6, color=_GROUND_MUTED, anchor="start",
                   valign="baseline", layer="frame"))  # fmt: skip
        if self.kicker:
            place_logo(d, w - m - LOGO_MM, h - 6.3, LOGO_MM, styles, dark=True)
        else:
            d.add(Text(w - m, foot, "www.ictdesign.dev", 4.6, color=_GROUND_ACCENT, anchor="end",
                       valign="baseline", layer="frame", meta=Meta(href=CREDIT_URL)))  # fmt: skip
        return d, styles, foot - 7.0

    def _brand(self, d: Drawing, styles: dict[str, Style], x: float, y: float) -> float:
        """The logo, or the kicker given in its place, at the top of the card; the y the
        version starts at."""
        if self.kicker:
            d.add(Text(x, y, self.kicker, 6.0, color=_GROUND_ACCENT, anchor="start", valign="top",
                       layer="labels"))  # fmt: skip
            return y + 9.0
        place_logo(d, x, y + 6.2, _MASTHEAD_LOGO_MM, styles, dark=True)
        return y + 20.0

    def _masthead(self, d: Drawing, styles: dict[str, Style], x: float, y: float,
                  width: float, *, version_mm: float = 30.0,
                  sizes=(8.0, 7.0, 6.0)) -> float:  # fmt: skip
        """The logo, the version and the headline in a column; the y under them."""
        y = self._brand(d, styles, x, y)
        _bold(d, x - version_mm * 0.04, y, self.version, version_mm, _GROUND_TEXT,
              anchor="start", valign="top")  # fmt: skip
        y += version_mm * 0.78 + 6.0
        for size in sizes:
            lines = wrap(self._shown(), size, width * 0.97)
            if len(lines) <= 3:
                break
        else:
            raise ReferenceSheetError(f"The headline {self.headline!r} is too long for a card.")
        for line in lines:
            d.add(Text(x, y, line, size, color=_GROUND_TEXT, anchor="start", valign="top",
                       layer="labels"))  # fmt: skip
            y += size * 1.22
        return y

    def _label(self, d: Drawing, x: float, y: float, width: float, text: str,
               size: float = 6.0, *, valign: str = "top") -> None:  # fmt: skip
        """A highlight's label, bold, in at most two lines across ``width``."""
        for s in (size, size * 0.9, size * 0.8):
            lines = wrap(text, s, width)
            if len(lines) <= 2:
                break
        else:
            raise ReferenceSheetError(f"The label {text!r} is too long for its tile.")
        if valign == "bottom":
            y -= (len(lines) - 1) * s * 1.2
        for line in lines:
            _bold(d, x, y, line, s, _GROUND_TEXT, anchor="start", valign=valign)
            y += s * 1.2

    # -- the layouts

    def _grid(self) -> Drawing:
        d, styles, rule = self._ground()
        w, m = CARD.width_mm, MARGIN_MM
        top = m + 1.0
        col = 82.0
        self._masthead(d, styles, m, top, col)
        hs = self.highlights
        x0 = m + col + 8.0
        cols = 2
        rows = (len(hs) + 1) // 2
        gap, label_h = 6.0, 9.0
        tw = (w - m - x0 - gap * (cols - 1)) / cols
        th = (rule - top - (rows - 1) * gap) / rows - label_h
        for i, h in enumerate(hs):
            r, c = divmod(i, cols)
            x = x0 + c * (tw + gap)
            y = top + r * (th + label_h + gap)
            # an odd tile out takes the whole last row
            w_i = 2 * tw + gap if len(hs) % 2 and i == len(hs) - 1 else tw
            _fit(d, h.body, (x, y, w_i, th), styles, edge=None, rx=1.2, crop=h.crop)
            self._label(d, x, y + th + 2.0, w_i, h.label, 5.6)
        return d

    def _hero(self) -> Drawing:
        d, styles, rule = self._ground()
        w, m = CARD.width_mm, MARGIN_MM
        top = m + 1.0
        lead, rest = self.highlights[0], self.highlights[1:]
        hero_w = 160.0
        label_h = 10.0
        _fit(d, lead.body, (m, top, hero_w, rule - top - label_h), styles, edge=None, rx=1.2,
             crop=lead.crop)  # fmt: skip
        self._label(d, m, rule - label_h + 2.5, hero_w, lead.label, 6.4)
        x = m + hero_w + 9.0
        col = w - m - x
        y = self._masthead(d, styles, x, top, col, version_mm=26.0, sizes=(6.6, 6.0, 5.4)) + 3.0
        gap = 3.0
        th = (rule - y - gap * (len(rest) - 1)) / len(rest)
        tw = min(th * 1.6, col * 0.46)
        for i, h in enumerate(rest):
            ty = y + i * (th + gap)
            _fit(d, h.body, (x, ty, tw, th), styles, pad=1.5, edge=None, rx=1.0, crop=h.crop)
            self._label(d, x + tw + 4.0, ty + th / 2, col - tw - 4.0, h.label, 5.2,
                        valign="middle")  # fmt: skip
        return d

    def _strip(self) -> Drawing:
        d, styles, rule = self._ground()
        w, m = CARD.width_mm, MARGIN_MM
        top = m + 1.0
        version_mm = 20.0
        vy = self._brand(d, styles, m, top) - 1.0
        _bold(d, m - 0.8, vy, self.version, version_mm, _GROUND_TEXT, anchor="start",
              valign="top")  # fmt: skip
        hx = m + text_width(self.version, version_mm) * 1.06 + 8.0
        for size in (8.0, 7.0, 6.0):
            lines = wrap(self._shown(), size, w - m - hx)
            if len(lines) <= 2:
                break
        hy = vy + version_mm * 0.72 / 2 - (len(lines) - 1) * size * 0.61
        for line in lines:
            d.add(Text(hx, hy, line, size, color=_GROUND_TEXT, anchor="start", valign="middle",
                       layer="labels"))  # fmt: skip
            hy += size * 1.22
        hs = self.highlights
        gap, label_h = 5.0, 18.0
        y = vy + version_mm * 0.78 + 8.0
        tw = (w - 2 * m - gap * (len(hs) - 1)) / len(hs)
        th = rule - y - label_h
        for i, h in enumerate(hs):
            x = m + i * (tw + gap)
            d.add(Rect(x, y, tw, 1.2, fill=_GROUND_ACCENT, stroke=_GROUND_ACCENT, layer="frame"))
            self._label(d, x, y + 3.5, tw, h.label, 5.6)
            _fit(d, h.body, (x, y + label_h, tw, th), styles, pad=2.0, edge=None, rx=1.2,
                 crop=h.crop)  # fmt: skip
        return d

    def page(self) -> Drawing:
        """The card as a drawing, 300 × 157.5 mm (1200 × 630 px in ``png``)."""
        return {"grid": self._grid, "hero": self._hero, "strip": self._strip}[self.layout]()

    def svg(self) -> bytes:
        """The card as a standalone SVG file, with its ``metadata()`` in RDF."""
        from ..draw import svg_file

        return svg_file(self.page(), metadata=self.metadata())

    def png(self) -> bytes:
        """The card as a 1200 × 630 px PNG, with its title, credit, notice and license in the
        file's text fields (needs Pillow)."""
        from ..draw.png import png_file

        meta = self.metadata()
        text = {"Title": meta["title"], "Author": CREDIT, "Software": CREDIT,
                "Copyright": meta["rights"], "Description": self.alt_text(),
                "Source": CREDIT_URL, "Comment": f"{LICENSE}: {meta['license']}"}  # fmt: skip
        return png_file(self.page(), dpi=CARD.dpi, width_px=CARD.width_px, background=_GROUND,
                        text=text)  # fmt: skip
