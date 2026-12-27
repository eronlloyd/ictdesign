import pytest

from ictdesign.spaces.cooling import (
    CoolingError,
    branch_line_for,
    branch_lines,
    cdu,
    flow_lpm,
    limit,
    rear_door,
)


def test_deschutes_cdu_footprint_and_weight():
    c = cdu()
    assert (c.width_in, c.height_in, c.depth_in, c.wet_lb) == (65.25, 91.44, 42.29, 6900)
    assert c.footprint_mm == (1657.3, 1074.2)  # hand: 65.25 × 25.4 = 1657.35, 42.29 × 25.4
    assert c.wet_kg == 3129.8  # hand: 6900 × 0.45359237
    with pytest.raises(CoolingError):
        cdu("nope")


def test_rear_door_adds_its_depth_and_gap():
    d = rear_door()
    assert d.added_depth_mm == 426.72  # 331.91 + 94.81
    assert d.width_mm - 711 == 5  # 5 mm wider than the IT rack
    with pytest.raises(CoolingError):
        rear_door("nope")


@pytest.mark.parametrize(
    ("heat_kw", "slug"), [(0, "dn25"), (56, "dn25"), (56.01, "dn50"), (214, "dn50")]
)
def test_smallest_branch_line_that_carries_the_heat(heat_kw, slug):
    assert branch_line_for(heat_kw).slug == slug


def test_branch_line_limits():
    with pytest.raises(CoolingError, match="two lines"):
        branch_line_for(214.01)
    with pytest.raises(CoolingError):
        branch_line_for(-1)
    assert [b.slug for b in branch_lines()] == ["dn25", "dn50"]
    assert (limit("tcs-pipe-low-c"), limit("tcs-pipe-high-c")) == (20, 70)


def test_branch_line_heat_matches_its_flow():
    # Hand check: a 1 in schedule 40 pipe (26.64 mm bore) at 2.3 m/s carries 1.28 L/s, which at
    # a 10 °C rise takes about 53 kW of water heat: the white paper's "about 56 kW".
    bore_m = 0.02664
    lps = 3.14159 / 4 * bore_m**2 * 2.3 * 1000
    assert flow_lpm(56, 10) / 60 == pytest.approx(lps, rel=0.06)
