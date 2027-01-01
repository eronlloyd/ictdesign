"""Busways and pipes over the rows that keep clear of the columns (U1 to U4, #994)."""

from dataclasses import replace

import pytest

from ictdesign.geometry.plan import boxes_overlap, grow_box
from ictdesign.pathways.connections import connect
from ictdesign.pathways.services import (
    RowService,
    as_pathways,
    clear_of_columns,
    nearest_lane,
    over_row,
    service_rule,
)
from ictdesign.planning.floor.brief_blocks import BriefBlock
from ictdesign.planning.floor.column_checks import check_columns
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_file import example, load
from ictdesign.planning.floor.hall_services import OverRows
from ictdesign.planning.floor.search import PAST_COLUMNS, search
from ictdesign.planning.power_cooling import RackLoad, Services, power_and_cooling
from ictdesign.spaces.floor import Floor, Keepout, Layout, RackGroup, rect
from ictdesign.spaces.racks import Rack, rack_type

GAP = service_rule("service-gap-mm")
CABINET = rack_type("generic-cabinet-42u-600x1070")
PIPES = [RowService("coolant-supply", 850, 2900, "dn100"),
         RowService("coolant-return", 1000, 2900, "dn100")]  # fmt: skip


def room(*columns, facing="south"):
    """One row of six cabinets, 1070 deep from y (or x) = 2000, and columns as rectangles."""
    every = [Keepout(f"C{n}", rect(*c), "column") for n, c in enumerate(columns, 1)]
    lay = Layout(Floor("Room", rect(0, 0, 9000, 9000), every, ceiling_mm=5000))
    at = (2000, 2000)
    lay.row([Rack(CABINET, name=f"GPU{i}") for i in range(1, 7)], at, facing=facing,
            group=RackGroup("row-1", "Row 1"))  # fmt: skip
    return lay


def busways(lay, kw=60, **how):
    made = power_and_cooling(lay, [RackLoad("GPU*", kw)], services=Services(**how))
    return made.layout.pathways


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    blocks = (BriefBlock("GPU", "dgx-gb200", count=1), BriefBlock("Helios", "amd-helios"))
    brief = HallBrief(45_000, 32_000, doors=(BriefDoor("west", 800), BriefDoor("east", 29_000)),
                      column_rows=2, column_bay_mm=11_000, blocks=blocks)  # fmt: skip
    hall = load(brief.write(tmp_path_factory.mktemp("mix"))[0])
    return hall, search(**hall.request())


def test_u1_a_hall_with_nothing_over_its_rows_asks_for_nothing_new():
    ask = example().request()
    assert "over_rows" not in ask
    # the fingerprint of the request as it was before, so kept searches still count
    assert search(**ask, target_value=8).digest == search(
        **ask, over_rows=None, target_value=8).digest  # fmt: skip


def test_u1_a_row_clear_of_columns_has_its_busways_about_its_middle():
    # 6 x 60 kW: four of 103.9 mm, 100 mm apart, about y = 2535
    lanes = [w.points[0][1] for w in busways(room((8000, 8000, 400, 400)))]
    assert lanes == pytest.approx([2535 + 203.9 * n for n in (-1.5, -0.5, 0.5, 1.5)], abs=0.1)


def test_u2_the_mixed_hall_has_no_busway_in_a_column(mixed):
    hall, found = mixed
    assert len(found.designs) == 5
    for d in found.designs:
        served = hall.serve(d.plan, d.layout, d.cabling)
        assert [h for h in check_columns(served.layout) if h.kind == "pathway"] == []
        assert served.in_columns == []


def test_u2_a_layout_with_no_way_past_a_column_is_left_out_and_counted():
    ask = example().request()
    full = search(**ask, target_value=8)

    class Stuck(OverRows):
        def stopped(self, plan, layout, cabling=None):
            return "A column leaves Row 9 busway A1 no way past it."

    none = search(**ask, target_value=8, over_rows=Stuck(lambda *_: None, ("all",)))
    assert full.designs
    assert not none.designs
    assert none.broken[PAST_COLUMNS] > 0
    assert none.digest != full.digest
    assert none.reason == "A column leaves Row 9 busway A1 no way past it."


def test_u3_a_busway_moves_aside_and_keeps_its_clearances():
    column = (4000, 2700, 400, 600)  # 370 mm into the back of the row, from y = 2700
    lay = over_row(room(column), "Row 1", PIPES[:0])
    ways = busways(lay)
    assert len(ways) == 4
    # 2000 to 2675 is clear, and holds three side by side; the fourth hangs over them
    low = min(w.elevation_mm for w in ways)
    assert [w.elevation_mm > low for w in ways] == [False, False, False, True]
    assert max(w.points[0][1] + w.width_mm / 2 for w in ways) <= 2700 - GAP + 0.1
    for a in ways:
        for b in ways:
            if a is not b and a.elevation_mm == b.elevation_mm:
                assert abs(a.points[0][1] - b.points[0][1]) >= a.width_mm + 100 - 0.1


