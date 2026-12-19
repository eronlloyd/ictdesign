"""The cable listings and standards map sheets (#417), and the listings they read."""

import doctest

import pytest

from ictdesign.cabling import listings as lst
from ictdesign.refsheets import listings_sheet, sheet, standards_map


@pytest.mark.parametrize("module", [lst, listings_sheet, standards_map])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", ["cable-listings", "which-standard"])
def test_each_sheet_fits_every_format_and_is_filed(slug):
    s = sheet(slug)
    assert s.category == "Standards and units"
    assert all(not s.check(f) for f in s.formats)


def test_every_replacement_is_a_known_listing_no_less_demanding():
    rank = {s: i for i, s in enumerate(lst.SPACES)}
    for x in lst.listings():
        for code in x.replaces:
            other = lst.listing(code)
            assert rank[other.space] >= rank[x.space], (x.code, code)


def test_a_plenum_cable_replaces_its_whole_family():
    for x in lst.listings():
        if x.space == "plenum":
            family = [y.code for y in lst.listings() if y.family == x.family and y is not x]
            assert set(family) <= set(x.replaces)


def test_nothing_replaces_a_plenum_listing_from_a_weaker_family():
    assert [s.code for s in lst.substitutes("CMP")] == []
    assert [s.code for s in lst.substitutes("OFCP")] == ["OFNP"]
    assert not lst.may_replace("CL2P", "CL3P")


def test_unknown_listing_names_the_known_ones():
    with pytest.raises(lst.ListingError, match="CMP"):
        lst.listing("XYZ")


def test_every_topic_cites_something():
    for t in standards_map.topics():
        assert t["us"] != "—" or t["international"] != "—", t["slug"]
