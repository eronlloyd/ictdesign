"""A hall's TOML file, and ``ictutils hall-plan`` that plans it (#980, #994)."""

import io
import json

import pytest

from ictdesign import serialize
from ictdesign.cli import main
from ictdesign.pathways.racking import check_racking
from ictdesign.planning.floor.hall_file import example, load, write_example
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.serialize import dumps
from ictdesign.spaces.containment import closures
from ictdesign.spaces.floor import Layout, PlacedRack

SMALL = """
format = "ictdesign.hall-layout"
schema = 1
name = "Small hall"
rules = "rules.toml"
[room]
length_mm = 30000
width_mm = WIDTH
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
[[assembly]]
name = "Cord"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 5 m"
od_mm = 3.0
[[cable]]
assembly = "Cord"
a = "NET"
b = "SPINE"
quantity = 27
[search]
rows_along = "x"
"""


@pytest.fixture
def folder(tmp_path):
    """A small hall's file with the example's rules beside it."""
    write_example(tmp_path)
    (tmp_path / "hall.toml").write_text(SMALL.replace("WIDTH", "17600"))
    return tmp_path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-plan", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


def edit(folder, old, new):
    file = folder / "hall.toml"
    text = file.read_text()
    assert old in text
    file.write_text(text.replace(old, new, 1))
    return file


def test_the_example_is_written_to_be_edited_and_never_over_another(tmp_path):
    code, out, _ = run("--example", tmp_path / "new")
    assert code == 0
    assert load(tmp_path / "new" / "hall.toml").pods == example().pods
    assert "rules.toml" in out
    code, _, err = run("--example", tmp_path / "new")
    assert code == 2
    assert "there already" in err


def test_the_command_finds_what_the_search_does(folder):
    code, out, err = run(folder / "hall.toml", "-o", folder / "out", "--json")
    assert code == 0
    data = json.loads(out)
    found = search(**load(folder / "hall.toml").request())
    assert [x["goals"] for x in data["layouts"]] == [d.goals for d in found.designs]
    assert (data["most_pods_possible"], data["search"]) == (found.at_most, found.digest)
    assert "11 of 11 starts; best so far: pods 4" in err
    saved = serialize.load(folder / "out" / "layout-1.json")
    assert isinstance(saved, Layout)
    assert saved == found.best.layout
    assert "<svg" in (folder / "out" / "layout-1.svg").read_text()


def test_the_same_question_is_only_read_again(folder):
    first = run(folder / "hall.toml", "-o", folder / "out")
    again = run(folder / "hall.toml", "-o", folder / "out")
    assert again[:2] == first[:2]
    assert again[2] == ""  # nothing was searched
    assert run(folder / "hall.toml", "--quiet")[2] == ""


def test_layouts_of_an_earlier_longer_list_are_not_left_behind(folder):
    run(folder / "hall.toml", "-o", folder / "out")
    assert (folder / "out" / "layout-2.json").exists()
    run(edit(folder, 'rows_along = "x"', 'rows_along = "x"\nkeep = 1'), "-o", folder / "out")
    assert [p.name for p in sorted((folder / "out").glob("layout-*.json"))] == ["layout-1.json"]


def test_a_target_asks_for_advice(folder):
    code, out, _ = run(folder / "hall.toml", "--target", 5)
    assert code == 1  # not under the rules as they are
    assert "- Narrowest aisle from 1829 to 1524 mm: reaches 5. Ask: owner." in out
    code, out, _ = run(folder / "hall.toml", "--target", 4, "--json")
    assert code == 0
    assert json.loads(out)["advice"]["met"] is True


def test_the_notes_say_what_to_doubt(folder):
    _, out, _ = run(folder / "hall.toml")
    assert "Note: the room is made up" in out
    assert "Note: Cord is 5 m long, and its longest run is " in out


def test_nothing_is_closed_unless_the_file_asks(folder):
    code, out, _ = run(folder / "hall.toml", "-o", folder / "out")
    assert code == 0
    assert "aisle closed" not in out
    assert "aisles closed" not in out
    assert serialize.load(folder / "out" / "layout-1.json").containment == []
    hall = load(folder / "hall.toml")
    assert hall.check_closed(hall.layout()) == []


def test_the_aisles_are_closed_when_the_file_asks(folder):
    before = json.loads(run(folder / "hall.toml", "--json")[1])
    file = edit(folder, "[search]", '[containment]\naisle = "cold"\nswing = true\n[search]')
    _, out, _ = run(file, "-o", folder / "out", "--json")
    data = json.loads(out)
    assert (data["layouts"], data["search"]) == (before["layouts"], before["search"])
    saved = serialize.load(folder / "out" / "layout-1.json")
    closed = closures(saved)
    assert closed
    assert all(c.containment.kind == "cold" and c.leaf_mm for c in closed)
    assert f"{len(closed)} cold aisle" in " ".join(data["notes"])
    assert "Contained cold aisle" in (folder / "out" / "layout-1.svg").read_text()
    # the corridor is measured against the rules' narrowest, and only the first is written out
    wrong = [p for p in load(file).check_closed(saved) if p.kind == "corridor"]
    assert wrong
    assert "keep 1830 mm" in wrong[0].message
    (note,) = [n for n in data["notes"] if n.startswith(wrong[0].message)]
    assert note == wrong[0].message + f" So for {len(wrong) - 1} more."


