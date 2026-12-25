"""Drawings of a routing graph and its routes: ``plan`` over the floor plan, and ``iso``, an
isometric view that shows the heights a route climbs and drops through.
"""

import itertools
import math
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from ..draw import Circle, Drawing, Line, Polygon, Polyline, Rect, Style, Text
from ..draw.text import text_width
from ..precision import fmt
from ..spaces.floor import Layout
from ..spaces.floor_plan import ROUTE_COLORS, floor_plan
from .bends import BendPoint, bends
from .graph import Graph
from .search import Route

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .assign import Assignment
    from .horizontal import Horizontal
    from .rules import Rules


RISK_COLORS = {"ok": "#2b8a3e", "near": "#e67700", "tight": "#c92a2a", "square": "#c92a2a",
               "free": "#868e96"}  # fmt: skip

_GRAPH = "#868e96"
_ISO = math.cos(math.radians(30)), math.sin(math.radians(30))


def _styles(d: Drawing, routes) -> None:
    d.styles.update({
        "graph-run": Style(stroke=_GRAPH, width=12.0, layer="routing/graph"),
        "graph-fitting": Style(stroke=_GRAPH, width=12.0, dash=True, layer="routing/graph"),
        "graph-drop": Style(stroke="#adb5bd", width=10.0, layer="routing/graph"),
        "graph-node": Style(fill="#ffffff", stroke=_GRAPH, width=8.0, layer="routing/graph"),
        "graph-label": Style(color="#343a40", layer="routing/labels"),
    })  # fmt: skip
    for n, _ in enumerate(routes):
        color = ROUTE_COLORS[n % len(ROUTE_COLORS)]
        d.styles[f"route-{n}"] = Style(stroke=color, width=60.0, opacity=0.85, layer="routing")
        d.styles[f"route-{n}-label"] = Style(color=color, layer="routing/labels")


def _bend_marks(d: Drawing, found: list[tuple[BendPoint, tuple[float, float]]],
                lines: list[tuple[tuple[float, float], ...]], size: float,
                width: float) -> None:  # fmt: skip
    """Mark each bend at its vertex (``found``: each bend with where it is drawn), colored by
    its risk, tagged with its name, radius and margin (and loss, for fiber). A tag goes just
    above and right of its mark when that is clear of every mark, every tag set before it and
    every route (``lines``, drawn ``width`` wide); otherwise it moves out into the first clear
    place round its mark, stepping outward, with a callout line back to the mark."""
    for risk, color in RISK_COLORS.items():
        d.styles[f"bend-{risk}"] = Style(fill="#ffffff", stroke=color, width=size / 6,
                                         layer="routing/bends")  # fmt: skip
        d.styles[f"bend-{risk}-label"] = Style(color=color, layer="routing/bends")
        d.styles[f"bend-{risk}-callout"] = Style(stroke=color, width=size / 10,
                                                 layer="routing/bends")  # fmt: skip
    text = size * 0.75
    r = size / 2
    taken = [(x - r, y - r, x + r, y + r) for _, (x, y) in found]
    route = _strokes(lines, width / 2, text)
    for b, (x, y) in found:
        tag = _bend_tag(b)
        w = text_width(tag, text)
        spot = _clear_spot(x, y, w, text, size, taken, route)
        tx, ty, anchor, box, moved = spot
        taken.append(box)
        d.add(Circle(x, y, r, style=f"bend-{b.risk}", title=_bend_text(b)))
        if moved:
            ex, ey = _nearest_on_box(box, x, y)
            k = math.hypot(ex - x, ey - y)
            if k > r:
                d.add(Line(x + (ex - x) * r / k, y + (ey - y) * r / k, ex, ey,
                           style=f"bend-{b.risk}-callout"))  # fmt: skip
        d.add(Text(tx, ty, tag, text, anchor=anchor, style=f"bend-{b.risk}-label",
                   title=_bend_text(b)))  # fmt: skip


