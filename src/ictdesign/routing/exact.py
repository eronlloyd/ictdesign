"""The exact baseline for many cables at once: the best assignment there is, so the greedy
pass of ``routing.assign`` can be measured against it (R5 of #605).

``solve(graph, layout, requests)`` places every ``Request`` with one CP-SAT model (Google
OR-Tools, the optional ``exact`` extra: ``pip install ictdesign[exact]``). The core never
needs it: this is a yardstick for tests and for studies, not a router to ship designs with.

**The model.** Each cable is an unsplittable flow on the search's own turn-expanded graph:
its states are the states ``routing.search`` walks (a node, the fitting the cable is inside,
the way it came in) and its arcs are the moves ``search.moves`` allows that cable (its bend
radius, the hard rules, no square turn, never through a rack), so a route the model picks is
one ``shortest`` could have taken. A cable is either placed, with one path from its first
rack to its second, or left out. Each run it passes through holds it once, and every run
keeps the same room ``routing.assign`` keeps:

* a tray, its fill limit and its stacking depth, both linear in the cables' cross-section;
* a conduit, its NEC Chapter 9 fill, whose limit depends on how many cables it holds (53% for
  one, 31% for two, 40% for three or more).

Areas are whole multiples of 10⁻⁶ mm², and every placed run is measured again afterwards with
``routing.assign``'s own fill code: a disagreement raises rather than pass unseen.

**The objective** is the engine's tie order, summed over the cables and minimized one part at
a time: first the cables left out, then rule violations, cost, length, mated pairs,
penetrations and hops. Each part is solved to optimality and fixed before the next. There is
no congestion cost: congestion is the greedy pass's way of spreading cables, and the exact
model spreads them only where room forces it.

**Determinism.** The model is built in a fixed order and solved with a fixed ``seed`` and
``workers`` (one by default), with no wall-clock limit: ``max_deterministic_s`` bounds the
solver's own deterministic clock, so the same input always gives the same answer. The solver's
name, version, seed and worker count go into every route's stamp and the assignment's.

>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("F3")
>>> x = solve(build(f.layout), f.layout, f.requests, **f.options)  # doctest: +SKIP
>>> x.status, [p.request.name for p in x.assignment.placed if not p.route]  # doctest: +SKIP
('optimal', ['C7'])
"""

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..pathways import conduit as conduit_fill
from ..spaces.floor import Layout
from .assign import Assignment, Placed, Request, _conflict, _fills, _State
from .graph import Edge, Graph, RoutingError, digest
from .rules import Rules
from .search import Cost, Route, _route, edge_cost, moves, start

SCALE = 1_000_000  # areas in the model, in units of 10⁻⁶ mm²
PARTS = ("left_out", "violations", "cost_mm", "length_mm", "mated_pairs", "penetrations", "hops")


@dataclass(frozen=True)
class Exact:
    """The exact model's answer: the ``assignment`` (laid out as ``routing.assign`` lays one
    out, in the same order), the ``status`` (``optimal``, or ``feasible`` when
    ``max_deterministic_s`` stopped the solver first), the ``objective`` (each part of
    ``PARTS`` summed over the cables) and the ``solver`` that found it."""

    assignment: Assignment
    status: str
    objective: tuple[int, ...]
    solver: dict


@dataclass(frozen=True)
class Gap:
    """How a greedy assignment compares with the exact one: the cables each ``placed``, the
    total length of the cables each placed, and how much longer the greedy total is, in
    percent, when both placed the same number (None when they did not)."""

    greedy_placed: int
    exact_placed: int
    greedy_length_mm: int
    exact_length_mm: int
    length_pct: float | None

    @property
    def placed(self) -> int:
        """How many more cables the exact model placed."""
        return self.exact_placed - self.greedy_placed


