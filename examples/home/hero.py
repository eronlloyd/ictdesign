"""The home page's hero drawing: a backbone tray run over a row of eight cabinets, in 3D, with
what the model knows about it drawn over the top.

The layout is modeled once: eight cabinets, a main distribution area (MDA), a ladder tray
along the row's front, a wider spine and feed to the MDA, and a fiber and a copper bundle
from each cabinet to the MDA. ``route_cables`` routes them through the trays, and the
drawing is that model:

- the 3D view (``ifc.view.model_view``) of its IFC model, colored by the style file's
  materials;
- the cable bundles, each on its route, through the sweeps and over the waterfalls, sized by
  its diameter;
- the tray fill along every stretch, as panels standing on the tray as high as it is full,
  against the 25 % target;
- callouts for a sweep's radius against the cables' least bend radius, the supports' spacing
  against the tray's span, a drop's cables and lengths, and the dense stretch the fill check
  found, placed clear of each other with leaders (``draw.labels.place_labels``);
- a legend of the style file's renderers and the run's numbers, in the open corner.

Each part carries its kind and data, and a style file (``hero-light.toml`` or
``hero-dark.toml``, beside this script) gives it its look, so the same drawing is drawn for
the docs' light and dark themes.

    python examples/home/hero.py out/   # writes hero-light.svg and hero-dark.svg
"""

import math
import sys
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Drawing, Layer, Meta, Polygon, Polyline, Rect, Text, svg_file
from ictdesign.draw.labels import Label, place_labels
from ictdesign.draw.layout import open_corner
from ictdesign.draw.styles import apply_style, legend, load_style
from ictdesign.draw.text import text_width
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.pathways.components import components
from ictdesign.pathways.routing import Cable, bend_radius, route_cables
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

HERE = Path(__file__).resolve().parent
AZIMUTH_DEG, ELEVATION_DEG = 38.0, 42.0  # a high, bird's-eye view into the tray
TRAY_Z_MM = 2700.0  # the trays' underside, above the floor
ROW_TRAY = "generic:ladder-12x4"
ROW_WIDTH_MM = 304.8  # 12 in
CEILING_MM = 4000.0
SPINE_TRAY = "generic:ladder-18x4"
LIP_MM = 100.0  # the waterfall's lip, from the tray's edge to the cabinet's face
FILL_MM_PER_PCT = 22.0  # how tall a fill panel stands for each percent of fill
TARGET_PCT = 25.0  # the fill kept for the initial installation, as the fill check has it
TEXT_MM = 190.0
# the drawing's layers, bottom to top, so a reader can turn the analysis off in Inkscape
LAYERS = {"ground": "Floor", "0": "Model", "analysis": "Tray fill", "cables": "Cables",
          "labels": "Callouts", "legend": "Legend"}  # fmt: skip
GROUND_MM = (700.0, 500.0, 9700.0, 3400.0)  # the floor drawn under the equipment


def hall():
    """The layout and its routed cables."""
    lay = Layout(Floor("Hall 1", rect(600, 600, 9700, 3400), ceiling_mm=CEILING_MM))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for i in range(8):
        lay.place(Rack(cabinet, name=f"A{i + 1:02d}"), 1200 + i * 600, 2000)
    feed_y = 1135.0
    lay.place(Rack(cabinet, name="MDA"), 8400, feed_y - 300, facing="west")
    half = ROW_WIDTH_MM / 2
    row_y = 2000 + cabinet.outer_depth_mm - (half + LIP_MM)  # the waterfall's lip at the face
    lay.pathways += [
        Pathway("Row A", ((900, row_y), (7000, row_y)), ROW_WIDTH_MM, TRAY_Z_MM,
                product=ROW_TRAY),
        Pathway("Spine", ((7000, row_y), (7000, feed_y)), 457.2, TRAY_Z_MM, product=SPINE_TRAY),
        Pathway("MDA feed", ((7000, feed_y), (8400 - LIP_MM, feed_y)), 457.2, TRAY_Z_MM,
                product=SPINE_TRAY),
    ]  # fmt: skip
    cables = []
    for p in lay.racks:
        name = p.rack.name
        if name != "MDA":
            cables.append(Cable(f"{name}-F", name, "MDA", CableLine.of("fiber-osp", 2), slack_m=3))
            cables.append(Cable(f"{name}-C", name, "MDA", CableLine.of("cat6a", 24), slack_m=3))
    return lay, route_cables(lay, cables)


