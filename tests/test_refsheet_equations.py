"""The common equations sheet (#417): each result is the library's, checked by hand."""

import doctest
import math

import pytest

from ictdesign.refsheets import equations_sheet as eqs
from ictdesign.refsheets import sheet


def test_module_doctests():
    assert doctest.testmod(eqs).failed == 0


def test_the_sheet_fits_every_format_and_is_filed():
    s = sheet("common-equations")
    assert s.category == "Standards and units"
    assert all(not s.check(f) for f in s.formats)


def test_results_by_hand():
    r = eqs.results()
    assert r["dbm"] == pytest.approx(10 * math.log10(eqs.POWER_MW), abs=0.01)
    v, rr, pd = eqs.POE["voltage_v"], eqs.POE["channel_ohm"], eqs.POE["pd_w"]
    current = (v - math.sqrt(v**2 - 4 * rr * pd)) / (2 * rr)
    assert r["pse_w"] == pytest.approx(v * current, abs=0.01)
    assert r["fill_pct"] == pytest.approx(
        100 * eqs.FILL_COUNT * math.pi * r["od_mm"] ** 2 / 4 / r["conduit_mm2"], abs=0.1
    )
    w, mu = eqs.PULL["weight_kg_per_m"], eqs.PULL["friction"]
    assert r["straight_n"] == pytest.approx(w * eqs.G * mu * eqs.PULL["straight_m"], rel=0.01)
    assert r["bend_n"] == pytest.approx(r["straight_n"] * math.exp(mu * math.pi / 2), rel=0.01)


def test_every_card_reads_aloud_to_its_result():
    r = eqs.results()
    alts = [e.alt for _, e, _ in eqs.equations()]
    assert alts[2].endswith(f"equals {r['drop_v']:g} V")
