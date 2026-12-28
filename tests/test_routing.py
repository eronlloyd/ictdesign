"""The routing engine against the approved geometric test catalog (#534, phase 1)."""

import itertools
import json
import math
import os
import subprocess
import sys

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.errors import ICTDesignError
from ictdesign.pathways.components import components
from ictdesign.routing import ALGORITHM_VERSION, Cost, RoutingError, build, iso, plan, shortest
from ictdesign.routing.assign import assign
from ictdesign.routing.catalog import Fixture, fixture, ids, turned
from ictdesign.routing.graph import Edge
from ictdesign.spaces.floor import Pathway


def _route(f: Fixture):
    return shortest(build(f.layout), f.a, f.b, slack_mm=f.slack_mm)


WATERFALL_MM = 101.6  # a waterfall's inside radius, data/bend_radius.toml


def _drop(vertical_mm: float, across_mm: float = 304.8 / 2) -> float:
    """What a drop adds to the run by hand, center to center: a quarter sweep across the tray to
    its edge (round a radius of the edge's distance from the centerline, leaving the run that
    far before the rack's center), over the waterfall, then down."""
    sweep = across_mm * math.pi / 2 - across_mm
    return sweep + WATERFALL_MM * math.pi / 2 + vertical_mm - WATERFALL_MM


def _rounding(r) -> float:
    """The most whole-mm rounding can move a route's length: half a mm an edge."""
    return len(r.edges) / 2


def test_g1_one_straight_tray():
    r = _route(fixture("G1"))
    run, drop = 6300 - 1300, 2400 - 2000  # center to center; tray underside to cabinet top
    assert abs(r.length_mm - (run + 2 * _drop(drop) + 2 * 3000)) <= _rounding(r)
    assert r.rise_mm == 2 * drop
    assert r.turns == (
        ("rack:A01", 90, 101),
        ("rack:A01", 90, 152),  # over the waterfall,
        ("rack:A02", 90, 152),
        ("rack:A02", 90, 101),
    )  # sweeps across the tray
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
    # each bend also climbs the half depth from the run (at the tray's underside) to the
    # riser's centerline, where the vertical arm's mouth is
    bend = 2 * (reach - radius) + radius * math.pi / 2 + 101.6 / 2
    riser = (3300 + 50.8 - reach) - (2400 + 50.8 + reach)
    hand = (7700 - reach) + bend + riser + bend + (5335 - reach) + _drop(400) + _drop(1300)
    assert abs(r.length_mm - hand) <= _rounding(r)


def test_g4_a_sweep_is_measured_along_its_arc():
    r = _route(fixture("G4"))
    (sweep,) = [e for e in r.edges if e.kind == "fitting"]
    centerline = 304.8 + 304.8 / 2
    assert sweep.turn_deg == 90 and sweep.radius_mm == 304  # 12 in, rounded down
    assert sweep.length_mm == round(centerline * math.pi / 2)
    corner = 2 * centerline  # what the corner would add
    hand = 7700 + 5335 - corner + centerline * math.pi / 2 + 2 * _drop(400)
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
    rise = 300  # free air from the basket, swept up round the 300 mm to the floor
    assert r.cost < over.cost
    assert abs(r.length_mm - (7000 + 2 * (rise * math.pi / 2 - rise))) <= _rounding(r)


def test_b1_a_bend_tighter_than_the_cable_is_not_taken():
    f = fixture("B1")
    g = build(f.layout)
    copper = shortest(g, f.a, f.b, cable=CableLine.of("cat6a", 1))
    assert round(copper.bend_radius_mm, 2) == 30.48  # 4 x its 7.62 mm OD
    assert copper.tightest_mm == 76  # the 3 in vertical bends, rounded down
    with pytest.raises(RoutingError, match=r"keeps a bend radius of 90 mm; the shortest turns "
                       r"too tightly at fitting:Tray X:r1\+Tray Y:v1:bottom \(76 mm\), "
                       r"fitting:Tray X:r1\+Tray Y:v1:top \(76 mm\)"):  # fmt: skip
        shortest(g, f.a, f.b, bend_radius_mm=90)


