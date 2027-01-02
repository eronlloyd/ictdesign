"""The best few routes in order (#605): Yen's algorithm against every route there is."""

import doctest
import importlib
import itertools
import random

import pytest

from ictdesign.routing import build, explain, ranked, shortest
from ictdesign.routing.catalog import _cab, _room, _tray, fixture
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.rules import Rules
from ictdesign.routing.search import Cost, edge_cost, moves, start
from ictdesign.routing.verify import verify


def grid(seed: int):
    """A01 and A02 joined by a grid of trays: two long ones and three to five across them."""
    rng = random.Random(seed)
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    far = 1535 + 100 * rng.randint(14, 30)
    lay.pathways += [_tray("North", ((1300, 735), (8300, 735)), 2400),
                     _tray("South", ((1300, far), (8300, far)), 2400),
                     _tray("West", ((1300, 735), (1300, far)), 2400),
                     _tray("East", ((8300, 735), (8300, far)), 2400)]  # fmt: skip
    for k in range(rng.randint(1, 2)):
        x = 3600 + 2000 * k + 100 * rng.randint(0, 5)
        lay.pathways.append(_tray(f"Cross {k}", ((x, 735), (x, far)), 2400))
    return lay


def every_route(graph, a, b, rules):
    """Each route from ``a`` to ``b`` that passes no state twice, by trying every move."""
    out = []

    def walk(state, been, nodes, cost):
        if state[0] == b:
            out.append((cost, nodes))
            return
        for e, state2 in moves(graph, state, a, b, 0.0, rules):
            if state2 not in been:
                walk(state2, been | {state2}, (*nodes, state2[0]),
                     cost + edge_cost(e) + rules.extra(e))  # fmt: skip

    walk(start(a), {start(a)}, (a,), Cost())
    return sorted(out)


@pytest.mark.parametrize("seed", range(6))
def test_the_ranked_routes_are_the_cheapest_there_are_in_order(seed):
    lay = grid(seed)
    g, rules = build(lay), Rules(lay)
    want = every_route(g, "rack:A01", "rack:A02", rules)
    assert len(want) > 3
    got = ranked(g, "rack:A01", "rack:A02", 6, rules=rules)
    assert [(r.cost, r.nodes) for r in got] == want[:6]
    assert got[0].nodes == shortest(g, "rack:A01", "rack:A02", rules=rules).nodes
    assert all(verify(r, lay, rules=rules) == [] for r in got)


def test_it_gives_the_routes_there_are_and_no_more():
    f = fixture("X3")
    g = build(f.layout)
    assert len(ranked(g, f.a, f.b, 10)) == len(every_route(g, f.a, f.b, Rules(f.layout))) == 2
    assert ranked(g, f.a, f.b, 1)[0].nodes == shortest(g, f.a, f.b).nodes
    north = frozenset(k for r in ranked(g, f.a, f.b, 2)[1:] for k in r.keys if "North" in k)
    assert len(ranked(g, f.a, f.b, 10, avoid=north)) == 1
    with pytest.raises(RoutingError):
        ranked(g, f.a, f.b, 0)


def test_the_narrative_names_the_routes_that_came_next():
    lay = grid(1)
    g, rules = build(lay), Rules(lay)
    n = explain(g, "rack:A01", "rack:A02", rules=rules, alternatives=3)
    want = [r.nodes for r in ranked(g, "rack:A01", "rack:A02", 4, rules=rules)]
    assert [n.route.nodes, *(x.route.nodes for x in n.alternatives)] == want
    for x in n.alternatives:
        assert x.avoids in n.route.keys and x.avoids not in x.route.keys
    costs = [x.route.cost for x in n.alternatives]
    assert all(p <= q for p, q in itertools.pairwise(costs))


def test_the_example_in_the_docstring_runs():
    got = doctest.testmod(importlib.import_module("ictdesign.routing.ranked"))
    assert got.attempted and not got.failed
