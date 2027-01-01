"""The outside plant pathway as a schematic, and a site's whole outside plant sheet set (#732).

A plan (``spaces.site_plan``) draws the outside plant where it is, at scale, so a long campus
shrinks to fit the sheet and its short routes and crowded structures are hard to read.
``pathway_schematic`` draws the same pathway network not to scale: every building, site space,
structure and pole on the routes is a symbol of the plan's, and every duct route and span
between them a line, solid underground and dashed on poles, labeled with its name, its ducts
or strand, its length and the cables placed in it. The layout is worked out from how the
pathways join: from a head end (``root``, the first building when None) the longest run is
drawn straight across, each branch steps down below the run it leaves, and a pathway that
closes a loop, or runs beside another between the same two ends (a diverse route), is drawn
on a lane of its own under the tree. Splice closures and stored slack are listed under the
structure they are at, and what ``Site.check`` finds is written in red under the diagram, on
the *checks* layer.

``sheet_set`` puts the site's outside plant on a ``draw.sheets.SheetSet`` in one call: the
plan, the pathway schematic, a straight-line diagram of every placed cable, the details
(each structure's butterfly, each duct route's profile, each pole's elevation and the strand
map) and every schedule with the bill of materials, each with its title block, the notice
"© <year> ictdesign.dev · CC BY 4.0" in it and in the PDF's metadata.

>>> from ictdesign.cabling.osp import Closure, Placement, Slack
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> site = Site("Campus")
>>> site.buildings += [SiteBuilding("HQ", rect(-15000, -10000, 12000, 20000)),
...                    SiteBuilding("Lab", rect(40000, 60000, 12000, 8000))]
>>> site.structures += [Structure("HH-1", 50000, 0, "handhole-30x48x36-t22")]
>>> site.poles += [Pole("P-1", 100000, 0, 12.2), Pole("P-2", 150000, 0, 12.2)]
>>> site.pathways += [
...     DuctRoute("D-1", ((-3000, 0), (50000, 0)), a="HQ", b="HH-1", ducts=2),
...     DuctRoute("D-2", ((50000, 0), (100000, 0)), a="HH-1", b="P-1"),
...     Span("S-1", ((100000, 0), (150000, 0)), a="P-1", b="P-2"),
...     DuctRoute("D-3", ((50000, 0), (50000, 60000)), a="HH-1", b="Lab")]
>>> site.cables.append(Placement("F-1", "loose-tube-144", ("D-1", "D-2", "S-1"),
...                              slack=(Slack("HH-1", 15),)))
>>> site.closures.append(Closure("SC-1", "HH-1"))
>>> d = pathway_schematic(site)
>>> d.title
'Campus: outside plant pathway schematic'
>>> [(n.name, n.row) for n in layout(site).nodes]
[('HQ', 0), ('HH-1', 0), ('P-1', 0), ('P-2', 0), ('Lab', 1)]
>>> sorted(t.text for t in d.items if getattr(t, "style", "") == "psch-pathway")
['D-1', 'D-2', 'D-3', 'S-1']
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..draw import INK, MUTED, Circle, Drawing, Line, Polygon, Polyline, Rect, Style, Text
from ..draw.drawing import Layer
from ..draw.layout import open_corner
from ..draw.shapes import Meta
from ..draw.text import text_width, wrap
from ..errors import ICTDesignError
from ..geometry.plan import inside
from ..precision import EPS
from .keys import space_key
from .site_plan import SITE_STYLES, _layers

if TYPE_CHECKING:
    from ..draw.sheets import Project, Scale, SheetSet
    from ..network.pon.osp import SitePon
    from .site import Site

__all__ = ["SchematicError", "PSCH_STYLES", "SchematicNode", "SchematicEdge", "PathwayLayout",
           "layout", "pathway_schematic", "cable_schematic", "sheet_set"]  # fmt: skip

Point = tuple[float, float]

FONT_MM = 3.0  # names
SMALL_MM = 2.4  # what each thing is
GAP_MM = 4.0  # the least space between a label and anything beside it
ROW_MM = 34.0  # from one row of the tree to the next, at the least
LANE_MM = 9.0  # between the lanes of loops and diverse routes under the tree
SYMBOL_MM = 3.6  # a structure's square, a pole's circle across
_CHECK_COLOR = "#c92a2a"
_PON_COLOR = "#6250d6"
_TRACE_MM = 0.9  # between the traces of PON ports along a pathway
# each lit OLT port's trace: none of them the duct's orange or the strand's black
_TRACE_COLORS = (
    "#2a78d6",
    "#1baf7a",
    "#d6338a",
    "#0b7285",
    "#8f5e15",
    "#6250d6",
    "#e8a33d",
    "#5c940d",
)
_OVERLAYS = ("pathways", "cables", "pon", "checks")  # the schematic's layers, bottom to top
_OVERLAY_LABELS = {"pathways": "Pathways", "cables": "Cables", "pon": "PON", "checks": "Checks"}

PSCH_STYLES = {
    **SITE_STYLES,
    "psch-duct": Style(layer="pathways/underground", stroke="#ff8200", width=0.6),
    "psch-span": Style(layer="pathways/aerial", stroke=INK, width=0.5, dash=True),
    "psch-pathway": Style(layer="pathways/labels", color=INK),
    "psch-spec": Style(layer="pathways/labels", color="#3d3c39"),
    "psch-cables": Style(layer="cabling/labels", color=MUTED),
    "psch-node": Style(layer="pathways/labels", color=INK),
    "psch-info": Style(layer="pathways/labels", color="#3d3c39"),
    "psch-cable-info": Style(layer="cabling/labels", color="#3d3c39"),
    "psch-pon": Style(layer="pon/labels", color=_PON_COLOR),
    "pon-olt": Style(layer="pon", fill=_PON_COLOR, stroke=_PON_COLOR, width=0.3),
    "pon-splitter": Style(layer="pon", fill="#ffffff", stroke=_PON_COLOR, width=0.3),
    "pon-ont": Style(layer="pon", fill="#ffffff", stroke=_PON_COLOR, width=0.3),
    "psch-check": Style(layer="checks", color=_CHECK_COLOR),
    "psch-note": Style(layer="notes", color=MUTED),
}


class SchematicError(ICTDesignError):
    """A schematic the site can't give: no pathways, or a head end it doesn't have."""


@dataclass
class SchematicNode:
    """A place on the pathway schematic: its ``name``, ``kind`` (``building``, ``space``,
    ``structure``, ``pole`` or ``end`` for a pathway end at no named place), the lines of
    ``info`` under it, its center (``x_mm``, ``y_mm``, on paper) and ``row`` in the tree."""

    name: str
    kind: str
    info: list[tuple[str, str]] = field(default_factory=list)  # (mark, text): closure, slack
    x_mm: float = 0.0
    y_mm: float = 0.0
    row: int = 0
    half_w: float = SYMBOL_MM / 2
    half_h: float = SYMBOL_MM / 2
    id: str = ""  # its key from ``spaces.keys``; none for an ``end``


@dataclass
class SchematicEdge:
    """A pathway on the schematic: its ``name`` and ``kind`` (``underground`` or ``aerial``),
    its two ends by node name, the label lines (``spec``, ``cables``) and the ``points`` it is
    drawn through, ``lane`` set when it runs under the tree."""

    name: str
    kind: str
    a: str
    b: str
    spec: str
    cables: str
    points: tuple[Point, ...] = ()
    lane: int | None = None
    traces: tuple[str, ...] = ()  # the PON ports whose fibers ride it, drawn along it


@dataclass
class PathwayLayout:
    """The laid-out schematic: its nodes and edges in drawing order and the bottom of the tree
    (``bottom_mm``), under which the lanes run."""

    nodes: list[SchematicNode]
    edges: list[SchematicEdge]
    bottom_mm: float = 0.0


def _place_of(site: Site, name: str, point: Point) -> tuple[str, str]:
    """The (name, kind) of the place a pathway end is at: the name it is given, else the
    structure or pole on its point, the building or site space it is inside, else none."""
    for s in site.structures:
        if s.tag == name or (not name and math.dist(s.point, point) < 1000):
            return s.tag, "structure"
    for p in site.poles:
        if p.tag == name or (not name and math.dist(p.point, point) < 1000):
            return p.tag, "pole"
    for b in site.buildings:
        if b.name == name or (not name and inside(point, b.footprint)):
            return b.name, "building"
    for s in site.spaces:
        if s.name == name or (not name and inside(point, s.outline)):
            return s.name, "space"
    return name or f"({round(point[0] / 1000)}, {round(point[1] / 1000)}) m", "end"


def _key(site: Site, name: str, kind: str) -> str:
    """The id of a place, the same as on the site plan."""
    if kind == "space":
        return space_key(next(s for s in site.spaces if s.name == name))
    return "" if kind == "end" else f"{kind}:{name}"


def _spec(w) -> str:
    if w.kind == "aerial":
        return f"{w.strand.upper()} strand · {w.length_m:.1f} m"
    ducts = getattr(w, "ducts", 0)
    size = getattr(w, "size", 0)
    head = f"{ducts} × {size} mm" if ducts and size else w.kind
    return f"{head} · {w.length_m:.1f} m"


def _node_info(site: Site, node: SchematicNode) -> None:
    """What goes under a node: what it is, then its closures and the slack stored there."""
    lines: list[tuple[str, str]] = []
    if node.kind == "structure":
        s = next(s for s in site.structures if s.tag == node.name)
        lines.append(("", s.structure_type.label))
    elif node.kind == "pole":
        p = next(p for p in site.poles if p.tag == node.name)
        joint = any(a.kind in ("supply", "neutral") for a in p.attachments)
        lines.append(("", f"{p.length_m:g} m class {p.pole_class}" + (" · joint use" if joint
                                                                       else "")))  # fmt: skip
    elif node.kind == "space":
        s = next(s for s in site.spaces if s.name == node.name)
        from .site import SITE_SPACE_KINDS

        lines.append(("", SITE_SPACE_KINDS[s.kind][1]))
    for c in site.closures:
        if c.at == node.name:
            lines.append(("closure", f"{c.tag} splice closure"))
    for cable in site.cables:
        for sk in cable.slack:
            if sk.at == node.name:
                kind = "closure slack" if sk.kind == "closure" else sk.kind
                lines.append(("slack", f"{cable.name}: {sk.length_m:g} m {kind}"))
    node.info = lines


def _size(node: SchematicNode) -> None:
    if node.kind in ("building", "space"):
        node.half_w = (text_width(node.name, FONT_MM) + 2 * GAP_MM) / 2
        node.half_h = FONT_MM * 1.2
    elif node.kind == "end":
        node.half_w = node.half_h = 0.8
    else:
        node.half_w = node.half_h = SYMBOL_MM / 2


def _info_width(node: SchematicNode) -> float:
    """The width of what is written under a node, to the right of its center line."""
    return max([0.0] + [text_width(t, SMALL_MM) + (4.0 if m else 0.0) for m, t in node.info])


def _info_height(node: SchematicNode) -> float:
    return node.half_h + GAP_MM / 2 + len(node.info) * SMALL_MM * 1.35


def _above(edge: SchematicEdge) -> float:
    """How far over the line its name sits: clear of the PON traces drawn along it."""
    return 1.2 + (_TRACE_MM * len(edge.traces) + 0.8 if edge.traces else 0.0)


def _label_width(edge: SchematicEdge) -> float:
    return max(text_width(edge.name, FONT_MM), text_width(edge.spec, SMALL_MM),
               text_width(edge.cables, SMALL_MM))  # fmt: skip


def _drop(n: SchematicNode, i: int, count: int) -> float:
    """Where the ``i``-th of ``count`` branches drops from under node ``n``, from its center."""
    if count <= 1:
        return 0.0
    span = n.half_w * 1.2
    return -span / 2 + span * i / (count - 1)


def _reach(n: SchematicNode, m: SchematicNode, e: SchematicEdge) -> float:
    """How long the line from ``n`` across to ``m`` must be: its labels clear of the names
    over both ends and of what is written under ``n``, to its right."""
    lw = _label_width(e)
    clear = max(GAP_MM, 1.0 + _info_width(n) + GAP_MM,
                text_width(n.name, FONT_MM) / 2 - n.half_w + GAP_MM,
                text_width(m.name, FONT_MM) / 2 - m.half_w + GAP_MM)  # fmt: skip
    return lw + 2 * clear


def layout(site: Site, *, root: str | None = None, layers: tuple[str, ...] = _OVERLAYS,
           extra: dict[str, list[tuple[str, str]]] | None = None,
           traces: dict[str, tuple[str, ...]] | None = None) -> PathwayLayout:  # fmt: skip
    """Lay the site's pathway network out as a schematic, not to scale: a tree from the head
    end ``root``, its longest run straight across row 0 and each branch a row below the run
    it leaves, every pathway long enough for its labels; a pathway that closes a loop or runs
    beside another between the same ends goes on a lane under the tree. Each part of the
    network that doesn't join the rest is laid out below the one before.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with pathways.
    root
        The head end: a building, site space, structure or pole a pathway ends at. The
        first building a pathway ends at when None, else the first end.
    layers
        The overlays drawn (``_OVERLAYS``): without ``cables``, no cable, closure or slack is
        written, so the pathways close up.
    extra
        More lines to write under places, by place name: ``(mark, text)``, as the ``pon``
        overlay writes its OLTs, splitters and ONTs.
    traces
        The PON ports whose fibers ride each pathway, by pathway name.

    Returns
    -------
    PathwayLayout
        The nodes and edges, placed in mm on paper.

    Raises
    ------
    SchematicError
        The site has no pathways, or ``root`` is not at the end of one.
    """
    if not site.pathways:
        raise SchematicError(f"{site.name} has no outside plant pathways to draw.")
    nodes: dict[str, SchematicNode] = {}
    edges: list[SchematicEdge] = []
    in_path: dict[str, list[str]] = {}
    for c in site.cables:
        for w in c.path:
            in_path.setdefault(w, []).append(c.name)
    for w in site.pathways:
        ends = []
        for tag, p in ((w.a, w.points[0]), (w.b, w.points[-1])):
            name, kind = _place_of(site, tag, p)
            nodes.setdefault(name, SchematicNode(name, kind, id=_key(site, name, kind)))
            ends.append(name)
        cables = ", ".join(in_path.get(w.name, ())) if "cables" in layers else ""
        edges.append(SchematicEdge(w.name, "aerial" if w.kind == "aerial" else "underground",
                                   ends[0], ends[1], _spec(w), cables,
                                   traces=(traces or {}).get(w.name, ())))  # fmt: skip
    for n in nodes.values():
        _node_info(site, n)
        if "cables" not in layers:
            n.info = [(m, t) for m, t in n.info if m not in ("closure", "slack")]
        n.info += (extra or {}).get(n.name, [])
        _size(n)
    if root is not None and root not in nodes:
        raise SchematicError(f"{root!r} is at the end of none of {site.name}'s pathways; "
                             f"one of {', '.join(nodes)}.")  # fmt: skip
    adj: dict[str, list[int]] = {n: [] for n in nodes}
    for k, e in enumerate(edges):
        adj[e.a].append(k)
        adj[e.b].append(k)
    weight = [len(in_path.get(e.name, ())) for e in edges]
    buildings = [b.name for b in site.buildings if b.name in nodes]
    starts = [root] if root else []
    starts += buildings + list(nodes)
    placed: set[str] = set()
    tree: set[int] = set()
    order: list[SchematicNode] = []
    row0 = 0
    for start in dict.fromkeys(starts):
        if start in placed:
            continue
        # a spanning tree grown from the head end along the pathways that carry the most
        # cables first, so the loops close where the fewest cables run
        parent: dict[str, tuple[str, int] | None] = {start: None}
        children: dict[str, list[tuple[str, int]]] = {start: []}
        frontier: list[tuple[int, int, str]] = []

        def reach_from(u: str, frontier=frontier) -> None:
            for k in adj[u]:
                heapq.heappush(frontier, (-weight[k], k, u))

        reach_from(start)
        while frontier:
            _, k, u = heapq.heappop(frontier)
            e = edges[k]
            v = e.b if e.a == u else e.a
            if v in parent:
                continue
            parent[v] = (u, k)
            children[v] = []
            children[u].append((v, k))
            tree.add(k)
            reach_from(v)
        for u in children:
            children[u].sort(key=lambda vk: vk[1])  # pathway order, before the deepest leads
        depth: dict[str, int] = {}

        def height(u: str, children=children, depth=depth) -> int:
            depth[u] = 1 + max((height(v) for v, _ in children[u]), default=0)
            return depth[u]

        height(start)
        for kids in children.values():  # the deepest child carries on the run; the rest branch
            kids.sort(key=lambda vk: -depth[vk[0]])
        rows_used = [row0]

        def place(u: str, x: float, row: int, children=children, rows_used=rows_used) -> None:
            n = nodes[u]
            n.x_mm, n.row = x, row
            placed.add(u)
            order.append(n)
            kids = children[u]
            for i, (v, k) in enumerate(kids):
                e, m = edges[k], nodes[v]
                if i == 0:  # the run carries on across the row
                    place(v, x + n.half_w + _reach(n, m, e) + m.half_w, row)
                else:  # a branch drops from under the node, the deepest one furthest left
                    off = _drop(n, len(kids) - 1 - i, len(kids) - 1)
                    e.points = ((x + off, 0.0),)  # its drop; y once the rows are known
                    branch = max(rows_used) + 1
                    rows_used.append(branch)
                    place(v, x + off + _label_width(e) + 2 * GAP_MM + m.half_w, branch)

        place(start, 0.0, row0)
        row0 = max(rows_used) + 1
    row_h = max([ROW_MM] + [_info_height(n) + FONT_MM * 3 + GAP_MM * 2 for n in nodes.values()])
    for n in nodes.values():
        n.y_mm = n.row * row_h
    bottom = max(n.y_mm + _info_height(n) for n in nodes.values())
    lanes = 0
    for k, e in enumerate(edges):
        a, b = nodes[e.a], nodes[e.b]
        if k in tree and a.row == b.row:
            if a.x_mm > b.x_mm:
                a, b = b, a
            e.points = ((a.x_mm + a.half_w, a.y_mm), (b.x_mm - b.half_w, b.y_mm))
        elif k in tree:
            top_, low = (a, b) if a.row < b.row else (b, a)
            vx = e.points[0][0]
            e.points = ((vx, top_.y_mm + top_.half_h), (vx, low.y_mm),
                        (low.x_mm - low.half_w, low.y_mm))  # fmt: skip
        else:
            lanes += 1
            y = bottom + GAP_MM + lanes * LANE_MM
            e.lane = lanes
            xa, xb = a.x_mm + a.half_w * 0.7, b.x_mm - b.half_w * 0.7
            e.points = ((xa, a.y_mm + a.half_h), (xa, y), (xb, y), (xb, b.y_mm + b.half_h))
    out = PathwayLayout(order, edges, bottom + GAP_MM + lanes * LANE_MM)
    return out


def _closure_mark(x: float, y: float, r: float) -> Polygon:
    return Polygon(((x, y - r), (x + r, y), (x, y + r), (x - r, y)), style="closure")


def _draw_node(d: Drawing, n: SchematicNode) -> None:
    meta = Meta.of(n.id or n.name, n.kind)
    if n.kind in ("building", "space"):
        d.add(Rect(n.x_mm - n.half_w, n.y_mm - n.half_h, 2 * n.half_w, 2 * n.half_h,
                   style="building" if n.kind == "building" else "site-space", title=n.name,
                   meta=meta))  # fmt: skip
        d.add(Text(n.x_mm, n.y_mm, n.name, FONT_MM, style="psch-node"))
    elif n.kind == "pole":
        joint = any("joint use" in t for _, t in n.info)
        d.add(Circle(n.x_mm, n.y_mm, n.half_w, style="joint-use" if joint else "pole",
                     title=f"Pole {n.name}", meta=meta))  # fmt: skip
        d.add(Text(n.x_mm, n.y_mm - n.half_h - GAP_MM / 2 - FONT_MM / 2, n.name, FONT_MM,
                   style="psch-node"))  # fmt: skip
    elif n.kind == "structure":
        d.add(Rect(n.x_mm - n.half_w, n.y_mm - n.half_h, 2 * n.half_w, 2 * n.half_h,
                   style="structure",
                   title=n.name, meta=meta))  # fmt: skip
        d.add(Text(n.x_mm, n.y_mm - n.half_h - GAP_MM / 2 - FONT_MM / 2, n.name, FONT_MM,
                   style="psch-node"))  # fmt: skip
    else:
        d.add(Circle(n.x_mm, n.y_mm, n.half_w, style="anchor", title=n.name, meta=meta))
        d.add(Text(n.x_mm, n.y_mm - n.half_h - GAP_MM / 2 - FONT_MM / 2, n.name, SMALL_MM,
                   style="psch-info"))  # fmt: skip
    y = n.y_mm + n.half_h + GAP_MM / 2 + SMALL_MM * 0.6
    x0 = n.x_mm + n.half_w + 1.0  # right of the branches that drop from under it
    for mark, text in n.info:
        _mark(d, mark, x0 + 1.4, y, text)
        style = ("psch-pon" if mark in _PON_MARKS else
                 "psch-cable-info" if mark in ("closure", "slack") else "psch-info")  # fmt: skip
        d.add(Text(x0 + (4.0 if mark else 0.0), y, text, SMALL_MM, anchor="start",
                   style=style))  # fmt: skip
        y += SMALL_MM * 1.35


_PON_MARKS = ("olt", "splitter", "ont")


def _mark(d: Drawing, mark: str, x: float, y: float, title: str = "", layer: str = "0") -> None:
    """The small symbol in front of a line under a place, or in the legend."""
    if mark == "closure":
        d.add(replace(_closure_mark(x, y, 1.3), title=title, layer=layer))
    elif mark == "slack":
        d.add(Circle(x, y, 1.2, style="slack", title=title, layer=layer))
    elif mark == "olt":
        d.add(Rect(x - 1.2, y - 1.2, 2.4, 2.4, style="pon-olt", title=title, layer=layer))
    elif mark == "splitter":
        d.add(Polygon(((x - 1.3, y), (x + 1.3, y - 1.3), (x + 1.3, y + 1.3)),
                      style="pon-splitter", title=title, layer=layer))  # fmt: skip
    elif mark == "ont":
        d.add(Circle(x, y, 1.1, style="pon-ont", title=title, layer=layer))


def _draw_edge(d: Drawing, e: SchematicEdge) -> None:
    style = "psch-span" if e.kind == "aerial" else "psch-duct"
    d.add(Polyline(e.points, style=style, title=f"{e.name}: {e.spec}",
                   meta=Meta.of(f"pathway:{e.name}", e.kind)))  # fmt: skip
    if e.lane is not None:  # the label on the lane, beside where it leaves
        (x0, _), _, (x1, y), _ = e.points
        x = (x0 + x1) / 2
    else:
        (x0, y), (x1, _) = e.points[-2], e.points[-1]
        x = (x0 + x1) / 2
    d.add(Text(x, y - _above(e) - FONT_MM / 2, e.name, FONT_MM, style="psch-pathway"))
    d.add(Text(x, y + 1.2 + SMALL_MM / 2, e.spec, SMALL_MM, style="psch-spec"))
    if e.cables:
        d.add(Text(x, y + 1.2 + SMALL_MM * 1.85, e.cables, SMALL_MM, style="psch-cables"))


def _offset_path(points: tuple[Point, ...], off: float) -> tuple[Point, ...]:
    """An orthogonal polyline moved ``off`` aside: each level run up the page, each upright
    run toward the level run it turns into (or out of), so the copy stays on one side."""
    segs = list(itertools.pairwise(points))
    shift: list[tuple[float, float]] = []
    for k, (a, b) in enumerate(segs):
        if abs(a[1] - b[1]) < EPS:  # level: up the page
            shift.append((0.0, -off))
            continue
        nb = segs[k + 1] if k + 1 < len(segs) else segs[k - 1] if k else None
        far = (nb[1] if k + 1 < len(segs) else nb[0]) if nb else (a[0] + 1, a[1])
        shift.append((off if far[0] >= a[0] else -off, 0.0))
    out = []
    for i, p in enumerate(points):
        dx = dy = 0.0
        for k in (i - 1, i):
            if 0 <= k < len(shift):
                dx = dx or shift[k][0]
                dy = dy or shift[k][1]
        out.append((p[0] + dx, p[1] + dy))
    return tuple(out)


def _draw_traces(d: Drawing, e: SchematicEdge, colors: dict[str, str]) -> None:
    for k, port in enumerate(e.traces):
        d.add(Polyline(_offset_path(e.points, 1.1 + _TRACE_MM * k), stroke=colors[port],
                       width=0.55, layer="pon", title=f"{port} feed on {e.name}",
                       meta=Meta.of(f"{port}@{e.name}", "pon-feed", port=port)))  # fmt: skip


def _legend_rows(lay: PathwayLayout) -> list[tuple[str, str]]:
    kinds = {n.kind for n in lay.nodes}
    marks = {m for n in lay.nodes for m, _ in n.info}
    edge_kinds = {e.kind for e in lay.edges}
    rows = []
    if "underground" in edge_kinds:
        rows.append(("duct", "Duct route: ducts × trade size · length"))
    if "aerial" in edge_kinds:
        rows.append(("span", "Span of strand on poles · length"))
    if "building" in kinds:
        rows.append(("building", "Building"))
    if "space" in kinds:
        rows.append(("space", "Site space (cabinet, hut, vault)"))
    if "structure" in kinds:
        rows.append(("structure", "Maintenance hole, hand hole or pedestal"))
    if "pole" in kinds:
        rows.append(("pole", "Pole (filled: joint use)"))
    if "closure" in marks:
        rows.append(("closure", "Splice closure"))
    if "slack" in marks:
        rows.append(("slack", "Slack stored on a cable"))
    if any(e.cables for e in lay.edges):
        rows.append(("cables", "Gray text: cables placed in the pathway"))
    if "olt" in marks:
        rows.append(("olt", "OLT · its ports · PON class"))
    if "splitter" in marks:
        rows.append(("splitter", "Splitter · split ← the port or output feeding it"))
    if "ont" in marks:
        rows.append(("ont", "ONTs ← the splitter feeding them"))
    return rows


def _legend(d: Drawing, rows, x: float, y: float) -> None:
    d.add(Text(x, y, "Legend", FONT_MM, anchor="start", style="psch-node", layer="labels"))
    for k, (kind, text) in enumerate(rows):
        cy = y + FONT_MM * 1.6 + k * SMALL_MM * 2.0
        mid = x + 6.0
        lab = "labels"
        if kind == "duct":
            d.add(Line(x, cy, x + 12.0, cy, style="psch-duct", layer=lab))
        elif kind == "span":
            d.add(Line(x, cy, x + 12.0, cy, style="psch-span", layer=lab))
        elif kind in ("building", "space"):
            d.add(Rect(x + 1.0, cy - 1.8, 10.0, 3.6, layer=lab,
                       style="building" if kind == "building" else "site-space"))  # fmt: skip
        elif kind == "structure":
            d.add(Rect(mid - 1.8, cy - 1.8, 3.6, 3.6, style="structure", layer=lab))
        elif kind == "pole":
            d.add(Circle(mid - 2.2, cy, 1.6, style="pole", layer=lab))
            d.add(Circle(mid + 2.2, cy, 1.6, style="joint-use", layer=lab))
        elif kind in ("closure", "slack", *_PON_MARKS):
            _mark(d, kind, mid, cy, text, layer="labels")
        elif kind.startswith("trace:"):
            d.add(Line(x, cy, x + 12.0, cy, stroke=kind[6:], width=0.55, layer="labels"))
        else:
            d.add(Text(mid, cy, "F-1", SMALL_MM, style="psch-cables", layer="labels"))
        d.add(Text(x + 15.0, cy, text, SMALL_MM, anchor="start", style="psch-info",
                   layer="labels"))  # fmt: skip


def _pon_overlay(site: Site, pon) -> tuple[dict[str, list[tuple[str, str]]],
                                           dict[str, tuple[str, ...]], dict[str, str]]:  # fmt: skip
    """What the ``pon`` overlay writes under each place, the ports along each pathway and each
    port's color."""
    from ..network.pon.classes import path_class
    from ..network.pon.osp import parse_feed, port_pathways

    lines: dict[str, list[tuple[str, str]]] = {}
    for o in pon.olts:
        cls = path_class(o.pon_class)
        lines.setdefault(o.at, []).append(
            ("olt", f"{o.name} · {o.ports} ports · {cls.system.name} {cls.name}")
        )
    for sp in pon.splitters:
        lines.setdefault(sp.at, []).append(("splitter", f"{sp.name} {sp.split} ← {sp.feed}"))
    groups: dict[tuple[str, str], list[str]] = {}
    for ont in pon.onts:
        groups.setdefault((ont.at, parse_feed(ont.feed)[0]), []).append(ont.name)
    for (at, src), names in groups.items():
        text = f"{names[0]} ← {src}" if len(names) == 1 else f"{len(names)} ONTs ← {src}"
        lines.setdefault(at, []).append(("ont", text))
    ports = port_pathways(site, pon)
    colors = {port: _TRACE_COLORS[k % len(_TRACE_COLORS)] for k, port in enumerate(ports)}
    along: dict[str, list[str]] = {}
    for port, ways in ports.items():
        for w in ways:
            along.setdefault(w, []).append(port)
    return lines, {w: tuple(v) for w, v in along.items()}, colors