def test_a_cable_too_stiff_for_a_4_in_waterfall_is_not_dropped_over_it():
    f = fixture("G1")
    fiber = CableLine.of("fiber-osp", 1)  # 10.5 mm OD x 10 = 105 mm, over a 101.6 mm waterfall
    with pytest.raises(RoutingError, match=r"bend radius of 105 mm.*rack:A01 \(101 mm\)"):
        shortest(build(f.layout), f.a, f.b, cable=fiber)


def test_no_route_takes_a_square_turn():
    lay = fixture("G4").layout
    lay.pathways[0] = Pathway(lay.pathways[0].name, lay.pathways[0].points,
                              product="generic:runway-12", elevation_mm=2400)  # fmt: skip
    g = build(lay)
    corner = next(e for e in g.edges if e.kind == "fitting")
    assert corner.radius_mm == 0  # cable runway's junctions are square
    with pytest.raises(RoutingError, match=r"keeps its cables from square turns.*fitting:Tray:v1"):
        shortest(g, "rack:A01", "rack:B01")


def test_drops_from_under_a_raised_floor_bend_in_free_air():
    r = _route(fixture("G7"))
    assert [t[2] for t in r.turns] == [None, None] and r.tightest_mm is None


def test_g9_a_gap_within_snap_joins_and_a_wider_one_does_not():
    r = _route(fixture("G9"))
    assert {"pathway:Tray A:1:s2", "pathway:Tray B:1:s1"} <= set(r.keys)  # spliced end to end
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


RACK_TO_RACK = [i for i in ids() if not (fixture(i).zones or fixture(i).hook_runs)]


def _outcome(f) -> tuple:
    """What a fixture's routes come to, free of which way it faces: costs, turns, findings."""
    g = build(f.layout)
    if f.requests:
        a = assign(g, f.layout, f.requests, **f.options)
        return tuple((p.request.name, p.route.cost if p.route else p.conflict) for p in a.placed)
    try:
        r = shortest(g, f.a, f.b, slack_mm=f.slack_mm, rules=f.make_rules())
    except RoutingError as e:
        return (str(e),)
    turns = [(e.turn_deg, e.radius_mm) for e in r.edges if e.turn_deg]
    return r.cost, r.length_mm, turns, [(x.rule, x.action, x.key) for x in r.findings]


@pytest.mark.parametrize("fid", RACK_TO_RACK)
def test_m1_a_mirrored_and_turned_fixture_routes_the_same(fid):
    f = fixture(fid)
    assert _outcome(turned(f)) == _outcome(f)


def test_m1_is_the_determinism_hall_turned():
    a, b = fixture("X0"), fixture("M1")
    assert b.layout.pathways[0].points == tuple((y, x) for x, y in a.layout.pathways[0].points)
    assert _outcome(a) == _outcome(b)
    with pytest.raises(ICTDesignError, match="horizontal cabling"):
        turned(fixture("H1"))


def test_m2_an_unreachable_tray_changes_no_route():
    a, b = fixture("X0"), fixture("M2")
    ga, gb = build(a.layout), build(b.layout)
    assert any("Island" in n for n in gb.nodes)  # it is in the graph, joined to nothing
    assert not any("Island" in n for n in ga.nodes)
    for x, y in itertools.combinations(ga.racks, 2):
        ra, rb = shortest(ga, x, y), shortest(gb, x, y)
        assert (ra.nodes, ra.edges, ra.cost) == (rb.nodes, rb.edges, rb.cost)
    assert ga.stamp != gb.stamp


def test_x3_equal_cost_paths_break_ties_by_node_ids():
    f = fixture("X3")
    r = _route(f)
    north = [w for w in f.layout.pathways if w.name != "South"]
    south = [w for w in f.layout.pathways if w.name != "North"]
    f.layout.pathways[:] = north
    by_north = _route(f)
    f.layout.pathways[:] = south
    by_south = _route(f)
    assert by_north.cost == by_south.cost  # a true tie
    assert r.nodes == min(by_north.nodes, by_south.nodes)  # broken by the node ids, the last
    assert by_north.nodes != by_south.nodes  # part of the order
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
    assert pts[0][2] == g.nodes[f.a].at[2] and pts[-1][2] == g.nodes[f.b].at[2]  # rack tops
    assert all(isinstance(v, int) for p in pts for v in p)
    assert isinstance(r.edges[0], Edge) and ALGORITHM_VERSION == 12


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


