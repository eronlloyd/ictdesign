"""Layouts that know their building, and the check in a newer model of it (#994, rows V1 to V12)."""

import io
import json
from dataclasses import replace
from pathlib import Path

import pytest

from ictdesign import cli
from ictdesign.ifc.read import IfcReadError
from ictdesign.ifc.site import building_from_ifc, read_again, site_from_ifc
from ictdesign.pathways.services import ServiceRun
from ictdesign.planning.floor.doors import DoorUse, with_uses
from ictdesign.planning.floor.hall_file import load, write_example
from ictdesign.planning.floor.hall_results import finish
from ictdesign.planning.floor.mirror import mirror
from ictdesign.planning.floor.recheck import recheck, recheck_in, saved_layouts
from ictdesign.planning.floor.rows import Room, Spacing, row_plans
from ictdesign.planning.floor.search import search
from ictdesign.serialize import dumps, loads
from ictdesign.spaces.floor import (
    BuildingRoom,
    Floor,
    Keepout,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    Space,
    rect,
)
from ictdesign.spaces.floor_move import ALONG, PLACES, moved
from ictdesign.spaces.layout_changes import compare
from ictdesign.spaces.racks import Rack, rack_type

from .ifc_building import building
from .ifc_room import needs_ifc
from .test_planning_floor_hall_file import SMALL

SIZES = Spacing((1829, 2440), (1200, 3050), (4, 26))


def cabinet(name=""):
    return Rack(rack_type("generic-cabinet-42u-600x1070"), name=name)


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["hall-check", *map(str, args)], out=out, err=err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    path = tmp_path_factory.mktemp("private client") / "building.ifc"
    building().write(str(path))
    return path


def issue(model, folder, change):
    """The building as it is issued again, with the same ids, after ``change``."""
    import ifcopenshell

    f = ifcopenshell.open(str(model))
    change(f)
    path = folder / "building-2.ifc"
    f.write(str(path))
    return path


def named(f, name, ifc_class="IfcProduct"):
    return next(e for e in f.by_type(ifc_class) if name in (e.Name, getattr(e, "LongName", None)))


def shift(f, e, dx=0.0, dy=0.0):
    """Moves an object, in meters with y south as on a plan."""
    import ifcopenshell.api as api
    import ifcopenshell.util.placement as up

    m = up.get_local_placement(e.ObjectPlacement)
    m[0, 3] += dx
    m[1, 3] -= dy
    api.run("geometry.edit_object_placement", f, product=e, matrix=m)


def tagged(f, mark):
    import ifcopenshell.util.element as ue

    return next(d for d in f.by_type("IfcDoor")
                if ue.get_pset(d, "Identity Data", "Mark") == mark)  # fmt: skip


def copy_of(f, e, name):
    import ifcopenshell.api as api

    new = api.run("root.copy_class", f, product=e)
    new.Name, new.Representation = name, e.Representation
    api.run("spatial.assign_container", f, products=[new],
            relating_structure=named(f, "Level 1"))  # fmt: skip
    return new


def planned(path, hall="Data hall 1", name="Option A"):
    """Rows of ten and nine under trays, in the west of a hall, clear of its column and doors."""
    lay = with_uses(site_from_ifc(path, space=hall), [DoorUse("*", ("check-in",))])
    lay.name = name
    x0 = lay.floor.bounds[0]
    pod = Space("eda", "Pod 1", rect(x0 + 2000, 3500, 6000, 5000), parent=lay.spaces[0])
    lay.spaces.append(pod)
    for row, y, facing, count in ((1, 3500, "south", 10), (2, 7430, "north", 9)):
        group = RackGroup(f"row-{row}", f"Row {row}")
        lay.racks += [PlacedRack(cabinet(f"{row}-{n:02d}"), x0 + 1400 + 600 * n, y, facing, group,
                                 space=pod) for n in range(1, count + 1)]  # fmt: skip
        lay.pathways.append(Pathway(f"Row {row} tray", ((x0 + 2000, y + 500), (x0 + 7300, y + 500)),
                                    elevation_mm=2600, product="generic:runway-12"))  # fmt: skip
    return lay


# --- what a layout says of its building ---------------------------------------------------------


@needs_ifc
def test_v1_a_saved_layout_names_its_building_and_hall(model):
    import hashlib

    lay = planned(model)
    text = dumps(lay)
    again = loads(text)
    at = again.building
    assert (at.file, at.story, at.room) == ("building.ifc", "Level 1", "Data hall 1")
    assert at.room_id == lay.spaces[0].source_id.removeprefix("ifc:")
    assert len(at.story_id) == 22
    assert at.sha256 == hashlib.sha256(model.read_bytes()).hexdigest()
    assert again == lay
    assert dumps(again) == text


