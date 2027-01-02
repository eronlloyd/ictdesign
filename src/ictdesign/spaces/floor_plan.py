"""The floor plan drawing: ``floor_plan`` and its styles, labels, symbols and coordination
marks. The names are re-exported from ``spaces.floor``.
"""

from collections.abc import Iterable, Sequence
from itertools import combinations, pairwise
from math import cos, dist, hypot, radians, sin
from typing import TYPE_CHECKING

from ..draw import (
    INK,
    MUTED,
    Arc,
    Circle,
    Dim,
    Drawing,
    Group,
    Layer,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    fit_size,
    standard_layers,
    text_width,
)
from ..draw._clear import Texts, clear_tags
from ..draw.drawing import shape_bounds
from ..draw.parts import bundle
from ..draw.transform import IDENTITY
from ..errors import ICTDesignError
from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    box_inside,
    boxes_overlap,
    clip_to_box,
    grow_box,
    line_spans,
)
from ..precision import fmt
from .building_joints import JOINT_COLOR
from .door_swings import leaves
from .floor import FACINGS, SPACE_KINDS, Keepout, Layout, LayoutError, PlacedRack, Space
from .floor_capacity import Candidate

if TYPE_CHECKING:
    from ..pathways.firestop import RatedBarrier
    from .backbone import Riser
    from .containment import Closure
    from .floor import Pathway

_BY_ROOM_MM = 1000.0  # how far past a room of a building its walls and ducts are drawn

_PLAN_STYLES = {
    "floor": Style(layer="spaces", fill="#ffffff", stroke=INK, width=60.0),
    "keepout": Style(layer="spaces/keepouts", fill="#c3c2b7", stroke="#52514e", width=8.0),
    "keepout-label": Style(layer="spaces/keepouts/labels", color="#52514e"),
    "keepout-working-space": Style(
        layer="spaces/keepouts",
        fill="#f08c00",
        opacity=0.18,
        stroke="#d9480f",
        width=10.0,
        dash=True,
    ),
    "keepout-equipment": Style(
        layer="spaces/keepouts", fill="#d6e4ea", stroke="#52514e", width=8.0
    ),
    "keepout-door": Style(layer="spaces/keepouts", fill="#ffffff"),
    "door-jamb": Style(layer="spaces/keepouts", stroke=INK, width=40.0),
    "door-line": Style(layer="spaces/keepouts", stroke="#1c5aa3", width=20.0, dash=True),
    "door-swing-leaf": Style(layer="spaces/doors", stroke=INK, width=45.0),
    "door-swing": Style(layer="spaces/doors", stroke=INK, width=12.0),
    "door-mark": Style(layer="spaces/keepouts", fill="#1c5aa3"),
    "door-tag": Style(layer="spaces/keepouts", fill="#ffffff", stroke="#1c5aa3", width=10.0),
    "door-label": Style(layer="spaces/keepouts/labels", color="#1c5aa3"),
    "tile": Style(layer="grid", stroke="#e3e3df", width=4.0),
    "tile-label": Style(layer="grid/labels", color=MUTED),
    "column-grid": Style(layer="grid", stroke="#9b9a93", width=6.0, dash=True),
    "column-bubble": Style(layer="grid", fill="#ffffff", stroke="#52514e", width=6.0),
    "space-label": Style(layer="spaces/labels", color="#3d3c39"),
    "clearance": Style(
        layer="spaces/clearances",
        fill="#e34948",
        opacity=0.12,
        stroke="#b42318",
        width=6.0,
        dash=True,
    ),
    "cold-aisle-label": Style(layer="spaces/labels", color="#1c5aa3"),
    "hot-aisle-label": Style(layer="spaces/labels", color="#b42318"),
    "row-label": Style(layer="equipment/labels", color=INK),
    "rack": Style(layer="equipment", fill="#898781", stroke=INK, width=10.0),
    "rack-front": Style(layer="equipment", stroke=INK, width=30.0),
    "rack-label": Style(layer="equipment/labels", color="#ffffff"),
    "problem": Style(layer="checks", stroke="#b42318", width=40.0),
    "candidate": Style(
        layer="spaces/candidates", fill="#eef7ee", stroke="#1baf7a", width=8.0, dash=True
    ),
    "candidate-label": Style(layer="spaces/candidates/labels", color="#127a55"),
    "candidate-front": Style(layer="spaces/candidates", stroke="#127a55", width=30.0),
    "overhead": Style(layer="pathways", stroke="#c27c00", width=14.0, dash=True),
    "underfloor": Style(
        layer="underfloor", fill="#f1ecfb", stroke="#6250d6", width=10.0, dash=True
    ),
    "pathway-label": Style(layer="pathways/labels", color="#7a4e00"),
    "pathway-tag": Style(layer="pathways/labels", fill="#fffaf0", stroke="#c27c00", width=6.0),
    "title": Style(layer="notes", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "perforated": Style(layer="grid/perforated", fill="#d4e8fb", stroke="#2a78d6", width=6.0),
    "perforation": Style(layer="grid/perforated", fill="#2a78d6"),
    "power": Style(
        layer="power", fill="#e34948", opacity=0.10, stroke="#a61e4d", width=14.0, dash=True
    ),
    "keepout-overhead": Style(
        layer="spaces/keepouts",
        fill="#868e96",
        opacity=0.12,
        stroke="#495057",
        width=8.0,
        dash=True,
    ),  # fmt: skip
    "containment": Style(
        layer="equipment/containment", fill="#2a78d6", opacity=0.06, stroke="#1c5aa3", width=24.0
    ),
    "containment-hot": Style(
        layer="equipment/containment", fill="#e34948", opacity=0.06, stroke="#b42318", width=24.0
    ),
    "section-line": Style(layer="notes", stroke=INK, width=24.0, dash=True),
    "section-bubble": Style(layer="notes", fill="#ffffff", stroke=INK, width=14.0),
    "section-arrow": Style(layer="notes", fill=INK),
    "containment-door": Style(
        layer="equipment/containment", fill="#ffffff", stroke="#1c5aa3", width=12.0
    ),
    "containment-leaf": Style(layer="equipment/containment", stroke="#1c5aa3", width=40.0),
    "containment-swing": Style(layer="equipment/containment", stroke="#1c5aa3", width=8.0),
    "containment-blank": Style(layer="equipment/containment", stroke="#7a4a00", width=60.0),
    "zone-label": Style(layer="spaces/zones/labels", color="#3d3c39"),
    "drop": Style(layer="pathways", fill="#ffffff", stroke="#c27c00", width=12.0),
    "outlet": Style(layer="cabling/outlets", fill="#ffffff", stroke=INK, width=14.0),
    "outlet-box": Style(layer="cabling/outlets", stroke=INK, width=10.0),
    "outlet-label": Style(layer="cabling/outlets/labels", color=INK),
    "outlet-problem": Style(layer="cabling/outlets", stroke="#d03b3b", width=24.0),
    "device": Style(layer="cabling/devices", fill="#ffffff", stroke="#5b3c88", width=14.0),
    "device-ap": Style(layer="cabling/devices", fill="#efe7fa", stroke="#5b3c88", width=18.0),
    "device-label": Style(layer="cabling/devices/labels", color="#5b3c88"),
    "device-tether": Style(layer="cabling/devices", stroke="#5b3c88", width=10.0, dash=True),
    "pathway-item": Style(
        layer="pathways/horizontal", fill="#ffffff", stroke="#c27c00", width=14.0
    ),
    "pathway-item-dot": Style(layer="pathways/horizontal", fill="#c27c00"),
    "pathway-item-label": Style(layer="pathways/horizontal/labels", color="#8a5800"),
    "barrier": Style(
        layer="spaces/fire-rated", stroke="#b42318", width=70.0, dash=True, opacity=0.75
    ),
    "barrier-floor": Style(layer="spaces/fire-rated", stroke="#b42318", width=30.0, dash=True),
    "barrier-label": Style(layer="spaces/fire-rated/labels", color="#b42318"),
    "firestop": Style(layer="pathways/firestop", fill="#fde3df", stroke="#b42318", width=14.0),
    "busbar": Style(layer="power/bonding", fill="#2f9e44", stroke="#1b6e2e", width=10.0),
    "bond": Style(layer="power/bonding", stroke="#2f9e44", width=22.0, dash=True),
    "bond-label": Style(layer="power/bonding/labels", color="#1b6e2e"),
    "entrance": Style(layer="pathways/entrance", stroke="#1c5aa3", width=60.0, opacity=0.8),
    "entrance-spare": Style(
        layer="pathways/entrance", stroke="#1c5aa3", width=60.0, dash=True, opacity=0.5
    ),
    "entrance-item": Style(layer="pathways/entrance", fill="#ffffff", stroke="#1c5aa3", width=16.0),
    "entrance-label": Style(layer="pathways/entrance/labels", color="#1c5aa3"),
    "enclosure": Style(layer="cabling/enclosures", fill="#e6f4f1", stroke="#0b7a6b", width=16.0),
    "enclosure-label": Style(layer="cabling/enclosures/labels", color="#0b7a6b"),
    "sizing-problem": Style(layer="checks", stroke="#d03b3b", width=50.0, dash=True),
    "sizing-label": Style(layer="checks/labels", color="#d03b3b"),
    "riser": Style(layer="pathways/risers", fill="#fff4e0", stroke="#8a5800", width=20.0),
    "riser-label": Style(layer="pathways/risers/labels", color="#8a5800"),
    "raceway": Style(layer="pathways/horizontal", stroke="#c27c00", width=60.0, opacity=0.6),
    "link": Style(layer="cabling/links", stroke="#2a78d6", width=18.0, opacity=0.7),
    "route-label": Style(layer="cabling/labels", color=INK),
    "hierarchy": Style(layer="cabling/hierarchy", stroke="#3d3c39", width=30.0),
    "hierarchy-label": Style(layer="cabling/hierarchy/labels", color="#3d3c39"),
    "north": Style(layer="notes", fill=INK),
    "scale-dark": Style(layer="notes", fill=INK),
    "scale-light": Style(layer="notes", fill="#ffffff", stroke=INK, width=6.0),
}


ROUTE_COLORS = ("#d6338a", "#0b7285", "#e8590c", "#5f3dc4", "#2b8a3e", "#1864ab")

_STATUS_COLORS = {
    "planned": "#a5c8f0",
    "reserved": "#eda100",
    "available": "#c3c2b7",
    "active": "#1baf7a",
    "deprecated": "#e34948",
}


_PLAIN = "#ffffff"
_TENANT_COLORS = ("#cfe3f7", "#fbe3a6", "#d5ecd4", "#f7d3dc", "#dfd6f3", "#fbd9bd", "#c9e9e6",
                  "#e5e1cf", "#e9c9b8", "#b9d3c0", "#e6b8d2", "#b8c6e0")  # fmt: skip
"""Tints for tenants, in turn; the labels tell apart two that share one."""


def _zone_label(kind: str) -> str:
    from .hall import ZONE_KINDS

    return ZONE_KINDS[kind].label


def _containment(d: Drawing, layout: Layout) -> None:
    """Each closed aisle, the doors across its ends in two leaves, and its blanking."""
    from .containment import closures

    for c in closures(layout):
        x0, y0, x1, y1 = c.box_mm
        kind = "containment-hot" if c.containment.kind == "hot" else "containment"
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=kind, title=c.label))
        for b in c.blanks:
            d.add(Line(*b.start, *b.end, style="containment-blank",
                       title=f"{c.label}: blanking, {b.width_mm:g} mm"))  # fmt: skip
        if not c.containment.doors:
            continue
        for (ax, ay), (bx, by), out in c.ends():
            mid = (ax + bx) / 2, (ay + by) / 2
            for hx, hy in ((ax, ay), (bx, by)):  # each leaf from its jamb to the middle
                if c.leaf_mm:
                    _swung(d, c, (hx, hy), mid, out)
                    continue
                # a sliding leaf, 80 mm thick, 20 mm short of the other
                k = 1 - 20 / dist((hx, hy), mid)
                ex, ey = hx + (mid[0] - hx) * k, hy + (mid[1] - hy) * k
                px, py = (0, 40) if c.upright else (40, 0)
                d.add(Rect(min(hx, ex) - px, min(hy, ey) - py, abs(ex - hx) + 2 * px,
                           abs(ey - hy) + 2 * py, style="containment-door",
                           title=f"{c.label}: door"))  # fmt: skip


