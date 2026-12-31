"""A layout written into the architect's own model (``ifc.into``, #945)."""

import doctest
import json
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.ifc import into
from ictdesign.ifc.beside import beside_id, scope_of, to_ifc_beside
from ictdesign.ifc.guid import global_id
from ictdesign.ifc.into import add_to_ifc, write_ifc_into
from ictdesign.ifc.model import IfcModelError
from ictdesign.ifc.site import site_from_ifc
from ictdesign.serialize import dumps
from ictdesign.spaces.racks import Device, device_type

from .ifc_building import building
from .ifc_room import needs_ifc
from .test_ifc_beside import cabinet, place, planned, run

pytestmark = needs_ifc
DAY = "2026-12-30"


@pytest.fixture(scope="module", params=["IFC4", "IFC4X3_ADD2"])
def model(request, tmp_path_factory):
    """The architect's two halls, with a door in a hole in its wall and a pad on the site."""
    import ifcopenshell.api as api

    f = building(request.param)
    hole = api.run("root.create_entity", f, ifc_class="IfcOpeningElement", name="Opening 1-1")
    wall = next(w for w in f.by_type("IfcWall") if w.Name == "West wall")
    door = f.by_type("IfcDoor")[0]
    api.run("feature.add_feature", f, feature=hole, element=wall)
    api.run("feature.add_filling", f, opening=hole, element=door)
    pad = api.run("root.create_entity", f, ifc_class="IfcBuildingElementProxy", name="Pad")
    api.run("spatial.assign_container", f, products=[pad],
            relating_structure=f.by_type("IfcSite")[0])  # fmt: skip
    path = tmp_path_factory.mktemp(request.param) / "building.ifc"
    f.write(str(path))
    return path


def opened(path):
    import ifcopenshell

    return ifcopenshell.open(str(path))


def added(path, *layouts, **options):
    f = opened(path)
    done = [add_to_ifc(f, lay, issued=DAY, **options) for lay in layouts]
    return f, done[-1]


def lines(f):
    return {e.id(): str(e) for e in f}


def classes(f):
    return Counter(e.is_a() for e in f)


def problems(f):
    import ifcopenshell.validate

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    return log.statements


def test_doctest():
    assert doctest.testmod(into).failed == 0


def test_every_line_of_the_building_is_as_it_was(model):
    """Not one entity of the architect's is changed: openings, fillings, containment and all."""
    f, done = added(model, planned(model))
    before, after = lines(opened(model)), lines(f)
    assert before == {i: after[i] for i in before}
    assert len(f.by_type("IfcRelVoidsElement")) == len(f.by_type("IfcRelFillsElement")) == 1
    assert problems(f) == []
    assert (len(f.by_type("IfcFurniture")), done.updated, done.removed) == (4, 0, 0)
    assert done.added == len(f.by_type("IfcProduct")) - len(opened(model).by_type("IfcProduct"))


def test_it_has_what_the_file_beside_the_building_has(model):
    """The same objects by GlobalId and in the same places, in the building's meters."""
    import numpy as np

    lay = planned(model)
    f, _ = added(model, lay)
    g = to_ifc_beside(lay, model, issued=DAY)
    ours = {e.GlobalId: e.is_a() for e in g.by_type("IfcObjectDefinition")}
    assert {i: f.by_guid(i).is_a() for i in ours if i != g.by_type("IfcProject")[0].GlobalId} == {
        i: c for i, c in ours.items() if c != "IfcProject"
    }
    for name in ("1-GPU1-01", "1-GPU1-04", "Pod 1"):
        assert np.allclose(place(f, name), place(g, name), atol=1e-6)


