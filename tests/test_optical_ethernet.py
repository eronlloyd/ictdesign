"""Ethernet optical PMDs and their reach by fiber category (``optical.ethernet``, #417)."""

import pytest

from ictdesign.optical.ethernet import CATEGORIES, PmdError, pmd, pmds


def test_every_pmd_has_a_reach_a_source_and_a_known_connector():
    for p in pmds():
        assert (p.source and "Clause" in p.source) or "802.3df" in p.source or " MSA, " in p.source
        assert p.connector in ("LC duplex", "MPO-12", "MPO-16")
        assert any(p.reach_m(c) for c in CATEGORIES)
        if p.mode == "single":
            assert p.reach_m("smf") and p.reach_m("OM4") is None
        else:
            assert p.reach_m("smf") is None and p.reach_m("om3") <= p.reach_m("om4")


def test_lookup_by_name_or_slug_in_any_case():
    assert pmd("400GBASE-SR4.2") is pmd("400gbase-sr4-2")
    assert pmd("10gbase-lr").reach_m("OS2") == 10000
    assert [p.mode for p in pmds("single")] == ["single"] * len(pmds("single"))


def test_unknown_names_and_categories_are_refused():
    with pytest.raises(PmdError, match="No PMD"):
        pmd("10GBASE-XX")
    with pytest.raises(PmdError, match="category"):
        pmd("10GBASE-SR").reach_m("OM9")
    with pytest.raises(PmdError, match="mode"):
        pmds("few")
