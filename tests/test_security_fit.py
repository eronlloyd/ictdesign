import doctest

import pytest

from ictdesign.security import fit
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.fit import check, limit_mm, plan_handing
from ictdesign.spaces.floor import rect
from ictdesign.spaces.walls import WallOpening, walls


def test_module_doctests():
    assert doctest.testmod(fit).failed == 0


def test_limits_convert_from_inches():
    assert limit_mm("operable-min-height") == pytest.approx(863.6)
    assert limit_mm("min-clear-width") == pytest.approx(812.8)
    with pytest.raises(DoorError, match="No fit rule"):
        limit_mm("door-knocker")


# A 6 x 4.5 m room: wall 1 north, 2 east, 3 south, 4 west.
ROOM = walls(rect(0, 0, 6000, 4500))


@pytest.mark.parametrize(
    ("wall", "hinge", "swing", "from_inside"),
    [
        # North wall, running west to east. From inside facing north, east (the end) is right.
        (1, "end", "out", "RH"), (1, "start", "out", "LH"),
        (1, "end", "in", "RHR"), (1, "start", "in", "LHR"),
        # South wall, running east to west. From inside facing south, west (the end) is right.
        (3, "end", "out", "RH"), (3, "start", "in", "LHR"),
        # East wall, running north to south. From inside facing east, south (the end) is right.
        (2, "end", "out", "RH"),
    ],
)  # fmt: skip
def test_plan_handing_from_inside_the_room(wall, hinge, swing, from_inside):
    door = WallOpening(wall, 915, 2134, hinge=hinge, swing=swing)
    w = ROOM[wall - 1]
    assert plan_handing(door, w, outside="room") == from_inside
    # From the other side the same door has the opposite, reversed hand.
    other = plan_handing(door, w, outside="other")
    assert other[0] != from_inside[0] and other.endswith("R") != from_inside.endswith("R")


def test_a_plan_door_needs_its_hinge_and_swing():
    with pytest.raises(DoorError, match="hinge and swing"):
        plan_handing(WallOpening(1, 915, 2134), ROOM[0])


def _set(*items):
    return HardwareSet("S", (Hardware("hinge", quantity=3), *items))


def test_a_mortise_lock_on_a_thin_door():
    thin = Opening("1", width_mm=915, height_mm=2134, thickness_mm=35)
    assert [p.kind for p in check(thin, _set(Hardware("mortise-lock")))] == ["thickness"]
    assert check(thin, _set(Hardware("bored-lock"))) == []


def test_a_pair_needs_something_on_its_inactive_leaf():
    pair = Opening("P", width_mm=1830, height_mm=2134, leaves=2)
    one = _set(Hardware("exit-device", function="exit-only"))
    assert [(p.kind, p.severity) for p in check(pair, one)] == [("pair", "warning")]
    assert check(pair, _set(Hardware("exit-device", quantity=2, function="exit-only"))) == []
    assert check(pair, _set(Hardware("mortise-lock"), Hardware("flush-bolt", quantity=2))) == []


def test_clear_width():
    # 864 mm (34 in) less 57 mm gives about 807 mm, under 813 mm (32 in).
    narrow = Opening("1", width_mm=864, height_mm=2134)
    assert [p.kind for p in check(narrow, _set())] == ["clear-width"]
    assert check(Opening("1", width_mm=915, height_mm=2134), _set()) == []


def test_hardware_heights():
    o = Opening("1", width_mm=915, height_mm=2134)
    assert check(o, _set(Hardware("bored-lock", height_mm=1016))) == []
    assert [p.kind for p in check(o, _set(Hardware("bored-lock", height_mm=1300)))] == ["height"]
    low = _set(Hardware("manual-release", height_mm=900))  # 35 in: fine for a lever, not here
    assert [p.kind for p in check(o, low)] == ["height"]


def test_schedule_against_plan():
    door = WallOpening(1, 1000, 2134, tag="7", hinge="end", swing="in", leaves=1)
    o = Opening("7", width_mm=915, height_mm=2134, handing="RHR", from_space="Room 7",
                to_space="Hall")  # fmt: skip
    kinds = [p.kind for p in check(o, _set(), plan=(door, ROOM[0], "Room 7"))]
    assert kinds == ["plan-size"]
    with pytest.raises(DoorError, match="not Lobby"):
        check(o, _set(), plan=(door, ROOM[0], "Lobby"))
    with pytest.raises(DoorError, match="tagged 7, not 8"):
        check(Opening("8", width_mm=1000, height_mm=2134), _set(), plan=(door, ROOM[0], "x"))


def test_hardware_height_must_be_positive():
    with pytest.raises(DoorError, match="height_mm"):
        Hardware("bored-lock", height_mm=0)
