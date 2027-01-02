"""Reference sheet: the parts of a cable tray system, named on one telecom room that the library
lays out and draws (``spaces.floor``, ``pathways.components``, ``ifc.model``): what each part is,
where it goes and what it is there for. The room is our own, and so are the notes."""

from dataclasses import replace
from functools import cache
from typing import TYPE_CHECKING, Any, NamedTuple

from ..pathways.components import Component, accessories, components, fitting_kinds
from .data import DataTable, Field
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..ifc.model import Element
    from ..spaces.floor import Layout

AZIMUTH_DEG, ELEVATION_DEG = 32.0, 33.0  # from the southeast, looking down
WIDE_MM, DEEP_MM = 10_600.0, 6500.0  # the room
LOW_MM, HIGH_MM, STEP_MM = 2450.0, 3000.0, 2750.0  # levels of the trays above the floor
ENTRY_MM = 1750.0  # the channel that enters a cabinet's side
_COLORS = {"ladder": "#5d9bd3", "basket": "#d96a0b", "channel": "#8f63b5"}
_FALL, _CABINET, _WALL = "#1d9a6c", "#f2f4f6", "#ffffff"
_NAME, _NOTE, _GAP = 215.0, 165.0, 500.0  # the labels' type and how far they stand off, model mm


class Part(NamedTuple):
    """A named part: what the library calls it, what it is there for, which side of the drawing it
    is named on and the spot its leader ends on, in plan mm with the height above the floor."""

    name: str
    use: str
    kind: str
    side: str
    at_mm: tuple[float, float, float]


@cache
def room() -> "Layout":
    """The room: two rows of cabinets, a ladder that climbs the wall and runs over both, a basket
    between them, and a channel into the side of a cabinet.

    >>> [w.name for w in room().pathways][:3]
    ['Backbone', 'Backbone, narrow', 'Backbone, covered']
    """
    from ..spaces.floor import Floor, Layout, Pathway, rect
    from ..spaces.racks import Rack, rack_type
    from ..units import in_to_mm

    lay = Layout(Floor("Telecom room", rect(0, 0, WIDE_MM, DEEP_MM), ceiling_mm=3700))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for row, count, x, y in (("A", 4, 4700, 900), ("B", 3, 5300, 4900)):
        for n in range(count):
            lay.place(Rack(cabinet, name=f"{row}{n + 1}"), x + 600 * n, y, facing="south")

    def tray(name: str, size: str, points: tuple[tuple[float, float], ...],
             elevation_mm: float, **more: Any) -> None:  # fmt: skip
        width_in = float(size.split("-")[1].split("x")[0])
        lay.pathways.append(Pathway(name, points, in_to_mm(width_in), elevation_mm,
                                    product=f"generic:{size}", **more))  # fmt: skip

    tray("Backbone", "ladder-18x4", ((350, 1435), (7900, 1435)), LOW_MM, foot_mm=0.0,
         fitted=("bend-segments",))  # fmt: skip
    tray("Backbone, narrow", "ladder-12x4", ((7900, 1435), (9800, 1435), (9800, 3000)), LOW_MM)
    tray("Backbone, covered", "ladder-12x4", ((9800, 3000), (9800, 4600)), LOW_MM,
         fitted=("cover-flanged", "blind-end"))  # fmt: skip
    tray("Front row", "ladder-18x4", ((3000, 1435), (3000, 4235), (4200, 5435), (7300, 5435)),
         LOW_MM, fitted=("blind-end",))  # fmt: skip
    tray("Basket", "basket-12x4", ((4300, 3400), (6300, 3400)), HIGH_MM, climb_deg=45,
         fitted=("divider",))  # fmt: skip
    tray("Basket, lower", "basket-12x4", ((6300, 3400), (8900, 3400)), STEP_MM, climb_deg=45)
    tray("Side entry", "channel-4x2-ventilated", ((7100, 5700), (10_200, 5700)), ENTRY_MM,
         fitted=("box-connector",))  # fmt: skip
    return lay


