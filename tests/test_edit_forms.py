"""The forms of the edits an agent sends match the functions, and a hint is a line that works."""

import json
from inspect import Parameter, signature

import pytest

from ictdesign import api, design, mcp
from ictdesign._edit_forms import DESIGN, LAYOUT, hint
from ictdesign.spaces import layout_edits

RACK = {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u"}


def edits(forms):
    return [{"op": op, **form.example} for op, form in forms.items()]


@pytest.mark.parametrize(("forms", "functions"), [
    (DESIGN, {op: getattr(design, op.replace("-", "_")) for op in api.EDITS}),
    (LAYOUT, layout_edits.EDITS),
])  # fmt: skip
def test_a_form_has_the_keys_its_function_takes(forms, functions):
    assert set(forms) == set(functions)
    for op, form in forms.items():
        takes = [*signature(functions[op]).parameters.values()][1:]
        named = [p for p in takes if p.kind != Parameter.VAR_KEYWORD]
        assert set(form.fields) == {p.name for p in named}, op
        assert set(form.needs) == {p.name for p in named if p.default is p.empty}, op
        assert form.open == (len(named) < len(takes)), op


def test_every_example_applies_and_is_in_the_guide():
    done = api.design_edit(None, edits(DESIGN))
    assert done["applied"] == len(DESIGN)
    some = api.design_edit(None, edits(DESIGN)[:5])
    assert some["ok"] and len(some["design"]["cables"]) == 1
    assert api.layout_edit(None, edits(LAYOUT))["applied"] == len(LAYOUT)
    for edit in edits(DESIGN) + edits(LAYOUT):
        assert json.dumps(edit) in mcp.GUIDE


@pytest.mark.parametrize(("edit", "message"), [
    ({"op": "place", "rack": "A"}, "place needs device_type, position."),
    ({"op": "place", "rack": "A", "device_type": "server-1u", "unit": 4}, "place needs position."),
    ({"op": "place", "rack": "A", "device_type": "server-1u", "position": "U4"},
     'place: position is a number or null, not "U4".'),
    ({"op": "place", "rack": "A", "device_type": "server-1u", "position": 4, "face": "side"},
     'place: face is front or rear, not "side".'),
    ({"op": "add_rack", "name": "B"}, "An edit is an object with an op"),
    ({"op": "add-rack", "name": "B", "rack_type": "generic-4-post-42u", "power_budget_w": "5 kW"},
     "add-rack: power_budget_w is a number or null"),
    ({"op": "add-space", "name": "TR", "size": 3}, "add-space takes name, kind, not size."),
])  # fmt: skip
def test_a_hint_is_an_edit_that_works(edit, message):
    (p,) = api.design_edit(None, [RACK, edit])["problems"]
    assert p["message"].startswith(message) and p["path"] == "edits[1]"
    fixed = json.loads(p["hint"][p["hint"].index("{") :])
    assert api.design_edit(None, [RACK, fixed])["applied"] == 2
    assert fixed.get("name") == edit.get("name") and fixed.get("rack") == edit.get("rack")


def test_an_edit_in_the_right_form_gets_no_form_hint():
    (p,) = api.design_edit(None, [{**RACK}, {**RACK}])["problems"]
    assert "already" in p["message"] and p["hint"] == ""
    assert all(hint(DESIGN, e) == "" for e in edits(DESIGN))
    assert all(hint(LAYOUT, e) == "" for e in edits(LAYOUT))


def test_null_for_a_key_that_can_be_left_out_is_leaving_it_out():
    r = api.design_edit(None, [{**RACK, "space": None, "power_budget_w": None}])
    assert r["ok"] and api.design_check(r["design"])["ok"]


def test_a_layout_edit_gets_a_hint_too():
    (p,) = api.layout_edit(None, [{"op": "start", "name": "Hall"}])["problems"]
    assert p["path"] == "edits[0]" and "needs width_mm, depth_mm" in p["message"]
    fixed = json.loads(p["hint"][p["hint"].index("{") :])
    assert fixed["name"] == "Hall" and api.layout_edit(None, [fixed])["applied"] == 1
    bad = [fixed, {"op": "add", "name": "Tray 1"}]
    (p,) = api.layout_edit(None, bad)["problems"]
    fixed = [bad[0], json.loads(p["hint"][p["hint"].index("{") :])]
    assert fixed[1]["name"] == "Tray 1" and api.layout_edit(None, fixed)["applied"] == 2


def test_a_whole_result_in_place_of_its_document_says_so():
    d = api.design_check(api.design_edit(None, [RACK]))
    assert "pass on what is under its “design”" in d["problems"][0]["message"]
    made = api.layout_edit(None, edits(LAYOUT)[:1])
    assert "under its “layout”" in api.layout_check(made)["problems"][0]["message"]