def test_v2_a_made_up_room_is_saved_as_before_and_older_layouts_open():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)), name="Hall")
    data = json.loads(dumps(lay))
    assert not {"building", "mirrored_from"} & set(data)
    assert loads(json.dumps(data)).building is None


@needs_ifc
def test_v3_the_folder_of_the_building_is_never_saved(model):
    assert "private client" in str(model)
    text = dumps(planned(model))
    assert "private client" not in text
    assert str(model.parent) not in text


@needs_ifc
def test_v4_each_hall_has_its_own_and_the_building_is_only_read(model):
    before = model.read_bytes()
    one, two = planned(model), planned(model, "Data hall 2")
    assert (one.building.room, two.building.room) == ("Data hall 1", "Data hall 2")
    assert one.building.room_id != two.building.room_id
    assert (one.building.file, one.building.sha256) == (two.building.file, two.building.sha256)
    again = recheck(one, model)
    assert (again.newer, again.fits, again.layout) == (False, True, one)
    assert model.read_bytes() == before


@needs_ifc
def test_a_floor_read_whole_and_cropped_names_the_room_too(model):
    floor = building_from_ifc(model)[0]
    assert (floor.building.story, floor.building.room) == ("Level 1", "")
    hall = floor.crop("101")
    assert hall.building.room_id == planned(model).building.room_id
    assert floor.building.room == ""


@pytest.fixture
def folder(model, tmp_path):
    """Three options for hall 1, in two folders, and one for hall 2, beside other files."""
    top = tmp_path / "layouts"
    (top / "later").mkdir(parents=True)
    for path, hall, name in (("a.json", "Data hall 1", "Option A"),
                             ("later/c.json", "Data hall 1", "Option C"),
                             ("b.json", "Data hall 1", "Option B"),
                             ("two.json", "Data hall 2", "Option A")):  # fmt: skip
        (top / path).write_text(dumps(planned(model, hall, name)), encoding="utf-8")
    (top / "other.json").write_text('{"format": "something"}', encoding="utf-8")
    return top


@needs_ifc
def test_v5_options_are_listed_by_building_and_hall(folder):
    from ictdesign.planning.floor.recheck import write_index

    write_index(folder, [(folder / "a.json", 1, 45.5), (folder / "b.json", 1, 38.25)])
    got = saved_layouts(folder)
    assert [(s.building.room, s.layout.name, s.pods, s.fullest_pct) for s in got] == [
        ("Data hall 1", "Option A", 1, 45.5), ("Data hall 1", "Option B", 1, 38.25),
        ("Data hall 1", "Option C", 1, None), ("Data hall 2", "Option A", 1, None)]  # fmt: skip
    # one that was changed since is not given the fill of the one it was
    changed = loads((folder / "a.json").read_text())
    changed.racks.pop()
    (folder / "a.json").write_text(dumps(changed), encoding="utf-8")
    assert saved_layouts(folder)[0].fullest_pct is None


# --- a newer model ----------------------------------------------------------------------------


@needs_ifc
def test_v6_a_renamed_hall_is_found_and_a_missing_one_lists_the_rest(model, tmp_path):
    import ifcopenshell.api as api

    lay = planned(model)

    def rename(f):
        named(f, "Data hall 1").LongName = "West hall"

    again = recheck(lay, issue(model, tmp_path, rename))
    assert again.fits
    assert again.layout.building.room == "West hall"
    assert again.layout.building.room_id == lay.building.room_id

    def remove(f):
        api.run("root.remove_product", f, product=named(f, "Data hall 1"))

    with pytest.raises(IfcReadError) as e:
        recheck(lay, issue(model, tmp_path, remove))
    assert "building-2.ifc doesn't have Data hall 1" in str(e.value)
    assert "102 Data hall 2 (on Level 1)" in str(e.value)


@needs_ifc
def test_a_file_exported_with_new_ids_is_matched_by_name(model, tmp_path):
    path = tmp_path / "exported again.ifc"
    building().write(str(path))
    lay = planned(model)
    again = recheck(lay, path)
    assert (again.newer, again.changes, again.fits) == (True, (), True)
    assert again.layout.building.room_id != lay.building.room_id
    assert [r.space.name for r in again.layout.racks] == ["Pod 1"] * 19
    assert again.layout.spaces[-1].parent is again.layout.spaces[0]


