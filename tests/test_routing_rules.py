"""The routing engine's rules and narrative against the approved test catalog (#534, phase 2)."""

import dataclasses
import json

import pytest

from ictdesign.routing import Barrier, RoutingError, build, explain, shortest
from ictdesign.routing.catalog import fixture
from ictdesign.routing.rules import Rules, _apart, _strips, rule_rows


def _ways(r) -> list[str]:
    return sorted({e.pathway for e in r.edges})


def _route(f, **kw):
    return shortest(build(f.layout), f.a, f.b, rules=f.make_rules(**kw))


def test_with_no_rules_the_loop_takes_the_north_tray():
    f = fixture("S3")
    assert _ways(shortest(build(f.layout), f.a, f.b)) == ["East", "North", "West"]


def test_s1_a_shared_tray_without_a_divider_is_ruled_out_and_with_one_allowed():
    f = fixture("S1")
    assert _ways(_route(f)) == ["East", "South", "West"]
    north = next(w for w in f.layout.pathways if w.name == "North")
    f.layout.pathways[f.layout.pathways.index(north)] = dataclasses.replace(north, divider=True)
    assert _ways(_route(f)) == ["East", "North", "West"]


def test_s1_with_no_other_way_the_error_names_the_rule():
    f = fixture("S1")
    f.layout.pathways[:] = [w for w in f.layout.pathways if w.name != "South"]
    with pytest.raises(RoutingError, match="North carries power with no divider"):
        _route(f)


def test_s2_a_run_close_to_power_is_penalized_and_reported():
    f = fixture("S2")
    r = _route(f)
    assert _ways(r) == ["East", "South", "West"]
    n = explain(build(f.layout), f.a, f.b, rules=f.make_rules())
    shortest_ = n.alternatives[0]
    assert shortest_.avoids == "nothing" and shortest_.lost_on == "cost_mm"
    penalties = [x for x in shortest_.route.findings if x.rule == "power-separation"]
    assert penalties and all("50 mm from Busway" in x.message for x in penalties)
    # by hand: the North way is 1600 mm shorter (10900 against 9300 mm), but its two runs
    # along the busway (3658 + 2428 = 6086 mm) cost their length again: 6086 - 1600 = 4486
    assert (r.length_mm, shortest_.route.length_mm, shortest_.by) == (10900, 9300, 4486)


def test_s3_the_route_goes_round_a_duct():
    f = fixture("S3")
    rules = f.make_rules()
    r = shortest(build(f.layout), f.a, f.b, rules=rules)
    assert _ways(r) == ["East", "South", "West"]
    assert [(x.rule, x.key) for x in rules.pruned(build(f.layout))] == [
        ("keepout", "pathway:North:1:s1")
    ]


def test_s4_a_tray_under_a_sprinkler_is_a_clearance_problem():
    f = fixture("S4")
    r = _route(f)
    found = [x for x in r.findings if x.action == "problem"]
    assert [x.rule for x in found] == ["sprinkler-clearance"]
    assert "Sprinkler SP1" in found[0].message and r.cost.violations == 1


def test_s5_a_rated_wall_without_a_sleeve_is_a_firestop_problem_and_with_one_is_not():
    f = fixture("S5")
    r = _route(f)
    assert [(x.rule, x.action) for x in r.findings] == [("firestop", "penetration"),
                                                        ("firestop", "problem")]  # fmt: skip
    assert r.cost.penetrations == 1 and r.cost.violations == 1
    wall = dataclasses.replace(f.rules["barriers"][0], sleeves=((4000, 1200),))
    r = _route(f, barriers=(wall,))
    assert [x.action for x in r.findings] == ["penetration"] and r.cost.violations == 0


def test_s6_fewer_penetrations_win_a_tie():
    f = fixture("S6")
    plain = shortest(build(f.layout), f.a, f.b)
    assert "South" in _ways(plain)  # the tie goes south with no wall
    r = _route(f)
    assert "North" in _ways(r) and r.cost.penetrations == 0
    assert r.cost.length_mm == plain.cost.length_mm  # a true tie but for the wall


