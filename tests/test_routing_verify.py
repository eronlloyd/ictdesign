"""The independent route checker (routing.verify) on every catalog route, and the first property
tests of the engine (#604, R3): on seeded random halls, every route passes the checker, a to b
costs what b to a costs, and the stamp ignores the order the layout was built in."""

import dataclasses

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import RoutingError, build, shortest
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _cab, _room, _tray, fixture, hall, ids
from ictdesign.routing.verify import verify, verify_assignment

# What the checker found in the catalog on its first run (2026-12-14), each a defect in the
# engine, fixed in ALGORITHM_VERSION 2: S1 took a square corner where a shared tray met telecom
# trays with no fitting, B1's vertical bend was shorter than the way between its mouths, and
# G5's drop off an end waterfall landed 18 mm in front of the cabinet. A new finding goes here
# as a strict expected failure until it is fixed.
FOUND: dict[str, str] = {}


def _routes():
    out = []
    for i in ids():
        f = fixture(i)
        if f.zones or f.hook_runs:
            continue
        marks = [pytest.mark.xfail(reason=FOUND[i], strict=True)] if i in FOUND else []
        out.append(pytest.param(i, marks=marks, id=i))
    return out


@pytest.mark.parametrize("fid", _routes())
def test_every_catalog_route_passes_the_checker(fid):
    f = fixture(fid)
    g = build(f.layout)
    if f.requests:
        a = assign(g, f.layout, f.requests, **f.options)
        assert verify_assignment(a, f.layout) == []
        return
    rules = f.make_rules() if f.rules else None
    try:
        r = shortest(g, f.a, f.b, slack_mm=f.slack_mm, rules=rules)
    except RoutingError:
        pytest.skip("no route is the expected result")
    assert verify(r, f.layout, rules=rules) == []


def _g1():
    f = fixture("G1")
    return f, shortest(build(f.layout), f.a, f.b, slack_mm=f.slack_mm)


def test_the_checker_catches_a_broken_route():
    f, r = _g1()
    gap = dataclasses.replace(r, nodes=r.nodes[:2] + r.nodes[3:], edges=r.edges[:1] + r.edges[2:])
    assert any("doesn't join" in m for m in verify(gap, f.layout))
    wrong = dataclasses.replace(r, b="rack:A01")
    assert any("not rack:A01 to rack:A01" in m for m in verify(wrong, f.layout))


def test_the_checker_catches_a_square_turn_and_a_tight_bend():
    f, r = _g1()
    last = r.edges[-1]
    corner = dataclasses.replace(last, radius_mm=0)
    square = dataclasses.replace(r, edges=(*r.edges[:-1], corner))
    assert any("square corner" in m for m in verify(square, f.layout))
    tight = dataclasses.replace(r, bend_radius_mm=200.0)
    assert any("under the 200 mm it needs" in m for m in verify(tight, f.layout))
    kink = dataclasses.replace(last, points=(last.points[0], (last.points[0][0],
                                                              last.points[0][1] + 500,
                                                              last.points[0][2]),
                                             last.points[-1]))  # fmt: skip
    kinked = dataclasses.replace(r, edges=(*r.edges[:-1], kink))
    assert any("square turn" in m for m in verify(kinked, f.layout))


def test_the_checker_catches_an_overfull_run():
    f = fixture("F1")
    a = assign(build(f.layout), f.layout, f.requests, **f.options)
    fill = dataclasses.replace(a.fills[0], fill_pct=a.fills[0].limit_pct + 1)
    bad = dataclasses.replace(a, fills=(fill, *a.fills[1:]))
    assert any("over its" in m for m in verify_assignment(bad, f.layout))


# --- property tests on seeded random halls ------------------------------------------------------


def _hall(rows: int, per: int, pitch_mm: int, seed: int):
    return hall(rows, per, pitch_mm, seed)


halls = st.tuples(st.integers(1, 3), st.integers(2, 5), st.sampled_from((700, 800)),
                  st.integers(0, 10_000))  # fmt: skip
SLOW = settings(max_examples=15, deadline=None, derandomize=True,
                suppress_health_check=[HealthCheck.too_slow])  # fmt: skip


