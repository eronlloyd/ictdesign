"""The cables of a hall's pods and the fill of its trays (E12 of the test catalog of #994)."""

import dataclasses
import re

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import to_svg
from ictdesign.planning.floor.pod_cables import PodCable, add_fills, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, pod_plans
from ictdesign.planning.floor.rows import Line, Room, Row, RowPlan
from ictdesign.planning.floor.rules import RuleError, loads
from ictdesign.routing.tray_study import TrayAssembly
from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect

from .test_planning_floor_pods import CABINET, SMALL, small_plan, small_room
from .test_planning_floor_rows import SIZES


def wire(name, od_mm, **kw):
    return TrayAssembly(name, CableLine.custom(od_mm, 1, label=name), **kw)


CORD, COPPER, TRUNK = wire("Cord", 3.0), wire("Copper", 7.55), wire("Trunk", 10.7, grip_od_mm=40)
CABLES = (
    PodCable(CORD, "R*", "NET", 72, within="su"),
    PodCable(CORD, "NET", "SPINE", 72),
    PodCable(COPPER, "R*", "NET", 18, within="su", tray_tier=2),
    PodCable(TRUNK, "SPINE", "MDA-A-*", 12, within="hall", in_turn=True, tray_tier=2),
    PodCable(TRUNK, "SPINE", "MDA-B-*", 12, within="hall", in_turn=True, tray_tier=2),
)


def placed(plan, **kw):
    room = plan.rows.room
    size = (room.width_mm, room.length_mm) if room.turned else (room.length_mm, room.width_mm)
    return plan.place(Layout(Floor("Hall", rect(0, 0, *size), ceiling_mm=5000)), CABINET, **kw)


@pytest.mark.parametrize("turned", [False, True])
def test_e12_the_fills_are_the_routing_engines(turned):
    room = dataclasses.replace(small_room([(12_300, 12_800, 12_700, 13_200)]), turned=turned)
    plan = fit_pods(room, SIZES, SMALL).best
    got = cabling(plan, placed(plan), CABLES, slack_mm=500)
    study = got.study()
    ours = {(f.pathway, f.tier): f for f in got.fills()}
    theirs = {(f.pathway, f.tier): f for f in study.fills() if f.cables}
    assert ours.keys() == theirs.keys()
    for k, f in ours.items():
        assert f.fill_pct == pytest.approx(theirs[k].fill_pct, abs=0.1), k
        assert (f.limit_pct, f.status) == (theirs[k].limit_pct, theirs[k].status)
    assert got.loads == study.loads or sorted(got.loads, key=str) == sorted(study.loads, key=str)
    for k, r in got.routes.items():  # each turn is taken square
        assert -10 <= r.length_mm - study.routes[k].length_mm <= 4 * 340


def test_e12_cross_trays_equally_near_take_turns():
    room = Room(39_600, 25_800, ((15_840, 10_320, 16_340, 10_820),), turned=True)
    for plan in fit_pods(room, SIZES, SMALL).plans:
        got = cabling(plan, placed(plan), CABLES)
        tied = [r.cross_tray for r in got.routes.values() if r.cross_tray]
        if tied:
            break
    assert tied
    assert abs(tied.count("Cross tray 1") - tied.count("Cross tray 2")) <= 1
    ours = {(f.pathway, f.tier): f.fill_pct for f in got.fills()}
    study = {(f.pathway, f.tier): f.fill_pct for f in got.study().fills() if f.cables}
    assert ours == pytest.approx(study, abs=0.1)


def one_pod():
    """By hand: one line, two rows of four 600 mm cabinets either side of a 2 m corridor. The pod
    is two SUs of three, one in each row, and two spines beside the corridor."""
    rows = RowPlan(dataclasses.replace(small_room(), columns=()), SIZES, (Line(5000, 1, False),),
                   (Row(5600, 4), Row(10_000, 4)))  # fmt: skip
    return pod_plans(rows, PodRacks(("NET", "R1", "R2"), 2, (("SPINE", 2),), mdas=0))[0]


def test_the_cables_of_one_pod_by_hand():
    plan = one_pod()
    x = {c.name: (c.box[0] + c.box[2]) / 2 for c in plan.cabinets()}
    assert x == {"P01-SPINE1": 7700, "P01-SU01-NET": 7100, "P01-SU01-R1": 6500,
                 "P01-SU01-R2": 5900, "P01-SPINE2": 10_300, "P01-SU02-NET": 10_900,
                 "P01-SU02-R1": 11_500, "P01-SU02-R2": 12_100}  # fmt: skip
    got = cabling(plan, placed(plan), [PodCable(CORD, "NET", "SPINE", 100)])
    assert [(n.route, n.quantity) for n in got.loads] == [
        ("P01-SU01-NET to P01-SPINE1", 100), ("P01-SU01-NET to P01-SPINE2", 100),
        ("P01-SU02-NET to P01-SPINE1", 100), ("P01-SU02-NET to P01-SPINE2", 100)]  # fmt: skip
    # both rows' cables that cross the corridor: 200 of them in each row tray, side by side
    assert {(f.pathway, f.cables) for f in got.fills()} == {("Row 1 tray", 200),
                                                            ("Row 2 tray", 200)}  # fmt: skip
    far, near = (got.routes[f"P01-SU01-NET to P01-SPINE{n}"].length_mm for n in (2, 1))
    assert far - near == (10_300 - 7100) - (7700 - 7100)
    area_mm2 = 200 * 3.141592653589793 * 1.5**2
    tray = next(w for w in got.layout.pathways if w.name == "Row 1 tray")
    assert got.fills()[0].fill_pct == pytest.approx(
        100 * area_mm2 / (tray.width_mm * tray.depth_mm), abs=0.01
    )


