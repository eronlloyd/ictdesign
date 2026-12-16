"""Slack stores and loops (#605, R12): rows L1 to L5 of #534, approved by Eron 2026-12-16."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.routing import bend_radius
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _x, hall
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.slack import Ask, Store, place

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
