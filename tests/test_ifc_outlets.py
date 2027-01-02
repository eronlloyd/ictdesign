"""Outlets, consolidation points and devices in a layout's IFC model (#1249)."""

import doctest
import warnings

import pytest

from ictdesign.cabling.devices import Device, device_types
from ictdesign.cabling.horizontal import ConsolidationPoint, Jack, Outlet
from ictdesign.ifc import outlets
from ictdesign.ifc.model import ifc_model, left_out
from ictdesign.ifc.outlets import outlet_elements
from ictdesign.spaces.floor import Floor, Layout, Space, rect
from ictdesign.spaces.keys import outlet_key, served_device_key

from .ifc_room import needs_ifc


def _level() -> Layout:
    office = Space("work-area", "Office", rect(0, 0, 8000, 6000), ceiling_mm=2700)
    lay = Layout(Floor("Level 2", rect(0, 0, 10000, 6000), ceiling_mm=3000), [office])
    lay.outlets += [
        Outlet("2-001", 3000, 0, jacks=(Jack(link="2TR.A01-35:01"), Jack()), served_from="TR-2"),
        Outlet("2-002", 8000, 3000, use="voice"),
        Outlet("2-AP1", 4000, 3000, faceplate="2-port-ceiling", use="wireless"),
    ]
    lay.consolidation_points.append(ConsolidationPoint("CP-1", 5000, 4000, ports=12))
    lay.devices += [
        Device("PC-1", 3000, 700, outlet="2-001", network="Staff", switch="SW1", switch_port=3),
        Device("CAM-1", 9000, 500, type="camera-fixed", height_mm=2600),
    ]
    return lay


def _found(lay, schema="IFC4X3_ADD2"):
    return {e.tag: e for e in outlet_elements(lay, schema)}


def _values(e):
    return {k: v[1] for _, props in e.psets for k, v in props}


def test_the_module_examples_run():
    assert doctest.testmod(outlets).failed == 0


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_each_is_an_element_where_it_stands(schema):
    lay = _level()
    found = _found(lay, schema)
    assert {t: (e.ifc_class, e.predefined) for t, e in found.items()} == {
        "2-001": ("IfcOutlet", "DATAOUTLET"),
        "2-002": ("IfcOutlet", "TELEPHONEOUTLET"),
        "2-AP1": ("IfcOutlet", "COMMUNICATIONSOUTLET"),
        "CP-1": ("IfcJunctionBox", "DATA"),
        "PC-1": ("IfcCommunicationsAppliance", "COMPUTER"),
        "CAM-1": ("IfcAudioVisualAppliance", "CAMERA"),
    }
    assert found["2-001"].origin == (3000, 0, lay.outlets[0].center_height_mm)
    assert found["2-AP1"].origin == (4000, -3000, 2700)  # at its room's ceiling, not the floor's
    assert found["CAM-1"].origin == (9000, -500, 2600)
    assert found["2-001"].key == outlet_key(lay.outlets[0])
    assert found["PC-1"].key == served_device_key(lay.devices[0])
    assert [p.description for p in found["2-001"].ports] == ["2TR.A01-35:01", ""]


def test_an_outlet_lies_flat_on_its_rooms_wall_and_faces_the_room():
    """The plate runs from the wall toward its front, its local -y. The room is south of the first
    outlet's wall and west of the second's."""
    found = _found(_level())
    for tag, front in (("2-001", (0, -1)), ("2-002", (-1, 0))):  # north up
        cx, sx = found[tag].x_axis
        assert (sx, -cx) == front
        _, y, _, _, deep, _ = found[tag].geometry[0].box
        assert (y, y + deep) == (-10, 0)


def test_the_model_says_what_the_design_says_of_them():
    found = _found(_level())
    assert _values(found["2-001"]) == {
        "Use": "data", "Faceplate": "2-port-wall", "Mounting": "wall", "Jacks": 2,
        "PanelPorts": "2TR.A01-35:01", "ServedFrom": "TR-2"}  # fmt: skip
    said = _values(found["PC-1"])
    assert (said["Outlet"], said["Switch"], said["SwitchPort"]) == ("2-001", "SW1", 3)
    assert said["Network"] == "Staff"


def test_every_type_of_device_has_a_class():
    lay = Layout(Floor("L", rect(0, 0, 9000, 6000)))
    lay.devices += [Device(t.slug, 1000, 1000, type=t.slug) for t in device_types()]
    assert len(outlet_elements(lay, "IFC4")) == len(device_types())


def test_nothing_is_said_to_be_left_out():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        model = ifc_model(_level())
    assert left_out(_level()) == {}
    assert sum(e.ifc_class == "IfcOutlet" for e in model.elements) == 3


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_file_is_valid_and_has_each_in_its_room(tmp_path, schema):
    import ifcopenshell
    import ifcopenshell.util.element as of
    import ifcopenshell.validate

    from ictdesign.ifc.write import write_ifc

    path = tmp_path / "level.ifc"
    write_ifc(_level(), path, schema=schema)
    f = ifcopenshell.open(path)
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, logger)
    assert logger.statements == []
    outlet = next(o for o in f.by_type("IfcOutlet") if o.Name == "2-001")
    assert of.get_psets(outlet)["ICT_Outlet"]["ServedFrom"] == "TR-2"
    (rel,) = outlet.ReferencedInStructures
    assert rel.RelatingStructure.Name == "Office"
    assert len(outlet.IsNestedBy[0].RelatedObjects) == 2