def _strokes(lines, half: float, step: float) -> list[tuple[float, float, float, float]]:
    """Boxes along each polyline, every ``step`` or so, ``half`` out from it each way."""
    out = []
    for pts in lines:
        for (xa, ya), (xb, yb) in itertools.pairwise(pts):
            n = max(1, math.ceil(math.hypot(xb - xa, yb - ya) / step))
            for k in range(n + 1):
                x, y = xa + (xb - xa) * k / n, ya + (yb - ya) * k / n
                out.append((x - half, y - half, x + half, y + half))
    return out


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _clear_spot(x: float, y: float, w: float, h: float, size: float, taken, route):
    """Where a tag ``w`` by ``h`` goes for a mark at (x, y): (text x, text y, anchor, its box,
    whether it moved from its own place). Its own place is just above right of the mark; then
    eight ways round, in rings a mark apart, the first clear of ``taken`` and ``route``; if
    none is clear, its own place."""
    pad = h * 0.15

    def at(cx, cy, anchor):
        x0 = cx if anchor == "start" else cx - w if anchor == "end" else cx - w / 2
        return (x0 - pad, cy - h / 2 - pad, x0 + w + pad, cy + h / 2 + pad)

    own = (x + size * 0.7, y - size * 0.7, "start")
    tries = [own]
    for ring in range(1, 9):
        dist = size * (0.7 + 1.2 * ring)
        for k in (7, 1, 5, 3, 0, 4, 6, 2):  # up right, down right, up left, down left, …
            ux, uy = math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)
            anchor = "start" if ux > 0.1 else "end" if ux < -0.1 else "middle"
            tries.append((x + ux * dist, y + uy * dist + (uy * h / 2 if not ux else 0), anchor))
    for cx, cy, anchor in tries:
        box = at(cx, cy, anchor)
        if not any(_overlaps(box, t) for t in taken) and not any(_overlaps(box, t) for t in route):
            return cx, cy, anchor, box, (cx, cy, anchor) != own
    return *own, at(*own), False


def _nearest_on_box(box, x: float, y: float) -> tuple[float, float]:
    """The point of ``box`` nearest (x, y)."""
    return min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3])


def _rules_layer(d: Drawing, graph: Graph, rules) -> None:
    """Plenums as shaded areas, rated barriers as heavy lines with their sleeves, and every edge
    a hard rule takes out drawn over in red, dashed, on the ``routing/rules`` layer."""
    d.styles.update({
        "rule-plenum": Style(fill="#fff3bf", stroke="#e8b100", width=10.0, opacity=0.6,
                             layer="routing/rules"),
        "rule-barrier": Style(stroke="#c92a2a", width=50.0, layer="routing/rules"),
        "rule-sleeve": Style(fill="#ffffff", stroke="#c92a2a", width=12.0, layer="routing/rules"),
        "rule-pruned": Style(stroke="#c92a2a", width=40.0, dash=True, layer="routing/rules"),
        "rule-label": Style(color="#c92a2a", layer="routing/rules"),
    })  # fmt: skip
    for pl in rules.plenums:
        d.add(Polygon(tuple(pl.outline), style="rule-plenum", title=f"{pl.name} (plenum)"))
        x, y = pl.outline[0]
        d.add(Text(x + 100, y + 200, f"{pl.name} (plenum)", 150, anchor="start",
                   style="rule-label"))  # fmt: skip
    for b in rules.barriers:
        d.add(Polyline(tuple(b.points), style="rule-barrier", title=f"{b.name}, {b.rating_h:g} h"))
        x, y = b.points[0]
        d.add(Text(x + 120, y + 250, f"{b.name} ({b.rating_h:g} h)", 150, anchor="start",
                   style="rule-label"))  # fmt: skip
        for sx, sy in b.sleeves:
            d.add(Rect(sx - 90, sy - 90, 180, 180, style="rule-sleeve", title="Sleeve"))
    keys = {f.key for f in rules.pruned(graph)}
    for e in graph.edges:
        if e.key in keys:
            d.add(Polyline(tuple(p[:2] for p in e.points), style="rule-pruned",
                           title=f"{e.key}: ruled out"))  # fmt: skip


