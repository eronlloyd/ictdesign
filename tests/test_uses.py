"""What rooms are for and whose they are (#1020): guessing a use from a name, adding up areas,
coloring a floor by them, and reading both from a whole building's IFC file."""

import importlib.util
import json
from pathlib import Path

import pytest

from ictdesign.draw import svg_file
from ictdesign.spaces.floor import SPACE_KINDS, Floor, Layout, Space, floor_plan, rect
from ictdesign.spaces.uses import (
    UseError,
    areas,
    groups,
    guess,
    schedule,
    schedule_csv,
    schedule_table,  # fmt: skip
    unknown,
    use,
    use_of,
    uses,
)

from .ifc_building import building as halls
from .ifc_room import needs_ifc

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "docs" / "blog" / "files" / "mixed-use-building.ifc"


@pytest.fixture
def ground() -> Layout:
    """A shop of 120 m² with a stock room of 20 m² inside it, a lobby of 60 and a TR of 20."""
    shop = Space("work-area", "Shop 1", rect(0, 0, 12000, 10000), use="retail", tenant="Bakery")
    return Layout(Floor("Level 1", rect(0, 0, 20000, 10000), level=1), [
        shop,
        Space("other", "Stock", rect(0, 0, 4000, 5000), parent=shop, use="storage",
              tenant="Bakery"),
        Space("other", "Lobby", rect(12000, 0, 6000, 10000), use="lobby"),
        Space("telecommunications-room", "TR-1", rect(18000, 0, 2000, 10000)),
    ])  # fmt: skip


@pytest.mark.parametrize(("name", "slug"), [
    # each of these was read as a telecom, computer or entrance room by its first letters
    ("Training Room", "meeting"), ("Trash", "back-of-house"), ("Servery", "restaurant"),
    ("Entrance", "lobby"),
    ("TR-2", "telecom-room"), ("Telecommunications 4A", "telecom-room"),
    ("Telecom Storage", "telecom-room"), ("Elevator Lobby", "lobby"),
    ("Retail Storage", "storage"), ("OPEN OFFICE 2", "open-office"), ("Living/Kitchen",
                                                                    "dwelling-room"),
])  # fmt: skip
def test_a_name_says_what_a_room_is_for(name, slug):
    assert guess(name).slug == slug


@pytest.mark.parametrize("name", ["", "118", "Room 118", "Tract", "Shopfloor"])
def test_a_name_that_says_nothing_gives_no_use(name):
    assert guess(name) is None


def test_every_use_names_a_group_and_a_kind_that_exist():
    for u in uses().values():
        assert u.group in groups(), u.slug
        assert {u.kind, *u.kinds} <= set(SPACE_KINDS), u.slug


def test_a_kind_means_a_use_and_a_room_can_say_its_own():
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000))
    assert use_of(tr).slug == "telecom-room"
    tr.use = "storage"
    assert use_of(tr).slug == "storage"
    with pytest.raises(UseError, match="Unknown room use “shoe shop”"):
        use("shoe shop")


@pytest.mark.parametrize(("by", "expected"), [
    ("use", [("Telecom room", 1, 20.0), ("Lobby or reception", 1, 60.0), ("Storage", 1, 20.0)]),
    ("group", [("Telecom and IT", 1, 20.0), ("Shared", 1, 60.0), ("Support", 1, 20.0)]),
    ("tenant", [("Bakery", 1, 20.0), ("No tenant", 2, 80.0)]),
])  # fmt: skip
def test_areas_count_a_room_inside_another_once(ground, by, expected):
    assert [(a.name, a.rooms, a.area_m2) for a in areas(ground, by=by)] == expected


def test_areas_refuse_an_unknown_way_of_adding_up(ground):
    with pytest.raises(UseError, match="not “floor”"):
        areas(ground, by="floor")


