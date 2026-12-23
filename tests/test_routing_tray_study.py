"""Tray studies (#969): assemblies on given routes, stacked tray tiers, and moving quantities."""

import dataclasses
import math

import pytest

from ictdesign.cabling.assemblies import assembly
from ictdesign.cabling.cables import CableLine
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.components import WATERFALL_LIP_MM, components
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.branch_views import branch_diagram, branch_plan, tray_node_plan
from ictdesign.routing.branches import branches, end_limit_pct, worst
from ictdesign.routing.catalog import _cab, _room, _tray, hall
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.tray_study import (
    Load,
    TrayAssembly,
    TrayRoute,
    compare,
    tray_nodes,
    tray_study,
)
from ictdesign.routing.verify import verify
from ictdesign.spaces.keys import rack_key

CAT = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1), 12.0)
TRUNK = TrayAssembly("Trunk", CableLine.custom(10.7, 1), 12.0, grip_od_mm=50.8)
ROUTES = [TrayRoute("near", "R000", "R100"), TrayRoute("far", "R000", "R102")]
LOADS = [Load("Cat 6A", "near", 60), Load("Cat 6A", "far", 90), Load("Trunk", "far", 2)]


def _faced(rows, racks):
    """The catalog's hall with every rack's front at the lip of its tray's waterfall."""
    lay = hall(rows, racks)
    tray = {w.name: w for w in lay.pathways}
    for p in lay.racks:
        w = tray[f"Row {rack_key(lay, p)[6]}"]
        p.y_mm = w.points[0][1] + w.width_mm / 2 + WATERFALL_LIP_MM - (p.box_mm[3] - p.box_mm[1])
    return lay


@pytest.fixture(scope="module")
def study():
    return tray_study(_faced(2, 3), [CAT, TRUNK], ROUTES, LOADS)


def _loop():
    """Racks L and R joined by two trays, one north and one south, round a ring."""
    lay = _room(12000, 9000)
    _cab(lay, "L", 700, 3965)
    _cab(lay, "R", 9700, 3965)
    ring = ((1000, 1500), (10000, 1500), (10000, 7500), (1000, 7500))
    for name, p, q in (("North", 0, 1), ("East", 1, 2), ("South", 3, 2), ("West", 0, 3)):
        lay.pathways.append(_tray(name, (ring[p], ring[q]), 2400))
    return lay


def test_nodes_are_the_ends_of_sections_and_fittings():
    g = build(hall(2, 3))
    nodes = tray_nodes(g)
    assert list(nodes) == list(range(1, len(nodes) + 1))
    kinds = [n.kind for n in nodes.values()]
    assert kinds[-6:] == ["drop"] * 6 and set(kinds[:-6]) == {"port", "joint"}
    ends = {n for e in g.edges if e.kind == "fitting" for n in (e.a, e.b)}
    assert ends <= {n.id for n in nodes.values()}


def test_every_rack_has_one_node_at_its_waterfall_after_the_tray_ends():
    lay = hall(2, 3)
    nodes = tray_nodes(build(lay))
    falls = {n: x for n, x in nodes.items() if x.kind == "drop"}
    assert [x.id.split("@")[0] for x in falls.values()] == [
        f"rack:R{r}0{k}" for r in range(2) for k in range(3)
    ]
    edges = {c.mount: c.points[0][:2] for c in components(lay) if c.kind == "waterfall"}
    for x in falls.values():
        assert x.at[:2] == tuple(round(v) for v in edges[x.id.split("@")[0]])
    # a rack more leaves the numbers of the tray ends as they were
    more = tray_nodes(build(hall(2, 2)))
    ends = {n: x.id for n, x in nodes.items() if x.kind != "drop"}
    assert {n: x.id for n, x in more.items() if x.kind != "drop"} == ends


