"""The cheapest route between two racks on a routing graph, chosen by a total order so the
same graph and request always give the same route.

A route's ``Cost`` is a tuple compared in order: rule violations, then the weighted cost,
the length, mated pairs, penetrations and hops, all whole numbers. Where two routes cost the
same in every part, the one whose sequence of node ids sorts first wins, so ties cannot
happen. Dijkstra's search on these labels is exact: every part is never negative and a hop
always adds one, so a cheaper label stays cheaper however it is extended.

A cable never turns back inside a fitting (in through one arm and out through it again), and
never passes through a rack on its way: racks are only where routes start and end. Nor does
it double back where two edges meet: it leaves every node within 90 degrees of the way it came
in, so it cannot come off a drop's sweep and go back the way the sweep came from.

**Bends.** Every turn a route takes carries the inside radius it bends round, and a turn
tighter than the cable allows is not taken: ``bend_radius_mm``, or the least bend radius of
the ``cable`` (``pathways.routing.bend_radius``, from ``data/bend_radius.toml``). Whatever the
cable, no route takes a square turn (radius 0): over a tray's side with no waterfall, or
through a square junction such as cable runway's without a radius kit. Where no route keeps
the radius, the error names the turns that are too tight.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Protocol

from ..precision import EPS, fmt
from . import core
from .graph import ALGORITHM_VERSION, Edge, Graph, RoutingError, digest

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from .bends import BendPoint
    from .rules import Finding

NEAR_MM = 300.0  # how far beside a cable a point on the plan may be to mean a place on it: a tray


@dataclass(frozen=True, slots=True, order=True)
class Cost:
    """What a route costs, compared part by part in this order."""

    violations: int = 0
    cost_mm: int = 0
    length_mm: int = 0
    mated_pairs: int = 0
    penetrations: int = 0
    hops: int = 0

    def __add__(self, other: Cost) -> Cost:
        return Cost(self.violations + other.violations, self.cost_mm + other.cost_mm,
                    self.length_mm + other.length_mm, self.mated_pairs + other.mated_pairs,
                    self.penetrations + other.penetrations, self.hops + other.hops)  # fmt: skip


# Between two edges a cable goes straight on: every turn is inside an edge (a fitting's sweep,
# a drop's bends). Ways are about 1000 long, so their dot product is 10**6 times the cosine of
# the angle between them; 30 degrees at most.
STRAIGHT = round(1_000_000 * math.cos(math.radians(30)))
# The kinds of node a route may start and end at: a rack on a floor, or an outside plant
# structure, pole, building or site space on a site (``routing.site``), where a cable may also
# turn any way (it is racked or coiled there, not swept round a fitting).
ENDS = ("rack", "structure")


def edge_cost(e: Edge) -> Cost:
    """The cost of one edge: its length, and one hop."""
    return Cost(cost_mm=e.length_mm, length_mm=e.length_mm, hops=1)


@dataclass(frozen=True, slots=True)
class Route:
    """A route from rack ``a`` to rack ``b``: its ``nodes`` and ``edges`` in order, its
    ``cost``, the ``slack_mm`` left at each end, and the ``stamp`` of the graph and request
    it came from."""

    a: str
    b: str
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]
    cost: Cost
    slack_mm: int
    stamp: str
    bend_radius_mm: float = 0.0  # the least radius it was routed to keep; 0: no square turns
    findings: tuple = ()  # what its rules found on it (routing.rules.Finding), when it had any

    @property
    def tightest_mm(self) -> int | None:
        """The tightest inside radius it bends round, or None when it takes no measured turn."""
        radii = [e.radius_mm for e in self.edges if e.turn_deg and e.radius_mm is not None]
        return min(radii) if radii else None

    @property
    def length_mm(self) -> int:
        """The cable's length: along the route, plus the slack at both ends."""
        return self.cost.length_mm + 2 * self.slack_mm

    @property
    def rise_mm(self) -> int:
        """How far the route climbs and drops in all."""
        return sum(e.rise_mm for e in self.edges)

    @property
    def keys(self) -> tuple[str, ...]:
        """The keys of the components it passes through, in order, each once."""
        return tuple(dict.fromkeys(e.key for e in self.edges))

    @property
    def turns(self) -> tuple[tuple[str, int, int | None], ...]:
        """Each turn it takes: (fitting key, degrees, inside radius)."""
        return tuple((e.key, e.turn_deg, e.radius_mm) for e in self.edges if e.turn_deg)

    def bends(self, start: tuple[float, float] | None = None,
              end: tuple[float, float] | None = None, *,
              cable: CableLine | None = None,
              bend_radius_mm: float | None = None) -> tuple[BendPoint, ...]:  # fmt: skip
        """Every bend the cable takes, in order from ``a``: round each fitting, up or down, and off
        the tray into each rack (``routing.bends``). A step in level too short for two bends of
        its own, which the cable rolls over, has none.

        >>> from ictdesign.routing.catalog import fixture
        >>> from ictdesign.routing.graph import build
        >>> f = fixture("G4")
        >>> r = shortest(build(f.layout), f.a, f.b, bend_radius_mm=30)
        >>> [(b.name, b.turn_deg, b.plane) for b in r.bends()]
        [('B1', 90, 'vertical'), ('B2', 90, 'plan'), ('B3', 90, 'plan'), ('B4', 90, 'plan'), \
('B5', 90, 'vertical')]
        >>> r.total_bend_deg()
        450

        Parameters
        ----------
        start
            A point on the plan (x, y) the cable passes, to start from; its first end when None.
        end
            One to stop at; its other end when None.
        cable
            A cable to judge the bends for, in place of the one the route was found for.
        bend_radius_mm
            The least radius to judge them against, in place of the cable's.

        Returns
        -------
        tuple[BendPoint, ...]
            The bends.

        Raises
        ------
        RoutingError
            The cable doesn't pass a point given.
        """
        from .bends import bends

        found = bends(self, cable=cable, bend_radius_mm=bend_radius_mm)
        if start is None and end is None:
            return found
        ends = [None if p is None else self._along_mm(p) for p in (start, end)]
        lo, hi = ends[0] or 0.0, math.inf if ends[1] is None else ends[1]
        lo, hi = min(lo, hi), max(lo, hi)
        return tuple(b for b in found if lo < b.distance_mm <= hi)

    def total_bend_deg(self, start: tuple[float, float] | None = None,
                       end: tuple[float, float] | None = None) -> int:  # fmt: skip
        """What the cable's bends add up to, in degrees: rack to rack, or between two points it
        passes.

        Parameters
        ----------
        start
            As for ``bends``.
        end
            As for ``bends``.

        Returns
        -------
        int
            The total.
        """
        return sum(b.turn_deg for b in self.bends(start, end))

    def reversed(self) -> Route:
        """The same way from ``b`` to ``a``. It keeps the ``stamp`` of the request it came from.

        Returns
        -------
        Route
            The route.
        """
        return dataclasses.replace(self, a=self.b, b=self.a, nodes=self.nodes[::-1],
                                   edges=self.edges[::-1])  # fmt: skip

    def _along_mm(self, at: tuple[float, float]) -> float:
        """How far along the cable a point on the plan is."""
        best, walked = (math.inf, 0.0), 0.0
        for here, e in zip(self.nodes, self.edges, strict=False):
            pts = e.points if e.a == here else e.points[::-1]
            traced = sum(math.dist(p, q) for p, q in pairwise(pts))
            done = 0.0
            for p, q in pairwise(pts):
                flat, size = math.dist(p[:2], q[:2]), math.dist(p, q)
                dot = (at[0] - p[0]) * (q[0] - p[0]) + (at[1] - p[1]) * (q[1] - p[1])
                t = min(1.0, max(0.0, dot / flat**2)) if flat > EPS else 0.0
                off = math.dist(at, (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
                if off < best[0] - EPS:
                    best = (off, walked + (done + size * t) / traced * e.length_mm)
                done += size
            walked += e.length_mm
        if best[0] > NEAR_MM:
            raise RoutingError(f"The cable from {self.a} to {self.b} doesn't pass "
                               f"({fmt(at[0], 'mm')}, {fmt(at[1], 'mm')}).")  # fmt: skip
        return best[1]

    def points(self) -> tuple[tuple[int, int, int], ...]:
        """The route traced from ``a`` to ``b`` as (x, y, z) points, for drawing."""
        out: list[tuple[int, int, int]] = []
        for here, e in zip(self.nodes, self.edges, strict=False):
            pts = e.points if e.a == here else e.points[::-1]
            for p in pts:
                if not out or out[-1] != p:
                    out.append(p)
        return tuple(out)


def _bends(e: Edge, need: float) -> bool:
    """Whether a cable that needs ``need`` mm of inside radius may take edge ``e``."""
    if not e.turn_deg or e.radius_mm is None:
        return True
    return e.radius_mm > 0 and e.radius_mm >= need


class Judge(Protocol):
    """What the search asks of its rules: ``routing.rules.Rules`` answers it, and so does
    anything that adds to them, such as the room left in each run when many cables are placed."""

    @property
    def rows(self) -> Any: ...
    @property
    def barriers(self) -> Any: ...
    @property
    def plenums(self) -> Any: ...
    @property
    def cable_listing(self) -> str: ...
    def judge(self, e: Edge) -> tuple[Finding, ...]: ...
    def allows(self, e: Edge) -> bool: ...
    def extra(self, e: Edge) -> Cost: ...
    def check(self, route: Route) -> list[Finding]: ...


def shortest(
    graph: Graph,
    a: str,
    b: str,
    *,
    slack_mm: int = 0,
    cable: CableLine | None = None,
    bend_radius_mm: float | None = None,
    rules: Judge | None = None,
    avoid: frozenset[str] = frozenset(),
    max_length_mm: int | None = None,
) -> Route:
    """The cheapest route from rack ``a`` to rack ``b`` (their keys, ``rack:A01``).

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    a
        The key of the rack it starts from.
    b
        The key of the rack it ends at.
    slack_mm
        The slack left at each end, added to the length.
    cable
        The cable (a ``cabling.cables.CableLine``), whose least bend radius every turn must
        keep.
    bend_radius_mm
        The least inside radius every turn must keep, in place of the cable's.
    rules
        The rules it keeps (``routing.rules.Rules``): hard rules take edges out, soft rules add
        to their cost, and the route's ``findings`` hold what every rule found on it.
    avoid
        Keys of components the route may not use (for alternatives).
    max_length_mm
        The longest the cable may be, slack included: a link's or a part's limit, kept inside
        the search (labels carry their length, and a label is dropped once another at the
        same state costs no more and is no longer), so the route found is the cheapest one
        within it, not the cheapest one and then a check.

    Returns
    -------
    Route
        The route.

    Raises
    ------
    RoutingError
        A rack is not in the graph, or no route joins them, or none keeps the bend radius, or
        none is within ``max_length_mm``.
    """
    need = bend_radius_mm
    if need is None and cable is not None:
        from ..pathways.routing import bend_radius

        need = bend_radius(cable)[0]
    need = need or 0.0
    found = _search(graph, a, b, need, rules, avoid)
    if found is None:
        loose = _search(graph, a, b, -1.0, None, avoid)
        if loose is None:
            raise RoutingError(f"No pathway route joins {a} and {b}.")
        why = [f"{e.key} ({e.radius_mm} mm)" for e in loose[2] if not _bends(e, need)]
        if why:
            keep = f"a bend radius of {need:g} mm" if need else "its cables from square turns"
            raise RoutingError(f"No route from {a} to {b} keeps {keep}; the shortest turns too "
                               f"tightly at {', '.join(why)}.")  # fmt: skip
        assert rules is not None  # without rules, the loose search fails too
        ruled = [f.message for e in loose[2] for f in rules.judge(e) if f.action == "pruned"]
        raise RoutingError(f"No route from {a} to {b} keeps its rules: "
                           f"{' '.join(dict.fromkeys(ruled))}")  # fmt: skip
    cost, path, taken = found
    if max_length_mm is not None and cost.length_mm + 2 * slack_mm > max_length_mm:
        found = _limited(graph, a, b, need, rules, avoid, max_length_mm - 2 * slack_mm)
        if found is None:
            raise RoutingError(f"No route from {a} to {b} is {max_length_mm / 1000:g} m or "
                               "shorter; the cheapest route is "
                               f"{(cost.length_mm + 2 * slack_mm) / 1000:.2f} m long.")  # fmt: skip
        cost, path, taken = found
    return _route(graph, a, b, path, taken, cost, slack_mm, need, rules, avoid, max_length_mm)


def _route(graph: Graph, a: str, b: str, path: tuple[str, ...], taken: tuple[Edge, ...],
           cost: Cost, slack_mm: int, need: float, rules=None, avoid=frozenset(),
           max_length_mm: int | None = None, solver: dict | None = None) -> Route:  # fmt: skip
    """The ``Route`` along ``path`` and ``taken``: its stamp (with the ``solver`` that chose it,
    when one did) and, with ``rules``, what they found on it."""
    request = {"a": a, "b": b, "slack_mm": slack_mm, "bend_radius_mm": need,
               "avoid": sorted(avoid), "rules": _rules_data(rules)}  # fmt: skip
    if max_length_mm is not None:
        request["max_length_mm"] = max_length_mm
    stamped = {"version": ALGORITHM_VERSION, "graph": graph.stamp, "request": request}
    if solver is not None:
        stamped["solver"] = solver
    route = Route(a, b, path, taken, cost, slack_mm, digest(stamped), need)
    if rules is not None:
        soft = [f for e in taken for f in rules.judge(e) if f.action in ("penalty", "penetration")]
        route = dataclasses.replace(route, findings=(*soft, *rules.check(route)))
    return route


def _rules_data(rules) -> object:
    """What the stamp records of ``rules``: its rows, barriers, plenums and listing."""
    if rules is None:
        return None
    return {
        "rows": rules.rows,
        "barriers": [repr(b) for b in rules.barriers],
        "plenums": [repr(p) for p in rules.plenums],
        "listing": rules.cable_listing,
    }


def _way(p, rest) -> tuple[int, int, int]:
    """The way from point ``p`` to the first of ``rest`` that differs from it, scaled to a
    whole-number vector of length about 1000 (0 when there is none)."""
    for q in rest:
        d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
        n = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
        if n > 0:
            return round(1000 * d[0] / n), round(1000 * d[1] / n), round(1000 * d[2] / n)
    return 0, 0, 0


def _ways(cache: dict, e: Edge, here: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """The way a cable leaves ``here`` along edge ``e``, and the way it is going as it arrives
    at the other end, each as ``_way`` gives it; worked out once per edge and end."""
    k = (id(e), e.a == here)
    if k not in cache:
        pts = e.points if e.a == here else e.points[::-1]
        back = _way(pts[-1], pts[-2::-1])  # from where it arrives back along the edge
        cache[k] = (_way(pts[0], pts[1:]), (-back[0], -back[1], -back[2]))
    return cache[k]


def start(a: str) -> tuple[str, str, tuple[int, int, int]]:
    """The search state a route from rack ``a`` starts in: (node, the fitting the cable is
    inside, the way it came in)."""
    return (a, "", (0, 0, 0))


def moves(
    graph: Graph,
    state: tuple,
    a: str,
    b: str,
    need_mm: float,
    rules: Judge | None = None,
    avoid: frozenset[str] = frozenset(),
) -> Iterator[tuple[Edge, tuple[Any, ...]]]:
    """Each edge a cable in search ``state`` may take on its way from rack ``a`` to rack
    ``b``, with the state it leaves the cable in, in the graph's edge order: never back inside
    a fitting, never through a rack, never round a corner nothing sweeps it round (a cable
    turns any way at an outside plant ``structure`` node, but never straight back), no turn
    tighter than ``need_mm`` mm (any, when ``need_mm`` is negative), no edge ``rules`` take out or
    whose key is in ``avoid``. ``routing.exact`` builds its model from the same moves."""
    here, inside, came = state
    if here == b or (here != a and graph.nodes[here].kind == "rack"):
        return
    ways = graph._ways  # the search's own cache, kept with the graph it describes
    for e in graph.edges_at(here):
        if e.kind == "fitting" and e.key == inside:
            continue  # no turning back inside a fitting
        if need_mm >= 0 and not _bends(e, need_mm):
            continue
        if e.key in avoid or (rules is not None and not rules.allows(e)):
            continue
        nxt = e.other(here)
        if graph.nodes[nxt].kind == "rack" and nxt != b:
            continue
        leave, arrive = _ways(ways, e, here)
        if came != (0, 0, 0):
            dot = came[0] * leave[0] + came[1] * leave[1] + came[2] * leave[2]
            if dot < (-STRAIGHT if graph.nodes[here].kind == "structure" else STRAIGHT):
                continue  # a corner nothing sweeps it round, or (anywhere) doubling back
        yield e, (nxt, e.key if e.kind == "fitting" else "", arrive)


def _expander(graph: Graph, a: str, b: str, need: float, rules=None, avoid=frozenset()):
    """The search's step: from a state and its label (cost, node ids from ``a``), each state
    it may reach next, its label and the edges taken, chains of forced moves followed to
    their end. A state: (node, the fitting the cable is inside, the way it came in)."""
    for r in (a, b):
        if r not in graph.nodes or graph.nodes[r].kind not in ENDS:
            raise RoutingError(f"{r} has no pathway over or under it.")
    through = _chain_nodes(graph)

    def price(e: Edge) -> Cost:
        return edge_cost(e) if rules is None else edge_cost(e) + rules.extra(e)

    def expand(state, label):
        cost, path = label
        for e, state2 in moves(graph, state, a, b, need, rules, avoid):
            cost2, path2, taken = cost + price(e), (*path, state2[0]), (e,)
            # along a chain (a node with two edges, neither rack nor goal) the way on is
            # forced: follow it to its end, so its inner states never enter the heap
            seen = {state2}
            while state2[0] in through and state2[0] != b:
                on = next(moves(graph, state2, a, b, need, rules, avoid), None)
                if on is None or on[1] in seen:
                    break  # a dead end, or a loop of tray with no way off it
                seen.add(on[1])
                e2, state2 = on
                cost2, path2, taken = cost2 + price(e2), (*path2, state2[0]), (*taken, e2)
            yield state2, (cost2, path2), taken

    return expand


# What a route must do on its way: from the step it is at (0 to start with) and the next edge,
# the step that edge leaves it at, or None where it may not take the edge. It must end at
# ``DONE``. ``routing.slack`` sends a cable past a slack store before its first riser with one.
Gate = Callable[[int, Edge], int | None]
DONE = 2


def _gated(expand, gate: Gate):
    """``expand`` with ``gate``'s step kept as the last part of each state."""

    def gated(state, label):
        for state2, label2, taken in expand(state[:-1], label):
            step: int | None = state[-1]
            for e in taken:
                step = gate(step, e)
                if step is None:
                    break
            else:
                yield (*state2, step), label2, taken

    return gated


def _search(graph: Graph, a: str, b: str, need: float, rules=None, avoid=frozenset(),
            gate: Gate | None = None):  # fmt: skip
    """Dijkstra on labels from rack ``a`` to rack ``b``, taking only the turns a cable needing
    ``need`` mm of radius may take (any, when ``need`` is negative), and doing what ``gate``
    asks on the way."""
    expand = _expander(graph, a, b, need, rules, avoid)
    first: tuple = start(a)
    if gate is not None:
        expand, first = _gated(expand, gate), (*first, 0)
    found = core.search([(first, (Cost(), (a,)))], expand,
                        goal=lambda s: s[0] == b and (gate is None or s[-1] == DONE),
                        key=_key, bound=_bound(graph, b))  # fmt: skip
    if found.state is None:
        return None
    cost, path = found.labels[found.state]
    return cost, path, tuple(e for _, chain in found.steps() for e in chain)


def _limited(graph: Graph, a: str, b: str, need: float, rules, avoid, limit_mm: int,
             gate: Gate | None = None):  # fmt: skip
    """The cheapest route from ``a`` to ``b`` whose length is at most ``limit_mm``, or None
    (#605, R10): a resource-constrained search. Labels carry their length; a state keeps
    every label no other there beats, and since labels leave the heap in the search's order,
    a label is dropped when one already settled at its state is no longer. A label is dropped
    too when even the straight line from it to ``b`` (times the graph's ``_slope``) would take
    it past the limit. The first label to reach ``b`` is the answer: nothing cheaper fits."""
    import heapq

    expand = _expander(graph, a, b, need, rules, avoid)
    bound = _bound(graph, b)
    if "slope" not in graph._ways:
        graph._ways["slope"] = _slope(graph)
    k = graph._ways["slope"]
    goal = graph.nodes[b].at
    rest: dict[str, int] = {}

    def left(node: str) -> int:
        if node not in rest:
            rest[node] = math.floor(k * math.dist(graph.nodes[node].at, goal))
        return rest[node]

    first: tuple = start(a)
    if gate is not None:
        expand, first = _gated(expand, gate), (*first, 0)
    heap = [(_key(first, bound(first, (Cost(), (a,)))), 0, first, Cost(), (a,), ())]
    seq = 0
    shortest_at: dict = {}  # the shortest label settled at each state
    settled = tried = 0
    try:
        while heap:
            _, _, state, cost, path, taken = heapq.heappop(heap)
            if shortest_at.get(state, limit_mm + 1) <= cost.length_mm:
                continue  # one settled here costs no more and is no longer
            shortest_at[state] = cost.length_mm
            settled += 1
            if state[0] == b and (gate is None or state[-1] == DONE):
                return cost, path, taken
            for state2, (cost2, path2), more in expand(state, (cost, path)):
                tried += 1
                if cost2.length_mm + left(state2[0]) > limit_mm:
                    continue
                if shortest_at.get(state2, limit_mm + 1) <= cost2.length_mm:
                    continue
                seq += 1
                order = _key(state2, bound(state2, (cost2, path2)))
                heapq.heappush(heap, (order, seq, state2, cost2, path2, (*taken, *more)))
        return None
    finally:
        core._tally(settled, tried)


def _chain_nodes(graph: Graph) -> frozenset[str]:
    """The nodes of ``graph`` with exactly two edges that are not racks: where a route can
    only go on (kept with the graph)."""
    if "chain" not in graph._ways:
        graph._ways["chain"] = frozenset(
            n for n, node in graph.nodes.items()
            if node.kind != "rack" and len(graph.edges_at(n)) == 2)  # fmt: skip
    return graph._ways["chain"]


def _key(state: Any, label: Any) -> tuple[Any, Any]:
    """The heap's order: the cost's parts in the tie order, then the node ids."""
    cost, path = label
    if isinstance(cost, Cost):
        cost = (cost.violations, cost.cost_mm, cost.length_mm, cost.mated_pairs,
                cost.penetrations, cost.hops)  # fmt: skip
    return cost, path


def _slope(graph: Graph) -> float:
    """The most of the straight line between its ends that every edge of ``graph`` is at least
    as long as (at most 1): so long as no edge is shorter than this much of its chord, a bound
    of this much of the straight line to the goal never falls by more than a step costs."""
    k = 1.0
    for e in graph.edges:
        chord = math.dist(graph.nodes[e.a].at, graph.nodes[e.b].at)
        if chord > 0:
            k = min(k, e.length_mm / chord)
    return max(k, 0.0)


def _bound(graph: Graph, b: str):
    """A*'s bound toward rack ``b``: the straight line from a node to ``b``'s, times the
    graph's ``_slope``, added to the cost and the length (each at least the length). It never
    overestimates and is consistent, so the route found is the one Dijkstra's would find."""
    if "slope" not in graph._ways:
        graph._ways["slope"] = _slope(graph)
    k = graph._ways["slope"]
    goal = graph.nodes[b].at
    cache: dict[str, float] = {}

    def bound(state, label):
        here = state[0]
        if here not in cache:
            cache[here] = k * math.dist(graph.nodes[here].at, goal)
        h = cache[here]
        if not h:
            return label
        cost, path = label
        return (cost.violations, cost.cost_mm + h, cost.length_mm + h, cost.mated_pairs,
                cost.penetrations, cost.hops), path  # fmt: skip

    return bound


__all__ = ["Cost", "Route", "edge_cost", "shortest"]
