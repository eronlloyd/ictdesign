from math import pi

import pytest

from ictdesign.geometry.plan import (
    PlanError,
    area_and_centroid,
    fan_polygon,
    inside,
    line_gap,
    visibility,
)


def test_an_open_fan_reaches_its_radius_and_covers_a_sector():
    rays = visibility((0, 0), radius_mm=2000, start_deg=0, end_deg=90, step_deg=0.5)
    assert all(d == 2000 for _, d in rays)
    area, _ = area_and_centroid(fan_polygon((0, 0), rays))
    assert area == pytest.approx(pi * 2000**2 / 4, rel=1e-4)
    band, _ = area_and_centroid(fan_polygon((0, 0), rays, inner_mm=1000, outer_mm=1500))
    assert band == pytest.approx(pi * (1500**2 - 1000**2) / 4, rel=1e-4)


def test_angles_run_counter_clockwise_on_the_page_with_y_down():
    (_, d), *_ = visibility((0, 0), [((-50, -100), (50, -100))], radius_mm=500,
                            start_deg=90, end_deg=90.5, step_deg=1)  # fmt: skip
    assert d == pytest.approx(100)  # 90 degrees points to -y, up the page


def test_a_wall_casts_a_shadow_and_corners_are_exact():
    wall = ((1000.0, 0.0), (1000.0, 1000.0))  # south-east of the origin
    rays = visibility((0, 0), [wall], radius_mm=3000, start_deg=-90, end_deg=0, step_deg=10)
    region = fan_polygon((0, 0), rays)
    assert not inside((2000, 500), region)  # behind the wall
    assert inside((900, 500), region)  # in front of it
    assert inside((500, 1500), region)  # beside it, past its end
    # A ray grazes the wall's far end: the shadow's edge is on the line through it.
    angles = [a for a, _ in rays]
    assert any(abs(a + 45) < 1e-3 for a in angles)


def test_full_circle_and_a_room_from_inside():
    room = [((0, 0), (4000, 0)), ((4000, 0), (4000, 3000)), ((4000, 3000), (0, 3000)),
            ((0, 3000), (0, 0))]  # fmt: skip
    rays = visibility((1000, 1000), room, radius_mm=50000, step_deg=2)
    area, _ = area_and_centroid(fan_polygon((1000, 1000), rays))
    assert area == pytest.approx(12e6, rel=1e-9)


@pytest.mark.parametrize(("inner", "outer"), [(-1, 10), (10, 10), (20, 10)])
def test_bad_bands_and_fans_are_refused(inner, outer):
    rays = visibility((0, 0), radius_mm=100)
    with pytest.raises(PlanError):
        fan_polygon((0, 0), rays, inner_mm=inner, outer_mm=outer)
    with pytest.raises(PlanError):
        visibility((0, 0), radius_mm=0)
    with pytest.raises(PlanError):
        visibility((0, 0), radius_mm=10, step_deg=0)


def test_the_gap_between_two_lines():
    a = [(0, 0), (100, 0)]
    assert line_gap(a, [(0, 30), (50, 20), (100, 30)]) == 20  # a corner over a side
    assert line_gap(a, [(103, 4), (200, 4)]) == 5  # past the end: corner to corner
    assert line_gap(a, [(50, -10), (50, 10)]) == 0  # they cross
    assert line_gap(a, [(50, 0), (50, 10)]) == 0  # they touch
    assert line_gap([(50, 7), (50, 7)], a) == 7  # a point