def test_a_route_goes_by_a_waterfall_or_drops_there():
    g = build(hall(2, 3))
    at = {x.id.split("@")[0]: n for n, x in tray_nodes(g).items() if x.kind == "drop"}
    plain, by, own = tray_study(
        hall(2, 3),
        [CAT],
        [
            TrayRoute("plain", "R000", "R102"),
            TrayRoute("by", "R000", "R102", (at["rack:R101"],)),
            TrayRoute("own", "R000", "R102", (at["rack:R000"], at["rack:R102"])),
        ],
        graph=g,
    ).routes.values()
    assert plain.nodes == by.nodes == own.nodes
    with pytest.raises(RoutingError, match="no tray leads on"):  # it is past the end of the way
        tray_study(hall(2, 3), [CAT], [TrayRoute("x", "R000", "R101", (at["rack:R102"],))], graph=g)


def test_a_rack_off_the_edge_of_its_tray_is_a_problem():
    ways, loads = [TrayRoute("r", "R000", "R002")], [Load("Cat 6A", "r", 10)]
    lay = _faced(1, 3)
    assert tray_study(lay, [CAT], ways, loads).problems() == []
    lay.pathways = [
        dataclasses.replace(w, points=tuple((x, y - 200) for x, y in w.points))
        for w in lay.pathways
    ]
    got = tray_study(lay, [CAT], ways, loads).problems()
    assert len(got) == 2 and all("behind the front of" in p for p in got)


def test_a_route_with_no_nodes_is_the_engines_own(study):
    a = assign(study.graph, study.layout, [Request("x", "rack:R000", "rack:R102", CAT.cable)])
    assert study.routes["far"].nodes == a.route("x").nodes
    for r in study.routes.values():
        assert verify(r, study.layout) == []


def test_a_route_goes_by_the_nodes_given_whether_numbered_or_named():
    lay = _loop()
    g = build(lay)
    nodes = tray_nodes(g)
    on = {name: [n for n, x in nodes.items() if x.pathway == name] for name in ("North", "South")}
    got = {}
    for name, via in on.items():
        ways = [TrayRoute("n", "L", "R", (via[0],)), TrayRoute("id", "L", "R", (nodes[via[0]].id,))]
        s = tray_study(lay, [CAT], ways, graph=g)
        assert s.routes["n"].nodes == s.routes["id"].nodes
        assert nodes[via[0]].id in s.routes["n"].nodes
        assert verify(s.routes["n"], lay) == []
        got[name] = {e.pathway for e in s.routes["n"].edges if e.kind == "run"}
    assert "South" not in got["North"] and "North" not in got["South"]


def test_routes_that_cannot_be_followed_say_why(study):
    lay, cables = study.layout, [CAT]
    for via, why in (((99,), "no tray node 99"), (("nowhere",), "no tray node nowhere"),
                     ((8, 3), "no tray leads on from 8 to 3")):  # fmt: skip
        with pytest.raises(RoutingError, match=why):
            tray_study(lay, cables, [TrayRoute("bad", "R000", "R101", via)])
    with pytest.raises(RoutingError, match="rack:NOPE has no tray"):
        tray_study(lay, cables, [TrayRoute("bad", "R000", "NOPE")])
    with pytest.raises(RoutingError, match="Two routes"):
        tray_study(lay, cables, [ROUTES[0], ROUTES[0]])
    with pytest.raises(RoutingError, match="Two assemblies"):
        tray_study(lay, [CAT, CAT], ROUTES)
    with pytest.raises(RoutingError, match="no assembly Coax"):
        tray_study(lay, cables, ROUTES, [Load("Coax", "near", 1)])
    with pytest.raises(RoutingError, match="no tray tier 2"):
        tray_study(lay, cables, ROUTES, [Load("Cat 6A", "near", 1, 2)])


def test_an_assembly_brings_its_cable_and_length():
    cord = TrayAssembly.of(assembly("cat6a-8p8c-3m"), name="Cord")
    assert (cord.cable.cable_type, cord.length_m, cord.cable.label) == ("cat6a", 3.0, "Cord")
    with pytest.raises(RoutingError, match="give its od_mm"):
        TrayAssembly.of(assembly("mpo12-trunk-om4-15m"))
    with pytest.raises(RoutingError, match="narrower than"):
        TrayAssembly.of(assembly("mpo12-trunk-om4-15m"), 3.0, grip_od_mm=2.0)