def pathway_schematic(
    site: Site,
    *,
    root: str | None = None,
    title: str | None = None,
    pon: SitePon | None = None,
    layers: Sequence[str] | None = None,
    problems: bool = True,
    legend: bool = True,
) -> Drawing:
    """The site's outside plant pathway network as a schematic, not to scale.

    It is laid out by ``layout`` and drawn as overlays on layers of their own, which a PDF
    viewer or Inkscape shows and hides one by one (``_OVERLAYS``):

    * ``pathways``: each place on the routes with its name and what it is (a structure's type,
      a pole's height and class); each duct route and span with its name, its ducts and trade
      size or its strand, and its length along the plan;
    * ``cables``: the cables placed in each pathway, and the splice closures and slack at each
      place;
    * ``pon``: with a ``network.pon.osp.SitePon``, its OLTs, splitters and ONTs at their places,
      each with what feeds it, and each lit OLT port's fibers traced in a color of its own
      along the pathways they ride;
    * ``checks``: what ``Site.check`` (and the PON's ``check``) finds, in red under the diagram.

    A note says it is not to scale and which layers it has, and a legend of the symbols used
    sits in its bottom right corner.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with pathways.
    root
        The head end the tree is drawn from (see ``layout``).
    title
        The drawing's title; the site's name and "outside plant pathway schematic" when None.
    pon
        A ``network.pon.osp.SitePon`` on the site, for the ``pon`` overlay.
    layers
        The overlays to draw, of ``_OVERLAYS``; all of them when None (``pon`` only with a
        ``pon``). ``pathways`` is always drawn.
    problems
        Whether to write what the checks find (the ``checks`` overlay).
    legend
        Whether to draw a legend.

    Returns
    -------
    Drawing
        The schematic, in mm on paper.

    Raises
    ------
    SchematicError
        The site has no pathways, ``root`` is not at the end of one, or a layer is unknown.
    """
    chosen = tuple(_OVERLAYS if layers is None else dict.fromkeys(("pathways", *layers)))
    unknown = [k for k in chosen if k not in _OVERLAYS]
    if unknown:
        raise SchematicError(f"No schematic layer {unknown[0]!r}; use {', '.join(_OVERLAYS)}.")
    if pon is None:
        chosen = tuple(k for k in chosen if k != "pon")
    if not problems:
        chosen = tuple(k for k in chosen if k != "checks")
    extra: dict[str, list[tuple[str, str]]] = {}
    traces: dict[str, tuple[str, ...]] = {}
    colors: dict[str, str] = {}
    pon_problems: list = []
    if "pon" in chosen and pon is not None:
        from ..network.pon.osp import check as check_pon

        pon_problems = check_pon(site, pon)
        if not pon_problems:
            extra, traces, colors = _pon_overlay(site, pon)
    lay = layout(site, root=root, layers=chosen, extra=extra, traces=traces)
    styles = dict(PSCH_STYLES)
    for k in ("structure", "pole", "joint-use", "closure", "slack", "anchor", "building",
              "site-space"):  # fmt: skip
        styles[k] = replace(styles[k], width=0.3)
    total = sum(w.length_m for w in site.pathways)
    d = Drawing(units="mm", font=FONT_MM, stroke=0.35, styles=styles,
                layers=_layers() | {"pon": Layer(6, label="PON")},
                title=title or f"{site.name}: outside plant pathway schematic",
                desc=f"Schematic of {site.name}'s outside plant pathways, not to scale: "
                     f"{len(lay.nodes)} places, {len(lay.edges)} pathways, "
                     f"{total:.0f} m in all.")  # fmt: skip
    for e in lay.edges:
        _draw_edge(d, e)
        _draw_traces(d, e, colors)
    for n in lay.nodes:
        _draw_node(d, n)
    xs = [x for e in lay.edges for x, _ in e.points] + [
        n.x_mm + n.half_w + 1.0 + _info_width(n) for n in lay.nodes
    ]
    left = min([0.0, *xs]) - GAP_MM
    right = max(xs)
    y = lay.bottom_mm + GAP_MM * 2 + SMALL_MM * 2
    width = max(right - left, 120.0)
    shown = ", ".join(_OVERLAY_LABELS[k] for k in chosen)
    note = (f"Not to scale. Lengths are along each pathway on the plan. {len(lay.edges)} "
            f"pathways, {total:.1f} m in all. Layers: {shown}.")  # fmt: skip
    d.add(Text(left + GAP_MM, y, note, SMALL_MM, anchor="start", style="psch-note"))
    y += SMALL_MM * 2.2
    found = [*site.check(), *pon_problems] if "checks" in chosen else []
    if found:
        d.add(Text(left + GAP_MM, y, f"Checks: {len(found)} found", SMALL_MM, anchor="start",
                   style="psch-check"))  # fmt: skip
        y += SMALL_MM * 1.5
        for i, p in enumerate(found, 1):
            for line in wrap(f"{i}. {p.message}", SMALL_MM, width - 2 * GAP_MM):
                d.add(Text(left + GAP_MM * 2, y, line, SMALL_MM, anchor="start",
                           style="psch-check"))  # fmt: skip
                y += SMALL_MM * 1.35
    if legend:
        rows = _legend_rows(lay)
        rows += [(f"trace:{c}", f"{port} feed: the fibers of OLT port {port}")
                 for port, c in colors.items()]  # fmt: skip
        lw = 15.0 + max(text_width(t, SMALL_MM) for _, t in rows)
        lh = FONT_MM * 1.6 + len(rows) * SMALL_MM * 2.0
        d.fit(GAP_MM)
        at = open_corner(d, lw, lh, gap=GAP_MM * 2)
        if at is None:  # no open corner: under everything, at the right
            b = d.bounds() or (0.0, 0.0, 0.0, 0.0)
            at = (max(b[2] - lw, left), b[3] + GAP_MM * 2)
        _legend(d, rows, at[0], at[1] + FONT_MM / 2)
    return d.fit(GAP_MM * 1.5)


