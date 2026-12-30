"""Reference sheet: fault managed power (NEC Class 4), from ``power.fmp``: the code's rules, the
cable types and where each may run, and how much power one pair delivers by length and gauge."""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power import fmp
from ..power.conductors import conductor
from .blocks import chart, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
TX = "voltserver-pcx500e-ac"
RX = "voltserver-rx54-300"
WIRES = ("14 AWG Cu", "16 AWG Cu", "18 AWG Cu", "22 AWG Cu")
_LENGTHS_M = (100, 300, 500, 1000, 2000)
_RATED_A = 3.0


def max_w(wire: str, length_m: float) -> float:
    """The most one pair of ``wire`` delivers into the receiver over ``length_m``, with the
    cable marked FMP-3A.

    >>> round(max_w("16 AWG Cu", 500))
    612
    """
    return fmp.link("pair", fmp.transmitter(TX), fmp.receiver(RX), "CL4R", conductor(wire),
                    length_m, load_w=1, space="riser", rated_a=_RATED_A).max_w  # fmt: skip


def power_rows() -> list[tuple[str, ...]]:
    """Each gauge: the most one pair delivers at each length.

    >>> power_rows()[1]
    ('16 AWG Cu', '984 W', '937 W', '612 W', '306 W', '153 W')
    """
    return [(w, *(f"{max_w(w, m):.0f} W" for m in _LENGTHS_M)) for w in WIRES]


def power_table() -> DataTable:
    """The power by length as data.

    >>> power_table().rows[0]["w_at_1000m"]
    486
    """
    tx, rx = fmp.transmitter(TX), fmp.receiver(RX)
    rows: tuple[Row, ...] = tuple(
        {"id": conductor(w).slug, "conductor": w,
         **{f"w_at_{m}m": round(max_w(w, m)) for m in _LENGTHS_M},
         "source": f"{tx.source}; {rx.source}; {conductor(w).source}"} for w in WIRES)  # fmt: skip
    return DataTable("power", "Most power one Class 4 pair delivers", "conductor",
                     (Field("conductor", "Conductor"),
                      *(Field(f"w_at_{m}m", f"At {m} m", "W") for m in _LENGTHS_M)),
                     rows)  # fmt: skip


def rule_rows() -> list[tuple[str, str]]:
    """The code's Class 4 rules, as (rule, value).

    >>> rule_rows()[0]
    ('Highest voltage', '450 V peak')
    """
    e23, e26 = fmp.edition("2023"), fmp.edition("2026")
    return [
        ("Highest voltage", f"{fmp.rule('max-voltage-peak-v'):g} V peak"),
        (
            "Conductors",
            f"{fmp.rule('min-conductor-awg'):g} to {fmp.rule('max-conductor-awg'):g} AWG",
        ),
        (
            "Current marking (FMP-XXA)",
            f"{fmp.rule('rated-current-max-awg'):g} to {fmp.rule('min-conductor-awg'):g} AWG",
        ),
        ("Same cable or raceway", "no other power circuits"),
        ("Equipment", "transmitter and receiver listed together, one maker"),
        ("Dwelling units, NEC 2023", "yes" if e23.dwelling_units else "not permitted"),
        ("Dwelling units, NEC 2026 drafts", "permitted" if e26.dwelling_units else "no"),
    ]


def cable_rows() -> list[tuple[str, str, str]]:
    """Each Class 4 cable type: the space it is listed for and the types it may stand in for.

    >>> cable_rows()[0]
    ('CL4P', 'plenum', 'CL4R, CL4')
    """
    return [(c.slug, c.space, ", ".join(c.substitutes) or "—") for c in fmp.cable_types()]


def power_chart() -> BarChart:
    """Power by length for each gauge, as grouped bars."""
    return BarChart(tuple(f"{m} m" for m in _LENGTHS_M),
                    tuple(Series(w.removesuffix(" Cu"), tuple(round(max_w(w, m))
                                                            for m in _LENGTHS_M))
                          for w in WIRES),
                    value_axis=Axis("Most power one pair delivers (W)"), bar_mm=5.0,
                    width_mm=140.0, height_mm=80.0, font_mm=FONT_MM)  # fmt: skip


