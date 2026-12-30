"""How equipment gets from the dock to a hall (L1 to L12 of the test catalog of #994)."""

import csv
import doctest
import json
import math
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.data import by_slug
from ictdesign.draw import Polyline, svg_file
from ictdesign.draw.parts import leaf_shapes
from ictdesign.ifc import ways as ifc_ways
from ictdesign.ifc.ways import way_floors
from ictdesign.planning.floor import building_ways, way_in, way_sheet
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.building_ways import (
    Building,
    BuildingFloor,
    Lift,
    Ramp,
    corner_mm,
)
from ictdesign.planning.floor.equipment import Load
from ictdesign.planning.floor.hall_file import example_texts, load, loads
from ictdesign.planning.floor.hall_results import finish, results
from ictdesign.planning.floor.handoff import handoff_pages
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.way_in import (
    ASSUMED,
    HallWayIn,
    WayDoor,
    WayFloor,
    WayLift,
    WayRamp,
    WayStep,
    closed_in,
    hall_ways,
    ways_in,
)
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect

from .ifc_dock_building import dock_building
from .ifc_room import needs_ifc
from .test_planning_floor_phases import SMALL

CRATE = Load("Crate", 1300, 1000, 2400, 1500, side_mm=100)
WANT = HallWayIn(("DK",))


def wall(name, x, y, w, d):
    return Keepout(name, rect(x, y, w, d), "wall")


def door(name, x, y, w, d, high=2500):
    return Keepout(name, rect(x, y, w, d), "door", 0, high)


def floor(a_mm=2000, b_mm=2000, c1_mm=1500, c1_high=2500, more=(), spaces=(), high=3500):
    """A dock, a corridor that runs east from under it, one that turns south at its end, and a hall
    with a door onto that one. The walls are 200 thick."""
    y1, x1 = 6200 + a_mm, 20_200 + b_mm
    walls = [
        wall("West", -200, -200, 200, 20_000),
        wall("North", -200, -200, 40_400, 200),
        wall("South", -200, 19_800, 40_400, 200),
        wall("East", 40_000, -200, 200, 20_200),
        wall("Dock south", 0, 6000, 20_000, 200),
        wall("Dock east", 6200, 0, 200, 6000),
        wall("A south", 0, y1, 20_000, 200),
        wall("B west", 20_000, y1, 200, 19_800 - y1),
        wall("B east", x1, 6000, 200, 13_800),
        wall("B north", 20_000, 6000, b_mm + 400, 200),
    ]
    doors = [door("DK", -200, 2000, 200, 2400, 3000), door("C1", 3000, 6000, c1_mm, 200, c1_high),
             door("H1", x1, 15_000, 200, 1500)]  # fmt: skip
    rooms = [
        Space("other", "Dock", rect(0, 0, 6200, 6000)),
        Space("other", "Corridor A", rect(0, 6200, 20_200, a_mm)),
        Space("other", "Corridor B", rect(20_200, 6200, b_mm, 13_600)),
        Space("computer-room", "Hall", rect(x1 + 200, 0, 40_000 - x1 - 200, 19_800)),
    ]
    return Layout(Floor("Level 1", rect(-200, -200, 40_400, 20_200), [*walls, *doors, *more],
                        ceiling_mm=high), [*rooms, *spaces])  # fmt: skip


def find(layout, load=CRATE, want=WANT, **parts):
    here = Building([BuildingFloor(layout, **parts)], "Hall", avoid=want.avoid)
    return ways_in(here, load, "H1", want)


def check(way, kind, name, what):
    return next(c for p in way.places if (p.kind, p.name) == (kind, name)
                for c in p.checks if c.what == what)  # fmt: skip


@pytest.mark.parametrize("module", [building_ways, way_in, way_sheet, ifc_ways],
                         ids=lambda m: m.__name__.rpartition(".")[2])  # fmt: skip
def test_the_examples_run(module):
    assert doctest.testmod(module).failed == 0


# --- L1: a file without [way_in] -------------------------------------------------------------


def test_a_hall_that_says_nothing_of_the_way_in_has_none():
    text, rules_text = example_texts()
    assert "way_in" not in loads(text).given
    hall = loads(text)
    assert hall.way_in is None
    assert hall.ways_in(hall.layout()) is None
    assert rules_text  # the example has rules of its own


# --- L2: the route ----------------------------------------------------------------------------


