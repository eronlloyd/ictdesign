"""The figures that explain an idea in the cable pathways guide: the four trays side by side, and a
gallery of every fitting the library draws, for each kind of tray and for fiber raceway.

    python examples/guides/cable_tray.py [folder]

Everything else in the guide is drawn by the code on its pages.
"""

import math
import sys
from pathlib import Path

from ictdesign.draw import Circle, Drawing, Group, Polyline, Style, Text, svg_file, translate
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.pathways.components import accessories, components, fitting_kinds
from ictdesign.refsheets.blocks import Block, compose, drawing
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.units import in_to_mm

VIEW = {"azimuth_deg": 30.0, "elevation_deg": 35.0}
TRAYS = (("ladder", "Ladder"), ("basket", "Basket"), ("ventilated", "Ventilated trough"),
         ("solid", "Solid"))  # fmt: skip


def four_trays() -> Drawing:
    """A length of each tray, 12 in wide and 4 in deep, with its name."""
    room = Layout(Floor("Trays", rect(0, 0, 2600, 4200), ceiling_mm=3200))
    for n, (carrier, _) in enumerate(TRAYS):
        y = 500 + 750 * n
        ends = (300, y), (2100, y)
        room.pathways.append(Pathway(carrier, ends, width_mm=304.8, depth_mm=101.6,
                                     carrier=carrier, elevation_mm=2600))  # fmt: skip
    model = ifc_model(room, detail="fine")
    model.spaces = []
    model.elements = [e for e in model.elements if e.style != "support"]
    d = model_view(model, labels=False, title="Four trays", **VIEW)
    place = projection(VIEW["azimuth_deg"], VIEW["elevation_deg"])
    for n, (_, name) in enumerate(TRAYS):
        x, y, _ = place((2180.0, -(500.0 + 750 * n), 2640.0))
        d.add(Text(x, y, name, 90, anchor="start"))
    return d.fit(60)


Move = tuple[str, tuple[tuple, ...]]  # a label and its pathways: points, elevation, width, slope
MOVES: tuple[Move, ...] = (
    *((f"Bend {a}°", ((((-900, 0), (0, 0), (900 * math.cos(math.radians(a)),
                                          900 * math.sin(math.radians(a)))), 0, 12, None),))
      for a in (30, 45, 60, 90)),
    ("Tee", ((((-900, 0), (900, 0)), 0, 12, None), (((0, 0), (0, 900)), 0, 12, None))),
    ("Cross", ((((-900, 0), (900, 0)), 0, 12, None), (((0, -900), (0, 900)), 0, 12, None))),
    ("Splice", ((((-900, 0), (0, 0)), 0, 12, None), (((0, 0), (900, 0)), 0, 12, None))),
    ("Reducer", ((((-900, 0), (0, 0)), 0, 24, None), (((0, 0), (900, 0)), 0, 12, None))),
    *((f"Offset up at {a}°", ((((-1100, 0), (0, 0)), 0, 12, a), (((0, 0), (1100, 0)), up, 12, a)))
      for a, up in ((30, 400), (45, 500), (60, 600))),
    ("Up and over with 90s", ((((-1100, 0), (0, 0)), 0, 12, 90),
                              (((0, 0), (1100, 0)), 1100, 12, 90))),
    ("Vertical tee", ((((-1100, 0), (1100, 0)), 0, 12, None), (((0, 0), (0, 1100)), 1100, 12, 90))),
    ("Waterfall", ((((-900, 0), (900, 0)), 0, 12, None),)),
)  # fmt: skip
CELL_MM, SCALE = (62.0, 42.0), 0.03  # each fitting's place on the sheet, and its scale there


