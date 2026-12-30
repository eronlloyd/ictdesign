"""The attribute table of a layout, and the drawings and models that use it (#1222)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.cabling.devices import Device
from ictdesign.cabling.horizontal import Outlet
from ictdesign.draw import Style, Text
from ictdesign.draw.label_rules import LabelRule, fields, label, things
from ictdesign.draw.styles import SEP, Material, Rule, RuleBased, StyleSheet, apply_style, highlight
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.pathways import systems
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox, check
from ictdesign.pathways.routing import Cable, fill_plan, route_cables
from ictdesign.spaces.attributes import AttributesError, attributes, where
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

ZIGZAG = ((500, 4000), (4000, 4000), (4000, 5000), (7000, 5000), (7000, 5800))


@pytest.fixture
def room():
    lay = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cabinet, name="A1"), 1800, 1330)
    lay.place(Rack(cabinet, name="B1"), 7200, 4800)
    lay.pathways += [
        Pathway("Tray", ((1200, 1865), (7000, 1865), (7000, 5600)), 304.8, 2700,
                product="generic:ladder-12x4"),
        Pathway("C-1", ZIGZAG, 55.8, 3200, product="conduit:emt-53"),
    ]  # fmt: skip
    systems.create(lay, "Trays", ["Tray"])
    return lay


def test_racks_pathways_and_their_pieces_have_a_row(room):
    table = attributes(room)
    assert table["rack:A1"]["units"] == 42
    assert (table["rack:A1"]["width_mm"], table["rack:A1"]["depth_mm"]) == (600, 1070)
    assert table["pathway:Tray"]["length_m"] == 9.535
    run = table["pathway:Tray:1"]
    assert (run["part"], run["system"], run["elevation_mm"]) == ("segment", "Trays", 2700)
    bend = next(row for row in table.values() if row["part"] == "bend" and row["pathway"] == "Tray")
    assert (bend["angle_deg"], bend["radius_mm"]) == (90, 304.8)
    stretches = {r["stretch"] for r in table.values() if r["part"] == "segment"}
    assert "pathway:Tray:1" in stretches
    assert not any(s.endswith("s1") for s in stretches)
    assert [table[k]["part"] for k in table if ":support:" in k][:1] == ["support"]


def test_a_section_of_conduit_says_how_hard_its_pull_is(room):
    assert attributes(room)["pathway:C-1:1"]["pull_status"] == "too-many-bends"
    room.pathway_items.append(PullBox("PB-1", 5500, 5000, "C-1"))
    table = attributes(room)
    sections = where(table, "part = 'segment' and carrier = 'conduit'")
    assert {table[k]["pull_status"] for k in sections} == {"ok"}


def test_routed_cables_add_themselves_and_the_fill(room):
    line = CableLine.custom(14.0, 1, min_bend_radius_mm=140)
    copper = Cable("Copper", "A1", "B1", CableLine.of("cat6a", 200))
    plan = route_cables(room, [Cable("OSP", "A1", "B1", line), copper])
    table = attributes(room, cables=plan)
    osp = table["cable:OSP"]
    assert (osp["a"], osp["b"], osp["total_bend_deg"], osp["bend_risk"]) == (
        "A1",
        "B1",
        450,
        "tight",
    )
    assert osp["tightest_mm"] < osp["least_mm"] == 140
    assert table["pathway:Tray:1"]["cables"] == 201
    assert table["pathway:Tray:1"]["fill_pct"] > 20
    assert where(table, "bend_risk = 'tight'") == ["cable:OSP"]
    assert "cable:OSP" in {t.record["id"] for t in things(fill_plan(room, plan))}


def test_every_piece_and_fitting_of_a_tray_says_how_full_it_is(room):
    room.pathways.append(Pathway("Branch", ((4000, 1865), (4000, 3500)), 304.8, 2700,
                                 product="generic:ladder-12x4"))  # fmt: skip
    plan = route_cables(room, [Cable("Copper", "A1", "B1", CableLine.of("cat6a", 200))])
    table = attributes(room, cables=plan)
    tray = [r for r in table.values() if r.get("pathway") == "Tray"]
    fills = {r["part"]: r.get("fill_pct") for r in tray}
    assert fills["segment"] == fills["bend"] == table["pathway:Tray:1"]["fill_pct"]
    assert all("fill_pct" in r for r in tray if r["part"] == "segment")
    assert {s.key for s in plan.segments} <= table.keys()
    assert all(table[s.key]["pathway"] == s.pathway for s in plan.segments)
    assert table["pathway:Branch:1"]["fill_pct"] == 0


def test_a_tray_past_its_last_branch_is_not_as_full_as_before_it(room):
    room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="C1"), 3700, 3400)
    room.pathways.append(Pathway("Branch", ((4000, 1865), (4000, 4000)), 304.8, 2700,
                                 product="generic:ladder-12x4"))  # fmt: skip
    lines = (Cable("X", "A1", "C1", CableLine.of("cat6a", 150)),
             Cable("Y", "A1", "B1", CableLine.of("cat6a", 20)))  # fmt: skip
    plan = route_cables(room, lines)
    table = attributes(room, cables=plan)
    own = {s.key: round(s.fill_pct, 1) for s in plan.segments}
    assert len(own) == 4
    assert {k: table[k]["fill_pct"] for k in own} == own
    assert table["pathway:Tray:1"]["fill_pct"] == max(own.values())
    past = [r for k, r in table.items() if k.startswith("pathway:Tray:1:2")]
    assert {r["fill_pct"] for r in past if r["part"] == "segment"} == {min(own.values())}


def test_a_fitting_is_as_full_as_the_pieces_it_joins(room):
    room.pathways += [Pathway(n, ((x, 1865), (x, 3500)), 304.8, 2700,
                              product="generic:ladder-12x4")
                      for n, x in (("First", 3800), ("Last", 5800))]  # fmt: skip
    room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="C1"), 3500, 2900)
    table = attributes(room, cables=route_cables(
        room, [Cable("X", "A1", "C1", CableLine.of("cat6a", 150))]))  # fmt: skip
    tees = {
        r["joins"].replace("Tray, ", "").replace(", Tray", ""): r["fill_pct"]
        for r in table.values()
        if r["part"] == "tee"
    }
    assert tees["First"] == table["pathway:Tray:1"]["fill_pct"] > 20
    assert tees["Last"] == 0


def test_a_plan_s_outline_under_its_pieces_takes_no_rule(room):
    rule = RuleBased("r", (Rule("tray", Style(fill="#ff0000"), "carrier = 'ladder'"),))
    sheet = StyleSheet("R", renderers=(rule,), renderers_merge="over")
    table = attributes(room)
    red = {
        it.meta.id for plan in (pathway_plan(room), floor_plan(room))
        for it, _, _ in apply_style(plan, sheet, table).walk()
        if "r" in getattr(it, "style", "").split(SEP)[0].split("#") and it.meta is not None
    }  # fmt: skip
    assert "pathway:Tray:1" in red
    parts = [t for t in things(pathway_plan(room), table) if t.record.get("pathway") == "Tray"]
    assert all(len(t.outlines) == 1 for t in parts if t.record["part"] == "segment")


def test_a_label_points_at_what_can_be_seen(room):
    room.pathways.append(Pathway("High", ((1000, 600), (8000, 600)), 304.8, 2700,
                                 product="generic:ladder-12x4"))  # fmt: skip
    room.floor.keepouts.append(Keepout("Duct", rect(3000, 0, 4000, 1500), "duct", 3000, 3400))
    sheet = StyleSheet("L", labels=(
        LabelRule("t", "pathway", when="pathway = 'High' and part = 'segment'",
                  per="pathway"),))  # fmt: skip
    model = ifc_model(room, detail="fine")
    view = model_view(model, elevation_deg=80, azimuth_deg=0, labels=False, style=sheet,
                      data=attributes(room))  # fmt: skip
    text = next(it for it in view.items if isinstance(it, Text))
    assert text.x < 3000


def test_what_checks_found_marks_the_parts(room):
    table = attributes(room, problems=check(room))
    assert table["pathway:C-1"]["problem"] == "error"
    assert table["pathway:C-1"]["problem_kinds"] == "pull"
    assert "problem" not in table["pathway:Tray"]


def test_attributes_of_your_own_by_key_or_name(room):
    table = attributes(room, own={"rack:A1": {"owner": "Network"}, "Tray": {"phase": 2}})
    assert table["rack:A1"]["owner"] == "Network"
    assert table["pathway:Tray:2"]["phase"] == 2
    with pytest.raises(AttributesError, match="called 'A9'"):
        attributes(room, own={"A9": {"owner": "Network"}})


def test_one_rule_labels_a_floor_plan_a_detail_plan_and_a_model(room):
    table = attributes(room)
    rule = LabelRule("tray", "pathway || ' at ' || elevation_mm", per="pathway",
                     when="part = 'segment' and carrier = 'ladder'")  # fmt: skip
    model = ifc_model(room, detail="fine")
    views = [
        label(floor_plan(room), [rule], table),
        label(pathway_plan(room), [rule], table),
        model_view(model, labels=False, style=StyleSheet("L", labels=(rule,)), data=table),
    ]
    for d in views:
        assert [it.text for it in d.items if isinstance(it, Text)].count("Tray at 2700") == 1


def test_a_table_colors_a_model(room):
    red = Style(material=Material("#ff0000"))
    rules = RuleBased("r", (Rule("conduit", red, "carrier = 'conduit'"),))
    model = ifc_model(room, detail="fine")
    sheet = StyleSheet("Red", renderers=(rules,))
    plain = model_view(model, labels=False, style=sheet)
    told = model_view(model, labels=False, style=sheet, data=attributes(room))
    assert plain.items != told.items


def test_the_fields_of_a_table(room):
    found = fields(attributes(room))
    assert found["carrier"] == ("conduit", "ladder")
    assert set(found["part"]) >= {"rack", "pathway", "segment", "bend", "support"}


def test_a_plan_colors_outlets_and_devices_by_what_they_are(room):
    room.outlets = [
        Outlet("S1", 2000, 3000, served_from="A1", space="Office"),
        Outlet("P1", 5000, 3000, served_from="A1", faceplate="4-port-floor"),
    ]
    room.devices = [
        Device("PC-S1", 2000, 3800, outlet="S1", switch="SW-1"),
        Device("PC-P1", 5000, 3800, outlet="P1", switch="SW-2"),
    ]
    table = attributes(room)
    assert table["outlet:S1"]["space"] == "Office"
    assert "space" not in table["outlet:P1"]
    assert where(table, "switch = 'SW-2'") == ["served-device:PC-P1"]
    assert where(table, "part = 'outlet' and space = 'Office'") == ["outlet:S1"]

    # The drawing knows as much by itself, with no table given
    orange = highlight(floor_plan(room), "switch = 'SW-2'", Style(stroke="#c05621"))
    colored = [i for i in orange.items if orange.style(i).stroke == "#c05621"]
    assert {dict(i.meta.data)["tag"] for i in colored} == {"PC-P1"}
    assert len(colored) == 2  # the device and the line to its outlet
    ids = [i.meta.id for i in floor_plan(room).items if getattr(i, "meta", None) and i.meta.id]
    assert len(ids) == len(set(ids))

    marked = attributes(room, own={"S1": {"phase": 2}})
    assert where(marked, "phase = 2") == ["outlet:S1"]
