"""The physical layer of the routing graph: pathways as ports, runs and fittings, and the
racks that drop into them, in integer millimeters with stable ids.

``build(layout)`` reads the pieces a contractor installs (``pathways.components``) and turns
them into a graph:

* a **port** at the mouth of every fitting arm, where a straight run meets it, named
  ``<fitting key>/<arm>`` (``fitting:Ladder:v1/0``), the vertical arm of a vertical fitting
  ``/up`` or ``/down``;
* a **run** edge along each straight section between its two ends, and a **joint** where two
  sections splice;
* a **fitting** edge between each pair of a fitting's ports: the way a cable goes through it,
  straight on or round its sweep. Its length follows the fitting's centerline, its
  ``turn_deg`` is how far the cable turns (0 straight on, 90 round a bend) and ``radius_mm``
  the fitting's inside radius, so a turn is a property of the move a cable makes and not of
  the place (turn expansion);
* a **riser** edge between the two vertical fittings of a change of level;
* **drop** edges from a pathway down to each rack it passes over (``spaces.routes.drops``),
  ending at the rack's node, named by its key (``rack:A01``), one for each way a cable can
  come along the pathway: a sweep off the run and across the tray in plan to a ``lip`` node at
  the waterfall's edge, then over the waterfall's curve (its inside radius from
  ``data/bend_radius.toml``) and down. A drop with no waterfall bends over the tray's square
  side (radius 0), which no cable may take; one up from under a raised floor sweeps up in
  free air (radius None).

Every turn a cable makes, through a fitting or over a waterfall, carries the inside radius it
bends round, rounded down to the whole millimeter so a check never passes on rounding.

Two pathways that cross in plan at different heights meet nowhere: with no fitting between
them the graph has no edge, and no route goes from one to the other. Points within
``pathways.components.SNAP_MM`` of each other are one node.

Lengths are whole millimeters (``ictdesign.precision`` explains this one exception to the
library's floats): ties between routes are then exact and the same layout always gives the
same graph, whatever order its pathways and racks were added in.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Ladder", ((500, 500), (5500, 500), (5500, 3500)),
...                             product="generic:ladder-12x4", elevation_mm=2400))
>>> g = build(lay)
>>> [(e.kind, e.key, e.length_mm, e.turn_deg) for e in g.edges]
[('fitting', 'fitting:Ladder:v1', 718, 90), ('run', 'pathway:Ladder:1:s1', 3658, 0), \
('run', 'pathway:Ladder:1:s2', 885, 0), ('run', 'pathway:Ladder:2', 2543, 0)]

The way round the bend follows its centerline, a quarter circle of 457.2 mm (its 12 in inside
radius and half its 12 in width): 718 mm.
"""

import dataclasses
import functools
import hashlib
import json
import math
from dataclasses import dataclass, field

from ..errors import ICTDesignError
from ..pathways.components import SNAP_MM, Component, components, fitting_radius
from ..spaces.floor import Layout
from ..spaces.keys import rack_key
from ..spaces.rack_views import frame
from ..spaces.routes import drops

ALGORITHM_VERSION = 3  # bumped whenever the same layout would give a different graph or route

Point3i = tuple[int, int, int]

_NOT_FITTINGS = ("segment", "riser", "support", "jhook", "waterfall")
_BEARINGS = {0: "east", 90: "south", 180: "west", 270: "north"}  # plan: y runs south


class RoutingError(ICTDesignError):
    """A routing request that cannot be met: an unknown rack, or no route."""


@dataclass(frozen=True, slots=True)
class Node:
    """A point of the graph: ``kind`` is ``port``, ``joint``, ``drop`` or ``rack``; ``at`` is
    (x, y, z) in whole mm, plan coordinates (x east, y south) with z above the floor."""

    id: str
    kind: str
    at: Point3i
    pathway: str = ""


