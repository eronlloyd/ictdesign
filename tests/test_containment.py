"""Aisle containment, by the rows C1 to C10 of the test catalog of #994, approved on 2026-12-26."""

import dataclasses
import itertools

import pytest

from ictdesign.draw import Line, Polyline, Rect
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.walks import walks
from ictdesign.spaces.containment import check_containment, close_aisles, closures, open_rows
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
from ictdesign.spaces.hall import HallError
from ictdesign.spaces.racks import Rack, rack_type

from .test_planning_floor_pod_cables import placed
from .test_planning_floor_pods import SMALL, small_room
from .test_planning_floor_rows import SIZES

CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"))  # 2,000 mm tall
TOP = 2000


def row(n, y, facing, places=range(5), x=3000):
    group = RackGroup(f"row-{n}", f"Row {n}")
    return [PlacedRack(dataclasses.replace(CABINET, name=f"R{n}-{i + 1}"), x + 600 * i, y, facing,
                       group) for i in places]  # fmt: skip


def room(*keepouts, one=range(5), two=range(5), three=(), length=9000, width=12_000, trays=()):
    """Three rows of cabinets 600 mm wide: a cold aisle 1,830 mm wide between rows 1 and 2, y 3070
    to 4900, and a hot one between rows 2 and 3, y 5970 to 7800. They run from x = 3000 to 6000."""
    racks = row(1, 2000, "south", one) + row(2, 4900, "north", two) + row(3, 7800, "south", three)
    floor = Floor("Room", rect(0, 0, length, width), list(keepouts), ceiling_mm=4000)
    return Layout(floor, racks=racks, pathways=list(trays))


def turned(layout):
    """The same room with x and y changed over: its rows run north to south."""
    ways = {"south": "east", "north": "west"}
    floor = dataclasses.replace(
        layout.floor,
        outline=tuple((y, x) for x, y in layout.floor.outline),
        keepouts=[dataclasses.replace(k, outline=tuple((y, x) for x, y in k.outline))
                  for k in layout.floor.keepouts])  # fmt: skip
    racks = [dataclasses.replace(p, x_mm=p.y_mm, y_mm=p.x_mm, facing=ways[p.facing])
             for p in layout.racks]  # fmt: skip
    return dataclasses.replace(layout, floor=floor, racks=racks)


def said(problems):
    return [p.message for p in problems]


# --- which aisles are closed ---


@pytest.mark.parametrize(("kind", "way"), [("cold", 1), ("hot", -1)])
@pytest.mark.parametrize("on_its_side", [False, True])
def test_c1_every_aisle_of_a_kind_in_a_hall_plan_is_closed_once(kind, way, on_its_side):
    plan = fit_pods(dataclasses.replace(small_room(), turned=on_its_side), SIZES, SMALL).best
    hall = placed(plan)
    closed = close_aisles(hall, kind)
    assert hall.containment == []
    # counted from the plan itself: two lines next to each other, by which way they face
    used = {(c.line, c.row) for c in plan.cabinets()}
    fronts = [line.front for line in plan.rows.lines]
    name = plan.rows.row_number
    want = {frozenset((f"Row {name(n, r)}", f"Row {name(n + 1, r)}"))
            for n, (a, b) in enumerate(itertools.pairwise(fronts)) if (a, b) == (way, -way)
            for r in range(len(plan.rows.rows)) if {(n, r), (n + 1, r)} <= used}  # fmt: skip
    got = closures(closed)
    assert len(got) == len(want) > 2
    assert {frozenset(c.rows) for c in got} == want
    assert [c.label for c in got] == [f"{kind.capitalize()} aisle {i + 1}" for i in range(len(got))]
    assert {c.upright for c in got} == {on_its_side}
    # asking again adds nothing
    assert close_aisles(closed, kind).containment == closed.containment


