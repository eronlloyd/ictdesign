"""Planning graphs: a plan and its test fit as graphs, and the analyses that run on them.

Drawings show whether an option fits; graphs show whether it works: what is left when a
module fails, whether each space really has two independent paths, how the spaces connect.
Every graph here is plain data, a ``Graph`` of nodes and edges with attributes, so it needs
no dependency and exports as JSON, to NetworkX (``to_networkx``) or, with TopologicPy installed
(it is not a dependency; see #115), to Topologic cells (``topologic_cells`` and ``to_topologic``).

* ``space_graph(fit)``: the building, its rooms, their rows and racks by containment, and the
  rooms that share a wall by adjacency;
* ``power_graph(plan)``: utility and switchgear, then each path's transfer switch and
  generator, its UPS modules and distribution board, to each space with racks;
* ``cooling_graph(plan)``: heat rejection, the CDUs and the air handling, to each space;
* ``network_graph(plan)``: the entrance rooms, the MDA and each hall, with fibers;
* ``ups_graph(ups)``: one UPS's paths, from ``power.ups``: each module's rectifier and
  inverter, the battery, and the static and maintenance bypasses, from its input to its
  output;
* ``dc_graph(plant, feeds)``: a −48 V plant, from ``power.dc``: the rectifiers and battery on
  the bus, the BDFB, and each fused feed to its loads.

Analyses:

* ``single_points_of_failure(g, sources, sinks)``: the nodes whose loss cuts a sink off from
  every source;
* ``disjoint_paths(g, source, sink)``: how many paths share no node between them;
* ``failure(plan, failed)``: the UPS and distribution capacity left for each space when the
  named power nodes fail, and whether it still carries the load; ``n_minus_1(plan)`` fails
  each power node in turn. Results are ``spaces.capacity.Problem``\\s where load is lost;
* ``ups_failure`` and ``ups_n_minus_1``, ``dc_failure`` and ``dc_n_minus_1``: the same for one
  UPS and one DC plant. A load still carried on a bypass or on the battery alone is carried,
  with a warning that says so.

>>> from ictdesign.planning import Requirement, compose
>>> f3 = compose(Requirement("B200", system="dgx-b200", sus=4, availability="F3"))
>>> g = power_graph(f3)
>>> single_points_of_failure(g, ["utility"], ["space:DH-1"])
['swgr', 'transformer', 'utility']
>>> disjoint_paths(g, "swgr", "space:DH-1")
2
>>> [(r.failed, r.carried) for r in n_minus_1(f3) if not r.carried][:2]
[(('ats:A',), False), (('dist:A',), False)]
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .._compat import keywords
from ..errors import UnknownNameError
from ..power.circuits import CircuitResult
from ..power.dc import Plant as DcPlant
from ..power.fmp import LinkResult
from ..power.fmp import Transmitter as FmpTransmitter
from ..power.ups import Ups
from ..power.ups import mode as ups_mode
from ..precision import at_least
from ..serialize import SerializationError
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from ..spaces.capacity import CapacityPlan, CapacityReport, Problem, number, report
from .fit import Fit
from .reference import _kw

__all__ = ["Graph", "space_graph", "power_graph", "cooling_graph", "network_graph",
           "ups_graph", "dc_graph", "fmp_graph", "single_points_of_failure", "disjoint_paths",
           "Failure",
           "failure", "n_minus_1", "ups_failure", "ups_n_minus_1", "dc_failure",
           "dc_n_minus_1",
           "to_networkx", "topologic_cells", "to_topologic"]  # fmt: skip


@dataclass
class Graph:
    """Nodes by id, each a dict of attributes (``kind`` at least), and directed edges
    ``(a, b, attributes)``; ``directed`` False treats each edge both ways."""

    name: str
    nodes: dict[str, dict] = field(default_factory=dict)
    edges: list[tuple[str, str, dict]] = field(default_factory=list)
    directed: bool = True

    def add(self, node: str, kind: str, **attrs: Any) -> str:
        self.nodes[node] = {"kind": kind, **attrs}
        return node

    def link(self, a: str, b: str, **attrs: Any) -> None:
        self.edges.append((a, b, attrs))

    def succ(self, node: str, without: frozenset = frozenset()) -> list[str]:
        out = [b for a, b, _ in self.edges if a == node and b not in without]
        if not self.directed:
            out += [a for a, b, _ in self.edges if b == node and a not in without]
        return out

    @keywords("without")
    def reaches(
        self, sources: Iterable[str], sink: str, *, without: frozenset = frozenset()
    ) -> bool:
        """Some source reaches ``sink`` without passing the nodes in ``without``."""
        seen = {s for s in sources if s not in without}
        todo = deque(seen)
        while todo:
            n = todo.popleft()
            if n == sink:
                return True
            for m in self.succ(n, without):
                if m not in seen:
                    seen.add(m)
                    todo.append(m)
        return False

    def to_dict(self) -> dict:
        """The graph as JSON-ready data under a ``format`` and ``schema`` header
        (``ictdesign.serialize``): its name, whether it is directed, its nodes with their
        ids and its edges with their ``source`` and ``target``."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Graph:
        """A graph from ``to_dict`` data. Raises ``SerializationError``, a ``ValueError``
        naming the node or edge that is wrong."""
        return _from_dict(data, cls)

    def to_json(self) -> str:
        """``to_dict()`` as JSON text."""
        return json.dumps(self.to_dict(), indent=1, ensure_ascii=False)

    # The graph's own layout of its data, which serialize uses in place of the fields.
    def _to_data(self) -> dict:
        return {"name": self.name, "directed": self.directed,
                "nodes": [{"id": k, **_plain(v)} for k, v in self.nodes.items()],
                "edges": [{"source": a, "target": b, **_plain(e)}
                          for a, b, e in self.edges]}  # fmt: skip

    @classmethod
    def _from_data(cls, data: dict, path: str) -> Graph:
        if not isinstance(data, dict):
            raise SerializationError(path, "expected an object (Graph).")
        unknown = set(data) - {"name", "directed", "nodes", "edges"}
        if unknown:
            raise SerializationError(path, f"unknown field(s) {', '.join(sorted(unknown))} "
                                           "for a Graph.")  # fmt: skip
        if not isinstance(data.get("name"), str):
            raise SerializationError("name", "missing or not text; a Graph needs it.")
        directed = data.get("directed", True)
        if not isinstance(directed, bool):
            raise SerializationError("directed", "expected true or false.")
        g = cls(data["name"], directed=directed)
        for i, node in enumerate(data.get("nodes", [])):
            where = f"nodes[{i}]"
            if not isinstance(node, dict) or not isinstance(node.get("id"), str):
                raise SerializationError(where, "a node is an object with a text id.")
            if not isinstance(node.get("kind"), str):
                raise SerializationError(f"{where}.kind", "missing; every node has a kind.")
            if node["id"] in g.nodes:
                raise SerializationError(f"{where}.id", f"“{node['id']}” is used twice.")
            g.nodes[node["id"]] = {k: v for k, v in node.items() if k != "id"}
        for i, edge in enumerate(data.get("edges", [])):
            where = f"edges[{i}]"
            if not isinstance(edge, dict):
                raise SerializationError(where, "an edge is an object.")
            for end in ("source", "target"):
                if edge.get(end) not in g.nodes:
                    raise SerializationError(
                        f"{where}.{end}", f"{edge.get(end)!r} is not a node of the graph."
                    )
            g.edges.append(
                (
                    edge["source"],
                    edge["target"],
                    {k: v for k, v in edge.items() if k not in ("source", "target")},
                )
            )
        return g

    @classmethod
    def _json_schema(cls) -> dict:
        text = {"type": "string"}
        return {"type": "object", "required": ["name"], "additionalProperties": False,
                "properties": {
                    "name": text, "directed": {"type": "boolean"},
                    "nodes": {"type": "array", "items": {
                        "type": "object", "required": ["id", "kind"],
                        "properties": {"id": text, "kind": text}}},
                    "edges": {"type": "array", "items": {
                        "type": "object", "required": ["source", "target"],
                        "properties": {"source": text, "target": text}}}}}  # fmt: skip