def test_the_schedule_ends_with_the_buildings_total(ground):
    assert schedule([ground, ground])[-1] == ("Total", "", "6", "200")
    assert schedule_csv(ground, by="tenant").splitlines() == [
        "Floor,Tenant,Rooms,Area (m²)", "Level 1,Bakery,1,20", "Level 1,No tenant,2,80",
        "Total,,3,100"]  # fmt: skip
    assert len(schedule_table(ground).rows) == 4


def test_unknown_lists_the_rooms_to_ask_about(ground):
    ground.spaces.append(Space("other", "118", rect(0, 0, 1000, 1000)))
    assert unknown(ground) == [("Level 1", "118")]


def test_a_floor_is_drawn_by_use_or_tenant_with_a_legend(ground):
    by_use, by_tenant = (
        svg_file(floor_plan(ground, spaces_by=by)).decode() for by in ("use", "tenant")
    )
    assert "Retail and food" in by_use and "Lobby or reception" in by_use
    assert "Bakery" in by_tenant and "No tenant" in by_tenant
    assert svg_file(floor_plan(ground)) == svg_file(floor_plan(ground, spaces_by="kind"))
    with pytest.raises(ValueError, match="by kind, use or tenant"):
        floor_plan(ground, spaces_by="color")


def test_netbox_keeps_a_rooms_use_and_tenant(ground):
    from ictdesign.spaces.netbox import from_netbox, to_netbox

    back = from_netbox(json.loads(json.dumps(to_netbox(ground, "Site A"))), ground.floor)
    assert [(s.name, s.use, s.tenant) for s in back.spaces] == [
        (s.name, s.use, s.tenant) for s in ground.spaces]  # fmt: skip


@pytest.fixture(scope="module")
def market() -> list[Layout]:
    from ictdesign.ifc import building_from_ifc

    return building_from_ifc(SAMPLE)