@dataclass(frozen=True, slots=True)
class Edge:
    """A way between two nodes, ``a`` and ``b`` (``a`` sorts first): ``kind`` is ``run``,
    ``fitting``, ``riser`` or ``drop``; ``key`` is the component's key (the rack's for a drop).
    ``length_mm`` is the cable's length along it, ``rise_mm`` how far it climbs or drops,
    ``turn_deg`` how far it turns and ``radius_mm`` the inside radius it turns round (0 for a
    square fitting, None when it does not turn), in ``plane`` ``plan`` or ``vertical``.
    ``points`` trace it from ``a`` to ``b``, for drawing. ``short`` marks a riser whose two
    fittings overlap, too close in height for their sweeps."""

    a: str
    b: str
    kind: str
    key: str
    length_mm: int
    pathway: str = ""
    rise_mm: int = 0
    turn_deg: int = 0
    radius_mm: int | None = None
    plane: str = ""
    points: tuple[Point3i, ...] = ()
    short: bool = False

    def other(self, node: str) -> str:
        """The node at the other end from ``node``."""
        return self.b if node == self.a else self.a

    def data(self) -> list:
        """The edge as plain data, for the graph's stamp."""
        return [self.a, self.b, self.kind, self.key, self.length_mm, self.pathway, self.rise_mm,
                self.turn_deg, self.radius_mm, self.plane, [list(p) for p in self.points],
                self.short]  # fmt: skip


@dataclass(frozen=True)
class Graph:
    """The routing graph of a layout: its ``nodes`` by id and its ``edges``, both in id
    order. ``racks`` maps each rack's key to its node."""

    nodes: dict[str, Node]
    edges: tuple[Edge, ...]
    inputs: str = ""  # the SHA-256 of the layout's pathways and racks, in a canonical order
    _adjacent: dict[str, tuple[Edge, ...]] = field(repr=False, compare=False, default_factory=dict)
    _ways: dict = field(repr=False, compare=False, default_factory=dict)  # routing.search's

    def __post_init__(self):
        adj: dict[str, list[Edge]] = {n: [] for n in self.nodes}
        for e in self.edges:
            adj[e.a].append(e)
            adj[e.b].append(e)
        self._adjacent.update({n: tuple(es) for n, es in adj.items()})

    @property
    def racks(self) -> tuple[str, ...]:
        """The keys of the racks that drop from a pathway, in order."""
        return tuple(n.id for n in self.nodes.values() if n.kind == "rack")

    def edges_at(self, node: str) -> tuple[Edge, ...]:
        """The edges that meet at ``node``, in order."""
        return self._adjacent[node]

    def data(self) -> dict:
        """The graph as plain data: every node and edge, in order."""
        return {"nodes": [[n.id, n.kind, list(n.at), n.pathway] for n in self.nodes.values()],
                "edges": [e.data() for e in self.edges]}  # fmt: skip

    @functools.cached_property
    def stamp(self) -> str:
        """A SHA-256 of the layout it came from, the graph and the algorithm version: the same
        layout, the same stamp, whatever order its pathways and racks were added in. Worked
        out once, the first time it is read (a graph never changes)."""
        return digest({"version": ALGORITHM_VERSION, "inputs": self.inputs, "graph": self.data()})


def digest(data) -> str:
    """The SHA-256 of ``data`` written as canonical JSON."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()


def inputs(layout: Layout) -> str:
    """The SHA-256 of what routing reads from ``layout``: its pathways and racks, each
    written out in full and sorted, so their order does not matter but every value does."""

    def row(obj) -> str:
        return json.dumps(dataclasses.asdict(obj), sort_keys=True, default=repr)

    racks = [json.dumps([rack_key(layout, p), [repr(v) for v in p.box_mm], p.facing,
                         p.rack.rack_type.model]) for p in layout.racks]  # fmt: skip
    return digest({"pathways": sorted(row(w) for w in layout.pathways), "racks": sorted(racks)})


def _i(p) -> Point3i:
    return round(p[0]), round(p[1]), round(p[2])


def _unit(v) -> tuple[float, float, float]:
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return v[0] / n, v[1] / n, v[2] / n


class _Builder:
    """Collects nodes (joined within SNAP_MM) and edges in the order they are found, each edge
    under a serial number so it can be taken out without a search, and each run edge also
    under its pathway, so finding a pathway's runs needn't look at every edge."""

    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.cells: dict[Point3i, list[tuple[tuple[float, float, float], str]]] = {}
        self.edges: dict[int, Edge] = {}
        self.runs: dict[str, dict[int, Edge]] = {}  # pathway -> its run edges
        self._serial = 0

    def runs_of(self, pathway: str) -> list[tuple[int, Edge]]:
        """``pathway``'s run edges with their serial numbers, in (key, a, b) order."""
        found = self.runs.get(pathway, {})
        return sorted(found.items(), key=lambda ie: (ie[1].key, ie[1].a, ie[1].b))

    def remove(self, serial: int) -> None:
        e = self.edges.pop(serial)
        if e.kind == "run":
            del self.runs[e.pathway][serial]

    def node(self, p, id_: str, kind: str, pathway: str = "") -> str:
        cell = (math.floor(p[0] / SNAP_MM), math.floor(p[1] / SNAP_MM), math.floor(p[2] / SNAP_MM))
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for q, nid in self.cells.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ()):
                        d = math.dist(p, q)
                        if d <= SNAP_MM and (best is None or (d, nid) < best):
                            best = (d, nid)
        if best is not None:
            return best[1]
        self.nodes[id_] = Node(id_, kind, _i(p), pathway)
        self.cells.setdefault(cell, []).append((tuple(p), id_))
        return id_

    def edge(self, a: str, b: str, kind: str, key: str, length: float, **kw) -> None:
        if a == b:
            return
        pts = kw.pop("points", None) or (self.nodes[a].at, self.nodes[b].at)
        pts = tuple(_i(p) for p in pts)
        if b < a:
            a, b, pts = b, a, pts[::-1]
        za, zb = self.nodes[a].at[2], self.nodes[b].at[2]
        kw.setdefault("rise_mm", abs(zb - za))
        e = Edge(a, b, kind, key, round(length), points=pts, **kw)
        self._serial += 1
        self.edges[self._serial] = e
        if kind == "run":
            self.runs.setdefault(e.pathway, {})[self._serial] = e


