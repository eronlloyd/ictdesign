"""Elevation views (draw.elevations), door elevations (security.elevations) and the A/V wall
elevation's mounts and reach band (#419)."""

import pytest

from ictdesign.draw import Dim, Polygon, Rect, Text
from ictdesign.draw.elevations import band, height, mounted, wall
from ictdesign.draw.section import Section
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.elevations import door_elevation, hardware_band, mounting


def test_elevation_helpers_use_section_coordinates():
    e = Section(origin=(100, 0))
    floor, ceiling, *_, dim = wall(e, 3000, 2400)
    assert (floor.x1, floor.y1, floor.x2) == (100, 0, 3100) and ceiling.y1 == -2400
    assert dim.text == "2400 mm"
    assert len(wall(e, 3000, 2400, dimension=False)) == 4
    box, label = mounted(e, 500, 1000, 200, 100, "R")
    assert (box.x, box.y, box.w, box.h) == (500.0, -1050.0, 200, 100) and label.text == "R"
    assert mounted(e, 0, 0, 1, 1)[1] is None
    assert height(e, 0, 1016).text == "1016 mm AFF"
    shade, text = band(e, 0, 1000, 864, 1219, "Band")
    assert isinstance(shade, Polygon) and min(y for _, y in shade.points) == -1219
    assert text.text == "Band\n864 to 1219 mm"


def test_every_mounting_row_names_a_category_and_a_place():
    for slug in ("hinge", "mortise-lock", "exit-device", "closer", "request-to-exit"):
        assert mounting(slug) is not None
    assert mounting("silencer") is None  # not drawn on an elevation
    with pytest.raises(DoorError):
        mounting("doorbell")
    b = hardware_band()
    assert (b.low_mm, b.high_mm) == (864, 1219) and b.needs_validation


def _texts(d, kind=Text):
    return [it for it in d.items if isinstance(it, kind)]


def test_hinges_go_on_the_hinge_side_of_the_hand():
    sets = HardwareSet("1", (Hardware("hinge", quantity=3), Hardware("mortise-lock")))
    for hand, hinge_left in (("LH", True), ("RH", False)):
        o = Opening("1", width_mm=900, height_mm=2100, handing=hand)
        d = door_elevation(o, sets)
        hinges = [r for r in _texts(d, Rect) if r.title == "H"]
        lock = next(r for r in _texts(d, Rect) if r.title == "L")
        assert len(hinges) == 3
        assert all((h.x < lock.x) == hinge_left for h in hinges)


def test_items_at_their_heights_and_operable_ones_dimensioned():
    o = Opening("2", width_mm=915, height_mm=2134)
    s = HardwareSet("2", (Hardware("hinge", quantity=4), Hardware("exit-device", height_mm=1000),
                          Hardware("door-position-switch")))  # fmt: skip
    d = door_elevation(o, s, wall_devices=(("R", 1100, "Card reader"),))
    rects = {r.title: r for r in _texts(d, Rect) if r.title}
    exit_bar = rects["ED"]
    assert exit_bar.y + exit_bar.h / 2 == pytest.approx(-1000)  # its own height wins
    dps = rects["DPS"]
    assert dps.y + dps.h / 2 == pytest.approx(-2134)  # in the head
    dims = sorted(t.text for t in _texts(d, Dim))
    assert "1000 mm AFF" in dims and "1100 mm AFF" in dims
    keys = [t.text for t in _texts(d) if t.text.startswith(("ED ", "R "))]
    assert keys == ["ED  Exit device", "R  Card reader"]
    with pytest.raises(DoorError, match="single leaves"):
        door_elevation(Opening("3", width_mm=1800, height_mm=2134, leaves=2), s)


def test_av_wall_elevation_draws_mounts_and_shades_the_reach_range():
    from ictdesign.av.devices import Device
    from ictdesign.av.display import Display, Image
    from ictdesign.av.drawings import elevation
    from ictdesign.av.rooms import Room
    from ictdesign.spaces.floor import rect

    room = Room("R", rect(0, 0, 6000, 6000), type="training", seats=8)
    screen = Display("D1", Image.from_diagonal(diagonal_in=75))
    bare = elevation(room, [screen])
    titles = {r.title for r in _texts(bare, Rect)}
    assert {"D1 mount", "D1 backbox"} <= titles
    assert not [p for p in _texts(bare, Polygon) if p.title == "Forward reach"]
    panel = Device("CP-1", "control", wall=room.front_wall, offset_mm=5000)
    with_panel = elevation(room, [screen], devices=[panel])
    assert [p for p in _texts(with_panel, Polygon) if p.title == "Forward reach"]


def test_camera_section_shows_blind_zone_and_task_band():
    from ictdesign.draw import Line
    from ictdesign.security.elevations import camera_section
    from ictdesign.security.video import Camera, Mount, task_range, view

    cam, mount = Camera("C1", h_px=2560, v_px=1440, hfov_deg=100), Mount(height_m=3, tilt_deg=15)
    s = camera_section(cam, mount, "recognize")
    zones = {p.title: p for p in _texts(s, Polygon)}
    near, far = task_range(cam, mount, "recognize")
    band = zones["Face at recognize"]
    assert min(x for x, _ in band.points) == pytest.approx(near * 1000, abs=1)
    assert max(x for x, _ in zones["Head not seen"].points) == pytest.approx(
        view(cam, mount).near_m * 1000, abs=1
    )
    assert f"recognize {near:.2f} to {far:.2f} m" in [d.text for d in _texts(s, Dim)]
    rays = [ln for ln in _texts(s, Line) if ln.style == "ray"]
    assert len(rays) == 2 and min(min(r.y1, r.y2) for r in rays) >= -3000 - 600 - 1
