import doctest

import pytest

from ictdesign.data import rows
from ictdesign.power import ampacity as module
from ictdesign.power.ampacity import (
    AmpacityError,
    adjustment_factor,
    ambient_factor,
    ampacity,
    protection_max_a,
    size_for,
    table_a,
    termination_c,
)
from ictdesign.power.conductors import conductor, size


def test_the_module_examples_run():
    assert doctest.testmod(module).failed == 0


def test_every_ampacity_row_names_a_size_the_conductor_table_has():
    for r in rows("ampacity", "ampacity"):
        assert size(r["size"]).slug == r["size"]
        columns = [r.get(f"c{t}_a") for t in (60, 75, 90)]
        present = [a for a in columns if a is not None]
        assert present == sorted(present) and r["material"] in ("cu", "al")


def test_ampacity_grows_with_size_in_each_column():
    for material in ("cu", "al"):
        found = [r for r in rows("ampacity", "ampacity") if r["material"] == material]
        found.sort(key=lambda r: size(r["size"]).area_mm2)
        values = [r["c90_a"] for r in found]
        assert values == sorted(values) and len(set(values)) == len(values)


def test_table_values():
    assert table_a(conductor("14 AWG Cu"), 60) == 15
    assert table_a(conductor("1/0 AWG Cu"), 75) == 150
    assert table_a(conductor("500 kcmil Al"), 90) == 350
    assert table_a(conductor("12 AWG TC"), 90) == table_a(conductor("12 AWG Cu"), 90)
    assert table_a(conductor("12 AWG CCA"), 75) == table_a(conductor("12 AWG Al"), 75)
    with pytest.raises(AmpacityError, match="no 60"):
        table_a(conductor("16 AWG Cu"), 60)
    with pytest.raises(AmpacityError, match="has no"):
        table_a(conductor("4 mm² Cu"))
    with pytest.raises(AmpacityError, match="column"):
        table_a(conductor("12 AWG Cu"), 105)


def test_ambient_factor_matches_the_nec_table():
    # NEC Table 310.15(B)(1)(1), 36 to 40 °C row and 51 to 55 °C row.
    assert [round(ambient_factor(t, 40), 2) for t in (60, 75, 90)] == [0.82, 0.88, 0.91]
    assert [round(ambient_factor(t, 55), 2) for t in (60, 75, 90)] == [0.41, 0.67, 0.76]
    assert ambient_factor(90, 30) == 1
    with pytest.raises(AmpacityError, match="carries nothing"):
        ambient_factor(60, 60)


def test_adjustment_factor_by_count():
    assert [adjustment_factor(n) for n in (1, 3, 4, 7, 10, 21, 31, 41, 90)] == [
        1,
        1,
        0.8,
        0.7,
        0.5,
        0.45,
        0.4,
        0.35,
        0.35,
    ]
    with pytest.raises(AmpacityError):
        adjustment_factor(0)


def test_terminations():
    assert termination_c(conductor("1 AWG Cu")) == 60
    assert termination_c(conductor("1/0 AWG Cu")) == 75
    assert termination_c(conductor("1/0 AWG Cu"), rating_a=100) == 60
    assert termination_c(conductor("12 AWG Cu"), marked_75=True) == 75
    big = ampacity(conductor("500 kcmil Cu"), 90, rating_a=400)
    assert big.termination_c == 75 and big.allowable_a == 380


def test_small_conductor_limits_by_edition():
    assert protection_max_a(conductor("14 AWG Cu")) == 15
    assert protection_max_a(conductor("12 AWG TC")) == 20
    assert protection_max_a(conductor("10 AWG CCA")) == 25
    assert protection_max_a(conductor("8 AWG Cu")) is None
    assert protection_max_a(conductor("14 AWG CCA"), "2023") is None
    assert protection_max_a(conductor("14 AWG CCA"), "2026") == 10
    with pytest.raises(AmpacityError, match="edition"):
        protection_max_a(conductor("14 AWG Cu"), "2017")


def test_size_for():
    assert size_for(42, continuous=True).text == "6 AWG Cu"
    assert size_for(16, rating_a=20).text == "12 AWG Cu"
    assert size_for(100, material="al", insulation_c=75, marked_75=True).text == "1 AWG Al"
    assert size_for(380, rating_a=400).text == "600 kcmil Cu"  # no 240.4(B) next size up
    with pytest.raises(AmpacityError, match="No conductor"):
        size_for(2000)