def _directions(c: Component) -> list[tuple[str, tuple[float, float, float]]]:
    """A fitting's arms, outward, as (name, unit vector): plan arms named by the way they
    point (``east``, ``south``, or the bearing from east, clockwise as the plan is drawn), in
    name order, then its vertical arm."""
    out = []
    for a in c.arms:
        deg = round(math.degrees(math.atan2(a[1], a[0]))) % 360
        out.append((_BEARINGS.get(deg, f"{deg}deg"), (a[0], a[1], 0.0)))
    out.sort()
    if c.vertical:
        out.append((c.vertical, (0.0, 0.0, 1.0 if c.vertical == "up" else -1.0)))
    return out


def _through(c: Component, di, dj) -> tuple[float, int, int | None, str, list]:
    """The way through fitting ``c`` from its arm ``di`` to its arm ``dj`` (outward unit
    vectors): its centerline length, the turn in degrees, the inside radius it turns round,
    the plane of the turn, and points along it."""
    x, y, z = c.points[0]
    reach = c.reach_mm
    lift = c.depth_mm / 2  # a vertical arm's mouth is on the centerline
    dot = max(-1.0, min(1.0, sum(p * q for p, q in zip(di, dj, strict=True))))
    turn = math.pi - math.acos(dot)  # 0 straight on
    mi = (x + di[0] * reach, y + di[1] * reach, z + di[2] * reach + (lift if di[2] else 0.0))
    mj = (x + dj[0] * reach, y + dj[1] * reach, z + dj[2] * reach + (lift if dj[2] else 0.0))
    if turn < math.radians(1):
        return 2 * reach, 0, None, "", [mi, mj]
    vertical = abs(di[2]) > 0.5 or abs(dj[2]) > 0.5
    inside = c.radius_mm or 0.0
    plane = "vertical" if vertical else "plan"
    if inside <= 0:  # square: the cable goes through the corner
        return 2 * reach, round(math.degrees(turn)), 0, plane, [mi, (x, y, z), mj]
    r = inside + (c.depth_mm if vertical else c.width_mm) / 2  # centerline radius
    t = min(r * math.tan(turn / 2), reach)
    length = 2 * (reach - t) + r * turn
    if vertical:  # the vertical arm's mouth is on the centerline, lift above the plan arm's
        length += lift
    length = max(length, math.dist(mi, mj))  # never shorter than the way between its mouths
    ti = (x + di[0] * t, y + di[1] * t, z + di[2] * t + (lift if di[2] else 0.0))
    tj = (x + dj[0] * t, y + dj[1] * t, z + dj[2] * t + (lift if dj[2] else 0.0))
    arc = []
    for k in range(1, 8):  # a quadratic curve from tangent to tangent, for drawing
        s = k / 8
        arc.append(tuple((1 - s) ** 2 * p + 2 * (1 - s) * s * q + s * s * w
                         for p, q, w in zip(ti, (x, y, z), tj, strict=True)))  # fmt: skip
    return length, round(math.degrees(turn)), math.floor(inside), plane, [mi, ti, *arc, tj, mj]


