"""The sample multi-dwelling unit: a tube to every home, its checks, its parts and its model."""

import itertools
import math
from dataclasses import replace

import pytest

from ictdesign.ifc.mdu import mdu_elements
from ictdesign.pathways import blown_fiber
from ictdesign.pathways.blown_fiber import BlownFiberError, paths, schedule, spares
from ictdesign.pathways.mdu import Mdu, bom, check, distribution_box
from ictdesign.pathways.tube_runs import centerline

BUILDING = Mdu()


def test_every_home_has_a_tube_of_its_own_from_the_hub():
    ends = [p.places[-1] for p in paths(BUILDING.network) if p.places[-1].startswith("Home")]
    assert ends == [f"Home {f}{i:02d}" for f in range(1, 5) for i in range(1, 9)]
    assert all(p.places[0] == "Hub" for p in paths(BUILDING.network))
    assert len(spares(BUILDING.network)) == 2 * 19 - 32
    assert check(BUILDING) == []


def test_a_riser_goes_on_whole_past_the_floor_where_it_is_opened():
    first, second = BUILDING.risers[0].openings
    assert (first.tubes, second.tubes) == (tuple(range(1, 9)), tuple(range(9, 17)))
    assert second.at_mm - first.at_mm == pytest.approx(BUILDING.story_mm)


def test_the_length_to_a_home_by_hand():
    net = BUILDING.network
    row = next(r for r in schedule(net) if r[2] == "Home 107")  # the last one on the north side
    # up from the hub and the box to over the ceiling, along to the middle of the last home, over
    # to the partition, down it and along to the outlet, less a little at each turn
    up = 2440 + 90 - 700
    along = 2400 - 7 * 25.4 / 2 + 3.5 * 9000
    over = 900 + 150 + 500
    down = 2440 + 90 - 700 + 700 - 400
    in_wall = 19.05 + 3.5 * 406.4 - 500
    assert row[3] == pytest.approx((up + along + over + down + in_wall) / 1000, abs=0.4)


@pytest.mark.parametrize("change", [
    {"floors": 1}, {"floors": 5}, {"floors": 8}, {"homes": 10, "floors": 5}, {"homes": 2},
    {"homes": 12, "floors_per_riser": 1}, {"jacket": "plenum"}, {"floors": 6, "homes": 6,
                                                                "floors_per_riser": 3},
])  # fmt: skip
def test_other_buildings_work_too(change):
    building = Mdu(**change)
    assert len(building.network.cables) == building.floors * building.homes
    assert check(building) == []


@pytest.mark.parametrize(("change", "said"), [
    ({"homes": 12}, "don't fit"), ({"homes": 16}, "12 microducts"),
    ({"homes": 7}, "even number"), ({"story_mm": 2700}, "no room"),
    ({"home_wide_mm": 2000}, "too small"), ({"jacket": "hdpe"}, "at most"),
])  # fmt: skip
def test_a_building_that_wont_work_is_refused(change, said):
    with pytest.raises(BlownFiberError, match=said):
        Mdu(**change)


def test_the_tubes_that_leave_a_box_never_run_into_each_other():
    homes = [r for r in BUILDING.runs if r.name.startswith("D-1")]
    lines = [_points(r) for r in homes]
    assert min(math.dist(p, q) for i, a in enumerate(lines) for b in lines[:i]
               for p in a for q in b) >= 8.5  # fmt: skip


def _points(run, step=20.0):
    line = centerline(run)
    out = []
    for a, b in itertools.pairwise(line):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [tuple(p + (q - p) * k / n for p, q in zip(a, b, strict=True)) for k in range(n)]
    return [p for p in out if p[0] < 6000]  # past the first two homes: the rest is the same


def test_one_homes_fiber_is_replaced_and_nothing_else_changes():
    net = BUILDING.network
    new = tuple(replace(c, fibers=12, od_mm=4.2) if c.name == "F-203" else c for c in net.cables)
    after = replace(net, cables=new)
    assert blown_fiber.check(after) == []
    assert after.tubes == net.tubes and after.joins == net.joins
    changed = [a for a, b in zip(schedule(after), schedule(net), strict=True) if a != b]
    assert [(r[2], r[6]) for r in changed] == [("Home 203", 12)]


def test_the_parts_list():
    lines = {slug: (n, unit) for n, unit, slug, _, _ in bom(BUILDING)}
    assert lines["coupler-8.5-6"] == (32, "each")
    assert lines["distribution-box-large"] == (4, "each")
    assert lines["md-riser-1x8.5-6"][0] < lines["blown-4f-3.9"][0]
    assert distribution_box("small") == pytest.approx((406.4, 355.6, 203.2))


def test_the_model_has_a_part_for_everything():
    small = Mdu(floors=2, homes=4)
    parts = mdu_elements(small, boards="both")
    keys = [p.key for p in parts]
    assert len(set(keys)) == len(keys)
    assert sum(p.ifc_class == "IfcSlab" for p in parts) == 2
    assert sum(p.name.endswith("coupler") for p in parts) == 8
    assert sum(p.ifc_class == "IfcCovering" for p in parts) == 2 * 8
    only = mdu_elements(small, homes=("101",), slabs=False)
    assert {p.name.split(",")[0] for p in only if p.key.startswith("framing")} == {"Partition 101"}


def test_a_whole_building_is_drawn_with_plain_lines():
    tubes = [p for p in mdu_elements(BUILDING, homes=(), lines_mm=40) if p.key.startswith("tube:")]
    assert len(tubes) == len(BUILDING.runs)
    assert {(p.geometry[0].kind, p.geometry[0].radius) for p in tubes} == {("disk", 20)}
