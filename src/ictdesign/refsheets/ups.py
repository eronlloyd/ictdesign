"""Reference sheet: UPS topologies and runtime, the operating modes and their IEC 62040-3
classes, how a battery's runtime falls with load, new and at end of life, and the factors a
battery is sized with, from ``power.ups``, ``power.batteries`` and ``data/ups.toml``."""

from ..data import by_slug, rows
from ..draw import Drawing
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..power.batteries import (
    Battery,
    DischargeTable,
    aging_factor,
    design_margin,
    runtime_min,
    temperature_factor,
)
from ..power.ups import modes
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

# An example discharge table (watts per cell to 1.75 V per cell), the one power.batteries'
# docs use: a maker's own table governs any real battery.
TABLE = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
CELLS, STRINGS = 40, 2
EFFICIENCY = 0.95
LOADS_KW = tuple(range(8, 26, 2))
TEMPERATURES_C = (10.0, 15.6, 18.3, 21.1, 25.0)
CHART_W_MM, CHART_H_MM = 250.0, 120.0
FONT_MM = 3.6
GAP_MM = 10.0


def battery() -> Battery:
    """The sheet's example battery: two strings of 40 cells on the example table."""
    return Battery("Example", cells=CELLS, table=TABLE, strings=STRINGS)


def runtimes() -> list[tuple[int, float, float]]:
    """Load (kW), runtime new and runtime at end of life (min) of the example battery.

    >>> runtimes()[1]
    (10, 32.4, 23.7)
    """
    b = battery()
    return [(kw, round(runtime_min(b, kw * 1000, efficiency=EFFICIENCY), 1),
             round(runtime_min(b, kw * 1000, efficiency=EFFICIENCY, aged=True), 1))
            for kw in LOADS_KW]  # fmt: skip


def classes() -> dict[str, dict]:
    """The IEC 62040-3 classes by name, with what each means for the load."""
    return by_slug("ups", "iec_class")


def mode_rows() -> list[tuple[str, ...]]:
    """A row for each mode: name, IEC class, static bypass and what the load sees.

    >>> mode_rows()[2][:3]
    ('Double conversion', 'VFI', 'Yes')
    """
    c = classes()
    return [(m.name[0].upper() + m.name[1:], m.iec_class, "Yes" if m.static_bypass else "No",
             c[m.iec_class]["meaning"]) for m in modes()]  # fmt: skip


def factor_rows() -> list[tuple[str, str, str]]:
    """The battery sizing factors: aging, design margin and the cold-room corrections."""
    out = [("Aging", f"× {aging_factor():g}", "Replace at 80 % of rated capacity"),
           ("Design margin", f"× {design_margin():g}", "Load growth and unknowns")]  # fmt: skip
    out += [(f"At {t:g} °C", f"× {temperature_factor(t):g}", "Vented lead-acid, cold room")
            for t in TEMPERATURES_C[:-1]]  # fmt: skip
    return out


def ups_drawing() -> Drawing:
    """The modes table, the runtime chart and the factors table, stacked."""
    data = runtimes()
    modes_t = Table(
        "UPS operating modes",
        [Column("Mode", 70), Column("IEC class", 22, "middle"), Column("Bypass", 18, "middle"),
         Column("What the load sees", 140)],
        mode_rows(), size=FONT_MM)  # fmt: skip
    chart = LineChart(
        tuple(kw for kw, _, _ in data),
        (Series("New battery", tuple(n for _, n, _ in data)),
         Series("At end of life (80 %)", tuple(a for _, _, a in data), dash=True)),
        x_axis=Axis("Load (kW)"),
        y_axis=Axis("Runtime (min)", lo=0),
        width_mm=CHART_W_MM,
        height_mm=CHART_H_MM,
        font_mm=FONT_MM,
    )  # fmt: skip
    factors_t = Table(
        "Battery sizing factors",
        [Column("Factor", 40), Column("Multiply by", 28, "end"), Column("Why", 90)],
        factor_rows(), size=FONT_MM)  # fmt: skip
    width = max(modes_t.width, CHART_W_MM, factors_t.width)
    y1 = modes_t.height() + GAP_MM
    y2 = y1 + CHART_H_MM + GAP_MM
    d = Drawing(view=(0, 0, width, y2 + factors_t.height()), units="mm", stroke=0.25,
                font=FONT_MM, layers=chart.layers(),
                title="UPS topologies and runtime")  # fmt: skip
    d.add(*modes_t.draw(0, 0))
    d.add(chart.group(0, y1))
    d.add(*factors_t.draw(0, y2))
    return d


