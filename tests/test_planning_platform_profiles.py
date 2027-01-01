"""Halls held against OCP platform profiles (#935)."""

import json
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.platform_profiles import (
    MEASURES,
    check_hall,
    check_platform,
    platform,
    platforms,
)
from ictdesign.planning.reference import PlanningError
from ictdesign.planning.structural_loads import FloorRatings
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import Floor, Keepout, Layout, RackGroup, Structure, rect
from ictdesign.spaces.hall import aisle_profile, rack_envelopes
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import panel

CABINET = rack_type("generic-cabinet-42u-600x1070")
RATED = FloorRatings(distributed_kn_m2=12, concentrated_kn=7, rolling_kn=7)


def hall(cold=1500, hot=1200, *, doors=(), columns=(), turned=False, **floor):
    """Three rows, 2 m from the west wall and 3 m from the east one, or the same turned."""
    size = (11000, 9000)
    room = rect(0, 0, *(size[::-1] if turned else size))
    lay = Layout(Floor("Hall", room, [*doors, *columns], **{"ceiling_mm": 4000} | floor))
    y = 1500
    for k, name in enumerate("abc"):
        racks = [Rack(CABINET, name=f"{name}{i}") for i in range(10)]
        facing = ("east", "west") if turned else ("south", "north")
        at = (y, 2000) if turned else (2000, y)
        lay.row(racks, at, facing=facing[k % 2], group=RackGroup(name, name))
        y += 1070 + (hot if k % 2 else cold)
    return lay


def found(layout, profile="ocp-colo", **kw):
    """The value and the grade of each measure."""
    report = check_platform(layout, profile, **kw)
    return {f.attribute.measure: (f.value, f.grade) for f in report.findings}


def door(name, width=1200, height=2400, uses=(), y=500):
    return Keepout(name, rect(0, y, 100, width), "door", z_max_mm=height, uses=uses)


# --- the data


def test_every_attribute_has_a_clause_and_a_source():
    for p in platforms().values():
        assert p.source and p.attributes
        for a in p.attributes:
            assert a.clause and a.clause in a.source and a.measure in MEASURES
            if a.optimum_value is not None:  # the optimum is the harder one
                assert (
                    (a.optimum_value < a.acceptable_value)
                    if a.most
                    else (a.optimum_value > a.acceptable_value)
                )


@pytest.mark.parametrize(
    ("slug", "grade", "row"),
    [("ocp-colo", "acceptable", "ocp-colo-acceptable"), ("ocp-colo", "optimum", "ocp-colo-optimum"),
     ("deschutes-redmond-hac", "acceptable", "deschutes-redmond-hac"),
     ("ocp-ml", "acceptable", "ocp-ml")],
)  # fmt: skip
def test_the_values_agree_with_the_aisle_profiles(slug, grade, row):
    asked = {a.measure: getattr(a, f"{grade}_value") for a in platform(slug).attributes}
    p = aisle_profile(row)
    assert asked["cold_aisle_least"] == pytest.approx(p.cold_aisle_mm)
    assert asked["hot_aisle_least"] == pytest.approx(p.hot_aisle_mm)
    assert asked["ceiling"] == pytest.approx(p.ceiling_mm)


def test_the_ml_rack_agrees_with_its_envelope():
    asked = {a.measure: a.acceptable_value for a in platform("ocp-ml").attributes}
    env = rack_envelopes()["ocp-ml-rack"]
    assert asked["floor_uniform"] == pytest.approx(env.load_kn_m2, abs=0.05)
    assert asked["cabinet_height_most"] == pytest.approx(env.height_mm)


def test_an_unknown_platform_names_those_there_are():
    with pytest.raises(PlanningError, match="ocp-colo"):
        platform("ocp")


# --- aisles and ways


@pytest.mark.parametrize("turned", [False, True])
def test_aisles_and_ways_across_the_rows(turned):
    got = found(hall(turned=turned), "deschutes-redmond-hac")
    assert got["cold_aisle_least"] == (1500, "acceptable")
    assert got["hot_aisle_least"] == (1200, "not-acceptable")
    assert got["cross_way_widest"] == (3000, "not-acceptable")  # 10 ft is 3,048 mm
    assert got["cross_way_second"] == (2000, "acceptable")
    assert got["row_length_least"] == (6000, "not-acceptable")


