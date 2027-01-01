"""Rows around a room's columns (the test catalog of #994: E1 to E8 and E11, for the rows)."""

import dataclasses
import itertools
import random

import pytest

from ictdesign.planning.floor.rows import (
    Door,
    Room,
    Row,
    RowPlan,
    Spacing,
    fit_lines,
    fit_rows,
    row_plans,
)
from ictdesign.planning.floor.rules import RuleError, loads
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

SIZES = Spacing((1829, 2440), (1830, 3050), (10, 26))
DEPTH, WIDE = 1070, 600
FOUR = 2 * 1200 + 4 * DEPTH + 3 * 1829  # four lines, their aisles and a way along each wall


def hall():
    """The 122.25 by 68.91 m test building: 66 columns on 12.192 by 13.716 m bays, and
    the doors of its end walls."""
    xs = [165, *(165 + 12192 * i for i in range(1, 10)), 122085]
    ys = [165, *(165 + 13716 * i for i in range(1, 5)), 68745]
    columns = tuple(sorted((x - 165, y - 165, x + 165, y + 165) for x in xs for y in ys))
    doors = [Door(f"D{i}", (y - 914, y + 914), True)
             for i, y in enumerate((1500, 20739, 48171, 67410), 1)]  # fmt: skip
    return Room(122_250, 68_910, columns, tuple(doors))


# --- checked on its own, straight from the rules ---


def broken(plan):
    """Every rule the plan breaks, from its boxes alone."""
    r, s, out = plan.room, plan.spacing, []
    boxes = [(n, b) for n, _, _, b in plan.positions()]

    def beside(a, b, lo, hi):
        return any(lo < d and hi > c and max(c - lo, hi - d) < b for c, d in a)

    across = {(c[1], c[3]) for c in r.columns}
    # the floor of a line: its cabinets, and what is kept behind them for rear doors
    y = [0, *(v for x in plan.lines for v in (x.y_mm - s.behind_mm * (x.front > 0),
              x.y_mm + s.cabinet_mm[1] + s.behind_mm * (x.front < 0))), r.width_mm]  # fmt: skip
    aisles = list(zip(y[::2], y[1::2], strict=True))
    for i, (a, b) in enumerate(aisles):
        end = i in (0, len(aisles) - 1)
        if b - a < s.wall_mm if end else not s.aisle_mm[0] <= b - a <= s.aisle_mm[1]:
            out.append("aisle width")
        if beside(across, s.beside_column_mm, a, b):
            out.append("beside a column")
    wide, depth = s.cabinet_mm
    x = [0, *(v for q in plan.rows for v in (q.x_mm, q.x_mm + q.cabinets * wide)), r.length_mm]
    corridors = list(zip(x[::2], x[1::2], strict=True))
    for i, (a, b) in enumerate(corridors):
        end = i in (0, len(corridors) - 1)
        if b - a < s.wall_mm if end else not s.corridor_mm[0] <= b - a <= s.corridor_mm[1]:
            out.append("corridor width")
        # a way through it: a strip as wide as it has to be, from its own side or off a column's
        need = s.wall_mm if end else s.corridor_mm[0]
        if not any(a <= t and t + need <= b and not any(c[0] < t + need and c[2] > t
                                                        for c in r.columns)
                   for t in (a, *(c[2] for c in r.columns))):  # fmt: skip
            out.append("corridor shut")
    if any(p.front == q.front for p, q in itertools.pairwise(plan.lines)):
        out.append("facing")
    for d in r.doors:
        for _, (x0, y0, x1, y1) in boxes:
            lo, hi = (y0, y1) if d.at_row_ends else (x0, x1)
            if lo < d.span_mm[1] and hi > d.span_mm[0]:
                out.append(f"{d.name} blocked")
    for x0, y0, x1, y1 in r.columns:
        for _, (a, b, c, d) in boxes:
            if (a < x1 + s.column_gap_mm and c > x0 - s.column_gap_mm
                    and b < y1 + s.door_swing_mm and d > y0 - s.door_swing_mm):  # fmt: skip
                out.append("column at a cabinet")
        for q in plan.lines:
            near, far = s.tray_mm
            t = ((q.y_mm + near, q.y_mm + far) if q.front < 0
                 else (q.y_mm + depth - far, q.y_mm + depth - near))  # fmt: skip
            if t[0] - s.tray_gap_mm < y1 and t[1] + s.tray_gap_mm > y0:
                out.append("column in a tray")
    return sorted(set(out))


