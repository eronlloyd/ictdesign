"""The JSON API (#58): plain data in and out, problems an agent can act on, inputs capped."""

import doctest
import json

import pytest

from ictdesign import api

RACK = (
    "rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01-1, patch-panel-24-1u\nU40 SW, switch-48-1u"
)
CHANNEL = "equipment Switch, 2 × LC/UPC | lc-lc-duplex-os2-3m | equipment AP, 2 × LC/UPC"
XC = """
rack A, generic-4-post-42u
U40 FP-A1, fiber-enclosure-1u
U38 FP-A2, fiber-enclosure-1u
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
"""


def test_module_doctests():
    assert doctest.testmod(api).failed == 0


def every_result():
    yield api.lookup("assemblies", "lc")
    yield api.assembly("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m")
    yield api.channel(CHANNEL, preset="10gbase-lr")
    yield api.rack(RACK)
    yield api.cross_connect(XC)
    yield api.power_budget("10gbase-lr", 4.5)
    yield api.ip_plan("10.20.0.0/22", [{"name": "Staff", "hosts": 180}])
    yield api.ip_check([{"name": "A", "network": "10.0.0.0/24"}])
    yield api.render("assembly", "lc-lc-duplex-os2-3m")


def test_every_result_is_plain_json():
    for r in every_result():
        assert json.loads(json.dumps(r, allow_nan=False)) == r


def test_lookups():
    for table in api.TABLES:
        r = api.lookup(table, limit=3)
        assert r["count"] >= len(r["rows"]) and len(r["rows"]) <= 3
        assert all("slug" in row for row in r["rows"])
    assert api.lookup("device-types", "switch 48")["rows"][0]["slug"] == "switch-48-1u"
    with pytest.raises(api.ApiError, match="the tables are"):
        api.lookup("nope")


def test_a_line_that_does_not_read_says_where_and_how_to_fix_it():
    r = api.assembly("2 × LC/APC → 2 × LC/UPC, OM4, 2 m")
    (p,) = r["problems"]
    assert not r["ok"] and p["kind"] == "line" and "APC" in p["message"]
    assert p["text"][p["span"][0] : p["span"][1]] == "2 × LC/APC"
    r = api.rack(RACK.replace("U40 SW", "U42 SW"))
    assert not r["ok"] and r["problems"][0]["line"] == 3


def test_assembly_and_hybrid():
    r = api.assembly("2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B")
    assert r["ok"] and [row["type"] for row in r["netbox"]] == ["smf-os2", "power"]
    assert ["Power conductors", r["spec"][-2][1]] in r["spec"]


def test_channel_loss_and_budget():
    r = api.channel(CHANNEL, wavelengths_nm=[1310], preset="10gbase-lr")
    assert r["ok"] and r["loss"][0]["wavelength_nm"] == 1310
    assert r["budget"]["passes"] and r["budget"]["wavelength_nm"] == 1310
    bad = api.power_budget("10gbase-lr", 30)
    assert not bad["ok"] and bad["problems"][0]["kind"] == "budget"


def test_rack_cross_connect_and_ip():
    r = api.rack(RACK)
    assert r["ok"] and r["u_total"] == 42 and len(r["devices"]) == 2
    x = api.cross_connect(XC)
    assert x["ok"] and x["racks"] == ["A"] and len(x["cables"]) == 1
    plan = api.ip_plan("10.20.0.0/22", [{"name": "Staff", "hosts": 180, "vlan": 10},
                                        {"name": "Voice", "hosts": 90, "vlan": 20}])  # fmt: skip
    assert plan["ok"] and [s["name"] for s in plan["subnets"]] == ["Staff", "Voice"]
    over = api.ip_check([{"name": "A", "network": "10.0.0.0/24"},
                         {"name": "B", "network": "10.0.0.128/25"}])  # fmt: skip
    assert not over["ok"] and over["problems"][0]["kind"] == "overlap"
    assert not api.ip_plan("10.0.0.0/30", [{"name": "Big", "hosts": 500}])["ok"]


def test_renders():
    for kind, text in (("assembly", "lc-lc-duplex-os2-3m"), ("channel", CHANNEL),
                       ("rack", RACK), ("cross-connect", XC)):  # fmt: skip
        r = api.render(kind, text)
        assert r["ok"] and r["svg"].startswith("<svg"), kind
    r = api.render("rack", RACK.replace("U40 SW", "U42 SW"))
    assert not r["ok"] and "svg" not in r and r["problems"][0]["kind"] == "line"
    with pytest.raises(api.ApiError, match="the drawings are"):
        api.render("hall", RACK)


def test_inputs_are_capped():
    with pytest.raises(api.ApiError, match="limit"):
        api.rack("x" * (api.MAX_TEXT_CHARS + 1))
    with pytest.raises(api.ApiError, match="limit"):
        api.ip_check([{"name": "A", "network": "10.0.0.0/24"}] * (api.MAX_ITEMS + 1))
    with pytest.raises(api.ApiError, match="text"):
        api.channel(42)  # type: ignore[arg-type]
