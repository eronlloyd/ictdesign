import doctest

import pytest

from ictdesign import data
from ictdesign.av import sightlines
from ictdesign.av.display import Display, Image
from ictdesign.av.rooms import Room
from ictdesign.av.seating import arrange
from ictdesign.av.sightlines import Row, SightlineError, c_values, check, distances, rake, rows
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(sightlines).failed == 0


def test_rules_have_sources_and_are_pending_validation():
    for row in data.rows("av_seating", "sightline"):
        assert "needs validation (#411)" in row["source"]
        assert row["blocked_c_mm"] < row["min_c_mm"]


def test_c_value_by_hand():
    # focus 1000 mm; front eye 1200 at 5 m, back eye 1400 (on a 200 mm riser) at 6 m:
    # the back sightline at 5 m is 1000 + 400 * 5/6 = 1333.3, so C = 133.3 mm
    two = [Row("B", 6000, 200), Row("A", 5000)]
    assert c_values(two, focus_mm=1000) == [None, 133.3]
    assert c_values([], focus_mm=1000) == []


def test_rake_meets_its_c_value_and_never_steps_down():
    xs = [4000 + 900 * i for i in range(12)]
    floors = rake(xs, focus_mm=1100, c_mm=120)
    cs = c_values(
        [Row(str(i), x, f) for i, (x, f) in enumerate(zip(xs, floors, strict=True))], 1100
    )
    assert all(c == pytest.approx(120, abs=0.2) for c in cs[1:])
    assert floors == sorted(floors)
    stepped = rake(xs, focus_mm=1100, c_mm=120, step_mm=25)
    assert all(f % 25 == 0 for f in stepped)
    assert all(s >= f - 1e-9 for s, f in zip(stepped, floors, strict=True))
    # a focus far above the eyes needs no rake
    assert rake([3000, 4000], focus_mm=5000, c_mm=60) == [0.0, 0.0]


def _hall():
    return Room("Hall", rect(0, 0, 14_000, 16_000), type="lecture-hall", seats=160)


def test_rows_from_a_plan_are_nearest_first_with_their_floors():
    plan = arrange(_hall())
    screen = Display("S", Image.from_diagonal(diagonal_in=150))
    section = rows(plan, screen)
    assert [r.label for r in section] == list(plan.rows)
    assert section[0].distance_mm == plan.layout.first_row_mm + plan.layout.chair_depth_mm / 2
    assert distances(plan, screen) == [r.distance_mm for r in section]
    with pytest.raises(SightlineError):
        rows(plan, screen, floors=[0.0])


def test_flat_floor_is_blocked_and_staggered_seats_are_more_forgiving():
    plan = arrange(_hall())
    high = Display("S", Image.from_diagonal(diagonal_in=150), bottom_mm=1800)
    in_line = check(plan, high)
    staggered = check(plan, high, staggered=True)
    assert len(staggered) <= len(in_line)
    assert {p.severity for p in staggered} <= {"warning", "error"}
    low = Display("S", Image.from_diagonal(diagonal_in=150), bottom_mm=900)
    assert {p.kind for p in check(plan, low)} == {"blocked"}


def test_c_value_warning_between_blocked_and_the_minimum():
    plan = arrange(_hall())
    screen = Display("S", Image.from_diagonal(diagonal_in=150), bottom_mm=1220)
    floors = rake(distances(plan, screen), focus_mm=1220, c_mm=90)
    found = check(plan, screen, floors=floors)
    assert found and {p.kind for p in found} == {"c-value"}
    assert all(p.severity == "warning" for p in found)
    assert check(plan, screen, floors=floors, staggered=True) == []


def test_rows_behind_the_image_are_refused():
    with pytest.raises(SightlineError):
        c_values([Row("A", 0)], focus_mm=1000)
    with pytest.raises(SightlineError):
        rake([0, 1000], focus_mm=1000, c_mm=60)
