"""Reference sheet: working clearances, from ``spaces.clearances``: the clear space around a rack
(TIA-569 and common data center practice) and NEC 110.26 working space in front of electrical
equipment, drawn in plan to scale with each zone named and dimensioned."""

from ..draw import Drawing, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..spaces import clearances as cl
from .blocks import DATA_LAYERS, GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
RACK_W_MM, RACK_D_MM = 600.0, 1070.0
PANEL_W_MM, _PANEL_D_MM = 508.0, 150.0
SCALE = 1 / 40  # drawing mm per real mm
_VOLTS = (120, 277, 480)
_ZONE_FILL = {"front": "#cfe3c8", "rear": "#f4d9a8", "left": "#d6e2f0", "right": "#d6e2f0"}


def ws_rows() -> list[tuple[str, ...]]:
    """NEC 110.26(A) working space depth by voltage to ground and condition, with its width
    and height.

    >>> ws_rows()[1]
    ('277 V', '900 mm', '1000 mm', '1200 mm', '762 mm', '2000 mm')
    """
    out = []
    for v in _VOLTS:
        c = [cl.working_space(v, condition=n) for n in (1, 2, 3)]
        out.append((f"{v} V", *(f"{x.front_mm:g} mm" for x in c), f"{c[0].width_mm:g} mm",
                    f"{c[0].height_mm:g} mm"))  # fmt: skip
    return out


def preset_rows() -> list[tuple[str, ...]]:
    """Each rack clearance preset: front, rear, left and right.

    >>> preset_rows()[0][1:3]
    ('900 mm', '600 mm')
    """
    return [(c.name, *(f"{c.side(s):g} mm" for s in cl.SIDES)) for c in cl.clearances().values()]


