"""The copper sheets (#417): each value is the model's."""

import doctest

import pytest

from ictdesign.copper import media
from ictdesign.power import poe
from ictdesign.refsheets import categories, poe_bundles, sheet

SLUGS = ("poe-bundle-limits", "cable-categories")


@pytest.mark.parametrize("module", [poe_bundles, categories])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_copper(slug):
    s = sheet(slug)
    assert s.category == "Copper"
    assert all(not s.check(f) for f in s.formats)


def test_a_bundle_at_its_limit_passes_and_one_more_fails():
    n = poe_bundles.most("Type 4", 24, "conduit")
    assert poe.bundle(n, 0.96, awg=24, installed_in="conduit").passes
    assert not poe.bundle(n + 1, 0.96, awg=24, installed_in="conduit").passes


def test_conduit_holds_fewer_cables_than_open_air():
    for t in poe_bundles.TYPES:
        for a in poe_bundles.AWGS:
            assert poe_bundles.most(t, a, "conduit") <= poe_bundles.most(t, a, "air")


@pytest.mark.parametrize("code", categories.CODES)
def test_each_section_draws_its_screens(code):
    s = media.shielding(code)
    d = categories.section(code)
    foils = [c for c in d.items if getattr(c, "stroke", None) == categories.FOIL]
    braids = [c for c in d.items if getattr(c, "stroke", None) == categories.BRAID]
    assert len(foils) == (4 if s.pairs else 0) + ("foil" in s.overall)
    assert len(braids) == ("braid" in s.overall)
