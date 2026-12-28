"""A layout in a file of its own beside the architect's model (``ifc.beside``, #945, #980)."""

import csv
import doctest
import io
import json
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign import cli
from ictdesign.ifc import beside
from ictdesign.ifc.beside import (
    beside_id,
    change_counts,
    host_of,
    part_changes,
    scope_of,
    to_ifc_beside,
    write_ifc_beside,
)
from ictdesign.ifc.guid import global_id
from ictdesign.ifc.model import IfcModelError
from ictdesign.ifc.read import IfcReadError, from_ifc
from ictdesign.ifc.site import site_from_ifc
from ictdesign.planning.floor.doors import DoorUse, with_uses
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import Pathway, PlacedRack, Space, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

from .ifc_building import building
from .ifc_room import needs_ifc

pytestmark = needs_ifc
DAY = "2026-12-27"
SHARED = ["IfcBuilding", "IfcBuildingStorey", "IfcSite"]


@pytest.fixture(scope="module", params=["IFC4", "IFC4X3_ADD2"])
def model(request, tmp_path_factory):
    """The architect's two halls, on disk."""
    path = tmp_path_factory.mktemp(request.param) / "building.ifc"
    building(request.param).write(str(path))
    return path


def cabinet(name, *devices):
    return Rack(rack_type("generic-cabinet-42u-600x1070"), list(devices), name=name)


def planned(path, hall="Data hall 1", x=1000, *, racks=4, by=0):
    """A pod of a few cabinets under a tray, with the same names in every hall."""
    lay = with_uses(site_from_ifc(path, space=hall), [DoorUse("*", ("check-in",))])
    pod = Space("eda", "Pod 1", rect(x, 2000, 6000, 3000), parent=lay.spaces[0])
    lay.spaces.append(pod)
    lay.racks += [PlacedRack(cabinet(f"1-GPU1-{n:02d}"), x + 600 * n + by, 2500, space=pod)
                  for n in range(1, racks + 1)]  # fmt: skip
    lay.pathways.append(Pathway("Row 1 tray", ((x, 3000), (x + 6000, 3000)),
                                elevation_mm=2600, product="generic:runway-12"))  # fmt: skip
    return lay


def ids(f):
    return [e.GlobalId for e in f.by_type("IfcRoot")]


def place(f, name):
    import ifcopenshell.util.placement as up
    import ifcopenshell.util.unit as uu

    obj = next(e for e in f.by_type("IfcProduct") if e.Name == name)
    m = up.get_local_placement(obj.ObjectPlacement)
    m[:3, 3] *= uu.calculate_unit_scale(f)
    return m


def test_doctest():
    assert doctest.testmod(beside).failed == 0


def test_the_file_is_valid_and_has_nothing_of_the_buildings(model):
    import ifcopenshell
    import ifcopenshell.validate

    before = model.read_bytes()
    out = model.parent / "hall-1.ifc"
    write_ifc_beside(planned(model), out, model, issued=DAY)
    assert model.read_bytes() == before
    f, theirs = ifcopenshell.open(str(out)), ifcopenshell.open(str(model))
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []
    assert f.schema == theirs.schema
    assert not [c for c in ("IfcSpace", "IfcWall", "IfcColumn", "IfcDoor", "IfcSlab",
                            "IfcBuildingElementProxy") if f.by_type(c)]  # fmt: skip
    assert len(f.by_type("IfcFurniture")) == 4
    both = set(ids(f)) & set(ids(theirs))
    assert sorted(theirs.by_guid(g).is_a() for g in both) == SHARED
    assert len(ids(f)) == len(set(ids(f)))


def test_two_halls_with_the_same_names_share_no_ids(model):
    one, two = (to_ifc_beside(planned(model, h, x), model, issued=DAY)
                for h, x in (("Data hall 1", 1000), ("Data hall 2", 22000)))  # fmt: skip
    assert [e.Name for e in one.by_type("IfcFurniture")] == [
        e.Name for e in two.by_type("IfcFurniture")
    ]
    both = set(ids(one)) & set(ids(two))
    assert sorted(one.by_guid(g).is_a() for g in both) == SHARED


