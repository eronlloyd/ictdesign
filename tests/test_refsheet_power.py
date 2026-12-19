"""The power sheets (#417): each value is the model's, checked by hand where it can be."""

import doctest
from itertools import pairwise

import pytest

from ictdesign.power import podl
from ictdesign.power.conductors import conductor
from ictdesign.refsheets import dc_plant, fmp_sheet, sheet, spe, ups_sheet

SLUGS = ("spe-and-podl", "dc-plants", "ups-topologies", "fault-managed-power")


@pytest.mark.parametrize("module", [spe, dc_plant, ups_sheet, fmp_sheet])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_power(slug):
    s = sheet(slug)
    assert s.category == "Power"
    assert all(not s.check(f) for f in s.formats)


def test_podl_reach_by_hand():
    # Class 13 works to 72.15 Ω of loop; 18 AWG copper is about 20.9 Ω/km per conductor.
    r = conductor("18 AWG Cu").ohm_per_km_20c
    assert spe.reach_m(podl.podl_class(13), "18 AWG Cu") == pytest.approx(72.15 / (2 * r / 1000))


def test_a_feed_at_its_reach_just_stays_in_the_window():
    from ictdesign.power import dc

    m = dc_plant.reach_m(1200, "4 AWG Cu")
    edge = dc.feed(dc_plant.PLANT, "F", 40, conductor("4 AWG Cu"), m * 0.99,
                   [dc.Load("L", 1200)])  # fmt: skip
    past = dc.feed(dc_plant.PLANT, "F", 40, conductor("4 AWG Cu"), m * 1.05,
                   [dc.Load("L", 1200)])  # fmt: skip
    assert edge.passes and not past.passes


def test_redundancy_leaves_less_usable():
    usable = [r[2] for r in ups_sheet.redundancy_rows()]
    assert usable == ["200 kW", "150 kW", "100 kW", "100 kW"]


def test_fmp_power_falls_with_length_and_gauge():
    rows = [[float(v.removesuffix(" W")) for v in r[1:]] for r in fmp_sheet.power_rows()]
    for r in rows:
        assert r == sorted(r, reverse=True)
    for thick, thin in pairwise(rows):
        assert all(a >= b for a, b in zip(thick, thin, strict=True))
