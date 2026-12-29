"""Reference sheet: cable categories and shielding names, from ``copper.media`` and
``copper.interfaces``: each category's ISO class, bandwidth and lengths, how far each BASE-T
rate runs on each, and what the shielding codes (U/UTP to S/FTP) mean, drawn in section."""

from ..copper import interfaces as ci
from ..copper import media
from ..draw import Circle, Drawing, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from .blocks import DATA_LAYERS, GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
CODES = ("U/UTP", "F/UTP", "U/FTP", "S/FTP", "SF/UTP")
FOIL = "#9aa3ab"
BRAID = "#6b5a3a"
_PAIR_COLORS = ("#2c6fbb", "#e87b2c", "#3a9c4a", "#8b5a2b")


def _short(c: media.Cable) -> str:
    aliases = c.aliases if isinstance(c, media.TwistedPair) else ()
    return aliases[0] if aliases else c.name


def _pairs() -> list[media.TwistedPair]:
    """The twisted-pair categories, lowest first."""
    return [c for c in media.cables("twisted-pair") if isinstance(c, media.TwistedPair)]


def category_rows() -> list[tuple[str, ...]]:
    """Each category: its ISO class, bandwidth, conductor gauges, channel and permanent link
    lengths, and insertion loss at 100 MHz where the library has it.

    >>> category_rows()[2]
    ('Cat 6A', 'EA', '500 MHz', '22–24 AWG', '100 m', '90 m', '19.1 dB')
    """
    out: list[tuple[str, ...]] = []
    for c in _pairs():
        il = f"{c.insertion_loss_db(100):.1f} dB" if c.il_db_per_100m else "—"
        out.append((_short(c), c.iso_class, f"{c.max_mhz:g} MHz", f"{c.awg[0]}–{c.awg[1]} AWG",
                    f"{c.channel_m:g} m", f"{c.permanent_link_m:g} m", il))  # fmt: skip
    return out


def category_table() -> DataTable:
    """The categories as data.

    >>> category_table().rows[5]["channel_m"]
    30
    """
    rows: tuple[Row, ...] = tuple(
        {"id": c.slug, "category": _short(c), "iso_class": c.iso_class, "max_mhz": c.max_mhz,
         "channel_m": c.channel_m, "permanent_link_m": c.permanent_link_m,
         "source": c.source} for c in _pairs())  # fmt: skip
    return DataTable("categories", "Twisted-pair categories", "category",
                     (Field("category", "Category"), Field("iso_class", "ISO class"),
                      Field("max_mhz", "Bandwidth", "MHz"), Field("channel_m", "Channel", "m"),
                      Field("permanent_link_m", "Permanent link", "m")), rows)  # fmt: skip


def _base_t() -> list[ci.Interface]:
    return [i for i in ci.interfaces() if i.name.endswith("BASE-T") or i.name.endswith("BASE-TX")]


def reach_rows() -> list[tuple[str, str]]:
    """Each BASE-T rate and how far it runs on each category it lists.

    >>> reach_rows()[4]
    ('10GBASE-T', 'Cat 6 55 m, Cat 6A 100 m')
    """
    out = []
    for i in _base_t():
        parts = [f"{_short(media.cable(cat))} {m:g} m" for cat, m in i.reach]
        out.append((i.name, ", ".join(parts)))
    return out


