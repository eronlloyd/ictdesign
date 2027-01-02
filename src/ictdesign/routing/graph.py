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
* a **handoff** edge where a guide line (``pathways.guide_lines``) carries a route from the end
  of one pathway to the start of the next with no fitting between them, from a tray to a conduit
  for one: named ``handoff:<line>:<from>><to>``, on neither pathway. J-hooks on a guide line get
  runs too, one for each leg, with a sweep at each corner; other J-hooks carry no route here
  (``routing.horizontal`` does that);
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

import copy
import dataclasses
import functools
import itertools
import json
import math
from dataclasses import dataclass, field
from typing import Any

from .. import precision
from ..errors import ICTDesignError
from ..pathways.components import SNAP_MM, Component, carrier_of, components, fitting_radius
from ..pathways.guide_lines import Handoff, handoffs
from ..spaces.floor import Keepout, Layout, Pathway, polygon_area
from ..spaces.keys import rack_key, rack_name
from ..spaces.rack_views import frame
from ..spaces.routes import drops
from ..units import in_to_mm

ALGORITHM_VERSION = 14  # bumped whenever the same layout would give a different graph or route

_HOOK_SWEEP_MM = 304.8  # the bend of a bundle between the hooks at a corner: a design default

Point3i = tuple[int, int, int]

_NOT_FITTINGS = ("segment", "riser", "support", "riser-support", "jhook", "waterfall",
                 "box-connector")  # fmt: skip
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
    ``fitting``, ``riser``, ``handoff`` or ``drop``; ``key`` is the component's key (the
    rack's for a drop).
    ``length_mm`` is the cable's length along it, ``rise_mm`` how far it climbs or drops,
    ``turn_deg`` how far it turns and ``radius_mm`` the inside radius it turns round (0 for a
    square fitting, None when it does not turn), in ``plane`` ``plan`` or ``vertical``.
    ``points`` trace it from ``a`` to ``b``, for drawing. ``short`` marks a riser whose two
    fittings overlap, too close in height for their sweeps. ``risks`` are its shared-risk
    tags (one of ``RISK_KINDS``, then a name): what one fire, cut or fallen hanger would
    take out with it."""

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
    risks: tuple[str, ...] = ()

    def other(self, node: str) -> str:
        """The node at the other end from ``node``."""
        return self.b if node == self.a else self.a

    def data(self) -> list:
        """The edge as plain data, for the graph's stamp."""
        return [self.a, self.b, self.kind, self.key, self.length_mm, self.pathway, self.rise_mm,
                self.turn_deg, self.radius_mm, self.plane, [list(p) for p in self.points],
                self.short, list(self.risks)]  # fmt: skip


@dataclass(frozen=True)
class Graph:
    """The routing graph of a layout: its ``nodes`` by id and its ``edges``, both in id
    order, and what each rack is called by its key (``names``)."""

    nodes: dict[str, Node]
    edges: tuple[Edge, ...]
    inputs: str = ""  # the SHA-256 of the layout's pathways and racks, in a canonical order
    names: dict[str, str] = field(repr=False, compare=False, default_factory=dict)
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

    def name(self, rack: str) -> str:
        """What the rack with this key is called: its name in the layout, whatever its key."""
        return self.names.get(rack, rack.removeprefix("rack:"))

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
        return digest(
            {
                "version": ALGORITHM_VERSION,
                "inputs": self.inputs,
                "graph": self.data(),
                "data": data_stamp(),
            }
        )


# Every data file a route depends on, read when the graph is built or a route is judged: its
# rows go into every graph's stamp, so a changed row changes every stamp it could change.
DATA_FILES = ("routing_rules", "bend_radius", "pathway_components", "tray_fittings",
              "tray_sections", "tray_accessories", "support_rules", "ceiling_assumptions", "cables",
              "conduit_dimensions", "conduit_fittings")  # fmt: skip


@functools.cache
def data_stamp() -> str:
    """The SHA-256 of the rows of every file in ``DATA_FILES`` and of the tray fill rules
    (``pathways.tray.STANDARDS``): what a route read besides its layout."""
    from .. import data as _data
    from ..pathways.tray import STANDARDS

    rows = json.loads(json.dumps({name: _data.load(name) for name in DATA_FILES}, default=str))
    return digest({"rows": rows, "tray_fill": {k: repr(v) for k, v in sorted(STANDARDS.items())}})


def digest(data: Any) -> str:
    """The SHA-256 of ``data`` written as canonical JSON (``serialize.digest``)."""
    from ..serialize import digest as canonical_digest

    return canonical_digest(data)


