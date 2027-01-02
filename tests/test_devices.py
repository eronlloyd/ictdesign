"""Devices at outlets, access points, switches and the PoE budget (#571 step 4)."""

import doctest

import pytest

from ictdesign.cabling import devices
from ictdesign.cabling.devices import (
    KINDS,
    AccessSwitch,
    Device,
    DeviceError,
    DeviceType,
    check,
    check_networks,
    device_type,
    device_types,
    networks,
    poe_budget,
    poe_schedule,
    poe_table,
    schedule,
    schedule_csv,
    schedule_table,
    services,
)
from ictdesign.cabling.horizontal import Jack, Outlet, links
from ictdesign.draw.svg import to_svg
from ictdesign.network.wireless import wifi
from ictdesign.network.wireless.wifi import AccessPoint, AccessPointType, Radio
from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type


def _layout(budget_w: float = 370.0, pse: str = "Type 4") -> Layout:
    tr = Space("telecommunications-room", "TR-2", rect(8000, 0, 2000, 3000))
    office = Space("work-area", "Office 201", rect(0, 0, 8000, 6000))
    lay = Layout(Floor("Level 2", rect(0, 0, 10000, 6000)), spaces=[tr, office])
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 8500, 500, space=tr)
    lay.outlets += [
        Outlet("2-001", 1000, 100, served_from="TR-2",
               jacks=(Jack(link="2TR.A01-35:01"), Jack(link="2TR.A01-35:02"))),
        Outlet("2-AP1", 4000, 3000, faceplate="2-port-ceiling", use="wireless", served_from="TR-2",
               jacks=(Jack(link="2TR.A01-35:03"), Jack(link="2TR.A01-35:04"))),
    ]  # fmt: skip
    lay.switches.append(AccessSwitch("SW1", rack="A01", budget_w=budget_w, pse=pse))
    return lay


def _kinds(lay: Layout) -> list[str]:
    return [p.kind for p in check(lay)]


def test_types_come_from_the_data_with_access_points():
    assert {t.kind for t in device_types()} <= set(KINDS)
    assert device_type("ip-phone").pd_class == 2
    assert device_type("workstation").poe is False
    assert isinstance(device_type("wifi7-tri-band"), AccessPointType)
    assert [t.kind for t in device_types("ap")] == ["ap"] * len(wifi.access_point_types())
    with pytest.raises(DeviceError, match="Unknown device type"):
        device_type("toaster")


def test_access_point_types_have_wifi_radios():
    t = wifi.access_point_type("wifi7-tri-band")
    assert t.standard == "IEEE 802.11be" and t.ports == 2
    assert [r.ghz for r in t.radios] == ["2.4", "5", "6"]
    assert t.radios[1].eirp_dbm == 25.0
    with pytest.raises(DeviceError, match="Wi-Fi band"):
        Radio("band-14")
    with pytest.raises(DeviceError, match="no radios"):
        AccessPointType("x", "X", "ap")
    with pytest.raises(DeviceError, match="Unknown access point type"):
        wifi.access_point_type("nope")


def test_a_device_refuses_bad_inputs():
    with pytest.raises(DeviceError, match="needs a tag"):
        Device("", 0, 0)
    with pytest.raises(DeviceError, match="count from 1"):
        Device("D", 0, 0, jacks=(0,))
    with pytest.raises(DeviceError, match="twice"):
        Device("D", 0, 0, jacks=(1, 1))
    with pytest.raises(DeviceError, match="isn't an access point type"):
        AccessPoint("AP", 0, 0, type="ip-phone")
    with pytest.raises(DeviceError, match="kind"):
        DeviceType("x", "X", kind="toaster")


def test_a_device_draws_its_own_its_types_or_its_classes_most():
    mine = DeviceType("my-cam", "My camera", "camera", pd_class=3)
    assert Device("C", 0, 0, type=mine).power_w == 13.0
    assert Device("C", 0, 0, type="camera-fixed").power_w == 10.0
    assert Device("C", 0, 0, type="camera-fixed", draw_w=7.5).power_w == 7.5
    assert Device("W", 0, 0).power_w is None


