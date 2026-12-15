"""The exact baseline (routing.exact, #605 R5): the greedy pass of routing.assign measured
against a CP-SAT model of the same assignment, and single routes against NetworkX's Dijkstra
on the same turn-expanded graph."""

import random

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import RoutingError, build, shortest
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import fixture
from ictdesign.routing.search import edge_cost, moves, start
from ictdesign.routing.verify import verify, verify_assignment
from tests.test_routing_verify import _stranding, _two_ways

pytest.importorskip("ortools", reason="the exact extra (OR-Tools) is not installed")

from ictdesign.routing.exact import PARTS, compare, solve


def _both(f, requests=None, **kw):
    g = build(f.layout)
    reqs = requests or f.requests
    opts = {**f.options, **kw}
    greedy = assign(g, f.layout, reqs, rules=f.make_rules(), **opts)
    return greedy, solve(g, f.layout, reqs, rules=f.make_rules(), **opts)


def _totals(a) -> tuple[int, ...]:
    """The greedy assignment scored as the exact model scores one, part by part."""
    routes = [p.route for p in a.placed if p.route]
    left = sum(1 for p in a.placed if not p.route)
    return (left, *(sum(getattr(r.cost, name) for r in routes) for name in PARTS[1:]))


@pytest.mark.parametrize("fid", ["F1", "F2", "F3", "F4", "F5"])
def test_the_greedy_pass_is_optimal_on_every_fill_fixture(fid):
    greedy, exact = _both(fixture(fid))
    assert exact.status == "optimal"
    gap = compare(greedy, exact.assignment)
    assert gap.placed == 0 and gap.length_pct == 0.0
    assert verify_assignment(exact.assignment, fixture(fid).layout) == []


def test_f3_the_seventh_cable_is_left_out_by_the_exact_model_too():
    _, exact = _both(fixture("F3"))
    out = [p for p in exact.assignment.placed if not p.route]
    assert [p.request.name for p in out] == ["C7"]
    assert out[0].conflict == ("fill",)
    assert exact.objective[0] == 1


def test_the_exact_model_places_what_the_greedy_pass_strands():
    # with a wider north basket the greedy pass alone lets the 60-cable bundle take it, and 32
    # of the 80 cables to C01 then find no room. The exact model places all 81 at either
    # width, its routes shorter in all; rip-up and reroute (the default) matches it.
    reqs = _stranding()
    gaps, ripped = [], []
    for width in (101.6, 152.4):
        lay = _two_ways(width)
        g = build(lay)
        exact = solve(g, lay, reqs)
        assert exact.status == "optimal"
        assert verify_assignment(exact.assignment, lay) == []
        greedy = assign(g, lay, reqs, congestion_factor=0, iterations=0)
        gaps.append(compare(greedy, exact.assignment))
        ripped.append(compare(assign(g, lay, reqs, congestion_factor=0), exact.assignment))
    assert [(x.greedy_placed, x.exact_placed) for x in gaps] == [(81, 81), (49, 81)]
    assert [x.length_pct for x in ripped] == [0.0, 0.0]
    assert gaps[1].exact_length_mm < gaps[0].exact_length_mm  # more room, shorter routes


def test_the_same_requests_in_any_order_give_the_same_answer():
    f = fixture("F4")
    reqs = list(f.requests[:30])
    _, first = _both(f, reqs)
    random.Random(3).shuffle(reqs)
    _, again = _both(f, reqs)
    assert first.assignment.stamp == again.assignment.stamp
    assert first.objective == again.objective


def test_the_stamp_names_the_solver():
    f = fixture("F3")
    _, exact = _both(f)
    assert exact.solver["name"] == "ortools.sat CP-SAT"
    assert exact.solver["seed"] == 0 and exact.solver["workers"] == 1
    first = exact.assignment.placed[0]
    alone = shortest(build(f.layout), first.request.a, first.request.b,
                     cable=first.request.cable, rules=f.make_rules())  # fmt: skip
    assert first.route.nodes == alone.nodes  # the same way
    assert first.route.stamp != alone.stamp  # but its own stamp


def test_names_must_differ():
    f = fixture("F3")
    with pytest.raises(RoutingError, match="same name"):
        solve(build(f.layout), f.layout, (f.requests[0], f.requests[0]))


@pytest.mark.parametrize("seed", range(6))
def test_no_greedy_assignment_beats_the_exact_one(seed):
    # differential: the greedy pass's answer is one the exact model could have chosen, so the
    # exact objective is never worse in the tie order, and with as many cables placed its
    # length is never longer
    rnd = random.Random(seed)
    lay = _two_ways(rnd.choice((101.6, 152.4)))
    g = build(lay)
    racks = ["rack:A01", "rack:A02", "rack:C01"]
    reqs = []
    for k in range(rnd.randint(8, 30)):
        a, b = rnd.sample(racks, 2)
        kind = rnd.choice(("cat6a", "cat6"))
        reqs.append(Request(f"R{k:02d}", a, b, CableLine.of(kind, rnd.choice((1, 1, 4, 12)))))
    greedy = assign(g, lay, reqs, congestion_factor=0, iterations=0)
    ripped = assign(g, lay, reqs, congestion_factor=0)
    exact = solve(g, lay, reqs)
    assert exact.status == "optimal"
    assert exact.objective <= _totals(ripped) <= _totals(greedy)
    assert verify_assignment(exact.assignment, lay) == []
    for p in exact.assignment.placed:
        if p.route:
            assert verify(p.route, lay) == []


def _networkx_cost(graph, a: str, b: str) -> int:
    """The cheapest a to b by NetworkX's Dijkstra on the search's own states and moves, the
    tie order folded into one whole number (each part is far below 10**12)."""
    nx = pytest.importorskip("networkx")
    d = nx.DiGraph()
    first, queue, seen = start(a), [start(a)], {start(a)}
    while queue:
        s = queue.pop()
        for e, nxt in moves(graph, s, a, b, 0.0):
            c = edge_cost(e)
            w = c.length_mm * 10**12 + c.hops  # no rules: cost_mm is the length
            if not d.has_edge(s, nxt) or d[s][nxt]["weight"] > w:
                d.add_edge(s, nxt, weight=w)
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    ends = [s for s in seen if s[0] == b]
    lengths = nx.single_source_dijkstra_path_length(d, first, weight="weight")
    return min(lengths[s] for s in ends)


@pytest.mark.parametrize("fid", ["G1", "G3", "G4", "G5", "G6", "G7", "G9", "B1", "X0", "X3"])
def test_single_routes_match_networkx_dijkstra(fid):
    f = fixture(fid)
    g = build(f.layout)
    r = shortest(g, f.a, f.b)
    assert r.cost.length_mm * 10**12 + r.cost.hops == _networkx_cost(g, f.a, f.b)