@needs_ifc
def test_v7_a_change_outside_the_hall_is_no_change_in_it(model, tmp_path):
    lay = planned(model)
    again = recheck(lay, issue(model, tmp_path, lambda f: shift(f, named(f, "Column B3"), 1.0)))
    assert (again.newer, again.changes, again.problems, again.moved_mm) == (True, (), (), (0, 0))
    assert str(again).splitlines() == [
        "The building's file is newer.",
        "Nothing in the room changed.",
        "The layout still fits.",
    ]
    assert again.layout.racks == lay.racks
    assert again.layout.building.file == "building-2.ifc"
    kept = loads(dumps(again.layout)).pathways
    assert [w.product for w in kept if w.product] == ["generic:runway-12"] * 2


@needs_ifc
def test_v8_what_changed_is_told_and_only_what_no_longer_fits(model, tmp_path):
    lay = planned(model)

    def change(f):
        new = copy_of(f, named(f, "Column B1"), "Column N1")
        shift(f, new, 2.7 - 9.8, 3.7 - 5.9)  # onto cabinet 1-02
        shift(f, tagged(f, "1-1"), 0.0, 2.5)  # from y 1.0 to 3.5, in line with row 1
        shift(f, named(f, "Column B1"), 6.0)  # where nothing stands

    again = recheck(lay, issue(model, tmp_path, change))
    assert sorted(c.message for c in again.changes) == [
        "Column B1 is moved 6 m east.",
        "Column N1 is added.",
        "Door 1-1 is moved 2.5 m south.",
    ]
    assert sorted(p.message for p in again.problems) == [
        "1-02 stands on Column N1.",
        "Door 1-1 opens onto cabinet 1-01 of Row 1.",
        "Row 1 tray runs into Column N1.",
    ]
    assert again.notes == ()
    assert not again.fits
    door = next(k for k in again.layout.floor.keepouts if k.name == "1-1")
    assert door.uses == ("check-in",)


@needs_ifc
@pytest.mark.parametrize(("east_mm", "said"), [
    (8000, []), (7999, ["1-10 is not wholly inside the walls."]),
])  # fmt: skip
def test_v9_a_wall_moved_in_to_a_rows_last_cabinet(model, tmp_path, east_mm, said):
    def change(f):
        long = east_mm / 1000
        solid = named(f, "Data hall 1").Representation.Representations[0].Items[0]
        solid.SweptArea.XDim = long
        solid.SweptArea.Position.Location.Coordinates = (long / 2, 6.0)
        for e in (named(f, "Wall between"), named(f, "Column B2"), tagged(f, "1-2")):
            shift(f, e, long - 20.0)

    again = recheck(planned(model), issue(model, tmp_path, change))
    assert "Room 101 is resized, from 240 to 96 m²." in [c.message for c in again.changes]
    assert [p.message for p in again.problems] == said


@needs_ifc
def test_v10_a_hall_that_moved_with_everything_in_it(model, tmp_path):
    lay = planned(model)
    lay.floor.keepouts.append(Keepout("Staging", rect(12_000, 9500, 2000, 1500), "reserved"))

    def change(f):
        for e in f.by_type("IfcElement") + f.by_type("IfcSpace"):
            shift(f, e, 5.0, -2.0)

    again = recheck(lay, issue(model, tmp_path, change))
    assert again.moved_mm == (5000, -2000)
    assert [c.message for c in again.changes] == [
        "All of 101 is drawn 5 m east and 2 m north of where it was. That is left out below."
    ]
    assert again.fits
    there = again.layout
    assert there.racks[0].x_mm == lay.racks[0].x_mm + 5000
    assert there.racks[0].y_mm == lay.racks[0].y_mm - 2000
    assert there.floor.bounds == (5000, -2000, 25_000, 10_000)
    staging = there.floor.keepouts[-1]
    assert (staging.name, staging.outline[0]) == ("Staging", (17_000, 7500))
    assert there.racks[0].space is there.spaces[-1]
    # brought along, it is a layout of the newer file like any other
    assert not recheck(there, tmp_path / "building-2.ifc").newer


@needs_ifc
def test_v11_a_mirrored_layout_names_its_own_hall_and_the_first(model):
    one, two = (site_from_ifc(model, space=f"Data hall {n}") for n in (1, 2))
    first = row_plans(Room.of(one), SIZES)[0]
    one.name = "Hall 1, option A"
    second = mirror(first, Room.of(two), of=one.name).place(two, cabinet())
    second = loads(dumps(second))
    assert (second.building.room, second.mirrored_from) == ("Data hall 2", "Hall 1, option A")
    assert first.place(one, cabinet()).mirrored_from == ""


