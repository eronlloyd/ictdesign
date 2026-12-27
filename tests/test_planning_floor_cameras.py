"""Where a device can hang over a hall, and the cameras placed there (#1155)."""

import math
from dataclasses import replace

import pytest

from ictdesign.planning.floor.cameras import CameraNeeds, add_cameras, place_cameras
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.hang import Body, Overhead, check_drops, drop
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    floor_plan,
    rect,
)
from ictdesign.spaces.racks import Rack, rack_type

DOME = Body("camera", 150, 150, 150, 2.0)


def room(*things, racks=(), width_mm=12000, depth_mm=8000):
    floor = Floor("Hall", rect(0, 0, width_mm, depth_mm), list(things), ceiling_mm=4000)
    return Layout(floor, racks=list(racks))


def rows(count=8):
    """Two rows with a cold aisle between them, 1.2 m wide."""
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    return [
        PlacedRack(Rack(cabinet, name=f"{row}{i}"), 3000 + 600 * i, y, way, RackGroup(row, row))
        for row, y, way in (("a", 2400, "south"), ("b", 4670, "north"))
        for i in range(count)
    ]


# --- where a device can hang ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("thing", "why"),
    [
        (Keepout("Duct 1", rect(4000, 3000, 800, 800), "duct", 3000, 3400), "Duct 1"),
        (Keepout("C1", rect(4200, 3200, 400, 400), "column"), "C1"),
        # 18 in all round a sprinkler, though it is not over the device
        (Keepout("SP-1", rect(4800, 3400, 50, 50), "sprinkler", 2900, 3000), "SP-1"),
        (Keepout("Door", rect(4000, 3000, 900, 900), "door", 0, 2100), ""),
        (Keepout("Lift", rect(4000, 3000, 900, 900), "reserved"), ""),
    ],
)
def test_what_is_in_the_way_says_so(thing, why):
    assert Overhead(room(thing)).why_not(DOME, (4400, 3400), 2600) == why


def test_the_rods_need_a_clear_way_up():
    lay = room()
    lay.pathways.append(Pathway("Tray", ((0, 3000), (12000, 3000)), 600, 3300))
    over = Overhead(lay)
    assert over.why_not(DOME, (4000, 3000), 2600) == "Tray"  # it is far above the camera
    assert over.why_not(DOME, (4000, 3000 + 300 + 75 + 99), 2600) == "Tray"
    assert over.place(DOME, (4000, 3000 + 300 + 75 + 100), 2600)


def test_walls_the_ceiling_and_other_devices():
    over = Overhead(room())
    assert over.why_not(DOME, (100, 3000), 2600) == "the wall"
    assert over.why_not(DOME, (3000, 3000), 3900) == "the ceiling"
    over.hang(DOME, over.place(DOME, (3000, 3000), 2600))
    assert over.why_not(DOME, (3200, 3000), 2600) == "camera"
    assert over.place(DOME, (3300, 3000), 2600)


def test_rods_hang_from_the_beam_over_them():
    over = Overhead(room(Keepout("B1", rect(3900, 0, 200, 8000), "beam", 3500, 4000)))
    assert over.place(DOME, (4000, 3000), 2600).rod_mm == 3500 - 2600 - 150
    assert over.place(DOME, (6000, 3000), 2600).rod_mm == 4000 - 2600 - 150
    assert over.why_not(DOME, (4200, 3000), 2600) == "B1"  # beside it, a rod would run into it


def test_a_closed_aisle_holds_it_by_its_roof():
    lay = close_aisles(room(racks=rows()), "cold", height_mm=2400)
    over = Overhead(lay)
    middle = 5000, 4070
    spot = over.place(DOME, middle, 2200)
    assert (spot.on, spot.under, spot.rod_mm) == ("roof", "the roof of Cold aisle 1", 0)
    assert drop("C", DOME, spot) is None
    assert over.why_not(DOME, middle, 2300) == "the roof of Cold aisle 1"
    assert over.place(DOME, middle, 2600).on == "structure"


def test_an_overloaded_support_is_named():
    spot = Overhead(room()).place(DOME, (3000, 3000), 2600)
    heavy = replace(DOME, weight_kg=400)
    found = check_drops([("CAM-07", heavy, spot)])
    assert {p.refs for p in found} == {("CAM-07",)}
    assert "anchor-load" in {p.kind for p in found}
    with pytest.raises(RuleError):
        replace(DOME, width_mm=0)


# --- cameras --------------------------------------------------------------------------------


