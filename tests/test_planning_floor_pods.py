"""Pods, MDAs and trays on fitted rows (the test catalog of #994: E7, E10, E11, E14 and E16, for
what is placed; the fill of the trays comes with the search)."""

import dataclasses
import itertools
import math
import random
from collections import Counter

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Text, text_width
from ictdesign.draw.parts import leaf_shapes
from ictdesign.pathways.components import check_fittings, check_waterfalls, components
from ictdesign.planning.floor.mirror import mirror_room, row_plans_for_both
from ictdesign.planning.floor.overhead import check_overhead
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import (
    FloorTrays,
    PodRacks,
    PodTrays,
    TraySizes,
    _cross_places,
    _deal,
    pod_plans,
)
from ictdesign.planning.floor.rows import Door, Line, Room, Row, RowPlan, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.routing.graph import build
from ictdesign.routing.search import shortest
from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

from .test_planning_floor_rows import SIZES, broken, hall

CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"))
GB200 = PodRacks(("LEAF", "SPINE", *(f"R{i}" for i in range(1, 9))), 12, (("CORE", 8), ("ETH", 4)))
SMALL = PodRacks(("NET", "R1", "R2", "R3", "R4"), 8, (("SPINE", 4),), mda=8)
TRAYS = PodTrays()


def small_room(columns=(), doors=()):
    return Room(50_000, 26_000, tuple(columns), tuple(doors))


def small_plan():
    column = [(x, 12_800, x + 400, 13_200) for x in (12_300, 24_800, 37_300)]
    rows = row_plans(small_room(column), SIZES, pairs=True, worth=SMALL.worth)[0]
    return pod_plans(rows, SMALL)[0]


# --- checked on its own, straight from the rules ---