def _split(b: _Builder, serial: int, e: Edge, p, id_: str, pathway: str) -> str:
    """Split run ``e`` (serial number ``serial``) at point ``p`` (on it) with a new node,
    unless an end is within SNAP_MM; the node at ``p``."""
    nid = b.node(p, id_, "drop", pathway)
    if nid in (e.a, e.b):
        return nid
    b.remove(serial)
    pa, pb = b.nodes[e.a].at, b.nodes[nid].at
    b.edge(e.a, nid, e.kind, e.key, math.dist(pa, pb), pathway=e.pathway)
    b.edge(nid, e.b, e.kind, e.key, math.dist(pb, b.nodes[e.b].at), pathway=e.pathway)
    return nid


def _on(p, a, b) -> float | None:
    """How far along plan segment a-b the plan point p lies, 0 to 1, when it is on it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    if n == 0:
        return None
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n
    q = (a[0] + t * dx, a[1] + t * dy)
    if -SNAP_MM / math.sqrt(n) <= t <= 1 + SNAP_MM / math.sqrt(n) and math.dist(p, q) <= SNAP_MM:
        return t
    return None


def build(layout: Layout, *, system: str | None = None) -> Graph:
    """The routing graph of ``layout``'s telecom pathways and the racks they drop into.

    Parameters
    ----------
    layout
        The floor layout.
    system
        The name of a pathway system (``pathways.systems``): only its member pathways, and
        the fittings and drops on them, go into the graph, so every route stays inside it.
        None (the default) takes every telecom pathway.

    Returns
    -------
    Graph
        The graph.
    """
    members = _members(layout, system)
    parts = sorted((c for c in components(layout) if c.service != "power"
                    and (members is None or members & {c.pathway, *c.pathways})),
                   key=lambda c: (c.kind in _NOT_FITTINGS, c.key))  # fmt: skip
    b = _Builder()
    vertical_ports: dict[str, str] = {}  # change of level (key without :top/:bottom) -> port
    risers: set[str] = set()
    named: set[str] = set()
    for c in parts:
        if c.kind in _NOT_FITTINGS:
            continue
        owner = min(c.pathways) if c.pathways else c.pathway  # whatever order they were drawn
        ports = []
        for name, d in _directions(c):
            x, y, z = c.points[0]  # a vertical arm's mouth is on the centerline, as risers are
            z += c.depth_mm / 2 if d[2] else 0.0
            mouth = (x + d[0] * c.reach_mm, y + d[1] * c.reach_mm, z + d[2] * c.reach_mm)
            ports.append((b.node(mouth, f"{c.key}/{name}", "port", owner), d))
            if c.vertical:
                vertical_ports[f"{c.key.rsplit(':', 1)[0]}|{c.key.rsplit(':', 1)[1]}"] = ports[-1][
                    0
                ]
        for i, (pi, di) in enumerate(ports):
            for pj, dj in ports[i + 1 :]:
                length, turn, radius, plane, pts = _through(c, di, dj)
                b.edge(pi, pj, "fitting", c.key, length, pathway=owner, turn_deg=turn,
                       radius_mm=radius, plane=plane, points=pts)  # fmt: skip
    for c in parts:
        if c.kind not in ("segment", "riser"):
            continue
        pa = b.node(c.points[0], f"{c.key}/a", "joint", c.pathway)
        pb = b.node(c.points[1], f"{c.key}/b", "joint", c.pathway)
        b.edge(pa, pb, "run" if c.kind == "segment" else "riser", c.key, c.length_mm,
               pathway=c.pathway)  # fmt: skip
        if c.kind == "riser":  # riser:<change of level>, its fittings fitting:<it>:top, :bottom
            risers.add("fitting:" + c.key.removeprefix("riser:"))
    for e in sorted(b.edges.values(), key=lambda e: (e.key, e.a, e.b)):  # a port's: its run's
        for nid in (e.a, e.b):
            n = b.nodes[nid]
            if e.kind == "run" and n.kind == "port" and nid not in named:
                b.nodes[nid] = Node(n.id, n.kind, n.at, e.pathway)
                named.add(nid)
    for top in sorted(k for k in vertical_ports if k.endswith("|top")):
        base = top[: -len("|top")]
        bottom = vertical_ports.get(base + "|bottom")
        if bottom is None or base in risers:
            continue
        za, zb = b.nodes[vertical_ports[top]].at[2], b.nodes[bottom].at[2]
        b.edge(vertical_ports[top], bottom, "riser", base + ":riser", max(za - zb, 0),
               pathway=b.nodes[bottom].pathway, short=za < zb)  # fmt: skip
    _drops(layout, b, parts, members)
    nodes = {k: b.nodes[k] for k in sorted(b.nodes)}
    edges = tuple(sorted(b.edges.values(), key=lambda e: (e.key, e.a, e.b, e.kind)))
    return Graph(nodes, edges, inputs(layout))


def _members(layout: Layout, system: str | None) -> set[str] | None:
    """The names of ``system``'s member pathways, or None for no system."""
    if system is None:
        return None
    from ..pathways.systems import get

    return set(get(layout, system).pathway_names)