def test_the_route_is_as_long_as_measured_on_the_plan():
    """From the outside of the dock's wall at x = -200 to the hall's side of its wall at 22,400, and
    from the middle of the dock's door at y = 3200 to the first place in the hall's door that the
    crate fits in, half its 1,200 mm way from the jamb at 15,000."""
    best = find(floor()).best
    assert best.doors == ("DK", "C1", "H1")
    assert best.length_mm == (22_400 + 200) + (15_000 + 600 - 3200) == 35_000
    assert [r[0] for r in best.floors[0].rooms] == ["Dock", "Corridor A", "Corridor B"]


def test_the_route_keeps_clear_of_what_stands_in_the_corridor():
    column = Keepout("C9", rect(12_000, 7600, 500, 600), "column")
    best = find(floor(more=[column])).best
    room = check(best, "room", "Corridor A", "width")
    assert room.limit == 1400
    assert "C9" in room.by
    half = CRATE.way_mm / 2
    for p, q in zip(best.floors[0].points, best.floors[0].points[1:], strict=False):
        if min(p[0], q[0]) < 12_500 and max(p[0], q[0]) > 12_000 and p[1] == q[1] > 6000:
            assert p[1] + half <= 7600


# --- L3: widths and heights -------------------------------------------------------------------


def test_every_place_says_how_wide_and_high_it_is():
    best = find(floor()).best
    assert (check(best, "door", "C1", "width").value, check(best, "door", "C1", "width").limit) == (
        1200, 1500)  # fmt: skip
    assert check(best, "room", "Corridor A", "width").limit == 2000
    assert check(best, "room", "Corridor B", "height").limit == 3500


def test_a_door_too_small_names_what_the_load_needs_and_what_is_missing():
    found = find(floor(c1_mm=1000, c1_high=2100))
    assert found.best is None
    assert found.nearest.changes == (
        "C1 is 1000 mm wide and Crate needs 1200 mm: 200 mm more",
        "C1 is 2100 mm high and Crate is 2400 mm: 300 mm more",
    )
    assert [p.kind for p in found.problems if p.is_error] == ["way-in", "door", "door"]


def test_a_corridor_too_narrow_and_a_duct_too_low_are_named():
    duct = Pathway("Row tray", ((9000, 7200), (9000, 6000)), elevation_mm=2300, width_mm=300)
    hung = Keepout("Duct", rect(8000, 6200, 400, 2000), "duct", 2250, 2600)
    narrow = find(floor(a_mm=1150))
    assert narrow.nearest.changes == (
        "Corridor A is 1150 mm wide (A south and Dock south) and Crate needs 1200 mm: 50 mm more",
    )
    low = find(floor(more=[hung]))
    assert low.nearest.changes == ("Corridor A is 2250 mm high (Duct) and Crate is 2400 mm: "
                                   "150 mm more",)  # fmt: skip
    both = floor(more=[hung])
    both.pathways.append(duct)
    assert "2250" in find(both).nearest.changes[0]  # the lowest of the two


def test_a_low_ceiling_over_one_room_stops_the_load():
    lay = floor()
    lay.spaces[2].ceiling_mm = 2300
    assert find(lay).nearest.changes == (
        "Corridor B is 2300 mm high (the ceiling) and Crate is 2400 mm: 100 mm more",
    )


# --- L4: turns --------------------------------------------------------------------------------


@pytest.mark.parametrize(("long", "wide", "a"), [(2000, 1000, 1500), (3000, 900, 1800)])
def test_a_corner_takes_the_width_that_a_hand_calculation_gives(long, wide, a):
    """With its ends on the two far walls at an angle t, the inner side of the load clears the
    inside corner when a cos t + b sin t >= wide + long sin t cos t."""
    angles = [math.radians(k / 100) for k in range(1, 9000)]
    by_hand = max((wide + long * math.sin(t) * math.cos(t) - a * math.cos(t)) / math.sin(t)
                  for t in angles)  # fmt: skip
    got = corner_mm(Load("Crate", long, wide, 2000, 900, side_mm=0), a)
    assert got == math.ceil(max(by_hand, wide) - 1e-3)


