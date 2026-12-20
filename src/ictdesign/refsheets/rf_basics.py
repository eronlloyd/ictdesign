"""Reference sheet: RF basics, decibels, EIRP, free-space path loss and the noise floor, from
``network.wireless.rf`` and ``network.wireless.propagation``.

The power ladder from watts down to the levels a public safety radio hears, three worked
calculations set with ``draw.equations`` (EIRP, free-space path loss, the noise floor), and a
chart of free-space loss over distance at the bands a building carries. Every number is the
library's; the equations only show how it was reached.
"""

from ..draw import Drawing, Group, Text, translate
from ..draw.chart import Axis, LineChart, Series
from ..draw.drawing import INK
from ..draw.equations import Aligned, Op, Row, Sub, Sym, Unit, worked
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.wireless import rf
from ..network.wireless.propagation import free_space_db
from .data import DataTable, Field, Value
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
EQ_MM = 4.2
GAP_MM = 12.0
CHART_W_MM, CHART_H_MM = 150.0, 120.0
LADDER_DBM = (46, 43, 40, 33, 30, 20, 10, 0, -10, -30, -60, -90, -95, -100)
LADDER_NOTES = {46: "a high-power BDA's composite output", 30: "a portable radio",
                20: "a Wi-Fi AP radio, typical", 0: "1 mW, the reference",
                -95: "IFC 2021 510 minimum inside the building (needs validation)"}  # fmt: skip
# Bands charted, each with the frequency the loss is taken at (its top, or a channel's center).
CHART_MHZ = (("VHF, 174 MHz", 173.4), ("700 MHz public safety", 805.0), ("Wi-Fi 2.4 GHz", 2442.0),
             ("Wi-Fi 5 GHz", 5500.0), ("Wi-Fi 6 GHz", 6525.0))  # fmt: skip
DISTANCES_M = (1, 2, 5, 10, 15, 20, 30, 40, 50)
COLORS = ("#7f7f7f", "#d2691e", "#257de0", "#6cbf3c", "#9b4fc4")
# The worked examples.
EIRP = {"tx_power_dbm": 20.0, "antenna_gain_dbi": 4.0, "loss_db": 1.0}
FSPL = {"distance_m": 10.0, "mhz": 2442.0}
NOISE = {"bandwidth_hz": 20e6, "noise_figure_db": 7.0}
# SI prefixes as powers of ten (not tolerances, so not written as 1e-3 literals).
PREFIXES = ((10.0**3, "kW"), (1.0, "W"), (10.0**-3, "mW"), (10.0**-6, "µW"), (10.0**-9, "nW"),
            (10.0**-12, "pW"), (10.0**-15, "fW"))  # fmt: skip


def _n(v: float, places: int = 2) -> str:
    """A value as printed: rounded, with a true minus sign."""
    return f"{round(v, places):g}".replace("-", "−")


def watts(dbm: float) -> str:
    """A power in dBm written in watts with an SI prefix, to three significant figures.

    >>> watts(43), watts(0), watts(-95)
    ('20 W', '1 mW', '0.316 pW')
    """
    w = rf.dbm_to_w(dbm)
    for scale, unit in PREFIXES:
        if w >= scale * 0.1 or scale == PREFIXES[-1][0]:
            return f"{float(f'{w / scale:.3g}'):g} {unit}"
    raise AssertionError("unreachable")  # pragma: no cover


def ladder_rows() -> list[tuple[str, ...]]:
    """The power ladder: each level in dBm, in watts, and what is found there.

    >>> ladder_rows()[4]
    ('+30 dBm', '1 W', 'a portable radio')
    """
    return [(_level(d), watts(d), LADDER_NOTES.get(d, "")) for d in LADDER_DBM]


def _level(dbm: int) -> str:
    return (f"{dbm:+d}" if dbm else "0").replace("-", "−") + " dBm"


def results() -> dict[str, float]:
    """The three worked results, from the library: EIRP, free-space loss and noise floor.

    >>> results()
    {'eirp_dbm': 23.0, 'fspl_db': 60.2, 'kt_dbm_per_hz': -173.98, 'noise_dbm': -93.96}
    """
    return {"eirp_dbm": rf.eirp_dbm(**EIRP), "fspl_db": round(free_space_db(**FSPL), 2),
            "kt_dbm_per_hz": rf.thermal_noise_dbm(bandwidth_hz=1.0),
            "noise_dbm": rf.noise_floor_dbm(**NOISE)}  # fmt: skip


