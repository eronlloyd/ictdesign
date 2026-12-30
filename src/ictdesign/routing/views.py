"""Drawings of a routing graph and its routes: ``plan`` over the floor plan, and ``iso``, an
isometric view that shows the heights a route climbs and drops through.
"""

import itertools
import math
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from ..draw import Circle, Dim, Drawing, Line, Polygon, Polyline, Rect, Style, Text
from ..draw.drawing import text_box
from ..draw.text import text_width
from ..precision import EPS, fmt
from ..spaces.floor import Layout
from ..spaces.floor_plan import ROUTE_COLORS, floor_plan
from .bends import BendPoint, bends
from .graph import Graph, RoutingError
from .search import Route

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .assign import Assignment
    from .horizontal import Horizontal
    from .rules import Rules


_RISK_COLORS = {"ok": "#2b8a3e", "near": "#e67700", "tight": "#c92a2a", "square": "#c92a2a",
               "free": "#868e96"}  # fmt: skip

_Point = tuple[float, float]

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
    for risk, color in _RISK_COLORS.items():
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


def _label(graph: Graph, r: Route) -> str:
    return f"{graph.name(r.a)} to {graph.name(r.b)}: {fmt(r.length_mm / 1000, 'length_m')}"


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
    d = floor_plan(layout, grouped=False, clearances=False, problems=False, title=title)
    _styles(d, routes)
    if rules is not None:
        _rules_layer(d, graph, rules)
    for e in graph.edges:
        if e.kind == "cabinet":  # to each port inside a cabinet: drawn only on a route
            continue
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
        d.add(Polyline(pts, style=f"route-{i}", title=_label(graph, r)))
        y = y0 - 200 - 260 * (len(routes) - 1 - i)
        d.add(Text(x0, y, _label(graph, r), 170, anchor="start", style=f"route-{i}-label"))
    if marks:
        found = [(b, (float(b.at[0]), float(b.at[1]))) for r in routes for b in bends(r, **judge)]
        _bend_marks(d, found, [tuple(p[:2] for p in r.points()) for r in routes], 120, 60)
    return d


def _iso(p) -> tuple[float, float]:
    """An isometric view from the southeast: x east, y south, z up."""
    x, y, z = p
    return (x - y) * _ISO[0], (x + y) * _ISO[1] - z


def _name_runs(d: Drawing, names: Sequence[tuple[str, _Point, _Point]], size: float = 130) -> None:
    """Name each run beside it, clear of the lines and of the other text drawn so far; where no
    place along it is clear, in the one that touches the least."""
    lines = [ab for it in d.items if isinstance(it, Polyline)
             for ab in itertools.pairwise(it.points)]  # fmt: skip
    lines += [((it.x1, it.y1), (it.x2, it.y2)) for it in d.items if isinstance(it, Line)]
    taken = [_extent(it) for it in d.items if isinstance(it, Text)]
    for text, (xa, ya), (xb, yb) in names:
        best: tuple[int, Text] | None = None
        for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.1, 0.9):
            x, y = xa + (xb - xa) * f, ya + (yb - ya) * f
            falls = (xb - xa) * (yb - ya) >= 0  # to the right, so the room above is at its right
            for dy, anchor in ((-size, "start" if falls else "end"),
                               (size, "end" if falls else "start")):  # fmt: skip
                t = Text(x, y + dy, text, size, anchor=anchor, style="graph-label")
                x0, y0, x1, y1 = _extent(t)
                box = (x0 - size / 4, y0 - size / 4, x1 + size / 4, y1 + size / 4)
                hits = sum(_crosses(a, b, box) for a, b in lines) + 10 * sum(
                    box[0] < q[2] and q[0] < box[2] and box[1] < q[3] and q[1] < box[3]
                    for q in taken)  # fmt: skip
                if best is None or hits < best[0]:
                    best = (hits, t)
            if best is not None and best[0] == 0:
                break
        if best is not None:
            d.add(best[1])
            taken.append(_extent(best[1]))


