"""Where a device can hang over a hall, and the cameras, access points and lights (#1155)."""

import math
from dataclasses import replace

import pytest

from ictdesign.cabling.devices import device_types
from ictdesign.errors import ICTDesignError
from ictdesign.geometry.plan import bounding_box
from ictdesign.planning.floor.cameras import CameraNeeds, _lit, add_cameras, place_cameras
from ictdesign.planning.floor.device_power import device_power, power_problems
from ictdesign.planning.floor.hall_file import HallCeiling, example, example_texts, loads
from ictdesign.planning.floor.hall_results import (
    device_loads,
    device_plans,
    finish,
    loads_of,
    plan,
    results,
)
from ictdesign.planning.floor.hall_wifi import WirelessNeeds, place_access_points
from ictdesign.planning.floor.hang import Body, Overhead, check_drops, drop, drop_loads
from ictdesign.planning.floor.lights import (
    LightNeeds,
    _Lamp,
    _Shade,
    light_types,
    place_lights,
)
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.structure import HallStructure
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
    assert over.why_not(DOME, (3450, 3000), 2600) == "camera"  # their struts are end to end
    assert over.place(DOME, (3520, 3000), 2600) and over.place(DOME, (3000, 3260), 2600)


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


def test_what_a_support_hangs_from_the_structure():
    over = Overhead(room())
    light = Body("light", 1200, 100, 80, 3.0)
    along = over.place(light, (6000, 4000), 2600)
    one, two = drop_loads([("L", light, along)])
    frame = drop("L", light, along)
    assert [(h.at[0] - 6000, h.at[1]) for h in (one, two)] == [
        (h.x_mm, 4000) for h in frame.hangers
    ]
    strut = 2 * one.kg - 3.0  # half of the light on each rod, and half of the strut
    assert one.kg == two.kg and 0 < strut < 10
    turned = Body("light", 100, 1200, 80, 3.0)
    spots = drop_loads([("L", turned, over.place(turned, (6000, 4000), 2600))])
    assert {h.at[0] for h in spots} == {6000}
    assert spots[0].at[1] < 4000 < spots[1].at[1]


def test_a_pole_hangs_its_camera_and_itself():
    pole = replace(DOME, hold="pole")
    spot = Overhead(room()).place(pole, (6000, 4000), 2600)  # 1.25 m long
    (one,) = drop_loads([("CAM-01", pole, spot)])
    assert one.at == (6000, 4000)
    assert one.kg == pytest.approx(2.0 + 9 * 0.4536, abs=0.06)  # the maker's 9 lb


def test_nothing_hangs_from_the_structure_in_a_closed_aisle():
    lay = close_aisles(room(racks=rows()), "cold", height_mm=2400)
    spot = Overhead(lay).place(DOME, (5000, 4070), 2200)
    assert drop_loads([("C", DOME, spot)]) == []


def test_the_devices_weigh_on_the_structure():
    bare = replace(example(), structure=HallStructure("slab-on-grade", hanging_kn_m2=1.0))
    full = replace(bare, cameras=CameraNeeds(), lights=LightNeeds())
    design = search(**bare.request(), target_value=8).designs[:1]
    without, devices = (finish(h, design, joins=False)[0] for h in (bare, full))
    hangs = device_loads(devices)
    assert not device_loads(without)
    up = [e for e in devices.lights.lights if e.spot.on == "structure"]
    poles = [c for c in devices.cameras.cameras if c.spot.on == "structure"]
    assert len(hangs) == 2 * len(up) + len(poles)
    a, b = loads_of(bare, without).hanging, loads_of(full, devices).hanging
    assert b.weight_kg - a.weight_kg == pytest.approx(sum(h.kg for h in hangs), abs=0.2)
    assert b.most_kn_m2 >= a.most_kn_m2