def test_s7_a_riser_cable_is_kept_out_of_the_plenum_and_a_plenum_cable_is_not():
    f = fixture("S7")
    assert _ways(_route(f)) == ["East", "South", "West"]
    assert _ways(_route(f, cable_listing="cmp")) == ["East", "North", "West"]


def test_s8_an_outside_plant_cable_run_too_far_inside_is_a_problem():
    f = fixture("S8")
    r = _route(f)
    assert [x.rule for x in r.findings] == ["entrance-length"]
    assert "15.24 m" in r.findings[0].message
    assert _route(f, cable_listing="ofnr").findings == ()


def test_n1_the_narrative_lists_rules_pruned_elements_and_alternatives():
    f = fixture("S3")
    g = build(f.layout)
    n = explain(g, f.a, f.b, rules=f.make_rules())
    assert [s for s, *_ in n.rules] == list(rule_rows())
    assert [x.key for x in n.pruned] == ["pathway:North:1:s1"]
    assert n.alternatives[0].lost_on == "pruned" and n.alternatives[0].route is not None
    text = n.text()
    assert "Ruled out: pathway:North:1:s1 runs through the duct Duct D1." in text
    again = explain(g, f.a, f.b, rules=f.make_rules())
    assert again.text() == text  # word for word
    assert json.loads(json.dumps(n.data()))["keys"] == list(n.route.keys)


def test_rules_change_the_stamp():
    f = fixture("S5")
    g = build(f.layout)
    assert shortest(g, f.a, f.b).stamp != shortest(g, f.a, f.b, rules=f.make_rules()).stamp
    wall = Barrier("Wall W1", ((4000, 0), (4000, 8000)), 1.0)
    assert (shortest(g, f.a, f.b, rules=f.make_rules(barriers=(wall,))).stamp
            != shortest(g, f.a, f.b, rules=f.make_rules()).stamp)  # fmt: skip


def test_every_rule_row_has_a_source_and_a_kind():
    rows = rule_rows()
    assert all(r["source"] and r["kind"] in ("hard", "soft", "check") for r in rows.values())


def test_s8_the_length_counts_from_the_point_of_entrance():
    from dataclasses import replace

    from ictdesign.spaces.entrance import EntranceConduit

    f = fixture("S8")
    start = _route(f).points()[0]
    lay = replace(f.layout, entrance=[
        EntranceConduit("EC-1", ((start[0], start[1] - 5000), (start[0], start[1] - 3000))),
        EntranceConduit("EC-2", ((start[0], start[1] - 1000), start[:2]), spare=True),
    ])  # fmt: skip
    (p,) = _route(replace(f, layout=lay)).findings
    assert p.rule == "entrance-length"
    assert "(5 m of it from EC-1's point of entrance to the cabinet)" in p.message
    plain = _route(f)
    near = Rules(lay, cable_listing="osp")
    assert near._from_entrance(plain) == (5000, "EC-1")


def test_power_separation_is_measured_between_the_trays_at_an_angle():
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    # square to the walls, what the boxes gave: 600 mm between sides
    a, b = _strips(((0, 0), (5000, 0)), 150), _strips(((0, 900), (5000, 900)), 150)
    assert _apart(a[0], b[0]) == pytest.approx(600)
    # two parallel trays at 45 degrees, 1,000 mm apart between centerlines: 700 mm between sides
    off = 1000 / 2**0.5
    a = _strips(((0, 0), (4000, 4000)), 150)
    b = _strips(((off, -off), (4000 + off, 4000 - off)), 150)
    assert _apart(a[0], b[0]) == pytest.approx(700)
    assert _apart(a[0], a[0]) == 0

    def found(least_mm):
        lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
        lay.power_separation_mm = least_mm
        lay.pathways += [
            Pathway("Data", ((1000, 1000), (5000, 5000)), 300, 2700),
            Pathway("Power", ((1000 + off, 1000 - off), (5000 + off, 5000 - off)), 300, 2700,
                    service="power"),
        ]  # fmt: skip
        rules = Rules(lay)
        return [x.rule for e in build(lay).edges for x in rules.judge(e)]

    assert found(600) == []  # their boxes overlap, and the trays are 700 mm apart
    assert set(found(800)) == {"power-separation"}