def test_services_patch_devices_to_free_ports_in_the_panels_rack():
    lay = _layout()
    lay.devices += [
        AccessPoint("AP-1", 4000, 3200, type="wifi7-tri-band", outlet="2-AP1", jacks=(1, 2)),
        Device("PH-1", 1000, 600, type="ip-phone", outlet="2-001", jacks=(2,)),
        Device("WS-1", 1000, 600, outlet="2-001", switch="SW1", switch_port=1),
    ]
    got = [(s.device, s.jack, s.switch, s.switch_port, s.powered) for s in services(lay)]
    assert got == [("AP-1", 1, "SW1", 2, True), ("AP-1", 2, "SW1", 3, False),
                   ("PH-1", 2, "SW1", 4, True), ("WS-1", 1, "SW1", 1, False)]  # fmt: skip
    lengths = {(lk.outlet, lk.jack): lk.length_m for lk in links(lay)}
    assert services(lay)[0].length_m == lengths["2-AP1", 1]
    assert check(lay) == []


def test_poe_budget_follows_the_models_link_lengths():
    lay = _layout()
    lay.devices.append(AccessPoint("AP-1", 4000, 3200, type="wifi6e-tri-band", outlet="2-AP1"))
    b = poe_budget(lay)["SW1"]
    assert b.demand_w == 45.0  # class 5 reserves 45 W
    [p] = b.ports
    assert p.port.length_m == services(lay)[0].length_m
    assert poe_budget(lay, method="draw")["SW1"].demand_w < 45.0
    [row] = poe_schedule(lay)
    assert row[:5] == ("SW1", "A01", "Type 4", 1, 48)
    assert "45 W" in str(poe_table(lay).rows)


def test_check_finds_outlet_jack_and_port_mistakes():
    lay = _layout()
    lay.devices += [
        Device("A", 0, 0),
        Device("B", 0, 0, outlet="nope"),
        Device("C", 0, 0, outlet="2-001", jacks=(3,)),
        Device("D", 0, 0, outlet="2-001"),
        Device("E", 0, 0, outlet="2-001"),
        AccessPoint("F", 0, 0, type="wifi7-tri-band", outlet="2-AP1"),
        Device("G", 0, 0, outlet="2-AP1", jacks=(2,)),
    ]
    assert _kinds(lay) == ["outlet", "outlet", "jack", "jack", "ports", "use"]


def test_check_finds_switch_problems_and_an_over_budget_switch():
    lay = _layout(budget_w=30, pse="Type 2")
    lay.devices += [
        AccessPoint("AP-1", 0, 0, type="wifi6e-tri-band", outlet="2-AP1"),
        Device("PH-1", 0, 0, type="ip-phone", outlet="2-001"),
        Device("X", 0, 0, outlet="2-001", jacks=(2,), switch="SW9"),
    ]
    lay.switches.append(AccessSwitch("SW2", rack="B07", ports=1))
    problems = check(lay)
    assert [p.kind for p in problems] == ["switch", "pse", "switch", "budget"]
    assert "class 5" in problems[1].message and "denied" not in problems[3].message
    assert "AP-1" in problems[3].message


def test_a_full_switch_or_a_taken_port_is_found():
    lay = _layout()
    lay.switches[0] = AccessSwitch("SW1", rack="A01", ports=1)
    lay.devices += [
        Device("A", 0, 0, outlet="2-001"),
        Device("B", 0, 0, outlet="2-001", jacks=(2,)),
    ]
    assert _kinds(lay) == ["switch"]
    lay.switches[0] = AccessSwitch("SW1", rack="A01", ports=4)
    lay.devices[1] = Device("B", 0, 0, outlet="2-001", jacks=(2,), switch="SW1", switch_port=1)
    lay.devices[0] = Device("A", 0, 0, outlet="2-001", switch="SW1", switch_port=1)
    assert _kinds(lay) == ["switch-port"]


def test_schedules_list_devices_and_access_points():
    lay = _layout()
    lay.devices += [
        AccessPoint("AP-1", 4000, 3200, type="wifi6e-tri-band", outlet="2-AP1"),
        Device("PH-1", 1000, 600, type="ip-phone", outlet="2-001"),
    ]
    assert [r[0] for r in schedule(lay)] == ["AP-1", "PH-1"]
    assert schedule(lay, kinds=("phone",))[0][-2:] == (2, "5")
    assert schedule_csv(lay).splitlines()[0].startswith("Id,Tag,Type,Kind")
    assert len(schedule_table(lay).rows) == 2
    [ap] = wifi.schedule(lay)
    assert ap[2:7] == ("IEEE 802.11ax", "2.4/5/6", "2x2, 4x4, 2x2", "Office 201", 3000)
    assert ap[9] == "SW1:1"
    assert wifi.schedule_csv(lay).count("\n") == 2
    assert wifi.schedule_table(lay).rows[0][2] == "2.4/5/6 GHz"


