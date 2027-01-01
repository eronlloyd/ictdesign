"""What secures a hall's doors, and what is wrong with it (K1 to K8, K11 and K12 of the test catalog
of #994)."""

import doctest
import re
from dataclasses import replace

import pytest

from ictdesign.data import rows
from ictdesign.planning.floor import door_security as module
from ictdesign.planning.floor import door_sheet, hall_parts
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.door_security import (
    AccessController,
    DoorSecurity,
    HallDoor,
    secure,
)
from ictdesign.planning.floor.doors import DoorUse, with_uses
from ictdesign.planning.floor.hall_file import example_texts, load
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.security.doors import Hardware, HardwareSet, lock_functions
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect

from .test_planning_floor_phases import SMALL

USES = (DoorUse("D1", ("check-in",)), DoorUse("D2", ("emergency",)))
PANEL = AccessController(4, 8, 4, 4.0, 4, 7.0, outside_m=30)


def room(*doors, size=(20_000, 10_000)):
    """A room with doors in its west wall: a name, a width and a height each."""
    out, y = [], 500
    for name, wide, high in doors or (("D1", 1000, None), ("D2", 1000, None)):
        out.append(Keepout(name, rect(0, y, 100, wide), "door", z_max_mm=high))
        y += wide + 500
    return Layout(Floor("Hall", rect(0, 0, *size), out))


def secured(want=None, *, uses=USES, at=None, **kw):
    return secure(with_uses(at or room(), uses), want or DoorSecurity(camera="", **kw), uses=uses)


def kinds(found):
    return {p.kind for p in found.problems}


def test_the_docs_examples():
    assert doctest.testmod(module).failed == 0
    assert doctest.testmod(door_sheet).failed == 0


# --- K1 and K2: what the file asks for ---------------------------------------------------------


def test_k2_every_door_gets_a_set_from_its_use():
    way_in, out = secured().doors
    assert way_in.hardware.name == "CI" and out.hardware.name == "EX"
    there = {h.category for h in way_in.hardware.items}
    assert "electrified-lock" in there and way_in.door.readers
    there = {h.category: h for h in out.hardware.items}
    assert there["exit-device"].function == "exit-only" and "exit-alarm" in there
    assert lock_functions()["exit-only"].outside == "locked"
    assert not out.door.readers
    for d in (way_in, out):
        assert {"hardware", "swing", "hinge", "height"} <= set(d.assumed)
    assert not secured().problems


def test_k2_a_door_with_no_use_is_named():
    with pytest.raises(RuleError, match=r"say in \[doors\] what D1 and D2 are for"):
        secure(room(), DoorSecurity())


# --- K3: a door of its own ---------------------------------------------------------------------


def test_k3_a_named_door_takes_its_own_and_the_others_keep_theirs():
    usual = secured()
    mine = HardwareSet("MINE", (Hardware("hinge", quantity=3), Hardware("exit-device",
                                         function="exit-only")))  # fmt: skip
    got = secured(door=(HallDoor("D2", set="MINE"),), set=(mine,))
    assert got.doors[1].hardware == mine and "hardware" not in got.doors[1].assumed
    assert got.doors[0] == usual.doors[0]
    got = secured(door=(HallDoor("D1", lock="electromagnetic-lock", reader="wiegand"),))
    assert got.doors[0].lock == "electromagnetic-lock"
    assert got.doors[0].door.readers[0].protocol == "wiegand"
    assert got.doors[1] == usual.doors[1]


def test_k3_a_doors_own_name_goes_before_a_star():
    got = secured(door=(HallDoor("*", lock="key"), HallDoor("D1", lock="electric-strike")))
    assert [d.lock for d in got.doors] == ["electric-strike", "key"]


@pytest.mark.parametrize(
    ("door", "says"),
    [
        (HallDoor("D9"), "no door is called D9; there are: D1, D2"),
        (HallDoor("D1", set="X"), "door D1: no set is called X; the file has none"),
        (HallDoor("D1", lock="padlock"), "door D1: no lock is called padlock; there are: .*latch"),
    ],
)
def test_k3_what_there_is_none_of_is_named(door, says):
    with pytest.raises(RuleError, match=says):
        secured(door=(door,))


