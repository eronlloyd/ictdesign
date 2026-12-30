"""Reference sheet: power for ICT side by side. PoE (``power.poe``), Class 2 and Class 3
(``power.limited``), fault managed power (``power.fmp``) and −48 V DC (``power.conductors``,
``power.dc``), compared by the power one circuit brings its load over distance.

Each system is worked with one example conductor and design limit, stated on the sheet; they
are examples to compare the systems by, not the most each can do.
"""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..power import fmp, limited
from ..power.conductors import conductor, loop_ohm
from ..power.dc import window
from ..power.poe import power_class
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
DISTANCES_M = (10, 25, 50, 75, 100, 150, 200, 300, 500, 750, 1000)
_POE_MAX_M = 100.0  # an Ethernet channel's length (ANSI/TIA-568.0, IEEE 802.3)
_CLASS2_V, _CLASS3_V, _LIMITED_AWG = 24.0, 100.0, "18 AWG Cu"
_FMP_TX, _FMP_RX, _FMP_AWG = "voltserver-pcx500e-ac", "voltserver-rx54-300", "16 AWG Cu"
_DC_AWG, _DC_FUSE_A, _DC_DROP_PCT = "10 AWG Cu", 20.0, 5.0
COLORS = ("#257de0", "#7aaee8", "#6cbf3c", "#2e7d32", "#d2691e", "#9b4fc4")


def poe_w(cls: int, length_m: float) -> float | None:
    """The power a PoE device of class ``cls`` is assured at its input: its class's, out to a
    channel's 100 m, and none past it.

    >>> poe_w(8, 100), poe_w(8, 150)
    (71.3, None)
    """
    return power_class(cls).pd_w if length_m <= _POE_MAX_M else None


def fmp_w(length_m: float) -> float:
    """The power one fault managed power pair brings one receiver: what the link can carry,
    no more than the receiver's output.

    >>> fmp_w(100), fmp_w(2000)
    (300.0, 152.94)
    """
    tx, rx = fmp.transmitter(_FMP_TX), fmp.receiver(_FMP_RX)
    r = fmp.link("pair", tx, rx, "CL4R", conductor(_FMP_AWG), length_m, load_w=1.0,
                 space="riser", rated_a=tx.channel_max_a)  # fmt: skip
    return round(min(r.max_w, float(rx.output_w)), 2)


def dc_w(length_m: float) -> float:
    """The power one −48 V feed brings its load: the fuse's current, or less where the run
    would drop more than its share of the nominal voltage.

    >>> dc_w(10), dc_w(100)
    (933.78, 166.98)
    """
    v = float(window("-48v").nominal_v)
    r = loop_ohm(conductor(_DC_AWG), length_m)
    current = min(_DC_FUSE_A, _DC_DROP_PCT / 100 * v / r)
    return round(current * (v - current * r), 2)


def systems() -> list[tuple[str, list[float | None]]]:
    """Each system's name and its power at each distance.

    >>> [n for n, _ in systems()][:2]
    ['PoE Type 4, Class 8', 'PoE Type 2, Class 4']
    """

    def lim(slug: str, v: float) -> list[float | None]:
        return [limited.delivered_w(slug, v, conductor(_LIMITED_AWG), d) for d in DISTANCES_M]

    return [
        ("PoE Type 4, Class 8", [poe_w(8, d) for d in DISTANCES_M]),
        ("PoE Type 2, Class 4", [poe_w(4, d) for d in DISTANCES_M]),
        (f"Class 2, {_CLASS2_V:g} V", lim("class-2", _CLASS2_V)),
        (f"Class 3, {_CLASS3_V:g} V", lim("class-3", _CLASS3_V)),
        ("Fault managed power", [fmp_w(d) for d in DISTANCES_M]),
        ("−48 V DC", [dc_w(d) for d in DISTANCES_M]),
    ]  # fmt: skip


def power_chart() -> LineChart:
    """Power at the load over distance, a line per system."""
    return LineChart(
        DISTANCES_M,
        tuple(Series(n, tuple(v), color=c) for (n, v), c in zip(systems(), COLORS, strict=True)),
        x_axis=Axis("Run, one way (m, log scale)", lo=10, hi=1000, log=True),
        y_axis=Axis("Power at the load (W, log scale)", lo=0.5, hi=1000, log=True,
                    ticks=(1, 2, 5, 10, 20, 50, 100, 200, 500, 1000)),
        title="Power at the load over distance", width_mm=200.0, height_mm=150.0,
        font_mm=FONT_MM, legend=True,
    )  # fmt: skip


def _w(v: float | None) -> str:
    return "—" if v is None else f"{v:,.0f} W"


