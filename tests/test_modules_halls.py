"""Halls the planner sizes, built of module copies (#548, phase 7)."""

import pytest

from ictdesign.modules import Module, flatten, module, module_ifc, plan_halls, stamped_plan
from ictdesign.planning import Requirement
from ictdesign.planning.modules import Hall, Power, compose, compose_draft
from ictdesign.planning.reference import PlanningError
from ictdesign.spaces.capacity import report

POD = module("pod-ai-10x40")


def need(gpus: int = 4608, phases: int = 1) -> Requirement:
    return Requirement("Study", system="dgx-gb200", gpus=gpus, availability="F3",
                       utility_kw=20000, phases=phases)  # fmt: skip


def test_copies_fill_halls_and_rows_name_their_copy():
    h = plan_halls(need(), POD)  # 64 compute racks: six whole pods and four racks of a 7th
    copies = h.copies["DH-1"]
    assert [c.key for c in copies][-1] == "module:POD-7" and len(copies) == 7
    rows = h.plan.spaces[0].rows
    assert sum(r.racks.value for r in rows) == 64
    assert (rows[-1].name, rows[-1].racks.value) == ("POD-7 A", 4)
    assert h.plan.spaces[0].area_m2.source.startswith("Hall: 7 copies of pod-ai-10x40 on a 3")


def test_racks_per_hall_splits_into_halls_of_whole_copies():
    h = plan_halls(need(), POD, racks_per_hall=25, copy_prefix="P")  # two pods a hall
    assert {k: len(v) for k, v in h.copies.items()} == {"DH-1": 2, "DH-2": 2, "DH-3": 2,
                                                        "DH-4": 1}  # fmt: skip
    assert h.copies["DH-2"][0].key == "module:P-3"  # numbered across halls
    assert report(h.plan).problems == ()


def test_hall_grid_and_floor_fit_the_copies():
    h = plan_halls(need(), POD)  # 7 copies on 3 × 3
    xs = sorted({c.at.x_mm for c in h.copies["DH-1"]})
    assert xs == [0, 3000, 6000]
    assert h.layouts["DH-1"].floor.outline[2] == (9000, 13620)
    area = h.plan.spaces[0].area_m2.value
    assert area == pytest.approx(9 * 13.62 * 1.0 * (1 + _circulation()), abs=0.1)


def _circulation() -> float:
    from ictdesign.planning.reference import default

    return default("hall-circulation-fraction").value


def test_the_halls_go_on_to_sheets_and_ifc():
    h = plan_halls(need(1152), POD)
    copies, layout = h.copies["DH-1"], h.layouts["DH-1"]
    assert stamped_plan(layout, copies).title == "DH-1: stamped plan"
    groups = [g.key for g in module_ifc(layout, copies).groups if g.object_type == "MODULE"]
    assert groups == ["module:POD-1",
                                                                  "module:POD-2"]  # fmt: skip
    assert len(flatten(layout, copies)) == 20 and len(layout.racks) == 20


def test_other_steps_keep_their_settings_and_a_given_hall_is_replaced():
    h = plan_halls(need(), POD, [Power(), Hall(racks_per_row=4)])
    assert len(h.copies["DH-1"]) == 7  # the module hall, not rows of four


def test_compose_draft_is_compose_with_its_draft():
    plain = compose(need())
    draft = compose_draft(need())
    assert draft.plan == plain and draft.stamps == {}


def test_a_module_without_racks_or_size_is_refused():
    with pytest.raises(PlanningError, match="needs racks and a size_mm"):
        plan_halls(need(), Module("empty", "Empty", size_mm=(1000, 1000)))