def inputs(layout: Layout) -> str:
    """The SHA-256 of what routing reads from ``layout``: its pathways and racks, each
    written out in full and sorted, so their order does not matter but every value does."""

    def row(obj) -> str:
        said = dataclasses.asdict(obj)
        if said.get("foot_mm", 0) is None:  # a level pathway keeps the stamp it had
            del said["foot_mm"]
        return json.dumps(said, sort_keys=True, default=repr)

    racks = [json.dumps([rack_key(layout, p), [repr(v) for v in p.box_mm], p.facing,
                         p.rack.rack_type.model]) for p in layout.racks]  # fmt: skip
    spaces = sorted(json.dumps([s.kind, s.name, [list(p) for p in s.outline]], default=repr)
                    for s in layout.spaces)  # fmt: skip
    facts = {k: sorted(json.dumps(x, default=repr) if not dataclasses.is_dataclass(x)
                       else row(x) for x in getattr(layout, k, ()))
             for k in ("barriers", "plenums", "pathway_items")}  # fmt: skip

    def kept(k: Keepout) -> str:  # a door's use, access and swing change no route
        said = dataclasses.asdict(k)
        del said["uses"], said["access"], said["hinge"], said["opens"]
        return json.dumps(said, sort_keys=True, default=repr)

    def tray(w: Pathway) -> str:  # what it doesn't have isn't said, so a stamp stays
        said = dataclasses.asdict(w)
        del said["support_mm"]  # how close its hangers are changes no route
        if not w.upper:
            del said["upper"]
        if w.foot_mm is None:
            del said["foot_mm"]
        return json.dumps(said, sort_keys=True, default=repr)

    keep = [kept(k) for k in layout.floor.keepouts]
    if layout.guide_lines:  # a layout with none keeps the stamp it had
        facts["guide_lines"] = sorted(row(g) for g in layout.guide_lines)
    return digest({"pathways": sorted(tray(w) for w in layout.pathways), "racks": sorted(racks),
                   "spaces": spaces, "keepouts": sorted(keep), **facts})  # fmt: skip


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
        self.dropped: set[str] = set()  # the nodes a drop edge starts or ends at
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

    def find(self, p: tuple[float, float, float]) -> str | None:
        """The node nearest ``p``, no more than SNAP_MM away."""
        x, y, z = (math.floor(v / SNAP_MM) for v in p)
        near = sorted((math.dist(p, q), nid)
                      for i, j, k in itertools.product((-1, 0, 1), repeat=3)
                      for q, nid in self.cells.get((x + i, y + j, z + k), ()))  # fmt: skip
        return near[0][1] if near and near[0][0] <= SNAP_MM else None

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
        elif kind == "drop":
            self.dropped.update((a, b))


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
        out.append((c.vertical, c.slope))
    return out


def _offset(b: _Builder, base: str, lows: list, highs: list, parts: list[Component]) -> None:
    """A change of level too short for its two vertical bends, as one offset edge from each
    plan arm of the bottom fitting to each of the top one's: the cable climbs along a sweep
    from one to the other, turning in plan where the two pathways meet at an angle (round the
    corner the two arms point to), straight on where they don't."""
    radius = {c.key: c.radius_mm or 0.0 for c in parts if c.key.startswith(base + ":")}
    inside = min((radius.get(base + ":bottom", 0.0), radius.get(base + ":top", 0.0)))
    for p, dp in lows:
        for q, dq in highs:
            pa, qa = b.nodes[p].at, b.nodes[q].at
            go = (-dp[0], -dp[1])  # the way a cable goes in at the bottom arm
            turn = math.degrees(math.acos(max(-1.0, min(1.0, go[0] * dq[0] + go[1] * dq[1]))))
            if turn > 91:
                continue  # it would double back
            if turn < 1:
                pts = [pa, qa]
                b.edge(p, q, "fitting", base + ":offset", math.dist(pa, qa),
                       pathway=b.nodes[p].pathway, turn_deg=0, radius_mm=None, plane="",
                       points=pts)  # fmt: skip
                continue
            # the corner both arms point to, where the in-way from p meets the out-way to q
            den = go[0] * -dq[1] - go[1] * -dq[0]
            if abs(den) < precision.EPS:
                continue
            t = ((qa[0] - pa[0]) * -dq[1] - (qa[1] - pa[1]) * -dq[0]) / den
            corner = (pa[0] + go[0] * t, pa[1] + go[1] * t, (pa[2] + qa[2]) / 2)
            arc = [
                tuple(
                    (1 - k / 8) ** 2 * u + 2 * (1 - k / 8) * (k / 8) * v + (k / 8) ** 2 * w
                    for u, v, w in zip(pa, corner, qa, strict=True)
                )
                for k in range(1, 8)
            ]
            pts = [pa, *arc, qa]
            plan = sum(math.dist(u[:2], v[:2]) for u, v in itertools.pairwise(pts))
            rise = abs(qa[2] - pa[2])
            b.edge(p, q, "fitting", base + ":offset", math.hypot(plan, rise),
                   pathway=b.nodes[p].pathway, turn_deg=round(turn), radius_mm=math.floor(inside),
                   plane="plan", points=pts, rise_mm=round(rise))  # fmt: skip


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
    vertical = bool(di[2] or dj[2])
    inside = c.radius_mm or 0.0
    plane = "vertical" if vertical else "plan"
    if inside <= 0:  # square: the cable goes through the corner
        return 2 * reach, round(math.degrees(turn)), 0, plane, [mi, (x, y, z), mj]
    r = inside + (c.depth_mm if vertical else c.width_mm) / 2  # centerline radius
    t = min(r * math.tan(turn / 2), reach)
    length = 2 * (reach - t) + r * turn
    if vertical and not c.sloped:  # its mouth is on the centerline, lift above the plan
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


