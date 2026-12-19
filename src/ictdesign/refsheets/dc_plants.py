"""Reference sheet: −48 V DC plants, the voltage windows a plant works inside and what they
leave for the feeds, the conductor a feed needs for its current and length, and how long a
battery string carries a load, from ``power.dc``, ``power.conductors``, ``power.ampacity`` and
``power.batteries``."""

from ..draw import Drawing
from ..draw.sheets import Column, Table
from ..power.ampacity import size_for
from ..power.batteries import Battery, BatteryError, DischargeTable, runtime_min
from ..power.conductors import Conductor, conductor, voltage_drop_v
from ..power.dc import Plant, window
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

# Sizes a supplier stocks, in order: the odd gauges are left out.
STOCK = ("14 AWG", "12 AWG", "10 AWG", "8 AWG", "6 AWG", "4 AWG", "2 AWG", "1 AWG", "1/0 AWG",
         "2/0 AWG", "3/0 AWG", "4/0 AWG", "250 kcmil", "350 kcmil", "500 kcmil")  # fmt: skip
CURRENTS_A = (10, 20, 30, 50, 80, 100)
LENGTHS_M = (5, 10, 15, 25, 40)
# The example discharge table power.batteries' docs use; a maker's own table governs.
TABLE = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
LOADS_KW = (1, 2, 3, 4, 6)
STRINGS = (1, 2, 4)
FONT_MM = 3.6
GAP_MM = 10.0


def plants() -> list[Plant]:
    """A −48 V and a 380 V plant with their usual strings."""
    return [Plant("-48 V", rectifiers=4, rectifier_a=100),
            Plant("380 V", rectifiers=4, rectifier_a=30, system="380v")]  # fmt: skip


def budget_v(p: Plant) -> float:
    """What a feed may drop: the plant's lowest voltage less the window's lowest.

    >>> budget_v(plants()[0])
    1.5
    """
    return round(p.min_v - window(p.system).min_v, 2)


def window_rows() -> list[tuple[str, ...]]:
    """A row for each system: the window, the plant's string, float and end of discharge, and
    the drop it leaves a feed."""
    out: list[tuple[str, ...]] = []
    for p in plants():
        w = window(p.system)
        out.append((w.name, f"{w.min_v:g}–{w.max_v:g} V", f"{w.abnormal_max_v:g} V",
                    f"{p.cells}", f"{p.max_v:g} V", f"{p.min_v:g} V",
                    f"{budget_v(p):g} V"))  # fmt: skip
    return out


def feed_conductor(current_a: float, length_m: float, max_drop_v: float = 1.5) -> Conductor | None:
    """The smallest stocked copper size that carries ``current_a`` as a continuous load
    (NEC 210.19(A), with the termination column of NEC 110.14(C)) and drops no more than
    ``max_drop_v`` over ``length_m``,
    out and back; None past 500 kcmil.

    >>> feed_conductor(57, 30).text
    '1 AWG Cu'
    """
    least = size_for(current_a, continuous=True, insulation_c=75).size.area_mm2
    for s in STOCK:
        c = conductor(s)
        if c.size.area_mm2 >= least and voltage_drop_v(c, current_a, length_m) <= max_drop_v:
            return c
    return None


def conductor_rows() -> list[tuple[str, ...]]:
    """A row for each current: the conductor for each length at −48 V.

    >>> conductor_rows()[0]
    ('10 A', '14 AWG', '12 AWG', '10 AWG', '8 AWG', '6 AWG')
    """
    budget = budget_v(plants()[0])
    out = []
    for a in CURRENTS_A:
        cells = []
        for m in LENGTHS_M:
            c = feed_conductor(a, m, budget)
            cells.append(c.size.text if c else "parallel")
        out.append((f"{a} A", *cells))
    return out


def runtime_cell(load_kw: float, strings: int) -> str:
    """The example string's runtime at a load, or where it falls off the table.

    >>> runtime_cell(2, 1), runtime_cell(1, 4), runtime_cell(12, 1)
    ('57 min', 'over 60 min', 'under 5 min')
    """
    b = Battery("Example", cells=24, table=TABLE, strings=strings)
    try:
        return f"{runtime_min(b, load_kw * 1000):.0f} min"
    except BatteryError:
        per_cell = load_kw * 1000 / (24 * strings)
        return "over 60 min" if per_cell < TABLE.watts_per_cell[-1] else "under 5 min"


def runtime_rows() -> list[tuple[str, ...]]:
    """A row for each load: the runtime on 1, 2 and 4 strings of 24 cells."""
    return [(f"{kw} kW", *(runtime_cell(kw, n) for n in STRINGS)) for kw in LOADS_KW]


