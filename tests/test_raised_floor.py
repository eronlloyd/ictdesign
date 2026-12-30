"""Raised floor framing and load checks (spaces.raised_floor), against hand calculations."""

from dataclasses import replace

import pytest

from ictdesign.data import rows
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.floor import Floor, Grid, Keepout, Layout, PlacedRack, Structure, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import (
    FloorLoad,
    RaisedFloor,
    RaisedFloorError,
    check_loads,
    check_move,
    framing_plan,
    panel,
    panels,
    panels_for,
    rack_load,
    understructure,
)

LB_KN = 0.0044482216
KG_KN = 0.00980665


def kinds(problems):
    return [p.kind for p in problems]


def floor_of(w=2400, d=1800, **more):
    return RaisedFloor(rect(0, 0, w, d), Grid(pitch_mm=600), **more)


def one_foot(x, y, kn, name="Post"):
    return FloorLoad(name, (x - 50, y - 50, x + 50, y + 50), kn / KG_KN, ((x, y),))


# --- the data ------------------------------------------------------------------------------


def test_every_row_has_a_source_and_waits_for_validation():
    for table in ("panel", "understructure", "rule"):
        for r in rows("raised_floors", table):
            assert r["source"]
            if r.get("basis") != "ours":
                assert "needs validation" in r["source"], r["slug"]


def test_a_panel_is_rated_in_pounds_and_read_in_kn():
    p = panel("concrete-1250")
    assert p.design_kn == pytest.approx(1250 * LB_KN)
    assert p.rolling_kn(10) == pytest.approx(1000 * LB_KN)
    assert p.rolling_kn(11) == pytest.approx(800 * LB_KN)
    assert p.weight_kn_m2 == pytest.approx(8 * 0.04788026, rel=1e-6)
    assert p.uniform_kn_m2 is None


def test_ultimate_is_over_design_on_every_panel():
    assert all(p.ultimate_kn > p.design_kn for p in panels())


def test_understructure_values():
    u = understructure()
    assert u.pedestal_kn == pytest.approx(6000 * LB_KN)
    assert u.overturning_n_m == pytest.approx(112.98, abs=0.01)  # 1,000 in-lb


def test_unknown_slugs_name_the_ones_there_are():
    with pytest.raises(RaisedFloorError, match="concrete-1250"):
        panel("nope")
    with pytest.raises(RaisedFloorError, match="bolted-stringer"):
        understructure("nope")


# --- the framing ---------------------------------------------------------------------------


def test_a_floor_of_whole_tiles():
    f = floor_of()
    assert len(f.tiles) == 4 * 3
    assert not any(t.cut for t in f.tiles)
    assert len(f.pedestals) == 5 * 4
    assert len(f.stringers) == 4 * 4 + 5 * 3
    # 31 stringer lines of 600 mm are 18.6 m, in 1,219.2 mm lengths
    assert f.parts()[-1] == ("Stringer, 1219.2 mm", 16)


def test_a_grid_that_starts_inside_the_room_cuts_tiles_at_both_walls():
    f = RaisedFloor(rect(1000, 0, 1500, 600), Grid(origin_mm=(1200, 0), pitch_mm=600))
    assert [(t.name, t.box[0], t.box[2], t.cut) for t in f.tiles] == [
        ("AA01", 1000, 1200, True),
        ("AB01", 1200, 1800, False),
        ("AC01", 1800, 2400, False),
        ("AD01", 2400, 2500, True),
    ]


def test_a_grid_far_from_the_room_still_names_its_tiles_from_the_wall():
    near = RaisedFloor(rect(0, 0, 1200, 600), Grid(origin_mm=(0, 0), pitch_mm=600))
    far = RaisedFloor(rect(0, 0, 1200, 600), Grid(origin_mm=(6000, 3000), pitch_mm=600))
    assert near.tiles == far.tiles


def test_an_l_shaped_room_has_no_tiles_or_pedestals_in_its_notch():
    room = ((0, 0), (1800, 0), (1800, 600), (600, 600), (600, 1800), (0, 1800))
    f = RaisedFloor(room, Grid(pitch_mm=600))
    assert [t.name for t in f.tiles] == ["AA01", "AB01", "AC01", "AA02", "AA03"]
    assert (1200, 1200) not in {(p.x_mm, p.y_mm) for p in f.pedestals}
    assert len(f.pedestals) == 12


