"""The JSON API (#58): plain data in and out, problems an agent can act on, inputs capped."""

import doctest
import importlib
import io
import json
import math

import pytest

from ictdesign import api, cli

RACK = (
    "rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01-1, patch-panel-24-1u\nU40 SW, switch-48-1u"
)
CAT6A = {"cable_type": "cat6a", "count": 42}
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
    yield api.conduit([CAT6A])
    yield api.tray([CAT6A], 304.8)
    yield api.poe(370, [{"pd_class": 4}])
    yield api.ups([7500], 10)
    yield api.find("conduit fill")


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


@pytest.fixture
def hall():
    return api.hall_example()


def test_a_hall_plan_says_what_the_command_says(hall, tmp_path):
    from ictdesign.planning.floor.hall_file import write_example

    path, _ = write_example(tmp_path / "hall")
    out = io.StringIO()
    assert cli.main(["hall-plan", str(path), "--json", "--quiet"], out=out) == 0
    said, r = json.loads(out.getvalue()), api.hall_plan(hall["hall"], hall["rules"])
    assert (r["ok"], r["finished"], r["problems"]) == (True, True, [])
    assert "svg" not in r
    for key in ("layouts", "notes", "most_pods_possible", "plans_broken", "search"):
        if key == "layouts":  # the widths are in the command's handoff instead
            widths = [(x.pop("aisles_mm"), x.pop("corridors_mm")) for x in r[key]]
            assert widths[0] == ([1829], [1830])
        assert r[key] == said[key], key
    tray = r["assumed"][0]
    assert tray["ask"] == "telecom designer" and {"what", "value", "unit", "source"} < {*tray}


def test_a_hall_plan_reads_no_files(hall, tmp_path):
    rules = tmp_path / "rules.toml"
    rules.write_text(hall["rules"])
    elsewhere = hall["hall"].replace('"rules.toml"', json.dumps(str(rules)), 1)
    r = api.hall_plan(elsewhere, "")  # the rules are those sent, not the file's
    assert not r["ok"]
    r = api.hall_plan(hall["hall"], f"extends = {json.dumps(str(rules))}\n")
    assert "extend a file" in r["problems"][0]["message"]


def test_a_hall_plan_that_cannot_be_says_why(hall):
    r = api.hall_plan(hall["hall"].replace("width_mm = 26000", "width_mm = 3000", 1), hall["rules"])
    assert not r["ok"]
    assert "can't hold a pod" in r["problems"][0]["message"]
    r = api.hall_plan(hall["hall"].replace("[pods]", "[pots]"), hall["rules"])
    assert "pots" in r["problems"][0]["message"]
    with pytest.raises(api.ApiError, match="limit is 150 m"):
        api.hall_plan(hall["hall"].replace("50000", "150001"), hall["rules"])


def test_a_hall_plan_keeps_to_its_time(hall, monkeypatch):
    monkeypatch.setattr(api, "SEARCH_SECONDS", 0)
    r = api.hall_plan(hall["hall"], hall["rules"])
    assert (r["ok"], r["finished"], r["layouts"]) == (False, False, [])
    assert "ictutils hall-plan" in r["problems"][0]["message"]


def test_a_large_plan_is_not_drawn(hall, monkeypatch):
    monkeypatch.setattr(api, "MAX_HALL_RACKS", 10)
    r = api.hall_plan(hall["hall"], hall["rules"], svg=True)
    assert r["ok"]
    assert "svg" not in r
    assert r["problems"][0]["severity"] == "warning"


def test_inputs_are_capped():
    with pytest.raises(api.ApiError, match="limit"):
        api.rack("x" * (api.MAX_TEXT_CHARS + 1))
    with pytest.raises(api.ApiError, match="limit"):
        api.ip_check([{"name": "A", "network": "10.0.0.0/24"}] * (api.MAX_ITEMS + 1))
    with pytest.raises(api.ApiError, match="text"):
        api.channel(42)  # type: ignore[arg-type]


def test_a_conduit_and_the_smallest_that_takes_the_cables():
    smallest = api.conduit([CAT6A])
    assert smallest["ok"] and smallest["size"] == smallest["smallest_size"] == 78
    # By hand: 42 circles of 0.300 in over the 8.846 sq in of a 3 in EMT (NEC Chapter 9, Table 4)
    assert smallest["fill_pct"] == round(42 * math.pi / 4 * 0.3**2 / 8.846 * 100, 1)
    small = api.conduit([CAT6A], size=53)
    assert not small["ok"] and "smallest that takes them is 78" in small["problems"][0]["message"]
    none = api.conduit([{**CAT6A, "count": 4000}])
    assert none["smallest_size"] is None and "share them" in none["problems"][0]["message"]
    own = api.conduit([{"od_mm": 7.62, "count": 42}], "rmc")
    assert own["label"] == "Rigid metal conduit (RMC)"