def test_a_roof_over_the_ceiling_is_noted(folder):
    file = edit(folder, "[search]", '[containment]\naisle = "hot"\nheight_mm = 4001\n[search]')
    said = "Hot aisle 1 is 4001 mm tall, over the 4000 mm clear height. So for 3 more."
    assert said in run(file)[1]


CRATE = """[equipment]
doors = ["{door}"]
[[equipment.load]]
name = "Crate"
length_mm = 1300
width_mm = 700
height_mm = 2200
weight_kg = 1200
side_mm = 100
[search]"""


def test_equipment_is_checked_and_drawn_when_the_file_asks(folder):
    before = json.loads(run(folder / "hall.toml", "--json")[1])
    door = load(folder / "hall.toml").room.door[0].name
    file = edit(folder, "[search]", CRATE.format(door=door))
    data = json.loads(run(file, "-o", folder / "out", "--json")[1])
    assert (data["layouts"], data["search"]) == (before["layouts"], before["search"])
    (routes,) = load(file).equipment_routes(serialize.load(folder / "out" / "layout-1.json"))
    far = routes.longest
    assert routes.cut_off == ()
    assert (f"Crate: the longest route is {far.length_m:.1f} m, from {door} to {far.rack}; "
            f"its tightest place is {far.pinch.width_mm:g} mm wide.") in data["notes"]  # fmt: skip
    assert "The floor has no rolling load: Crate puts up to 5.9 kN on one wheel." in data["notes"]
    drawn = (folder / "out" / "layout-1.svg").read_text()
    assert f"Crate: {far.length_m:.1f} m from {door}" in drawn


def test_racking_goes_up_when_the_file_asks(folder):
    table = """[containment]
aisle = "cold"
[racking]
bay_cabinets = [6]
[search]
keep = 2"""
    file = edit(folder, "[search]", table)
    out = folder / "out"
    code, said, _ = run(file, "-o", out, "--quiet", "--json")
    assert code == 0
    data = json.loads(said)
    first = data["layouts"][0]
    assert "a post every 6 cabinets" in first["start"]
    steel = first["racking"]
    assert (steel["frame"], steel["hung"]) == ("corridor", 0)
    [note] = [n for n in data["notes"] if n.startswith("racking")]
    assert f"in 1 frame on {steel['posts']} posts" in note
    built = serialize.load(out / "layout-1.json")
    assert sum(len(r.posts) for r in built.racking) == steel["posts"]
    assert not [p for _, r in check_racking(built) for p in r.problems]
    assert "Steel (kg)" in run(file, "-o", out, "--quiet")[1]


def test_a_layout_no_racking_works_for_says_so(folder, monkeypatch):
    def none(plans, place, want):
        raise RuleError("No racking works. The nearest: a beam sags.")

    monkeypatch.setattr("ictdesign.planning.floor.hall_file.best_racking", none)
    file = edit(folder, "[search]", "[racking]\nbay_cabinets = [6]\n[search]\nkeep = 1")
    code, said, _ = run(file, "--quiet", "--json")
    data = json.loads(said)
    assert code == 0 and data["layouts"][0]["racking"] is None
    assert "layout 1: No racking works. The nearest: a beam sags." in data["notes"]
    assert "none works" in run(file, "--quiet")[1]


def test_equipment_by_a_door_that_is_not_there(folder):
    code, _, err = run(edit(folder, "[search]", CRATE.format(door="Dock 9")))
    assert code == 2
    assert "Dock 9" in err


def test_a_room_that_holds_nothing_is_an_error_that_says_why(folder):
    code, _, err = run(edit(folder, "17600", "4000"))
    assert code == 2
    assert "can't hold a pod" in err


def test_a_search_in_which_every_layout_breaks_a_limit_fails(folder):
    rules = folder / "rules.toml"
    rules.write_text(rules.read_text().replace("at_most = 45", "at_most = 5"))
    code, out, _ = run(folder / "hall.toml")
    assert code == 1
    assert out.startswith("No layout found meets every limit.")
    assert "Longest walk to a door (" in out


def from_model(folder, room):
    """The hall's file with its room taken from a model."""
    text = (folder / "hall.toml").read_text()
    a, b = text.index("length_mm"), text.index("[pods]")
    (folder / "hall.toml").write_text(f"{text[:a]}{room}\n{text[b:]}")
    return folder / "hall.toml"