def _offset(points, d):
    """``points`` moved ``d`` to their left (plan y runs south), corners mitered."""
    out = []
    for i, (x, y) in enumerate(points):
        normals = []
        pairs = []
        if i:
            pairs.append((points[i - 1], points[i]))
        if i + 1 < len(points):
            pairs.append((points[i], points[i + 1]))
        for a, b in pairs:
            if a != b:
                n = math.dist(a, b)
                normals.append(((b[1] - a[1]) / n, -(b[0] - a[0]) / n))
        nx, ny = sum(n[0] for n in normals), sum(n[1] for n in normals)
        k = math.hypot(nx, ny) or 1.0
        nx, ny = nx / k, ny / k
        cos = normals[0][0] * nx + normals[0][1] * ny
        out.append((x + nx * d / cos, y + ny * d / cos))
    return out


def _sweep(points, radii):
    """``points`` with each inside corner swept round at its radius from ``radii`` (a
    function of the corner's index and its turn, +1 left and -1 right)."""
    out = [points[0]]
    for i in range(1, len(points) - 1):
        a, b, c = points[i - 1], points[i], points[i + 1]
        v1, v2 = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        turn = v1[0] * v2[1] - v1[1] * v2[0]
        if not l1 or not l2 or abs(turn) < 1e-6 * l1 * l2:
            out.append(b)
            continue
        angle = math.pi - math.acos(
            max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))
        )
        r = radii(i, 1 if turn > 0 else -1)
        t = min(r * math.tan(angle / 2), l1, l2)
        p1 = (b[0] + v1[0] / l1 * t, b[1] + v1[1] / l1 * t)
        p2 = (b[0] + v2[0] / l2 * t, b[1] + v2[1] / l2 * t)
        # the arc's center, r from both tangent points, inside the turn
        bis = ((v1[0] / l1 + v2[0] / l2), (v1[1] / l1 + v2[1] / l2))
        bl = math.hypot(*bis)
        dc = math.hypot(t, r)
        cx, cy = b[0] + bis[0] / bl * dc, b[1] + bis[1] / bl * dc
        a0 = math.atan2(p1[1] - cy, p1[0] - cx)
        a1 = math.atan2(p2[1] - cy, p2[0] - cx)
        sweep = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        steps = 12
        for k in range(steps + 1):
            a = a0 + sweep * k / steps
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    out.append(points[-1])
    return out


def _bundle_od(line: CableLine) -> float:
    """A bundle's diameter: its cables packed round (about 1.15 × √n × each one's)."""
    return line.od_mm * (1.0 if line.count == 1 else 1.15 * math.sqrt(line.count))


