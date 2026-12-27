"""What a hall's doors are for, and the walks from check-in (W1 to W12 of the test catalog of
#994)."""

import dataclasses
import doctest
import io
import json

import pytest

from ictdesign import api
from ictdesign.cli import main
from ictdesign.draw import to_svg as svg
from ictdesign.planning.floor import doors as module
from ictdesign.planning.floor.doors import (
    DoorLimits,
    DoorUse,
    check_doors,
    door_ways,
    pod_walks,
    with_uses,
)
from ictdesign.planning.floor.hall_file import example, example_texts, load, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.rules import loads as rules_of
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.walks import walks
from ictdesign.routing.graph import inputs
from ictdesign.serialize import dumps
from ictdesign.serialize import loads as read_back
from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect

from .test_planning_floor_pod_cables import CABINET, one_pod
from .test_planning_floor_pods import small_plan

CHECK_IN, EXIT = DoorUse("In", ("check-in",)), DoorUse("*", ("emergency",))
DOORS = """
[doors]
no_doors_on = ["north", "south"]

[[doors.door]]
name = "Way in"
use = ["check-in", "equipment"]

[[doors.door]]
name = "Ex*"
use = ["emergency"]
"""


def hall(plan, *doors):
    """A plan in its room, with doors: each a name and its box."""
    room = plan.rows.room
    size = (room.width_mm, room.length_mm) if room.turned else (room.length_mm, room.width_mm)
    floor = Floor("Hall", rect(0, 0, *size), [Keepout(n, rect(*box), "door") for n, box in doors],
                  ceiling_mm=5000)  # fmt: skip
    return plan.place(Layout(floor), CABINET)


def north(name, middle_mm, wide_mm=1000):
    return name, (middle_mm - wide_mm / 2, 0, wide_mm, 100)


def west(name, middle_mm, wide_mm=1000):
    return name, (0, middle_mm - wide_mm / 2, 100, wide_mm)


def said(layout, limits=None, **kw):
    return [p.message for p in check_doors(layout, limits, **kw)]


def small(more="", rule=""):
    text, rules = example_texts()
    return loads(text.replace("[search]", more + "\n[search]")), rules_of(rules + rule)


def test_the_example_runs():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def test_w1_a_hall_that_says_nothing_of_its_doors_is_as_it_was():
    h, rules = small()
    found = search(**h.request(rules))
    made = finish(h, found.designs)
    data = results(h, rules, found, made)
    assert not {"doors", "walks"} & data.keys()
    assert '"uses"' not in dumps(made[0].layout) and '"access"' not in dumps(made[0].layout)
    d = plan(h, found.best, made[0])
    assert not [n for n in d.layers if n.startswith("walks")]
    assert ">Doorway<" in svg(d)
    # saying it changes no layout
    h2, _ = small(DOORS)
    known = search(**h2.request(rules))
    assert [x.plan for x in known.designs] == [x.plan for x in found.designs]
    assert [x.goals for x in known.designs] == [x.goals for x in found.designs]


def test_w1_what_a_door_is_for_changes_no_route():
    def stamp(**said):
        return inputs(Layout(Floor("Hall", rect(0, 0, 9000, 9000),
                                   [Keepout("D1", rect(0, 0, 900, 100), "door", **said)])))  # fmt: skip

    assert stamp(uses=("emergency",), access="restricted") == stamp()


def test_w2_each_door_has_its_use():
    p = one_pod()
    bare = hall(p, west("In", 2000), west("D2", 9000), north("D3", 9000))
    got = with_uses(bare, [EXIT, CHECK_IN])  # its own name goes first, in any order
    assert {k.name: (k.uses, k.access) for k in got.floor.keepouts} == {
        "In": (("check-in",), "restricted"),
        "D2": (("emergency",), "restricted"),
        "D3": (("emergency",), "restricted"),
    }
    assert not any(k.uses for k in bare.floor.keepouts)
    open_ = with_uses(bare, [EXIT, DoorUse("In", ("check-in", "equipment"), "open")])
    assert open_.floor.keepouts[0].uses == ("check-in", "equipment")
    assert open_.floor.keepouts[0].access == "open"
    assert with_uses(bare, []) is bare


