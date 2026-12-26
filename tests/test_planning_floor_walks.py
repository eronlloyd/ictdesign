"""Walks to the doors of a laid-out hall (E14 and E17 of the test catalog of #994)."""

import itertools
import random
from collections import deque

import pytest

from ictdesign.planning.floor.open_floor import open_floor
from ictdesign.planning.floor.rules import RuleError, loads
from ictdesign.planning.floor.walks import add_walk, walks
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"), name="C1")


def room(length, width, *keepouts, outline=None):
    return Layout(Floor("Hall", outline or rect(0, 0, length, width), list(keepouts)))


def door(name, *box):
    return Keepout(name, rect(*box), "door")


def column(*box):
    return Keepout("C", rect(*box), "column")


def by_steps(floor, half, doors):
    """The distance to the doors from every whole millimeter a person's middle can be on, one
    step at a time. ``doors`` are where the person crosses them, half a way inside."""
    x0, y0, x1, y1 = floor.bounds
    solid = [(k.outline[0][0] - half, k.outline[0][1] - half,
              k.outline[2][0] + half, k.outline[2][1] + half)
             for k in floor.keepouts if k.kind != "door"]  # fmt: skip

    def shut(x, y):
        return any(a < x < c and b < y < d for a, b, c, d in solid) or not (
            x0 + half <= x <= x1 - half and y0 + half <= y <= y1 - half
        )

    far, todo = {}, deque()
    for p in doors:
        if not shut(*p) and p not in far:
            far[p] = half
            todo.append(p)
    while todo:
        x, y = todo.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            p = x + dx, y + dy
            if p not in far and not shut(*p) and not shut(x + dx / 2, y + dy / 2):
                far[p] = far[x, y] + 1
                todo.append(p)
    return far


