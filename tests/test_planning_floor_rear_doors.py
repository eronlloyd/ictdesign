"""Rear-door coolers, the building's water and the coolant loops of a planned hall (#937)."""

import doctest
from collections import Counter
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.data import by_slug
from ictdesign.draw import svg_file
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.pathways.services import check_services
from ictdesign.planning.floor import coolant_loops as loops_module
from ictdesign.planning.floor import rear_doors as module
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.coolant_loops import coolant_loops, loops_sheet
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_parts import model
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.hall_services import HallPower, HallService
from ictdesign.planning.floor.handoff import handoff_pages
from ictdesign.planning.floor.mirror import mirror, mirror_room, misfits
from ictdesign.planning.floor.moving import move_rows, row_places
from ictdesign.planning.floor.part_list import ids_in
from ictdesign.planning.floor.racking import HallRacking
from ictdesign.planning.floor.raised import HallRaisedFloor
from ictdesign.planning.floor.rear_doors import behind_mm, rear_door_of
from ictdesign.planning.floor.rows import row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.underfloor import HallUnderfloor
from ictdesign.planning.structural_loads import structural_loads
from ictdesign.spaces.cooling import CoolingError, pipe_limit, rear_door
from ictdesign.spaces.floor_plan import floor_plan

from .test_planning_floor_hall_services import HALL, PIPES, POWER, planned, run, served
from .test_planning_floor_rows import SIZES, broken, hall

DOORS = 'rear_door = ["GPU*"]\n'
WATER = (
    PIPES.replace("coolant-", "water-")
    .replace("back_mm = 850", "back_mm = 250")
    .replace("back_mm = 1050", "back_mm = 450")
)
# NVIDIA's DGX GB200 rack draws 120 kW and its coolant takes 85 % of that, so 18 kW goes to the air
GPUS, TO_COOLANT, TO_AIR = 12, 12 * 120 * 0.85, 12 * 18  # of each pod


@pytest.fixture(scope="module")
def whole():
    return planned(HALL + POWER + DOORS + PIPES + WATER)


@pytest.fixture(scope="module")
def best(whole):
    return whole[3][0]


@pytest.mark.parametrize("module", [module, loops_module])
def test_the_examples_run(module):
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def svg_text(d):
    return svg_file(d).decode()


# --- the floor behind the rows ---


@pytest.mark.parametrize("turned", [False, True])
def test_every_row_keeps_the_floor_behind_it(turned):
    sizes = replace(SIZES, behind_mm=427)
    room = replace(hall(), turned=turned)
    plans = row_plans(room, sizes)
    assert plans
    for rows in plans:
        floors = sorted(rows.floor_mm(x) for x in rows.lines)
        for x, (lo, hi) in zip(sorted(rows.lines, key=lambda x: x.y_mm), floors, strict=True):
            deep = rows.size_mm(x)[1]
            assert hi - lo == deep + 427  # behind the cabinets, whichever way they face
            assert x.y_mm == (lo if x.front < 0 else lo + 427)
        least = sizes.aisle_mm[0]
        assert all(b[0] - a[1] >= least for a, b in pairwise(floors))
        assert broken(rows) == []


def test_rows_with_a_mirror_image_keep_it_too():
    plan = row_plans(hall(), replace(SIZES, behind_mm=427))[0]
    other = mirror(plan, mirror_room(hall()))
    assert misfits(other) == [] == broken(other)
    assert other.cabinets == plan.cabinets


def test_the_depth_of_a_door_and_its_gap():
    assert behind_mm() == 427  # 331.91 + 95, up to a whole mm
    assert behind_mm((300, 50)) == 350
    door = rear_door_of(800, 2300, (300, 50), 120)
    assert door.size_mm() == (800, 2300, 300)
    assert (door.weight_kg, door.source) == (120, "The hall's file")


@pytest.mark.parametrize(("more", "says"), [
    ("rear_door = []\nrear_door_kw = 20\n", "rear_door"),
    (DOORS + "rear_door_kw = 0\n", "rear_door_kw"),
    (DOORS + "rear_door_rise_c = -1\n", "rear_door_rise_c"),
    (DOORS + "rear_door_mm = [0, 95]\n", "rear_door_mm"),
    ("building_rise_c = 0\n", "building_rise_c"),
])  # fmt: skip
def test_wrong_values_are_refused(more, says):
    with pytest.raises(RuleError, match=says):
        loads(HALL + POWER + more)


