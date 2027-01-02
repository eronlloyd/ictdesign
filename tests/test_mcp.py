"""The MCP server (#58): every tool, resource and prompt, through the SDK's own client."""

import json
import sys

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters

from ictdesign import api, mcp, serialize

XC = """rack A, generic-4-post-42u
U40 FP-A1, fiber-enclosure-1u
U38 FP-A2, fiber-enclosure-1u
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m"""


def run(fn):
    """Run ``fn(client)`` against the server, in-process."""

    async def go():
        async with Client(mcp.server()) as client:
            return await fn(client)

    return anyio.run(go)


def test_every_tool_is_listed_read_only_with_its_schema():
    tools = run(lambda c: c.list_tools()).tools
    assert [t.name for t in tools] == list(mcp.TOOLS)
    for t in tools:
        a = t.annotations
        assert a.read_only_hint and a.idempotent_hint and a.open_world_hint is False
        assert t.description and t.input_schema["type"] == "object"
        assert t.output_schema["type"] == "object"
    edit = next(t for t in tools if t.name == "design_edit")
    assert edit.input_schema["required"] == ["design", "edits"]


def _undescribed(schema, at):
    """Where a schema has a property with no description, its items and choices included."""
    out = []
    for name, p in schema.get("properties", {}).items():
        if not p.get("description") and name != "op":
            out.append(f"{at}.{name}")
        out += _undescribed(p, f"{at}.{name}")
    for part in [schema.get("items"), *schema.get("anyOf", ())]:
        if part:
            out += _undescribed(part, at)
    return out


def test_every_argument_is_described():
    tools = run(lambda c: c.list_tools()).tools
    assert [x for t in tools for x in _undescribed(t.input_schema, t.name)] == []
    # No description is left from an argument that is gone
    assert {t.name: [*t.input_schema["properties"]] for t in tools} == {
        t: [*args] for t, args in mcp.ARGS.items()
    }


def test_an_argument_with_a_fixed_list_has_it():
    tools = {t.name: t.input_schema["properties"] for t in run(lambda c: c.list_tools()).tools}
    assert tools["lookup"]["table"]["enum"] == list(api.TABLES)
    assert tools["render"]["kind"]["enum"] == list(api.RENDERS)
    assert "10gbase-lr" in tools["power_budget"]["preset"]["enum"]
    ops = {
        s["properties"]["op"]["enum"][0]: s for s in tools["design_edit"]["edits"]["items"]["anyOf"]
    }
    assert set(ops) == set(api.EDITS)
    assert ops["place"]["required"] == ["op", "rack", "device_type", "position"]
    assert "mda" in ops["add-space"]["properties"]["kind"]["enum"]
    ops = {
        s["properties"]["op"]["enum"][0]: s for s in tools["layout_edit"]["edits"]["items"]["anyOf"]
    }
    assert set(ops) == set(api.LAYOUT_EDITS)
    assert "pathway" in ops["add"]["properties"]["part"]["enum"]


def test_tools_return_what_the_api_returns():
    async def calls(c):
        return [
            await c.call_tool("check_assembly", {"line": "2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m"}),
            await c.call_tool("check_cross_connect", {"text": XC}),
            await c.call_tool("power_budget", {"preset": "10gbase-lr", "loss_db": 4.5}),
            await c.call_tool("plan_ip", {"parent": "10.20.0.0/22",
                                          "needs": [{"name": "Staff", "hosts": 180}]}),
        ]  # fmt: skip

    a, xc, budget, ip = run(calls)
    assert not a.is_error and a.structured_content == api.assembly(
        "2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m"
    )
    assert xc.structured_content == api.cross_connect(XC)
    assert budget.structured_content["ok"] and ip.structured_content["ok"]
    assert json.loads(a.content[0].text) == a.structured_content