def _offset_adapter(b: _Builder, c: Component, owner: str) -> None:
    """An adapter's ways from its wider end to each narrower one, which are off its centerline."""
    z = c.points[0][2]
    *small, wide = ((x, y, z) for x, y in c.mouths())
    start = b.node(wide, f"{c.key}/wide", "port", owner)
    for i, end in enumerate(small, 1):
        port = b.node(end, f"{c.key}/narrow{i}", "port", owner)
        b.edge(start, port, "fitting", c.key, math.dist(wide, end), pathway=owner,
               points=[wide, end])  # fmt: skip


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
        The graph. A name two pathways share is told apart as ``name#2``, ``name#3`` and so
        on, in the layout's order; ``display_names`` maps them back.
    """
    members = _members(layout, system)
    layout = told_apart(layout)
    parts = sorted((c for c in components(layout) if c.service != "power"
                    and (members is None or members & {c.pathway, *c.pathways})),
                   key=lambda c: (c.kind in _NOT_FITTINGS, c.key))  # fmt: skip
    b = _Builder()
    vertical_ports: dict[str, str] = {}  # change of level (key without :top/:bottom) -> port
    plan_ports: dict[str, list[tuple[str, tuple]]] = {}  # vertical fitting -> its plan arms
    risers: set[str] = set()
    named: set[str] = set()
    for c in parts:
        if c.kind in _NOT_FITTINGS:
            continue
        owner = min(c.pathways) if c.pathways else c.pathway  # whatever order they were drawn
        if c.arm_offsets_mm:
            _offset_adapter(b, c, owner)
            continue
        ports = []
        for name, d in _directions(c):
            x, y, z = c.points[0]  # a vertical arm's mouth is on the centerline, as risers are
            z += c.depth_mm / 2 if d[2] else 0.0
            mouth = (x + d[0] * c.reach_mm, y + d[1] * c.reach_mm, z + d[2] * c.reach_mm)
            ports.append((b.node(mouth, f"{c.key}/{name}", "port", owner), d))
            if c.vertical and d[2]:
                vertical_ports[f"{c.key.rsplit(':', 1)[0]}|{c.key.rsplit(':', 1)[1]}"] = ports[-1][
                    0
                ]
            elif c.vertical:
                plan_ports.setdefault(c.key, []).append(ports[-1])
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
        if za < zb:  # too little height for two bends: the cable rolls over in one offset
            lows, highs = plan_ports.get(base + ":bottom", []), plan_ports.get(base + ":top", [])
            _offset(b, base, lows, highs, parts)
    _hook_runs(layout, b, members)
    _handoffs(layout, b, members)
    _drops(layout, b, parts, members)
    nodes = {k: b.nodes[k] for k in sorted(b.nodes)}
    tag = _risk_tagger(layout, parts)
    edges = tuple(sorted((dataclasses.replace(e, risks=tag(e)) for e in b.edges.values()),
                         key=lambda e: (e.key, e.a, e.b, e.kind)))  # fmt: skip
    names = {rack_key(layout, p): rack_name(layout, p) for p in layout.racks}
    return Graph(nodes, edges, inputs(layout), names)


RISK_KINDS = ("tray", "fitting", "riser", "hanger", "wall", "room")


def _risk_tagger(layout: Layout, parts: list[Component]):
    """A function giving each edge its shared-risk tags, sorted.

    * ``tray:<run>``: the straight run of tray it lies in (every section of it);
    * ``fitting:<key>`` and ``riser:<key>``: the fitting or riser it passes through (both
      vertical bends and the riser of a change of level are one ``riser:``);
    * ``hanger:<x>,<y>``: a hanger (trapeze) that carries more than one tier, where one of
      its tiers rests on it: a fallen hanger takes every tier down;
    * ``wall:<a>|<b>``: the boundary between two spaces it crosses (a penetration);
    * ``room:<name>``: the innermost space its middle lies in.

    Drops carry only their room: the rack at the end of a route is shared by every route to
    it, so its waterfall is not counted against diversity."""
    from ..geometry.plan import inside

    spaces = sorted(layout.spaces, key=lambda s: (abs(polygon_area(s.outline)), s.name))

    def room(p) -> str:
        return next((s.name for s in spaces if inside(p, s.outline)), "")

    hangers: dict[tuple[int, int], set[str]] = {}
    for c in parts:
        if c.kind == "support":
            x, y = c.points[0][:2]
            hangers.setdefault((round(x), round(y)), set()).add(c.pathway)
    shared = sorted(k for k, ways in hangers.items() if len(ways) > 1)

    def tag(e: Edge) -> tuple[str, ...]:
        out: set[str] = set()
        if e.kind == "run":
            out.add("tray:" + e.key.removeprefix("pathway:").split(":s")[0])
            (ax, ay, _), (bx, by, _) = e.points[0], e.points[-1]
            for hx, hy in shared:
                if _gap((hx, hy), (ax, ay), (bx, by)) <= SNAP_MM:
                    out.add(f"hanger:{hx},{hy}")
        elif e.kind == "riser" or e.key.endswith((":bottom", ":top", ":offset")):
            base = e.key.removeprefix("fitting:").removeprefix("riser:")
            for end in (":bottom", ":top", ":offset", ":riser"):
                base = base.removesuffix(end)
            out.add("riser:" + base)
        elif e.kind == "fitting":
            out.add(e.key)
        pts = [p[:2] for p in e.points] or []
        if pts:
            rooms = [room(p) for p in pts]
            mid = pts[len(pts) // 2]
            here = room(mid)
            if here:
                out.add("room:" + here)
            if e.kind != "drop":
                for r1, r2 in itertools.pairwise(rooms):
                    if r1 != r2:
                        out.add("wall:" + "|".join(sorted((r1 or "outside", r2 or "outside"))))
        return tuple(sorted(out))

    return tag


def told_apart(layout: Layout) -> Layout:
    """``layout``, or a copy whose pathways that share a name are named ``name#2`` and so on,
    so their runs and fittings stay apart in the graph."""
    seen: dict[str, int] = {}
    names = []
    for w in layout.pathways:
        seen[w.name] = seen.get(w.name, 0) + 1
        names.append(w.name if seen[w.name] == 1 else f"{w.name}#{seen[w.name]}")
    if names == [w.name for w in layout.pathways]:
        return layout
    out = copy.copy(layout)
    out.pathways = [
        dataclasses.replace(w, name=n) for w, n in zip(layout.pathways, names, strict=True)
    ]
    return out


def display_names(layout: Layout) -> dict[str, str]:
    """The name each pathway of ``layout`` goes by in its graph (``build``), mapped to the
    name it was given.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("F", rect(0, 0, 9000, 9000)))
    >>> lay.pathways += [Pathway("Tray", ((0, 0), (9000, 0)), 300, 2700),
    ...                  Pathway("Tray", ((0, 900), (9000, 900)), 300, 2700)]
    >>> display_names(lay)
    {'Tray': 'Tray', 'Tray#2': 'Tray'}
    """
    told = told_apart(layout)
    return {a.name: w.name for a, w in zip(told.pathways, layout.pathways, strict=True)}


def _members(layout: Layout, system: str | None) -> set[str] | None:
    """The names ``system``'s member pathways go by in the graph, or None for no system."""
    if system is None:
        return None
    from ..pathways.systems import get

    given = set(get(layout, system).pathway_names)
    return {told for told, name in display_names(layout).items() if name in given}


