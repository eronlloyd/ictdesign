"""What a hall puts on its structure, with the numbers worked out by hand (#980)."""

import math
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.data import rows
from ictdesign.draw import to_svg
from ictdesign.planning.floor.areas import FloorGrid
from ictdesign.planning.floor.equipment import Load, equipment_routes
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.raised import HallRaisedFloor, check_raised
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.reference import PlanningError, system
from ictdesign.planning.scorecard import score
from ictdesign.planning.structural_loads import (
    FLOOR_TYPES,
    FloorRatings,
    RackWeight,
    add_loads,
    load_types,
    structural_loads,
)
from ictdesign.routing.tray_study import TrayAssembly
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    Pathway,
    RackGroup,
    Structure,
    floor_plan,
    rect,
)
from ictdesign.spaces.floor_checks import over_ratings
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.supports.racking import PostLoad

G = 9.80665
CABINET = rack_type("generic-cabinet-42u-600x1070")
GPU = RackWeight("GPU*", 1500, "the maker")
GIVEN = FloorRatings("suspended-slab", 12, 9, 9, 2, "S-001")


def hall(*, rows_=2, aisle_mm=1200, pathways=(), door=False):
    """Rows of four cabinets, 1,500 mm from the wall and an aisle apart, in a 12 by 9 m room."""
    things = [Keepout("Dock", rect(0, 300, 100, 1000), "door", 0, 2500)] if door else []
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 9000), things, ceiling_mm=4000))
    for n in range(rows_):
        lay.row([Rack(CABINET, name=f"GPU{n + 1}-{i}") for i in range(4)],
                (3000, 1500 + n * (1070 + aisle_mm)), facing="north",
                group=RackGroup(f"row-{n + 1}", f"Row {n + 1}"))  # fmt: skip
    lay.pathways.extend(pathways)
    return lay


def check(found, name):
    return next(c for c in found.checks if c.name.startswith(name))


# --- at rest -------------------------------------------------------------------------------


def test_a_cabinet_on_its_footprint_with_its_aisles_and_on_a_foot():
    found = structural_loads(hall(), [GPU], GIVEN)
    kn = 1500 * G / 1000
    first = found.racks[0]
    assert first.footprint_kn_m2 == pytest.approx(kn / (0.6 * 1.07), abs=0.01)
    # all of the 1.5 m to the wall before it, and half of the 1.2 m aisle behind it
    assert first.with_aisles_kn_m2 == pytest.approx(kn / (0.6 * (1.07 + 1.5 + 0.6)), abs=0.01)
    assert first.foot_kn == pytest.approx(kn / 4, abs=0.01)
    assert found.average_kn_m2 == pytest.approx(8 * kn / (12 * 9), abs=0.01)
    assert found.ok
    assert found.problems == ()


def test_open_floor_beside_a_row_counts_up_to_the_most():
    found = structural_loads(hall(rows_=1), [GPU], GIVEN)
    # 6.43 m to the far wall, of which 1.5 m counts
    kn = 1500 * G / 1000
    assert found.racks[0].with_aisles_kn_m2 == pytest.approx(
        kn / (0.6 * (1.07 + 1.5 + 1.5)), abs=0.01
    )


def test_the_first_weight_that_fits_counts_and_others_hold_all_they_may():
    found = structural_loads(hall(), [RackWeight("GPU1-0", 700), RackWeight("GPU1-*", 800)])
    full = CABINET.max_weight_kg + (CABINET.weight_kg or 0)
    assert [r.weight_kg for r in found.racks] == [700, 800, 800, 800, *[full] * 4]
    assert found.assumptions["weight of other cabinets"].value == full


def test_a_cabinet_with_no_weight_and_no_rating_is_told():
    kind = replace(CABINET, max_weight_kg=None, weight_kg=80)
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 4000)))
    lay.row([Rack(kind, name="X1")], (1500, 1200))
    found = structural_loads(lay, [], GIVEN)
    assert found.racks[0].weight_kg == 80
    assert [p.kind for p in found.problems] == ["weight-unknown"]


def test_the_gb200_weight_is_the_makers_and_of_a_known_system():
    w = RackWeight.of_system("GPU*", "dgx-gb200")
    assert w.weight_kg == pytest.approx(3245 * 0.45359237, abs=0.05)
    assert "HPE" in w.source
    for r in rows("structural_loads", "rack"):
        assert system(r["slug"])
    with pytest.raises(PlanningError, match="dgx-gb200"):
        RackWeight.of_system("GPU*", "dgx-h100")