def _drops(
    layout: Layout, b: _Builder, parts: list[Component], members: set[str] | None = None
) -> None:
    """Add each rack's node and its drop edges from the pathways over (or under) it, each over
    its waterfall where it has one, one for each way a cable can come along the pathway."""
    falls = {(c.mount, c.pathway): c for c in parts if c.kind == "waterfall"}
    fall_radius = fitting_radius("waterfall")[0] or 0.0
    found = sorted(((rack_key(layout, layout.racks[d.rack]), d) for d in drops(layout)),
                   key=lambda kd: (kd[0], kd[1].pathway))  # fmt: skip
    for key, d in found:
        w = layout.pathways[d.index]
        if members is not None and w.name not in members:
            continue
        p = layout.racks[d.rack]
        x0, y0, x1, y1 = p.box_mm
        top = frame(p.rack.rack_type).height_mm
        here = _run_node(b, w.name, d.point, f"{key}@{w.name}")
        if here is None:  # over a fitting, or at its end: the nearest node of the pathway
            near = sorted((math.dist(d.point, n.at[:2]), n.id) for n in b.nodes.values()
                          if n.pathway == w.name and n.kind != "rack")  # fmt: skip
            if not near:
                continue
            here = near[0][1]
        rack = b.node(((x0 + x1) / 2, (y0 + y1) / 2, top), key, "rack")  # at its top
        b.nodes[rack] = Node(rack, "rack", b.nodes[rack].at)
        fall = falls.get((key, w.name))
        for heading, run in _headings(b, here, w.name):
            _approach(b, here, rack, key, w.name, heading, run, d.vertical_mm,
                      w.kind == "overhead", fall, fall_radius, p.box_mm)  # fmt: skip


def _run_node(b: _Builder, pathway: str, point, id_: str) -> str | None:
    """The node at plan ``point`` on a run of ``pathway``, splitting the run there; None when
    no run of it passes there."""
    for serial, e in b.runs_of(pathway):
        pa, pb = b.nodes[e.a].at, b.nodes[e.b].at
        t = _on(point, pa, pb)
        if t is not None:
            z = pa[2] + t * (pb[2] - pa[2])
            return _split(b, serial, e, (point[0], point[1], z), id_, pathway)
    return None


def _headings(b: _Builder, here: str, pathway: str) -> list[tuple[tuple[float, float], float]]:
    """The plan ways a cable can come along ``pathway``'s runs into node ``here``, as unit
    vectors, each with the length of the run it comes along, in order."""
    out: dict[tuple[float, float], float] = {}
    for e in b.runs.get(pathway, {}).values():
        if here not in (e.a, e.b):
            continue
        far, at = b.nodes[e.other(here)].at, b.nodes[here].at
        n = math.dist(far[:2], at[:2])
        if n > 0:
            way = (round((at[0] - far[0]) / n, 6), round((at[1] - far[1]) / n, 6))
            out[way] = max(out.get(way, 0.0), n)
    return sorted(out.items())


def _bearing(v) -> str:
    deg = round(math.degrees(math.atan2(v[1], v[0]))) % 360
    return _BEARINGS.get(deg, f"{deg}deg")


