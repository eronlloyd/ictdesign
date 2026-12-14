"""Link preview cards: the 1200 × 630 px picture a page shows when it is shared on LinkedIn,
X, Slack or Mastodon (its Open Graph ``og:image``).

A ``LinkCard`` holds a page's title, a short kicker above it and, when the page has one, its
lead drawing, fitted on white beside the title; without a drawing the title fills the card,
with the lede under it. Its footer carries the notice (by default © the year given
ictdesign.dev · CC BY 4.0), which the SVG and PNG record in their metadata too. Like a
reference sheet, a card depends only on what it says, so the same card gives the same bytes.
The docs site draws one for every blog post (``scripts/docs_cards.py``).

>>> from ictdesign.draw import Drawing, Rect
>>> body = Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, fill="#257de0"))
>>> card = LinkCard("A blue box", body, kicker="ictdesign blog", year="2026")
>>> d = card.page()
>>> d.view, FORMATS["card"].width_px, FORMATS["card"].height_px
((0.0, 0.0, 300.0, 157.5), 1200, 630)
>>> card.metadata()["rights"]
'© 2026 ictdesign.dev · CC BY 4.0'
"""

from dataclasses import dataclass

from ..draw import INK, MUTED, PAPER, Drawing, Line, Meta, Rect, Style, Text, scale, translate, wrap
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
)
from .layout import notice as default_notice

CARD = FORMATS["card"]  # 300 × 157.5 mm at 4 px to the mm: 1200 × 630 px
EDGE = "#d6d5cf"  # the rule over the footer and the drawing's frame
MARGIN_MM = 12.0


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
        from ..draw.sheets import fold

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
        d.add(Text(w - m, foot, "www.ictdesign.dev", 4.0, color=ACCENT, anchor="end",
                   valign="baseline", layer="frame", meta=Meta(href=CREDIT_URL)))  # fmt: skip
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
        bw, bh = w - m - bx, rule - 5.0 - top
        d.add(Rect(bx, top, bw, bh, fill="#ffffff", stroke=EDGE, width=0.3, layer="frame"))
        pad = 3.0
        vx, vy, vw, vh = self.body.view
        k = min((bw - 2 * pad) / vw, (bh - 2 * pad) / vh)
        ox = bx + (bw - vw * k) / 2
        oy = top + (bh - vh * k) / 2
        for name, lay in self.body.layers.items():
            d.layers.setdefault(name, lay)
        d.add(*fold(self.body, translate(ox, oy) @ scale(k) @ translate(-vx, -vy), styles))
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