def mode_table() -> DataTable:
    """The UPS modes as data."""
    c = classes()
    data: tuple[Row, ...] = tuple(
        {"id": m.slug, "name": m.name, "iec_class": m.iec_class,
         "static_bypass": m.static_bypass, "meaning": c[m.iec_class]["meaning"],
         "source": m.source}
        for m in modes())  # fmt: skip
    return DataTable("modes", "UPS operating modes", "name",
                     (Field("name", "Mode"), Field("iec_class", "IEC 62040-3 class"),
                      Field("static_bypass", "Static bypass"),
                      Field("meaning", "What the load sees")), data)  # fmt: skip


def runtime_table() -> DataTable:
    """The example battery's runtime at each load, new and at end of life.

    >>> runtime_table().rows[0]["aged_min"]
    32.4
    """
    source = (
        "power.batteries.runtime_min on an example discharge table "
        f"({CELLS} cells × {STRINGS} strings, {EFFICIENCY:g} inverter efficiency)"
    )
    data: tuple[Row, ...] = tuple(
        {"id": f"load-{kw}kw", "load_kw": kw, "new_min": n, "aged_min": a, "source": source}
        for kw, n, a in runtimes())  # fmt: skip
    return DataTable("runtime", "Runtime of the example battery", "load_kw",
                     (Field("load_kw", "Load", "kW"), Field("new_min", "Runtime new", "min"),
                      Field("aged_min", "Runtime at end of life", "min")), data)  # fmt: skip


def ups_topologies() -> ReferenceSheet:
    """The UPS modes, how runtime falls with load, and the battery sizing factors.

    >>> s = ups_topologies()
    >>> s.title
    'UPS topologies and runtime'
    >>> s.item("double-conversion")[1]["iec_class"]
    'VFI'
    """
    data = runtimes()
    factors = list(rows("ups", "factor"))
    alt = (
        "Table of UPS modes: "
        + "; ".join(f"{r[0]}, class {r[1]}, static bypass {r[2].lower()}: {r[3]}"
                    for r in mode_rows())
        + f". Line chart of the runtime of an example battery of {STRINGS} strings of "
        f"{CELLS} cells against load, new and at end of life: "
        + "; ".join(f"{kw} kW {n:g} and {a:g} min" for kw, n, a in data)
        + ". Table of battery sizing factors: "
        + "; ".join(f"{r[0]} {r[1]}" for r in factor_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="ups-topologies",
        title="UPS topologies and runtime",
        lede=(
            "A double-conversion UPS makes its output all the time; standby and line-"
            "interactive ones pass the input through until it fails. Runtime falls faster "
            "than the load rises: double the load and a battery holds for less than half "
            "as long."
        ),
        body=ups_drawing(),
        alt=alt,
        notes=(
            "The runtime chart reads an example discharge table: size a real battery from "
            "its maker's constant-power table with power.batteries.strings_for, which "
            "applies all three factors.",
            "Eco mode runs a double-conversion UPS through its bypass, at higher efficiency, "
            "and the load is then class VFD.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(m.source for m in modes()),
                    *(r["source"] for r in rows("ups", "iec_class")),
                    *(f["source"] for f in factors),
                ]
            )
        ),  # fmt: skip
        verify=("IEC 62040-3 and IEEE 485 battery sizing practice (#324)",),
        formats=("letter-portrait", "a4-portrait"),
        data=(mode_table(), runtime_table()),
        category="Power",
    )
