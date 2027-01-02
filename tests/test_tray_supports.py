"""Wall arms and center hangers: choosing, loads, clashes, parts, drawings and the model (#1084)."""

import collections
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc import ifc_model, write_ifc
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import (
    Component,
    ComponentError,
    check_supports,
    components,
    rods,
)
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.elevation import route_elevation
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.pathways.tray_supports import (
    check,
    choose,
    reach,
    size_for,
    spacing_m,
    support,
    supports,
    wall_beside,
)
from ictdesign.planning.floor.pods import PodTrays
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.supports.checks import Load, analyze
from ictdesign.supports.frames import Tier, trapeze
from ictdesign.units import in_to_mm, lb_to_kg

LB = lb_to_kg(1)


def room(held_by="wall-arm", *, y=230, width_in=12, **kw) -> Layout:
    layout = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3600))
    layout.pathways.append(Pathway("T1", ((500, y), (5500, y)), in_to_mm(width_in), 2600,
                                   product=f"generic:ladder-{width_in}x4",
                                   held_by=held_by, **kw))  # fmt: skip
    return layout


def held(layout) -> list[Component]:
    return [c for c in components(layout) if c.kind == "support"]


def kinds(problems) -> list[str]:
    return [p.kind for p in problems]


def test_every_support_has_a_source_and_holds_less_as_its_arm_grows():
    assert {s.mount for s in supports()} == {
        "wall", "center", "trapeze", "rod", "c", "runway", "post", "rope",
        "cabinet", "roof"}  # fmt: skip
    for s in supports():
        assert "needs validation" in s.source
        assert [z.arm_mm for z in s.sizes] == sorted(z.arm_mm for z in s.sizes)
    light = [z.load_kg for z in support("wall-arm").sizes]
    assert light == sorted(light, reverse=True)


def test_the_size_is_the_shortest_arm_that_covers_the_gap_and_the_tray():
    arm = support("wall-arm")
    assert size_for(arm, in_to_mm(12)).load_kg == pytest.approx(640 * LB)
    assert size_for(arm, in_to_mm(24)) is None
    with pytest.raises(ComponentError, match="No tray support 'shelf'"):
        support("shelf")


def test_the_lightest_arm_that_holds_the_load_is_chosen():
    assert choose("wall", in_to_mm(18), 480 * LB - 0.01).slug == "wall-arm"
    assert choose("wall", in_to_mm(18), 480 * LB + 0.01).slug == "wall-arm-heavy"
    with pytest.raises(ComponentError, match="No center support holds"):
        choose("center", in_to_mm(12), 701 * LB)


def test_the_spacing_is_the_rating_over_the_weight():
    assert spacing_m("wall-arm", in_to_mm(12), 100) == pytest.approx(640 * LB / 100)
    assert spacing_m("center-hanger", in_to_mm(12), 1) == pytest.approx(12 * 0.3048)
    with pytest.raises(ComponentError, match="more than nothing"):
        spacing_m("wall-arm", in_to_mm(12), 0)


def test_arms_reach_from_the_wall_to_past_the_tray():
    parts = held(room(y=230))
    assert {c.mount for c in parts} == {"wall-arm"}
    for c in parts:
        size, wall, tip = reach(c)
        assert wall[1] == pytest.approx(0)
        assert tip[1] == pytest.approx(size.arm_mm) and tip[1] >= 230 + c.width_mm / 2
        assert c.points[0][2] == c.points[1][2] and rods(c) == []
    side = held(replace(room(), pathways=[
        Pathway("T1", ((5770, 500), (5770, 3500)), in_to_mm(12), 2600,
                product="generic:ladder-12x4", held_by="wall-arm")]))  # fmt: skip
    assert all(reach(c)[1][0] == pytest.approx(6000) for c in side)


def test_the_nearest_wall_beside_a_run_counts_and_one_past_its_end_does_not():
    layout = room()
    layout.floor.keepouts.append(Keepout("Wall", rect(0, 3000, 2000, 100), "wall"))
    assert wall_beside(layout, (1000, 2700), (1, 0))[1] == pytest.approx(300)
    assert wall_beside(layout, (3000, 2700), (1, 0))[1] == pytest.approx(1300)


def test_a_tray_out_of_reach_hangs_from_trapezes_and_the_check_says_so():
    layout = room(y=2000)
    assert {c.mount for c in held(layout)} == {"trapeze"}
    said = check(layout)
    assert kinds(said) == ["support-wall"] and said[0].severity == "warning"
    assert kinds(check(room("center-hanger", y=2000, width_in=30))) == ["support-width"]


