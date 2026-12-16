"""Module bays and module types: cassettes in a fiber enclosure, as NetBox has them (#625, D3)."""

import json

import pytest

from ictdesign.cabling.assemblies import assembly
from ictdesign.cabling.connections import Plant, Termination
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.netbox import from_netbox, to_netbox
from ictdesign.spaces.racks import (
    Device,
    InstalledModule,
    ModuleBayTemplate,
    ModuleType,
    Rack,
    RackError,
    device_type,
    elevation,
    module_type,
    module_types,
    rack_type,
)

CASSETTE = "cassette-mpo12-lc12"


def enclosure(name: str, *slots: str) -> Device:
    modules = tuple(InstalledModule(s, module_type(CASSETTE)) for s in slots)
    return Device(device_type("fiber-enclosure-1u-4-slot"), 40, name=name, modules=modules)


def test_the_enclosure_has_four_slots_and_no_fixed_ports():
    dt = device_type("fiber-enclosure-1u-4-slot")
    assert [n for t in dt.module_bays for n in t.names()] == [f"Slot {n}" for n in range(1, 5)]
    assert dt.front_ports == () and dt.rear_ports == ()
    bays = dt.to_netbox()["module_bay_templates"]
    assert bays[2] == {"device_type": "fiber-enclosure-1u-4-slot", "name": "Slot 3",
                       "position": "3"}  # fmt: skip


def test_a_cassette_maps_twelve_lcs_onto_one_mpo():
    m = module_type(CASSETTE)
    assert CASSETTE in module_types()
    maps = m.port_mappings
    assert len(maps) == 12
    assert [(p.front_port, p.rear_position) for p in maps[:2]] == [("{module}/1", 1),
                                                                    ("{module}/2", 2)]  # fmt: skip


def test_installed_cassettes_add_ports_named_for_their_slot():
    fe = enclosure("FE-1", "Slot 3", "Slot 1")
    pt = fe.ports_type
    fronts = [n for t in pt.front_ports for n in t.names()]
    assert fronts[:2] == ["1/1", "1/2"] and fronts[12:14] == ["3/1", "3/2"]  # bay order
    assert [t.name for t in pt.rear_ports] == ["1/MPO", "3/MPO"]
    assert len(fronts) == 24
    assert enclosure("FE-2").ports_type is enclosure("FE-2").device_type


def test_bays_are_checked():
    with pytest.raises(RackError, match="no module bay “Slot 9”"):
        enclosure("FE-1", "Slot 9")
    with pytest.raises(RackError, match="two modules in bay “Slot 1”"):
        enclosure("FE-1", "Slot 1", "Slot 1")
    with pytest.raises(RackError, match="has no module bay"):
        Device(device_type("patch-panel-24-1u"), 40,
               modules=(InstalledModule("1", module_type(CASSETTE)),))  # fmt: skip
    with pytest.raises(RackError):
        ModuleBayTemplate(0)
    with pytest.raises(RackError, match="Unknown module type"):
        module_type("nope")


def test_a_trunk_between_two_cassettes_traces_end_to_end():
    racks = [Rack(rack_type("generic-4-post-42u"), [enclosure("FE-A", "Slot 1")]),
             Rack(rack_type("generic-4-post-42u"), [enclosure("FE-B", "Slot 2")])]  # fmt: skip
    p = Plant.from_racks(racks)
    p.connect([("FE-A", "rear", "1/MPO")], [("FE-B", "rear", "2/MPO")],
              assembly=assembly("mpo12-trunk-om4-15m"))  # fmt: skip
    assert p.problems() == []
    steps = [str(s) for s in p.trace(Termination("FE-A", "front", "1/5"))]
    assert steps[0] == "FE-A front 1/5"
    assert steps[1] == "FE-A rear 1/MPO.5"
    assert steps[-1].startswith("FE-B front 2/")


def test_cassette_ports_are_drawn_in_the_elevation():
    rack = Rack(rack_type("generic-4-post-42u"), [enclosure("FE-1", "Slot 1", "Slot 2")])
    svg = to_svg(elevation(rack, faces=("front", "rear"), ports=True), interactive=True)
    assert 'data-id="device-0-front-port-1-1"' in svg  # slot 1, port 1
    assert 'data-id="device-0-front-port-2-12"' in svg
    assert svg.count('data-device="FE-1"') == 24


def test_module_type_to_netbox_and_json():
    m = module_type(CASSETTE)
    data = m.to_netbox()
    assert data["module_types"] == [{"manufacturer": "generic", "model": m.model,
                                     "weight": 0.15, "weight_unit": "kg"}]  # fmt: skip
    rear = data["rear_port_templates"]
    assert [(r["module_type"], r["name"], r["positions"]) for r in rear] == [
        (m.model, "{module}/MPO", 12)]  # fmt: skip
    assert data["front_port_templates"][11]["rear_ports"] == [
        {"position": 1, "rear_port": "{module}/MPO", "rear_port_position": 12}]  # fmt: skip
    assert ModuleType.from_dict(json.loads(json.dumps(m.to_dict()))) == m
    rack = Rack(rack_type("generic-4-post-42u"), [enclosure("FE-1", "Slot 4")])
    assert Rack.from_dict(json.loads(json.dumps(rack.to_dict()))) == rack


def test_installed_modules_go_to_netbox_and_back():
    fl = Floor("Level 1", rect(0, 0, 6000, 6000))
    lay = Layout(fl, [])
    lay.place(Rack(rack_type("generic-4-post-42u"), [enclosure("FE-1", "Slot 2")], name="R1"),
              1000, 1000)  # fmt: skip
    data = to_netbox(lay, "hq", status="planned")
    assert data["modules"] == [{"device": "FE-1", "module_bay": "Slot 2",
                                "module_type": "MPO-12 to 12 LC cassette",
                                "status": "planned"}]  # fmt: skip
    back = from_netbox(data, fl)
    (dev,) = back.racks[0].rack.devices
    assert dev.modules == (InstalledModule("Slot 2", module_type(CASSETTE)),)