def _plain(attrs: dict) -> dict:
    """Attributes as JSON values: tuples as lists, nested all the way down."""
    return json.loads(json.dumps(attrs))


def _box(outline) -> tuple[float, float, float, float]:
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    return min(xs), min(ys), max(xs), max(ys)


def _touch(a, b, tol: float = 1.0) -> bool:
    """Two boxes share a stretch of wall."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    over_x = min(ax1, bx1) - max(ax0, bx0)
    over_y = min(ay1, by1) - max(ay0, by0)
    return (abs(over_x) <= tol and over_y > tol) or (abs(over_y) <= tol and over_x > tol)


def space_graph(fit: Fit) -> Graph:
    """The test fit's spaces: building ⊃ rooms ⊃ rows ⊃ racks (edges ``contains``), and the
    rooms that share a wall (edges ``adjacent``, both ways). Undirected.

    Parameters
    ----------
    fit
        The test fit.

    Returns
    -------
    Graph
        The space graph.
    """
    g = Graph(f"{fit.plan.name}: spaces", directed=False)
    root = g.add("building", "building", area_m2=fit.floor_m2)
    boxes = {}
    for name, sp in fit.rooms.items():
        node = g.add(f"room:{name}", sp.kind, area_m2=sp.area_m2)
        g.link(root, node, relation="contains")
        boxes[node] = _box(sp.outline)
    for p in fit.layout.racks:
        if p.space is None or p.group is None:  # a test fit gives every rack both
            continue
        room = f"room:{p.space.name}"
        row = f"row:{p.group.slug}"
        if row not in g.nodes:
            g.add(row, "row", name=p.group.name)
            g.link(room, row, relation="contains")
        g.add(f"rack:{p.facility_id}", "rack", phase=p.tags[0] if p.tags else "")
        g.link(row, f"rack:{p.facility_id}", relation="contains")
    rooms = list(boxes)
    for i, a in enumerate(rooms):
        for b in rooms[i + 1 :]:
            if _touch(boxes[a], boxes[b]):
                g.link(a, b, relation="adjacent")
    return g


def _paths(plan: CapacityPlan) -> list[str]:
    found = sorted({s.name.rsplit("-", 1)[1] for s in plan.spaces
                    if s.kind == "electrical-room" and "-" in s.name})  # fmt: skip
    return found or ["A"]


def power_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's power distribution: utility → transformer → switchgear → for each path an
    ATS (with a generator on its alternate) → each UPS module (``capacity_kw``) → the path's
    distribution board → each space with racks (``load_kw``, ``provided_kw``). The UPS
    modules of ``report`` are spread over the paths.

    Parameters
    ----------
    plan
        The capacity plan.
    r
        The plan's report; worked out by default.

    Returns
    -------
    Graph
        The power graph.
    """
    r = r or report(plan)
    b = plan.basis
    g = Graph(f"{plan.name}: power")
    g.add("utility", "utility", capacity_kw=number(b.utility_kw) if b.utility_kw else None)
    g.add("transformer", "transformer")
    g.add("swgr", "switchgear")
    g.link("utility", "transformer")
    g.link("transformer", "swgr")
    paths = _paths(plan)
    modules = r.ups_modules or 0
    module_kw = number(b.ups_module_kw) if b.ups_module_kw else 0.0
    loads = {s.name: s for s in r.spaces}
    for i, side in enumerate(paths):
        ats = g.add(f"ats:{side}", "transfer-switch", path=side)
        gen = g.add(f"gen:{side}", "generator", path=side)
        dist = g.add(f"dist:{side}", "distribution", path=side)
        g.link("swgr", ats)
        g.link(gen, ats)
        here = modules // len(paths) + (i < modules % len(paths))
        if here:
            for m in range(1, here + 1):
                ups = g.add(f"ups:{side}{m}", "ups-module", path=side, capacity_kw=module_kw)
                g.link(ats, ups)
                g.link(ups, dist)
        else:  # no UPS: the ATS feeds the board
            g.link(ats, dist)
    for s in plan.spaces:
        if not s.rows:
            continue
        node = g.add(f"space:{s.name}", s.kind, load_kw=loads[s.name].it_kw,
                     provided_kw=number(s.power_kw) if s.power_kw else None)  # fmt: skip
        for side in paths:
            g.link(f"dist:{side}", node)
    return g