def _bend_tag(b: BendPoint) -> str:
    if b.radius_mm is None:
        return f"{b.name} free"
    tag = f"{b.name} R{b.radius_mm}"
    if b.margin_mm is not None and b.need_mm:
        tag += f" ({b.margin_mm:+.0f})"
    if b.loss_db is not None:
        tag += f" {b.loss_db:.2g} dB"
    return tag


def _bend_text(b: BendPoint) -> str:
    r = "free air" if b.radius_mm is None else f"{b.radius_mm} mm inside radius"
    return (f"{b.name}: {b.turn_deg} degrees in {b.key}, {r}, {b.risk}, "
            f"{fmt(b.distance_mm / 1000, 'length_m')} along")  # fmt: skip


def _label(r: Route) -> str:
    return (
        f"{r.a.removeprefix('rack:')} to {r.b.removeprefix('rack:')}: "
        f"{fmt(r.length_mm / 1000, 'length_m')}"
    )


def plan(
    layout: Layout,
    graph: Graph,
    routes: list[Route] | tuple[Route, ...] = (),
    *,
    nodes: bool = True,
    title: str | None = None,
    marks: bool = True,
    rules: "Rules | None" = None,
    **judge: Any,
) -> Drawing:
    """The floor plan with the routing graph drawn over it (runs solid, the ways through
    fittings dashed, drops lighter, ports and joints as small circles) and each route in its
    own color, labeled with its length. With ``marks``, each route's bends (``routing.bends``)
    are marked at their vertices, colored by risk and tagged with their name, radius and
    margin; ``judge`` (``cable``, ``bend_radius_mm``, ``fiber``, ``nm``) is passed on to
    ``bends`` to judge them for another cable or bound their loss.

    Parameters
    ----------
    layout
        The floor layout the graph was built from.
    graph
        The routing graph.
    routes
        Routes to draw.
    nodes
        Whether to draw the nodes.
    title
        The drawing's title, in place of the layout's name.
    marks
        Whether to mark each route's bends.
    rules
        The ``routing.rules.Rules`` routed with: its plenums, rated barriers and sleeves are
        drawn, and the edges its hard rules take out marked in red.
    **judge
        Passed on to ``routing.bends``.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = floor_plan(layout, clearances=False, problems=False, title=title)
    _styles(d, routes)
    if rules is not None:
        _rules_layer(d, graph, rules)
    for e in graph.edges:
        d.add(Polyline(tuple(p[:2] for p in e.points), style=f"graph-{e.kind}"
                       if e.kind in ("run", "fitting", "drop") else "graph-run",
                       title=f"{e.key}: {e.length_mm} mm"))  # fmt: skip
    if nodes:
        for n in graph.nodes.values():
            if n.kind in ("port", "joint", "drop"):
                d.add(Circle(n.at[0], n.at[1], 35, style="graph-node", title=n.id))
    x0, y0 = min(p[0] for p in layout.floor.outline), min(p[1] for p in layout.floor.outline)
    for i, r in enumerate(routes):
        pts = tuple(p[:2] for p in r.points())
        d.add(Polyline(pts, style=f"route-{i}", title=_label(r)))
        y = y0 - 200 - 260 * (len(routes) - 1 - i)
        d.add(Text(x0, y, _label(r), 170, anchor="start", style=f"route-{i}-label"))
    if marks:
        found = [(b, (float(b.at[0]), float(b.at[1]))) for r in routes for b in bends(r, **judge)]
        _bend_marks(d, found, [tuple(p[:2] for p in r.points()) for r in routes], 120, 60)
    return d


def _iso(p) -> tuple[float, float]:
    """An isometric view from the southeast: x east, y south, z up."""
    x, y, z = p
    return (x - y) * _ISO[0], (x + y) * _ISO[1] - z


def iso(
    graph: Graph,
    routes: list[Route] | tuple[Route, ...] = (),
    *,
    title: str = "",
    layout: Layout | None = None,
    marks: bool = True,
    **judge: Any,
) -> Drawing:
    """An isometric view of the routing graph, from the southeast and above: each edge at its
    height, each rack as a post from the floor to its top (or, given the ``layout``, as its
    box, so each drop lands on the cabinet's top at its waterfall), labeled with its key, and
    each route in its own color.

    Parameters
    ----------
    graph
        The routing graph.
    routes
        Routes to draw.
    title
        The drawing's title.
    layout
        The layout the graph was built from, to draw each rack as its box.
    marks
        Whether to mark each route's bends, as ``plan`` does.
    **judge
        Passed on to ``routing.bends``.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = Drawing(title=title)
    _styles(d, routes)
    d.styles["rack"] = Style(stroke="#495057", width=40.0, layer="routing/racks")
    d.styles["rack-box"] = Style(stroke="#495057", width=14.0, layer="routing/racks")
    boxes = {}
    if layout is not None:
        from ..spaces.keys import rack_key

        for p in layout.racks:
            boxes[rack_key(layout, p)] = p.box_mm
    for n in graph.nodes.values():
        if n.kind != "rack":
            continue
        label = n.id.removeprefix("rack:")
        if n.id in boxes:
            bx0, by0, bx1, by1 = boxes[n.id]
            top = n.at[2]
            for z in (0, top):
                ring = [(bx0, by0, z), (bx1, by0, z), (bx1, by1, z), (bx0, by1, z), (bx0, by0, z)]
                d.add(Polyline(tuple(_iso(q) for q in ring), style="rack-box", title=n.id))
            for cx, cy in ((bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)):
                (xa, ya), (xb, yb) = _iso((cx, cy, 0)), _iso((cx, cy, top))
                d.add(Line(xa, ya, xb, yb, style="rack-box"))
            x0, y0 = _iso((bx1, by1, 0))
        else:
            (x0, y0), (x1, y1) = _iso((n.at[0], n.at[1], 0)), _iso(n.at)
            d.add(Line(x0, y0, x1, y1, style="rack", title=n.id))
        d.add(Text(x0, y0 + 160, label, 150, style="graph-label"))
    d.styles["shadow"] = Style(stroke="#dee2e6", width=30.0, layer="routing/shadows")
    d.styles["level"] = Style(stroke="#ced4da", width=6.0, dash=True, layer="routing/shadows")
    for e in graph.edges:  # each run's shadow on the floor, and a plumb line from each end
        if e.kind in ("run", "riser"):
            d.add(Polyline(tuple(_iso((p[0], p[1], 0)) for p in e.points), style="shadow"))
    for n in graph.nodes.values():
        if n.kind == "port":
            (xa, ya), (xb, yb) = _iso((n.at[0], n.at[1], 0)), _iso(n.at)
            d.add(Line(xa, ya, xb, yb, style="level"))
    labeled: set[str] = set()
    for e in sorted(graph.edges, key=lambda e: (-e.length_mm, e.key)):  # each pathway, once
        if e.kind == "run" and e.pathway not in labeled:
            labeled.add(e.pathway)
            (xa, ya), (xb, yb) = _iso(e.points[0]), _iso(e.points[-1])
            z = e.points[0][2]
            d.add(Text((xa + xb) / 2, (ya + yb) / 2 - 140, f"{e.pathway} · {z} AFF", 130,
                       style="graph-label"))  # fmt: skip
    for e in graph.edges:
        style = f"graph-{e.kind}" if e.kind in ("run", "fitting", "drop") else "graph-run"
        d.add(Polyline(tuple(_iso(p) for p in e.points), style=style,
                       title=f"{e.key}: {e.length_mm} mm"))  # fmt: skip
    for i, r in enumerate(routes):
        pts = tuple(_iso(p) for p in r.points())
        d.add(Polyline(pts, style=f"route-{i}", title=_label(r)))
    if marks:
        found = [(b, _iso(b.at)) for r in routes for b in bends(r, **judge)]
        _bend_marks(d, found, [tuple(_iso(p) for p in r.points()) for r in routes], 150, 60)
    d.fit(margin=600)
    x, y, w, _ = d.view
    if routes:  # the routes' key in an open corner, clear of the drawing, else beside it
        from ..draw.layout import open_corner
        from ..draw.text import text_width

        kw = max(text_width(_label(r), 170) for r in routes) + 300
        kh = 260 * len(routes) + 200
        at = open_corner(d, kw, kh, gap=300, corner="top-left")
        kx, ky = at if at is not None else (x + w + 300, y)
        for i, r in enumerate(routes):
            d.add(Text(kx + 150, ky + 250 + 260 * i, _label(r), 170, anchor="start",
                       style=f"route-{i}-label"))  # fmt: skip
        d.fit(margin=600)
        x, y, w, _ = d.view
    if title:
        d.add(Text(x + w / 2, y - 100, title, 220, style="graph-label"))
    d.fit(margin=300)
    return d


FILL_COLORS = ((0.25, "#2b8a3e"), (0.75, "#e67700"), (1.0, "#c92a2a"))  # of each run's limit


def fills(
    layout: Layout, graph: Graph, assignment: "Assignment", *, title: str | None = None
) -> Drawing:
    """The floor plan with each run drawn by how full ``assignment`` (``routing.assign``)
    left it: its width grows with its fill and its color goes from green (under a quarter of
    its limit) through orange to red (at its limit), tagged with its fill and cable count.
    Cables with no route are listed at the top left.

    Parameters
    ----------
    layout
        The floor layout the graph was built from.
    graph
        The routing graph.
    assignment
        The cables assigned (``routing.assign``).
    title
        The drawing's title, in place of the layout's name.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = floor_plan(layout, clearances=False, problems=False, title=title)
    _styles(d, ())
    for e in graph.edges:
        d.add(Polyline(tuple(p[:2] for p in e.points), style="graph-run" if e.kind != "drop"
                       else "graph-drop", title=e.key))  # fmt: skip
    for n, (_, color) in enumerate(FILL_COLORS):
        d.styles[f"fill-{n}"] = Style(stroke=color, width=40.0, opacity=0.8, layer="routing/fill")
        d.styles[f"fill-{n}-label"] = Style(color=color, layer="routing/fill")
    by_key = {f.key: f for f in assignment.fills}
    taken: list = []
    for e in graph.edges:
        f = by_key.get(e.key)
        if f is None or e.kind != "run":
            continue
        share = f.fill_pct / f.limit_pct if f.limit_pct else 0.0
        n = next((k for k, (top, _) in enumerate(FILL_COLORS) if share <= top), 2)
        pts = tuple(p[:2] for p in e.points)
        d.add(Polyline(pts, stroke=FILL_COLORS[n][1], width=40 + 200 * min(share, 1.0),
                       style=f"fill-{n}", title=f"{f.key}: {fmt(f.fill_pct, 'fill_pct')} of "
                       f"{fmt(f.limit_pct, 'limit_pct')}, {len(f.cables)} cables"))  # fmt: skip
        if e.key in taken:
            continue
        taken.append(e.key)
        (xa, ya), (xb, yb) = pts[0], pts[-1]
        d.add(Text((xa + xb) / 2, (ya + yb) / 2 - 220, f"{fmt(f.fill_pct, 'fill_pct', places=0)} "
                                                       f"· {len(f.cables)}",
                   150, style=f"fill-{n}-label"))  # fmt: skip
    x0 = min(p[0] for p in layout.floor.outline)
    y0 = min(p[1] for p in layout.floor.outline)
    lost = [p for p in assignment.placed if p.route is None]
    placed = len(assignment.placed) - len(lost)
    d.add(Text(x0, y0 - 460, f"{placed} of {len(assignment.placed)} cables routed", 170,
               anchor="start", style="graph-label"))  # fmt: skip
    if lost:
        why = ", ".join(lost[0].conflict) or "no route"
        d.add(Text(x0, y0 - 200, f"{len(lost)} with no route: {why}", 170, anchor="start",
                   style="fill-2-label"))  # fmt: skip
    return d


def horizontal_plan(layout: Layout, result: "Horizontal", *, title: str | None = None) -> Drawing:
    """The floor plan with a horizontal routing result (``routing.horizontal.route``): each
    ceiling zone outlined (hard-lid zones shaded), each J-hook run as laid out with its hooks
    (the designer's solid, the branches the engine added dashed), each outlet tagged with its
    room and link length, and the problems listed at the top left.

    Parameters
    ----------
    layout
        The floor layout routed.
    result
        The ``routing.horizontal.Horizontal`` result.
    title
        The drawing's title, in place of the layout's name.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = floor_plan(layout, clearances=False, problems=False, title=title)
    d.styles.update({
        "zone": Style(stroke="#1971c2", width=20.0, dash=True, layer="routing/zones"),
        "zone-hard": Style(fill="#ced4da", stroke="#495057", width=20.0, opacity=0.5,
                           layer="routing/zones"),
        "zone-label": Style(color="#1971c2", layer="routing/zones"),
        "hook-run": Style(stroke="#e8590c", width=50.0, layer="routing/hooks"),
        "hook-branch": Style(stroke="#e8590c", width=30.0, dash=True, layer="routing/hooks"),
        "hook-sweep": Style(stroke="#e8590c", width=30.0, layer="routing/hooks"),
        "hook": Style(fill="#ffffff", stroke="#e8590c", width=12.0, layer="routing/hooks"),
        "hook-label": Style(color="#e8590c", layer="routing/labels"),
        "link-label": Style(color="#343a40", layer="routing/labels"),
        "problem-label": Style(color="#c92a2a", layer="routing/labels"),
        "problem-ring": Style(stroke="#c92a2a", width=40.0, layer="routing/labels"),
    })  # fmt: skip
    _zones(d, result.zones)
    for r in result.runs:  # hooks under the cables, so each sweep shows through its hook
        for h in r.hooks:
            d.add(Circle(h.x_mm, h.y_mm, 70, style="hook", title=f"{r.name} hook {h.number}"))
    for r in result.runs:
        d.add(Polyline(swept(r.points, r.radius_mm),
                       style="hook-branch" if r.generated else "hook-run",
                       title=f"{r.name}: {r.length_mm / 1000:g} m, {len(r.hooks)} hooks, "
                       f"{r.cables} of {r.capacity} cables, sweeps of {r.radius_mm} mm "
                       "radius at its turns"))  # fmt: skip
        for p, q, s in zip(r.points, r.points[1:], r.points[2:], strict=False):
            if _turns(p, q, s):
                d.add(Text(q[0] + 160, q[1] - 160, f"R{r.radius_mm}", 90, anchor="start",
                           style="hook-label", title=f"{r.name}: cables sweep round "
                           f"{r.radius_mm} mm here"))  # fmt: skip
        if not r.generated:
            (xa, ya), (xb, yb) = r.points[0], r.points[1]
            d.add(Text((xa + xb) / 2, (ya + yb) / 2 - 220,
                       f"{r.name} · {len(r.hooks)} hooks · {r.cables} cables", 150,
                       style="hook-label"))  # fmt: skip
    _junction_sweeps(d, result)
    flagged = {ref for p in result.problems for ref in p.refs}
    for lk in result.links:
        x, y = lk.points[-1][:2]
        style = "problem-label" if lk.outlet in flagged else "link-label"
        d.add(
            Text(
                x,
                y + 520,
                f"{lk.served_from} · {fmt(lk.length_m, 'length_m', places=1)}",
                130,
                style=style,
            )
        )
    x0 = min(p[0] for p in layout.floor.outline)
    y0 = min(p[1] for p in layout.floor.outline)
    lines = [str(p) for p in result.problems] or ["No problems."]
    for n, text in enumerate(reversed(lines)):
        d.add(Text(x0, y0 - 200 - 230 * n, text, 150, anchor="start",
                   style="problem-label" if result.problems else "link-label"))  # fmt: skip
    return d


def _turns(p, q, s) -> bool:
    return (q[0] - p[0]) * (s[1] - q[1]) - (q[1] - p[1]) * (s[0] - q[0]) != 0


def swept(
    points: Iterable[tuple[float, float]], radius_mm: float, steps: int = 8
) -> tuple[tuple[float, float], ...]:
    """A plan polyline with each corner replaced by a circular sweep of ``radius_mm`` (less
    where a leg is too short for it: at most half of either leg), so no corner is square.

    >>> swept(((0, 0), (1000, 0), (1000, 1000)), 100, steps=2)[1:4]
    ((900.0, 0.0), (970.7107, 29.2893), (1000.0, 100.0))
    """
    pts: list[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) < 3 or radius_mm <= 0:
        return tuple(pts)
    out = [pts[0]]
    for p, q, s in zip(pts, pts[1:], pts[2:], strict=False):
        la, lb = math.dist(p, q), math.dist(q, s)
        if not la or not lb or not _turns(p, q, s):
            out.append(q)
            continue
        u = ((q[0] - p[0]) / la, (q[1] - p[1]) / la)
        v = ((s[0] - q[0]) / lb, (s[1] - q[1]) / lb)
        cos = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))
        turn = math.acos(cos)
        t = min(radius_mm * math.tan(turn / 2), la / 2, lb / 2)
        r = t / math.tan(turn / 2)
        a = (q[0] - u[0] * t, q[1] - u[1] * t)
        side = 1 if u[0] * v[1] - u[1] * v[0] > 0 else -1
        c = (a[0] - u[1] * r * side, a[1] + u[0] * r * side)
        a0 = math.atan2(a[1] - c[1], a[0] - c[0])
        for k in range(steps + 1):
            ang = a0 + side * turn * k / steps
            out.append((round(c[0] + r * math.cos(ang), 4), round(c[1] + r * math.sin(ang), 4)))
    out.append(pts[-1])
    return tuple(out)


