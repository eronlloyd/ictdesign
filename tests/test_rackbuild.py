import doctest

import pytest

from ictdesign.cabling.build import BuildError
from ictdesign.spaces import rackbuild
from ictdesign.spaces.rackbuild import Mount, RackBuild, describe, diagnose, parse
from ictdesign.spaces.racks import (
    Device,
    DeviceType,
    device_type,
    elevation,
    rack_report,
    rack_type,
)

A01 = """rack A01, generic-cabinet-42u-600x1070, power 5 kW
U42 PP-A01-1, patch-panel-24-1u
U41 cable-manager-1u
U40 SW-A01-1, switch-48-1u
U20 server-2u
U10 rear UPS-A01, ups-2u
0U PDU-A01-L, pdu-1u"""


def test_module_doctests():
    assert doctest.testmod(rackbuild).failed == 0


def test_text_round_trips():
    rack = parse(A01)
    assert describe(rack) == A01
    assert parse(describe(rack)) == rack
    assert rack.power_budget_w == 5000 and rack.rack_type == rack_type(
        "generic-cabinet-42u-600x1070"
    )
    ups = rack.devices[4]
    assert (ups.position, ups.face, ups.name) == (10, "rear", "UPS-A01")
    assert rack.devices[5].position is None
    assert rack_report(rack).passes


def test_names_types_and_spellings():
    rack = parse("""
    # a comment
    rack generic-4-post-42u, power 3800 W
    u20.5 "Web, 1", server-1u | unracked pdu-1u
    """)
    assert rack.name == "" and rack.power_budget_w == 3800
    assert rack.devices[0].position == 20.5 and rack.devices[0].name == "Web, 1"
    assert rack.devices[1].position is None
    assert describe(rack) == ('rack generic-4-post-42u, power 3.8 kW\n'
                              'U20.5 "Web, 1", server-1u\n0U pdu-1u')  # fmt: skip


@pytest.mark.parametrize(
    ("text", "line", "message", "hint"),
    [
        ("rack generic-cabinet-42u", 1, "not a rack type", "Did you mean generic-cabinet-42u"),
        ("U42 patch-panel-24-1u", 1, "starts with its rack line", "rack A01"),
        ("rack generic-4-post-42u | 42 server-1u", 2, "not a position", "U20"),
        ("rack generic-4-post-42u | U42 switch-48", 2, "not a device type", "switch-48-1u"),
        ("rack generic-4-post-42u, power 5 VA", 1, "not a power budget", "kW"),
        ("rack generic-4-post-42u | U42 a, b, c", 2, "A device line", "U40 SW-A01-1"),
        ("", 0, "needs its rack line", "rack A01"),
    ],
)
def test_line_errors(text, line, message, hint):
    (e,) = diagnose(text)
    assert getattr(e, "line", 0) == line and message in e.message and hint in e.hint


def test_every_line_that_does_not_read_is_listed():
    found = diagnose("rack generic-4-post-42u | U1 swtch-48-1u | 3 server-1u | U5 server-1u")
    assert [e.line for e in found] == [2, 3]


def test_check_problems_point_at_the_device_line():
    (e,) = diagnose("rack generic-4-post-42u | U42 server-2u")
    assert e.line == 2 and e.kind == "range" and "does not fit" in e.message
    assert e.span == (0, 3)
    with pytest.raises(BuildError, match=r"Line 3: .* overlaps"):
        parse("rack generic-4-post-42u | U20 server-2u | U21 server-1u")
    (e,) = diagnose("rack generic-4-post-42u, power 100 W | U20 switch-48-poe-1u")
    assert e.kind == "power" and e.line == 1 and e.message.startswith("Rack: ")


def test_airflow_warnings_are_listed_but_not_refused():
    text = "rack generic-4-post-42u | U20 server-1u | U22 server-1u | U24 rear server-1u"
    found = diagnose(text)
    assert [e.kind for e in found] == ["airflow"]
    assert len(parse(text).devices) == 3


def test_rack_build_mounts_device_by_device():
    with RackBuild("A01", "generic-cabinet-42u-600x1070", power_budget_w=5000) as r:
        r += Mount("patch-panel-24-1u").at(42).named("PP-A01-1")
        r += "U41 cable-manager-1u"
        r += Mount("switch-48-1u").at(40).named("SW-A01-1")
        r += Device(device_type("server-2u"), 20)
        r += Mount("ups-2u").at(10).rear().named("UPS-A01")
        r += Mount("pdu-1u").named("PDU-A01-L")
    assert r.rack() == parse(A01)
    assert str(r) == A01


