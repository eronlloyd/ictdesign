"""One cable's route drawn in elevation, unrolled along its length: the racks at its ends, the
trays it runs through at their heights, every bend and change of level, the supports and the
ceiling, true to scale both ways.

A route that turns corners cannot be seen in one elevation, so ``route_elevation`` lays its
straight legs end to end on one line, as a string would lie if it were pulled straight, with a
fold line at each turn. Heights stay true, so a drop, an offset between two levels and the room
left under the ceiling can be read off it. A table under it lists each leg: its pathway, size,
height, length and fullest stretch, and the turn at its end. Legs are measured from corner to
corner; the route's own length follows each bend's centerline and the sweep of its drops, so it
differs a little from their sum.

Given the cables' ``pathways.rack_paths``, it goes on into the two racks: down the vertical cable
manager, through the horizontal one and to the port's rack unit, with each manager's fill. Given
``coils``, the slack coiled in the trays is drawn where it lies.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> a = lay.place(Rack(cab, name="A1"), 1200, 1330)
>>> b = lay.place(Rack(cab, name="MDA"), 7100, 4000)
>>> lay.pathways += [Pathway("Row", ((900, 1865), (7400, 1865), (7400, 5400)), 304.8, 2700,
...                          product="generic:ladder-12x4")]
>>> plan = route_cables(lay, [Cable("A1-MDA", "A1", "MDA", CableLine.of("cat6a", 24))])
>>> [(leg.pathway, round(leg.length_mm), leg.turn) for leg in route_legs(lay, plan, "A1-MDA")]
[('Row', 5900, '90° right'), ('Row', 2670, '')]
>>> d = route_elevation(lay, plan, "A1-MDA")
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..precision import EPS, fmt
from ..spaces.routes import corner_legs, drops
from .components import SNAP_MM, VERTICAL_KINDS, Component, along, components, vertical_outline
from .managers import PANEL_WIDTH_MM
from .tray_supports import rod_at, supports

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..routing.tray_coils import SlackCoil
    from ..spaces.floor import Layout, PlacedRack, Point
    from .rack_paths import RackEnd, RackPaths
    from .routing import CablePlan

__all__ = ["RouteLeg", "route_elevation", "route_legs"]

BEYOND_MM = 600.0  # how much of a tray is drawn past the point where the cable leaves it
_DROP_RADIUS_MM = 100.0  # the curve a cable is drawn with as it leaves a tray
STRUT_MM = 42.0  # a trapeze's strut, in side view
_BRACKET_MM, _PLATE_MM = 51.0, 10.0  # a raceway's bracket, in side view
_BASE_MM = 152.0  # a rooftop base, 6 in wide


@dataclass(frozen=True, slots=True)
class RouteLeg:
    """One straight leg of a cable's route: the ``pathway`` it runs in, where it starts and ends
    in plan (``start``, ``end``) and along the unrolled route (``at_mm``, from where the cable
    joins its first tray), its ``length_mm``, the tray's height above the finished floor
    (``elevation_mm``), its width and depth, the fill of its fullest stretch in percent (None
    where the tray is not sized), and the ``turn`` in plan at its end, such as ``90° right`` as
    the cable goes (empty for the last leg and where the next runs straight on)."""

    pathway: str
    start: tuple[float, float]
    end: tuple[float, float]
    at_mm: float
    length_mm: float
    elevation_mm: float
    width_mm: float
    depth_mm: float
    fill_pct: float | None
    turn: str = ""


def route_legs(layout: Layout, plan: CablePlan, cable: str,
               parts: Iterable[Component] | None = None) -> tuple[RouteLeg, ...]:  # fmt: skip
    """The straight legs of ``cable``'s route, in order from its end ``a``.

    Parameters
    ----------
    layout
        The floor layout.
    plan
        A ``pathways.routing.CablePlan`` routed through ``layout``.
    cable
        The cable's name.
    parts
        The layout's pathway components; ``components(layout)`` by default.

    Returns
    -------
    tuple[RouteLeg, ...]
        The legs.
    """
    rc = plan.cable(cable)
    found = corner_legs(layout, rc.route.a, rc.route.b)
    size: dict[str, tuple[float, float]] = {}
    for c in components(layout) if parts is None else parts:
        if c.kind in ("segment", "jhook"):
            size.setdefault(c.pathway, (c.width_mm, c.depth_mm))
    ways = {w.name: w for w in layout.pathways}
    fills = [s for s in plan.segments if s.key in rc.segments]
    out = []
    at = 0.0
    for i, leg in enumerate(found):
        length = math.dist(leg.start, leg.end)
        here = [s.fill_pct for s in fills if s.pathway == leg.pathway and s.fill_pct is not None
                and _overlap(leg, s.component) is not None]  # fmt: skip
        w = ways[leg.pathway]
        width, depth = size.get(leg.pathway, (w.width_mm, 0.0))
        turn = _turn(leg, found[i + 1]) if i + 1 < len(found) else ""
        out.append(RouteLeg(leg.pathway, leg.start, leg.end, at, length, w.elevation_mm, width,
                            depth, max(here, default=None), turn))  # fmt: skip
        at += length
    return tuple(out)


def _overlap(leg, c: Component) -> tuple[float, float] | None:
    """Where component ``c`` lies along ``leg``'s line, in mm from its start, when it runs along
    it (before the start and past the end count too); None when it lies off the line."""
    ts = [along(leg.start, leg.end, p[:2], bounded=False) for p in c.points[:2]]
    if any(t is None for t in ts):
        return None
    lo, hi = sorted(t for t in ts if t is not None)
    return lo, hi


def _turn(a, b) -> str:
    """The turn in plan from leg ``a`` to leg ``b``, as someone walking the route takes it."""
    ux, uy = a.end[0] - a.start[0], a.end[1] - a.start[1]
    vx, vy = b.end[0] - b.start[0], b.end[1] - b.start[1]
    deg = round(math.degrees(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)))  # y is south
    return f"{abs(deg)}° {'right' if deg > 0 else 'left'}" if deg else ""


def _rack_span(p: PlacedRack, at, u) -> tuple[float, float]:
    """A rack's extent along direction ``u``, from plan point ``at``."""
    x0, y0, x1, y1 = p.box_mm
    ts = [(x - at[0]) * u[0] + (y - at[1]) * u[1] for x in (x0, x1) for y in (y0, y1)]
    return min(ts), max(ts)