def test_a_column_on_a_corner_takes_its_pedestal_and_cuts_four_tiles():
    f = floor_of(columns=((500, 500, 700, 700),))
    assert sum(t.cut for t in f.tiles) == 4
    assert len(f.pedestals) == 20 - 1
    assert len(f.stringers) == 31 - 4


def test_a_tile_wholly_in_a_column_is_left_out():
    assert len(floor_of(columns=((500, 500, 1300, 1300),)).tiles) == 11


def test_too_low_a_floor_and_unknown_tiles_are_refused():
    with pytest.raises(RaisedFloorError, match="too low"):
        floor_of(height_mm=100)
    with pytest.raises(RaisedFloorError, match="ZZ99"):
        floor_of(changed={"ZZ99": "grate-1000"})
    with pytest.raises(RaisedFloorError, match="not of columns"):
        RaisedFloor(rect(0, 0, 600, 600), Grid(kind="columns"))


# --- loads ---------------------------------------------------------------------------------


def test_a_foot_goes_to_the_four_pedestals_as_worked_by_hand():
    # 4 kN at a quarter of the tile across and half of it down:
    # 3/4 x 1/2 to each near corner, 1/4 x 1/2 to each far one, and the panels' own weight
    r = check_loads(floor_of(), [one_foot(750, 900, 4.0)])
    at = {(p.x_mm, p.y_mm): p.load_kn for p in r.pedestals}
    own = 8 * 0.04788026 * 0.36
    assert at[600, 600] == pytest.approx(1.5 + own, abs=0.006)
    assert at[1200, 1200] == pytest.approx(0.5 + own, abs=0.006)
    assert at[0, 0] == pytest.approx(own / 4, abs=0.006)
    assert r.heaviest.load_kn == at[600, 600]


def test_pedestals_carry_all_of_the_weight():
    f = floor_of()
    r = check_loads(f, [FloorLoad("R1", (300, 300, 900, 1500), 1000, center=(600, 900))])
    own = 8 * 0.04788026 * 2.4 * 1.8
    assert sum(p.load_kn for p in r.pedestals) == pytest.approx(9.80665 + own, abs=0.1)


def test_two_cabinets_side_by_side_add_up_on_the_tile_they_share():
    loads = [FloorLoad(n, (x, 0, x + 600, 1200), 1000) for n, x in (("R1", 300), ("R2", 900))]
    r = check_loads(floor_of(), loads)
    shared = next(t for t in r.tiles if t.tile == "AB01")
    assert shared.names == ("R1", "R2")
    assert shared.load_kn == pytest.approx(2 * 1000 * KG_KN / 3, abs=0.006)  # the worst of each


def test_one_foot_over_the_design_load_is_an_error():
    design = panel("concrete-1250").design_kn
    assert check_loads(floor_of(), [one_foot(900, 900, design)]).problems == ()
    r = check_loads(floor_of(), [one_foot(900, 900, design + 0.1)])
    assert kinds(r.problems) == ["panel"]
    assert not r.ok


def test_a_third_of_a_cabinet_may_be_on_one_foot():
    # 2,000 kg: 4.90 kN a foot when it stands evenly, 6.54 on the worst, over 1,250 lb (5.56 kN)
    box = (300, 300, 900, 1500)
    r = check_loads(floor_of(), [FloorLoad("R1", box, 2000)])
    assert not r.ok and "one foot of R1 may put 6.54 kN" in r.problems[0].message
    even = check_loads(floor_of(), [FloorLoad("R1", box, 2000, center=(600, 900))])
    assert even.ok and max(t.load_kn for t in even.tiles) == pytest.approx(4.90, abs=0.01)
    # its pedestals may carry more too, and what is known stays the whole weight
    assert r.heaviest.load_kn > even.heaviest.load_kn


