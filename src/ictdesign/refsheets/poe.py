"""Reference sheet: PoE at a glance, the PSE types and the power classes, from
``copper.poe`` and ``data/poe.toml``."""

from ..copper.poe import PowerClass, PseType, power_class, pse_type
from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power.poe import allocated_w
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

CLASSES = range(1, 9)  # Class 0 is an alias of Class 3 at Type 1 power
TYPES = range(1, 5)
CHART_W_MM, CHART_H_MM = 250.0, 150.0
FONT_MM = 4.0


def _w(v: float) -> str:
    return f"{v:g} W"


def type_rows() -> list[tuple[str, ...]]:
    """A row for each PSE type: its name, standard, voltage, pairs, classes, the most power it
    allocates (its highest class's) and its current per pair set."""
    out: list[tuple[str, ...]] = []
    for n in TYPES:
        t = pse_type(n)
        top = round(allocated_w(t.max_class, t), 1)
        out.append((t.name, t.standard, f"{t.min_v:g}–{t.max_v:g} V", f"{t.pairs}",
                    f"1–{t.max_class}", _w(top), f"{t.max_current_a:g} A"))  # fmt: skip
    return out


def class_table() -> DataTable:
    """A row for each power class on the sheet: what a Type 3 or 4 PSE allocates for it,
    what the device may draw, and whether it needs four pairs.

    >>> class_table().rows[3]["pse_w"], class_table().rows[3]["pd_w"]
    (30.0, 25.5)
    """
    rows: tuple[Row, ...] = tuple(
                 {"id": f"class-{c.number}", "name": f"Class {c.number}", "pse_w": c.pse_w,
                  "pd_w": c.pd_w, "four_pair": c.four_pair, "source": c.source}
                 for c in (power_class(n) for n in CLASSES))  # fmt: skip
    return DataTable("classes", "PoE power classes", "name",
                     (Field("name", "Class"), Field("pse_w", "Allocated at the PSE", "W"),
                      Field("pd_w", "Available at the device", "W"),
                      Field("four_pair", "Needs four pairs")), rows)  # fmt: skip


def type_table() -> DataTable:
    """A row for each PSE type, the values of ``type_rows`` as numbers.

    >>> type_table().rows[0]["port_max_w"]
    15.4
    """
    rows: list[Row] = []
    for n in TYPES:
        t = pse_type(n)
        rows.append({"id": f"type-{n}", "name": t.name, "standard": t.standard,
                     "min_v": t.min_v, "max_v": t.max_v, "pairs": t.pairs,
                     "max_class": t.max_class,
                     "port_max_w": round(allocated_w(t.max_class, t), 1),
                     "max_current_a": t.max_current_a, "channel_ohm": t.channel_ohm,
                     "source": t.source})  # fmt: skip
    return DataTable("types", "PSE types", "name",
                     (Field("name", "Type"), Field("standard", "Standard"),
                      Field("min_v", "Lowest voltage", "V"), Field("max_v", "Highest voltage", "V"),
                      Field("pairs", "Pairs powered"), Field("max_class", "Highest class"),
                      Field("port_max_w", "Most allocated at a port", "W"),
                      Field("max_current_a", "Current per pair set", "A"),
                      Field("channel_ohm", "Worst-case pair set loop resistance", "Ω")),
                     tuple(rows))  # fmt: skip


def poe_drawing() -> Drawing:
    """A chart of the power each class gets, allocated at the PSE and available at the device,
    beside a table of the four PSE types."""
    classes = [power_class(n) for n in CLASSES]
    chart = BarChart(
        tuple(f"Class {c.number}" for c in classes),
        (Series("Allocated at the PSE", tuple(c.pse_w for c in classes)),
         Series("Available at the device", tuple(c.pd_w for c in classes))),
        value_axis=Axis("Power (W)"),
        value_labels=True,
        bar_mm=9.0,
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip
    table = Table(
        "PSE types",
        [Column("Type", 18), Column("Standard", 52), Column("Voltage", 30, "middle"),
         Column("Pairs", 16, "middle"), Column("Classes", 22, "middle"),
         Column("Port max", 26, "end"), Column("Per pair set", 30, "end")],
        type_rows(),
        size=3.6,
    )  # fmt: skip
    d = Drawing(view=(0, 0, CHART_W_MM + 12 + table.width, CHART_H_MM), units="mm",
                stroke=0.25, font=FONT_MM, layers=chart.layers(),
                title="PoE at a glance")  # fmt: skip
    d.add(chart.group(0, 0))
    d.add(*table.draw(CHART_W_MM + 12, 6))
    return d


def poe_at_a_glance() -> ReferenceSheet:
    """The power each PoE class gets at the PSE and at the device, and the four PSE types,
    all from ``copper.poe``.

    >>> s = poe_at_a_glance()
    >>> s.title
    'PoE at a glance: PSE types and power classes'
    >>> type_rows()[3]
    ('Type 4', 'IEEE 802.3bt (Clause 145)', '52–57 V', '4', '1–8', '90 W', '0.96 A')
    >>> type_rows()[0][5]
    '15.4 W'
    """
    classes: list[PowerClass] = [power_class(n) for n in CLASSES]
    types: list[PseType] = [pse_type(n) for n in TYPES]
    four = [c.number for c in classes if c.four_pair]
    loss = max(classes, key=lambda c: c.pse_w - c.pd_w)
    first_four = next(t for t in types if t.pairs == 4)
    alt = (
        "Bar chart of PoE power by class, allocated at the PSE and available at the device: "
        + "; ".join(f"Class {c.number} {_w(c.pse_w)} and {_w(c.pd_w)}" for c in classes)
        + ". Table of PSE types: "
        + "; ".join(
            f"{r[0]} ({r[1]}), {r[2]}, {r[3]} pairs, classes {r[4]}, up to {r[5]} a port"
            for r in type_rows()
        )  # fmt: skip
        + "."
    )
    return ReferenceSheet(
        slug="poe-at-a-glance",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="PoE at a glance: PSE types and power classes",
        lede=(
            "The switch (PSE) allocates more than the device (PD) may draw: the difference is "
            f"lost in the cable, up to {_w(round(loss.pse_w - loss.pd_w, 2))} at Class "
            f"{loss.number} over the worst-case channel the PSE is designed for."
        ),
        body=poe_drawing(),
        alt=alt,
        notes=(
            f"Classes {', '.join(map(str, four[:-1]))} and {four[-1]} need all four pairs, "
            f"from a {first_four.name} or higher PSE. The bars are a Type 3 or 4 PSE's "
            f"allocations; a Type 1 PSE allocates {_w(round(allocated_w(3, 'Type 1'), 1))} "
            "for Class 3 (Class 0 is the same at Type 1 power). Port max is the most a type "
            "allocates at one port.",
        ),
        sources=tuple(dict.fromkeys([*(t.source for t in types), *(c.source for c in classes)])),
        verify=("IEEE 802.3 Clauses 33 and 145 (#82)",),
        formats=("wide", "letter", "a4"),
        data=(class_table(), type_table()),
        category="Copper",
    )
