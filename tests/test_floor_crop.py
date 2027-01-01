"""One room out of a building's floor, as a layout of its own (#994)."""

from __future__ import annotations

import hashlib

import pytest

from ictdesign.draw import Polygon
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    LayoutError,
    Pathway,
    RackGroup,
    Space,
    floor_plan,
    rect,
)
from ictdesign.spaces.racks import Rack, rack_type

from .ifc_room import needs_ifc

CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"))
L_ROOM = ((0, 0), (9000, 0), (9000, 4000), (5000, 4000), (5000, 8000), (0, 8000))


def building(*keepouts, **kw) -> Layout:
    """Two rooms, 9 by 6 m, 200 mm apart."""
    rooms = [Space("computer-room", "Hall 1", rect(0, 0, 9000, 6000), source_id="a"),
             Space("computer-room", "Hall 2", rect(9200, 0, 9000, 6000), source_id="b"),
             ]  # fmt: skip
    floor = Floor("Level 1", rect(-200, -200, 18600, 6400), list(keepouts), ceiling_mm=4000)
    return Layout(floor, rooms, name="Building", **kw)


def names(lay: Layout) -> list[str]:
    return [k.name for k in lay.floor.keepouts]


# --- what a crop keeps ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "box", "kept"),
    [
        ("column", (8999, 100, 400, 400), True),  # 1 mm inside
        ("column", (9000, 100, 400, 400), False),  # in the wall, up against the room
        ("column", (4000, -300, 400, 299), False),
        ("wall", (9000, 0, 200, 6000), True),  # touching
        ("wall", (9049, 0, 100, 6000), True),
        ("wall", (9050, 0, 100, 6000), False),  # more than 50 mm away
        ("door", (9000, 100, 200, 900), True),
        ("door", (9300, 100, 50, 900), True),  # at the far face of a 300 mm wall
        ("door", (9301, 100, 50, 900), False),
        ("door", (9050, -450, 100, 899), False),  # less than half of it beside this room
        ("door", (9050, -450, 100, 900), True),
        ("door", (8950, -1000, 100, 900), False),  # in the wall between two rooms to the north
        ("door", (8000, 100, 900, 900), True),  # its swing is in the room
    ],
)  # fmt: skip
def test_what_touches_the_room_is_kept_to_the_millimeter(kind, box, kept):
    hall = building(Keepout("K", rect(*box), kind)).crop("Hall 1")
    assert names(hall) == (["K"] if kept else [])


def test_a_door_and_a_column_in_the_shared_wall_belong_to_both_rooms():
    b = building(Keepout("D", rect(9000, 1000, 200, 900), "door"),
                 Keepout("C", rect(8900, 3000, 400, 400), "column"),
                 Keepout("W", rect(9000, 0, 200, 6000), "wall"))  # fmt: skip
    assert names(b.crop("Hall 1")) == names(b.crop("Hall 2")) == ["D", "C", "W"]


def test_a_room_keeps_its_own_shape():
    lay = Layout(Floor("Level", rect(0, 0, 9000, 8000), [
        Keepout("In the notch", rect(6000, 5000, 400, 400), "column"),
        Keepout("In the room", rect(2000, 5000, 400, 400), "column"),
        Keepout("Notch door", rect(5000, 5000, 100, 900), "door"),
    ]), [Space("computer-room", "L", L_ROOM)])  # fmt: skip
    hall = lay.crop("L")
    assert hall.floor.outline == L_ROOM and hall.floor.area_m2 == 56.0
    assert names(hall) == ["In the room", "Notch door"]


def test_racks_pathways_and_spaces_inside_come_along():
    b = building()
    mda = Space("mda", "MDA", rect(500, 500, 3000, 3000), parent=b.spaces[0])
    hda = Space("hda", "HDA", rect(10000, 500, 3000, 3000), parent=b.spaces[1], served_by=mda)
    b.spaces += [mda, hda]
    b.row([CABINET] * 2, (1000, 1000), group=RackGroup("a", "Row A"), space=mda)
    b.row([CABINET] * 3, (10000, 1000), group=RackGroup("b", "Row B"), space=hda)
    b.pathways = [Pathway("Both", ((500, 5000), (17000, 5000))),
                  Pathway("West", ((500, 4000), (8000, 4000)))]  # fmt: skip
    one, two = b.crop("Hall 1"), b.crop("Hall 2")
    assert [s.name for s in one.spaces] == ["Hall 1", "MDA"]
    assert (len(one.racks), len(two.racks)) == (2, 3)
    assert one.spaces[1].parent is one.spaces[0] and one.racks[0].space is one.spaces[1]
    assert two.spaces[1].served_by is mda  # it still says where its cabling comes from
    assert [w.name for w in one.pathways] == ["Both", "West"]
    assert [w.name for w in two.pathways] == ["Both"]
    assert two.racks[0].x_mm == 10000  # where it stands in the building