@needs_ifc
def test_v12_the_command(folder, model, tmp_path):
    code, text, _ = run(folder)
    assert code == 0
    lines = text.splitlines()
    assert lines[0].split("  ")[0] == "Building"
    files = ["a.json", "b.json", "later/c.json", "two.json"]
    assert [line.split()[-1] for line in lines[2:]] == files
    code, text, _ = run(folder, "--building", model, "--json")
    assert code == 0 and json.loads(text)["fits"]
    newer = issue(model, tmp_path, lambda f: shift(f, named(f, "Column B1"), -7.1, -2.2))
    code, text, _ = run(folder, "--building", newer, "-o", tmp_path / "out")
    assert code == 1
    assert text.count("1-02 stands on Column B1.") == 3
    assert text.count("Nothing in the room changed.") == 1
    assert loads((tmp_path / "out" / "later" / "c.json").read_text()).building.file == newer.name


@needs_ifc
def test_the_command_says_what_is_wrong(folder, model, tmp_path):
    (tmp_path / "empty").mkdir()
    for args, said in (
        ((tmp_path / "none",), "no folder"),
        ((tmp_path / "empty",), "no layouts"),
        ((folder, "-o", tmp_path / "x"), "--building"),
        ((folder, "--building", tmp_path / "none.ifc"), "no such file"),
        ((folder, "--building", model, "-o", folder / "new"), "another folder"),
    ):
        code, _, err = run(*args)
        assert code == 2 and said in err
    made = Layout(Floor("Hall", rect(0, 0, 9000, 6000)), name="Mine")
    (folder / "made.json").write_text(dumps(made), encoding="utf-8")
    code, text, _ = run(folder, "--building", model)
    assert code == 0 and "made up" in text and "nothing to check" in text


# --- the parts ----------------------------------------------------------------------------------


def test_every_place_a_layout_can_hold_is_moved():
    """A place that a new class adds has to be in the lists ``moved`` goes by."""
    names = {*PLACES, *(name for name, _ in ALONG)}
    no_place = {("Interface", "at"), ("Module", "size_mm"), ("Pathway", "upper"),
                ("Racking", "plate_mm")}  # fmt: skip
    schema = Layout._json_schema()
    found = set()
    for cls, d in schema["$defs"].items():
        for field, what in d.get("properties", {}).items():
            place = json.dumps(what).count('"prefixItems"') and '"number"' in json.dumps(what)
            if (place or field in ("x_mm", "y_mm")) and (cls, field) not in no_place:
                found.add((cls, field))
    assert {field for _, field in found} <= names
    assert ("Pathway", "points") in found and ("Joist", "start") in found


def test_a_layout_moved_there_and_back_is_the_same(tmp_path):
    write_example(tmp_path)
    more = '[containment]\naisle = "cold"\n[racking]\nbay_cabinets = [6]\n[search]'
    racked = SMALL.replace("WIDTH", "17600").replace("[search]", more)
    (tmp_path / "hall.toml").write_text(racked)
    hall = load(tmp_path / "hall.toml")
    lay = finish(hall, search(**hall.request()).designs[:1])[0].layout
    assert lay.racking
    there = moved(lay, (1200, -300))
    assert there.racking[0].posts[0] == (lay.racking[0].posts[0][0] + 1200,
                                         lay.racking[0].posts[0][1] - 300)  # fmt: skip
    assert there.racks[0].rack is lay.racks[0].rack
    assert there.racks[0].space is not lay.racks[0].space
    assert not [c for c in compare(lay, there) if c.part in ("rack", "pathway")]
    assert dumps(moved(there, (-1200, 300))) == dumps(lay)


def drawn(*things, wide=9000):
    hall = Space("computer-room", "Hall", rect(0, 0, wide, 9000), source_id="ifc:hall")
    return Layout(Floor("Hall", rect(0, 0, wide, 9000), list(things), ceiling_mm=4000), [hall])


def column(name, x, y):
    return Keepout(name, rect(x, y, 400, 400), "column", source_id=f"ifc:{name}")