def worked() -> str:
    """The worked link from the power.fmp docs.

    >>> worked()[:46]
    'A 250 W radio on the roof, 500 m up a riser on'
    """
    r = fmp.link(
        "AP-ROOF",
        fmp.transmitter(TX),
        fmp.receiver(RX),
        "CL4R",
        conductor("16 AWG Cu"),
        500,
        load_w=250,
        space="riser",
        rated_a=_RATED_A,
    )
    return (f"A 250 W radio on the roof, 500 m up a riser on 16 AWG CL4R: the pair's loop is "
            f"{r.loop_ohm:.1f} Ω, it carries {r.current_a:.2f} A and the receiver sees "
            f"{r.receiver_v:.0f} V, so the run could deliver up to {r.max_w:.0f} W.")  # fmt: skip


def _fmp_drawing() -> "Drawing":
    """The rules and cable tables beside the power chart and table."""
    rules = Table("NEC Class 4 rules", [Column("Rule", 56), Column("Value", 62)], rule_rows(),
                  size=FONT_MM)  # fmt: skip
    cables = Table("Cable types (UL 1400-2)",
                   [Column("Type", 18), Column("Listed for", 24), Column("May replace", 30)],
                   cable_rows(), size=FONT_MM)  # fmt: skip
    power = Table("Most power one pair delivers",
                  [Column("Conductor", 26), *(Column(f"{m} m", 20, "end") for m in _LENGTHS_M)],
                  power_rows(), size=FONT_MM)  # fmt: skip
    tx, rx = fmp.transmitter(TX), fmp.receiver(RX)
    how = paragraph(
        "A Class 4 transmitter sends power in short pulses and checks the line between them; "
        "a fault, or a person touching the pair, stops it within milliseconds. That lets "
        f"{tx.nominal_v:g} V run on light cable like data. Power falls with length because the "
        f"receiver must still see {rx.min_v:g} V. Values are for the {tx.maker} {tx.model} "
        f"and {rx.model}, with FMP-{_RATED_A:g}A cable. " + worked(), 200.0, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[table(rules), table(cables), chart(power_chart())], [table(power), how]],
                   "Fault managed power")  # fmt: skip


def fault_managed_power() -> ReferenceSheet:
    """NEC Class 4 rules, cables and power by length.

    >>> s = fault_managed_power()
    >>> s.slug, s.category
    ('fault-managed-power', 'Power')
    """
    alt = ("Table of NEC Class 4 rules: "
           + "; ".join(f"{a} {b}" for a, b in rule_rows())
           + ". Table of cable types: "
           + "; ".join(f"{a} listed for {b}, may replace {c}" for a, b, c in cable_rows())
           + ". Bar chart and table of the most power one pair delivers by length: "
           + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in power_rows())
           + ". " + worked())  # fmt: skip
    tx, rx = fmp.transmitter(TX), fmp.receiver(RX)
    return ReferenceSheet(
        slug="fault-managed-power",
        title="Fault managed power: NEC Class 4 rules and reach",
        lede=(
            "Fault managed power (NEC Class 4) runs hundreds of volts on light cable by "
            "checking the line hundreds of times a second and stopping on a fault. Its reach "
            "is set by the voltage left at the receiver."
        ),
        body=_fmp_drawing(),
        alt=alt,
        notes=(
            "Code values are from published summaries of NFPA 70 and UL 1400, which are "
            "paid; the equipment is one maker's. A maker's own distance tables govern a "
            "design.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    tx.source,
                    rx.source,
                    *(c.source for c in fmp.cable_types()),
                    fmp.edition("2023").source,
                    fmp.edition("2026").source,
                ]
            )
        ),  # fmt: skip
        verify=("NFPA 70 Article 726 and UL 1400-1 and -2 (#324)",),
        formats=("wide", "letter", "a4"),
        data=(power_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
