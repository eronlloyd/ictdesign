"""A thumbnail for each area of the API reference: one drawing made by that area's own code,
fitted on white in a frame of the same size, so the reference's front page can show the
areas as a grid.

    python examples/reference/thumbnails.py [out_dir]

Writes ``<area>.svg`` for each area (``pathways.svg``, ``cabling.svg``, …), each with its
credit, notice and license in the file's metadata.
"""

import importlib.util
import inspect
import sys
from pathlib import Path

from ictdesign.cabling.assemblies import assembly_drawing
from ictdesign.cabling.build import parse
from ictdesign.cabling.cables import CableLine
from ictdesign.cabling.catalog import channel
from ictdesign.copper.pinouts import pinout_drawing
from ictdesign.draw import (
    Circle,
    Drawing,
    Rect,
    Style,
    Text,
    Use,
    scale,
    svg_file,
    translate,
)
from ictdesign.draw.graph import Route, topology
from ictdesign.draw.sheets import fold
from ictdesign.geometry.packing import CircleContainer, RectContainer, pack
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.modules import Interface, Module, grid, row, stamped_plan
from ictdesign.network.clos import leaf_spine
from ictdesign.optical import otdr
from ictdesign.optical.otdr.draw import trace_drawing
from ictdesign.parts.plugs import PART_STYLES, plug_face, plug_side
from ictdesign.pathways import conduit
from ictdesign.planning import Requirement, compose
from ictdesign.planning.review import capacity_stack
from ictdesign.power.conductors import conductor
from ictdesign.power.dc import Load, Plant, feed
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice
from ictdesign.schematic.models import from_dc_plant
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect
from ictdesign.spaces.rackbuild import parse as parse_rack
from ictdesign.supports.checks import Load as FrameLoad
from ictdesign.supports.checks import analyze
from ictdesign.supports.frames import Tier, trapeze

WIDTH_MM, HEIGHT_MM, PAD_MM = 160.0, 100.0, 6.0  # every thumbnail, 16:10
INK, BLUE, YELLOW, ORANGE = "#1f2933", "#2f6fb0", "#e3b505", "#d9822b"
EDGE = "#d6d5cf"


def thumbnail(body: Drawing, title: str) -> Drawing:
    """``body`` fitted, centered, on a white ``WIDTH_MM`` × ``HEIGHT_MM`` frame."""
    styles: dict[str, Style] = {}
    d = Drawing(view=(0.0, 0.0, WIDTH_MM, HEIGHT_MM), title=title, desc=body.desc or title,
                styles=styles, stroke=body.stroke, font=body.font)  # fmt: skip
    d.add(Rect(0, 0, WIDTH_MM, HEIGHT_MM, fill="#ffffff", stroke="#ffffff"))
    vx, vy, vw, vh = body.view
    k = min((WIDTH_MM - 2 * PAD_MM) / vw, (HEIGHT_MM - 2 * PAD_MM) / vh)
    ox, oy = (WIDTH_MM - vw * k) / 2, (HEIGHT_MM - vh * k) / 2
    for name, layer in body.layers.items():
        d.layers.setdefault(name, layer)
    d.add(*fold(body, translate(ox, oy) @ scale(k) @ translate(-vx, -vy), styles))
    return d


def _example(path: str):
    """Another example script, imported as a module."""
    file = Path(__file__).resolve().parent.parent / path
    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- one drawing per area -------------------------------------------------------------------


def pathways() -> Drawing:
    """Twelve Category 6A and two outside plant fiber cables packed in a 2 in EMT, with its
    fill against the NEC limit."""
    lines = [CableLine.of("cat6a", 12), CableLine.of("fiber-osp", 2)]
    fill = conduit.calculate("emt", 53, lines)
    r = fill.bore_mm / 2
    radii = tuple((ln.od_mm / 2, i) for i, ln in enumerate(lines) for _ in range(ln.count))
    placed, _ = pack(CircleContainer(r), radii)
    d = Drawing(title="Conduit fill")
    d.add(Circle(0, 0, r + 1.5, fill="#eef1f4", stroke=INK, width=0.6))
    d.add(Circle(0, 0, r, fill="#ffffff", stroke=INK, width=0.3))
    for px, py, pr, i in placed:
        d.add(Circle(px, py, pr, fill=(BLUE, YELLOW)[i], stroke=INK, width=0.2))
    d.add(Text(0, r + 9, f"{fill.trade_size} {fill.conduit_label}: {fill.fill_pct:.1f}% fill",
               4.5, color=INK))  # fmt: skip
    return d.fit(4)


