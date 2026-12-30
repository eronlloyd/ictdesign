"""Reference sheet: cable listings and substitution, from ``cabling.listings``
(``data/cable_listings.toml``): the listing marks for communications, coaxial, optical fiber
and power-limited cables, by the space each is listed for, and which listing may go where
another is called for. Articles are cited by section; every row needs validation.
"""

from ..cabling.listings import FAMILIES, SPACES, listings, substitutes
from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width, wrap
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
_COL_W_MM = 38.0
ROW_H_MM = 20.0
_CHIP_H_MM = 7.0
_SPACE_NAMES = {"plenum": "Plenum", "riser": "Riser", "general": "General purpose",
               "limited": "Limited use"}  # fmt: skip
_SPACE_NOTES = {"plenum": "air-handling spaces", "riser": "vertical runs between floors",
               "general": "within a floor", "limited": "dwellings, raceways"}  # fmt: skip
SHADES = {"plenum": "#e3eefb", "riser": "#eaf5e1", "general": "#fdf1e3", "limited": "#f1f1f1"}


def grid() -> Drawing:
    """The listings in a grid: a column per family, a row per space, most demanding at the
    top, with an arrow down the side: a cable may replace any below it in its column."""
    sz = FONT_MM
    label_w = max(text_width(_SPACE_NAMES[s], sz) for s in SPACES) + 10
    head_lines = {f: wrap(n, sz * 0.9, _COL_W_MM - 2) for f, n in FAMILIES.items()}
    head_h = max(len(v) for v in head_lines.values()) * sz * 1.25 + 3
    out: list = []
    for j, lines in enumerate(head_lines.values()):
        hx = label_w + j * _COL_W_MM + _COL_W_MM / 2
        for k, line in enumerate(lines):
            out.append(Text(hx, sz + k * sz * 1.25, line, sz * 0.9, color=INK,
                            valign="baseline"))  # fmt: skip
    by: dict[tuple[str, str], list[str]] = {}
    for item in listings():
        by.setdefault((item.family, item.space), []).append(item.code)
    for i, space in enumerate(SPACES):
        y = head_h + i * ROW_H_MM
        out.append(Rect(0, y, label_w + len(FAMILIES) * _COL_W_MM, ROW_H_MM - 1.5,
                        fill=SHADES[space], stroke=SHADES[space]))  # fmt: skip
        out.append(Text(8, y + ROW_H_MM / 2 - sz * 0.6, _SPACE_NAMES[space], sz, color=INK,
                        anchor="start"))  # fmt: skip
        out.append(Text(8, y + ROW_H_MM / 2 + sz * 0.7, _SPACE_NOTES[space], sz * 0.75,
                        color=MUTED, anchor="start"))  # fmt: skip
        for j, fam in enumerate(FAMILIES):
            codes = by.get((fam, space), [])
            if not codes:
                out.append(Text(label_w + j * _COL_W_MM + _COL_W_MM / 2, y + ROW_H_MM / 2 - 0.7,
                                "—", sz, color=MUTED))  # fmt: skip
                continue
            widths = [text_width(c, sz) + 4 for c in codes]
            total = sum(widths) + 2 * (len(codes) - 1)
            cx = label_w + j * _COL_W_MM + (_COL_W_MM - total) / 2
            for c, w in zip(codes, widths, strict=True):
                cy = y + (ROW_H_MM - 1.5 - _CHIP_H_MM) / 2
                out.append(Rect(cx, cy, w, _CHIP_H_MM, fill="#ffffff", stroke=INK, width=0.3))
                out.append(Text(cx + w / 2, cy + _CHIP_H_MM / 2, c, sz, color=INK))
                cx += w + 2
    # the arrow: down the left edge, from plenum to limited use
    top, bottom = head_h + 2, head_h + len(SPACES) * ROW_H_MM - 4
    out.append(Line(3, top, 3, bottom, stroke=INK, width=0.4))
    out.append(Line(1.6, bottom - 2.4, 3, bottom, stroke=INK, width=0.4))
    out.append(Line(4.4, bottom - 2.4, 3, bottom, stroke=INK, width=0.4))
    note_y = head_h + len(SPACES) * ROW_H_MM + sz * 1.2
    note = (
        "Down a column: a cable may go where any listing below it is called for. Across: "
        "communications cable may replace coaxial and power-limited cable at the same "
        "level, Class 3 may replace Class 2, nonconductive fiber may replace conductive."
    )
    width = label_w + len(FAMILIES) * _COL_W_MM
    lines = wrap(note, sz * 0.85, width)
    for k, line in enumerate(lines):
        out.append(Text(0, note_y + k * sz * 1.2, line, sz * 0.85, color=MUTED, anchor="start",
                        valign="top"))  # fmt: skip
    d = Drawing(view=(0, 0, width, note_y + len(lines) * sz * 1.2), units="mm", stroke=0.25,
                font=sz, title="Cable listings by space")  # fmt: skip
    d.add(*out)
    return d


