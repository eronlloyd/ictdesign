import doctest

import pytest

from ictdesign.errors import ICTDesignError
from ictdesign.wireless import bands as mod
from ictdesign.wireless.bands import SERVICES, Band, BandError, band, bands, bands_at


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_every_row_loads_and_makes_sense():
    found = bands()
    assert len(found) >= 15
    assert {b.service for b in found} == set(SERVICES)
    for b in found:
        assert b.low_mhz < b.high_mhz
        assert b.contains(b.low_mhz) and b.contains(b.high_mhz)
        assert band(b.slug) is b
        for alias in b.aliases:
            assert band(alias).slug == b.slug, alias


def test_aliases_are_unique():
    seen = {}
    for b in bands():
        for name in (b.slug, b.name, *b.aliases):
            key = mod._key(name)
            assert seen.setdefault(key, b.slug) == b.slug, name


def test_band_14_by_hand():
    b = band("FirstNet")
    assert b.paired
    assert b.bandwidth_mhz == 10
    assert b.downlink_mhz == (758, 768) and b.uplink_mhz == (788, 798)
    assert not b.contains(770)


def test_lookup_is_forgiving_about_case_and_spacing():
    assert band("band14").slug == band("BAND 14").slug == "band-14"
    with pytest.raises(BandError, match="Known bands"):
        band("Band 99")


def test_by_service_and_frequency():
    assert all(b.service == "wifi" for b in bands("wifi"))
    with pytest.raises(BandError):
        bands("radar")
    assert [b.slug for b in bands_at(1940)] == ["band-2", "band-25"]
    assert bands_at(10) == ()


def test_rows_that_dont_make_sense_are_refused():
    base = {"slug": "x", "name": "X", "source": "s"}
    with pytest.raises(BandError):
        Band(**base, service="radar", duplex="tdd", mhz=(1, 2))
    with pytest.raises(BandError):
        Band(**base, service="wifi", duplex="half", mhz=(1, 2))
    with pytest.raises(BandError):
        Band(**base, service="cellular", duplex="fdd", mhz=(1, 2))
    with pytest.raises(BandError):
        Band(**base, service="cellular", duplex="tdd", downlink_mhz=(1, 2), uplink_mhz=(3, 4))
    with pytest.raises(BandError):
        Band(**base, service="wifi", duplex="tdd", mhz=(5, 2))
    assert issubclass(BandError, ICTDesignError)
