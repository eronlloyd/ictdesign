import doctest
from math import radians, tan

import pytest

from ictdesign.av import conferencing
from ictdesign.av.conferencing import (
    CameraError,
    PlacedCamera,
    aim_deg,
    camera,
    camera_plan,
    cameras,
    check,
    close_up_reach_mm,
    framed,
    framing_reach_mm,
    px_per_m,
)
from ictdesign.av.rooms import Opening, Room
from ictdesign.av.seating import arrange
from ictdesign.draw import to_svg
from ictdesign.spaces.floor import rect


def _room(**kw):
    return Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14, **kw)


def test_doctests():
    assert doctest.testmod(conferencing, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_every_camera_has_a_source_and_a_sane_view():
    for c in cameras():
        assert c.source
        assert 0 < c.tele_hfov_deg <= c.hfov_deg < 180
    with pytest.raises(CameraError):
        camera("nope")


def test_reach_matches_a_hand_calculation():
    hd = camera("fixed-hd")
    # 1920 px over a frame 2 x d x tan(45 deg) wide keeps 200 px/m out to 4.8 m.
    assert framing_reach_mm(hd) == pytest.approx(1920 / (2 * 200 * tan(radians(45))) * 1000)
    assert px_per_m(hd, framing_reach_mm(hd)) == pytest.approx(200, abs=0.1)
    # A 1 m close-up at 6.3 degrees is 9.09 m away.
    assert close_up_reach_mm(camera("ptz-12x")) == pytest.approx(
        1000 / (2 * tan(radians(6.3 / 2))), abs=0.1
    )
    with pytest.raises(CameraError):
        px_per_m(hd, 0)


def test_default_aim_is_square_into_the_room():
    room = _room()
    assert aim_deg(room, PlacedCamera("C", (3000, 100), camera("fixed-hd"))) == -90.0
    side = _room(front_wall=2)
    assert aim_deg(side, PlacedCamera("C", (5900, 4000), camera("fixed-hd"))) == pytest.approx(
        180.0
    )


def test_a_seat_behind_the_camera_is_unframed():
    room = _room()
    seats = arrange(room)
    back = PlacedCamera("C", (3000, 100), camera("ptz-12x"), aim_deg=90)
    assert all(not by for by in framed(room, [back], seats).values())
    assert [p.kind for p in check(room, [back], seats)] == ["unframed"]


def test_two_cameras_share_the_seats():
    room = _room()
    seats = arrange(room)
    hd = camera("fixed-hd")
    pair = [PlacedCamera("F", (3000, 100), hd), PlacedCamera("B", (3000, 7900), hd, aim_deg=90)]
    assert check(room, pair, seats) == []


def test_a_window_outside_the_view_is_fine():
    room = _room(openings=(Opening(1, 1000, 1500, kind="window", sill_mm=900, offset_mm=500),))
    seats = arrange(room)
    assert check(room, [PlacedCamera("C", (3000, 100), camera("ptz-12x"))], seats) == []


def test_close_up_warns_past_the_zoom():
    room = Room("Hall", rect(0, 0, 8000, 16000), type="classroom", seats=60)
    seats = arrange(room)
    found = check(room, [PlacedCamera("C", (4000, 100), camera("ptz-12x"))], seats)
    assert "close-up" in [p.kind for p in found]
    found = check(room, [PlacedCamera("C", (4000, 100), camera("ptz-20x"))], seats)
    assert "close-up" not in [p.kind for p in found]


def test_plan_draws_every_seat_and_the_count():
    room = _room(openings=(Opening(3, 3000, 1500, kind="window", sill_mm=900),))
    seats = arrange(room)
    d = camera_plan(room, [PlacedCamera("CAM-1", (3000, 100), camera("fixed-hd"))], seats)
    texts = [getattr(it, "text", "") for it in d.items]
    assert "CAM-1" in texts
    assert any("5 of 13 seats unframed" in t for t in texts)


def test_the_camera_plan_swings_the_door():
    door = Opening(3, 915, 2135, offset_mm=800, hinge="start", swing="in")
    room = _room(openings=(door,))
    d = camera_plan(room, [PlacedCamera("CAM-1", (3000, 150), camera("ptz-12x"))], arrange(room))
    layers = [layer for _, _, layer in d.walk()]
    assert "spaces/doors" in layers
    assert "Arc: door swing." in to_svg(d)