def substitute_rows() -> list[tuple[str, str]]:
    """For each listing called for, what may be installed instead.

    >>> dict(substitute_rows())["CMR"]
    'CMP'
    >>> dict(substitute_rows())["CL2"]
    'CMP, CMR, CMG, CM, CL3P, CL3R, CL3, CL2P, CL2R'
    """
    return [(x.code, ", ".join(s.code for s in substitutes(x.code)) or "—")
            for x in listings()]  # fmt: skip


def _listings_drawing() -> Drawing:
    """The grid, and beside it what may replace each listing."""
    rows = substitute_rows()
    half = (len(rows) + 1) // 2
    cols = [Column("Called for", 22), Column("May be replaced by", 62)]
    left = Table("Substitutions", cols, rows[:half], size=FONT_MM)
    right = Table("Substitutions (continued)", cols, rows[half:], size=FONT_MM)
    how = paragraph(
        "The mark on the jacket says where a cable may run: P for plenum, R for riser, G or "
        "no letter for general use, X for limited use. A design calls for the least it needs; "
        "the installer may always put in a cable listed for a more demanding space in the "
        "same family. Check the AHJ's adopted code edition and any local amendment.",
        grid().view[2], FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([drawing(grid()), how], GAP_MM), table(left), table(right)]],
                   "Cable listings and substitution")  # fmt: skip


def _listing_table() -> DataTable:
    """The listings as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": x.code.lower(), "code": x.code, "family": x.family_name, "space": x.space,
         "replaces": ", ".join(x.replaces), "source": x.source} for x in listings())  # fmt: skip
    return DataTable("listings", "Cable listings", "code",
                     (Field("code", "Listing"), Field("family", "Family"),
                      Field("space", "Space"), Field("replaces", "May replace")),
                     rows)  # fmt: skip


def cable_listings() -> ReferenceSheet:
    """NEC cable listings and which may replace which.

    >>> s = cable_listings()
    >>> s.slug, s.category
    ('cable-listings', 'Standards and units')
    """
    alt = ("Grid of cable listings by family and space: "
           + "; ".join(f"{x.code} {x.family_name}, {x.space}" for x in listings())
           + ". What may replace each: "
           + "; ".join(f"{a}: {b}" for a, b in substitute_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="cable-listings",
        title="Cable listings and substitution: CMP, CMR, CM, OFNP, OFNR and the rest",
        lede=(
            "The listing mark on a communications, coaxial, fiber or power-limited cable says "
            "which spaces it may run in, and which other listings it may stand in for: a "
            "plenum cable may go anywhere its family's riser or general cable is called for."
        ),
        body=_listings_drawing(),
        alt=alt,
        notes=(
            "US listings under the NEC; other countries rate cables differently (in the EU, "
            "by EN 50575 reaction-to-fire classes). Hybrid and composite cables follow their "
            "own rules.",
        ),
        sources=tuple(dict.fromkeys(x.source for x in listings())),
        verify=(
            "NEC 2023 800.154, 770.154 and 722.135 substitution rules, row by row",
            "the AHJ's adopted edition",
        ),
        formats=("wide", "letter", "a4"),
        data=(_listing_table(),),
        category="Standards and units",
        revision=3,  # r3: IBM Plex and the new logo
    )