# --- E1 to E6 ---


def test_e1_four_lines_fit_to_the_millimeter():
    assert [len(x) for x in fit_lines(Room(20_000, FOUR), SIZES)] == [4]
    assert [len(x) for x in fit_lines(Room(20_000, FOUR - 1), SIZES)] == [3]
    lines = fit_lines(Room(20_000, FOUR), SIZES)[0]
    assert [x.y_mm for x in lines] == [1200, 4099, 6998, 9897]
    assert [x.front for x in lines] in ([-1, 1, -1, 1], [1, -1, 1, -1])


def test_e2_a_column_takes_only_the_positions_it_covers():
    """By hand: one line, its row from 1,200 mm. A 400 mm column at 7,900 stands in positions 11
    (7,800 to 8,400), with 25 mm to spare on the near side, and reaches 8,300."""
    depth = 2 * 1200 + DEPTH
    for x0, x1, lost in ((7900, 8300, 1), (7900, 8380, 2), (7800, 8300, 2), (7825, 8375, 1)):
        # behind the cabinets, clear of the tray over their fronts
        room = Room(18_000, depth, ((x0, 2100, x1, 2250),))
        ((line,),) = fit_lines(room, SIZES)
        plan = RowPlan(room, SIZES, (line,), (Row(1200, 26),))
        assert plan.lost == lost, (x0, x1)
        assert broken(plan) == []
        assert row_plans(room, SIZES)[0].cabinets == 26 - lost


def test_e3_an_aisle_keeps_the_way_beside_a_column():
    """By hand: a column stands clear of both doors' swing in the first aisle that can take it,
    with 1,200 mm on its far side."""
    s = Spacing((1829, 3000), (1830, 3050), (10, 26))
    first = 1200 + DEPTH
    column = (9000, first + 610, 9300, first + 910)
    wide = first + 910 + 1200 + DEPTH + 1200  # exactly two lines around it
    assert [len(x) for x in fit_lines(Room(20_000, wide, (column,)), s)] == [2]
    one = fit_lines(Room(20_000, wide - 1, (column,)), s)
    assert all(not x.touched for x in fit_lines(Room(20_000, wide, (column,)), s)[0])
    assert len(one[0]) == 1


def test_e4_no_line_stands_where_a_column_is_in_its_trays_path():
    """A line's tray runs 100 to 710 mm behind its fronts: with 50 mm to spare, a column may stand
    behind it from 760 mm on, whichever way the line faces."""
    depth = 2 * 1200 + DEPTH
    for y0, fronts in ((1200 + 760, {-1}), (1200 + 759, set())):
        room = Room(18_000, depth, ((8000, y0, 8300, y0 + 100),))
        assert {x[0].front for x in fit_lines(room, SIZES)} == fronts


def test_e5_a_row_past_the_longest_is_split():
    ends = 2 * 1200
    room = Room(ends + 26 * WIDE, FOUR)
    assert [r.cabinets for r in fit_rows(room, SIZES)] == [26]
    longer = Room(ends + 27 * WIDE + 1830, FOUR)
    rows = fit_rows(longer, SIZES)
    assert sum(r.cabinets for r in rows) == 27
    assert max(r.cabinets for r in rows) <= 26


@pytest.mark.parametrize("y", [1500, 5000, 9000])
def test_e6_every_door_opens_onto_an_aisle_or_a_corridor(y):
    ends = Door("Exit", (y - 600, y + 600), True)
    side = Door("Way in", (12_000, 13_800), False)
    plan = row_plans(Room(40_000, 17_000, doors=(ends, side)), SIZES)[0]
    assert broken(plan) == []


def test_a_door_wider_than_any_aisle_leaves_no_line_in_front_of_it():
    room = Room(20_000, FOUR, doors=(Door("Dock", (3000, 7000), True),))
    assert max(len(x) for x in fit_lines(room, SIZES)) == 1