# --- ratings -------------------------------------------------------------------------------


def test_a_rating_left_out_is_assumed_and_only_warns():
    heavy = [RackWeight("*", 4000)]
    given = structural_loads(hall(), heavy, GIVEN)
    assert {p.kind: p.severity for p in given.problems} == {
        "distributed": "error",
        "concentrated": "error",
    }
    assert {p.source for p in given.problems} == {"S-001"}
    assert not given.ok
    guessed = structural_loads(hall(), heavy)
    assert guessed.ok
    assert {p.severity for p in guessed.problems} == {"warning"}
    assert all(c.assumed and not c.ok for c in guessed.checks)
    assert "Ask the structural engineer" in guessed.problems[0].message
    assert guessed.assumptions["concentrated_kn"].value == pytest.approx(8.9, abs=0.01)
    # nothing moves and nothing hangs, so nobody has to confirm those ratings
    assert not {"rolling_kn", "hanging_kn_m2", "impact"} & set(guessed.assumptions)


def test_on_grade_the_spread_load_is_advice():
    found = structural_loads(hall(), [RackWeight("*", 4000)], replace(
        GIVEN, floor_type="slab-on-grade"))  # fmt: skip
    severity = {p.kind: p.severity for p in found.problems}
    assert severity == {"distributed": "warning", "concentrated": "error"}
    assert not check(found, "Cabinet and half").governs


def test_what_cannot_be_is_refused():
    with pytest.raises(PlanningError, match="slab-on-grade"):
        FloorRatings("marsh")
    with pytest.raises(PlanningError, match="above zero"):
        FloorRatings(rolling_kn=0)
    with pytest.raises(PlanningError, match="not a cabinet's weight"):
        RackWeight("A", 0)
    with pytest.raises(PlanningError, match="lighter"):
        structural_loads(hall(), impact_factor=0.9)
    with pytest.raises(PlanningError, match="give raised"):
        structural_loads(hall(), ratings=FloorRatings("raised-floor"))


def test_the_floor_checks_and_the_planner_compare_the_same_way():
    s = Structure(7.2, concentrated_kn=5, rolling_kn=4)
    assert over_ratings(s, spread_kn_m2=7.2, foot_kn=5, wheel_kn=4) == ()
    assert over_ratings(s, spread_kn_m2=7.3, foot_kn=5.1, wheel_kn=4.1) == (
        "distributed", "concentrated", "rolling")  # fmt: skip
    assert over_ratings(Structure(7.2), foot_kn=99, wheel_kn=99) == ()


# --- on the move ---------------------------------------------------------------------------


def test_half_of_a_load_on_one_wheel_with_its_impact():
    lay = hall(door=True)
    crate = Load("Crate", 1300, 700, 2200, 1600, side_mm=50)
    lift = Load("Lift", 1800, 700, 2000, 1200, side_mm=50, wheel_share=0.4)
    routes = [equipment_routes(lay, x, "Dock") for x in (crate, lift)]
    found = structural_loads(lay, [GPU], GIVEN, routes=routes, impact_factor=1.2)
    assert [m.wheel_kn for m in found.moves] == [
        pytest.approx(1600 * G / 1000 * 0.5, abs=0.01),
        pytest.approx(1200 * G / 1000 * 0.4, abs=0.01),
    ]
    assert found.moves[0].design_kn == pytest.approx(1600 * G / 1000 * 0.5 * 1.2, abs=0.01)
    assert found.moves[0].route_m == round(routes[0].longest.length_m, 2)
    assert found.moves[0].lines
    wheel = check(found, "One wheel")
    assert (wheel.of, wheel.ok) == ("Crate", False)  # 9.41 kN on 9
    assert not found.ok


def test_a_load_that_gets_nowhere_still_has_a_wheel():
    lay = hall(door=True)
    wide = Load("Wide", 1300, 1200, 2200, 1600, side_mm=50)
    found = structural_loads(lay, [GPU], GIVEN, routes=[equipment_routes(lay, wide, "Dock")])
    assert (found.moves[0].route_m, found.moves[0].lines) == (None, ())
    assert found.moves[0].wheel_kn > 0


# --- overhead ------------------------------------------------------------------------------


def tray(name="Tray", y=4500, **more):
    return Pathway(name, ((1000, y), (11000, y)), 600, 2700, depth_mm=100, carrier="basket", **more)


