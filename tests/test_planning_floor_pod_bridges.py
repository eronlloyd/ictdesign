"""Where a hall plan's trays need a cable bridge (B8 and B9 of the test catalog of #994)."""

import dataclasses
import subprocess
import sys

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Circle, Text
from ictdesign.planning.floor.pod_bridges import add_bridges, bridges
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.routing.tray_study import TrayAssembly
from ictdesign.spaces.floor import floor_plan

from .test_planning_floor_pod_cables import CABLES, placed
from .test_planning_floor_pods import SMALL, small_room
from .test_planning_floor_rows import SIZES

CORD = TrayAssembly("Cord", CableLine.custom(3.0, 1, min_bend_radius_mm=30))
# every pod's cabinets send to each other across its corridor, and to an MDA along it
CROSSING = (PodCable(CORD, "R*", "R*", 6), PodCable(CORD, "NET", "MDA-A-*", 6, within="hall"))


def hall(cables, turned=False, **kw):
    room = dataclasses.replace(small_room(), turned=turned)
    plan = fit_pods(room, SIZES, SMALL).best
    return cabling(plan, placed(plan, **kw), cables, **kw)


def through(got):
    """Every place's flows, counted from the cables' own routes."""
    return {
        (b.name, b.tray_tier): {(f.name, f.a, f.b): f.cable.count for f in b.proposal.bridge.flows}
        for b in got
    }


def test_the_planner_finds_the_crossings_itself():
    c = hall(CROSSING)
    got = bridges(c, busy_pct=0.1)
    assert len(got) == 8
    # only those from 25% up are proposed unless asked for
    busy = [b for b in got if b.proposal.before[-1].fill_pct >= 25]
    assert [(b.name, b.proposal.bridge) for b in bridges(c)] == [
        (b.name, b.proposal.bridge) for b in busy]  # fmt: skip
    assert [b.proposal.before[-1].fill_pct for b in got] == sorted(
        (b.proposal.before[-1].fill_pct for b in got), reverse=True)  # fmt: skip
    trays = {w.name: w for w in c.layout.pathways}
    for b in got:
        assert b.proposal.works
        # each arm carries what its tray does beside the fitting
        numbers = b.name.split("Rows ")[1].split(" and ")
        x, y = b.at_mm
        west = {f.place: f.cables for f in b.proposal.before}
        for place, number in zip(("west", "east"), numbers, strict=True):
            tray = f"Row {number} tray"
            assert any(abs(p[1] - y) < 1 for p in trays[tray].points)
            beside = [s.fill.cables for s in c.stretches() if s.fill.pathway == tray
                      and (abs(s.end_mm - x) < 1 or abs(s.start_mm - x) < 1)]  # fmt: skip
            assert beside == [west[place]]


def test_the_kits_for_each_crossing_are_found():
    got = bridges(hall(CROSSING), busy_pct=0.1)
    cross = got[0].proposal.bridge.cross
    assert (cross.row_width_mm, cross.backbone_width_mm) == pytest.approx((609.6, 762))
    assert got[0].kits == []  # no maker in the data lists one that size
    even = dataclasses.replace(cross, row_width_mm=762)
    bridge = dataclasses.replace(got[0].proposal.bridge, cross=even)
    same = dataclasses.replace(got[0], proposal=dataclasses.replace(got[0].proposal, bridge=bridge))
    assert [k.part for k in same.kits] == ["HXB750KIT"]


def test_a_bridge_is_optional():
    """Eron, 2026-12-26: a bridge is an accessory. Nothing adds one or counts on one unasked."""
    c = hall(CROSSING)
    before = [w.name for w in c.layout.pathways], c.stretches(), c.layout.check()
    assert bridges(c)
    assert ([w.name for w in c.layout.pathways], c.stretches(), c.layout.check()) == before
    code = (
        "import sys, ictdesign.planning.floor.search, ictdesign.planning.floor.advice, "
        "ictdesign.planning.floor.hall_file, ictdesign.routing.tray_study\n"
        "print([m for m in sys.modules if 'bridge' in m and m.startswith('ictdesign')])"
    )
    got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert got.stdout.strip() == "[]"


def test_no_bridge_in_a_hall_whose_flows_dont_cross():
    assert bridges(hall(CABLES), busy_pct=0.1) == []


def test_a_hall_on_its_side_gets_the_same_bridges_turned():
    one, two = (bridges(hall(CROSSING, turned), busy_pct=0.1) for turned in (False, True))
    assert one
    side = {"west": "north", "east": "south", "north": "west", "south": "east"}
    assert {k: {(n, frozenset((side[a], side[b]))): q for (n, a, b), q in v.items()}
            for k, v in through(one).items()} == {
        k: {(n, frozenset((a, b))): q for (n, a, b), q in v.items()}
        for k, v in through(two).items()}  # fmt: skip
    assert {b.name: b.at_mm for b in one} == {
        b.name: pytest.approx(b.at_mm[::-1]) for b in two}  # fmt: skip


def test_a_second_hall_and_tray_tier_keep_their_names():
    cables = [dataclasses.replace(x, tray_tier=2) for x in CROSSING]
    got = bridges(hall(cables, prefix="H2 "), busy_pct=0.1)
    assert got
    assert all(b.name.startswith("H2 Corridor ") and b.tray_tier == 2 for b in got)


def test_the_plan_marks_each_bridge():
    c = hall(CROSSING)
    got = bridges(c, busy_pct=0.1)
    d = add_bridges(floor_plan(c.layout), got)
    marks = [i for i in d.items if getattr(i, "layer", "") == "bridges"]
    assert [i.text for i in marks if isinstance(i, Text)] == [str(n + 1) for n in range(len(got))]
    assert [(i.cx, i.cy) for i in marks if isinstance(i, Circle)] == [b.at_mm for b in got]