def cooling_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's cooling: heat rejection → each CDU (``capacity_kw``) → the spaces with heat
    to liquid, and heat rejection → air handling → the spaces with heat to air.

    Parameters
    ----------
    plan
        The capacity plan.
    r
        The plan's report; worked out by default.

    Returns
    -------
    Graph
        The cooling graph.
    """
    r = r or report(plan)
    b = plan.basis
    g = Graph(f"{plan.name}: cooling")
    g.add("rejection", "heat-rejection", load_kw=r.it_kw)
    loads = {s.name: s for s in r.spaces}
    cdus = []
    for i in range(1, (r.cdu_modules or 0) + 1):
        cdus.append(g.add(f"cdu:{i}", "cdu", capacity_kw=number(b.cdu_module_kw)))
        g.link("rejection", cdus[-1])
    if r.air_kw:
        g.add("air", "air-handling", load_kw=r.air_kw)
        g.link("rejection", "air")
    for s in plan.spaces:
        if not s.rows:
            continue
        ld = loads[s.name]
        node = g.add(f"space:{s.name}", s.kind, liquid_kw=ld.liquid_kw, air_kw=ld.air_kw)
        if ld.liquid_kw:
            for c in cdus:
                g.link(c, node)
        if ld.air_kw:
            g.link("air", node)
    return g


def network_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's cabling hierarchy: each entrance room → each MDA → each computer room,
    the edge to a computer room carrying its ``fibers``.

    Parameters
    ----------
    plan
        The capacity plan.
    r
        The plan's report; worked out by default.

    Returns
    -------
    Graph
        The cabling graph.
    """
    r = r or report(plan)
    g = Graph(f"{plan.name}: network")
    loads = {s.name: s for s in r.spaces}
    ers = [g.add(f"space:{s.name}", s.kind) for s in plan.spaces if s.kind == "entrance-room"]
    mdas = [g.add(f"space:{s.name}", s.kind, racks=loads[s.name].racks if s.name in loads else 0)
            for s in plan.spaces if s.kind == "mda"]  # fmt: skip
    for e in ers:
        for m in mdas:
            g.link(e, m)
    for s in plan.spaces:
        if s.kind == "computer-room" and s.rows:
            node = g.add(f"space:{s.name}", s.kind, racks=loads[s.name].racks)
            for m in mdas:
                g.link(m, node, fibers=loads[s.name].fibers)
    return g