@pytest.mark.parametrize(
    ("uses", "words"),
    [
        ([CHECK_IN, EXIT, DoorUse("Dock", ("equipment",))], "No door is called Dock."),
        ([CHECK_IN], "Out has no use, and other doors do."),
        ([DoorUse("In", ("check-in", "emergency")), EXIT], "In can't be for check-in too"),
        (
            [CHECK_IN, DoorUse("In", ("equipment",), "open"), EXIT],
            "In is given two kinds of access: restricted and open.",
        ),
    ],
)
def test_w3_uses_that_cannot_be_right(uses, words):
    with pytest.raises(RuleError, match=r"The doors are: In, Out\.") as e:
        with_uses(hall(one_pod(), west("In", 2000), west("Out", 9000)), uses)
    assert words in str(e.value)


def test_w3_the_file_says_so_before_the_search():
    h, rules = small(DOORS.replace('"Ex*"', '"Dock"'))
    with pytest.raises(RuleError, match="doors: No door is called Dock"):
        h.request(rules)
    with pytest.raises(RuleError, match="say what it is for"):
        DoorUse("In", ())
    with pytest.raises(RuleError, match="use"):
        small(DOORS.replace('"check-in"', '"way in"'))


def test_w4_one_way_in():
    bare = hall(one_pod(), west("In", 2500), west("Out", 9000))
    none = with_uses(bare, [DoorUse("*", ("emergency",))])
    assert said(none)[0] == "No door is for check-in: In, Out."
    two = with_uses(bare, [DoorUse("*", ("check-in",))])
    assert said(two)[0] == "In and Out are all for check-in: people have one way in."
    assert check_doors(two)[0].refs == ("In", "Out")
    assert not said(with_uses(bare, [CHECK_IN, EXIT]))
    assert not said(bare)


@pytest.mark.parametrize("turned", [False, True])
def test_w5_a_door_in_line_with_its_corridor(turned):
    # by hand: the corridor between the two rows is from 8,000 to 10,000 mm, so its middle is 9,000
    p = one_pod()
    if turned:
        room = dataclasses.replace(p.rows.room, turned=True)
        p = dataclasses.replace(p, rows=dataclasses.replace(p.rows, room=room))
    door = west if turned else north
    for off, fails in ((0, False), (300, False), (301, True)):
        for middle in (9000 - off, 9000 + off):
            got = with_uses(hall(p, door("In", middle)), [CHECK_IN])
            (way,) = door_ways(got)
            assert (way.onto, way.name, way.off_mm) == ("corridor", "corridor 1", off)
            assert way.wall == ("west" if turned else "north")
            assert said(got, DoorLimits(off_middle_mm=300)) == (
                ["In stands 301 mm off the middle of corridor 1; the most is 300 mm."]
                if fails
                else []
            )
            assert not said(got)  # with no rule, it isn't checked


def test_w5_the_corridor_along_a_wall():
    # by hand: the line starts 5,000 mm from the north wall
    got = with_uses(hall(one_pod(), west("In", 2400)), [CHECK_IN])
    (way,) = door_ways(got)
    assert (way.name, way.off_mm) == ("the corridor along the north wall", 100)
    (way,) = door_ways(got, widest_mm=5000)
    assert way.onto == "corridor"
    (way,) = door_ways(got, widest_mm=4999)  # too wide to be one
    assert (way.onto, way.off_mm) == ("open floor", None)


@pytest.mark.parametrize("turned", [False, True])
def test_w6_a_door_that_opens_onto_an_aisle(turned):
    p = small_plan()
    if turned:
        room = dataclasses.replace(p.rows.room, turned=True)
        p = dataclasses.replace(p, rows=dataclasses.replace(p.rows, room=room))
    box = hall(p).aisles()[0][-1]
    middle = (box[0] + box[2]) / 2 if turned else (box[1] + box[3]) / 2
    got = with_uses(hall(p, (north if turned else west)("In", middle)), [CHECK_IN])
    assert said(got) == ["In opens onto the aisle between Row 13 and Row 17, not onto a corridor."]


def test_w6_a_door_that_opens_onto_a_cabinet():
    (y0, y1) = 5000, 6070  # the one line of cabinets
    got = with_uses(hall(one_pod(), west("In", (y0 + y1) / 2)), [CHECK_IN])
    assert said(got) == ["In opens onto cabinet P01-SU01-R2, not onto a corridor."]