def supports() -> Drawing:
    """A two-tier strut trapeze on its pair of rods, with the load on each anchor."""
    top = 1000
    t = trapeze("T1", (Tier(550, 750), Tier(200, 750)), top)
    r = analyze(t, [FrameLoad(m.name, 60, 75, 825) for m in t.members])
    d = Drawing(view=(-620.0, -130.0, 1240.0, 1110.0), title="Strut trapeze",
                desc="A two-tier strut trapeze on a pair of rods")  # fmt: skip
    d.add(Rect(-560, -40, 1120, 40, fill="#d9dee3", stroke=INK, width=3))
    for h in t.hangers:
        w = 14.0
        d.add(Rect(h.x_mm - w / 2, top - h.top_mm, w, h.length_mm, fill="#8a949e", stroke=INK,
                   width=2))  # fmt: skip
    for m in t.members:
        d.add(Rect(m.start[0], top - m.z_mm, m.length_mm, m.section.height_mm, fill=BLUE,
                   stroke=INK, width=3))  # fmt: skip
        d.add(Rect(-375, top - m.z_mm - 100, 750, 100, fill="none", stroke=ORANGE, width=6))
    for a in r.anchors:
        d.add(Text(a.x_mm, -78, f"{a.load_kg:.0f} kg", size=46, anchor="middle", color=INK))
    return d


def cabling() -> Drawing:
    """An MPO-8 to eight LC breakout, from one line of text."""
    return assembly_drawing(parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m"))


def optical() -> Drawing:
    """An OTDR trace of a 1.2 km link through two panels, its events marked."""
    link = channel(["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B", "lc-adapter",
                    "2LCU-2LCU-OS2-3M-B"], "Building 1 to building 2")  # fmt: skip
    return trace_drawing(otdr.synthetic(link, 1310, 10, seed=1), table=False, summary=False)


def copper() -> Drawing:
    """The RJ45 plug faces and pin tables for T568A and T568B."""
    return pinout_drawing()


def power() -> Drawing:
    """A -48 V DC plant: rectifiers, battery and three fused feeds to their loads."""
    plant = Plant("PL-1", rectifiers=4, rectifier_a=50)
    feeds = [
        feed(plant, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)]),
        feed(plant, "F-14", 40, conductor("6 AWG Cu"), 40, [Load("OLT-2", 1200)]),
        feed(plant, "F-16", 20, conductor("10 AWG Cu"), 15, [Load("Router-1", 400)]),
    ]
    return from_dc_plant(plant, feeds).drawing()


def spaces() -> Drawing:
    """A data hall's floor plan: spaces, cabinet rows, aisles, pathways and grid lines."""
    return floor_plan(_example("floor/data_hall.py").layout(), clearances=False, problems=False)


def modules() -> Drawing:
    """Six copies of one pod stamped on a floor, outlined and labeled, with their interfaces."""
    from ictdesign.spaces.racks import Rack, rack_type

    cab = rack_type("generic-cabinet-42u-600x1070")
    pod = Module("pod", "Pod", (
        *row([Rack(cab, name=f"A{i}") for i in range(1, 6)], (0, 600), facing="north",
             group="A"),
        *row([Rack(cab, name=f"B{i}") for i in range(1, 6)], (0, 2870), facing="south",
             group="B"),
    ), size_mm=(3000, 4540), interfaces=(
        Interface("PWR", "power", (0, 300), power_kw=400),
        Interface("TCS", "liquid", (3000, 2270), power_kw=300),
        Interface("FIBER", "network", (1500, 0), ports=16)))  # fmt: skip
    floor = Layout(Floor("Hall", rect(0, 0, 13000, 9580)))
    copies = grid(pod, 2, 3, start=(500, 250), pitch_mm=(4000, 4540), names="POD-{n}",
                  mirror_rows=True)  # fmt: skip
    return stamped_plan(floor, copies)


def planning() -> Drawing:
    """Each space's IT load and heat against the power and cooling a composed plan provides."""
    need = Requirement("DC-2 study", system="dgx-gb200", gpus=4608, availability="F3",
                       utility_kw=20000, phases=2)  # fmt: skip
    return capacity_stack(compose(need))


def parts() -> Drawing:
    """Connector plugs from the side and from the face, each drawn from its part data in its
    TIA-568 color."""
    d = Drawing(title="Plugs", styles=dict(PART_STYLES))
    plugs = (("lc", "smf-upc", 0), ("sc", "smf-apc", 0), ("mdc", "mmf-om4", 0),
             ("mpo", "mmf-om3", 12), ("8p8c", "copper", 0))  # fmt: skip
    for i, (slug, tone, fibers) in enumerate(plugs):
        y = i * 18
        d.add(Use(plug_side(slug, tone), translate(0, y)))
        d.add(Use(plug_face(slug, fibers, tone=tone), translate(66, y) @ scale(1.5)))
    return d.fit(2)


def network() -> Drawing:
    """A leaf-spine fabric with an east-west route highlighted."""
    g = leaf_spine(2, 4, uplink_gbps=400, downlinks=48, downlink_gbps=100, servers=2)
    path = ["leaf1-srv1", "leaf1", "spine2", "leaf4", "leaf4-srv2"]
    return topology(g, node_style="role", routes=[Route(path, "East-west")])


