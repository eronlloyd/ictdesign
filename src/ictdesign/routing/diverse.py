"""Diverse routes: two (or more) routes between the same racks that share as little as they can,
and what a failure takes out (R8 of #605).

**Shared risk.** ``routing.build`` tags every edge with its shared-risk groups
(``Edge.risks``): the tray run it lies in, the fitting or riser it passes through, a hanger that
carries more than one tier, a wall between spaces it crosses and the room it is in. Two routes
that share a tag can both be lost to one event: a cut tray, a fallen hanger, a fire in one room.

``diverse(graph, a, b, by=...)`` finds ``n`` routes (two by default) from rack ``a`` to rack
``b`` that share nothing of kind ``by``:

* ``edge``: no edge of the graph (no tray section, fitting or drop) used by two routes;
* ``node``: nor any junction, the meeting points of edges (the racks at the ends aside);
* ``risk``: nor any shared-risk tag, the rooms of the racks at the ends aside (every route to
  a rack is in its room).

**The method.** For ``edge`` diversity the routes are found together as one minimum-cost flow
of ``n`` units on the search's own turn-expanded graph (``search.moves``, so every route keeps
the bend radius, the rules and the no-square-turn rule as ``shortest`` does), each state split
so two routes cannot pass through it: Suurballe's and Bhandari's method, generalized to ``n``
routes. Never one route and then a second around it, which can find no second route where a
pair exists (the trap topology of row D5). Where no ``n`` routes share nothing, the flow lets
a state carry a second route at a price above any length, so it shares as few as it can and
names them.

``node`` and ``risk`` diversity share groups that span many edges, which no flow can count. They
use an exact model (CP-SAT, the optional ``exact`` extra, as ``routing.exact`` does): the fewest
shared groups first, then the engine's tie order summed over the routes. Without the solver
they fall back to the edge-diverse flow and name what its routes share; ``Diverse.method`` and
``Diverse.note`` say which was used.

**Checking routes already chosen.** ``shared(ones, others)`` names what two groups of routes have
in common, whatever racks they join, such as the trunks of two distribution areas.

**What-if.** ``fail(graph, routes, risk)`` takes out every component tagged ``risk`` and
reroutes each route it cut, or reports it lost (row D4).

>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("D1")
>>> g = build(f.layout)
>>> d = diverse(g, "rack:FEED", "rack:CORE", by="edge")
>>> d.method, d.shared, [r.cost.length_mm for r in d.routes]
('flow', (), [13808, 14808])
"""

import heapq
import importlib.util
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .graph import Edge, Graph, RoutingError
from .search import ENDS, Cost, Route, _route, edge_cost, moves, start

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from .search import Judge


BY = ("edge", "node", "risk")
_PARTS = ("violations", "cost_mm", "length_mm", "mated_pairs", "penetrations", "hops")


@dataclass(frozen=True)
class Diverse:
    """Routes between two racks found together: ``routes`` in order of their cost, the groups
    of kind ``by`` that more than one of them uses (``shared``, sorted; empty when they are
    fully diverse), the ``method`` that found them (``flow`` or ``exact``) and a ``note`` on a
    fallback, when there was one."""

    routes: tuple[Route, ...]
    shared: tuple[str, ...]
    by: str
    method: str
    note: str = ""

    @property
    def diverse(self) -> bool:
        """Whether the routes share nothing of kind ``by``."""
        return not self.shared


@dataclass(frozen=True)
class Failure:
    """What losing every component tagged ``risk`` does to some routes: the ``lost`` routes
    (those that used it), and for each the route that replaces it (``rerouted``), or None where
    nothing does."""

    risk: str
    lost: tuple[Route, ...]
    rerouted: tuple[Route | None, ...]

    @property
    def cut_off(self) -> int:
        """How many routes have no way round."""
        return sum(r is None for r in self.rerouted)


def _weight(e: Edge, rules) -> tuple[int, ...]:
    c = edge_cost(e) if rules is None else edge_cost(e) + rules.extra(e)
    return tuple(getattr(c, p) for p in _PARTS)


def _add(a: tuple, b: tuple) -> tuple:
    return tuple(x + y for x, y in zip(a, b, strict=True))


def _sub(a: tuple, b: tuple) -> tuple:
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _arcs(graph: Graph, a: str, b: str, need: float, rules) -> tuple[tuple, list]:
    """The start state and every (tail, head, edge) arc of the turn-expanded graph on some way
    from rack ``a`` to rack ``b``, in the order a breadth-first walk finds them."""
    first = start(a)
    seen, queue, arcs = {first}, [first], []
    while queue:
        state = queue.pop(0)
        for e, nxt in moves(graph, state, a, b, need, rules):
            arcs.append((state, nxt, e))
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    into: dict[tuple, list] = {}
    for arc in arcs:
        into.setdefault(arc[1], []).append(arc)
    live = {s for s in seen if s[0] == b}
    queue = list(live)
    while queue:
        state = queue.pop()
        for arc in into.get(state, ()):
            if arc[0] not in live:
                live.add(arc[0])
                queue.append(arc[0])
    return first, [arc for arc in arcs if arc[1] in live]