def test_a_column_narrows_a_way():
    c = Keepout("C1", rect(9000, 4000, 400, 400), "column")
    got = found(hall(columns=[c]), "deschutes-redmond-hac")
    assert got["cross_way_widest"][0] == 2000
    assert got["cross_way_second"][0] == 1600  # C1 to the wall


def test_rows_from_wall_to_wall_have_no_way():
    lay = Layout(Floor("Hall", rect(0, 0, 6000, 6000)))
    racks = [Rack(CABINET) for _ in range(10)]
    lay.row(racks, (0, 2000), group=RackGroup("a", "a"))
    got = found(lay, "deschutes-redmond-hac")
    assert got["cross_way_widest"] == (0, "not-acceptable")


def test_a_rounded_inch_still_meets_its_value():
    cold = found(hall(cold=1371), "deschutes-redmond-hac")["cold_aisle_least"]
    assert cold == (1371, "acceptable")  # 54 in is 1,371.6 mm
    assert found(hall(cold=1370), "deschutes-redmond-hac")["cold_aisle_least"][1] != "acceptable"


def test_the_hot_aisle_has_a_most_as_well():
    got = found(hall(hot=2700), "deschutes-redmond-hac")
    assert got["hot_aisle_least"][1] == "acceptable"
    assert got["hot_aisle_most"] == (2700, "not-acceptable")


def test_an_empty_hall_is_not_known():
    report = check_platform(Layout(Floor("Hall", rect(0, 0, 9000, 9000))), "deschutes-redmond-hac")
    grades = {f.attribute.measure: f.grade for f in report.findings}
    assert grades["cold_aisle_least"] == grades["cabinet_depth_most"] == "not-known"


# --- the floor


def test_ratings_reach_both_grades():
    got = found(hall(), ratings=FloorRatings(distributed_kn_m2=7.17, concentrated_kn=4.5,
                                             rolling_kn=4.4))  # fmt: skip
    assert got["floor_uniform"] == (7.17, "acceptable")
    assert got["floor_point"] == (4.5, "acceptable")
    assert got["floor_rolling"] == (4.4, "not-acceptable")
    assert {found(hall(), ratings=RATED)[k][1] for k in
            ("floor_uniform", "floor_point", "floor_rolling")} == {"optimum"}  # fmt: skip


def test_the_library_s_usual_rating_is_nobody_s():
    assert found(hall())["floor_uniform"] == (None, "not-known")
    given = Structure(distributed_kn_m2=7.2, source="S-001")
    assert found(hall(structure=given))["floor_uniform"] == (7.2, "acceptable")


def test_a_low_point_rating_needs_notes():
    report = check_platform(hall(), "ocp-colo", ratings=replace(RATED, concentrated_kn=5))
    [f] = [f for f in report.findings if f.note]
    assert f.attribute.measure == "floor_point" and "5.56 kN" in f.note


def test_the_weaker_of_the_panel_and_the_slab_counts():
    p = panel("concrete-1250")
    weak = found(hall(), ratings=FloorRatings(distributed_kn_m2=5), panel=p)
    assert weak["floor_uniform"] == (5, "not-acceptable")
    assert weak["floor_point"][0] == p.design_kn  # the slab's isn't given
    assert found(hall(), ratings=replace(RATED, concentrated_kn=5), panel=p)["floor_point"][0] == 5


def test_a_panel_with_no_rating_is_not_known_under_a_good_slab():
    bare = replace(panel("concrete-1250"), uniform_kn_m2=None)
    got = found(hall(), ratings=RATED, panel=bare)
    assert got["floor_uniform"] == (None, "not-known")
    rated = replace(bare, uniform_kn_m2=11)
    assert found(hall(), ratings=RATED, panel=rated)["floor_uniform"] == (11, "acceptable")


def test_the_access_floor_has_to_be_higher_for_air():
    lay = hall(structure=Structure(raised_floor_mm=600))
    assert found(lay)["access_floor"] == (600, "optimum")
    air = found(lay, air_under_floor=True)
    assert air["access_floor_air"] == (600, "acceptable") and "access_floor" not in air
    assert found(hall())["access_floor"] == (None, "optimum")


