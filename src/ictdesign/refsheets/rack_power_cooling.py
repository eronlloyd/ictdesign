"""Reference sheet: a high-power rack's busbar and liquid loop, from ``power.circuits``,
``power.ocp`` and ``spaces.cooling``: the current each supply voltage takes, the water that
carries the heat, and the heat left to the room's air."""

from __future__ import annotations

import itertools

from ..draw import INK, MUTED, Drawing, Line, Polygon, Rect, Text
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..power.circuits import Feed
from ..power.ocp import bus_window
from ..spaces.cooling import flow_lpm, split
from .blocks import GAP_MM, chart, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
_RACKS_KW = (15, 40, 80, 120, 140)
_RISES_C = (5, 8, 10, 15)
_SHARES = (0.7, 0.85, 0.95)
_SHARE_KW = 120
COLD, _HOT, BUS = "#2a78d6", "#d9480f", "#b7791f"


def bus_a(rack_kw: float, slug: str) -> float:
    """The busbar current of a rack at the lowest voltage its gear must accept.

    >>> round(bus_a(120, "orv3-51v"))
    2609
    """
    return rack_kw * 1000 / bus_window(slug).min_v


def current_rows() -> list[tuple[str, ...]]:
    """Each rack's current at each supply.

    >>> current_rows()[3]
    ('120 kW', '333 A', '167 A', '2,609 A', '2,308 A')
    """
    feeds = [Feed("f", voltage_v=v, amperage_a=1, phase="three-phase") for v in (208, 415)]
    return [(f"{kw} kW", *(f"{f.current_a(kw * 1000):,.0f} A" for f in feeds),
             *(f"{bus_a(kw, s):,.0f} A" for s in ("orv3-51v", "orv3-54v")))
            for kw in _RACKS_KW]  # fmt: skip


def flow_rows() -> list[tuple[str, ...]]:
    """The water each heat load needs at each temperature rise.

    >>> flow_rows()[3]
    ('120 kW', '346', '216', '173', '115')
    """
    return [(f"{kw} kW", *(f"{flow_lpm(kw, r):.0f}" for r in _RISES_C)) for kw in _RACKS_KW]


def air_rows() -> list[tuple[str, ...]]:
    """What a 120 kW rack leaves to the air by the share its cold plates take.

    >>> air_rows()[1]
    ('85 %', '18 kW', '4,473 m³/h', 'no')
    """
    out: list[tuple[str, ...]] = []
    for share in _SHARES:
        s = split(_SHARE_KW, share)
        out.append((f"{share * 100:.0f} %", f"{s.air_kw:g} kW", f"{s.airflow_m3_per_h:,} m³/h",
                    "yes" if s.room_air_enough else "no"))  # fmt: skip
    return out


def _flow_chart() -> LineChart:
    """The water flow against the heat, a line for each temperature rise."""
    return LineChart(_RACKS_KW, tuple(Series(f"{r} °C rise", tuple(flow_lpm(kw, r)
                                                                 for kw in _RACKS_KW))
                                     for r in _RISES_C),
                     x_axis=Axis("Heat to the loop (kW)", lo=0),
                     y_axis=Axis("Water flow (L/min)", lo=0), width_mm=118.0, height_mm=70.0,
                     font_mm=FONT_MM)  # fmt: skip


def _loop_drawing() -> Drawing:
    """The back of a rack: the busbar down its middle, a supply and a return manifold, and the
    coolant distribution unit between the rack's loop and the building's water."""
    d = Drawing(units="mm", title="Busbar and liquid loop at the rack", font=FONT_MM, stroke=0.3)
    out: list = [Rect(0, 0, 44, 66, fill="#ffffff", stroke=INK, width=0.6, layer="data")]
    for k in range(7):
        y = 6 + k * 8.2
        out.append(Rect(11, y, 22, 6.4, fill="#e4e7ec", stroke="#52514e", width=0.25,
                        layer="data"))  # fmt: skip
        out += [Line(5, y + 2, 11, y + 2, stroke=COLD, width=0.6, layer="data"),
                Line(33, y + 4.4, 39, y + 4.4, stroke=_HOT, width=0.6, layer="data")]  # fmt: skip
    out.append(Rect(20.2, 3, 3.6, 60, fill=BUS, stroke="#7a4f12", width=0.25, layer="data"))
    out += [Line(5, 5, 5, 60, stroke=COLD, width=1.6, layer="data"),
            Line(39, 5, 39, 60, stroke=_HOT, width=1.6, layer="data")]  # fmt: skip
    # The coolant distribution unit, and both loops.
    out.append(Rect(76, 22, 30, 30, fill="#f4f3ef", stroke=INK, width=0.6, layer="data"))
    out.append(Line(91, 24, 91, 50, stroke=MUTED, width=0.8, dash=True, layer="data"))
    supply = ((5, 60), (5, 72), (70, 72), (70, 44), (76, 44))
    for color, path in ((COLD, supply), (_HOT, ((39, 30), (76, 30)))):
        out += [Line(*a, *b, stroke=color, width=1.0, layer="data")
                for a, b in itertools.pairwise(path)]  # fmt: skip
    for y, color, inward in ((44, COLD, True), (30, _HOT, False)):
        out.append(Line(106, y, 124, y, stroke=color, width=1.0, layer="data"))
        tip = 108 if inward else 124
        tail = tip + (3 if inward else -3)
        out.append(Polygon(((tip, y), (tail, y - 1.4), (tail, y + 1.4)), fill=color,
                           stroke=color, width=0.1, layer="data"))  # fmt: skip
    for x, y, tip in ((56, 72, -1), (60, 30, 1)):
        color = COLD if tip < 0 else _HOT
        out.append(Polygon(((x + 1.6 * tip, y), (x - 1.6 * tip, y - 1.4),
                            (x - 1.6 * tip, y + 1.4)), fill=color, stroke=color, width=0.1,
                           layer="data"))  # fmt: skip
    for x, y, text, color in (
        (22, -4, "Rack, from behind", INK), (91, 17, "Coolant distribution unit", INK),
        (57, 26, "Warm return", _HOT), (40, 76.5, "Cool supply", COLD),
        (128, 37, "Building water", INK), (22, 69, "Busbar", BUS),
    ):  # fmt: skip
        out.append(Text(x, y, text, FONT_MM, color=color, layer="notes",
                        anchor="start" if x == 128 else "middle"))  # fmt: skip
    d.add(*out)
    return d.fit(1)