def test_one_level_measures_as_the_branches_of_an_assignment(study):
    lay = study.layout
    bare = tray_study(lay, [CAT], ROUTES, LOADS[:2])
    reqs = [Request(r.name, f"rack:{r.a}", f"rack:{r.b}",
                    CableLine.of("cat6a", n, label="Cat 6A"))
            for r, n in zip(ROUTES, (60, 90), strict=True)]  # fmt: skip
    tree = branches(assign(study.graph, lay, reqs), lay, "R000")
    assert bare.branches("R000").rows() == tree.rows()


def test_levels_are_each_judged_and_drawn_over_the_tray_together(study):
    two = study.add_tier().move("Cat 6A", 30, route="far", to_tier=2)
    b = next(b for b in two.branches("R000").branches if b.pathway == "Row 1")
    s = b.steps[0]
    assert b.tiers == 2
    each = math.pi / 4 * CAT.cable.od_mm**2 / 30000 * 100
    trunk = math.pi / 4 * 10.7**2 / 30000 * 100
    assert s.tiers[0].fill_pct == pytest.approx(120 * each + 2 * trunk, abs=0.02)
    assert s.tiers[1].fill_pct == pytest.approx(30 * each, abs=0.02)
    assert s.fill_pct == pytest.approx((s.tiers[0].fill_pct + s.tiers[1].fill_pct) / 2, abs=0.02)
    assert sum(v.shares[0].count for v in s.tiers) == 150 == s.shares[0].count


def test_changes_keep_every_cable(study):
    def total(s):
        return {c: sum(s.quantity(c, r) for r in s.routes) for c in s.assemblies}

    up = study.add_tier("far")
    assert study.tiers == {"near": 1, "far": 1} and up.tiers == {"near": 1, "far": 2}
    moved = up.move("Cat 6A", 40, route="far", to_tier=2)
    assert (moved.quantity("Cat 6A", "far", 1), moved.quantity("Cat 6A", "far", 2)) == (50, 40)
    even = up.add_tier("far").put("Cat 6A", "far", 92).spread("far")
    assert [even.quantity("Cat 6A", "far", v) for v in (1, 2, 3)] == [31, 31, 30]
    assert total(moved) == total(up) == total(study) == total(moved.remove_tier("far"))
    assert moved.remove_tier("far").loads == study.loads
    with pytest.raises(RoutingError, match="one tray tier"):
        study.remove_tier("near")
    with pytest.raises(RoutingError, match="has 90 of Cat 6A"):
        study.move("Cat 6A", 91, route="far")
    with pytest.raises(RoutingError, match="does not join the racks"):
        study.move("Cat 6A", 1, route="far", to_route="near")
    with pytest.raises(RoutingError, match="no route up"):
        study.add_tier("up")
    with pytest.raises(RoutingError, match="whole number"):
        study.put("Cat 6A", "far", -1)


def test_a_shared_tray_keeps_the_levels_of_any_route_on_it(study):
    assert set(study.add_tier("near").stacks.values()) == {2}
    assert study.add_tier("far").add_tier("near").remove_tier("near").stacks["Row 0"] == 2


def test_moving_to_another_route_moves_the_fill():
    lay = _loop()
    nodes = tray_nodes(build(lay))
    first = {x.pathway: n for n, x in reversed(nodes.items())}
    s = tray_study(lay, [CAT], [TrayRoute("N", "L", "R", (first["North"],)),
                                TrayRoute("S", "R", "L", (first["South"],))],
                   [Load("Cat 6A", "N", 100)])  # fmt: skip
    after = s.move("Cat 6A", 40, route="N", to_route="S")
    rows = {r["pathway"]: r for r in compare(s, after)}
    assert (rows["North"]["before_cables"], rows["North"]["after_cables"]) == (100, 60)
    assert (rows["South"]["before_cables"], rows["South"]["after_cables"]) == (0, 40)
    assert rows["South"]["change_pct"] == rows["South"]["after_pct"] > 0


