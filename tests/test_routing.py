"""The routing engine against the approved geometric test catalog (#534, phase 1)."""

import itertools
import json
import math
import os
import subprocess
import sys

import pytest

from ictdesign.pathways.components import components
from ictdesign.routing import ALGORITHM_VERSION, Cost, RoutingError, build, iso, plan, shortest
from ictdesign.routing.catalog import Fixture, fixture, ids
from ictdesign.routing.graph import Edge


def _route(f: Fixture):
    return shortest(build(f.layout), f.a, f.b, slack_mm=f.slack_mm)


def _rounding(r) -> float:
    """The most whole-mm rounding can move a route's length: half a mm an edge."""
    return len(r.edges) / 2


def test_g1_one_straight_tray():
    r = _route(fixture("G1"))
    run, drop = 6300 - 1300, 2400 - 2000  # center to center; tray underside to cabinet top
    assert r.length_mm == run + 2 * drop + 2 * 3000
    assert r.rise_mm == 2 * drop and r.turns == ()
    assert r.keys == ("rack:A01", "pathway:Tray:1:s1", "pathway:Tray:1:s2", "rack:A02")


def test_g2_trays_crossing_at_different_heights_do_not_connect():
    f = fixture("G2")
    g = build(f.layout)
    assert not any("Tray X" in e.key and "Tray Y" in e.key for e in g.edges)
    with pytest.raises(RoutingError, match="No pathway route joins rack:A01 and rack:B01"):
        shortest(g, f.a, f.b)


def test_g3_the_crossing_with_a_vertical_tee_routes_through_it():
    f = fixture("G3")
    tee = next(c.key for c in components(f.layout) if c.kind == "vertical-tee")
    r = _route(f)
    assert tee in r.keys and any(k.startswith("riser:") for k in r.keys)
    assert r.rise_mm == (2400 - 2000) + (3300 - 2000) + (3300 - 2400)
    reach, radius = 355.6, 304.8 + 101.6 / 2  # a 12x4 ladder's vertical sweep, centerline
    bend = 2 * (reach - radius) + radius * math.pi / 2
    riser = (3300 + 50.8 - reach) - (2400 + 50.8 + reach)
    hand = (7700 - reach) + bend + riser + bend + (5335 - reach) + 400 + 1300
    assert abs(r.length_mm - hand) <= _rounding(r)


def test_g4_a_sweep_is_measured_along_its_arc():
    r = _route(fixture("G4"))
    (sweep,) = [e for e in r.edges if e.kind == "fitting"]
    centerline = 304.8 + 304.8 / 2
    assert sweep.turn_deg == 90 and sweep.radius_mm == 305
    assert sweep.length_mm == round(centerline * math.pi / 2)
    corner = 2 * centerline  # what the corner would add
    hand = 7700 + 5335 - corner + centerline * math.pi / 2 + 2 * 400
    assert abs(r.length_mm - hand) <= _rounding(r)


def test_g5_a_tray_short_of_a_cabinet_drops_at_its_end():
    f = fixture("G5")
    r = _route(f)
    g = build(f.layout)
    first = g.nodes[r.nodes[1]]
    assert first.at[:2] == (1300, 2190)  # the tray's end, 120 mm short of A01's front
    assert any(c.kind == "waterfall" and c.mount == "rack:A01" and c.points[0][:2] == (1300, 2190)
               for c in components(f.layout))  # fmt: skip


def test_g6_cables_stay_on_the_telecom_tier():
    f = fixture("G6")
    g = build(f.layout)
    assert {e.pathway for e in g.edges} == {"Data"}
    assert {e.pathway for e in _route(f).edges} == {"Data"}


def test_g7_the_cheaper_of_raised_floor_and_overhead_wins():
    f = fixture("G7")
    r = _route(f)
    assert {e.pathway for e in r.edges} == {"Underfloor"}
    f.layout.pathways[:] = [w for w in f.layout.pathways if w.name == "Overhead"]
    over = _route(f)
    assert {e.pathway for e in over.edges} == {"Overhead"}
    assert r.cost < over.cost and r.length_mm == 7600


