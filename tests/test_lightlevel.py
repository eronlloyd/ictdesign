"""The lumen method against a hand calculation."""

import pytest

from ictdesign.spaces.lightlevel import (
    Fixture,
    LightLevelError,
    average_lux,
    fixtures_for,
    grid,
    room_index,
)

F = Fixture("F", light_lm=5000, input_w=40)
ROOM = {"area_m2": 20, "utilization_factor": 0.5, "loss_factor": 0.8}


def test_the_average_matches_a_hand_calculation():
    assert average_lux(F, 4, **ROOM) == 400  # 4 * 5000 * 0.5 * 0.8 / 20


@pytest.mark.parametrize(("lux", "count"), [(399, 4), (400, 4), (401, 5)])
def test_the_fewest_fixtures_that_reach_the_target(lux, count):
    assert fixtures_for(lux, F, **ROOM) == count
    assert average_lux(F, count, **ROOM) >= lux


def test_room_index():
    assert room_index(6, 3, mounting_m=2) == 1.0


def test_a_grid_is_half_a_space_from_the_walls():
    assert grid(6000, 3000, columns=3, rows=1) == ((1000, 1500), (3000, 1500), (5000, 1500))


@pytest.mark.parametrize(
    "make",
    [
        lambda: Fixture("F", 0, 1),
        lambda: average_lux(F, -1, **ROOM),
        lambda: average_lux(F, 1, area_m2=20, utilization_factor=0.5, loss_factor=1.1),
        lambda: fixtures_for(0, F, **ROOM),
        lambda: room_index(1, 1, mounting_m=0),
        lambda: grid(1000, 1000, columns=0, rows=1),
    ],
)
def test_what_cannot_be_described_is_refused(make):
    with pytest.raises(LightLevelError):
        make()