def preset_table() -> DataTable:
    """The presets as data.

    >>> preset_table().rows[2]["front_mm"]
    1200.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": c.slug, "name": c.name, **{f"{s}_mm": c.side(s) for s in cl.SIDES},
         "source": c.source} for c in cl.clearances().values())  # fmt: skip
    return DataTable("clearances", "Rack clearance presets", "name",
                     (Field("name", "Preset"),
                      *(Field(f"{s}_mm", s.capitalize(), "mm") for s in cl.SIDES)),
                     rows)  # fmt: skip


def plan(name: str, w_mm: float, d_mm: float, c: cl.Clearance, label: str) -> Drawing:
    """A footprint ``w_mm`` × ``d_mm`` in plan with its clearance zones, each named and sized,
    to one scale."""
    zs = cl.zones(w_mm, d_mm, c)
    xs = [0.0, w_mm, *(z.x for z in zs), *(z.x + z.w for z in zs)]
    ys = [0.0, d_mm, *(z.y for z in zs), *(z.y + z.h for z in zs)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    k = SCALE
    pad = 26.0
    d = Drawing(view=(x0 * k - pad, y0 * k - 10, (x1 - x0) * k + 2 * pad, (y1 - y0) * k + 26),
                units="mm", stroke=0.25, font=FONT_MM, layers=dict(DATA_LAYERS),
                title=name)  # fmt: skip
    for z in zs:
        d.add(Rect(z.x * k, z.y * k, z.w * k, z.h * k, fill=_ZONE_FILL[z.side], stroke=MUTED,
                   width=0.2, dash=True, layer="data"))  # fmt: skip
        depth = z.h if z.side in ("front", "rear") else z.w
        tx, ty = (z.x + z.w / 2) * k, (z.y + z.h / 2) * k
        d.add(Text(tx, ty - 2, z.side, FONT_MM * 0.8, color=INK, layer="labels"))
        d.add(Text(tx, ty + 2.2, f"{depth:g} mm", FONT_MM * 0.8, color=INK, layer="labels"))
    d.add(Rect(0, 0, w_mm * k, d_mm * k, fill="#8a8a8a", stroke=INK, width=0.4, layer="data"))
    d.add(Text((x0 + x1) / 2 * k, y1 * k + 7, name, FONT_MM, color=INK, layer="labels"))
    d.add(Text((x0 + x1) / 2 * k, y1 * k + 12, label, FONT_MM * 0.8, color=MUTED,
               layer="labels"))  # fmt: skip
    return d


def clearances_drawing() -> Drawing:
    """Three plans over the two tables."""
    plans = [
        plan("Rack, TIA-569 equipment room", RACK_W_MM, RACK_D_MM,
             cl.clearance("tia-569-rack-access"), "rack 600 × 1070 mm"),
        plan("Rack in a 1.2 m cold aisle", RACK_W_MM, RACK_D_MM,
             cl.clearance("generic-cold-aisle"), "rack 600 × 1070 mm"),
        plan("Panel, 277 V, NEC condition 2", PANEL_W_MM, _PANEL_D_MM,
             cl.working_space(277, condition=2), "panel 508 mm wide"),
    ]  # fmt: skip
    ws = Table("NEC 110.26(A) working space",
               [Column("To ground", 22), Column("Cond. 1", 22, "end"),
                Column("Cond. 2", 22, "end"), Column("Cond. 3", 22, "end"),
                Column("Width", 20, "end"), Column("Height", 22, "end")], ws_rows(),
               size=FONT_MM)  # fmt: skip
    presets = Table("Rack clearances", [Column("Preset", 80), Column("Front", 20, "end"),
                                        Column("Rear", 20, "end"), Column("Left", 18, "end"),
                                        Column("Right", 18, "end")], preset_rows(),
                    size=FONT_MM)  # fmt: skip
    ws_min = cl.working_space(_VOLTS[0])
    how = paragraph(
        "Plans are to scale, front at the top. NEC conditions: 1, live parts on one side only "
        "or none opposite; 2, grounded surfaces such as a concrete wall opposite; 3, live "
        "parts on both sides. The working space is at least "
        f"{ws_min.width_mm:g} mm wide, or the equipment's width, and {ws_min.height_mm:g} mm "
        "high. A data center row's aisles usually set its clearances: check the equipment's "
        "own service space too.",
        ws.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(p, 1.15) for p in plans], [table(presets), column([table(ws), how],
                                                                              GAP_MM)]],
                   "Working clearances")  # fmt: skip


def working_clearances() -> ReferenceSheet:
    """Rack clearances and NEC working space, in plan.

    >>> s = working_clearances()
    >>> s.slug, s.category
    ('working-clearances', 'Pathways and spaces')
    """
    alt = ("Plans to one scale of a 600 by 1070 mm rack with TIA-569 rack access clearances, "
           "the same "
           "rack in a 1.2 m cold aisle, and a panel with NEC condition 2 working space at "
           "277 V. Table of rack clearance presets: "
           + "; ".join(f"{r[0]} front {r[1]}, rear {r[2]}, left {r[3]}, right {r[4]}"
                       for r in preset_rows())
           + ". Table of NEC 110.26(A) working space depth by voltage to ground: "
           + "; ".join(f"{r[0]}: condition 1 {r[1]}, 2 {r[2]}, 3 {r[3]}, width {r[4]}, "
                       f"height {r[5]}" for r in ws_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="working-clearances",
        title="Working clearances: around racks and in front of electrical equipment",
        lede=(
            "Leave 0.9 m in front of a rack and 0.6 m behind it at the least, and NEC working "
            "space in front of a panel, which deepens with the voltage and with what faces it."
        ),
        body=clearances_drawing(),
        alt=alt,
        notes=(
            "The rack presets marked generic are planning layouts, not code: replace them "
            "with the design's own.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(c.source for c in cl.clearances().values()),
                    *(cl.working_space(v).source for v in _VOLTS),
                ]
            )
        ),  # fmt: skip
        verify=("ANSI/TIA-569-E clearances and NFPA 70 110.26(A)",),
        formats=("wide", "letter", "a4"),
        data=(preset_table(),),
        category="Pathways and spaces",
        revision=3,  # r3: IBM Plex and the new logo
    )