def test_cables_go_to_each_or_in_turn_and_no_farther_than_said():
    plan = one_pod()

    def pairs(*args, **kw):
        got = cabling(plan, placed(plan), [PodCable(CORD, *args, **kw)])
        return [(r.a[4:], r.b[4:]) for r in got.routes.values()]

    assert pairs("R*", "NET", 1, within="su") == [
        ("SU01-R1", "SU01-NET"), ("SU01-R2", "SU01-NET"),
        ("SU02-R1", "SU02-NET"), ("SU02-R2", "SU02-NET")]  # fmt: skip
    assert len(pairs("R*", "NET", 1)) == 8  # each to both SUs' in the pod
    assert pairs("R*", "SPINE", 1, in_turn=True) == [
        ("SU01-R1", "SPINE1"), ("SU01-R2", "SPINE2"),
        ("SU02-R1", "SPINE1"), ("SU02-R2", "SPINE2")]  # fmt: skip
    assert pairs("P01-SU01-R1", "*-SPINE2", 1, within="hall") == [("SU01-R1", "SPINE2")]
    with pytest.raises(RuleError, match="Cord: no R1 and SPINE are in the same su"):
        pairs("R1", "SPINE", 1, within="su")
    with pytest.raises(RuleError, match="within an su, a pod or a hall, not 'row'"):
        PodCable(CORD, "R1", "SPINE", 1, within="row")
    with pytest.raises(RuleError, match="count from 1"):
        PodCable(CORD, "R1", "SPINE", 0)


def test_a_prefixed_hall_and_a_study_of_some_of_it():
    plan = one_pod()
    got = cabling(plan, placed(plan, prefix="H2 "), [CABLES[0], CABLES[1]], prefix="H2 ")
    assert {f.pathway for f in got.fills()} == {"H2 Row 1 tray", "H2 Row 2 tray"}
    study = got.study("*SPINE1")
    assert set(study.routes) == {"H2 P01-SU01-NET to H2 P01-SPINE1",
                                 "H2 P01-SU02-NET to H2 P01-SPINE1"}  # fmt: skip


def test_what_it_cannot_lay_is_refused():
    plan = small_plan()
    at = placed(plan)
    with pytest.raises(RuleError, match="The layout has no H2 MDA-A-01"):
        cabling(plan, at, CABLES, prefix="H2 ")
    with pytest.raises(RuleError, match="Two assemblies are named Cord"):
        cabling(plan, at, [CABLES[0], PodCable(wire("Cord", 5.0), "NET", "SPINE", 1)])
    crossed = plan.with_row_crossing(1, 0)
    with pytest.raises(RuleError, match="more than one way"):
        cabling(crossed, placed(crossed), CABLES)


def test_a_rule_file_judges_the_cables_and_the_room():
    rules = """
format = "ictdesign.layout-rules"
schema = 1
name = "Hall"
[[limit]]
id = "fill"
name = "Fullest tray"
measure = "tray_fill_pct"
at_most = 1
basis = "assumed"
tied_to = "ANSI/TIA-569, 50 % maximum fill: stricter"
why = "A test"
ask = "owner"
[[goal]]
id = "pods"
name = "Pods"
measure = "areas"
args = {name = "Pod *"}
want = "most"
[[goal]]
id = "reach"
name = "Longest cord"
measure = "cable_length_m"
args = {assembly = "Cord"}
want = "least"
"""
    got = cabling(plan := small_plan(), placed(plan), CABLES)
    j = loads(rules).judge(got)
    assert j.limits["fill"] == max(f.fill_pct for f in got.fills())
    assert not j.ok
    assert j.goals["pods"] == len(plan.pods)
    ends = {x.route for x in got.loads if x.assembly == "Cord"}
    assert j.goals["reach"] == max(got.routes[r].length_mm for r in ends) / 1000


@pytest.mark.parametrize("turned", [False, True])
def test_the_fills_are_drawn_on_their_trays(turned):
    room = dataclasses.replace(small_room(), turned=turned)
    plan = fit_pods(room, SIZES, SMALL).best
    got = cabling(plan, placed(plan), CABLES)
    d = add_fills(floor_plan(got.layout), got, tray_tier=2)
    drawn = [i for i in d.items if getattr(i, "layer", "") == "fills" and getattr(i, "title", "")]
    second = [s for s in got.stretches() if s.fill.tier == 2]
    assert len(drawn) == len(second)
    trays = {w.name: w.boxes()[0] for w in got.layout.pathways}
    for i in drawn:
        x0, y0, x1, y1 = trays[i.title.split(",")[0]]
        assert x0 <= i.x < i.x + i.w <= x1
        assert y0 <= i.y < i.y + i.h <= y1
    width = {w.name: w.width_mm for w in got.layout.pathways}
    lengths = sorted(i.w * i.h / width[i.title.split(",")[0]] for i in drawn)
    assert lengths == pytest.approx(sorted(s.end_mm - s.start_mm for s in second))
    texts = {i.text for i in d.items if getattr(i, "layer", "") == "fills" and hasattr(i, "text")}
    assert "over the limit" in texts


def test_the_plan_of_some_cabinets_leaves_out_the_rest():
    plan = fit_pods(small_room(), SIZES, SMALL).best
    layout = placed(plan)
    one = next(r for r in layout.racks if r.group)
    svg = to_svg(floor_plan(layout, show=[one], clearances=False, problems=False))
    assert len(set(re.findall(r'data-id="rack:([^"/]+)"', svg))) == 1
