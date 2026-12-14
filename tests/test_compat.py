"""Keeping old call shapes working while they are deprecated (#285)."""

import pytest

from ictdesign._compat import keywords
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


def test_a_library_calculation_names_its_quantities():
    c = conductor("12 AWG Cu")
    assert loop_ohm(c, 50, sets=2) == loop_ohm(c, 50) / 2
    with pytest.warns(DeprecationWarning, match="Pass temperature_c to loop_ohm"):
        assert loop_ohm(c, 50, 75) == loop_ohm(c, 50, temperature_c=75)


def test_plan_quantities_carry_mm_and_the_old_names_warn():
    from ictdesign.spaces.floor import Grid, Layout, PlacedRack, pack
    from ictdesign.spaces.hall import top, top_mm
    from ictdesign.spaces.rack_views import frame
    from ictdesign.spaces.racks import Rack, rack_type

    rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
    with pytest.warns(DeprecationWarning, match=r"PlacedRack\(x=\.\.\.\) is now"):
        p = PlacedRack(rack, x=1200, y_mm=600)
    assert (p.x_mm, p.box_mm) == (1200, (1200, 600, 1800, 1670))
    with pytest.warns(DeprecationWarning, match="PlacedRack.box is now PlacedRack.box_mm"):
        assert p.box == p.box_mm
    with pytest.warns(DeprecationWarning, match="Grid.pitch is now"):
        assert Grid(pitch_mm=1200).pitch == 1200
    f = frame(rack.rack_type)
    with pytest.warns(DeprecationWarning, match="Frame.height is now"):
        assert f.height == f.height_mm == top_mm(p)
    with pytest.warns(DeprecationWarning, match=r"top\(\) is now top_mm"):
        assert top(p) == top_mm(p)
    from tests.test_floor import room

    with pytest.warns(DeprecationWarning, match=r"pack\(step=\.\.\.\) is now pack\(step_mm"):
        old = pack(Layout(room()), rack, step=100)
    assert old == pack(Layout(room()), rack, step_mm=100)


def test_draw_geometry_ifc_and_refsheets_take_options_by_keyword():
    from ictdesign.draw import Drawing
    from ictdesign.draw.chart import nice_ticks
    from ictdesign.draw.svg import to_svg
    from ictdesign.refsheets.layout import notice

    with pytest.warns(DeprecationWarning, match="by keyword"):
        assert nice_ticks(0, 10, 5) == nice_ticks(0, 10, count=5)
    with pytest.warns(DeprecationWarning, match="standalone"):
        to_svg(Drawing(), "", True)
    assert notice("2026", "ictdesign.dev", license="CC BY 4.0").endswith("CC BY 4.0")