def test_it_turns_where_the_corner_is_wide_enough_and_nowhere_else():
    need = corner_mm(CRATE, 1250)
    assert need == 1374
    fits, stuck = find(floor(1250, need)), find(floor(1250, need - 10))
    assert fits.best
    assert stuck.best is None
    assert stuck.nearest.changes == (
        "the turn in Corridor B is 1250 mm wide (from a way 1364 mm wide) and Crate needs "
        f"{corner_mm(CRATE, 1364)} mm: {corner_mm(CRATE, 1364) - 1250} mm more",
    )


# --- L5: lifts ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    pytest.importorskip("ifcopenshell")
    path = tmp_path_factory.mktemp("dock") / "building.ifc"
    dock_building().write(str(path))
    return path


@pytest.fixture(scope="module")
def building(model):
    return way_floors(model)


CABINET = Load("Cabinet", 1300, 1100, 2400, 1650, side_mm=100)
DOCK = HallWayIn(("DK-*",))
BY_LIFT = ("DK-1", "D-1", "D-4", "E-1", "E-2", "3-1")


@needs_ifc
def test_a_lift_is_read_with_its_car(building):
    one, two = building
    assert [e.name for f in building for e in f.lifts] == ["Freight elevator"] * 2
    lift = one.lifts[0]
    assert (lift.car_width_mm, lift.car_depth_mm, lift.car_height_mm) == (2000, 2800, 2500)
    assert lift.rated_kg is None
    ramp = two.ramps[0]
    assert (ramp.rise_mm, ramp.run_mm) == (300, 3600)
    assert one.room_name(one.layout.spaces[0]) == "Dock"


@needs_ifc
def test_a_hall_on_another_floor_is_reached_by_the_lift(building):
    want = replace(DOCK, lift=(WayLift("Freight*", rated_kg=2000),))
    best = hall_ways(building, "Data hall 3", [CABINET], want, [["3-1"]]).ways[0].best
    assert best.doors == BY_LIFT
    assert best.lifts == ("Freight elevator",)
    assert [f.story for f in best.floors] == ["Level 1", "Level 2"]
    weight = check(best, "lift", "Freight elevator", "weight")
    assert (weight.value, weight.limit, weight.assumed) == (1650 + 2 * 100, 2000, "")


@needs_ifc
def test_every_limit_of_a_lift_that_is_missed_is_named(building):
    """The mover adds its length and weight, and the people theirs."""
    small = WayLift("Freight elevator", 1200, 2000, 2300, 2000)
    want = replace(DOCK, lift=(small,), mover_kg=300, mover_length_mm=900, people=1, person_kg=90)
    found = hall_ways(building, "Data hall 3", [CABINET], want, [["3-1"]]).ways[0]
    name = "the car {} of Freight elevator is {} mm and Cabinet needs {} mm: {} mm more"
    assert found.best is None
    assert found.nearest.changes == (
        name.format("width", 1200, 1300, 100),
        name.format("depth", 2000, 2200, 200),
        name.format("height", 2300, 2400, 100),
        "Freight elevator is rated for 2000 kg and Cabinet with what moves it and the people is "
        "2040 kg: 40 kg more",
    )


@needs_ifc
def test_a_lift_with_a_narrow_door_is_a_door_too_narrow(building):
    want = replace(DOCK, door=(WayDoor("E-2", width_mm=1200),))
    found = hall_ways(building, "Data hall 3", [CABINET], want, [["3-1"]]).ways[0]
    assert found.nearest.changes == ("E-2 is 1200 mm wide and Cabinet needs 1300 mm: 100 mm more",)


# --- L6: ramps and steps ------------------------------------------------------------------------


def up_a_step(rise=150, ramps=()):
    lay = floor()
    lay.spaces[2].floor_mm = rise
    return {"layout": lay, "ramps": ramps}


def test_a_step_with_no_ramp_stops_the_load():
    found = find(**up_a_step())
    assert found.nearest.changes == (
        "Corridor B has a step of 150 mm with no ramp, and Crate rolls over 10 mm",
    )
    assert find(**up_a_step(rise=8)).best  # a threshold


def test_a_ramp_takes_a_step_up_when_the_load_can_climb_it():
    ramp = Ramp("Ramp 1", (14_000, 6200, 16_000, 8200), 150, 2000)
    can, cant = replace(CRATE, slope_pct=8), replace(CRATE, slope_pct=5)
    assert ramp.slope_pct == 7.5
    assert find(load=can, **up_a_step(ramps=(ramp,))).best
    found = find(load=cant, **up_a_step(ramps=(ramp,)))
    assert found.nearest.changes == ("Ramp 1 rises 7.5 % and Crate can go up 5 %",)
    # a limit that is only assumed warns
    steep = replace(ramp, run_mm=1000, box=(14_000, 6200, 15_000, 8200))
    found = find(**up_a_step(ramps=(steep,)))
    assert found.best
    assert "assumed" in found.problems[0].message
    assert not found.problems[0].is_error