def ups_graph(u: Ups, maintenance_bypass: bool = True) -> Graph:
    """One UPS's power paths, from its ``input`` to its ``output``. A double-conversion or eco
    UPS feeds each module's inverter (``capacity_kw``) from its rectifier and from the
    battery; a standby or line-interactive one passes the input to the output on its ``line``
    path and runs its inverters from the battery alone. A mode with a static bypass adds it,
    and ``maintenance_bypass`` the wrap-around breaker. Edges into the output that are not
    conditioned carry ``conditioned=False``.

    Parameters
    ----------
    u
        The UPS.
    maintenance_bypass
        Whether to add the maintenance bypass.

    Returns
    -------
    Graph
        The UPS's power paths.

    Examples
    --------
    >>> from ictdesign.power.ups import Ups
    >>> u = Ups("UPS-1", module_kw=50, module_kva=50, modules=2, redundancy="N+1")
    >>> g = ups_graph(u)
    >>> sorted(a["kind"] for a in g.nodes.values())  # doctest: +NORMALIZE_WHITESPACE
    ['inverter', 'inverter', 'load-bus', 'maintenance-bypass', 'rectifier', 'rectifier',
     'static-bypass', 'utility']
    >>> single_points_of_failure(g, ["input"], ["output"])
    ['input']
    """
    g = Graph(f"{u.name}: UPS paths")
    g.add("input", "utility")
    g.add("output", "load-bus")
    if u.battery is not None:
        g.add("battery", "battery", strings=u.battery.strings)
    double = u.mode in ("double-conversion", "eco")
    if not double:
        g.add("line", "line-path")
        g.link("input", "line")
        g.link("line", "output", conditioned=False)
    for m in range(1, u.modules + 1):
        inv = g.add(f"inverter:{m}", "inverter", capacity_kw=u.module_kw)
        if double:
            rect = g.add(f"rectifier:{m}", "rectifier")
            g.link("input", rect)
            g.link(rect, inv)
        if u.battery is not None:
            g.link("battery", inv)
        g.link(inv, "output", conditioned=True)
    if ups_mode(u.mode).static_bypass:
        g.add("static-bypass", "static-bypass")
        g.link("input", "static-bypass")
        g.link("static-bypass", "output", conditioned=False)
    if maintenance_bypass:
        g.add("maintenance-bypass", "maintenance-bypass")
        g.link("input", "maintenance-bypass")
        g.link("maintenance-bypass", "output", conditioned=False)
    return g


def dc_graph(plant: DcPlant, feeds: list[CircuitResult]) -> Graph:
    """A −48 V plant's power paths: its ``ac`` input to each rectifier (``capacity_a``), the
    rectifiers and the ``battery`` to the ``bus``, the bus to the ``bdfb``, and each fused
    feed (``feed:<name>``, its ``load_a``) to its loads (``load:<name>``).

    Parameters
    ----------
    plant
        The DC plant.
    feeds
        Its feeds' results.

    Returns
    -------
    Graph
        The plant's power paths.

    Examples
    --------
    >>> from ictdesign.power.conductors import conductor
    >>> from ictdesign.power.dc import Load, Plant, feed
    >>> p = Plant("PL-1", rectifiers=4, rectifier_a=50)
    >>> f = feed(p, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)])
    >>> g = dc_graph(p, [f])
    >>> single_points_of_failure(g, ["ac", "battery"], ["load:OLT-1"])
    ['bdfb', 'bus', 'feed:F-12']
    """
    g = Graph(f"{plant.name}: DC paths")
    g.add("ac", "utility")
    g.add("battery", "battery", cells=plant.cells)
    g.add("bus", "dc-bus")
    g.add("bdfb", "bdfb")
    for i in range(1, plant.rectifiers + 1):
        rect = g.add(f"rectifier:{i}", "rectifier", capacity_a=plant.rectifier_a)
        g.link("ac", rect)
        g.link(rect, "bus")
    g.link("battery", "bus")
    g.link("bus", "bdfb")
    for r in feeds:
        f = g.add(f"feed:{r.circuit.feed.name}", "fuse", amperage_a=r.circuit.feed.amperage_a,
                  load_a=r.current_a)  # fmt: skip
        g.link("bdfb", f)
        for ld in r.circuit.loads:
            g.link(f, g.add(f"load:{ld.name}", "load", draw_w=ld.draw_w))
    return g