def _hook_runs(layout: Layout, b: _Builder, members: set[str] | None) -> None:
    """Add the runs of the J-hooks on a guide line, one for each leg. At a corner the bundle
    sweeps from the last hook before it to the first one after, round ``_HOOK_SWEEP_MM`` or what
    the legs leave room for."""
    on = {n for line in layout.guide_lines for n in line.pathways}
    for w in {w.name: w for w in reversed(layout.pathways)}.values():
        if (w.name not in on or w.service == "power" or carrier_of(w)[0] != "jhook"
                or (members is not None and w.name not in members)):  # fmt: skip
            continue
        pts = [w.points[0], *(q for p, q in itertools.pairwise(w.points)
                              if math.dist(p, q) > SNAP_MM)]  # fmt: skip
        legs = [(p, _unit((q[0] - p[0], q[1] - p[1], 0.0)), math.dist(p, q))
                for p, q in itertools.pairwise(pts)]  # fmt: skip
        key, z = f"pathway:{w.name}", w.elevation_mm
        begins = [b.node((*pts[0], z), f"{key}:1/a", "joint", w.name)]
        ends = []
        for k, ((_, u, m), (corner, v, n)) in enumerate(itertools.pairwise(legs), 1):
            turn = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))
            back = min(_HOOK_SWEEP_MM * math.tan(turn / 2), m / 2 - SNAP_MM, n / 2 - SNAP_MM)
            p = (corner[0] - u[0] * back, corner[1] - u[1] * back, z)
            q = (corner[0] + v[0] * back, corner[1] + v[1] * back, z)
            ends.append(b.node(p, f"{key}:{k}/b", "joint", w.name))
            begins.append(b.node(q, f"{key}:{k + 1}/a", "joint", w.name))
            if turn < math.radians(1):
                b.edge(ends[-1], begins[-1], "run", f"{key}:{k}", 2 * back, pathway=w.name)
                continue
            r = back / math.tan(turn / 2)
            curve = [tuple((1 - t) ** 2 * i + 2 * (1 - t) * t * j + t * t * o
                           for i, j, o in zip(p, (*corner, z), q, strict=True))
                     for t in (s / 8 for s in range(9))]  # fmt: skip
            b.edge(ends[-1], begins[-1], "fitting", f"fitting:{w.name}:sweep{k}", r * turn,
                   pathway=w.name, turn_deg=round(math.degrees(turn)), radius_mm=math.floor(r),
                   plane="plan", points=curve)  # fmt: skip
        ends.append(b.node((*pts[-1], z), f"{key}:{len(legs)}/b", "joint", w.name))
        for k, (one, two) in enumerate(zip(begins, ends, strict=True), 1):
            b.edge(one, two, "run", f"{key}:{k}",
                   math.dist(b.nodes[one].at, b.nodes[two].at), pathway=w.name)  # fmt: skip