def test_the_devices_weigh_on_a_ceiling_grid():
    hall = replace(example(), ceiling=HallCeiling())
    lay = room()
    lay.pathways.append(Pathway("T1", ((1000, 2000), (5000, 2000)), elevation_mm=2600,
                                product="generic:ladder-12x4"))  # fmt: skip
    light = Body("light", 1200, 100, 80, 60.0)
    spots = [(f"L{x}", light, Overhead(lay).place(light, (x, 4000), 2600)) for x in (3000, 6000)]
    alone = {c.rating: c.used_pct for c in hall.ceilings(lay)}
    both = {c.rating: c.used_pct for c in hall.ceilings(lay, drop_loads(spots))}
    assert set(both) <= set(alone)
    assert all(both[r] >= alone[r] for r in both)
    assert any(both[r] > alone[r] for r in both)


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
    assert hall.cameras == CameraNeeds(to=("MDA-*",), color_lux=0.5, mono_lux=0.05)
    request = hall.request()
    found = search(**request, target_value=8)
    made = finish(hall, found.designs[:1])
    said = results(hall, request["rules"], replace(found, designs=found.designs[:1]), made)
    cameras = said["layouts"][0]["cameras"]
    assert cameras["doors"] == 2
    assert cameras["covered_pct"] >= 95
    assert all(c["rack"].startswith("MDA-") for c in cameras["places"])
    assert any("cameras: 2 at doors" in n for n in said["notes"])
    assert any("no lights are planned" in n for n in said["notes"])  # the file has no [lights]
    assert not any("face_lux" in c for c in cameras["places"])
    powered = said["device_power"]
    assert sum(len(r["devices"]) for r in powered) == len(cameras["places"])
    assert any(n.startswith(f"{len(cameras['places'])} devices powered") for n in said["notes"])
    names = {i.text for i in plan(hall, found.designs[0], made[0]).items if hasattr(i, "text")}
    assert {c["name"] for c in cameras["places"]} <= names


# --- the light the cameras have ---------------------------------------------------------------


def lit(layout, **given):
    """A hall with its lights, and what the cameras make of them."""
    lights = place_lights(layout, LightNeeds(**given))
    return lambda **needs: place_cameras(lights.layout, CameraNeeds(**needs), lights)


def test_the_light_on_a_face_by_hand():
    needs = LightNeeds(lux=1, least_pct=0, light_lm=6000, length_mm=10, apart_mm=20000)
    found = place_lights(room(width_mm=9000, depth_mm=9000), needs)
    assert [e.spot.at for e in found.lights] == [(4500, 4500)]
    # 3 m west of the light and 1 m under it: the cosine down from the light, and the one to the
    # upright face, over the distance squared.
    level = 6000 * 0.8 / math.pi * 1.0 * 3.0 / (1.0**2 + 3.0**2) ** 2
    east, north, west = found.on_faces([((1500, 4500), 1600, look) for look in (0, 90, 180)])
    assert east == pytest.approx(level, abs=0.05)
    assert north == pytest.approx(0, abs=0.05)
    assert west == 0  # it looks away
    up = found.on_faces([((1500, 4500), 1600, None)])[0]
    assert up == pytest.approx(level / 3, abs=0.05)  # 1 m of height for the 3 m to the side
    turned = found.on_faces([((1500, 4500), 1600, 60)])[0]
    assert turned == pytest.approx(level * math.cos(math.radians(60)), abs=0.05)


def test_cabinets_shade_a_face():
    lay = room(racks=rows())
    lights = place_lights(lay)
    open_ = replace(lights, layout=replace(lights.layout, racks=[]))
    face = [((5000, 4070), 1600, 0)]  # in the aisle, looking along it
    assert 0 < lights.on_faces(face)[0] < open_.on_faces(face)[0]


def test_each_camera_says_how_little_light_its_faces_get():
    door = Keepout("Way in", rect(0, 3000, 100, 1000), "door")
    look = lit(room(door, racks=rows()))
    found = look(color_lux=0.5)
    assert not [p for p in found.problems if p.kind.startswith("camera-dark")]
    at_door = found.cameras[0]
    lights = place_lights(room(door, racks=rows()))
    # a person stands 300 mm inside the door and looks at the camera
    assert at_door.lux == lights.on_faces([((300, 3500), 1600, 0)])[0]
    assert all(c.lux > 0 for c in found.cameras)
    assert all(c.lux is None for c in look().cameras)  # not asked