def test_a_ramp_or_a_step_the_model_lacks_comes_from_the_file():
    lay = floor()
    want = replace(WANT, step=(WayStep("H1", 600),))
    assert "H1 has a step of 600 mm" in find(lay, want=want).nearest.changes[0]
    want = replace(want, ramp=(WayRamp("H1", 600, 8000),))
    best = find(lay, want=want).best
    assert check(best, "ramp", "Ramp at H1", "slope").value == 7.5
    # one that rises less leaves the rest of the step
    want = replace(want, ramp=(WayRamp("H1", 400, 8000),))
    assert "step of 200 mm" in find(lay, want=want).nearest.changes[0]


# --- L7: floors ---------------------------------------------------------------------------------


def test_floors_are_checked_for_a_wheel_and_a_spread_load():
    """1,500 kg on 4 wheels of which one may carry half, with a quarter more for its impact; and
    over the crate with 1.5 m of floor before and behind it."""
    want = replace(WANT, floor=(WayFloor("Corridor B", 8.0, 3.0), WayFloor("*", 12.0, 5.0)))
    found = find(floor(), want=want)
    way = found.nearest
    wheel, spread = (check(way, "floor", "Corridor B", w) for w in ("wheel", "spread"))
    assert wheel.value == round(1500 * 9.80665 / 1000 / 2 * 1.25, 2)
    assert spread.value == round(1500 * 9.80665 / 1000 / (4.3 * 1.0), 2)
    assert found.best is None
    assert [c.partition(" and Crate")[0] for c in way.changes] == [
        "the floor of Corridor B is rated for 8.0 kN on one wheel",
        "the floor of Corridor B is rated for 3.0 kN/m² on a spread load",
    ]
    place, worst = way.worst_floor
    assert (place.name, worst.what) == ("Corridor B", "wheel")


def test_a_floor_nobody_has_rated_only_warns():
    found = find(floor())
    assert found.best
    warned = [p for p in found.problems if p.kind == "floor"]
    assert len(warned) == 1  # the worst, not one for each room
    assert not warned[0].is_error
    assert warned[0].refs == ("Dock", "Corridor A", "Corridor B")
    assert {"way in: rolling_kn", "way in: distributed_kn_m2"} <= set(found.assumptions)
    ratings = by_slug("structural_loads", "rating")
    assert ASSUMED["distributed_kn_m2"].value == ratings["distributed"]["distributed_kn_m2"]


# --- L8 and L9: several ways --------------------------------------------------------------------


@needs_ifc
def test_the_shortest_way_that_passes_is_used_and_a_shorter_one_says_why_not(building):
    found = hall_ways(building, "Data hall 1", [CABINET], DOCK, [["1-1", "1-2"]]).ways[0]
    assert found.best.doors == ("DK-1", "D-1", "1-1")
    shorter = [w for w in found.others if w.length_mm < found.best.length_mm]
    assert [w.doors for w in shorter] == [("DK-1", "D-2", "D-3", "1-2")]
    assert shorter[0].changes[0].startswith("D-3 is 1200 mm wide and Cabinet needs 1300 mm")
    said = way_sheet.notes(hall_ways(building, "Data hall 1", [CABINET], DOCK, [["1-1", "1-2"]]))
    assert "the way from DK-1 to 1-2 by D-2, D-3 is shorter, 24.8 m, but D-3" in said[1]
    assert found.to("1-2") is None


@needs_ifc
def test_when_no_way_passes_the_one_with_the_fewest_changes_is_named(building):
    tall = replace(CABINET, height_mm=2620)
    found = hall_ways(building, "Data hall 2", [tall], DOCK, [["2-1"]]).ways[0]
    assert found.best is None
    assert len(found.nearest.changes) == min(len(w.changes) for w in found.ways) == 3
    assert found.nearest.doors == ("DK-1", "D-1", "2-1")
    first, *each = found.problems
    assert first.message == ("Cabinet can't get to Data hall 2. The way by DK-1, D-1, 2-1 needs "
                             "the fewest changes: 3.")  # fmt: skip
    assert [p.message for p in each if p.is_error] == [
        "D-1 is 2600 mm high and Cabinet is 2620 mm: 20 mm more.",
        "Corridor 1 is 2550 mm high (Supply duct) and Cabinet is 2620 mm: 70 mm more.",
        "2-1 is 2600 mm high and Cabinet is 2620 mm: 20 mm more.",
    ]