def racks_table() -> DataTable:
    """The rack powers as data.

    >>> racks_table().rows[3]["flow_10c_lpm"]
    172.8
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"rack-{kw}kw", "rack": f"{kw} kW rack", "bus_51v_a": round(bus_a(kw, "orv3-51v")),
         "bus_54v_a": round(bus_a(kw, "orv3-54v")), "flow_10c_lpm": flow_lpm(kw, 10),
         "source": "Worked out: data/ocp.toml bus windows, data/cooling.toml water"}
        for kw in _RACKS_KW)  # fmt: skip
    return DataTable("racks", "Busbar current and water flow by rack power", "rack",
                     (Field("rack", "Rack"), Field("bus_51v_a", "Busbar at 46 V", "A"),
                      Field("bus_54v_a", "Busbar at 52 V", "A"),
                      Field("flow_10c_lpm", "Water at a 10 °C rise", "L/min")), rows)  # fmt: skip


def _power_cooling_drawing() -> Drawing:
    """The loop drawing and the tables."""
    current = Table("Current for the whole rack",
                    [Column("Rack", 24, "end"), Column("208 V AC", 26, "end"),
                     Column("415 V AC", 26, "end"), Column("51 V busbar", 32, "end"),
                     Column("54 V busbar", 32, "end")], current_rows(), size=FONT_MM)  # fmt: skip
    flow = Table("Water flow (L/min) by temperature rise",
                 [Column("Heat", 24, "end"), *(Column(f"{r} °C", 24, "end") for r in _RISES_C)],
                 flow_rows(), size=FONT_MM)  # fmt: skip
    air = Table(f"What a {_SHARE_KW} kW rack leaves to the air",
                [Column("Cold plates take", 36, "end"), Column("Left", 22, "end"),
                 Column("Air at 12 °C", 32, "end"), Column("Under 15 kW?", 34, "end")],
                air_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "AC currents are three phase at unity power factor. A busbar's current is at the lowest "
        "voltage of its window, 46 V or 52 V, where it is highest. Halve the temperature rise "
        "and the flow doubles.", current.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([drawing(_loop_drawing()), table(current), how], GAP_MM),
                     column([table(flow), chart(_flow_chart()), table(air)], GAP_MM)]],
                   "Busbar and liquid loop")  # fmt: skip


def busbar_and_liquid_loop() -> ReferenceSheet:
    """A high-power rack's busbar current and coolant flow.

    >>> s = busbar_and_liquid_loop()
    >>> s.slug, s.category
    ('busbar-and-liquid-loop', 'Power')
    """
    alt = ("Drawing of a rack from behind with a busbar down its middle, a cool supply manifold "
           "and a warm return manifold, and a coolant distribution unit between them and the "
           "building's water. Table of current: "
           + "; ".join(f"{r[0]}: {r[1]} at 208 V, {r[2]} at 415 V, {r[3]} on a 51 V busbar, "
                       f"{r[4]} on a 54 V one" for r in current_rows())
           + ". Table and chart of water flow in liters per minute at a rise of "
           + ", ".join(f"{r} °C" for r in _RISES_C) + ": "
           + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in flow_rows())
           + f". Table of what a {_SHARE_KW} kW rack leaves to the air: "
           + "; ".join(f"cold plates take {r[0]}, {r[1]} left, {r[2]}" for r in air_rows())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="busbar-and-liquid-loop",
        title="Busbar and liquid loop: current and coolant for a high-power rack",
        lede=(
            "A 120 kW rack takes over 2,000 A on a 48 V class busbar and some 170 liters of "
            "water a minute. What the cold plates miss still has to leave by air."
        ),
        body=_power_cooling_drawing(),
        alt=alt,
        notes=(
            "Water at 25 °C and air at sea level. A glycol mix carries less heat per liter and "
            "needs more flow. A busbar's rating and a rack's flow limits come from their makers.",
        ),
        sources=(
            "OCP Open Rack V3 Base Specification, section 12.1, data/ocp.toml",
            "Water and air properties and the 15 kW limit of contained room air: data/cooling.toml",
        ),  # fmt: skip
        verify=("the rack maker's busbar rating, flow and share of heat to liquid",),
        formats=("wide", "letter", "a4"),
        data=(racks_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
