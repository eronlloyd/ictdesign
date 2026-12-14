import doctest

import pytest

from ictdesign.security import doors
from ictdesign.security.doors import (
    GROUPS,
    DoorError,
    Hardware,
    HardwareSet,
    Opening,
    categories,
    category,
    finish,
    handing,
    lock_function,
    lock_functions,
    other_side,
)


def test_module_doctests():
    assert doctest.testmod(doors).failed == 0


@pytest.mark.parametrize(
    ("hinge", "swing", "hand"),
    [("left", "away", "LH"), ("right", "away", "RH"),
     ("left", "toward", "LHR"), ("right", "toward", "RHR")],
)  # fmt: skip
def test_handing_from_the_outside(hinge, swing, hand):
    assert handing(hinge, swing) == hand
    o = Opening("1", width_mm=915, height_mm=2134, handing=hand)
    assert (o.hinge, o.swings) == (hinge, swing)


def test_the_other_side_mirrors_the_hinges_and_the_swing():
    # From inside, an LH door's hinges are on the right and it swings toward you.
    for hand in ("LH", "RH", "LHR", "RHR"):
        o = Opening("1", width_mm=915, height_mm=2134, handing=hand)
        seen = Opening("1", width_mm=915, height_mm=2134, handing=other_side(hand))
        assert seen.hinge != o.hinge and seen.swings != o.swings
        assert other_side(other_side(hand)) == hand


def test_categories_are_in_schedule_order():
    order = [(GROUPS.index(c.group), c.order) for c in categories().values()]
    assert order == sorted(order)
    assert all(c.source and c.needs_validation for c in categories().values())


def test_every_lock_function_but_a_double_keyed_deadbolt_gives_free_egress():
    assert [f.slug for f in lock_functions().values() if not f.inside_free] == ["dead-lock"]


def test_a_set_with_a_double_keyed_deadbolt_has_no_free_egress():
    s = HardwareSet("9", (Hardware("mortise-lock", function="dead-lock"),))
    assert not s.free_egress


def test_electrified_sets():
    s = HardwareSet("5", (Hardware("hinge", quantity=3), Hardware("electric-strike"),
                          Hardware("exit-device", function="exit-only")))  # fmt: skip
    assert s.electrified
    assert [h.category for h in s.locks] == ["exit-device"]


def test_finish_by_either_code():
    assert finish("us10b").slug == "613"
    assert Hardware("hinge", finish="US32D").finish == "630"
    with pytest.raises(DoorError, match="626, 652"):
        finish("US26D")
    with pytest.raises(DoorError, match="No finish"):
        finish("999")


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"category": "flux-capacitor"}, "No hardware category"),
     ({"category": "hinge", "function": "storeroom"}, "takes no lock function"),
     ({"category": "mortise-lock", "function": "vault"}, "No lock function"),
     ({"category": "threshold", "grade": 1}, "has no BHMA grade"),
     ({"category": "closer", "grade": 4}, "grade must be 1, 2 or 3"),
     ({"category": "hinge", "quantity": 0}, "quantity")],
)  # fmt: skip
def test_hardware_refuses_what_makes_no_sense(kwargs, match):
    with pytest.raises(DoorError, match=match):
        Hardware(**kwargs)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"tag": " "}, "needs a tag"), ({"width_mm": 0}, "width_mm"),
     ({"leaves": 3}, "leaves"), ({"material": "cardboard"}, "material"),
     ({"fire_rating_min": 75}, "fire_rating_min"), ({"handing": "LR"}, "handing")],
)  # fmt: skip
def test_opening_refuses_what_makes_no_sense(kwargs, match):
    args = {"tag": "1", "width_mm": 915, "height_mm": 2134} | kwargs
    with pytest.raises(DoorError, match=match):
        Opening(**args)


def test_quantities_are_keyword_only():
    with pytest.raises(TypeError):
        Opening("1", 915, 2134)  # type: ignore[misc]  # positional on purpose
    with pytest.raises(TypeError):
        Hardware("hinge", 3)  # type: ignore[misc]  # positional on purpose


def test_lookups_name_the_choices():
    with pytest.raises(DoorError, match="choose from hinge"):
        category("hings")
    with pytest.raises(DoorError, match="passage"):
        lock_function("pasage")
    with pytest.raises(DoorError):
        handing("up", "away")