def wrong(plan):
    """Everything wrong with a pod plan, from its boxes and trays alone, along x and y."""
    assert not plan.rows.room.turned
    assert plan.rows.room.origin_mm == (0, 0)
    out = [f"rows: {x}" for x in broken(plan.rows)]
    racks, cabinets = plan.racks, plan.cabinets()
    where = {(n, r, i): box for n, r, i, box in plan.rows.positions()}
    seen = Counter((c.line, c.row, c.place) for c in cabinets)
    out += [f"{c.name} is not at a position" for c in cabinets
            if where.get((c.line, c.row, c.place)) != c.box]  # fmt: skip
    if max(seen.values()) > 1 or len({c.name for c in cabinets}) < len(cabinets):
        out.append("used twice")
    whole = Counter(dict.fromkeys(racks.su, racks.sus)) + Counter(dict(racks.network))
    for p in plan.pods:
        mine = [c for c in cabinets if c.pod == p.number]
        if Counter(c.kind for c in mine) != whole:
            out.append(f"pod {p.number} is not whole")
        if {c.line for c in mine} - set(p.lines) or {c.row // 2 for c in mine} != {p.corridor}:
            out.append(f"pod {p.number} is out of its lines")
        for su in range(1, racks.sus + 1):
            at = sorted((c.line, c.row, c.place) for c in mine if c.su == su)
            row = sorted(k for k in where if k[:2] == at[0][:2])
            first = row.index(at[0])
            if row[first : first + len(at)] != at:
                out.append(f"pod {p.number} SU {su} is not side by side")
    for m in plan.mdas:
        mine = [c for c in cabinets if c.name.startswith(f"MDA-{m.letter}")]
        if len(mine) != racks.mda or {c.line for c in mine} - set(m.lines):
            out.append(f"MDA {m.letter} is not whole")
        if any(set(m.lines) & set(p.lines) for p in plan.pods if p.corridor == m.corridor):
            out.append(f"MDA {m.letter} shares a line")
    trays = plan.pathways()
    boxes = [w.boxes()[0] for w in trays]
    gap = plan.trays.gap_mm
    for w, (a, b, c, d) in zip(trays, boxes, strict=True):
        # the ends stand on another tray's center, where the fitting is
        if any(x0 < c + gap and x1 > a - gap and y0 < d + gap and y1 > b - gap
               for x0, y0, x1, y1 in plan.rows.room.columns):  # fmt: skip
            out.append(f"a column in {w.name}")
        if w.name.startswith("Cross") and any(q.box[0] < c and q.box[2] > a and q.box[1] < d
                                              and q.box[3] > b for q in cabinets):  # fmt: skip
            out.append(f"{w.name} over a cabinet")
    row_trays = [b for w, b in zip(trays, boxes, strict=True) if w.name.startswith("Row")]
    for q in cabinets:
        if not any(t[0] <= q.box[0] and t[2] >= q.box[2] and t[1] >= q.box[1] and t[3] <= q.box[3]
                   for t in row_trays):  # fmt: skip
            out.append(f"no tray over {q.name}")
    # one network: walk from the first tray to every other
    near, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for j, w in enumerate(trays):
            if j not in near and meet(trays[i].points, w.points):
                near.add(j)
                todo.append(j)
    if len(near) < len(trays):
        out.append("trays not joined")
    for one in trays:  # the trays that meet it, by where they do
        way = 0 if one.points[0][1] == one.points[1][1] else 1
        by = {}
        for w in trays:
            if w is not one and meet(one.points, w.points):
                by.setdefault(w.points[0][way], []).append(w)
        for a, b in itertools.pairwise(sorted(by)):
            u, v = (max(one.width_mm, *(w.width_mm for w in by[k])) for k in (a, b))
            if b - a < u + v:  # wire basket: a sweep of half the width, and half the width
                out.append(f"no room for the fittings on {one.name}")
    return sorted(set(out))


def meet(a, b):
    """Whether two straight trays, one along x and one along y, or end to end, meet."""
    (ax0, ay0), (ax1, ay1) = sorted(a)
    (bx0, by0), (bx1, by1) = sorted(b)
    return ax0 <= bx1 and bx0 <= ax1 and ay0 <= by1 and by0 <= ay1


# --- what is dealt out ---


def test_every_pod_and_mda_is_whole_and_in_its_place():
    plan = small_plan()
    assert wrong(plan) == []
    assert len(plan.pods) == 9
    assert plan.sus == 72
    assert [(m.letter, m.corridor) for m in plan.mdas] == [("A", 0), ("B", 1)]
    assert len(plan.cabinets()) == 9 * SMALL.racks + 2 * 8
    assert plan.open == plan.rows.cabinets - len(plan.cabinets())
    names = [c.name for c in plan.cabinets()]
    assert {"MDA-A-01", "P01-SPINE4", "P06-SU08-R4"} <= set(names)


def test_e13_the_test_building_before_any_cable_is_routed():
    """The prototype's wider search finds 24 pods here; one start finds 23."""
    plans = [pod_plans(r, GB200)[0]
             for r in row_plans(hall(), SIZES, pairs=True, worth=GB200.worth)]  # fmt: skip
    best = max(plans, key=lambda p: len(p.pods))
    assert len(best.pods) == 23
    assert wrong(best) == []


def test_network_racks_stand_beside_the_main_corridor_and_spread_over_the_rows():
    plan = small_plan()
    for p in plan.pods:
        mine = [c for c in plan.cabinets() if c.pod == p.number]
        for row in {(c.line, c.row) for c in mine}:
            kinds = [(abs(c.box[0] - plan.pathways()[0].points[0][0]), c.su) for c in mine
                     if (c.line, c.row) == row]  # fmt: skip
            assert row
            order = [su > 0 for _, su in sorted(kinds)]
            if p.corridor == 0:
                assert order == sorted(order)  # network first, then SUs


def test_kinds_of_network_rack_are_mixed():
    rows = row_plans(hall(), SIZES, pairs=True, worth=GB200.worth)[0]
    pod = [c for c in pod_plans(rows, GB200)[0].cabinets() if c.pod == 1 and not c.su]
    assert [c.kind for c in pod] == ["CORE", "ETH", "CORE"] * 4


def test_e7_no_pod_is_missed():
    """Taking lines in order gives as many pods as the best of every way to cut the lines."""
    r = random.Random(994)
    for _ in range(300):
        racks = PodRacks(("A", "B", "C"), r.randint(1, 5), (("N", r.randint(1, 4)),))
        n = r.randint(1, 9)
        spots = {(i, s): [None] * r.choice((0, 2, 3, 5, 7, 9)) for i in range(n) for s in (0, 1)}

        def holds(lines, spots=spots, racks=racks):
            long = [len(spots[i, s]) for i in lines for s in (0, 1)]
            return sum(k // 3 for k in long) >= racks.sus and sum(long) >= racks.racks

        best = [0]
        for end in range(1, n + 1):
            best.append(max([best[-1], *(best[a] + 1 for a in range(end)
                                         if holds(range(a, end)))]))  # fmt: skip
        assert len(_deal(racks, spots, 0, range(n))) == best[-1]


def test_e10_the_same_rows_give_the_same_plans():
    rows = row_plans(small_room(), SIZES, pairs=True, worth=SMALL.worth)[0]
    assert pod_plans(rows, SMALL) == pod_plans(rows, SMALL, mda_lines=(2, 1, 1))


def test_e11_every_plan_of_random_rooms_keeps_the_rules():
    r, found = random.Random(11), 0
    for _ in range(60):
        size = r.randint(30_000, 60_000), r.randint(14_000, 30_000)
        columns = []
        if r.random() < 0.8:
            px, py = r.randint(8000, 14_000), r.randint(8000, 13_000)
            w = r.choice((300, 400, 600))
            columns = [(x, y, x + w, y + w) for x in range(px, size[0] - 3000, px)
                       for y in range(py, size[1] - 3000, py)]  # fmt: skip
        at = r.randint(0, size[1] - 1800)
        room = Room(*size, tuple(columns), (Door("D", (at, at + 1800), True),))
        racks = PodRacks(("N", "A", "B", "C", "D"), r.randint(2, 8), (("S", r.randint(1, 6)),),
                         mda=r.randint(2, 12), mdas=r.randint(0, 2))  # fmt: skip
        for rows in row_plans(room, SIZES, pairs=True, worth=racks.worth)[:1]:
            try:
                plans = pod_plans(rows, racks, PodTrays(cross_trays=r.randint(1, 2)))
            except RuleError:
                continue
            for plan in plans[:3]:
                found += 1
                assert wrong(plan) == [], (room, racks)
    assert found > 60


# --- trays ---


def two_lines(aisle, columns=(), front=1):
    """Two lines of rows either side of two main corridors, ``aisle`` apart, their rears
    (``front`` 1) or their fronts to the aisle between them."""
    lines = (Line(6000, -front), Line(6000 + 1070 + aisle, front))
    room = Room(35_000, 2 * 6000 + 2 * 1070 + aisle, tuple(columns))
    rows = tuple(Row(x, 10) for x in (1200, 9300, 17_400, 25_500))
    s = dataclasses.replace(SIZES, aisle_mm=(1500, 4000))
    return RowPlan(room, s, lines, rows)


def test_e16_a_cross_tray_over_an_aisle_needs_room_for_its_fittings():
    """By hand: a 30 in basket cross reaches 762 mm from its center, so two of them and 50 mm of
    straight tray take 1,574 mm. Fronts to the aisle, the row trays run 405 mm behind them: two
    times 1,574 less 810 is an aisle of 2,338 mm."""
    assert TRAYS.fittings_mm(TRAYS.cross_in, TRAYS.row_in) == pytest.approx(1574)
    # the way along each wall is 6 m wide, so a tray fits there too: outside the rows
    before, between, after = _cross_places(two_lines(2338, front=-1), TRAYS)
    assert between == pytest.approx(6000 + 1070 + 1169)
    assert before == 3000
    assert after == 2 * 6000 + 2 * 1070 + 2338 - 3000
    assert _cross_places(two_lines(2337, front=-1), TRAYS)[1] is None


def test_e16_a_cross_tray_moves_off_a_column():
    """By hand: rears to a 3 m aisle, its middle at 8,570 mm. A column needs 381 mm of tray and
    50 mm of gap: one that starts 431 mm past the middle leaves the tray there; 1 mm nearer moves
    it 1 mm; and a column outside the backbone trays doesn't matter."""
    middle = 6000 + 1070 + 1500
    assert _cross_places(two_lines(3000), TRAYS)[1] == middle
    for start, at in ((431, middle), (430, middle - 1), (331, middle - 100)):
        column = (20_000, middle + start, 20_300, middle + start + 300)
        assert _cross_places(two_lines(3000, [column]), TRAYS)[1] == at
    assert _cross_places(two_lines(3000, [(200, middle, 500, middle + 300)]), TRAYS)[1] == middle


def test_e16_a_row_crossing_clears_the_columns_and_the_backbones_fittings():
    """By hand: row 2 of pod 1 runs from 9,300 to 15,300 mm, its middle at 12,300, and the
    backbone tray at 8,250. Half a 24 in tray and the gap are 354.8 mm."""
    racks = PodRacks(("A", "B"), 16, (("N", 2),), mdas=0)
    clear = pod_plans(two_lines(3000), racks)[0]
    assert [p.lines for p in clear.pods] == [(0, 1), (0, 1)]
    plan = clear.with_row_crossing(1, 1)
    assert plan.crossings[0].x_mm == 12_300
    assert wrong(plan) == []
    assert clear.crossings == ()
    for start, at in ((355, 12_300), (354, 12_299.2), (0, 12_300 - 354.8)):
        column = (12_300 + start, 8400, 12_300 + start + 400, 8600)
        moved = pod_plans(two_lines(3000, [column]), racks)[0].with_row_crossing(1, 1)
        assert moved.crossings[0].x_mm == pytest.approx(at)
        assert wrong(moved) == []
    # columns all along the row
    wall = [(x, 8400, x + 300, 8600) for x in range(8900, 15_400, 900)]
    with pytest.raises(RuleError, match="no place for a row crossing"):
        pod_plans(two_lines(3000, wall), racks)[0].with_row_crossing(1, 1)


def test_a_row_crossing_is_asked_for_once_and_where_it_makes_sense():
    plan = small_plan()
    long = next(p.number for p in plan.pods if len(p.lines) > 1)
    crossed = plan.with_row_crossing(long, 0)
    with pytest.raises(RuleError, match="already has a row crossing"):
        crossed.with_row_crossing(long, 0)
    with pytest.raises(RuleError, match="no pod 99"):
        plan.with_row_crossing(99, 0)
    with pytest.raises(RuleError, match="no pod 1 with a side 2"):
        plan.with_row_crossing(1, 2)
    one = pod_plans(two_lines(3000), PodRacks(("A",), 5, mdas=0))[0]
    with pytest.raises(RuleError, match="has one line"):
        one.with_row_crossing(1, 0)


def over_rows(columns=(), **trays):
    """The same pods of two lines, with these columns and trays."""
    racks = PodRacks(("A", "B"), 16, (("N", 2),), mdas=0)
    return pod_plans(two_lines(3000, list(columns)), racks, PodTrays(**trays))[0]


def crossing_of(plan):
    return next(w for w in plan.pathways() if "row crossing" in w.name)


def test_e18_a_row_crossing_meets_the_row_trays_unless_asked():
    plan = over_rows()
    assert plan.with_row_crossing(1, 1) == plan.with_row_crossing(1, 1, tray_tier=1)
    assert crossing_of(plan.with_row_crossing(1, 1)).elevation_mm == 2700


def test_e19_one_on_its_own_tray_tier_passes_over_with_no_fitting():
    plan = over_rows().with_row_crossing(1, 1, tray_tier=2)
    w = crossing_of(plan)
    # from the far side of the first row's tray to the far side of the last's
    assert (w.elevation_mm, w.points) == (3000, ((12_300, 6100.2), (12_300, 11_039.8)))
    assert crossing_of(over_rows().with_row_crossing(1, 1, tray_tier=3)).elevation_mm == 3300
    placed = plan.place(open_hall(4500), CABINET)
    assert check_fittings(placed) == []
    level = crossing_of(over_rows().with_row_crossing(1, 1))
    joined = over_rows().with_row_crossing(1, 1).place(open_hall(4500), CABINET)
    fittings = [c for c in components(placed) if c.kind in ("tee", "cross")]
    assert not [c for c in fittings if w.name in (c.pathway, *c.pathways)]
    assert [c for c in components(joined) if level.name in c.pathways]


def test_e20_a_tray_tier_it_cannot_have_is_named():
    with pytest.raises(RuleError, match=r"use tray tier 1: .* tray tier 2 or up"):
        over_rows().with_row_crossing(1, 1, tray_tier=0)
    stacked = over_rows(tier=(TraySizes(2),))
    with pytest.raises(RuleError, match=r"use tray tier 2: .* tray tier 3 or up"):
        stacked.with_row_crossing(1, 1, tray_tier=2)
    w = crossing_of(stacked.with_row_crossing(1, 1, tray_tier=3))
    assert (w.elevation_mm, w.upper) == (3300, ())  # one tray, not a stack
    # 300 mm from tray to tray, less a 41.3 mm strut: a 10 in tray fits and a 12 in one doesn't
    over_rows(row_in=(24, 10)).with_row_crossing(1, 1, tray_tier=2)
    deep = over_rows(row_in=(24, 12))
    with pytest.raises(RuleError, match=r"row trays are 305 mm deep, .* leaves them 259 mm"):
        deep.with_row_crossing(1, 1, tray_tier=2)
    assert crossing_of(deep.with_row_crossing(1, 1, tray_tier=3)).elevation_mm == 3300


def test_e21_it_keeps_50_mm_from_a_column_and_needs_no_room_for_fittings():
    """By hand: half a 24 in tray and the gap are 354.8 mm, as in E16."""
    for start, at in ((355, 12_300), (354, 12_299.2)):
        plan = over_rows([(12_300 + start, 8400, 12_700 + start, 8600)])
        assert plan.with_row_crossing(1, 1, tray_tier=2).crossings[0].x_mm == pytest.approx(at)
    # columns leave only the row's first 800 mm free, too near the backbone tray's fittings
    near = over_rows([(x, 8400, x + 300, 8600) for x in range(10_100, 15_400, 900)])
    got = near.with_row_crossing(1, 1, tray_tier=2).crossings[0].x_mm
    assert got == pytest.approx(10_100 - 354.8)
    with pytest.raises(RuleError, match="fittings are in its way"):
        near.with_row_crossing(1, 1)
    full = over_rows([(x, 8400, x + 300, 8600) for x in range(8900, 15_400, 900)])
    with pytest.raises(RuleError, match="no place for a row crossing"):
        full.with_row_crossing(1, 1, tray_tier=2)


def open_hall(ceiling_mm):
    return Layout(Floor("Hall", rect(0, 0, 35_000, 17_140), ceiling_mm=ceiling_mm))


def test_e22_what_it_hits_is_named():
    plan = over_rows().with_row_crossing(1, 1, tray_tier=2)
    said = [p.message for p in check_overhead(plan.place(open_hall(3200), CABINET))]
    assert any("Pod 1 row crossing B leaves 47.6 mm to the ceiling" in m for m in said)
    across = ((9000, 8500), (15_000, 8500))
    placed = plan.place(open_hall(4500), CABINET)
    placed.pathways.append(Pathway("Busway 1", across, 150, 3050, service="power", depth_mm=100))
    said = [p.message for p in check_overhead(placed)]
    assert any("Busway 1" in m and "Pod 1 row crossing B" in m for m in said)


def test_e23_a_cable_between_two_cabinets_under_it():
    """By hand: a row tray covers its cabinets to 709.8 mm behind their fronts, which leaves
    360.2 mm, so a cable leaves the crossing 889.9 mm behind them, and the two ends are
    5,140 - 2 x 889.9 = 3,360.2 mm apart. Each end sweeps off at half the tray, 304.8 mm, falls
    over a 101.6 mm waterfall and drops the rest of 1,000 mm."""
    plan = over_rows().with_row_crossing(1, 1, tray_tier=2)
    placed = plan.place(open_hall(4500), CABINET)
    under = [r.rack.name for r in placed.racks if abs(r.x_mm - 12_300) < 300]
    graph = build(placed)
    route = shortest(graph, *(f"rack:{n}" for n in under))
    end = (304.8 + 101.6) * math.pi / 2 + 1000 - 101.6
    assert len(under) == 2
    assert route.length_mm == pytest.approx(3360.2 - 2 * 304.8 + 2 * end, abs=3)
    name = crossing_of(plan).name
    assert {e.pathway for e in route.edges} == {name}
    of = {n for e in graph.edges if e.pathway == name for n in (e.a, e.b)}
    others = {n for e in graph.edges if e.pathway != name for n in (e.a, e.b)}
    assert of & others  # the cabinets under it, and nothing else
    assert all(n.startswith("rack:") and "@" not in n for n in of & others)
    # both cabinets either side of it, in both rows, whichever tray comes first in the layout
    for ways in (placed.pathways, placed.pathways[::-1]):
        drawn = components(dataclasses.replace(placed, pathways=ways))
        falls = [c for c in drawn if c.kind == "waterfall" and c.pathway == name]
        assert sorted((*c.points[0][:2], c.width_mm) for c in falls) == [
            (11_995.2, 6889.9, 300), (11_995.2, 10_250.1, 300),
            (12_604.8, 6889.9, 300), (12_604.8, 10_250.1, 300)]  # fmt: skip


def test_e20_row_trays_too_wide_for_its_cables_to_come_down():
    """By hand: a tray in the middle of a 1,070 mm cabinet leaves
    and 115.9 mm at 33 in; 36 in leaves 77.8 mm, and its cables need 100 mm."""
    rows = two_lines(3000)
    rows = dataclasses.replace(rows, spacing=dataclasses.replace(rows.spacing, tray_mm=(10, 1060)))
    racks = PodRacks(("A", "B"), 16, (("N", 2),), mdas=0)
    plans = {w: pod_plans(rows, racks, PodTrays(row_in=(w, 6)))[0] for w in (33, 36)}
    assert plans[33].with_row_crossing(1, 1, tray_tier=2).crossings
    with pytest.raises(RuleError, match=r"36 in wide leave 78 mm .* need 100 mm"):
        plans[36].with_row_crossing(1, 1, tray_tier=2)


def test_one_main_corridor_needs_no_cross_tray():
    racks = PodRacks(("NET", "R1", "R2", "R3"), 8, (("SPINE", 4),), mda=4, mdas=1)
    rows = row_plans(Room(20_000, 20_000), SIZES, pairs=True, worth=racks.worth)[0]
    plan = pod_plans(rows, racks)[0]
    assert plan.cross_mm == ()
    assert wrong(plan) == []


# --- as a layout ---


def test_the_layout_passes_the_librarys_own_checks():
    plan = small_plan().with_row_crossing(1, 0)
    room = plan.rows.room
    keep = [Keepout(f"C{i}", rect(a, b, c - a, d - b), "column")
            for i, (a, b, c, d) in enumerate(room.columns)]  # fmt: skip
    hall = Layout(
        Floor("Hall 1", rect(0, 0, 50_000, 26_000), keep, ceiling_mm=4000),
        [Space("computer-room", "Hall 1", rect(0, 0, 50_000, 26_000))],
    )
    placed = plan.place(hall, CABINET)
    assert hall.racks == [] == hall.pathways
    assert len(placed.racks) == len(plan.cabinets())
    kinds = Counter(p.kind for p in placed.check())
    assert set(kinds) <= {"alignment"}  # rows with open positions end short of their neighbors
    assert check_fittings(placed) == []
    assert check_waterfalls(placed) == []
    assert [s.name for s in placed.spaces] == [
        "Hall 1", "MDA A", "MDA B", *(f"Pod {i}" for i in range(1, 10))]  # fmt: skip
    assert all(p.space.holds(p.box_mm) for p in placed.racks)
    assert {p.role.name for p in placed.racks} == {"MDA", "Network", "Scalable unit"}

    # and a cable gets from the last pod to the first MDA over the trays
    trunk = TrayAssembly("Trunk", CableLine.of("cat6a", 1))
    route = TrayRoute("T", "P09-SPINE1", "MDA-A-01")
    study = tray_study(placed, [trunk], [route], [Load("Trunk", "T", 12)])
    assert not study.problems()
    assert max(f.fill_pct for f in study.fills()) > 0


def test_names_and_sizes_are_checked():
    plan = small_plan()
    hall = Layout(Floor("Hall 1", rect(0, 0, 50_000, 26_000)))
    placed = plan.place(hall, CABINET, prefix="H1 ")
    assert placed.racks[0].rack.name == "H1 MDA-A-01"
    with pytest.raises(RuleError, match="pass a prefix"):
        plan.place(placed, CABINET, prefix="H1 ")
    assert len(plan.place(placed, CABINET, prefix="H2 ").racks) == 2 * len(placed.racks)
    with pytest.raises(RuleError, match="600 by 1070 mm"):
        plan.place(hall, Rack(rack_type("generic-cabinet-45u-800x1200")))


def test_rows_along_y_come_out_the_same():
    """The same room on its side, elsewhere in the building: the same plan, turned."""
    columns = [(24_800, 12_800, 25_200, 13_200)]

    def layout(turned):
        def r(a, b, c, d):
            a, b, c, d = (b, a, d, c) if turned else (a, b, c, d)
            return rect(a + 1000, b + 2000, c - a, d - b)

        keep = [Keepout("C", r(*c), "column") for c in columns]
        return Layout(Floor("Hall", r(0, 0, 50_000, 26_000), keep))

    placed = []
    for turned in (False, True):
        room = Room.of(layout(turned), "y" if turned else "x")
        rows = row_plans(room, SIZES, pairs=True, worth=SMALL.worth)[0]
        placed.append(pod_plans(rows, SMALL)[0].place(layout(turned), CABINET))
        assert not [p for p in placed[-1].check() if p.kind in ("floor", "keepout", "overlap")]
        assert all(p.space.holds(p.box_mm) for p in placed[-1].racks)
    one, two = placed
    assert [(p.x_mm - 1000, p.y_mm - 2000) for p in one.racks] == [
        (p.y_mm - 2000, p.x_mm - 1000) for p in two.racks]  # fmt: skip
    assert [w.name for w in one.pathways] == [w.name for w in two.pathways]


def test_a_mirrored_hall_gets_the_mirror_image():
    """Pods, MDAs, cabinets and trays all at their mirror places, with the same names."""
    one = small_room([(12_300, 12_800, 12_700, 13_200)], [Door("In", (800, 2600), True)])
    for axis, size, k in (("x", 50_000, 0), ("y", 26_000, 1)):
        two = mirror_room(one, axis)
        first, second = (pod_plans(r, SMALL)[0] for r in row_plans_for_both(
            one, two, SIZES, axis, pairs=True, worth=SMALL.worth)[0])  # fmt: skip
        assert first.pods == second.pods
        assert first.mdas == second.mdas
        assert wrong(first) == [] == wrong(second)
        for a, b in zip(first.cabinets(), second.cabinets(), strict=True):
            assert a.name == b.name
            assert b.box[k] == size - a.box[k + 2]
            assert b.box[1 - k] == a.box[1 - k]
        for v, w in zip(first.pathways(), second.pathways(), strict=True):
            assert v.name == w.name
            assert {p[k] for p in w.points} == {size - p[k] for p in v.points}


# --- when nothing fits ---


def test_e14_it_says_why_nothing_fits():
    rows = row_plans(small_room(), SIZES, pairs=True, worth=SMALL.worth)[0]
    cases = [
        (dataclasses.replace(SMALL, mda=200), {}, "positions for an MDA"),
        (dataclasses.replace(SMALL, sus=400), {}, "No main corridor holds a pod: it takes 400 SUs"),
        (dataclasses.replace(SMALL, su=tuple(map(str, range(40)))), {}, "holds a pod"),
        (dataclasses.replace(SMALL, mdas=5), {}, "5 MDAs need a main corridor each"),
        (SMALL, {"cross_in": (60, 6), "backbone_in": (60, 6)}, "room for a cross tray 60 in"),
        (SMALL, {"row_in": (36, 6)}, "row tray 36 in wide is wider than the 610 mm"),
    ]
    for racks, trays, said in cases:
        with pytest.raises(RuleError, match=said):
            pod_plans(rows, racks, PodTrays(**trays))
    odd = RowPlan(rows.room, SIZES, rows.lines, rows.rows[:3])
    with pytest.raises(RuleError, match="has 3 rows a line"):
        pod_plans(odd, SMALL)


@pytest.mark.parametrize(
    "bad",
    [
        {"su": ()},
        {"sus": 0},
        {"su": ("A", "A")},
        {"network": (("S", 1), ("S", 2))},
        {"network": (("S", 0),)},
        {"mdas": -1},
        {"mda": 0},
    ],
)
def test_a_pod_that_makes_no_sense_is_refused(bad):
    with pytest.raises(RuleError):
        dataclasses.replace(SMALL, **bad)
    with pytest.raises(RuleError):
        PodTrays(cross_trays=3)


def test_a_whole_su_is_worth_more_than_loose_positions():
    assert GB200.worth(10) > GB200.worth(9)
    assert GB200.worth(20) > GB200.worth(19)
    assert GB200.worth(26) == pytest.approx(2.48)


def test_a_trays_tag_stays_clear_of_the_pods_and_rows_names():
    """A row tray's tag at the west end would cover the name of the pod in that corner, and the
    first place clear of that may cover the row's own name."""
    placed = small_plan().place(Layout(Floor("H", rect(0, 0, 50_000, 26_000))), CABINET)
    d = floor_plan(placed, clearances=False, problems=False)

    def box(t):
        long = text_width(t.text, t.size)
        x = t.x - long if t.anchor == "end" else t.x
        return x, t.y - t.size / 2, x + long, t.y + t.size / 2

    texts = [x for x, _ in leaf_shapes(d.items) if isinstance(x, Text)]
    tags = [x for x in texts if x.text.startswith("Row") and "AFF" in x.text]
    names = [x for x in texts if "Pod " in x.text or (x.text.startswith("Row") and x not in tags)]
    assert len(tags) == sum(w.name.startswith("Row") for w in placed.pathways)
    assert len(names) == 9 + len({p.group.name for p in placed.racks})
    for n, t in itertools.product(names, tags):
        a, b = box(n), box(t)
        assert not (a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]), (n.text, t.text)


# --- two backbone trays over each main corridor (#1189) ---


TWO = PodTrays(backbone_in=(24, 6), cross_in=(24, 6), backbone_trays=2)


def test_two_backbone_trays_run_along_the_sides_of_a_main_corridor():
    column = [(x, 12_800, x + 400, 13_200) for x in (12_300, 24_800, 37_300)]
    plan = fit_pods(small_room(column), SIZES, SMALL, TWO).best
    assert wrong(plan) == []
    at = plan.tray_lines(TWO)
    spans = [(r.x_mm, r.x_mm + SIZES.long_mm(r.cabinets)) for r in plan.rows.rows]
    for m, (a, b) in enumerate(zip(at.corridors, at.second, strict=True)):
        start, end = spans[2 * m][1], spans[2 * m + 1][0]
        assert end - start >= TWO.main_corridor_mm
        # by hand: a 24 in basket cross reaches half its width and a sweep of as much
        assert (a - start, end - b) == pytest.approx((609.6, 609.6))
        assert b - a >= 2 * 609.6 + TWO.straight_mm
    names = [w.name for w in plan.pathways()]
    assert {"Corridor 1 backbone tray A", "Corridor 1 backbone tray B"} <= set(names)
    # the cross trays are either side of every pod's lines
    used = [plan.rows.lines[n].y_mm for a in (*plan.pods, *plan.mdas) for n in a.lines]
    assert min(plan.cross_mm) < min(used)
    assert max(plan.cross_mm) > max(used)


def test_two_backbone_trays_reach_round_the_walls_of_a_room():
    room = dataclasses.replace(small_room(), missing=((0, 0, 14_000, 9000),))
    plan = fit_pods(room, SIZES, SMALL, TWO).best
    assert plan.trays_fit()
    layout = plan.place(Layout(Floor("Hall", rect(0, 0, 50_000, 26_000), ceiling_mm=5000)), CABINET)
    assert check_fittings(layout) == []


def test_two_backbone_trays_need_a_wide_corridor_and_two_cross_trays():
    wide = PodTrays(backbone_trays=2)
    assert (wide.main_corridor_mm, TWO.main_corridor_mm, TRAYS.main_corridor_mm) == (3098, 2489, 0)
    with pytest.raises(RuleError, match="need a main corridor of 3,098 mm, and the widest"):
        fit_pods(small_room(), SIZES, SMALL, wide)
    rows = row_plans(small_room(), dataclasses.replace(SIZES, corridor_mm=(1830, 1900)),
                     pairs=True, worth=SMALL.worth)[0]  # fmt: skip
    with pytest.raises(RuleError, match="main corridor 1 is"):
        pod_plans(rows, SMALL, TWO)
    with pytest.raises(RuleError, match="need two cross trays"):
        PodTrays(backbone_trays=2, cross_trays=1)
    with pytest.raises(RuleError, match="One or two backbone trays"):
        PodTrays(backbone_trays=3)
    with pytest.raises(RuleError, match="One backbone tray runs under"):
        FloorTrays(backbone_trays=2)


def test_a_row_crossing_starts_past_the_tray_beside_it():
    plan = fit_pods(small_room(), SIZES, SMALL, TWO).best
    pod = next(p for p in plan.pods if len(p.lines) > 1)
    at = plan.tray_lines(TWO)
    left, right = (plan.with_row_crossing(pod.number, side).crossings[0].x_mm for side in (0, 1))
    assert left < at.corridors[pod.corridor] < at.second[pod.corridor] < right
