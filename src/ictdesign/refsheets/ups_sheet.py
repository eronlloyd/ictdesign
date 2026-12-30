"""Reference sheet: UPS topologies and runtime, from ``power.ups`` and ``power.batteries``: the
modes and their IEC 62040-3 classes, what each redundancy leaves usable, and how runtime falls
as the load rises, new and at end of life."""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..power import ups
from ..power.batteries import Battery, DischargeTable
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_MODULE_KW = 50
MODULES = 4
_LOAD_KW = 90
_REDUNDANCIES = ("N", "N+1", "N+2", "2N")
#: An illustrative maker's table (watts per cell to 1.75 V per cell, by minutes): the power.ups
#: docs' example, carried on to four hours. Take your battery maker's.
TABLE = DischargeTable((5, 10, 15, 30, 60, 120, 240), (420, 290, 225, 140, 80, 45, 25),
                       end_v_per_cell=1.75)  # fmt: skip
BATTERY = Battery("BAT-A01", cells=40, table=TABLE, strings=2)
_CURVE = ((0.25, 0.92), (0.5, 0.945), (0.75, 0.95), (1.0, 0.95))
_RUNTIME_LOADS_KW = (2.5, 5.0, 7.5, 10.0)


def mode_rows() -> list[tuple[str, str, str]]:
    """Each mode: its name, IEC 62040-3 class and whether it has a static bypass.

    >>> mode_rows()[2]
    ('double conversion', 'VFI', 'yes')
    """
    return [(m.name, m.iec_class, "yes" if m.static_bypass else "no") for m in ups.modes()]


def mode_table() -> DataTable:
    """The modes as data.

    >>> mode_table().rows[0]["iec_class"]
    'VFD'
    """
    rows: tuple[Row, ...] = tuple(
        {"id": m.slug, "mode": m.name, "iec_class": m.iec_class,
         "static_bypass": m.static_bypass, "source": m.source} for m in ups.modes())  # fmt: skip
    return DataTable("modes", "UPS modes", "mode",
                     (Field("mode", "Mode"), Field("iec_class", "IEC 62040-3 class"),
                      Field("static_bypass", "Static bypass")), rows)  # fmt: skip


def redundancy_rows() -> list[tuple[str, ...]]:
    """Four 50 kW modules under each redundancy, carrying 90 kW: usable capacity, the
    share of it the load takes, and each module's share with one failed.

    >>> redundancy_rows()[1]
    ('N+1', '3 of 4', '150 kW', '60.0 %', '60.0 %')
    """
    out: list[tuple[str, ...]] = []
    for red in _REDUNDANCIES:
        u = ups.Ups(f"UPS-{red}", _MODULE_KW, _MODULE_KW, modules=MODULES, redundancy=red)
        r = ups.calculate(u, [_LOAD_KW * 1000])
        failed = "—" if r.failed_module_pct is None else f"{r.failed_module_pct:.1f} %"
        out.append((red, f"{u.usable_modules} of {MODULES}", f"{u.capacity_kw:g} kW",
                    f"{r.utilization_pct:.1f} %", failed))  # fmt: skip
    return out


def runtime_rows() -> list[tuple[float, float, float]]:
    """The illustrative UPS's runtime at each load, new and at end of life, in minutes.

    >>> [round(n) for _, n, _ in runtime_rows()]
    [167, 76, 46, 32]
    """
    out = []
    for kw in _RUNTIME_LOADS_KW:
        u = ups.Ups("UPS-A01", 10, 10, battery=BATTERY, efficiency=_CURVE)
        r = ups.calculate(u, [kw * 1000])
        out.append((kw, round(r.runtime_min or 0, 1), round(r.runtime_aged_min or 0, 1)))
    return out


def _runtime_chart() -> BarChart:
    """Runtime against load, new and aged, as grouped bars."""
    rt = runtime_rows()
    return BarChart(tuple(f"{kw:g} kW" for kw, _, _ in rt),
                    (Series("New battery", tuple(n for _, n, _ in rt)),
                     Series("End of life (80 %)", tuple(a for _, _, a in rt))),
                    value_axis=Axis("Runtime (min)"), value_labels=True, bar_mm=9.0,
                    width_mm=150.0, height_mm=100.0, font_mm=FONT_MM)  # fmt: skip


def _ups_drawing() -> "Drawing":
    """The modes and redundancy tables beside the runtime chart."""
    modes = Table("Modes and IEC 62040-3 classes",
                  [Column("Mode", 80), Column("Class", 16), Column("Bypass", 18)],
                  mode_rows(), size=FONT_MM)  # fmt: skip
    red = Table(f"{MODULES} × {_MODULE_KW} kW modules carrying {_LOAD_KW} kW",
                [Column("Redundancy", 28), Column("Usable", 20), Column("Capacity", 22, "end"),
                 Column("Of usable", 24, "end"), Column("One failed", 24, "end")],
                redundancy_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "VFI (double conversion) makes a clean output whatever the input does; VFD passes the "
        "mains through and switches to battery on a fault. Redundancy decides what is usable: "
        "N+1 keeps one module spare, 2N a whole second UPS. Runtime falls faster than the "
        "load rises, because a battery delivers less energy at high discharge rates; size it "
        "at end of life, when it holds about 80 %.", red.width, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[column([table(modes), table(red), how], GAP_MM),
                     chart(_runtime_chart())]], "UPS topologies and runtime")  # fmt: skip


def ups_topologies() -> ReferenceSheet:
    """UPS modes, redundancy and runtime.

    >>> s = ups_topologies()
    >>> s.slug, s.category
    ('ups-topologies', 'Power')
    """
    alt = ("Table of UPS modes: "
           + "; ".join(f"{m} {c}, bypass {b}" for m, c, b in mode_rows())
           + f". Table of {MODULES} modules of {_MODULE_KW} kW carrying {_LOAD_KW} kW: "
           + "; ".join(f"{r[0]} uses {r[1]}, {r[2]}, load {r[3]} of it, one failed {r[4]}"
                       for r in redundancy_rows())
           + ". Bar chart of runtime against load for an illustrative 10 kW UPS: "
           + "; ".join(f"{kw:g} kW {n:g} min new, {a:g} min aged" for kw, n, a in runtime_rows())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="ups-topologies",
        title="UPS topologies and runtime: modes, redundancy, battery",
        lede=(
            "A UPS's mode decides how clean its output is, its redundancy how much of it you "
            "can use, and its battery how long it holds. Halving the load more than doubles "
            "the runtime."
        ),
        body=_ups_drawing(),
        alt=alt,
        notes=(
            "The runtime chart is an illustrative 10 kW UPS with two strings of 40 cells and "
            "an example maker's discharge table: read your own battery's table.",
        ),
        sources=tuple(dict.fromkeys(m.source for m in ups.modes())),
        verify=("IEC 62040-3 input dependency classes (#324)",),
        formats=("wide", "letter", "a4"),
        data=(mode_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