def _as_drawn(drawing: Drawing, box) -> Scale:
    """The scale a diagram drawn in mm on paper goes on a sheet at: as large as fits its box
    (less room for the view title) but never more than twice the size it was drawn at, so
    its text stays in proportion to the sheet's. Either way it is not to scale."""
    from ..draw.sheets import Scale

    v = drawing.view or (0.0, 0.0, 1.0, 1.0)
    need = max(v[2] / box[2], v[3] / max(box[3] - 12.0, 1.0))
    return Scale(max(need, 0.5), "NTS")


def _chunks(items: list, n: int) -> list[list]:
    return [items[i : i + n] for i in range(0, len(items), n)]


def sheet_set(site: Site, project: Project | None = None, *, paper: str = "ARCH D",
              year: str | None = None, root: str | None = None, details: bool = True,
              schedules: bool = True, pon: SitePon | None = None) -> SheetSet:  # fmt: skip
    """The site's outside plant as a sheet set, in one call.

    A cover and a sheet index come first, then:

    * T-101, the outside plant plan (``site_plan``) at the largest standard scale that fits,
      with a north arrow;
    * T-501 on, the details (with ``details``): each structure's butterfly, each duct route's
      profile, each pole's elevation and the strand map, four to a sheet;
    * T-601, the pathway schematic (``pathway_schematic``), not to scale;
    * T-602 on, the straight-line diagram of every placed cable, three to a sheet;
    * T-701 on, with ``pon``: the PON's tree, its fiber cable schematic and assignments, each
      ONT's loss ladder and every closure's splice diagram;
    * then the schedules (with ``schedules``): every schedule ``site_bom.schedules`` gives
      and the bill of materials, set down the sheets' columns by ``draw.sheets.flow``.

    The project's notice is "© <year> ictdesign.dev · CC BY 4.0" unless it has one, shown in
    each title block and written in the PDF's metadata by ``SheetSet.pdf``.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with pathways.
    project
        What the title blocks say; the site's name with "outside plant" when None.
    paper
        The paper size, as ``draw.sheets.paper`` names it.
    year
        The year of the notice; this release's when None.
    root
        The schematic's head end (see ``layout``).
    pon
        A ``network.pon.osp.SitePon`` on the site: the schematic draws its ``pon`` layer,
        T-701 on hold its tree, fiber cable schematic and assignments, loss ladders and
        splice diagrams, and the schedules gain its fiber assignments.
    details
        Whether to draw the detail sheets.
    schedules
        Whether to set the schedules.

    Returns
    -------
    SheetSet
        The set; ``pages()`` draws it and ``pdf()`` writes it.

    Raises
    ------
    SchematicError
        The site has no pathways, or ``root`` is not at the end of one.
    """
    from ..draw.sheets import Project, Sheet, SheetSet, View, flow
    from ..refsheets.layout import notice
    from .site_bom import bom_table
    from .site_bom import schedules as site_schedules
    from .site_plan import butterfly, duct_profile, pole_elevation, site_plan, straight_line

    schematic = pathway_schematic(site, root=root, pon=pon)  # raises before any sheet is drawn
    project = project or Project(f"{site.name} outside plant")
    if year and project.notice is None:
        project = replace(project, notice=notice(year))
    ss = SheetSet(project, [], paper)
    area = ss.split(notes=True)[0]
    ss.sheets.append(Sheet("T-101", "Outside plant plan",
                           [View(site_plan(site), area, "fit", "Outside plant plan", "1",
                                 north_deg=0)],
                           notes=["Utilities are shown from records. Locate them before "
                                  "excavating."]))  # fmt: skip
    if details:
        from ..pathways.aerial import Span
        from ..pathways.underground import DuctRoute

        views = [
            (butterfly(site, s.tag), f"{s.tag} butterfly")
            for s in site.structures
            if s.below_grade and any(s.tag in (w.a, w.b) for w in site.pathways)
        ]
        views += [
            (duct_profile(site, w.name), f"{w.name} profile")
            for w in site.pathways
            if isinstance(w, DuctRoute)
        ]
        views += [(pole_elevation(site, p.tag), f"{p.tag} elevation") for p in site.poles]
        if any(isinstance(w, Span) for w in site.pathways):
            from .site_plan import strand_map

            views.append((strand_map(site), "Strand map"))
        for k, group in enumerate(_chunks(views, 4)):
            boxes = ss.split(area, 2, rows=2)
            shown = [
                View(dr, box, "fit", t, str(i + 1), min_text_mm=1.8)
                for i, ((dr, t), box) in enumerate(zip(group, boxes, strict=False))
            ]
            ss.sheets.append(Sheet(f"T-5{k + 1:02d}", "Outside plant details", shown))
    ss.sheets.append(Sheet("T-601", "Outside plant pathway schematic",
                           [View(schematic, area, _as_drawn(schematic, area),
                                 "Pathway schematic", "1", graphic_scale=False)],
                           notes=["Schematic, not to scale: see T-101 for where each "
                                  "pathway runs."]))  # fmt: skip
    seq = 2
    for group in _chunks(list(site.cables), 3):
        boxes = ss.split(area, rows=3)
        lines = []
        for i, (c, box) in enumerate(zip(group, boxes, strict=False)):
            dr = straight_line(site, c)
            lines.append(View(dr, box, _as_drawn(dr, box), f"{c.name} straight line", str(i + 1),
                              graphic_scale=False))  # fmt: skip
        ss.sheets.append(Sheet(f"T-6{seq:02d}", "Cable straight-line diagrams", lines))
        seq += 1
    if schedules:
        tables = [*site_schedules(site), bom_table(site)]
        if pon is not None:
            from ..network.pon.osp_views import assignment_table

            tables.append(assignment_table(site, pon))
        for cut in flow(tables, ss.area):
            ss.sheets.append(Sheet(f"T-6{seq:02d}", "Outside plant schedules", tables=cut))
            seq += 1
    if pon is not None:
        _pon_sheets(ss, site, pon, area, year)
    return ss