def equations() -> list[tuple[str, Aligned]]:
    """The three worked steps, each with its heading.

    >>> [t for t, _ in equations()]
    ['EIRP: what the antenna radiates', 'Free-space path loss', 'Noise floor of a receiver']
    >>> equations()[1][1].alt.split("; ")[-1]
    'equals 60.2 dB'
    """
    r = results()
    plus, minus = Op("+"), Op("−")
    log = Sub("log", "10")
    eirp = worked(
        Sym("EIRP"),
        Row(Sub("P", "tx"), plus, Sub("G", "ant"), minus, Sub("L", "feed")),
        Row(Unit(_n(EIRP["tx_power_dbm"]), "dBm"), plus, Unit(_n(EIRP["antenna_gain_dbi"]), "dBi"),
            minus, Unit(_n(EIRP["loss_db"]), "dB")),
        Unit(_n(r["eirp_dbm"]), "dBm"), size=EQ_MM,
    )  # fmt: skip
    fspl = worked(
        Sub("L", "fs"),
        Row(Sym("20"), log, Sym("d"), plus, Sym("20"), log, Sym("f"), minus, Sym("27.55")),
        Row(Sym("20"), log, Unit(_n(FSPL["distance_m"]), "m"), plus, Sym("20"), log,
            Unit(_n(FSPL["mhz"]), "MHz"), minus, Sym("27.55")),
        Unit(_n(r["fspl_db"]), "dB"), size=EQ_MM,
    )  # fmt: skip
    bw_mhz = NOISE["bandwidth_hz"] / 1e6
    noise = worked(
        Sym("N"),
        Row(Sym("kT"), plus, Sym("10"), log, Sym("B"), plus, Sym("NF")),
        Row(Unit(_n(r["kt_dbm_per_hz"]), "dBm/Hz"), plus, Sym("10"), log,
            Unit(_n(bw_mhz), "MHz"), plus, Unit(_n(NOISE["noise_figure_db"]), "dB")),
        Unit(_n(r["noise_dbm"]), "dBm"), size=EQ_MM,
    )  # fmt: skip
    return [("EIRP: what the antenna radiates", eirp), ("Free-space path loss", fspl),
            ("Noise floor of a receiver", noise)]  # fmt: skip


def loss_chart() -> LineChart:
    """Free-space path loss over distance at each charted band."""
    return LineChart(
        DISTANCES_M,
        tuple(Series(name, tuple(round(free_space_db(d, mhz), 1) for d in DISTANCES_M),
                     color=c) for (name, mhz), c in zip(CHART_MHZ, COLORS, strict=True)),
        x_axis=Axis("Distance (m)", lo=0, hi=50), y_axis=Axis("Free-space loss (dB)"),
        title="Free-space path loss over distance",
        width_mm=CHART_W_MM, height_mm=CHART_H_MM, font_mm=FONT_MM, legend=True,
    )  # fmt: skip


def rf_drawing() -> Drawing:
    """The power ladder, the three worked steps and the loss chart, left to right, each placed
    from its measured extents."""
    sz = FONT_MM
    table = Table("Power, in dBm and in watts",
                  [Column("Level", 24, "end"), Column("Power", 24, "end"),
                   Column("Where it is found", 62)], ladder_rows(), size=sz)  # fmt: skip
    mid: list = []
    y = 0.0
    width_m = 0.0
    for title, eq in equations():
        mid.append(Text(0, y + sz, title, sz * 1.1, color=INK, anchor="start", valign="baseline"))
        y += sz * 2.4
        mid += eq.draw(0, y)
        width_m = max(width_m, eq.width, text_width(title, sz * 1.1))
        y += eq.height + GAP_MM * 0.8
    height_m = y - GAP_MM * 0.8
    chart = loss_chart().drawing()
    cx, cy, cw, ch = chart.view
    x_mid = table.width + GAP_MM
    x_chart = x_mid + width_m + GAP_MM
    d = Drawing(view=(0, 0, x_chart + cw, max(table.height(), height_m, ch)), units="mm",
                stroke=0.25, font=sz, layers=loss_chart().layers(),
                title="RF basics")  # fmt: skip
    d.add(*table.draw(0, 0))
    d.add(Group(tuple(mid), transform=translate(x_mid, 0)))
    d.add(loss_chart().group(x_chart - cx, -cy))
    return d