def _extent(t: Text) -> tuple[float, float, float, float]:
    xs, ys = zip(*text_box(t), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _crosses(a: _Point, b: _Point, box: tuple[float, float, float, float]) -> bool:
    """Whether the line from ``a`` to ``b`` passes through ``box`` (x0, y0, x1, y1)."""
    lo, hi = 0.0, 1.0
    for p, q, low, high in ((a[0], b[0], box[0], box[2]), (a[1], b[1], box[1], box[3])):
        if abs(q - p) < EPS:
            if not low <= p <= high:
                return False
            continue
        t0, t1 = sorted(((low - p) / (q - p), (high - p) / (q - p)))
        lo, hi = max(lo, t0), min(hi, t1)
    return lo <= hi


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
        if n.kind != "rack" or "/" in n.id:  # a cabinet, not a port in it (routing.equipment)
            continue
        label = graph.name(n.id)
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
    names: list[tuple[str, _Point, _Point]] = []
    for e in sorted(graph.edges, key=lambda e: (-e.length_mm, e.key)):  # each pathway, once
        if e.kind == "run" and e.pathway not in labeled:
            labeled.add(e.pathway)
            names.append((f"{e.pathway} · {e.points[0][2]} AFF",
                          _iso(e.points[0]), _iso(e.points[-1])))  # fmt: skip
    for e in graph.edges:
        if e.kind == "cabinet":  # to each port: drawn only where a route takes it
            continue
        style = (f"graph-{e.kind}" if e.kind in ("run", "fitting", "drop")
                 else "graph-drop" if e.kind == "manager" else "graph-run")  # fmt: skip
        d.add(Polyline(tuple(_iso(p) for p in e.points), style=style,
                       title=f"{e.key}: {e.length_mm} mm"))  # fmt: skip
    for i, r in enumerate(routes):
        pts = tuple(_iso(p) for p in r.points())
        d.add(Polyline(pts, style=f"route-{i}", title=_label(graph, r)))
    if marks:
        found = [(b, _iso(b.at)) for r in routes for b in bends(r, **judge)]
        _bend_marks(d, found, [tuple(_iso(p) for p in r.points()) for r in routes], 150, 60)
    _name_runs(d, names)
    d.fit(margin=600)
    x, y, w, _ = d.view
    if routes:  # the routes' key in an open corner, clear of the drawing, else beside it
        from ..draw.layout import open_corner
        from ..draw.text import text_width

        kw = max(text_width(_label(graph, r), 170) for r in routes) + 300
        kh = 260 * len(routes) + 200
        at = open_corner(d, kw, kh, gap=300, corner="top-left")
        kx, ky = at if at is not None else (x + w + 300, y)
        for i, r in enumerate(routes):
            d.add(Text(kx + 150, ky + 250 + 260 * i, _label(graph, r), 170, anchor="start",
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
    d = floor_plan(layout, grouped=False, clearances=False, problems=False, title=title)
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


# Fill in percent, up to each band's top, and its color: the 25 % initial target is the third.
HEAT_BANDS = ((10.0, "#fff3bf"), (20.0, "#ffd43b"), (25.0, "#fd7e14"), (35.0, "#e03131"),
              (math.inf, "#862e9c"))  # fmt: skip


def _to_segment(px: float, py: float, a, b) -> float:
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if not length2 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def congestion(graph: Graph, assignment: "Assignment", *, cell_mm: float = 250.0,
               radius_mm: float = 1000.0) -> list[tuple[float, float, float]]:  # fmt: skip
    """A heat field of tray congestion over the floor: for each ``cell_mm`` square near a run
    that carries cables, its center and the fill (in percent) of the fullest run near it,
    fading with distance over ``radius_mm`` (a Gaussian, so a cell on a run reads the run's
    own fill and one ``radius_mm`` away about a third of it). Cells under 1 % are left out.

    Parameters
    ----------
    graph
        The routing graph.
    assignment
        The cables assigned (``routing.assign``, or a ``routing.demand.Plan``'s).
    cell_mm
        The size of each cell.
    radius_mm
        How far a run's fill spreads.

    Returns
    -------
    list[tuple[float, float, float]]
        Each cell's center (x, y, in mm) and its heat, in percent fill.

    Examples
    --------
    >>> from ictdesign.cabling.cables import CableLine
    >>> from ictdesign.routing import Request, assign, build
    >>> from ictdesign.routing.catalog import hall
    >>> lay = hall(1, 4)
    >>> g = build(lay)
    >>> done = assign(g, lay, [Request("a", "rack:R000", "rack:R003", CableLine.custom(3.0, 500))])
    >>> peak = max(h for _, _, h in congestion(g, done))
    >>> 0.95 < peak / max(f.fill_pct for f in done.fills) <= 1  # cells sit near, not on, a run
    True
    """
    if cell_mm <= 0 or radius_mm <= 0:
        raise RoutingError("cell_mm and radius_mm must be above 0.")
    by_key = {f.key: f.fill_pct for f in assignment.fills}
    runs = [(tuple(p[:2] for p in e.points), by_key[e.key]) for e in graph.edges
            if e.kind == "run" and by_key.get(e.key)]  # fmt: skip
    if not runs:
        return []
    reach = 3 * radius_mm
    xs = [x for pts, _ in runs for x, _ in pts]
    ys = [y for pts, _ in runs for _, y in pts]
    x0, y0 = min(xs) - reach, min(ys) - reach
    nx = math.ceil((max(xs) + reach - x0) / cell_mm)
    ny = math.ceil((max(ys) + reach - y0) / cell_mm)
    out = []
    for i in range(nx):
        cx = x0 + (i + 0.5) * cell_mm
        for j in range(ny):
            cy = y0 + (j + 0.5) * cell_mm
            heat = 0.0
            for pts, pct in runs:
                if pct <= heat:
                    continue
                d = min(_to_segment(cx, cy, a, b) for a, b in itertools.pairwise(pts))
                if d < reach:
                    heat = max(heat, pct * math.exp(-((d / radius_mm) ** 2)))
            if heat >= 1.0:
                out.append((cx, cy, heat))
    return out


def congestion_map(
    layout: Layout,
    graph: Graph,
    assignment: "Assignment",
    *,
    cell_mm: float = 250.0,
    radius_mm: float = 1000.0,
    title: str | None = None,
) -> Drawing:
    """The floor plan under a heat map of tray congestion (``congestion``): each cell shaded by
    the fill of the fullest run near it, in bands up to the 25 % initial target and past it
    (``HEAT_BANDS``), with a key beside the floor. Draw the trays over it with
    ``pathways.detail.add_pathways`` to see the fittings the heat gathers at.

    Parameters
    ----------
    layout
        The floor layout the graph was built from.
    graph
        The routing graph.
    assignment
        The cables assigned (``routing.assign``, or a ``routing.demand.Plan``'s).
    cell_mm
        The size of each cell.
    radius_mm
        How far a run's fill spreads.
    title
        The drawing's title, in place of the layout's name.

    Returns
    -------
    Drawing
        The drawing.
    """
    name = layout.name or layout.floor.name
    d = floor_plan(layout, grouped=False, clearances=False, problems=False,
                   title=title or f"{name}: tray congestion")  # fmt: skip
    for n, (_, color) in enumerate(HEAT_BANDS):
        d.styles[f"heat-{n}"] = Style(fill=color, stroke=None, opacity=0.7, layer="routing/heat")
    d.styles["heat-label"] = Style(color="#343a40", layer="routing/heat")
    half = cell_mm / 2
    for x, y, heat in congestion(graph, assignment, cell_mm=cell_mm, radius_mm=radius_mm):
        n = next(k for k, (top, _) in enumerate(HEAT_BANDS) if heat < top)
        d.add(Rect(x - half, y - half, cell_mm, cell_mm, style=f"heat-{n}",
                   title=f"{heat:.0f}% fill nearby"))  # fmt: skip
    x1 = max(p[0] for p in layout.floor.outline)
    y0 = min(p[1] for p in layout.floor.outline)
    key = 400.0
    d.add(Text(x1 + 600, y0 + 1800, "Fill of the nearest tray", 170, anchor="start",
               style="heat-label"))  # fmt: skip
    low = 0.0
    for n, (top, _) in enumerate(HEAT_BANDS):
        y = y0 + 2100 + n * (key + 150)
        d.add(Rect(x1 + 600, y, key, key, style=f"heat-{n}"))
        label = f"{low:g} to {top:g} %" if math.isfinite(top) else f"over {low:g} %"
        d.add(Text(x1 + 600 + key + 150, y + key / 2, label, 150, anchor="start",
                   style="heat-label"))  # fmt: skip
        low = top
    return d


def slack_plan(layout: Layout, graph: Graph, assignment: "Assignment", slack: Any, stores: Any, *,
               title: str | None = None) -> Drawing:  # fmt: skip
    """The floor plan with each cable's route (``plan``) and its slack (``routing.slack``):
    each store drawn as a ring where it sits (beside its rack, or on its tray where the cables
    pass), labeled with its name, kind, coil diameter and how much of it is used, and with a
    leader, each loop in it (cable, length, where it was asked); each droop named at its
    waterfall; and the problems listed under the routes.

    Parameters
    ----------
    layout
        The floor layout the graph was built from.
    graph
        The routing graph.
    assignment
        The cables assigned (``routing.assign``).
    slack
        The ``routing.slack.Plan`` for them.
    stores
        The stores it was placed in.
    title
        The drawing's title, in place of the layout's name.

    Returns
    -------
    Drawing
        The drawing.
    """
    from ..spaces.keys import rack_key

    routes = [p.route for p in assignment.placed if p.route]
    d = plan(layout, graph, routes, nodes=False, title=title, marks=False)
    d.styles.update(_ANNOTATION_STYLES)
    d.styles["store"] = Style(stroke="#7048e8", width=40.0, layer="routing/slack")
    d.styles["store-label"] = Style(color="#7048e8", layer="routing/slack")
    boxes = {rack_key(layout, pr): pr.box_mm for pr in layout.racks}
    runs: dict[str, list] = {}
    for r in routes:
        for e in r.edges:
            if e.kind == "run" and e.pathway:
                runs.setdefault(e.pathway, []).append(e)
    tops: dict[str, float] = {}  # where the last label at each place begins, to go above it
    for s in stores:
        k = sum(1 for o in stores[: stores.index(s)] if o.at == s.at)
        if s.at in boxes:
            x0, y0, x1, y1 = boxes[s.at]
            x, y = x1 + 250 + 450 * k, (y0 + y1) / 2
        elif runs.get(s.at.removeprefix("pathway:")):
            e = runs[s.at.removeprefix("pathway:")][-1]
            (xa, ya, _), (xb, yb, _) = e.points[0], e.points[-1]
            x, y = (xa + xb) / 2, (ya + yb) / 2
        else:
            continue
        d.add(Circle(x, y, 180, style="store", title=s.name))
        lines = [
            f"{s.name} ({s.kind}, {s.coil_diameter_mm:g} mm coils): "
            f"{slack.used.get(s.name, 0) / 1000:.1f} of {s.capacity_mm / 1000:.1f} m used"
        ]
        lines += [f"{lp.cable}: {lp.length_mm / 1000:.1f} m loop, asked {lp.where}"
                  for lp in slack.loops if lp.store == s.name]  # fmt: skip
        tx = x + 500
        ty = min(y - 900, tops.get(s.at, math.inf) - 400)
        tops[s.at] = ty - 230 * (len(lines) - 1)
        d.add(Line(tx, ty + 60, x + 130, y - 130, arrow="end", style="note-leader"))
        for i, text in enumerate(lines):
            d.add(Text(tx, ty - 230 * (len(lines) - 1 - i), text, 170 if i == 0 else 150,
                       anchor="start", style="store-label" if i == 0 else "note"))  # fmt: skip
    seen = set()
    for lp in slack.droops:
        if lp.store in seen:
            continue
        seen.add(lp.store)
        e = next(e for r in routes for e in r.edges if e.key == lp.store)
        x, y, _ = e.points[0]
        text = f"droop {lp.length_mm / 1000:.1f} m, {lp.coil_diameter_mm:g} mm coil"
        d.add(Text(x + 150, y + 300, text, 130, anchor="start", style="note"))
    x0 = min(p[0] for p in layout.floor.outline)
    y1 = max(p[1] for p in layout.floor.outline)
    width = max(p[0] for p in layout.floor.outline) - x0
    lines = [t for i, pr in enumerate(slack.problems)
             for t in _wrap(f"{i + 1}. {pr.message}", width - 600, 160)]  # fmt: skip
    # the routes' labels move inside the floor too, so many cables never reach the title
    labels = [it for it in d.items if isinstance(it, Text) and it.style.startswith("route-")
              and it.style.endswith("-label")]  # fmt: skip
    d.items[:] = [it for it in d.items if not any(it is lb for lb in labels)]
    cables = [p.request.name for p in assignment.placed if p.route]
    rows = [(t, "note-gap") for t in lines] + [
        (f"{c}: {lb.text}", lb.style) for c, lb in zip(cables, labels, strict=True)
    ]
    for k, (text, style) in enumerate(reversed(rows)):  # inside the floor, from its bottom left
        d.add(Text(x0 + 300, y1 - 300 - 230 * k, text, 160, anchor="start", style=style))
    return d


def fill_frames(layout: Layout, graph: Graph, assignment: "Assignment", *, batch: int = 8,
                title: str | None = None) -> list[Drawing]:  # fmt: skip
    """The frames of an animation of a cable assignment (``routing.assign``), for
    ``draw.svg_frames``: the cables placed in the order they were routed, up to ``batch`` of
    the same pair of racks in a frame, each frame the ``fills`` view as it stood (each run's
    fill grows as its cables go in), the newest cables' way drawn over it and a caption
    saying which cables went in, where, and what stopped any that found no way; the last
    frame is the whole assignment.

    Parameters
    ----------
    layout
        The floor layout the graph was built from.
    graph
        The routing graph.
    assignment
        The cables assigned (``routing.assign``).
    batch
        The most cables in one frame, at least 1.
    title
        The drawings' title, in place of the layout's name.

    Returns
    -------
    list[Drawing]
        The frames, in order.
    """
    import dataclasses

    from ..spaces.keys import rack_key

    batch = max(1, batch)

    def area(p) -> float:
        return p.request.cable.count * p.request.cable.od_mm**2

    on: dict[str, float] = {}
    for p in assignment.placed:
        for e in p.route.edges if p.route else ():
            on[e.key] = on.get(e.key, 0.0) + area(p)
    groups: list[list] = []
    for p in assignment.placed:
        last = groups[-1] if groups else None
        if (
            last
            and len(last) < batch
            and (last[0].request.a, last[0].request.b) == (p.request.a, p.request.b)
            and bool(last[0].route) == bool(p.route)
        ):
            last.append(p)
        else:
            groups.append([p])
    x0 = min(q[0] for q in layout.floor.outline)
    y0 = min(q[1] for q in layout.floor.outline)
    ends = {k for p in assignment.placed for k in (p.request.a, p.request.b)}
    frames: list[Drawing] = []
    done = 0
    for g in groups:
        done += len(g)
        placed = assignment.placed[:done]
        now: dict[str, float] = {}
        for p in placed:
            for e in p.route.edges if p.route else ():
                now[e.key] = now.get(e.key, 0.0) + area(p)
        part = [dataclasses.replace(f, fill_pct=f.fill_pct * now[f.key] / on[f.key],
                                    cables=tuple(c for c in f.cables
                                                 if c in {p.request.name for p in placed}))
                for f in assignment.fills if now.get(f.key)]  # fmt: skip
        d = fills(layout, graph, dataclasses.replace(assignment, placed=placed,
                                                     fills=tuple(part)), title=title)  # fmt: skip
        d.styles["newest"] = Style(stroke="#1971c2", width=90.0, opacity=0.7,
                                   layer="routing/animation")  # fmt: skip
        d.styles["caption"] = Style(color="#1971c2", layer="routing/animation")
        first, last = g[0].request, g[-1].request
        names = first.name if len(g) == 1 else f"{first.name} to {last.name}"
        n = sum(r.cable.count for r in (p.request for p in g))
        what = f"{names} ({n} × {first.cable.label}), {first.a} to {first.b}"
        if g[0].route:
            for e in g[0].route.edges:
                d.add(Polyline(tuple(q[:2] for q in e.points), style="newest"))
            ways = " → ".join(dict.fromkeys(e.pathway for e in g[0].route.edges if e.pathway))
            caption = f"In: {what}, by {ways or 'the drops'}"
        else:
            caption = f"No way: {what}: {', '.join(g[0].conflict) or g[0].reason or 'no route'}"
        # the counts so far and the caption, where ``fills`` puts its counts
        d.items[:] = [it for it in d.items if not (isinstance(it, Text) and it.y in
                                                   (y0 - 460, y0 - 200))]  # fmt: skip
        for pr in layout.racks:  # name the cabinets the cables join
            key = rack_key(layout, pr)
            if key in ends:
                bx = pr.box_mm
                d.add(Text((bx[0] + bx[2]) / 2, bx[3] + 260, graph.name(key), 200,
                           style="caption"))  # fmt: skip
        routed = sum(1 for p in placed if p.route)
        d.add(Text(x0, y0 - 460, f"Step {len(frames) + 1} of {len(groups)}: {routed} of "
                   f"{len(assignment.placed)} cables routed, {done - routed} with no way",
                   170, anchor="start", style="graph-label"))  # fmt: skip
        d.add(Text(x0, y0 - 200, caption, 170, anchor="start", style="caption"))
        frames.append(d)
    return frames


def horizontal_plan(layout: Layout, result: "Horizontal", *, title: str | None = None,
                    annotate: bool = True) -> Drawing:  # fmt: skip
    """The floor plan with a horizontal routing result (``routing.horizontal.route``): each
    ceiling zone outlined (hard-lid zones shaded), each J-hook run as laid out with its hooks
    (the designer's solid, the branches the engine added dashed), each outlet tagged with its
    room and link length, and the problems listed at the top left, each numbered.

    With ``annotate`` (the default) it also says what the case is about (``_annotate``): each
    keep-out named with its kind and height, a leader to it; each run's legs dimensioned and
    each turn's angle; the plan gap from each run to every keep-out near it, against the
    clearance the rules ask for; each run's detour; and each problem's number in a bubble on
    what it concerns, with an arrow.

    Parameters
    ----------
    layout
        The floor layout routed.
    result
        The ``routing.horizontal.Horizontal`` result.
    title
        The drawing's title, in place of the layout's name.
    annotate
        Add the labels, leaders, dimensions and angles that explain the case.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = floor_plan(layout, grouped=False, clearances=False, problems=False, title=title)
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
    width = max(p[0] for p in layout.floor.outline) - x0
    lines = []
    for n, found in enumerate(result.problems, 1):
        lines += _wrap(f"{n}. {found}" if annotate else str(found), width, 150)
    lines = lines or ["No problems."]
    for n, text in enumerate(reversed(lines)):
        d.add(Text(x0, y0 - 200 - 230 * n, text, 150, anchor="start",
                   style="problem-label" if result.problems else "link-label"))  # fmt: skip
    if annotate:
        _annotate(d, layout, result)
    return d


def _wrap(text: str, width: float, size: float) -> list[str]:
    """``text`` broken at spaces into lines no wider than ``width`` at ``size``."""
    out, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and text_width(trial, size) > width:
            out.append(line)
            line = word
        else:
            line = trial
    return [*out, line] if line else out


_ANNOTATION_STYLES = {
    "note": Style(color="#343a40", layer="routing/annotations"),
    "note-leader": Style(stroke="#495057", width=10.0, layer="routing/annotations"),
    "note-dim": Style(stroke="#495057", color="#495057", width=8.0, layer="routing/annotations"),
    "note-gap": Style(stroke="#c92a2a", color="#c92a2a", width=8.0, layer="routing/annotations"),
    "note-bubble": Style(fill="#c92a2a", stroke="#c92a2a", width=10.0, layer="routing/annotations"),
    "note-bubble-text": Style(color="#ffffff", layer="routing/annotations"),
}
"""The look of the annotations ``horizontal_plan`` adds: notes, leaders, dimensions, gaps and
problem bubbles, all on the ``routing/annotations`` layer."""


def _seg_gap(p, q, box) -> tuple[float, tuple[float, float], tuple[float, float]]:
    """The plan gap from segment p-q to an axis-aligned box, and the closest points (on the
    segment, on the box); 0 when they touch or overlap."""
    best = None
    for t in [i / 40 for i in range(41)]:
        a = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
        b = (min(max(a[0], box[0]), box[2]), min(max(a[1], box[1]), box[3]))
        g = math.dist(a, b)
        if best is None or g < best[0]:
            best = (g, a, b)
    assert best is not None
    return best


def _annotate(d: Drawing, layout: Layout, result) -> None:
    """The labels, leaders, dimensions and angles that explain a horizontal case."""
    from ..geometry.plan import bounding_box
    from .rules import _length, rule_rows

    d.styles.update(_ANNOTATION_STYLES)
    fx0, _, fx1, _ = bounding_box(layout.floor.outline)
    clear = {k: _length(row, "clearance") for k, row in rule_rows().items()
             if row.get("keepout_kinds") and "clearance_in" in row}  # fmt: skip
    need = {kind: c for slug, c in clear.items()
            for kind in rule_rows()[slug]["keepout_kinds"]}  # fmt: skip
    where: dict[str, tuple[float, float]] = {}
    under: dict[str, list[str]] = {}  # notes for runs that pass under a keep-out, per keep-out
    for r in result.runs:
        for k in layout.floor.keepouts:
            bx = bounding_box(k.outline)
            if min(_seg_gap(p, q, bx)[0] for p, q in itertools.pairwise(r.points)) <= 1:
                asked = need.get(k.kind)
                ask = f" ({asked:.0f} mm asked)" if asked else ""
                top = k.z_max_mm if k.z_max_mm is not None else layout.floor.ceiling_mm
                if r.z_mm <= k.z_min_mm:
                    side = f"{k.z_min_mm - r.z_mm:.0f} mm below it"
                elif r.z_mm >= top:
                    side = f"{r.z_mm - top:.0f} mm above it"
                else:
                    side = "inside its height"
                under.setdefault(k.name, []).append(f"{r.name} passes {side}{ask}")
    # keep-outs: name, kind and height, with a leader from above
    for n, k in enumerate(layout.floor.keepouts):
        bx = bounding_box(k.outline)
        cx = min(max((bx[0] + bx[2]) / 2, fx0 + 2500), fx1 - 2500)
        top = k.z_max_mm if k.z_max_mm is not None else layout.floor.ceiling_mm
        lines = [f"{k.name} ({k.kind}), {k.z_min_mm / 1000:.2f} to {top / 1000:.2f} m up"]
        lines += under.get(k.name, [])
        ty = bx[1] - 400 - 300 * len(lines) - 650 * (n % 2)
        for i, line in enumerate(lines):
            d.add(Text(cx, ty + 300 * i, line, 260 if i == 0 else 210,
                       style="note" if i == 0 else "note-gap", title=k.name))  # fmt: skip
        tip = (min(max(cx, bx[0]), bx[2]), bx[1])
        d.add(Line(cx, ty + 300 * (len(lines) - 1) + 120, tip[0], tip[1], arrow="end",
                   style="note-leader"))  # fmt: skip
        where[k.name] = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
    for r in result.runs:
        pts = r.points
        p, q = max(itertools.pairwise(pts), key=lambda pq: math.dist(*pq))
        where[r.name] = (p[0] + (q[0] - p[0]) / 4, p[1] + (q[1] - p[1]) / 4)
        # each leg's length
        for p, q in itertools.pairwise(pts):
            leg = math.dist(p, q)
            if leg < 1200:
                continue
            vertical = abs(p[0] - q[0]) < 1
            d.add(Dim(p[0], p[1], q[0], q[1], f"{leg / 1000:.2f} m", offset=-600,
                      vertical=vertical, style="note-dim", size=200))  # fmt: skip
        # each turn's angle
        for p, q, s in zip(pts, pts[1:], pts[2:], strict=False):
            a1 = math.atan2(q[1] - p[1], q[0] - p[0])
            a2 = math.atan2(s[1] - q[1], s[0] - q[0])
            deg = round(abs(math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)))
            if deg:
                d.add(Text(q[0] + 220, q[1] + 300, f"{deg}° turn", 200, anchor="start",
                           style="note"))  # fmt: skip
        if r.detour_mm > 0:
            p, q = max(itertools.pairwise(pts), key=lambda pq: math.dist(*pq))
            d.add(Text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 1300,
                       f"{r.detour_mm / 1000:.2f} m longer than the straight way", 210,
                       style="note"))  # fmt: skip
        # the gap to every keep-out near the run, against the clearance asked for
        for k in layout.floor.keepouts:
            bx = bounding_box(k.outline)
            g, a, b = min((_seg_gap(p, q, bx) for p, q in itertools.pairwise(pts)),
                          key=lambda x: x[0])  # fmt: skip
            if g > 2500:
                continue
            asked = need.get(k.kind)
            ask = f", {asked:.0f} mm asked" if asked else ""
            if g > 1:  # a run that passes under one is noted with the keep-out's label
                d.add(Line(a[0], a[1], b[0], b[1], arrow="both", style="note-gap"))
                d.add(Text(bx[2] + 200, (bx[1] + bx[3]) / 2, f"{g:.0f} mm in plan{ask}",
                           200, anchor="start", style="note-gap"))  # fmt: skip
    for lk in result.links:
        where[lk.outlet] = lk.points[-1][:2]
    # each problem's number on what it concerns
    for n, p in enumerate(result.problems, 1):
        for ref in p.refs:
            if ref not in where:
                continue
            x, y = where[ref]
            down = ref in {k.name for k in layout.floor.keepouts}  # clear of its label
            bx_, by_ = (x + 900, y + 900) if down else (x - 900, y - 900)
            d.add(Line(bx_, by_, x, y, arrow="end", style="note-gap"))
            d.add(Circle(bx_, by_, 240, style="note-bubble", title=str(p)))
            d.add(Text(bx_, by_, str(n), 280, style="note-bubble-text"))


def _along(points, length_mm: float) -> list[tuple[float, float]]:
    """The first ``length_mm`` of a plan polyline."""
    out = [(float(points[0][0]), float(points[0][1]))]
    left = length_mm
    for p, q in itertools.pairwise(points):
        leg = math.dist(p[:2], q[:2])
        if leg >= left:
            t = left / leg if leg else 0.0
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
            return out
        out.append((float(q[0]), float(q[1])))
        left -= leg
    return out


def horizontal_frames(layout: Layout, result: "Horizontal", *, steps: int = 8,
                      title: str | None = None) -> list[Drawing]:  # fmt: skip
    """The frames of an animation of a horizontal routing result, for ``draw.svg_frames``:
    the J-hook runs as laid out, then each outlet's cable drawn out from the room that
    serves it, ``steps`` frames for each, with a caption saying which cable, how far along
    it is and what it rides on; the last frame is the annotated ``horizontal_plan``.

    Parameters
    ----------
    layout
        The floor layout routed.
    result
        The ``routing.horizontal.Horizontal`` result.
    steps
        Frames for each cable, at least 1.
    title
        The drawings' title, in place of the layout's name.

    Returns
    -------
    list[Drawing]
        The frames, in order.

    Examples
    --------
    >>> from ictdesign.routing.catalog import fixture
    >>> f = fixture("H1")
    >>> frames = horizontal_frames(f.layout, f.horizontal(), steps=4)
    >>> len(frames)  # the runs, four for the one cable, the annotated plan
    6
    """
    import dataclasses

    steps = max(1, steps)
    bare = dataclasses.replace(result, links=(), problems=())
    styles = {
        "cable-done": Style(stroke="#1971c2", width=45.0, layer="routing/animation"),
        "cable-now": Style(stroke="#1971c2", width=70.0, layer="routing/animation"),
        "cable-head": Style(fill="#1971c2", stroke="#ffffff", width=15.0,
                            layer="routing/animation"),
        "caption": Style(color="#1971c2", layer="routing/animation"),
    }  # fmt: skip

    def frame(drawn, now, caption: str) -> Drawing:
        d = horizontal_plan(layout, bare, title=title, annotate=False)
        d.styles.update(styles)
        # the caption stands where the problems are listed: there are none yet
        (spot,) = [it for it in d.items if isinstance(it, Text) and it.text == "No problems."]
        d.items.remove(spot)
        for lk in drawn:
            d.add(Polyline(swept([p[:2] for p in lk.points], lk.radius_mm), style="cable-done",
                           title=f"{lk.outlet}: {lk.length_m:g} m"))  # fmt: skip
        if now:
            d.add(Polyline(now, style="cable-now"))
            d.add(Circle(now[-1][0], now[-1][1], 160, style="cable-head"))
        d.add(Text(spot.x, spot.y, caption, 170, anchor="start", style="caption"))
        return d

    names = ", ".join(r.name for r in result.runs if not r.generated) or "no J-hook runs"
    added = sum(r.generated for r in result.runs)
    more = f", and {added} branch{'es' * (added != 1)} the engine added" if added else ""
    frames = [frame((), None, f"The J-hook runs laid out: {names}{more}.")]
    for n, lk in enumerate(result.links):
        plan = [p[:2] for p in lk.points]
        total = sum(math.dist(p, q) for p, q in itertools.pairwise(plan))
        named = [v for v in lk.via if not v.startswith("branch:")]
        if len(named) < len(lk.via):
            named.append("its branch")
        via = ", ".join(named) or "free air"
        for k in range(1, steps + 1):
            done = total * k / steps
            frames.append(frame(result.links[:n], _along(plan, done),
                                f"Cable {n + 1} of {len(result.links)}: {lk.served_from} to "
                                f"{lk.outlet} via {via}, {done / 1000:.1f} of "
                                f"{total / 1000:.1f} m in plan"))  # fmt: skip
    frames.append(horizontal_plan(layout, result, title=title))
    return frames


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


__all__ = [
    "HEAT_BANDS",
    "congestion",
    "congestion_map",
    "fill_frames",
    "fills",
    "horizontal_frames",
    "horizontal_plan",
    "iso",
    "plan",
    "slack_plan",
    "swept",
]
