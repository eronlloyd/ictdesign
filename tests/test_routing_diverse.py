"""Diverse routes (R8 of #605): shared-risk tags, routes found together, what-if failure.

Catalog rows D1 to D4 (#534) are approved; D5 to D8 (#605) are proposed and tested here as
written, awaiting approval."""

import importlib.util

import pytest

from ictdesign.routing import build, diverse, fail, verify
from ictdesign.routing.catalog import fixture
from ictdesign.routing.diverse import _Flow
from ictdesign.routing.graph import RoutingError
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

HAVE_EXACT = importlib.util.find_spec("ortools") is not None
needs_exact = pytest.mark.skipif(not HAVE_EXACT, reason="the exact extra is not installed")


def pathways(route):
    return tuple(dict.fromkeys(e.pathway for e in route.edges))


def risks(route):
    return {t for e in route.edges for t in e.risks}


def test_edges_carry_their_shared_risks():
    f = fixture("D1")
    g = build(f.layout)
    run = next(e for e in g.edges if e.key == "pathway:North:3")
    assert run.risks == ("room:North corridor", "tray:North:3")
    fit = next(e for e in g.edges if e.key == "fitting:North:v1")
    assert "fitting:North:v1" in fit.risks
    walls = {t for e in g.edges for t in e.risks if t.startswith("wall:")}
    assert walls == {"wall:East room|North corridor", "wall:North corridor|West room",
                     "wall:East room|South corridor", "wall:South corridor|West room"}  # fmt: skip
    drops = [e for e in g.edges if e.kind == "drop"]
    assert all(all(t.startswith("room:") for t in e.risks) for e in drops)


def test_stacked_tiers_share_their_hangers():
    lay = Layout(Floor("Room", rect(0, 0, 12000, 6000), ceiling_mm=3600))
    lay.pathways += [Pathway("Lower", ((500, 2000), (11500, 2000)), 304.8, 2400,
                             product="generic:ladder-12x4"),
                     Pathway("Upper", ((500, 2000), (11500, 2000)), 304.8, 2900,
                             product="generic:ladder-12x4")]  # fmt: skip
    g = build(lay)
    lower = {t for e in g.edges if e.pathway == "Lower" for t in e.risks if "hanger" in t}
    upper = {t for e in g.edges if e.pathway == "Upper" for t in e.risks if "hanger" in t}
    assert lower and lower == upper  # one fallen trapeze takes both tiers down (row D6)


@pytest.mark.parametrize("by", ["edge", "node", "risk"])
def test_d1_a_and_b_feeds_share_no_tray_riser_or_room(by):
    f = fixture("D1")
    g = build(f.layout)
    d = diverse(g, f.a, f.b, by=by)
    assert d.diverse and d.shared == ()
    assert [pathways(r) for r in d.routes] == [("North",), ("South",)]
    assert [r.cost.length_mm for r in d.routes] == [13808, 14808]
    one, two = (risks(r) for r in d.routes)
    ends = {"room:West room", "room:East room"}
    assert one & two == ends  # only the rooms the racks stand in
    for r in d.routes:
        assert verify(r, f.layout) == []


def test_d2_diversity_impossible_names_what_is_shared():
    f = fixture("D2")
    g = build(f.layout)
    d = diverse(g, f.a, f.b, by="risk", exact=HAVE_EXACT)
    assert not d.diverse
    assert [s for s in d.shared if not s.startswith("edge:")] == [
        "fitting:Core tray:v0+North:v3+South:v3", "fitting:Feed tray:v1+North:v0+South:v0",
        "tray:Core tray:1", "tray:Feed tray:1"]  # fmt: skip
    # the best partial: the loop in the middle is split between them
    assert [pathways(r) for r in d.routes] == [("Feed tray", "North", "Core tray"),
                                               ("Feed tray", "South", "Core tray")]  # fmt: skip


def test_d3_spine_to_leaf_links_spread_across_pathways():
    f = fixture("D3")
    g = build(f.layout)
    d = diverse(g, f.a, f.b, n=3)
    assert d.diverse
    assert sorted(pathways(r) for r in d.routes) == [("Tray 1",), ("Tray 2",), ("Tray 3",)]
    with pytest.raises(RoutingError, match="two or more"):
        diverse(g, f.a, f.b, n=1)


