import doctest

import pytest

from ictdesign.errors import ICTDesignError
from ictdesign.network.wireless import bands as mod
from ictdesign.network.wireless.bands import SERVICES, Band, BandError, band, bands, bands_at


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_every_row_loads_and_makes_sense():
    found = bands()
    assert len(found) >= 15
    assert {b.service for b in found} == set(SERVICES)
    for b in found:
        assert b.low_mhz < b.high_mhz
        edges = [r for seg in b.segments for r in seg.ranges_mhz] or b.ranges_mhz
        assert all(b.contains(lo) and b.contains(hi) for lo, hi in edges)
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


def test_segments_leave_gaps_out():
    w = band("wifi-5g")
    assert not w.contains(5400) and bands_at(5400) == ()
    assert [s.name for s in w.segments if s.dfs] == ["U-NII-2A", "U-NII-2C"]
    six = band("6 GHz")
    assert [s.name for s in six.segments if s.standard_power] == ["U-NII-5", "U-NII-7"]
    assert six.segment_at(6450).name == "U-NII-6"
    assert band("ps-800").segment_at(807).name == "NPSPAC"
    assert band("n77").contains(3800) and not band("n77").contains(3600)
    assert band("band-14").segment_at(760) is None  # no segments: the whole band


def test_nothing_assumes_uplink_below_downlink():
    # Bands 13 and 14 (and 71) send uplink above downlink.
    for slug in ("band-13", "band-14", "band-71"):
        b = band(slug)
        assert b.uplink_mhz[0] > b.downlink_mhz[0]
        assert b.low_mhz == b.downlink_mhz[0] and b.high_mhz == b.uplink_mhz[1]
        assert b.contains(b.uplink_mhz[1]) and b.contains(b.downlink_mhz[0])


def test_segments_that_dont_fit_are_refused():
    from ictdesign.network.wireless.bands import Segment

    base = {"slug": "x", "name": "X", "source": "s", "service": "wifi", "duplex": "tdd"}
    with pytest.raises(BandError, match="outside"):
        Band(**base, mhz=(10, 20), segments=(Segment("a", mhz=(15, 25)),))
    with pytest.raises(BandError, match="the way"):
        Band(**base, mhz=(10, 20), segments=(Segment("a", downlink_mhz=(11, 12)),))