def _pon_sheets(ss, site: Site, pon, area, year: str | None) -> None:
    """The PON's sheets, T-701 on: the tree of every lit OLT port, the fiber cable schematic
    and the fiber assignments, each ONT's loss ladder (three to a sheet) and the splice diagram
    of every closure with a splice in it (four to a sheet)."""
    from ..cabling.splices import splice_diagram
    from ..draw.sheets import Sheet, View
    from ..network.pon.osp import splice_plans
    from ..network.pon.osp_views import assignment_diagram, loss_ladder, pon_tree

    seq = [1]

    def add(title: str, views: list, notes: tuple[str, ...] = ()) -> None:
        ss.sheets.append(Sheet(f"T-7{seq[0]:02d}", title, views, notes=list(notes)))
        seq[0] += 1

    def view(dr, box, label: str, n: int) -> View:
        return View(dr, box, _as_drawn(dr, box), label, str(n), graphic_scale=False,
                    min_text_mm=1.8)  # fmt: skip

    tree = pon_tree(site, pon, year=year)
    add(
        "PON tree",
        [view(tree, area, "PON tree", 1)],
        ("Logical, not to scale: see T-601 for where each feed runs.",),
    )
    halves = ss.split(area, 2)
    add(
        "PON fiber cables and assignments",
        [
            view(cable_schematic(site, pon=pon, year=year), halves[0], "Fiber cable schematic", 1),
            view(assignment_diagram(site, pon, year=year), halves[1], "Fiber assignments", 2),
        ],
    )
    lit = [o.name for o in pon.onts if o.name in _lit(site, pon)]
    for group in _chunks(lit, 3):
        boxes = ss.split(area, rows=3)
        add("PON loss ladders",
            [view(loss_ladder(site, pon, o, year=year), box, f"{o} loss ladder", i + 1)
             for i, (o, box) in enumerate(zip(group, boxes, strict=False))])  # fmt: skip
    plans = [(t, p) for t, p in splice_plans(site, pon).items() if p.splices]
    for group in _chunks(plans, 4):
        boxes = ss.split(area, 2, rows=2)
        add("PON splice diagrams",
            [view(splice_diagram(p, id_prefix=f"{t}-"), box, f"{t} splices", i + 1)
             for i, ((t, p), box) in enumerate(zip(group, boxes, strict=False))])  # fmt: skip