# --- E7: every layout tried ---

SMALL = Spacing((2, 3), (2, 4), (2, 4), beside_column_mm=2, wall_mm=1, door_swing_mm=1,
                column_gap_mm=0, tray_mm=(0, 2), tray_gap_mm=0, cabinet_mm=(2, 3))  # fmt: skip


def small_room(rng):
    length, width = rng.randint(8, 24), rng.randint(5, 24)
    columns = []
    for _ in range(rng.randint(0, 3)):
        x, y = rng.randint(0, length - 1), rng.randint(0, width - 1)
        columns.append((x, y, min(length, x + rng.randint(1, 2)), min(width, y + 1)))
    doors = []
    for at_ends, side in ((True, width), (False, length)):
        if rng.random() < 0.4:
            a = rng.randint(0, side - 2)
            doors.append(Door("D", (a, a + 2), at_ends))
    return Room(length, width, tuple(sorted(set(columns))), tuple(doors))


def every_way_across(room, s):
    """The most lines for each number touched, by trying every place."""
    depth, best = s.cabinet_mm[1], {}
    deep = depth + s.behind_mm  # a line's floor, its cabinets at the front of it
    bands = {(c[1], c[3]) for c in room.columns}
    merged = []
    for a, b in sorted(bands):
        if merged and a < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))

    def aisle(a, b):
        return all(d <= a or c >= b or max(c - a, b - d) >= s.beside_column_mm for c, d in merged)

    def stands(at, front):
        y = at + s.behind_mm * (front > 0)
        for d in room.doors:
            if d.at_row_ends and at < d.span_mm[1] and at + deep > d.span_mm[0]:
                return None
        lo, hi = s.tray_mm if front < 0 else (depth - s.tray_mm[1], depth - s.tray_mm[0])
        if any(a < y + hi and b > y + lo for a, b in merged):
            return None
        return any(a < at + deep + s.door_swing_mm and b > at - s.door_swing_mm for a, b in merged)

    def walk(n, hits, end, front):
        if n and room.width_mm - end >= s.wall_mm and aisle(end, room.width_mm):
            best[hits] = max(best.get(hits, 0), n)
        first = range(s.wall_mm, room.width_mm)
        for y in first if not n else range(end + s.aisle_mm[0], end + s.aisle_mm[1] + 1):
            if y + deep <= room.width_mm and aisle(end, y):
                for f in (-1, 1) if not n else (-front,):
                    touched = stands(y, f)
                    if touched is not None:
                        walk(n + 1, hits + touched, y + deep, f)

    walk(0, 0, 0, 0)
    out, most = [], 0
    for hits in sorted(best):
        if best[hits] > most:
            most = best[hits]
            out.append((hits, most))
    return out


def every_way_along(room, s, clean, touched, pairs):
    """The most cabinets, by trying every row."""
    wide, columns = s.cabinet_mm[0], {(c[0], c[2]) for c in room.columns}
    best = 0

    def strip(a, b, least):
        cuts = sorted({(max(a, c), min(b, d)) for c, d in columns if c < b and d > a})
        at, most = a, 0
        for c, d in cuts:
            most, at = max(most, c - at), max(at, d)
        return max(most, b - at) >= least

    def walk(n, total, end):
        nonlocal best
        if n and strip(end, room.length_mm, s.wall_mm) and not (pairs and n % 2):
            best = max(best, total)
        some = (range(s.wall_mm, room.length_mm) if not n
                else range(end + s.corridor_mm[0], end + s.corridor_mm[1] + 1))  # fmt: skip
        for x in some:
            if not strip(end, x, s.corridor_mm[0] if n else s.wall_mm):
                continue
            for k in range(s.row_cabinets[0], s.row_cabinets[1] + 1):
                to = x + k * wide
                if to > room.length_mm or any(
                    not d.at_row_ends and x < d.span_mm[1] and to > d.span_mm[0] for d in room.doors
                ):
                    break
                free = sum(all(b <= x + i * wide or a >= x + (i + 1) * wide for a, b in columns)
                           for i in range(k))  # fmt: skip
                walk(n + 1, total + clean * k + touched * free, to)

    walk(0, 0, 0)
    return best