# --- K4: always a way out ----------------------------------------------------------------------


@pytest.mark.parametrize("lock", [r["slug"] for r in rows("hall_door_security", "lock")])
def test_k4_each_of_our_locks_lets_people_out(lock):
    found = secured(door=(HallDoor("*", lock=lock),))
    assert not [p for p in found.problems if p.severity == "error"], found.problems


def test_k4_a_lock_that_keeps_people_in_is_a_problem_with_its_clause():
    maglock = HardwareSet("MAG", (Hardware("hinge", quantity=3), Hardware("electromagnetic-lock",
                                           fail="safe"), Hardware("closer")))  # fmt: skip
    found = secured(door=(HallDoor("D2", set="MAG"),), set=(maglock,))
    said = [p for p in found.problems if "D2" in p.refs and "IBC" in p.message]
    assert said and all("D1" not in p.refs for p in found.problems)
    assert any("1010.2" in p.message for p in said)


# --- K5: how many people -----------------------------------------------------------------------


def test_k5_people_from_the_floor_area_when_not_given():
    found = secured()
    assert (found.people, found.people_assumed) == (8, True)  # 200 m² / 27.9 = 7.2
    assert any("8 people" in n for n in door_sheet.notes(found))
    found = secured(people=60)
    assert (found.people, found.people_assumed) == (60, False)


def test_k5_the_number_decides_the_swing():
    uses = (USES[0], DoorUse("D2", ("emergency",), swing="in"))
    assert "door-swing" not in kinds(secured(uses=uses, people=49))
    found = secured(uses=uses, people=50)
    (p,) = [p for p in found.problems if p.kind == "door-swing"]
    assert p.refs == ("D2",) and "50 people" in p.message and "1010.1.2.1" in p.message


def test_k5_the_number_decides_panic_hardware():
    want = {"door": (HallDoor("D2", lock="latch"),), "occupancy": "A"}
    few, many = secured(people=49, **want), secured(people=50, **want)
    more = {p.message for p in many.problems} - {p.message for p in few.problems}
    assert any("D2" in m and "1010.2.9" in m for m in more), many.problems


# --- K6: what fits -----------------------------------------------------------------------------


def test_k6_a_door_too_narrow_or_too_low_is_named():
    at = room(("D1", 700, 2134), ("D2", 1000, 1900))
    found = secured(at=at)
    narrow = [p for p in found.problems if p.kind == "clear-width"]
    low = [p for p in found.problems if p.kind == "door-height"]
    assert {p.refs[0] for p in narrow} == {"D1"}
    (p,) = low
    assert p.refs == ("D2",) and "1900 mm" in p.message and "2032 mm" in p.message


def test_k6_a_door_that_slides_takes_no_hinges():
    uses = (USES[0], DoorUse("D2", ("emergency",), swing="sliding"))
    found = secured(uses=uses)
    (p,) = [p for p in found.problems if p.kind == "door-kind"]
    assert p.refs == ("D2",) and "hinges" in p.message and "exit device" in p.message


def test_k6_a_wide_door_is_a_pair():
    found = secured(at=room(("D1", 1219, None), ("D2", 1800, None)))
    assert [d.opening.leaves for d in found.doors] == [1, 2]
    count = {h.category: h.quantity for h in found.doors[1].hardware.items}
    assert count["hinge"] == 6 and count["exit-device"] == 2  # three for each 7 ft leaf


# --- K8: the controller ------------------------------------------------------------------------


def test_k8_a_controller_that_holds_it_all():
    found = secured(controller=PANEL)
    assert not found.problems
    assert (found.points.readers, found.points.inputs, found.points.outputs) == (1, 3, 1)
    assert {d.cable_m for d in found.doors} == {30}
    assert all("outside the hall" in c.source_end for c in found.cables())