def security() -> Drawing:
    """A room's walls and door swing, the door tagged, from the security package's door plan."""
    from ictdesign.security.sheets import door_plan
    from ictdesign.spaces.walls import WallOpening, walls

    room = walls(rect(0, 0, 6000, 4500))
    door = WallOpening(4, 915, 2134, hinge="end", swing="in", tag="101")
    return door_plan(room, [door])


def av() -> Drawing:
    """A training room's display, seats and devices, from the A/V package's room plan."""
    from ictdesign.av.devices import Device
    from ictdesign.av.display import Display, Image
    from ictdesign.av.drawings import plan
    from ictdesign.av.rooms import Opening, Room
    from ictdesign.av.seating import arrange

    door = Opening(3, 915, 2135, name="Door", tag="2.110", hinge="end", swing="in")
    room = Room("Training 2.110", rect(0, 0, 9000, 9000), type="training", seats=12,
                openings=(door,), number="2.110")  # fmt: skip
    screen = Display("D1", Image.from_diagonal(diagonal_in=98))
    devices = [Device("CP-1", "control", wall=1, offset_mm=7000),
               Device("FB-1", "floor-box", position=(4500, 4000))]  # fmt: skip
    return plan(room, arrange(room, "classroom", seats=12), [screen], devices=devices)


def draw() -> Drawing:
    """Two revisions of a data hall compared: a cabinet moved, clouded and numbered."""
    return _example("blog/visual_diff.py").relocation().drawing(key=False)


def schematic() -> Drawing:
    """A building's backbone single line, from the schematic examples."""
    return _example("schematic/single_line.py").backbone().drawing()


def geometry() -> Drawing:
    """Cables of three sizes packed in a cable tray's cross section."""
    w, h = 160.0, 90.0
    radii = tuple((r, i) for i, (r, n) in enumerate(((7.5, 6), (4.0, 30), (3.0, 40)))
                  for _ in range(n))  # fmt: skip
    placed, _ = pack(RectContainer(w / 2, -h / 2, h / 2), radii)
    d = Drawing(title="Cables packed in a tray")
    d.add(Rect(-w / 2 - 2, -h / 2 - 2, w + 4, h + 4, fill="#eef1f4", stroke=INK, width=1))
    d.add(Rect(-w / 2, -h / 2, w, h, fill="#ffffff", stroke=INK, width=0.4))
    for px, py, pr, i in placed:
        d.add(Circle(px, py, pr, fill=(YELLOW, BLUE, ORANGE)[i], stroke=INK, width=0.3))
    return d.fit(4)


def ifc() -> Drawing:
    """A telecom room as an IFC model: two cabinets, a runway and a conduit, seen at an
    angle."""
    lay = Layout(Floor("TR 1.01", rect(0, 0, 6000, 4500), ceiling_mm=3200), name="Telecom room")
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
    lay.spaces.append(tr)
    a = parse_rack("rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01-1, patch-panel-24-1u")
    b = parse_rack("rack A02, generic-cabinet-42u-600x1070\nU42 PP-A02-1, patch-panel-24-1u")
    lay.row([a, b], (1500, 1500), facing="south", space=tr)
    lay.pathways += [
        Pathway(
            "Runway A", ((800, 2035), (4500, 2035)), product="generic:runway-12", elevation_mm=2450
        ),  # fmt: skip
        Pathway(
            "Feed",
            ((200, 300), (200, 4200)),
            product="conduit:emt-27",
            elevation_mm=2900,
            service="power",
        ),  # fmt: skip
    ]
    return model_view(ifc_model(lay), labels=False)


AREAS = {
    "pathways": pathways,
    "supports": supports,
    "cabling": cabling,
    "optical": optical,
    "copper": copper,
    "power": power,
    "spaces": spaces,
    "modules": modules,
    "planning": planning,
    "parts": parts,
    "network": network,
    "security": security,
    "av": av,
    "draw": draw,
    "schematic": schematic,
    "geometry": geometry,
    "ifc": ifc,
}


def drawings() -> dict[str, Drawing]:
    """Every area's thumbnail, by file name."""
    return {f"{area}.svg": thumbnail(make(), inspect.getdoc(make).split(".")[0]) for area, make in
            AREAS.items()}  # fmt: skip


def metadata(name: str, d: Drawing) -> dict[str, str]:
    """What each thumbnail's SVG says of itself: its title, the credit and the notice."""
    return {"title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
            "rights": notice(YEAR), "license": LICENSE_URL}  # fmt: skip


def files() -> dict[str, bytes]:
    """Every thumbnail as an SVG file, with its metadata."""
    return {name: svg_file(d, metadata=metadata(name, d)) for name, d in drawings().items()}


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files().items():
        (out / name).write_bytes(data)
        print(out / name)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
