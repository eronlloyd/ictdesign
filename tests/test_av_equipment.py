import doctest

import pytest

from ictdesign.av import equipment
from ictdesign.av.equipment import (
    EquipmentError,
    cable_schedule,
    device_schedule,
    rack,
    rack_device,
    rack_devices,
)
from ictdesign.av.signal import Device, Link, Port, SignalGraph
from ictdesign.schematic.av import SignalRoute, av_riser
from ictdesign.spaces.racks import elevation, rack_report


def _graph():
    return SignalGraph((
        Device("SW-1", "switcher", (Port("IN", "hdbaset", "in"), Port("OUT", "hdbaset", "out")),
               room="Rack"),
        Device("AMP-1", "amplifier", (), room="Rack"),
        Device("TX-1", "transmitter", (Port("OUT", "hdbaset", "out"),), room="A"),
        Device("DISP-1", "display", (Port("IN", "hdbaset", "in"),), room="B"),
        Device("LT-1", "source"),
    ), (Link("TX-1", "OUT", "SW-1", "IN", "hdbaset", 40),
        Link("SW-1", "OUT", "DISP-1", "IN", "hdbaset", 30)))  # fmt: skip


def test_doctests():
    assert doctest.testmod(equipment, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_rack_stacks_from_the_top_and_checks_clean():
    g = _graph()
    assert rack_devices(g, "Rack") == ["SW-1", "AMP-1"]
    r = rack(g, ["SW-1", "AMP-1"], name="AV-1")
    assert [(d.position, d.device_type.u_height) for d in r.devices] == [(12.0, 1.0), (10.0, 2.0)]
    assert rack_report(r).problems == ()
    assert elevation(r).title == "Elevation of AV-1"
    assert rack_device("amplifier").source


def test_a_full_rack_and_an_unrackable_kind():
    g = SignalGraph(tuple(Device(f"AMP-{i}", "amplifier") for i in range(7)))
    with pytest.raises(EquipmentError):
        rack(g, [d.name for d in g.devices])
    with pytest.raises(EquipmentError):
        rack(_graph(), ["DISP-1"])


def test_schedules():
    g = _graph()
    assert [r[0] for r in cable_schedule(g).rows] == ["C-001", "C-002"]
    rows = device_schedule(g).rows
    assert rows[1] == ("AMP-1", "Amplifier", "Rack", "", "0")
    assert "Tag" in device_schedule(g).csv()


def test_riser_bundles_cables_between_rooms():
    g = _graph()
    d = av_riser(g, ["A", "Rack", "B"], legend=False)
    routes = [e for e in d.elements if isinstance(e, SignalRoute)]
    assert len(routes) == 2 and all(r.signal == "hdbaset" for r in routes)
    rooms = [e.data.get("room") for e in d.elements if "room" in e.data]
    assert rooms == ["A", "Rack", "B", "Unassigned"]