def _handoffs(layout: Layout, b: _Builder, members: set[str] | None) -> None:
    """Add an edge for each place a guide line hands cables from one pathway to the next."""
    heights = {w.name: w.elevation_mm for w in reversed(layout.pathways)}
    for line in layout.guide_lines:
        for h in handoffs(layout, line):
            if members is not None and not {h.a, h.b} <= members:
                continue
            one, two = b.find((*h.start, heights[h.a])), b.find((*h.end, heights[h.b]))
            if one is None or two is None:
                continue  # an end cut back by a fitting, or a pathway that carries no telecom
            p, q = b.nodes[one].at, b.nodes[two].at
            points = _crossing(p, q, h)
            b.edge(one, two, "handoff", f"handoff:{line.name}:{h.a}>{h.b}",
                   sum(math.dist(u, v) for u, v in itertools.pairwise(points)),
                   points=points)  # fmt: skip


def _crossing(p: Point3i, q: Point3i, h: Handoff) -> list[tuple[float, ...]]:
    """The way across a handoff: out of the one opening and into the other going the way each
    pathway goes, and eased from one to the other between."""
    pull = max(math.dist(p, q), 3.0 * SNAP_MM)
    out, into = (*h.way_in, 0.0), (*h.way_out, 0.0)
    points: list[tuple[float, ...]] = [p]
    for k in range(1, 8):
        t = k / 8
        points.append(tuple(
            (2 * t**3 - 3 * t**2 + 1) * a + (t**3 - 2 * t**2 + t) * pull * u
            + (3 * t**2 - 2 * t**3) * c + (t**3 - t**2) * pull * v
            for a, c, u, v in zip(p, q, out, into, strict=True)))  # fmt: skip
    return [*points, q]


