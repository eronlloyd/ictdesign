import doctest

import pytest

from ictdesign.security import perimeter
from ictdesign.security.doors import DoorError
from ictdesign.security.perimeter import (
    Barrier,
    DetectionZone,
    Fence,
    Gate,
    check,
    clear_zones,
    distance_m,
    rating,
    zones_along,
)

SQUARE = Fence("F", [(0, 0), (100, 0), (100, 100), (0, 100)])


def test_module_doctests():
    assert doctest.testmod(perimeter).failed == 0


def test_zones_are_equal_and_no_longer_than_the_kind_allows():
    zones = zones_along(SQUARE, "microwave")  # 400 m in zones of up to 120 m
    assert len(zones) == 4
    assert {z.length_m for z in zones} == {100.0}
    assert check(SQUARE, zones) == []


def test_an_open_fence_has_no_closing_side():
    line = Fence("L", [(0, 0), (250, 0)], closed=False)
    assert line.length_m == 250.0
    assert [z.length_m for z in zones_along(line, "fence-vibration")] == pytest.approx(
        [250 / 3] * 3, abs=1e-5
    )


def test_gap_overlap_and_long_zone_are_found():
    zones = [DetectionZone(1, "ir-beam", 0, 150), DetectionZone(2, "ir-beam", 140, 300)]
    kinds = [p.kind for p in check(SQUARE, zones)]
    assert kinds == ["zone-length", "zone-overlap", "zone-length", "zone-gap"]


def test_a_gate_inside_one_zone_passes():
    zones = zones_along(SQUARE, "fence-vibration")
    assert check(SQUARE, zones, gates=[Gate("G", at_m=50, width_m=6)]) == []


def test_ratings_compare_vehicle_speed_and_penetration():
    assert rating("K4") == rating("M30-P1")
    assert rating("H50-P1").meets("M50-P1")
    assert not rating("M50-P2").meets("M50-P1")
    assert not rating("M30-P1").meets("M40-P1")
    assert rating("M50-P4").penetration_m == float("inf")
    with pytest.raises(DoorError):
        rating("X50-P1")
    with pytest.raises(DoorError):
        rating("M50")


def test_an_unrated_gate_fails_a_rated_site():
    p = check(SQUARE, zones_along(SQUARE, "fence-vibration"),
              gates=[Gate("Ped", at_m=50, width_m=1.2)], required="M30-P1")  # fmt: skip
    assert [(x.kind, x.message) for x in p] == [
        ("rating", "Ped is unrated; the site needs M30-P1.")
    ]


def test_standoff_measured_from_the_nearest_corner():
    b = Barrier("B", [(10, 10), (40, 10)], "M50-P1")
    house = [(43, 14), (60, 14), (60, 30), (43, 30)]
    assert distance_m((43, 14), list(b.points)) == pytest.approx(5.0)
    p = check(SQUARE, zones_along(SQUARE, "microwave"), barriers=[b], building=house,
              standoff_m=6)  # fmt: skip
    assert [x.kind for x in p] == ["standoff"]
    assert check(SQUARE, zones_along(SQUARE, "microwave"), barriers=[b], building=house,
                 standoff_m=5) == []  # fmt: skip


def test_clear_zones_by_side():
    zones = zones_along(SQUARE, "microwave")
    p = check(SQUARE, zones, obstacles=[(50, 95), (50, 105), (50, 50)])
    assert [x.message for x in p] == [
        "(50, 95) stands 5 m inside the fence, in the 9 m clear zone.",
        "(50, 105) stands 5 m outside the fence, in the 6 m clear zone.",
    ]
    assert check(SQUARE, zones, obstacles=[(50, 105)], clear_outside_m=4) == []


def test_clear_zone_edges():
    inner, outer = clear_zones(SQUARE, inside_m=10, outside_m=5)
    xs = sorted({x for x, _ in inner})
    assert xs == [10.0, 90.0]
    assert sorted({x for x, _ in outer}) == [-5.0, 105.0]
    with pytest.raises(DoorError):
        clear_zones(Fence("L", [(0, 0), (1, 0)], closed=False))
