import pytest

from ictdesign.data import rows
from ictdesign.spaces.clearances import (
    Clearance,
    ClearanceError,
    clearance,
    clearances,
    provision_clearance,
    working_space,
    zones,
)


def test_published_clearances_load_with_sources():
    found = clearances()
    assert "tia-569-equipment-room" in found
    c = found["tia-569-equipment-room"]
    assert (c.front_mm, c.rear_mm, c.left_mm, c.right_mm) == (900, 600, 0, 0)
    assert all(c.source for c in found.values())


def test_unknown_clearance():
    with pytest.raises(ValueError, match="Unknown clearance"):
        clearance("nope")


@pytest.mark.parametrize(("volts", "condition", "depth"), [
    (120, 1, 900), (120, 3, 900), (277, 1, 900), (277, 2, 1000), (277, 3, 1200),
    (700, 2, 1200), (1000, 3, 1500),
])  # fmt: skip
def test_nec_working_space_by_voltage_and_condition(volts, condition, depth):
    ws = working_space(volts, condition)
    assert ws.front_mm == depth
    assert ws.width_mm == 762 and ws.height_mm == 2000


def test_working_space_refuses_what_the_table_does_not_cover():
    with pytest.raises(ValueError):
        working_space(277, condition=4)
    with pytest.raises(ValueError):
        working_space(1500)
    with pytest.raises(ValueError):
        working_space(0)


def test_zones_around_a_footprint():
    c = Clearance(900, 600, 300, 0)
    got = {z.side: (z.x, z.y, z.w, z.h) for z in zones(600, 1070, c)}
    assert got == {"front": (0, -900, 600, 900), "rear": (0, 1070, 600, 600),
                   "left": (-300, 0, 300, 1070)}  # fmt: skip


def test_working_space_is_at_least_its_width():
    front = zones(500, 300, working_space(120))[0]
    assert front.w == 762 and front.x == pytest.approx((500 - 762) / 2)


def test_union_meets_both():
    u = clearance("tia-569-equipment-room").union(working_space(277, 2))
    assert (u.front_mm, u.rear_mm, u.width_mm) == (1000, 600, 762)


def test_negative_clearance_is_refused():
    with pytest.raises(ValueError):
        Clearance(-1)


def test_the_working_space_rows_hold_no_limits_of_their_own():
    for r in rows("clearances", "working_space"):
        assert r["provisions"] and not [k for k in r if k.endswith("_mm")]


def test_a_working_space_grows_with_its_equipment():
    ws = working_space(277, 2, equipment_width_mm=900, equipment_height_mm=2200)
    assert (ws.front_mm, ws.width_mm, ws.height_mm) == (1000, 900, 2200)


def test_a_provision_gives_the_clearance_its_values_ask_for():
    given = {"voltage_to_ground_v": 277, "condition": "C", "built": "2020-01-01",
             "rear_access_required": True}  # fmt: skip
    c = provision_clearance("osha-1910-303:2007/working-space", given)
    assert (c.front_mm, c.rear_mm) == (1200, 762)
    assert c.width_mm is None  # it depends on a width that wasn't given
    assert c.source == "osha-1910-303:2007/working-space/depth, 1910.303(g)(1)(i)(A)"
    without = provision_clearance("osha-1910-303:2007/working-space",
                                  {**given, "rear_access_required": False})  # fmt: skip
    assert without.rear_mm == 0


def test_a_provision_that_gives_no_depth_says_what_it_needs():
    with pytest.raises(ClearanceError, match="It may need built, condition"):
        provision_clearance("osha-1910-303:2007/working-space", {"voltage_to_ground_v": 277})
    with pytest.raises(ClearanceError, match="gives no depth for nothing given"):
        provision_clearance("nfpa-70:2023/communications")
