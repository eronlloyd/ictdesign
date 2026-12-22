import doctest

import pytest

from ictdesign.av import network
from ictdesign.av.network import NetworkError, ip_needs, poe_class, poe_ports, to_netbox
from ictdesign.av.signal import Device, Link, Port, SignalGraph


def _graph():
    lan = Port("LAN", "ethernet")
    return SignalGraph((
        Device("NET-1", "network-switch", (Port("1", "ethernet"), Port("2", "ethernet"),
                                           Port("3", "ethernet"))),
        Device("CAM-1", "camera", (lan, Port("USB", "usb")), room="A"),
        Device("SPK-1", "speaker", (lan,), room="B"),
        Device("SW-1", "switcher", (Port("OUT", "hdmi", "out"),)),
        Device("DISP-1", "display", (Port("IN", "hdmi", "in"),)),
    ), (Link("CAM-1", "LAN", "NET-1", "1", "ethernet-copper", 30),
        Link("NET-1", "2", "SPK-1", "LAN", "ethernet-copper", 70),
        Link("SW-1", "OUT", "DISP-1", "IN", "hdmi-aoc", 20)))  # fmt: skip


def test_doctests():
    assert doctest.testmod(network, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_poe_ports_from_either_end_and_overrides():
    ports = poe_ports(_graph(), "NET-1")
    assert [(p.name, p.pd_class, p.length_m) for p in ports] == [("CAM-1", 4, 30.0),
                                                                 ("SPK-1", 4, 70.0)]  # fmt: skip
    ports = poe_ports(_graph(), "NET-1", classes={"SPK-1": 6})
    assert ports[1].pd_class == 6
    assert poe_class("display") is None


def test_ip_needs_count_ethernet_devices_only():
    (n,) = ip_needs(_graph(), vlan=50)
    assert n.hosts == 3 and n.vlan == 50
    rooms = ip_needs(_graph(), vlan=50, by_room=True)
    assert [(r.name, r.hosts, r.vlan) for r in rooms] == [
        ("A/V Unassigned", 1, 50),
        ("A/V A", 1, 51),
        ("A/V B", 1, 52),
    ]
    with pytest.raises(NetworkError):
        ip_needs(SignalGraph((Device("X", "display"),)))


def test_netbox_cable_types_and_interfaces():
    nb = to_netbox(_graph(), site="Main Office")
    assert nb["sites"] == [{"name": "Main Office", "slug": "main-office"}]
    assert [c["type"] for c in nb["cables"]] == ["cat6a", "cat6a", "aoc"]
    usb = next(i for i in nb["interfaces"] if i["device"] == "CAM-1" and i["name"] == "USB")
    assert usb["type"] == "other" and usb["description"] == "usb"
    assert all(c["status"] == "planned" and c["length_unit"] == "m" for c in nb["cables"])