def _drops(
    layout: Layout, b: _Builder, parts: list[Component], members: set[str] | None = None
) -> None:
    """Add each rack's node and its drop edges from the pathways over (or under) it, each over
    its waterfall where it has one, one for each way a cable can come along the pathway."""
    falls: dict[tuple[str, str], list[Component]] = {}  # one over each vertical manager
    for c in parts:
        if c.kind == "waterfall":
            falls.setdefault((c.mount, c.pathway), []).append(c)
    boxed = {(c.mount, c.pathway) for c in parts if c.kind == "box-connector"}
    fitted = frozenset(n for e in b.edges.values() if e.kind == "fitting" for n in (e.a, e.b))
    fall_radius = fitting_radius("waterfall")[0] or 0.0
    found = sorted(((rack_key(layout, layout.racks[d.rack]), d) for d in drops(layout)),
                   key=lambda kd: (kd[0], kd[1].pathway))  # fmt: skip
    one: list[Component | None] = [None]
    for key, d, fall in [(k, at, c) for k, at in found
                         for c in falls.get((k, layout.pathways[at.index].name), one)]:  # fmt: skip
        w = layout.pathways[d.index]
        if members is not None and w.name not in members:
            continue
        p = layout.racks[d.rack]
        x0, y0, x1, y1 = p.box_mm
        top = frame(p.rack.rack_type).height_mm
        way, box = w.name, p.box_mm
        if fall is not None and (of := fall.key.removeprefix(
                f"waterfall:{key.removeprefix('rack:')}:{w.name}")):  # fmt: skip
            way += of  # the manager it is over, which may stand outside the rack
            ex, ey = fall.points[0][:2]
            box = min(x0, ex), min(y0, ey), max(x1, ex), max(y1, ey)
        point = d.point if fall is None else _across_from(fall, w, d.point)
        here = _run_node(b, w.name, point, f"{key}@{way}")
        heres = [here] if here is not None else _nearest_each_way(b, w, point)
        if not heres:
            continue
        rack = key  # at its top; its own node, never joined to one it happens to touch
        if rack not in b.nodes:  # (a tray resting on a cabinet is level with its top)
            b.nodes[rack] = Node(rack, "rack", _i(((x0 + x1) / 2, (y0 + y1) / 2, top)))
        if fall is None and here is None:  # under a fitting: over the rack's waterfall there
            fall = next((c[0] for (m, _), c in sorted(falls.items()) if m == key), None)
        if (
            key,
            w.name,
        ) in boxed:  # the tray ends at the rack's side, and its cables go straight in
            x, y, z = b.nodes[heres[0]].at
            ends = (w.points[0], w.points[1]), (w.points[-1], w.points[-2])
            end, before = min(ends, key=lambda e: math.dist(e[0], (x, y)))
            ux, uy = _unit((end[0] - before[0], end[1] - before[1], 0.0))[:2]
            inside = (x + ux * _INSIDE_MM, y + uy * _INSIDE_MM, z)
            b.edge(heres[0], rack, "drop", key, _INSIDE_MM, pathway=w.name,
                   points=[(x, y, z), inside])  # fmt: skip
            continue
        for here in heres:
            for heading, run in _headings(b, here, w.name, fitted):
                _approach(b, here, rack, key, w.name, heading, run, d.vertical_mm,
                          w.kind == "overhead", fall,
                          _radius(fall, fall_radius), box,
                          hooks=carrier_of(w)[0] == "jhook", way=way)  # fmt: skip


_INSIDE_MM = 50.0  # how far past a box connector a cable is counted as in the rack


def _across_from(fall: Component, w, point: tuple[float, float]) -> tuple[float, float]:
    """The point of ``w``'s run across from its waterfall: ``point``, where the rack is, unless
    the waterfall is beside a tray that ``w`` passes over there."""
    at = fall.points[0][:2]
    a, c = min(itertools.pairwise(w.points), key=lambda s: _gap(point, *s))
    n2 = math.dist(a, c) ** 2
    if not n2:
        return point
    t = ((at[0] - point[0]) * (c[0] - a[0]) + (at[1] - point[1]) * (c[1] - a[1])) / n2
    if abs(t) * math.sqrt(n2) <= SNAP_MM:
        return point
    return point[0] + t * (c[0] - a[0]), point[1] + t * (c[1] - a[1])


def _radius(fall: Component | None, usual_mm: float) -> float:
    """The radius cables fall over: a fiber raceway's exit has its own."""
    from ..pathways.components import accessories

    own = next((accessories()[a].get("radius_in") for a in fall.fitted), None) if fall else None
    return usual_mm if own is None else in_to_mm(own)