def test_a_tray_warns_over_the_target_and_fails_over_the_limit():
    over_target = api.tray([{**CAT6A, "count": 200}], 304.8)
    assert over_target["ok"] and over_target["problems"][0]["severity"] == "warning"
    full = api.tray([{**CAT6A, "count": 400}], 304.8)
    assert not full["ok"] and full["fill_pct"] > full["limit_pct"]
    assert api.tray([{**CAT6A, "count": 400}], full["narrowest_width_mm"])["fill_pct"] <= 50
    assert api.tray([{**CAT6A, "count": 200}], 304.8, standard="nec")["problems"] == []
    heavy = api.tray([{"od_mm": 20, "count": 40, "weight_kg_per_m": 7}], 609.6)
    assert [p["kind"] for p in heavy["problems"]] == ["load"]
    assert " kg/m" in heavy["problems"][0]["message"]


def test_poe_denies_the_lowest_priority_first():
    r = api.poe(740, [{"name": "AP", "count": 9, "pd_class": 6, "priority": 1},
                      {"name": "Camera", "count": 16, "pd_class": 4}])  # fmt: skip
    assert r["demand_w"] == 9 * 60 + 16 * 30 == 1020
    assert r["denied_count"] == 10 and all(d.startswith("Camera") for d in r["denied"])
    assert api.poe(740, [{"pd_class": 4}])["ok"]
    drawn = api.poe(740, [{"draw_w": 20, "length_m": 50}], method="draw")
    assert 20 < drawn["demand_w"] < 30


def test_a_ups_gives_no_heat_or_runtime_it_has_no_data_for():
    bare = api.ups([6000, 1500], 10)
    assert bare["ok"] and bare["heat_w"] is None and bare["runtime_min"] is None
    battery = {"cells": 40, "strings": 2, "minutes": [5, 10, 15, 30, 60],
               "watts_per_cell": [420, 290, 225, 140, 80], "end_v_per_cell": 1.75}  # fmt: skip
    held = api.ups([7500], 10, battery=battery, efficiency=[[0.5, 0.945], [1, 0.95]],
                   runtime_target_min=15)  # fmt: skip
    assert held["ok"] and held["runtime_aged_min"] == 35
    assert not api.ups([7500], 10, runtime_target_min=15)["ok"]
    over = api.ups([160_000], 50, modules=4, redundancy="N+1")
    assert "usable capacity is 150 kW" in over["problems"][0]["message"]


@pytest.mark.parametrize(
    ("call", "says"),
    [
        (lambda: api.conduit([]), "at least one cable"),
        (lambda: api.conduit([{"cables": 4}]), "cables[0] takes cable_type"),
        (lambda: api.conduit([{"count": 4}]), "either a cable_type"),
        (lambda: api.conduit([{**CAT6A, "count": 2.5}]), "whole number"),
        (lambda: api.conduit([{"od_mm": "7", "count": 2}]), "is a number"),
        (lambda: api.conduit([CAT6A], "steel"), "the types are emt"),
        (lambda: api.conduit([CAT6A], size=2), "designators are 16, 21"),
        (lambda: api.tray([CAT6A], 304.8, tray="wire"), "the types are ladder"),
        (lambda: api.tray([CAT6A], "12"), "width_mm is a number"),
        (lambda: api.tray([CAT6A], 304.8, standard="iso"), "use nec or tia"),
        (lambda: api.poe(370, [{"watts": 3}]), "not watts"),
        (lambda: api.poe(370, ["AP"]), "is an object"),
        (lambda: api.poe(370, [{"name": "AP"}]), "give a power class or a draw"),
        (lambda: api.poe(370, [{"pd_class": 4}], method="lldp"), "class or draw"),
        (lambda: api.ups([], 10), "Give the loads"),
        (lambda: api.ups([10], 10, efficiency=[0.95]), "is a pair"),
        (lambda: api.ups([10], 10, battery={"cells": 40}), "battery needs minutes"),
        (lambda: api.ups([10], 10, redundancy="N+3"), "not a redundancy"),
    ],
)
def test_a_wrong_argument_says_what_to_give(call, says):
    r = call()
    assert not r["ok"] and says in r["problems"][0]["message"]


def test_find_gives_what_can_be_imported():
    found = api.find("conduit fill", 50)["found"]
    made = next(f for f in found if f["import"].endswith("pathways.conduit import calculate"))
    assert made["level"] == "stable" and made["signature"].startswith("calculate(conduit_slug")
    assert made["docs"].endswith(
        "/reference/pathways/conduit/index.md#ictdesign.pathways.conduit.calculate"
    )
    for f in found:
        module, name = f["import"].removeprefix("from ").split(" import ")
        assert hasattr(importlib.import_module(module), name)
    assert len(api.find("rack", 3)["found"]) == 3
    assert api.find("zzzz")["found"] == []
    with pytest.raises(api.ApiError, match="Say what to find"):
        api.find("  ")
