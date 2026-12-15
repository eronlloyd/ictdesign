"""Cables that end on network interfaces, as NetBox lets them (#625, D1 and D2)."""

import pytest

from ictdesign.cabling.assemblies import assembly
from ictdesign.cabling.connections import Plant, Termination
from ictdesign.cabling.patching import describe, diagnose, parse
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.racks import InterfaceTemplate, RackError, device_type, elevation

ROOM = """cross-connect "ER-1"
rack A, generic-4-post-42u
U41 PP-1, patch-panel-24-1u
U40 FP-1, fiber-enclosure-1u
U38 SW-1, switch-48-1u
U36 SRV-1, server-1u
"""


def plant() -> Plant:
    return Plant({"PP-1": device_type("patch-panel-24-1u"),
                  "FP-1": device_type("fiber-enclosure-1u"),
                  "SW-1": device_type("switch-48-1u")})  # fmt: skip


def test_twisted_pair_interfaces_take_an_8p8c_plug():
    assert InterfaceTemplate("1000base-t").plug == "8p8c"
    assert InterfaceTemplate("100base-tx").plug == "8p8c"
    assert InterfaceTemplate("400gbase-x-osfp", cage="osfp{n}").plug == ""
    assert InterfaceTemplate("10gbase-x-sfpp", connector="lc", positions=2).plug == "lc"
    with pytest.raises(RackError):
        InterfaceTemplate("1000base-t", positions=0)


@pytest.mark.parametrize("slug", ["switch-48-1u", "switch-48-poe-1u", "server-1u", "server-2u",
                                  "ups-2u"])  # fmt: skip
def test_generic_active_devices_have_interfaces(slug):
    dt = device_type(slug)
    assert dt.interfaces
    assert any(i.mgmt_only for i in dt.interfaces)
    templates = dt.to_netbox()["interface_templates"]
    assert len(templates) == sum(i.count for i in dt.interfaces)


def test_switches_have_two_power_supplies():
    for slug in ("switch-48-1u", "switch-48-poe-1u"):
        dt = device_type(slug)
        assert [n for t in dt.power_ports for n in t.names()] == ["PSU1", "PSU2"]
        assert sum(t.allocated_draw * t.count for t in dt.power_ports) == dt.allocated_draw


def test_a_panel_port_patched_to_a_switch_port():
    p = plant()
    cord = p.connect([("PP-1", "front", "1")], [("SW-1", "interface", "1")],
                     assembly=assembly("cat6a-8p8c-3m"))  # fmt: skip
    assert p.problems() == []
    assert cord.to_netbox()["b_terminations"] == [
        {"object_type": "dcim.interface", "device": "SW-1", "name": "1"}
    ]
    assert [str(s) for s in p.trace(Termination("SW-1", "interface", "1"))] == [
        "SW-1 interface 1", "PP-1 front 1", "PP-1 rear 1",
    ]  # fmt: skip


def test_a_duplex_uplink_crosses_to_the_fiber_panel():
    p = plant()
    p.connect([("FP-1", "front", "1"), ("FP-1", "front", "2")],
              [("SW-1", "interface", "uplink1")],
              assembly=assembly("lc-lc-duplex-om4-2m"))  # fmt: skip
    assert p.problems() == []
    uplink = Termination("SW-1", "interface", "uplink1")
    a, b, crossed = p.duplex(uplink, uplink, tx_position=1, rx_position=2)
    assert (str(a), str(b)) == ("FP-1 rear MPO 1.2", "FP-1 rear MPO 1.1")
    assert crossed


def test_interface_problems_are_named():
    p = plant()
    p.connect([("PP-1", "front", "2")], [("SW-1", "interface", "99")], type="cat6a")
    p.connect([("FP-1", "front", "3"), ("FP-1", "front", "4")],
              [("SW-1", "interface", "2")],
              assembly=assembly("lc-lc-duplex-om4-2m"))  # fmt: skip
    messages = [x.message for x in p.problems()]
    assert "Cable 1: SW-1 has no interface “99”." in messages
    assert any("does not fit SW-1 interface 2 (8p8c)" in m for m in messages)


def test_the_text_form_reads_a_switch_port_without_a_side():
    xc = parse(ROOM + "PP-1 1-2 to SW-1 1-2, cat6a, 1 m\nSW-1 47 to SRV-1 eth1, cat6a, 2 m\n")
    a = xc.plant.cables[0].b_terminations
    assert [str(t) for t in a] == ["SW-1 interface 1", "SW-1 interface 2"]
    text = describe(xc)
    assert "PP-1 1-2 to SW-1 interface 1-2, cat6a, 1 m" in text
    assert "SW-1 interface 47 to SRV-1 interface eth1" in text
    assert [str(t) for t in parse(text).plant.cables[1].a_terminations] == ["SW-1 interface 47"]


def test_the_text_form_names_a_missing_interface():
    found = diagnose(ROOM + "PP-1 1 to SW-1 60, cat6a\n")
    assert "SW-1 has no interface “60”." in str(found[0])


def test_elevations_draw_a_switchs_rj45_ports_and_cross_connects_reach_them():
    xc = parse(ROOM + "PP-1 1-4 to SW-1 1-4, cat6a, 1 m\n")
    svg = to_svg(elevation(xc.racks[0], ports=True))
    assert svg.count('data-device="SW-1"') == 53  # 48 ports, 4 uplink cages, management
    assert 'data-id="device-2-interface-port-mgmt"' in svg
    assert "Not drawn" not in xc.drawing().desc
    assert xc.drawing().desc.startswith("4 cable runs")
