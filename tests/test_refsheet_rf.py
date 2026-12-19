"""The radio bands and DAS link budget sheets (#417): each value is the model's, by hand."""

import doctest
import math

import pytest

from ictdesign.network.wireless.bands import bands
from ictdesign.network.wireless.das import downlink, uplink
from ictdesign.refsheets import das_budget, rf_bands_sheet, sheet


@pytest.mark.parametrize("module", [rf_bands_sheet, das_budget])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", ["radio-bands", "das-link-budget"])
def test_each_sheet_fits_every_format_and_is_filed(slug):
    s = sheet(slug)
    assert s.category == "Wireless and DAS"
    assert all(not s.check(f) for f in s.formats)


def test_the_strip_shows_every_band_once():
    shown = [b.slug for _, bs in rf_bands_sheet.ordered() for b in bs]
    assert sorted(shown) == sorted(b.slug for b in bands())


def test_free_space_by_hand():
    # Friis: 20 log10(4 pi d / lambda), lambda = c / f.
    row = next(r for r in rf_bands_sheet.spot_rows() if r[0] == "850")
    lam = 299_792_458 / 860e6
    assert row[4] == f"{20 * math.log10(4 * math.pi * 10 / lam):.1f} dB"


def test_the_ledger_lands_where_the_das_model_does():
    down, up = das_budget.mhz()
    t = das_budget.tree()
    a = downlink(t, mhz=down).antenna(das_budget.weakest())
    steps = das_budget.path(a.name, down)
    per_ch = t.source.per_channel_dbm + sum(g for _, g in steps)
    assert per_ch == pytest.approx(a.per_channel_dbm, abs=0.01)
    u = uplink(t, mhz=up, bda_noise_figure_db=das_budget.BDA_NF_DB).antenna(a.name)
    assert sum(g for _, g in das_budget.path(a.name, up)) == pytest.approx(u.path_gain_db, abs=0.01)


def test_the_margin_is_what_reaches_the_radio_over_the_code_level():
    rows = {r[0]: r[2] for r in das_budget.downlink_rows()}
    margin = das_budget.downlink_at_radio_dbm() - -95.0
    assert rows["Margin over the IFC level"] == f"{margin:+.1f} dB"