def hero(
    theme: str = "light", *, azimuth_deg: float = AZIMUTH_DEG, elevation_deg: float = ELEVATION_DEG
) -> Drawing:
    """The drawing, in the look of ``hero-<theme>.toml``, seen from ``azimuth_deg`` east of
    south and ``elevation_deg`` above the floor."""
    sheet = load_style(HERE / f"hero-{theme}.toml")
    lay, plan = hall()
    parts = components(lay)
    to_view = projection(azimuth_deg, elevation_deg, plan=True)

    def view(x, y, z):
        u, v, _ = to_view((x, y, z))
        return u, v

    model = ifc_model(lay)
    # the floor is drawn as a ground plane of its own, on a layer the legend may sit over
    model = replace(model, spaces=[])
    d = model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False,
                   style=sheet, title="A backbone tray run, from the model")  # fmt: skip
    x0, y0, x1, y1 = GROUND_MM
    d.items.insert(0, Polygon(tuple(view(x, y, 0.0) for x, y in ((x0, y0), (x1, y0), (x1, y1),
                                                                 (x0, y1))),
                              style="ground", layer="ground"))  # fmt: skip
    d.layers.update({name: Layer(label=label) for name, label in LAYERS.items()})
    racks = {p.rack.name: p for p in lay.racks}
    bends = {c.points[0][:2]: c for c in parts if c.kind == "bend"}
    widths = {w.name: w.width_mm for w in lay.pathways}

    # the tray fill: a panel on the far rail of each stretch, as tall as the stretch is full
    far = {"Row A": -1, "Spine": 1, "MDA feed": -1}  # the far rail: north, west, north
    for s in plan.segments:
        c = s.component
        (x0, y0, _), (x1, y1, _) = c.points[:2]
        n = math.dist((x0, y0), (x1, y1)) or 1.0
        ux, uy = (x1 - x0) / n, (y1 - y0) / n
        h = far[s.pathway] * widths[s.pathway] / 2
        ox, oy = (0.0, h) if abs(ux) > abs(uy) else (-h, 0.0)
        z0 = TRAY_Z_MM + 120
        for i, t in enumerate(s.stretches):
            if t.fill_pct is None or not t.cables:
                continue
            ax, ay = x0 + ux * t.start_mm + ox, y0 + uy * t.start_mm + oy
            bx, by = x0 + ux * t.end_mm + ox, y0 + uy * t.end_mm + oy
            top = z0 + t.fill_pct * FILL_MM_PER_PCT
            d.add(Polygon((view(ax, ay, z0), view(bx, by, z0), view(bx, by, top),
                           view(ax, ay, top)),
                          layer="analysis",
                          meta=Meta.of(f"{s.key}:{i}", "fill", fill_pct=round(t.fill_pct, 1),
                                       cables=t.count)))  # fmt: skip
    # the target, as a dashed guide along the run's far rail at its height
    ways = {w.name: w.points for w in lay.pathways}
    run = [*ways["Row A"], ways["Spine"][-1], ways["MDA feed"][-1]]
    z = TRAY_Z_MM + 120 + TARGET_PCT * FILL_MM_PER_PCT
    guide = tuple(view(x, y, z) for x, y in _offset(run, -ROW_WIDTH_MM / 2))
    d.add(Polyline(guide, style="guide", layer="analysis"))

    # the bundles: fiber in the tray's far side, copper in the near, two layers deep
    routed = sorted(plan.cables, key=lambda c: (c.cable.line.cable_type, c.route.points[0][0]))
    fiber = [c for c in routed if c.cable.line.cable_type == "fiber-osp"]
    copper = [c for c in routed if c.cable.line.cable_type != "fiber-osp"]
    for group, start, step in ((fiber, -120.0, 30.0), (copper, -20.0, 48.0)):
        for i, rc in enumerate(group):
            line = rc.cable.line
            od = _bundle_od(line)
            across = start + step * (i % 4)
            layer = i // 4
            _, drop_a, *middle, drop_b, _ = rc.route.points  # rack, drop-out, …, drop-out, rack
            path = _offset([drop_a, *middle, drop_b], -across)

            def radius(k, turn, middle=middle, across=across):
                bend = bends.get(tuple(middle[k - 1])) if 0 < k <= len(middle) else None
                r = bend.reach_mm if bend is not None else 450.0
                return r - turn * across

            path = _sweep(path, radius)
            z = TRAY_Z_MM + 25 + od / 2 + layer * 40
            face = racks[rc.cable.a].box_mm[3]  # its front face, under the waterfall's lip
            x_drop = path[0][0] + (60.0 if line.cable_type == "fiber-osp" else -40.0)
            mda = racks["MDA"].box_mm
            pts3 = [(x_drop, face - 40, 2000.0), (x_drop, face - 40, z - 260),
                    (x_drop, face - 70, z - 60), (path[0][0], path[0][1] + 40, z),
                    *((x, y, z) for x, y in path[1:]),
                    (mda[0] - 30, path[-1][1], z - 60), (mda[0] + 40, path[-1][1], z - 260),
                    (mda[0] + 40, path[-1][1], 2000.0)]  # fmt: skip
            service = "fiber" if line.cable_type == "fiber-osp" else "copper"
            d.add(Polyline(tuple(view(*p) for p in pts3), layer="cables",
                           meta=Meta.of(rc.name, "bundle", service=service,
                                        od_mm=round(od, 1), count=line.count,
                                        length_m=rc.length_m)))  # fmt: skip

    d = apply_style(d, sheet)
    labels, figures = _callouts(lay, plan, parts, view, guide)
    d.add(*(replace(f, layer="labels") for f in figures))
    placed = place_labels(d, labels, leader_style="leader", margin=40)
    d.add(*(replace(it, layer="labels") for it in placed.items))
    if placed.unplaced:  # a callout with no room: say so rather than lose it
        raise RuntimeError(f"No room for {', '.join(lab.text for lab in placed.unplaced)}.")
    d.fit(250)
    _key(d, sheet, lay, plan, parts)
    return d.fit(250)


