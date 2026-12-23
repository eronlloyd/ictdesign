"""A room's heat gain and its cooling units against hand calculations."""

import pytest

from ictdesign.spaces.heatgain import (
    CoolingUnit,
    HeatGain,
    HeatGainError,
    Surface,
    check,
    heat_gain,
    sun_air_c,
)


def test_each_part_matches_a_hand_calculation():
    g = heat_gain(
        [Surface("Wall", 10, 0.5), Surface("Slab", 20, 0.3, outside_c=15)],
        inside_c=25, outside_c=35, equipment_w=1000, lighting_w=100, people_w=75, air_m3_h=30,
    )  # fmt: skip
    # 10*0.5*10 = 50; 20*0.3*(15-25) = -60; 30 m3/h * 1.206 kJ/m3K * 10 K / 3.6 = 100.5
    assert dict(g.parts) == {"Wall": 50, "Slab": -60, "Outdoor air": 100.5, "Equipment": 1000,
                             "Lighting": 100, "People": 75}  # fmt: skip
    assert g.total_w == 1265.5
    assert g.total_btu_per_h == pytest.approx(1265.5 * 3.412142, abs=0.05)


def test_the_sun_raises_a_surface_by_its_share_over_the_film():
    assert sun_air_c(30, sun_w_per_m2=850, absorbed_fraction=0.8) == 70  # 850 * 0.8 / 17 = 40 K
    assert sun_air_c(30, sun_w_per_m2=850, absorbed_fraction=0) == 30


@pytest.mark.parametrize(("heat_w", "bad"), [(2999, False), (3000, False), (3001, True)])
def test_the_units_left_carry_the_room(heat_w, bad):
    units = [CoolingUnit("A", 3000), CoolingUnit("B", 4000)]
    assert bool(check(HeatGain((("Equipment", heat_w),)), units, spares=1)) is bad


def test_the_largest_unit_is_the_one_out():
    units = [CoolingUnit("A", 2000), CoolingUnit("B", 4000)]
    [p] = check(HeatGain((("Equipment", 3000),)), units, spares=1)
    assert "2000 W of cooling is left" in p.message


@pytest.mark.parametrize(
    "make",
    [
        lambda: Surface("W", 0, 1),
        lambda: CoolingUnit("A", 0),
        lambda: sun_air_c(30, sun_w_per_m2=800, absorbed_fraction=1.1),
        lambda: heat_gain([], inside_c=25, outside_c=35, equipment_w=-1),
        lambda: check(HeatGain(()), [], spares=-1),
    ],
)
def test_what_cannot_be_described_is_refused(make):
    with pytest.raises(HeatGainError):
        make()