@pytest.mark.parametrize(
    ("less", "says"),
    [
        ({"inputs": 2}, r"2 inputs.* 3"),
        ({"readers": 0}, r"0 reader ports.* 1"),
        ({"supply_a": 0.2}, r"0\.\d+ A.*0\.2 A"),
        ({"battery_ah": 0.05}, r"Ah.*0\.05 Ah|0\.05 Ah.*Ah"),
        ({"outside_m": 2000.0}, r"2,?000 m"),
    ],
)
def test_k8_each_limit_it_misses_is_named_with_its_figure(less, says):
    found = secured(controller=replace(PANEL, **less))
    assert any(re.search(says, p.message) for p in found.problems), found.problems


def test_k8_a_controller_has_one_place():
    with pytest.raises(RuleError, match="outside_m"):
        AccessController(1, 1, 1, 1.0, 1, 1.0)
    with pytest.raises(RuleError, match="no cabinet is called MDA-9"):
        secured(controller=replace(PANEL, outside_m=None, rack=("MDA-9",)))


# --- the whole hall: K1, K7, K11, K12 ----------------------------------------------------------

ASKED = """
[[doors.door]]
name = "Dock"
use = ["check-in", "equipment"]
[[doors.door]]
name = "Exit"
use = ["emergency"]
[security]
[security.controller]
rack = ["MDA*"]
readers = 4
inputs = 8
outputs = 4
supply_a = 4
supply_outputs = 4
battery_ah = 7
[cameras]
"""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """Reads a hall's file and finishes its best layout; the search is the same for all."""
    folder = tmp_path_factory.mktemp("hall")
    (folder / "rules.toml").write_text(example_texts()[1])
    found = []

    def of(text):
        (folder / "hall.toml").write_text(SMALL + text)
        hall = load(folder / "hall.toml")
        if not found:
            found.append(search(**hall.request()))
        return hall, found[0], finish(hall, found[0].designs[:1])[0]

    return of


@pytest.fixture(scope="module")
def best(made):
    return made(ASKED)


def test_k1_a_file_that_asks_for_nothing_gets_nothing(made):
    hall, found, plain = made(ASKED.partition("[security]")[0])
    assert plain.secured is None
    said = results(hall, hall.ruleset(), found, [plain])
    assert "security" not in said and "check_in" not in said
    assert not [n for n in said["notes"] if "reader" in n]
    assert "security/access" not in plan(hall, plain.design, plain).layers


def test_k7_the_check_in_camera(made, best):
    assert not [p for p in best[2].secured.problems if p.kind == "door-camera"]
    _, _, blind = made(ASKED.replace("[cameras]", ""))
    (p,) = [p for p in blind.secured.problems if p.kind == "door-camera"]
    assert p.refs == ("Dock",) and "[cameras]" in p.message
    _, _, less = made(ASKED + 'doors = "detect"\n')
    said = [p for p in less.secured.problems if p.kind == "door-camera"]
    assert not said or "pixels per meter" in said[0].message


def test_k7_a_camera_too_far_away_is_named(best):
    hall, _, m = best
    hard = replace(hall.security, camera="identify")
    cameras = replace(m.cameras, cameras=tuple(
        replace(c, placement=replace(c.placement, at=(21_000.0, 16_000.0)))
        for c in m.cameras.cameras if c.job == "Dock"))  # fmt: skip
    found = secure(m.layout, hard, uses=hall.doors.door, cameras=cameras)
    (p,) = [p for p in found.problems if p.kind == "door-camera"]
    assert "Dock" in p.refs and p.refs[0].startswith("CAM") and "250" in p.message


def test_k8_the_controller_is_in_the_one_cabinet_with_the_least_cable(best):
    found = best[2].secured
    racks = {d.rack for d in found.doors}
    assert len(racks) == 1 and racks.pop().startswith("MDA-A")


def test_k11_the_plan_the_sheet_and_the_results(best):
    hall, found, m = best
    d = plan(hall, m.design, m)
    letters = [x.text for x in d.items if getattr(x, "layer", "") == "security/access"
               and getattr(x, "text", None)]  # fmt: skip
    assert sorted(x for x in letters if len(x) == 1) == sorted("LRCX" + "CA")
    assert any("R card reader" in x for x in letters)
    x0, y0, w, h = d.view
    marks = [m_ for s in m.secured.doors for m_ in door_sheet.marks(s)]
    assert all(x0 < k.at[0] < x0 + w and y0 < k.at[1] < y0 + h for k in marks)
    said = results(hall, hall.ruleset(), found, [m])["security"]
    assert [x["hardware_set"] for x in said["doors"]] == ["CI", "EX"]
    assert said["doors"][0]["cable_m"] == m.secured.doors[0].cable_m
    assert door_sheet.door_sheet(m.secured, hall.name).title == "Small hall: doors"


