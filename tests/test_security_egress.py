import doctest

import pytest

from ictdesign.problems import Problem
from ictdesign.security import egress
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.egress import Use, check, rule, rules


def test_module_doctests():
    assert doctest.testmod(egress).failed == 0


def test_every_rule_cites_an_edition_and_clause():
    for r in rules().values():
        assert r.edition and r.clause and r.needs_validation
    assert rule("panic-hardware").cite == "IBC 2021 1010.2.9"
    with pytest.raises(DoorError, match="No egress rule"):
        rule("tailgating")


def _door(rating=0):
    return Opening("1", width_mm=915, height_mm=2134, fire_rating_min=rating, hardware_set="S")


def _set(*items, **kw):
    return HardwareSet("S", (Hardware("hinge", quantity=3), *items), **kw)


def _kinds(found):
    assert all(isinstance(p, Problem) and p.source for p in found)
    return [p.kind for p in found]


def test_a_complete_fire_door_passes():
    s = _set(Hardware("mortise-lock", function="storeroom"), Hardware("closer"))
    assert check(_door(90), s) == []


def test_fire_doors_need_a_closer_and_a_latch():
    s = _set(Hardware("electromagnetic-lock", fail="safe"), Hardware("request-to-exit"),
             Hardware("manual-release"), fire_alarm_release=True)  # fmt: skip
    assert _kinds(check(_door(60), s)) == ["fire-door-latching", "fire-door-latching"]


def test_a_fail_safe_strike_on_a_fire_door():
    strike = Hardware("electric-strike", fail="safe")
    s = _set(Hardware("mortise-lock", function="electrified"), strike, Hardware("closer"))
    assert _kinds(check(_door(45), s)) == ["fire-door-latching"]
    secure = _set(Hardware("mortise-lock", function="electrified"),
                  Hardware("electric-strike", fail="secure"), Hardware("closer"))  # fmt: skip
    assert check(_door(45), secure) == []


def test_free_egress_is_a_warning_with_its_exception_to_check():
    s = _set(Hardware("mortise-lock", function="dead-lock"))
    [p] = check(_door(), s)
    assert (p.kind, p.severity) == ("free-egress", "warning")
    assert check(_door(), s, Use(egress=False)) == []


@pytest.mark.parametrize(
    ("use", "needs"),
    [(Use(occupancy="A", occupant_load=49), False), (Use(occupancy="A", occupant_load=50), True),
     (Use(occupancy="E", occupant_load=50), True), (Use(occupancy="B", occupant_load=500), False),
     (Use(occupancy="H", occupant_load=1), True)],
)  # fmt: skip
def test_panic_hardware_by_occupancy_and_load(use, needs):
    lever = _set(Hardware("bored-lock", function="passage"))
    assert ("panic-hardware" in _kinds(check(_door(), lever, use))) == needs
    device = _set(Hardware("exit-device", function="exit-only"))
    assert check(_door(), device, use) == []


def test_a_complete_sensor_release_package_passes():
    s = _set(Hardware("electromagnetic-lock", fail="safe"), Hardware("request-to-exit"),
             Hardware("manual-release"), Hardware("power-supply"),
             fire_alarm_release=True)  # fmt: skip
    assert check(_door(), s) == []


def test_a_magnetic_lock_with_no_release_or_failing_secure():
    s = _set(Hardware("electromagnetic-lock", fail="secure"))
    assert _kinds(check(_door(), s)) == ["electromagnetic-lock", "sensor-release"]


def test_delayed_egress_where_and_how():
    s = _set(Hardware("exit-device", function="exit-only"), Hardware("delayed-egress"))
    assert _kinds(check(_door(), s, Use(occupancy="A", sprinklers=False))) == [
        "delayed-egress", "delayed-egress", "delayed-egress"]  # fmt: skip
    ok = _set(Hardware("exit-device", function="exit-only"), Hardware("delayed-egress"),
              fire_alarm_release=True)  # fmt: skip
    assert check(_door(), ok, Use(occupancy="M")) == []


def test_stair_reentry():
    stair = Use(stair=True)
    locked = _set(Hardware("mortise-lock", function="storeroom"))
    assert _kinds(check(_door(), locked, stair)) == ["stair-reentry"]
    released = _set(Hardware("electrified-lock", function="electrified", fail="safe"),
                    Hardware("power-transfer"), fire_alarm_release=True)  # fmt: skip
    assert check(_door(), released, stair) == []
    secure = _set(Hardware("electrified-lock", function="electrified", fail="secure"),
                  fire_alarm_release=True)  # fmt: skip
    assert _kinds(check(_door(), secure, stair)) == ["stair-reentry"]


def test_use_refuses_unknown_groups_and_fail_modes():
    with pytest.raises(DoorError, match="occupancy"):
        Use(occupancy="Z")
    with pytest.raises(DoorError, match="no fail mode"):
        Hardware("hinge", fail="safe")
    with pytest.raises(DoorError, match="fail must be"):
        Hardware("electric-strike", fail="maybe")