@pytest.mark.parametrize(("name", "feet"), [("foot", 0.3048), ("METRE", 1.0)])
def test_shapes_and_quantities_are_in_the_buildings_units(tmp_path, name, feet):
    import ifcopenshell.util.unit as uu

    f = building()
    if name == "foot":
        f = uu.convert_file_length_units(f, "FOOT")
    path = tmp_path / "b.ifc"
    f.write(str(path))
    lay = planned(path)
    f, _ = added(path, lay)
    assert problems(f) == []
    rack = f.by_guid(beside_id("rack:1-GPU1-01", scope_of(lay)))
    points = rack.Representation.Representations[0].Items[0]
    while not points.is_a("IfcCartesianPointList3D"):
        points = getattr(points, "Coordinates", None) or points.MappingSource.MappedRepresentation \
            .Items[0]  # fmt: skip
    wide = max(p[0] for p in points.CoordList) - min(p[0] for p in points.CoordList)
    assert wide * feet == pytest.approx(0.6, abs=1e-6)
    g = to_ifc_beside(lay, path, issued=DAY)

    def lengths(x):
        found = ((p, q) for p in x.by_type("IfcPropertySet") for q in p.HasProperties
                 if q.is_a("IfcPropertySingleValue"))  # fmt: skip
        kinds = ("IfcLengthMeasure", "IfcPositiveLengthMeasure")
        return {(p.GlobalId, q.Name): q.NominalValue.wrappedValue for p, q in found
                if q.NominalValue.is_a() in kinds}  # fmt: skip

    mine, theirs = lengths(g), lengths(f)
    assert mine
    for key, v in mine.items():
        assert theirs[key] * feet * 1000 == pytest.approx(v, rel=1e-6)


def test_a_measure_that_the_project_has_no_unit_for_names_its_own(model):
    """The building gives a unit for lengths only; a load without one could be in anything."""
    f, _ = added(model, planned(model))
    loads = [p for p in f.by_type("IfcPropertySingleValue")
             if p.NominalValue.is_a() in ("IfcMassMeasure", "IfcPowerMeasure")]  # fmt: skip
    assert loads
    assert {(p.NominalValue.is_a(), p.Unit.Prefix, p.Unit.Name) for p in loads} <= {
        ("IfcMassMeasure", "KILO", "GRAM"),
        ("IfcPowerMeasure", None, "WATT"),
    }


def test_again_updates_and_does_not_double(model):
    once, _ = added(model, planned(model))
    twice, done = added(model, planned(model), planned(model))
    assert classes(once) == classes(twice)
    assert (done.added, done.removed) == (0, 0) and done.updated > 4
    assert twice.by_type("IfcOwnerHistory")[-1].ChangeAction == "MODIFIED"


def test_a_later_layout_takes_the_place_of_the_earlier_one(model):
    """What it moved is moved, what it lost is gone, and nothing is left behind."""
    first, second = planned(model), planned(model, racks=2, by=600)
    fresh, _ = added(model, second)
    f, done = added(model, first, second)
    assert classes(f) == classes(fresh)
    assert problems(f) == []
    assert (place(f, "1-GPU1-01") == place(fresh, "1-GPU1-01")).all()
    assert done.removed >= 2
    assert sorted(e.Name for e in f.by_type("IfcFurniture")) == ["1-GPU1-01", "1-GPU1-02"]
    before, after = lines(opened(model)), lines(f)
    assert before == {i: after[i] for i in before}


def test_what_others_attached_stays_with_the_part_and_goes_with_it(model):
    import ifcopenshell.api as api
    import ifcopenshell.util.element as ue

    f, _ = added(model, planned(model))
    scope = scope_of(planned(model))
    for n in ("01", "04"):
        rack = f.by_guid(beside_id(f"rack:1-GPU1-{n}", scope))
        ps = api.run("pset.add_pset", f, product=rack, name="Facility")
        api.run("pset.edit_pset", f, pset=ps, properties={"Asset": n})
    add_to_ifc(f, planned(model, racks=2), issued=DAY)
    rack = f.by_guid(beside_id("rack:1-GPU1-01", scope))
    assert ue.get_psets(rack)["Facility"]["Asset"] == "01"
    assert [p.Name for p in f.by_type("IfcPropertySet")].count("Facility") == 1
    assert problems(f) == []


