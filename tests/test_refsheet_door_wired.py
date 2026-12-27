"""The sheet of a wired door (#417) against the wiring, access and lock power models."""

import doctest

import pytest

from ictdesign.power.conductors import conductor, loop_ohm
from ictdesign.refsheets import door_wired, sheet
from ictdesign.security.access import Points


def test_module_doctests():
    assert doctest.testmod(door_wired).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_security():
    s = sheet("a-door-wired")
    assert s.category == "Physical security and A/V"
    assert all(not s.check(f) for f in s.formats)


def test_the_runs_take_the_points_the_door_takes():
    door = door_wired.example_door()
    each = (door_wired.group_points(g) for g in door_wired.groups(door))
    assert sum(each, Points()) == door.points


def test_only_the_lock_runs_to_the_lock_power_supply():
    assert [r[0] for r in door_wired.wire_rows() if r[3] == door_wired.SUPPLY] == ["Lock power"]


@pytest.mark.parametrize("voltage_v", door_wired.VOLTAGES_V)
def test_the_longest_run_by_hand(voltage_v):
    # The loop may drop from nominal to 85 % as the lock moves, and from the battery's end
    # voltage (10.5 V per 12 V) to 85 % while it holds; the shorter of the two runs governs.
    held_a, moving_a = 6.0 / voltage_v, 4 * 6.0 / voltage_v
    ohm_per_m = loop_ohm(conductor("18 AWG Cu"), 1000.0) / 1000.0
    moving_m = 0.15 * voltage_v / moving_a / ohm_per_m
    standby_m = (10.5 / 12 - 0.85) * voltage_v / held_a / ohm_per_m
    by_hand = min(moving_m, standby_m)
    assert door_wired.lock_run_m("18 AWG Cu", voltage_v) == pytest.approx(by_hand, abs=1.0)