@cache
def parts() -> tuple[Part, ...]:
    """Every part the sheet names, down the left side and then down the right.

    >>> len(parts()), parts()[0].name
    (17, 'Trapeze support')
    """
    kinds = {slug: row["label"] for slug, row in fitting_kinds().items()}
    fitted = {slug: row["label"] for slug, row in accessories().items()}
    hanger = min((c for c in components(room()) if c.kind == "support" and c.pathway == "Backbone"),
                 key=lambda c: c.points[0][0])  # fmt: skip
    x, y = hanger.points[0][:2]
    return (
        Part("Trapeze support", "hangs the tray from above", "support", "left",
             (x, y - 290, 3350)),
        Part(f"{fitted['bend-segments']}s", "turn the riser onto its level", "bend-segments",
             "left", (440, 1664, LOW_MM - 50)),
        Part("Ladder tray", "carries the backbone cables", "ladder", "left",
             (1700, 1664, LOW_MM + 50)),
        Part("Riser", "climbs from the floor below", "riser", "left", (350, 1664, 1500)),
        Part("Riser support", "holds the riser to the wall", "riser-support", "left",
             (40, 1435, 130)),
        Part(f"{kinds['bend']}, 45°", "turns in two easy steps", "bend", "left",
             (2900, 4450, LOW_MM + 50)),
        Part("Waterfall", "lets cables down into a cabinet", "waterfall", "left",
             (5600, 5740, LOW_MM)),
        Part(kinds["tee"], "sends a branch to the front row", "tee", "right",
             (3100, 1206, LOW_MM + 90)),
        Part(fitted["divider"], "keeps two systems apart", "divider", "right",
             (4400, 3400, HIGH_MM + 90)),
        Part(kinds["reducer"], "narrows past the last cabinet", "reducer", "right",
             (7900, 1240, LOW_MM + 90)),
        Part(f"{kinds['bend']}, 90°", "sweeps at the cables' radius", "bend", "right",
             (9560, 1300, LOW_MM + 90)),
        Part(f"{kinds['vertical-inside-bend']}, 45°", "levels out after a step down",
             "vertical-inside-bend", "right", (6440, 3552, STEP_MM + 30)),
        Part("Basket tray", "carries the lighter cables", "basket", "right",
             (8300, 3552, STEP_MM + 90)),
        Part(fitted["cover-flanged"], "keeps dirt and drips out", "cover-flanged", "right",
             (9800, 3800, LOW_MM + 105)),
        Part(fitted["blind-end"], "closes an open end", "blind-end", "right",
             (9800, 4600, LOW_MM + 40)),
        Part("Ventilated channel", "carries a few cables to one cabinet", "channel", "right",
             (9200, 5751, ENTRY_MM + 25)),
        Part(fitted["box-connector"], "joins a tray to a cabinet's side", "box-connector", "right",
             (7110, 5752, ENTRY_MM + 45)),
    )  # fmt: skip


def part_table() -> DataTable:
    """The named parts as data.

    >>> part_table().rows[0]["part"]
    'Trapeze support'
    """
    return DataTable("parts", "The parts of a cable tray system", "part",
                     (Field("part", "Part"), Field("use", "What it is there for"),
                      Field("kind", "Name in the library")),
                     tuple({"id": f"{p.kind}-{n}", "part": p.name, "use": p.use, "kind": p.kind,
                            "source": "ictdesign data: tray_fittings.toml, tray_accessories.toml "
                                      "and pathway_components.toml"}
                           for n, p in enumerate(parts(), 1)))  # fmt: skip


def _color(e: "Element", by_key: dict[str, Component]) -> str:
    c = by_key.get(e.key)
    if e.key.startswith("rack:"):
        return _CABINET  # pale, so the trays in front of the cabinets stand out
    if c is None or c.kind in ("support", "riser-support"):
        return e.style
    return _FALL if c.kind == "waterfall" else _COLORS[c.carrier]


