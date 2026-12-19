"""The copper certification sheet (#417): its limits are copper.transmission's."""

import doctest

from ictdesign.copper.transmission import limits
from ictdesign.refsheets import copper_cert, sheet


def test_module_doctests():
    assert doctest.testmod(copper_cert).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_testing():
    s = sheet("copper-certification")
    assert s.category == "Testing and OTDR"
    assert all(not s.check(f) for f in s.formats)


def test_each_line_stops_at_its_category_and_matches_the_model():
    for key, _ in copper_cert.CHARTS:
        for s in copper_cert.series(key):
            lim = limits(s.name)
            for f, v in zip(copper_cert.MHZ, s.values, strict=True):
                assert (v is None) == (f > lim.max_mhz)
                if v is not None:
                    assert v == lim.at(f)[key]


def test_insertion_loss_rises_and_next_falls_with_frequency():
    il = [v for v in copper_cert.series("il_db")[2].values if v is not None]
    nxt = [v for v in copper_cert.series("next_db")[2].values if v is not None]
    assert il == sorted(il) and nxt == sorted(nxt, reverse=True)
