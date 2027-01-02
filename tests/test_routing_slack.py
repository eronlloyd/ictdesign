"""Slack stores and loops (#605, R12): rows L1 to L5 of #534, approved by Eron 2026-12-16."""

import doctest
import importlib

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.routing import bend_radius
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _tray, _x, hall
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.slack import Ask, Store, assign_with_slack, place
from ictdesign.routing.verify import verify_assignment

CAT6A = CableLine.of("cat6a", 1)


def _row(n: int = 1, line=CAT6A):
    lay = hall(1, 4)
    reqs = [Request(f"C{k}", "rack:R000", "rack:R003", line) for k in range(1, n + 1)]
    return assign(build(lay), lay, reqs)


def test_l1_slack_at_the_a_end_loops_on_the_vcm_spools_and_adds_to_the_length():
    a = _row()
    s = place(a, [Store("VCM-R000", "rack:R000", coil_diameter_mm=150, capacity_mm=60000)],
              [Ask("C1", 3000, "a")])  # fmt: skip
    (lp,) = s.loops
    assert (lp.cable, lp.store, lp.length_mm, lp.where) == ("C1", "VCM-R000", 3000, "a")
    assert s.length_mm("C1") == a.route("C1").length_mm + 3000
    assert s.used == {"VCM-R000": 3000} and not s.problems


def test_l2_spools_under_twice_the_bend_radius_are_refused_for_the_next_store():
    a = _row()
    need = 2 * bend_radius(CAT6A)[0]  # Cat 6A: four times its diameter, so about 62 mm
    small = Store("Small spools", "rack:R000", coil_diameter_mm=need - 1, capacity_mm=60000)
    bay = Store("Slack bay", "rack:R000", coil_diameter_mm=300, capacity_mm=60000,
                kind="slack-bay")  # fmt: skip
    s = place(a, [small, bay], [Ask("C1", 3000, "a")])
    assert s.loops[0].store == "Slack bay" and not s.problems
    s = place(a, [small], [Ask("C1", 3000, "a")])
    assert not s.loops
    (p,) = s.problems
    assert "Small spools" in p.message and "twice its bend radius" in p.message


def test_l3_a_full_store_sends_later_cables_to_the_next_in_assignment_order():
    a = _row(3)
    vcm = Store("VCM-R000", "rack:R000", coil_diameter_mm=150, capacity_mm=6000)
    bay = Store("Slack bay", "rack:R000", coil_diameter_mm=300, capacity_mm=60000,
                kind="slack-bay")  # fmt: skip
    s = place(a, [vcm, bay], [Ask(f"C{k}", 3000, "a") for k in (1, 2, 3)])
    order = [p.request.name for p in a.placed]
    assert [lp.cable for lp in s.loops] == order
    assert [lp.store for lp in s.loops] == ["VCM-R000", "VCM-R000", "Slack bay"]
    assert s.used == {"VCM-R000": 6000, "Slack bay": 3000}


def test_l4_a_droop_at_each_waterfall_keeps_the_bend_radius():
    a = _row()
    s = place(a, [], [], droop_mm=600)
    falls = [e for e in a.route("C1").edges if e.kind == "drop" and e.plane == "vertical"]
    assert len(s.droops) == len(falls) == 2  # one at each cabinet
    for lp, e in zip(s.droops, falls, strict=True):
        assert lp.store == e.key and lp.length_mm == 600
        assert lp.coil_diameter_mm >= 2 * max(e.radius_mm, bend_radius(CAT6A)[0])
    assert s.length_mm("C1") == a.route("C1").length_mm + 1200


