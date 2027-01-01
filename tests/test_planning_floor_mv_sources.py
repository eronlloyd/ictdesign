"""Medium-voltage sources in a planned hall: the file's settings, where they stand and what the
results say (#980)."""

import doctest
import io
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.draw import Text
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.planning.floor import HallError
from ictdesign.planning.floor import mv_sources as module
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.hall_file import example_texts, loads
from ictdesign.planning.floor.hall_parts import materials
from ictdesign.planning.floor.hall_results import plan
from ictdesign.planning.floor.hall_services import HallPower
from ictdesign.planning.floor.handoff import handoff_pages
from ictdesign.planning.floor.mv_sources import add_sources, single_line, stand_outside
from ictdesign.planning.floor.power_sheet import notes, said
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.power_cooling import RackLoad, Services, power_and_cooling
from ictdesign.planning.reference import PlanningError
from ictdesign.power.ocp import mv_feed, mv_source
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect

from .test_planning_floor_hall_services import HALL, kinds, planned
from .test_planning_power_cooling import hall as small_hall

MV = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
dc = ["GPU*"]
"""
SOURCE = 'mv_source = "sst-34.5kv"\n'
BUSBAR = """
[[service]]
kind = "dc-busbar"
back_mm = 300
elevation_mm = 3300
"""
LONG, DEEP = 6096, 2438.4  # a 20 ft by 8 ft enclosure, the largest of the specification
CLEAR = 1829
SST = mv_source("sst-34.5kv")


def room(*doors, size=(20000, 12000)):
    return Layout(Floor("Hall", rect(0, 0, *size), keepouts=[
        Keepout(f"D{i}", rect(*d), kind="door") for i, d in enumerate(doors, 1)]))  # fmt: skip


def feed(pods=2, spare=1):
    return mv_feed(SST, {f"Pod {i}": 3840 for i in range(1, pods + 1)}, rating_mw=5, spare=spare)


@pytest.fixture(scope="module")
def fed():
    return planned(HALL + MV + SOURCE + BUSBAR)


@pytest.fixture(scope="module")
def made(fed):
    return fed[3][0]


def test_the_example_runs():
    assert doctest.testmod(module).failed == 0


# --- where they stand -------------------------------------------------------------------------


def test_sources_stand_in_a_line_with_working_space_round_each():
    found = stand_outside(room(size=(30000, 12000)), feed(), wall="north", clear_mm=CLEAR)
    step = LONG + CLEAR
    assert [u.box_mm for u in found.units] == [
        (n * step, -CLEAR - DEEP, n * step + LONG, -CLEAR) for n in range(3)
    ]
    assert [(u.name, u.spare) for u in found.units] == [
        ("SST-1", False), ("SST-2", False), ("SST-R1", True)]  # fmt: skip
    assert found.problem() is None


@pytest.mark.parametrize("wall", module.WALLS)
def test_a_full_wall_starts_another_line_farther_out(wall):
    # 12 m holds one enclosure and its space; 20 m holds two
    found = stand_outside(room(), feed(pods=3), wall=wall, clear_mm=CLEAR)
    boxes = [u.box_mm for u in found.units]
    assert len(boxes) == 4
    grown = [(a - CLEAR + 1, b - CLEAR + 1, c + CLEAR - 1, d + CLEAR - 1) for a, b, c, d in boxes]
    for i, box in enumerate(grown):
        assert not boxes_overlap(box, (0, 0, 20000, 12000))
        assert not any(boxes_overlap(box, b) for j, b in enumerate(boxes) if j != i)
    lines = {b[1] if wall in ("north", "south") else b[0] for b in boxes}
    assert len(lines) == (2 if wall in ("north", "south") else 4)


def test_a_doors_way_out_stays_open():
    # a door 1.2 m wide, 7 m along the north wall: the first source still fits before it
    found = stand_outside(room((7000, 0, 1200, 100)), feed(), wall="north", clear_mm=CLEAR)
    starts = [u.box_mm[0] for u in found.units]
    assert starts == [0, 7000 + 1200 + 300, 0]
    found = stand_outside(room((6000, 0, 1200, 100)), feed(), wall="north", clear_mm=CLEAR)
    assert [u.box_mm[0] for u in found.units] == [7500, 7500, 7500]


def test_a_door_in_a_slanted_or_recessed_wall_counts_for_the_side_it_faces():
    # the north wall runs back 2 m from west to east, and its door is 1 m inside the corner
    outline = [(0, 0), (20000, 2000), (20000, 12000), (0, 12000)]
    for points in (outline, outline[::-1]):
        door = Keepout("D1", rect(9400, 950, 1200, 100), kind="door")
        found = stand_outside(Layout(Floor("Hall", points, keepouts=[door])), feed(),
                              wall="north", clear_mm=CLEAR)  # fmt: skip
        assert [u.box_mm[0] for u in found.units] == [0, 10900, 0]


def test_left_out_the_wall_is_the_longest_of_those_with_the_fewest_doors():
    clear = {"clear_mm": CLEAR}
    north, south = (3000, 0, 1200, 100), (3000, 11900, 1200, 100)
    west = (0, 3000, 100, 1200)
    assert stand_outside(room(), feed(), **clear).wall == "north"
    assert stand_outside(room(north, west), feed(), **clear).wall == "south"
    assert stand_outside(room(north, south, west), feed(), **clear).wall == "east"


def test_doors_that_leave_no_place_are_a_problem():
    doors = [(x, 0, 1200, 100) for x in range(1000, 20000, 5000)]
    found = stand_outside(room(*doors), feed(), wall="north", clear_mm=CLEAR)
    assert not found.units
    wrong = found.problem()
    assert wrong.kind == "mv-place" and "north wall" in wrong.message and "mv_wall" in wrong.message


@pytest.mark.parametrize("wrong", [{"wall": "up", "clear_mm": 0}, {"clear_mm": -1}])
def test_a_wrong_place_is_refused(wrong):
    with pytest.raises(HallError):
        stand_outside(room(), feed(), **wrong)


# --- no power racks ---------------------------------------------------------------------------


def test_racks_on_the_sources_need_no_power_racks():
    lay, places = small_hall(gpus=16, free=30)
    dc = [RackLoad("GPU*", 120, 0.85, "dc")]
    with_racks = power_and_cooling(lay, dc, places, Services(rise_c=12))
    direct = power_and_cooling(lay, dc, places, Services(rise_c=12, mv_source="sst-34.5kv"))
    assert with_racks.pods[0].power_racks_needed > 0
    pod = direct.pods[0]
    assert (pod.power_racks, pod.power_racks_needed, pod.dc_kw) == (0, 0, 1920)
    assert pod.places_needed < with_racks.pods[0].places_needed
    # 1,920 kW through sources 98 % efficient, and the pumps
    pumps = sum(g.input_kw for g in direct.gear)
    assert pod.feed_kw == pytest.approx(1920 / 0.98 + pumps, abs=0.1)
    assert [b.loads_kw for b in direct.mv.blocks] == [{"Pod 1": 1920}]
    assert "power_rack_efficiency_pct" not in direct.assumptions


def test_a_pod_too_large_for_one_source_is_a_problem():
    lay, places = small_hall(gpus=16, free=14)
    found = power_and_cooling(lay, [RackLoad("GPU*", 400, 0.85, "dc")], places,
                              Services(mv_source="sst-34.5kv", mv_rating_mw=5))  # fmt: skip
    assert kinds(found.check())["mv-source"] == 1


@pytest.mark.parametrize("wrong", [{"mv_source": "sst-1kv"}, {"mv_rating_mw": 7},
                                   {"mv_spare": -1}])  # fmt: skip
def test_a_source_that_cannot_be_is_refused(wrong):
    lay, places = small_hall()
    services = replace(Services(mv_source="sst-34.5kv"), **wrong)
    with pytest.raises(PlanningError):
        power_and_cooling(lay, [RackLoad("GPU*", 120, 0.85, "dc")], places, services)


# --- in the hall's file -----------------------------------------------------------------------


def test_the_hall_keeps_fewer_places_and_has_no_power_racks(fed, made):
    hall = fed[0]
    assert hall.kept_positions() < loads(HALL + MV + BUSBAR).kept_positions()
    assert not any(p.power_racks for p in made.served.power.pods)
    assert made.served.sources.feed.load_kw == sum(p.dc_kw for p in made.served.power.pods)


def test_rows_on_the_sources_need_a_busbar(made):
    d = made.design
    assert not kinds(made.served.check(made.layout, d.cabling, joins=False))["no-busbar"]
    bare = planned(HALL + MV + SOURCE)[3][0]
    wrong = kinds(bare.served.check(bare.layout, bare.design.cabling, joins=False))
    assert wrong["no-busbar"] > 0


def test_the_settings_reach_the_plan():
    more = SOURCE + 'mv_rating_mw = 10\nmv_spare = 2\nmv_wall = "east"\nmv_clear_mm = 2500\n'
    hall, rules, _, done = planned(HALL + MV + more + BUSBAR)
    found = done[0].served.sources
    assert (found.feed.rating_mw, found.feed.spare, found.wall, found.clear_mm) == (
        10, 2, "east", 2500)  # fmt: skip
    edge = done[0].layout.floor.bounds[2]
    assert min(u.box_mm[0] for u in found.units) == edge + 2500
    listed = {v.what for v in assumptions(hall, done[0], rules).values}
    assert not listed & {"power.mv_rating_mw", "power.mv_spare", "power.mv_wall",
                         "power.mv_clear_mm"}  # fmt: skip


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ('mv_wall = "north"', "mv_source"),
        (SOURCE + 'mv_wall = "up"', "north, south"),
        (SOURCE + "mv_clear_mm = -1", "0 or more"),
        (SOURCE + "mv_rating_mw = 7", "MW"),
        ('mv_source = "sst"', "sst"),
    ],
)
def test_a_wrong_setting_is_an_error_that_says_what_to_do(text, says):
    with pytest.raises(RuleError, match=says):
        loads(HALL + MV + text + "\n")


def test_sources_need_cabinets_that_take_dc():
    with pytest.raises(RuleError, match="as dc"):
        HallPower(it_kw={"*": 10}, mv_source="sst-34.5kv")


def test_the_plan_shows_them_and_what_is_assumed(fed, made):
    hall, rules, _, _ = fed
    d = plan(hall, made.design, made)
    names = {u.name for u in made.served.sources.units}
    drawn = {i.text for i in d.items if isinstance(i, Text) and i.layer == "mv-sources"}
    assert drawn == names
    listed = assumptions(hall, made, rules)
    what = {v.what: v for v in listed.values if v.what.startswith("power.mv")}
    assert {"power.mv_rating_mw", "power.mv_spare", "power.mv_wall", "power.mv_clear_mm"} <= set(
        what
    )
    assert what["power.mv_wall"].ask == "architect"
    assert what["power.mv_rating_mw"].ask == "electrical engineer"
    assert "power.power_rack" not in listed


def test_the_results_say_where_they_stand(made):
    told = said(made.served, made.layout)["mv_sources"]
    found = made.served.sources
    assert told["wall"] == found.wall and len(told["units"]) == found.feed.count
    assert told["load_kw"] == found.feed.load_kw
    line = next(n for n in notes(made.served) if "medium-voltage sources of" in n)
    assert "no power racks" in line and f"{found.wall} wall" in line


def test_the_bill_and_the_handoff_list_them(fed, made):
    hall, rules, _, _ = fed
    found = made.served.sources
    lines = [x for x in materials(made) if x[2] == "generic:sst-34.5kv"]
    assert [x[0] for x in lines] == [found.feed.count]
    text = {i.text for page in handoff_pages(hall, made, rules) for i in page.items
            if isinstance(i, Text)}  # fmt: skip
    assert {"MEDIUM-VOLTAGE SOURCES", "SST-R1"} <= text


def test_a_hall_with_none_is_drawn_as_it_was(made):
    empty = replace(made.served.sources, units=())
    d = module.Drawing()
    assert add_sources(d, empty) is d and not d.items


def test_the_single_line_lists_only_what_nobody_confirmed(made):
    served = made.served
    text = {i.text for i in single_line(served.sources, served.power.assumptions).items
            if isinstance(i, Text)}  # fmt: skip
    assert any("98 % efficient" in t for t in text)
    agreed = {k: replace(v, status="confirmed") for k, v in served.power.assumptions.items()}
    text = {i.text for i in single_line(served.sources, agreed).items if isinstance(i, Text)}
    assert not any("98 % efficient" in t for t in text)


def test_the_command_writes_the_single_line(tmp_path):
    (tmp_path / "hall.toml").write_text(HALL + MV + SOURCE + BUSBAR)
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    out = io.StringIO()
    main(["hall-plan", str(tmp_path / "hall.toml"), "-o", str(tmp_path / "out")],
         out=out, err=out, stdin=io.StringIO())  # fmt: skip
    assert (tmp_path / "out" / "layout-1-sources.svg").exists(), out.getvalue()
