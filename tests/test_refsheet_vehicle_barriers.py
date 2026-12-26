"""The vehicle barrier ratings sheet (#421) against the perimeter model."""

import doctest
from itertools import pairwise

import pytest

from ictdesign.refsheets import sheet, vehicle_barriers


def test_module_doctests():
    assert doctest.testmod(vehicle_barriers).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_security():
    s = sheet("vehicle-barrier-ratings")
    assert s.category == "Physical security and A/V"
    assert all(not s.check(f) for f in s.formats)


def test_energy_by_hand():
    # 50 mph is 22.352 m/s; half of 6,800 kg times its square is 1,698.7 kJ.
    assert vehicle_barriers.energy_kj(6800, 50) == pytest.approx(
        0.5 * 6800 * 22.352**2 / 1000, 1e-4
    )


def test_penetration_ratings_run_on_from_each_other():
    spans = vehicle_barriers.penetrations()
    assert spans[0][1] == 0
    assert all(a[2] == b[1] for a, b in pairwise(spans))