class _Flow:
    """Minimum-cost flow on whole-number tuple costs (compared in order), by successive
    shortest paths with potentials; nodes are numbered in the order they are added."""

    def __init__(self, width: int):
        self.zero = (0,) * width
        self.to: list[int] = []
        self.cap: list[int] = []
        self.cost: list[tuple] = []
        self.out: list[list[int]] = []

    def node(self) -> int:
        self.out.append([])
        return len(self.out) - 1

    def arc(self, u: int, v: int, cap: int, cost: tuple) -> int:
        i = len(self.to)
        for x, y, c, w in ((u, v, cap, cost), (v, u, 0, _sub(self.zero, cost))):
            self.to.append(y)
            self.cap.append(c)
            self.cost.append(w)
            self.out[x].append(len(self.to) - 1)
        return i

    def run(self, s: int, t: int, units: int) -> int:
        """Send up to ``units`` from ``s`` to ``t``; how many went."""
        n = len(self.out)
        pot: list[tuple | None] = [None] * n
        sent = 0
        while sent < units:
            dist: list[tuple | None] = [None] * n
            via = [-1] * n
            dist[s] = self.zero
            heap = [(self.zero, s)]
            while heap:
                d, u = heapq.heappop(heap)
                if d != dist[u]:
                    continue
                pu = pot[u] or self.zero
                for i in self.out[u]:
                    if not self.cap[i]:
                        continue
                    v = self.to[i]
                    pv = pot[v] or self.zero
                    nd = _sub(_add(_add(d, self.cost[i]), pu), pv)
                    dv = dist[v]
                    if dv is None or nd < dv:
                        dist[v], via[v] = nd, i
                        heapq.heappush(heap, (nd, v))
            if dist[t] is None:
                break
            for v in range(n):
                got = dist[v]
                if got is not None:
                    pot[v] = _add(pot[v] or self.zero, got)
            v = t
            while v != s:
                i = via[v]
                self.cap[i] -= 1
                self.cap[i ^ 1] += 1
                v = self.to[i ^ 1]
            sent += 1
        return sent


def _groups(graph: Graph, a: str, b: str, by: str):
    """A function giving the groups of kind ``by`` an edge belongs to (its own identity
    always among them), leaving out the rooms of the racks at the ends."""
    ends = {t for r in (a, b) for e in graph.edges_at(r) for t in e.risks
            if t.startswith("room:")}  # fmt: skip

    def of(e: Edge) -> tuple[str, ...]:
        out = [f"edge:{e.key}|{e.a}|{e.b}"]
        if by == "node":
            out += [f"node:{n}" for n in (e.a, e.b)
                    if graph.nodes[n].kind != "rack" and n not in (a, b)]  # fmt: skip
        elif by == "risk":
            out += [t for t in e.risks if t not in ends]
        return tuple(out)

    return of


def _shared(routes: Sequence[Route], of) -> tuple[str, ...]:
    count: dict[str, int] = {}
    for r in routes:
        for g in sorted({g for e in r.edges for g in of(e)}):
            count[g] = count.get(g, 0) + 1
    return tuple(sorted(g for g, k in count.items() if k > 1))


def shared(
    ones: Iterable[Route],
    others: Iterable[Route],
    *,
    kinds: Sequence[str] = ("tray", "fitting", "riser", "hanger"),
) -> tuple[str, ...]:
    """The shared-risk tags that a route of each of two groups carries. The routes may join any
    racks, so this checks a design whose routes are already chosen.

    Parameters
    ----------
    ones
        The first group's routes, found on one graph (``routing.build``).
    others
        The second group's routes, on the same graph.
    kinds
        The kinds of tag to compare: ``tray``, ``fitting``, ``riser``, ``hanger``, ``wall`` or
        ``room``. Rooms and walls are left out by default, since racks of one room share them.

    Returns
    -------
    tuple[str, ...]
        The tags, sorted; empty when one event can't take a route of both groups.
    """
    a, b = ({t for r in g for e in r.edges for t in e.risks if t.split(":", 1)[0] in kinds}
            for g in (ones, others))  # fmt: skip
    return tuple(sorted(a & b))