def _approach(b: _Builder, here: str, rack: str, key: str, pathway: str,
              heading: tuple[float, float], run: float, vertical: float, overhead: bool,
              fall: Component | None, radius: float,
              box: tuple[float, float, float, float] = (-math.inf, -math.inf, math.inf,
                                                        math.inf)) -> None:  # fmt: skip
    """The way a cable coming along the pathway (``heading``) leaves it at node ``here`` for
    ``rack``: it sweeps off the run as it goes, never round a square corner.

    Over a waterfall it sweeps across the tray in plan, round the largest radius the room
    allows (the waterfall edge's distance from the run, or the length of ``run`` it comes along
    when that is shorter, then straight on to the edge), onto the waterfall and down over its
    curve: two bends, joined at a ``lip`` node of its own. Coming straight on to a
    waterfall at the pathway's end it only bends over the curve. With no waterfall it bends
    over the tray's square side (radius 0), which no cable may take. From under a raised floor
    it sweeps up in free air (radius None), drawn round the room between the pathway and the
    floor."""
    hx, hy = heading
    name = f"{key}@{pathway}/{_bearing(heading)}"
    x, y, z = b.nodes[here].at
    if not overhead:  # up from under the floor, in free air
        r = min(max(-z, 0.0), vertical, run)
        start = _run_node(b, pathway, (x - hx * r, y - hy * r), name) if r else None
        if start is None:
            start, r = here, 0.0
        sx, sy, sz = b.nodes[start].at
        arc = [(sx + hx * r * math.sin(t), sy + hy * r * math.sin(t), sz + r - r * math.cos(t))
               for t in _quarter()]  # fmt: skip
        up = (sx + hx * r, sy + hy * r, sz + vertical)
        b.edge(start, rack, "drop", key, r * math.pi / 2 + vertical - r, pathway=pathway,
               turn_deg=90, radius_mm=None, plane="vertical", points=[*arc, up],
               rise_mm=round(vertical))  # fmt: skip
        return
    if fall is None:  # over the tray's square side
        b.edge(here, rack, "drop", key, vertical, pathway=pathway, turn_deg=90, radius_mm=0,
               plane="vertical", points=[(x, y, z), (x, y, z - vertical)],
               rise_mm=round(vertical))  # fmt: skip
        return
    ex, ey, _ = fall.points[0]
    ux, uy = fall.arms[0]
    dot = hx * ux + hy * uy
    if dot < -0.5:  # the waterfall is behind it: it comes the other way
        return
    start, sweep = here, 0.0
    lead: list[tuple[float, float, float]] = [(x, y, z)]
    if dot < 0.5:  # across the tray: sweep from the run onto the waterfall
        side = max((ex - x) * ux + (ey - y) * uy, 0.0)  # how far the edge is from the run
        along = (ex - x) * hx + (ey - y) * hy
        r = min(side, run + along)
        found = _run_node(b, pathway, (x + hx * (along - r), y + hy * (along - r)), name)
        if found is not None and r > 0:
            start = found
            sx, sy, sz = b.nodes[start].at
            lead = [(sx + hx * r * math.sin(t) + ux * r * (1 - math.cos(t)),
                     sy + hy * r * math.sin(t) + uy * r * (1 - math.cos(t)), sz)
                    for t in _quarter()]  # fmt: skip
            sweep = r
        lip = f"{name}/lip"
        b.nodes[lip] = Node(lip, "drop", _i((ex, ey, z)), pathway)  # its own: never joined
        straight = math.dist(lead[-1][:2], (ex, ey))
        b.edge(start, lip, "drop", key, sweep * math.pi / 2 + straight, pathway=pathway,
               turn_deg=90, radius_mm=math.floor(sweep), plane="plan",
               points=[*lead, (ex, ey, z)], rise_mm=0)  # fmt: skip
        start, lead = lip, [(ex, ey, z)]
    arc = [(ex + ux * radius * math.sin(t), ey + uy * radius * math.sin(t),
            z - radius + radius * math.cos(t)) for t in _quarter()]  # fmt: skip
    down = max(vertical - radius, 0.0)
    off = (ex + ux * radius, ey + uy * radius, z - radius)  # where it leaves the curve
    # It comes down onto the rack's top: where the curve ends past the rack's edge (an end
    # waterfall short of the cabinet), it drapes back over the rest of the way down.
    end = (min(max(off[0], box[0]), box[2]), min(max(off[1], box[1]), box[3]), z - radius - down)
    across = math.dist(lead[0][:2], (ex, ey))
    b.edge(start, rack, "drop", key, across + radius * math.pi / 2 + math.dist(off, end),
           pathway=pathway,
           turn_deg=90, radius_mm=math.floor(radius), plane="vertical",
           points=[*lead, *arc, end], rise_mm=round(vertical))  # fmt: skip


def _quarter():
    """The angles of a quarter turn, every 15 degrees, for drawing."""
    return (math.radians(k * 15) for k in range(7))


__all__ = [
    "ALGORITHM_VERSION",
    "Edge",
    "Graph",
    "Node",
    "RoutingError",
    "build",
    "digest",
    "inputs",
]