@keywords("name")
def fmp_graph(transmitter: FmpTransmitter, links: list[LinkResult], *, name: str = "") -> Graph:
    """A fault managed power (Class 4) system's paths: the ``ac`` input to the
    ``transmitter``, each of a link's channels (``pair:<link>:<n>``, its ``capacity_w``) to
    its receiver (``rx:<link>``), and the receiver to its load (``load:<link>``, its
    ``draw_w``). A receiver fed over two pairs still has a path with one out, but keeps its
    load only if the pairs left deliver what it draws.

    Parameters
    ----------
    transmitter
        The transmitter.
    links
        Its links' results.
    name
        The graph's name.

    Returns
    -------
    Graph
        The system's paths.

    Examples
    --------
    >>> from ictdesign.power.conductors import conductor
    >>> from ictdesign.power.fmp import link, receiver, transmitter
    >>> tx = transmitter("voltserver-pcx500e-ac")
    >>> r = link("IDF-3", tx, receiver("voltserver-rx54-2k"), "CL4P", conductor("16 AWG Cu"),
    ...          300, load_w=1500, channels=2, space="plenum", rated_a=3.0)
    >>> g = fmp_graph(tx, [r])
    >>> single_points_of_failure(g, ["ac"], ["load:IDF-3"])
    ['ac', 'rx:IDF-3', 'transmitter']
    >>> g.nodes["pair:IDF-3:1"]["capacity_w"], g.nodes["load:IDF-3"]["draw_w"]
    (936.9, 1500)
    """
    g = Graph(f"{name or transmitter.model}: Class 4 paths")
    g.add("ac", "utility")
    g.add("transmitter", "fmp-transmitter", capacity_w=transmitter.redundant_kw * 1000)
    g.link("ac", "transmitter")
    for r in links:
        rx = g.add(f"rx:{r.name}", "fmp-receiver", capacity_w=r.receiver.output_w)
        for n in range(1, r.channels + 1):
            each_w = round(r.max_w / r.channels, 2)
            pair = g.add(f"pair:{r.name}:{n}", "fmp-pair", capacity_w=each_w, length_m=r.length_m)
            g.link("transmitter", pair)
            g.link(pair, rx)
        g.link(rx, g.add(f"load:{r.name}", "load", draw_w=r.load_w))
    return g


def single_points_of_failure(g: Graph, sources: list[str], sinks: list[str]) -> list[str]:
    """The nodes (sources and sinks included, sinks themselves excepted) whose loss alone cuts
    some sink off from every source, sorted.

    Parameters
    ----------
    g
        The graph.
    sources
        The source nodes.
    sinks
        The sink nodes.

    Returns
    -------
    list[str]
        The nodes, sorted.
    """
    out = []
    for n in g.nodes:
        if n in sinks:
            continue
        gone = frozenset([n])
        if any(not g.reaches(sources, sink, without=gone) for sink in sinks):
            out.append(n)
    return sorted(out)


def disjoint_paths(g: Graph, source: str, sink: str) -> int:
    """The most paths from ``source`` to ``sink`` that share no node but those two: each
    node split in two joined by a unit capacity, then augmenting paths found breadth first.

    Parameters
    ----------
    g
        The graph.
    source
        The source node.
    sink
        The sink node.

    Returns
    -------
    int
        How many node-disjoint paths.
    """
    cap: dict[tuple[str, str], int] = {}

    def add(a, b, c):
        cap[(a, b)] = cap.get((a, b), 0) + c
        cap.setdefault((b, a), 0)

    big = len(g.nodes) + 1
    for n in g.nodes:
        add(f"{n}/in", f"{n}/out", big if n in (source, sink) else 1)
    for a, b, _ in g.edges:
        add(f"{a}/out", f"{b}/in", big)
        if not g.directed:
            add(f"{b}/out", f"{a}/in", big)
    nbrs: dict[str, list[str]] = {}
    for a, b in cap:
        nbrs.setdefault(a, []).append(b)
    s, t, flow = f"{source}/out", f"{sink}/in", 0
    while True:
        prev: dict[str, str | None] = {s: None}
        todo = deque([s])
        while todo and t not in prev:
            u = todo.popleft()
            for v in nbrs.get(u, []):
                if v not in prev and cap[(u, v)] > 0:
                    prev[v] = u
                    todo.append(v)
        if t not in prev:
            return flow
        v = t
        while (before := prev[v]) is not None:
            u = before
            cap[(u, v)] -= 1
            cap[(v, u)] += 1
            v = u
        flow += 1


@dataclass(frozen=True, slots=True)
class Failure:
    """What a set of failed power nodes leaves: the UPS capacity still connected
    (``available_kw``; with no UPS, the provided power still connected), the IT load, whether
    it is ``carried``, the spaces cut off, and the problems."""

    failed: tuple[str, ...]
    available_kw: float
    load_kw: float
    carried: bool
    lost: tuple[str, ...]
    problems: tuple[Problem, ...]