@pytest.mark.parametrize("facing", ["south", "north", "east", "west"])
def test_u3_a_pipe_moves_to_the_nearest_place_clear_of_the_other(facing):
    lay = over_row(room(facing=facing), "Row 1", PIPES)
    k = 1 if facing in ("south", "north") else 0
    supply, back = (r.points[0][k] for r in lay.service_runs)
    # a column on the return's lane, 60 mm to each side of its middle
    at = [4000, 4000, 400, 400]
    at[k], at[k + 2] = back - 60, 120
    lay.floor.keepouts.append(Keepout("C1", rect(*at), "column"))
    done = clear_of_columns(lay, {r.name: (2000, 3070) for r in lay.service_runs})
    # the supply is 150 mm from the return: 10 mm short of clear, so both move
    boxes = [r.box_mm for r in done.service_runs]
    assert not any(boxes_overlap(b, grow_box(rect_box(at), GAP)) for b in boxes)
    assert not boxes_overlap(grow_box(boxes[0], GAP), boxes[1])
    assert [r.elevation_mm for r in done.service_runs] == [2900, 2900]
    assert abs(done.service_runs[0].points[0][k] - supply) < 200


def rect_box(r):
    return r[0], r[1], r[0] + r[2], r[1] + r[3]


def test_u3_every_cabinet_under_a_moved_busway_still_reaches_it():
    tray = [RowService("telecom-tray", 800, 2700, "generic:ladder-12x4")]
    # 220 mm into the back of the row: the four busways still hang side by side, 100 mm forward
    free, past = (over_row(room(c), "Row 1", tray) for c in ((8000, 8000, 400, 400),
                                                              (4000, 2850, 400, 600)))  # fmt: skip

    def reached(layout):
        made = replace(layout, pathways=[*layout.pathways[:1], *busways(layout)[1:]])
        joined = connect(made)
        return {(c.rack, c.run) for c in joined.connections if c.service == "power"}

    lanes = [[w.points[0][1] for w in busways(x)[1:]] for x in (free, past)]
    assert max(lanes[1]) < max(lanes[0])
    assert reached(past) == reached(free)
    assert len(reached(past)) == 6 * 4


def test_u3_a_layout_whose_busways_no_longer_hang_side_by_side_is_left_out(mixed):
    """The layouts that were fourth and fifth: a column 239 mm into row 28 leaves room for five
    busways of six, and no whip got down from the one over the others."""
    hall, found = mixed
    assert found.broken == {PAST_COLUMNS: 9}
    assert found.why == (
        "A column leaves too little room for the busways over Row 28 to hang side by side."
    )
    for d in found.designs:
        assert not any(r.crowded for r in hall.serve(d.plan, d.layout, d.cabling).power.rows)


@pytest.mark.parametrize("facing", ["south", "west"])
def test_u4_as_many_as_trying_every_place(facing):
    """A column of each size at every place across a row: the pipe finds a lane exactly when one
    of all the lanes 1 mm apart is clear."""
    k = 1 if facing == "south" else 0
    ours, brute = 0, 0
    lay = over_row(room(facing=facing), "Row 1", PIPES[:1])
    (pipe,) = as_pathways(lay)
    half = pipe.width_mm / 2
    for deep in (300, 700, 800, 900):
        for near in range(1500, 3400, 50):
            for along in (1700, 3500, 5800):  # by the first cabinet, the middle and the end
                at = [along, along, 200, 200]
                at[k], at[k + 2] = near, deep
                floor = replace(lay.floor, keepouts=[Keepout("C", rect(*at), "column")])
                done = clear_of_columns(replace(lay, floor=floor), {pipe.name: (2000, 3070)})
                box = done.service_runs[0].box_mm
                fits = not boxes_overlap(box, grow_box(rect_box(at), GAP))
                ends = sorted((pipe.points[0][1 - k], pipe.points[1][1 - k]))
                here = ends[0] < along + 200 + GAP and ends[1] > along - GAP
                lanes = [
                    v
                    for v in range(2058, 3013)
                    if not here or v + half <= near - GAP or v - half >= near + deep + GAP
                ]
                assert fits == bool(lanes), at
                ours, brute = ours + fits, brute + bool(lanes)
    assert ours == brute
    assert ours not in (0, 4 * 38 * 3)


def test_u4_a_lane_is_the_nearest_of_all():
    for want in range(0, 1001, 50):
        shut = [(200, 400), (350, 600)]
        free = [v for v in range(50, 951) if not any(a - 50 < v < b + 50 for a, b in shut)]
        best = min(abs(v - want) for v in free)
        assert abs(nearest_lane(want, 50, (0, 1000), shut) - want) == best
