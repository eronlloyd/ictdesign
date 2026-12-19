"""Reference sheet: single-pair Ethernet and PoDL, the PoDL power classes of IEEE 802.3bu and
802.3cg with how far each reaches on 18 AWG, and the SPE PHYs they power, from ``power.podl``
and ``data/podl.toml``."""

from ..data import rows
from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power.conductors import conductor, loop_ohm
from ..power.podl import PodlClass, podl_classes
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

CONDUCTOR = "18 AWG Cu"  # the gauge 10BASE-T1L's full reach is specified on
CHART_W_MM, CHART_H_MM = 250.0, 120.0
FONT_MM = 3.6
GAP_MM = 10.0


def reach_m(c: PodlClass, wire: str = CONDUCTOR) -> int:
    """How far a class powers its full PD power on one pair of ``wire``: its ``max_loop_ohm``
    over the pair's loop resistance per meter, rounded down to 10 m.

    >>> from ictdesign.power.podl import podl_class
    >>> reach_m(podl_class(12)), reach_m(podl_class(13))
    (250, 1720)
    """
    per_m = loop_ohm(conductor(wire), 1)
    return int(c.max_loop_ohm / per_m // 10 * 10)


def phys() -> list[dict]:
    """The single-pair Ethernet PHYs in ``data/podl.toml``, in table order."""
    return list(rows("podl", "phy"))


def class_rows() -> list[tuple[str, ...]]:
    """A row for each class: number, standard, PSE voltage, current, PD power, loop and reach.

    >>> class_rows()[15]
    ('15', '802.3cg', '50–58 V', '1.579 A', '52 W', '10.81 Ω', '250 m')
    """
    return [(str(c.number), c.standard.removeprefix("IEEE "), f"{c.pse_min_v:g}–{c.pse_max_v:g} V",
             f"{c.max_a:g} A", f"{c.pd_w:g} W", f"{c.max_loop_ohm:g} Ω", f"{reach_m(c):,} m")
            for c in podl_classes()]  # fmt: skip


def phy_rows() -> list[tuple[str, ...]]:
    """A row for each PHY: name, standard, rate, reach and cable."""
    return [(p["name"], p["standard"].removeprefix("IEEE "), p["rate"], f"{p['reach_m']:,} m",
             p["cable"]) for p in phys()]  # fmt: skip


def podl_drawing() -> Drawing:
    """A chart of the PD power of each class, then the classes and the PHYs as tables."""
    classes = podl_classes()
    chart = BarChart(
        tuple(str(c.number) for c in classes),
        (Series("Power at the device", tuple(c.pd_w for c in classes)),),
        value_axis=Axis("Power at the device (W)"),
        category_title="PoDL class (0–9 IEEE 802.3bu, 10–15 IEEE 802.3cg)",
        value_labels=True,
        bar_mm=8.0,
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip
    classes_t = Table(
        "PoDL power classes",
        [Column("Class", 16, "middle"), Column("Standard", 24), Column("PSE voltage", 30, "middle"),
         Column("Current", 24, "end"), Column("PD power", 24, "end"),
         Column("Most loop", 26, "end"),
         Column(f"Reach, {CONDUCTOR.removesuffix(' Cu')}", 34, "end")],
        class_rows(), size=FONT_MM)  # fmt: skip
    phys_t = Table(
        "Single-pair Ethernet PHYs",
        [Column("PHY", 28), Column("Standard", 24), Column("Rate", 22), Column("Reach", 20, "end"),
         Column("Cable", 84)],
        phy_rows(), size=FONT_MM)  # fmt: skip
    width = max(CHART_W_MM, classes_t.width, phys_t.width)
    y1 = CHART_H_MM + GAP_MM
    y2 = y1 + classes_t.height() + GAP_MM
    d = Drawing(view=(0, 0, width, y2 + phys_t.height()), units="mm", stroke=0.25,
                font=FONT_MM, layers=chart.layers(),
                title="Single-pair Ethernet and PoDL")  # fmt: skip
    d.add(chart.group(0, 0))
    d.add(*classes_t.draw(0, y1))
    d.add(*phys_t.draw(0, y2))
    return d


def class_table() -> DataTable:
    """The PoDL classes as data, with their reach on 18 AWG.

    >>> class_table().rows[10]["reach_m"]
    1720
    """
    data: tuple[Row, ...] = tuple(
        {"id": c.slug, "name": f"Class {c.number}", "standard": c.standard,
         "pse_min_v": c.pse_min_v, "pse_max_v": c.pse_max_v, "max_a": c.max_a,
         "pd_w": c.pd_w, "max_loop_ohm": c.max_loop_ohm, "reach_m": reach_m(c),
         "source": c.source}
        for c in podl_classes())  # fmt: skip
    return DataTable("classes", "PoDL power classes", "name",
                     (Field("name", "Class"), Field("standard", "Standard"),
                      Field("pse_min_v", "Lowest PSE voltage", "V"),
                      Field("pse_max_v", "Highest PSE voltage", "V"),
                      Field("max_a", "Most current", "A"), Field("pd_w", "Power at the PD", "W"),
                      Field("max_loop_ohm", "Most loop resistance", "Ω"),
                      Field("reach_m", f"Reach on {CONDUCTOR}", "m")), data)  # fmt: skip


def phy_table() -> DataTable:
    """The single-pair Ethernet PHYs as data."""
    data: tuple[Row, ...] = tuple(
        {"id": p["slug"], "name": p["name"], "standard": p["standard"], "rate": p["rate"],
         "reach_m": p["reach_m"], "cable": p["cable"], "source": p["source"]}
        for p in phys())  # fmt: skip
    return DataTable("phys", "Single-pair Ethernet PHYs", "name",
                     (Field("name", "PHY"), Field("standard", "Standard"), Field("rate", "Rate"),
                      Field("reach_m", "Reach", "m"), Field("cable", "Cable")), data)  # fmt: skip


def single_pair_ethernet() -> ReferenceSheet:
    """The PoDL classes, how far each powers its device on one pair of 18 AWG, and the SPE PHYs.

    >>> s = single_pair_ethernet()
    >>> s.title
    'Single-pair Ethernet and PoDL: power classes and reach'
    >>> s.item("10base-t1l")[1]["reach_m"]
    1000
    """
    classes = podl_classes()
    alt = (
        "Bar chart of the power a PoDL device may draw by class: "
        + "; ".join(f"class {c.number} {c.pd_w:g} W" for c in classes)
        + f". Table of classes with PSE voltage, current, the most loop resistance and the "
        f"reach on {CONDUCTOR}: "
        + "; ".join(f"class {r[0]} ({r[1]}) {r[2]}, {r[3]}, {r[4]}, {r[5]}, {r[6]}"
                    for r in class_rows())
        + ". Table of PHYs: "
        + "; ".join(f"{r[0]} ({r[1]}) {r[2]}, {r[3]}, {r[4]}" for r in phy_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="single-pair-ethernet",
        title="Single-pair Ethernet and PoDL: power classes and reach",
        lede=(
            "PoDL sends power and data down one pair. The 802.3cg classes 10 to 15 power a "
            "10BASE-T1L device over a kilometer of 18 AWG at low power; at higher power, or on "
            "the 802.3bu classes, the pair's resistance sets the reach, not the PHY."
        ),
        body=podl_drawing(),
        alt=alt,
        notes=(
            "Reach is how far the class still delivers its PD power from the PSE's lowest "
            f"voltage over one pair of {CONDUCTOR} at 20 °C, and the PHY's own reach can be "
            "shorter. The PD's class, requested in classification, governs.",
            "Classes 0 to 9 are for 100BASE-T1 and 1000BASE-T1 (IEEE 802.3bu); classes 10 to "
            "15 for 10BASE-T1L (IEEE 802.3cg, also called SPoE).",
        ),
        sources=tuple(
            dict.fromkeys([*(c.source for c in classes), *(p["source"] for p in phys())])
        ),  # fmt: skip
        verify=("IEEE 802.3 Table 104-1 and Clauses 96, 97, 146 and 147 (#324)",),
        formats=("letter-portrait", "a4-portrait"),
        data=(class_table(), phy_table()),
        category="Power",
    )