def test_two_halls_of_one_building_go_into_one_model(model):
    one, two = planned(model), planned(model, "Data hall 2", 22000)
    f, _ = added(model, one, two)
    assert len(f.by_type("IfcFurniture")) == 8
    assert len(f.by_type("IfcApplication")) == 1 and len(f.by_type("IfcOwnerHistory")) == 2
    assert problems(f) == []
    done = add_to_ifc(f, planned(model, racks=1), issued=DAY)
    assert done.removed >= 3
    assert len(f.by_type("IfcFurniture")) == 5  # hall 2's four are not touched


def test_the_same_layout_and_date_give_the_same_bytes(model, tmp_path):
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    for out in (a, b):
        done = write_ifc_into(planned(model), out, model, issued=DAY)
    assert a.read_bytes() == b.read_bytes()
    assert done.host.file == "building.ifc"
    assert opened(a).header.file_name.time_stamp.startswith(DAY)


@pytest.mark.parametrize("named", [True, False])
def test_a_building_without_a_name_or_without_a_building(tmp_path, named):
    import ifcopenshell.api as api

    f = building()
    whole, site = f.by_type("IfcBuilding")[0], f.by_type("IfcSite")[0]
    whole.Name = None
    if not named:
        api.run("aggregate.assign_object", f, products=f.by_type("IfcBuildingStorey"),
                relating_object=site)  # fmt: skip
        api.run("root.remove_product", f, product=whole)
    path = tmp_path / "b.ifc"
    f.write(str(path))
    lay = planned(path)
    f, _ = added(path, lay)
    assert problems(f) == []
    assert len(f.by_type("IfcBuilding")) == named
    assert problems(to_ifc_beside(lay, path, issued=DAY)) == []


def test_what_cannot_be_added_says_why(model, tmp_path):
    import ifcopenshell

    lay = planned(model)
    with pytest.raises(IfcModelError, match="own file"):
        write_ifc_into(lay, model, model)
    with pytest.raises(IfcModelError, match="is in IFC2X3"):
        add_to_ifc(ifcopenshell.file(schema="IFC2X3"), lay)
    f, _ = added(model, lay)
    text = f.to_string()
    out = tmp_path / "with-hall.ifc"
    f.write(str(out))
    again = planned(out)  # read from the model that has the parts
    rack = f.by_guid(beside_id("rack:1-GPU1-01", scope_of(lay)))
    again.racks[0] = replace(again.racks[0], source_id=f"ifc:{rack.GlobalId}")
    with pytest.raises(IfcModelError, match="already added to"):
        add_to_ifc(f, again)
    assert f.to_string() == text


def test_a_device_in_the_architects_rack_goes_in_too(model):
    lay = planned(model)
    switch = Device(device_type("switch-48-1u"), 40, name="SW-1")
    lay.racks[0] = replace(lay.racks[0], source_id=f"ifc:{global_id('their rack')}",
                           rack=cabinet("1-GPU1-01", switch))  # fmt: skip
    f, _ = added(model, lay)
    assert "SW-1" in [e.Name for e in f.by_type("IfcCommunicationsAppliance")]
    assert problems(f) == []


def test_the_command(model, tmp_path):
    lay, out = tmp_path / "layout-1.json", tmp_path / "with-hall.ifc"
    lay.write_text(dumps(planned(model)), encoding="utf-8")
    code, text, _ = run("hall-ifc", lay, "--building", model, "-o", out, "--whole", "--date", DAY)
    assert code == 0
    assert "In the building's whole model:" in text
    assert len(opened(out).by_type("IfcWall")) == 6
    later = tmp_path / "later.ifc"
    code, text, _ = run("hall-ifc", lay, "--building", out, "-o", later, "--whole", "--json")
    objects = json.loads(text)["objects"]
    assert code == 0 and objects["added"] == objects["removed"] == 0 < objects["updated"]
    code, _, err = run("hall-ifc", lay, "--building", model, "-o", out, "--whole", "--schema",
                       "IFC4")  # fmt: skip
    assert code == 2 and "--schema" in err


def test_the_hall_read_from_the_model_has_the_parts_in_it(model, tmp_path):
    out = tmp_path / "with-hall.ifc"
    write_ifc_into(planned(model), out, model, issued=DAY)
    names = {k.name for k in site_from_ifc(out, space="Data hall 1").floor.keepouts}
    assert {"1-1", "1-2"} <= names
