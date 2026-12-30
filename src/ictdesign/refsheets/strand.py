"""Reference sheet: messenger strand sizes, and how hard a loaded span pulls on each, from
``pathways.aerial`` and ``data/strand.toml``."""

from ..cabling.osp import osp_cable
from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..pathways.aerial import Strand, limit, loading, sag_tension, strands
from .data import DataTable, Field, Value
from .layout import ReferenceSheet

SPANS_M = (45.0, 60.0, 75.0)
CABLE = "loose-tube-144"  # the cable lashed on, for the loaded tensions
CASE = "heavy"
CHART_W_MM, CHART_H_MM = 230.0, 160.0
FONT_MM = 3.8


def _kn(n: float) -> str:
    return f"{n / 1000:.1f} kN"


def _loaded_pct(s: Strand, span_m: float) -> float:
    """The loaded tension of a span of ``span_m`` of strand ``s`` carrying the sheet's cable,
    under the sheet's loading case, as a percentage of the strand's breaking strength."""
    st = sag_tension(s.slug, span_m, cables=[osp_cable(CABLE).line()], case=CASE)
    return round(st.loaded.fraction * 100, 1)


def strand_rows() -> list[tuple[str, ...]]:
    """A row for each strand size: its name, diameter, weight and rated breaking strength."""
    return [(s.label, f"{s.diameter_mm:.2f}", f"{s.weight_kg_per_m:.3f}", _kn(s.breaking_n))
            for s in strands()]  # fmt: skip


def strand_table() -> DataTable:
    """A row for each strand size of ``data/strand.toml``, with the loaded tensions charted.

    >>> row = strand_table().rows[0]
    >>> row["id"], row["breaking_kn"], row["loaded_60_m_pct"]
    ('6m', 26.7, 27.5)
    """
    rows: list[dict[str, Value]] = []
    for s in strands():
        row: dict[str, Value] = {
            "id": s.slug, "name": s.label, "diameter_mm": round(s.diameter_mm, 2),
            "weight_kg_per_m": round(s.weight_kg_per_m, 3),
            "breaking_kn": round(s.breaking_n / 1000, 1), "source": s.source,
        }  # fmt: skip
        for span in SPANS_M:
            row[f"loaded_{span:g}_m_pct"] = _loaded_pct(s, span)
        rows.append(row)
    return DataTable(
        "strand",
        "Messenger strand",
        "name",
        (Field("name", "Strand"), Field("diameter_mm", "Diameter", "mm"),
         Field("weight_kg_per_m", "Weight", "kg/m"),
         Field("breaking_kn", "Rated breaking strength", "kN"),
         *(Field(f"loaded_{span:g}_m_pct", f"Loaded tension, {span:g} m span", "% of breaking")
           for span in SPANS_M)),
        tuple(rows),
    )  # fmt: skip


def _strand_drawing() -> Drawing:
    """A chart of the loaded tension of each strand size, as a share of its breaking strength,
    on three span lengths, beside a table of the sizes."""
    found = strands()
    chart = BarChart(
        tuple(s.label.split(",")[0] for s in found),
        tuple(Series(f"{span:g} m span", tuple(_loaded_pct(s, span) for s in found))
              for span in SPANS_M),
        value_axis=Axis("Loaded tension (% of breaking strength)", lo=0),
        value_labels=True,
        bar_mm=9.0,
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip
    table = Table(
        "Strand sizes",
        [Column("Strand", 30), Column("Dia. (mm)", 20, "end"), Column("kg/m", 16, "end"),
         Column("Breaking", 22, "end")],
        strand_rows(),
        size=3.6,
    )  # fmt: skip
    d = Drawing(view=(0, 0, CHART_W_MM + 12 + table.width, CHART_H_MM), units="mm",
                stroke=0.25, font=FONT_MM, layers=chart.layers(),
                title="Messenger strand")  # fmt: skip
    d.add(chart.group(0, 0))
    d.add(*table.draw(CHART_W_MM + 12, 6))
    return d


def messenger_strand() -> ReferenceSheet:
    """The messenger strand sizes and how hard a loaded span of one cable pulls on each, from
    ``pathways.aerial``.

    >>> s = messenger_strand()
    >>> s.title
    'Messenger strand: sizes and loaded tension'
    >>> strand_rows()[0]
    ('6M, 1/4 in', '6.35', '0.180', '26.7 kN')
    """
    found = strands()
    cable = osp_cable(CABLE)
    cap = limit()
    case = loading(CASE)
    light, heavy = found[0], found[-1]
    small, big = light.label.split(",")[0], heavy.label.split(",")[0]
    one = f"one {cable.fibers}-fiber {cable.construction.replace('-', ' ')} cable"
    alt = (
        f"Grouped bar chart of the loaded tension of each strand size carrying {one} in the "
        f"{case.label}, as a percentage of its breaking strength, on "
        + ", ".join(f"{span:g}" for span in SPANS_M)
        + " m spans: "
        + "; ".join(f"{s.label} "
                    + ", ".join(f"{_loaded_pct(s, span):g} %" for span in SPANS_M)
                    for s in found)
        + ". Table of sizes: "
        + "; ".join(f"{r[0]}, {r[1]} mm, {r[2]} kg/m, breaking at {r[3]}" for r in strand_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="messenger-strand",
        revision=3,  # r3: IBM Plex and the new logo
        title="Messenger strand: sizes and loaded tension",
        lede=(
            f"Strand is named for its breaking strength in thousands of pounds: {big} breaks "
            f"at {heavy.breaking_n / light.breaking_n:.1f} times the load of {small}. Ice and "
            f"wind load it most: in the {case.label} a 60 m span of {small} carrying {one} "
            f"pulls {_loaded_pct(light, 60.0):g} % of its breaking strength, against a "
            f"{cap.max_fraction * 100:g} % limit."
        ),
        body=_strand_drawing(),
        alt=alt,
        notes=(
            f"Loaded tensions are worked out by pathways.aerial: the bare strand strung at 1 % "
            f"sag, {one} lashed on, then the ice, wind and temperature of the {case.label}, "
            "as a ruling span. Larger cables, more cables "
            "and longer spans pull harder; work your own section.",
        ),
        sources=tuple(
            dict.fromkeys([*(s.source for s in found), case.source, cap.source, cable.source])
        ),  # fmt: skip
        verify=(
            "ASTM A475 and the maker's strand table",
            "NESC Rules 250 and 261, the edition the project names, and the licensing check (#670)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(strand_table(),),
        category="Outside plant",
    )
