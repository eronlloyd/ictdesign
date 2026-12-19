"""The connector, pluggable and telco sheets (#417): each value is the model's."""

import doctest

import pytest

from ictdesign.copper import telco
from ictdesign.optical import ethernet
from ictdesign.parts import plugs
from ictdesign.refsheets import pluggables, sheet
from ictdesign.refsheets import telco as telco_sheets

SLUGS = ("transceiver-names", "breakouts", "plug-id-card", "rf-connectors", "telco-console")


@pytest.mark.parametrize("module", [pluggables, telco_sheets, telco, ethernet, plugs])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_connectors(slug):
    s = sheet(slug)
    assert s.category == "Connectors and pluggables"
    assert all(not s.check(f) for f in s.formats)


def test_the_25_pair_sheet_is_listed_under_copper():
    s = sheet("25-pair-color-code")
    assert s.category == "Copper"
    assert all(not s.check(f) for f in s.formats)


def test_a_name_decodes_part_by_part():
    n = ethernet.decode("100GBASE-SR4")
    assert (n.gbps, n.code, n.lanes, n.medium) == (100, "SR", 4, "multimode fiber")
    assert n.lane_gbps == 25


def test_a_name_off_the_notation_is_refused():
    with pytest.raises(ethernet.PmdError):
        ethernet.decode("SR4-100G")


def test_breakouts_divide_the_lanes_evenly():
    assert [(k, p.name) for k, p in ethernet.breakouts("400GBASE-DR4")] == [(4, "100GBASE-DR")]
    assert ethernet.breakouts("400GBASE-SR4.2") == []


def test_the_rf_plugs_are_drawn_beside_the_data_plugs():
    rf = plugs.rf_plugs()
    assert {"n", "sma", "bnc", "tnc", "4-3-10"} <= set(rf)
    assert rf["rp-sma"].center == "socket"
    assert plugs.plug("bnc") is rf["bnc"]
    assert not set(rf) & set(plugs.plugs())


def test_pair_colors_by_hand():
    # Pair 6: second tip color (red), first ring color (blue). Pair 25: violet-slate.
    assert telco.pair_colors(6) == ("red", "blue")
    assert telco.pair_colors(25) == ("violet", "slate")
    assert telco.pair_colors(26) == telco.pair_colors(1)  # the next binder repeats them
    with pytest.raises(telco.TelcoError):
        telco.pair_colors(0)


def test_rj21_puts_the_tip_on_25_plus_n():
    assert telco.rj21_pins(1) == (26, 1)
    assert telco.rj21_pins(25) == (50, 25)


def test_rollover_reverses_the_pins():
    assert [telco.rollover(p) for p in range(1, 9)] == [8, 7, 6, 5, 4, 3, 2, 1]