@pytest.mark.parametrize("wall", ["north", "south", "east", "west"])
def test_w7_a_wall_with_no_doors(wall):
    boxes = {"north": (8500, 0, 1000, 100), "south": (8500, 25_900, 1000, 100),
             "west": (0, 2000, 100, 1000), "east": (49_900, 2000, 100, 1000)}  # fmt: skip
    got = with_uses(hall(one_pod(), ("In", boxes[wall])), [CHECK_IN])
    assert said(got, no_doors_on=(wall,)) == [
        f"In is in the {wall} wall, which should have no door."
    ]
    assert not said(got, no_doors_on=[w for w in boxes if w != wall])


@pytest.mark.parametrize(("wide_mm", "fails"), [(1500, False), (1499, True)])
def test_w8_the_width_of_the_check_in_door(wide_mm, fails):
    bare = hall(one_pod(), north("In", 9000, wide_mm))
    limits = DoorLimits(check_in_mm=1500)
    got = said(with_uses(bare, [DoorUse("In", ("check-in", "equipment"))]), limits)
    assert got == (["In is 1499 mm wide; a check-in door that cabinets come in through needs "
                    "1500 mm."] if fails else [])  # fmt: skip
    assert not said(with_uses(bare, [CHECK_IN]), limits)  # when they come in elsewhere


def test_the_rules_give_the_limits():
    setting = ('[[setting]]\nid = "{}"\nname = "X"\nvalue = {}\nunit = "{}"\nbasis = "owner"\n'
               'tied_to = "a test"\nwhy = "Y"\nask = "owner"\n')  # fmt: skip
    text = example_texts()[1]
    assert DoorLimits.of(rules_of(text)) == DoorLimits()
    both = setting.format("door-off-middle", 300, "mm") + setting.format(
        "check-in-door", 1500, "mm")  # fmt: skip
    assert DoorLimits.of(rules_of(text + both)) == DoorLimits(300, 1500)
    with pytest.raises(RuleError, match="check-in-door: give one number in mm"):
        DoorLimits.of(rules_of(text + setting.format("check-in-door", 60, "in")))


def test_w9_the_walk_to_every_pod():
    # By hand, for one pod: the door is in the north wall at 9,000 mm, over the corridor. The rows'
    # fronts are to the north or the south of the line, and a walk stays half a way (500 mm) off.
    p = one_pod()
    got = with_uses(hall(p, north("In", 9000)), [CHECK_IN])
    w = pod_walks(got, way_mm=1000)
    assert list(w.walks) == ["Pod 1"]
    faces_north = got.racks[0].facing == "north"
    down = 4500 if faces_north else 6570  # to the walk before the fronts
    across = 1300  # the nearest cabinets' middles are at 7,700 and 10,300
    assert w.walks["Pod 1"].length_mm == down + across
    assert w.longest == ("Pod 1", w.walks["Pod 1"])
    assert w.mean_m == (down + across) / 1000


def test_w9_the_walks_to_many_pods_are_the_nearest_cabinets():
    got = with_uses(hall(small_plan(), west("In", 1700, 1800), west("Out", 25_000)),
                    [CHECK_IN, EXIT])  # fmt: skip
    w = pod_walks(got)
    ways = walks(got, "In")
    pods = {s.name for s in got.spaces if s.name.startswith("Pod ")}
    assert w.walks.keys() == pods and len(pods) > 3
    for pod in pods:
        every = [ways.to_rack(r).length_mm for r in got.racks if r.space and r.space.name == pod]
        assert w.walks[pod].length_mm == pytest.approx(min(every))
    long = [x.length_m for x in w.walks.values()]
    assert w.longest[1].length_m == max(long)
    assert w.mean_m == pytest.approx(sum(long) / len(long))


def test_w10_every_door_is_a_way_out():
    h, rules = small(DOORS)
    found = search(**h.request(rules))
    made = finish(h, found.designs)
    data = results(h, rules, found, made)
    out = walks(made[0].layout)
    assert out.doors == ("Way in", "Exit")
    assert data["walks"]["out_m"] == out.longest.length_m
    assert data["walks"]["blocked"] == {d: out.without(d).longest.length_m for d in out.doors}
    worst = max(data["walks"]["blocked"].values())
    assert any(f"{worst:.1f} m with " in n and "blocked" in n for n in data["notes"])