def _styles():
    from ..draw import Style

    ink = "#1b1b1b"
    return {
        "floor": Style(stroke=ink, width=24.0, layer="spaces"),
        "ceiling": Style(stroke="#6f6f6f", width=14.0, linetype="DASHED", layer="spaces"),
        "rack": Style(fill="#eef0f2", stroke=ink, width=12.0, layer="equipment"),
        "tray": Style(fill="#c9ced6", stroke=ink, width=8.0, layer="pathways/carriers"),
        "fitting": Style(fill="#aab2bd", stroke=ink, width=8.0, layer="pathways/carriers"),
        "support": Style(fill="#e9e3d2", stroke="#5b5342", width=6.0, layer="pathways/supports"),
        "rod": Style(stroke="#5b5342", width=10.0, layer="pathways/supports"),
        "cable": Style(stroke="#0b5cad", width=26.0, layer="cabling"),
        "fold": Style(stroke="#b35c00", width=10.0, linetype="CENTER", layer="notes"),
        "fold-label": Style(color="#8a4700", layer="notes"),
        "label": Style(color=ink, layer="labels"),
        "level": Style(stroke="#8a8f96", width=6.0, layer="dimensions"),
        "level-label": Style(color="#444444", layer="dimensions"),
        "note": Style(color=ink, layer="notes"),
        "title": Style(color=ink, layer="notes"),
        "manager": Style(fill="#dfe8df", stroke="#4d6b4d", width=8.0, layer="equipment"),
        "over": Style(fill="#f6d5d2", stroke="#b3261e", width=12.0, layer="equipment"),
        "coil": Style(fill="#cfe0f3", stroke="#0b5cad", width=10.0, layer="cabling"),
        "tag": Style(fill="#ffffff", stroke="#0b5cad", width=10.0, layer="labels"),
    }


