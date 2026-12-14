import doctest

import pytest

from ictdesign.problems import Problem
from ictdesign.security import schedule
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.schedule import KINDS, Schedule, check, hinges_for


def test_module_doctests():
    assert doctest.testmod(schedule).failed == 0


@pytest.mark.parametrize(
    ("height_mm", "hinges"),
    [(1500, 2), (1524, 2), (2134, 3), (2286, 3), (2438, 4), (3048, 4), (3100, 5)],
)
def test_one_hinge_for_each_30_in_of_height(height_mm, hinges):
    # 84 in (2134 mm) is 2.8 lots of 30 in: three hinges; 101.9 in (2588 mm) four.
    assert hinges_for(height_mm) == hinges


def _opening(tag, **kw):
    return Opening(tag, width_mm=915, height_mm=kw.pop("height_mm", 2134), **kw)


def _kinds(problems):
    assert all(isinstance(p, Problem) and p.kind in KINDS for p in problems)
    return [p.kind for p in problems]


def test_duplicates_and_missing_sets():
    s = Schedule(
        openings=(_opening("1", hardware_set="A"), _opening("1", hardware_set="A"),
                  _opening("2")),
        sets=(HardwareSet("A", (Hardware("hinge", quantity=3),)), HardwareSet("A"),
              HardwareSet("B")),
    )  # fmt: skip
    assert _kinds(check(s)) == ["duplicate-tag", "duplicate-set", "no-set", "unused-set"]


def test_a_pair_counts_hinges_per_leaf():
    s = Schedule(openings=(_opening("P", leaves=2, hardware_set="A"),),
                 sets=(HardwareSet("A", (Hardware("hinge", quantity=3),)),))  # fmt: skip
    assert _kinds(check(s)) == ["hinges"]
    s.sets = (HardwareSet("A", (Hardware("hinge", quantity=6),)),)
    assert check(s) == []


def test_a_continuous_hinge_replaces_butts():
    s = Schedule(openings=(_opening("1", height_mm=2438, hardware_set="A"),),
                 sets=(HardwareSet("A", (Hardware("continuous-hinge"),)),))  # fmt: skip
    assert check(s) == []


def test_mixed_ratings_is_a_warning():
    s = Schedule(openings=(_opening("1", hardware_set="A"),
                           _opening("2", fire_rating_min=60, hardware_set="A")),
                 sets=(HardwareSet("A", (Hardware("hinge", quantity=3),)),))  # fmt: skip
    [p] = check(s)
    assert (p.kind, p.severity, p.refs) == ("mixed-ratings", "warning", ("A",))


def test_electrified_sets_need_power_and_a_path_across_the_hinge():
    lock = Hardware("electrified-lock", function="electrified")
    s = Schedule(openings=(_opening("1", hardware_set="A"),),
                 sets=(HardwareSet("A", (Hardware("hinge", quantity=3), lock)),))  # fmt: skip
    assert _kinds(check(s)) == ["no-power-supply", "no-power-transfer"]
    s.sets = (HardwareSet("A", (Hardware("hinge", quantity=3), Hardware("power-transfer"),
                                lock, Hardware("power-supply"))),)  # fmt: skip
    assert check(s) == []


def test_a_strike_on_the_frame_needs_no_power_transfer():
    s = Schedule(openings=(_opening("1", hardware_set="A"),),
                 sets=(HardwareSet("A", (Hardware("hinge", quantity=3),
                                         Hardware("electric-strike"))),))  # fmt: skip
    assert _kinds(check(s)) == ["no-power-supply"]


def test_grade_against_an_owner_standard():
    s = Schedule(openings=(_opening("1", hardware_set="A"),),
                 sets=(HardwareSet("A", (Hardware("hinge", quantity=3, grade=2),
                                         Hardware("closer", grade=3))),))  # fmt: skip
    assert check(s) == []
    assert [p.refs for p in check(s, min_grade=2)] == [("A", "closer")]
    with pytest.raises(DoorError, match="min_grade"):
        check(s, min_grade=0)


def test_lookup_by_set_name():
    s = Schedule(sets=(HardwareSet("A"),))
    assert s.hardware_set("A").name == "A"
    with pytest.raises(DoorError, match="has A"):
        s.hardware_set("B")