def test_under_a_camera_the_light_on_top_of_a_person_counts():
    lights = place_lights(room(racks=rows()))
    cam = place_cameras(lights.layout, CameraNeeds(doors="")).cameras[0]  # 1 m over a face
    x, y = cam.spot.at
    way = 0 if x > 6000 else 180  # the person has the room's middle behind them
    for away, look in ((900, None), (1100, way)):
        at = (x - away if way == 0 else x + away, y)
        level = _lit([cam], [[at]], lights)[0].lux
        assert level == lights.on_faces([(at, 1600, look)])[0]


def test_a_camera_that_needs_more_light_is_named():
    look = lit(room(racks=rows()))
    lux = {c.name: c.lux for c in look(doors="", color_lux=0.5).cameras}
    middle = sorted(lux.values())[len(lux) // 2]
    needs = {"doors": "", "color_lux": middle / 2, "light_factor": 2.0}
    dark = [p for p in look(**needs).problems if p.kind == "camera-dark"]
    assert {n for p in dark for n in p.refs} == {n for n, e in lux.items() if e < middle}
    # its black and white picture will do
    assert not look(**needs, mono_lux=min(lux.values()) / 2).problems


def test_with_the_lights_off_a_camera_needs_its_own_infrared():
    look = lit(room(racks=rows()))
    found = look(doors="", color_lux=0.5, lights_off=True)
    (dark,) = found.problems  # one for them all
    assert dark.kind == "camera-dark"
    assert dark.refs == tuple(c.name for c in found.cameras)
    assert dark.message.startswith("With the lights off, CAM-01 and ")
    near = look(doors="", color_lux=0.5, lights_off=True, ir_range_m=5)
    assert {p.kind for p in near.problems} == {"camera-ir-range"}
    assert not look(doors="", color_lux=0.5, lights_off=True, ir_range_m=40).problems


def test_no_lights_leave_the_light_unknown():
    (said,) = place_cameras(room(racks=rows()), CameraNeeds(doors="", color_lux=0.5)).problems
    assert (said.kind, said.severity) == ("camera-light", "warning")


@pytest.mark.parametrize(
    "bad",
    [
        {"color_lux": -1},
        {"mono_lux": 0.1},
        {"lights_off": True},
        {"color_lux": 0.1, "mono_lux": 0.5},
        {"color_lux": 0.5, "light_factor": 0},
    ],
)
def test_camera_light_figures_that_make_no_sense(bad):
    with pytest.raises(RuleError):
        CameraNeeds(**bad)


# --- power over the cables --------------------------------------------------------------------


def test_the_power_of_each_rack_by_hand():
    lay = room(racks=rows())
    seen = place_cameras(lay, CameraNeeds(doors="", to=("a0",)))
    (rack,) = device_power(seen)
    assert (rack.rack, rack.pse, len(rack.ports)) == ("a0", "Type 3", len(seen.cameras))
    assert rack.reserved_w == 14 * len(seen.cameras)  # class 3
    assert 10 * len(seen.cameras) < rack.sent_w < rack.reserved_w  # 10 W each, and the losses
    assert [p.port.length_m for p in rack.ports] == [c.cable_m for c in seen.cameras]
    assert not power_problems((rack,))


def test_cameras_and_access_points_share_a_rack():
    lay = room(racks=rows())
    seen = place_cameras(lay, CameraNeeds(doors="", to=("a0",)))
    air = place_access_points(seen.layout, WirelessNeeds(to=("a0",)))
    (both,) = device_power(seen, air)
    assert len(both.ports) == len(seen.cameras) + len(air.points)
    older = replace(air, needs=replace(air.needs, pse="Type 4"))
    assert [r.pse for r in device_power(seen, older)] == ["Type 3", "Type 4"]


def test_a_port_too_weak_for_its_camera_is_one_problem():
    needs = CameraNeeds(doors="", to=("a0",), type="camera-ptz", pse="Type 2")
    seen = place_cameras(room(racks=rows()), needs)
    assert {d.type for d in seen.layout.devices} == {"camera-ptz"}
    (weak,) = power_problems(device_power(seen))
    assert weak.refs == tuple(c.name for c in seen.cameras)
    assert "classes up to 4, not 6" in weak.message


def test_a_cable_too_long_for_its_power_says_so():
    seen = place_cameras(room(racks=rows()), CameraNeeds(doors="", to=("a0",)))
    far = replace(seen, cameras=(replace(seen.cameras[0], cable_m=300.0),))
    (long,) = power_problems(device_power(far))
    assert "designed for 12.5 ohm" in long.message


def test_devices_with_no_rack_take_no_power():
    assert device_power() == ()
    assert device_power(place_cameras(room(racks=rows()), CameraNeeds(doors=""))) == ()


def test_a_camera_is_a_camera():
    with pytest.raises(RuleError, match="is not a camera"):
        CameraNeeds(type=next(t.slug for t in device_types() if t.kind != "camera"))
    with pytest.raises(ICTDesignError):
        CameraNeeds(pse="Type 9")


def test_the_drawing_marks_the_gaps():
    lay = room(racks=rows())
    found = place_cameras(lay, CameraNeeds(doors="", covered_pct=50))
    before = len(floor_plan(lay).items)
    d = add_cameras(floor_plan(lay), found)
    assert len(d.items) >= before + len(found.gaps) + 2 * len(found.cameras)


# --- access points ----------------------------------------------------------------------------


def test_a_row_of_cabinets_dims_the_signal():
    lay = room(racks=rows())
    through, open_ = (
        place_access_points(lay, WirelessNeeds(row_loss_db=loss)) for loss in (25.0, 0.0)
    )
    weakest = [min(c.dbm for c in p.cells) for p in (through, open_)]
    assert weakest[0] < weakest[1]
    assert open_.covered_pct == 100


def test_more_signal_takes_more_access_points():
    lay = room(racks=rows(), width_mm=40000, depth_mm=30000)
    counts = [len(place_access_points(lay, WirelessNeeds(signal_dbm=s)).points)
              for s in (-67.0, -50.0)]  # fmt: skip
    assert counts[0] < counts[1]


def test_a_signal_no_place_can_give_is_a_problem():
    found = place_access_points(room(racks=rows()), WirelessNeeds(signal_dbm=-10))
    assert [p.kind for p in found.problems] == ["wifi-gap"]


def test_access_points_keep_clear_of_cameras():
    lay = place_cameras(room(racks=rows()), CameraNeeds(doors="")).layout
    found = place_access_points(lay)
    for p in found.points:
        for d in lay.devices:
            x, y = p.spot.at
            assert abs(x - d.x_mm) >= 250 or abs(y - d.y_mm) >= 250


@pytest.mark.parametrize("bad", [{"covered_pct": 0}, {"row_loss_db": -1}, {"band": "60 GHz"}])
def test_wireless_needs_that_make_no_sense(bad):
    with pytest.raises(ICTDesignError):
        WirelessNeeds(**bad)


# --- lights -----------------------------------------------------------------------------------


def test_the_level_under_one_small_light_by_hand():
    # Straight under a diffuser: lumens x kept / pi candela, over the distance squared.
    needs = LightNeeds(lux=1, least_pct=0, light_lm=6000, length_mm=10, apart_mm=20000)
    found = place_lights(room(width_mm=9000, depth_mm=9000), needs)
    assert len(found.lights) == 1
    under = next(e for x, y, e in found.levels if (x, y) == (4500, 4500))
    assert under == pytest.approx(6000 * 0.8 / math.pi / 1.6**2, rel=1e-3)
    # 3 m to one side, the cosine counts twice and the distance is longer.
    aside = next(e for x, y, e in found.levels if (x, y) == (7500, 4500))
    assert aside == pytest.approx(6000 * 0.8 / math.pi * 1.6**2 / (1.6**2 + 3**2) ** 2, abs=0.05)


def test_a_light_is_a_row_with_your_figures_in_place():
    rows = {k.slug: k for k in light_types()}
    needs = LightNeeds(type="slot-4ft-3400", draw_w=30, weight_kg=0)
    assert needs.light == replace(rows["slot-4ft-3400"], draw_w=30, weight_kg=0)
    assert replace(needs, type="strip-4ft-4300").light.light_lm == rows["strip-4ft-4300"].light_lm
    body = LightNeeds(type="slot-4ft-3400").body(along_x=False)
    assert (body.width_mm, body.depth_mm, body.weight_kg) == (101.6, 1212.85, 2.66)
    assert all(k.source and k.light_lm / k.draw_w > 50 for k in rows.values())


def test_lights_that_step_aside_clear_each_other():
    # Two columns in a corridor push lights of its line toward their neighbors.
    column = [
        Keepout(f"C{n}", rect(x, 900, 600, 600), "column") for n, x in enumerate((3000, 4600))
    ]
    found = place_lights(room(*column, racks=rows()), LightNeeds(lux=700, face_lux=0))
    over = Overhead(room(*column, racks=rows()))
    for e in found.lights:
        body = found.needs.body(e.along_x)
        assert not over.why_not(body, e.spot.at, e.spot.z_mm)
        over.hang(body, e.spot)


def test_every_aisle_gets_its_level():
    found = place_lights(room(racks=rows(), width_mm=11000))
    assert not found.problems
    aisle = next(e for e in found.lanes if e.name == "aisle a to b")
    assert aisle.lux >= 500
    assert aisle.face_lux >= 200
    assert min(e for *_, e in found.levels) >= 200


def test_cabinets_cast_shadows():
    needs = LightNeeds(lux=1, face_lux=0, least_pct=0)
    lay = room(racks=rows())
    low = place_lights(lay, needs)
    bare = _Lamp(needs, low.lights[0].spot, True, _Shade(Overhead(room()), needs))
    shaded = _Lamp(needs, low.lights[0].spot, True, _Shade(Overhead(lay), needs))
    across = [(x + 0.5, y + 0.5) for x in range(3500, 7000, 700) for y in (1000, 4000, 7000)]
    assert sum(shaded.lux(*q, 1000) for q in across) < sum(bare.lux(*q, 1000) for q in across)


def test_too_dim_a_light_says_so():
    found = place_lights(room(racks=rows()), LightNeeds(light_lm=100))
    assert {p.kind for p in found.problems} == {"dim", "dark-floor"}


def test_lights_hang_under_the_roof_of_a_closed_aisle():
    lay = close_aisles(room(racks=rows()), "cold", roof=True)
    found = place_lights(lay)
    inside = [e for e in found.lights if e.spot.on == "roof"]
    assert inside
    assert all(e.spot.under for e in inside)


@pytest.mark.parametrize(
    "bad",
    [
        {"lux": 0},
        {"kept_pct": 0},
        {"height_mm": 900},
        {"least_pct": 101},
        {"type": "candle"},
        {"light_lm": 0},
        {"length_mm": 0},
        {"weight_kg": -1},
    ],  # fmt: skip
)
def test_light_needs_that_make_no_sense(bad):
    with pytest.raises(RuleError):
        LightNeeds(**bad)


def test_all_three_in_a_halls_file():
    cameras = CameraNeeds(color_lux=0.5)
    hall = replace(example(), cameras=cameras, wireless=WirelessNeeds(), lights=LightNeeds())
    request = hall.request()
    found = search(**request, target_value=8)
    found = replace(found, designs=found.designs[:2])
    made = finish(hall, found.designs)
    said = results(hall, request["rules"], found, made)
    best = said["layouts"][0]
    assert best["wireless"]["covered_pct"] >= 95
    assert best["lights"]["count"] == len(made[0].lights.lights)
    assert best["lights"]["draw_w"] == pytest.approx(44.4 * best["lights"]["count"])
    assert best["lights"]["type"] == "strip-4ft-5900"
    assert all(c["face_lux"] > 0 for c in best["cameras"]["places"])
    assert "lights" not in said["layouts"][1]  # only the best is worked out
    assert set(device_plans(made[0])) == {"cameras", "wireless", "lights"}
    # Nothing hangs in a light's place.
    lights = [bounding_box(k.outline) for k in made[0].layout.floor.keepouts
              if k.kind == "lighting"]  # fmt: skip
    for d in made[0].layout.devices:
        assert not any(a < d.x_mm < c and b < d.y_mm < e for a, b, c, e in lights)