def test_a_problem_comes_back_as_data_and_a_refusal_as_a_tool_error():
    async def calls(c):
        bad = await c.call_tool("check_rack", {"text": "rack generic-4-post-42u\nU50 server-2u"})
        refused = await c.call_tool("lookup", {"table": "nope"})
        big = await c.call_tool("check_rack", {"text": "x" * (api.MAX_TEXT_CHARS + 1)})
        return bad, refused, big

    bad, refused, big = run(calls)
    assert not bad.is_error and not bad.structured_content["ok"]
    assert bad.structured_content["problems"][0]["line"] == 2
    assert refused.is_error and "the tables are" in refused.content[0].text
    assert big.is_error and "limit" in big.content[0].text


def test_a_call_past_the_time_limit_is_a_tool_error(monkeypatch):
    import time

    def slow(table, query="", limit=50):
        time.sleep(1)
        return {"ok": True, "problems": [], "rows": []}

    monkeypatch.setattr(api, "MAX_SECONDS", 0.05)
    monkeypatch.setitem(mcp.TOOLS, "lookup", (slow, mcp.TOOLS["lookup"][1]))
    r = run(lambda c: c.call_tool("lookup", {"table": "racks"}))
    assert r.is_error and "longer than 0.05 s" in r.content[0].text


def test_a_design_round_trips_through_the_tools():
    edits = [
        {"op": "add-space", "name": "TR-1"},
        {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u", "space": "TR-1"},
        {"op": "place", "rack": "A", "device_type": "fiber-enclosure-1u", "position": 40,
         "name": "FP-A1"},
        {"op": "place", "rack": "A", "device_type": "fiber-enclosure-1u", "position": 38,
         "name": "FP-A2"},
        {"op": "connect", "line": "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m"},
    ]  # fmt: skip

    async def calls(c):
        made = await c.call_tool("design_edit", {"design": None, "edits": edits})
        d = made.structured_content["design"]
        checked = await c.call_tool("design_check", {"design": d})
        drawn = await c.call_tool("render", {"kind": "cross-connect",
                                             "text": made.structured_content["text"]})  # fmt: skip
        return made, checked, drawn

    made, checked, drawn = run(calls)
    assert made.structured_content["ok"] and made.structured_content["applied"] == 5
    assert serialize.from_dict(made.structured_content["design"]).revision == 6
    assert checked.structured_content["ok"]
    assert drawn.structured_content["svg"].startswith("<svg")


def test_a_layout_is_edited_and_checked():
    edits = [{"op": "start", "name": "TR", "width_mm": 3600, "depth_mm": 3000},
             {"op": "add", "part": "rack", "name": "A", "rack_type": "generic-4-post-42u",
              "x_mm": 1200, "y_mm": 600}]  # fmt: skip

    async def calls(c):
        made = await c.call_tool("layout_edit", {"layout": None, "edits": edits})
        record = made.structured_content["layout"]
        return made, await c.call_tool("layout_check", {"layout": record})

    made, checked = run(calls)
    assert made.structured_content["ok"] and made.structured_content["applied"] == 2
    assert serialize.from_dict(made.structured_content["layout"]).racks[0].rack.name == "A"
    assert checked.structured_content["problems"] == made.structured_content["problems"]


def test_a_hall_is_planned_and_drawn():
    async def calls(c):
        e = (await c.call_tool("hall_example", {})).structured_content
        hall = {"hall": e["hall"], "rules": e["rules"]}
        planned = await c.call_tool("hall_plan", {**hall, "svg": True})
        model = hall["hall"].replace("length_mm = 50000", 'ifc = "secret.ifc"')
        model = model[: model.index("width_mm = 26000")] + model[model.index("[pods]") :]
        return planned, await c.call_tool("hall_plan", {**hall, "hall": model})

    planned, model = run(calls)
    r = planned.structured_content
    assert r["ok"] and r["finished"] and r["layouts"][0]["goals"]["pods"] == 8
    assert r["svg"].startswith("<svg")
    assert model.is_error and "reads no files" in model.content[0].text


def test_resources():
    async def calls(c):
        templates = (await c.list_resource_templates()).resource_templates
        statics = (await c.list_resources()).resources
        table = await c.read_resource("ictdesign://tables/rack-types")
        schema = await c.read_resource("ictdesign://schemas/design")
        guide = await c.read_resource("ictdesign://guide")
        return templates, statics, table, schema, guide

    templates, statics, table, schema, guide = run(calls)
    assert {t.uri_template for t in templates} == {"ictdesign://tables/{table}",
                                                   "ictdesign://schemas/{model}",
                                                   "ictdesign://rules/{topic}"}  # fmt: skip
    assert [str(r.uri) for r in statics] == ["ictdesign://guide"]
    rows = json.loads(table.contents[0].text)["rows"]
    assert any(r["slug"] == "generic-4-post-42u" for r in rows)
    assert json.loads(schema.contents[0].text) == serialize.json_schema("design")
    assert guide.contents[0].text == mcp.GUIDE


def test_the_guide_examples_read():
    assert api.assembly("2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m")["ok"]
    assert api.channel("equipment Switch, 2 x LC/UPC | lc-lc-duplex-os2-3m | "
                       "equipment AP, 2 x LC/UPC")["ok"]  # fmt: skip
    rack = mcp.GUIDE.split("Rack (check_rack")[1].split("\n\n")[0].split("\n", 1)[1]
    assert api.rack(rack)["ok"], api.rack(rack)["problems"]
    xc = mcp.GUIDE.split("Cross-connect (")[1].split("\n\n")[0].split("\n", 1)[1]
    assert api.cross_connect(xc)["ok"]


def test_prompts():
    async def calls(c):
        names = [p.name for p in (await c.list_prompts()).prompts]
        plan = await c.get_prompt("plan_channel", {"a": "Switch", "b": "AP", "reach_m": "80",
                                                   "preset": "10gbase-sr"})  # fmt: skip
        review = await c.get_prompt("review_rack", {"text": "rack generic-4-post-42u"})
        flows = [(await c.get_prompt(name, args)).messages[0].content.text for name, args in (
            ("hall_study", {"brief": "two rows"}), ("campus_tsheets", {}),
            ("pon_town", {"homes": "300"}))]  # fmt: skip
        return names, plan, review, flows

    names, plan, review, flows = run(calls)
    assert names == ["plan_channel", "review_rack", "hall_study", "campus_tsheets", "pon_town"]
    assert all("ictdesign://rules/conventions" in text for text in flows)
    assert "data hall: two rows." in flows[0] and "hall_plan(hall, rules)" in flows[0]
    assert "campus_check(campus)" in flows[1] and "pon_town(homes=300)" in flows[2]
    text = plan.messages[0].content.text
    assert "Switch to AP about 80 m apart for 10gbase-sr" in text and 'preset="10gbase-sr"' in text
    assert "rack generic-4-post-42u" in review.messages[0].content.text


def test_it_serves_over_stdio():
    params = StdioServerParameters(command=sys.executable, args=["-m", "ictdesign.mcp"])

    async def go():
        async with Client(params) as c:
            r = await c.call_tool("lookup", {"table": "device-types", "query": "switch 48"})
            return r

    r = anyio.run(go)
    assert r.structured_content["rows"][0]["slug"] == "switch-48-1u"


def _eval():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "scripts/mcp_eval.py"
    spec = importlib.util.spec_from_file_location("mcp_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_evaluation_task_passes_with_its_solution():
    ev = _eval()
    tasks = ev.tasks()
    assert len(tasks) >= 5 and len({t["id"] for t in tasks}) == len(tasks)
    for task in tasks:
        assert ev.grade(task, ev.replay(task)) == [], task["id"]


def test_the_grader_fails_a_wrong_answer():
    ev = _eval()
    row = next(t for t in ev.tasks() if t["id"] == "row-of-racks")
    two = api.design_edit(None, row["solution"][1]["arguments"]["edits"][:3])
    assert ev.grade(row, [("design_edit", two)]) == [
        "2 racks, not 3", "0 devices, not 3", "0 cables, not 2"]  # fmt: skip
    fault = next(t for t in ev.tasks() if t["id"] == "plug-count-fault")
    assert ev.grade(fault, [("check_cross_connect", api.cross_connect(XC))])
    assert ev.grade(fault, []) == ["no call to check_cross_connect"]


def test_the_checks_grade_the_campus_task():
    ev = _eval()
    task = next(t for t in ev.tasks() if t["id"] == "campus-tsheets")
    good = api.campus_example()["campus"]
    bad = api.campus_check({**good, "zero_vaults": ["ZV-1"]})
    passed = api.campus_check(good)
    assert ev.grade(task, [("campus_check", bad), ("campus_check", passed)]) == []
    assert ev.grade(task, [("campus_check", passed)]) == ["never found zero-vaults"]
    assert "problems of kind boundary, zero-vaults" in ev.grade(task, [("campus_check", bad)])


def test_a_campus_and_a_town_through_the_api():
    campus = api.campus_example()["campus"]
    assert api.campus_check(campus, svg=True)["svg"].startswith("<svg")
    broken = {**campus, "ducts": [{"name": "D-1"}]}
    assert api.campus_check(broken)["problems"][0]["severity"] == "error"
    small = api.pon_town(50)
    assert not small["ok"] and "about 250" in small["problems"][0]["message"]
    with pytest.raises(api.ApiError, match="2,000"):
        api.pon_town(2_001)


def test_the_rules_resources():
    async def calls(c):
        ids = await c.read_resource("ictdesign://rules/identifiers")
        pol = await c.read_resource("ictdesign://rules/polarity")
        return json.loads(ids.contents[0].text), json.loads(pol.contents[0].text)

    ids, pol = run(calls)
    assert ids == api.rules("identifiers") and ids["forms"]["rack"]["example"] == "1DC.AD02"
    assert set(pol["methods"]) == {"A", "B", "C", "U1", "U2"}
    assert pol["methods"]["B"]["descriptor"].startswith("B / Type-B / KU-KU")
    with pytest.raises(api.ApiError, match="the topics are"):
        api.rules("nope")


def test_tray_branches_from_racks_and_from_a_point():
    async def calls(c):
        study = (await c.call_tool("tray_study_example", {})).structured_content["study"]
        one = await c.call_tool("tray_branches", {"study": study, "drawing": "diagram"})
        two = await c.call_tool("tray_branches", {"study": study, "start": ["MDA", "HDA"],
                                                  "phase": 1})  # fmt: skip
        at = {"tray": "West avenue", "x_mm": 3400, "y_mm": 4000}
        point = await c.call_tool("tray_branches", {"study": study, "point": at})
        half = await c.call_tool("tray_branches", {"study": study, "point": {"tray": "Row A"}})
        wrong = await c.call_tool("tray_branches", {"study": study, "start": ["NONE"]})
        return one, two, point, half, wrong

    one, two, point, half, wrong = run(calls)
    r = one.structured_content
    assert r["start"] == "MDA" and r["svg"].startswith("<svg") and not r["ok"]
    assert any("the limit is" in p["message"] for p in r["problems"])
    for b in r["branches"]:  # what comes on goes off again
        assert sum(x["cables"] for x in b["exits"]) == b["cables"]
        assert sum(x["cables"] for x in b["flows"]) == b["cables"]
    assert two.structured_content["start"] == "MDA, HDA"
    roots = [b for b in point.structured_content["branches"] if b["from"] is None]
    assert {b["heading"] for b in roots} == {"north", "south"}
    assert half.is_error and "x_mm, y_mm missing" in half.content[0].text
    assert not wrong.structured_content["ok"]
