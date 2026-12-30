"""Reference sheet: the cables of a GPU cluster, from ``cabling.interconnects``: how far each
kind reaches at 400G and 800G a port, what its modules draw, how tightly it bends, and which
kinds are left at a given distance."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..cabling.interconnects import Interconnect, interconnects, options
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
DISTANCES_M = (1, 2, 2.5, 10, 40, 100, 400, 1000)
_SPEEDS = (400, 800)
SHORT = {"dac-400g": "DAC", "acc-400g": "ACC", "sr4-400g": "SR4", "dr4-400g": "DR4",
         "lacc-800g": "LACC", "aec-800g": "AEC", "dr4-800g": "DR4", "fr4-800g": "FR4"}  # fmt: skip


def _mm(value: float | None) -> str:
    return "maker's" if value is None else f"{value:g} mm"


def _reach(i: Interconnect) -> str:
    return f"{i.reach_m / 1000:g} km" if i.reach_m >= 1000 else f"{i.reach_m:g} m"


def kind_rows() -> list[tuple[str, ...]]:
    """Each kind: its speed, reach, power at each end, diameter, bends and use.

    >>> kind_rows()[0][:7]
    ('Passive copper (DAC)', '400G', '2 m', '0.1 W', '8.9 mm', '89 mm', '44.5 mm')
    """
    return [(i.name, f"{i.gbps}G", _reach(i), f"{i.end_w:g} W", _mm(i.od_mm), _mm(i.bend_mm),
             _mm(i.far_bend_mm), i.use) for i in interconnects().values()]  # fmt: skip


def distance_rows() -> list[tuple[str, ...]]:
    """Each distance: the kinds that span it with a tenth of their reach in hand, the least
    power first.

    >>> distance_rows()[4]
    ('40 m', 'SR4, DR4', 'DR4, FR4')
    """
    return [(f"{d:,g} m", *(", ".join(SHORT[i.slug] for i in options(d, g)) or "none"
                            for g in _SPEEDS)) for d in DISTANCES_M]  # fmt: skip


def power_chart() -> BarChart:
    """The most power a module at each end draws, by kind."""
    kinds = list(interconnects().values())
    return BarChart(tuple(f"{SHORT[i.slug]} {i.gbps}G" for i in kinds),
                    (Series("Power at each end", tuple(i.end_w for i in kinds)),),
                    value_axis=Axis("Most power at each end (W)", lo=0), across=True,
                    value_labels=True, width_mm=130.0, height_mm=78.0,
                    font_mm=FONT_MM)  # fmt: skip


def kinds_table() -> DataTable:
    """The kinds as data.

    >>> kinds_table().rows[2]["reach_m"]
    50
    """
    rows: tuple[Row, ...] = tuple(
        {"id": i.slug, "name": f"{i.name}, {i.gbps}G", "media": i.media, "gbps": i.gbps,
         "reach_m": i.reach_m, "planned_m": i.planned_m, "end_w": i.end_w,
         "od_mm": i.od_mm, "bend_mm": i.bend_mm,
         "far_bend_mm": i.far_bend_mm, "use": i.use, "source": i.source}
        for i in interconnects().values())  # fmt: skip
    return DataTable("kinds", "AI interconnects by kind", "name",
                     (Field("name", "Kind"), Field("media", "Media"),
                      Field("gbps", "Port speed", "Gb/s"), Field("reach_m", "Reach", "m"),
                      Field("planned_m", "Plan to", "m"), Field("end_w", "Power, each end", "W"),
                      Field("od_mm", "Diameter", "mm"), Field("bend_mm", "Bend at the plug", "mm"),
                      Field("far_bend_mm", "Bend elsewhere", "mm"), Field("use", "Use")),
                     rows)  # fmt: skip


def _interconnects_drawing() -> Drawing:
    """The table of kinds over the distance table and the power chart."""
    kinds = Table("Twin-port OSFP cables and modules, two ports to a module",
                  [Column("Kind", 56), Column("Port", 18), Column("Reach", 20, "end"),
                   Column("Each end", 24, "end"), Column("Diameter", 26, "end"),
                   Column("Bend at plug", 30, "end"),
                   Column("Bend elsewhere", 34, "end"), Column("Use", 84)],
                  kind_rows(), size=FONT_MM)  # fmt: skip
    reach = Table("What reaches, the least power first",
                  [Column("Distance", 26, "end"), Column("400G port", 50),
                   Column("800G port", 50)], distance_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Plan each link to 90 % of the reach: 2 m copper to 1.8 m, with its slack. A bend is "
        "measured to its inside. Copper takes a wider bend beside the plug than along the run. "
        "For tray weight, take about 9 g a meter for a fiber cord and 45 g for copper.",
        reach.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[table(kinds)],
                    [column([table(reach), how], GAP_MM), chart(power_chart())]],
                   "AI interconnects")  # fmt: skip


def ai_interconnects() -> ReferenceSheet:
    """The cables of a GPU cluster by reach, power and bend.

    >>> s = ai_interconnects()
    >>> s.slug, s.category
    ('ai-interconnects', 'Connectors and pluggables')
    """
    alt = ("Table of 400G and 800G twin-port OSFP cables and modules: "
           + "; ".join(f"{r[0]} {r[1]}, {r[2]}, {r[3]} at each end, {r[4]} across, bend "
                       f"{r[5]} at the plug and {r[6]} elsewhere" for r in kind_rows())
           + ". Table of what reaches: "
           + "; ".join(f"{r[0]}: {r[1]} at 400G, {r[2]} at 800G" for r in distance_rows())
           + ". Bar chart of the most power at each end.")  # fmt: skip
    return ReferenceSheet(
        slug="ai-interconnects",
        title="AI interconnects: reach, power and bend by cable type",
        lede=(
            "Copper draws almost nothing and reaches the next rack. Fiber reaches the hall, and "
            "each module takes 17 W or more. Pick the shortest reach that still leaves a "
            "tenth in hand."
        ),
        body=_interconnects_drawing(),
        alt=alt,
        notes=(
            "From NVIDIA's public product documents, as an example of the class; other makers' "
            "cables differ. This sheet is independent of NVIDIA and not endorsed by it.",
        ),
        sources=(
            "NVIDIA product specifications MCP4Y10, MMA4Z00-NS and MMS4X00-NM-T",
            "NVIDIA DGX SuperPOD Data Center Design (DGX H100), Networking: cord weights",
            "NVIDIA 800Gbps XDR (200G-PAM4) Transceivers, Copper Cables, and Fiber Parts List",
            "NVIDIA DGX SuperPOD Cabling Data Centers Design Guide (DU-10438)",
        ),  # fmt: skip
        verify=("the maker's current data sheets",),
        formats=("wide", "letter", "a4"),
        data=(kinds_table(),),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )
