"""Pathways drawn as what is installed: trays by carrier and material, their fittings,
supports and waterfalls, in plan.

``pathway_plan(layout)`` draws the floor plan (``spaces.floor.floor_plan``) with every piece
of ``pathways.components`` drawn over its pathway:

* **segments** by carrier: ladder and runway as side rails and rungs at their pitch, a wire
  basket as its mesh, ventilated trough as rails and slots, solid bottom and channel as a
  closed bottom, wireway as a closed box, conduit as a pipe, J-hooks as hooks;
* **fittings** (bends, tees, crosses, reducers) as the shape of the runs that meet there, with
  the rails carried round them and a bend's inside rail swept round at its radius, or a bend
  radius kit's;
* **vertical bends and risers** where a pathway changes level: each vertical bend's footprint
  with its rails (and a ladder's rungs where they fall as it turns away), and the riser as
  its box crossed, drawn over the level below;
* **supports**: a trapeze (a bar across the tray and its two hanger rods) over the floor, a
  stand under a raised floor;
* **waterfalls**: a radius tab on the tray's edge over each rack it serves;
* **support problems** from ``components.check_supports``, ringed in red: a hanger rod through
  a light, sprinkler, duct or another tray, or a fitting with no support close by.

Each carrier is drawn in its material's color (``components.MATERIALS``, from the product
or the carrier's usual finish), and a legend lists the materials and pieces drawn.
``add_pathways(d, layout)`` adds the same pieces to a drawing of your own, such as
``pathways.routing.fill_plan``'s.

Rung pitches, rail and mesh sizes are typical values for drawing, not a product's own.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Runway", ((500, 500), (5500, 500), (5500, 3500)), 304.8,
...                             product="generic:ladder-12x4", elevation_mm=2400))
>>> d = pathway_plan(lay)
>>> sorted(counts(d).items())
[('bend', 1), ('rung', 24), ('splice', 1), ('support', 5)]
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING

from ..geometry.plan import inside
from ..precision import PARALLEL, fmt
from .components import (
    BOX_RIM_MM,
    END_PIECES,
    TRAPEZE_OVERHANG_MM,
    VERTICAL_KINDS,
    WATERFALL_LIP_MM,
    Component,
    ComponentError,
    accessories,
    check_supports,
    components,
    end_elbow_leg_mm,
    fitting_outline,
    flare_mm,
    material_of,
    rods,
    runs,
)
from .raceways import opening_mm, slack_section, tube_od_mm

if TYPE_CHECKING:
    from collections.abc import Mapping

    from ..draw import Drawing, Polygon
    from ..spaces.floor import Layout
    from .pull_status import Pull
    from .trapezes import Trapeze  # pragma: no cover - for the type checker only

__all__ = ["add_pathways", "counts", "pathway_plan"]

RAIL_MM = 25.0  # a side rail's flange, seen from above
RUNG_MM = 25.0
RUNG_PITCH_MM = {"ladder": 304.8, "runway": 228.6, "ventilated": 101.6}  # typical, for drawing
MESH_MM = (50.8, 101.6)  # a wire basket's mesh, across and along: 2 by 4 in, typical
ROD_MM = 12.7  # a hanger rod's diameter (1/2 in), typical
SPLICE_MM = 60.0  # a splice plate's length along the rail, for drawing
HOOK_MM = 40.0  # how long a J-hook is along the cables, for drawing
WATERFALL_MM = WATERFALL_LIP_MM  # how far a waterfall reaches out from the tray's edge, in plan
INK = "#3d3d3a"


def _quad(a, b, n, o0: float, o1: float) -> tuple[tuple[float, float], ...]:
    """The rectangle from a to b between offsets o0 and o1 along the normal n."""
    return ((a[0] + n[0] * o0, a[1] + n[1] * o0), (b[0] + n[0] * o0, b[1] + n[1] * o0),
            (b[0] + n[0] * o1, b[1] + n[1] * o1), (a[0] + n[0] * o1, a[1] + n[1] * o1))  # fmt: skip


def _unit(a, b):
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d else (1.0, 0.0)


def _spools(c: Component, mat: str) -> list:
    """The spools down the middle of a raceway's slack section, from above."""
    from ..draw import Circle

    r = slack_section().spool_mm / 2 if c.spools else 0.0
    return [Circle(x, y, r, style=f"rail-{mat}", title=f"{c.key}: spool",
                   layer="pathways/carriers", meta=_kind("spool"))
            for x, y, _ in c.spools]  # fmt: skip


def _tubes(c: Component, mat: str) -> list:
    """The tubes from a raceway's exit to its rack, from above: each where it enters the rack's top,
    and its way there where that is not straight down."""
    from ..draw import Circle, Polygon

    r = tube_od_mm() / 2
    out: list = []
    for tube in c.tubes:
        (ax, ay, _), (bx, by, _) = tube[0], tube[-1]
        if (long := math.dist((ax, ay), (bx, by))) > 1:
            n = (-(by - ay) / long, (bx - ax) / long)
            out.append(Polygon(_quad((ax, ay), (bx, by), n, -r, r), style=f"waterfall-{mat}",
                               title=f"{c.key}: tube to {c.mount.removeprefix('rack:')}",
                               layer="pathways/waterfalls", meta=_kind("tube")))  # fmt: skip
        out.append(Circle(bx, by, r, style=f"waterfall-{mat}", title=f"{c.key}: tube",
                          layer="pathways/waterfalls", meta=_kind("tube")))  # fmt: skip
    return out


def _closed(c: Component) -> bool:
    """Whether a carrier's bottom is a sheet with no openings in it."""
    return (c.carrier in ("solid", "channel", "wireway", "raceway")
            and not c.product.ventilated)  # fmt: skip


def _pitch(c: Component) -> float | None:
    """How far apart a carrier's rungs, or the strips of its ventilated bottom, are drawn."""
    return RUNG_PITCH_MM.get("ventilated" if c.product.ventilated else c.carrier)