@SLOW
@given(halls, st.data())
def test_random_routes_pass_the_checker_and_cost_the_same_both_ways(hall, data):
    lay = _hall(*hall)
    g = build(lay)
    a = data.draw(st.sampled_from(g.racks))
    b = data.draw(st.sampled_from([r for r in g.racks if r != a]))
    there, back = shortest(g, a, b), shortest(g, b, a)
    assert verify(there, lay) == []
    assert verify(back, lay) == []
    assert there.cost == back.cost


@SLOW
@given(halls, st.integers(0, 10_000))
def test_the_stamp_ignores_the_order_the_layout_was_built_in(hall, other_seed):
    rows, per, pitch, seed = hall
    assert (
        build(_hall(rows, per, pitch, seed)).stamp
        == build(_hall(rows, per, pitch, other_seed)).stamp
    )


def _two_ways(north_width_mm: float):
    """A loop of tray round two cabinets, its north side a basket of ``north_width_mm``, with
    a third cabinet under the middle of that side."""
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    # C01's drop is just past the joint of two tray sections, so a cable from either way fills
    # only its own section; the joint moves with the bend, and so with the basket's width
    _cab(lay, "C01", 4395 if north_width_mm < 150 else 4430, 100)
    n, s = 735, 3135
    lay.pathways += [_tray("West", ((1300, n), (1300, s)), 2400),
                     _tray("East", ((8300, n), (8300, s)), 2400),
                     _tray("North", ((1300, n), (8300, n)), 2400, product="", carrier="basket",
                           width_mm=north_width_mm, depth_mm=50.8),
                     _tray("South", ((1300, s), (8300, s)), 2400)]  # fmt: skip
    return lay


def _stranding():
    return (Request("X", "rack:A01", "rack:A02", CableLine.of("cat6a", 60)),
            *(Request(f"Y{k:02d}", "rack:A01", "rack:C01", CableLine.of("cat6a", 1))
              for k in range(1, 81)))  # fmt: skip


def test_adding_capacity_never_places_fewer_cables():
    # rip-up and reroute (#605, R6): the greedy pass alone lets the 60-cable bundle take the
    # wider north basket and strands 32 of the 80 cables to C01; negotiation moves the bundle
    placed = []
    for width in (101.6, 152.4):
        lay = _two_ways(width)
        a = assign(build(lay), lay, _stranding(), congestion_factor=0)
        placed.append(sum(1 for p in a.placed if p.route))
    assert placed == [81, 81]


def test_the_greedy_pass_alone_strands_cables_where_there_is_more_room():
    lay = _two_ways(152.4)
    a = assign(build(lay), lay, _stranding(), congestion_factor=0, iterations=0)
    assert sum(1 for p in a.placed if p.route) == 49


def test_fill_frames_show_the_greedy_pass_stranding_and_negotiation_placing_all():
    from ictdesign.draw import Text
    from ictdesign.routing.views import fill_frames

    lay = _two_ways(152.4)
    g = build(lay)

    def texts(d):
        return [it.text for it in d.items if isinstance(it, Text)]

    greedy = fill_frames(lay, g, assign(g, lay, _stranding(), congestion_factor=0, iterations=0))
    after = fill_frames(lay, g, assign(g, lay, _stranding(), congestion_factor=0))
    assert len(greedy) == len(after) == 11  # X, then the 80 to C01 eight at a time
    assert "Step 11 of 11: 49 of 81 cables routed, 32 with no way" in texts(greedy[-1])
    assert "Step 11 of 11: 81 of 81 cables routed, 0 with no way" in texts(after[-1])
    assert any(t.startswith("No way: Y73 to Y80 (8 × ") for t in texts(greedy[-1]))
    assert {"A01", "A02", "C01"} <= set(texts(after[0]))  # the cabinets named
    assert len({d.view for d in greedy + after}) == 1


def test_a_cabinet_barely_under_a_tray_drops_over_the_edge_above_it():
    # #657: the box reaches 20 mm past the tray's centerline; its front faces the far edge,
    # which the box stops short of, so the waterfall goes on the near edge, over its top
    lay = _room()
    _cab(lay, "A01", 1000, 1950)
    _cab(lay, "B01", 8000, 2500)
    lay.pathways.append(_tray("T", ((500, 3000), (11000, 3000)), 2400))
    r = shortest(build(lay), "rack:A01", "rack:B01")
    assert verify(r, lay) == []
    down = next(e for e in r.edges if e.kind == "drop" and e.points[0][2] == 2000)
    assert down.points[0][1] < 3000  # onto the cabinet, on the north side of the tray