# --- doors


def test_the_best_door_for_equipment_counts():
    lay = hall(doors=[door("Small", 900, 2300, ("equipment",)), door("Big", 1200, 2400, y=3000),
                      door("Fire", 3000, 3000, ("emergency",), y=5000)])  # fmt: skip
    assert found(lay)["door_width"] == (900, "acceptable")  # the one marked, though Big is wider
    lay = hall(doors=[door("Small", 900, 2300), door("Big", 1800, 2400, y=3000),
                      door("Wide", 2000, 2000, y=5000)])  # fmt: skip
    got = found(lay)
    assert got["door_width"] == (1800, "optimum") and got["door_height"] == (2400, "optimum")


def test_a_door_with_no_height_is_not_known():
    got = found(hall(doors=[door("Way in", height=None)]))
    assert got["door_width"][1] == "acceptable" and got["door_height"] == (None, "not-known")
    assert found(hall())["door_width"] == (None, "not-known")


def test_the_way_from_the_dock_is_given():
    got = found(hall(), dock_mm=(800, 2700))
    assert got["dock_width"] == (800, "not-acceptable")
    assert got["dock_height"] == (2700, "optimum")
    with pytest.raises(PlanningError, match="above zero"):
        check_platform(hall(), "ocp-colo", dock_mm=(0, 2700))


# --- the report


def test_problems_name_the_clause_and_what_is_missing():
    report = check_platform(hall(hot=850), "ocp-colo")
    wrong = report.problems()
    [aisle] = [p for p in wrong if p.is_error]
    assert aisle.kind == "hot_aisle_least"
    assert aisle.message == "Hot aisle: 850 mm (b to c); 6.06 asks for at least 900 mm."
    assert "6.06" in aisle.source and report.grade == "not-acceptable" and not report.ok
    assert {p.kind for p in wrong if p.warning} == {
        f.attribute.measure for f in report.of("not-known")}  # fmt: skip


def test_the_grade_is_the_lowest():
    best = hall(doors=[door("Way in", 1800, 2400)], ceiling_mm=4500)
    report = check_platform(best, "ocp-colo", ratings=RATED, dock_mm=(2400, 2700))
    assert report.grade == "optimum" and not report.problems("optimum")
    lower = check_platform(replace(best, floor=replace(best.floor, ceiling_mm=4000)), "ocp-colo",
                           ratings=RATED, dock_mm=(2400, 2700))  # fmt: skip
    assert lower.grade == "acceptable" and not lower.problems()
    assert [p.kind for p in lower.problems("optimum")] == ["ceiling"]


def test_one_value_counts_for_both_grades():
    """Deschutes has no optimum, so asking for it changes nothing."""
    report = check_platform(hall(), "deschutes-redmond-hac")
    assert report.problems("optimum") == report.problems()


def test_the_hall_s_file_gives_the_ratings():
    plain = example()
    assert check_hall(plain, hall(), "ocp-colo").of("not-known")
    rated = replace(plain, room=replace(plain.room, distributed_kn_m2=7.2, rolling_kn=6))
    got = {f.attribute.measure: f for f in check_hall(rated, hall(), "ocp-colo").findings}
    assert got["floor_uniform"].value == 7.2 and got["floor_rolling"].grade == "acceptable"


# --- the command


def test_the_command_exits_by_what_it_finds(tmp_path, capsys):
    file = tmp_path / "hall.json"
    file.write_text(dumps(hall()), encoding="utf-8")
    ask = ["hall-profile", str(file), "--profile", "ocp-colo"]
    assert main(ask) == 0
    assert main([*ask, "--strict"]) == 1  # what isn't known
    assert main([*ask, "--grade", "optimum"]) == 1  # the ceiling
    capsys.readouterr()
    assert main([*ask, "--dock-mm", "800", "2400", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["grade"] == "not-acceptable" and data["findings"][0]["value"] == 800
    assert main(["hall-profile", "--list"]) == 0
    assert "deschutes-redmond-hac" in capsys.readouterr().out
    assert main(["hall-profile", str(file)]) == main([*ask[:2], "--profile", "no"]) == 2
