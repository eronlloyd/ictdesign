"""Cameras, access points and lights that go with a changed layout."""

from dataclasses import replace

import pytest

from ictdesign.geometry.plan import rect
from ictdesign.planning.floor.cameras import CameraNeeds, check_cameras, place_cameras
from ictdesign.planning.floor.device_moves import move_devices
from ictdesign.planning.floor.hall_wifi import WirelessNeeds, place_access_points
from ictdesign.planning.floor.lights import LightNeeds, place_lights
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup
from ictdesign.spaces.racks import Rack, rack_type

DOOR = Keepout("Way in", rect(0, 3000, 100, 1000), "door")


def hall(*things, second_mm=4670, east_mm=0):
    """Two rows with an aisle between them, and what else stands in the room."""
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    racks = [
        PlacedRack(Rack(cabinet, name=f"{r}{i}"), 3000 + east_mm + 600 * i, y, way, RackGroup(r, r))
        for r, y, way in (("a", 2400, "south"), ("b", second_mm, "north"))
        for i in range(8)
    ]
    return Layout(
        Floor("Hall", rect(0, 0, 12000, 9000), list(things), ceiling_mm=4000), racks=racks
    )


def devices(layout):
    """All three over a hall, as the planner places them."""
    lights = place_lights(layout, LightNeeds())
    cameras = place_cameras(lights.layout, CameraNeeds(color_lux=0.5, to=("a*",)), lights)
    wireless = place_access_points(cameras.layout, WirelessNeeds(to=("a*",)))
    return {"lights": lights, "cameras": cameras, "wireless": wireless}


@pytest.fixture(scope="module")
def planned():
    return devices(hall(DOOR))


def test_nothing_moves_over_the_same_layout(planned):
    # The old devices are still in this layout: they don't stand in their own way.
    for layout in (hall(DOOR), planned["wireless"].layout):
        after = move_devices(layout, **planned)
        assert not after.moves
        assert after.holds
        assert after.lights == planned["lights"]
        assert after.cameras == planned["cameras"]
        assert after.wireless == planned["wireless"]
        assert after.layout == planned["wireless"].layout
        assert str(after) == "No device moves.\nEverything that held before still does."


def test_devices_go_with_their_aisle_and_their_cabinets(planned):
    after = move_devices(hall(DOOR, second_mm=5270), **planned)
    was = {e.name: e for e in planned["lights"].lights}
    aisle = [e for e in after.lights.lights if e.lane == "aisle a to b"]
    assert aisle
    for e in aisle:  # the aisle is 600 mm wider, so its middle is 300 mm south
        assert e.spot.at == (was[e.name].spot.at[0], was[e.name].spot.at[1] + 300)
    whys = {m.name: m for m in after.moves}
    assert str(whys[aisle[0].name]).endswith("0.3 m south with the aisle between a and b.")
    assert len(after.layout.devices) == len(planned["wireless"].layout.devices)
    # Every camera's lens and picture went with it.
    for c in after.cameras.cameras:
        assert c.placement.at == c.spot.at


def test_a_camera_goes_with_its_door(planned):
    door = replace(DOOR, outline=rect(0, 5000, 100, 1000))
    after = move_devices(hall(door), cameras=planned["cameras"])
    (cam,) = [c for c in after.cameras.cameras if c.job == "Way in"]
    (was,) = [c for c in planned["cameras"].cameras if c.job == "Way in"]
    assert cam.spot.at[1] > was.spot.at[1] + 1000
    assert any(m.name == cam.name and "with door Way in" in m.why for m in after.moves)
    assert after.lights is after.wireless is None


def test_a_door_that_is_gone_takes_its_camera(planned):
    after = move_devices(hall(), cameras=planned["cameras"])
    lost = after.moves[0]
    assert (lost.name, lost.now) == ("CAM-01", None)
    assert [p.message for p in after.problems if p.kind == "device-lost"] == [
        "CAM-01 is left out: door Way in is gone."
    ]
    assert "CAM-01" not in {d.tag for d in after.layout.devices}
    assert "- CAM-01 is left out: door Way in is gone." in str(after)


def test_a_camera_that_no_longer_sees_its_door_is_named(planned):
    cam = planned["cameras"].cameras[0]
    x = (cam.spot.at[0] + 300) / 2
    screen = Keepout("Screen", rect(x, 2000, 100, 3000), "wall")
    after = move_devices(hall(DOOR, screen), cameras=planned["cameras"])
    assert any(p.message.startswith("Way in: CAM-01 doesn't identify") for p in after.problems)


def test_a_device_steps_aside_or_is_left_out():
    lights = place_lights(hall(DOOR))
    e = next(e for e in lights.lights if e.lane == "the south side")
    x, y = e.spot.at
    beside = Keepout("New", rect(x - 100, y - 100, 200, 200), "column")
    after = move_devices(hall(DOOR, beside), lights=lights)
    (move,) = [m for m in after.moves if m.name == e.name]
    assert move.now
    assert "New" in move.why
    wide = Keepout("Plant", rect(x - 1900, y - 1500, 3800, 3000), "column")
    after = move_devices(hall(DOOR, wide), lights=lights)
    (lost,) = [m for m in after.moves if m.name == e.name]
    assert lost.now is None
    assert e.name in {r for p in after.problems for r in p.refs}


def test_only_what_held_before_counts():
    needs = LightNeeds(lux=20000, face_lux=0)  # far more than can hang
    lights = place_lights(hall(DOOR), needs)
    assert lights.problems
    after = move_devices(hall(DOOR), lights=lights)
    assert after.lights.problems == lights.problems
    assert after.holds


def test_a_weaker_signal_is_told():
    needs = WirelessNeeds(signal_dbm=-46, covered_pct=95, row_loss_db=30)
    points = place_access_points(hall(DOOR, second_mm=6500), needs)
    assert not points.problems
    after = move_devices(hall(DOOR, second_mm=5300), wireless=points)
    assert after.wireless.covered_pct < 95 <= points.covered_pct
    assert [p.kind for p in after.problems] == ["wifi-gap"]
    assert [p.name for p in after.wireless.points] == [p.name for p in points.points]


def test_what_makes_no_sense(planned):
    with pytest.raises(RuleError, match="Give the cameras"):
        move_devices(hall())
    with pytest.raises(RuleError, match="watches door Way in"):
        check_cameras(hall(), planned["cameras"].needs, planned["cameras"].cameras)


def test_devices_that_hang_in_the_way_are_named(planned):
    x, y = planned["cameras"].cameras[-1].spot.at
    there = hall(DOOR, Keepout("Duct", rect(x - 200, y - 200, 400, 400), "column"))
    found = check_cameras(there, planned["cameras"].needs, planned["cameras"].cameras)
    (said,) = [p for p in found.problems if p.kind == "device-blocked"]
    assert (
        said.message == f"{planned['cameras'].cameras[-1].name}: Duct is in the way where it hangs."
    )