@needs_ifc
def test_the_sample_building_is_what_its_script_writes():
    path = ROOT / "examples" / "floor" / "mixed_use_building.py"
    spec = importlib.util.spec_from_file_location("mixed_use_building", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.building().to_string() == SAMPLE.read_text(encoding="utf-8")


@needs_ifc
def test_every_floor_with_rooms_is_read_from_the_lowest_up(market):
    assert [(lay.floor.level, lay.floor.name, len(lay.spaces)) for lay in market] == [
        (0, "Basement", 12), (1, "Level 1", 15), (2, "Level 2", 20), (3, "Level 3", 34),
        (4, "Level 4", 34)]  # fmt: skip
    assert unknown(market) == []


@pytest.mark.parametrize(("names", "levels"), [
    (["Basement", "Ground", "Level 1"], [0, 1, 2]), (["Level 3"], [3]),
    (["Level 02", "Mezzanine", "Roof deck"], [2, 3, 4]), (["Lower", "Upper"], [1, 2]),
])  # fmt: skip
def test_floors_are_numbered_from_the_ground_even_when_it_is_missing(names, levels):
    from ictdesign.ifc.site import _numbered

    floors = [Layout(Floor(n, rect(0, 0, 9000, 9000), elevation_mm=4000 * i))
              for i, n in enumerate(names)]  # fmt: skip
    _numbered(floors)
    assert [f.floor.level for f in floors] == levels


@needs_ifc
def test_zones_are_tenants_and_long_names_are_uses(market):
    rooms = {s.name: s for lay in market for s in lay.spaces}
    assert (rooms["102"].use, rooms["102"].tenant) == ("retail", "Fern & Finch")
    assert (rooms["301A"].kind, rooms["301A"].tenant) == ("other", "Apartment 301")
    # a telecom room's kind already says its use
    assert (rooms["1T1"].kind, rooms["1T1"].use) == ("telecommunications-room", "")
    assert rooms["100"].tenant == ""


@needs_ifc
def test_a_use_or_kind_given_wins_over_the_name():
    from ictdesign.ifc import building_from_ifc

    floors = building_from_ifc(SAMPLE, uses={"105": "restaurant"},
                               kinds={"107": "entrance-room"})  # fmt: skip
    rooms = {s.name: s for s in floors[1].spaces}
    assert (rooms["105"].use, rooms["105"].kind) == ("restaurant", "work-area")
    assert (rooms["107"].use, rooms["107"].kind) == ("", "entrance-room")


@needs_ifc
def test_only_a_tenants_zone_names_a_tenant():
    import ifcopenshell.api as api

    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    f = halls()
    one, two, store, other = (s for s in f.by_type("IfcSpace") if s.Name in
                              ("101", "102", "103", "104"))  # fmt: skip
    for name, members in (("HVAC Zone 1", [one, two]), ("Acme", [one, store]),
                          ("Zenith", [store]), ("Zone 7", [other])):  # fmt: skip
        zone = api.run("root.create_entity", f, ifc_class="IfcZone", name=name)
        api.run("group.assign_group", f, products=members, group=zone)
    lay = site_layout(from_ifc(f, story="Level 1"))
    # 103 is in two tenants' zones, so neither is taken
    assert {s.name: s.tenant for s in lay.spaces} == {"101": "Acme", "102": "", "103": "",
                                                      "104": ""}  # fmt: skip


@needs_ifc
def test_a_building_with_no_rooms_says_so(tmp_path):
    from ictdesign.ifc import building_from_ifc
    from ictdesign.ifc.read import IfcReadError

    f = halls(spaces=False)
    for s in f.by_type("IfcSpace"):
        f.remove(s)
    f.write(str(tmp_path / "bare.ifc"))
    with pytest.raises(IfcReadError, match="No story in the file has rooms"):
        building_from_ifc(tmp_path / "bare.ifc")


@needs_ifc
def test_a_layout_written_to_ifc_keeps_use_and_tenant(ground, tmp_path):
    from ictdesign.ifc import write_ifc
    from ictdesign.ifc.read import layout_from_ifc

    write_ifc(ground, tmp_path / "ground.ifc")
    back, _ = layout_from_ifc(tmp_path / "ground.ifc")
    assert [(s.name, s.use, s.tenant) for s in back.spaces] == [
        (s.name, s.use, s.tenant) for s in ground.spaces]  # fmt: skip


@needs_ifc
def test_a_floor_comes_with_its_model_to_read_furniture_and_ratings_from(tmp_path):
    from examples.floor.sample_floors import office_suite
    from ictdesign.cabling.work_areas import plan, propose, work_areas
    from ictdesign.ifc import floors_from_ifc
    from ictdesign.ifc.fire import fire_ratings
    from ictdesign.ifc.furniture import furniture

    ((lay, model),) = floors_from_ifc(office_suite(tmp_path), racks=True)
    pieces = furniture(model)
    areas = work_areas(lay, pieces)
    assert (lay.floor.level, len(areas), len(lay.racks)) == (3, 12, 2)
    assert len(fire_ratings(model).barriers) == 5
    lay.outlets += propose(lay, areas)
    drawn = svg_file(plan(lay, areas, pieces, spaces_by="use")).decode()
    assert "Conference table" in drawn
    assert "Meeting room" in drawn


def test_a_rooms_label_stays_clear_of_what_is_in_it():
    from ictdesign.draw import Text
    from ictdesign.draw.parts import leaf_shapes
    from ictdesign.geometry.plan import bounding_box, boxes_overlap

    room = Space("work-area", "201", rect(0, 0, 5000, 4000), use="office", tenant="Acme")
    lay = Layout(Floor("Level 2", rect(0, 0, 5000, 4000)), [room])
    desk = bounding_box(rect(1000, 1000, 3000, 1600))

    def names(**options):
        return [i for i, _ in leaf_shapes(floor_plan(lay, spaces_by="use", **options).items)
                if isinstance(i, Text) and i.text in ("201", "Office")]  # fmt: skip

    def over(labels) -> bool:
        return any(boxes_overlap((t.x - 1, t.y - 1, t.x + 1, t.y + 1), desk) for t in labels)

    assert over(names())
    clear = names(avoid=[desk])
    assert len(clear) == 2 and not over(clear)