def _nearest_each_way(b: _Builder, w, point) -> list[str]:
    """Where a rack under a fitting (or past a pathway's end) meets ``w``: the nearest node of
    the pathway on each side of ``point`` along it, so a cable can leave the rack either way,
    not only away from the fitting."""
    segs = list(itertools.pairwise(w.points))
    if not segs:
        return []
    a, c = min(segs, key=lambda s: _gap(point, s[0], s[1]))
    n = math.dist(a, c)
    axis = ((c[0] - a[0]) / n, (c[1] - a[1]) / n) if n else (0.0, 0.0)
    best: dict[int, tuple[float, str]] = {}
    for node in b.nodes.values():
        if node.pathway != w.name or node.kind == "rack":
            continue
        dx, dy = node.at[0] - point[0], node.at[1] - point[1]
        side = (dx * axis[0] + dy * axis[1] > 0) - (dx * axis[0] + dy * axis[1] < 0)
        got = (math.hypot(dx, dy), node.id)
        if side not in best or got < best[side]:
            best[side] = got
    if not best:
        return []
    nearest = min(best.values())[0]
    # the other side only when it is about as near: the far mouth of the fitting over the rack
    return [nid for d, nid in sorted(best.values()) if d <= 2 * nearest + 1]


def _gap(p, a, c) -> float:
    """The distance from plan point ``p`` to the segment from ``a`` to ``c``."""
    ax, ay, cx, cy = a[0], a[1], c[0], c[1]
    n2 = (cx - ax) ** 2 + (cy - ay) ** 2
    along = (p[0] - ax) * (cx - ax) + (p[1] - ay) * (cy - ay)
    t = 0.0 if n2 == 0 else max(0.0, min(1.0, along / n2))
    return math.dist(p, (ax + t * (cx - ax), ay + t * (cy - ay)))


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


_STRAIGHT_REACH_MM = 1000.0  # how far _headings follows a straight run on through joints


def _headings(
    b: _Builder, here: str, pathway: str, fitted: frozenset = frozenset()
) -> list[tuple[tuple[float, float], float]]:
    """The plan ways a cable can come along ``pathway``'s runs into node ``here``, as unit
    vectors, each with the length of straight run it comes along, in order: on through the
    joints between straight sections (nodes of kind ``joint`` that no fitting in ``fitted``
    and no drop starts at), up to ``_STRAIGHT_REACH_MM``, so a joint a few mm from a rack
    doesn't cut its sweep short."""
    runs = b.runs.get(pathway, {}).values()
    out: dict[tuple[float, float], float] = {}
    for e in runs:
        if here not in (e.a, e.b):
            continue
        at = b.nodes[here].at
        near, far_id = here, e.other(here)
        far = b.nodes[far_id].at
        n = math.dist(far[:2], at[:2])
        if n <= 0:
            continue
        way = (round((at[0] - far[0]) / n, 6), round((at[1] - far[1]) / n, 6))
        while (n < _STRAIGHT_REACH_MM and b.nodes[far_id].kind == "joint" and far_id not in fitted
               and far_id not in b.dropped):  # fmt: skip
            on = [e2 for e2 in runs if far_id in (e2.a, e2.b) and near not in (e2.a, e2.b)]
            nxt = None
            for e2 in on:
                q = b.nodes[e2.other(far_id)].at
                m = math.dist(q[:2], far[:2])
                if m > 0 and (round((far[0] - q[0]) / m, 6), round((far[1] - q[1]) / m, 6)) == way:
                    nxt = (e2.other(far_id), m)
            if nxt is None:
                break
            near, far_id, n = far_id, nxt[0], n + nxt[1]
            far = b.nodes[far_id].at
        out[way] = max(out.get(way, 0.0), n)
    return sorted(out.items())


def _bearing(v) -> str:
    deg = round(math.degrees(math.atan2(v[1], v[0]))) % 360
    return _BEARINGS.get(deg, f"{deg}deg")