def fitting(carrier: str, move: Move) -> tuple[Layout, Drawing]:
    """One fitting between short lengths of tray: its layout and its picture."""
    label, ways = move
    room = Layout(Floor(label, rect(0, 0, 4000, 4000), ceiling_mm=4500))
    for i, (points, up, width_in, climb) in enumerate(ways):
        room.pathways.append(Pathway(
            f"{label} {i + 1}", tuple((2000 + x, 2000 + y) for x, y in points),
            width_mm=in_to_mm(width_in), depth_mm=in_to_mm(4), climb_deg=climb,
            product=f"generic:{carrier}-{width_in}x4", elevation_mm=2500 + up,
            section_mm=6000))  # fmt: skip
    if label == "Waterfall":  # it hangs over the front of a cabinet
        room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 1700, 2120)
    model = ifc_model(room, detail="fine")
    model.spaces = []
    model.elements = [
        e
        for e in model.elements
        if e.style != "support" and e.ifc_class not in ("IfcFurniture", "IfcElementAssembly")
    ]
    return room, model_view(model, labels=False, **VIEW).fit(20)


def gallery(carrier: str) -> Drawing:
    """Every fitting of one kind of tray, each with its name, four to a row."""
    drawn, blocks = set(), []
    for move in MOVES:
        room, d = fitting(carrier, move)
        drawn |= {c.kind for c in components(room)}
        blocks.append(_cell(move[0], d))
    missing = [k for k, row in fitting_kinds().items()
               if carrier in row["carriers"] and k not in drawn]  # fmt: skip
    if missing:
        raise ValueError(f"The gallery of {carrier} tray lacks {', '.join(missing)}.")
    rows = [blocks[i : i + 4] for i in range(0, len(blocks), 4)]
    return compose(rows, f"Every {carrier} tray fitting", gap=2.0).fit(3)


Run = tuple[
    tuple[tuple[float, float], ...], float, str, tuple[str, ...]
]  # points, up, size, fitted
LINE = ((-700, 0), (700, 0))
DUCTS: tuple[tuple[str, tuple[Run, ...]], ...] = (
    ("Straight section, open", ((LINE, 0, "12x4", ()),)),
    ("Cover", ((LINE, 0, "12x4", ("cover",)),)),
    ("Divider", ((LINE, 0, "12x4", ("divider",)),)),
    ("Junction", ((((-700, 0), (0, 0)), 0, "12x4", ()), (((0, 0), (700, 0)), 0, "12x4", ()))),
    ("Elbow, 45°", ((((-700, 0), (0, 0), (500, 500)), 0, "12x4", ()),)),
    ("Elbow, 90°", ((((-700, 0), (0, 0), (0, 700)), 0, "12x4", ()),)),
    ("Up and down elbows", ((((-800, 0), (0, 0)), 0, "6x4", ()),
                            (((0, 0), (800, 0)), 700, "6x4", ()))),
    ("Tee", ((LINE, 0, "12x4", ()), (((0, 0), (0, 700)), 0, "12x4", ()))),
    ("Tee, 6 x 4 in branch", ((LINE, 0, "12x4", ()), (((0, 0), (0, 700)), 0, "6x4", ()))),
    ("Cut-in tee", ((LINE, 0, "12x4", ()), (((0, 0), (0, 700)), 0, "4x4", ("cut-in-tee",)))),
    ("Cross", ((LINE, 0, "12x4", ()), (((0, -700), (0, 700)), 0, "12x4", ()))),
    ("Cross, 6 x 4 in branches", ((LINE, 0, "12x4", ()), (((0, -700), (0, 700)), 0, "6x4", ()))),
    ("Adapter", ((((-700, 0), (0, 0)), 0, "12x4", ()), (((0, 0), (700, 0)), 0, "6x4", ()))),
    ("Left or right adapter", ((((-700, 0), (0, 0)), 0, "12x4", ()),
                               (((0, 76.2), (700, 76.2)), 0, "6x4", ()))),
    ("Dual adapter", ((((-700, 0), (0, 0)), 0, "12x4", ()),
                      (((0, 76.2), (700, 76.2)), 0, "6x4", ()),
                      (((0, -76.2), (700, -76.2)), 0, "6x4", ()))),
    ("Trumpet flare", ((LINE, 0, "12x4", ("trumpet-flare",)),)),
    ("Down elbow at an end", ((LINE, 0, "12x4", ("end-elbow",)),)),
    ("End cap", ((LINE, 0, "12x4", ("blind-end",)),)),
    ("Side exit, 2 in", ((LINE, 0, "12x4", ("side-exit-2",)),)),
    ("Side exit, 2 in, low profile", ((LINE, 0, "12x4", ("side-exit-2-low",)),)),
    ("Side exit, 4 in", ((LINE, 0, "12x4", ("side-exit-4",)),)),
    ("Side exit, 12 in", ((LINE, 0, "12x4", ("side-exit-12",)),)),
    ("Downspout", ((LINE, 0, "12x4", ("downspout",)),)),
    ("Side downspout, 12 in", ((LINE, 0, "12x4", ("side-downspout-12",)),)),
    ("Side downspout, 24 in", ((LINE, 0, "12x4", ("side-downspout-24",)),)),
    ("Island tee", ((LINE, 0, "12x4", ("island-tee",)),)),
)  # fmt: skip