def test_a_center_of_gravity_shares_the_weight():
    box = (0, 0, 650, 1150)  # feet 500 by 1000 apart, in the middle of the box
    off = FloorLoad("R1", box, 2000, center=(325 + 50, 575 + 50))
    # by hand: 1/4, and a tenth of 1/2 across, and a twentieth of 1/2 down
    (case,) = off.foot_cases()
    share = [kn / off.weight_kn for kn in case]
    assert share == pytest.approx([0.175, 0.275, 0.325, 0.225])
    assert sum(share) == pytest.approx(1)
    x = sum(s * f[0] for s, f in zip(share, off.feet, strict=True))
    assert x == pytest.approx(375)  # and they hold it where it is
    two = FloorLoad("Beam", (0, 0, 1000, 100), 100, ((0, 50), (1000, 50)), (250, 50))
    assert two.foot_cases()[0] == pytest.approx([0.75 * two.weight_kn, 0.25 * two.weight_kn])


@pytest.mark.parametrize(("feet", "center"), [
    ((), (2000, 575)),
    (((0, 50), (1000, 50)), (500, 90)),
    (((0, 50),), (10, 50)),
])  # fmt: skip
def test_a_center_that_no_feet_can_hold_is_refused(feet, center):
    with pytest.raises(RaisedFloorError, match="center of gravity"):
        FloorLoad("R1", (0, 0, 650, 1150), 100, feet, center)


def test_a_push_at_the_top_of_a_pedestal_turns_its_base():
    # 25.6 kg on 600 mm: 150.6 N·m, against 1,000 in-lb (113 N·m)
    post = FloorLoad("Post 1", (880, 880, 920, 920), 300, ((900, 900),), sideways_kg=25.6)
    (p,) = check_loads(floor_of(), [post]).problems
    assert (p.kind, p.severity) == ("overturning", "warning")
    assert "151 N·m" in p.message and "113 N·m" in p.message
    assert not check_loads(floor_of(), [replace(post, sideways_kg=19)]).problems
    assert not check_loads(floor_of(height_mm=400), [post]).problems
    with pytest.raises(RaisedFloorError, match="push"):
        replace(post, sideways_kg=-1)


def test_feet_that_only_add_up_to_more_are_a_question_for_the_maker():
    design = panel("concrete-1250").design_kn
    two = [one_foot(700, 900, design * 0.6, "A"), one_foot(1100, 900, design * 0.6, "B")]
    r = check_loads(floor_of(), two)
    assert kinds(r.problems) == ["shared-panel"]
    assert r.ok


def test_feet_that_add_up_to_what_a_panel_fails_at_are_an_error():
    design = panel("concrete-1250").design_kn
    three = [one_foot(x, 900, design * 0.9, str(x)) for x in (700, 900, 1100)]
    assert kinds(check_loads(floor_of(), three).problems) == ["panel"]


def test_weight_spread_over_a_tile_is_checked_where_the_maker_rates_it():
    heavy = FloorLoad("Tank", (600, 600, 1200, 1200), 1.1 * 600 * 0.04788026 * 0.36 / KG_KN)
    assert "uniform" in kinds(check_loads(floor_of(panel_slug="composite-1250"), [heavy]).problems)
    assert "uniform" not in kinds(check_loads(floor_of(), [heavy]).problems)


def test_a_foot_on_a_cut_panel_has_no_rating():
    f = RaisedFloor(rect(0, 0, 900, 600), Grid(pitch_mm=600))
    assert kinds(check_loads(f, [one_foot(700, 300, 1)]).problems) == ["cut-panel"]


def test_a_loaded_tile_with_a_corner_in_a_column_needs_framing():
    f = floor_of(columns=((500, 500, 700, 700),))
    assert "corner" in kinds(check_loads(f, [one_foot(300, 300, 1)]).problems)


def test_a_pedestal_over_its_rating():
    f = floor_of(panel_slug="composite-2500", under_slug="va-least")
    feet = [one_foot(x, y, 11, f"{x}-{y}") for x in (580, 620) for y in (580, 620)]
    r = check_loads(f, feet)
    assert "pedestal" in kinds(r.problems)
    assert r.heaviest.load_kn > 5000 * LB_KN