def _approach(b: _Builder, here: str, rack: str, key: str, pathway: str,
              heading: tuple[float, float], run: float, vertical: float, overhead: bool,
              fall: Component | None, radius: float,
              box: tuple[float, float, float, float] = (-math.inf, -math.inf, math.inf,
                                                        math.inf),
              hooks: bool = False, way: str = "") -> None:  # fmt: skip
    """The way a cable coming along the pathway (``heading``) leaves it at node ``here`` for
    ``rack``: it sweeps off the run as it goes, never round a square corner.

    Over a waterfall it sweeps across the tray in plan, round the largest radius the room
    allows (the waterfall edge's distance from the run, or the length of ``run`` it comes along
    when that is shorter, then straight on to the edge), onto the waterfall and down over its
    curve: two bends, joined at a ``lip`` node of its own. Coming straight on to a
    waterfall at the pathway's end it only bends over the curve. With no waterfall it bends
    over the tray's square side (radius 0), which no cable may take. From J-hooks
    (``hooks``) it sweeps down in free air (radius None), and from under a raised floor up, drawn
    round the room between the pathway and the floor."""
    hx, hy = heading
    name = f"{key}@{way or pathway}/{_bearing(heading)}"
    x, y, z = b.nodes[here].at
    if not overhead or hooks:  # up from under the floor, or down from a hook, in free air
        r = min(_HOOK_SWEEP_MM if overhead else max(-z, 0.0), vertical, run)
        up = -1 if overhead else 1
        start = _run_node(b, pathway, (x - hx * r, y - hy * r), name) if r else None
        if start is None:
            start, r = here, 0.0
        sx, sy, sz = b.nodes[start].at
        arc = [(sx + hx * r * math.sin(t), sy + hy * r * math.sin(t),
                sz + up * (r - r * math.cos(t)))
               for t in _quarter()]  # fmt: skip
        end = (sx + hx * r, sy + hy * r, sz + up * vertical)
        b.edge(start, rack, "drop", key, r * math.pi / 2 + vertical - r, pathway=pathway,
               turn_deg=90, radius_mm=None, plane="vertical", points=[*arc, end],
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
        ahead = 0.0  # how far it goes straight on from ``here`` before it sweeps
        if found is None and r > 0 and along - r > 0:
            # no run there: the sweep starts further into the fitting ``here`` is a mouth of
            found, ahead = here, along - r
        if found is not None and r > 0:
            start = found
            nx, ny, sz = b.nodes[start].at
            px, py = nx + hx * ahead, ny + hy * ahead
            lead = _sweep(px, py, sz, heading, (ux, uy), r)
            # where it has to end: on the waterfall's line, or it leaves a kink at the lip that
            # no cable can turn. ``start`` is in whole mm, and may be a joint up to SNAP_MM away,
            # so a sweep set out from it can end a whole mm to the side (#951)
            qx, qy = ex - ux * (side - r), ey - uy * (side - r)
            if _i(lead[-1]) != _i((qx, qy, sz)):
                cx, cy = qx - (hx + ux) * r, qy - (hy + uy) * r
                lead = [*_sweep(cx, cy, sz, heading, (ux, uy), r)[:-1], (qx, qy, sz)]
                ahead = (cx - nx) * hx + (cy - ny) * hy
                if ahead <= 0:  # it begins behind ``start``: from there on, never back to it
                    ahead = 0.0
                    lead.pop(0)
            if _i(lead[0]) != b.nodes[start].at:
                lead.insert(0, b.nodes[start].at)
            sweep = r
        lip = f"{name}/lip"
        b.nodes[lip] = Node(lip, "drop", _i((ex, ey, z)), pathway)  # its own: never joined
        straight = math.dist(lead[-1][:2], (ex, ey))
        b.edge(start, lip, "drop", key, ahead + sweep * math.pi / 2 + straight, pathway=pathway,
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


def _sweep(
    x: float,
    y: float,
    z: float,
    heading: tuple[float, float],
    toward: tuple[float, float],
    radius_mm: float,
) -> list[tuple[float, float, float]]:
    """A level quarter sweep from (``x``, ``y``), along ``heading`` and round ``toward``."""
    (hx, hy), (ux, uy), r = heading, toward, radius_mm
    return [(x + hx * r * math.sin(t) + ux * r * (1 - math.cos(t)),
             y + hy * r * math.sin(t) + uy * r * (1 - math.cos(t)), z)
            for t in _quarter()]  # fmt: skip


def _quarter():
    """The angles of a quarter turn, every 15 degrees, for drawing."""
    return (math.radians(k * 15) for k in range(7))


__all__ = [
    "ALGORITHM_VERSION",
    "Edge",
    "Graph",
    "Node",
    "RoutingError",
    "DATA_FILES",
    "RISK_KINDS",
    "build",
    "data_stamp",
    "digest",
    "display_names",
    "inputs",
    "told_apart",
]
