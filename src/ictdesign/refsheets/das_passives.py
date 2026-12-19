"""Reference sheet: the passive parts of a DAS, coax by size and frequency, splitters and
couplers, from ``network.wireless.passives`` (``data/rf_cables.toml``, ``data/rf_passives.toml``).

The coax rows are the library's generic 50 Ω cables, their loss computed from the coaxial line
formulas; the splitters and couplers are its generic low-PIM parts, ideal division plus a
planning allowance for excess loss.
"""

from ..draw import Drawing
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..network.wireless.bands import band
from ..network.wireless.passives import (
    USABLE_CUTOFF_FRACTION,
    PassiveError,
    RFCable,
    coaxes,
    couplers,
    splitters,
)
from .data import DataTable, Field, Value
from .data import Row as DataRow
from .layout import ReferenceSheet

# Where the loss is read: the top of each band a DAS or a Wi-Fi network carries.
POINTS = (("VHF", "vhf-high"), ("UHF", "uhf"), ("700 PS", "ps-700"), ("800 PS", "ps-800"),
          ("PCS", "band-2"), ("AWS", "band-66"), ("Wi-Fi 2.4", "wifi-2g4"), ("CBRS", "cbrs"),
          ("C-band", "n77"), ("Wi-Fi 5", "wifi-5g"))  # fmt: skip
COLORS = ("#7f7f7f", "#257de0", "#6cbf3c", "#d2691e", "#9b4fc4", "#14b1b8", "#e6b800")
FONT_MM = 3.6
GAP_MM = 14.0
CHART_W_MM, CHART_H_MM = 225.0, 150.0


def points() -> list[tuple[str, float]]:
    """Each point charted: its label and the band's highest frequency, MHz.

    >>> points()[3]
    ('800 PS\\n869 MHz', 869.0)
    """
    return [(f"{label}\n{band(slug).high_mhz:g} MHz", band(slug).high_mhz)
            for label, slug in POINTS]  # fmt: skip


def _loss(c: RFCable, mhz: float) -> float | None:
    try:
        return c.attenuation_db_per_100m(mhz)
    except PassiveError:
        return None  # above the cable's first higher mode: not used there


def coax_chart() -> LineChart:
    """Loss per 100 m of each coax at each band's top frequency (a gap above its cutoff)."""
    pts = points()
    return LineChart(
        tuple(label.split("\n")[0] for label, _ in pts),
        tuple(Series(c.name.split(",")[0].replace(" (generic)", ""),
                     tuple(_loss(c, mhz) for _, mhz in pts), color=col)
              for c, col in zip(coaxes(), COLORS, strict=True)),
        x_axis=Axis("Band, at its highest frequency"), y_axis=Axis("Loss (dB per 100 m)", lo=0),
        title="Coax loss by size and band", legend=True,
        width_mm=CHART_W_MM, height_mm=CHART_H_MM, font_mm=FONT_MM,
    )  # fmt: skip


def splitter_rows() -> list[tuple[str, ...]]:
    """Each splitter: ways, ideal split, planning loss.

    >>> splitter_rows()[0]
    ('2-way', '3.01 dB', '3.21 dB')
    """
    return [(f"{s.ways}-way", f"{s.loss_db() - s.excess_db:.2f} dB", f"{s.loss_db():.2f} dB")
            for s in splitters()]  # fmt: skip


def coupler_rows() -> list[tuple[str, ...]]:
    """Each coupler: coupling, tap loss with its tolerance, and through loss.

    >>> coupler_rows()[3]
    ('10 dB', '10.1 ± 0.5 dB', '0.56 dB')
    """
    return [(f"{c.coupling_db:g} dB", f"{c.tap_loss_db:.1f} ± {c.tolerance_db:g} dB",
             f"{c.through_loss_db:.2f} dB") for c in couplers()]  # fmt: skip


def passives_drawing() -> Drawing:
    """The coax chart, with the splitter and coupler tables beside it, placed from their
    measured extents."""
    sz = FONT_MM
    chart = coax_chart()
    cx, cy, cw, ch = chart.drawing().view
    split = Table("Splitters (planning values)",
                  [Column("Ways", 22), Column("Ideal split", 30, "end"),
                   Column("With excess loss", 38, "end")], splitter_rows(), size=sz)  # fmt: skip
    coup = Table("Directional couplers (planning values)",
                 [Column("Coupling", 26), Column("Tap loss", 36, "end"),
                  Column("Through loss", 34, "end")], coupler_rows(), size=sz)  # fmt: skip
    x_r = cw + GAP_MM
    right_w = max(split.width, coup.width)
    right_h = split.height() + GAP_MM + coup.height()
    d = Drawing(view=(0, 0, x_r + right_w, max(ch, right_h)), units="mm", stroke=0.25, font=sz,
                layers=chart.layers(), title="DAS passives")  # fmt: skip
    d.add(chart.group(-cx, -cy))
    d.add(*split.draw(x_r, 0))
    d.add(*coup.draw(x_r, split.height() + GAP_MM))
    return d


