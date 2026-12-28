"""Cooling air through a raised floor (#1140): a panel's air, the panels of each cold aisle, what
leaks and what trays leave of the space under the floor."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.draw.svg import to_svg
from ictdesign.spaces import raised_floor_airflow as module
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, Structure, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import RaisedFloor, RaisedFloorError, panels
from ictdesign.spaces.raised_floor_airflow import (
    airflow_plan,
    check_airflow,
    check_plenum,
    lay_airflow,
    leakage_m3_per_h,
    panel_airflow_m3_per_h,
    plenum_cuts,
)

CABINET = rack_type("generic-cabinet-42u-600x1070")
RATED_PA = module.RATED_PA


def suite(upright=False, *, rows=((1, 1330, "south"), (2, 4200, "north")), pathways=()):
    """Two rows of four across a cold aisle 1,800 mm wide on the tile lines; or turned."""
    turn = {"south": "east", "north": "west"}
    racks = []
    for n, at, facing in rows:
        for i in range(4):
            along = 1200 + 600 * i
            x, y = (at, along) if upright else (along, at)
            racks.append(PlacedRack(Rack(CABINET, name=f"R{n}-{i + 1}"), x, y,
                                    turn[facing] if upright else facing,
                                    RackGroup(f"row-{n}", f"Row {n}")))  # fmt: skip
    room = Floor("Suite", rect(0, 0, 7200, 7200), structure=Structure(raised_floor_mm=750))
    return Layout(room, racks=racks, pathways=list(pathways))


def tray(name, start, end, height_mm=-300, width_mm=300, depth_mm=100):
    return Pathway(name, (start, end), width_mm, height_mm, "underfloor", depth_mm=depth_mm)


def test_the_examples_run():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


# --- a panel ---


def test_a_panel_gives_its_rating_at_the_rated_pressure():
    # 765 cfm × 60 × 0.0283168 m³/ft³ = 1,299.7 m³/h
    assert panel_airflow_m3_per_h("perforated-1250", RATED_PA) == 1300
    assert panel_airflow_m3_per_h("perforated-1250", RATED_PA, damper=True) == 975


@pytest.mark.parametrize(("pa", "cfm"), [(4.98, 357), (9.96, 496), (14.95, 602), (19.93, 689)])
def test_the_square_root_is_near_the_makers_table_and_never_over_it(pa, cfm):
    # Tate, DirectPerf 25% cut sheet, without a damper, at 0.02 to 0.08 in of water
    table = cfm * 1.699011
    assert 0.95 * table < panel_airflow_m3_per_h("perforated-1250", pa) <= table


def test_a_panel_with_no_rating_or_no_pressure_says_so():
    with pytest.raises(RaisedFloorError, match="no airflow"):
        panel_airflow_m3_per_h("concrete-1250")
    with pytest.raises(RaisedFloorError, match="with a damper"):
        panel_airflow_m3_per_h("grate-1000", damper=True)
    for pa in (0, -5, float("nan")):
        with pytest.raises(RaisedFloorError, match="pressure"):
            panel_airflow_m3_per_h("grate-1000", pa)


def test_every_airflow_panel_has_its_air_and_no_other_does():
    for p in panels():
        assert (p.airflow_m3_per_h is not None) == (p.kind == "airflow")


# --- the cold aisles ---


@pytest.mark.parametrize("upright", [False, True])
def test_each_aisle_gets_enough_panels_and_not_one_too_many(upright):
    layout = suite(upright)
    floor = lay_airflow(RaisedFloor.of(layout), layout, {"*": 5}, slug="perforated-1250",
                        pressure_pa=RATED_PA)  # fmt: skip
    found = check_airflow(floor, layout, {"*": 5}, pressure_pa=RATED_PA)
    (aisle,) = found.aisles
    # 40 kW at 12 °C needs 40 / (1.2 × 1.006 × 12) m³/s = 9,940 m³/h; a panel's racks get
    # 93 % of 1,300, so 9 panels are enough and 8 are not
    assert aisle.need_m3_per_h == 9940 and len(aisle.panels) == 9
    assert found.ok and not found.problems
    assert len(aisle.racks) == 8 and aisle.places == 12


def test_a_hot_rack_has_a_panel_right_in_front_of_it():
    layout = suite()
    floor = lay_airflow(RaisedFloor.of(layout), layout, {"R2-3": 12, "*": 1})
    assert next(iter(floor.changed)) == floor.tile_at((2700, 3900)).name
    assert check_airflow(floor, layout, {"R2-3": 12, "*": 1}).ok


def test_a_closed_aisle_keeps_all_its_air():
    layout = suite()
    floor = lay_airflow(RaisedFloor.of(layout), layout, {"*": 5}, slug="grate-1000")
    is_open = check_airflow(floor, layout, {"*": 5}).aisles[0]
    shut = check_airflow(floor, close_aisles(layout, "cold"), {"*": 5}).aisles[0]
    assert shut.closed and shut.air_m3_per_h == pytest.approx(2 * is_open.air_m3_per_h, abs=1)
    fewer = lay_airflow(floor, close_aisles(layout, "cold"), {"*": 5}, slug="grate-1000")
    assert len(fewer.changed) == len(floor.changed) / 2


def test_an_aisle_too_small_for_its_heat_is_filled_and_reported():
    layout = suite()
    floor = lay_airflow(RaisedFloor.of(layout), layout, {"*": 60})
    found = check_airflow(floor, layout, {"*": 60})
    (p,) = found.problems
    assert len(floor.changed) == 12 and not found.ok
    assert (p.kind, p.severity) == ("aisle-air", "error")


def test_panels_already_laid_are_replaced_and_stronger_ones_kept():
    layout = suite()
    floor = RaisedFloor.of(layout, changed={"AA01": "concrete-2500", "AB01": "grate-1000"})
    laid = lay_airflow(floor, layout, {"*": 5}).changed
    assert laid["AA01"] == "concrete-2500" and "AB01" not in laid


def test_a_panel_out_of_the_cold_aisles_and_a_rack_at_none_are_warnings():
    layout = suite(rows=((1, 1330, "south"),))
    floor = RaisedFloor.of(layout, changed={"AA01": "grate-1000"})
    found = check_airflow(floor, layout, {"R1-1": 5})
    assert {p.kind: p.refs for p in found.problems} == {
        "no-cold-aisle": ("R1-1",),
        "stray-panel": ("AA01",),
        "no-heat": ("R1-2", "R1-3", "R1-4"),
    }
    assert found.ok and not found.aisles


def test_heat_that_is_no_heat_is_refused():
    layout = suite()
    with pytest.raises(RaisedFloorError, match="R1"):
        check_airflow(RaisedFloor.of(layout), layout, {"R1": -1})


# --- leaks ---


def test_leaks_by_hand():
    floor = RaisedFloor.of(suite())
    # 51.84 m² × 0.4 % = 0.20736 m² at sqrt(2 × 12.5 / (1.2 × 2.914)) = 2.674 m/s: 0.5544 m³/s
    assert leakage_m3_per_h(floor, 12.5) == pytest.approx(1996, abs=2)
    assert leakage_m3_per_h(floor, 50) == pytest.approx(2 * 1996, abs=4)
    assert leakage_m3_per_h(floor, joints_share=0) == 0


def test_an_open_cutout_leaks_ten_times_a_sealed_one():
    floor = module.replace(RaisedFloor.of(suite()), cutouts=((100, 100, 300, 300),))
    sealed = leakage_m3_per_h(floor, 25, joints_share=0)
    is_open = leakage_m3_per_h(floor, 25, joints_share=0, sealed=False)
    assert is_open == pytest.approx(10 * sealed, abs=5)


# --- the space under the floor ---


def test_what_trays_take_by_hand():
    floor = RaisedFloor.of(suite())  # 675 mm from the slab to the stringers, 7,200 mm wide
    along = tray("Along", (600, 1200), (6600, 1200))
    x, y = plenum_cuts(floor, [along])
    # air along x meets the tray's end, 300 × 100; air along y meets its side, 6,000 mm and, as a
    # pathway's boxes reach round its corners, half its width more at each end
    assert x.blocked_percent == pytest.approx(100 * 300 * 100 / (7200 * 675), abs=0.05)
    assert y.blocked_percent == pytest.approx(100 * 6300 * 100 / (7200 * 675), abs=0.05)
    assert y.clear_mm == pytest.approx(675 - 100 * 6300 / 7200, abs=0.5)


def test_trays_over_each_other_add_and_overlaps_count_once():
    floor = RaisedFloor.of(suite())
    low, high = (tray(n, (600, 1200), (6600, 1200), z) for n, z in (("Low", -600), ("High", -300)))
    one, two = plenum_cuts(floor, [low])[1], plenum_cuts(floor, [low, high])[1]
    assert two.blocked_percent == pytest.approx(2 * one.blocked_percent, abs=0.15)
    assert plenum_cuts(floor, [low, low])[1].blocked_percent == one.blocked_percent


def test_overhead_trays_take_nothing():
    over = Pathway("Over", ((600, 1200), (6600, 1200)), 300, 2700)
    x, y = plenum_cuts(RaisedFloor.of(suite()), [over])
    assert x.blocked_percent == y.blocked_percent == 0 and x.clear_mm == 675


def test_too_little_room_for_the_air_is_a_warning():
    floor = RaisedFloor.of(suite())
    assert not check_plenum(floor, [])
    (p,) = check_plenum(floor, [tray("Along", (600, 1200), (6600, 1200))])
    assert (p.kind, p.severity, p.refs) == ("plenum", "warning", ("Along",))
    low = module.replace(floor, height_mm=450)
    assert "take up" not in check_plenum(low, [])[0].message


# --- drawing ---


@pytest.mark.parametrize("upright", [False, True])
def test_the_plan_says_what_each_aisle_gets(upright):
    layout = suite(upright)
    floor = lay_airflow(RaisedFloor.of(layout), layout, {"*": 5})
    svg = to_svg(airflow_plan(floor, check_airflow(floor, layout, {"*": 5})))
    assert "40 kW: " in svg and "9,940 m³/h" in svg and "Airflow panel" in svg


@pytest.mark.parametrize("upright", [False, True])
def test_a_row_that_faces_no_other_can_have_air_in_front_of_it(upright):
    layout = suite(upright, rows=((1, 1330, "south"),))
    floor = RaisedFloor.of(layout)
    heat = {f"R1-{i}": 2 for i in range(1, 5)}
    assert not lay_airflow(floor, layout, heat).changed
    laid = lay_airflow(floor, layout, heat, front_mm=1200)
    found = check_airflow(laid, layout, heat, front_mm=1200)
    assert [a.name for a in found.aisles] == ["Row 1"] and found.ok
    k = 0 if upright else 1
    front = max(r.box_mm[k + 2] for r in layout.racks)
    for t in laid.tiles:
        if t.panel.kind == "airflow":
            assert front <= t.box[k] and t.box[k + 2] <= front + 1200 + 1


def test_a_stretch_of_a_row_broken_by_a_corridor_has_air_of_its_own():
    layout = suite(rows=((1, 1330, "south"),))
    first, *others = layout.racks
    layout = replace(layout, racks=[first, *(replace(r, x_mm=r.x_mm + 1200) for r in others)])
    heat = {f"R1-{i}": 2 for i in range(1, 5)}
    found = check_airflow(RaisedFloor.of(layout), layout, heat, front_mm=1200)
    assert [a.name for a in found.aisles] == ["Row 1, part 1", "Row 1, part 2"]


def test_no_airflow_panel_goes_on_a_tile_to_skip():
    layout = suite()
    floor = RaisedFloor.of(layout)
    heat = {r.rack.name: 2 for r in layout.racks}
    first = set(lay_airflow(floor, layout, heat).changed)
    shut = set(sorted(first)[:2])
    again = set(lay_airflow(floor, layout, heat, skip=shut).changed)
    assert first and again and not again & shut
