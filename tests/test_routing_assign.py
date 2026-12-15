"""Many cables at once against the approved test catalog (#534, phase 3: F1 to F5)."""

import random
from collections import Counter

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways import conduit
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import fixture

_SIDES = {"North", "South", "C1"}


def _run(f, requests=None, **kw):
    opts = {**f.options, **kw}
    return assign(build(f.layout), f.layout, requests or f.requests, rules=f.make_rules(), **opts)


def _sides(a) -> Counter:
    return Counter(next(iter({e.pathway for e in p.route.edges} & _SIDES), "")
                   for p in a.placed if p.route)  # fmt: skip


def test_f1_the_first_tray_fills_to_its_limit_then_cables_spill_to_the_second():
    a = _run(fixture("F1"))
    north = next(x for x in a.fills if x.key == "pathway:North:1:s1")
    assert north.fill_pct <= north.limit_pct
    assert _sides(a) == Counter({"North": 84, "South": 6})
    # by hand: a 6 x 2 in basket holds 50% of 152.4 x 50.8 mm = 3871 mm2; a Cat 6A cable
    # (7.62 mm) is 45.6 mm2, so 84 fit (3830 mm2) and the 85th would not (3876 mm2)
    area = 152.4 * 50.8 * 0.5
    one = 3.141592653589793 * 7.62**2 / 4
    assert int(area // one) == 84
    # the first 84 in the stated order take the shorter North tray
    assert all("North" in {e.pathway for e in p.route.edges} for p in a.placed[:84])


def test_f2_fill_under_a_project_limit_but_stacked_too_deep_is_infeasible_and_says_so():
    a = _run(fixture("F2"))
    bad = [p for p in a.placed if p.route is None]
    assert len(bad) == 7 and all(p.conflict == ("stacking-depth",) for p in bad)
    assert "would stack 153 mm deep, over 152 mm (at 60.1% fill)" in bad[0].reason
    full = a.fills[0]
    assert full.fill_pct < 70 and full.depth_mm <= 152.4


def test_f3_six_cat6a_fit_a_conduit_and_the_seventh_does_not():
    a = _run(fixture("F3"))
    assert [p.request.name for p in a.placed if p.route is None] == ["C7"]
    assert a.placed[-1].conflict == ("fill",)
    assert conduit.calculate("pvc80", 35, [CableLine.of("cat6a", 6)]).passes
    assert not conduit.calculate("pvc80", 35, [CableLine.of("cat6a", 7)]).passes


def test_f4_two_hundred_cables_spread_evenly_over_two_equal_ways():
    a = _run(fixture("F4"))
    sides = _sides(a)
    assert sum(sides.values()) == 200
    assert abs(sides["North"] - sides["South"]) <= 1  # the stated spread: one cable


def test_f5_nothing_fits_names_an_irreducible_conflicting_rule_set():
    a = _run(fixture("F5"))
    bad = [p for p in a.placed if p.route is None]
    assert len(bad) == 6
    assert {p.conflict for p in bad} == {("fill", "plenum-listing")}
    # dropping either rule alone gives a route: with a plenum cable North takes the rest
    f = fixture("F5")
    plenum = assign(build(f.layout), f.layout, f.requests,
                    rules=f.make_rules(cable_listing="cmp"), **f.options)  # fmt: skip
    assert all(p.route for p in plenum.placed)


def test_the_assignment_is_the_same_whatever_order_the_requests_come_in():
    f = fixture("F1")
    a = _run(f)
    shuffled = list(f.requests)
    random.Random(7).shuffle(shuffled)
    b = _run(f, shuffled)
    assert a.order == b.order and a.stamp == b.stamp


def test_larger_cables_go_first():
    f = fixture("G1")
    reqs = [Request("small", f.a, f.b, CableLine.of("cat6", 1)),
            Request("big", f.a, f.b, CableLine.of("fiber-osp", 1))]  # fmt: skip
    a = assign(build(f.layout), f.layout, reqs)
    assert a.order == ("big", "small")