def test_a_tray_without_cables_counts_at_its_rated_load():
    found = structural_loads(hall(pathways=[tray()]), [GPU], GIVEN, kg_per_m={"Tray": 10})
    [t] = found.overhead
    assert t.own_kg_per_m == 10
    assert t.full_kg_per_m == pytest.approx(10 + t.rated_kg_per_m, abs=0.1)
    assert (t.cables_kg_per_m, t.tray_tiers, t.hung) == (0, 1, True)
    # the supports share the whole 10 m between them
    assert found.hanging.weight_kg == pytest.approx(t.full_kg_per_m * 10, rel=0.01)
    # 3 m of it in a square of 3 m
    assert found.hanging.most_kn_m2 == pytest.approx(t.full_kg_per_m * 3 * G / 1000 / 9, abs=0.02)


def test_a_busway_needs_its_weight():
    bus = tray("Row 1 busway A1", service="power")
    left_out = structural_loads(hall(pathways=[bus]), [GPU], GIVEN)
    assert left_out.overhead == ()
    assert left_out.hanging is None
    assert [p.kind for p in left_out.problems] == ["load-unknown"]
    found = structural_loads(hall(pathways=[bus]), [GPU], GIVEN, kg_per_m={"* busway *": 20})
    assert found.hanging.weight_kg == pytest.approx(200, rel=0.01)
    assert found.problems == ()


def test_a_busway_that_names_its_product_has_its_weight():
    bus = Pathway("Row 1 busway A1", ((1000, 4500), (11000, 4500)), 50, 2700, service="power",
                  product="busway:track-400a")  # fmt: skip
    found = structural_loads(hall(pathways=[bus]), [GPU], GIVEN)
    # 6.72 lb/ft over 10 m
    assert found.hanging.weight_kg == pytest.approx(100, rel=0.01)
    assert found.problems == ()


def pods(cord_kg_per_m=0.009, tiers=(1, 2)):
    sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
    racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
    plan = fit_pods(Room(30_000, 20_000), sizes, racks).best
    lay = plan.place(
        Layout(Floor("Hall", rect(0, 0, 30_000, 20_000), ceiling_mm=4000)), Rack(CABINET)
    )
    cord = TrayAssembly("Cord", CableLine.custom(3.0, 1, weight_kg_per_m=cord_kg_per_m))
    return cabling(plan, lay, [PodCable(cord, "R*", "NET", 36, within="su", tray_tier=tiers[0]),
                               PodCable(cord, "NET", "SPINE", 27, tray_tier=tiers[1])])  # fmt: skip


def test_the_cables_of_every_tray_tier_add_up():
    cab = pods()
    found = structural_loads(cab.layout, [], GIVEN, cabling=cab)
    for t in found.overhead:
        mine = [s for s in cab.stretches() if s.fill.pathway == t.name]
        if not mine:
            continue
        cuts = [s.start_mm for s in mine]
        now = max(sum(s.fill.cables for s in mine if s.start_mm <= x < s.end_mm) for x in cuts)
        assert t.cables_kg_per_m == pytest.approx(now * 0.009, abs=0.06)
        assert t.tray_tiers == len({s.fill.tier for s in mine})
        # 3 mm cords to 50 % of the tray's section
        w = next(w for w in cab.layout.pathways if w.name == t.name)
        cords = 0.5 * w.width_mm * w.depth_mm / (math.pi / 4 * 9)
        want = t.own_kg_per_m + t.tray_tiers * cords * 0.009
        assert t.full_kg_per_m == pytest.approx(want, rel=0.01)
    assert max(t.tray_tiers for t in found.overhead) == 2
    [weak] = [p for p in found.problems if p.kind == "tray"]
    assert weak.warning


def test_a_cable_with_no_weight_is_estimated_and_said_so():
    cab = pods(None)
    found = structural_loads(cab.layout, [], GIVEN, cabling=cab)
    known = structural_loads(cab.layout, [], GIVEN, cabling=pods())
    assert found.assumptions["cable_kg_per_m"].status == "assumed"
    assert found.hanging.weight_kg == pytest.approx(known.hanging.weight_kg, rel=0.03)