def test_d4_remove_one_tray():
    f = fixture("D4")
    g = build(f.layout)
    d = diverse(g, f.a, f.b)
    north, south = d.routes
    x = fail(g, d.routes, "tray:North:3")
    assert x.lost == (north,) and x.cut_off == 0
    assert pathways(x.rerouted[0]) == ("South",)
    assert x.rerouted[0].cost.length_mm == south.cost.length_mm
    # a fire in the north corridor cuts the same route; the west room cuts both, for good
    assert fail(g, d.routes, "room:North corridor").lost == (north,)
    both = fail(g, d.routes, "room:West room")
    assert both.lost == d.routes and both.cut_off == 2


def test_d5_a_trap_topology_still_gives_a_disjoint_pair():
    # s-u-v-t is the shortest way, and taking it first leaves no second way; together the
    # pair s-u-t and s-v-t is found
    f = _Flow(1)
    s, u, v, t = (f.node() for _ in range(4))
    arcs = {(s, u): 1, (u, v): 1, (v, t): 1, (s, v): 5, (u, t): 5}
    ids = {k: f.arc(*k, 1, (w,)) for k, w in arcs.items()}
    assert f.run(s, t, 2) == 2
    used = {k for k, i in ids.items() if f.cap[i] == 0}
    assert used == {(s, u), (u, t), (s, v), (v, t)}  # the shortcut u-v is cancelled


def test_d6_tiers_on_one_hanger_are_not_diverse():
    lay = Layout(Floor("Room", rect(0, 0, 12000, 6000), ceiling_mm=3600))
    cab = rack_type("generic-cabinet-42u-600x1070")
    for name, x in (("A", 1200), ("B", 10200)):
        lay.place(Rack(cab, name=name), x, 1465)
    lay.pathways += [Pathway("Front", ((500, 1750), (11500, 1750)), 304.8, 2400,
                             product="generic:ladder-12x4"),
                     Pathway("Back", ((500, 2250), (11500, 2250)), 304.8, 2400,
                             product="generic:ladder-12x4")]  # fmt: skip
    g = build(lay)
    d = diverse(g, "rack:A", "rack:B", by="risk")
    assert d.diverse  # side by side on their own hangers
    edge_only = diverse(g, "rack:A", "rack:B", by="edge")
    assert [pathways(r) for r in edge_only.routes] == [("Back",), ("Front",)] or [
        pathways(r) for r in edge_only.routes] == [("Front",), ("Back",)]  # fmt: skip


@needs_exact
@pytest.mark.parametrize(("id_", "n"), [("D1", 2), ("D2", 2), ("D3", 3)])
def test_d7_the_flow_matches_the_exact_model(id_, n):
    f = fixture(id_)
    g = build(f.layout)
    flow = diverse(g, f.a, f.b, n=n, by="edge", exact=False)
    exact = diverse(g, f.a, f.b, n=n, by="edge", exact=True)
    assert (flow.method, exact.method) == ("flow", "exact")
    assert sum(r.cost.length_mm for r in flow.routes) == sum(r.cost.length_mm for r in exact.routes)
    assert flow.shared == exact.shared


@needs_exact
def test_d8_no_pair_free_of_shared_risk_shares_the_fewest():
    f = fixture("D2")
    g = build(f.layout)
    d = diverse(g, f.a, f.b, by="risk", exact=True)
    assert d.method == "exact" and d.note == ""
    assert len([s for s in d.shared if not s.startswith("edge:")]) == 4


def test_without_the_solver_the_fallback_says_so(monkeypatch):
    import importlib.util as iu

    monkeypatch.setattr(iu, "find_spec", lambda name: None)
    f = fixture("D1")
    d = diverse(build(f.layout), f.a, f.b, by="risk")
    assert d.method == "flow" and "No exact solver" in d.note and d.diverse
    with pytest.raises(RoutingError, match="OR-Tools"):
        diverse(build(f.layout), f.a, f.b, by="risk", exact=True)


def test_the_same_request_gives_the_same_routes():
    f = fixture("D1")
    a = diverse(build(f.layout), f.a, f.b)
    b = diverse(build(f.layout), f.a, f.b)
    assert [r.stamp for r in a.routes] == [r.stamp for r in b.routes]


def test_errors():
    f = fixture("D1")
    g = build(f.layout)
    with pytest.raises(RoutingError, match="one of edge"):
        diverse(g, f.a, f.b, by="tray")
    with pytest.raises(RoutingError, match="no pathway"):
        diverse(g, f.a, "rack:NOPE")