# --- the planned hall ---


def test_the_aisles_are_as_wide_between_doors_as_the_rules_ask(best):
    rows = best.design.plan.rows
    assert rows.spacing.behind_mm == 427
    floors = sorted(rows.floor_mm(x) for x in rows.lines)
    assert all(b[0] - a[1] >= 1829 for a, b in pairwise(floors))
    fl = best.layout.floor
    # every door stands behind its cabinet, and nothing stands in it
    racks = {p.rack.name: p for p in best.layout.racks}
    assert len(best.served.doors) == 3 * GPUS
    for g in best.served.doors:
        p = racks[g.name.removesuffix(" rear door")]
        x0, y0, x1, y1 = g.box_mm
        assert (x0, x1) == (p.box_mm[0], p.box_mm[2]) and y1 - y0 == pytest.approx(331.91)
        gap = p.box_mm[1] - y1 if p.facing == "south" else y0 - p.box_mm[3]
        assert gap == pytest.approx(rear_door().gap_mm)
        assert not any(boxes_overlap(g.box_mm, q.box_mm) for q in best.layout.racks)
    assert sum(k.kind == "rear-door" for k in fl.keepouts) == 3 * GPUS


def test_a_moved_row_keeps_it_too(whole):
    hall_, rules, found, _ = whole
    asked, design = hall_.request(rules), found.best
    lines = design.plan.rows.lines
    assert [x.front for x in lines[:2]] == [1, -1]  # row 1 backs on the wall, the next on the third
    back = lines[1]
    got = move_rows(design, {3: back.y_mm + 700}, asked)
    assert "is 2,529 mm wide" in got.problems[0].message  # the cold aisle: 1,829 and 700 more
    got = move_rows(design, {3: back.y_mm + 50}, asked)
    assert "is 1,779 mm wide" in got.problems[0].message  # the hot one, clear between the doors
    for t in row_places(design, 3, rules):
        move_rows(design, {3: t.at_mm}, asked)


def test_a_door_takes_the_heat_that_the_coolant_leaves(best):
    for p in best.served.power.pods[1:]:
        assert (p.liquid_kw, p.door_kw) == (TO_COOLANT, TO_AIR)
        assert p.air_kw == p.heat_kw - TO_COOLANT - TO_AIR == 80  # eight cabinets of 10 kW


def test_a_door_takes_no_more_than_it_is_rated_for(best):
    power = loads(HALL + POWER + DOORS + "rear_door_kw = 12\n").power
    (_, pod, *_) = served(best, power=power).power.pods
    assert (pod.door_kw, pod.air_kw) == (GPUS * 12, 80 + GPUS * 6)
    assert "rear_door_kw" not in served(best, power=power).power.assumptions


def test_what_is_assumed_is_said(best):
    said = best.served.power.assumptions
    assert {k: said[k].status for k in said if k.startswith("rear_door")} == dict.fromkeys(
        ("rear_door_kw", "rear_door_rise_c", "rear_door_mm", "rear_door_kg"), "assumed"
    )


def test_the_doors_are_on_the_list_for_the_engineers(whole):
    hall_, rules, _, (made,) = whole
    asked = {v.what for v in assumptions(hall_, made, rules).values}
    assert {"power.rear_door_kw", "power.rear_door_rise_c", "power.rear_door_mm",
            "power.rear_door_kg"} <= asked  # fmt: skip
    text = "".join(svg_text(d) for d in handoff_pages(hall_, made, rules))
    assert "REAR DOORS" in text and "COOLANT AND WATER" in text  # headings of two tables


# --- the water ---


def test_no_hose_runs_from_the_building_s_water_to_a_cabinet(best):
    """The cold plates take coolant, and the building's water never mixes with that."""
    runs = {c.run.split(" ", 2)[2] for c in best.layout.connections if c.service == "coolant"}
    assert runs == {"coolant supply", "coolant return"}


