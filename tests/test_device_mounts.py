"""What holds A/V and security devices (#519 phase 6)."""

import pytest

from ictdesign.av.devices import Device, kinds
from ictdesign.av.display import Display, Image
from ictdesign.av.rooms import Room
from ictdesign.parts.assembly import Placement, bom, bom_drawing, bom_table
from ictdesign.security.coverage import Placement as PlacedCamera
from ictdesign.security.video import Camera, Mount
from ictdesign.spaces.floor import rect
from ictdesign.supports.device_mounts import (
    MountError,
    camera_mounts,
    check_display,
    display_interface,
    mount,
    mounted,
    mounts,
    room_mounts,
    usual,
)


def _count(made):
    return {row[2].removeprefix("generic:"): row[0] for row in bom(made)}


def _camera(name):
    camera = Camera(name, h_px=1920, v_px=1080, hfov_deg=90, vfov_deg=50)
    return PlacedCamera(camera, Mount(height_m=3.0, tilt_deg=15), (100, 200), facing_deg=90)


def test_every_av_device_has_a_usual_mount_and_only_one():
    assert all(usual(k.slug).on == k.mount for k in kinds())
    every = [k for m in mounts() for k in m.usual_for]
    assert len(set(every)) == len(every)
    with pytest.raises(MountError, match="No mount is usual for “printer”"):
        usual("printer")
    with pytest.raises(MountError, match="Unknown mount “glue”"):
        mount("glue")


def test_a_room_puts_each_device_where_it_is():
    room = Room("Conf 101", rect(0, 0, 6000, 4500))
    devices = [
        Device("CP-1", "control", wall=1, offset_mm=500),
        Device("FB-1", "floor-box", position=(3000, 2250)),
    ]
    shown = [
        Display("D-1", Image.from_diagonal(diagonal_in=75), wall=1),
        Display("P-1", Image(3000, 1700), kind="projection"),
    ]
    made = room_mounts(room, devices, shown, {"LS-1": (1500, 1500)}, how={"D-1": "display-tilt"})
    assert [o.key for o in made] == [
        "av-device:CP-1",
        "av-device:FB-1",
        "display:D-1",
        "speaker:LS-1",
    ]
    assert made[0].at == Placement(500, 0, devices[0].bottom)
    assert made[2].at == Placement(3000, 0, shown[0].bottom_mm)
    n = _count(made)
    assert n["display-bracket-tilt"] == 1 and "display-bracket-fixed" not in n
    assert n["device-screw"] == 8 and n["safety-cable"] == 1
    with pytest.raises(MountError, match="Nothing here is called D-9"):
        room_mounts(room, devices, how={"D-9": "display-arm"})


def test_cameras_take_a_wall_arm_unless_told():
    made = camera_mounts([_camera("C1"), _camera("C2")], {"C2": "camera-pole"})
    assert made[0].at == Placement(100, 200, 3000, 90)
    n = _count(made)
    assert n["camera"] == n["camera-bracket-wall"] == 2
    assert n["wall-anchor"] == 4 and n["strap-stainless"] == 2


def test_displays_have_the_holes_of_their_size():
    assert [display_interface(diagonal_in=d).slug for d in (22, 27, 55)] == [
        "mis-d",
        "mis-e",
        "mis-f",
    ]
    assert check_display("D", diagonal_in=55, weight_kg=25) == []
    (p,) = check_display("D", diagonal_in=22, weight_kg=15)
    assert "15 kg" in p.message and "14 kg" in p.message
    with pytest.raises(MountError, match="110 in"):
        display_interface(diagonal_in=110)


def test_one_schedule_for_any_occurrences():
    made = [mounted("reader:1", "reader"), *camera_mounts([_camera("C1")])]
    rows = bom_table(made, title="Security", notes=["Confirm."]).csv().splitlines()
    assert rows[1].startswith("Main parts,1,each,generic:reader")
    assert sum("Hardware" in r for r in rows) == 2
    assert "Security" in bom_drawing(made, title="Security")._repr_svg_()