def test_bends_are_vertices_with_risk_and_loss():
    from ictdesign.routing import bends, loss_db
    from ictdesign.routing.bends import _loss

    f = fixture("B1")
    r = shortest(build(f.layout), f.a, f.b, cable=CableLine.of("cat6a", 1))
    found = bends(r, bend_radius_mm=90, fiber="G.652.D", nm=1550)
    assert [(b.name, b.risk, b.margin_mm) for b in found] == [
        ("B1", "near", 11),  # over the waterfall
        ("B2", "ok", 62),  # the sweep across the tray
        ("B3", "tight", -14),
        ("B4", "tight", -14),
        ("B5", "ok", 62),
        ("B6", "near", 11),
    ]
    assert [b.distance_mm for b in found] == sorted(b.distance_mm for b in found)
    # G.652.D: at most 0.1 dB for 100 turns at 30 mm (1625 nm, the limit at or above 1550)
    assert all(b.loss_db == 0.25 * 0.1 / 100 for b in found)
    assert loss_db(found) == pytest.approx(6 * 0.25 * 0.1 / 100)
    from ictdesign.optical.media import fiber

    assert _loss(fiber("G.652.D"), 20, 90, 1550) == (None, True)  # tighter than specified
    plain = bends(r)  # judged for the cable it was routed for: every bend ok
    assert {b.risk for b in plain} == {"ok"}


def test_bend_marks_are_drawn_by_risk():
    f = fixture("B1")
    g = build(f.layout)
    r = shortest(g, f.a, f.b, cable=CableLine.of("cat6a", 1))
    d = plan(f.layout, g, [r], bend_radius_mm=90)
    styles = [getattr(it, "style", "") for it in d.items]
    assert styles.count("bend-tight") == 2 and styles.count("bend-near") == 2
    assert styles.count("bend-ok") == 2  # the sweeps across the tray
    assert "bend-ok" not in [
        getattr(it, "style", "") for it in plan(f.layout, g, [r], marks=False).items
    ]


def test_crowded_bend_tags_move_clear_with_callouts():
    from ictdesign.draw import Line, Text
    from ictdesign.draw.text import text_width

    f = fixture("B1")
    g = build(f.layout)
    r = shortest(g, f.a, f.b, cable=CableLine.of("cat6a", 1))
    d = iso(g, [r], layout=f.layout, bend_radius_mm=90)
    tags = [it for it in d.items if isinstance(it, Text) and it.style.startswith("bend-")]
    assert len(tags) == 6

    def box(t):
        w = text_width(t.text, t.size)
        x0 = t.x if t.anchor == "start" else t.x - w if t.anchor == "end" else t.x - w / 2
        return x0, t.y - t.size / 2, x0 + w, t.y + t.size / 2

    boxes = [box(t) for t in tags]
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                   for a, b in itertools.combinations(boxes, 2))  # fmt: skip
    callouts = [it for it in d.items if isinstance(it, Line) and it.style.endswith("-callout")]
    assert callouts  # the waterfall and the sweep at each rack are too close for both tags


def test_routes_stay_inside_a_named_pathway_system():
    from ictdesign.pathways import systems as ps

    f = fixture("G7")
    ps.create(f.layout, "Overhead system", ["Overhead"])
    ps.create(f.layout, "Underfloor system", ["Underfloor"])
    free = _route(f)
    a, b = free.a, free.b
    over = shortest(build(f.layout, system="Overhead system"), a, b)
    under = shortest(build(f.layout, system="Underfloor system"), a, b)
    assert {e.pathway for e in over.edges} == {"Overhead"}
    assert (under.keys, under.length_mm) == (free.keys, free.length_mm)
    assert build(f.layout, system="Overhead system").stamp != build(f.layout).stamp
    with pytest.raises(ps.SystemError):
        build(f.layout, system="Nope")
