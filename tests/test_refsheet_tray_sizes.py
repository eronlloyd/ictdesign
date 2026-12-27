import doctest

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways import tray
from ictdesign.refsheets import sheet, tray_sizes
from ictdesign.refsheets.tray_sizes import (
    IN2,
    allowed_mm2,
    families,
    fill_rows,
    size_rows,
    sizes_table,
)
from ictdesign.units import in_to_mm


def test_module_doctests():
    assert doctest.testmod(tray_sizes).failed == 0


def test_the_engine_reads_the_same_sizes():
    f = families()["tray"]
    assert f.widths_in == tray.TRAY_WIDTHS_IN
    assert f.depths_in == tray.TRAY_DEPTHS_IN
    for fam in families().values():
        assert len(fam.widths_mm) == len(fam.widths_in)
        assert len(fam.depths_mm) == len(fam.depths_in)
        # each metric nominal size is within 3 % of its inch size
        for w_in, w_mm in zip(fam.widths_in, fam.widths_mm, strict=True):
            assert w_mm == pytest.approx(in_to_mm(w_in), rel=0.03)


@pytest.mark.parametrize(("carrier", "w_in", "d_in"),
                         [("ladder", 12, 4), ("solid", 24, 6), ("solid", 18, 8),
                          ("basket", 2, 2)])  # fmt: skip
def test_allowed_area_matches_the_fill_check(carrier, w_in, d_in):
    """The sheet's allowed area is the engine's max_area_mm2 for the same tray."""
    w, d = in_to_mm(w_in), in_to_mm(d_in)
    result = tray.calculate("nec", tray_sizes.FILL_SLUG[carrier], w, d, [CableLine.of("cat6", 1)])
    assert allowed_mm2(carrier, w, d) == pytest.approx(result.max_area_mm2)


def test_hand_calculation():
    # 24 x 6 in: 144 in², 1,728 in³/ft; 50 % = 72 in², 40 % = 57.6 in²
    row = size_rows("tray", False)[4]
    assert row[0] == "24 in" and row[4] == "144 · 1,728"
    assert fill_rows("tray", False)[4][4] == "72 / 57.6"
    # 600 x 150 mm metric: 900 cm², 90 L/m
    assert size_rows("tray", True)[4][4] == "900 · 90"
    assert allowed_mm2("ladder", in_to_mm(36), in_to_mm(8)) / IN2 == pytest.approx(108)


def test_data_tables():
    t, b = sizes_table("tray"), sizes_table("basket")
    assert len(t.rows) == 7 * 5 and len(b.rows) == 12 * 3
    assert all(r["source"] for r in (*t.rows, *b.rows))
    assert "fill_40_in2" not in b.rows[0]


def test_the_sheet_fits_every_format():
    s = sheet("cable-tray-sizes")
    assert s.category == "Pathways and spaces"
    assert s.pages == 3
    assert all(not s.check(f) for f in s.formats)
    assert any("NEMA BI 50015" in v for v in s.verify)
