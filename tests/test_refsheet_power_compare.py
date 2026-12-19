"""The power side-by-side sheet (#417) and the power-limited classes it reads."""

import doctest

import pytest

from ictdesign.power import limited
from ictdesign.power.conductors import conductor, loop_ohm
from ictdesign.refsheets import power_compare as pc
from ictdesign.refsheets import sheet


@pytest.mark.parametrize("module", [limited, pc])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_power():
    s = sheet("power-side-by-side")
    assert s.category == "Power"
    assert all(not s.check(f) for f in s.formats)


def test_class_2_by_hand():
    # 100 VA at 24 V is 4.17 A; past where that drops 10 %, the drop limits the current.
    r = loop_ohm(conductor("18 AWG Cu"), 5.0)
    i = 100 / 24
    assert limited.delivered_w("class-2", 24, conductor("18 AWG Cu"), 5.0) == pytest.approx(
        i * (24 - i * r), abs=0.1
    )


def test_a_source_over_its_class_voltage_is_refused():
    with pytest.raises(limited.LimitedError):
        limited.delivered_w("class-2", 100, conductor("18 AWG Cu"), 10)


def test_poe_stops_at_a_channel_and_power_falls_with_distance():
    for name, values in pc.systems():
        shown = [v for v in values if v is not None]
        assert shown == sorted(shown, reverse=True), name
    assert pc.poe_w(8, 101) is None