def test_k11_parts_and_building_model(best):
    _, _, m = best
    parts = {name: n for n, _, _, name, _ in hall_parts.materials(m)}
    assert parts["Card reader, OSDP"] == 1 and parts["Access controller"] == 1
    assert sum("Power supply" in k for k in parts) == 1  # the controller's
    wires = sum(c.length_m for c in m.secured.cables())
    assert sum(n for k, n in parts.items() if k.startswith("Door cable")) == pytest.approx(wires)
    every = hall_parts.model(m).elements
    assert [e.ifc_class for e in every if e.key == "keepout:Dock"] == ["IfcDoor"]  # there once
    built = {e.name: e for e in every if e.key.startswith(("security:", "keepout:"))}
    assert built["Dock"].ifc_class == "IfcDoor"
    assert built["Dock reader"].object_type == "CARDREADER"
    assert built["Exit exit alarm"].object_type == "EXITALARM"
    assert built["Access controller"].ifc_class == "IfcController"
    x, y, z = built["Dock reader"].origin
    assert x < 0 and y > -2600 - 800 and z == 1070  # outside the west wall


def test_k11_a_door_of_the_architects_stays_in_their_model(best):
    _, _, m = best
    floor = m.layout.floor
    theirs = [replace(k, source_id="ifc:0abc") if k.name == "Dock" else k
              for k in floor.keepouts]  # fmt: skip
    m = replace(m, layout=replace(m.layout, floor=replace(floor, keepouts=theirs)))
    built = {e.name: e for e in hall_parts._door_elements(m, "IFC4X3_ADD2")}
    assert "Dock" not in built and "Exit" in built
    lock = built["Dock electrified lock"]
    assert lock.parent == "" and "0abc" in str(lock.psets)


def test_what_is_assumed_is_listed_with_who_confirms_it(best):
    hall, _, m = best
    listed = assumptions(hall, m)
    assert listed["security.door.Dock.set"].value == "CI"
    assert listed["security.door.Dock.set"].ask == "security designer"
    assert listed["doors.door.Exit.swing"].value == "out"
    assert listed["security.area_per_person_m2"].said == "27.9 m²"


def test_k12_a_mirrored_hall_keeps_each_set_and_mirrors_each_hand(best):
    hall, _, m = best
    flipped = [k if k.kind != "door" else replace(k, outline=tuple(
        (22_000 - x, y) for x, y in k.outline)) for k in m.layout.floor.keepouts]  # fmt: skip
    other = replace(m.layout, floor=replace(m.layout.floor, keepouts=flipped))
    want = hall.security.mirrored()
    found = secure(other, want, uses=hall.doors.door)
    before = {d.name: d for d in m.secured.doors}
    assert {d.name for d in found.doors} == set(before)
    for d in found.doors:
        was = before[d.name]
        assert d.hardware == was.hardware
        assert {d.opening.handing, was.opening.handing} == {"LHR", "RHR"}
        assert d.hinge_at[0] + was.hinge_at[0] == pytest.approx(22_000)
        assert d.hinge_at[1] == pytest.approx(was.hinge_at[1])


def test_k12_the_first_phase_has_all_the_doors_hardware(made):
    _, _, m = made(ASKED + "\n[buildout]\nit_kw = {NET = 5, SPINE = 5}\n"
                   "[[buildout.phase]]\npods = [1, 2]\n"
                   "[[buildout.phase]]\nrest = true\n")  # fmt: skip
    first, second = m.buildout.materials
    named = [str(line) for line in first]
    assert any("Card reader" in x for x in named) and any("Exit alarm" in x for x in named)
    assert not [x for x in map(str, second) if "reader" in x or "Exit alarm" in x]