def section(code: str) -> Drawing:
    """A cable of shielding ``code`` in section: four pairs, a foil on each pair or none, and
    an overall foil, braid, both or none, labeled underneath."""
    s = media.shielding(code)
    d = Drawing(view=(-16, -16, 32, 44), units="mm", stroke=0.25, font=FONT_MM,
                layers=dict(DATA_LAYERS), title=code)  # fmt: skip
    d.add(Circle(0, 0, 14, fill="#f3f2ee", stroke=INK, width=0.5, layer="data"))
    if "braid" in s.overall:
        d.add(Circle(0, 0, 12.6, fill="none", stroke=BRAID, width=1.0, dash=True, layer="data"))
    if "foil" in s.overall:
        r = 11.4 if "braid" in s.overall else 12.4
        d.add(Circle(0, 0, r, fill="none", stroke=FOIL, width=0.8, layer="data"))
    for k, (px, py) in enumerate(((-5, -5), (5, -5), (-5, 5), (5, 5))):
        if s.pairs:
            d.add(Circle(px, py, 4.6, fill="none", stroke=FOIL, width=0.7, layer="data"))
        for dx in (-1.8, 1.8):
            d.add(Circle(px + dx, py, 1.6, fill=_PAIR_COLORS[k], stroke=INK, width=0.2,
                         layer="data"))  # fmt: skip
    d.add(Text(0, 19, code, FONT_MM * 1.2, color=INK, layer="labels"))
    d.add(Text(0, 23.5, f"overall: {s.overall or 'none'}", FONT_MM * 0.8, color=MUTED,
               layer="labels"))  # fmt: skip
    d.add(Text(0, 27, f"pairs: {s.pairs or 'none'}", FONT_MM * 0.8, color=MUTED,
               layer="labels"))  # fmt: skip
    return d


def _categories_drawing() -> Drawing:
    """The shielding sections over the categories and reach tables."""
    cats = Table("Categories",
                 [Column("Category", 24), Column("Class", 16), Column("Bandwidth", 24, "end"),
                  Column("Conductors", 28), Column("Channel", 20, "end"),
                  Column("Perm. link", 22, "end"), Column("IL @ 100 MHz", 26, "end")],
                 category_rows(), size=FONT_MM)  # fmt: skip
    reach = Table("BASE-T reach by category", [Column("Interface", 28), Column("Reach", 70)],
                  reach_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "The code before the slash is the overall screen, after it each pair's: U for none, "
        "F for foil, S for braid. TP is twisted pair. A screen needs a bonded path at both "
        "ends to work. Category is the component rating (TIA); class is the ISO channel. "
        "Cat 8 runs only 30 m, for top-of-rack links.", reach.width, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[drawing(section(c), 1.3) for c in CODES],
                    [table(cats), column([table(reach), how], GAP_MM)]],
                   "Cable categories and shielding")  # fmt: skip


def cable_categories() -> ReferenceSheet:
    """Twisted-pair categories, BASE-T reach and shielding codes.

    >>> s = cable_categories()
    >>> s.slug, s.category
    ('cable-categories', 'Copper')
    """
    alt = ("Cross-sections of five shielding codes: "
           + "; ".join(f"{c}, overall {media.shielding(c).overall or 'none'}, pairs "
                       f"{media.shielding(c).pairs or 'none'}" for c in CODES)
           + ". Table of categories: "
           + "; ".join(f"{r[0]} class {r[1]}, {r[2]}, {r[3]}, channel {r[4]}, permanent link "
                       f"{r[5]}, insertion loss at 100 MHz {r[6]}" for r in category_rows())
           + ". BASE-T reach: " + "; ".join(f"{a} {b}" for a, b in reach_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="cable-categories",
        title="Cable categories and shielding: Cat 5e to Cat 8, U/UTP to S/FTP",
        lede=(
            "A category says how high a frequency the cable carries, and so which Ethernet rate "
            "runs how far on it. The shielding code says what screens the cable as a whole and "
            "each pair inside it."
        ),
        body=_categories_drawing(),
        alt=alt,
        notes=(
            "Insertion loss is the 100 m horizontal cable limit at 20 °C; the library has "
            "no limits yet for Cat 7, 7A and 8.",
        ),
        sources=tuple(
            dict.fromkeys(
                [*(c.source for c in media.cables("twisted-pair")), *(i.source for i in _base_t())]
            )
        ),  # fmt: skip
        verify=("ANSI/TIA-568.2-D and ISO/IEC 11801-1 category limits and shielding codes (#82)",),
        formats=("wide", "letter", "a4"),
        data=(category_table(),),
        category="Copper",
        revision=3,  # r3: IBM Plex and the new logo
    )