def test_several_layouts_of_one_building_do_not_touch_each_other_or_it():
    b = building(Keepout("C", rect(3000, 3000, 400, 400), "column"))
    a, again = b.crop("Hall 1", name="Option A"), b.crop("Hall 1", name="Option B")
    other = b.crop("b")
    a.row([CABINET] * 4, (1000, 1000))
    a.floor.keepouts.clear()
    a.spaces[0].name = "Renamed"
    assert (a.name, again.name, other.name) == ("Option A", "Option B", "Hall 2")
    assert not again.racks and not other.racks and not b.racks
    assert names(again) == names(b) == ["C"]
    assert b.spaces[0].name == again.spaces[0].name == "Hall 1"


def test_the_ceiling_and_the_floors_own_facts_come_along():
    b = building()
    b.spaces[0].ceiling_mm, b.floor.elevation_mm, b.floor.code = 3200, 4500, "1DC"
    f = b.crop(b.spaces[0]).floor
    assert (f.name, f.ceiling_mm, f.elevation_mm, f.code) == ("Hall 1", 3200, 4500, "1DC")
    assert b.crop("Hall 2").floor.ceiling_mm == 4000


def test_an_outline_does_where_there_are_no_spaces():
    b = building(Keepout("C", rect(3000, 3000, 400, 400), "column"))
    b.spaces.clear()
    hall = b.crop(rect(0, 0, 9000, 6000), name="Hall 1")
    assert (hall.name, hall.floor.name, hall.floor.area_m2, names(hall)) == (
        "Hall 1", "Hall 1", 54.0, ["C"])  # fmt: skip
    with pytest.raises(LayoutError, match="pass the room's outline"):
        b.crop("Hall 1")
    with pytest.raises(LayoutError, match="three points"):
        b.crop(((0, 0), (1, 1)))


def test_an_unknown_or_repeated_name_says_what_there_is():
    b = building()
    with pytest.raises(LayoutError, match=r"“Hall 9”. The layout has Hall 1, Hall 2"):
        b.crop("Hall 9")
    b.spaces[1].name = "Hall 1"
    with pytest.raises(LayoutError, match=r"2 spaces are named “Hall 1”.*: a, b"):
        b.crop("Hall 1")
    assert b.crop("b").floor.bounds[0] == 9200


def test_what_a_crop_cannot_divide_is_named_not_dropped():
    from ictdesign.spaces.hall import Containment

    b = building(containment=[Containment("A", rect(0, 0, 1000, 1000))])
    with pytest.raises(LayoutError, match="also holds containment"):
        b.crop("Hall 1")


# --- out of an IFC file --------------------------------------------------------------------


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    pytest.importorskip("ifcopenshell")
    from .ifc_building import building as model

    p = tmp_path_factory.mktemp("ifc") / "campus.ifc"
    model().write(str(p))
    return p


def read(path, **kw) -> Layout:
    from ictdesign.ifc.site import site_from_ifc

    return site_from_ifc(path, **kw)


@needs_ifc
def test_the_building_is_valid_ifc():
    import ifcopenshell.validate

    from .ifc_building import building as model

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model(), log, express_rules=True)
    assert log.statements == []


@needs_ifc
@pytest.mark.parametrize(
    ("space", "bounds", "level", "doors", "columns"),
    [
        ("Data hall 1", (0, 0, 20000, 12000), 0, ["1-1", "1-2"], ["Column B2", "Column B1"]),
        ("102", (20300, 0, 40300, 12000), 0, ["2-1", "1-2"], ["Column B2", "Column B3"]),
        ("Data hall 3", (0, 0, 20000, 12000), 5000, ["3-1"], ["Column B1"]),
    ],
)  # fmt: skip
def test_each_hall_comes_out_with_its_own_columns_and_doors(
    path, space, bounds, level, doors, columns
):
    hall = read(path, space=space)
    assert (hall.floor.bounds, hall.floor.elevation_mm) == (bounds, level)
    assert [k.name for k in hall.floor.keepouts if k.kind == "door"] == doors
    assert [k.name for k in hall.floor.keepouts if k.kind == "column"] == columns
    assert len(hall.spaces) == 1 and hall.spaces[0].source_id.startswith("ifc:")
    room = {k.name for k in hall.floor.keepouts if k.kind in ("wall", "duct")}
    assert "Store wall" not in room and ("Main duct" in room) == (level == 0)