def ladder_table() -> DataTable:
    """The power ladder as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": f"level-{'m' if d < 0 else ''}{abs(d)}", "dbm": d,
         "mw": rf.dbm_to_mw(d), "note": LADDER_NOTES.get(d, ""),
         "source": "network.wireless.rf.dbm_to_mw"} for d in LADDER_DBM)  # fmt: skip
    return DataTable("levels", "Power levels", "dbm",
                     (Field("dbm", "Level", "dBm"), Field("mw", "Power", "mW"),
                      Field("note", "Where it is found")), rows)  # fmt: skip


def loss_table() -> DataTable:
    """Free-space loss at each charted band and distance, as data.

    >>> loss_table().rows[2]["loss_10m_db"]
    60.2
    """
    rows: list[DataRow] = []
    for name, mhz in CHART_MHZ:
        row: dict[str, Value] = {
            "id": f"fspl-{round(mhz)}",
            "band": name,
            "mhz": mhz,
            "source": "ITU-R P.525 (network.wireless.propagation.free_space_db)",
        }
        for dist in DISTANCES_M:
            row[f"loss_{dist}m_db"] = round(free_space_db(dist, mhz), 2)
        rows.append(row)
    fields = (
        Field("band", "Band"),
        Field("mhz", "Frequency", "MHz"),
        *(Field(f"loss_{dist}m_db", f"Loss at {dist} m", "dB") for dist in DISTANCES_M),
    )
    return DataTable("free-space", "Free-space path loss", "band", fields, tuple(rows))


def rf_basics() -> ReferenceSheet:
    """Decibels and power, EIRP, free-space path loss and the noise floor, worked.

    >>> s = rf_basics()
    >>> s.title
    'RF basics: decibels, EIRP, path loss and the noise floor'
    >>> s.item("fspl-2442")[1]["loss_10m_db"]
    60.2
    """
    r = results()
    steps = equations()
    gap_db = round(free_space_db(10, 5500) - free_space_db(10, 2442), 1)
    alt = (
        "A table of power levels: "
        + "; ".join(f"{a} is {b}" + (f", {c}" if c else "") for a, b, c in ladder_rows())
        + ". Three worked steps. "
        + " ".join(f"{t}: {eq.alt}." for t, eq in steps)
        + " A line chart of free-space path loss from 1 to 50 m: "
        + "; ".join(f"{name} {round(free_space_db(1, mhz), 1)} dB at 1 m and "
                    f"{round(free_space_db(50, mhz), 1)} dB at 50 m" for name, mhz in CHART_MHZ)
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="rf-basics",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="RF basics: decibels, EIRP, path loss and the noise floor",
        lede=(
            "Every 3 dB doubles or halves the power and every 10 dB multiplies it by ten, so a "
            "link adds and subtracts in dB. Doubling the distance costs 6 dB in free space, and "
            f"5 GHz loses {_n(gap_db)} dB more than 2.4 GHz over the same path, before any wall."
        ),
        body=rf_drawing(),
        alt=alt,
        notes=(
            f"EIRP is in dBm referred to an isotropic antenna; ERP, to a dipole, is "
            f"{_n(rf.DIPOLE_GAIN_DBI)} dB lower. kT is {_n(r['kt_dbm_per_hz'])} dBm/Hz at "
            "290 K (often rounded to −174). Free-space loss is the least a path can lose: "
            "indoors, walls and clutter add to it.",
        ),
        sources=(
            "ITU-R P.525-4 (free-space attenuation)",
            "Thermal noise kTB at 290 K (CODATA Boltzmann constant)",
            "IFC 2021 section 510.4.1.1 (minimum signal strength)",
        ),  # fmt: skip
        verify=("IFC 2021 section 510 signal levels, per AHJ (#373)",),
        formats=("wide", "letter", "a4"),
        data=(ladder_table(), loss_table()),
        category="Wireless and DAS",
    )