def dc_drawing() -> Drawing:
    """The windows, the conductor table and the runtime table, stacked."""
    windows_t = Table(
        "Voltage windows and the plant",
        [Column("System", 24), Column("Equipment range", 32, "middle"),
         Column("Abnormal", 22, "middle"), Column("Cells", 16, "middle"),
         Column("Float", 22, "end"), Column("End of discharge", 32, "end"),
         Column("Feed may drop", 28, "end")],
        window_rows(), size=FONT_MM)  # fmt: skip
    conductors_t = Table(
        f"Copper for a −48 V feed: {budget_v(plants()[0]):g} V drop, by one-way run in meters",
        [Column("Load", 22), *(Column(f"{m}", 26, "middle") for m in LENGTHS_M)],
        conductor_rows(), size=FONT_MM)  # fmt: skip
    runtime_t = Table(
        "Runtime of 24-cell strings (example table)",
        [Column("Load", 22), *(Column(f"{n} string{'s' if n > 1 else ''}", 30, "middle")
                               for n in STRINGS)],
        runtime_rows(), size=FONT_MM)  # fmt: skip
    parts = [windows_t, conductors_t, runtime_t]
    width = max(t.width for t in parts)
    y = 0.0
    d = Drawing(view=(0, 0, width, sum(t.height() for t in parts) + 2 * GAP_MM), units="mm",
                stroke=0.25, font=FONT_MM, title="−48 V DC plants")  # fmt: skip
    for t in parts:
        d.add(*t.draw(0, y))
        y += t.height() + GAP_MM
    return d


def conductor_table() -> DataTable:
    """The conductor table as data, one row for each current and length.

    >>> conductor_table().rows[0]["conductor"]
    '14 AWG'
    """
    budget = budget_v(plants()[0])
    data: list[Row] = []
    for a in CURRENTS_A:
        for m in LENGTHS_M:
            c = feed_conductor(a, m, budget)
            data.append({"id": f"feed-{a}a-{m}m", "name": f"{a} A over {m} m",
                         "current_a": a, "length_m": m,
                         "conductor": c.size.text if c else None,
                         "source": "power.ampacity.size_for (NEC 210.19(A), 110.14(C)) and "
                                   "power.conductors.voltage_drop_v at 20 °C"})  # fmt: skip
    return DataTable("conductors", "Copper for a −48 V feed", "name",
                     (Field("name", "Feed"), Field("current_a", "Load", "A"),
                      Field("length_m", "One-way length", "m"),
                      Field("conductor", "Conductor")), tuple(data))  # fmt: skip


def window_table() -> DataTable:
    """The DC windows and the plants as data."""
    data: list[Row] = []
    for p in plants():
        w = window(p.system)
        data.append({"id": "dc" + w.slug.removeprefix("-"), "name": w.name,
                     "min_v": w.min_v, "max_v": w.max_v,
                     "abnormal_max_v": w.abnormal_max_v, "cells": p.cells, "float_v": p.max_v,
                     "eod_v": p.min_v, "budget_v": budget_v(p), "source": w.source})  # fmt: skip
    return DataTable("windows", "Voltage windows and the plant", "name",
                     (Field("name", "System"), Field("min_v", "Equipment lowest", "V"),
                      Field("max_v", "Equipment highest", "V"),
                      Field("abnormal_max_v", "Abnormal highest", "V"), Field("cells", "Cells"),
                      Field("float_v", "Float", "V"), Field("eod_v", "End of discharge", "V"),
                      Field("budget_v", "Feed may drop", "V")), tuple(data))  # fmt: skip


def dc_plants() -> ReferenceSheet:
    """The −48 V and 380 V windows, the copper a −48 V feed needs, and battery runtime.

    >>> s = dc_plants()
    >>> s.title
    '−48 V DC plants: windows, feeds and battery runtime'
    >>> s.item("dc48v")[1]["budget_v"]
    1.5
    """
    alt = (
        "Table of DC systems: "
        + "; ".join(f"{r[0]} equipment range {r[1]}, abnormal up to {r[2]}, {r[3]} cells, float "
                    f"{r[4]}, end of discharge {r[5]}, a feed may drop {r[6]}"
                    for r in window_rows())
        + ". Table of the copper conductor a −48 V feed needs by load and one-way length "
        + ", ".join(f"{m} m" for m in LENGTHS_M) + ": "
        + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in conductor_rows())
        + ". Table of runtime of 24-cell strings on an example discharge table, 1, 2 and 4 "
        "strings: "
        + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in runtime_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="dc-plants",
        title="−48 V DC plants: windows, feeds and battery runtime",
        lede=(
            "Size a −48 V feed from the battery's end of discharge, not the float voltage: "
            "at 42 V the run may drop only 1.5 V before the equipment leaves its window, so "
            "voltage drop, not ampacity, picks the conductor past a few meters."
        ),
        body=dc_drawing(),
        alt=alt,
        notes=(
            "The conductor is the larger of the size that carries 125 % of the load at its "
            "terminations' rating (NEC 110.14(C)) and the size that drops no more than the "
            "budget out and back at 20 °C; "
            "odd gauges are left out. 'Parallel' means more than 500 kcmil: run sets in "
            "parallel or move the BDFB closer.",
            "The runtime table reads an example discharge table: use the battery maker's, "
            "with power.batteries.strings_for, which adds aging, temperature and margin.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(window(p.system).source for p in plants()),
                    "NEC 210.19(A) (continuous loads at 125 %)",
                    "NEC 110.14(C) and Table 310.16, through power.ampacity",
                    "NBS Handbook 100, Copper Wire Tables (1966), through power.conductors",
                ]
            )
        ),  # fmt: skip
        verify=("ETSI EN 300 132-2 and -3, and the battery maker's discharge data (#324)",),
        formats=("letter-portrait", "a4-portrait"),
        data=(window_table(), conductor_table()),
        category="Power",
    )