def _reserved_names(d: Drawing, layout: Layout) -> None:
    """The name and the size of each reserved area: in it where they fit, else beside it."""
    x0, _, x1, y1 = layout.floor.bounds
    big = min(max(0.005 * (x1 - x0), 150), 260)
    for k in layout.floor.keepouts:
        if k.kind != "reserved":
            continue
        a, b, c, e = bounding_box(k.outline)
        sides = f"{c - a:,.10g} × {e - b:,.10g} mm"
        turned = e - b > 1.5 * (c - a)
        long, high = (e - b, c - a) if turned else (c - a, e - b)
        size = min(fit_size(t, big, long * 0.92, smallest=90) or 0 for t in (k.name, sides))
        if size and high >= size * 2.8:
            mx, my, off = (a + c) / 2, (b + e) / 2, size * 0.65
            spots = [(mx - off, my), (mx + off, my)] if turned else [(mx, my - off), (mx, my + off)]
            for text, (x, y) in zip((k.name, sides), spots, strict=True):
                d.add(Text(x, y, text, size, style="reserved-label",
                           rotate=-90.0 if turned else 0.0))  # fmt: skip
            continue
        size, said = 160.0, f"{k.name}, {sides}"
        y = e + size if e + 2 * size < y1 else b - size
        right = (a + c) / 2 > (x0 + x1) / 2
        d.add(Text(c - 40 if right else a + 40, y, said, size, anchor="end" if right else "start",
                   halo="#ffffff", style="reserved-label"))  # fmt: skip


def _joints(d: Drawing, layout: Layout) -> list[tuple[str, str]]:
    """The building's expansion joints across the floor, each with its name past the wall it ends
    at, and the likely ones as a line. Gives what the legend says of them."""
    keys = []
    for status, style, said in (("sure", "joint", "Expansion joint"),
                                ("likely", "joint-likely", "Likely expansion joint")):  # fmt: skip
        here = [j for j in layout.floor.joints if j.status == status]
        if not here:
            continue
        keys.append((style, said))
        d.layers.setdefault("spaces/joints", Layer(label="Expansion joints"))
        sure = status == "sure"
        d.styles[style] = Style(layer="spaces/joints", fill="#c5f6fa" if sure else "none",
                                stroke=JOINT_COLOR, width=20.0 if sure else 14.0,
                                dash=not sure)  # fmt: skip
        d.styles["joint-label"] = Style(layer="spaces/joints", color=JOINT_COLOR)
        for j in here:
            title = f"{j.name}: {said.lower()}, moves {fmt(j.movement_mm, 'moves_mm')}"
            if sure:
                d.add(*(Rect(a, b, c - a, e - b, style=style, title=title)
                        for a, b, c, e in j.strips()))  # fmt: skip
            else:
                d.add(Polyline(j.points, style=style, title=title))
            (ax, ay), (bx, by) = j.points[0], j.points[-1]
            if abs(bx - ax) > abs(by - ay):  # along x: past its east end
                x, y = max((ax, ay), (bx, by))
                d.add(Text(x + 220, y, j.name, 170, rotate=-90.0, halo="#ffffff",
                           style="joint-label"))  # fmt: skip
            else:  # past its north end
                y, x = min((ay, ax), (by, bx))
                d.add(Text(x, y - 330, j.name, 170, halo="#ffffff", style="joint-label"))
    return keys


def _racking(d: Drawing, layout: Layout) -> None:
    """The beams of each racking overhead; its posts are keepouts of the floor."""
    d.styles["racking-beam"] = Style(stroke="#495057", width=14.0, dash=True,
                                     layer="spaces/racking")  # fmt: skip
    for r in layout.racking:
        for a, b in dict.fromkeys((a, b) for a, b, _ in r.pieces):
            d.add(Line(*a, *b, style="racking-beam", title=f"{r.name}: beams overhead"))


_SERVICE_LOOKS = {"ac-busway": ("#b02a37", "AC busway"), "dc-busbar": ("#b02a37", "DC busbar"),
                  "coolant-supply": ("#1c7ed6", "Coolant supply"),
                  "coolant-return": ("#15aabf", "Coolant return"),
                  "water-supply": ("#2b8a3e", "Water supply"),
                  "water-return": ("#74b816", "Water return")}  # fmt: skip


def _backboards(d: Drawing, layout: Layout) -> None:
    """Plywood on the walls, each sheet's edge marked."""
    d.styles["backboard"] = Style(fill="#d9b382", stroke="#7a5230", width=6.0,
                                  layer="spaces/backboards")  # fmt: skip
    for b in layout.backboards:
        title = f"{b.name} · {b.low_mm:.0f} to {b.low_mm + b.high_mm:.0f} AFF"
        d.add(Polygon(b.outline, style="backboard", title=title))
        (ax, ay), _, _, (dx, dy) = b.outline
        ux, uy = b.way
        for at in sorted({p.along_mm for p in b.pieces} - {0.0}):
            d.add(Line(ax + ux * at, ay + uy * at, dx + ux * at, dy + uy * at, style="backboard"))


def _runs(d: Drawing, layout: Layout, below: bool) -> None:
    """Busways, busbars and pipes over the rows, or those ``below`` a raised floor, dashed."""
    end = "-below" if below else ""
    for r in layout.service_runs:
        if (r.elevation_mm < 0) != below:
            continue
        color = _SERVICE_LOOKS[r.kind][0]
        d.styles.setdefault(f"service-{r.kind}{end}", Style(
            fill=color, stroke=color, width=8.0, opacity=0.45, dash=below,
            layer="underfloor/services" if below else "pathways/services"))  # fmt: skip
        x0, y0, x1, y1 = r.box_mm
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=f"service-{r.kind}{end}",
                   title=f"{r.name} · {r.elevation_mm:g} AFF"))  # fmt: skip


def _fittings(d: Drawing, layout: Layout) -> None:
    """The risers and the shutoff valves on the pipes: a circle, and two triangles tip to tip along
    the pipe."""
    runs = {r.name: r for r in layout.service_runs}
    for f in layout.service_fittings:
        d.styles.setdefault(f"pipe-{f.kind}", Style(fill="#ffffff", stroke="#0b4f8a", width=10.0,
                                                    layer="pathways/services"))  # fmt: skip
        x0, y0, x1, y1 = f.box_mm
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        says = f"{f.name} · {f.elevation_mm:g} AFF"
        if f.kind == "riser":
            d.add(Circle(x, y, (x1 - x0) / 2, style="pipe-riser", title=says))
            continue
        run = runs.get(f.run)
        half, flat = max(x1 - x0, y1 - y0) / 2, run is None or run.points[0][1] == run.points[1][1]
        for s in (-1, 1):  # drawn as long as the body is wide, to read at the plan's scale
            ends = [(s * half, half), (s * half, -half)]
            d.add(Polygon(((x, y), *((x + u, y + v) if flat else (x + v, y + u)
                                     for u, v in ends)), style="pipe-valve",
                          title=says))  # fmt: skip


def _roof_openings(layout: Layout) -> set[tuple[str, str]]:
    """The cabinets and openings that something comes down into."""
    return {(c.rack, c.opening) for c in layout.connections if c.points[0][2] >= 0}


def _services(d: Drawing, layout: Layout) -> None:
    """Busways, busbars and pipes over the rows, the tap boxes under the busways, and the openings
    they are connected to."""
    from .keys import rack_name

    _runs(d, layout, below=False)
    if layout.tap_boxes:
        d.styles["tap-box"] = Style(fill="#ffffff", stroke=_SERVICE_LOOKS["ac-busway"][0],
                                    width=8.0, layer="pathways/services")  # fmt: skip
    for b in layout.tap_boxes:
        x0, y0, x1, y1 = b.box_mm
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style="tap-box",
                   title=f"{b.name} · {b.elevation_mm:g} AFF"))  # fmt: skip
    _fittings(d, layout)
    used = _roof_openings(layout)
    if not used:
        return
    d.styles["rack-opening"] = Style(fill="#212529", stroke=INK, width=4.0,
                                     layer="pathways/services")  # fmt: skip
    for p in layout.racks:
        name = rack_name(layout, p)
        for o in p.rack.rack_type.openings:
            if (name, o.name) in used:
                w, h = o.width_mm / 2, o.depth_mm / 2
                d.add(
                    Polygon(
                        tuple(
                            p.local(o.left_mm + u * w, o.back_mm + v * h)
                            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))
                        ),
                        style="rack-opening",
                        title=f"{name}: {o.name} opening",
                    )
                )


def _swings(layout: Layout) -> dict[tuple[str, str], float]:
    """How far the doors of each aisle's containment swing out."""
    if not layout.containment:
        return {}
    from .containment import closures

    return {(c.containment.a, c.containment.b): c.leaf_mm for c in closures(layout)}


def _swung(d: Drawing, c: "Closure", jamb: Point, mid: Point, out: int) -> None:
    """A leaf open into the corridor, and the arc it swings through."""
    ux, uy = (0, out) if c.upright else (out, 0)
    long = c.leaf_mm
    vx, vy = (mid[0] - jamb[0]) / long, (mid[1] - jamb[1]) / long
    arc = [(jamb[0] + long * (ux * sin(t) + vx * cos(t)),
            jamb[1] + long * (uy * sin(t) + vy * cos(t)))
           for t in (radians(a) for a in range(0, 91, 6))]  # fmt: skip
    d.add(Polyline(tuple(arc), style="containment-swing", title=f"{c.label}: door swing"))
    d.add(Line(*jamb, *arc[-1], style="containment-leaf", title=f"{c.label}: door"))


def _coordination(d: Drawing, layout: Layout, sections, elevations=()) -> None:
    """Coordination zones tinted, aisle containment outlined and section lines marked."""
    if layout.zones:
        from .hall import ZONE_KINDS
    for z in layout.zones:
        color = ZONE_KINDS[z.kind].color
        d.styles[f"zone-{z.kind}"] = Style(fill=color, opacity=0.14, stroke=color, width=12.0,
                                           dash=True, layer="spaces/zones")  # fmt: skip
        band = f"{z.z_min_mm:g}–{z.z_max_mm:g} AFF"
        d.add(Polygon(z.shape, style=f"zone-{z.kind}", title=f"{z.name} · {band}"))
        bx = bounding_box(z.shape)
        d.add(Text(bx[0] + 80, bx[1] + 110, f"{z.name} · {band}", 110, anchor="start",
                   style="zone-label"))  # fmt: skip
    if layout.containment:
        _containment(d, layout)
    if layout.racking:
        _racking(d, layout)
    if layout.backboards:
        _backboards(d, layout)
    if layout.service_runs or layout.connections or layout.tap_boxes:
        _services(d, layout)
    for sl in sections:
        (ax, ay), (bx_, by_) = sl.start, sl.end
        ux, uy = sl.direction
        lx, ly = sl.look
        d.add(Line(ax, ay, bx_, by_, style="section-line"))
        for (px, py), k in ((sl.start, -1), (sl.end, 1)):
            _bubble(d, px + k * ux * 400, py + k * uy * 400, sl.name, sl.sheet, (lx, ly))
    for em in elevations:
        racks = [p for p in layout.racks if p.group and p.group.slug == em.group]
        if not racks:
            raise LayoutError(f"No racks in group “{em.group}”.")
        b = (min(p.box_mm[0] for p in racks), min(p.box_mm[1] for p in racks),
             max(p.box_mm[2] for p in racks), max(p.box_mm[3] for p in racks))  # fmt: skip
        fx, fy = FACINGS[racks[0].facing]
        if em.face == "rear":
            fx, fy = -fx, -fy
        # a quarter of the way along the row, clear of the aisle's label at its middle
        cx = b[0] + (b[2] - b[0]) * (0.25 if fy else 0.5)
        cy = b[1] + (b[3] - b[1]) * (0.25 if fx else 0.5)
        half = ((b[2] - b[0]) * abs(fx) + (b[3] - b[1]) * abs(fy)) / 2
        mx, my = cx + fx * (half + 900), cy + fy * (half + 900)
        _bubble(d, mx, my, em.name, em.sheet, (-fx, -fy))