def diverse(
    graph: Graph,
    a: str,
    b: str,
    *,
    n: int = 2,
    by: str = "edge",
    slack_mm: int = 0,
    cable: "CableLine | None" = None,
    bend_radius_mm: float | None = None,
    rules: "Judge | None" = None,
    exact: bool | None = None,
    seed: int = 0,
) -> Diverse:
    """``n`` routes from rack ``a`` to rack ``b`` that share as little of kind ``by`` as they
    can, found together.

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    a
        The key of the rack they start from.
    b
        The key of the rack they end at.
    n
        How many routes, two or more.
    by
        What they may not share: ``edge``, ``node`` or ``risk`` (``BY``).
    slack_mm
        The slack left at each end of each route.
    cable
        The cable, whose least bend radius every turn keeps.
    bend_radius_mm
        The least inside radius every turn keeps, in place of the cable's.
    rules
        The rules every route keeps (``routing.rules.Rules``).
    exact
        Use the exact model: None (the default) for ``node`` and ``risk`` when the solver is
        installed, True always (it must be), False never.
    seed
        The exact model's seed.

    Returns
    -------
    Diverse
        The routes, what they share, and how they were found.

    Raises
    ------
    RoutingError
        Fewer than ``n`` routes join the racks at all, or ``by`` or ``n`` is not one this
        takes, or ``exact`` is True with no solver.
    """
    if by not in BY:
        raise RoutingError(f"Diversity by {by!r}: one of {', '.join(BY)}.")
    if n < 2:
        raise RoutingError("Diverse routes are two or more.")
    for r in (a, b):
        if r not in graph.nodes or graph.nodes[r].kind not in ENDS:
            raise RoutingError(f"{r} has no pathway over or under it.")
    need = bend_radius_mm
    if need is None and cable is not None:
        from ..pathways.routing import bend_radius

        need = bend_radius(cable)[0]
    need = need or 0.0
    have = importlib.util.find_spec("ortools") is not None
    if exact and not have:
        raise RoutingError("The exact model needs OR-Tools: pip install ictdesign[exact].")
    first, arcs = _arcs(graph, a, b, need, rules)
    of = _groups(graph, a, b, by)
    note = ""
    if exact or (exact is None and by != "edge" and have):
        paths = _exact(graph, first, arcs, b, n, of, rules, seed)
        method = "exact"
    else:
        paths = _flow(first, arcs, b, n, rules)
        method = "flow"
        if by != "edge":
            note = ("No exact solver (pip install ictdesign[exact]): edge-diverse routes, "
                    f"with the {by} groups they share named.")  # fmt: skip
    solver = {"method": method, "by": by, "n": n} | ({"seed": seed} if method == "exact" else {})
    routes = []
    for taken in paths:
        path, cost = [a], Cost()
        for e in taken:
            path.append(e.other(path[-1]))
            cost += edge_cost(e) if rules is None else edge_cost(e) + rules.extra(e)
        routes.append(_route(graph, a, b, tuple(path), tuple(taken), cost, slack_mm, need, rules,
                             solver=solver))  # fmt: skip
    routes.sort(key=lambda r: (r.cost.violations, r.cost.cost_mm, r.cost.length_mm, r.nodes))
    return Diverse(tuple(routes), _shared(routes, of), by, method, note)


def _flow(first: tuple, arcs: list, b: str, n: int, rules) -> list[list[Edge]]:
    """``n`` routes as one minimum-cost flow, each state passed by one route, or by a second at
    a price above any length (so they share as few states as they can)."""
    states = list(dict.fromkeys([first, *(s for arc in arcs for s in arc[:2])]))
    width = 1 + len(_PARTS)
    f = _Flow(width)
    inside = {s: f.node() for s in states}
    outside = {s: f.node() for s in states}
    sink = f.node()
    free, again = (0,) * width, (1,) + (0,) * len(_PARTS)
    for s in states:
        if s == first:
            f.arc(inside[s], outside[s], n, free)
        elif s[0] == b:
            f.arc(inside[s], sink, n, free)
        else:
            f.arc(inside[s], outside[s], 1, free)
            f.arc(inside[s], outside[s], n - 1, again)
    # an edge is carried once free and again at the price of a state passed again, whichever
    # state it is taken from: the arcs of one edge into one state meet at a gadget, so two
    # routes take two parallel pathways (two duct routes between the same two structures)
    # rather than share one where they arrive at the same state
    gadget: dict[tuple, int] = {}
    used = []
    for t, h, e in arcs:
        k = (e.key, h)
        if k not in gadget:
            gin, gout = f.node(), f.node()
            f.arc(gin, gout, 1, free)
            f.arc(gin, gout, n - 1, again)
            f.arc(gout, inside[h], n, (0, *_weight(e, rules)))
            gadget[k] = gin
        used.append((f.arc(outside[t], gadget[k], n, free), n, t, h, e))
    if f.run(inside[first], sink, n) < n:
        raise RoutingError(f"Fewer than {n} routes join {first[0]} and {b}.")
    # each route: from the start, along arcs that carry flow, the first in order each time
    flow = {i: cap - f.cap[i] for i, cap, *_ in used}
    by_tail: dict[tuple, list] = {}
    for i, _, t, h, e in used:
        by_tail.setdefault(t, []).append((i, h, e))
    paths = []
    for _ in range(n):
        here, taken = first, []
        while here[0] != b:
            i, h, e = next((i, h, e) for i, h, e in by_tail[here] if flow[i] > 0)
            flow[i] -= 1
            taken.append(e)
            here = h
        paths.append(taken)
    return paths