def compare_rows() -> list[tuple[str, ...]]:
    """Each system: its voltage, the example conductor, power at 100 m and 1000 m, what limits
    it and where it is defined.

    >>> compare_rows()[4][3:5]
    ('300 W', '300 W')
    """
    at = {d: i for i, d in enumerate(DISTANCES_M)}
    v48 = window("-48v")
    info = {
        "PoE Type 4, Class 8": ("44–57 V", "4-pair Cat 6A", "a 100 m channel",
                                "IEEE 802.3, clause 145"),
        "PoE Type 2, Class 4": ("44–57 V", "2-pair Cat 5e+", "a 100 m channel",
                                "IEEE 802.3, clause 33"),
        f"Class 2, {_CLASS2_V:g} V": (f"to {limited.limited('class-2').max_v:g} V",
                                     _LIMITED_AWG.removesuffix(" Cu") + " pair",
                                     "100 VA, then drop", "NEC Chapter 9, Table 11(B)"),
        f"Class 3, {_CLASS3_V:g} V": (f"to {limited.limited('class-3').max_v:g} V",
                                     _LIMITED_AWG.removesuffix(" Cu") + " pair",
                                     "100 VA, then drop", "NEC Chapter 9, Table 11(B)"),
        "Fault managed power": ("to 450 V peak", _FMP_AWG.removesuffix(" Cu") + " pair",
                                "receiver, then the pair", "NEC Article 726"),
        "−48 V DC": (f"{v48.min_v:g}–{v48.max_v:g} V", _DC_AWG.removesuffix(" Cu") + " pair",
                     f"{_DC_FUSE_A:g} A fuse, then drop", "ETSI EN 300 132-2"),
    }  # fmt: skip
    return [(n, info[n][0], info[n][1], _w(v[at[100]]), _w(v[at[1000]]), info[n][2],
             info[n][3]) for n, v in systems()]  # fmt: skip


def _compare_drawing() -> "Drawing":
    """The comparison table, the chart and how to read them."""
    t = Table("One circuit, side by side",
              [Column("System", 42), Column("Voltage", 26), Column("Example run", 30),
               Column("100 m", 18, "end"), Column("1000 m", 18, "end"),
               Column("Limited by", 40), Column("Defined in", 44)],
              compare_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "PoE gives each device its class's power but only over a 100 m channel. Class 2 and "
        "Class 3 sources stop at 100 VA, and their low voltage loses power to the run fast. "
        f"Fault managed power runs hundreds of volts down one pair, so a {_FMP_AWG[:6]} pair "
        "still feeds a receiver a kilometer away. A −48 V feed carries the most near its "
        f"plant and falls off with distance; here each run is held to {_DC_DROP_PCT:g} % drop. "
        f"Class 2 and 3 runs here are held to {limited.DROP_PCT:g} % drop.",
        t.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[chart(power_chart()), column([table(t), how], GAP_MM)]],
                   "Power for ICT side by side")  # fmt: skip


def _compare_table() -> DataTable:
    """The systems' power at each distance, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": f"s{i}", "system": n, **{f"at_{d}_m": v[k] for k, d in enumerate(DISTANCES_M)},
         "source": "power.poe, power.limited, power.fmp and power.dc, as the sheet works them"}
        for i, (n, v) in enumerate(systems(), 1))  # fmt: skip
    return DataTable("systems", "Power at the load", "system",
                     (Field("system", "System"),
                      *(Field(f"at_{d}_m", f"At {d} m", "W") for d in DISTANCES_M)),
                     rows)  # fmt: skip


def power_side_by_side() -> ReferenceSheet:
    """PoE, Class 2 and 3, fault managed power and −48 V DC side by side.

    >>> s = power_side_by_side()
    >>> s.slug, s.category
    ('power-side-by-side', 'Power')
    """
    alt = ("Table and chart of the power one circuit brings its load: "
           + "; ".join(f"{r[0]}, {r[1]}, {r[2]}: {r[3]} at 100 m, {r[4]} at 1000 m, limited by "
                       f"{r[5]}" for r in compare_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="power-side-by-side",
        title="Power for ICT side by side: PoE, Class 2 and 3, fault managed power and DC",
        lede=(
            "Four ways to power a device at the edge, compared by what one circuit brings "
            "its load over distance: PoE to 100 m, Class 2 and 3 to 100 VA, fault managed "
            "power to a kilometer and more, and a −48 V DC feed."
        ),
        body=_compare_drawing(),
        alt=alt,
        notes=(
            f"Examples, not limits: Class 2 at {_CLASS2_V:g} V and Class 3 at {_CLASS3_V:g} V on "
            f"{_LIMITED_AWG.removesuffix(' Cu')}, fault managed power on "
            f"{_FMP_AWG.removesuffix(' Cu')} to one VoltServer receiver, −48 V on "
            f"{_DC_AWG.removesuffix(' Cu')} with a {_DC_FUSE_A:g} A fuse. Solid copper at 20 °C.",
        ),
        sources=(
            "IEEE 802.3, clauses 33 and 145",
            limited.limited("class-2").source,
            "NEC 2023 Article 726 (Class 4)",
            window("-48v").source,
        ),
        verify=("NEC Chapter 9 Table 11(B) Class 2 and 3 limits",),
        formats=("wide", "letter", "a4"),
        data=(_compare_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