def test_the_grip_of_a_pulled_assembly_lowers_the_limit(study):
    """A 50.8 mm grip needs 67.7 mm over the cables of a 100 mm tray: 16.1% fill at most."""
    limit = 50 * (1 - 4 / 3 * 50.8 / 100)
    assert end_limit_pct(300, 100, 50.8) == pytest.approx(limit)
    row = next(f for f in study.fills() if f.pathway == "Row 1")
    assert (row.limited_by, row.status) == ("Trunk", "over")
    assert row.limit_pct == pytest.approx(limit, abs=0.01) and limit < row.fill_pct < 50
    assert any("grip on Trunk" in p for p in study.problems())
    apart = study.add_tier("far").move("Trunk", 2, route="far", to_tier=2)
    assert apart.problems() == []
    assert "over" not in {worst(b) for b in apart.branches("R000").branches}
    svg = to_svg(branch_plan(study.layout, study.branches("R000")))
    assert "OVER the 16.1% limit for a pulling grip" in svg


def test_a_grip_in_a_tray_too_low_or_a_conduit():
    assert end_limit_pct(300, 50, 50.8) == 0 == end_limit_pct(60, 100, 50.8)
    assert end_limit_pct(100, 100, 30, conduit=True) == pytest.approx(84)
    assert end_limit_pct(30, 30, 30, conduit=True) == 0


def test_the_worst_stretch_counts_before_the_fullest():
    """The trunk leaves the row's fullest stretch out: fuller, but within its own limit."""
    s = tray_study(hall(1, 3), [CAT, TRUNK],
                   [TrayRoute("a", "R000", "R001"), TrayRoute("b", "R001", "R002")],
                   [Load("Cat 6A", "a", 140), Load("Cat 6A", "b", 120),
                    Load("Trunk", "b", 1)])  # fmt: skip
    (row,) = s.fills()
    assert (row.status, row.limited_by, dict(row.loads)["Cat 6A"]) == ("over", "Trunk", 120)


def test_fixed_lengths_leave_slack_or_fall_short(study):
    rows = study.lengths()
    assert [(r["assembly"], r["route"], r["quantity"]) for r in rows] == [
        ("Cat 6A", "far", 90), ("Cat 6A", "near", 60), ("Trunk", "far", 2)]  # fmt: skip
    for r in rows:
        assert r["spare_m"] == pytest.approx(12 - study.routes[r["route"]].length_mm / 1000,
                                             abs=0.01)  # fmt: skip
    short = TrayAssembly("Cat 6A", CAT.cable, 2.0)
    bulk = TrayAssembly("Bulk", CAT.cable)
    s = tray_study(study.layout, [short, bulk], ROUTES,
                   [Load("Cat 6A", "far", 1), Load("Bulk", "far", 1)])  # fmt: skip
    assert [r["assembly"] for r in s.lengths()] == ["Cat 6A"]
    assert len(s.problems()) == 1 and "too short for route far" in s.problems()[0]


def test_a_cable_bent_too_tightly_is_reported(study):
    stiff = TrayAssembly("Stiff", CableLine.custom(20, 1, min_bend_radius_mm=900))
    s = tray_study(study.layout, [stiff], ROUTES, [Load("Stiff", "far", 1)])
    assert any("bend radius of 900 mm" in p for p in s.problems())


def test_a_level_reads_as_an_assignment(study):
    two = study.add_tier("far").move("Cat 6A", 30, route="far", to_tier=2)
    a = two.assignment(2)
    assert [p.request.cable.count for p in a.placed] == [30]
    assert {f.pathway for f in a.fills} == {"Row 0", "Spine", "Row 1"}


