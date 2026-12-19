"""The PON split-plan and units sheets (#417): each value is the model's, checked by hand."""

import doctest
import math

import pytest

from ictdesign.refsheets import pon_splits, sheet, units_sheet


@pytest.mark.parametrize("module", [pon_splits, units_sheet])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize(
    ("slug", "category"),
    [("split-plans", "PON and FTTx"), ("units-for-ict", "Standards and units")],
)
def test_each_sheet_fits_every_format_and_is_filed(slug, category):
    s = sheet(slug)
    assert s.category == category
    assert all(not s.check(f) for f in s.formats)


def test_every_plan_serves_32_or_64_onts():
    assert [r[1] for r in pon_splits.plan_rows()] == ["32", "64", "32", "32", "32", "64"]


def test_a_cascade_to_64_fails_b_plus_and_passes_c_plus():
    # The worst ONT's loss against each class's maximum: B+ 28 dB, C+ 32 dB.
    w = pon_splits.worst((8, 8), "gpon-b-plus")
    assert w.loss.total_db > 28.0
    assert pon_splits.worst((8, 8), "gpon-c-plus").margin_db > 0


def test_c_plus_leaves_four_more_db_than_b_plus():
    for sp in pon_splits.PLANS:
        b = pon_splits.worst(sp, "gpon-b-plus").margin_db
        c = pon_splits.worst(sp, "gpon-c-plus").margin_db
        assert c - b == pytest.approx(4.0)


def test_decibels_by_hand():
    rows = dict(units_sheet.db_rows())
    assert rows["10 dB"] == "× 10" and rows["30 dB"] == "× 1,000"
    assert rows["3 dB"] == f"× {10**0.3:.2f}"


def test_awg_area_by_hand():
    # ASTM B258: d = 0.005 in x 92^((36 - n)/39); 12 AWG is 2.05 mm, 3.31 mm2.
    d_mm = 0.005 * 25.4 * 92 ** ((36 - 12) / 39)
    row = next(r for r in units_sheet.awg_rows() if r[0] == "12 AWG")
    assert row[2] == f"{d_mm:.2f} mm"
    assert row[1] == f"{math.pi * d_mm**2 / 4:.2f} mm²"