def test_c1_both_kinds_and_only_some_rows():
    r = room(three=range(5))
    both = close_aisles(close_aisles(r, "cold"), "hot")
    assert [(c.label, c.rows) for c in closures(both)] == [
        ("Cold aisle 1", ("Row 1", "Row 2")), ("Hot aisle 1", ("Row 2", "Row 3"))]  # fmt: skip
    assert close_aisles(r, "cold", rows="Row 2").containment == []
    assert len(close_aisles(r, "cold", rows="Row [12]").containment) == 1
    with pytest.raises(HallError, match="hot or cold, not “warm”"):
        close_aisles(r, "warm")
    with pytest.raises(HallError, match="hot or cold"):
        open_rows(r, "warm")


def test_c2_a_row_that_faces_a_wall_is_left_open():
    r = room(three=range(5))
    assert open_rows(close_aisles(r, "cold"), "cold") == ["Row 3"]
    assert open_rows(close_aisles(r, "hot"), "hot") == ["Row 1"]
    assert open_rows(r, "cold") == ["Row 1", "Row 2", "Row 3"]


def test_c3_each_open_position_gets_one_blank_on_its_own_side():
    # a column took row 1's third position; row 2 has no second and third
    r = close_aisles(room(one=(0, 1, 3, 4), two=(0, 3, 4)))
    (c,) = closures(r)
    assert [(b.row, b.start, b.end, b.width_mm) for b in c.blanks] == [
        ("Row 1", (4200, 3070), (4800, 3070), 600),
        ("Row 2", (3600, 4900), (4200, 4900), 600),
        ("Row 2", (4200, 4900), (4800, 4900), 600),
    ]
    (t,) = closures(turned(r))
    assert [(b.row, b.start[::-1], b.end[::-1]) for b in t.blanks] == [
        (b.row, b.start, b.end) for b in c.blanks]  # fmt: skip
    assert closures(close_aisles(room()))[0].blanks == ()


def test_c3_what_is_left_beside_a_position_gets_a_narrower_blank():
    r = room()
    moved = [dataclasses.replace(p, x_mm=p.x_mm + 750) if p.rack.name in ("R1-4", "R1-5") else p
             for p in r.racks]  # fmt: skip
    (c,) = closures(close_aisles(dataclasses.replace(r, racks=moved)))
    assert [b.width_mm for b in c.blanks if b.row == "Row 1"] == [600, 150]


def test_c4_the_doors_stand_at_the_shorter_rows_ends():
    (c,) = closures(close_aisles(room(one=range(1, 4))))
    assert c.box_mm == (3600, 3070, 5400, 4900)
    assert c.outside == ("R2-1", "R2-5")
    assert c.ends() == (((3600, 3070), (3600, 4900), -1), ((5400, 3070), (5400, 4900), 1))


# --- the floor around them ---


@pytest.mark.parametrize("on_its_side", [False, True])
def test_c5_a_door_swung_open_leaves_the_corridor_its_width(on_its_side):
    # 3,000 mm to either wall, less a leaf of half the 1,830 mm aisle: 2,085 mm
    r = room()
    r = close_aisles(turned(r) if on_its_side else r, swing=True)
    assert closures(r)[0].leaf_mm == 915
    assert check_containment(r, corridor_mm=2085) == []
    ends = ("north", "south") if on_its_side else ("west", "east")
    assert said(check_containment(r, corridor_mm=2086)) == [
        f"Cold aisle 1 leaves 2085 mm at its {e} end with its door open; keep 2086 mm."
        for e in ends
    ]


def test_c5_only_a_door_that_swings_takes_from_the_corridor():
    for r in (close_aisles(room()), close_aisles(room(), doors=False, swing=True)):
        assert closures(r)[0].leaf_mm == 0
        assert check_containment(r, corridor_mm=9999) == []


def test_c5_the_rows_across_a_corridor_and_a_column_bound_it():
    # a corridor 2,000 mm wide east of the rows, and a column 1,500 mm off their west end
    r = room(Keepout("C1", rect(1100, 3500, 400, 400), "column"), length=20_000)
    far = [dataclasses.replace(p, x_mm=p.x_mm + 5000, group=RackGroup(p.group.slug + "b", "Far"))
           for p in r.racks]  # fmt: skip
    r = close_aisles(dataclasses.replace(r, racks=[*r.racks, *far]), rows="Row *", swing=True)
    assert len(closures(r)) == 1
    assert check_containment(r, corridor_mm=585) == []
    (west,) = check_containment(r, corridor_mm=1085)
    assert west.refs == ("Cold aisle 1", "west")
    assert "leaves 585 mm" in west.message
    east = check_containment(r, corridor_mm=1086)[1]
    assert "leaves 1085 mm at its east end" in east.message


