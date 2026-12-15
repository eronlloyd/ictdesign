"""The one search core (routing.core, #605 R7): its own behavior, and that A* and the chain
shortcut give the routing engine exactly the routes plain Dijkstra gives."""

import math
import random

import pytest

from ictdesign.routing import build, shortest
from ictdesign.routing import search as search_module
from ictdesign.routing.catalog import fixture, ids
from ictdesign.routing.core import search
from tests.test_routing_verify import _hall, _two_ways


def _line(graph):
    return lambda s, c: [(t, c + w, (s, t)) for t, w in graph.get(s, ())]


def test_equal_labels_settle_in_the_order_they_were_reached():
    graph = {"a": [("x", 1), ("y", 1)], "x": [("z", 1)], "y": [("z", 1)]}
    found = search([("a", 0)], _line(graph), goal=lambda s: s == "z")
    assert found.path() == ["a", "x", "z"]  # x was reached first; y's way to z is no cheaper


def test_a_key_can_order_ties_by_state():
    graph = {"a": [("y", 1), ("x", 1)], "x": [("z", 1)], "y": [("z", 1)]}
    by_reach = search([("a", 0)], _line(graph), goal=lambda s: s == "z")
    by_name = search([("a", 0)], _line(graph), goal=lambda s: s == "z",
                     key=lambda s, c: (c, s))  # fmt: skip
    assert by_reach.path() == ["a", "y", "z"]
    assert by_name.path() == ["a", "x", "z"]


def test_no_goal_settles_everything_and_keeps_each_step():
    graph = {"a": [("b", 2), ("c", 1)], "c": [("b", 1), ("d", 5)]}
    found = search([("a", 0)], _line(graph))
    assert found.state is None
    assert found.labels == {"a": 0, "b": 2, "c": 1, "d": 6}
    assert found.steps("d") == [("a", ("a", "c")), ("c", ("c", "d"))]


def test_an_unreachable_goal_is_none():
    found = search([("a", 0)], _line({"a": [("b", 1)]}), goal=lambda s: s == "z")
    assert found.state is None


def test_the_bound_keeps_every_edge_at_least_its_share_of_the_chord():
    for i in ids():
        f = fixture(i)
        if f.zones or f.hook_runs:
            continue
        g = build(f.layout)
        k = search_module._slope(g)
        assert 0 <= k <= 1
        for e in g.edges:
            chord = math.dist(g.nodes[e.a].at, g.nodes[e.b].at)
            assert e.length_mm >= k * chord - 1e-9


def _plain(monkeypatch):
    """Route with no A* bound and no chain shortcut: plain Dijkstra on every state."""
    monkeypatch.setattr(search_module, "_bound", lambda graph, b: lambda s, label: label)
    monkeypatch.setattr(search_module, "_chain_nodes", lambda graph: frozenset())


@pytest.mark.parametrize("seed", range(4))
def test_a_star_and_chains_give_the_routes_dijkstra_gives(monkeypatch, seed):
    rnd = random.Random(seed)
    lay = _hall(rnd.randint(2, 4), rnd.randint(3, 8), rnd.choice((700, 800)), seed)
    pairs = [tuple(rnd.sample(build(lay).racks, 2)) for _ in range(12)]
    fast = [shortest(build(lay), a, b) for a, b in pairs]
    _plain(monkeypatch)
    slow = [shortest(build(lay), a, b) for a, b in pairs]
    assert [(r.nodes, r.cost, r.stamp) for r in fast] == [(r.nodes, r.cost, r.stamp) for r in slow]


@pytest.mark.parametrize(
    "fid", [i for i in ids() if not fixture(i).zones and not fixture(i).requests]
)
def test_every_catalog_route_is_the_one_dijkstra_gives(monkeypatch, fid):
    f = fixture(fid)

    def run():
        rules = f.make_rules() if f.rules else None
        try:
            r = shortest(build(f.layout), f.a, f.b, slack_mm=f.slack_mm, rules=rules)
        except Exception as e:
            return str(e)
        return r.nodes, r.cost, r.stamp

    fast = run()
    _plain(monkeypatch)
    assert run() == fast


def test_a_loop_of_tray_with_no_way_off_ends():
    lay = _two_ways(101.6)  # a closed loop of tray: its corners are chains
    g = build(lay)
    assert shortest(g, "rack:A01", "rack:A02").length_mm > 0