@needs_ifc
def test_a_name_used_twice_or_not_at_all_lists_the_choices(path):
    from ictdesign.ifc.read import IfcReadError

    with pytest.raises(IfcReadError, match=r"2 spaces .*GlobalId. 103 Storage") as e:
        read(path, space="Storage")
    key = str(e.value).rstrip(".").rsplit(" ", 1)[1]
    assert read(path, space=key).floor.bounds == (20300, -6300, 40300, -300)
    with pytest.raises(IfcReadError, match=r"101 Data hall 1 \(on Level 1\); .*201 Data hall 3"):
        read(path, space="Data hall 9")
    with pytest.raises(IfcReadError, match=r"on story “Level 2”. The model has 201 Data hall 3"):
        read(path, space="Data hall 1", story="Level 2")
    assert read(path, space="Data hall 3", story="Level 2").name == "Data hall 3"


@needs_ifc
def test_a_building_with_no_spaces_is_cropped_to_an_outline(tmp_path):
    from ictdesign.ifc.read import IfcReadError

    from .ifc_building import building as model

    p = tmp_path / "bare.ifc"
    model(spaces=False).write(str(p))
    with pytest.raises(IfcReadError, match=r"no spaces there.*Layout.crop"):
        read(p, space="Data hall 1")
    hall = read(p).crop(rect(0, 0, 20000, 12000), name="Data hall 1")
    assert [k.name for k in hall.floor.keepouts if k.kind == "door"] == ["1-1", "1-2"]


@needs_ifc
def test_each_hall_is_laid_out_on_its_own_and_exports_in_the_buildings_coordinates(path):
    from ictdesign.ifc.read import from_ifc, to_layout
    from ictdesign.ifc.write import to_ifc
    from ictdesign.planning.floor.rows import Room, Spacing, row_plans

    before = hashlib.sha256(path.read_bytes()).hexdigest()
    sizes = Spacing((1200, 2400), (1200, 3000), (5, 26), beside_column_mm=900, wall_mm=900)
    done = []
    for name in ("Data hall 1", "Data hall 2"):
        hall = read(path, space=name)
        best = row_plans(Room.of(hall), sizes)[0]
        placed = best.place(hall, CABINET)
        wrong = {p.kind for p in placed.check()} & {"floor", "keepout", "overlap", "space"}
        assert placed.racks and not wrong
        done.append(placed)
    west, east = done
    assert max(p.box_mm[2] for p in west.racks) <= 20000
    assert min(p.box_mm[0] for p in east.racks) >= 20300
    back, _ = to_layout(from_ifc(to_ifc(east)))
    assert {(p.x_mm, p.y_mm) for p in back.racks} == {(p.x_mm, p.y_mm) for p in east.racks}
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before  # only read


@needs_ifc
def test_a_cropped_hall_draws_with_its_doors_tagged(path):
    from ictdesign.draw import Text

    said = {p.text for p, *_ in floor_plan(read(path, space="Data hall 2")).walk()
            if isinstance(p, Text)}  # fmt: skip
    assert {"2-1", "1-2"} <= said and "1-1" not in said


def test_the_rooms_of_a_building_are_listed_to_choose_from(tmp_path):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import rooms_in, site_from_ifc

    from .ifc_building import building

    path = tmp_path / "campus.ifc"
    building().write(str(path))
    found = rooms_in(path)
    assert [(r.story, r.label) for r in found][:4] == [
        ("Level 1", "101 Data hall 1"),
        ("Level 1", "102 Data hall 2"),
        ("Level 1", "103 Storage"),
        ("Level 1", "104 Storage"),
    ]
    assert found[-1].story == "Level 2"
    assert found[2].room_id != found[3].room_id
    read = site_from_ifc(path, space=found[3].room_id).building
    assert (read.room_id, read.story_id) == (found[3].room_id, found[3].story_id)


def test_a_model_with_no_rooms_lists_none(tmp_path):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import rooms_in

    from .ifc_building import building

    building(spaces=False).write(str(tmp_path / "empty.ifc"))
    assert rooms_in(tmp_path / "empty.ifc") == []


def test_a_plan_of_one_room_stops_by_its_walls(tmp_path):
    """The north wall and the duct run the whole building: the plan shows a meter of them."""
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import site_from_ifc

    from .ifc_building import building

    path = tmp_path / "campus.ifc"
    building().write(str(path))
    hall = site_from_ifc(path, space="Data hall 1")
    kept = ("keepout", "keepout-overhead")
    assert max(x for k in hall.floor.keepouts for x, _ in k.outline) > 40_000
    drawn = floor_plan(hall, clearances=False)
    walls = [p for p, *_ in drawn.walk() if isinstance(p, Polygon) and p.style in kept]
    assert 20_000 < max(x for p in walls for x, _ in p.points) <= 21_000
