"""Reference sheet: optical cable sizes and constructions, loose tube, flat ribbon and rollable
ribbon, from ``cabling.constructions`` and its makers' data sheets."""

from ..cabling.constructions import CONSTRUCTIONS, CableConstruction, cable, cables, cross_section
from ..cabling.constructions import sources as cable_sources
from ..cabling.splices import color_sources
from ..draw import INK, MUTED, Drawing, Group, Rect, Text, scale, translate
from ..draw.chart import PALETTE, Axis, BarChart, Series
from .data import DataTable, Field
from .layout import ReferenceSheet

SHOWN = ("corning-altos-288", "corning-sst-ultraribbon-864", "corning-rocketribbon-xd-1728",
         "afl-wtc-swr-6912")  # fmt: skip
TONE = dict(zip(CONSTRUCTIONS, PALETTE, strict=False))
CHART_W_MM, CHART_H_MM = 205.0, 178.0
SECTION_SCALE = 2.5  # every cross-section at this scale, so their sizes compare
FONT_MM = 3.6


def _short(c: CableConstruction) -> str:
    return f"{c.maker} {c.family.split(',')[0]}, {c.fibers}F"


CABLE_FIELDS = (
    Field("name", "Cable"),
    Field("maker", "Maker"),
    Field("family", "Family"),
    Field("construction", "Construction"),
    Field("fibers", "Fibers"),
    Field("od_mm", "Outside diameter", "mm"),
    Field("fibers_per_mm2", "Fiber density", "fibers/mm²"),
    Field("fiber_um", "Fiber coating", "µm"),
    Field("weight_kg_per_km", "Weight", "kg/km"),
    Field("units", "Tubes or subunits"),
    Field("fibers_per_unit", "Fibers per unit"),
    Field("unit_mm", "Tube or subunit diameter", "mm"),
    Field("ribbon_fibers", "Fibers a ribbon"),
)


def cable_table() -> DataTable:
    """A row for each cable of ``data/fiber_constructions.toml``, with only the values its data
    sheet gives, and its fiber density.

    >>> row = cable_table().rows[0]
    >>> row["id"], row["od_mm"], row["fibers_per_mm2"]
    ('corning-altos-72', 10.5, 0.83)
    """
    rows = []
    for c in cables():
        row: dict = {
            "id": c.slug,
            "name": c.label,
            "construction": CONSTRUCTIONS[c.construction],
            "fibers_per_mm2": round(c.fibers_per_mm2, 2),
            "source": c.source,
        }
        for f in CABLE_FIELDS:
            if f.name not in row:
                row[f.name] = getattr(c, f.name) or None
        rows.append(row)
    return DataTable("cables", "Optical cables", "name", CABLE_FIELDS, tuple(rows))


