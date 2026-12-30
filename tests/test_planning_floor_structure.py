"""The structural loads of a hall's file (#980): what carries it, its checks and its notes."""

import doctest
import io
import json

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor import structure
from ictdesign.planning.floor.hall_file import example_texts, load, loads, write_example
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.structure import HallStructure

SMALL = """
format = "ictdesign.hall-layout"
schema = 1
name = "Small hall"
rules = "rules.toml"
[room]
length_mm = 30000
width_mm = 17600
distributed_kn_m2 = 12
door = [
    {name = "Way in", x_mm = 0, y_mm = 900, width_mm = 100, depth_mm = 1000},
    {name = "Exit", x_mm = 29900, y_mm = 900, width_mm = 100, depth_mm = 1000},
]
[pods]
su = ["NET", "R1", "R2", "R3"]
sus = 8
network = {SPINE = 4}
mda = 4
mdas = 1
[equipment]
doors = ["Way in"]
[[equipment.load]]
name = "Rack"
length_mm = 1070
width_mm = 600
height_mm = 2100
weight_kg = 1000
side_mm = 50
[structure]
rack_systems = {R1 = "dgx-gb200"}
weight_kg = {"R*" = 1200, "*" = 800}
concentrated_kn = 2
impact_factor = 1.25
source = "Drawing S-001"
loads = {snow = "0.96 kN/m2"}
[search]
rows_along = "x"
"""


def run(folder, text):
    write_example(folder)
    file = folder / "hall.toml"
    file.write_text(text)
    out = io.StringIO()
    main(["hall-plan", str(file), "-o", str(folder / "out"), "--json", "--quiet"],
         out=out, err=io.StringIO(), stdin=io.StringIO())  # fmt: skip
    return json.loads(out.getvalue())


@pytest.fixture(scope="module")
def planned(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hall")
    return run(folder, SMALL), folder / "out"


def test_the_examples_run():
    r = doctest.testmod(structure)
    assert r.attempted and not r.failed


def test_a_hall_plan_checks_its_structural_loads(planned):
    said = planned[0]["structure"]
    check = {c["check"]: c for c in said["checks"]}
    foot = check["One foot of a cabinet"]
    # 3,245 lb is 1,471.9 kg: a quarter of it on each foot
    assert foot["load"] == pytest.approx(1471.9 * 9.80665 / 1000 / 4, abs=0.006)
    assert (foot["rating"], foot["assumed"], foot["ok"]) == (2, False, False)
    # half of 1,000 kg on one wheel, times 1.25
    wheel = check["One wheel on the way in"]
    assert wheel["load"] == pytest.approx(500 * 9.80665 / 1000 * 1.25, abs=0.006)
    assert wheel["assumed"] and not said["ok"]
    assert check["Cabinet and half its aisles"]["rating"] == 12


def test_kinds_have_their_weights_and_only_the_system_is_still_assumed(planned):
    assumed = " ".join(a["what"] for a in planned[0]["structure"]["assumed"])
    assert "R1 1,471.9 kg" in assumed and "other cabinets" not in assumed
    assert "R*" not in assumed and "moving loads" not in assumed


def test_the_notes_say_what_is_over_and_the_other_loads_have_their_values(planned):
    said = planned[0]
    notes = "\n".join(said["notes"])
    assert "structural loads: " in notes and "2 kN the floor is rated for" in notes
    other = {x["load"]: x["value"] for x in said["structure"]["other_loads"]}
    assert other["Snow"] == "0.96 kN/m2" and other["Wind"] == ""


def test_the_command_draws_the_loads(planned):
    svg = (planned[1] / "layout-1-loads.svg").read_text()
    assert "One foot of a cabinet" in svg


def test_a_raised_floor_is_checked_once_and_lends_its_weights(tmp_path):
    text = SMALL.replace('weight_kg = {"R*" = 1200, "*" = 800}\n', "").replace(
        "[search]", '[raised_floor]\nheight = 600\nweight_kg = {"*" = 900}\n[search]')  # fmt: skip
    said = run(tmp_path, text)
    names = [c["check"] for c in said["structure"]["checks"]]
    assert "One pedestal" in names and "One wheel on the way in" not in names
    assert "other cabinets" not in " ".join(a["what"] for a in said["structure"]["assumed"])
    assert len(said["notes"]) == len(set(said["notes"]))


def test_a_hall_without_the_table_has_no_structural_loads():
    hall = loads(SMALL[: SMALL.index("[structure]")])
    assert hall.structure is None and hall.check_loads(None, None) is None


@pytest.mark.parametrize(("wrong", "says"), [
    ({"floor": "raised-floor"}, r"\[raised_floor\]"),
    ({"floor": "timber"}, "timber"),
    ({"rack_systems": {"*": "abacus"}}, "abacus"),
    ({"weight_kg": {"*": 0}}, "weight"),
    ({"hanging_kn_m2": -1}, "above zero"),
    ({"above": "timber"}, "above: No structure 'timber'"),
    ({"loads": {"hail": "1"}}, "hail"),
])  # fmt: skip
def test_a_structure_that_cant_be_is_refused(wrong, says):
    with pytest.raises(RuleError, match=says):
        HallStructure(**wrong)


def test_what_is_above_picks_the_anchors():
    text = SMALL.replace("[structure]", '[structure]\nabove = "deck"')
    assert loads(text).layout().floor.structure.above == "deck"
    assert loads(SMALL).layout().floor.structure.above == ""


def test_an_impact_that_lightens_a_load_names_its_table(tmp_path):
    hall = loads(SMALL.replace("impact_factor = 1.25", "impact_factor = 0.5"))
    room = hall.layout()

    class Empty:
        def cabinets(self):
            return ()

    with pytest.raises(RuleError, match="structure: An impact factor"):
        hall.check_loads(Empty(), room, routes=())


def test_the_example_shows_a_structure_to_switch_on(tmp_path):
    write_example(tmp_path)
    text = example_texts()[0]
    a = text.index("# [structure]")
    b = text.index("\n\n", a)
    on = "\n".join(line.removeprefix("# ") for line in text[a:b].splitlines())
    file = tmp_path / "hall.toml"
    file.write_text(text[:a] + on + text[b:])
    want = load(file).structure
    assert want.floor == "suspended-slab" and want.impact_factor == 1.25
    assert [w.racks for w in want.weights()] == ["GPU*", "*"]