def test_ids_hold_when_the_room_is_renamed_and_the_rest_changes(model):
    lay = planned(model)
    again = planned(model, racks=2, by=600)
    again.spaces[0].name = "Renamed"
    again.name = "Option B"
    f, g = (to_ifc_beside(x, model, issued=DAY) for x in (lay, again))
    for name in ("1-GPU1-01", "Pod 1", "Row 1 tray", "Option B"):
        found = [{e.GlobalId for e in x.by_type("IfcObject") if e.Name == name} for x in (f, g)]
        assert found[0] == found[1]
    assert f.by_type("IfcProject")[0].GlobalId == g.by_type("IfcProject")[0].GlobalId
    scope = scope_of(lay)
    assert f.by_guid(beside_id("rack:1-GPU1-01", scope)).Name == "1-GPU1-01"
    assert f.by_guid(beside_id("pathway:Row 1 tray", scope)).is_a("IfcGroup")
    assert beside_id(lay.spaces[0].source_id, scope) == scope


def test_a_scope_of_your_own_tells_two_layouts_in_one_room_apart(model):
    lay, mine = planned(model), global_id("security")
    f, g = to_ifc_beside(lay, model), to_ifc_beside(lay, model, scope=mine)
    both = set(ids(f)) & set(ids(g))
    assert sorted(f.by_guid(i).is_a() for i in both) == SHARED
    assert g.by_guid(beside_id("rack:1-GPU1-01", mine)).Name == "1-GPU1-01"


def test_the_same_layout_and_date_give_the_same_bytes(model):
    texts = {to_ifc_beside(planned(model), model, issued=DAY).to_string() for _ in range(2)}
    assert len(texts) == 1


def test_a_hall_upstairs_stands_on_its_own_story(model):
    f = to_ifc_beside(planned(model, "Data hall 3"), model, issued=DAY)
    story = f.by_type("IfcBuildingStorey")[0]
    assert story.Name == "Level 2"
    assert place(f, "Level 2")[2, 3] == pytest.approx(5.0)
    assert place(f, "1-GPU1-01")[2, 3] == pytest.approx(5.0)


def test_it_lies_on_a_building_that_is_moved_and_turned(model, tmp_path):
    """Its corners come out where the same corners of the architect's room are."""
    import ifcopenshell
    import ifcopenshell.api as api
    import ifcopenshell.util.geolocation as geo
    import numpy as np

    f = ifcopenshell.open(str(model))
    turned = np.eye(4)
    turned[:2, :2] = [[0.6, -0.8], [0.8, 0.6]]
    turned[:3, 3] = 1200.5, -340.25, 88.0
    site, whole = f.by_type("IfcSite")[0], f.by_type("IfcBuilding")[0]
    for obj, m in ((site, turned), (whole, turned)):
        api.run("geometry.edit_object_placement", f, product=obj, matrix=m,
                should_transform_children=True)  # fmt: skip
    levels = f.by_type("IfcBuildingStorey")
    for s in levels:
        s.ObjectPlacement.PlacementRelTo = whole.ObjectPlacement
    site.RefLatitude, site.RefElevation = (40, 2, 18, 0), 12.5
    context = f.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0]
    context.TrueNorth = f.create_entity("IfcDirection", (0.5, 0.75))
    crs = f.create_entity("IfcProjectedCRS", "EPSG:2272", MapUnit=f.by_type("IfcSIUnit")[0])
    f.create_entity("IfcMapConversion", context, crs, 500000.0, 80000.0, 100.0, 0.8, 0.6, 0.9996)
    path = tmp_path / "moved.ifc"
    f.write(str(path))

    lay = planned(path)
    g = to_ifc_beside(lay, path, issued=DAY)
    for name in ("Campus A", "Level 1"):
        assert np.allclose(place(f, name), place(g, name), atol=1e-6)
    new = g.by_type("IfcSite")[0]
    assert tuple(new.RefLatitude) == (40, 2, 18, 0)
    assert new.RefElevation == pytest.approx(12500)  # mm
    here = g.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0]
    assert here.TrueNorth.DirectionRatios == (0.5, 0.75)
    # one point of the building, on the map, by way of either file
    at = np.array([12.0, 7.0, 3.0])
    want = geo.auto_xyz2enh(f, *at, should_return_in_map_units=True)
    got = geo.auto_xyz2enh(g, *(at * 1000), should_return_in_map_units=True)
    assert got == pytest.approx(want, abs=1e-6)
    assert g.by_type("IfcProjectedCRS")[0].Name == "EPSG:2272"
    # the cabinet's box is where the layout has it in the architect's story
    x, y = lay.racks[0].x_mm, lay.racks[0].y_mm
    rack = next(e for e in from_ifc(g).elements if e.name == "1-GPU1-01")
    assert min(abs(rack.origin[0] - v) for v in (x, x + 600)) < 1
    assert min(abs(-rack.origin[1] - v) for v in (y, y + 1070)) < 1