def test_the_building_s_water_over_each_row(best):
    water = {f.row: f for f in best.served.water_flows()}
    assert {f.what for f in water.values()} == {"water"}
    # row 1 has both cooling units of a pod, which take 1,224 kW, and two cabinets with doors
    assert water["Row 1"].liquid_kw == TO_COOLANT + 2 * 18
    assert water["Row 2"].liquid_kw == 10 * 18
    # a liter of water holds about 4.17 kJ for each degree: 180 kW at 6 degrees
    assert water["Row 2"].flow_lpm == pytest.approx(180 * 60 / (4.17 * 6), rel=0.005)
    assert best.served.flows()[0].what == "coolant"


def test_a_row_with_no_water_pipe_is_named(best):
    power = loads(HALL + POWER + DOORS).power
    pipes = [HallService(f"coolant-{w}", b, 2900, "dn150")
             for w, b in (("supply", 850), ("return", 1050))]  # fmt: skip
    got = served(
        best, *pipes, HallService("water-supply", 250, 2900, "dn100", rows="1"), power=power
    )
    problems = [p for p in got.check(best.layout) if p.kind in ("pipe-none", "pipe-size")]
    assert {p.kind for p in problems if p.message.startswith("Row 1 ")} == {"pipe-size"}
    assert any("of water" in p.message and p.kind == "pipe-none" for p in problems)
    assert any("of water" in p.message and p.kind == "pipe-size" for p in problems)
    # with no water pipe at all over the rows, the building's water isn't planned, nor missed
    dry = served(best, *pipes, power=power)
    assert not any("of water" in p.message for p in dry.check(best.layout))


def test_the_heat_for_each_meter_of_a_row(best):
    row = next(d for d in best.served.densities() if d.row == "Row 2")
    # ten of its sixteen cabinets are for GPUs, and each is 600 mm wide
    got = row.length_m, row.liquid_kw_per_m, row.door_kw_per_m, row.air_kw_per_m
    assert got == (9.6, 106.2, 18.8, 6.2)  # 1,020, 180 and 60 kW over 9.6 m


def test_more_coolant_heat_than_a_cabinet_can_take_is_an_error(best):
    def dense(kw):
        got = served(best, power=HallPower(it_kw={"GPU*": kw, "*": 10}, liquid_pct={"GPU*": 100}))
        return [p for p in got.check(best.layout) if p.kind == "row-density"]

    assert dense(1000) == []  # 10,000 kW over 9.6 m is 1,042 kW/m
    assert len(dense(1100)) == 3 and "1,100 kW/m" in dense(1100)[0].message


# --- the loops ---


def test_each_pod_has_three_loops(best):
    loops = coolant_loops(best.served)
    assert Counter(x.kind for x in loops) == {"coolant": 3, "unit": 3, "door": 3}
    for x in loops:
        assert x.heat_kw == (TO_AIR if x.kind == "door" else TO_COOLANT)
        assert x.serves == (2 if x.kind == "unit" else GPUS)
    door = next(x for x in loops if x.kind == "door")
    # 518 L/min through 102.3 mm is 1.05 m/s by hand; the library takes the pipe's own bore
    assert door.size == "dn100" and 0.8 < door.speed_m_per_s < 1.2


def test_water_that_comes_back_warmer_needs_less_flow(best):
    power = loads(HALL + POWER + DOORS + "building_rise_c = 5\n").power
    unit = next(x for x in coolant_loops(served(best, power=power)) if x.kind == "unit")
    usual = next(x for x in coolant_loops(best.served) if x.kind == "unit")
    assert unit.flow_lpm == pytest.approx(2 * usual.flow_lpm, rel=0.01)


def test_a_hall_cooled_by_air_has_no_loops(best):
    air = served(best, power=HallPower(it_kw={"*": 10}))
    assert coolant_loops(air) == () or not coolant_loops(air)


def test_the_diagram_says_every_loop(best):
    text = svg_text(loops_sheet(best.served, "Hall"))
    for said in ("1,224 kW", "216 kW", "1,814 L/min", "518 L/min"):
        assert said in text