def duct(label: str, runs: tuple[Run, ...]) -> Drawing:
    """One piece of fiber raceway between short lengths of it."""
    room = Layout(Floor(label, rect(0, 0, 4000, 4000), ceiling_mm=4500))
    for i, (points, up, size, fitted) in enumerate(runs):
        room.pathways.append(Pathway(
            f"{label} {i + 1}", tuple((2000 + x, 2000 + y) for x, y in points),
            width_mm=in_to_mm(int(size.partition("x")[0])), product=f"generic:raceway-{size}",
            elevation_mm=2500 + up, section_mm=6000, fitted=fitted))  # fmt: skip
    if "exit" in label or "spout" in label or label == "Island tee":  # over a cabinet
        room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 1700, 1900)
    model = ifc_model(room, detail="fine")
    model.spaces = []
    model.elements = [
        e
        for e in model.elements
        if e.style != "support" and e.ifc_class not in ("IfcFurniture", "IfcElementAssembly")
    ]
    return model_view(model, labels=False, **VIEW).fit(20)


def raceway_gallery() -> Drawing:
    """Every piece of fiber raceway the library draws, each with its name, four to a row."""
    drawn = {name for _, runs in DUCTS for run in runs for name in run[3]}
    missing = [k for k, row in accessories().items()
               if "raceway" in row["carriers"] and k not in drawn]  # fmt: skip
    if missing:
        raise ValueError(f"The gallery of fiber raceway lacks {', '.join(missing)}.")
    blocks = [_cell(label, duct(label, runs)) for label, runs in DUCTS]
    rows = [blocks[i : i + 4] for i in range(0, len(blocks), 4)]
    return compose(rows, "Every fiber raceway fitting", gap=2.0).fit(3)


def _cell(label: str, d: Drawing) -> Block:
    """A picture in the middle of its place, with its name under it."""
    wide, high = CELL_MM
    scale = min(SCALE, (wide - 4) / d.view[2], (high - 9) / d.view[3])
    picture = drawing(d, scale)

    def parts(x: float, y: float) -> list:
        return [*picture.draw(x + (wide - picture.width) / 2, y + (high - 7 - picture.height) / 2),
                Text(x + wide / 2, y + high - 2, label, 4.2, anchor="middle")]  # fmt: skip

    return Block(wide, high, parts, picture.layers, picture.styles)


WAS, METAL, FORCE = "#8a9099", "#2f3640", "#c2410c"
PANEL_MM = (90.0, 62.0)