LIMIT = """
[[limit]]
id = "check-in"
name = "Walk from check-in"
measure = "check_in_walk_m"
args = {stat = "%s"}
at_most = %s
basis = "owner"
tied_to = "a test"
why = "a test"
ask = "owner"
"""


@pytest.mark.parametrize("stat", ["max", "mean"])
def test_w11_a_limit_on_the_walk_in_the_search(stat):
    h, rules = small(DOORS)
    free = search(**h.request(rules))

    def long(design):
        w = pod_walks(design.layout)
        return w.longest[1].length_m if stat == "max" else w.mean_m

    most = sorted({round(long(d), 3) for d in free.designs})
    assert len(most) > 1
    h, rules = small(DOORS, LIMIT % (stat, most[0]))
    found = search(**h.request(rules))
    assert found.designs and all(long(d) <= most[0] + 1e-9 for d in found.designs)
    assert all(d.limits["check-in"] == pytest.approx(long(d)) for d in found.designs)
    assert found.broken["check-in"] > 0
    assert results(h, rules, found)["plans_broken"]["check-in"] == found.broken["check-in"]


def test_w11_what_a_limit_needs():
    h, rules = small("", LIMIT % ("max", 60))
    found = search(**h.request(rules))
    assert not found.designs and "No door is for check-in" in found.reason
    h, rules = small(DOORS, LIMIT % ("least", 60))
    assert "stat is max or mean" in search(**h.request(rules)).reason


def test_w12_the_plan_and_the_record():
    h, rules = small(DOORS)
    found = search(
        **h.request(
            rules,
        ),
        target_value=8,
    )
    made = finish(h, found.designs)
    d = plan(h, found.best, made[0])
    text = svg(d)
    for words in ("Way in", "check-in and equipment, restricted", "Exit", "emergency, restricted",
                  "Check-in door", "Emergency exit"):  # fmt: skip
        assert f">{words}<" in text, words
    assert ">Doorway<" not in text
    assert {n: d.layers[n].visible for n in d.layers if n.startswith("walks/")} == {
        "walks/out": False, "walks/check-in": False}  # fmt: skip
    back = read_back(dumps(made[0].layout))
    assert {k.name: (k.uses, k.access) for k in back.floor.keepouts if k.kind == "door"} == {
        "Way in": (("check-in", "equipment"), "restricted"),
        "Exit": (("emergency",), "restricted"),
    }


def test_a_door_with_no_uses_is_drawn_as_it_was():
    bare = hall(one_pod(), west("In", 2000))
    text = svg(floor_plan(bare))
    assert ">Doorway<" in text and "restricted" not in text


def test_equipment_comes_in_by_the_doors_for_it():
    load_ = ('\n[equipment]\n%s\n[[equipment.load]]\nname = "Crate"\nlength_mm = 1300\n'
             "width_mm = 1000\nheight_mm = 2200\nweight_kg = 1200\nside_mm = 100\n")  # fmt: skip
    h, rules = small(DOORS + load_ % "")
    found = search(**h.request(rules), target_value=8)
    (routes,) = h.equipment_routes(found.best.layout)
    assert routes.longest.door == "Way in"
    h, rules = small(DOORS + load_ % 'doors = ["*"]')
    with pytest.raises(RuleError, match=r"equipment\.doors: Exit is an emergency exit"):
        h.request(rules)
    h, rules = small(load_ % "")
    with pytest.raises(RuleError, match="equipment: say which doors it may use"):
        h.request(rules)


def test_the_command_and_the_tool_say_the_same(tmp_path):
    text = example_texts()[0].replace("[search]", DOORS + "\n[search]")
    (tmp_path / "hall.toml").write_text(text)
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    out = io.StringIO()
    code = main(["hall-plan", str(tmp_path / "hall.toml"), "--quiet", "--json"],
                out=out, err=io.StringIO(), stdin=io.StringIO())  # fmt: skip
    got = json.loads(out.getvalue())
    assert code == 0
    assert [(d["door"], d["use"], d["access"]) for d in got["doors"]] == [
        ("Way in", ["check-in", "equipment"], "restricted"),
        ("Exit", ["emergency"], "restricted"),
    ]
    assert got["doors"][0]["opens_onto"] == "corridor"
    tool = api.hall_plan(text, example_texts()[1])
    assert (tool["doors"], tool["walks"]) == (got["doors"], got["walks"])
    assert load(tmp_path / "hall.toml").check_doors(example().layout()) == []