def test_c6_a_containment_and_its_doors_stay_clear_of_the_rooms_doors():
    # doors in the west wall, level with the aisle: 915 mm in front of them stays clear
    exit_ = Keepout("Exit 1", rect(0, 3500, 100, 1000), "door")
    far = close_aisles(room(exit_), swing=True)
    assert check_containment(far) == []
    near = close_aisles(room(exit_, one=range(-3, 2), two=range(-3, 2)), swing=True)  # from 1,200
    assert said(check_containment(near)) == [
        "Cold aisle 1 has a door that swings in front of Exit 1."
    ]
    slides = close_aisles(room(exit_, one=range(-3, 2), two=range(-3, 2)))
    assert check_containment(slides) == []
    against = close_aisles(room(exit_, one=range(-4, 2), two=range(-4, 2)))  # from 600
    (p,) = check_containment(against)
    assert p.message == "Cold aisle 1 is in front of Exit 1."
    assert p.refs == ("Cold aisle 1", "Exit 1")
    # exactly clear, then 1 mm more in front of the door
    assert check_containment(slides, door_way_mm=1200) == []
    assert len(check_containment(slides, door_way_mm=1201)) == 1


@pytest.mark.parametrize("side", ["north", "south", "east"])
def test_c6_the_floor_in_front_of_a_door_is_inside_the_room(side):
    box = {"north": (4000, 0, 1000, 100), "south": (4000, 5870, 1000, 100),
           "east": (8900, 3500, 100, 1000)}[side]  # fmt: skip
    r = close_aisles(room(Keepout("Exit", rect(*box), "door"), width=5970))
    gap = {"north": 3070, "south": 5970 - 4900, "east": 3000}[side]
    assert check_containment(r, door_way_mm=gap) == []
    assert len(check_containment(r, door_way_mm=gap + 1)) == 1


# --- the heights, which are part of the layout's own check ---


def tray(name, z, x=4500):
    return Pathway(name, ((x, 0), (x, 12_000)), 300, z, depth_mm=100)


def heights(layout):
    return [p for p in layout.check() if p.kind == "height" and "aisle 1" in p.message]


def test_c7_a_roof_up_to_the_lowest_tray_passes_and_1_mm_more_hits_it():
    trays = [tray("Low", 2600), tray("High", 2900)]
    assert heights(close_aisles(room(trays=trays), height_mm=2600)) == []
    assert said(heights(close_aisles(room(trays=trays), height_mm=2601))) == [
        "Cold aisle 1 is 2601 mm tall and Low runs across it at 2600 mm."
    ]
    # one past its end is no trouble
    assert heights(close_aisles(room(trays=[tray("Low", 2600, x=7000)]), height_mm=2601)) == []


def test_c7_a_roof_up_to_the_ceiling_passes_and_1_mm_more_does_not():
    assert heights(close_aisles(room(), height_mm=4000)) == []
    assert said(heights(close_aisles(room(), height_mm=4001))) == [
        "Cold aisle 1 is 4001 mm tall, over the 4000 mm clear height."
    ]


def test_c8_a_roof_under_a_sprinkler_or_a_light_is_a_warning():
    over = [Keepout("Head 1", rect(4000, 3900, 100, 100), "sprinkler", 3700, 3800),
            Keepout("Head 2", rect(7500, 3900, 100, 100), "sprinkler", 3700, 3800),
            Keepout("Light 1", rect(5000, 3900, 600, 300), "lighting", 3700, 3800)]  # fmt: skip
    got = heights(close_aisles(room(*over)))
    assert [(p.severity, p.message) for p in got] == [
        ("warning", "Cold aisle 1 has a roof under Head 1: it keeps the water out of the aisle."),
        ("warning", "Cold aisle 1 has a roof under Light 1: it keeps the light out of the aisle."),
    ]
    assert heights(close_aisles(room(*over), roof=False)) == []