def test_the_aisle_load_is_the_scorecards():
    cab = pods()
    found = structural_loads(cab.layout, [RackWeight("*", 1500)], GIVEN, cabling=cab)
    s = score(cab, rack_kg={"*": 1500}, floor_rating_kn_m2=12)
    theirs = {m.id: m.value for m in s.measures}
    assert found.heaviest.footprint_kn_m2 == pytest.approx(theirs["load_cabinet"], abs=0.01)
    assert found.heaviest.with_aisles_kn_m2 == pytest.approx(theirs["load_aisles"], abs=0.01)
    assert found.average_kn_m2 == pytest.approx(theirs["load_hall"], abs=0.01)


def test_racking_puts_the_trays_on_the_floor():
    from ictdesign.planning.floor.racking import fit_racking

    sizes = Spacing((1829, 2440), (1830, 3050), (6, 10), post_gap_mm=120, bay_cabinets=4)
    racks = PodRacks(("A", "B"), sus=8, mda=4, mdas=1)
    plan = fit_pods(Room(20_000, 14_000), sizes, racks).best
    lay = plan.place(Layout(Floor("Hall", rect(0, 0, 20_000, 14_000), ceiling_mm=4000)),
                     Rack(CABINET))  # fmt: skip
    fit = fit_racking(plan, lay)
    assert fit.hung == 0
    found = structural_loads(fit.layout, [GPU], GIVEN, posts=fit.posts)
    assert found.hanging is None
    assert not any(t.hung for t in found.overhead)
    assert check(found, "One racking post").load_value == pytest.approx(
        fit.heaviest_kg * G / 1000, abs=0.01
    )


def test_a_post_over_the_rating_is_an_error():
    found = structural_loads(hall(), [GPU], GIVEN, posts=[PostLoad(1000, 2000, 1000, 20)])
    [p] = found.problems
    assert (p.kind, p.severity) == ("concentrated", "error")
    assert "at 1000, 2000 mm" in p.message


# --- a raised floor ------------------------------------------------------------------------


def test_panels_take_the_feet_and_the_slab_takes_the_pedestals():
    lay = hall()
    raised = check_raised(lay, FloorGrid.of(lay), HallRaisedFloor(weight_kg={"*": 1500}))
    found = structural_loads(lay, [GPU], replace(GIVEN, floor_type="raised-floor"), raised=raised)
    names = [c.name for c in found.checks]
    assert names == ["Cabinet and half its aisles with the raised floor", "One pedestal"]
    assert check(found, "One pedestal").load_value == round(raised.result.heaviest.load_kn, 2)
    # 10 lb/ft² of floor and cables is 0.48 kN/m²
    spread_kn_m2 = found.heaviest.with_aisles_kn_m2 + 0.48
    assert found.checks[0].load_value == pytest.approx(spread_kn_m2, abs=0.011)
    assert len(found.problems) == len(raised.problems)
    assert structural_loads(lay, [GPU], raised=raised).ratings.floor_type == "raised-floor"


# --- the other loads, and the drawing ------------------------------------------------------


def test_every_load_has_a_chapter_and_someone_to_ask():
    every = load_types()
    assert [t.slug for t in every] == [
        "dead", "soil", "live", "flood", "snow", "rain", "ice", "seismic", "wind"]  # fmt: skip
    assert all(t.supplier and t.chapter and t.source and not t.value for t in every)
    assert load_types({"wind": "S-002"})[-1].value == "S-002"
    with pytest.raises(PlanningError, match="hail"):
        load_types({"hail": "1"})


def test_every_floor_type_says_what_governs():
    kinds = {r["slug"] for r in rows("structural_loads", "rating")}
    for r in rows("structural_loads", "floor_type"):
        assert r["governs"]
        assert set(r["governs"]) <= kinds
    assert len(FLOOR_TYPES) == 3


def test_the_plan_shows_the_loads_and_the_checks():
    lay = hall(door=True, pathways=[tray()])
    crate = Load("Crate", 1300, 700, 2200, 1600, side_mm=50)
    found = structural_loads(lay, [GPU], routes=[equipment_routes(lay, crate, "Dock")])
    svg = to_svg(add_loads(floor_plan(lay), found))
    for says in ("Cabinet with half its aisles", "Crate rolls here", "most hung load",
                 "OVER an assumed", "Assumed, to be confirmed"):  # fmt: skip
        assert says in svg
    assert svg == to_svg(add_loads(floor_plan(lay), found))


def test_an_empty_hall_has_nothing_to_check():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 4000)))
    found = structural_loads(lay)
    assert (found.racks, found.checks, found.heaviest, found.assumptions) == ((), (), None, {})
    assert add_loads(floor_plan(lay), found).items
