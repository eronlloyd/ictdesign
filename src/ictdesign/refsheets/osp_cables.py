"""Reference sheet: outside plant cable constructions compared, loose tube to filled copper,
from ``cabling.osp`` and ``data/osp_cables.toml``."""

from ..cabling.osp import OspCable, osp_cables
from ..draw import Drawing
from ..draw.chart import PALETTE, Axis, BarChart, Series
from ..draw.sheets import Column, Table
from .data import DataTable, Field
from .layout import ReferenceSheet

CHART_W_MM, CHART_H_MM = 190.0, 178.0
FONT_MM = 3.6
NAMES = {"adss": "ADSS", "figure-8": "Figure-8"}  # constructions not named by capitalizing


def _count(c: OspCable) -> str:
    return f"{c.fibers}F" if c.fibers else f"{c.pairs} pr"


def _short(c: OspCable) -> str:
    name = NAMES.get(c.construction) or c.construction.replace("-", " ").capitalize()
    return f"{name} {_count(c)}"


def _n(v: float | None) -> str:
    return "" if v is None else f"{v:g}"


def cable_rows() -> list[tuple[str, ...]]:
    """A row for each cable type: its construction, count, diameter, weight, pulling tension,
    least bend radius, longest span (self-supporting ones) and how it is placed."""
    return [(c.label, _count(c), f"{c.od_mm:g}", f"{c.weight_kg_per_m:g}",
             _n(c.max_tension_n), _n(c.min_bend_radius_mm), _n(c.max_span_m),
             ", ".join(c.placements)) for c in osp_cables()]  # fmt: skip


def cable_table() -> DataTable:
    """A row for each cable type of ``data/osp_cables.toml``.

    >>> row = cable_table().rows[0]
    >>> row["id"], row["od_mm"], row["max_tension_n"]
    ('loose-tube-72', 11.0, 2700.0)
    """
    rows = tuple({"id": c.slug, "name": c.label, "construction": c.construction,
                  "fibers": c.fibers or None, "pairs": c.pairs or None, "od_mm": c.od_mm,
                  "weight_kg_per_m": c.weight_kg_per_m, "max_tension_n": c.max_tension_n,
                  "long_term_tension_n": c.long_term_tension_n,
                  "min_bend_radius_mm": c.min_bend_radius_mm, "max_span_m": c.max_span_m,
                  "placements": ", ".join(c.placements), "armored": c.armored,
                  "dielectric": c.dielectric, "source": c.source}
                 for c in osp_cables())  # fmt: skip
    return DataTable(
        "cables",
        "Outside plant cables",
        "name",
        (Field("name", "Cable"), Field("construction", "Construction"),
         Field("fibers", "Fibers"), Field("pairs", "Pairs"),
         Field("od_mm", "Outside diameter", "mm"), Field("weight_kg_per_m", "Weight", "kg/m"),
         Field("max_tension_n", "Pulling tension, installation", "N"),
         Field("long_term_tension_n", "Tension, long term", "N"),
         Field("min_bend_radius_mm", "Bend radius, installation", "mm"),
         Field("max_span_m", "Longest span, self-supporting", "m"),
         Field("placements", "Placed"), Field("armored", "Armored"),
         Field("dielectric", "All dielectric")),
        rows,
    )  # fmt: skip


def osp_cables_drawing() -> Drawing:
    """A chart of each cable type's diameter, colored by how it is mostly placed, beside a
    table of its weight, tension, bend radius, span and placements."""
    found = osp_cables()
    chart = BarChart(
        tuple(_short(c) for c in found),
        (Series("Outside diameter", tuple(c.od_mm for c in found),
                color=PALETTE[0],
                labels=tuple(f"{c.od_mm:g} mm" for c in found)),),
        value_axis=Axis("Outside diameter (mm)", lo=0),
        across=True,
        value_labels=True,
        legend=False,
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip
    table = Table(
        "Cable types",
        [Column("Cable", 74), Column("Count", 14, "end"), Column("OD (mm)", 16, "end"),
         Column("kg/m", 13, "end"), Column("Pull (N)", 17, "end"),
         Column("Bend (mm)", 18, "end"), Column("Span (m)", 17, "end"),
         Column("Placed", 44)],
        cable_rows(),
        size=3.2,
    )  # fmt: skip
    d = Drawing(view=(0, 0, CHART_W_MM + 12 + table.width, CHART_H_MM), units="mm",
                stroke=0.25, font=FONT_MM, layers=chart.layers(),
                title="Outside plant cables")  # fmt: skip
    d.add(chart.group(0, 0))
    d.add(*table.draw(CHART_W_MM + 12, 6))
    return d


def osp_cables_compared() -> ReferenceSheet:
    """The outside plant cable types side by side: size, weight, pulling tension, bend radius
    and how each is placed, from ``cabling.osp``.

    >>> s = osp_cables_compared()
    >>> s.title
    'Outside plant cables: constructions compared'
    >>> cable_rows()[2][:4]
    ('Loose tube, steel armored, 144F', '144F', '16.5', '0.27')
    """
    found = osp_cables()
    loose = next(c for c in found if c.slug == "loose-tube-144")
    armored = next(c for c in found if c.slug == "loose-tube-armored-144")
    alt = (
        "Bar chart of outside diameter by cable type: "
        + "; ".join(f"{c.label} {c.od_mm:g} mm" for c in found)
        + ". Table of each type's count, weight, pulling tension, bend radius, longest "
        "self-supporting span and placements: "
        + "; ".join(f"{r[0]}: {r[3]} kg/m, placed {r[7]}" for r in cable_rows())
        + "."
    )
    return ReferenceSheet(
        slug="osp-cables",
        title="Outside plant cables: constructions compared",
        lede=(
            f"Armor costs size and weight: a 144-fiber loose tube cable grows from "
            f"{loose.od_mm:g} to {armored.od_mm:g} mm and from {loose.weight_kg_per_m:g} to "
            f"{armored.weight_kg_per_m:g} kg/m, and buys a cable that can be buried, and found "
            "again by its armor."
        ),
        body=osp_cables_drawing(),
        alt=alt,
        notes=(
            "Each row is a typical construction across makers' data sheets, not a product: "
            "use the data sheet of the cable you buy. Pull is the installation tension, bend "
            "the installation bend radius; span is for self-supporting cable only.",
        ),
        sources=tuple(dict.fromkeys(c.source for c in found)),
        verify=("each maker's current data sheet (#670)",),
        formats=("wide", "letter", "a4"),
        data=(cable_table(),),
        category="Outside plant",
        revision=2,  # the ictdesign.dev logo in the footer
    )