def tray_failures() -> Drawing:
    """The four ways a tray gives way, each beside the shape it had."""
    d = Drawing(title="How a tray gives way")
    d.styles["was"] = Style(stroke=WAS, width=0.4, linetype="dashed")
    panels = (_spread, _buckled, _sagging_bottom, _sagging_run)
    for n, panel in enumerate(panels):
        x, y = (n % 2) * PANEL_MM[0], (n // 2) * PANEL_MM[1]
        d.add(*(_moved(item, x, y) for item in panel()))
    return d.fit(4)


def _moved(item, x: float, y: float) -> Group:
    return Group((item,), translate(x, y))


def _cables(*places: tuple[float, float], r: float = 3.0) -> list:
    return [Circle(x, y, r, fill="#cbd5e1", stroke=METAL, width=0.25) for x, y in places]


def _push(x0: float, y0: float, x1: float, y1: float) -> list:
    """An arrow for a force."""
    size = math.dist((x0, y0), (x1, y1))
    ux, uy = (x1 - x0) / size, (y1 - y0) / size
    head = [(x1 - ux * 3 - uy * s, y1 - uy * 3 + ux * s) for s in (1.4, -1.4)]
    return [Polyline(((x0, y0), (x1, y1)), stroke=FORCE, width=0.7),
            Polyline((head[0], (x1, y1), head[1]), stroke=FORCE, width=0.7)]  # fmt: skip


def _named(name: str, view: str) -> list:
    return [Text(40, 48, name, 4.2, anchor="middle"),
            Text(40, 53.5, view, 3.2, anchor="middle", color="#52514e")]  # fmt: skip


def _spread() -> list:
    heap = [(18 + 6.3 * i, 35.5) for i in range(8)] + [(21 + 6.3 * i, 30) for i in range(7)]
    heap += [(18 + 6.3 * i, 24.5) for i in range(8)] + [(24.5 + 6.3 * i, 19) for i in range(6)]
    return [Polyline(((14, 14), (14, 39), (66, 39), (66, 14)), style="was"),
            *_cables(*heap),
            Polyline(((7, 15), (14, 39), (66, 39), (73, 15)), stroke=METAL, width=1.2),
            *_push(12, 26, 3, 24), *_push(68, 26, 77, 24),
            *_named("The sides spread", "Across the tray")]  # fmt: skip


def _buckled() -> list:
    bow = tuple((80 * i / 40, 14 - 9 * math.sin(math.pi * i / 40) ** 2) for i in range(41))
    rungs = [Polyline(((x, 14), (x, 36)), stroke=WAS, width=0.8) for x in range(10, 80, 10)]
    held = [Polyline(((x, 8), (x, 42)), stroke=METAL, width=2.2) for x in (0, 80)]
    return [*rungs, *held, Polyline(((0, 14), (80, 14)), style="was"),
            Polyline(bow, stroke=METAL, width=1.2),
            Polyline(((0, 36), (80, 36)), stroke=METAL, width=1.2),
            *_push(-10, 14, -1.5, 14), *_push(90, 14, 81.5, 14),
            *_named("A rail buckles sideways", "From above, between two supports")]  # fmt: skip


def _sagging_bottom() -> list:
    floor = tuple((14 + 52 * i / 20, 33 + 9 * math.sin(math.pi * i / 20)) for i in range(21))
    return [Polyline(((14, 12), (14, 33), (66, 33), (66, 12)), style="was"),
            *_cables((29, 31.4), (40, 33.2), (51, 31.4), r=6.2),
            Polyline(((18, 12), *floor, (62, 12)), stroke=METAL, width=1.2),
            *_push(8, 13, 16.5, 13), *_push(72, 13, 63.5, 13), *_push(40, 14, 40, 24),
            *_named("The bottom sags", "Across the tray")]  # fmt: skip


def _sagging_run() -> list:
    def line(y: float) -> tuple:
        return tuple((80 * i / 40, y + 9 * math.sin(math.pi * i / 40)) for i in range(41))

    posts = [Polyline(((x - 4, 31.5), (x + 4, 31.5)), stroke=METAL, width=3) for x in (0, 80)]
    return [Polyline(((0, 20), (80, 20)), style="was"), Polyline(((0, 29), (80, 29)), style="was"),
            Polyline(line(20), stroke=METAL, width=1.2),
            Polyline(line(29), stroke=METAL, width=1.2), *posts,
            *(p for x in (20, 40, 60) for p in _push(x, 8, x, 18)),
            *_named("The run sags", "From the side, between two supports")]  # fmt: skip


def drawings() -> dict[str, Drawing]:
    """Every figure, by its file's name."""
    return (
        {"four-trays.svg": four_trays(), "tray-failures.svg": tray_failures()}
        | {f"fittings-{carrier}.svg": gallery(carrier) for carrier in ("ladder", "basket", "solid")}
        | {"fittings-raceway.svg": raceway_gallery()}
    )


def files() -> dict[str, bytes]:
    """The figures as SVG files, with their metadata."""
    return {name: svg_file(d, metadata={
        "title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
        "rights": notice(YEAR), "license": LICENSE_URL,
    }) for name, d in drawings().items()}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files().items():
        (out / name).write_bytes(data)
        print(f"Wrote {out / name}")