@pytest.mark.parametrize("seed", range(60))
def test_e7_no_way_across_or_along_a_small_room_is_better(seed):
    rng = random.Random(seed)
    room = small_room(rng)
    found = fit_lines(room, SMALL)
    assert [(sum(x.touched for x in p), len(p)) for p in found] == every_way_across(room, SMALL)
    for clean, touched, pairs in ((1, 0, False), (2, 3, False), (1, 1, True)):
        rows = fit_rows(room, SMALL, clean=clean, touched=touched, pairs=pairs)
        columns = [(a, c) for a, _, c, _ in room.columns]
        got = sum(clean * r.cabinets + touched * sum(
            all(b <= r.x_mm + 2 * i or a >= r.x_mm + 2 * i + 2 for a, b in columns)
            for i in range(r.cabinets)) for r in rows)  # fmt: skip
        assert got == every_way_along(room, SMALL, clean, touched, pairs)
        assert not pairs or len(rows) % 2 == 0


@pytest.mark.parametrize("seed", range(60))
@pytest.mark.parametrize("behind", [1, 2])
def test_e7_nor_with_floor_kept_behind_every_line(seed, behind):
    """The same for rows with rear-door coolers (#937)."""
    room, sizes = small_room(random.Random(seed)), dataclasses.replace(SMALL, behind_mm=behind)
    found = fit_lines(room, sizes)
    assert [(sum(x.touched for x in p), len(p)) for p in found] == every_way_across(room, sizes)


# --- E8, E10, E11 and E13, as far as rows go ---


@pytest.mark.parametrize(
    ("name", "looser"),
    [("aisle_mm", (1676, 2440)), ("aisle_mm", (1829, 3050)), ("beside_column_mm", 915),
     ("tray_gap_mm", 25), ("wall_mm", 1000), ("door_swing_mm", 500)],
)  # fmt: skip
def test_e8_a_looser_rule_never_gives_fewer_lines(name, looser):
    room, more = hall(), dataclasses.replace(SIZES, **{name: looser})
    tight = {sum(x.touched for x in p): len(p) for p in fit_lines(room, SIZES)}
    loose = {sum(x.touched for x in p): len(p) for p in fit_lines(room, more)}
    for hits, n in tight.items():
        assert max(m for h, m in loose.items() if h <= hits) >= n


def test_the_test_building_holds_21_lines_and_every_rule():
    room = hall()
    plans = row_plans(room, SIZES)
    assert [(len(p.lines), sum(x.touched for x in p.lines)) for p in plans] == [(21, 1), (20, 0)]
    for p in plans:
        assert broken(p) == []
    assert plans == row_plans(room, SIZES)
    assert plans[0].cabinets == len(plans[0].lines) * sum(
        r.cabinets for r in plans[0].rows) - plans[0].lost  # fmt: skip


