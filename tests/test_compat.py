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