def compare(greedy: Assignment, exact: Assignment) -> Gap:
    """The gap between a ``greedy`` assignment (``routing.assign``) and an ``exact`` one.

    Parameters
    ----------
    greedy
        The greedy assignment.
    exact
        The exact assignment (``solve(...).assignment``) of the same requests.

    Returns
    -------
    Gap
        The gap.
    """
    g = [p.route for p in greedy.placed if p.route]
    x = [p.route for p in exact.placed if p.route]
    gl, xl = sum(r.length_mm for r in g), sum(r.length_mm for r in x)
    pct = round(100 * (gl - xl) / xl, 3) if len(g) == len(x) and xl else None
    return Gap(len(g), len(x), gl, xl, pct)


@dataclass(frozen=True)
class _Arc:
    tail: tuple
    head: tuple
    edge: Edge
    cost: Cost


def _arcs(graph: Graph, req: Request, rules: Rules, need: float) -> tuple[tuple, list[_Arc]]:
    """The start state of ``req`` and every arc of its turn-expanded graph that lies on some
    path from its first rack to its second, in the order they were found."""
    first = start(req.a)
    seen, queue, arcs = {first}, [first], []
    while queue:
        state = queue.pop(0)
        for e, nxt in moves(graph, state, req.a, req.b, need, rules):
            arcs.append(_Arc(state, nxt, e, edge_cost(e) + rules.extra(e)))
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    # keep only the arcs from which its second rack can be reached
    into: dict[tuple, list[_Arc]] = {}
    for arc in arcs:
        into.setdefault(arc.head, []).append(arc)
    live = {s for s in seen if s[0] == req.b}
    queue = list(live)
    while queue:
        state = queue.pop()
        for arc in into.get(state, ()):
            if arc.tail not in live:
                live.add(arc.tail)
                queue.append(arc.tail)
    return first, [arc for arc in arcs if arc.head in live]


def _room(state: _State, pathway: str, line) -> tuple[str, int] | None:
    """The room a run of ``pathway`` has, as ``("tray", area)`` or ``("conduit", area)`` in
    model units, measured with ``routing.assign``'s own fill code; None when it keeps none."""
    got = state.measure(pathway, [line])
    if got is None or line.area_total_mm2 <= 0:
        return None
    fill, limit, depth = got
    area = line.area_total_mm2
    if depth is None:  # a conduit: fill is the cables' area over the conduit's
        return "conduit", round(SCALE * area * 100 / fill)
    room = limit * area / fill
    if depth > 0:
        room = min(room, state.max_depth_mm * area / depth)
    return "tray", int(SCALE * room)