def coax_table() -> DataTable:
    """Each coax's loss per 100 m at each charted band, with its cutoff, as data.

    >>> coax_table().rows[1]["loss_869_db_per_100m"]
    6.56
    """
    rows: list[DataRow] = []
    for c in coaxes():
        row: dict[str, Value] = {
            "id": c.slug.replace("/", "-"), "cable": c.name,
            "usable_mhz": round(c.cutoff_mhz * USABLE_CUTOFF_FRACTION),
            "velocity_pct": c.velocity_pct,
            "source": c.source}  # fmt: skip
        for _, mhz in points():
            row[f"loss_{mhz:g}_db_per_100m"] = _loss(c, mhz)
        rows.append(row)
    fields = (Field("cable", "Cable"), Field("usable_mhz", "Used up to", "MHz"),
              Field("velocity_pct", "Velocity of propagation", "%"),
              *(Field(f"loss_{mhz:g}_db_per_100m", f"Loss at {mhz:g} MHz", "dB/100 m")
                for _, mhz in points()))  # fmt: skip
    return DataTable("coax", "Coax", "cable", fields, tuple(rows))


def parts_table() -> DataTable:
    """The splitters and couplers as data."""
    rows: list[DataRow] = []
    rows += [
        {
            "id": s.slug,
            "part": s.name,
            "loss_db": round(s.loss_db(), 2),
            "through_db": None,
            "source": s.source,
        }
        for s in splitters()
    ]
    rows += [
        {"id": c.slug, "part": c.name, "loss_db": round(c.tap_loss_db, 2),
         "through_db": round(c.through_loss_db, 2), "source": c.source} for c in couplers()
    ]  # fmt: skip
    return DataTable("parts", "Splitters and couplers", "part",
                     (Field("part", "Part"), Field("loss_db", "Loss to each output or tap", "dB"),
                      Field("through_db", "Through loss", "dB")), tuple(rows))  # fmt: skip


def das_passives() -> ReferenceSheet:
    """Coax loss by size and band, and the loss of DAS splitters and couplers.

    >>> s = das_passives()
    >>> s.title
    'DAS passives: coax, splitters and couplers'
    >>> s.item("das-coupler-10")[1]["through_db"]
    0.56
    """
    pts = points()
    cables = coaxes()
    half = next(c for c in cables if c.slug == "coax-1/2")
    big = next(c for c in cables if c.slug == "coax-1-5/8")
    alt = (
        "A line chart of coax loss per 100 m at the top of each band: "
        + "; ".join(f"{c.name}: " + ", ".join(
            f"{lbl.split(chr(10))[0]} {v:g} dB" if (v := _loss(c, m)) is not None
            else f"{lbl.split(chr(10))[0]} not used (above cutoff)" for lbl, m in pts)
            for c in cables)
        + ". Tables of splitters: " + "; ".join(f"{a} {c}" for a, _, c in splitter_rows())
        + ". Couplers, tap and through loss: "
        + "; ".join(f"{a} tap {b}, through {c}" for a, b, c in coupler_rows()) + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="das-passives",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="DAS passives: coax, splitters and couplers",
        lede=(
            f"Coax loses more as frequency rises: 100 m of 1/2 in loses "
            f"{_loss(half, 173.4):g} dB at VHF and {_loss(half, 2483.5):g} dB at 2.4 GHz. "
            "A splitter costs 3 dB a doubling; a coupler taps a little off and passes the rest "
            "on, so one riser can feed antennas floor by floor."
        ),
        body=passives_drawing(),
        alt=alt,
        notes=(
            "Losses are read at each band's highest frequency, where a part loses most. A "
            "cable is used up to 90 % of its first higher mode's cutoff: "
            f"{big.name.split(',')[0]} stops at "
            f"{round(big.cutoff_mhz * USABLE_CUTOFF_FRACTION):g} MHz, so its line ends there. "
            "Generic rows from the coaxial line formulas: use the maker's data sheet for a "
            "design. Splitter and coupler ratings hold within their 350 to 2700 MHz range only.",
        ),
        sources=tuple(
            dict.fromkeys([cables[0].source, splitters()[0].source, couplers()[0].source])
        ),  # fmt: skip
        verify=("each maker's data sheet for the cable and parts used (#373)",),
        formats=("wide", "letter", "a4"),
        data=(coax_table(), parts_table()),
        category="Wireless and DAS",
    )