def test_the_drawings_show_every_level(study):
    two = study.add_tier("far").move("Cat 6A", 30, route="far", to_tier=2)
    tree = two.branches("R000")
    for d in (branch_plan(study.layout, tree), branch_diagram(tree)):
        svg = to_svg(d)
        assert svg.count("Tray tier 2: 30 cables") == len(tree.branches)
    assert "× 2 tray tiers" in to_svg(branch_diagram(tree))


def test_the_node_plan_numbers_every_node(study):
    nodes = tray_nodes(study.graph)
    svg = to_svg(tray_node_plan(study.layout, nodes))
    for n in nodes:
        assert f">{n}<" in svg
    assert "Waterfall node: over a rack" in svg


def _phased():
    """60 Cat 6A near and 90 far in phase 1; phase 2 adds 30 far, then phase 3 pulls a trunk."""
    loads = [
        Load("Cat 6A", "near", 60),
        Load("Cat 6A", "far", 90),
        Load("Cat 6A", "far", 30, phase=2),
        Load("Trunk", "far", 2, phase=3),
    ]
    return tray_study(_faced(2, 3), [CAT, TRUNK], ROUTES, loads)


def test_a_phase_holds_what_it_and_the_ones_before_put_in():
    """The spine is 300 x 100 mm: n Cat 6A fill n x pi/4 x od^2 of its 30,000 mm2."""
    s = _phased()
    assert s.phases == (1, 2, 3)
    one = math.pi / 4 * CAT.cable.od_mm**2 / 30000 * 100
    trunks = 2 * math.pi / 4 * 10.7**2 / 30000 * 100
    rows = {r["phase"]: r for r in s.by_phase() if r["pathway"] == "Spine"}
    assert [rows[p]["cables"] for p in (1, 2, 3, None)] == [150, 180, 182, 182]
    for p, fill in {1: 150 * one, 2: 180 * one, 3: 180 * one + trunks}.items():
        assert rows[p]["fill_pct"] == pytest.approx(fill, abs=0.01)
    assert rows[None]["fill_pct"] == rows[3]["fill_pct"]
    assert s.quantity("Cat 6A", "far") == 120 and s.quantity("Cat 6A", "far", phase=2) == 30


def test_only_the_phase_that_pulls_a_trunk_needs_room_for_its_grip():
    s = _phased()
    limits = {p: next(f for f in s.fills(phase=p) if f.pathway == "Spine") for p in (1, 2, 3)}
    assert limits[1].limit_pct == limits[2].limit_pct == 50 and not limits[2].limited_by
    assert limits[3].limit_pct < 50 and limits[3].limited_by == "Trunk"
    # the trunk in first, and the cords laid over it later: no grip passes them
    early = s.move("Trunk", 2, route="far", phase=3, to_phase=1)
    last = next(f for f in early.fills(phase=2) if f.pathway == "Spine")
    assert last.limit_pct == 50 and last.cables == 182
    worst_case = next(f for f in early.fills() if f.pathway == "Spine")
    assert worst_case.limited_by == "Trunk"
    # the tree of each phase agrees with its fills
    for p in (1, 2, 3, None):
        tree = s.branches("R000", phase=p)
        spine = next(b for b in tree.branches if b.pathway == "Spine")
        row = next(f for f in s.fills(phase=p) if f.pathway == "Spine")
        assert spine.steps[0].tiers[0].fill_pct == pytest.approx(row.fill_pct, abs=0.01)


def test_changes_keep_the_phase():
    s = _phased().add_tier("far")
    even = s.spread("far")
    assert [even.quantity("Cat 6A", "far", v, 2) for v in (1, 2)] == [15, 15]
    back = even.remove_tier("far")
    assert back.loads == _phased().loads
    with pytest.raises(RoutingError, match="from phase 2"):
        s.move("Cat 6A", 31, route="far", phase=2, to_phase=1)


def test_a_phase_before_the_first_is_refused():
    with pytest.raises(RoutingError):
        tray_study(_faced(2, 3), [CAT], ROUTES, [Load("Cat 6A", "near", 1, phase=0)])
