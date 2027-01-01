"""Completeness audits: checklists as provisions documents, run on floor layouts, sheet sets
and part maps (#717 phase 3c)."""

import csv
import io

import pytest

from ictdesign.audit import (
    AuditError,
    Item,
    Scene,
    audit,
    checklist,
    checklists,
    parse_test,
    scene_from_layout,
    scene_from_part_map,
    scene_from_sheet_set,
)
from ictdesign.draw.partmap import Page, Part, PartMap
from ictdesign.provisions import Deviation, check, loads
from ictdesign.spaces.bonding import Busbar
from ictdesign.spaces.clearances import Clearance
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
from ictdesign.spaces.racks import Rack, rack_type


def _layout(*, busbar_in_tr2: bool = False) -> Layout:
    lay = Layout(Floor("L1", rect(0, 0, 20000, 10000)))
    lay.spaces += [Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)),
                   Space("telecommunications-room", "TR-2", rect(10000, 0, 4000, 3000)),
                   Space("entrance-room", "ER", rect(0, 6000, 3000, 3000))]  # fmt: skip
    rack = Rack(rack_type("generic-4-post-42u"), name="A1")
    lay.place(rack, 1000, 1000, clearance=Clearance(1200, 900))
    lay.place(Rack(rack_type("generic-4-post-42u"), name="B1"), 11000, 1000)
    lay.pathways.append(Pathway("Runway", ((500, 500), (3500, 500))))
    lay.bonding += [Busbar("SBB-1", 3800, 200, role="SBB"), Busbar("PBB-1", 200, 6200, role="PBB")]
    if busbar_in_tr2:
        lay.bonding.append(Busbar("SBB-2", 13800, 200, role="SBB"))
    return lay


@pytest.mark.parametrize(("said", "x_mm", "missed"), [
    ("TR-2", 13800, ()),  # by name
    ("space:TR-2", 13800, ()),  # by key
    ("TR-2", 9000, ()),  # on the far side of its wall
    ("TR-9", 13800, ()),  # no such space: where it stands
    ("TR-1", 9000, ("TR-2",)),
])  # fmt: skip
def test_a_busbar_counts_in_the_space_it_names(said, x_mm, missed):
    lay = _layout()
    lay.bonding.append(Busbar("SBB-2", x_mm, 200, role="SBB", space=said))
    row = audit(scene_from_layout(lay), checklist("telecom-room")).row("tr/busbar")
    assert row.where == missed


def test_of_two_spaces_with_one_name_a_part_is_in_the_one_it_stands_in():
    lay = _layout()
    lay.spaces[0].name = lay.spaces[1].name = "TR"
    lay.spaces[0].source_id, lay.spaces[1].source_id = "ifc:a", "ifc:b"
    lay.bonding.append(Busbar("SBB-2", 13800, 200, role="SBB", space="TR"))
    assert [i.space for i in scene_from_layout(lay).of("busbar")][-1].endswith("b")


def test_parse_test_forms_and_errors():
    t = parse_test("audit: count rack per telecommunications-room >= 2")
    assert (t.form, t.kind, t.per, t.op, t.n) == ("count", "rack", "telecommunications-room",
                                                  ">=", 2)  # fmt: skip
    assert parse_test("audit:count door <= 0").per == ""
    assert parse_test("audit: every rack has clearance").has == "clearance"
    for bad in ("audit: count", "audit: every rack", "audit: count rack > 1", "nonsense"):
        with pytest.raises(AuditError):
            parse_test(bad)


def test_library_checklists_are_valid_provisions_documents():
    assert {"telecom-room", "construction-set"} <= set(checklists())
    for slug in checklists():
        doc = checklist(slug)
        assert doc.authority in ("practice", "owner")  # osp-ductbank is an example owner standard
        assert check(doc) == []  # every audit test resolves
    with pytest.raises(AuditError):
        checklist("nope")