def test_a_dock_that_nothing_joins_to_the_hall_says_so():
    lay = floor()
    lay.floor.keepouts = [k for k in lay.floor.keepouts if k.name != "C1"]
    found = find(lay)
    assert (found.best, found.nearest) == (None, None)
    assert found.problems[0].message.startswith("No way leads from the dock to Hall for Crate")


# --- L10: what the model doesn't have -------------------------------------------------------------


def test_a_size_comes_from_the_file_or_is_assumed_and_listed():
    lay = floor(c1_high=None)
    found = find(lay)
    assert found.best  # 2,134 mm is only assumed, so it warns
    height = check(found.best, "door", "C1", "height")
    assert (height.limit, height.assumed) == (2134, "door_height_mm")
    assert "way in: door_height_mm" in found.assumptions
    given = replace(WANT, door=(WayDoor("C1", height_mm=2450),))
    found = find(lay, want=given)
    assert check(found.best, "door", "C1", "height").limit == 2450
    assert "way in: door_height_mm" not in found.assumptions
    here = Building([BuildingFloor(lay)], "Hall")  # and once somebody has confirmed it, it counts
    assert ways_in(here, CRATE, "H1", WANT, confirmed=("door_height_mm",)).best is None


@pytest.mark.parametrize(("want", "says"), [
    (HallWayIn(("Dok",)), "way_in.dock: the building has no door called Dok. It has C1, DK, H1."),
    (replace(WANT, avoid=("Lobby",)), "way_in.avoid: the building has no room called Lobby"),
    (replace(WANT, lift=(WayLift("L1"),)), "way_in.lift: the building has no lift called L1. It "
     "has none."),
    (replace(WANT, floor=(WayFloor("Yard", 5),)), "no room called Yard"),
    (replace(WANT, ramp=(WayRamp("C2", 10, 100),)), "no room or door called C2"),
    (replace(WANT, opens={"C3": 2}), "way_in.opens: the building has no room or door called C3"),
])  # fmt: skip
def test_a_place_the_building_does_not_have_is_an_error_that_names_it(want, says):
    with pytest.raises(RuleError) as e:
        find(floor(), want=replace(want, avoid=()) if "Lobby" not in want.avoid else want)
    assert says in str(e.value)


def test_values_that_make_no_sense_are_refused():
    for bad in (lambda: HallWayIn(()), lambda: WayDoor("D", width_mm=0),
                lambda: WayRamp("D", 0, 1), lambda: HallWayIn(("D",), mover_kg=-1),
                lambda: HallWayIn(("D",), step_mm=-1), lambda: WayStep("D", -1),
                lambda: replace(CRATE, slope_pct=0)):  # fmt: skip
        with pytest.raises(RuleError):
            bad()
    with pytest.raises(RuleError, match="no room called Nowhere"):
        Building([BuildingFloor(floor())], "Nowhere")
    with pytest.raises(RuleError, match="no door called H9"):
        ways_in(Building([BuildingFloor(floor())], "Hall"), CRATE, "H9", WANT)


# --- L11: what comes out --------------------------------------------------------------------------


@needs_ifc
def test_the_sheet_has_a_plan_of_each_floor_and_a_row_for_every_place(building):
    found = hall_ways(building, "Data hall 3", [CABINET], DOCK, [["3-1"]])
    d = way_sheet.way_sheet(found, "Hall 3")
    svg = svg_file(d).decode()
    assert "Level 1, 1:250" in svg
    assert "Level 2, 1:250" in svg
    routes = [i for i, _ in leaf_shapes(d.items) if isinstance(i, Polyline) and i.layer == "ways"
              and i.dash]  # fmt: skip
    assert len(routes) == 2  # one on each floor
    way = found.ways[0].best
    listed = way_sheet.rows(way)
    for p in way.places:
        assert any(p.name in row[0] for row in listed), p.name
    lift = next(row for row in listed if row[0] == "Freight elevator")
    assert lift[1] == "Level 1 to Level 2"
    assert "weight 2500 kg (assumed)" in lift[3]