def _exact(graph: Graph, first: tuple, arcs: list, b: str, n: int, of, rules,
           seed: int) -> list[list[Edge]]:  # fmt: skip
    """``n`` routes by CP-SAT: the fewest groups shared, then the tie order summed."""
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    xs = [[m.new_bool_var(f"x[{p},{j}]") for j in range(len(arcs))] for p in range(n)]
    states = sorted({s for arc in arcs for s in arc[:2]} | {first}, key=repr)
    for p in range(n):
        out: dict[tuple, list] = {}
        into: dict[tuple, list] = {}
        for (t, h, _), x in zip(arcs, xs[p], strict=True):
            out.setdefault(t, []).append(x)
            into.setdefault(h, []).append(x)
        for s in states:
            if s == first:
                m.add(sum(out.get(s, [])) - sum(into.get(s, [])) == 1)
            elif s[0] != b:
                m.add(sum(out.get(s, [])) == sum(into.get(s, [])))
                m.add(sum(into.get(s, [])) <= 1)
        m.add(sum(x for (_, h, _), x in zip(arcs, xs[p], strict=True) if h[0] == b) == 1)
    members: dict[str, list[int]] = {}
    for j, (_, _, e) in enumerate(arcs):
        for g in of(e):
            members.setdefault(g, []).append(j)
    shared = []
    for g in sorted(members):
        uses = []
        for p in range(n):
            u = m.new_bool_var(f"u[{p},{g}]")
            for j in members[g]:
                m.add_implication(xs[p][j], u)
            uses.append(u)
        s = m.new_int_var(0, n - 1, f"s[{g}]")
        m.add(s >= sum(uses) - 1)
        shared.append(s)
    for p in range(n - 1):  # routes in order of cost_mm, so no route is found twice by name
        m.add(sum(_weight(e, rules)[1] * x for (_, _, e), x in zip(arcs, xs[p], strict=True))
              <= sum(_weight(e, rules)[1] * x for (_, _, e), x
                     in zip(arcs, xs[p + 1], strict=True)))  # fmt: skip
    goals = [sum(shared)] + [
        sum(_weight(e, rules)[k] * x for p in range(n)
            for (_, _, e), x in zip(arcs, xs[p], strict=True))
        for k in range(len(_PARTS))
    ]  # fmt: skip
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = seed
    solver.parameters.num_workers = 1
    for goal in goals:
        m.minimize(goal)
        got = solver.solve(m)
        if got != cp_model.OPTIMAL:
            raise RoutingError(f"The exact model found no {n} routes ({solver.status_name(got)}).")
        best = round(solver.objective_value)
        m.clear_hints()
        for row in xs:
            for x in row:
                m.add_hint(x, solver.boolean_value(x))
        m.add(goal <= best)
    paths = []
    for p in range(n):
        by_tail = {t: (h, e) for (t, h, e), x in zip(arcs, xs[p], strict=True)
                   if solver.boolean_value(x)}  # fmt: skip
        here, taken = first, []
        while here[0] != b:
            here, e = by_tail[here]
            taken.append(e)
        paths.append(taken)
    return paths


def fail(
    graph: Graph, routes: Sequence[Route], risk: str, *, rules: "Judge | None" = None
) -> Failure:
    """What losing ``risk`` (a shared-risk tag, ``tray:Row A:1``, or a component's key) does to
    ``routes``: every component that carries it is taken out, and each route that used one is
    routed again round it, keeping its bend radius and slack.

    Parameters
    ----------
    graph
        The routing graph the routes were found on.
    routes
        The routes.
    risk
        The tag or key to lose.
    rules
        The rules the new routes keep.

    Returns
    -------
    Failure
        The routes lost and what replaces each.
    """
    from .search import shortest

    gone = frozenset(e.key for e in graph.edges if risk in e.risks or e.key == risk)
    lost = tuple(r for r in routes if any(e.key in gone for e in r.edges))
    out: list[Route | None] = []
    for r in lost:
        try:
            again = shortest(graph, r.a, r.b, slack_mm=r.slack_mm,
                             bend_radius_mm=r.bend_radius_mm, rules=rules, avoid=gone)  # fmt: skip
            out.append(again)
        except RoutingError:
            out.append(None)
    return Failure(risk, lost, tuple(out))


__all__ = ["BY", "Diverse", "Failure", "diverse", "fail", "shared"]