@keywords("g", "r")
def failure(plan: CapacityPlan, failed: Iterable[str], *, g: Graph | None = None,
            r: CapacityReport | None = None) -> Failure:  # fmt: skip
    """The plan's power with the ``failed`` nodes of ``power_graph`` out of service. The UPS
    modules still fed from the utility or a generator, and still feeding a distribution
    board, must carry the IT load of every space with racks; a space with no path left is
    lost.

    Parameters
    ----------
    plan
        The capacity plan.
    failed
        The nodes out of service.
    g
        The plan's power graph; built by default.
    r
        The plan's report; worked out by default.

    Returns
    -------
    Failure
        What is lost and what still carries the load.

    Raises
    ------
    UnknownNameError
        A failed node is not in the graph.
    """
    r = r or report(plan)
    g = g or power_graph(plan, r)
    gone = frozenset(failed)
    unknown = gone - set(g.nodes)
    if unknown:
        raise UnknownNameError(f"No power node {', '.join(sorted(unknown))}; use one of "
                       f"{', '.join(g.nodes)}.")  # fmt: skip
    sources = ["utility"] + [n for n, a in g.nodes.items() if a["kind"] == "generator"]
    spaces = [n for n, a in g.nodes.items() if n.startswith("space:")]
    lost = tuple(n.split(":", 1)[1] for n in spaces if not g.reaches(sources, n, without=gone))
    load = sum(g.nodes[n]["load_kw"] for n in spaces)
    ups = [n for n, a in g.nodes.items() if a["kind"] == "ups-module"]
    if ups:
        live = [n for n in ups if n not in gone and g.reaches(sources, n, without=gone)
                and any(g.reaches([n], s, without=gone) for s in spaces)]  # fmt: skip
        available = sum(g.nodes[n]["capacity_kw"] for n in live)
    else:
        available = sum(g.nodes[n]["provided_kw"] or 0.0 for n in spaces
                        if n.split(":", 1)[1] not in lost)  # fmt: skip
    problems = [Problem("failure", f"{', '.join(sorted(gone))} out: {s} has no power path.",
                        (f"spaces.{s}",)) for s in lost]  # fmt: skip
    if not at_least(available, load):
        problems.append(Problem("failure", f"{', '.join(sorted(gone))} out: {_kw(available)} "
                                f"of UPS left for {_kw(load)} of IT load.",
                                ("basis.ups_module_kw", "basis.power_redundancy")))  # fmt: skip
    return Failure(tuple(sorted(gone)), available, load, not problems, lost, tuple(problems))


def n_minus_1(plan: CapacityPlan, kinds: Iterable[str] = ("utility", "transformer",
              "switchgear", "transfer-switch", "generator", "ups-module", "distribution")
              ) -> list[Failure]:  # fmt: skip
    """``failure`` for each power node of ``kinds`` failed alone, in the graph's order. The
    utility fails with its generators running, as a utility outage does.

    Parameters
    ----------
    plan
        The capacity plan.
    kinds
        The kinds of node to fail.

    Returns
    -------
    list[Failure]
        One failure per node.
    """
    r = report(plan)
    g = power_graph(plan, r)
    return [failure(plan, [n], g=g, r=r) for n, a in g.nodes.items() if a["kind"] in set(kinds)]


def _gone(g: Graph, failed: Iterable[str]) -> frozenset:
    gone = frozenset(failed)
    unknown = gone - set(g.nodes)
    if unknown:
        raise UnknownNameError(f"No node {', '.join(sorted(unknown))}; use one of "
                       f"{', '.join(g.nodes)}.")  # fmt: skip
    return gone