HALL = SMALL.replace(
    SMALL[SMALL.index("length_mm = 22000") : SMALL.index("[pods]")],
    'ifc = "building.ifc"\nspace = "Data hall 1"\n',
)
HALL = (HALL.replace('doors = ["Dock"]', 'doors = ["1-1"]').replace("mda = 4", "mda = 2")
        .replace('rows_along = "x"', 'rows_along = "y"'))  # fmt: skip
WAY = '[way_in]\ndock = ["DK-1"]\n'
PHASES = "[buildout]\n[[buildout.phase]]\npods = [1]\n[[buildout.phase]]\nrest = true\n"


def written(folder, model, text):
    (folder / "building.ifc").write_bytes(model.read_bytes())
    (folder / "rules.toml").write_text(example_texts()[1], encoding="utf-8")
    (folder / "hall.toml").write_text(text, encoding="utf-8")
    return folder / "hall.toml"


@pytest.fixture(scope="module")
def planned(model, tmp_path_factory):
    path = written(tmp_path_factory.mktemp("hall"), model, HALL + WAY)
    hall = load(path)
    found = search(**hall.request(), target_value=2)
    return hall, found, finish(hall, found.designs[:1])[0]


@needs_ifc
def test_the_results_the_sheets_and_the_assumptions_have_the_way_in(planned):
    hall, found, made = planned
    data = results(hall, hall.ruleset(), found, [made])
    (said,) = data["way_in"]
    assert said["ok"]
    assert said["way"]["doors"] == ["DK-1", "D-1", "1-1"]
    far = next(r for r in hall.equipment_routes(made.layout)).longest
    assert said["to_the_last_cabinet_m"] == pytest.approx(said["way"]["length_m"] + far.length_m,
                                                          abs=0.01)  # fmt: skip
    assert any("gets from DK-1 to 1-1" in n for n in data["notes"])
    json.dumps(data)
    listed = assumptions(hall, made)
    assert listed["way_in.rolling_kn"].ask == "structural engineer"
    assert "way_in.lift_rated_kg" not in listed  # no lift on this way
    pages = [svg_file(p).decode() for p in handoff_pages(hall, made)]
    assert any(("for the architect" in p and "Way in" in p) or "WAY IN" in p for p in pages)


@needs_ifc
def test_the_way_in_stays_in_the_results_over_a_raised_floor(model, tmp_path):
    raised = '[raised_floor]\nheight = 600\npanel = "concrete-1250"\n[grid]\ntile = 600\n'
    hall = load(written(tmp_path, model, HALL + WAY + raised))
    found = search(**hall.request(), target_value=2)
    data = results(hall, hall.ruleset(), found, finish(hall, found.designs[:1]))
    assert data["raised_floor"] and data["way_in"][0]["way"]


@needs_ifc
def test_the_command_writes_the_sheet_and_removes_an_old_one(model, tmp_path, capsys):
    path = written(tmp_path, model, HALL + WAY)
    out = tmp_path / "out"
    assert main(["hall-plan", str(path), "--out", str(out), "--json"]) in (0, 1)
    data = json.loads(capsys.readouterr().out)
    assert str(out / "layout-1-way-in.svg") in data["files"]
    assert data["way_in"][0]["way"]["length_m"] > 20
    path.write_text(HALL, encoding="utf-8")
    assert main(["hall-plan", str(path), "--out", str(out), "--json"]) in (0, 1)
    without = json.loads(capsys.readouterr().out)
    assert "way_in" not in without
    assert not (out / "layout-1-way-in.svg").exists()
    same = {k: v for k, v in data.items() if k not in ("way_in", "files", "notes")}
    assert same == {k: v for k, v in without.items() if k not in ("files", "notes")}
    assert [n for n in data["notes"] if n in without["notes"]] == without["notes"]
    assert list(csv.reader((out / "layout-1-bom.csv").read_text().splitlines()))


# --- L12: two halls, and phases -----------------------------------------------------------------