def _callouts(lay, plan, parts, view, guide) -> tuple[list[Label], list[Text]]:
    """What the model knows, as labels to place: fill, bends, supports, drops, checks."""
    labels: list[Label] = []
    figures: list[Text] = []
    row = plan.segment(next(s.key for s in plan.segments if s.pathway == "Row A"))
    (x0, y0, _), _ = row.component.points[:2]
    # fill figures on the top of a few panels
    worst = max((t for t in row.stretches if t.fill_pct), key=lambda t: t.fill_pct)
    for t in row.stretches[1::2]:
        if t.fill_pct is None or t is worst:  # the fullest gets a callout of its own
            continue
        x = x0 + (t.start_mm + t.end_mm) / 2
        top = TRAY_Z_MM + 120 + t.fill_pct * FILL_MM_PER_PCT
        u, v = view(x, y0 - ROW_WIDTH_MM / 2, top + 40)
        figures.append(Text(u, v, f"{t.fill_pct:.0f} %", TEXT_MM * 0.85, valign="bottom",
                            style="figure"))  # fmt: skip
    labels.append(Label(f"{TARGET_PCT:.0f} % target", TEXT_MM * 0.8, guide[0], clearance=60,
                        priority=4, style="figure", callout=False))  # fmt: skip
    # the dense stretch the fill check found
    dense = [p for p in plan.problems if p.kind == "dense-fill"]
    if dense:
        x = x0 + (worst.start_mm + worst.end_mm) / 2
        top = TRAY_Z_MM + 120 + worst.fill_pct * FILL_MM_PER_PCT
        labels.append(Label(f"Dense: {worst.fill_pct:.0f} % past {worst.start_mm / 1000:.1f} m",
                            TEXT_MM, view(x, y0 - ROW_WIDTH_MM / 2, top), priority=9,
                            style="callout"))  # fmt: skip
    # a sweep: its radius against the fiber's least bend radius
    fiber = CableLine.of("fiber-osp", 2)
    least, _source = bend_radius(fiber)
    for c in parts:
        if c.kind == "bend":
            x, y, _ = c.points[0]
            labels.append(Label(f"Sweep R {c.radius_mm:.0f} ≥ {least:.0f} mm", TEXT_MM,
                                view(x - 160, y - 160, TRAY_Z_MM), priority=8,
                                style="callout"))  # fmt: skip
            break
    # the supports on the row: their spacing against the tray's span
    supports = [c for c in parts if c.kind == "support" and c.pathway == "Row A"]
    if len(supports) > 1:
        gaps = [b.points[0][0] - a.points[0][0] for a, b in pairwise(supports)]
        product = supports[0].product
        x, y, _ = supports[0].points[0]
        labels.append(Label(f"Hangers {max(gaps) / 1000:.1f} m ≤ {product.span_m:.2f} m span",
                            TEXT_MM, view(x, y - ROW_WIDTH_MM / 2, (TRAY_Z_MM + CEILING_MM) / 2),
                            priority=7, style="callout"))  # fmt: skip
    # a drop: the cables over one waterfall and how long they run
    first = racks_in(lay)[0]
    f, c = plan.cable(f"{first}-F"), plan.cable(f"{first}-C")
    fall = next(
        p for p in parts if p.kind == "waterfall" and p.key.startswith(f"waterfall:{first}")
    )
    x, y, _ = fall.points[0]
    count = c.cable.line.count + f.cable.line.count
    labels.append(Label(f"{first}: {count} cables, {c.length_m:.1f} m", TEXT_MM,
                        view(x, y + 60, 2200), priority=6, style="callout"))  # fmt: skip
    mda = next(p for p in lay.racks if p.rack.name == "MDA").box_mm
    total = sum(rc.cable.line.count for rc in plan.cables)
    labels.append(Label(f"MDA: {total} cables", TEXT_MM,
                        view((mda[0] + mda[2]) / 2, (mda[1] + mda[3]) / 2, 2000), priority=5,
                        style="callout"))  # fmt: skip
    return labels, figures


