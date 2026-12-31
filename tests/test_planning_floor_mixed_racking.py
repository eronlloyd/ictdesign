"""Racking on the floor under cabinets of two sizes (Y7 and Y8 of #994, #1188)."""

from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.geometry.plan import bounding_box, boxes_overlap
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.racking import check_racking
from ictdesign.planning.floor.mirror import mirror
from ictdesign.planning.floor.mixed import PodBlock, mixed
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.racking import HallRacking, best_racking, fit_racking
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

SIZES = Spacing((1829, 2440), (1830, 3050), (6, 12), post_gap_mm=120, bay_cabinets=4)
BIG, SMALL = (800, 1200), (600, 1070)
RACK = {BIG: Rack(rack_type("generic-cabinet-45u-800x1200")),
        SMALL: Rack(rack_type("generic-cabinet-42u-600x1070"))}  # fmt: skip


def small_hall(length_mm, big, small, *columns, areas=(), **more):
    """A hall with a pod of big cabinets and one of small ones, each in two lines."""
    room = Layout(Floor("Hall", rect(0, 0, length_mm, 15400), ceiling_mm=4500))
    room.floor.keepouts += [Keepout(f"Column {i}", rect(*c), "column")
                            for i, c in enumerate(columns, 1)]  # fmt: skip
    room.floor.keepouts += [Keepout(f"Area {i}", rect(*c), "reserved")
                            for i, c in enumerate(areas, 1)]  # fmt: skip
    racks = mixed([PodBlock("GPU", PodRacks(("GPU",), big - 2, (("SPINE", 2),), mdas=0), RACK[BIG],
                            count=1),
                   PodBlock("Storage", PodRacks(("DISK",), small - 2, (("S-NET", 2),), mdas=0),
                            count=1)], mda=4, mdas=1)  # fmt: skip
    plan = fit_pods(Room.of(room), replace(SIZES, **more), racks, mda_lines=(1,)).best
    return plan, close_aisles(plan.place(room, RACK[SMALL]), "cold")


def steel_of(fit):
    return [bounding_box(k.outline) for k in fit.layout.floor.keepouts if k.kind == "racking-post"]


def clear(fit, layout):
    """Every post stands clear of every cabinet, aisle, door, column and area."""
    solid = [r.box_mm for r in layout.racks] + [box for *_, box in layout.aisles()]
    solid += [bounding_box(k.outline) for k in layout.floor.keepouts]
    posts = steel_of(fit)
    assert len(posts) == len(fit.posts) > 0
    return not [1 for p in posts for s in solid if boxes_overlap(p, s)]


# --- Y7: one frame over both sizes ------------------------------------------------------------


@pytest.fixture(scope="module")
def lined_up():
    # nine cabinets of 800 mm are as long as twelve of 600 mm, and so are their bays: 2,400 mm
    return small_hall(20300, big=36, small=40)


def test_y7_bays_of_two_sizes_line_up(lined_up):
    plan, layout = lined_up
    assert {(x.cabinet_mm, plan.rows.stretch(x, 0)[1]) for x in plan.rows.lines} == {
        (BIG, 9), (SMALL, 12)}  # fmt: skip
    assert {plan.rows.long_mm(r) for r in plan.rows.rows} == {12 * 600 + 4 * 120}
    fit = fit_racking(plan, layout)
    [r] = fit.layout.racking
    # by hand: a post in the middle of each gap of 120 mm, a bay of 2,400 mm between two gaps
    first, second = (row.x_mm for row in plan.rows.rows)
    assert list(r.xs_mm) == [x + 60 + n * 2520 for x in (first, second) for n in range(4)]
    # and 60 mm inside the front and the back of each line, 1,200 or 1,070 mm apart
    ys = sorted(y for x in plan.rows.lines
                for y in (x.y_mm + 60, x.y_mm + x.cabinet_mm[1] - 60))  # fmt: skip
    assert list(r.ys_mm) == ys and len(fit.posts) == 8 * 2 * 5