@needs_ifc
def test_each_hall_has_a_way_of_its_own_and_none_goes_through_the_other(building):
    """The two halls mirror each other about the wall between them."""
    one, two = (hall_ways(building, hall, [CABINET], DOCK, [[door]]).ways[0].best
                for hall, door in (("Data hall 1", "1-1"), ("Data hall 2", "2-1")))  # fmt: skip
    assert one.doors == ("DK-1", "D-1", "1-1")
    assert two.doors == ("DK-1", "D-1", "2-1")
    # from the first place that fits in one door to the first that fits in the other
    assert two.length_mm - one.length_mm == 31_200 - 23_000
    for way in (one, two):
        assert not any("Data hall" in p.name for p in way.places)


@needs_ifc
def test_a_later_phase_is_checked_as_the_building_is_then(building):
    """Corridor 2 opens in phase 2, and the door the first phase came by is walled up in it."""
    truck = Load("Lift truck", 1900, 810, 1990, 1200, side_mm=100)
    want = replace(DOCK, opens={"Corridor 2": 2}, shuts={"D-1": 2})
    assert closed_in(want, 1) == ("Corridor 2",)
    assert closed_in(want, 2) == ("D-1",)
    found = hall_ways(building, "Data hall 1", [truck], want, [["1-1", "1-2"]] * 3)
    assert found.phases == ((1,), (2, 3))
    first, later = (w.best for w in found.ways)
    assert first.doors == ("DK-1", "D-1", "1-1")
    assert "D-1" not in later.doors
    assert "D-3" in later.doors
    said = way_sheet.said(found)
    assert [x["phases"] for x in said] == [[1], [2, 3]]
    assert "phases 2 and 3" in "".join(way_sheet.notes(found))


@needs_ifc
def test_a_hall_that_opens_in_phases_has_its_way_in_for_each(model, tmp_path):
    text = HALL + WAY + 'shuts = {"D-1" = 2}\n' + PHASES
    hall = load(written(tmp_path, model, text))
    made = finish(hall, search(**hall.request(), target_value=2).designs[:1])[0]
    assert made.ways.phases == ((1,), (2,))
    first, later = made.ways.ways
    assert first.best.doors == ("DK-1", "D-1", "1-1")
    assert later.best is None or "D-1" not in later.best.doors


@needs_ifc
@pytest.mark.parametrize(("change", "says"), [
    (lambda t: t.replace('space = "Data hall 1"\n', ""), "way_in: the way to the hall is found"),
    (lambda t: t.replace('"DK-1"', '"DK-9"'), "way_in.dock: the building has no door called DK-9"),
    (lambda t: t + 'opens = {"D-1" = 2}\n', "way_in.opens: D-1 has phase 2; the hall has no"),
    (lambda t: t.replace(t[t.index("[equipment]"):t.index("[structure]")], ""),
     "way_in: give [equipment]"),
])  # fmt: skip
def test_a_file_that_can_not_work_says_why(model, tmp_path, change, says):
    def plan(path):
        hall = load(path)
        return hall.ways_in(hall.layout())

    path = written(tmp_path, model, change(HALL + WAY))
    with pytest.raises(RuleError) as e:
        plan(path)
    assert says in str(e.value)


# --- the network under it -------------------------------------------------------------------------


def test_an_avoided_room_and_a_shut_door_are_not_used():
    lay = floor()
    assert find(lay, want=replace(WANT, avoid=("Corridor A",))).nearest is None
    here = Building([BuildingFloor(lay)], "Hall", shut=("C1",))
    assert here.ways("DK", "H1").ways == ()


def test_a_wall_at_an_angle_blocks_only_its_own_strip():
    slant = Keepout("Slant", ((8000, 6200), (9000, 7000), (8960, 7050), (7960, 6250)), "wall")
    found = find(floor(more=[slant]))
    assert found.best is None
    assert found.nearest.changes[0].startswith("Corridor A is 1")
    wide = find(floor(a_mm=3000, more=[slant])).best
    assert check(wide, "room", "Corridor A", "width").limit == pytest.approx(2150, abs=100)


def test_a_stair_stands_in_the_way():
    stairs = (((10_000, 6200, 12_000, 7500), "Stair 1"),)
    found = find(floor(), stairs=stairs)
    assert "Stair 1" in found.nearest.changes[0]
    assert found.nearest.changes[0].startswith("Corridor A is 700 mm wide")


def test_a_lift_shaft_is_not_a_way_through():
    lift = Lift("Lift 1", (10_000, 6200, 12_000, 8200))
    found = find(floor(), lifts=(lift,))
    assert found.best is None
