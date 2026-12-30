"""The duct banks sheet: a concrete-encased duct bank in section, laid out and checked by
``pathways.ductbank`` and drawn by ``pathways.ductbank_views.section``, its quantities per
100 m, and the APWA uniform colors buried utilities are marked in (``pathways.marking``).
"""

from typing import TYPE_CHECKING

from ..draw import Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width, wrap
from ..pathways.ductbank import (
    DEPTH_REQUIREMENTS,
    DuctBankInput,
    DuctBankResult,
    Rebar,
    calculate,
)
from ..pathways.ductbank_views import section
from ..pathways.marking import utility_colors
from .blocks import GAP_MM, Block, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
SCALE = 0.2  # the section's scale on the sheet
SOIL_MM = 300.0  # the soil drawn over the bank, with a break
LENGTH_M = 100.0  # quantities per this length
USES = {"A1": "communications", "A2": "communications", "A3": "communications",
        "B1": "communications", "B2": "communications"}  # fmt: skip


def bank() -> DuctBankResult:
    """A two-by-three bank of 4 in (103) PVC Schedule 40, one spare, perimeter bars with ties,
    30 in under a parking lot.

    >>> r = bank()
    >>> r.passes, round(r.width_mm, 1), round(r.height_mm, 1)
    (True, 647.7, 457.2)
    """
    return calculate(DuctBankInput("pvc40", ((103, 103, 103), (103, 103, 103)),
                                   rebar=Rebar("perimeter", tie="10"), depth_mm=762.0,
                                   depth_requirement="nec-roadway"))  # fmt: skip


def quantity_rows() -> list[tuple[str, str]]:
    """What the bank takes per 100 m.

    >>> quantity_rows()[0]
    ('Concrete', '23.5 m³')
    """
    r = bank()
    return [("Concrete", f"{r.concrete_m3(LENGTH_M):.1f} m³"),
            ("Longitudinal bars", f"{r.bar_kg(LENGTH_M):,.0f} kg"),
            ("Ties", f"{r.tie_count(LENGTH_M)} ({r.tie_kg(LENGTH_M):,.0f} kg)"),
            ("Excavation", f"{r.excavation_m3(LENGTH_M):.1f} m³"),
            ("Backfill", f"{r.backfill_m3(LENGTH_M):.1f} m³")]  # fmt: skip


def depth_rows() -> list[tuple[str, str]]:
    """The least burial depths the library checks against.

    >>> depth_rows()[2][1]
    '610 mm (24 in)'
    """
    return [(d.label, f"{d.min_depth_mm:,.0f} mm ({d.min_depth_mm / 25.4:g} in)")
            for d in DEPTH_REQUIREMENTS.values()]  # fmt: skip


def _color_key(width: float) -> Block:
    """Each APWA color as a swatch, its name and what it marks."""
    sz = FONT_MM
    sw = sz * 2.2
    name_w = max(text_width(c.name, sz) for c in utility_colors().values()) + sz
    text_w = width - sw - name_w - sz
    rows = [(c, wrap(c.facility, sz * 0.9, text_w)) for c in utility_colors().values()]
    pitch = sz * 1.35
    head = sz * 2.0
    height = head + sum(max(len(ls), 1) * pitch + sz * 0.5 for _, ls in rows)

    def parts(ox: float, oy: float) -> list:
        out: list = [Text(ox, oy + sz * 0.6, "APWA UNIFORM COLOR CODE", sz, color=INK,
                          anchor="start")]  # fmt: skip
        y = oy + head
        for c, lines in rows:
            out.append(Rect(ox, y, sw, sz * 1.3, fill=c.hex, stroke=INK, width=0.2,
                            title=c.name))  # fmt: skip
            out.append(Text(ox + sw + sz * 0.6, y + sz * 0.65, c.name, sz, color=INK,
                            anchor="start"))  # fmt: skip
            for i, ln in enumerate(lines):
                out.append(Text(ox + sw + name_w + sz, y + sz * 0.65 + i * pitch, ln, sz * 0.9,
                                color=MUTED, anchor="start"))  # fmt: skip
            y += max(len(lines), 1) * pitch + sz * 0.5
        return out

    return Block(width, height, parts)


def _banks_drawing() -> "Drawing":
    """The section on the left; the colors, quantities and depths on the right."""
    d = section(bank(), uses=USES, soil_mm=SOIL_MM, title="Duct bank section")
    qty = Table(f"Per {LENGTH_M:g} m of this bank", [Column("Item", 40),
                                                    Column("Quantity", 34, "end")],
                quantity_rows(), size=FONT_MM)  # fmt: skip
    depths = Table("Least depth, grade to envelope", [Column("Rule", 96),
                                                     Column("Depth", 36, "end")],
                   depth_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Positions run A, B down the rows and 1, 2, 3 across. Every conduit sits in concrete "
        "with the same spacing between walls and the same cover to the faces; bars around the "
        "perimeter (the black dots), held by closed ties, stiffen the envelope under "
        "traffic. Depth is measured from finished grade to the top of the envelope. "
        "Orange marks communications; buried ducts, warning tape and locate marks all carry "
        "it. Keep a spare in every bank.",
        depths.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(d, SCALE), column([_color_key(depths.width), table(qty)], GAP_MM),
                     column([table(depths), how], GAP_MM)]],
                   "Duct banks and conduit colors")  # fmt: skip


def _colors_table() -> DataTable:
    """The utility colors, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": c.slug, "color": c.name, "facility": c.facility, "hex": c.hex,
         "source": c.source}
        for c in utility_colors().values()
    )  # fmt: skip
    return DataTable("colors", "APWA uniform color code", "color",
                     (Field("color", "Color"), Field("facility", "Marks"),
                      Field("hex", "Screen color")), rows)  # fmt: skip


def duct_banks() -> ReferenceSheet:
    """Duct banks and conduit colors.

    >>> s = duct_banks()
    >>> s.slug, s.category
    ('duct-banks', 'Pathways and spaces')
    """
    r = bank()
    alt = (f"A concrete-encased duct bank in section, {r.width_mm:,.0f} by {r.height_mm:,.0f} mm, "
           "two rows of three 4 in PVC Schedule 40 conduits, five orange for communications and "
           "one spare, perimeter bars with ties, 762 mm (30 in) under finished grade. Per 100 m: "
           + "; ".join(" ".join(q) for q in quantity_rows()) + ". Colors: "
           + "; ".join(f"{c.name}, {c.facility}" for c in utility_colors().values())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="duct-banks",
        title="Duct banks and conduit colors: a section and the color code",
        lede=(
            "A duct bank sets a grid of conduits in a concrete envelope, spaced and covered "
            "evenly and buried below grade; every buried utility is marked in the color of "
            "what it carries, orange for communications."
        ),
        body=_banks_drawing(),
        alt=alt,
        notes=(
            "Depths are minimums, grade to the top of the envelope; the owner's standard or "
            "the utility's often asks for more. Screen colors are close to the safety colors, "
            "not a specification.",
        ),
        sources=(
            r.inp.depth_source,
            next(iter(utility_colors().values())).source,
            "ASTM F512 and NEMA TC 2 conduit sizes; ASTM A615 bars",
        ),
        verify=(
            "APWA colors in data/utility_colors.toml",
            "NEC Table 300.5 depths in data/depth.toml for the edition adopted locally",
        ),
        formats=("wide", "letter", "a4"),
        data=(_colors_table(),),
        category="Pathways and spaces",
        revision=4,  # r4: lines end inside their arrowheads
    )
