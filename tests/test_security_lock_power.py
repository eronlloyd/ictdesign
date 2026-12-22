import doctest

import pytest

from ictdesign.power.conductors import conductor, loop_ohm
from ictdesign.security import lock_power
from ictdesign.security.access import Door
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.lock_power import Circuit, Supply, battery_ah_for, check, door_loads

HS = HardwareSet(
    "10",
    (
        Hardware("electrified-lock", function="electrified", fail="secure"),
        Hardware("door-position-switch"),
        Hardware("power-supply"),
    ),
)


def _loads(n=1):
    doors = [
        Door(Opening(f"D{i}", width_mm=915, height_mm=2134, hardware_set="10"), HS)
        for i in range(n)
    ]
    return [x for d in doors for x in door_loads(d)]


def test_module_doctests():
    assert doctest.testmod(lock_power).failed == 0


def test_door_loads_add_readers():
    lock, dps, reader = _loads()
    assert (lock.current_a, dps.current_a, reader.category, reader.current_a) == (
        0.25,
        0.0,
        "reader",
        0.075,
    )


def test_voltage_at_the_lock_by_hand():
    # One door: 0.325 A held, 1.075 A as the lock moves. 30 m of 18 AWG Cu out and back.
    c = Circuit(1, "18 AWG Cu", 30, _loads())
    loop = loop_ohm(conductor("18 AWG Cu"), 30)
    assert round(24 - c.inrush_a * loop, 2) > 20.4  # moving, from the nominal 24 V
    assert round(21.0 - c.held_a * loop, 2) > 20.4  # on the battery at 10.5 V per 12 V
    assert check(Supply("P", rated_a=2, battery_ah=2), [c], standby="II") == []


def test_supply_held_and_inrush_limits():
    loads = _loads(8)  # 8 × 0.325 = 2.6 A held, 8 × 1.075 = 8.6 A moving
    kinds = [p.kind for p in check(Supply("P", rated_a=3, outputs=4, output_a=3), [
        Circuit(1, "14 AWG Cu", 5, loads[:6]), Circuit(2, "14 AWG Cu", 5, loads[6:12]),
        Circuit(3, "14 AWG Cu", 5, loads[12:18]), Circuit(4, "14 AWG Cu", 5, loads[18:]),
    ], standby="I")]  # fmt: skip
    assert kinds == ["supply", "inrush"]


def test_outputs_numbered_and_unshared():
    c = Circuit(3, "14 AWG Cu", 5, _loads())
    assert [p.kind for p in check(Supply("P", rated_a=2, outputs=2), [c], standby="I")] == [
        "output"
    ]
    two = [Circuit(1, "14 AWG Cu", 5, _loads()), Circuit(1, "14 AWG Cu", 5, _loads())]
    assert "two circuits" in check(Supply("P", rated_a=4), two, standby="I")[0].message


def test_standby_levels_and_battery():
    c = [Circuit(1, "14 AWG Cu", 5, _loads(4))]  # 1.3 A held
    assert battery_ah_for(c, "I") == 0 and battery_ah_for(c, "II") == 0.8
    assert battery_ah_for(c, "IV") == round(1.3 * 4 * 1.25, 1)
    assert check(Supply("P", rated_a=6), c, standby="I") == []
    assert [p.kind for p in check(Supply("P", rated_a=6), c, standby="II")] == ["standby"]


def test_bad_values():
    with pytest.raises(DoorError, match="standby level"):
        lock_power.standby_hours("V")
    with pytest.raises(DoorError, match="above 0"):
        Supply("P", rated_a=0)
    with pytest.raises(DoorError, match="at least one output"):
        Supply("P", rated_a=1, outputs=0)
    with pytest.raises(DoorError, match="negative"):
        Circuit(1, "14 AWG Cu", -1)
    with pytest.raises(DoorError, match="choose from"):
        lock_power.rule("nope")
