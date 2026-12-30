"""Reference sheet: -48 V DC plants, from ``power.dc``: the voltage window the equipment must
work over, where a battery string's float and end-of-discharge voltages sit in it, and how far
a fused feed of each size reaches before its far end falls out of the window."""

from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..power import dc
from ..power.conductors import conductor
from .blocks import DATA_LAYERS, GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
PLANT = dc.Plant("PL-1", rectifiers=4, rectifier_a=50)
SIZES = ("8 AWG Cu", "6 AWG Cu", "4 AWG Cu", "2 AWG Cu", "1/0 AWG Cu")
_LOADS_W = (600, 1200, 2400)


def reach_m(load_w: float, wire: str, plant: dc.Plant = PLANT) -> float:
    """The longest feed of ``wire`` (out and back) that keeps a ``load_w`` load above the
    window's lowest voltage, from the plant's end-of-discharge voltage.

    >>> round(reach_m(1200, "2 AWG Cu"))
    50
    """
    budget_v = plant.min_v - dc.window(plant.system).min_v
    current_a = load_w / plant.min_v
    return budget_v / (2 * current_a * conductor(wire).ohm_per_km_20c / 1000)


def reach_rows() -> list[tuple[str, ...]]:
    """Each wire size: its reach at each load.

    >>> reach_rows()[3]
    ('2 AWG Cu', '100 m', '50 m', '25 m')
    """
    return [(w, *(f"{reach_m(p, w):.0f} m" for p in _LOADS_W)) for w in SIZES]


def reach_table() -> DataTable:
    """The reaches as data.

    >>> reach_table().rows[0]["reach_1200w_m"]
    12
    """
    rows: tuple[Row, ...] = tuple(
        {"id": conductor(w).slug, "conductor": w,
         **{f"reach_{p}w_m": round(reach_m(p, w)) for p in _LOADS_W},
         "source": f"{conductor(w).source}; {dc.window().source}"}
        for w in SIZES)  # fmt: skip
    return DataTable("reach", "Feed reach from a -48 V plant at end of discharge", "conductor",
                     (Field("conductor", "Conductor"),
                      *(Field(f"reach_{p}w_m", f"Reach at {p} W", "m") for p in _LOADS_W)),
                     rows)  # fmt: skip


def ladder() -> Drawing:
    """The -48 V window as a vertical scale, with the plant's float and end of discharge."""
    w = dc.window()
    lo, hi, scale = 36.0, 62.0, 4.0  # volts at the bottom and top, mm per volt
    x0, bar = 30.0, 16.0
    d = Drawing(view=(0, 0, 150, (hi - lo) * scale + 12), units="mm", stroke=0.25,
                font=FONT_MM, layers=dict(DATA_LAYERS), title="-48 V window")  # fmt: skip

    def y(v: float) -> float:
        return 6 + (hi - v) * scale

    d.add(Rect(x0, y(w.max_v), bar, (w.max_v - w.min_v) * scale, fill="#cfe3c8", stroke=INK,
               width=0.3, layer="data"))  # fmt: skip
    d.add(Rect(x0, y(w.abnormal_max_v), bar, (w.abnormal_max_v - w.max_v) * scale,
               fill="#f4d9a8", stroke=INK, width=0.3, layer="data"))  # fmt: skip
    for tick in range(int(lo), int(hi) + 1, 2):
        d.add(Line(x0 - 2, y(tick), x0, y(tick), stroke=MUTED, width=0.2, layer="labels"))
        d.add(Text(x0 - 3, y(tick), f"{tick}", FONT_MM * 0.8, color=MUTED, anchor="end",
                   layer="labels"))  # fmt: skip
    marks = [(w.abnormal_max_v, "Abnormal top: equipment survives, need not work"),
             (w.max_v, "Window top"), (PLANT.max_v, f"Float, {PLANT.cells} cells × 2.25 V"),
             (w.nominal_v, "Nominal"), (PLANT.min_v, f"End of discharge, {PLANT.cells} × 1.75 V"),
             (w.min_v, "Window bottom: the far end of every feed")]  # fmt: skip
    for v, what in marks:
        d.add(Line(x0, y(v), x0 + bar + 4, y(v), stroke=INK, width=0.3, layer="labels"))
        d.add(Text(x0 + bar + 6, y(v), f"{v:g} V  {what}", FONT_MM * 0.85, color=INK,
                   anchor="start", layer="labels"))  # fmt: skip
    d.add(Text(x0 + bar / 2, y(lo) + 4, "volts (magnitude)", FONT_MM * 0.75, color=MUTED,
               layer="labels"))  # fmt: skip
    return d