def test_feet_off_the_floor_are_named():
    r = check_loads(floor_of(), [FloorLoad("R1", (2000, 0, 2600, 1200), 500)])
    assert [p.message for p in r.problems if p.kind == "off-floor"] == [
        "R1: 2 feet are on no tile."
    ]


def test_a_foot_on_the_far_wall_is_on_the_floor():
    f = floor_of()
    assert f.tile_at((2399.999, 1799.999)).name == "AD03"
    assert f.tile_at((-1, 0)) is None


@pytest.mark.parametrize("kg", [-1, float("nan"), float("inf")])
def test_a_weight_has_to_be_one(kg):
    with pytest.raises(RaisedFloorError):
        FloorLoad("R1", (0, 0, 600, 600), kg)


# --- moves ---------------------------------------------------------------------------------


def test_half_of_a_cabinet_on_one_wheel():
    # 1,000 lb is 453.6 kg on the wheel, so 907.2 kg in all
    f = floor_of()
    assert check_move(f, "R1", 907) == []
    assert kinds(check_move(f, "R1", 908)) == ["rolling"]
    assert check_move(f, "R1", 908, wheel_share=0.25) == []


def test_many_passes_take_the_lower_rating():
    assert check_move(floor_of(), "Cart", 800) == []
    assert kinds(check_move(floor_of(), "Cart", 800, passes=500)) == ["rolling"]


def test_a_panel_with_no_rolling_load_is_a_warning():
    f = floor_of(changed={"AB02": "perforated-1250"})
    found = check_move(f, "R1", 500)
    assert kinds(found) == ["rolling-unknown"]
    assert found[0].severity == "warning"


def test_panels_for_a_load():
    strong = [p.slug for p in panels_for(point_kn=8)]
    assert strong == ["concrete-2000", "concrete-2500", "composite-2500", "concrete-3000"]
    assert all(p.rolling_10_kn for p in panels_for(rolling_kn=1, kind="airflow"))


# --- with a layout -------------------------------------------------------------------------


def test_a_layout_gives_its_floor_and_takes_the_ratings_back():
    hall = Layout(
        Floor("Hall", rect(0, 0, 3000, 2400), [Keepout("C1", rect(1100, 1100, 200, 200), "column")],
              Structure(raised_floor_mm=450), grids=(Grid(pitch_mm=600),)),
        perforated=[(2700, 300)],
    )  # fmt: skip
    f = RaisedFloor.of(hall)
    assert f.height_mm == 450
    assert f.columns == ((1100, 1100, 1300, 1300),)
    assert f.tile_at((2700, 300)).panel.slug == "perforated-1250"
    st = f.structure()
    assert (st.concentrated_kn, st.rolling_kn, st.distributed_kn_m2) == (5.56, 4.448, 7.2)
    strong = RaisedFloor.of(hall, panel_slug="composite-1250").structure()
    assert strong.distributed_kn_m2 == pytest.approx(600 * 0.04788026, abs=0.001)
    with pytest.raises(RaisedFloorError, match="no raised floor"):
        RaisedFloor.of(Layout(Floor("Slab", rect(0, 0, 600, 600))))


def test_a_placed_cabinet_is_a_load():
    placed = PlacedRack(Rack(rack_type("generic-cabinet-42u-600x1070")), 600, 600)
    load = rack_load(placed, "R1", 1000)
    assert load.box == placed.box_mm
    assert load.feet[0] == (675, 675)
    assert load.foot_kn == pytest.approx(1000 * KG_KN / 3, rel=1e-3)


def test_the_plan_marks_what_is_over():
    f = floor_of()
    plan = to_svg(framing_plan(f, [one_foot(900, 900, 6)], title="Test"))
    assert "Over its rating" in plan
    assert "Over its rating" not in to_svg(framing_plan(f))


def test_a_panel_rated_on_deeper_stringers_says_so():
    usual = RaisedFloor(rect(0, 0, 1200, 1200), Grid(pitch_mm=600))
    assert not check_loads(usual, []).problems
    floor = replace(usual, changed={usual.tiles[0].name: "concrete-3000"})
    (p,) = check_loads(floor, []).problems
    assert (p.kind, p.severity) == ("understructure", "warning")
    assert "2 in deep stringers" in p.message