def test_a_door_gets_a_camera_that_can_identify_a_person():
    door = Keepout("Way in", rect(0, 3000, 100, 1000), "door")
    found = place_cameras(room(door), CameraNeeds(floor=""))
    (c,) = found.cameras
    away = math.dist(c.placement.at, (300, 3500)) / 1000
    slant = math.hypot(away, 2.6 - 1.6)
    # by hand: 2,560 px over a view twice as wide as it is far, for 90 degrees
    assert 2560 / (2 * slant) >= 250
    assert (c.job, c.placement.facing_deg) == ("Way in", 180)
    assert [d.tag for d in found.layout.devices] == ["CAM-01"]


def test_a_door_nothing_can_watch_is_a_problem():
    door = Keepout("Way in", rect(0, 3000, 100, 1000), "door")
    duct = Keepout("Plant", rect(0, 0, 7000, 8000), "duct", 2500, 4000)
    found = place_cameras(room(door, duct), CameraNeeds(floor=""))
    assert [(p.kind, p.refs) for p in found.problems] == [("door-camera", ("Way in",))]


def test_a_camera_does_not_see_through_cabinets():
    """The open aisle needs a camera that looks along it, and every place counted as covered is in
    plain sight of one."""
    lay = room(racks=rows())
    found = place_cameras(lay, CameraNeeds(doors="", covered_pct=99))
    assert found.covered_pct >= 99
    boxes = [r.box_mm for r in lay.racks]
    gaps = set(found.gaps)
    for x, y in ((6000 + 250, 3750), (6000 + 250, 4250)):
        if (x, y) in gaps:
            continue
        assert any(_sight(c.placement.at, (x, y), boxes) for c in found.cameras)


def _sight(a, b, boxes):
    steps = [(a[0] + (b[0] - a[0]) * i / 400, a[1] + (b[1] - a[1]) * i / 400) for i in range(401)]
    return not any(x0 < x < x1 and y0 < y < y1 for x, y in steps for x0, y0, x1, y1 in boxes)


def test_a_closed_aisle_needs_its_own_camera():
    shut = close_aisles(room(racks=rows()), "cold", height_mm=2400)
    found = place_cameras(shut, CameraNeeds(doors=""))
    assert [c for c in found.cameras if c.spot.on == "roof"]
    opened = place_cameras(room(racks=rows()), CameraNeeds(doors=""))
    assert not [c for c in opened.cameras if c.spot.on == "roof"]


def test_too_little_covered_says_how_much():
    found = place_cameras(room(racks=rows()), CameraNeeds(doors="", floor="inspect"))
    assert found.problems[0].kind == "camera-gap"
    assert "95 % is asked for" in found.problems[0].message


def test_cables_go_to_the_nearest_rack_named():
    lay = room(racks=rows())
    found = place_cameras(lay, CameraNeeds(doors="", to=("a*",), cable_m=3))
    assert {c.rack[0] for c in found.cameras} == {"a"}
    assert "camera-cable" in {p.kind for p in found.problems}
    none = place_cameras(lay, CameraNeeds(doors="", to=("MDA*",)))
    assert "no rack is named MDA*" in none.problems[-1].message


def test_the_same_hall_gets_the_same_cameras():
    lay = room(racks=rows())
    assert place_cameras(lay).cameras == place_cameras(lay).cameras


@pytest.mark.parametrize("bad", [{"covered_pct": 0}, {"height_mm": 1500}])
def test_needs_that_make_no_sense(bad):
    with pytest.raises(RuleError):
        CameraNeeds(**bad)


def test_cameras_in_a_halls_file():
    text = example_texts()[0]
    a = text.index("# [cameras]")
    b = text.index("\n\n", a)
    lines = [line.removeprefix("# ") for line in text[a:b].splitlines()]
    hall = replace(loads(text[:a] + "\n".join(lines) + text[b:]), folder=example().folder)
    assert hall.cameras == CameraNeeds(to=("MDA-*",))
    request = hall.request()
    found = search(**request, target_value=8)
    made = finish(hall, found.designs[:1])
    said = results(hall, request["rules"], replace(found, designs=found.designs[:1]), made)
    cameras = said["layouts"][0]["cameras"]
    assert cameras["doors"] == 2
    assert cameras["covered_pct"] >= 95
    assert all(c["rack"].startswith("MDA-") for c in cameras["places"])
    assert any("cameras: 2 at doors" in n for n in said["notes"])
    names = {i.text for i in plan(hall, found.designs[0], made[0]).items if hasattr(i, "text")}
    assert {c["name"] for c in cameras["places"]} <= names


def test_the_drawing_marks_the_gaps():
    lay = room(racks=rows())
    found = place_cameras(lay, CameraNeeds(doors="", covered_pct=50))
    before = len(floor_plan(lay).items)
    d = add_cameras(floor_plan(lay), found, fans=False)
    assert len(d.items) >= before + len(found.gaps) + 2 * len(found.cameras)