def room_view() -> "Drawing":
    """The room from above its southeast corner, with each part named beside it."""
    from ..draw import Circle, Polyline, Text
    from ..draw.drawing import INK, MUTED
    from ..ifc.model import Element, Geometry, ifc_model
    from ..ifc.view import model_view, projection

    lay = room()
    model = ifc_model(lay, detail="fine")
    model.spaces = []
    by_key = {c.key: c for c in components(lay)}
    shell = {"Floor": (0.0, -DEEP_MM, -60.0, WIDE_MM, DEEP_MM, 60.0),
             "West wall": (-60.0, -DEEP_MM, -60.0, 60.0, DEEP_MM, 3300.0),
             "North wall": (-60.0, 0.0, -60.0, WIDE_MM + 60.0, 60.0, 3300.0)}  # fmt: skip
    model.elements = [replace(e, style=_color(e, by_key)) for e in model.elements] + [
        Element(f"room:{name}", "IfcSlab", "FLOOR", "", name, (0.0, 0.0, 0.0),
                geometry=(Geometry("box", box),), style=_WALL)
        for name, box in shell.items()]  # fmt: skip
    view = model_view(model, azimuth_deg=AZIMUTH_DEG, elevation_deg=ELEVATION_DEG, labels=False)
    spot = projection(AZIMUTH_DEG, ELEVATION_DEG, plan=True)
    d = replace(view, items=list(view.items))
    vx, vy, vw, vh = d.view
    for side, way in (("left", -1), ("right", 1)):
        named = [p for p in parts() if p.side == side]
        edge = vx - _GAP if way < 0 else vx + vw + _GAP
        anchor = "end" if way < 0 else "start"
        for n, p in enumerate(named):
            u, v = spot(p.at_mm)[:2]
            y = vy + vh * (0.06 + 0.94 * (n + 0.3) / len(named))
            near = edge - way * 90
            d.add(Polyline(((near, y), (near - way * 260, y), (u, v)), stroke=INK, width=11,
                           layer="labels"),
                  Circle(u, v, 30, fill=INK, stroke=_WALL, width=8, layer="labels"),
                  Text(edge, y, p.name, _NAME, color=INK, anchor=anchor, layer="labels"),
                  Text(edge, y + 255, p.use, _NOTE, color=MUTED, anchor=anchor,
                       layer="labels"))  # fmt: skip
    d.fit(60.0)
    return d


def cable_tray_parts() -> ReferenceSheet:
    """The parts of a cable tray system, named where they are in a telecom room.

    >>> s = cable_tray_parts()
    >>> s.slug, s.category
    ('cable-tray-parts', 'Pathways and spaces')
    """
    from .blocks import compose, drawing

    title = "The parts of a cable tray system"
    view = room_view()
    return ReferenceSheet(
        slug="cable-tray-parts",
        title=title,
        lede="A backbone climbs the wall, runs over two rows of cabinets and drops into each one. "
             "Blue is ladder, orange is basket, purple is channel. Cables leave where it is green.",
        body=compose([[drawing(view, 380.0 / view.view[2])]], title),
        alt="A telecom room with two rows of cabinets, seen from above one corner. Ladder tray "
            "climbs the wall and runs over both rows, basket tray runs between them, and a small "
            "channel enters the side of a cabinet. Each part is named where it is: "
            + "; ".join(f"{p.name}, {p.use}" for p in parts()) + ".",
        notes=("An example room, drawn to scale: 18 in and 12 in ladder, 12 in basket and 4 in "
               "channel. Makers use other names for some parts.",),
        sources=("ictdesign data: tray_fittings.toml, tray_accessories.toml, "
                 "pathway_components.toml and racks.toml",),
        verify=("NEMA BI 50015 (formerly VE 1) and makers' catalogs for the names of the parts",),
        formats=("wide", "letter", "a4"),
        data=(part_table(),),
        category="Pathways and spaces",
    )  # fmt: skip