def _bubble(d: Drawing, cx: float, cy: float, name: str, sheet: str, look: Point) -> None:
    """A view marker: a bubble with the view's name (over its sheet, split by a line) and an
    arrow the way it looks. A bubble that names its sheet links to it (``#A-301``), so it
    jumps there in a set's PDF."""
    lx, ly = look
    parts: list = [Circle(cx, cy, 260, style="section-bubble")]
    if sheet:
        parts += [Line(cx - 260, cy, cx + 260, cy, style="section-bubble"),
                  Text(cx, cy - 115, name, 170, style="title"),
                  Text(cx, cy + 120, sheet, 110, style="title")]  # fmt: skip
    else:
        parts.append(Text(cx, cy, name, 220, style="title"))
    tx, ty = cx + lx * 430, cy + ly * 430
    parts.append(Polygon(((tx + lx * 200, ty + ly * 200), (tx - ly * 170, ty + lx * 170),
                          (tx + ly * 170, ty - lx * 170)), style="section-arrow"))  # fmt: skip
    href = _sheet_href(sheet)
    if href:
        d.add(Group(tuple(parts), title=f"View {name} on sheet {sheet}", meta=Meta(href=href)))
    else:
        d.add(*parts)


def _sheet_href(sheet: str) -> str:
    """The link to sheet ``sheet`` of a set, or ``""`` when it can't name a page."""
    from ..draw.links import LinkError, sheet_link

    try:
        return sheet_link(sheet) if sheet else ""
    except LinkError:
        return ""


class _IfcIds:
    """The IFC GlobalIds a floor plan's parts carry as ``Meta`` data (``ifc_guid``), the ones
    ``ifc.ifc_model`` gives the same parts: a rack, space or keepout has one; a pathway run
    lists its segments (or J-hooks), as a run splits where it meets a fitting."""

    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self._runs: dict[str, list[str]] | None = None
        self._systems: dict[str, dict[str, str]] | None = None

    def runs(self) -> dict[str, list[str]]:
        if self._runs is None:
            from ..ifc.guid import global_id
            from ..pathways.components import ComponentError, components
            from .keys import run_key

            self._runs = {}
            try:
                parts = components(self.layout) if self.layout.pathways else []
            except ComponentError:  # the plan still draws; ifc_model reports the problem
                parts = []
            for w in self.layout.pathways:
                for n, b in enumerate(w.boxes(), 1):
                    k = run_key(w, n)
                    self._runs[k] = [
                        global_id(c.key) for c in parts if c.pathway == w.name and (
                            c.key == k or c.key.startswith(f"{k}:") if c.kind == "segment"
                            else c.kind == "jhook" and b[0] <= c.points[0][0] <= b[2]
                            and b[1] <= c.points[0][1] <= b[3])]  # fmt: skip
        return self._runs

    def meta(self, key: str, kind: str, named: bool = True) -> Meta:
        """The part's ``Meta``: its key as the id, unless the key is only where the part is (a
        rack with no facility ID or name, keyed by its grid location), which ``draw.diff``
        must not take for who it is, so that a move is still found as one."""
        from ..ifc.guid import global_id

        runs = self.runs() if kind == "pathway" else {}
        guids = " ".join(runs.get(key, [])) if kind == "pathway" else global_id(key)
        data = {"ifc_guid": guids} if guids else {}
        if kind == "pathway" and key in self.systems():
            data.update(self.systems()[key])
        return Meta.of(key if named else "", kind, **data)

    def systems(self) -> dict[str, dict[str, str]]:
        """Each run key of a pathway in a system (``pathways.systems``): the system's name and
        service, for styles to pick by; empty when the layout has no systems."""
        if self._systems is None:
            from .keys import run_key

            self._systems = {}
            ways = {w.name: w for w in self.layout.pathways}
            for s in getattr(self.layout, "systems", ()):
                for m in s.pathways:
                    w = ways.get(m)
                    if w is None:
                        continue
                    for n in range(1, len(w.points)):
                        self._systems[run_key(w, n)] = {
                            "system": s.name,
                            "service": s.service or w.service,
                        }
        return self._systems


def _said(**data: str) -> dict[str, str]:
    """A part's data without the fields that say nothing."""
    return {k: v for k, v in data.items() if v}


OUTLET_MM = 360.0  # an outlet symbol's width on the plan


def draw_outlets(d: Drawing, layout: Layout, style: str = "") -> None:
    """Draw ``layout.outlets``: the TIA triangle, point down, at each outlet's point, boxed for
    a floor box and ringed at a ceiling, with its tag beside it: on the right, or where that
    would cover other text, on the left, below or above. The styles are ``outlet``,
    ``outlet-box`` and ``outlet-label``, with ``style`` in front of each. The symbol carries what
    the outlet is as ``Meta`` data (``tag``, ``use``, ``space``, ``served_from``), so a style can
    pick outlets by it (``draw.styles.highlight``)."""
    from ..cabling.horizontal import jack_summary
    from .keys import outlet_key

    w = OUTLET_MM
    h = w * 0.866
    size = 140.0
    # the least a sheet prints text at, 1.8 mm, is 180 mm on a plan at 1:100
    texts, marks = Texts(10 * size, d, smallest=180.0), Texts(10 * size)
    for o in layout.outlets:
        x, y = o.x_mm, o.y_mm
        marks.add([(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2),
                   (x - w / 2, y + h / 2)])  # fmt: skip
    for o in layout.outlets:
        x, y = o.x_mm, o.y_mm
        tri = ((x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x, y + h / 2))
        about = _said(tag=o.tag, use=o.use, space=o.space, served_from=o.served_from)
        box = Meta.of("", "outlet", **about)  # the triangle has the outlet's id
        if o.mounting == "floor":
            d.add(Rect(x - w * 0.7, y - w * 0.7, w * 1.4, w * 1.4, style=f"{style}outlet-box",
                       meta=box))  # fmt: skip
        elif o.mounting == "ceiling":
            d.add(Circle(x, y, w * 0.75, style=f"{style}outlet-box", meta=box))
        d.add(Polygon(tri, style=f"{style}outlet", meta=Meta.of(outlet_key(o), "outlet", **about),
                      title=f"{o.tag} · {o.type.name} · {jack_summary(o)}"))  # fmt: skip
        look = f"{style}outlet-label"
        options = [Text(x + w * 0.85, y, o.tag, size, anchor="start", style=look),
                   Text(x - w * 0.85, y, o.tag, size, anchor="end", style=look),
                   Text(x, y + w * 1.05, o.tag, size, style=look),
                   Text(x, y - w * 1.05, o.tag, size, style=look)]  # fmt: skip
        d.add(texts.place(options, marks))


def _outlets(d: Drawing, layout: Layout, problems: bool) -> None:
    """The outlets, those with a problem ringed, and the consolidation points."""
    from ..cabling.horizontal import check
    from .keys import item_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    w = OUTLET_MM
    draw_outlets(d, layout)
    for o in layout.outlets:
        if o.tag in flagged:
            d.add(Circle(o.x_mm, o.y_mm, w, style="outlet-problem"))
    for c in layout.consolidation_points:
        x, y = c.x_mm, c.y_mm
        diamond = ((x, y - w * 0.7), (x + w * 0.7, y), (x, y + w * 0.7), (x - w * 0.7, y))
        d.add(Polygon(diamond, style="outlet", meta=Meta.of(item_key(c), "outlet", tag=c.tag),
                      title=f"{c.tag} · consolidation point · {c.ports} ports"))  # fmt: skip
        d.add(Text(x, y, "CP", 110, style="outlet-label"))
        if c.tag in flagged:
            d.add(Circle(x, y, w, style="outlet-problem"))
        d.add(Text(x + w * 0.85, y, c.tag, 140, anchor="start", style="outlet-label"))


DEVICE_MM = 420.0  # a served device's symbol width on the plan
_DEVICE_LETTERS = {"phone": "T", "camera": "C", "access-control": "R", "display": "D",
                  "computer": "W", "printer": "P", "building": "B", "other": "X"}  # fmt: skip