def test_what_a_pipe_carries_at_its_fastest():
    # 50 mm bore is 1,963.5 mm2; at 3 m/s that is 5.89 L/s
    got = pipe_limit(50, lpm_per_kw=1.5)
    assert (got.flow_lpm, got.heat_kw) == (353.4, 236)
    assert pipe_limit(50, speed_m_per_s=1.5).flow_lpm == pytest.approx(353.4 / 2, abs=0.1)
    with pytest.raises(CoolingError, match="above 0"):
        pipe_limit(0)


def test_no_pipe_is_meant_for_more_than_the_fastest_flow():
    for s in by_slug("row_services", "pipe").values():
        assert s["nominal_lpm"] <= pipe_limit((s["od_in"] - 2 * s["wall_in"]) * 25.4).flow_lpm


# --- what the plan gives ---


def test_the_doors_load_the_floor(whole, best):
    hall_ = whole[0]
    gear = best.served.gear
    with_ = structural_loads(best.layout, gear=gear)
    without = structural_loads(best.layout, gear=[g for g in gear if g.item.kind != "rear-door"])
    assert len(with_.racks) - len(without.racks) == 3 * GPUS
    assert hall_.power.behind_mm == 427


def test_the_plan_and_the_model_have_them(whole, best):
    hall_, rules, found, made = whole
    text = svg_text(floor_plan(best.layout))
    assert "Rear door" in text
    m = model(best)
    assert (
        sum(e.name.endswith(" rear door") and e.ifc_class == "IfcHeatExchanger" for e in m.elements)
        == 3 * GPUS
    )
    said = results(hall_, rules, found, made)["power"]
    assert said["rear_doors"] == {"placed": 3 * GPUS, "heat_kw": 3 * TO_AIR}
    assert len(said["loops"]) == 9


def test_a_door_has_one_id_on_the_plan_and_in_the_model(whole, best):
    door = "keepout:P01-SU01-GPU1 rear door"
    drawn = set(ids_in(plan(whole[0], best.design, best)))
    modeled = set(ids_in(model(best)))
    assert door in drawn and door in modeled
    assert {x for x in drawn if x.endswith(" rear door")} == {
        x for x in modeled if x.endswith(" rear door")
    }


def test_the_command_writes_the_diagram(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "hall.toml").write_text(HALL + POWER + DOORS + PIPES)
    code, _, err = run(tmp_path / "hall.toml", "-o", tmp_path / "out", "--quiet")
    assert code == 0, err
    assert "</svg>" in (tmp_path / "out" / "layout-1-loops.svg").read_text()


# --- pipes under a raised floor ---


@pytest.mark.parametrize("racked", [False, True])
def test_mains_under_a_raised_floor_join_the_coolant_and_leave_the_water(racked):
    water = [HallService(f"water-{way}", at, -500, "dn150")
             for way, at in (("supply", 250), ("return", 450))]  # fmt: skip
    coolant = [HallService(f"coolant-{way}", at, -500, "dn150")
               for way, at in (("supply", 850), ("return", 1050))]  # fmt: skip
    hall = replace(
        example(),
        raised_floor=HallRaisedFloor(900, weight_kg={"GPU*": 1470, "*": 900}),
        underfloor=HallUnderfloor(cables=()),
        power=HallPower(it_kw={"GPU*": 60, "*": 10}, liquid_pct={"GPU*": 80}, rear_door=("GPU*",)),
        racking=HallRacking() if racked else None,
        service=(*coolant, *water),
    )
    rules = hall.ruleset()
    made = finish(hall, search(**{**hall.request(rules), "keep": 1}).designs, rules)[0]
    served, layout = made.served, made.layout
    assert served.doors and served.water_flows()
    assert {m.pod for m in served.mains} == {g.pod for g in served.power.gear}
    runs = {r.name: r for r in layout.service_runs}
    joined = [runs[j.pipe] for m in served.mains for j in m.joins]
    assert joined and {r.kind for r in joined} == {"coolant-supply", "coolant-return"}
    assert {r.kind for r in layout.service_runs} >= {"water-supply", "water-return"}
    assert not [p for p in check_services(layout) if p.severity == "error"]
    held = [p for p in served.missing if p.kind == "valve-tile"]
    assert racked or not held  # a racking post may hold one down
    # a rear door hangs on its cabinet and opens, so it doesn't hold a tile down
    assert not {name for name, _ in served.stands} & {g.name for g in served.doors}
