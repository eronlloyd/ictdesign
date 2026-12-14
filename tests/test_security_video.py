import doctest
from math import inf, radians, tan

import pytest

from ictdesign.security import video
from ictdesign.security.video import (
    DORI,
    Camera,
    Mount,
    VideoError,
    dori,
    slant_m,
    target,
    task,
    task_range,
    tasks,
    view,
)


def test_module_doctests():
    assert doctest.testmod(video).failed == 0


def test_tasks_rise_in_pixel_density_and_dori_is_four_of_them():
    ppm = [t.px_per_m for t in tasks()]
    assert ppm == sorted(ppm)
    assert set(DORI) <= {t.slug for t in tasks()}
    assert all(t.needs_validation for t in tasks())
    with pytest.raises(VideoError):
        task("glance")
    with pytest.raises(VideoError):
        target("dog")


def test_density_and_distance_are_inverse():
    cam = Camera("C", h_px=3840, v_px=2160, hfov_deg=60)
    for t in tasks():
        d = cam.distance_m(t.slug)
        assert cam.px_per_m(d) == pytest.approx(t.px_per_m)
    # A number is a density in px/m.
    assert cam.distance_m(125) == pytest.approx(cam.distance_m("recognize"))
    # Doubling the resolution doubles every DORI distance.
    wide = Camera("W", h_px=1920, v_px=1080, hfov_deg=60)
    assert all(dori(cam)[k] == pytest.approx(2 * dori(wide)[k]) for k in DORI)


def test_field_of_view_from_lens_and_aspect():
    cam = Camera("L", h_px=1920, v_px=1080, focal_mm=2.8, sensor_w_mm=5.6)
    assert cam.hfov_deg == pytest.approx(90)
    assert tan(radians(cam.vfov_deg / 2)) == pytest.approx(1080 / 1920)
    assert Camera("V", h_px=1920, v_px=1080, hfov_deg=90, vfov_deg=40).vfov_deg == 40


@pytest.mark.parametrize(
    "kwargs",
    [{"h_px": 0}, {"hfov_deg": 0}, {"hfov_deg": 180}, {"vfov_deg": 200}],
)
def test_bad_cameras_are_refused(kwargs):
    with pytest.raises(VideoError):
        Camera("X", **({"h_px": 1920, "v_px": 1080, "hfov_deg": 90} | kwargs))


def test_bad_mounts_and_distances_are_refused():
    with pytest.raises(VideoError):
        Mount(height_m=0)
    with pytest.raises(VideoError):
        Mount(height_m=3, tilt_deg=-95)
    cam = Camera("C", h_px=1920, v_px=1080, hfov_deg=90)
    with pytest.raises(VideoError):
        cam.px_per_m(0)
    with pytest.raises(VideoError):
        cam.distance_m(0)


def test_view_along_the_floor():
    cam = Camera("C", h_px=1920, v_px=1080, hfov_deg=90, vfov_deg=40)
    # Level camera: the head is never under the lowest ray close in; the view never ends.
    level = view(cam, Mount(height_m=3.0, tilt_deg=0))
    assert level.near_m == pytest.approx(1.2 / tan(radians(20)))
    assert level.far_m == inf
    # Tilted 40 degrees: the top ray is 20 degrees down, so the feet leave the view.
    steep = view(cam, Mount(height_m=3.0, tilt_deg=40))
    assert steep.far_m == pytest.approx(3.0 / tan(radians(20)))
    assert steep.near_m == pytest.approx(1.2 / tan(radians(60)))
    assert steep.blind_m == steep.near_m
    # Looking straight down: nothing in front is blind.
    assert view(cam, Mount(height_m=3.0, tilt_deg=90)).near_m == 0
    # Mounted below head height, a level camera sees the head straight away.
    assert view(cam, Mount(height_m=1.5, tilt_deg=0)).near_m == 0


def test_task_range_uses_the_slant_distance_to_the_face():
    cam = Camera("C", h_px=1920, v_px=1080, hfov_deg=90)
    m = Mount(height_m=3.0, tilt_deg=20)
    near, far = task_range(cam, m, "identify")
    assert slant_m(m, far, target().face_m) == pytest.approx(cam.distance_m("identify"))
    assert near == view(cam, m).near_m
    # A camera mounted so high the face is beyond reach straight below gets nothing.
    assert task_range(cam, Mount(height_m=30.0, tilt_deg=60), "identify") is None
    # A task reached only inside the blind zone gets nothing either.
    narrow = Camera("N", h_px=640, v_px=480, hfov_deg=100)
    assert task_range(narrow, Mount(height_m=3.0, tilt_deg=10), "identify") is None