def _devices(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.devices``: an access point as a ring marked AP, any other device as a
    square marked with its kind's letter, each tethered to its outlet when apart from it and
    ringed in red when ``cabling.devices.check`` flags it. The symbol and the tether carry what
    the device is as ``Meta`` data (``tag``, ``type``, ``outlet``, ``switch``,
    ``network``)."""
    from ..cabling.devices import check
    from .keys import served_device_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    outlets = {o.tag: o for o in layout.outlets}
    w = DEVICE_MM
    for dv in layout.devices:
        x, y = dv.x_mm, dv.y_mm
        o = outlets.get(dv.outlet)
        t = dv.device_type
        about = _said(tag=dv.tag, type=t.name, outlet=dv.outlet, switch=dv.switch,
                      network=dv.network)  # fmt: skip
        meta = Meta.of(served_device_key(dv), "device", **about)
        if o is not None and hypot(o.x_mm - x, o.y_mm - y) > w:
            d.add(Line(x, y, o.x_mm, o.y_mm, style="device-tether",
                       meta=Meta.of("", "device", **about)))  # fmt: skip
        title = f"{dv.tag} · {t.name}" + (
            f" · class {t.pd_class}" if t.pd_class is not None else ""
        )
        if dv.kind == "ap":
            d.add(Circle(x, y, w * 0.6, style="device-ap", title=title, meta=meta))
            d.add(Text(x, y, "AP", 150, style="device-label"))
        else:
            d.add(Rect(x - w / 2, y - w / 2, w, w, style="device", title=title, meta=meta))
            d.add(Text(x, y, _DEVICE_LETTERS.get(dv.kind, "X"), 170, style="device-label"))
        if dv.tag in flagged:
            d.add(Circle(x, y, w * 0.95, style="outlet-problem"))
        d.add(Text(x, y + w * 0.95, dv.tag, 140, style="device-label"))


def _size_label(w: "Pathway") -> str:
    """A pathway's size on its label: a conduit's trade size and type, else its width."""
    from ..pathways.components import product
    from ..pathways.conduit import CONDUIT_TYPES
    from ..pathways.sizes import TRADE_SIZES

    if not w.product.startswith("conduit:"):
        return f"{w.width_mm:g} wide"
    prod = product(w.product)
    return f"{TRADE_SIZES[prod.size].trade} in {CONDUIT_TYPES[prod.conduit].label}"


_OUTLET_CLEAR_MM = 220.0  # round an outlet's symbol, for a label beside it
_ITEM_MM = 300.0  # a horizontal pathway element's symbol size on the plan


def _pathway_items(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.pathway_items``: a drop as a dot in a ring, a sleeve or core as a ring with
    a cross (in a square through the floor), a slot as a crossed box, a poke-through as a ring
    in a square, surface raceway as a band and a pull box as a square marked PB, each ringed in
    red when ``pathways.drops.check`` flags it."""
    from ..pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway, check
    from .keys import item_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    sleeves = [(it.x_mm, it.y_mm) for it in layout.pathway_items if isinstance(it, Sleeve)]
    for it in layout.pathway_items:
        w = _ITEM_MM
        meta = Meta.of(item_key(it), "pathway-item", tag=it.tag)
        if isinstance(it, Sleeve):  # side by side, each as small as it takes to stand apart
            w = min([w, *(0.95 * dist(p, (it.x_mm, it.y_mm)) for p in sleeves
                          if p != (it.x_mm, it.y_mm))])  # fmt: skip
        if isinstance(it, SurfaceRaceway):
            d.add(Polyline(tuple(it.points), style="raceway", title=f"{it.tag} · surface raceway",
                           meta=meta))  # fmt: skip
            x, y = it.points[0]
        else:
            x, y = it.x_mm, it.y_mm
        if isinstance(it, Drop):
            d.add(Circle(x, y, w / 2, style="pathway-item", title=f"{it.tag} · {it.kind} drop",
                         meta=meta))  # fmt: skip
            d.add(Circle(x, y, w / 5, style="pathway-item-dot"))
        elif isinstance(it, Sleeve):
            title = f"{it.tag} · {it.kind} through the {it.barrier}"
            if it.kind == "slot" or it.barrier == "floor":
                d.add(Rect(x - w / 2, y - w / 2, w, w, style="pathway-item", title=title,
                           meta=meta))  # fmt: skip
                meta = Meta.of("", "pathway-item", tag=it.tag)  # the square has the sleeve's id
            if it.kind != "slot":
                d.add(Circle(x, y, w * 0.4, style="pathway-item", title=title, meta=meta))
            if it.kind != "poke-through":
                r = w * 0.28
                d.add(Line(x - r, y - r, x + r, y + r, style="pathway-item"))
                d.add(Line(x - r, y + r, x + r, y - r, style="pathway-item"))
        elif isinstance(it, PullBox):
            d.add(Rect(x - w * 0.6, y - w * 0.6, w * 1.2, w * 1.2, style="pathway-item",
                       title=f"{it.tag} · {it.body + ' conduit body' if it.body else 'pull box'} "
                             f"on {it.pathway}", meta=meta))  # fmt: skip
            d.add(Text(x, y, it.body or "PB", 110, style="pathway-item-label"))
        if it.tag in flagged:
            d.add(Circle(x, y, w * 0.85, style="outlet-problem"))
        d.add(Text(x - w * 0.75, y - w * 0.6, it.tag, 120, anchor="end",
                   style="pathway-item-label"))  # fmt: skip


def _rating(b: "RatedBarrier", taken: Sequence[Box]) -> Text:
    """A rated wall's rating, beside it: three quarters along, or at the first place where it
    prints over nothing in ``taken``."""
    (ax, ay), (bx, by) = b.points[0], b.points[1]
    turn = 90.0 if abs(bx - ax) < abs(by - ay) else 0.0
    said = f"{b.rating_h:g} HR"
    places = []
    for along in (0.75, 0.5, 0.25, 0.6, 0.4, 0.1, 0.9):
        x, y = ax + (bx - ax) * along + 160, ay + (by - ay) * along - 160
        places.append(Text(x, y, said, 130, anchor="start", rotate=turn, style="barrier-label"))
    for text in places:
        box = shape_bounds(text, IDENTITY, 0.0)
        if box is None or not any(boxes_overlap(box, t) for t in taken):
            return text
    return places[0]


def _barriers(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.barriers``, rated walls as a dashed red band and rated floors outlined, each
    with its rating, and every penetration (``pathways.firestop.penetrations``) as a diamond
    marked FS with its tag, ringed in red when ``pathways.firestop.check`` flags it."""
    from ..pathways.firestop import check, penetrations
    from .keys import item_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    # what a wall's rating keeps clear of: words, door tags, and the wall's outlets and openings
    boxes = (shape_bounds(i, IDENTITY, 0.0) for i in d.items
             if isinstance(i, Text) or (isinstance(i, Rect) and i.style == "door-tag"))  # fmt: skip
    taken = [box for box in boxes if box] if layout.barriers else []
    taken += [grow_box((o.x_mm, o.y_mm, o.x_mm, o.y_mm), _OUTLET_CLEAR_MM) for o in layout.outlets]
    taken += [grow_box((p.x_mm, p.y_mm, p.x_mm, p.y_mm), _ITEM_MM)
              for p in penetrations(layout)]  # fmt: skip
    for b in layout.barriers:
        if b.kind == "wall":
            d.add(Polyline(tuple(b.points), style="barrier",
                           title=f"{b.name} · {b.rating_h:g} h"))  # fmt: skip
            d.add(_rating(b, taken))
        else:
            d.add(Polygon(tuple(b.points), style="barrier-floor",
                          title=f"{b.name} · {b.rating_h:g} h floor"))  # fmt: skip
    w = _ITEM_MM
    for p in penetrations(layout):
        x, y = p.x_mm, p.y_mm
        diamond = ((x, y - w * 0.7), (x + w * 0.7, y), (x, y + w * 0.7), (x - w * 0.7, y))
        d.add(Polygon(diamond, style="firestop", meta=Meta.of(item_key(p), "firestop", tag=p.tag),
                      title=f"{p.tag} · {p.category} · F {p.f_rating_h:g} h"))  # fmt: skip
        d.add(Text(x, y, "FS", 90, style="barrier-label"))
        if p.tag in flagged:
            d.add(Circle(x, y, w * 1.0, style="outlet-problem"))
        d.add(Text(x + w * 0.85, y + w * 0.6, p.tag, 120, anchor="start", style="barrier-label"))


def _bonding(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.bonding``: each busbar as a green bar marked with its role and tag, each
    bond as a dashed green line from its busbar to what it bonds, marked with its size, and
    what ``spaces.bonding.plan_check`` flags (busbars, bonds, racks and pathways) ringed in
    red."""
    from .bonding import BUSBAR_MM, bond_path, bonds, busbars, minimum_size, plan_check
    from .keys import item_key

    flagged = {r for p in plan_check(layout) for r in p.refs} if problems else set()
    for b in bonds(layout):
        pts = bond_path(layout, b)
        if len(pts) > 1:
            d.add(Polyline(pts, style="bond", title=f"{b.tag} · {b.kind} to {b.to}",
                           meta=Meta.of(item_key(b), "bond", tag=b.tag)))  # fmt: skip
            (ax, ay), (bx, by) = max(
                pairwise(pts), key=lambda s: hypot(s[1][0] - s[0][0], s[1][1] - s[0][1])
            )
            size = b.size or (minimum_size(b.kind) if b.kind in ("tbb", "panel", "steel", "rbc",
                                                                   "pathway") else "")  # fmt: skip
            text = f"{b.tag} {size}".strip()
            if b.tag in flagged:
                d.add(Circle((ax + bx) / 2, (ay + by) / 2, 220, style="outlet-problem"))
            if b.kind in ("tbb", "tbc", "bbc") and b.to not in {x.tag for x in busbars(layout)}:
                ex, ey = pts[-1]  # it leaves the plan here: up the riser or to the service
                d.add(Circle(ex, ey, 90, style="busbar", title=f"{b.tag} · {b.kind} to {b.to}"))
                d.add(Text(ex - 60, ey - 300, f"{text} to {b.to}", 100, anchor="start",
                           style="bond-label"))  # fmt: skip
                continue
            rot = 90.0 if abs(bx - ax) < abs(by - ay) else 0.0
            d.add(Text((ax + bx) / 2 + (110 if rot else 0), (ay + by) / 2 - (0 if rot else 110),
                       text, 100, rotate=rot, style="bond-label"))  # fmt: skip
    for bar in busbars(layout):
        n = bar.length_mm or BUSBAR_MM
        d.add(Rect(bar.x_mm - n / 2, bar.y_mm - 60, n, 120, style="busbar",
                   title=f"{bar.tag} · {bar.role} busbar",
                   meta=Meta.of(item_key(bar), "busbar", tag=bar.tag)))  # fmt: skip
        name = bar.tag if bar.role in bar.tag else f"{bar.role} {bar.tag}"
        d.add(Text(bar.x_mm, bar.y_mm + 220, name, 120, style="bond-label"))
        if bar.tag in flagged:
            d.add(Circle(bar.x_mm, bar.y_mm, n * 0.6, style="outlet-problem"))
    for r in layout.racks:
        if layout.label(r) in flagged or (r.rack.name and r.rack.name in flagged):
            x0, y0, x1, y1 = r.box_mm
            d.add(Circle((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * 0.75,
                         style="outlet-problem"))  # fmt: skip
    for w in layout.pathways:
        if w.name in flagged:
            x, y = w.points[0]
            d.add(Circle(x, y, 260, style="outlet-problem"))


def _entrance(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.entrance``: each entrance conduit as a heavy blue line (dashed when spare)
    with an arrowhead at the point of entrance and its tag, a primary protector as a box marked
    P, a demarcation point as a double box marked DMARC, and what ``spaces.entrance.check``
    flags ringed in red."""
    from .entrance import Demarc, EntranceCable, EntranceConduit, Protector, check
    from .keys import item_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    flagged |= {
        k.conduit for k in layout.entrance if isinstance(k, EntranceCable) and k.tag in flagged
    }  # a cable's, at its conduit
    for it in layout.entrance:
        if isinstance(it, EntranceConduit):
            d.add(
                Polyline(
                    tuple(it.points),
                    style="entrance-spare" if it.spare else "entrance",
                    title=f"{it.tag} · {it.size} {it.conduit} entrance conduit",
                    meta=Meta.of(item_key(it), "entrance", tag=it.tag),
                )
            )
            (ax, ay), (bx, by) = it.points[0], it.points[1]
            n = hypot(bx - ax, by - ay) or 1.0
            ux, uy = (bx - ax) / n, (by - ay) / n
            tip = (ax + ux * 350, ay + uy * 350)
            d.add(Polygon((tip, (ax - uy * 160, ay + ux * 160), (ax + uy * 160, ay - ux * 160)),
                          style="entrance-item"))  # fmt: skip
            d.add(Text(ax + ux * 500 - uy * 220, ay + uy * 500 + ux * 220, it.tag, 120,
                       style="entrance-label"))  # fmt: skip
            if it.tag in flagged:
                d.add(Circle(ax, ay, 400, style="outlet-problem"))
        elif isinstance(it, (Protector, Demarc)):
            x, y = it.x_mm, it.y_mm
            w = 700.0 if isinstance(it, Demarc) else 420.0
            d.add(Rect(x - w / 2, y - 210, w, 420, style="entrance-item",
                       title=f"{it.tag} · {it.provider}",
                       meta=Meta.of(item_key(it), "entrance", tag=it.tag)))  # fmt: skip
            if isinstance(it, Demarc):
                d.add(Rect(x - w / 2 + 50, y - 160, w - 100, 320, style="entrance-item"))
            d.add(Text(x, y, "DMARC" if isinstance(it, Demarc) else "P", 110,
                       style="entrance-label"))  # fmt: skip
            d.add(Text(x, y + 340, it.tag, 110, style="entrance-label"))
            if it.tag in flagged:
                d.add(Circle(x, y, w * 0.8, style="outlet-problem"))


def _enclosures(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.enclosures``: a splice closure as a rounded box marked SC, a TE as a box
    marked TE and a ZDA as a box marked ZDA, each tagged with its use against its capacity and
    ringed in red when ``cabling.enclosures.check`` flags it."""
    from ..cabling.enclosures import LETTERS, capacity, check, used
    from .keys import item_key

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    for e in layout.enclosures:
        x, y = e.x_mm, e.y_mm
        w, h = (560.0, 360.0) if e.kind != "zda" else (620.0, 620.0)
        d.add(Rect(x - w / 2, y - h / 2, w, h, rx=120 if e.kind == "splice-closure" else 0,
                   style="enclosure", title=f"{e.tag} · {e.enclosure_type.name}",
                   meta=Meta.of(item_key(e), "enclosure", tag=e.tag)))  # fmt: skip
        d.add(Text(x, y, LETTERS[e.kind], 130, style="enclosure-label"))
        d.add(Text(x, y + h / 2 + 150, f"{e.tag} {used(layout, e)}/{capacity(e)}", 110,
                   style="enclosure-label"))  # fmt: skip
        if e.tag in flagged:
            d.add(Circle(x, y, max(w, h) * 0.8, style="outlet-problem"))


def _sizing(d: Drawing, layout: Layout) -> None:
    """Outline in red each telecommunications space ``spaces.sizing.check`` finds too small or
    serving too much, with what it needs."""
    from .sizing import check, rules, tr_size, tr_sizes

    by_name = {s.name: s for s in layout.spaces}
    seen = set()
    for p in check(layout):
        name = str(p.refs[0])
        if p.warning or name in seen:
            continue
        seen.add(name)
        s = by_name[name]
        d.add(Polygon(s.outline, style="sizing-problem", title=p.message))
        x0, _, x1, y1 = bounding_box(s.outline)
        text = {"served": "serves too much", "size": "too small"}[p.kind]
        if s.kind == "telecommunications-room":
            from .sizing import served_m2

            t = tr_size(served_m2(layout, s)) or tr_sizes()[-1]
            text += (
                f": needs {max(t.width_mm, t.depth_mm) / 1000:g} x "
                f"{min(t.width_mm, t.depth_mm) / 1000:g} m"
            )
        elif s.kind != "telecommunications-enclosure":
            text += f": needs {rules().er_min_m2:g} m² or more"
        d.add(Text((x0 + x1) / 2, y1 - 250, text, 130, style="sizing-label"))


_RISER_MM = 300.0  # the ring a riser is drawn as, where no other stands beside it


def _risers(d: Drawing, layout: Layout) -> None:
    """Draw ``layout.risers``: each riser as a ring with a cross through it, tagged with its
    tag, pathway and size. Risers that stand side by side are drawn as small as they need to be
    to stay apart, and share one tag for each size."""
    groups: list[list[Riser]] = []
    for r in layout.risers:
        near = [g for g in groups if any(_apart(r, o) < 2 * _RISER_MM for o in g)]
        groups = [g for g in groups if g not in near] + [[*(o for g in near for o in g), r]]
    for group in groups:
        gaps = [_apart(a, b) for a, b in combinations(group, 2)]
        w = min([_RISER_MM, *(max(g / 2 - 10, 40.0) for g in gaps)])
        for r in group:
            x, y = r.x_mm, r.y_mm
            d.add(Circle(x, y, w, style="riser", title=f"{r.tag} · riser {r.pathway}"))
            d.add(Line(x - w * 0.7, y, x + w * 0.7, y, style="riser"))
            d.add(Line(x, y - w * 0.7, x, y + w * 0.7, style="riser"))
        said: list[tuple[str, int]] = []
        if len(group) == 1:
            r = group[0]
            said = [(f"{r.tag} · {r.pathway}", 120), (f"{r.size} {r.conduit}", 100)]
        else:
            for size in dict.fromkeys((r.size, r.conduit) for r in group):
                tags = [r.tag for r in group if (r.size, r.conduit) == size]
                said += [(", ".join(tags), 120), (f"{size[0]} {size[1]}", 100)]
        x = max(r.x_mm for r in group) + w + 60
        y = sum(r.y_mm for r in group) / len(group) - 90 * (len(said) - 1)
        for i, (text, size_mm) in enumerate(said):
            d.add(Text(x, y + 180 * i, text, size_mm, anchor="start", style="riser-label"))


def _apart(a: "Riser", b: "Riser") -> float:
    return hypot(a.x_mm - b.x_mm, a.y_mm - b.y_mm)


def _band(a: Point, b: Point, half: float) -> tuple[Point, ...]:
    """The outline of a run from ``a`` to ``b``, ``half`` wide on each side."""
    size = dist(a, b)
    nx, ny = -(b[1] - a[1]) / size * half, (b[0] - a[0]) / size * half
    return ((a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny),
            (a[0] - nx, a[1] - ny))  # fmt: skip


def _swept_outlines(layout: Layout) -> tuple[dict[tuple[str, int], Box],
                                            dict[tuple[str, int], tuple[Point, Point, float]],
                                            list[tuple[str, str, tuple[Point, ...]]]]:  # fmt: skip
    """The plan outlines of the layout's overhead trays as installed: each straight run's box
    trimmed to the fittings at its ends, by pathway name and run (counted from 1), the ends and
    half width of each run at an angle to the walls, and each
    bend, tee and cross as its outline swept round its inside radius
    (``pathways.components.fitting_outline``), with its key and its pathway's name. A run
    with no straight segment (conduit, J-hooks) keeps its plain box."""
    from ..pathways.components import components, fitting_outline
    from .keys import run_key

    try:
        parts = components(layout)
    except ICTDesignError:  # a layout the pieces can't be worked out for: plain boxes
        return {}, {}, []
    runs: dict[tuple[str, int], Box] = {}
    slants: dict[tuple[str, int], tuple[Point, Point, float]] = {}
    # an imported pathway's one run has a key with no number of its own
    keys: dict[str, tuple[str, int]] = {}
    for w in layout.pathways:
        keys |= {run_key(w, n): (w.name, n) for n in range(1, len(w.points))}
    fittings = []
    for c in parts:
        plan = [(x, y) for x, y, *_ in c.points]
        run = c.key  # a piece of a run has the run's key and numbers after it
        while run not in keys and ":" in run:
            run = run.rpartition(":")[0]
        if c.kind == "segment" and len(plan) >= 2 and run in keys:
            name, n = keys[run]
            (x0, y0), (x1, y1) = plan[0], plan[-1]
            h = c.width_mm / 2
            if abs(y1 - y0) > 1 and abs(x1 - x0) > 1:
                first = slants.get((name, n), (plan[0],))[0]
                slants[(name, n)] = (first, plan[-1], h)
                continue
            if abs(y1 - y0) <= abs(x1 - x0):
                box = (min(x0, x1), min(y0, y1) - h, max(x0, x1), max(y0, y1) + h)
            else:
                box = (min(x0, x1) - h, min(y0, y1), max(x0, x1) + h, max(y0, y1))
            old = runs.get((name, n))
            runs[(name, n)] = (
                box
                if old is None
                else (
                    min(old[0], box[0]),
                    min(old[1], box[1]),
                    max(old[2], box[2]),
                    max(old[3], box[3]),
                )
            )
        elif c.kind in ("bend", "tee", "cross", "reducer") and len(c.arms) >= 2:
            outline, _edges = fitting_outline(c)
            if len(outline) >= 3:
                fittings.append((c.key, c.pathway, tuple(outline)))
        elif c.key.endswith((":foot", ":foot:top")):  # a pathway that comes up out of the floor
            (x, y), (ux, uy, *_) = plan[0], c.arms[0]
            back, on, h = -c.depth_mm / 2, c.reach_mm or c.depth_mm / 2, c.width_mm / 2
            fittings.append((c.key, c.pathway, tuple(
                (x + ux * s - uy * t, y + uy * s + ux * t)
                for s, t in ((back, -h), (on, -h), (on, h), (back, h)))))  # fmt: skip
    for w in layout.pathways:  # J-hooks have no segment: their run is the one drawn
        for n, (a, b) in enumerate(pairwise(w.points), 1):
            if (w.name, n) not in runs and abs(b[1] - a[1]) > 1 and abs(b[0] - a[0]) > 1:
                slants.setdefault((w.name, n), (a, b, w.width_mm / 2))
    return runs, slants, fittings


_DOOR_NUMBER = 8  # the longest name taken for a door's number, such as 1-104A
_DOOR_COLORS = {"check-in": "#1c5aa3", "emergency": "#15803d", "equipment": "#b45309"}


def _doorway(d: Drawing, k: Keepout, room: Box, meta: Meta):
    """A door known only by its opening: a gap in the wall between two jambs. In an outside wall
    it also gets a mark pointing in, or out of an exit, and a tag with its name or number;
    between two rooms, a tag alone, when its name is as short as a door number. A door whose
    swing is known (``door_swings``) also has its leaf, standing open, and its arc. The tag
    of a door with ``uses`` says them too, with its access, and the mark has their color."""
    x0, y0, x1, y1 = bounding_box(k.outline)
    upright = y1 - y0 > x1 - x0  # in a wall that runs north and south
    near, far, a, b = (x0, x1, y0, y1) if upright else (y0, y1, x0, x1)
    walls = (room[0], room[2]) if upright else (room[1], room[3])
    wall = next((w for w in walls if near - 50 <= w <= far + 50), None)
    if wall is not None:  # cover the wall's drawn line
        near, far = min(near, wall - 60), max(far, wall + 60)

    def at(across: float, along: float) -> Point:
        return (across, along) if upright else (along, across)

    d.add(Polygon((at(near, a), at(far, a), at(far, b), at(near, b)), style="keepout-door",
                  title=k.name, meta=meta))  # fmt: skip
    for v in (a, b):
        d.add(Line(*at(near, v), *at(far, v), style="door-jamb"))
    mid = (a + b) / 2
    swung = leaves(k)
    for leaf in swung:
        d.add(Line(*leaf.hinge, *leaf.open, style="door-swing-leaf"),
              Arc(*leaf.hinge, leaf.width_mm, *leaf.arc_degrees(), style="door-swing"))  # fmt: skip
    if not swung:
        d.add(Line(*at((near + far) / 2, a), *at((near + far) / 2, b), style="door-line"))
    if wall is None and len(k.name) > _DOOR_NUMBER and not k.uses:
        return
    way = 1 if wall in (None, walls[0]) else -1
    toward = k.opens in ("east", "south")
    if wall is None and swung:  # the tag goes on the side the door doesn't swing to
        way = -1 if toward else 1
    tip = far if way > 0 else near
    if wall is not None and swung and toward == (way > 0):  # it swings in: clear of its leaf
        tip += way * max(leaf.width_mm for leaf in swung)
    if wall is not None:
        tip += way * 420
        point, back = (tip - way * 300, tip) if k.leads_out else (tip, tip - way * 300)
        d.add(Polygon((at(point, mid), at(back, mid - 200), at(back, mid + 200)),
                      style=_door_mark(d, k)))  # fmt: skip
    said = f"{' and '.join(k.uses)}, {k.access}" if k.uses else ""
    half, deep = max(text_width(k.name, 200), text_width(said, 150)) / 2 + 80, 320
    deep += 220 if said else 0
    lo = min(tip + way * 80, tip + way * (80 + deep))
    x, y = at(lo, mid - half)
    w, h = at(deep, 2 * half)
    d.add(Rect(x, y, w, h, rx=80, style="door-tag"))
    turn = 90.0 if upright else 0.0
    # its name first, as it is read: from the west when it is turned
    middle = lo + deep / 2 if not said else lo + 160
    d.add(Text(*at(middle, mid), k.name, 200, rotate=turn, style="door-label"))
    if said:
        d.add(Text(*at(lo + 385, mid), said, 150, rotate=turn, style="door-label"))


def _door_mark(d: Drawing, k: Keepout) -> str:
    """The style of a door's mark: the color of its first use."""
    if not k.uses:
        return "door-mark"
    style = f"door-mark-{k.uses[0]}"
    d.styles.setdefault(style, Style(layer="spaces/keepouts", fill=_DOOR_COLORS.get(
        k.uses[0], "#1c5aa3")))  # fmt: skip
    return style


def _door_keys(doors: Sequence[Keepout]) -> list[tuple[str, str]]:
    """The legend of the doors: one line for each use."""
    said = {"check-in": "Check-in door", "emergency": "Emergency exit",
            "equipment": "Equipment door"}  # fmt: skip
    return [("door-mark", "Doorway") if not k.uses else
            (f"door-mark-{k.uses[0]}", said.get(k.uses[0], k.uses[0])) for k in doors]  # fmt: skip


def _space_looks(layout: Layout, spaces_by: str) -> list[tuple[str, str, str]]:
    """Each space's style name, color and what is said of it: its use's name, or its tenant."""
    from .uses import groups, use_of

    if spaces_by == "kind":
        return [(f"space-{s.kind}", SPACE_KINDS[s.kind][2], "") for s in layout.spaces]
    if spaces_by == "tenant":
        tenants = sorted({s.tenant for s in layout.spaces if s.tenant})
        color = {t: _TENANT_COLORS[i % len(_TENANT_COLORS)] for i, t in enumerate(tenants)}
        return [(f"space-tenant-{tenants.index(s.tenant) + 1}", color[s.tenant], s.tenant)
                if s.tenant else ("space-tenant-none", _PLAIN, "")
                for s in layout.spaces]  # fmt: skip
    found = [use_of(s) for s in layout.spaces]
    return [(f"space-use-{u.group}", groups()[u.group].color, u.name) if u else
            ("space-use-unknown", _PLAIN, "Use not known") for u in found]  # fmt: skip


def _legend(layout: Layout, looks, spaces_by: str):
    """The looks as the legend names them: a use by its group, no tenant as such."""
    from .uses import groups, use_of

    for s, (key, color, said) in zip(layout.spaces, looks, strict=True):
        u = use_of(s) if spaces_by == "use" else None
        yield key, color, groups()[u.group].name if u else said or "No tenant"


def _room_label(d: Drawing, s: Space, said: str, busy: Iterable[Box] = ()) -> None:
    """A room's name, what is said of it and its area, in its middle, as large as it takes up to
    350 mm, or smaller beside what is in the room. A small room keeps its name alone, and one too
    small for that keeps its tooltip."""
    area = f"{s.area_m2:.1f} m²"
    around = bounding_box(s.outline)
    there = [b for b in busy if boxes_overlap(b, around)]
    if there:
        lines = [t for t in dict.fromkeys([s.name, said, area]) if t]
        if spot := _clear_spot(s.outline, lines, there):
            _write_label(d, lines, *spot)
            return
    x0, y0, x1, y1 = _open_box(s.outline)
    w, h = x1 - x0, y1 - y0
    upright = h > 1.5 * w
    along, across = (h, w) if upright else (w, h)
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    for lines in ([s.name, said, area], [s.name, area], [s.name]):
        lines = [t for t in dict.fromkeys(lines) if t]
        size = min((fit_size(t, 350, along * 0.9, smallest=110) or 0) for t in lines)
        size = min(size, across * 0.9 / (1.3 * len(lines)))
        if size >= 110:
            break
    else:
        return
    _write_label(d, lines, x, y, size, upright)


def _clear_spot(outline, lines: list[str], busy: list[Box]
                ) -> tuple[float, float, float, bool] | None:  # fmt: skip
    """Where in a room a label fits clear of ``busy``: its middle, its size and whether it is
    upright. The largest size that fits somewhere wins, then lying before upright, then the place
    nearest the middle of the room."""
    x0, y0, x1, y1 = bounding_box(outline)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    for size in (300.0, 240.0, 190.0, 150.0, 120.0):
        long = max(text_width(t, size) for t in lines) + 100.0
        deep = 1.3 * size * len(lines) + 60.0
        for upright in (False, True):
            w, h = (deep, long) if upright else (long, deep)
            if w > x1 - x0 or h > y1 - y0:
                continue
            across = [x0 + w / 2 + (x1 - x0 - w) * i / 24 for i in range(25)]
            down = [y0 + h / 2 + (y1 - y0 - h) * i / 24 for i in range(25)]
            for x, y in sorted(((x, y) for x in across for y in down),
                               key=lambda p: hypot(p[0] - mx, p[1] - my)):  # fmt: skip
                box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
                if not any(boxes_overlap(box, b) for b in busy) and box_inside(box, outline):
                    return x, y, size, upright
    return None


def _write_label(d: Drawing, lines: list[str], x: float, y: float, size: float,
                 upright: bool) -> None:  # fmt: skip
    """Lines of text about a point, the first as a room's name."""
    for i, t in enumerate(lines):
        off = (i - (len(lines) - 1) / 2) * size * 1.3
        d.add(Text(x + (off if upright else 0), y + (0 if upright else off), t, size,
                   rotate=90.0 if upright else 0.0, style="space-label" if i == 0 else "note",
                   layer="spaces/labels"))  # fmt: skip


def _open_box(outline) -> Box:
    """The largest box in a room between the lines its corners are on, where a label has the
    most space; the box around it for a room no such box fits in."""
    around = bounding_box(outline)

    def some(values) -> list[float]:
        v = sorted(set(values))
        return v if len(v) <= 9 else [v[round(i * (len(v) - 1) / 8)] for i in range(9)]

    xs, ys = some(p[0] for p in outline), some(p[1] for p in outline)
    if len(xs) == len(ys) == 2:
        return around
    boxes = [(a, c, b, d) for a, b in combinations(xs, 2) for c, d in combinations(ys, 2)
             if box_inside((a, c, b, d), outline)]  # fmt: skip
    return max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=around)


def _racks_in(layout: Layout, s: Space, racked: dict[str, list], rows: dict[str, list]) -> list:
    """What is drawn of the racks in a space, and of the rows that are wholly in it."""
    from .keys import rack_key

    out: list = []
    whole: dict[str, bool] = {}
    for p in layout.racks:
        if p.group:
            whole[p.group.name] = whole.get(p.group.name, True) and p.space == s
    for p in layout.racks:
        if p.space == s and not p.group:
            out += racked.get(rack_key(layout, p), [])  # not with show
    for name, here in whole.items():
        out += rows.get(name, []) if here else []
    return out


def floor_plan(
    layout: Layout,
    color_by: str = "role",
    *,
    clearances: bool = True,
    candidates: list[Candidate] | None = None,
    show: list[PlacedRack] | None = None,
    problems: bool = True,
    routes: list | None = None,
    drops: bool = False,
    dimensions: bool = False,
    hierarchy: bool = False,
    labels: str = "location",
    title: str | None = None,
    sections: list | None = None,
    elevations: list | None = None,
    coverage: Group | None = None,
    outlets: bool = True,
    links: bool = False,
    devices: bool = True,
    pathway_items: bool = True,
    barriers: bool = True,
    bonding: bool = True,
    entrance: bool = True,
    enclosures: bool = True,
    sizing: bool = False,
    risers: bool = True,
    spaces_by: str = "kind",
    avoid: Iterable[Box] = (),
    grouped: bool = True,
) -> Drawing:
    """The floor plan at full size: the floor and keepouts, the tile and column grids with
    their labels, spaces tinted and labeled, overhead and underfloor pathways, clearance zones,
    racks colored by ``role``, ``group`` or ``status`` with their front marked and their grid
    location, aisle widths, ``candidates`` from ``capacity``, problems outlined, a north arrow
    and a scale bar. ``show`` limits the racks drawn (``layout.select(...)``).

    Perforated tiles and power pathways are drawn when the layout has them. ``routes`` (from
    ``spaces.routes``) are drawn with their lengths, ``drops`` marks where racks meet their
    pathways, ``dimensions`` places each row from the walls, ``hierarchy`` draws an arrow from
    each space to the space it is cabled from, and ``labels`` ``"identifier"`` names racks by
    their TIA-606 identifier (``1DC.AJ06``) instead of the grid location. ``title`` replaces
    the layout's name as the drawing's title. ``sections`` marks section lines, each a
    ``spaces.hall.SectionLine``, with bubbles and arrows the way it looks, and ``elevations``
    marks row elevations (``spaces.hall.ElevationMark``) in front of (or behind) their rows.
    Coordination zones and aisle containment (with its doors) are drawn when the layout has
    them. ``coverage`` is a radio coverage heat map to lay over the spaces, from
    ``network.wireless.heatmap.heat_layer`` worked out on the same floor.
    With ``outlets``, the layout's telecommunications outlets (``cabling.horizontal``) are
    drawn as the TIA triangle, point down, with their tags: in a square for a floor box and
    in a circle at a ceiling, and consolidation points as a diamond marked CP, each ringed in
    red when ``cabling.horizontal.check`` flags it. ``links`` draws each horizontal link's
    estimated path in plan (``cabling.horizontal.links``), from its outlet to its room.
    With ``devices``, the devices at outlets (``cabling.devices``) are drawn: an access point
    (``network.wireless.wifi``) as a ring marked AP, any other device as a square marked
    with its kind's letter, each tethered to its outlet by a dashed line and ringed in red
    when ``cabling.devices.check`` flags it. With ``pathway_items``, the horizontal pathway's
    drops, sleeves, slots, cores, poke-throughs, surface raceway and pull boxes
    (``pathways.drops``) are drawn, ringed in red when ``pathways.drops.check`` flags them.
    With ``barriers``, fire-rated walls and floors (``pathways.firestop``) are drawn with their
    ratings, and each penetration as a diamond marked FS, ringed when it has no opening.
    With ``bonding``, the busbars and bonding conductors (``spaces.bonding``) are drawn, with
    each conductor's size, and what ``spaces.bonding.plan_check`` flags is ringed in red.
    With ``entrance``, the entrance conduits, primary protectors and demarcation points
    (``spaces.entrance``) are drawn, ringed in red when ``spaces.entrance.check`` flags them.
    With ``enclosures``, splice closures, TEs and ZDAs (``cabling.enclosures``) are drawn with
    their use against their capacity, ringed in red when ``cabling.enclosures.check`` flags them.
    With ``sizing``, each telecommunications room, TE, equipment or entrance room that
    ``spaces.sizing.check`` finds too small, or serving too much, is outlined in red with what
    it needs. With ``risers``, the backbone risers (``spaces.backbone.Riser``) are drawn with
    their pathways. ``spaces_by`` ``"use"`` colors the spaces by what they are for
    (``spaces.uses``) and ``"tenant"`` by whose they are, each labeled in its middle, with the
    colors in the legend.

    Parameters
    ----------
    layout
        The floor layout.
    color_by
        ``role``, ``group`` or ``status``.
    clearances
        Whether to draw the clearance zones.
    candidates
        Rows from ``capacity`` to draw.
    show
        The racks to draw; all by default.
    problems
        Whether to outline problems.
    routes
        Routes from ``spaces.routes`` to draw.
    drops
        Whether to mark where racks meet their pathways.
    dimensions
        Whether to place each row from the walls.
    hierarchy
        Whether to draw an arrow from each space to the space it is cabled from.
    labels
        ``location`` or ``identifier``.
    title
        The title; the layout's name by default.
    sections
        Section lines to mark.
    elevations
        Row elevations to mark.
    coverage
        A coverage heat map to lay over the spaces.
    outlets
        Whether to draw the outlets.
    links
        Whether to draw the horizontal links' estimated paths.
    devices
        Whether to draw the devices at outlets.
    pathway_items
        Whether to draw the horizontal pathway's drops, sleeves, raceway and pull boxes.
    barriers
        Whether to draw fire-rated barriers and their penetrations.
    bonding
        Whether to draw the busbars and bonding conductors.
    entrance
        Whether to draw the entrance conduits, protectors and demarcation points.
    enclosures
        Whether to draw the splice closures, TEs and ZDAs.
    sizing
        Whether to outline the telecommunications spaces too small for what they serve.
    risers
        Whether to draw the backbone risers.
    spaces_by
        ``kind``, ``use`` or ``tenant``.
    avoid
        Boxes, such as furniture, that a room's label stays clear of where it can. By use or by
        tenant only.
    grouped
        Whether what belongs together is a ``Group`` (``draw.parts``): a space and its name, a rack
        and its front, a row of racks (``PlacedRack.group``), a pathway with its runs, fittings
        and tag. Without it every shape stands on its own, for code that moves or replaces some.

    Returns
    -------
    Drawing
        The floor plan, in mm.
    """
    if spaces_by not in ("kind", "use", "tenant"):
        raise LayoutError(f"Spaces are colored by kind, use or tenant, not “{spaces_by}”.")
    fl = layout.floor
    x0, y0, x1, y1 = fl.bounds
    font = 180.0
    d = Drawing(units="mm", font=font, stroke=6.0, styles=dict(_PLAN_STYLES),
                layers=standard_layers(), title=title or layout.name or fl.name,
                desc=f"Floor plan of {fl.name}: {len(layout.racks)} racks.")  # fmt: skip
    d.add(Polygon(fl.outline, style="floor"))
    from .keys import keepout_key, part_key, pathway_key, rack_key, row_key, run_key, space_key

    ids = _IfcIds(layout)
    parts: list[tuple[Meta, str, list]] = []  # what each part is, its title and its items
    rows: dict[str, list] = {}
    racked: dict[str, list] = {}
    looks = _space_looks(layout, spaces_by)
    for s, (key, fill, said) in zip(layout.spaces, looks, strict=True):
        d.styles[key] = Style(fill=fill, stroke="#9b9a93", width=10.0,
                              dash=spaces_by == "kind", layer="spaces")  # fmt: skip
        d.add(Polygon(s.outline, style=key,
                      title=f"{s.abbreviation if spaces_by == 'kind' else said} {s.name}",
                      meta=ids.meta(space_key(s), "space")))  # fmt: skip
        parts.append((d.items[-1].meta, d.items[-1].title, d.items[-1:]))
    if coverage is not None:
        d.add(coverage)
    for g in fl.grids:
        xs, ys = g.lines(fl.bounds)
        if g.kind == "tiles":
            for _, x in xs:
                for lo, hi in line_spans(fl.outline, x, True):
                    d.add(Line(x, lo, x, hi, style="tile"))
            for _, y in ys:
                for lo, hi in line_spans(fl.outline, y, False):
                    d.add(Line(lo, y, hi, y, style="tile"))
            for i, x in xs[:-1]:
                d.add(Text(x + g.pitch_mm / 2, y0 - 250, g.x_label(i), 140, style="tile-label"))
            for j, y in ys[:-1]:
                d.add(Text(x0 - 250, y + g.py / 2, g.y_label(j), 140, style="tile-label"))
    busy = [*avoid, *(p.box_mm for p in layout.racks)] if spaces_by != "kind" else []
    if busy:  # and the doors' numbers
        busy += [grow_box(bounding_box(k.outline), 420.0) for k in fl.keepouts if k.kind == "door"]
    named: list[Box] = []  # where the spaces' names are written
    for (_, _, its), s, (_, _, said) in zip(parts, layout.spaces, looks, strict=True):
        at = len(d.items)
        if spaces_by != "kind":
            _room_label(d, s, said, busy)
            its += d.items[at:]
            continue
        bx = bounding_box(s.outline)
        name = f"{s.abbreviation} · {s.name}" + (f", {s.block}" if s.block else "")
        d.add(Text(bx[0] + 150, bx[1] + 220, name, 200, anchor="start",
                   style="space-label"))  # fmt: skip
        named.append((bx[0] + 150, bx[1] + 120, bx[0] + 150 + text_width(name, 200), bx[1] + 620))
        d.add(Text(bx[0] + 150, bx[1] + 470, f"{s.area_m2:g} m²", 160, anchor="start",
                   style="note"))  # fmt: skip
        its += d.items[at:]
    racks = layout.racks if show is None else show
    if clearances:
        for p in racks:
            for _, z in p.zones():
                d.add(Rect(z[0], z[1], z[2] - z[0], z[3] - z[1], style="clearance"))
    g0 = fl.tiles
    if g0:
        for px, py in layout.perforated:
            tx, ty = g0.snap(px - g0.pitch_mm / 2, 0), g0.snap(py - g0.py / 2, 1)
            d.add(Rect(tx + 15, ty + 15, g0.pitch_mm - 30, g0.py - 30, style="perforated",
                       title=f"Perforated tile {g0.location(px, py)}"))  # fmt: skip
            for u in (0.25, 0.5, 0.75):
                for v in (0.25, 0.5, 0.75):
                    d.add(Circle(tx + u * g0.pitch_mm, ty + v * g0.py, 28, style="perforation"))
    ways: dict[str, list] = {}
    for w in layout.pathways:
        if w.kind == "underfloor":
            at = len(d.items)
            style = "power" if w.service == "power" else w.kind
            for n, pb in enumerate(w.boxes(), 1):
                d.add(Rect(pb[0], pb[1], pb[2] - pb[0], pb[3] - pb[1], style=style, title=w.name,
                           meta=ids.meta(run_key(w, n), "pathway")))  # fmt: skip
            ways[w.name] = d.items[at:]
    _runs(d, layout, below=True)
    if layout.racking:
        d.styles["keepout-racking-post"] = Style(layer="spaces/racking", fill="#495057",
                                                 stroke=INK, width=8.0)  # fmt: skip
    reserved = any(k.kind == "reserved" for k in fl.keepouts)
    if reserved:
        d.styles["keepout-reserved"] = Style(layer="spaces/reserved", fill="#fde8c8",
                                             stroke="#b45309", width=16.0)  # fmt: skip
        d.styles["reserved-label"] = Style(layer="reserved-areas", color="#7c3a03")
        d.layers["reserved-areas"] = Layer(label="Reserved areas")
    rear = any(k.kind == "rear-door" for k in fl.keepouts)
    if rear:
        d.styles["keepout-rear-door"] = Style(layer="spaces/keepouts", fill="#b2d8bb",
                                              stroke="#2b8a3e", width=8.0)  # fmt: skip
    # A wall or a duct can run on through the building: of one room, draw what is by it.
    near = grow_box(fl.bounds, _BY_ROOM_MM) if layout.building and layout.building.room else None
    for k in sorted(fl.keepouts, key=lambda k: k.kind == "door"):  # doors go over their walls
        if k.kind == "door" and k.on_floor:
            _doorway(d, k, fl.bounds, ids.meta(keepout_key(k), "keepout"))
            continue
        style = f"keepout-{k.kind}" if f"keepout-{k.kind}" in d.styles else "keepout"
        if not k.on_floor:
            style = "keepout-overhead"
        shown = tuple(clip_to_box(k.outline, near)) if near else k.outline
        shown = shown or k.outline
        d.add(Polygon(shown, style=style, title=k.name,
                      meta=ids.meta(keepout_key(k), "keepout")))  # fmt: skip
        parts.append((d.items[-1].meta, k.name, d.items[-1:]))
        if not k.on_floor or k.kind == "reserved":  # these are named last, over the trays
            continue
        bx = bounding_box(shown)
        kw, kh = bx[2] - bx[0], bx[3] - bx[1]
        size = fit_size(k.name, 150, max(kw, kh) * 0.9, smallest=70)
        if size and min(kw, kh) > size * 1.4:
            d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, k.name, size,
                       rotate=90.0 if kh > kw else 0.0, style="keepout-label"))  # fmt: skip
            parts[-1][2].append(d.items[-1])
    drawn_joints = _joints(d, layout)
    for g in fl.grids:
        if g.kind != "columns":
            continue
        xs, ys = g.lines(fl.bounds)
        for i, x in xs:
            d.add(Line(x, y0 - 900, x, y1, style="column-grid"))
            d.add(Circle(x, y0 - 1150, 250, style="column-bubble"))
            d.add(Text(x, y0 - 1150, g.x_label(i), 220, style="title", layer="grid/labels"))
        for j, y in ys:
            d.add(Line(x0 - 900, y, x1, y, style="column-grid"))
            d.add(Circle(x0 - 1150, y, 250, style="column-bubble"))
            d.add(Text(x0 - 1150, y, g.y_label(j), 220, style="title", layer="grid/labels"))
    for c in candidates or ():
        for b in c.boxes():
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="candidate"))
        (ax, ay), (bx_, by_) = c.front
        d.add(Line(ax, ay, bx_, by_, style="candidate-front"))
        mid = c.y_mm - c.depth_mm / 2 if c.facing in ("south", "east") else c.y_mm + c.depth_mm / 2
        if c.axis == "x":
            d.add(Text(c.x1_mm + 150, mid, f"{c.count} × {c.facing}", 150, anchor="start",
                       style="candidate-label"))  # fmt: skip
        else:
            d.add(Text(mid, c.x1_mm + 220, f"{c.count} × {c.facing}", 150,
                       style="candidate-label"))  # fmt: skip
    flagged = {i for pr in layout.check() if not pr.warning for i in pr.refs} if problems else set()
    for i, p in enumerate(layout.racks):
        if show is not None and p not in show:
            continue
        b = p.box_mm
        color = None
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag:
            color = tag.color
        elif color_by == "status":
            color = _STATUS_COLORS[p.status]
        key = f"rack-{color.lstrip('#')}" if color else "rack"
        if color:
            d.styles[key] = Style(fill=color, stroke=INK, width=10.0, layer="equipment")
        at = len(d.items)
        label = (p.rack.name or layout.identifier(p)) if labels == "identifier" else layout.label(p)
        d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=key,
                   title=f"{label} · {p.rack.rack_type.model} · {p.status}",
                   meta=ids.meta(rack_key(layout, p), "rack",
                                 named=bool(p.facility_id or p.rack.name
                                            or p.source_id.startswith("ifc:")))))  # fmt: skip
        (ax, ay), (bx_, by_) = p.front_edge
        d.add(Line(ax, ay, bx_, by_, style="rack-front"))
        rw, rh = b[2] - b[0], b[3] - b[1]
        size = fit_size(label, 150, min(rw, rh) * 0.9 if rw < rh else rw * 0.9, smallest=60)
        rot = 90.0 if rh > rw else 0.0
        if size:
            d.add(Text((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, label, size, rotate=rot,
                       style="rack-label"))  # fmt: skip
        its = d.items[at:]
        parts.append((its[0].meta, its[0].title, its))
        if i in flagged:  # a mark over the rack, not a part of it
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="problem"))
        racked[rack_key(layout, p)] = its
        if p.group:
            rows.setdefault(p.group.name, []).extend(its)
    runs, slants, fittings = _swept_outlines(layout)
    drawn: set[str] = set()
    groups: dict[str, list[PlacedRack]] = {}
    for p in racks:
        if p.group:
            groups.setdefault(p.group.name, []).append(p)
    for name, ps in groups.items():
        bx = (min(p.box_mm[0] for p in ps), min(p.box_mm[1] for p in ps),
              max(p.box_mm[2] for p in ps), max(p.box_mm[3] for p in ps))  # fmt: skip
        if bx[2] - bx[0] >= bx[3] - bx[1]:  # its name goes before it, at the end of this function
            mid = (bx[1] + bx[3]) / 2
            named.append((bx[0] - 120 - text_width(name, 170), mid - 85, bx[0] - 120, mid + 85))
    for w in layout.pathways:  # overhead ones over the racks, outlined; every one labeled
        at = len(d.items)
        if w.kind == "overhead":
            style = "power" if w.service == "power" else "overhead"
            for n, plain in enumerate(w.boxes(), 1):
                meta = ids.meta(run_key(w, n), "pathway")
                if (w.name, n) in slants:  # a run at an angle to the walls
                    d.add(Polygon(_band(*slants[w.name, n]), style=style, title=w.name, meta=meta))
                    continue
                pb = runs.get((w.name, n), plain)  # trimmed to the fittings at its ends
                d.add(Rect(pb[0], pb[1], pb[2] - pb[0], pb[3] - pb[1], style=style, title=w.name,
                           meta=meta))  # fmt: skip
            for key, name, outline in fittings:  # swept round their inside radius
                if name == w.name and key not in drawn:
                    drawn.add(key)
                    d.add(Polygon(outline, style=style, title=f"{w.name}: {key}"))
                    if key.startswith("riser:"):  # crossed, as a shaft is
                        c1, c2, c3, c4 = outline
                        d.add(Line(*c1, *c3, style=style), Line(*c2, *c4, style=style))
        (ax, ay), (bx_, by_) = w.points[-2], w.points[-1]
        text = f"{w.name} · {_size_label(w)} · {w.elevation_mm:g} AFF"
        if w.foot_mm is not None:
            text += f", from {w.foot_mm:g}"
        tw, th = text_width(text, 120) + 120, 220
        if ay == by_:  # along x: a tag over the band, at its end
            tx = bx_ - tw if bx_ >= ax else bx_
            # else the nearest place along the run clear of the spaces' and rows' names
            shut = [q for q in named if q[1] < by_ + th / 2 and q[3] > by_ - th / 2]
            places = [tx, *(v for q in shut for v in (q[2] + 60, q[0] - 60 - tw))]
            clear = [v for v in places if min(ax, bx_) <= v <= max(ax, bx_) - tw
                     and not any(q[0] < v + tw and q[2] > v for q in shut)]  # fmt: skip
            tx = min(clear, key=lambda v: abs(v - tx), default=tx)
            d.add(Rect(tx, by_ - th / 2, tw, th, rx=40, style="pathway-tag"))
            d.add(Text(tx + 60, by_, text, 120, anchor="start", style="pathway-label"))
        else:  # along y: a tag over the band, at its end, read upward
            ty = by_ if by_ >= ay else by_ + tw
            d.add(Rect(bx_ - th / 2, ty - tw, th, tw, rx=40, style="pathway-tag"))
            d.add(Text(bx_, ty - 60, text, 120, anchor="start", rotate=90.0,
                       style="pathway-label"))  # fmt: skip
        ways.setdefault(w.name, []).extend(d.items[at:])
    if links and layout.outlets:
        from ..cabling.horizontal import links as find_links
        from .keys import link_key

        for lk in find_links(layout):
            pts = [(x, y) for x, y, _ in lk.points_mm]
            plan = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
            if len(plan) > 1:
                d.add(Polyline(tuple(plan), style="link",
                               meta=Meta.of(link_key(lk.panel_port), "cable", outlet=lk.outlet),
                               title=f"{lk.panel_port} to {lk.outlet} jack {lk.jack}: "
                                     f"about {lk.length_m:g} m"))  # fmt: skip
    if pathway_items and layout.pathway_items:
        _pathway_items(d, layout, problems)
    if barriers and layout.barriers:
        _barriers(d, layout, problems)
    if sizing:
        _sizing(d, layout)
    if risers and layout.risers:
        _risers(d, layout)
    if enclosures and layout.enclosures:
        _enclosures(d, layout, problems)
    if entrance and layout.entrance:
        _entrance(d, layout, problems)
    if bonding and layout.bonding:
        _bonding(d, layout, problems)
    if outlets and (layout.outlets or layout.consolidation_points):
        _outlets(d, layout, problems)
    if devices and layout.devices:
        _devices(d, layout, problems)
    if drops:
        from .routes import drops as find_drops

        for dr in find_drops(layout):
            if show is None or layout.racks[dr.rack] in show:
                d.add(Circle(*dr.point, 60, style="drop",
                             title=f"{layout.label(layout.racks[dr.rack])} drops from "
                                   f"{dr.pathway}, {dr.vertical_mm:g} mm"))  # fmt: skip
    for n, r in enumerate(routes or ()):
        key = f"route-{n % len(ROUTE_COLORS)}"
        d.styles[key] = Style(stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)], width=45.0,
                              layer="cabling")  # fmt: skip
        d.add(Polyline(r.points, style=key,
                       title=f"{layout.label(layout.racks[r.a])} to "
                             f"{layout.label(layout.racks[r.b])}: {r.length_m:g} m"))  # fmt: skip
        b = layout.racks[r.a].box_mm
        text = fmt(r.length_m, "length_m", places=1)
        tw = text_width(text, 130) + 80
        cx, ty = (b[0] + b[2]) / 2, b[1] - 170  # a tag just north of the rack
        d.add(Rect(cx - tw / 2, ty - 110, tw, 220, rx=40, style=f"{key}-tag"))
        d.styles[f"{key}-tag"] = Style(fill="#ffffff", stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)],
                                       width=14.0, layer="cabling/labels")  # fmt: skip
        d.add(Text(cx, ty, text, 130, style="route-label"))
    _coordination(d, layout, sections or (), elevations or ())
    if hierarchy:
        for sp in layout.spaces:
            if sp.served_by is None:
                continue
            a, b = bounding_box(sp.outline), bounding_box(sp.served_by.outline)
            text = f"{sp.served_by.abbreviation} → {sp.abbreviation}"
            ox = min(a[2], b[2]) - max(a[0], b[0])  # overlap along x and along y
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if abs(oy) < 1 and ox > 0:  # one above the other: an arrow across their edge
                mx, ey = (max(a[0], b[0]) + min(a[2], b[2])) / 2, max(a[1], b[1])
                sgn = 1 if a[1] >= b[3] - 1 else -1
                d.add(Line(mx, ey - sgn * 600, mx, ey + sgn * 600, arrow="end", style="hierarchy"))
                d.add(Text(mx + 150, ey, text, 160, anchor="start", style="hierarchy-label"))
            elif abs(ox) < 1 and oy > 0:  # side by side
                my, ex = (max(a[1], b[1]) + min(a[3], b[3])) / 2, max(a[0], b[0])
                sgn = 1 if a[0] >= b[2] - 1 else -1
                d.add(Line(ex - sgn * 600, my, ex + sgn * 600, my, arrow="end", style="hierarchy"))
                d.add(Text(ex, my - 200, text, 160, style="hierarchy-label"))
            else:  # apart, or one inside the other: center to center
                ca = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
                cb = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                d.add(Line(*cb, *ca, arrow="end", style="hierarchy"))
                d.add(Text((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2 - 160, text, 160,
                           style="hierarchy-label"))  # fmt: skip
    if dimensions:
        rows_: dict[str, list[PlacedRack]] = {}
        for p in racks:
            if p.group and p.facing in ("north", "south"):
                rows_.setdefault(p.group.name, []).append(p)
        for ps in rows_.values():
            bx = (min(p.box_mm[0] for p in ps), min(p.box_mm[1] for p in ps),
                  max(p.box_mm[2] for p in ps), max(p.box_mm[3] for p in ps))  # fmt: skip
            front = bx[3] if ps[0].facing == "south" else bx[1]
            yy = bx[1] + 250
            if bx[0] > x0:
                d.add(Dim(x0, yy, bx[0], yy, f"{bx[0] - x0:g}", 0, layer="equipment/dimensions"))
            if bx[2] < x1:
                d.add(Dim(bx[2], yy, x1, yy, f"{x1 - bx[2]:g}", 0, layer="equipment/dimensions"))
            d.add(
                Dim(
                    bx[2] + 150,
                    y0,
                    bx[2] + 150,
                    front,
                    f"{front - y0:g}",
                    0,
                    vertical=True,
                    layer="equipment/dimensions",
                )
            )
    swung = _swings(layout)
    for one, two, kind, width, box in layout.aisles():
        off = box[2] + max(400, swung.get((one, two), 0) + 200)  # past the containment's open doors
        d.add(
            Dim(
                off,
                box[1],
                off,
                box[3],
                f"{width:g}",
                0,
                vertical=True,
                layer="spaces/dimensions",
            )
        )
        d.add(Text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2,
                   f"{kind.upper()} AISLE · {width / 1000:g} m", 170,
                   style=f"{kind}-aisle-label"))  # fmt: skip
    for name, ps in groups.items():
        bx = (min(p.box_mm[0] for p in ps), min(p.box_mm[1] for p in ps),
              max(p.box_mm[2] for p in ps), max(p.box_mm[3] for p in ps))  # fmt: skip
        if bx[2] - bx[0] >= bx[3] - bx[1]:
            d.add(Text(bx[0] - 120, (bx[1] + bx[3]) / 2, name, 170, anchor="end",
                       style="row-label"))  # fmt: skip
        else:
            d.add(Text((bx[0] + bx[2]) / 2, bx[1] - 160, name, 170, style="row-label"))
        rows[name].append(d.items[-1])
    # dimensions, north arrow, scale bar and title
    d.add(Dim(x0, y1, x1, y1, f"{x1 - x0:g}", -900, layer="spaces/dimensions"))
    d.add(Dim(x1, y0, x1, y1, f"{y1 - y0:g}", 900, vertical=True, layer="spaces/dimensions"))
    nx, ny = x1 + 1600, y0 + 300
    d.add_page_part("north-arrow",
                    Polygon(((nx, ny - 450), (nx + 220, ny + 250), (nx, ny + 120),
                             (nx - 220, ny + 250)), style="north"),
                    Text(nx, ny + 500, "N", 260, style="title"))  # fmt: skip
    # legend, under the north arrow
    keys: list[tuple[str, str]] = []
    seen = set()
    for p in racks:
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag and tag.name not in seen:
            seen.add(tag.name)
            keys.append((f"rack-{tag.color.lstrip('#')}", tag.name))
        elif color_by == "status" and p.status not in seen:
            seen.add(p.status)
            keys.append((f"rack-{_STATUS_COLORS[p.status].lstrip('#')}", p.status.capitalize()))
    if spaces_by != "kind":
        keys += sorted({(key, said) for key, _, said in _legend(layout, looks, spaces_by)},
                       key=lambda k: k[1])  # fmt: skip
    if clearances and any(p.clearance for p in racks):
        keys.append(("clearance", "Clearance"))
    kinds = {w.kind for w in layout.pathways}
    keys += [(k, f"{k.capitalize()} pathway") for k in ("overhead", "underfloor") if k in kinds]
    if any(k.kind == "working-space" for k in fl.keepouts):
        keys.append(("keepout-working-space", "Electrical working space"))
    if any(k.on_floor and k.kind == "door" for k in fl.keepouts):
        keys += dict.fromkeys(_door_keys([k for k in fl.keepouts
                                          if k.on_floor and k.kind == "door"]))  # fmt: skip
    if any(k.on_floor and k.kind not in ("door", "racking-post", "rear-door", "reserved")
           for k in fl.keepouts):  # fmt: skip
        keys.append(("keepout", "Keepout"))
    keys += drawn_joints
    if reserved:
        keys.append(("keepout-reserved", "Reserved area"))
    if rear:
        keys.append(("keepout-rear-door", "Rear door"))
    if layout.racking:
        keys += [("keepout-racking-post", "Racking post"), ("racking-beam", "Racking beam")]
    keys += [(f"service-{k}-below", f"{_SERVICE_LOOKS[k][1]} under the floor") if low else
             (f"service-{k}", _SERVICE_LOOKS[k][1])
             for k, low in dict.fromkeys((r.kind, r.elevation_mm < 0)
                                         for r in layout.service_runs)]  # fmt: skip
    if any(f.kind == "valve" for f in layout.service_fittings):
        keys.append(("pipe-valve", "Shutoff valve at a coolant main"))
    if layout.tap_boxes:
        keys.append(("tap-box", "Tap box under a busway"))
    if layout.backboards:
        keys.append(("backboard", "Plywood backboard"))
    if _roof_openings(layout):
        keys.append(("rack-opening", "Opening in a cabinet's roof"))
    if any(not k.on_floor for k in fl.keepouts):
        keys.append(("keepout-overhead", "Overhead keepout"))
    for kind in dict.fromkeys(z.kind for z in layout.zones):
        keys.append((f"zone-{kind}", f"{_zone_label(kind)} zone"))
    if layout.containment:
        from .containment import closures

        closed = closures(layout)
        for kind, look in (("cold", "containment"), ("hot", "containment-hot")):
            if any(c.containment.kind == kind for c in closed):
                keys.append((look, f"Contained {kind} aisle"))
        if any(c.containment.doors for c in closed):
            keys.append(("containment-door", "Containment door"))
        if any(c.blanks for c in closed):
            keys.append(("containment-blank", "Blanking panel"))
    if candidates:
        keys.append(("candidate", "Possible rack position"))
    if layout.perforated:
        keys.append(("perforated", "Perforated tile"))
    if any(w.service == "power" for w in layout.pathways):
        keys.append(("power", "Power pathway"))
    if drops:
        keys.append(("drop", "Drop-out"))
    if flagged:
        keys.append(("problem", "Problem (see check)"))
    ly = y0 + 1400
    for style, name in keys:
        d.add_page_part("legend", Rect(nx - 220, ly, 440, 260, style=style, layer="notes"),
                        Text(nx + 380, ly + 130, name, 150, anchor="start",
                             style="note"))  # fmt: skip
        ly += 420
    _reserved_names(d, layout)
    sx, sy = x0, y1 + 1700
    for i in range(5):
        d.add_page_part("scale-bar",
                        Rect(sx + i * 1000, sy, 1000, 120,
                             style="scale-dark" if i % 2 == 0 else "scale-light"),
                        Text(sx + i * 1000, sy + 300, f"{i}", 140, style="note"))  # fmt: skip
    d.add_page_part("scale-bar", Text(sx + 5000, sy + 300, "5 m", 140, style="note"))
    heading = title or layout.name or fl.name
    top = y0 - 1900 if any(g.kind == "columns" for g in fl.grids) else y0 - 700
    d.add_page_part("title", Text(x0, top, heading, 320, anchor="start", style="title"))
    st = fl.structure
    info = (f"Floor {fl.area_m2:g} m² gross, {fl.net_area_m2:g} m² net · rated "
            f"{st.distributed_kn_m2:g} kN/m²"
            + (f" · raised floor {st.raised_floor_mm:g} mm" if st.raised_floor_mm else "")
            + f" · ceiling {fl.ceiling_mm:g} mm")  # fmt: skip
    d.add(Text(x0 + 6000, y1 + 1760, info, 150, anchor="start", style="note"))
    if grouped:
        parts += [(Meta.of(row_key(name), "row"), name, its) for name, its in rows.items()]
        parts += [(Meta.of(part_key(space_key(s), "contents", 1), "contents"), s.name,
                   _racks_in(layout, s, racked, rows)) for s in layout.spaces]  # fmt: skip
        parts += [(Meta.of(pathway_key(w), "pathway-run"), w.name, ways[w.name])
                  for w in layout.pathways]  # fmt: skip
        d.items[:] = bundle(d.items, parts)
    if routes:  # the cables lie along the trays: no tray's tag stays under them
        half = 45.0 / 2
        over = [(min(ax, bx) - half, min(ay, by) - half, max(ax, bx) + half, max(ay, by) + half)
                for r in routes for (ax, ay), (bx, by) in pairwise(r.points)]  # fmt: skip
        clear_tags(d, over, 120.0, (x0, y0, x1, y1))
    return d.fit(300)