def worked() -> str:
    """Two feeds from the plant: one in the window, one out.

    >>> worked()[:40]
    'A 1200 W OLT on 25 m of 2 AWG draws 28.6'
    """
    ok = dc.feed(PLANT, "F-12", 40, conductor("2 AWG Cu"), 25, [dc.Load("OLT-1", 1200)])
    far = dc.feed(PLANT, "F-14", 40, conductor("6 AWG Cu"), 40, [dc.Load("OLT-2", 1200)])
    return (f"A 1200 W OLT on 25 m of 2 AWG draws {ok.current_a:.1f} A at end of discharge, "
            f"drops {ok.drop_v:.2f} V and gets {ok.end_v:.2f} V: in the window. On 40 m of "
            f"6 AWG it gets {far.end_v:.2f} V: out.")  # fmt: skip


def _dc_drawing() -> Drawing:
    """The window ladder beside the reach table and the worked example."""
    reach = Table(f"Feed reach at end of discharge ({PLANT.min_v:g} V)",
                  [Column("Conductor", 30), *(Column(f"{p} W", 20, "end") for p in _LOADS_W)],
                  reach_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Size a feed for the worst case: rectifiers off and the battery at end of discharge. "
        f"From there only {PLANT.min_v - dc.window().min_v:g} V is left before the window's "
        "bottom, so the run out and back must drop less. A percent drop rule is not the test; "
        "the window is. " + worked(), reach.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(ladder()), column([table(reach), how], GAP_MM)]],
                   "-48 V DC plants")  # fmt: skip


def dc_plants() -> ReferenceSheet:
    """The -48 V window and how far a feed reaches.

    >>> s = dc_plants()
    >>> s.slug, s.category
    ('dc-plants', 'Power')
    """
    w = dc.window()
    alt = (f"Vertical scale of the {w.name} window: {w.min_v:g} to {w.max_v:g} V, abnormal up "
           f"to {w.abnormal_max_v:g} V, nominal {w.nominal_v:g} V; a {PLANT.cells}-cell string "
           f"floats at {PLANT.max_v:g} V and ends discharge at {PLANT.min_v:g} V. Table of feed "
           "reach by conductor at "
           + ", ".join(f"{p} W" for p in _LOADS_W) + ": "
           + "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in reach_rows()) + ". "
           + worked())  # fmt: skip
    return ReferenceSheet(
        slug="dc-plants",
        title="-48 V DC plants: the voltage window and feed reach",
        lede=(
            "Telecom equipment runs on -48 V DC from rectifiers and a battery string. Every "
            f"feed must keep its far end inside the {w.min_v:g} to {w.max_v:g} V window, even "
            "with the battery nearly flat."
        ),
        body=_dc_drawing(),
        alt=alt,
        notes=(
            "Cell voltages are planning values for VRLA cells (2.25 V float, 1.75 V end of "
            "discharge): take the battery maker's. Reach uses each conductor's DC resistance "
            "at 20 °C and a current of the load over the end-of-discharge voltage.",
        ),
        sources=tuple(dict.fromkeys([w.source, *(conductor(s).source for s in SIZES)])),
        verify=("ETSI EN 300 132-2 voltage window (#324)",),
        formats=("wide", "letter", "a4"),
        data=(reach_table(),),
        category="Power",
        revision=3,  # r3: IBM Plex and the new logo
    )