def test_l5_slack_before_a_riser_goes_in_the_last_store_before_it_not_after():
    lay = _x(False)  # MDA on Feed (3.3 m up) down a riser to the Spine (2.4 m) and Row A
    a = assign(build(lay), lay, [Request("C1", "rack:MDA", "rack:A01", CAT6A)])
    stores = [Store("Feed coil zone", "pathway:Feed", 300, 60000, kind="coil-zone"),
              Store("Spine coil zone", "pathway:Spine", 300, 60000, kind="coil-zone"),
              Store("MDA spools", "rack:MDA", 150, 60000)]  # fmt: skip
    s = place(a, stores, [Ask("C1", 5000, "before-riser")])
    assert s.loops[0].store == "Feed coil zone"  # Spine is after the riser; Feed is the last
    s = place(a, stores[1:], [Ask("C1", 5000, "before-riser")])
    assert s.loops[0].store == "MDA spools"  # only the A end's rack is before it
    s = place(a, stores[1:2], [Ask("C1", 5000, "before-riser")])
    assert s.problems and "before its riser" in s.problems[0].message


def test_slack_before_a_riser_on_a_way_with_none_is_a_problem():
    s = place(_row(), [Store("VCM", "rack:R000", 150, 60000)], [Ask("C1", 3000, "before-riser")])
    assert "its way has none" in s.problems[0].message


def test_a_bundle_takes_its_loop_once_for_each_cable():
    a = _row(line=CableLine.of("cat6a", 6))
    s = place(a, [Store("VCM", "rack:R000", 150, 60000)], [Ask("C1", 3000, "a")])
    assert s.used == {"VCM": 18000}


def test_bad_inputs_are_refused():
    with pytest.raises(RoutingError):
        Store("X", "R000", 150, 1000)
    with pytest.raises(RoutingError):
        Store("X", "rack:R000", 150, 1000, kind="shelf")
    with pytest.raises(RoutingError):
        Ask("C1", 3000, "middle")
    with pytest.raises(RoutingError):
        place(_row(), [], [Ask("C9", 3000)])
    with pytest.raises(RoutingError):
        place(_row(), [Store("X", "rack:R000", 150, 1000)] * 2, [])


def test_the_slack_plan_names_each_store_its_use_and_each_loop():
    from ictdesign.draw import Circle, Text
    from ictdesign.routing.views import slack_plan

    lay = hall(1, 4)
    g = build(lay)
    a = assign(g, lay, [Request(f"C{k}", "rack:R000", "rack:R003", CAT6A) for k in (1, 2, 3)])
    stores = [Store("VCM-R000", "rack:R000", 150, 6000),
              Store("Bay-R000", "rack:R000", 300, 60000, kind="slack-bay")]  # fmt: skip
    s = place(a, stores, [Ask(f"C{k}", 3000, "a") for k in (1, 2, 3)], droop_mm=600)
    d = slack_plan(lay, g, a, s, stores)
    texts = [it.text for it in d.items if isinstance(it, Text)]
    assert "VCM-R000 (spools, 150 mm coils): 6.0 of 6.0 m used" in texts
    assert "Bay-R000 (slack-bay, 300 mm coils): 3.0 of 60.0 m used" in texts
    assert texts.count("C1: 3.0 m loop, asked a") == 1
    assert any(t.startswith("droop 0.6 m, ") for t in texts)
    assert sum(1 for t in texts if t.startswith(("C1: R000 to R003", "C3: R000 to R003"))) == 2
    assert sum(1 for it in d.items if isinstance(it, Circle) and it.style == "store") == 2


def _two_ways():
    """The MDA's Feed (3.3 m up) drops to the Spine; the Loop is a longer way to it, as high."""
    lay = _x(False)
    lay.pathways.append(_tray("Loop", ((9000, 4000), (9000, 5200), (4300, 5200)), 3300))
    return lay


ZONE = Store("Loop coil zone", "pathway:Loop", 300, 5000, kind="coil-zone")


def _ways(a):
    return {p.request.name: {e.pathway for e in p.route.edges if e.kind == "run"}
            for p in a.placed}  # fmt: skip


