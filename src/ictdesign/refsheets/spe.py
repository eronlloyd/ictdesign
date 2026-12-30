"""Reference sheet: single-pair Ethernet and PoDL, from ``power.podl``: the sixteen PoDL power
classes, the loop resistance each works to, and how far each reaches over single-pair cable."""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power import podl
from ..power.conductors import conductor
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
WIRES = ("18 AWG Cu", "24 AWG Cu")


def reach_m(cls: podl.PodlClass, wire: str) -> float:
    """The longest run of ``wire`` over which ``cls`` still delivers its full PD power:
    its loop resistance limit over two conductors' resistance per meter.

    >>> round(reach_m(podl.podl_class(13), "18 AWG Cu"))
    1722
    """
    ohm_per_m = conductor(wire).ohm_per_km_20c / 1000
    return cls.max_loop_ohm / (2 * ohm_per_m)


def class_rows() -> list[tuple[str, ...]]:
    """Each class: number, standard, PSE voltage, current, PSE and PD power, loop limit and
    reach over each wire.

    >>> class_rows()[13]
    ('13', '802.3cg', '50–58 V', '0.231 A', '7.7 W', '72.2 Ω', '1722 m', '428 m')
    """
    return [(f"{c.number}", c.standard.removeprefix("IEEE "), f"{c.pse_min_v:g}–{c.pse_max_v:g} V",
             f"{c.max_a:g} A", f"{c.pd_w:g} W", f"{c.max_loop_ohm:.1f} Ω",
             *(f"{reach_m(c, w):.0f} m" for w in WIRES)) for c in podl.podl_classes()]  # fmt: skip


def class_table() -> DataTable:
    """The classes as data.

    >>> class_table().rows[15]["pd_w"]
    52
    """
    rows: tuple[Row, ...] = tuple(
        {"id": c.slug, "class": c.number, "standard": c.standard, "pse_min_v": c.pse_min_v,
         "pse_max_v": c.pse_max_v, "max_a": c.max_a, "pse_w": c.pse_w, "pd_w": c.pd_w,
         "max_loop_ohm": c.max_loop_ohm,
         "reach_18awg_m": round(reach_m(c, WIRES[0])), "reach_24awg_m": round(reach_m(c, WIRES[1])),
         "source": c.source}
        for c in podl.podl_classes())  # fmt: skip
    return DataTable("classes", "PoDL power classes", "class",
                     (Field("class", "Class"), Field("standard", "Standard"),
                      Field("pse_min_v", "PSE minimum", "V"),
                      Field("pse_max_v", "PSE maximum", "V"),
                      Field("max_a", "Current", "A"), Field("pse_w", "PSE power", "W"),
                      Field("pd_w", "PD power", "W"), Field("max_loop_ohm", "Loop limit", "Ω"),
                      Field("reach_18awg_m", "Reach, 18 AWG", "m"),
                      Field("reach_24awg_m", "Reach, 24 AWG", "m")), rows)  # fmt: skip


def reach_chart() -> BarChart:
    """The 802.3cg classes' reach over each wire, as bars across."""
    cg = [c for c in podl.podl_classes() if c.standard == "IEEE 802.3cg"]
    return BarChart(tuple(f"Class {c.number}, {c.pd_w:g} W" for c in cg),
                    tuple(Series(w, tuple(round(reach_m(c, w)) for c in cg)) for w in WIRES),
                    value_axis=Axis("Reach at full PD power (m)"), value_labels=True,
                    across=True, bar_mm=5.0, width_mm=150.0, height_mm=80.0,
                    font_mm=FONT_MM)  # fmt: skip


def worked() -> str:
    """The worked example: the smallest class for a 5 W sensor 1000 m away on 18 AWG.

    >>> worked()[:44]
    'A 5 W sensor 1000 m out on 18 AWG: class 13.'
    """
    c = podl.smallest_class(5, conductor(WIRES[0]), 1000)
    r = podl.port(c, conductor(WIRES[0]), 1000, pd_w=5)
    return (f"A 5 W sensor 1000 m out on 18 AWG: class {c.number}. The loop is "
            f"{r.loop_ohm:.1f} Ω of the {r.max_loop_ohm:.1f} Ω the class works to; the PD "
            f"draws {r.current_a:.2f} A and sees {r.pd_v:.1f} V.")  # fmt: skip


def _spe_drawing() -> "Drawing":
    """The class table beside the reach chart and the worked example."""
    tbl = Table("PoDL power classes",
                [Column("Class", 16, "end"), Column("Std", 18), Column("PSE", 25, "end"),
                 Column("Current", 18, "end"), Column("PD", 18, "end"),
                 Column("Loop", 18, "end"), Column("18 AWG", 18, "end"),
                 Column("24 AWG", 18, "end")], class_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "PoDL sends DC power over the one data pair. Classes 0 to 9 (802.3bu) serve "
        "100BASE-T1 and 1000BASE-T1 in vehicles and machines; classes 10 to 15 (802.3cg) serve "
        "10BASE-T1L, which runs 1000 m. A class works up to its loop resistance: reach is "
        "that loop over the resistance of both conductors. " + worked(), 150.0, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[table(tbl), column([chart(reach_chart()), how], GAP_MM)]],
                   "Single-pair Ethernet and PoDL")  # fmt: skip


def spe_and_podl() -> ReferenceSheet:
    """The PoDL classes and how far each reaches.

    >>> s = spe_and_podl()
    >>> s.slug, s.category
    ('spe-and-podl', 'Power')
    """
    alt = ("Table of the 16 PoDL power classes: "
           + "; ".join(f"class {r[0]} ({r[1]}) {r[2]}, {r[3]}, PD {r[4]}, loop {r[5]}, reach "
                       f"{r[6]} on 18 AWG and {r[7]} on 24 AWG" for r in class_rows())
           + ". Bar chart of the 802.3cg classes' reach over 18 and 24 AWG copper. "
           + worked())  # fmt: skip
    return ReferenceSheet(
        slug="spe-and-podl",
        title="Single-pair Ethernet and PoDL: power classes and reach",
        lede=(
            "Power over Data Lines puts DC power on the single pair that carries the data. "
            "Each class fixes the PSE's voltage and current, so each reaches only as far as "
            "its loop resistance allows."
        ),
        body=_spe_drawing(),
        alt=alt,
        notes=(
            "Reach uses each conductor's maximum DC resistance at 20 °C; warm cable reaches "
            "less. The PoDL classes are the data rows of data/podl.toml.",
        ),
        sources=tuple(dict.fromkeys(c.source for c in podl.podl_classes())),
        verify=("IEEE 802.3bu and 802.3cg PoDL class tables (#417)",),
        formats=("wide", "letter", "a4"),
        data=(class_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