@keywords("g")
def ups_failure(u: Ups, failed: Iterable[str], load_w: float, *, g: Graph | None = None) -> Failure:
    """``u`` carrying ``load_w`` with the ``failed`` nodes of ``ups_graph`` out of service. The
    inverters still fed (from the input or the battery) and still feeding the output must
    carry the load; if they can't, a bypass still connected carries it unconditioned, with a
    warning; with neither, the output is lost. On the battery alone the load is carried for
    the battery's runtime only, with a warning.

    Parameters
    ----------
    u
        The UPS.
    failed
        The nodes out of service.
    load_w
        The load.
    g
        The UPS's graph; built by default.

    Returns
    -------
    Failure
        What is lost and what still carries the load.

    Raises
    ------
    UnknownNameError
        A failed node is not in the graph.

    Examples
    --------
    >>> from ictdesign.power.ups import Ups
    >>> u = Ups("UPS-1", module_kw=50, module_kva=50, modules=3, redundancy="N+1")
    >>> ups_failure(u, ["inverter:1"], 90_000).carried
    True
    >>> f = ups_failure(u, ["inverter:1", "inverter:2"], 90_000)
    >>> f.carried, f.available_kw, f.problems[0].warning
    (True, 50, True)
    >>> import textwrap
    >>> print(textwrap.fill(f.problems[0].message, 80))
    inverter:1, inverter:2 out: 50 kW of inverters left for 90 kW; UPS-1 is on
    static bypass, unprotected.
    """
    g = g or ups_graph(u)
    gone = _gone(g, failed)
    out = ", ".join(sorted(gone))
    load_kw = load_w / 1000
    failed_t = tuple(sorted(gone))
    if "output" in gone:
        return Failure(
            failed_t,
            0.0,
            load_kw,
            False,
            ("output",),
            (Problem("failure", f"{out} out: {u.name}'s output is lost.", ("ups",)),),
        )
    sources = [n for n in ("input", "battery") if n in g.nodes]
    inverters = [n for n, a in g.nodes.items() if a["kind"] == "inverter"]
    live = [n for n in inverters if n not in gone and g.reaches(sources, n, without=gone)]
    available = sum(g.nodes[n]["capacity_kw"] for n in live)
    without_inverters = gone | set(inverters)
    if "line" in g.nodes and "line" not in gone and g.reaches(["input"], "line", without=gone):
        return Failure(failed_t, available, load_kw, True, (), ())  # on its line path
    if live and at_least(available, load_kw):
        if not any(g.reaches(["input"], n, without=gone) for n in live):
            return Failure(failed_t, available, load_kw, True, (), (
                Problem("failure", f"{out} out: {u.name} is on battery, for its runtime "
                        "only.", ("ups.battery",), "warning"),))  # fmt: skip
        return Failure(failed_t, available, load_kw, True, (), ())
    short = f"{out} out: {available:g} kW of inverters left for {load_kw:g} kW"
    for bypass, name in (("static-bypass", "static bypass"),
                         ("maintenance-bypass", "maintenance bypass")):  # fmt: skip
        if (
            bypass in g.nodes
            and bypass not in gone
            and g.reaches(["input"], bypass, without=without_inverters)
        ):
            return Failure(failed_t, available, load_kw, True, (), (
                Problem("failure", f"{short}; {u.name} is on {name}, unprotected.",
                        ("ups.modules", "ups.redundancy"), "warning"),))  # fmt: skip
    return Failure(failed_t, available, load_kw, False, ("output",), (
        Problem("failure", f"{short}, and no bypass is fed: the output is lost.",
                ("ups.modules", "ups.redundancy")),))  # fmt: skip


def ups_n_minus_1(u: Ups, load_w: float) -> list[Failure]:
    """``ups_failure`` for each node of ``ups_graph`` but the output failed alone.

    Parameters
    ----------
    u
        The UPS.
    load_w
        The load.

    Returns
    -------
    list[Failure]
        One failure per node.
    """
    g = ups_graph(u)
    return [ups_failure(u, [n], load_w, g=g) for n in g.nodes if n != "output"]


@keywords("g")
def dc_failure(plant: DcPlant, feeds: list[CircuitResult], failed: Iterable[str],
               *, g: Graph | None = None) -> Failure:  # fmt: skip
    """The plant with the ``failed`` nodes of ``dc_graph`` out of service. Every load must
    still reach the AC input or the battery; the rectifiers still fed must carry the feeds'
    current, or the battery carries it for its runtime only, with a warning. Power is in kW at
    the plant's lowest voltage.

    Parameters
    ----------
    plant
        The DC plant.
    feeds
        Its feeds' results.
    failed
        The nodes out of service.
    g
        The plant's graph; built by default.

    Returns
    -------
    Failure
        What is lost and what still carries the load.

    Examples
    --------
    >>> from ictdesign.power.conductors import conductor
    >>> from ictdesign.power.dc import Load, Plant, feed
    >>> p = Plant("PL-1", rectifiers=3, rectifier_a=50)
    >>> f = feed(p, "F-12", 100, conductor("1/0 AWG Cu"), 10, [Load("OLT-1", 3000)])
    >>> dc_failure(p, [f], ["rectifier:1"]).carried
    True
    >>> r = dc_failure(p, [f], ["rectifier:1", "rectifier:2"])
    >>> r.carried, r.available_kw, r.load_kw
    (True, 2.1, 3.0)
    >>> import textwrap
    >>> print(textwrap.fill(r.problems[0].message, 80))
    rectifier:1, rectifier:2 out: 50 A of rectifiers left for 71.43 A; PL-1 is on
    battery, for its runtime only.
    """
    g = g or dc_graph(plant, feeds)
    gone = _gone(g, failed)
    out = ", ".join(sorted(gone))
    sources = ["ac", "battery"]
    loads = [n for n, a in g.nodes.items() if a["kind"] == "load"]
    lost = tuple(n.split(":", 1)[1] for n in loads if not g.reaches(sources, n, without=gone))
    load_a = sum(a["load_a"] for n, a in g.nodes.items() if a["kind"] == "fuse"
                 and n not in gone and g.reaches(sources, n, without=gone))  # fmt: skip
    rects = [n for n, a in g.nodes.items() if a["kind"] == "rectifier"]
    live = [n for n in rects if n not in gone and g.reaches(["ac"], "bus", without=gone)
            and g.reaches(["ac"], n, without=gone)]  # fmt: skip
    available_a = sum(g.nodes[n]["capacity_a"] for n in live)
    kw = plant.min_v / 1000
    problems = [Problem("failure", f"{out} out: {name} has no power path.", (f"loads.{name}",))
                for name in lost]  # fmt: skip
    if not at_least(available_a, load_a):
        short = f"{out} out: {available_a:g} A of rectifiers left for {round(load_a, 2):g} A"
        if g.reaches(["battery"], "bus", without=gone):
            problems.append(Problem("failure", f"{short}; {plant.name} is on battery, for its "
                                    "runtime only.", ("plant.rectifiers",), "warning"))  # fmt: skip
        else:
            problems.append(Problem("failure", f"{short}, and no battery.",
                                    ("plant.rectifiers",)))  # fmt: skip
    carried = not any(not p.warning for p in problems)
    return Failure(tuple(sorted(gone)), round(available_a * kw, 2), round(load_a * kw, 2),
                   carried, lost, tuple(problems))  # fmt: skip


