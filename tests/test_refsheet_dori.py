import doctest

from ictdesign.refsheets import dori, sheet
from ictdesign.refsheets.dori import distance_rows, distance_table, task_rows
from ictdesign.security.video import Camera, tasks


def test_module_doctests():
    assert doctest.testmod(dori).failed == 0


def test_tasks_come_from_the_data_file():
    assert [r[0] for r in task_rows()] == [t.name for t in tasks()]


def test_distances_match_the_camera_model():
    rows = distance_rows()
    assert len(rows) == 9
    cam = Camera("c", h_px=3840, v_px=2160, hfov_deg=30)
    assert rows[-1][1:] == tuple(f"{cam.distance_m(t):.1f}" for t in
                                 ("identify", "recognize", "observe", "detect"))  # fmt: skip
    # A narrower field, or more pixels, reaches farther.
    assert float(rows[1][1]) > float(rows[0][1])
    assert float(rows[3][1]) > float(rows[0][1])
    assert len({r["id"] for r in distance_table().rows}) == 9


def test_the_sheet_fits_every_format():
    s = sheet("dori-at-a-glance")
    assert s.category == "Physical security and A/V"
    assert all(not s.check(f) for f in s.formats)