def test_the_room_can_come_from_one_space_of_a_building_model(folder):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import site_from_ifc

    from .ifc_building import building

    building().write(str(folder / "campus.ifc"))
    hall = load(from_model(folder, 'ifc = "campus.ifc"\nspace = "Data hall 2"'))
    assert not hall.room.assumed
    assert hall.request()["room"] == site_from_ifc(folder / "campus.ifc", space="Data hall 2")
    code, _, err = run(edit(folder, "Data hall 2", "Data hall 9"))
    assert code == 2
    assert "room.ifc: " in err
    assert "Data hall 1" in err  # what there is


def test_a_room_read_before_needs_no_model(folder):
    """The saved room plans as the model does, where there is no IfcOpenShell to read one."""
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import rooms_in, site_from_ifc

    from .ifc_building import building

    path = folder / "campus.ifc"
    building().write(str(path))
    chosen = next(r for r in rooms_in(path) if r.long_name == "Data hall 2")
    room = site_from_ifc(path, space=chosen.room_id)
    (folder / "hall-2.json").write_text(dumps(room, indent=None))
    path.unlink()
    hall = load(from_model(folder, 'saved = "hall-2.json"\nrolling_kn = 9'))
    assert not hall.room.assumed
    read = hall.layout()
    assert read.floor.structure.rolling_kn == 9
    read.floor.structure = room.floor.structure
    assert read == room
    assert read.building.room_id == chosen.room_id


def test_a_saved_room_is_an_empty_one(folder):
    hall = load(folder / "hall.toml")
    plan = load(from_model(folder, 'saved = "room.json"'))
    with pytest.raises(RuleError, match=r"room\.saved: .*room\.json can't be used"):
        plan.layout()
    (folder / "room.json").write_text("{}")
    with pytest.raises(RuleError, match=r"room\.saved: .*floor: missing"):
        plan.layout()
    planned = hall.layout()
    planned.racks.append(PlacedRack(hall.rack(), 0, 0))
    (folder / "room.json").write_text(dumps(planned))
    with pytest.raises(RuleError, match="cabinets in it, 1 of them"):
        plan.layout()


def test_the_file_a_hall_extends_says_where_its_saved_room_is(folder):
    (folder / "shared").mkdir()
    (folder / "shared/room.json").write_text(dumps(load(folder / "hall.toml").layout()))
    from_model(folder, 'saved = "room.json"').rename(folder / "shared/hall.toml")
    (folder / "rules.toml").rename(folder / "shared/rules.toml")
    (folder / "b.toml").write_text(
        'format = "ictdesign.hall-layout"\nschema = 1\nextends = "shared/hall.toml"\nname = "B"\n'
    )
    assert load(folder / "b.toml").layout().floor.outline


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("schema = 1", "schema = 2", "schema = 1"),
        ("sus = 8", 'sus = "8"', "pods.sus: expected a whole number"),
        ("sus = 8", "sus = 8\nsuz = 1", "unknown field(s) suz"),
        ('assembly = "Cord"', 'assembly = "Cable"', "no assembly is called Cable; there are: Cord"),
        ("OS2, 5 m", "OS9, 5 m", "assembly[0]: "),
        ("length_mm = 30000", 'ifc = "none.ifc"', "leave them out"),
        ("length_mm = 30000", "", "give the building model"),
        ("length_mm = 30000", 'saved = "room.json"', "or leave out saved"),
        ("[pods]", 'saved = "a.json"\nifc = "b.ifc"\n[pods]', "read from its model already"),
        ("[pods]", 'space = "Hall"\n[pods]', "choose a part of a building model"),
        ('rules = "rules.toml"', 'rules = "no.toml"', "no.toml can't be read"),
        ('rules = "rules.toml"', 'rules = "rules.toml"\ncabinet = "box"', "cabinet: "),
        ('rules = "rules.toml"', 'rules = "rules.toml"\nfolder = "/"', "not something the file"),
        ('name = "Small hall"', "name = ", "can't be read as TOML"),
        ("[search]", '[containment]\naisle = "warm"\n[search]', "containment.aisle: "),
        ("quantity = 27", "quantity = 0", "cable[0]: "),
        ("[search]", '[equipment]\ndoors = ["Way in"]\n[search]', "equipment"),
    ],
)
def test_a_mistake_is_named(folder, old, new, said):
    code, _, err = run(edit(folder, old, new))
    assert code == 2
    assert said in err


def test_a_model_that_is_not_there_is_named(folder):
    with pytest.raises(RuleError, match="there is no file"):
        load(from_model(folder, 'ifc = "none.ifc"')).layout()


def test_a_command_with_nothing_to_plan_says_so():
    assert run()[0] == 2
    assert "--example" in run()[2]
    assert run("x.toml", "--workers", 0)[0] == 2
