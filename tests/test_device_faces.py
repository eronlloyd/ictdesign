"""Device faces as NetBox draws a rack, ports placed as switches place them (#625, D6 and D10)."""

import re

from ictdesign.cabling.patching import parse
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.racks import Device, Rack, device_type, elevation, rack_type


def rack(*devices) -> Rack:
    return Rack(rack_type("generic-4-post-42u"), list(devices))


def spot(svg: str, port_id: str) -> tuple[float, float]:
    """Where a port's placement is, from its transform in the SVG."""
    tag = re.search(rf'<use[^>]*data-id="{port_id}"[^>]*>', svg).group(0)
    x, y = re.search(r"translate\(([-\d.]+)[ ,]([-\d.]+)\)", tag).groups()
    return float(x), float(y)


def test_a_switch_shows_its_transceiver_cages():
    svg = to_svg(elevation(rack(Device(device_type("switch-48-1u"), 38, name="SW-1")),
                           faces=("front",), ports=True), interactive=True)  # fmt: skip
    assert svg.count('data-device="SW-1"') == 48 + 4 + 1
    assert 'data-id="device-0-interface-port-uplink4"' in svg
    assert "cage-sfp-plus" in svg


def test_switch_ports_are_numbered_down_each_column():
    svg = to_svg(elevation(rack(Device(device_type("switch-48-1u"), 38, name="SW-1")),
                           faces=("front",), ports=True), interactive=True)  # fmt: skip
    one, two, three = (spot(svg, f"device-0-interface-port-{n}") for n in (1, 2, 3))
    assert one[0] == two[0] and two[1] > one[1]  # 2 below 1
    assert three[0] > one[0] and three[1] == one[1]  # 3 beside 1
    up1, up2 = (
        spot(svg, "device-0-interface-port-uplink1"),
        spot(svg, "device-0-interface-port-uplink2"),
    )
    assert up1[0] == up2[0] and up2[1] > up1[1]


def test_panels_keep_numbering_along_the_row():
    svg = to_svg(elevation(rack(Device(device_type("patch-panel-48-2u"), 38, name="PP")),
                           faces=("front",), ports=True), interactive=True)  # fmt: skip
    one, two = spot(svg, "device-0-front-port-1"), spot(svg, "device-0-front-port-2")
    assert two[0] > one[0] and two[1] == one[1]


def test_the_far_side_of_a_full_depth_device_carries_its_own_name():
    svg = to_svg(elevation(rack(Device(device_type("server-2u"), 20, name="Host 1"))))
    assert "Behind:" not in svg and svg.count(">Host 1<") == 2


def test_see_through_outlines_half_depth_devices_with_their_rear_ports():
    r = rack(Device(device_type("fiber-enclosure-1u"), 40, name="FE-1"))
    plain = to_svg(elevation(r, faces=("rear",), ports=True), interactive=True)
    assert "FE-1" not in plain  # NetBox leaves a half-depth device's rear units free
    seen = to_svg(elevation(r, faces=("rear",), ports=True, see_through=True), interactive=True)
    assert 'data-id="device-0-rear-port-mpo-4"' in seen and ">FE-1<" in seen


def test_a_cross_connect_routes_an_uplink_to_its_cage():
    xc = parse("""rack A, generic-4-post-42u
U41 FP-1, fiber-enclosure-1u
U38 SW-1, switch-48-1u
FP-1 1-2 to SW-1 uplink1, lc-lc-duplex-om4-2m
""")
    assert xc.drawing().desc == "2 cable runs between 1 racks, front face."
