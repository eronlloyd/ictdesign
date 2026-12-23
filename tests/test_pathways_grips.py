"""Pulling grips on pre-terminated trunks and the fill they leave room for."""

import pytest

from ictdesign.cabling.cables import FillError
from ictdesign.pathways import grips


def test_every_published_grip_has_a_source_and_a_sane_band():
    rows = grips.published_grips()
    assert len(rows) >= 9
    for g in rows:
        assert g.source and g.fibers_min <= g.fibers_max
        assert g.grip_od_mm > (g.cable_od_mm or 0)


def test_the_estimate_is_at_or_above_every_published_grip():
    for g in grips.published_grips():
        cable = g.cable_od_mm or 4.5
        assert grips.grip_od_mm(g.fibers_max, cable) >= 0.98 * g.grip_od_mm, g.slug


def test_the_estimate_matches_an_unstaggered_trunk():
    # Leviton 144F, 12 MPOs side by side, 10.7 mm cable: 50.8 mm published.
    assert grips.grip_od_mm(144, 10.7) == pytest.approx(50.8, rel=0.02)


def test_stagger_shrinks_the_grip():
    assert grips.grip_od_mm(288, 14.5, stations=6) < grips.grip_od_mm(288, 14.5)


def test_clearance_is_near_the_least_the_makers_publish():
    ratios = [g.clearance_ratio for g in grips.published_grips() if g.clearance_ratio]
    assert min(ratios) == pytest.approx(grips.CLEARANCE_RATIO, abs=0.02)
    assert all(r >= grips.CLEARANCE_RATIO - 0.02 for r in ratios)


def test_pulled_fill_falls_with_the_grip_and_rises_with_depth():
    assert grips.pulled_fill(101.6, 51.3) < grips.pulled_fill(152.4, 51.3)
    assert grips.pulled_fill(101.6, 70) < grips.pulled_fill(101.6, 51.3)
    assert grips.pulled_fill(101.6, 10, headroom_mm=20) == grips.FULL_FILL_FRACTION
    assert grips.pulled_fill(101.6, 80) == 0.0
    assert grips.pulled_fill(101.6, 80, headroom_mm=50) > 0


def test_pulled_fill_by_hand():
    # 4 in tray, 51.3 mm grip: 0.5 x (101.6 - 4/3 x 51.3) / 101.6
    assert grips.pulled_fill(101.6, 51.3) == pytest.approx(0.5 * (101.6 - 68.4) / 101.6)


def test_sleeve_fill_by_hand():
    assert grips.sleeve_fill(101.6, 51.3) == pytest.approx(1 - (68.4 / 101.6) ** 2)
    assert grips.sleeve_fill(60, 51.3) == 0.0


@pytest.mark.parametrize("kw", [{"fibers": 0}, {"cable_od_mm": 0}, {"packing_fraction": 1.5},
                                {"stations": 0}])  # fmt: skip
def test_bad_estimates_are_refused(kw):
    args = {"fibers": 144, "cable_od_mm": 10.7} | kw
    with pytest.raises(FillError):
        grips.grip_od_mm(**args)


def test_bad_fills_are_refused():
    with pytest.raises(FillError):
        grips.pulled_fill(0, 50)
    with pytest.raises(FillError):
        grips.pulled_fill(100, 50, clearance_ratio=0.5)
    with pytest.raises(FillError):
        grips.sleeve_fill(100, -1)
