import doctest

import pytest

from ictdesign import data
from ictdesign.av import devices
from ictdesign.av.devices import Device, DeviceError, check, kind, kinds
from ictdesign.av.rooms import Room
from ictdesign.spaces.floor import rect


def test_doctests():
    assert doctest.testmod(devices).failed == 0


def test_every_kind_has_a_source_and_a_mount():
    for row in data.rows("av_devices", "device"):
        assert row["source"] and row["mount"] in {"wall", "floor"}
    assert {k.slug for k in kinds()} == {"scheduler", "control", "backbox", "floor-box"}
    with pytest.raises(DeviceError):
        kind("projector")


def test_wall_devices_need_a_wall_and_floor_boxes_a_position():
    with pytest.raises(DeviceError):
        Device("CP-1", "control")
    with pytest.raises(DeviceError):
        Device("FB-1", "floor-box")


def test_panel_tops_at_the_high_reach_pass_and_a_low_box_warns():
    room = Room("R", rect(0, 0, 6000, 4500))
    at_reach = Device("CP-1", "control", wall=1, offset_mm=1000)
    assert at_reach.top == 1220.0 and check(room, [at_reach]) == []
    low = Device("BB-1", "backbox", wall=1, offset_mm=1000, top_mm=300)
    (p,) = check(room, [low])
    assert p.kind == "reach" and p.severity == "warning"


def test_placement_off_a_wall_or_outside_the_room():
    room = Room("R", rect(0, 0, 6000, 4500))
    found = check(room, [
        Device("CP-1", "control", wall=9, offset_mm=100),
        Device("CP-2", "control", wall=1, offset_mm=5990),
        Device("FB-1", "floor-box", position=(7000, 100)),
    ])  # fmt: skip
    assert [p.kind for p in found] == ["placement"] * 3