@pytest.mark.parametrize("scale", [None, 1.0])
def test_a_map_scale_that_was_left_out_is_not_a_factor_of_a_thousand(scale):
    """A project in mm and a map in m, with the scale empty or at 1 as many tools write it."""
    import ifcopenshell

    f = ifcopenshell.file(schema="IFC4")
    meter = f.create_entity("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")
    crs = f.create_entity("IfcProjectedCRS", "EPSG:32618", MapUnit=meter)
    f.create_entity("IfcMapConversion", None, crs, 1.0, 2.0, 3.0, None, None, scale)
    _, conversion, unit = beside._on_the_map(f, 0.001)
    assert dict(conversion)["Scale"] == pytest.approx(0.001)
    assert unit == ("METRE", 1.0)


def test_a_map_in_feet_keeps_its_unit():
    import ifcopenshell

    f = ifcopenshell.file(schema="IFC4")
    meter = f.create_entity("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")
    by = f.create_entity(
        "IfcMeasureWithUnit", f.create_entity("IfcLengthMeasure", 1200 / 3937), meter
    )
    size = f.create_entity("IfcDimensionalExponents", 1, 0, 0, 0, 0, 0, 0)
    foot = f.create_entity("IfcConversionBasedUnit", size, "LENGTHUNIT", "US SURVEY FOOT", by)
    crs = f.create_entity("IfcProjectedCRS", "EPSG:2272", MapUnit=foot)
    f.create_entity("IfcMapConversion", None, crs, 1.0, 2.0, 3.0)
    _, conversion, unit = beside._on_the_map(f, 0.3048)
    assert unit == ("US SURVEY FOOT", pytest.approx(1200 / 3937))
    assert dict(conversion)["Scale"] == pytest.approx(0.001 * 3937 / 1200)


def test_pods_are_zones_and_doors_are_notes(model):
    import ifcopenshell.util.element as ue

    lay = planned(model)
    f = to_ifc_beside(lay, model, issued=DAY)
    (pod,) = f.by_type("IfcSpatialZone")
    assert (pod.Name, pod.ObjectType) == ("Pod 1", "EDA")
    room = lay.spaces[0].source_id[4:]
    assert ue.get_psets(pod)["ICT_HostRef"]["Space"] == room
    notes = {n.Name: n for n in f.by_type("IfcAnnotation")}
    assert sorted(notes) == ["Door 1-1: check-in", "Door 1-2: check-in"]
    said = ue.get_psets(notes["Door 1-1: check-in"])
    door = next(k for k in lay.floor.keepouts if k.name == "1-1")
    assert said["ICT_HostRef"]["Door"] == door.source_id[4:]
    assert said["ICT_DoorNote"]["Access"] == "restricted"
    host = ue.get_psets(f.by_type("IfcBuildingStorey")[0])["ICT_HostModel"]
    assert (host["File"], host["SpaceId"]) == ("building.ifc", room)


def test_a_support_names_the_segment_it_holds_by_its_new_id(model):
    lay = planned(model)
    # one section, so the run is an object
    lay.pathways[0] = replace(lay.pathways[0], points=((1000, 3000), (3500, 3000)))
    f = to_ifc_beside(lay, model, issued=DAY)
    held = [p.NominalValue.wrappedValue for p in f.by_type("IfcPropertySingleValue")
            if p.Name == "Holds"]  # fmt: skip
    assert held
    assert {f.by_guid(g).is_a() for g in held} == {"IfcCableCarrierSegment"}


def test_a_device_in_the_architects_rack_points_to_it(model):
    lay = planned(model)
    theirs = f"ifc:{global_id('their rack')}"
    lay.racks[0] = replace(lay.racks[0], source_id=theirs, rack=cabinet(
        "1-GPU1-01", Device(device_type("switch-48-1u"), 40, name="SW-1")))  # fmt: skip
    f = to_ifc_beside(lay, model, issued=DAY)
    assert "1-GPU1-01" not in [e.Name for e in f.by_type("IfcFurniture")]
    refs = [p for p in f.by_type("IfcPropertySingleValue") if p.Name == "PartOf"]
    assert theirs[4:] in {p.NominalValue.wrappedValue for p in refs}