def test_a_cable_goes_past_a_store_before_its_riser_when_its_cheapest_way_has_none():
    lay = _two_ways()
    g = build(lay)
    reqs = [Request("C1", "rack:MDA", "rack:A01", CAT6A)]
    plain = assign(g, lay, reqs)
    assert "Loop" not in _ways(plain)["C1"]
    assert place(plain, [ZONE], [Ask("C1", 5000, "before-riser")]).problems
    a, s = assign_with_slack(g, lay, reqs, [ZONE], [Ask("C1", 5000, "before-riser")])
    assert "Loop" in _ways(a)["C1"] and not s.problems
    assert s.loops[0].store == "Loop coil zone"
    assert a.route("C1").length_mm > plain.route("C1").length_mm
    assert verify_assignment(a, lay) == []
    edges = a.route("C1").edges
    riser = next(i for i, e in enumerate(edges) if e.kind == "riser")
    assert any(e.pathway == "Loop" for e in edges[:riser])


def test_only_as_many_cables_move_as_the_store_has_room_for():
    lay = _two_ways()
    reqs = [Request(n, "rack:MDA", "rack:A01", CAT6A) for n in ("C1", "C2")]
    asks = [Ask(n, 5000, "before-riser") for n in ("C1", "C2")]
    a, s = assign_with_slack(build(lay), lay, reqs, [ZONE], asks)
    assert "Loop" in _ways(a)["C1"] and "Loop" not in _ways(a)["C2"]
    assert [p.refs for p in s.problems] == [("C2",)] and s.used == {"Loop coil zone": 5000}


def test_a_cable_keeps_its_way_where_going_past_a_store_would_not_help():
    lay = _two_ways()
    g = build(lay)
    ask = [Ask("C1", 5000, "before-riser")]
    plain = assign(g, lay, [Request("C1", "rack:MDA", "rack:A01", CAT6A)])
    longest = plain.route("C1").length_mm + 5000  # the Loop, with its coil, is longer
    for store, limit in [
        (Store("Tight", "pathway:Loop", 20, 60000, kind="coil-zone"), None),  # coils too small
        (Store("Spine", "pathway:Spine", 300, 60000, kind="coil-zone"), None),  # after the riser
        (ZONE, longest),
    ]:
        reqs = [Request("C1", "rack:MDA", "rack:A01", CAT6A, max_length_mm=limit)]
        a, s = assign_with_slack(g, lay, reqs, [store], ask)
        assert a.route("C1").nodes == plain.route("C1").nodes and len(s.problems) == 1
    reqs = [Request("C1", "rack:MDA", "rack:A01", CAT6A, max_length_mm=longest + 5000)]
    a, s = assign_with_slack(g, lay, reqs, [ZONE], ask)
    assert "Loop" in _ways(a)["C1"] and s.length_mm("C1") <= longest + 5000


def test_a_cable_with_no_riser_or_a_store_already_on_its_way_is_not_moved():
    lay = _two_ways()
    g = build(lay)
    feed = Store("Feed coil zone", "pathway:Feed", 300, 60000, kind="coil-zone")
    reqs = [Request("C1", "rack:MDA", "rack:A01", CAT6A),
            Request("C2", "rack:A01", "rack:A04", CAT6A)]  # fmt: skip
    asks = [Ask(n, 3000, "before-riser") for n in ("C1", "C2")]
    a, s = assign_with_slack(g, lay, reqs, [ZONE, feed], asks)
    plain = assign(g, lay, reqs)
    assert [p.route.stamp for p in a.placed] == [p.route.stamp for p in plain.placed]
    assert s.loops[0].store == "Feed coil zone" and "its way has none" in s.problems[0].message


@pytest.mark.parametrize("module", ["explain", "slack"])
def test_the_examples_in_the_docstrings_run(module):
    got = doctest.testmod(importlib.import_module(f"ictdesign.routing.{module}"))
    assert got.attempted and not got.failed