def test_g9_a_gap_within_snap_joins_and_a_wider_one_does_not():
    r = _route(fixture("G9"))
    assert "fitting:Tray A:v1+Tray B:v0" in r.keys
    with pytest.raises(RoutingError, match="No pathway route"):
        _route(fixture("G9b"))


def test_x1_shuffled_input_gives_identical_output():
    a, b = fixture("X0"), fixture("X1")
    ga, gb = build(a.layout), build(b.layout)
    assert json.dumps(ga.data()) == json.dumps(gb.data())
    assert ga.stamp == gb.stamp
    ra, rb = _route(a), _route(b)
    assert (ra.nodes, ra.edges, ra.cost, ra.stamp) == (rb.nodes, rb.edges, rb.cost, rb.stamp)


def test_x2_moving_a_rack_a_tenth_of_a_mm_changes_the_stamp_not_the_route():
    a, b = fixture("X0"), fixture("X2")
    ra, rb = _route(a), _route(b)
    assert ra.nodes == rb.nodes and ra.cost == rb.cost
    assert ra.stamp != rb.stamp


def test_x3_equal_cost_paths_break_ties_by_node_ids():
    f = fixture("X3")
    r = _route(f)
    north = [w for w in f.layout.pathways if w.name != "South"]
    south = [w for w in f.layout.pathways if w.name != "North"]
    f.layout.pathways[:] = south
    other = _route(f)
    assert r.cost == other.cost  # a true tie
    assert r.nodes < other.nodes  # broken by the node ids, the last part of the order
    assert {e.pathway for e in r.edges} >= {"North"}
    f.layout.pathways[:] = north[::-1] + [w for w in south if w.name == "South"]
    assert _route(f).nodes == r.nodes  # and the same however the pathways are ordered


def test_x4_the_same_result_under_any_hash_seed():
    code = ("from ictdesign.routing import build, shortest\n"
            "from ictdesign.routing.catalog import fixture\n"
            "f = fixture('X0')\n"
            "r = shortest(build(f.layout), f.a, f.b)\n"
            "print(r.stamp, '|'.join(r.nodes))\n")  # fmt: skip
    out = set()
    for seed in ("0", "1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out.add(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                               text=True, check=True).stdout)  # fmt: skip
    assert len(out) == 1


def test_no_u_turn_inside_a_fitting_and_no_route_through_a_rack():
    f = fixture("X0")
    g = build(f.layout)
    for target in ("rack:B04", "rack:MDA", "rack:A04"):
        r = shortest(g, "rack:A01", target)
        fittings = [e.key for e in r.edges if e.kind == "fitting"]
        assert all(a != b for a, b in itertools.pairwise(fittings))
        assert all(g.nodes[n].kind != "rack" for n in r.nodes[1:-1])


def test_cost_order_and_addition():
    assert Cost(violations=1) > Cost(cost_mm=10**9)
    assert Cost(1, 2, 3, 4, 5, 6) + Cost(1, 1, 1, 1, 1, 1) == Cost(2, 3, 4, 5, 6, 7)


def test_edges_are_canonical_and_route_points_are_continuous():
    f = fixture("X0")
    g = build(f.layout)
    assert all(e.a < e.b for e in g.edges)
    assert list(g.nodes) == sorted(g.nodes)
    r = _route(f)
    pts = r.points()
    assert pts[0] == g.nodes[f.a].at and pts[-1] == g.nodes[f.b].at
    assert all(isinstance(v, int) for p in pts for v in p)
    assert isinstance(r.edges[0], Edge) and ALGORITHM_VERSION == 1


def test_unknown_rack():
    f = fixture("G1")
    with pytest.raises(RoutingError, match="rack:Z99 has no pathway"):
        shortest(build(f.layout), "rack:Z99", f.b)


def test_every_fixture_draws_in_plan_and_isometric():
    for i in ids():
        f = fixture(i)
        g = build(f.layout)
        try:
            rs = [shortest(g, f.a, f.b, slack_mm=f.slack_mm)]
        except RoutingError:
            rs = []
        assert plan(f.layout, g, rs).items and iso(g, rs, title=f.title).items


def test_unknown_fixture():
    with pytest.raises(Exception, match="No routing fixture 'Q1'"):
        fixture("Q1")