def racks_in(lay) -> list[str]:
    return [p.rack.name for p in lay.racks if p.rack.name != "MDA"]


def _key(d: Drawing, sheet, lay, plan, parts) -> None:
    """The legend of the style file's renderers and the run's numbers, in an open corner."""
    size = TEXT_MM * 0.95
    total = sum(rc.cable.line.count for rc in plan.cables)
    longest = max(rc.length_m for rc in plan.cables)
    fullest = max(s.fill_pct or 0 for s in plan.segments)
    warnings = sum(p.severity == "warning" for p in plan.problems)
    errors = sum(p.severity == "error" for p in plan.problems)
    facts = [
        f"{len(racks_in(lay))} cabinets, {total} cables",
        f"{sum(c.kind == 'bend' for c in parts)} sweeps, "
        f"{sum(c.kind == 'support' for c in parts)} supports",
        f"Longest route {longest:.1f} m",
        f"Fullest tray {fullest:.1f} %",
        f"{_count(errors, 'error')}, {_count(warnings, 'warning')}",
    ]
    entries = legend(sheet, d, 0, 0, size=size)
    probe = Drawing(styles=d.styles).add(*entries)
    _, _, ew, eh = probe.bounds()
    pad = size
    lw = max(ew, *(text_width(f, size) for f in facts)) + 2 * pad
    lh = eh + size * 1.8 * (len(facts) + 1) + 2 * pad
    at = None
    for corner in ("bottom-right", "top-right"):  # bottom right first, as sheets have it
        at = open_corner(d, lw, lh, gap=size * 2, corner=corner, ignore=("ground",))
        if at is not None:
            break
    if at is None:  # beside the drawing, clear of it by its measured extent
        b = d.bounds()
        at = (b[2] + size * 3, b[3] - lh)
    x, y = at
    d.add(Rect(x, y, lw, lh, rx=size * 0.6, style="panel", layer="legend"))
    x += pad
    y += pad
    d.add(*(replace(it, layer="legend") for it in legend(sheet, d, x, y, size=size, color=_ink(d))))
    y += eh + size * 1.2
    for f in facts:
        d.add(
            Text(x, y, f, size, anchor="start", valign="middle", style="panel-text", layer="legend")
        )
        y += size * 1.8
    d.add(Text(x, y + size * 0.4, notice(YEAR), size * 0.75, anchor="start", valign="middle",
               style="panel-text", layer="legend"))  # fmt: skip


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _ink(d: Drawing) -> str:
    return d.styles["panel-title"].color or "#1a202c"


def drawings() -> dict[str, Drawing]:
    """The hero, for the light and the dark theme."""
    return {f"hero-{theme}.svg": hero(theme) for theme in ("light", "dark")}


def metadata(d: Drawing) -> dict[str, str]:
    """What each file says of itself: its title, the credit and the notice."""
    return {"title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
            "rights": notice(YEAR), "license": LICENSE_URL}  # fmt: skip


def files() -> dict[str, bytes]:
    """The heroes as SVG files, with their metadata."""
    return {name: svg_file(d, metadata=metadata(d)) for name, d in drawings().items()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files().items():
        (out / name).write_bytes(data)