@pytest.mark.parametrize("on_its_side", [False, True])
def test_c9_a_column_inside_keeps_its_way_and_opens_the_roof(on_its_side):
    # 400 mm deep, 230 mm off row 1: 1,200 mm is left on the other side
    r = room(Keepout("C1", rect(4000, 3300, 400, 400), "column"),
             Keepout("C2", rect(7000, 3300, 400, 400), "column"))  # fmt: skip
    r = close_aisles(turned(r) if on_its_side else r)
    assert closures(r)[0].columns == ("C1",)
    assert check_containment(r, beside_column_mm=1200) == []
    assert said(check_containment(r, beside_column_mm=1201)) == [
        "Cold aisle 1 has 1200 mm beside C1; keep 1201 mm."
    ]


# --- walks and the drawing ---


def test_c10_a_walk_counts_the_doors_it_goes_through_and_is_no_longer():
    exit_ = Keepout("Exit", rect(0, 9000, 100, 1000), "door")
    open_, shut = room(exit_), close_aisles(room(exit_))
    middle = (4600, 3985)
    before, after = walks(open_).walk(*middle), walks(shut).walk(*middle)
    assert (before.containment_doors, after.containment_doors) == (0, 1)
    assert dataclasses.replace(after, containment_doors=0) == before
    assert walks(shut).walk(1000, 6500).containment_doors == 0  # it starts outside
    assert walks(close_aisles(open_, doors=False)).walk(*middle).containment_doors == 0
    # one that crosses a whole aisle goes through both its doors
    wall = Keepout("Wall", rect(6500, 5000, 100, 7000), "other")
    top = Keepout("Shaft", rect(3000, 0, 3000, 2000), "shaft")
    r = close_aisles(room(exit_, wall, top))
    assert walks(r).walk(7500, 3985).containment_doors == 2


def test_c10_the_plan_shows_each_closed_aisle_its_doors_and_its_blanks():
    r = close_aisles(room(one=(0, 1, 3, 4), three=range(5)))
    d = floor_plan(r)

    def of(kind, title):
        return [i for i in d.items if isinstance(i, kind) and getattr(i, "title", "") == title]

    (aisle,) = of(Rect, "Cold aisle 1")
    assert (aisle.x, aisle.y, aisle.w, aisle.h) == (3000, 3070, 3000, 1830)
    leaves = of(Rect, "Cold aisle 1: door")
    assert sorted((i.x, i.y, i.w, i.h) for i in leaves) == [
        (2960, 3070, 80, 895), (2960, 4005, 80, 895),
        (5960, 3070, 80, 895), (5960, 4005, 80, 895)]  # fmt: skip
    (blank,) = of(Line, "Cold aisle 1: blanking, 600 mm")
    assert (blank.x1, blank.y1, blank.x2, blank.y2) == (4200, 3070, 4800, 3070)
    says = {i.text for i in d.items if hasattr(i, "text")}
    assert {"Contained cold aisle", "Containment door", "Blanking panel"} <= says
    assert "Contained hot aisle" not in says


@pytest.mark.parametrize("on_its_side", [False, True])
def test_c10_swinging_doors_are_drawn_open_with_their_swing(on_its_side):
    r = room()
    (c,) = closures(r := close_aisles(turned(r) if on_its_side else r, swing=True))
    d = floor_plan(r)
    leaves = [i for i in d.items if isinstance(i, Line) and i.title == "Cold aisle 1: door"]
    swings = [i for i in d.items if isinstance(i, Polyline) and "swing" in (i.title or "")]
    assert len(leaves) == len(swings) == 4
    along = 1 if on_its_side else 0
    ends = {round((i.x2, i.y2)[along]) for i in leaves}
    assert ends == {3000 - 915, 6000 + 915}  # both out into the corridor, by half the aisle
    assert not any(boxes_overlap((min(x for x, _ in s.points), min(y for _, y in s.points),
                                  max(x for x, _ in s.points), max(y for _, y in s.points)),
                                 c.box_mm) for s in swings)  # fmt: skip
