import doctest

import pytest

from ictdesign.draw import Drawing
from ictdesign.security import wiring
from ictdesign.security.access import Door, Reader
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.wiring import cable_schedule, cables, group, groups, wiring_detail

HS = HardwareSet(
    "10",
    (
        Hardware("electromagnetic-lock", quantity=2, fail="safe"),
        Hardware("door-position-switch", quantity=2),
        Hardware("request-to-exit"),
        Hardware("manual-release"),
        Hardware("power-supply"),
    ),
)


def _door(**kw):
    o = Opening("200", width_mm=1830, height_mm=2134, leaves=2, hardware_set="10")
    return Door(o, HS, **kw)


def test_module_doctests():
    assert doctest.testmod(wiring).failed == 0


def test_groups_follow_quantities_and_reader_protocols():
    d = _door(readers=(Reader("wiegand"), Reader(side="inside")))
    names = [g.name for g in groups(d)]
    assert names == ["Lock power", "Lock power", "Reader, Wiegand", "Reader, OSDP",
                     "Door position switch", "Door position switch", "Request to exit"]  # fmt: skip
    # 2 × 2 + 6 + 4 + 2 × 2 + 4 conductors
    (c,) = cables(d, length_m=30, composite=True)
    assert c.conductors == 22 and c.composite and c.use == "Composite"


def test_specs():
    assert group("reader-osdp").spec == "2 pr 22 AWG shielded"
    assert group("lock-power").spec == "2C 18 AWG"
    with pytest.raises(DoorError, match="choose from"):
        group("nope")


def test_schedule_and_drawing():
    cs = cables(_door(), length_m=30, source_end="Lock power supply LPS-1")
    t = cable_schedule(cs)
    assert len(t.rows) == len(cs) == 6
    assert t.csv().splitlines()[1].endswith("30,Lock power supply LPS-1")
    d = wiring_detail(_door(), hinge="right")
    assert isinstance(d, Drawing) and d.bounds() is not None
    with pytest.raises(DoorError, match="hinge"):
        wiring_detail(_door(), hinge="top")
    with pytest.raises(DoorError, match="negative"):
        cables(_door(), length_m=-1)


def test_door_with_nothing_wired_has_no_cables():
    plain = HardwareSet("10", (Hardware("hinge", quantity=3),))
    o = Opening("1", width_mm=915, height_mm=2134, hardware_set="10")
    assert cables(Door(o, plain, readers=()), length_m=10) == []