def test_rack_build_errors():
    with pytest.raises(BuildError, match="not a device type"):
        Mount("server-3u")
    with pytest.raises(BuildError, match=r"Line 1: .* not a rack type"):
        RackBuild("A01", "cabinet")
    r = RackBuild("A01", "generic-4-post-42u")
    with pytest.raises(BuildError, match=r"Line 2: .* not a position"):
        r += "42 server-1u"
    r += Mount("server-2u").at(20)
    r += Mount("server-1u").at(21)
    with pytest.raises(BuildError, match="overlaps"):
        r.rack()


def test_custom_device_types_stay_data():
    custom = Device(DeviceType("Custom box", 1, slug="custom-box"), 5)
    r = RackBuild("", "generic-4-post-42u")
    r += custom
    assert r.rack().devices == [custom]
    with pytest.raises(BuildError, match="not a generic device type"):
        str(r)


def test_the_parsed_rack_draws():
    from ictdesign.draw.svg import to_svg

    assert "PP-A01-1" in to_svg(elevation(parse(A01)))


# --- custom device types (type lines) ---------------------------------------------------------

CUSTOM = """rack A01, generic-cabinet-42u-600x1070, power 2 kW
type web-2u, 2U, full depth, 18 kg, 450 W, max 600 W, front-to-rear, role server, model "Web server"
type shelf-1u-custom, 1U, half depth, 4 kg
U20 Web-1, web-2u
U10 shelf-1u-custom
U22 Web-2, web-2u"""


def test_type_lines_make_device_types():
    rack = parse(CUSTOM)
    dt = rack.devices[0].device_type
    assert (dt.model, dt.slug, dt.u_height, dt.is_full_depth) == ("Web server", "web-2u", 2, True)
    assert (dt.weight_kg, dt.allocated_draw, dt.maximum_draw) == (18.0, 450.0, 600.0)
    assert (dt.airflow, dt.role.slug, dt.source) == ("front-to-rear", "server",
                                                       rackbuild.CUSTOM_SOURCE)  # fmt: skip
    assert rack.devices[2].device_type is dt
    assert rack_report(rack).allocated_w == 900.0  # 2 × 450 W; the shelf draws none


def test_type_lines_round_trip_and_come_first():
    rack = parse(CUSTOM)
    text = describe(rack)
    assert parse(text) == rack
    lines = text.splitlines()
    assert [ln.split(",")[0] for ln in lines[1:3]] == ["type web-2u", "type shelf-1u-custom"]
    assert lines[3] == "U20 Web-1, web-2u"


def test_type_line_in_pounds_is_kept_in_kilograms():
    rack = parse("rack generic-cabinet-42u-600x1070 | type x, 1U, 10 lb | U3 x")
    assert rack.devices[0].device_type.weight_kg == pytest.approx(4.536)


def test_problems_point_at_device_lines_past_type_lines():
    text = CUSTOM.replace("U22 Web-2", "U21 Web-2")
    found = diagnose(text)
    assert found[0].line == 6 and found[0].kind == "overlap"


@pytest.mark.parametrize(("line", "words"), [
    ("type server-2u, 2U", "already a catalog device type"),
    ("type x, 18 kg", "needs the type's height"),
    ("type x, 2U, blue", "not something a type line takes"),
    ("type x, 2U, role chef", "not a device role"),
    ("type X Y, 2U", "starts with the type's slug"),
])  # fmt: skip
def test_bad_type_lines(line, words):
    found = diagnose(f"rack generic-cabinet-42u-600x1070\n{line}")
    assert found and words in found[0].message and found[0].line == 2


def test_type_written_twice():
    found = diagnose("rack generic-cabinet-42u-600x1070 | type x, 1U | type x, 2U")
    assert "written twice" in found[0].message and found[0].line == 3


def test_unknown_device_type_hints_at_a_type_line():
    found = diagnose("rack generic-cabinet-42u-600x1070 | U3 nothing-like-it")
    assert "type line" in found[0].hint
