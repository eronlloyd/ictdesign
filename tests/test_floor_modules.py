"""spaces.floor split into model, checks, capacity and plan (#130): the old names still
import from spaces.floor, and the plan geometry it used is public in geometry.plan."""

import annotationlib

from ictdesign.geometry import plan
from ictdesign.spaces import floor, floor_capacity, floor_checks, floor_plan


def test_names_stay_importable_from_floor():
    assert floor.floor_plan is floor_plan.floor_plan
    assert floor.capacity is floor_capacity.capacity
    assert floor.pack is floor_capacity.pack
    assert floor.Candidate is floor_capacity.Candidate
    assert floor.rect is plan.rect
    assert floor.polygon_area is plan.polygon_area
    for name in floor.__all__:
        assert hasattr(floor, name), name


def test_layout_check_runs_floor_checks():
    fl = floor.Floor("Room", plan.rect(0, 0, 6000, 4000))
    layout = floor.Layout(fl)
    assert layout.check() == floor_checks.check_layout(layout) == []


def test_layout_fields_are_typed():
    hints = annotationlib.get_annotations(floor.Layout, format=annotationlib.Format.STRING)
    assert hints["containment"] == "list[Containment]"
    assert hints["heights"] == "Heights | None"
    assert hints["outlets"] == "list[Outlet]"


def test_box_inside_and_line_spans():
    ell = [(0, 0), (4000, 0), (4000, 2000), (2000, 2000), (2000, 4000), (0, 4000)]
    assert plan.box_inside((0, 0, 1000, 1000), ell)
    assert not plan.box_inside((1500, 1500, 2500, 2500), ell)  # over the inside corner
    assert plan.line_spans(ell, 3000, True) == [(0.0, 2000.0)]
    assert plan.line_spans(ell, 3000, False) == [(0.0, 2000.0)]
    assert plan.polygon_area(ell) == 12_000_000.0