def dc_n_minus_1(plant: DcPlant, feeds: list[CircuitResult]) -> list[Failure]:
    """``dc_failure`` for each node of ``dc_graph`` but the loads failed alone.

    Parameters
    ----------
    plant
        The DC plant.
    feeds
        Its feeds' results.

    Returns
    -------
    list[Failure]
        One failure per node.
    """
    g = dc_graph(plant, feeds)
    return [dc_failure(plant, feeds, [n], g=g) for n, a in g.nodes.items() if a["kind"] != "load"]


def to_networkx(g: Graph) -> Any:
    """The graph as a NetworkX ``DiGraph`` (or ``Graph`` when undirected); needs networkx.

    Parameters
    ----------
    g
        The graph.

    Returns
    -------
    object
        A NetworkX ``DiGraph`` or ``Graph``.
    """
    import networkx as nx

    out = nx.DiGraph(name=g.name) if g.directed else nx.Graph(name=g.name)
    for n, a in g.nodes.items():
        out.add_node(n, **a)
    for u, v, e in g.edges:
        out.add_edge(u, v, **e)
    return out


def topologic_cells(fit: Fit) -> list[dict]:
    """Each room and rack of the test fit as a box for a Topologic cell, in meters: its
    ``origin`` (the lower corner), ``width`` (x), ``length`` (y) and ``height`` (z), and the
    ``dictionary`` it carries (name, kind, and for a rack its row and phase). The boxes are
    those around the layout's solids (``spaces.solids``), in the 3D frame: y north, z up.

    Parameters
    ----------
    fit
        The test fit.

    Returns
    -------
    list[dict]
        One box per room and rack.
    """
    from ..spaces.keys import space_key
    from ..spaces.solids import solids

    every = solids(fit.layout)
    by_key = {s.key: s for s in every}

    def cell(solid, dictionary: dict) -> dict:
        (x0, y0, z0), (x1, y1, z1) = solid.bounds
        return {"origin": (x0 / 1000, y0 / 1000, z0 / 1000), "width": (x1 - x0) / 1000,
                "length": (y1 - y0) / 1000, "height": (z1 - z0) / 1000,
                "dictionary": dictionary}  # fmt: skip

    out = []
    for name, sp in fit.rooms.items():
        out.append(cell(by_key[space_key(sp)], {"name": name, "kind": sp.kind}))
    racks = [s for s in every if s.kind == "rack"]
    for p, solid in zip(fit.layout.racks, racks, strict=True):
        out.append(cell(solid, {"name": p.facility_id, "kind": "rack",
                                "row": p.group.name if p.group else "",
                                "phase": p.tags[0] if p.tags else ""}))  # fmt: skip
    return out


def to_topologic(fit: Fit) -> Any:
    """The test fit as a Topologic ``Cluster`` of cells, each with its dictionary (needs
    TopologicPy and its OpenCASCADE backend, installed separately; see #115).

    Parameters
    ----------
    fit
        The test fit.

    Returns
    -------
    object
        A Topologic ``Cluster``.
    """
    from topologicpy.Cell import Cell
    from topologicpy.Cluster import Cluster
    from topologicpy.Dictionary import Dictionary
    from topologicpy.Topology import Topology
    from topologicpy.Vertex import Vertex

    cells = []
    for c in topologic_cells(fit):
        cell = Cell.Prism(
            origin=Vertex.ByCoordinates(*c["origin"]),
            width=c["width"],
            length=c["length"],
            height=c["height"],
            placement="lowerleft",
        )
        d = Dictionary.ByKeysValues(list(c["dictionary"]), list(c["dictionary"].values()))
        cells.append(Topology.SetDictionary(cell, d))
    return Cluster.ByTopologies(cells)