def test_floor_plan_draws_devices_and_flags_problems():
    lay = _layout(budget_w=10)
    lay.devices += [
        AccessPoint("AP-1", 4000, 3600, type="wifi6e-tri-band", outlet="2-AP1"),
        Device("PH-1", 1000, 900, type="ip-phone", outlet="2-001"),
    ]
    svg = to_svg(floor_plan(lay))
    assert ">AP</text>" in svg and ">T</text>" in svg and "AP-1 · Wi-Fi 6E" in svg
    assert 'stroke="#d03b3b"' in svg
    assert "AP-1 · " not in to_svg(floor_plan(lay, devices=False))


def test_the_module_examples_run():
    assert doctest.testmod(devices).failed == 0


def _networked(**switch) -> Layout:
    """Two phones on the two jacks of outlet 2-001, the second on its own network."""
    lay = _layout()
    lay.switches[0] = AccessSwitch("SW1", rack="A01", ports=4, budget_w=370, **switch)
    lay.devices += [
        Device("PH-1", 1000, 600, type="ip-phone", outlet="2-001", network="Phones"),
        Device("PC-1", 1500, 600, outlet="2-001", jacks=(2,), network="Public PCs"),
    ]
    return lay


def test_a_device_takes_a_port_of_its_own_network():
    lay = _networked(network="Phones", port_networks={3: "Public PCs", 4: "Cameras"})
    assert [(s.device, s.switch_port) for s in services(lay)] == [("PH-1", 1), ("PC-1", 3)]
    assert check(lay) == []
    # ports that say nothing serve any device, and so does a device that says nothing
    lay.switches[0] = AccessSwitch("SW1", rack="A01", budget_w=370)
    assert [s.switch_port for s in services(lay)] == [1, 2]
    lay.switches[0].network = "Phones"
    lay.devices[1].network = ""
    assert [s.switch_port for s in services(lay)] == [1, 2]
    assert check(lay) == []


def test_a_device_on_the_wrong_network_or_with_no_port_for_it_is_found():
    lay = _networked(network="Phones")
    [p] = check(lay)
    assert (p.kind, p.refs) == ("switch", ("PC-1",))
    assert "no switch with a free port for the network Public PCs" in p.message
    lay.devices[1].switch = "SW1"
    [p] = check(lay)
    assert p.message == "Switch SW1 has no free port for the network Public PCs, which PC-1 is on."
    lay.devices[1].switch_port = 2
    [p] = check(lay)
    assert (p.kind, p.refs, p.severity) == ("network", ("SW1", "PC-1"), "error")
    assert p.message.endswith("network Public PCs, but port 2 of SW1 is on Phones.")
    with pytest.raises(DeviceError, match="port 5 can't be"):
        AccessSwitch("SW1", rack="A01", ports=4, port_networks={5: "Phones"})


def test_networks_are_checked_against_an_address_plan():
    from ictdesign.network.ipam import Need, allocate

    lay = _networked(port_networks={4: "Cameras"})
    lay.devices.append(Device("CAM-1", 4000, 3000, type="camera-fixed"))
    assert networks(lay) == {"": ["CAM-1"], "Phones": ["PH-1"], "Public PCs": ["PC-1"]}
    plan = allocate("10.1.0.0/24", [Need("Phones", hosts=8), Need("Staff", hosts=8)])
    assert [(p.severity, p.refs) for p in check_networks(lay, plan)] == [
        ("warning", ("CAM-1",)),
        ("error", ("PC-1",)),
        ("error", ("SW1",)),
    ]
    # a /30 has two addresses, and the router takes one
    lay.devices[1].network = "Phones"
    small = allocate("10.1.0.0/24", [Need("Phones", prefixlen=30), Need("Cameras", hosts=4)])
    found = [p.message for p in check_networks(lay, small) if p.severity == "error"]
    assert found == [
        "2 devices are on the network Phones, and its subnet 10.1.0.8/30 has addresses for 1."
    ]


def test_a_network_is_kept_in_the_record_and_on_the_plan():
    from ictdesign import serialize
    from ictdesign.spaces.attributes import attributes

    lay = _networked(network="Phones", port_networks={3: "Public PCs"})
    again = serialize.loads(serialize.dumps(lay))
    assert again.switches[0].port_networks == {3: "Public PCs"}
    assert [d.network for d in again.devices] == ["Phones", "Public PCs"]
    assert {r["network"] for r in attributes(lay).values() if "network" in r} == {
        "Phones", "Public PCs"}  # fmt: skip
    assert "Public PCs" in to_svg(floor_plan(lay))
