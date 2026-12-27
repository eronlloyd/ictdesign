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
import heapq
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from .graph import ALGORITHM_VERSION, Edge, Graph, RoutingError, digest

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from .rules import Finding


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

    Returns
    -------
    Route
        The route.

    Raises
    ------
    RoutingError
        A rack is not in the graph, or no route joins them, or none keeps the bend radius.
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
    request = {"a": a, "b": b, "slack_mm": slack_mm, "bend_radius_mm": need,
               "avoid": sorted(avoid), "rules": _rules_data(rules)}  # fmt: skip
    stamp = digest({"version": ALGORITHM_VERSION, "graph": graph.stamp, "request": request})
    route = Route(a, b, path, taken, cost, slack_mm, stamp, need)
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


def _search(graph: Graph, a: str, b: str, need: float, rules=None, avoid=frozenset()):
    """Dijkstra on labels from rack ``a`` to rack ``b``, taking only the turns a cable needing
    ``need`` mm of radius may take (any, when ``need`` is negative)."""
    for r in (a, b):
        if r not in graph.nodes or graph.nodes[r].kind != "rack":
            raise RoutingError(f"{r} has no pathway over or under it.")
    # a label: (cost, node ids from a); a state: (node, the fitting the cable is inside, the
    # way it came in)
    ways = graph._ways  # the search's own cache, kept with the graph it describes
    start = (a, "", (0, 0, 0))
    best: dict[tuple, tuple[Cost, tuple[str, ...]]] = {start: (Cost(), (a,))}
    heap: list = [(Cost(), (a,), start, ())]
    done: set[tuple] = set()
    found = None
    while heap:
        cost, path, state, taken = heapq.heappop(heap)
        if state in done:
            continue
        done.add(state)
        here, inside, came = state
        if here == b:
            found = (cost, path, taken)
            break
        if here != a and graph.nodes[here].kind == "rack":
            continue
        for e in graph.edges_at(here):
            if e.kind == "fitting" and e.key == inside:
                continue  # no turning back inside a fitting
            if need >= 0 and not _bends(e, need):
                continue
            if e.key in avoid or (rules is not None and not rules.allows(e)):
                continue
            nxt = e.other(here)
            if graph.nodes[nxt].kind == "rack" and nxt != b:
                continue
            leave, arrive = _ways(ways, e, here)
            if came != (0, 0, 0) and (came[0] * leave[0] + came[1] * leave[1]
                                      + came[2] * leave[2]) < STRAIGHT:  # fmt: skip
                continue  # it would turn a corner where nothing sweeps it round, or double back
            state2 = (nxt, e.key if e.kind == "fitting" else "", arrive)
            step = edge_cost(e) if rules is None else edge_cost(e) + rules.extra(e)
            label = (cost + step, (*path, nxt))
            if state2 in done or (state2 in best and best[state2] <= label):
                continue
            best[state2] = label
            heapq.heappush(heap, (*label, state2, (*taken, e)))
    return found


__all__ = ["Cost", "Route", "edge_cost", "shortest"]