def test_the_check_adds_the_load_between_supports():
    assert check(room()) == []
    (said,) = check(room(), kg_per_m={"T1": 200})
    assert said.kind == "support-load" and "over the 290 kg" in said.message
    assert check(room("wall-arm-braced"), kg_per_m={"T1": 140}) == []


def test_a_center_hangers_rod_may_not_run_into_a_duct():
    layout = room("center-hanger", y=2000)
    parts = held(layout)
    x, y = parts[1].points[0][:2]
    assert rods(parts[1]) == [(x, y)]
    assert "support-clash" not in kinds(check_supports(layout))
    layout.floor.keepouts.append(
        Keepout("Duct 1", rect(x - 50, y - 50, 100, 100), "duct", z_min_mm=3000, z_max_mm=3300)
    )
    clashes = [p for p in check_supports(layout, parts) if p.kind == "support-clash"]
    assert len(clashes) == 1 and "Duct 1" in clashes[0].message


def test_the_parts_list_counts_arms_anchors_rods_and_clamps():
    n = len(held(room()))
    got = {row[2]: row[0] for row in bom(room())}
    assert got["generic:wall-arm-18"] == n and got["generic:wall-anchor"] == 2 * n
    assert not any("rod" in part for part in got)
    got = {row[2]: row[0] for row in bom(room("center-hanger", y=2000))}
    assert got["generic:center-hanger-18"] == got["generic:beam-clamp-1-2"] == n
    top, bottom = (p[2] for p in held(room("center-hanger", y=2000))[0].points)
    assert got["generic:rod-1-2"] == pytest.approx(n * (top - bottom) / 1000, abs=0.01)


@pytest.mark.parametrize(("slug", "extra"), [("wall-arm", 0), ("wall-arm-braced", 1),
                                              ("center-hanger", 1)])  # fmt: skip
def test_the_model_has_a_strut_and_its_rod_or_brace(slug, extra, tmp_path):
    layout = room(slug)
    model = ifc_model(layout)
    named = collections.Counter(e.name for e in model.elements)
    n = len(held(layout))
    assert named["Strut channel"] == n
    assert named["Threaded rod"] + named["Brace"] == n * extra
    write_ifc(layout, tmp_path / "room.ifc")


def styles(drawing) -> collections.Counter:
    return collections.Counter(str(getattr(it, "style", "")) for it, _, _ in drawing.walk())


def test_plans_and_side_views_draw_a_rod_only_for_a_center_hanger():
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for slug, hung in (("wall-arm", 0), ("center-hanger", 1)):
        layout = room(slug)
        n = len(held(layout))
        seen = styles(pathway_plan(layout))
        assert seen["trapeze"] == n + 1  # and one in the key
        assert seen["rod"] == n * hung
        layout.racks += [PlacedRack(Rack(cabinet, name=k), x, 0) for k, x in
                         (("A", 700), ("B", 4600))]  # fmt: skip
        plan = route_cables(layout, [Cable("C1", "A", "B", CableLine.custom(7.5, 24))])
        seen = styles(route_elevation(layout, plan, "C1"))
        assert seen["support"] >= 1 and seen["rod"] == seen["support"] * hung


def test_the_hall_planner_takes_center_hangers_only():
    assert PodTrays(held_by="center-hanger").held_by == "center-hanger"
    with pytest.raises(RuleError, match="away from the walls"):
        PodTrays(held_by="wall-arm")


def test_our_trapeze_agrees_with_a_makers_kits():
    """At the load the maker prints, our strut is near its limit in bending and never far past."""
    kit = support("trapeze-kit")
    used = []
    for size in kit.sizes:
        frame = trapeze("K", [Tier(3000, size.tray_mm)], 4000, size="1/2", anchor="beam-clamp")
        start = (frame.members[0].length_mm - size.tray_mm) / 2
        load = Load("tier-1", size.load_kg, start, start + size.tray_mm)
        used += [c.used_pct for c in analyze(frame, [load]).checks if c.kind == "bending"]
    assert len(used) == 8 and min(used) > 80 and max(used) < 100, used


def test_a_brace_runs_from_the_wall_to_the_underside_of_its_arm():
    model = ifc_model(room("wall-arm-braced"), detail="fine")
    parts = {k: next(e for e in model.elements if e.key.endswith(k)) for k in (":strut", ":brace")}
    [arm], [brace] = parts[":strut"].geometry, parts[":brace"].geometry
    assert max(z for *_, z in brace.points) == pytest.approx(arm.box[2])  # flat under the arm
    at_wall = [z for _, y, z in brace.points if y == pytest.approx(230)]
    middle = (min(at_wall) + max(at_wall)) / 2
    assert len(at_wall) == 4 and middle == pytest.approx(-41.3 - in_to_mm(8.75), abs=0.1)
    assert {round(abs(x), 2) for x, *_ in brace.points} == {20.65}
