"""Keeping old call shapes working while they are deprecated (#285)."""

from dataclasses import dataclass

import pytest

from ictdesign._compat import keywords, renamed
from ictdesign.power.conductors import conductor, loop_ohm


@keywords("scale", "offset")
def _shift(x, y=0.0, *, scale=1.0, offset=0.0):
    return (x + y) * scale + offset


def test_keywords_still_take_old_positional_calls_and_warn():
    assert _shift(1, 2, scale=3) == 9
    with pytest.warns(DeprecationWarning, match=r"Pass scale, offset to _shift\(\) by keyword"):
        assert _shift(1, 2, 3, 1) == 10
    with pytest.warns(DeprecationWarning, match="Pass scale to"):
        assert _shift(1, 2, 3, offset=1) == 10


def test_keywords_refuse_too_many_or_twice():
    with pytest.raises(TypeError, match="at most 4 arguments"):
        _shift(1, 2, 3, 4, 5)
    with pytest.raises(TypeError, match="'scale' twice"):
        _shift(1, 2, 3, scale=4)


def test_a_renamed_function_still_works_and_warns():
    from ictdesign.power.ups import Ups, calculate, check

    ups = Ups("UPS-A", 3, 3)
    with pytest.warns(DeprecationWarning, match=r"power.ups.check\(\) is now power.ups.calculate"):
        assert check(ups, [1000]) == calculate(ups, [1000])


def test_a_library_calculation_names_its_quantities():
    c = conductor("12 AWG Cu")
    assert loop_ohm(c, 50, sets=2) == loop_ohm(c, 50) / 2
    with pytest.raises(TypeError, match="positional"):
        loop_ohm(c, 50, 75)


@renamed(pitch="pitch_mm")
@dataclass
class _Grid:
    pitch_mm: float


def test_a_renamed_field_works_by_both_names():
    with pytest.warns(DeprecationWarning, match=r"_Grid\(pitch=\.\.\.\) is now"):
        grid = _Grid(pitch=1200)
    with pytest.warns(DeprecationWarning, match="_Grid.pitch is now _Grid.pitch_mm"):
        assert grid.pitch == grid.pitch_mm == 1200
    with pytest.raises(TypeError, match="both 'pitch' and 'pitch_mm'"):
        _Grid(pitch=1, pitch_mm=2)


def test_draw_geometry_ifc_and_refsheets_take_options_by_keyword():
    from ictdesign.draw import Drawing
    from ictdesign.draw.chart import nice_ticks
    from ictdesign.draw.svg import to_svg
    from ictdesign.refsheets.layout import notice

    with pytest.raises(TypeError, match="positional"):
        nice_ticks(0, 10, 5)
    with pytest.raises(TypeError, match="positional"):
        to_svg(Drawing(), "", True)
    assert notice("2026", "ictdesign.dev", license="CC BY 4.0").endswith("CC BY 4.0")