def test_rows_can_be_counted_in_whole_units():
    """A row of 26 is worth no more than one of 20 when cabinets come in tens."""
    room = Room(2 * 1200 + 40 * WIDE + 1830, FOUR)
    rows = fit_rows(room, SIZES, worth=lambda k: k // 10, pairs=True)
    assert sum(r.cabinets // 10 for r in rows) == 4
    assert len(rows) == 2


def test_a_room_too_small_has_no_plan():
    assert row_plans(Room(20_000, 2 * 1200 + DEPTH - 1), SIZES) == []
    assert row_plans(Room(2 * 1200 + 10 * WIDE - 1, FOUR), SIZES) == []
    assert row_plans(Room(20_000, FOUR, ((0, 0, 20_000, FOUR),)), SIZES) == []


# --- the room and the sizes ---


def test_a_room_comes_from_a_layout_either_way_round():
    """Off the origin, with a beam overhead that is not in the way."""
    floor = Floor("Hall", rect(1000, 2000, 30_000, 15_000), [
        Keepout("C1", rect(11_000.4, 7000, 300, 400), "column"),
        Keepout("West", rect(900, 4000, 200, 1200), "door"),
        Keepout("North", rect(9000, 1900, 1800, 100), "door"),
        Keepout("Beam", rect(1000, 7000, 30_000, 300), "beam", 5000)])  # fmt: skip
    r = Room.of(Layout(floor))
    assert (r.length_mm, r.width_mm) == (30_000, 15_000)
    assert r.columns == ((10_000, 5000, 10_301, 5400),)
    assert r.doors == (Door("North", (8000, 9800), False), Door("West", (2000, 3200), True))
    t = Room.of(Layout(floor), "y")
    assert (t.length_mm, t.width_mm) == (15_000, 30_000)
    assert t.columns == ((5000, 10_000, 5400, 10_301),)
    assert t.doors == (Door("West", (2000, 3200), False), Door("North", (8000, 9800), True))
    assert t.in_building(t.columns[0]) == r.in_building(r.columns[0]) == (
        11_000, 7000, 11_301, 7400)  # fmt: skip


def test_the_plan_places_racks_on_the_layout():
    """Each row's fronts face its line's way, whichever way the rows run, and no rack stands on a
    column or on another rack."""
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="Cabinet")
    column = Keepout("C1", rect(11_000, 7000, 300, 400), "column")
    layout = Layout(Floor("Hall", rect(1000, 2000, 30_000, 15_000), [column]))
    for axis, faces in (("x", {-1: "north", 1: "south"}), ("y", {-1: "west", 1: "east"})):
        plan = row_plans(Room.of(layout, axis), SIZES)[0]
        placed = plan.place(layout, rack)
        assert not layout.racks
        assert len(placed.racks) == plan.cabinets
        assert len({r.group.slug for r in placed.racks}) == len(plan.lines) * len(plan.rows)
        for r in placed.racks:
            line = plan.lines[(int(r.group.slug[4:]) - 1) // len(plan.rows)]
            assert r.facing == faces[line.front]
        assert not [p for p in placed.check() if p.kind in ("floor", "keepout", "overlap")]
    with pytest.raises(RuleError, match="cabinets of 600 by 1070 mm; Wide is 800"):
        plan.place(layout, Rack(rack_type("generic-cabinet-45u-800x1200"), name="Wide"))


def test_a_room_whose_walls_cross_and_rows_along_neither_side_are_refused():
    crossed = ((0, 0), (9000, 0), (9000, 5000), (5000, -2000), (0, 9000))
    with pytest.raises(RuleError, match="meets the wall"):
        Room.of(Layout(Floor("L", crossed)))
    with pytest.raises(RuleError, match="Rows run along"):
        Room.of(Layout(Floor("R", rect(0, 0, 9000, 9000))), "z")


def rule(i, value, unit="mm"):
    return (f'[[setting]]\nid = "{i}"\nname = "N"\nvalue = {value}\nunit = "{unit}"\n'
            'basis = "assumed"\ntied_to = "A code"\nwhy = "W"\nask = "owner"\n')  # fmt: skip


HEAD = 'format = "ictdesign.layout-rules"\nschema = 1\nname = "T"\n'
NEEDED = "".join(rule(*x) for x in (
    ("aisle-min", 1829), ("aisle-max", 2440), ("corridor-min", 1830), ("corridor-max", 3050),
    ("row-min", 10, "cabinets"), ("row-max", 26, "cabinets")))  # fmt: skip


def test_the_sizes_come_from_a_rule_file():
    assert Spacing.of(loads(HEAD + NEEDED)) == SIZES
    s = Spacing.of(loads(HEAD + NEEDED + rule("beside-column", 915) + rule("paint", 3)))
    assert s.beside_column_mm == 915


def test_sizes_that_cannot_be_used_are_all_named():
    text = (
        rule("aisle-min", 6, "ft") + rule("aisle-max", "[1, 2]") + rule("row-min", 10.5, "cabinets")
    )
    with pytest.raises(RuleError) as e:
        Spacing.of(loads(HEAD + text))
    said = str(e.value)
    for part in ("row-max: missing", "aisle-min: give it in mm, not ft",
                 "aisle-max: give one whole number", "row-min: give one whole number"):  # fmt: skip
        assert part in said
    with pytest.raises(RuleError, match="aisle_mm: 3 to 2 is not a range"):
        Spacing((3, 2), (1, 2), (1, 2))
    with pytest.raises(RuleError, match="have a size"):
        Spacing((1, 2), (1, 2), (0, 2))