def _segment(c: Component, mat: str) -> list:
    from ..draw import Line, Polygon

    a, b = c.points[0][:2], c.points[1][:2]
    u = _unit(a, b)
    n = (u[1], -u[0])
    h = c.width_mm / 2
    length = c.length_mm
    tip = f"{c.key}: {c.product.name or c.carrier}, {material_of(c.product).label}"
    out: list = []
    if c.carrier == "conduit":
        out.append(Polygon(_quad(a, b, n, -h, h), style=f"carrier-{mat}", title=tip,
                           layer="pathways/carriers"))  # fmt: skip
        return out
    if c.carrier == "jhook":
        return out
    closed = _closed(c)
    out.append(Polygon(_quad(a, b, n, -h, h), style=f"bottom-{mat}" if closed else "tray-open",
                       title=tip, layer="pathways/carriers"))  # fmt: skip
    pitch = _pitch(c)
    if c.carrier == "basket":
        across, along = MESH_MM
        k = 1
        while k * across < 2 * h - 1:
            o = -h + k * across
            out.append(Line(a[0] + n[0] * o, a[1] + n[1] * o, b[0] + n[0] * o, b[1] + n[1] * o,
                            style=f"mesh-{mat}"))  # fmt: skip
            k += 1
        t = along / 2
        while t < length:
            p = (a[0] + u[0] * t, a[1] + u[1] * t)
            out.append(Line(p[0] - n[0] * h, p[1] - n[1] * h, p[0] + n[0] * h, p[1] + n[1] * h,
                            style=f"mesh-{mat}", meta=_kind("rung")))  # fmt: skip
            t += along
    elif pitch:
        count = max(1, int(length // pitch))
        start = (length - (count - 1) * pitch) / 2
        for i in range(count):
            t = start + i * pitch
            p0 = (a[0] + u[0] * (t - RUNG_MM / 2), a[1] + u[1] * (t - RUNG_MM / 2))
            p1 = (a[0] + u[0] * (t + RUNG_MM / 2), a[1] + u[1] * (t + RUNG_MM / 2))
            narrow = c.carrier in ("ventilated", "channel")  # slots, and not rungs
            shape = _quad(p0, p1, n, *((-h / 2, h / 2) if narrow else (-h + RAIL_MM, h - RAIL_MM)))
            out.append(Polygon(shape, style=f"rung-{mat}", meta=_kind("rung")))
    if c.carrier != "basket":
        for o0, o1 in ((-h, -h + RAIL_MM), (h - RAIL_MM, h)):
            out.append(Polygon(_quad(a, b, n, o0, o1), style=f"rail-{mat}", title=tip))
    else:  # a basket's edge wires
        for o in (-h, h):
            out.append(Line(a[0] + n[0] * o, a[1] + n[1] * o, b[0] + n[0] * o, b[1] + n[1] * o,
                            style=f"wire-{mat}", title=tip))  # fmt: skip
    last = c.key.rpartition(":")[2]
    if last[:1] == "s" and last[1:].isdigit() and last != "s1":  # a splice with the one before
        w = SPLICE_MM / 2
        out.append(Polygon(_quad((a[0] - u[0] * w, a[1] - u[1] * w),
                                 (a[0] + u[0] * w, a[1] + u[1] * w), n, -h - 20, h + 20),
                           style="splice", title=f"{c.key}: splice",
                           meta=_kind("splice")))  # fmt: skip
    return out


_LOOKS = ("material", "revit")
REVIT_LINE = "#000000"  # Revit's Cable Tray object style: black, thin, at fine detail
REVIT_WIDTH = 8.0  # mm on the floor: a thin pen at a 1:50 room plan
_CARRIER_LABELS = {"ladder": "Ladder", "ventilated": "Ventilated trough", "solid": "Solid bottom",
                  "channel": "Channel", "basket": "Wire basket", "runway": "Cable runway",
                  "wireway": "Wireway", "raceway": "Fiber raceway",
                  "conduit": "Conduit"}  # fmt: skip


def _revit_styles(d: Drawing) -> None:
    """Restyle the carriers as Revit's default cable tray types draw in plan at fine detail:
    thin black outlines on white, the rails as double lines, rungs as thin bars, no fill; the
    built-in style file ``revit`` (``draw.styles.builtin_style``) holds the look."""
    from ..draw import Drawing
    from ..draw.styles import apply_style, builtin_style

    d.styles.update(apply_style(Drawing(styles=dict(d.styles)), builtin_style("revit")).styles)


def _kind(kind: str):
    from ..draw import Meta

    return Meta(kind=kind)


def _underlaid(items, keys: set[str]) -> list:
    """The floor plan's outlines of the pathways, marked as under the pieces drawn over them, so
    that a style and a label find each part once."""
    from ..draw import Group
    from ..draw.expressions import UNDERLAY

    out = []
    for it in items:
        if isinstance(it, Group):
            it = replace(it, items=tuple(_underlaid(it.items, keys)))
        elif (meta := getattr(it, "meta", None)) and meta.id in keys:
            it = replace(it, meta=replace(meta, data=(*meta.data, ("drawn", UNDERLAY))))
        out.append(it)
    return out


def _keyed(item, c: Component):
    """A shape with the key of the piece it is of, for a style or a label to find what it is."""
    return replace(item, meta=replace(item.meta or _kind(""), id=c.key))


def _told(item, p: Pull | None):
    """A shape of a conduit with the figures of the section it is in, for a style to pick by."""
    if p is None:
        return item
    meta = item.meta if item.meta and item.meta.kind else _kind("segment")
    meta = replace(meta, id=item.meta.id if item.meta else "")
    said = (("pull_status", p.status), ("pull_bends_deg", f"{p.bends_deg:g}"),
            ("pull_length_m", f"{p.length_m:g}"))  # fmt: skip
    return replace(item, meta=replace(meta, data=(*meta.data, *said)))


def _fitting(c: Component, mat: str) -> list:
    """A bend, tee or cross swept round its inside radius (``components.fitting_outline``):
    its floor, its side rails along every edge between the arms' mouths, and a ladder's or
    runway's rungs laid radially round a bend."""
    from ..draw import Polygon, Polyline

    outline = fitting_outline(c)[0]
    edges = fitting_outline(_rail_line(c))[1] if c.carrier != "basket" else fitting_outline(c)[1]
    closed = _closed(c)
    out: list = [Polygon(outline, style=f"bottom-{mat}" if closed else "tray-open",
                         title=f"{c.key}: "
                               f"{c.kind}" + (f", {fmt(c.radius_mm, 'radius_mm', places=0)} "
                                              f"inside radius"
                                                       if c.radius_mm else ""),
                         layer="pathways/carriers", meta=_kind(c.kind))]  # fmt: skip
    pitch = _pitch(c)
    radius = c.radius_mm or 0.0
    if pitch and c.kind == "bend" and len(c.arms) == 2 and radius > 0 and c.angle_deg:
        h = c.width_mm / 2
        (ux, uy), (vx, vy) = c.arms
        p = c.points[0][:2]
        half_gap = math.radians(180 - c.angle_deg) / 2
        bx, by = _unit((0, 0), (ux + vx, uy + vy))
        o = (p[0] + bx * (radius + h) / math.sin(half_gap),
             p[1] + by * (radius + h) / math.sin(half_gap))  # fmt: skip
        mid = radius + h
        sweep = math.radians(c.angle_deg)
        count = max(1, int(mid * sweep // pitch))
        a0 = math.atan2(p[1] + uy * c.reach_mm - o[1], p[0] + ux * c.reach_mm - o[0])
        a1 = math.atan2(p[1] + vy * c.reach_mm - o[1], p[0] + vx * c.reach_mm - o[0])
        turn = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        lo, hi = radius + RAIL_MM, radius + 2 * h - RAIL_MM
        for i in range(count):
            a = a0 + turn * (i + 0.5) / count
            cu, su = math.cos(a), math.sin(a)
            t = (-su, cu)
            w = RUNG_MM / 2
            out.append(Polygon(((o[0] + cu * lo - t[0] * w, o[1] + su * lo - t[1] * w),
                                (o[0] + cu * hi - t[0] * w, o[1] + su * hi - t[1] * w),
                                (o[0] + cu * hi + t[0] * w, o[1] + su * hi + t[1] * w),
                                (o[0] + cu * lo + t[0] * w, o[1] + su * lo + t[1] * w)),
                               style=f"rung-{mat}", meta=_kind("rung")))  # fmt: skip
    if pitch and c.kind in ("tee", "cross") and c.arms:
        out += _rungs_across(c, outline, pitch, mat)
    for edge in edges:
        if c.carrier == "basket":  # field-bent wire: its edge wires only
            out.append(Polyline(edge, style=f"wire-{mat}"))
        else:
            out.append(Polyline(edge, style="rail-ink"))
            out.append(Polyline(edge, style=f"rail-edge-{mat}"))
    return out


def _rungs_across(c: Component, outline, pitch: float, mat: str) -> list:
    """A ladder tee's or cross's rungs: across its through run (two arms in line) and no wider
    than it, at the rung pitch from its center, each cut to the fitting's outline."""
    from ..draw import Polygon

    p = c.points[0][:2]
    through = [i for i, a in enumerate(c.arms)
               if any(a[0] * b[0] + a[1] * b[1] < -1 + PARALLEL for b in c.arms)]  # fmt: skip
    i = through[0] if through else 0
    u = c.arms[i]
    n = (u[1], -u[0])
    reach = c.reach_mm
    out: list = []
    k = 0
    while (k + 0.5) * pitch <= reach - RUNG_MM / 2:
        for t in {(k + 0.5) * pitch, -(k + 0.5) * pitch}:
            q = (p[0] + u[0] * t, p[1] + u[1] * t)
            for lo, hi in _spans(q, n, outline):
                h = c.arm_widths_mm[i] / 2 if c.arm_widths_mm else c.width_mm / 2
                lo, hi = max(lo, -h) + RAIL_MM, min(hi, h) - RAIL_MM  # across the run only
                if hi - lo <= RUNG_MM:
                    continue
                a = (q[0] - u[0] * RUNG_MM / 2, q[1] - u[1] * RUNG_MM / 2)
                b = (q[0] + u[0] * RUNG_MM / 2, q[1] + u[1] * RUNG_MM / 2)
                out.append(Polygon(_quad(a, b, n, lo, hi), style=f"rung-{mat}",
                                   meta=_kind("rung")))  # fmt: skip
        k += 1
    return out


def _spans(q, n, ring) -> list[tuple[float, float]]:
    """Where the line through ``q`` along ``n`` runs inside the closed ``ring``, as pairs of
    offsets along ``n``."""
    hits = []
    for i, a in enumerate(ring):
        b = ring[(i + 1) % len(ring)]
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = n[0] * ey - n[1] * ex
        if abs(den) < PARALLEL:  # along an edge: no crossing
            continue
        t = ((a[0] - q[0]) * ey - (a[1] - q[1]) * ex) / den
        v = ((a[0] - q[0]) * n[1] - (a[1] - q[1]) * n[0]) / den
        if 0 <= v < 1:
            hits.append(t)
    hits.sort()
    return list(zip(hits[::2], hits[1::2], strict=False))


def _centerlines(c: Component) -> list:
    """A fitting's centerline along each arm, from its center to the arm's mouth."""
    from ..draw import Line

    p = c.points[0][:2]
    if c.arm_offsets_mm:
        *small, wide = c.mouths()
        return [Line(*wide, *q, style="centerline") for q in small]
    ends = [(u, max(c.reach_along(u), c.width_mm / 2)) for u in c.arms]
    return [Line(p[0], p[1], p[0] + u[0] * reach, p[1] + u[1] * reach, style="centerline")
            for u, reach in ends]  # fmt: skip


_RADIUS_TEXT_MM = 90.0  # a radius tag's text height on the floor


def _radius_note(c: Component, radius: float) -> list:
    """A small tag of a fitting's inside radius (``R 305``), in its first inside corner, or
    beside a vertical bend's footprint with the way it turns."""
    from ..draw import Meta, Rect, Text
    from ..draw.text import text_width

    p = c.points[0][:2]
    label = f"R {radius:.0f}"
    if c.vertical:
        u = c.arms[0]
        n = (u[1], -u[0])
        off = c.width_mm / 2 + _RADIUS_TEXT_MM * 1.2
        at = (p[0] + n[0] * off + u[0] * c.reach_mm / 2, p[1] + n[1] * off + u[1] * c.reach_mm / 2)
        label += " UP" if c.vertical == "up" else " DN"
        if c.sloped:
            label += f" {c.angle_deg:g}°"
    else:
        edges = fitting_outline(c)[1]
        swept = [e for e in edges if len(e) > 3]
        if not swept:
            return []
        # the inside corner: a bend's outside sweeps closer to its point than its inside
        inner = max(swept, key=lambda e: math.dist(p, e[len(e) // 2]))
        mid = inner[len(inner) // 2]
        u = _unit(p, mid)
        at = (mid[0] + u[0] * _RADIUS_TEXT_MM * 1.5, mid[1] + u[1] * _RADIUS_TEXT_MM * 1.5)
    w = text_width(label, _RADIUS_TEXT_MM) + _RADIUS_TEXT_MM / 2
    h = _RADIUS_TEXT_MM * 1.4
    return [Rect(at[0] - w / 2, at[1] - h / 2, w, h, style="radius-tag"),
            Text(at[0], at[1], label, _RADIUS_TEXT_MM, anchor="middle",
                 style="radius-note", meta=Meta(kind="radius-note"))]  # fmt: skip


def _rail_line(c: Component) -> Component:
    """The fitting with its edges moved in to its rails' centerlines, half a rail's width
    inside its outline, where a straight segment draws its rails, so the two line up; its
    sweeps stay concentric (the inside radius grows by as much as the edges move in)."""
    inset = RAIL_MM / 2
    return replace(c, width_mm=c.width_mm - 2 * inset,
                   arm_widths_mm=tuple(w - 2 * inset for w in c.arm_widths_mm),
                   radius_mm=None if c.radius_mm is None else (
                       c.radius_mm + inset if c.radius_mm > 0 else 0.0))  # fmt: skip


def _vertical_fitting(c: Component, mat: str) -> list:
    """A vertical bend or tee seen from above: its footprint along its arms, from the riser's
    far face (or, in an offset, from where the sloping riser begins) to where it meets the
    level run, its side rails, and a ladder's or runway's rungs where they
    fall in plan as the bend turns away (closer together toward the riser)."""
    from ..draw import Polygon

    p = c.points[0][:2]
    h = c.width_mm / 2
    d = c.depth_mm
    radius = c.radius_mm or 0.0
    out: list = []
    tip = (
        f"{c.key}: {c.kind.replace('-', ' ')} {c.vertical}, "
        f"{fmt(radius, 'length_mm', places=0)} inside radius"
    )
    if c.carrier == "conduit":
        u = c.arms[0]
        a = c.mouth[:2] if c.sloped else p
        b = (p[0] + u[0] * c.reach_mm, p[1] + u[1] * c.reach_mm)
        return [Polygon(_quad(a, b, (u[1], -u[0]), -h, h), style=f"carrier-{mat}", title=tip,
                        layer="pathways/carriers", meta=_kind(c.kind))]  # fmt: skip
    turn = 90.0
    if c.sloped:
        turn = c.angle_deg or 0.0
        tip += f", {turn:g} degrees"
    closed = _closed(c)
    pitch = _pitch(c)
    for i, u in enumerate(c.arms):
        n = (u[1], -u[0])
        a = (p[0] - u[0] * d / 2, p[1] - u[1] * d / 2) if i == 0 else p
        if c.sloped:
            a = c.mouth[:2]
        b = (p[0] + u[0] * c.reach_mm, p[1] + u[1] * c.reach_mm)
        out.append(Polygon(_quad(a, b, n, -h, h), style=f"bottom-{mat}" if closed else
                           "tray-open", title=tip, layer="pathways/carriers",
                           meta=_kind(c.kind if i == 0 else "vertical-arm")))  # fmt: skip
        if pitch and radius > 0:  # rungs round the bottom's arc, projected onto the plan
            bottom = radius if c.vertical == "down" else radius + d
            arc = bottom * math.radians(turn)
            count = max(1, int(arc // pitch))
            for k in range(count):
                phi = (k + 0.5) / count * math.radians(turn)  # from the level run toward the riser
                t = c.reach_mm - bottom * math.sin(phi)
                q0 = (p[0] + u[0] * (t - RUNG_MM / 2), p[1] + u[1] * (t - RUNG_MM / 2))
                q1 = (p[0] + u[0] * (t + RUNG_MM / 2), p[1] + u[1] * (t + RUNG_MM / 2))
                out.append(Polygon(_quad(q0, q1, n, -h + RAIL_MM, h - RAIL_MM),
                                   style=f"rung-{mat}", meta=_kind("rung")))  # fmt: skip
        for o0, o1 in ((-h, -h + RAIL_MM), (h - RAIL_MM, h)):
            if c.carrier == "basket":  # its edge wires, as a swept basket turn has
                out.append(_edge_wire(a, b, n, -h if o0 < 0 else h, mat, tip))
                continue
            out.append(Polygon(_quad(a, b, n, o0, o1), style=f"rail-{mat}", title=tip))
    return out


def _edge_wire(a, b, n, o: float, mat: str, tip: str):
    """A basket's edge wire from ``a`` to ``b``, ``o`` mm to the side along ``n``."""
    from ..draw import Line

    return Line(a[0] + n[0] * o, a[1] + n[1] * o, b[0] + n[0] * o, b[1] + n[1] * o,
                style=f"wire-{mat}", title=tip)  # fmt: skip


def _slope(c: Component, mat: str, n: tuple[float, float]) -> list:
    """A sloping riser seen from above, between the two bends of an offset."""
    from ..draw import Polygon

    a, b = c.points[0][:2], c.points[1][:2]
    h = c.width_mm / 2
    closed = _closed(c)
    tip = f"{c.key}: riser sloping {c.angle_deg:g} degrees, {fmt(round(c.length_mm), 'length_mm')}"
    if c.carrier == "conduit":
        return [Polygon(_quad(a, b, n, -h, h), style=f"carrier-{mat}", title=tip,
                        layer="pathways/carriers", meta=_kind("riser"))]  # fmt: skip
    out: list = [Polygon(_quad(a, b, n, -h, h), style=f"bottom-{mat}" if closed else "tray-open",
                         title=tip, layer="pathways/carriers", meta=_kind("riser"))]  # fmt: skip
    pitch = _pitch(c)
    count = int(c.length_mm // pitch) if pitch else 0
    half = RUNG_MM / 2 / max(math.dist(a, b), RUNG_MM)
    for k in range(count):
        t = (k + 0.5) / count
        q0, q1 = ((a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)
                  for s in (t - half, t + half))  # fmt: skip
        out.append(Polygon(_quad(q0, q1, n, -h + RAIL_MM, h - RAIL_MM), style=f"rung-{mat}",
                           meta=_kind("rung")))  # fmt: skip
    if c.carrier == "basket":
        out += [_edge_wire(a, b, n, o, mat, tip) for o in (-h, h)]
    else:
        out += [Polygon(_quad(a, b, n, o0, o1), style=f"rail-{mat}", title=tip)
                for o0, o1 in ((-h, -h + RAIL_MM), (h - RAIL_MM, h))]  # fmt: skip
    return out


def _riser(c: Component, mat: str) -> list:
    """A riser seen from above: its box, crossed, as a vertical run is drawn in plan. One that
    climbs at a slope is a length of tray, with an arrow up it and its angle."""
    from ..draw import Circle, Line, Polygon, Text

    p, q = c.points[0][:2], c.points[1][:2]
    u = c.arms[0] if c.arms else (1.0, 0.0)
    n = (u[1], -u[0])
    if c.sloped:
        u = _unit(p, q)
        off = c.width_mm / 2 + _RADIUS_TEXT_MM
        mid = ((p[0] + q[0]) / 2 + n[0] * off, (p[1] + q[1]) / 2 + n[1] * off)
        head = [tuple(q[i] - u[i] * 80 + n[i] * side * 40 for i in (0, 1)) for side in (-1, 1)]
        return [*_slope(c, mat, n), Line(p[0], p[1], q[0], q[1], style="riser-x"),
                *(Line(t[0], t[1], q[0], q[1], style="riser-x") for t in head),
                Text(*mid, f"UP {c.angle_deg:g}°", _RADIUS_TEXT_MM, anchor="middle",
                     style="radius-note")]  # fmt: skip
    h, d = c.width_mm / 2, c.depth_mm / 2
    a, b = (p[0] - u[0] * d, p[1] - u[1] * d), (p[0] + u[0] * d, p[1] + u[1] * d)
    box = _quad(a, b, n, -h, h)
    tip = f"{c.key}: riser, {fmt(c.length_mm, 'length_mm', places=0)}"
    if c.carrier == "conduit":
        return [Circle(p[0], p[1], h, style=f"riser-{mat}", title=tip, layer="pathways/carriers",
                       meta=_kind("riser"))]  # fmt: skip
    return [Polygon(box, style=f"riser-{mat}", title=tip, layer="pathways/carriers",
                    meta=_kind("riser")),
            Line(*box[0], *box[2], style="riser-x"),
            Line(*box[1], *box[3], style="riser-x")]  # fmt: skip


def _radius(c: Component, r: float, style: str) -> list:
    """A bend's inside rail swept round at radius ``r``, tangent to both runs' inner rails."""
    from ..draw import Arc

    if c.kind != "bend" or len(c.arms) != 2 or r <= 0:
        return []
    (ax, ay), (bx, by) = c.arms
    p = c.points[0][:2]
    h = c.width_mm / 2
    cx, cy = p[0] + (ax + bx) * (h + r), p[1] + (ay + by) * (h + r)

    def page(dx, dy):  # page degrees, counter-clockwise with y down
        return math.degrees(math.atan2(dy, dx)) % 360

    s0, s1 = page(-bx, by), page(-ax, ay)  # toward the tangent points, -b and -a
    if (s1 - s0) % 360 > 180:
        s0, s1 = s1, s0
    return [Arc(cx, cy, r, s0, s1, style=style, title=f"{c.key}: {fmt(r, 'length_mm', places=0)} "
                                                      f"inside radius",
                meta=_kind("radius"))]  # fmt: skip


def _support(c: Component) -> list:
    from ..draw import Circle, Polygon
    from ..supports.strut import profile
    from .trapezes import TrapezeParts
    from .tray_supports import reach as ends_of
    from .tray_supports import supports

    if c.mount.startswith("racking:"):
        return []  # add_pathways draws the racking itself
    p = c.points[0][:2]
    u = c.arms[0] if c.arms else (1.0, 0.0)
    n = (u[1], -u[0])
    h = c.width_mm / 2
    tip = f"{c.key}: {c.mount}"
    if c.mount == "stand":
        s = 40.0
        a = (p[0] - u[0] * s, p[1] - u[1] * s)
        b = (p[0] + u[0] * s, p[1] + u[1] * s)
        return [Polygon(_quad(a, b, n, -s, s), style="stand", title=tip, meta=_kind("support"))]
    reach = h + TRAPEZE_OVERHANG_MM
    bar = profile(TrapezeParts().profile).width_mm
    if c.mount != "trapeze" and c.mount in {s.slug for s in supports()}:
        _, a, b = ends_of(c)
        side = ((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b))
        out: list = [Polygon(_quad(a, b, (-side[1], side[0]), -bar / 2, bar / 2), style="trapeze",
                       title=tip, meta=_kind("support"))]  # fmt: skip
        for q in rods(c):
            out.append(Circle(q[0], q[1], ROD_MM / 2 * 2.5, style="rod",
                              title=f"{c.key}: hanger rod"))  # fmt: skip
        return out
    a = (p[0] - u[0] * bar / 2, p[1] - u[1] * bar / 2)
    b = (p[0] + u[0] * bar / 2, p[1] + u[1] * bar / 2)
    out = [Polygon(_quad(a, b, n, -reach, reach), style="trapeze", title=tip,
                         meta=_kind("support"))]  # fmt: skip
    for q in rods(c):
        out.append(Circle(q[0], q[1], ROD_MM / 2 * 2.5, style="rod", title=f"{c.key}: hanger rod"))
    return out


def _shared_trapeze(t: Trapeze) -> list:
    """One trapeze under every pathway it holds: its strut, and the rods they share."""
    from ..draw import Circle, Polygon

    bar = t.frame.members[0]
    w = bar.section.width_mm / 2
    names = ", ".join(sorted({h.pathway for h in t.holds}))
    corners = ((bar.start[0], -w), (bar.end[0], -w), (bar.end[0], w), (bar.start[0], w))
    out: list = [Polygon(tuple(t.at.point(x, y) for x, y in corners), style="trapeze",
                         title=f"{t.frame.name}: holds {names}",
                         meta=_kind("support"))]  # fmt: skip
    return out + [Circle(x, y, ROD_MM / 2 * 2.5, style="rod", title=f"{t.frame.name}: hanger rod")
                  for x, y in t.rods]  # fmt: skip


def _jhook(c: Component, mat: str) -> list[Polygon]:
    """A J-hook from above: its back plate, and the seat its cables lie in."""
    from ..draw import Polygon

    (x, y), (ux, uy), h = c.points[0][:2], c.arms[0], c.width_mm / 2
    a, b = (x + uy * h, y - ux * h), (x - uy * h, y + ux * h)
    seat = _quad(a, b, (ux, uy), -HOOK_MM / 2, HOOK_MM / 2)
    back = _quad(a, (a[0] + uy * RAIL_MM, a[1] - ux * RAIL_MM), (ux, uy), -HOOK_MM, HOOK_MM)
    return [Polygon(q, style=f"rail-{mat}", title=f"{c.key}: J-hook", layer="pathways/supports",
                    meta=_kind("jhook")) for q in (seat, back)]  # fmt: skip


def _blind_end(c: Component, mat: str) -> Polygon:
    """The plate that closes the end of a tray, drawn as deep as a rail."""
    from ..draw import Polygon

    (x, y), (ux, uy), h = c.points[0][:2], c.arms[0], c.width_mm / 2
    a, b = (x + uy * h, y - ux * h), (x - uy * h, y + ux * h)
    return Polygon(_quad(a, b, (ux, uy), 0.0, RAIL_MM), style=f"rail-{mat}",
                   title=f"{c.key}: blind end", layer="pathways/carriers",
                   meta=_kind("blind-end"))  # fmt: skip


def _box_connector(c: Component, mat: str) -> Polygon:
    """The frame that joins a tray's end to a cabinet, out past each side of the tray."""
    from ..draw import Polygon

    (x, y), (ux, uy), h = c.points[0][:2], c.arms[0], c.width_mm / 2 + BOX_RIM_MM
    a, b = (x + uy * h, y - ux * h), (x - uy * h, y + ux * h)
    return Polygon(_quad(a, b, (ux, uy), -RAIL_MM / 2, 0.0), style=f"rail-{mat}",
                   title=f"{c.key}: box connector", layer="pathways/carriers",
                   meta=_kind(c.kind))  # fmt: skip


def _end_piece(c: Component, mat: str) -> Polygon:
    """A trumpet flare on a raceway's end, or the down elbow that ends in one, seen from above."""
    from ..draw import Polygon

    long, out = flare_mm(c.product.width_mm, c.product.depth_mm)
    kind = c.fitted[0] if c.fitted else c.kind
    (x, y), (ux, uy), h = c.points[0][:2], c.arms[0], c.width_mm / 2
    steps = [(0.0, h), (long * 0.5, h + out * 0.13), (long * 0.87, h + out * 0.5), (long, h + out)]
    if kind == "end-elbow":  # the flare hangs under it, and stands out past its far side
        far = end_elbow_leg_mm(c) + (c.radius_mm or 0.0) + c.depth_mm
        steps = [(0.0, h), (far, h)]
    ring = tuple((x + ux * s - uy * v, y + uy * s + ux * v)
                 for s, v in (*steps, *((s, -v) for s, v in reversed(steps))))  # fmt: skip
    label = accessories()[kind]["label"].lower()
    return Polygon(ring, style=f"waterfall-{mat}", title=f"{c.key}: {label}",
                   layer="pathways/waterfalls", meta=_kind(c.kind))  # fmt: skip


def _waterfall(c: Component, mat: str) -> list:
    from ..draw import Arc, Polygon

    if c.fitted and c.fitted[0] in END_PIECES:
        return [_end_piece(c, mat)]
    p = c.points[0][:2]
    nx, ny = c.arms[0] if c.arms else (0.0, 1.0)
    ux, uy = ny, -nx
    w = c.width_mm / 2
    a = (p[0] - ux * w, p[1] - uy * w)
    b = (p[0] + ux * w, p[1] + uy * w)
    through = "bottom-drop-out" in c.fitted  # it curves down both ways from the tray's middle
    ends = -WATERFALL_MM if through else 0.0, WATERFALL_MM
    if "downspout" in c.fitted:  # an opening in the raceway's floor
        through, deep = True, opening_mm("downspout", c.product.width_mm, c.product.depth_mm)[1]
        ends = -deep / 2, deep / 2
    tab = _quad(a, b, (nx, ny), *ends)
    out: list = [Polygon(tab, style=f"waterfall-{mat}", title=f"{c.key}: waterfall to "
                         f"{c.mount.removeprefix('rack:')}", layer="pathways/waterfalls",
                         meta=_kind("waterfall"))]  # fmt: skip
    if through:
        return out
    angle = math.degrees(math.atan2(-ny, nx))  # page degrees, y down
    out.append(Arc(p[0], p[1], WATERFALL_MM * 0.8, angle - 60, angle + 60, style="waterfall-edge"))
    return out


def counts(d: Drawing) -> Counter:
    """How many pieces of each kind a drawing from this module shows: rungs, fittings by kind,
    supports and waterfalls, by the ``kind`` each carries."""
    out: Counter = Counter()
    for it, _, _ in d.walk():
        meta = getattr(it, "meta", None)
        kind = getattr(meta, "kind", "") if meta is not None else ""
        if kind in _KINDS:
            out[kind] += 1
    return out


def _clashing(layout: Layout, places: list[tuple[float, float]],
              name: str) -> list[tuple[float, float]]:  # fmt: skip
    """The hanger rods, of those at ``places``, that run through the keepout or pathway ``name``."""
    out = []
    for q in places:
        hit = any(k.name == name and inside(q, k.outline) for k in layout.floor.keepouts) or any(
            w.name == name and any(b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3] for b in w.boxes())
            for w in layout.pathways
        )
        if hit:
            out.append(q)
    return out or places


_KINDS = (
    "rung",
    "splice",
    "support",
    "waterfall",
    "radius",
    "problem",
    "bend",
    "tee",
    "cross",
    "connector",
    "reducer",
    "riser",
    *VERTICAL_KINDS,
)


def add_pathways(d: Drawing, layout: Layout, *, parts: list[Component] | None = None,
                 supports: bool = True, waterfalls: bool = True, legend: bool = True,
                 radius_kits: Mapping[str, float] | None = None,
                 problems: bool = True, look: str = "material",
                 radii: bool = True, centerlines: bool = True,
                 share: bool = False) -> Drawing:  # fmt: skip
    """Add every piece of the layout's pathways (``parts``, by default
    ``components(layout)``) to drawing ``d``, drawn by carrier and material, with its supports
    and waterfalls unless they are turned off, and a legend of the materials in an open corner.
    Bends, tees and crosses are drawn swept round their inside radius
    (``components.sweep_radius``), and straight runs in their stock-length sections, with a
    splice where two sections meet. A bend radius kit (``radius_kits``, by fitting key or
    pathway name, its radius in mm) is drawn on its bend. With ``problems``, the supports
    ``components.check_supports`` finds clashing or missing are ringed in red. With ``radii``
    (the default), each swept fitting is tagged with its inside radius (``R 305``; a bend
    radius kit's where one is fitted) in its inside corner; with ``centerlines`` (the default),
    each fitting's centerline runs from its center along every arm, so a tee or cross shows
    which runs meet. ``look`` is
    ``material`` (each finish in its color) or ``revit``: thin black lines on white, as
    Revit's default cable tray types draw at fine detail (``_LOOKS``): a ladder's rails as
    double lines with its rungs, a solid bottom's sides with no rungs, a wire basket's mesh.
    With ``share``, pathways that line up hang from one trapeze (``pathways.trapezes``).
    Returns ``d``."""
    from ..draw import Circle, Polygon, Rect, Style, Text
    from ..draw.layout import open_corner
    from ..draw.text import text_width
    from .components import MATERIALS
    from .pull_status import pull_data
    from .trapezes import trapezes

    parts = components(layout) if parts is None else parts
    kits = radius_kits or {}
    kitted = 0
    used: dict[str, str] = {}
    key_of = {m: k for k, m in MATERIALS.items()}
    for c in parts:
        if c.kind in ("segment", "bend", "tee", "cross", "connector", "reducer", "waterfall",
                      "riser", "jhook", *VERTICAL_KINDS):  # fmt: skip
            m = material_of(c.product)
            used[key_of[m]] = m.label
    for k, m in MATERIALS.items():
        if k not in used:
            continue
        d.styles[f"rail-{k}"] = Style(fill=m.color, stroke=INK, width=4.0,
                                      layer="pathways/carriers")  # fmt: skip
        d.styles[f"rung-{k}"] = Style(fill=m.color, stroke=INK, width=3.0,
                                      layer="pathways/carriers")  # fmt: skip
        d.styles[f"mesh-{k}"] = Style(stroke=m.color, width=6.0, layer="pathways/carriers")
        d.styles[f"wire-{k}"] = Style(stroke=INK, width=10.0, layer="pathways/carriers")
        d.styles[f"bottom-{k}"] = Style(fill=m.color, stroke=INK, width=4.0, opacity=0.6,
                                        layer="pathways/carriers")  # fmt: skip
        d.styles[f"carrier-{k}"] = Style(fill=m.color, stroke=INK, width=4.0,
                                         layer="pathways/carriers")  # fmt: skip
        d.styles[f"rail-edge-{k}"] = Style(stroke=m.color, width=RAIL_MM,
                                           layer="pathways/carriers")  # fmt: skip
        d.styles[f"waterfall-{k}"] = Style(fill=m.color, stroke=INK, width=4.0,
                                           layer="pathways/waterfalls")  # fmt: skip
        d.styles[f"riser-{k}"] = Style(fill=m.color, stroke=INK, width=12.0,
                                       layer="pathways/carriers")  # fmt: skip
    d.styles["riser-x"] = Style(stroke=INK, width=12.0, layer="pathways/carriers")
    d.styles["riser-key"] = Style(fill="#ffffff", stroke=INK, width=12.0, layer="notes")
    d.styles["tray-open"] = Style(fill="#ffffff", stroke=None, opacity=0.4,
                                  layer="pathways/carriers")  # fmt: skip
    d.styles["trapeze"] = Style(fill="#e9e3d2", stroke=INK, width=4.0, layer="pathways/supports")
    d.styles["stand"] = Style(fill="#e9e3d2", stroke=INK, width=4.0, layer="pathways/supports")
    d.styles["rod"] = Style(fill=INK, stroke=INK, width=2.0, layer="pathways/supports")
    d.styles["waterfall-edge"] = Style(stroke=INK, width=6.0, layer="pathways/waterfalls")
    d.styles["splice"] = Style(fill=INK, stroke=INK, width=2.0, layer="pathways/carriers")
    d.styles["rail-ink"] = Style(stroke=INK, width=RAIL_MM + 8, layer="pathways/carriers")
    d.styles["radius-kit"] = Style(stroke="#2f6db5", width=RAIL_MM, layer="pathways/carriers")
    d.styles["detail-label"] = Style(color="#1b1b1b", layer="notes")
    d.styles["support-problem"] = Style(stroke="#c62828", width=30.0, dash=True,
                                        layer="pathways/problems")  # fmt: skip
    d.styles["centerline"] = Style(stroke="#3d3d3a", width=4.0, linetype="CENTER",
                                   layer="pathways/centerlines")  # fmt: skip
    d.styles["radius-note"] = Style(color="#3d3d3a", layer="notes")
    d.styles["radius-tag"] = Style(fill="#ffffff", stroke="#3d3d3a", width=3.0, opacity=0.9,
                                   layer="notes")  # fmt: skip
    d.styles["kit-swatch"] = Style(fill="#2f6db5", stroke=INK, width=4.0, layer="notes")
    if look not in _LOOKS:
        raise ComponentError(f"look must be one of {', '.join(_LOOKS)}, not {look!r}.")
    if look == "revit":
        _revit_styles(d)
    told = pull_data(layout, parts)

    def with_pull(c: Component, items: list) -> list:
        """The shapes of a piece: its body with its key, so that a style colors the body and
        leaves its rungs and rails, and for conduit all with the section between pull points."""
        p = told.get(c.key)
        body = next((n for n, i in enumerate(items) if isinstance(i, Polygon | Circle)), None)
        return [_told(_keyed(i, c) if n == body else i, p) if isinstance(i, Polygon | Circle)
                else i for n, i in enumerate(items)]  # fmt: skip

    for c in parts:
        mat = key_of[material_of(c.product)]
        if c.kind == "segment":
            d.add(*with_pull(c, _segment(c, mat)))
            d.add(*_spools(c, mat))
        elif c.kind == "jhook":
            d.add(*with_pull(c, _jhook(c, mat)))
        elif c.kind == "bend" and c.carrier == "conduit":
            elbow = Polygon(fitting_outline(c)[0], style=f"carrier-{mat}", title=f"{c.key}: elbow",
                            layer="pathways/carriers", meta=_kind("bend"))  # fmt: skip
            d.add(*with_pull(c, [elbow]))
        elif c.kind in ("bend", "tee", "cross", "connector", "reducer") and c.carrier not in (
            "conduit",
            "jhook",
        ):
            d.add(*with_pull(c, _fitting(c, mat)))
            kit = kits.get(c.key, kits.get(c.pathway))
            if kit is not None:
                d.add(*_radius(c, kit, "radius-kit"))
                kitted += c.kind == "bend"
    if centerlines:
        for c in parts:
            if c.kind in ("bend", "tee", "cross", "connector", "reducer", *VERTICAL_KINDS) and (
                    c.carrier not in ("conduit", "jhook")):  # fmt: skip
                d.add(*_centerlines(c))
    if radii:
        for c in parts:
            if c.kind in ("bend", "tee", "cross", *VERTICAL_KINDS) and c.radius_mm:
                kit = kits.get(c.key, kits.get(c.pathway))
                d.add(*_radius_note(c, c.radius_mm if kit is None else kit))
    for c in sorted((c for c in parts if c.kind in VERTICAL_KINDS), key=lambda c: c.points[0][2]):
        d.add(*with_pull(c, _vertical_fitting(c, key_of[material_of(c.product)])))  # upper on top
    for c in parts:
        if c.kind == "riser":
            d.add(*with_pull(c, _riser(c, key_of[material_of(c.product)])))
        elif c.kind in END_PIECES:
            draw = {"blind-end": _blind_end, "box-connector": _box_connector}.get(
                c.kind, _end_piece)  # fmt: skip
            d.add(*with_pull(c, [draw(c, key_of[material_of(c.product)])]))
    hung = [t for t in trapezes(layout, parts, share=True) if len(t.holds) > 1] if share else []
    rods_of = {h.key: t.rods for t in hung for h in t.holds}
    if supports:
        for c in parts:
            if c.kind == "support" and c.key not in rods_of:
                d.add(*with_pull(c, _support(c)))
        for t in hung:
            d.add(*_shared_trapeze(t))
    if waterfalls:
        for c in parts:
            if c.kind == "waterfall":
                d.add(*with_pull(c, _waterfall(c, key_of[material_of(c.product)])))
                d.add(*_tubes(c, key_of[material_of(c.product)]))
    flagged = check_supports(layout, parts, share=share) if problems and supports else []
    by_key = {c.key: c for c in parts}
    by_key |= {c.key: c for c in runs(parts) if c.key not in by_key}  # run-level problems
    for prob in flagged:
        c = by_key[str(prob.refs[0])]
        marks: list[tuple[float, float]] = (
            _clashing(layout, rods_of.get(c.key) or rods(c), str(prob.refs[1]))
            if prob.kind == "support-clash"
            else [c.points[0][:2]]
        )
        r = 120.0 if prob.kind == "support-clash" else c.width_mm / 2 + 150
        for q in marks:
            d.add(Circle(q[0], q[1], r, style="support-problem", title=str(prob),
                         meta=_kind("problem")))  # fmt: skip
    if legend and used:
        if look == "revit":  # one line style for all: name the tray types instead
            kinds = sorted({c.carrier for c in parts if c.kind == "segment"})
            rows = [("Cable tray types", "")] + [(_CARRIER_LABELS.get(k, k.title()), "type")
                                                 for k in kinds]  # fmt: skip
        else:
            rows = [("Pathway materials", "")] + [(label, k) for k, label in used.items()]
        if supports and any(c.kind == "support" for c in parts):
            from . import tray_supports

            slugs = {s.slug for s in tray_supports.supports()}
            names = [tray_supports.support(m).name for m in
                     sorted({c.mount for c in parts if c.kind == "support"} & slugs)]  # fmt: skip
            if any(c.kind == "support" and c.mount not in slugs for c in parts):
                names = ["Trapeze and hanger rods", *names]
            rows.append((names[0] if len(names) == 1 else "Tray supports", "trapeze"))
        if any(c.kind == "riser" and not c.sloped for c in parts):
            rows.append(("Riser (vertical run), crossed", "riser-key"))
        if kitted:
            rows.append(("Bend radius kit", "kit-swatch"))
        if flagged:
            rows.append(("Support to check (check_supports)", "support-problem"))
        lw = 600 + max(text_width(t, 150) for t, _ in rows)
        lh = 300 + 420 * (len(rows) - 1)
        d.fit(300)
        at = open_corner(d, lw, lh, gap=400)
        if at is None:
            bounds = d.bounds()
            at = (bounds[2] + 600, bounds[1] + 300) if bounds else (0.0, 0.0)
        lx, ly = at
        d.add(Text(lx, ly + 80, rows[0][0], 160, anchor="start", style="detail-label"))
        ly += 300
        for label, k in rows[1:]:
            d.add(Rect(lx, ly, 440, 260, style=f"rail-{k}" if k in used else k))
            d.add(Text(lx + 600, ly + 130, label, 150, anchor="start", style="detail-label"))
            ly += 420
    return d.fit(300)


def pathway_plan(layout: Layout, *, supports: bool = True, waterfalls: bool = True,
                 title: str | None = None, radius_kits: Mapping[str, float] | None = None,
                 problems: bool = True, look: str = "material",
                 radii: bool = True, centerlines: bool = True,
                 share: bool = False) -> Drawing:  # fmt: skip
    """The floor plan with the layout's pathways drawn as installed: carriers by type and
    material, fittings, supports and waterfalls (``add_pathways``), in the ``look`` given,
    each swept fitting tagged with its inside radius unless ``radii`` is False, and its
    centerlines drawn through it unless ``centerlines`` is False. With ``share``, pathways
    that line up hang from one trapeze."""
    from ..spaces.floor import floor_plan
    from ..spaces.keys import run_key

    d = floor_plan(layout, title=title or f"{layout.name or layout.floor.name}: pathways")
    straights = {run_key(w, n) for w in layout.pathways for n in range(1, len(w.points))}
    d.items[:] = _underlaid(d.items, straights)
    return add_pathways(d, layout, supports=supports, waterfalls=waterfalls,
                        radius_kits=radius_kits, problems=problems, look=look,
                        radii=radii, centerlines=centerlines, share=share)  # fmt: skip
