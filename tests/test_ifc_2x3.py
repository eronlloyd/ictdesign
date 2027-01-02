"""IFC2X3 files, the schema Revit exports by default, read as the site a layout is planned on."""

from dataclasses import replace

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

from ictdesign.ifc.beside import write_ifc_beside  # noqa: E402 (after importorskip)
from ictdesign.ifc.model import IfcModelError  # noqa: E402
from ictdesign.ifc.read import from_ifc  # noqa: E402
from ictdesign.ifc.site import building_from_ifc, site_from_ifc, site_layout  # noqa: E402
from ictdesign.ifc.write import model_to_ifc  # noqa: E402
from ictdesign.spaces.floor import PlacedRack  # noqa: E402
from ictdesign.spaces.racks import Rack, rack_type  # noqa: E402

from .ifc_building import building  # noqa: E402

# Each part as IFC2X3 has it: a class for many things, and the type that says which one it is.
MEP = (
    ("IfcFlowSegment", "Tray", 2.0, 6.0, 18.0, 6.3, 0.1, 2.8),
    ("IfcFlowTerminal", "Light", 8.0, 9.0, 9.2, 9.3, 0.1, 3.5),
    ("IfcElectricDistributionPoint", "Panel", 1.0, 11.0, 1.6, 11.2, 1.8),
    ("IfcFlowSegment", "No type", 2.0, 8.0, 4.0, 8.2, 0.2, 3.0),
)
TYPES = {
    "Main duct": ("IfcDuctSegmentType", "RIGIDSEGMENT"),
    "Tray": ("IfcCableCarrierSegmentType", "CABLETRAYSEGMENT"),
    "Light": ("IfcLightFixtureType", "POINTSOURCE"),
    "Wall between": ("IfcWallType", "STANDARD"),
}


@pytest.fixture
def old():
    """The two-hall building with a typed duct, a tray, a light and a panel in hall 1, as IFC2X3."""
    import ifcopenshell.api as api

    f = building("IFC2X3", more=MEP)
    for e in f.by_type("IfcElement"):
        if e.Name in TYPES:
            cls, predefined = TYPES[e.Name]
            t = api.run("root.create_entity", f, ifc_class=cls, name=f"{e.Name} type")
            t.PredefinedType = predefined
            api.run("type.assign_type", f, related_objects=[e], relating_type=t)
    tray = next(e for e in f.by_type("IfcFlowSegment") if e.Name == "Tray")
    port = api.run("root.create_entity", f, ifc_class="IfcDistributionPort", name="End 1")
    port.FlowDirection = "SOURCE"
    f.create_entity("IfcRelConnectsPortToElement", ifcopenshell.guid.new(),
                    tray.OwnerHistory, None, None, port, tray)  # fmt: skip
    return f


def test_an_element_gets_the_class_its_type_names(old):
    read = {e.name: e for e in from_ifc(old).elements}
    assert read["Main duct"].ifc_class == "IfcDuctSegment"
    assert read["Tray"].ifc_class == "IfcCableCarrierSegment"
    assert read["Tray"].predefined == "CABLETRAYSEGMENT"
    assert read["Light"].ifc_class == "IfcLightFixture"
    assert read["Panel"].ifc_class == "IfcElectricDistributionBoard"  # its name since IFC4
    assert read["Wall between"].ifc_class == "IfcWall"  # a class IFC2X3 has itself
    assert read["No type"].ifc_class == "IfcFlowSegment"  # nothing says what it is


def test_its_ports_are_read(old):
    tray = next(e for e in from_ifc(old).elements if e.name == "Tray")
    assert [(p.name, p.kind, p.flow) for p in tray.ports] == [("End 1", "", "SOURCE")]


def test_rooms_ducts_trays_and_panels_make_the_same_site_as_ifc4(old):
    site = site_layout(from_ifc(old))
    newer = site_layout(from_ifc(building("IFC4")))
    assert [(s.name, s.kind, s.outline) for s in site.spaces] == [
        (s.name, s.kind, s.outline) for s in newer.spaces
    ]
    kinds = {k.name: k.kind for k in site.floor.keepouts}
    assert {n: kinds[n] for n in ("Main duct", "Light", "Panel")} == {
        "Main duct": "duct", "Light": "lighting", "Panel": "electrical"}  # fmt: skip
    (tray,) = site.pathways
    assert (tray.name, tray.carrier, tray.width_mm, tray.elevation_mm) == (
        "Tray", "ventilated", 300.0, 2800.0)  # fmt: skip


def test_every_story_is_read(old, tmp_path):
    old.write(str(tmp_path / "old.ifc"))
    assert [f.floor.name for f in building_from_ifc(tmp_path / "old.ifc")] == ["Level 1", "Level 2"]
    assert from_ifc(old, whole=True).elements


def test_a_whole_model_is_written_as_ifc4_and_refused_as_ifc2x3(old):
    import ifcopenshell.validate

    model = from_ifc(old, whole=True)
    with pytest.raises(IfcModelError, match="doesn't write it"):
        model_to_ifc(model)
    f = model_to_ifc(replace(model, schema="IFC4"), issued="2027-01-02")
    assert {e.Name for e in f.by_type("IfcDuctSegment")} == {"Main duct"}
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log)
    assert log.statements == []


def test_a_layout_is_written_beside_it_as_ifc4(old, tmp_path):
    theirs, ours = tmp_path / "old.ifc", tmp_path / "ours.ifc"
    old.write(str(theirs))
    hall = site_from_ifc(theirs, space="Data hall 1")
    rack = PlacedRack(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 4000, 4000)
    write_ifc_beside(replace(hall, racks=[rack]), ours, theirs, issued="2027-01-02")
    f = ifcopenshell.open(str(ours))
    assert f.schema == "IFC4"
    assert [e.Name for e in f.by_type("IfcFurniture")] == ["A01"]
    shared = {e.GlobalId for e in f.by_type("IfcRoot")} & {
        e.GlobalId for e in old.by_type("IfcRoot")}  # fmt: skip
    assert {old.by_guid(i).is_a() for i in shared} == {
        "IfcSite",
        "IfcBuilding",
        "IfcBuildingStorey",
    }