def solve(graph: Graph, layout: Layout, requests: Sequence[Request], *,
          rules: Rules | None = None, standard: str = "tia",
          fill_limit_pct: float | None = None,
          conduits: Mapping[str, tuple[str, int]] | None = None,
          congestion_factor: float = 1.0, seed: int = 0, workers: int = 1,
          max_deterministic_s: float | None = None) -> Exact:  # fmt: skip
    """Place every request as well as it can be done: the exact baseline for ``routing.assign``.

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    layout
        The layout it was built from.
    requests
        The cables to route; names must differ.
    rules
        The rules every route keeps (``routing.rules.Rules``); the layout's by default.
    standard
        The tray fill standard (``pathways.tray.STANDARDS``: ``tia`` or ``nec``).
    fill_limit_pct
        A project's own tray fill limit, in place of the standard's.
    conduits
        Each conduit pathway's type and metric size, by name (``("pvc80", 35)``).
    congestion_factor
        Taken so a fixture's options suit both; the exact model has no congestion cost.
    seed
        The solver's random seed.
    workers
        The solver's worker count; one keeps its search order fixed.
    max_deterministic_s
        A bound on each stage, in the solver's deterministic time (not wall-clock time); none
        by default.

    Returns
    -------
    Exact
        The assignment, its status, objective and solver.

    Raises
    ------
    RoutingError
        Two requests have the same name, or the solver found no assignment.
    ImportError
        OR-Tools is not installed (the ``exact`` extra).
    """
    del congestion_factor  # the greedy pass's spreading cost; no part of the exact objective
    from importlib.metadata import version as installed

    from ortools.sat.python import cp_model

    from ..pathways.routing import bend_radius

    names = [r.name for r in requests]
    if len(set(names)) < len(names):
        raise RoutingError("Two cables have the same name; give each its own.")
    rules = rules if rules is not None else Rules(layout)
    state = _State(layout, standard, fill_limit_pct, conduits or {}, 0.0)
    order = sorted(requests, key=lambda r: (-(r.cable.od_mm**2) * r.cable.count, r.name))
    solver_info = {"name": "ortools.sat CP-SAT", "version": installed("ortools"), "seed": seed,
                   "workers": workers,
                   "max_deterministic_s": max_deterministic_s}  # fmt: skip

    m = cp_model.CpModel()
    placed, arcs, chosen, needs = [], [], [], []
    runs: dict[str, dict] = {}  # run key: pathway, and each cable's use of it
    parts: dict[str, list] = {p: [] for p in PARTS}
    for i, req in enumerate(order):
        need = (bend_radius(req.cable)[0] or 0.0) if req.cable is not None else 0.0
        first, mine = _arcs(graph, req, rules.for_listing(req.listing) if req.listing else rules,
                            need)  # fmt: skip
        y = m.new_bool_var(f"placed[{i}]")
        xs = [m.new_bool_var(f"x[{i},{j}]") for j in range(len(mine))]
        out: dict[tuple, list] = {}
        into: dict[tuple, list] = {}
        for arc, x in zip(mine, xs, strict=True):
            out.setdefault(arc.tail, []).append(x)
            into.setdefault(arc.head, []).append(x)
        for s in sorted(set(out) | set(into), key=repr):
            if s == first:
                m.add(sum(out.get(s, [])) - sum(into.get(s, [])) == y)
            elif s[0] == req.b:
                continue
            else:
                m.add(sum(out.get(s, [])) == sum(into.get(s, [])))
        m.add(sum(x for arc, x in zip(mine, xs, strict=True) if arc.head[0] == req.b) == y)
        if req.max_length_mm is not None:  # the cable's reach, slack included (R10)
            m.add(sum(arc.cost.length_mm * x for arc, x in zip(mine, xs, strict=True))
                  + 2 * req.slack_mm <= req.max_length_mm).only_enforce_if(y)  # fmt: skip
        used: dict[str, list] = {}
        for arc, x in zip(mine, xs, strict=True):
            if arc.edge.kind == "run":
                used.setdefault(arc.edge.key, []).append(x)
                runs.setdefault(arc.edge.key, {"pathway": arc.edge.pathway, "use": []})
        for key in sorted(used):
            u = m.new_bool_var(f"u[{i},{key}]")
            for x in used[key]:
                m.add_implication(x, u)
            m.add(u <= sum(used[key]))
            runs[key]["use"].append((req, u))
        parts["left_out"].append(1 - y)
        for arc, x in zip(mine, xs, strict=True):
            c = arc.cost
            for name in PARTS[1:]:
                v = getattr(c, name)
                if v:
                    parts[name].append(v * x)
        placed.append(y)
        arcs.append((first, mine))
        chosen.append(xs)
        needs.append(need)

    # cables alike in every way are interchangeable: place them in their order, so the
    # solver never searches the same assignment under another name
    alike: dict[tuple, list] = {}
    for req, y in zip(order, placed, strict=True):
        line = req.cable
        alike.setdefault((req.a, req.b, req.slack_mm, line.label, line.od_mm, line.count,
                          req.listing, req.segregation, req.max_length_mm),
                         []).append(y)  # fmt: skip
    for ys in alike.values():
        for y1, y2 in itertools.pairwise(ys):
            m.add_implication(y2, y1)

    for key in sorted(runs):
        use = runs[key]["use"]
        classes = sorted({req.segregation for req, _ in use if req.segregation})
        way = state._way(runs[key]["pathway"])
        if len(classes) > 1 and (way is None or not way.divider):
            # one segregation class a run, unless a divider parts them
            held = []
            for c in classes:
                z = m.new_bool_var(f"class[{key},{c}]")
                for req, u in use:
                    if req.segregation == c:
                        m.add_implication(u, z)
                held.append(z)
            m.add(sum(held) <= 1)
        room = _room(state, runs[key]["pathway"], use[0][0].cable)
        if room is None:
            continue
        kind, cap = room
        area = sum(round(SCALE * req.cable.area_total_mm2) * u for req, u in use)
        if kind == "tray":
            m.add(area <= cap)
            continue
        count = sum(req.cable.count * u for req, u in use)
        for n, lim in ((1, conduit_fill.fill_limit(1)), (2, conduit_fill.fill_limit(2))):
            b = m.new_bool_var(f"n{n}[{key}]")
            m.add(count == n).only_enforce_if(b)
            m.add(count != n).only_enforce_if(~b)
            m.add(area <= int(cap * lim)).only_enforce_if(b)
        many = m.new_bool_var(f"n3[{key}]")
        m.add(count >= 3).only_enforce_if(many)
        m.add(count <= 2).only_enforce_if(~many)
        m.add(area <= int(cap * conduit_fill.fill_limit(3))).only_enforce_if(many)

    solver = cp_model.CpSolver()
    solver.parameters.random_seed = seed
    solver.parameters.num_workers = workers
    if max_deterministic_s is not None:
        solver.parameters.max_deterministic_time = max_deterministic_s
    status, objective = "optimal", []
    for name in PARTS:
        expr = sum(parts[name]) if parts[name] else 0
        m.minimize(expr)
        got = solver.solve(m)
        if got not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RoutingError(f"The exact model found no assignment ({solver.status_name(got)}).")
        best = round(solver.objective_value)
        objective.append(best)
        m.clear_hints()
        for v in [*placed, *(x for xs in chosen for x in xs)]:
            m.add_hint(v, solver.boolean_value(v))
        if got != cp_model.OPTIMAL:
            status = "feasible"
            break
        m.add(expr <= best)

    out_placed: list[Route | None] = []
    taken_state = _State(layout, standard, fill_limit_pct, conduits or {}, 0.0)
    for req, y, (first, mine), xs, need in zip(order, placed, arcs, chosen, needs, strict=True):
        if not solver.boolean_value(y):
            out_placed.append(None)
            continue
        on: dict[tuple, _Arc] = {}
        for arc, x in zip(mine, xs, strict=True):
            if solver.boolean_value(x):
                on.setdefault(arc.tail, arc)
        here, path, taken, cost = first, [req.a], [], Cost()
        while here[0] != req.b:
            arc = on[here]
            taken.append(arc.edge)
            path.append(arc.head[0])
            cost = cost + arc.cost
            here = arc.head
        route = _route(graph, req.a, req.b, tuple(path), tuple(taken), cost, req.slack_mm,
                       need, rules, solver=solver_info)  # fmt: skip
        taken_state.add(route, req.cable, req.segregation)
        out_placed.append(route)
    for key, lines in taken_state.lines.items():  # measured again with assign's own code
        got = taken_state.measure(taken_state.pathway[key], lines)
        if got is None:
            continue
        rule = ("fill" if got[0] > got[1] else "stacking-depth"
                if got[2] is not None and got[2] > taken_state.max_depth_mm else "")  # fmt: skip
        if rule:
            raise RoutingError(f"The exact model overfilled {key} ({rule}); its areas and "
                               "routing.assign's disagree.")  # fmt: skip
    result = []
    for req, found in zip(order, out_placed, strict=True):
        if found is not None:
            result.append(Placed(req, found))
            continue
        why = (f"No assignment of all {len(order)} cables places {req.name} with the "
               "others without leaving out more.")  # fmt: skip
        result.append(Placed(req, None, why, _conflict(graph, req, rules, taken_state)))
    fills = _fills(taken_state, result)
    stamp = digest({"graph": graph.stamp, "order": [r.name for r in order],
                    "routes": [p.route.stamp if p.route else p.reason for p in result],
                    "standard": standard, "fill_limit_pct": fill_limit_pct,
                    "conduits": sorted((k, list(v)) for k, v in (conduits or {}).items()),
                    "solver": solver_info, "objective": objective})  # fmt: skip
    assignment = Assignment(tuple(r.name for r in order), tuple(result), tuple(fills), stamp)
    return Exact(assignment, status, tuple(objective), solver_info)


__all__ = ["PARTS", "Exact", "Gap", "compare", "solve"]
