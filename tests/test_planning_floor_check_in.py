"""Which door people check in at, or where a new one goes (K9 and K10 of the tests of #994)."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.planning.floor import check_in as module
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.check_in import HallCheckIn, corridor_ends
from ictdesign.planning.floor.doors import DoorUse, door_ways, pod_walks, with_uses
from ictdesign.planning.floor.equipment import equipment_routes
from ictdesign.planning.floor.hall_file import HallDoors, example_texts, load
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.floor import Keepout, rect

from .test_planning_floor_phases import SMALL

NO_DOORS = SMALL.replace('doors = ["Dock"]\n', "")
BOTH = '[doors.check_in]\namong = ["Dock", "Exit"]\nuse = ["check-in", "equipment"]\n'
NEW = '[doors.check_in]\nuse = ["check-in", "equipment"]\nheight_mm = 2400\n'


@pytest.fixture(scope="module")
def read(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hall")
    (folder / "rules.toml").write_text(example_texts()[1])

    def of(text):
        (folder / "hall.toml").write_text(text)
        return load(folder / "hall.toml")

    return of


@pytest.fixture(scope="module")
def both(read):
    hall = read(NO_DOORS + BOTH)
    return hall, search(**hall.request())


@pytest.fixture(scope="module")
def new(read):
    hall = read(NO_DOORS + NEW)
    return hall, search(**hall.request())


def doors(layout):
    return {k.name: k for k in layout.floor.keepouts if k.kind == "door"}


def chosen(layout):
    (name,) = [n for n, k in doors(layout).items() if "check-in" in k.uses]
    return name


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0


# --- K9: one of several ------------------------------------------------------------------------


def test_k9_the_best_door_by_the_walk_and_the_way_in(both):
    hall, found = both
    for d in found.designs:
        by_hand = {}
        for name in ("Dock", "Exit"):
            other = {"Dock": "Exit", "Exit": "Dock"}[name]
            laid = with_uses(d.layout, (DoorUse(name, ("check-in", "equipment")),
                                        DoorUse(other, ("emergency",))))  # fmt: skip
            (load_,) = hall.equipment.load
            ways = equipment_routes(laid, load_, (name,))
            by_hand[name] = (len(ways.cut_off), round(pod_walks(laid).mean_m, 3))
        tried = {t.door: t for t in hall.check_in_choice().tried(d.layout, hall.ruleset())}
        for name, (cut, mean) in by_hand.items():
            assert (tried[name].cut_off, round(tried[name].mean_m, 3)) == (cut, mean)
        assert chosen(d.layout) == min(by_hand, key=by_hand.get)


def test_k9_the_doors_stay_where_the_building_has_them(both):
    hall, found = both
    room = {k.name: k.outline for k in hall._room().floor.keepouts}
    for d in found.designs:
        assert {n: k.outline for n, k in doors(d.layout).items()} == room
        assert sorted(k.uses for k in doors(d.layout).values()) == [
            ("check-in", "equipment"), ("emergency",)]  # fmt: skip


@pytest.mark.parametrize(("wall", "left"), [("west", "Exit"), ("east", "Dock")])
def test_k9_a_door_that_breaks_a_rule_is_never_picked(both, wall, left):
    hall, _ = both
    want = replace(hall, doors=replace(hall.doors, no_doors_on=(wall,)))
    found = search(**want.request())
    assert {chosen(d.layout) for d in found.designs} == {left}
    last = want.check_in_choice().tried(found.best.layout, want.ruleset())[-1]
    assert last.door != left and wall in last.problems[0]


def test_k9_with_no_door_that_keeps_the_rules_there_is_none_and_it_says_so(both):
    hall, found = both
    want = replace(hall, doors=replace(hall.doors, no_doors_on=("west", "east")))
    layout = want.check_in_choice().settle(found.best.layout, want.ruleset())
    assert not [k for k in doors(layout).values() if "check-in" in k.uses]
    assert any("check-in" in p.message for p in want.check_doors(layout))


def test_k9_a_door_there_is_none_of_and_two_answers_are_errors(read):
    with pytest.raises(RuleError, match="no door is called Gate; the doors are: Dock, Exit"):
        read(NO_DOORS + BOTH.replace('"Exit"', '"Gate"')).request()
    with pytest.raises(RuleError, match=r"a door is for check-in already"):
        HallDoors(door=(DoorUse("Dock", ("check-in",)),), check_in=HallCheckIn())
    with pytest.raises(RuleError, match="its use is check-in"):
        HallCheckIn(use=("equipment",))
    with pytest.raises(RuleError, match="Dock is an emergency exit"):
        read(SMALL + BOTH.replace('"Dock", ', "")).request()


# --- K10: a place of its own -------------------------------------------------------------------


def test_k10_the_corridors_end_with_the_shortest_walk(new):
    """Every end of every corridor, with a door put there by hand."""
    hall, found = new
    rules = hall.ruleset()
    for d in found.designs:
        base = hall.check_in_choice().base(d.layout)
        by_hand = {}
        for where, (a, b, c, e) in corridor_ends(base, 1200):
            door = Keepout("Check-in", rect(a, b, c - a, e - b), "door", z_max_mm=2400,
                           uses=("check-in", "equipment"), access="restricted")  # fmt: skip
            laid = replace(base, floor=replace(base.floor, keepouts=[*base.floor.keepouts, door]))
            ways = equipment_routes(laid, hall.equipment.load[0], ("Check-in",))
            by_hand[where] = (len(ways.cut_off), round(pod_walks(laid).mean_m, 3))
        tried = hall.check_in_choice().tried(d.layout, rules)
        assert {t.where for t in tried} == set(by_hand)
        kept = {t.where: by_hand[t.where] for t in tried if not t.problems}
        assert by_hand[tried[0].where] == min(kept.values())
        (a, b), *_ = doors(d.layout)["Check-in"].outline
        assert (a, b) in {box[:2] for w, box in corridor_ends(base, 1200) if w == tried[0].where}


def test_k10_every_corridor_has_two_ends_clear_of_the_doors(new):
    hall, found = new
    base = hall.check_in_choice().base(found.best.layout)
    ends = corridor_ends(base, 1200)
    taken = [w.name for w in door_ways(base)]
    assert taken and all(" end of " in where for where, _ in ends)
    x1, y1 = 22_000, 17_000
    for _, (a, b, c, d) in ends:
        assert a == 0 or b == 0 or c == x1 or d == y1
        assert 0 <= a < c <= x1 and 0 <= b < d <= y1
    assert not corridor_ends(base, 9000)


def test_k10_it_is_marked_as_assumed(new):
    hall, found = new
    (made,) = finish(hall, found.designs[:1])
    said = results(hall, hall.ruleset(), found, [made])
    assert any("its place and its width are assumed" in n for n in said["notes"])
    assert said["check_in"][0]["where"].endswith("wall") and said["check_in"][0]["mean_m"] > 0
    listed = assumptions(hall, made)
    assert listed["doors.check_in.place"].ask == "architect"
    assert listed["doors.check_in.width_mm"].said == "1,200 mm"
    texts = [getattr(x, "text", "") for x in plan(hall, made.design, made).items]
    assert any("is where we propose the check-in door" in t for t in texts if t)


def test_k10_a_building_has_its_doors(new):
    hall, _ = new
    with pytest.raises(RuleError, match="the building has its doors"):
        replace(hall, room=replace(hall.room, ifc="hall.ifc", length_mm=None, width_mm=None,
                                   door=()))  # fmt: skip
