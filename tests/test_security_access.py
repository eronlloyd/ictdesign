import doctest

import pytest

from ictdesign.security import access, locks
from ictdesign.security.access import Controller, Door, Points, Reader, check, link, points
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.products import Product

HS = HardwareSet(
    "10",
    (
        Hardware("hinge", quantity=3),
        Hardware("power-transfer"),
        Hardware("electrified-lock", function="electrified", fail="secure"),
        Hardware("door-position-switch"),
        Hardware("request-to-exit"),
        Hardware("power-supply"),
    ),
)


def _door(tag="120", **kw):
    return Door(Opening(tag, width_mm=915, height_mm=2134, hardware_set="10"), HS, **kw)


def test_module_doctests():
    assert doctest.testmod(access).failed == 0
    assert doctest.testmod(locks).failed == 0


def test_points_per_door_count_items_and_readers():
    assert points(HS) == Points(0, 2, 1)
    assert _door(readers=(Reader(), Reader(side="inside"))).points == Points(2, 2, 1)
    pair = HardwareSet("20", (Hardware("electromagnetic-lock", quantity=2, fail="safe"),))
    assert points(pair) == Points(0, 0, 2)


def test_controller_with_room_passes_and_unlimited_doors():
    assert check(Controller("A", readers=4, inputs=8, outputs=4), [_door(), _door("121")]) == []


def test_osdp_link_too_long_says_repeater():
    (p,) = check(
        Controller("A", readers=1, inputs=2, outputs=1), [_door(readers=(Reader(length_m=1500),))]
    )
    assert p.kind == "link" and "repeater" in p.message and p.source == link("osdp").source


def test_bad_inputs_are_errors():
    with pytest.raises(DoorError, match="choose from"):
        Reader("bluetooth")
    with pytest.raises(DoorError, match="side"):
        Reader(side="top")
    with pytest.raises(DoorError, match="takes set 10"):
        Door(Opening("1", width_mm=915, height_mm=2134, hardware_set="10"), HardwareSet("11"))
    with pytest.raises(DoorError, match="negative"):
        Controller("A", readers=-1, inputs=0, outputs=0)


def test_lock_loads_hand_calculation():
    # 6 W at 24 V is 0.25 A held; a solenoid lock's inrush is four times that.
    (lock, dps, rex) = locks.loads(_door().opening, HS, voltage_v=24)
    assert (lock.current_a, lock.inrush_a) == (0.25, 1.0)
    assert dps.current_a == 0 and rex.current_a == 0.03
    pair = HardwareSet("20", (Hardware("electromagnetic-lock", quantity=2, fail="safe"),))
    (mag,) = locks.loads(_door().opening, pair, voltage_v=12)
    assert mag.current_a == 0.5 and mag.total_a == 1.0


def test_product_current_overrides_generic_and_voltage_must_match():
    p = Product("s", "M", "Strike", "electric-strike", voltage_v=12, current_a=0.45, fail="secure")
    hs = HardwareSet("10", (p.hardware(),))
    (x,) = locks.loads(_door().opening, hs, voltage_v=12, products=[p])
    assert (x.current_a, x.generic, x.product) == (0.45, False, "M Strike")
    with pytest.raises(DoorError, match="runs at 12 V"):
        locks.loads(_door().opening, hs, voltage_v=24, products=[p])
    with pytest.raises(DoorError, match="above 0"):
        locks.loads(_door().opening, hs, voltage_v=0)
    with pytest.raises(DoorError, match="No planning load"):
        locks.lock_load("hinge")
