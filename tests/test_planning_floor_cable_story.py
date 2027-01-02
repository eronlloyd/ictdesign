"""The ways of a hall's cables on its plan, and the steps that explain them (#1280)."""

import dataclasses
import itertools
import math
from collections import defaultdict

import pytest

from ictdesign.draw.sequence import check, script, timeline
from ictdesign.planning.floor.cable_story import add_routes, distribution, tray_data
from ictdesign.planning.floor.pod_cables import PodCable, add_fills, cabling, tray_strip
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import FloorTrays, PodTrays, pod_plans
from ictdesign.planning.floor.rows import row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import floor_plan

from .test_planning_floor_diverse_paths import two
from .test_planning_floor_pod_cables import CABLES, CORD, TRUNK, one_pod, placed
from .test_planning_floor_pods import SMALL, small_room
from .test_planning_floor_rows import SIZES


def small(turned):
    room = dataclasses.replace(small_room([(12_300, 12_800, 12_700, 13_200)]), turned=turned)
    plan = fit_pods(room, SIZES, SMALL).best
    return cabling(plan, placed(plan), CABLES, slack_mm=500)


def over_and_under():
    rows = row_plans(small_room(), SIZES, pairs=True, worth=SMALL.worth)[0]
    p = pod_plans(rows, SMALL, FloorTrays(elevation_mm=-400, over=PodTrays()))[0]
    return cabling(p, placed(p), [PodCable(CORD, "NET", "SPINE", 72),
                                  PodCable(TRUNK, "NET", "SPINE", 12, under=True)])  # fmt: skip


@pytest.mark.parametrize("make", [lambda: small(False), lambda: small(True), over_and_under, two])
def test_a_way_follows_the_trays_its_cables_lie_in(make):
    got = make()
    legs = defaultdict(list)
    for (tray, _), runs in got._runs.items():
        for start, end, _, _, route, _ in runs:
            legs[route].append(tray_strip(got, tray, start, end))
    for name, r in got.routes.items():
        way = got.points(r)
        flat = sum(math.dist(p, q) for p, q in itertools.pairwise(way[1:-1]))
        assert 0 < r.length_mm - flat - 2 * got.slack_mm < 6000, name  # the drops
        for x0, y0, x1, y1 in legs[name]:  # the middle of each stretch of tray is on the way
            m = (x0 + x1) / 2, (y0 + y1) / 2
            off = min(math.dist(p, m) + math.dist(m, q) - math.dist(p, q)
                      for p, q in itertools.pairwise(way))  # fmt: skip
            assert off < 200, name


def test_the_steps_play_and_count_every_cable():
    got = small(False)
    d = add_routes(add_fills(floor_plan(got.layout), got), got)
    steps, data = distribution(got), tray_data(got)
    assert check(steps, d, data=data) == []
    said = script(steps, d, data)
    total = sum(x.quantity for x in got.loads)
    assert f"All {total:,} cables are in" in said and "0.5 m of slack at each end" in said
    lines = [dict(i.meta.data) for i in d.items
             if getattr(i, "meta", None) and i.meta.kind == "cable-route"]  # fmt: skip
    assert len(lines) == len(got.routes) and sum(int(x["cables"]) for x in lines) == total
    assert b"@keyframes" in timeline(steps, d, data=data).svg()


def test_a_route_can_be_named_and_pods_share_steps():
    got = small(False)
    name = next(iter(got.routes))
    d = add_routes(floor_plan(got.layout), got, trace=name)
    [way] = [i for i in d.items if getattr(i, "meta", None) and i.meta.id == "trace:way"]
    assert way.title == name
    last = distribution(got, trace=name, most_steps=1).steps
    assert got.routes[name].a in last[-1].caption and len(last) == 4
    with pytest.raises(RuleError, match="no route"):
        add_routes(floor_plan(got.layout), got, trace="gone")
    with pytest.raises(RuleError, match="at least one step"):
        distribution(got, most_steps=0)


def test_a_prefixed_hall_has_its_own_names():
    plan = one_pod()
    got = cabling(plan, placed(plan, prefix="H2 "), [CABLES[0], CABLES[1]], prefix="H2 ")
    assert all(n.startswith("H2 ") for n in got.cabinets)
    assert all(len(got.points(r)) >= 2 for r in got.routes.values())
    assert all(k.startswith("pathway:H2 ") for k in tray_data(got))