def _step(p, q) -> tuple[int, int]:
    return (q[0] > p[0]) - (q[0] < p[0]), (q[1] > p[1]) - (q[1] < p[1])


def _junction_sweeps(d: Drawing, result) -> None:
    """Where a link turns from one support onto another (off a run onto its branch, off tray
    onto hooks), draw its cables' sweep, once for each place and way."""
    seen = {
        (q, _step(p, q), _step(q, s))
        for r in result.runs  # drawn with their runs
        for p, q, s in zip(r.points, r.points[1:], r.points[2:], strict=False)
    }
    for lk in result.links:
        plan: list[tuple[int, int]] = []
        for p in lk.points:
            if not plan or plan[-1] != p[:2]:
                plan.append(p[:2])
        for p, q, s in zip(plan, plan[1:], plan[2:], strict=False):
            if not _turns(p, q, s):
                continue
            u, v = _step(p, q), _step(q, s)
            if (q, u, v) in seen:
                continue
            seen.add((q, u, v))
            r = lk.radius_mm
            near = (
                (q[0] - u[0] * r * 2, q[1] - u[1] * r * 2),
                q,
                (q[0] + v[0] * r * 2, q[1] + v[1] * r * 2),
            )
            d.add(Polyline(swept(near, r), style="hook-sweep",
                           title=f"{lk.outlet}: cables sweep round {r} mm here"))  # fmt: skip


def _zones(d: Drawing, zones) -> None:
    """Outline ceiling zones: hard-lid ones shaded, each named with its access."""
    for z in zones:
        access = z.assumption("access").value
        d.add(Polygon(tuple(z.outline), style="zone-hard" if access == "hard-lid" else "zone",
                      title=z.name))  # fmt: skip
        xs = [p[0] for p in z.outline]
        ys = [p[1] for p in z.outline]
        d.add(Text(min(xs) + 200, max(ys) - 200, f"{z.name} ({access})", 150, anchor="start",
                   style="zone-label"))  # fmt: skip


__all__ = ["fills", "horizontal_plan", "iso", "plan", "swept"]