def size_chart() -> BarChart:
    """Every cable's outside diameter, one bar each, colored by its construction and labeled
    with its fibers per square millimeter."""
    found = cables()
    return BarChart(
        tuple(_short(c) for c in found),
        (Series("Outside diameter", tuple(c.od_mm for c in found),
                colors=tuple(TONE[c.construction] for c in found),
                labels=tuple(f"{c.od_mm:g} mm · {c.fibers_per_mm2:.1f} fibers/mm²"
                             for c in found)),),
        value_axis=Axis("Outside diameter (mm)", lo=0),
        across=True,
        value_labels=True,
        legend=False,
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip


def sections_drawing(slugs: tuple[str, ...] = SHOWN, gap_mm: float = 10.0) -> Drawing:
    """The cables named, end on, side by side at one scale, each over its name, diameter,
    fiber count and density.

    Parameters
    ----------
    slugs
        The cables' slugs.
    gap_mm
        The space between them.

    Returns
    -------
    Drawing
        The cross sections.
    """
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Cross-sections")
    x = 0.0
    tallest = max(cable(s).od_mm for s in slugs) * SECTION_SCALE
    for s in slugs:
        c = cable(s)
        w = c.od_mm * SECTION_SCALE
        cx, cy = x + w / 2, tallest / 2
        d.add(Group(tuple(cross_section(c)), translate(cx, cy) @ scale(SECTION_SCALE)))
        lines = [(CONSTRUCTIONS[c.construction], INK),
                 (f"{c.maker} {c.family.split(',')[0]}", MUTED),
                 (f"{c.fibers} fibers, {c.od_mm:g} mm", INK),
                 (f"{c.fibers_per_mm2:.1f} fibers/mm²", MUTED)]  # fmt: skip
        for k, (text, color) in enumerate(lines):
            d.add(Text(cx, tallest + 7 + k * FONT_MM * 1.45, text, FONT_MM, color=color))
        x += max(w, 66.0) + gap_mm
    return d.fit(1)


def fiber_cables_drawing() -> Drawing:
    """The size chart beside the cross-sections at one scale, with a key to the constructions."""
    chart = size_chart()
    sections = sections_drawing()
    vx, vy, _vw, vh = sections.view
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, layers=chart.layers(),
                title="Optical cable sizes and constructions")  # fmt: skip
    d.add(chart.group(0, 0))
    left = CHART_W_MM + 14
    d.add(Text(left, 2, f"End on, to scale (×{SECTION_SCALE:g})", FONT_MM * 1.3, anchor="start",
               valign="top", color=INK))  # fmt: skip
    d.add(Group(tuple(sections.items), translate(left - vx, 14 - vy)))
    y = 14 + vh + 10
    for k, (slug, name) in enumerate(CONSTRUCTIONS.items()):
        x = left + k * 70
        d.add(Rect(x, y, 6, 4, fill=TONE[slug], stroke=TONE[slug]))
        d.add(Text(x + 8, y + 2, name, FONT_MM, anchor="start", color=INK))
    return d.fit(1)


def fiber_cables() -> ReferenceSheet:
    """Optical cable sizes by fiber count for loose tube, flat ribbon and rollable ribbon, from
    ``cabling.constructions``.

    >>> s = fiber_cables()
    >>> s.title
    'Optical cable sizes: loose tube, flat ribbon and rollable ribbon'
    """
    found = cables()
    shown = [cable(s) for s in SHOWN]
    densest = max(found, key=lambda c: c.fibers_per_mm2)
    loose = max(cables("loose-tube"), key=lambda c: c.fibers_per_mm2)
    alt = (
        "Bar chart of outside diameter for "
        + "; ".join(f"{_short(c)} ({CONSTRUCTIONS[c.construction].lower()}): {c.od_mm:g} mm, "
                    f"{c.fibers_per_mm2:.1f} fibers per square millimeter" for c in found)
        + ". Beside it, four cables end on at one scale: "
        + "; ".join(f"{c.label}, {c.od_mm:g} mm" for c in shown)
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="fiber-cables",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="Optical cable sizes: loose tube, flat ribbon and rollable ribbon",
        lede=(
            f"Rollable ribbon packs up to {densest.fibers_per_mm2 / loose.fibers_per_mm2:.0f} "
            "times the fibers of loose tube into the same cross-section: fibers bonded only "
            "at intervals roll into a bundle, yet splice as a flat ribbon."
        ),
        body=fiber_cables_drawing(),
        alt=alt,
        notes=(
            "Diameters are nominal, from each maker's data sheet; check the current one. "
            "Cross-sections draw the published diameter and, where given, tube size and "
            "count; rollable subunits are sized to hold their fibers packed tight, and "
            "jackets and ribbon stacks are drawn in proportion.",
        ),
        sources=(*cable_sources(found), *(f"Fiber colors: {s}" for s in color_sources())),
        verify=("each maker's current data sheet", "TIA-598-D colors (#81)"),
        formats=("wide", "letter", "a4"),
        data=(cable_table(),),
        category="Fiber and optical",
    )