def _lit(site: Site, pon) -> set[str]:
    from ..network.pon.osp import budgets

    return set(budgets(site, pon))


_CABLE_ROW_MM = 26.0  # from one cable's line to the next
STATION_MM = 46.0  # from one station of a cable to the next


def _working(site: Site, pon) -> dict[str, list[tuple[int, int]]]:
    """For each cable, the stretches (as indexes of its marks) the PON's fibers take."""
    from ..cabling.osp import marks

    out: dict[str, list[tuple[int, int]]] = {}
    if pon is None:
        return out
    from ..network.pon.osp import assignments

    for a in assignments(site, pon):
        p = next(c for c in site.cables if c.name == a.cable)
        at = [m.at for m in marks(site, p)]
        i, j = at.index(a.a), at.index(a.b)
        out.setdefault(a.cable, []).append((min(i, j), max(i, j)))
    return out


def cable_schematic(
    site: Site, *, pon: SitePon | None = None, title: str = "", year: str | None = None
) -> Drawing:
    """Every placed fiber cable as a line of its own, not to scale, between the places that
    matter on it: its ends, each closure it passes, each reel break and each place the PON
    (``network.pon.osp.SitePon``) takes a fiber in or out. Each stretch is labeled with its
    length along the cable's marks and, with ``pon``, the fibers working on it and spare;
    a reel break is drawn as a closure with a cut through the line.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it, for the working fibers; None counts every fiber spare.
    title
        The drawing's title; one naming the site when empty.
    year
        The year of the notice; this release's when None.

    Returns
    -------
    Drawing
        The schematic, in mm on paper.
    """
    from ..cabling.osp import marks, reels
    from ..refsheets.layout import YEAR, notice

    work = _working(site, pon)
    closures = {c.at: c.tag for c in site.closures}
    d = Drawing(units="mm", font=FONT_MM, stroke=0.35, styles=dict(PSCH_STYLES),
                layers=_layers() | {"pon": Layer(6, label="PON")},
                title=title or f"{site.name}: fiber cable schematic")  # fmt: skip
    fiber_cables = [p for p in site.cables if p.type.fibers]
    d.add(Text(0.0, 0.0, f"Fiber cables of {site.name}: {len(fiber_cables)} cables, "
               f"{sum(p.type.fibers for p in fiber_cables)} fibers", FONT_MM, anchor="start",
               valign="top", style="psch-node"))  # fmt: skip
    y = FONT_MM * 3.0 + 10.0
    for p in fiber_cables:
        ms = marks(site, p)
        at = [m.at for m in ms]
        rs = reels(site, p)
        breaks = {r.b for r in rs[:-1]}
        ends = {i for s in work.get(p.name, []) for i in s}
        keep = [i for i in range(len(ms))
                if i in (0, len(ms) - 1) or at[i] in closures or i in ends]  # fmt: skip
        xs = [k * STATION_MM for k in range(len(keep))]
        n = p.type.fibers
        head = (
            f"{p.name} · {p.cable} · {n} fibers · {len(rs)} reel"
            f"{'s' if len(rs) != 1 else ''} · {ms[-1].leave_m - ms[0].arrive_m:.0f} m"
        )
        d.add(Text(0.0, y - 8.0, head, SMALL_MM, anchor="start",
                   style="psch-node"),
              Line(xs[0], y, xs[-1], y, stroke=INK, width=0.6, layer="cabling",
                   title=head))  # fmt: skip
        for k, (i0, i1) in enumerate(itertools.pairwise(keep)):
            mid = (xs[k] + xs[k + 1]) / 2
            used = sum(1 for lo, hi in work.get(p.name, []) if lo <= i0 and i1 <= hi)
            length = ms[i1].arrive_m - ms[i0].leave_m
            d.add(Text(mid, y - 1.4, f"{length:.0f} m", SMALL_MM, valign="bottom",
                       style="psch-info"))  # fmt: skip
            if pon is not None:
                color = _PON_COLOR if used else MUTED
                d.add(Text(mid, y + 1.4, f"{used} working · {n - used} spare", SMALL_MM * 0.9,
                           valign="top", color=color, layer="pon"))  # fmt: skip
        for k, i in enumerate(keep):
            x = xs[k]
            place = at[i]
            if place in closures:
                d.add(Circle(x, y, 1.8, fill="#ffffff", stroke=INK, width=0.35,
                             layer="cabling", title=closures[place]))  # fmt: skip
                if place in breaks:
                    d.add(Line(x - 1.2, y + 2.4, x + 1.2, y - 2.4, stroke=INK, width=0.35,
                               layer="cabling"))  # fmt: skip
                tag = closures[place] + (" · reel break" if place in breaks else "")
                d.add(Text(x, y + 6.6, tag, SMALL_MM * 0.9, valign="top",
                           style="psch-cable-info"))  # fmt: skip
            else:
                d.add(Line(x, y - 2.0, x, y + 2.0, stroke=INK, width=0.5, layer="cabling"))
            d.add(Text(x, y + 4.0, place, SMALL_MM, valign="top", style="psch-node"))
            slack = ms[i].leave_m - ms[i].arrive_m
            if slack > EPS:
                d.add(Text(x, y + 9.0, f"{slack:.0f} m slack", SMALL_MM * 0.9, valign="top",
                           style="psch-cable-info"))  # fmt: skip
        y += _CABLE_ROW_MM
    notes = [
        "Not to scale. Lengths along each cable's sequential marks.",
        "A circle is a splice closure, struck through where the cable breaks onto a new reel.",
    ]
    if pon is not None:
        notes.append("Working: the fibers the PON takes on that stretch.")
    notes.append(notice(year or YEAR))
    y -= _CABLE_ROW_MM * 0.3
    for line in notes:
        d.add(Text(0.0, y, line, SMALL_MM, anchor="start", style="psch-note"))
        y += SMALL_MM * 1.8
    d.desc = f"Fiber cable schematic of {site.name}. {notice(year or YEAR)}"
    return d.fit(GAP_MM)