def route_elevation(layout: Layout, plan: CablePlan, cable: str, *, title: str | None = None,
                    supports: bool = True, paths: RackPaths | None = None,
                    coils: Iterable[tuple[float, SlackCoil]] = ()) -> Drawing:  # fmt: skip
    """One cable's route in elevation, its legs laid end to end along one line at true heights.

    Each leg shows its tray in side view with its fittings, its supports up to the ceiling and
    the cable inside it; a change of level shows the bends and the riser between them, and a
    fold line with the angle marks each turn in plan. The racks at the two ends stand where the
    cable drops to them, as wide as they are along the tray. Levels are marked on the right and
    each leg's length along the floor. The table under it has a row a leg, and the route's
    length: horizontal, vertical, slack and total, as the cable schedule gives it.

    Parameters
    ----------
    layout
        The floor layout.
    plan
        A ``pathways.routing.CablePlan`` routed through ``layout``.
    cable
        The cable's name.
    title
        The title; the cable and its two ends by default.
    supports
        Whether to draw the hangers and stands.
    paths
        The way on into the racks (``pathways.rack_paths.rack_paths``), for the ends it has.
    coils
        The slack coiled in the trays: how far along the legs each coil's middle is, in m from the
        first, and the coil. Those that overlap are piled up. Each is drawn on
        the tray's floor, though it may lie on other cables.

    Returns
    -------
    Drawing
        The elevation, in mm at full size.

    Raises
    ------
    RoutingError
        The plan has no such cable, or a coil is past the end of its trays.
    """
    from ..draw import Circle, Dim, Drawing, Line, Meta, Polygon, Polyline, Rect, Text
    from ..draw.drawing import standard_layers
    from ..draw.text import text_width
    from ..spaces.keys import rack_key

    parts = components(layout)
    rc = plan.cable(cable)
    r = rc.route
    run = route_legs(layout, plan, cable, parts)
    ends = (layout.racks[r.a], layout.racks[r.b])
    names = [p.rack.name or layout.identifier(p) or layout.location(p) for p in ends]
    total = sum(leg.length_mm for leg in run)
    size = max(110.0, total / 110)  # lettering that stays readable on a long route
    d = Drawing(units="mm", font=size, stroke=6.0, styles=_styles(), layers=standard_layers(),
                title=title or f"{cable}: route elevation, {names[0]} to {names[1]}",
                desc=f"The route of {cable} from {names[0]} to {names[1]}, unrolled along its "
                     f"length: {len(run)} legs, {fmt(r.length_m, 'm')} in all.")  # fmt: skip

    ways = [(run[0], -1.0, ends[0], 0.0), (run[-1], 1.0, ends[1], total)]
    levels: dict[int, str] = {0: "Finished floor 0"}
    heights: dict[int, list[str]] = {}  # the pathways at each height
    lo, hi = 0.0, total
    tops = []
    for leg, side, p, s in ways:  # the racks at the two ends
        u = _unit(leg.start, leg.end)
        at = leg.start if side < 0 else leg.end
        x0, x1 = (s + t for t in _rack_span(p, at, u))
        h = _height(p)
        lo, hi = min(lo, x0), max(hi, x1)
        d.add(Rect(x0, -h, x1 - x0, h, style="rack", title=f"{p.rack.name}, {h:g} mm high",
                   meta=Meta(id=rack_key(layout, p), kind="rack")))  # fmt: skip
        if paths and (inner := paths.end(cable, "a" if side < 0 else "b")):
            d.add(*_managers(p, inner, paths, s, at, u, h))
        levels.setdefault(round(h), f"Rack top +{h:g}")
        tops.append(h)

    # where the cable goes into each rack (its top, or up through the floor), and how far along
    # the tray it takes to turn down to it
    feet = [h if way[0].elevation_mm > 0 else 0.0 for way, h in zip(ways, tops, strict=True)]
    rounds = [
        min(_DROP_RADIUS_MM, abs(leg.elevation_mm + leg.depth_mm / 2 - foot), leg.length_mm / 2)
        for (leg, *_), foot in zip(ways, feet, strict=True)
    ]
    cable_pts: list[tuple[float, float]] = []
    by_way: dict[str, list[Component]] = {}
    for c in parts:
        for name in {c.pathway, *c.pathways}:
            by_way.setdefault(name, []).append(c)
    changes = _changes(parts)
    for i, leg in enumerate(run):
        z, depth = leg.elevation_mm, leg.depth_mm
        before = changes.get(_key(leg.start, run[i - 1].pathway, leg.pathway)) if i else None
        after = (changes.get(_key(leg.end, leg.pathway, run[i + 1].pathway))
                 if i + 1 < len(run) else None)  # fmt: skip
        first = 0.0 if i else -BEYOND_MM
        last = leg.length_mm if i + 1 < len(run) else leg.length_mm + BEYOND_MM
        for c in by_way.get(leg.pathway, ()):
            if c.kind == "segment" and c.pathway == leg.pathway:
                span = _overlap(leg, c)
            elif c.reach_mm and not c.vertical:
                t = along(leg.start, leg.end, c.points[0][:2], bounded=False)
                on = any(abs(ax * uy - ay * ux) < SNAP_MM / 1000 for ax, ay in c.arms
                         for ux, uy in (_unit(leg.start, leg.end),))  # fmt: skip
                span = None if t is None or not on else (t - c.reach_mm, t + c.reach_mm)
            elif supports and c.kind == "support" and c.pathway == leg.pathway:
                t = along(leg.start, leg.end, c.points[0][:2], bounded=False)
                if t is not None and first <= t <= last and not c.key.startswith("riser:"):
                    d.add(*_support(leg.at_mm + t, c, size))
                continue
            else:
                continue
            if span is None:
                continue
            a, b = max(span[0], first), min(span[1], last)
            if b - a <= EPS:
                continue
            lo, hi = min(lo, leg.at_mm + a), max(hi, leg.at_mm + b)
            d.add(Rect(leg.at_mm + a, -z - depth, b - a, depth,
                       style="tray" if c.kind == "segment" else "fitting", title=c.key,
                       meta=Meta(id=c.key, kind=c.kind)))  # fmt: skip
        start, end = leg.at_mm, leg.at_mm + leg.length_mm
        if not i:
            start += rounds[0]
        if i + 1 == len(run):
            end -= rounds[1]
        if before:
            start += _arm(before, leg.pathway)
        if after:
            end -= _arm(after, leg.pathway)
        cable_pts += [(start, z + depth / 2), (end, z + depth / 2)]
        if after:
            s = leg.at_mm + leg.length_mm
            for c in sorted(after, key=lambda c: c.pathway != leg.pathway):
                if c.kind == "riser":
                    continue
                way = -1.0 if c.pathway == leg.pathway else 1.0  # the way its arm points
                x = s + way * _shift(after)
                ring = vertical_outline(c)[0]
                d.add(Polygon(tuple((x + way * a, -c.points[0][2] - b) for a, b in ring),
                              style="fitting", title=f"{c.key}: {c.angle_deg:g}°",
                              meta=Meta(id=c.key, kind=c.kind)))  # fmt: skip
                mid = vertical_outline(c, band=(c.depth_mm / 2, c.depth_mm / 2))[0]
                arc = [(x + way * a, c.points[0][2] + b) for a, b in mid[: len(mid) // 2]]
                cable_pts += arc if way < 0 else arc[::-1]
            for c in after:
                if c.kind == "riser":
                    d.add(_riser(s, c, leg.pathway, after))
        at_level = heights.setdefault(round(z), [])
        if leg.pathway not in at_level:
            at_level.append(leg.pathway)

    vertical = {(x.rack, x.pathway): x.vertical_mm for x in drops(layout)}
    for (leg, side, _, s), foot, rad, i in zip(ways, feet, rounds, (r.a, r.b), strict=True):
        z = leg.elevation_mm + leg.depth_mm / 2
        down = 1.0 if z > foot else -1.0
        bend = [(s - side * rad * (1 - math.sin(a)), z - down * rad * (1 - math.cos(a)))
                for a in (k * math.pi / 16 for k in range(9))]  # fmt: skip
        tail = [*bend, (s, foot)]  # from the tray, round, and down to the rack
        if paths and (inner := paths.end(cable, "a" if side < 0 else "b")):
            at = leg.start if side < 0 else leg.end
            tail += _inside(layout.racks[i], inner, s, at, _unit(leg.start, leg.end), foot)
        cable_pts = [*tail[::-1], *cable_pts] if side < 0 else [*cable_pts, *tail]
        drop = vertical.get((i, leg.pathway))
        if drop is not None:
            d.add(Text(s - side * size * 0.6, -(z + foot) / 2, fmt(drop / 1000, "m"), size * 0.9,
                       anchor="start" if side < 0 else "end", style="label"))  # fmt: skip
    d.add(Polyline(tuple((x, -z) for x, z in _along(cable_pts)), style="cable", title=cable,
                   meta=Meta(id=f"cable:{cable}", kind="cable")))  # fmt: skip

    d.add(*_coiled(run, coils, total, size))
    for z, at_level in heights.items():
        levels[z] = f"{', '.join(at_level)} {z:+g}"
    ceiling = layout.floor.ceiling_mm
    slab = layout.floor.structure.raised_floor_mm or 0.0
    lo, hi = lo - size * 3, hi + size * 3
    d.add(Line(lo, 0, hi, 0, style="floor"), Line(lo, -ceiling, hi, -ceiling, style="ceiling"))
    levels.setdefault(round(ceiling), f"Ceiling +{ceiling:g}")
    if slab:
        d.add(Line(lo, slab, hi, slab, style="floor"))
        levels.setdefault(-round(slab), f"Slab -{slab:g}")
    head = -ceiling - size * 1.6
    for n, leg in enumerate(run, 1):  # numbered legs over the ceiling line, folds between them
        center = leg.at_mm + leg.length_mm / 2
        d.add(Circle(center, head, size * 0.85, style="tag"),
              Text(center, head, str(n), size, style="label"))  # fmt: skip
        d.add(Dim(leg.at_mm, slab + size * 2.2, leg.at_mm + leg.length_mm, slab + size * 2.2,
                  fmt(leg.length_mm / 1000, "m"), 0))  # fmt: skip
        if leg.turn:
            x = leg.at_mm + leg.length_mm
            d.add(Line(x, head + size * 0.8, x, slab + size * 0.6, style="fold"),
                  Text(x, head, leg.turn, size * 0.9, style="fold-label"))  # fmt: skip
    for (_, side, _, s), name in zip(ways, names, strict=True):
        x0, x1 = (s + t for t in _rack_span(ends[0 if side < 0 else 1],
                                            run[0].start if side < 0 else run[-1].end,
                                            _unit(run[0].start, run[0].end) if side < 0
                                            else _unit(run[-1].start, run[-1].end)))  # fmt: skip
        d.add(Text((x0 + x1) / 2, -size * 6, name, size * 1.2, style="label"))

    last_y = math.inf
    for z, label in sorted(levels.items()):
        y = min(-z, last_y - size * 1.5)
        d.add(Line(hi, -z, hi + size, -z, style="level"),
              Line(hi + size, -z, hi + size * 2, y, style="level"),
              Text(hi + size * 2.3, y, label, size, anchor="start",
                   style="level-label"))  # fmt: skip
        last_y = y

    rows = [("Leg", "Pathway", "Width × depth", "Height", "Length", "Fullest stretch",
             "Turn at its end")]  # fmt: skip
    for n, leg in enumerate(run, 1):
        change = ""
        if n < len(run) and run[n].elevation_mm != leg.elevation_mm:
            step = run[n].elevation_mm - leg.elevation_mm
            change = f"{'up' if step > 0 else 'down'} {fmt(abs(step), 'mm')}"
            bends = changes.get(_key(leg.end, leg.pathway, run[n].pathway), ())
            angle = next((c.angle_deg for c in bends if c.vertical), None)
            if angle is not None:
                change += f" through two {angle:g}° bends"
        rows.append((str(n), leg.pathway, f"{leg.width_mm:g} × {leg.depth_mm:g} mm",
                     f"{leg.elevation_mm:g} mm", fmt(leg.length_mm / 1000, "m"),
                     "not sized" if leg.fill_pct is None else f"{fmt(leg.fill_pct, 'pct')} full",
                     ", ".join(x for x in (leg.turn, change) if x) or "none"))  # fmt: skip
    top = slab + size * 5.5
    x = lo
    for column in zip(*rows, strict=True):
        for k, text in enumerate(column):
            d.add(Text(x, top + k * size * 1.7, text, size, anchor="start",
                       style="note" if k else "level-label"))  # fmt: skip
        x += max(text_width(t, size) for t in column) * 1.08 + size * 1.6
    d.add(Line(lo, top + size * 0.85, x - size * 1.6, top + size * 0.85, style="level"))
    d.add(Text(lo, top + len(rows) * size * 1.7 + size * 0.6,
               f"Route: {fmt(r.horizontal_m, 'm')} horizontal + {fmt(r.vertical_m, 'm')} "
               f"vertical + {fmt(r.slack_m, 'm')} slack = {fmt(r.length_m, 'm')}. "
               "The legs are unrolled at true scale, corner to corner; the route rounds them.",
               size, anchor="start", style="note"),
          *(Text(lo, top + (len(rows) + k) * size * 1.7 + size * 0.6, text, size, anchor="start",
                 style="note") for k, text in enumerate(_said(paths, cable, names), 1)),
          Text(lo, head - size * 2.6, d.title, size * 1.6, anchor="start",
               style="title"))  # fmt: skip
    return d.fit(size * 3)


def _unit(a, b) -> tuple[float, float]:
    n = math.dist(a, b)
    return ((b[0] - a[0]) / n, (b[1] - a[1]) / n) if n else (1.0, 0.0)


def _height(p: PlacedRack) -> float:
    from ..spaces.rack_views import frame

    return frame(p.rack.rack_type).height_mm


def _key(at, a: str, b: str) -> tuple:
    return (round(at[0]), round(at[1]), *sorted((a, b)))


def _changes(parts: Iterable[Component]) -> dict[tuple, list[Component]]:
    """Each change of level's two vertical fittings and its riser, by the plan point the two
    pathways meet at and their names."""
    groups: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind in VERTICAL_KINDS:
            groups.setdefault(c.key.removeprefix("fitting:").rpartition(":")[0], []).append(c)
        elif c.kind == "riser":
            groups.setdefault(c.key.removeprefix("riser:"), []).append(c)
    out = {}
    for group in groups.values():
        bends = [c for c in group if c.vertical]
        if len(bends) == 2:
            mid = [(p + q) / 2 for p, q in zip(bends[0].points[0][:2], bends[1].points[0][:2],
                                               strict=True)]  # fmt: skip
            out[_key(mid, *bends[0].pathways)] = group
    return out


def _shift(group: list[Component]) -> float:
    """How far each of an offset's bends stands from the point the two pathways meet at."""
    a, b = (c.points[0][:2] for c in group if c.vertical)
    return math.dist(a, b) / 2


def _arm(group: list[Component], pathway: str) -> float:
    """How far a change of level takes from ``pathway``'s run."""
    return _shift(group) + next(c.reach_mm for c in group if c.vertical and c.pathway == pathway)


def _riser(s: float, c: Component, before: str, group: list[Component]):
    """A riser in side view between its two bends, square to its slope."""
    from ..draw import Meta, Polygon

    (x0, y0, z0), (x1, y1, z1) = c.points
    half = math.dist((x0, y0), (x1, y1)) / 2
    top = max((g for g in group if g.vertical), key=lambda g: g.points[0][2])
    way = -1.0 if top.pathway == before else 1.0  # the upper bend's side of the change
    ax, az, bx, bz = s - way * half, z0, s + way * half, z1
    n = math.dist((ax, az), (bx, bz))
    nx, nz = (bz - az) / n * c.depth_mm / 2, -(bx - ax) / n * c.depth_mm / 2
    ring = ((ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz))
    return Polygon(tuple((x, -z) for x, z in ring), style="tray", title=c.key,
                   meta=Meta(id=c.key, kind="riser"))  # fmt: skip


def _support(x: float, c: Component, size: float) -> list:
    """A trapeze's rod and strut, or a floor stand, in side view."""
    from ..draw import Line, Meta, Rect

    top, bottom = c.points[0][2], c.points[1][2]
    slugs = {s.slug: s.mount for s in supports()}
    if slugs.get(c.mount) in ("rod", "c", "runway"):  # a raceway's bracket, thin under it
        plate = [Rect(x - _BRACKET_MM / 2, -bottom, _BRACKET_MM, _PLATE_MM, style="support",
                      title=c.key, meta=Meta(id=c.key, kind="support"))]  # fmt: skip
        found = rod_at(c)
        if found is None:
            return plate
        if (low := found[1]) > bottom:  # the strap of a C-bracket, up to its rod
            plate.append(Rect(x - _BRACKET_MM / 2, -low, _BRACKET_MM, low - bottom, style="support",
                              title=c.key, meta=Meta(id=c.key, kind="support")))  # fmt: skip
        return [Line(x, -top, x, -low, style="rod"), *plate]
    if slugs.get(c.mount) in ("cabinet", "roof"):  # what the tray lies on, under it
        return [Rect(x - _BASE_MM / 2, -top, _BASE_MM, max(top - bottom, _PLATE_MM),
                     style="support", title=c.key, meta=Meta(kind="support"))]  # fmt: skip
    if top == bottom and not c.mount.startswith("racking:"):  # a wall arm, seen from its end
        return [Rect(x - STRUT_MM / 2, -bottom, STRUT_MM, STRUT_MM, style="support", title=c.key,
                     meta=Meta(id=c.key, kind="support"))]  # fmt: skip
    if c.mount == "stand":
        return [Rect(x - STRUT_MM / 2, -top, STRUT_MM, top - bottom, style="support",
                     title=c.key, meta=Meta(id=c.key, kind="support"))]  # fmt: skip
    return [Line(x, -top, x, -bottom, style="rod"),
            Rect(x - STRUT_MM / 2, -bottom, STRUT_MM, STRUT_MM, style="support", title=c.key,
                 meta=Meta(id=c.key, kind="support"))]  # fmt: skip


def _along(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The points without repeats."""
    return [points[0], *(q for p, q in pairwise(points) if math.dist(p, q) > EPS)]


def _managers(p: PlacedRack, inner: RackEnd, paths: RackPaths, s: float, at: Point, u: Point,
              height: float) -> list[Any]:  # fmt: skip
    """The managers of a rack on the cable's face, in side view, and the port's rack unit."""
    from ..draw import Circle, Meta, Rect
    from .rack_paths import horizontal_managers, unit_height_mm, vertical_managers

    def span(left: float, back: float, width: float, depth: float) -> tuple[float, float]:
        ts = [(x - at[0]) * u[0] + (y - at[1]) * u[1] for x, y in (
            p.local(left + i * width / 2, back + j * depth / 2)
            for i in (-1, 1) for j in (-1, 1))]  # fmt: skip
        return s + min(ts), s + max(ts)

    def look(name: str) -> tuple[str, str]:
        found = paths.manager(inner.rack, name)
        if found is None:
            return "manager", f"{name}, empty"
        return ("over" if found.status == "over" else "manager",
                f"{name}, {fmt(found.fill_pct, 'pct')} full")  # fmt: skip

    wide, deep = _footprint(p)
    out: list[Any] = []
    for m in vertical_managers(p, inner.face):
        x0, x1 = span(m.left_mm, m.back_mm, m.width_mm, m.depth_mm)
        style, title = look(m.name)
        out.append(Rect(x0, -height, x1 - x0, height, style=style, title=title,
                        meta=Meta(id=f"{inner.rack}:{m.name}", kind="manager")))  # fmt: skip
    for dev in horizontal_managers(p):
        if dev.face != inner.face:
            continue
        depth = dev.device_type.depth_mm or 0.0
        x0, x1 = span(wide / 2, depth / 2 if dev.face == "front" else deep - depth / 2,
                      PANEL_WIDTH_MM, depth)  # fmt: skip
        tall = dev.device_type.u_height * p.rack.rack_type.unit_mm
        mid = unit_height_mm(p, (dev.position or 0) + (dev.device_type.u_height - 1) / 2)
        style, title = look(dev.label)
        out.append(Rect(x0, -mid - tall / 2, x1 - x0, tall, style=style, title=title,
                        meta=Meta(id=f"{inner.rack}:{dev.label}", kind="manager")))  # fmt: skip
    x0, x1 = span(wide / 2, 0.0 if inner.face == "front" else deep, 0.0, 0.0)
    out.append(Circle(x0, -inner.height_mm, 18.0, style="tag",
                      title=f"{inner.cable} plugs in at U{inner.u:g}"))  # fmt: skip
    return out


def _footprint(p: PlacedRack) -> tuple[float, float]:
    from ..spaces.rack_views import frame

    f = frame(p.rack.rack_type)
    return f.width_mm, f.depth_mm


def _inside(p: PlacedRack, inner: RackEnd, s: float, at: Point, u: Point,
            foot: float) -> list[tuple[float, float]]:  # fmt: skip
    """A cable's way from where it reaches its rack to its port: across to the vertical manager,
    along it, through the horizontal one and on to the unit."""
    from .rack_paths import horizontal_managers, unit_height_mm, vertical_managers

    def along_leg(left: float, back: float) -> float:
        x, y = p.local(left, back)
        return s + (x - at[0]) * u[0] + (y - at[1]) * u[1]

    wide, deep = _footprint(p)
    port = along_leg(wide / 2, 0.0 if inner.face == "front" else deep)
    down = next((m for m in vertical_managers(p, inner.face) if m.name == inner.vertical), None)
    x = along_leg(down.left_mm, down.back_mm) if down else port
    level = next((unit_height_mm(p, (d.position or 0) + (d.device_type.u_height - 1) / 2)
                  for d in horizontal_managers(p) if d.label == inner.horizontal),
                 inner.height_mm)  # fmt: skip
    return [(x, foot), (x, level), (port, level), (port, inner.height_mm)]


def _coiled(run: Sequence[RouteLeg], coils: Iterable[tuple[float, SlackCoil]], total: float,
            size: float) -> list[Any]:  # fmt: skip
    """The coils in side view on the floor of their trays, those that overlap one on another."""
    from ..draw import Meta, Rect, Text
    from .routing import RoutingError

    out: list[Any] = []
    lying: list[tuple[float, float, float]] = []  # (from, to, top) of each one drawn
    for at_m, coil in coils:
        at, half = at_m * 1000, coil.outside_mm / 2
        if not 0 <= at <= total:
            raise RoutingError(f"The trays run {fmt(total / 1000, 'm')}, so no coil lies "
                               f"{at_m:g} m along them.")  # fmt: skip
        leg = next(x for x in run if at <= x.at_mm + x.length_mm + EPS)
        under = [t for a, b, t in lying if a < at + half and at - half < b]
        low = max([leg.elevation_mm, *under])
        top = low + coil.bundle_mm
        lying.append((at - half, at + half, top))
        many = f"{coil.cable.count} × " if coil.cable.count > 1 else ""
        said = f"{many}{fmt(coil.length_m, 'm')} of slack"
        out += [Rect(at - half, -top, 2 * half, coil.bundle_mm, style="coil",
                     title=f"{said}, {coil.turns:.0f} turns {coil.outside_mm:g} mm across",
                     meta=Meta(kind="coil"))]  # fmt: skip
        if not under:
            out.append(Text(at, -leg.elevation_mm + size * 0.9, said, size * 0.9, style="label"))
    return out


def _said(paths: RackPaths | None, cable: str, names: Sequence[str]) -> list[str]:
    """A line for each end that goes on into its rack: its managers, their fill, its length."""
    out = []
    for end, name in zip("ab", names, strict=True):
        inner = paths.end(cable, end) if paths else None
        if paths is None or inner is None:
            continue
        way = [
            f"{n} ({fmt(f.fill_pct, 'pct')} full{', OVER its limit' * (f.status == 'over')})"
            for n in (inner.vertical, inner.horizontal)
            if (f := paths.manager(inner.rack, n))
        ]
        through = f"through {' and '.join(way)} " if way else ""
        out.append(f"In {name}: {through}to unit {inner.u:g}, {fmt(inner.inside_m, 'm')} taken "
                   "from the slack.")  # fmt: skip
    return out