def test_what_was_wrong_before_is_not_blamed_on_the_new_model():
    before = drawn(column("C1", 2100, 2000), column("C2", 8000, 8000))
    before.place(cabinet("A"), 2000, 1800)
    before.place(cabinet("B"), 5000, 1800)
    again = recheck_in(before, drawn(column("C1", 2100, 2000), column("C2", 5100, 2000)))
    assert [p.message for p in again.problems] == ["B stands on column C2."]


def test_a_column_in_an_aisle_is_a_note_with_the_way_left():
    lay = drawn(column("C1", 8000, 8000))
    for row, y, facing in ((1, 1000, "south"), (2, 4270, "north")):
        group = RackGroup(f"row-{row}", f"Row {row}")
        for n in range(4):
            lay.place(cabinet(f"{row}-{n}"), 2000 + 600 * n, y, facing=facing, group=group)
    again = recheck_in(lay, drawn(column("C1", 3000, 2170)))
    assert again.fits
    # an aisle of 2,200 mm from y 2,070, with the column from 100 to 500 mm into it
    assert again.notes == ("Column C1 stands in the aisle between Row 1 and Row 2 and leaves "
                           "1,700 mm beside it. Check that against the hall's rules.",)  # fmt: skip


def test_a_tray_under_the_floor_is_checked_too():
    lay = drawn(column("C1", 8000, 8000))
    run = ((1000, 3000), (6000, 3000))
    lay.pathways.append(Pathway("Row 1 tray", run, kind="underfloor", elevation_mm=-300,
                                width_mm=300, depth_mm=100))  # fmt: skip
    by_it = drawn(column("C1", 8000, 8000), column("C2", 3000, 3150))
    assert recheck_in(lay, by_it).fits
    in_it = drawn(column("C1", 8000, 8000), column("C2", 3000, 3149))
    assert [p.message for p in recheck_in(lay, in_it).problems] == [
        "Row 1 tray runs into column C2 under the floor."
    ]
    pipe = ServiceRun("Row 1 pipe", "coolant-supply", run, -300, 100, 100, 10.0, "dn100")
    piped = recheck_in(replace(lay, pathways=[], service_runs=[pipe]), drawn(
        column("C1", 8000, 8000), column("C2", 3000, 3049)))  # fmt: skip
    assert [p.message for p in piped.problems] == [
        "Row 1 pipe runs into column C2 under the floor."
    ]
    narrower = recheck_in(lay, drawn(column("C1", 4000, 8000), wide=5500))
    assert [p.message for p in narrower.problems] == ["Row 1 tray is not wholly inside the walls."]


def test_a_column_the_model_names_a_column_is_named_once():
    before = drawn()
    before.place(cabinet("A"), 2000, 1800)
    again = recheck_in(before, drawn(column("Column D4", 2100, 2000)))
    assert [p.message for p in again.problems] == ["A stands on Column D4."]


def test_a_search_is_the_same_whichever_file_its_room_came_from(tmp_path):
    write_example(tmp_path)
    (tmp_path / "hall.toml").write_text(SMALL.replace("WIDTH", "17600"))
    asked = load(tmp_path / "hall.toml").request()
    first = search(**asked)
    named = replace(asked["room"], building=BuildingRoom("a.ifc", "0" * 64, "", "", "Hall", ""))
    assert search(**(asked | {"room": named})).digest == first.digest


def test_what_was_planned_on_the_floor_is_checked_too():
    lay = drawn(column("C1", 8000, 8000))
    lay.floor.keepouts.append(Keepout("Lift parking", rect(1000, 6000, 2000, 1500), "reserved"))
    again = recheck_in(lay, drawn(column("C1", 1500, 6500)))
    assert [p.message for p in again.problems] == ["Lift parking is in the way of column C1."]


def test_a_lower_ceiling_is_checked():
    lay = drawn()
    lay.place(cabinet("A"), 2000, 1800)
    low = drawn()
    low.floor.ceiling_mm = 1900
    low.spaces[0].ceiling_mm = 1900
    assert "over the ceiling at 1,900 mm" in recheck_in(lay, low).problems[0].message


@needs_ifc
def test_a_layout_with_no_building_says_so(model):
    with pytest.raises(IfcReadError, match="wasn't planned in a building model"):
        read_again(model, drawn_here())


def drawn_here():
    return Layout(Floor("Hall", rect(0, 0, 9000, 6000)), name="Mine")


@needs_ifc
def test_a_layout_saved_before_it_named_its_building_can_still_be_checked(model):
    lay = replace(planned(model), building=None)
    again = recheck(lay, model)
    assert again.newer and again.fits and again.layout.building.file == Path(model).name
