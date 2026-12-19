import doctest
from itertools import pairwise

import pytest

from ictdesign.draw.drawing import INK
from ictdesign.draw.svg import to_svg
from ictdesign.security import coverage
from ictdesign.security.coverage import Placement, bands, check, coverage_plan, gaps
from ictdesign.security.video import DORI, Camera, Mount, VideoError, task_range
from ictdesign.spaces.floor import rect
from ictdesign.spaces.walls import walls

CAM = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
C1 = Placement(CAM, Mount(height_m=3.0, tilt_deg=15), (300, 300), facing_deg=-45)
ROOM = rect(0, 0, 12000, 8000)


def test_module_doctests():
    assert doctest.testmod(coverage).failed == 0


def test_placement_spans_the_horizontal_field():
    assert (C1.start_deg, C1.end_deg) == (-90, 0)
    assert C1.name == "C1"


def test_bands_run_most_demanding_first_and_touch():
    bs = bands(C1)
    assert [t for t, _, _ in bs] == ["identify", "recognize", "observe", "detect"]
    for (_, _, far), (_, near, _) in pairwise(bs):
        assert near == far
    # Each band ends where that task's own range ends.
    for t, _, far in bs:
        r = task_range(C1.camera, C1.mount, t)
        assert r is not None
        assert far == pytest.approx(r[1] * 1000)


def test_bands_leave_out_tasks_the_camera_never_serves():
    low = Placement(Camera("L", h_px=640, v_px=480, hfov_deg=90), C1.mount, (0, 0))
    assert "identify" not in [t for t, _, _ in bands(low)]


def test_gaps_shrink_with_a_second_camera_and_grow_behind_a_wall():
    one = gaps([C1], ROOM, "recognize")
    c2 = Placement(CAM, C1.mount, (11700, 7700), facing_deg=135)
    two = gaps([C1, c2], ROOM, "recognize")
    assert two.covered_pct > one.covered_pct
    wall = [((6000, 0), (6000, 6000))]
    walled = gaps([C1], ROOM, "recognize", occluders=wall)
    assert walled.covered_pct < one.covered_pct
    # A point just behind the wall, inside the field and range, is a gap.
    assert any(x > 6000 and y < 2000 for x, y in walled.uncovered)


def test_keep_out_points_are_not_sampled():
    column = rect(5000, 3000, 1000, 1000)
    sides = [(column[i], column[(i + 1) % 4]) for i in range(4)]
    with_column = gaps([C1], ROOM, "recognize", occluders=sides)
    kept_out = gaps([C1], ROOM, "recognize", occluders=sides, keep_out=[column])
    assert any(5000 < x < 6000 and 3000 < y < 4000 for x, y in with_column.uncovered)
    assert not any(5000 < x < 6000 and 3000 < y < 4000 for x, y in kept_out.uncovered)


def test_gaps_needs_a_positive_grid():
    with pytest.raises(VideoError):
        gaps([C1], ROOM, "detect", grid_mm=0)


def test_check_reports_a_gap_problem():
    (p,) = check([C1], ROOM, "recognize")
    assert p.kind == "gap"
    assert p.refs == ("recognize", "C1")
    assert check([C1], ROOM, "recognize", required_pct=60) == []


def test_coverage_plan_draws_bands_walls_gaps_and_cameras():
    d = coverage_plan(walls(ROOM), [C1], task="recognize", outline=ROOM)
    layers = {s.layer for s in d.items}
    assert {"security/video", "checks"} <= layers
    assert {f"C1-fan-{t}" for t in DORI} <= set(d.styles)
    assert 'fill-opacity="0.35"' in to_svg(d)


def test_a_more_demanding_task_covers_less():
    big = rect(0, 0, 40000, 30000)
    pct = [gaps([C1], big, t, grid_mm=1000).covered_pct for t in DORI]
    assert pct == sorted(pct, reverse=True)
    assert pct[0] > pct[-1]


def test_coverage_plan_legend_names_bands_gaps_and_share():
    d = coverage_plan(walls(ROOM), [C1], task="recognize", outline=ROOM)
    notes = [t.text for t in d.items if type(t).__name__ == "Text" and t.layer == "notes"]
    assert notes[:6] == ["Camera coverage", "Camera, pointing the way it faces", "Identify",
                         "Recognize", "Observe", "Detect"]  # fmt: skip
    assert "Recognize not served" in notes
    assert any(n.startswith("Recognize: ") and n.endswith("% of the area") for n in notes)
    bare = coverage_plan(walls(ROOM), [C1], legend=False)
    assert not any(getattr(s, "layer", "") == "notes" for s in bare.items)


def test_cameras_get_a_symbol_and_a_tag_inside_the_room():
    cam2 = Camera("C2", h_px=2560, v_px=1440, hfov_deg=90)
    corner = Placement(cam2, C1.mount, (11800, 7800), facing_deg=135)
    d = coverage_plan(walls(ROOM), [C1, corner])
    tags = [s for s in d.items if type(s).__name__ == "Text" and s.text in ("C1", "C2")]
    assert sorted(t.text for t in tags) == ["C1", "C2"]
    for t in tags:
        assert 300 < t.x < 11700 and 300 < t.y < 7700
    wedges = [s for s in d.items if type(s).__name__ == "Polygon" and s.fill == INK
              and s.layer == "security/video"]  # fmt: skip
    assert len(wedges) == 2


def test_coverage_plan_draws_keep_out_gray_and_names_it():
    from ictdesign.security.coverage import KEEP_OUT

    column = ((5000, 3000), (5600, 3000), (5600, 3600), (5000, 3600))
    d = coverage_plan(walls(ROOM), [C1], task="recognize", outline=ROOM, keep_out=[column])
    grays = [s for s in d.items if type(s).__name__ == "Polygon" and s.fill == KEEP_OUT]
    assert [g.points for g in grays] == [tuple((float(x), float(y)) for x, y in column)]
    notes = [t.text for t in d.items if type(t).__name__ == "Text" and t.layer == "notes"]
    assert "Not floor (kept out)" in notes
    assert "Not floor (kept out)" not in [
        t.text for t in coverage_plan(walls(ROOM), [C1]).items if type(t).__name__ == "Text"
    ]
