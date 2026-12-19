"""The rack anatomy sheet (#417) and the EIA/ECA-310 rail dimensions behind it."""

import doctest
from itertools import pairwise

import pytest

from ictdesign.refsheets import rack_anatomy_sheet, sheet
from ictdesign.spaces import rails
from ictdesign.spaces.rails import (
    RailError,
    hole_centers_mm,
    rail,
    rail_dimensions,
    unit_of_hole_mm,
)


def test_module_doctests():
    assert doctest.testmod(rack_anatomy_sheet).failed == 0
    assert doctest.testmod(rails).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_pathways_and_spaces():
    s = sheet("rack-anatomy")
    assert s.category == "Pathways and spaces"
    assert all(not s.check(f) for f in s.formats)


def test_every_dimension_agrees_in_mm_and_inches():
    for d in rail_dimensions().values():
        assert d.length_mm == pytest.approx(d.length_in * 25.4, abs=0.06), d.slug
        assert d.source and d.needs_validation


def test_the_holes_repeat_five_eighths_five_eighths_one_half():
    c = hole_centers_mm(3)
    steps = [round(b - a, 4) for a, b in pairwise(c)]
    assert steps == [15.875, 15.875, 12.7] * 2 + [15.875, 15.875]
    # The three pitches add up to one unit.
    assert 2 * rail("long-pitch").length_mm + rail("short-pitch").length_mm == pytest.approx(
        rail("unit").length_mm
    )


def test_each_hole_lies_in_its_own_unit():
    assert [unit_of_hole_mm(c) for c in hole_centers_mm(2)] == [1, 1, 1, 2, 2, 2]


def test_a_panel_clears_its_unit_and_the_holes_fit_the_panel():
    assert rail("panel-height").length_mm < rail("unit").length_mm
    assert (
        rail("opening").length_mm < rail("hole-spacing").length_mm < rail("panel-width").length_mm
    )


def test_unknown_slugs_and_zero_units_are_refused():
    with pytest.raises(RailError):
        rail("nope")
    with pytest.raises(RailError):
        hole_centers_mm(0)