def test_layout_audit_finds_what_each_room_is_missing():
    a = audit(scene_from_layout(_layout()), checklist("telecom-room"))
    outcome = {r.provision.point: (r.outcome, r.where) for r in a.rows}
    assert outcome["tr/rack"] == ("met", ())
    assert outcome["tr/busbar"] == ("missed", ("TR-2",))
    assert outcome["tr/pathway"] == ("missed", ("TR-2",))
    assert outcome["er/busbar"] == ("met", ())
    assert outcome["er/entrance"] == ("missed", ("ER",))
    assert outcome["racks"][0] == "missed" and outcome["racks"][1] == ("B1",)
    assert a.assessment.outcome("tr") == "missed"
    assert 0 < a.score < 1
    assert next(r.provision.kind for r in a.missing()) == "requirement"
    assert "missing: Each telecommunications room has a telecommunications busbar (TR-2)" in str(a)


def test_fixing_the_design_and_deviations_close_the_rows():
    lay = _layout(busbar_in_tr2=True)
    a = audit(scene_from_layout(lay), checklist("telecom-room"))
    assert a.row("tr/busbar").outcome == "met"
    a = audit(
        scene_from_layout(lay),
        checklist("telecom-room"),
        deviations=[Deviation("er/entrance", "Entrance is in the base building scope", "Owner")],
    )
    assert a.assessment.outcome("er/entrance") == "deviation"
    assert "er/entrance" not in [r.provision.point for r in a.missing()]


def test_no_such_rooms_is_not_applicable_and_unseen_kinds_are_unknown():
    lay = Layout(Floor("L1", rect(0, 0, 10000, 10000)))
    a = audit(scene_from_layout(lay), checklist("telecom-room"))
    assert a.row("tr/rack").outcome == "not-applicable"
    scene = Scene((Item("r1", "rack"),), frozenset({"rack"}), rooms=False, source="sketch")
    a = audit(scene, checklist("telecom-room"))
    assert a.row("tr/busbar").outcome == "unknown"
    assert "doesn't show" in a.row("tr/busbar").detail
    assert a.score is None or a.row("racks").outcome in ("unknown", "missed", "met")


def test_every_test_tells_unknown_from_absent():
    scene = Scene((Item("a", "rack", attrs=(("clearance", True),)), Item("b", "rack")),
                  frozenset({"rack"}))  # fmt: skip
    doc = loads("""
[document]
slug = "t"
name = "T"
edition = "1"
source = "test"
[[provision]]
point = "c"
kind = "requirement"
summary = "Clearances"
check = "audit: every rack has clearance"
source = "test"
""")
    a = audit(scene, doc)
    assert (a.rows[0].outcome, a.rows[0].where) == ("unknown", ("b",))


def test_sheet_set_audit():
    from ictdesign.draw import Drawing, Rect
    from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

    plan = Drawing(title="Telecom room plan").add(Rect(0, 0, 5000, 4000))
    ss = SheetSet(Project("P", number="24-001", stamps=()), [], "ARCH D")
    ss.sheets.append(Sheet("T-101", "Plan", [View(plan, ss.split()[0], "1:50", "Plan", "1")],
                           notes=["Field verify."]))  # fmt: skip
    a = audit(scene_from_sheet_set(ss), checklist("construction-set"))
    got = {r.provision.point: r.outcome for r in a.rows}
    assert got["set/cover"] == "met" and got["set/index"] == "met"
    assert got["title-block/number"] == "met" and got["title-block/date"] == "missed"
    assert got["sheets/scale"] == "met" and got["sheets/notes"] == "met"
    assert got["sheets/legend"] == "missed" and got["sheets/north-arrow"] == "missed"
    rows = list(csv.DictReader(io.StringIO(a.csv())))
    assert len(rows) == len(a.rows) and rows[0]["point"] == "set/cover"


def test_part_map_scene_sees_only_what_was_drawn():
    pm = PartMap((Page(0, "T-101", parts=(Part("rack-A01", "rack", "", (0, 0, 10, 10)),)),))
    scene = scene_from_part_map(pm)
    assert {i.kind for i in scene.items} == {"sheet", "rack"} and not scene.rooms
    a = audit(scene, checklist("telecom-room"))
    assert a.row("tr/rack").outcome == "unknown"  # no rooms in a part map