def tiny_room(r):
    """A room on a 4 mm grid, so that the farthest place is on a whole millimeter."""
    long, wide = 4 * r.randint(6, 18), 4 * r.randint(5, 14)
    things = []
    for _ in range(r.randint(0, 7)):
        x, y = r.randint(0, long // 4 - 1), r.randint(0, wide // 4 - 1)
        things.append(column(4 * x, 4 * y, 4 * r.randint(1, 5), 4 * r.randint(1, 3)))
    steps = []
    for n in range(r.randint(1, 2)):
        a = 4 * r.randint(0, wide // 4 - 3)
        left = r.random() < 0.5
        things.append(door(f"D{n}", 0 if left else long - 1, a, 1, 12))
        x = 4 if left else long - 4
        steps.append((x, a + 6))
    return room(long, wide, *things), steps


def test_e17_walks_are_the_shortest_and_the_longest_is_found():
    r, met = random.Random(17), 0
    for _ in range(300):
        at, steps = tiny_room(r)
        far = by_steps(at.floor, 4, steps)
        if not far:
            with pytest.raises(RuleError, match="No way 8 mm wide leads to D0"):
                walks(at, way_mm=8)
            continue
        found = walks(at, way_mm=8)
        assert found.longest.length_mm == max(far.values()), at.floor
        for p in r.sample(sorted(far), min(5, len(far))):
            w = found.walk(*p)
            assert w.length_mm == far[p]
            assert w.points[0] == p
        for w in (found.longest, found.walk(0, 0)):
            legs = list(itertools.pairwise(w.points))
            assert sum(abs(a - c) + abs(b - d) for (a, b), (c, d) in legs) == w.length_mm
            assert all((a == c) != (b == d) for (a, b), (c, d) in legs)
            for (a, b), (c, d) in legs[:-1]:  # every millimeter of it is open
                n = int(max(abs(c - a), abs(d - b)))
                assert all((a + (c - a) * k / n, b + (d - b) * k / n) in far for k in range(n + 1))
        met += 1
    assert met > 200


def test_a_way_exactly_wide_enough_is_open():
    """A wall of two columns with a gap between them, 915 mm and then a millimeter less."""
    exit_ = door("Exit", 0, 1000, 100, 1000)
    for gap, passes in ((915, True), (914, False)):
        at = room(8000, 4000, exit_, column(4000, 0, 400, 1000),
                  column(4000, 1000 + gap, 400, 4000 - 1000 - gap))  # fmt: skip
        assert (walks(at).longest.points[0][0] > 4400) is passes


def test_doors_in_every_wall_and_a_room_that_is_not_a_rectangle():
    """By hand: an L-shaped room, 10 by 10 m less a 6 by 6 m corner."""
    ell = ((0, 0), (10_000, 0), (10_000, 4000), (4000, 4000), (4000, 10_000), (0, 10_000))
    for name, box, middle in (("N", (1000, 0, 1000, 100), (1500, 0)),
                              ("S", (1000, 9900, 1000, 100), (1500, 10_000)),
                              ("E", (9900, 1000, 100, 1000), (10_000, 1500)),
                              ("W", (0, 1000, 100, 1000), (0, 1500))):  # fmt: skip
        w = walks(room(0, 0, door(name, *box), outline=ell), way_mm=1000)
        assert w.walk(*middle).length_mm == 500  # from half a way inside it
        assert w.walk(*middle).points[-1] == middle
    # west door, half a way 500: to (500, 9500) 0 + 8000, to (9500, 500 or 3500) 9000 + 1000 or 2000
    assert w.longest.length_mm == 500 + 9000 + 2000
    assert w.longest.points == ((9500, 3500), (500, 3500), (500, 1500), (0, 1500)) or (
        w.longest.points[0] == (9500, 3500)
    )
    slanted = ((0, 0), (10_000, 0), (8000, 4000), (0, 4000))
    with pytest.raises(RuleError, match="square to the axes"):
        walks(room(0, 0, door("W", 0, 1000, 100, 1000), outline=slanted))


def two_doors():
    return room(
        20_000, 6000, door("West", 0, 2500, 100, 1000), door("East", 19_900, 2500, 100, 1000)
    )


def test_a_blocked_door_sends_everyone_to_the_next():
    w = walks(two_doors(), way_mm=1000)
    assert w.doors == ("West", "East")
    assert w.longest.length_mm == 10_000 + 2500  # the middle of the hall, against a long wall
    assert {w.walk(1000, 3000).door, w.walk(19_000, 3000).door} == {"West", "East"}
    blocked = w.without("West")
    assert blocked.longest.door == "East"
    assert blocked.longest.length_mm == 19_500 + 2500
    assert walks(two_doors(), "Ea*", way_mm=1000).longest.length_mm == 22_000
    with pytest.raises(RuleError, match="With East blocked, there is no way out"):
        blocked.without("East")
    with pytest.raises(RuleError, match="No door is called North; there are West, East"):
        w.without("North")


def test_walks_from_racks_and_the_racks_no_walk_reaches():
    at = two_doors()
    a = at.place(Rack(CABINET.rack_type, name="A1"), 5000, 1500, facing="south")
    at.place(Rack(CABINET.rack_type, name="A2"), 5600, 1500, facing="south")
    at.place(Rack(CABINET.rack_type, name="B1"), 12_000, 100, facing="north")  # against the wall
    w = walks(at, way_mm=1000)
    x, y = 5300, 1500 + 1070 + 500
    assert w.to_rack("A1") == w.to_rack(a) == w.walk(x, y)
    assert w.to_rack("A1").points[0] == (x, y)
    assert w.to_rack("A1").length_mm == x + 70  # to the west door's middle
    assert w.cut_off == ("B1",)
    with pytest.raises(RuleError, match="No walk reaches the front of B1"):
        w.to_rack("B1")
    with pytest.raises(RuleError, match="No rack is called Z9"):
        w.to_rack("Z9")


def test_e14_it_says_when_there_is_no_way_out():
    with pytest.raises(RuleError, match="Hall has no door, so no walk leads out of it"):
        walks(room(5000, 5000))
    with pytest.raises(RuleError, match=r"No door is called X\*; there are West, East"):
        walks(two_doors(), "X*")
    with pytest.raises(RuleError, match="A way has a width"):
        walks(two_doors(), way_mm=0)
    shut = room(5000, 5000, door("Exit", 0, 2000, 100, 1000), column(50, 1500, 500, 2000))
    with pytest.raises(RuleError, match="No way 915 mm wide leads to Exit"):
        walks(shut)


def test_a_column_before_a_rack_does_not_cut_it_off():
    at = room(8000, 5000, door("Exit", 0, 3000, 100, 1000), column(3800, 2600, 400, 400))
    at.place(Rack(CABINET.rack_type, name="A1"), 3700, 1000, facing="south")
    w = walks(at)
    assert w.cut_off == ()
    x, y = w.to_rack("A1").points[0]
    assert x in (3800 - 457.5, 4200 + 457.5)  # beside the column
    assert y == 2070 + 457.5


def test_a_walk_is_drawn_on_the_plan():
    at = two_doors()
    d = floor_plan(at)
    walk = walks(at, way_mm=1000).longest
    add_walk(d, walk)
    drawn = [x for x in d.items if getattr(x, "layer", "") == "walks"]
    assert d.layers["walks"].label == "Walks"
    assert drawn[0].points == walk.points
    assert drawn[2].text == "12.5 m to West"


# --- open floor ---


def largest(at, side, **sizes):
    """The area of the largest open rectangle, by trying every one on a 1 m grid."""
    x1, y1 = (round(v / 1000) for v in at.floor.bounds[2:])
    best = 0
    boxes = [(k.outline[0], k.outline[2]) for k in at.floor.keepouts]
    for a, b in itertools.product(range(x1), range(y1)):
        for c, d in itertools.product(range(a + 1, x1 + 1), range(b + 1, y1 + 1)):
            if min(c - a, d - b) >= side and not any(
                p[0] < c * 1000 and q[0] > a * 1000 and p[1] < d * 1000 and q[1] > b * 1000
                for p, q in boxes
            ):
                best = max(best, (c - a) * (d - b))
    return best


def test_no_open_rectangle_is_larger():
    r = random.Random(5)
    for _ in range(80):
        long, wide = r.randint(3, 11), r.randint(3, 9)
        columns = [[1000 * v for v in (r.randint(0, long - 1), r.randint(0, wide - 1),
                                       r.randint(1, 2), r.randint(1, 2))]
                   for _ in range(r.randint(0, 6))]  # fmt: skip
        at = room(1000 * long, 1000 * wide, *(column(*c) for c in columns))
        for side in (0, 2, 3):
            box = open_floor(at, shortest_side_mm=1000 * side)
            got = (box[2] - box[0]) * (box[3] - box[1]) / 1e6 if box else 0
            assert got == largest(at, side)


def test_open_floor_keeps_clear_of_racks_doors_and_corridors():
    """By hand: two racks 2 m apart in a 12 by 9 m room, with a door in the west wall."""
    at = room(12_000, 9000, door("Exit", 0, 7000, 100, 1000))
    for x in (4000, 6600):  # 4000 to 4600, and 6600 to 7200
        at.place(CABINET, x, 0, facing="south")
    # below the racks' working floor, and past the corridor between them: 36.3 m2
    assert open_floor(at) == (6600, 2270, 12_000, 9000)
    assert open_floor(at, work_mm=8000, door_mm=3000) is None
    assert open_floor(at, corridor_mm=1000) == (3000, 2270, 12_000, 9000)  # 60.6 m2
    assert open_floor(at, corridor_mm=1000, shortest_side_mm=7000) is None
    with pytest.raises(RuleError, match="can't be negative"):
        open_floor(at, work_mm=-1)


# --- in a rule file ---

RULES = """
format = "ictdesign.layout-rules"
schema = 1
name = "The room"
[[limit]]
id = "walk"
name = "Longest walk out"
measure = "walk_m"
args = {way_mm = 1000, one_blocked = %s}
at_most = 15
basis = "assumed"
tied_to = "IBC 2021, Table 1017.2: shorter"
why = "People get out in time"
ask = "architect"
[[goal]]
id = "pods"
name = "Pods"
measure = "areas"
args = {name = "Pod *"}
want = "most"
[[goal]]
id = "open"
name = "Open floor"
measure = "open_floor_m2"
args = {shortest_side_mm = 2000}
want = "most"
"""


def test_a_rule_file_judges_a_layout_without_cables():
    at = two_doors()
    at.spaces += [Space("eda", f"Pod {n}", rect(0, 0, 10, 10)) for n in (1, 2)]
    at.spaces.append(Space("mda", "MDA A", rect(0, 0, 10, 10)))
    good = loads(RULES % "false").judge(at)
    assert good.ok
    assert good.limits == {"walk": 12.5}
    assert good.goals == {"pods": 2, "open": 14 * 6}
    bad = loads(RULES % "true").judge(at)
    assert [p.message for p in bad.problems] == [
        "Longest walk out is 22 m; the limit is at most 15 m. To change it, ask: architect."
    ]


def test_a_rule_says_what_it_could_not_measure():
    at = two_doors()
    cables = RULES.replace('"open_floor_m2"', '"tray_fill_pct"').replace(
        "args = {shortest_side_mm = 2000}\n", ""
    )
    with pytest.raises(RuleError, match="open: tray_fill_pct measures the cables in a tray study"):
        loads(cables % "false").judge(at)
    at.place(Rack(CABINET.rack_type, name="B1"), 12_000, 100, facing="north")
    with pytest.raises(RuleError, match="walk: walk_m: no walk reaches the front of B1"):
        loads(RULES % "false").judge(at)