def test_y7_posts_are_clear_and_the_frame_carries_every_tray_at_its_full_rating(lined_up):
    plan, layout = lined_up
    fit = fit_racking(plan, layout)
    assert fit.works and not fit.hung and clear(fit, layout)
    trays = {w.name for w in layout.pathways if w.kind == "overhead"}
    assert {r.pathway for x in fit.results for r in x.ratings} == trays
    assert not [p for _, q in check_racking(fit.layout) for p in q.problems]


def test_y7_a_column_and_a_reserved_area_keep_their_place():
    column, area = (5000, 5400, 400, 400), (1200, 13000, 1500, 1200)
    plan, layout = small_hall(20300, 30, 30, column, areas=[area])
    fit = fit_racking(plan, layout)
    assert fit.works and clear(fit, layout), fit.problems


@pytest.mark.parametrize("axis", ["x", "y"])
def test_y7_a_mirrored_hall_has_the_same_posts(lined_up, axis):
    plan, layout = lined_up
    there = replace(plan, rows=mirror(plan.rows, plan.rows.room, axis))
    room = Layout(Floor("Hall", rect(0, 0, 20300, 15400), ceiling_mm=4500))
    fit = fit_racking(there, close_aisles(there.place(room, RACK[SMALL]), "cold"))
    assert fit.works and len(fit.layout.racking) == 1
    size = 20300 if axis == "x" else 15400
    n = "xy".index(axis)
    was = {tuple(size - v if i == n else v for i, v in enumerate((p.x_mm, p.y_mm)))
           for p in fit_racking(plan, layout).posts}  # fmt: skip
    assert {(p.x_mm, p.y_mm) for p in fit.posts} == was


# --- Y8: sizes whose gaps can't line up --------------------------------------------------------


@pytest.fixture(scope="module")
def split():
    # ten cabinets of 600 mm stand in bays of 3, 4 and 3, and the seven of 800 mm beside them in
    # bays of 2, 3 and 2: no post of one is in line with a post of the other
    return small_hall(17900, big=28, small=40, row_cabinets=(7, 10))


def test_y8_the_racking_splits_between_two_sizes(split):
    plan, layout = split
    rows = plan.rows
    assert {(x.cabinet_mm, rows.stretch(x, 0)[1]) for x in rows.lines} == {(BIG, 7), (SMALL, 10)}
    fit = fit_racking(plan, layout)
    assert fit.works and clear(fit, layout)
    names = [r.name for r in fit.layout.racking]
    assert names == [f"Corridor 1 racking, part {n}" for n in range(1, len(names) + 1)]
    at = Counter(len(r.ys_mm) // 2 for r in fit.layout.racking)
    assert len(names) == 2 and sum(k * n for k, n in at.items()) == len(rows.lines)
    for r in fit.layout.racking:  # each part has every post of its own lines, in its own gaps
        [size] = {x.cabinet_mm for x in rows.lines if r.ys_mm[0] < x.y_mm + 100 < r.ys_mm[-1]}
        s = SIZES.of_size(size)
        k = 7 if size == BIG else 10
        assert len(r.posts) == len(r.xs_mm) * len(r.ys_mm)
        starts = {rows.stretch(x, m)[0] for x in rows.lines if x.cabinet_mm == size
                  for m in range(2)}  # fmt: skip
        assert set(r.xs_mm) == {x + g + 60 for x in starts for g in s.gaps_mm(k)}


def test_y8_the_parts_list_counts_both_parts(split):
    plan, layout = split
    fit = fit_racking(plan, layout)
    one, two = fit.layout.racking
    assert len(fit.posts) == len(one.posts) + len(two.posts) == len(steel_of(fit))
    assert fit.steel_kg == pytest.approx(one.weight_kg + two.weight_kg, abs=0.1)
    have = {x[2]: x[0] for x in bom(fit.layout)}
    assert have["generic:racking-base-plate"] == len(one.posts) + len(two.posts)
    assert have["generic:racking-beam-joint"] == 2 * (len(one.beams) + len(two.beams))


def test_y8_a_racking_for_each_pod_is_an_option_too(split):
    plan, layout = split
    fits = best_racking([plan], lambda _: layout, HallRacking(bay_cabinets=(4,)))
    assert {f.frame for f in fits} == {"corridor", "pod"}
    assert all(clear(f, layout) for f in fits)
