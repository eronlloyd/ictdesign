"""The design document (#58): edits, checks at a path, the text and JSON round trips."""

import doctest
import json
from dataclasses import replace

import pytest

from ictdesign import api, design, serialize
from ictdesign.design import (
    Design,
    DesignError,
    add_rack,
    add_space,
    check,
    connect,
    disconnect,
    from_text,
    move,
    place,
    remove_device,
    remove_rack,
    remove_space,
    to_text,
)
from ictdesign.problems import Problem as BaseProblem


def test_module_doctests():
    assert doctest.testmod(design).failed == 0


def row() -> Design:
    d = add_space(Design("Row A"), "TR-1")
    d = add_rack(d, "A", "generic-4-post-42u", space="TR-1")
    d = add_rack(d, "B", "generic-4-post-42u", space="TR-1", power_budget_w=3800)
    d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
    d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
    d = place(d, "B", "fiber-enclosure-1u", 40, name="FP-B1")
    d = place(d, "B", "pdu-1u", None, face="rear", name="PDU-B")
    return connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")


def test_edits_return_a_new_design_one_revision_on():
    d = row()
    assert d.revision == 9 and check(d) == []
    e = disconnect(d, 0)
    assert e.cables == () and d.cables and e.revision == 10


def test_text_and_json_round_trips():
    d = row()
    assert serialize.loads(serialize.dumps(d)) == d
    back = from_text(to_text(d))
    assert (
        back.racks == tuple(replace(r, space="") for r in d.racks)
        and back.cables == d.cables
        and back.name == "Row A"
    )
    assert "power 3.8 kW" in to_text(d) and "0U rear PDU-B, pdu-1u" in to_text(d)


def test_the_schema_is_registered():
    s = serialize.json_schema("design")
    assert s["$id"].endswith("/design-1.schema.json")
    assert s["$defs"]["DeviceRef"]["properties"]["face"]["enum"] == ["front", "rear"]


def test_a_problem_points_at_its_path():
    d = place(row(), "A", "server-2u", 39)
    (p,) = check(d)
    assert isinstance(p, BaseProblem) and p.kind == "overlap" and p.path == "racks[0].devices[2]"
    d = connect(row(), "FP-A1 1-2 to FP-B1 1-2, lc-lc-duplex-om4-2m")
    (p,) = check(d)
    assert p.kind == "double" and p.path == "cables[1]" and p.hint
    d = place(row(), "A", "switch-48-1x", 20)
    (p,) = check(d)
    assert p.path == "racks[0].devices[2]" and p.text[p.span[0] : p.span[1]] == "switch-48-1x"


def test_structure_problems():
    d = Design(racks=(design.RackRef("A", "generic-4-post-42u", space="ER"),),
               spaces=(design.Space("TR", "closet"),))  # fmt: skip
    kinds = {(p.kind, p.path) for p in check(d)}
    assert kinds == {("space", "spaces[0].kind"), ("space", "racks[0].space")}


def test_edits_refuse_what_they_cannot_apply():
    d = row()
    with pytest.raises(DesignError, match="already"):
        add_rack(d, "A", "generic-4-post-42u")
    with pytest.raises(DesignError, match="No space"):
        add_rack(d, "C", "generic-4-post-42u", space="ER-9")
    with pytest.raises(DesignError, match="No rack"):
        place(d, "Z", "server-2u", 10)
    with pytest.raises(DesignError, match="device “FP-A1” already"):
        place(d, "B", "server-2u", 10, name="FP-A1")
    with pytest.raises(DesignError, match="holds racks"):
        remove_space(d, "TR-1")
    with pytest.raises(DesignError, match="one line"):
        connect(d, "FP-A1 3 to FP-A2 3 | FP-A1 4 to FP-A2 4")
    with pytest.raises(DesignError, match="No cable 5"):
        disconnect(d, 5)
    with pytest.raises(DesignError, match="kind of space"):
        add_space(d, "X", kind="closet")


def test_move_and_remove():
    d = move(row(), "FP-A2", 30, rack="B")
    assert [x.name for x in d.racks[1].devices][-1] == "FP-A2" and len(d.racks[0].devices) == 1
    assert check(d) == []
    d = move(d, "FP-A2", 20, face="rear")
    assert d.racks[1].devices[-1].position == 20 and d.racks[1].devices[-1].face == "rear"
    d = remove_device(row(), "FP-A2")
    assert check(d)[0].path == "cables[0]"
    d = remove_rack(row(), "B")
    assert [r.name for r in d.racks] == ["A"]


def test_api_edit_and_check():
    r = api.design_edit(None, [
        {"op": "add-space", "name": "TR-1"},
        {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u", "space": "TR-1"},
        {"op": "place", "rack": "A", "device_type": "fiber-enclosure-1u", "position": 40,
         "name": "FP-A1"},
        {"op": "connect", "line": "FP-A1 1-2 to FP-A1 3-4, lc-lc-duplex-om4-2m"},
    ])  # fmt: skip
    assert r["ok"] and r["applied"] == 4 and r["design"]["revision"] == 5
    assert json.loads(json.dumps(r, allow_nan=False)) == r
    again = api.design_check(r["design"])
    assert again["ok"] and again["text"] == r["text"]
    assert api.render("cross-connect", r["text"])["ok"]


def test_api_edits_apply_all_or_none():
    start = api.design_edit(None, [{"op": "add-rack", "name": "A", "rack_type": "x"}])
    assert start["applied"] == 1 and not start["ok"]
    assert start["problems"][0]["path"] == "racks[0]"
    r = api.design_edit(
        start["design"],
        [
            {"op": "add-space", "name": "TR-1"},
            {"op": "place", "rack": "Q", "device_type": "server-1u", "position": 1},
        ],
    )
    assert r["applied"] == 0 and r["design"] == start["design"]
    (p,) = r["problems"]
    assert p["kind"] == "edit" and p["path"] == "edits[1]" and "No rack" in p["message"]
    r = api.design_edit(None, [{"op": "add-space", "name": "TR", "size": 3}])
    assert "not size" in r["problems"][0]["message"]
    r = api.design_edit(None, [{"op": "place", "rack": "A"}])
    assert r["problems"][0]["message"] == "place needs device_type, position."


def test_api_design_input_is_checked_and_capped():
    r = api.design_check({"racks": [{"name": "A"}]})
    assert not r["ok"] and "rack_type" in r["problems"][0]["message"]
    big = {"cables": ["x"] * (api.MAX_ITEMS + 1)}
    with pytest.raises(api.ApiError, match="limit"):
        api.design_check(big)
    r = api.design_from_text("rack A, generic-4-post-42u\nU40 FP, fiber-enclosure-1u")
    assert r["ok"] and r["design"]["racks"][0]["devices"][0]["name"] == "FP"
