"""Module drawings, schedules and sheets (#548, phase 5)."""

import json

import pytest

from ictdesign.draw import Circle, Line, Polygon, Text
from ictdesign.draw.sheets import Project, SheetSet
from ictdesign.modules import (
    Interface,
    Link,
    Module,
    ModuleError,
    Supply,
    bom_table,
    grid,
    interface_table,
    module_layout,
    module_plan,
    module_sheet,
    rollup,
    rollup_record,
    rollup_table,
    row,
    stamped_plan,
    stamped_sheet,
)
from ictdesign.spaces.capacity import Basis, RackProfile
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
AI = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, weight_kg=1400, depth_mm=1070)


def pod() -> Module:
    return Module("pod", "Pod", (
        *row([Rack(CAB, name=f"A{i}") for i in range(1, 6)], (0, 600), facing="north",
             group="A", profile=AI),
        *row([Rack(CAB, name=f"B{i}") for i in range(1, 6)], (0, 2870), facing="south",
             group="B", profile=AI),
    ), size_mm=(3000, 4540), supplies=(
        Supply("power_kw", 400, "A"), Supply("power_kw", 400, "B"),
        Supply("liquid_cooling_kw", 300), Supply("air_cooling_kw", 100)),
        interfaces=(
            Interface("PWR-A", "power", (0, 300), power_kw=400, path="A", system="dc",
                      voltage_v=800),
            Interface("TCS", "liquid", (3000, 2270), power_kw=300, water_class="W32",
                      flow_l_min=450),
            Interface("OUT", "network", (1500, 4540), direction="out", ports=4, gbps=400,
                      required=False),
        ))  # fmt: skip


def hall() -> Layout:
    return Layout(Floor("Hall", rect(0, 0, 12000, 9080)))


def test_module_layout_is_one_copy_in_its_outline():
    lo = module_layout(pod())
    assert len(lo.racks) == 10 and lo.racks[0].rack.name == "pod/A1"
    assert lo.floor.outline == rect(0, 0, 3000, 4540)
    with pytest.raises(ModuleError, match="size_mm"):
        module_layout(Module("x", "X"))


def test_module_plan_marks_interfaces_on_the_boundary():
    d = module_plan(pod())
    marks = [it for it in d.items if isinstance(it, Circle) and it.layer.endswith("interfaces")]
    assert [(m.cx, m.cy) for m in marks] == [(0, 300), (3000, 2270), (1500, 4540)]
    assert marks[0].fill == "#fff" and marks[2].fill == marks[2].stroke  # in open, out filled
    assert not [it for it in module_plan(pod(), interfaces=False).items
                if isinstance(it, Circle) and it.layer.endswith("interfaces")]  # fmt: skip


def test_stamped_plan_outlines_copies_and_draws_links_without_touching_the_layout():
    floor = hall()
    copies = grid(pod(), 1, 2, names="POD-{n}")
    d = stamped_plan(floor, copies, links=[Link("POD-1/OUT", "POD-2/TCS")])
    assert floor.racks == []  # the layout given is left as it is
    outlines = [it for it in d.items if isinstance(it, Polygon) and it.layer == "spaces/modules"]
    assert [o.meta.id for o in outlines] == ["module:POD-1", "module:POD-2"]
    [link] = [it for it in d.items if isinstance(it, Line) and it.layer.endswith("links")]
    assert (link.x1, link.y1, link.x2, link.y2) == (1500, 4540, 6000, 2270)


def test_stamped_plan_drops_row_labels_that_land_on_a_neighbor():
    d = stamped_plan(hall(), grid(pod(), 1, 2, names="POD-{n}"))
    rows = [it.text for it in d.items if isinstance(it, Text) and it.style == "row-label"]
    assert rows == ["POD-1 A", "POD-1 B"]  # POD-2's would sit on POD-1's racks


def test_interface_table_lists_ratings():
    t = interface_table(pod())
    assert t.rows[0] == ("PWR-A", "power", "in", "0, 300", "400 kW, 800 V, dc, path A")
    assert t.rows[1][-1] == "300 kW, 450 L/min, W32"
    assert t.rows[2][-1] == "4 ports, 400 Gb/s (optional)"


def test_rollup_table_csv_and_record_agree():
    r = rollup(grid(pod(), 1, 2, names="POD-{n}"), basis=Basis(utility_kw=2000, pue=1.25))
    t = rollup_table(r)
    assert t.rows[-1][:4] == ("Total", "20", "27.24", "800")
    assert t.csv().splitlines()[0].startswith("Copy,Racks,Area (m²),IT (kW)")
    rec = json.loads(json.dumps(rollup_record(r)))
    assert rec["it_kw"] == 800 and [c["name"] for c in rec["copies"]] == ["POD-1", "POD-2"]
    assert rec["copies"][0]["balances"][0]["service"] == "power_kw"
    assert bom_table(r).rows == [("20", "each", "generic-cabinet-42u-600x1070",
                                  "Cabinet, 42U, 600 × 1070 mm", "element")]  # fmt: skip


def test_module_sheet_has_plan_rows_and_schedules():
    ss = SheetSet(Project("Example"), [], "ARCH D")
    sheet = module_sheet(ss, pod(), "T-501")
    assert [v.number for v in sheet.views] == ["1", "2", "3"]
    assert sheet.title == "Pod: module type"
    assert len(module_sheet(ss, pod(), "T-502", elevations=False).views) == 1
    ss.sheets.append(sheet)
    assert ss.check() == []
    # a row is too small for a number at every rack unit: every fifth is numbered
    units = {t.text for t, *_ in sheet.views[1].drawing.walk()
             if getattr(t, "style", "") == "unit-label"}  # fmt: skip
    assert units == {"1", "5", "10", "15", "20", "25", "30", "35", "40"}


def test_stamped_sheet_puts_checks_in_the_notes():
    ss = SheetSet(Project("Example"), [], "ARCH D")
    copies = grid(pod(), 2, 3, names="POD-{n}", pitch_mm=(3000, 4540))
    sheet = stamped_sheet(ss, Layout(Floor("Hall", rect(0, 0, 9000, 9080))), copies, "T-101",
                          basis=Basis(utility_kw=2000, pue=1.25))  # fmt: skip
    assert sheet.notes == ["Error: Facility load at PUE 1.25: 3,000 kW over the 2,000 kW "
                           "provided."]  # fmt: skip
    assert sheet.notes_title == "Module checks"
    ss.sheets.append(sheet)
    assert ss.check() == []


def test_plans_write_as_svg_with_interface_data():
    from ictdesign.draw.svg import svg_file

    svg = svg_file(module_plan(pod())).decode()
    assert 'data-id="pod/PWR-A"' in svg and 'data-service="power"' in svg
    assert b"POD-2" in svg_file(stamped_plan(hall(), grid(pod(), 1, 2, names="POD-{n}")))