def test_what_changed_names_the_part_in_the_model(model):
    before, after = planned(model), planned(model, by=600)
    after.racks.pop(0)
    after.spaces[1].outline = rect(1000, 2300, 6000, 3000)
    f = to_ifc_beside(after, model, issued=DAY, since=before)
    old = to_ifc_beside(before, model, issued=DAY)
    changes = part_changes(before, after)
    assert change_counts(changes) == {("rack", "moved"): 3, ("rack", "removed"): 1,
                                      ("zone", "moved"): 1}  # fmt: skip
    for c in changes:
        assert (old if c.kind == "removed" else f).by_guid(c.global_id).Name == c.name
    assert "Pod 1 is moved 300 mm south." in [c.message for c in changes]
    marks = Counter(p.HasProperties[0].NominalValue.wrappedValue
                    for p in f.by_type("IfcPropertySet") if p.Name == "ICT_Change")  # fmt: skip
    assert marks == {"moved": 4}
    assert part_changes(before, before) == []


def test_a_moved_door_is_told_by_the_architects_id(model):
    before = planned(model)
    door = next(k for k in before.floor.keepouts if k.name == "1-1")
    there = replace(door, outline=tuple((x, y + 900) for x, y in door.outline))
    after = planned(model)
    after.floor.keepouts[:] = [there if k.name == "1-1" else k for k in after.floor.keepouts]
    (change,) = part_changes(before, after)
    assert (change.kind, change.global_id) == ("moved", door.source_id[4:])


def test_what_cannot_be_written_says_why(model, tmp_path):
    lay = planned(model)
    with pytest.raises(IfcModelError, match="own file"):
        write_ifc_beside(lay, model, model)
    with pytest.raises(IfcModelError, match="nothing in this layout"):
        to_ifc_beside(site_from_ifc(model, space="Data hall 1"), model)
    with pytest.raises(IfcReadError, match="no story “Roof”"):
        host_of(model, lay, story="Roof")
    other = tmp_path / "other.ifc"
    building().write(str(other))  # the same building with new GlobalIds
    with pytest.raises(IfcReadError, match=r"other.ifc doesn't have the room Data hall 1|101"):
        to_ifc_beside(lay, other)
    drawn = replace(lay, spaces=[], racks=[])
    with pytest.raises(IfcReadError, match="Nothing says which story"):
        host_of(model, drawn)
    assert host_of(model, drawn, story="Level 1").space == ""
    with pytest.raises(IfcModelError, match="isn't for one room"):
        scope_of(drawn)


def test_a_whole_story_is_scoped_by_the_story(model):
    lay = site_from_ifc(model)
    lay.racks.append(PlacedRack(cabinet("A1"), 3000, 3000))
    host = host_of(model, lay)
    assert host.scope == host.story.global_id


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    return cli.main([str(a) for a in args], out=out, err=err), out.getvalue(), err.getvalue()


def test_the_command(model, tmp_path):
    import ifcopenshell

    one, two = tmp_path / "layout-1.json", tmp_path / "layout-2.json"
    one.write_text(dumps(planned(model)), encoding="utf-8")
    two.write_text(dumps(planned(model, by=600)), encoding="utf-8")
    ifc, table = tmp_path / "hall.ifc", tmp_path / "changes.csv"
    code, text, _ = run("hall-ifc", two, "--building", model, "-o", ifc, "--since", one,
                        "--changes", table, "--date", DAY)  # fmt: skip
    assert code == 0
    assert "4 cabinets and 1 pathway on Level 1, 101 of building.ifc" in text
    assert "rack, moved: 4" in text
    rows = list(csv.reader(table.open(encoding="utf-8")))
    assert rows[0] == ["Change", "Part", "Name", "What changed", "GlobalId"]
    f = ifcopenshell.open(str(ifc))
    assert {f.by_guid(r[4]).Name for r in rows[1:]} == {f"1-GPU1-0{n}" for n in range(1, 5)}
    code, text, _ = run("hall-ifc", two, "--building", model, "-o", ifc, "--json")
    assert code == 0 and json.loads(text)["changes"] is None


def test_the_command_says_what_is_wrong(model, tmp_path):
    lay = tmp_path / "layout.json"
    lay.write_text(dumps(planned(model)), encoding="utf-8")
    ifc = tmp_path / "x.ifc"
    for args, said in (
        ((lay, "--building", tmp_path / "none.ifc", "-o", ifc), "no such file"),
        ((lay, "--building", model, "-o", model), "own file"),
        ((lay, "--building", model, "-o", ifc, "--changes", tmp_path / "c.csv"), "--since"),
        ((model, "--building", model, "-o", ifc), "not a layout"),
    ):
        code, _, err = run("hall-ifc", *args)
        assert code == 2 and said in err
