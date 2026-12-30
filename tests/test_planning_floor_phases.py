"""A hall that opens in phases: what goes in when, and how it stands at the end of each phase
(H1 to H12 of the test catalog of #994)."""

import csv
import doctest
import io
import json
import math
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.draw import Polyline, Rect, Text, svg_file
from ictdesign.draw.parts import leaf_shapes
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.planning.floor import phase_sheet as sheet_module
from ictdesign.planning.floor import phases as phases_module
from ictdesign.planning.floor.hall_file import example_texts, load
from ictdesign.planning.floor.hall_parts import materials
from ictdesign.planning.floor.hall_results import bill, every_cable, finish
from ictdesign.planning.floor.phase_sheet import numbered, phase_sheet, said
from ictdesign.planning.floor.phases import (
    HallBuildout,
    HallPhase,
    Partition,
    buildout,
)
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.study_file import study_files
from ictdesign.routing.tray_records import run as tray_study_run

GPU_KW, GPU_KG, LIQUID = 120.0, 1471.9, 0.85

SMALL = """
format = "ictdesign.hall-layout"
schema = 1
name = "Small hall"
rules = "rules.toml"
[room]
length_mm = 22000
width_mm = 17000
door = [
    {name = "Dock", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800, height_mm = 2500},
    {name = "Exit", x_mm = 21900, y_mm = 800, width_mm = 100, depth_mm = 1200},
]
[pods]
su = ["NET", "GPU1", "GPU2"]
sus = 6
network = {SPINE = 2}
mda = 4
mdas = 1
[[assembly]]
name = "Cord"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 5 m"
od_mm = 3.0
lengths_m = [3, 5, 10, 15]
[[assembly]]
name = "Trunk"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
od_mm = 10.7
grip_od_mm = 60
[[cable]]
assembly = "Cord"
a = "GPU*"
b = "NET"
quantity = 72
within = "su"
[[cable]]
assembly = "Cord"
a = "NET"
b = "SPINE"
quantity = 144
[[cable]]
assembly = "Trunk"
a = "SPINE"
b = "MDA-*"
quantity = 12
within = "hall"
[equipment]
doors = ["Dock"]
[[equipment.load]]
name = "Crate"
length_mm = 1300
width_mm = 1000
height_mm = 2200
weight_kg = 1200
side_mm = 100
[structure]
rack_systems = {"GPU*" = "dgx-gb200"}
weight_kg = {"*" = 900}
[search]
rows_along = "x"
"""
THREE = HallBuildout((HallPhase((1,)), HallPhase((3, 4), date="2027-06"), HallPhase((2,))),
                     it_kw={"NET": 5, "SPINE": 5})  # fmt: skip


@pytest.fixture(scope="module")
def hall(tmp_path_factory):
    """Four pods of 20 cabinets on five lines, with the MDA on the middle one."""
    folder = tmp_path_factory.mktemp("hall")
    (folder / "rules.toml").write_text(example_texts()[1])
    (folder / "hall.toml").write_text(SMALL)
    return load(folder / "hall.toml")


@pytest.fixture(scope="module")
def best(hall):
    got = finish(hall, search(**hall.request()).designs)[0]
    assert [p.number for p in got.design.plan.pods] == [1, 2, 3, 4]
    return got


def opened(hall, best, *phases, **kw):
    phased = replace(hall, buildout=HallBuildout(phases, **kw) if phases else THREE)
    return buildout(phased, best)


@pytest.fixture(scope="module")
def three(hall, best):
    return opened(hall, best)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-plan", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("module", [phases_module, sheet_module])
def test_the_examples_run(module):
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


# --- what goes in when ---


def test_h1_a_hall_with_no_phases_is_as_before(hall, best, tmp_path):
    assert hall.buildout is None and best.buildout is None
    file = tmp_path / "hall.toml"
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    file.write_text(SMALL)
    code, out, _ = run(file, "-o", tmp_path / "out", "--json", "--quiet", "--model")
    assert code == 0
    assert "phases" not in json.loads(out)
    before = {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir() if p.is_file()}
    assert not [name for name in before if "phases" in name]
    # with phases the layouts and every other file are the same, byte for byte
    phase = "[buildout]\n[[buildout.phase]]\npods = [1, 2]\n[[buildout.phase]]\nrest = true\n"
    file.write_text(SMALL.replace("[search]", phase + "[search]"))
    code, out, _ = run(file, "-o", tmp_path / "out", "--json", "--quiet", "--model")
    assert code == 0 and len(json.loads(out)["phases"]) == 2
    after = {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir() if p.is_file()}
    new = {"layout-1-phases.svg", "layout-1-phases-bom.csv", "layout-1-phases-parts.csv"}
    assert set(after) - set(before) == new
    # a building model has new ids and the time in it
    assert all(after[k] == v for k, v in before.items() if not k.endswith(".ifc"))
    # and none of an earlier run's stay behind
    file.write_text(SMALL)
    run(file, "-o", tmp_path / "out", "--quiet")
    assert not list((tmp_path / "out").glob("*phases*"))


def test_h2_everything_is_in_one_phase(three):
    assert three.of_pod == {1: 1, 2: 3, 3: 2, 4: 2} and three.of_mda == {"A": 1}
    assert set(three.of_cabinet) == {r.rack.name for r in three.made.layout.racks}
    assert Counter(three.of_cabinet.values()) == {1: 24, 2: 40, 3: 20}  # the MDA's 4 with pod 1
    ends = three.ends
    assert [e.new_pods for e in ends] == [(1,), (3, 4), (2,)]
    assert [e.pods for e in ends] == [(1,), (1, 3, 4), (1, 2, 3, 4)]
    assert [e.new_cabinets for e in ends] == [24, 40, 20] and ends[-1].cabinets == 84
    # a pod: 12 GPU cabinets of 72 cords, 6 NET of 144 to each of 2 spines, 24 trunks a spine... x 4
    pod = 12 * 72 + 6 * 2 * 144 + 2 * 4 * 12
    assert [e.new_cables for e in ends] == [pod, 2 * pod, pod]
    assert ends[-1].cables == sum(x.quantity for x in three.made.design.cabling.runs) == 4 * pod


def test_h2_the_rest_of_the_pods_go_in_with_the_phase_that_says_so(hall, best):
    got = opened(hall, best, HallPhase(rest=True), HallPhase((2,)))
    assert got.of_pod == {1: 1, 3: 1, 4: 1, 2: 2}
    with pytest.raises(RuleError, match="none are left"):
        opened(hall, best, HallPhase((1, 2, 3, 4)), HallPhase(rest=True))


@pytest.mark.parametrize(
    ("phases", "says"),
    [
        ((HallPhase((1,)), HallPhase((2, 3))), "pod 4 is in no phase"),
        ((HallPhase((1, 2, 5)), HallPhase((3, 4))), "phase 1 lists pod 5, and the layout has 4"),
        ((HallPhase((1,), mdas=("B",)), HallPhase(rest=True)), "opens MDA B, .* are: A"),
        ((HallPhase((1,)), HallPhase(rest=True, doors=("Gate",))), "door Gate, .* Dock, Exit"),
    ],
)
def test_h2_a_pod_an_mda_or_a_door_that_is_wrong_is_named(hall, best, phases, says):
    with pytest.raises(RuleError, match=says):
        opened(hall, best, *phases)


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda: HallBuildout((HallPhase((1, 2)), HallPhase((2,)))), "pod 2 is in phase 1 and in"),
        (lambda: HallBuildout(()), "give each phase"),
        (lambda: HallBuildout((HallPhase(),)), "phase 1 lists its pods"),
        (lambda: HallBuildout((HallPhase(rest=True), HallPhase(rest=True))), "only one phase"),
        (lambda: HallBuildout((HallPhase((1,), doors=("X",)), HallPhase((2,), doors=("X",)))),
         "X opens in phase 1 and in phase 2"),
        (lambda: HallBuildout((HallPhase((1,)),), rack_systems={"*": "abacus"}), "buildout: "),
        (lambda: HallBuildout((HallPhase((1,)),), it_kw={"*": -1}), "buildout: "),
        (lambda: HallBuildout((HallPhase((1,)),), liquid_pct={"*": 10}), "has no it_kw"),
        (lambda: Partition("Wall", 0, 0, 0, 100), "a width"),
    ],
)  # fmt: skip
def test_h2_a_file_that_makes_no_sense_is_refused(make, says):
    with pytest.raises(RuleError, match=says):
        make()


def test_h2_the_command_names_the_pod(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    phase = "[buildout]\n[[buildout.phase]]\npods = [1, 2, 3]\n"
    (tmp_path / "hall.toml").write_text(SMALL.replace("[search]", phase + "[search]"))
    code, _, err = run(tmp_path / "hall.toml", "--quiet")
    assert code == 2 and "pod 4 is in no phase" in err


def test_h3_a_cable_goes_in_with_the_later_pod_and_a_trunk_with_its_pod(hall, best, three):
    routes = best.design.cabling.routes
    own = {r.a: three.of_route(r) for r in routes.values() if r.b.startswith("MDA")}
    assert own == {f"P{p:02d}-SPINE{i}": three.of_pod[p] for p in (1, 2, 3, 4) for i in (1, 2)}
    r = next(r for r in routes.values() if r.b.startswith("MDA"))
    # none in this hall, so a route by hand: from pod 3 (phase 2) to pod 2 (phase 3)
    assert three.of_route(replace(r, a="P03-SPINE1", b="P02-SPINE1")) == 3
    assert three.of_route(replace(r, a="P02-SPINE1", b="P01-SPINE1")) == 3
    assert three.of_route(replace(r, a="P01-SPINE1", b="P03-SPINE1")) == 2
    # also where the MDA opens later than the pod; between two of the MDA's own, with the MDA
    late = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), mdas=("A",)))
    assert {late.of_route(r) for r in routes.values() if r.a.startswith("P01")} == {1}
    assert late.of_route(replace(r, a="MDA-A-01", b="MDA-A-02")) == 2


# --- the trays ---


def test_h4_the_fill_at_the_end_of_each_phase(three):
    whole = three.made.design.cabling
    for n in (1, 2, 3):
        got = three.cabling(n)
        for s in got.stretches():
            # by hand: of the cables in the finished hall there, those of the pods in by then
            here = next(x for x in whole.stretches() if x.fill.pathway == s.fill.pathway
                        and x.start_mm <= (s.start_mm + s.end_mm) / 2 <= x.end_mm)  # fmt: skip
            mm2 = sum(count * math.pi / 4 * whole.assemblies[assembly].cable.od_mm ** 2
                      for assembly, route, count in whole.at(here)
                      if three.of_route(route) <= n)  # fmt: skip
            tray = next(w for w in whole.layout.pathways if w.name == s.fill.pathway)
            pct = 100 * mm2 / (tray.width_mm * tray.depth_mm)
            assert s.fill.fill_pct == pytest.approx(pct, abs=0.01)
    ends = [{f.pathway: f.fill_pct for f in three.cabling(n).fills()} for n in (1, 2, 3)]
    for a, b in ((0, 1), (1, 2)):
        assert all(ends[b][tray] >= pct for tray, pct in ends[a].items())
    assert ends[-1] == {f.pathway: f.fill_pct for f in whole.fills()}
    assert max(ends[0].values()) < max(ends[-1].values())


def test_h5_only_what_a_phase_pulls_in_needs_room_for_its_pulling_head(three):
    """The backbone tray: trunks of every phase, their heads 60 mm across."""
    tray = three.made.design.cabling._trays
    backbone = [s for s in three.cabling(2).stretches() if "backbone" in s.fill.pathway]
    for s in backbone:
        mix = dict(s.fill.loads)
        through = {a for a, r, _ in three.cabling(2).at(s) if three.of_route(r) == 2}
        by_hand = tray.fill(s.fill.pathway, 1, mix, pulled=through)
        assert (s.fill.limit_pct, s.fill.limited_by) == (by_hand.limit_pct, by_hand.limited_by)
        assert (s.fill.limited_by == "Trunk") == ("Trunk" in through)
    assert any(s.fill.limited_by for s in backbone) and any(
        not s.fill.limited_by for s in backbone)  # fmt: skip
    # trunks of phase 1 that lie there already ask for no room in phase 2: pod 1's own row trays
    first = {f.pathway: f for f in three.cabling(1).fills()}
    then = {f.pathway: f for f in three.cabling(2).fills()}
    row = next(t for t, f in first.items() if t.startswith("Row") and f.limited_by)
    assert first[row].limit_pct < then[row].limit_pct == 50 and not then[row].limited_by
    assert first[row].fill_pct == then[row].fill_pct


def test_h6_a_tray_is_laid_in_the_first_phase_that_uses_it(three):
    whole = three.made.design.cabling
    for w in whole.layout.pathways:
        using = [three.of_route(whole.routes[route]) for tray, route in whole.lies_in()
                 if tray == w.name]  # fmt: skip
        if using:
            assert three.of_tray[w.name] == min(using)
    assert three.of_tray["Corridor 1 backbone tray"] == 1
    assert set(three.of_tray.values()) == {1, 2, 3}
    for n in (1, 2, 3):  # the trays of a phase's layout are those laid by then
        names = {w.name for w in three.layout(n).pathways}
        assert names == {k for k, at in three.of_tray.items() if at <= n}
        assert {f.pathway for f in three.cabling(n).fills()} <= names


def total(lists):
    out = Counter()
    for quantity, *what in (row for rows in lists for row in rows):
        out[tuple(what)] += quantity
    return out


@pytest.mark.parametrize("trays", ["first-use", "phase-1"])
def test_h6_the_parts_add_up_to_the_whole_halls(hall, best, trays):
    got = opened(hall, best, *THREE.phase, trays=trays)
    parts, whole = got.materials, total([materials(best)])
    added = total(parts)
    assert set(added) == set(whole)
    assert all(added[k] == pytest.approx(v) for k, v in whole.items())
    if trays == "phase-1":
        assert set(got.of_tray.values()) == {1} and parts[1:] == [[], []]
        assert got.ends[0].trays == tuple(w.name for w in best.layout.pathways)
    else:
        assert all(parts)


def test_h6_a_fitting_two_trays_share_goes_in_with_the_first(hall, best):
    """The backbone tray is bent out for every row tray when it goes in with pod 1, so nobody cuts
    it over live cabinets: no kit for a bend is left for phase 2."""
    got = opened(hall, best, HallPhase((1,)), HallPhase(rest=True))
    bends = [sum(r[0] for r in rows if r[2].endswith("field-bend-kit")) for rows in got.materials]
    assert bends[0] > 0 and bends[1] == 0


def test_h7_the_cables_to_buy_add_up_line_by_line(hall, three):
    def lines(bills):
        out = Counter()
        for x in (x for b in bills for x in b.summary()):
            out[x.fabric, x.assembly, x.listed_by, x.stock_m] += x.quantity
        return out

    bills = [three.bill(n) for n in (1, 2, 3)]
    whole = bill(hall, three.made.design)
    assert lines(bills) == lines([whole]) and len(lines([whole])) > 2
    assert [b.total()[""] for b in bills] == [e.new_cables for e in three.ends]


# --- power, heat and weight ---


def test_h8_power_and_heat_of_the_cabinets_in_by_then(three):
    from ictdesign.planning.reference import system

    s = system("dgx-gb200")
    for n, pods in ((1, 1), (2, 3), (3, 4)):
        got = three.power(n)
        assert got.it_kw == pytest.approx(pods * (12 * s.rack_kw + 8 * 5), abs=0.1)
        assert got.liquid_kw == pytest.approx(pods * 12 * s.rack_kw * s.liquid_fraction, abs=0.1)
        assert got.air_kw == pytest.approx(got.it_kw - got.liquid_kw)
        assert len(got.unknown) == 4  # the MDA's, which nothing gives a load


def test_h8_power_of_loads_given_by_kind_and_none_at_all(hall, best):
    given = opened(hall, best, HallPhase(rest=True), it_kw={"GPU*": 50, "*": 1},
                   liquid_pct={"GPU*": 80}, rack_systems={})  # fmt: skip
    given = replace(given, hall=replace(given.hall, structure=None))
    got = given.power(1)
    assert (got.it_kw, got.liquid_kw, got.unknown) == (48 * 50 + 36, 48 * 40, ())
    bare = opened(hall, best, HallPhase(rest=True))
    bare = replace(bare, hall=replace(bare.hall, structure=None))
    assert bare.power(1) is None and bare.loads(1) is None


def test_h8_the_floor_load_of_the_cabinets_in_by_then(hall, three):
    ends = three.ends
    area = 22 * 17
    for e, pods in zip(ends, (1, 3, 4), strict=True):
        kg = pods * (12 * GPU_KG + 8 * 900) + 4 * 900
        assert e.loads.average_kn_m2 == pytest.approx(kg * 9.80665e-3 / area, abs=0.006)
        assert len(e.loads.racks) == e.cabinets
    made = three.made
    whole = hall.check_loads(made.design.plan, made.layout, cabling=every_cable(hall, made.design))
    assert ends[-1].loads == whole
    hung = [sum(x.cables_kg_per_m for x in e.loads.overhead) for e in ends]
    assert hung == sorted(hung) and hung[0] < hung[-1]


# --- the way in, and what a phase lacks ---


def on_its_way(route, layout):
    """The cabinets a crate 1.2 m wide would run into on a route."""
    out = set()
    for p, q in zip(route.points, route.points[1:], strict=False):
        across = 0 if p[0] == q[0] else 1
        lo = [min(p[k], q[k]) - (600 if k == across else 0) for k in (0, 1)]
        hi = [max(p[k], q[k]) + (600 if k == across else 0) for k in (0, 1)]
        out |= {r.rack.name for r in layout.racks if boxes_overlap((*lo, *hi), r.box_mm)}
    return out


def test_h9_the_way_in_keeps_to_the_corridors_and_names_the_live_pods(three):
    lines = {p.number: p.lines[0] for p in three.made.design.plan.pods}
    assert [lines[p] for p in (1, 2, 3, 4)] == [0, 1, 3, 4]  # from the dock's wall down
    for end in three.ends:
        (way,) = end.ways
        assert way.load == "Crate" and way.route.door == "Dock"
        assert three.of_cabinet[way.route.rack] == end.number
        assert not on_its_way(way.route, three.made.layout)  # also not over places still empty
        assert not end.problems
    # pods 3 and 4 are past pod 1, on the first line; pod 2 comes after them, on the second
    assert [e.ways[0].pods for e in three.ends] == [(), (1,), (1,)]


def test_h9_a_way_that_a_phase_closes_off_is_a_problem_with_its_place(hall, best):
    wall = Partition("Dust wall", 100, 6900, 21800, 100)  # from wall to wall, after pod 2
    got = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), partition=(wall,)))
    first, second = got.ends
    assert not first.problems
    says = [p for p in second.problems if p.kind == "way-in"]
    assert says and all(set(p.refs) <= {k for k, n in got.of_cabinet.items() if n == 2}
                        for p in says)  # fmt: skip
    assert "Phase 2: Crate can't get to P03" in says[0].message
    assert "Dust wall" in says[0].message and " mm" in says[0].message
    assert second.ways[0].route is None
    # the wall stands only while phase 2 is built
    assert all(k.name != "Dust wall" for n in (1, 2) for k in got.layout(n).floor.keepouts)
    # and one across a cabinet is one
    on = Partition("Screen", 1500, 0, 100, 17000)
    got = opened(hall, best, HallPhase(rest=True, partition=(on,)))
    assert any(p.kind == "partition" and p.refs[0] == "Screen" for p in got.problems)


def test_h9_a_dock_that_opens_later(hall, best):
    got = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), doors=("Dock",)))
    first, second = got.ends
    door = next(p for p in first.problems if p.kind == "door")
    assert door.message == "Phase 1: Crate has no door to come in by: Dock opens in phase 2."
    assert first.ways[0].route is None and second.ways[0].route


def test_h10_an_mda_or_an_exit_that_opens_later_is_named(hall, best):
    got = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), mdas=("A",)))
    (mda,) = [p for p in got.problems if p.kind == "mda"]
    assert mda.message == "Phase 1: 192 of its cables run to MDA A, which opens in phase 2."
    assert mda.refs == ("A",)
    got = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), doors=("Exit", "Dock")))
    (way_out,) = [p for p in got.problems if p.kind == "exit"]
    assert way_out.message.startswith("Phase 1: ") and "opens in phase 2" in way_out.message
    assert way_out.refs == ("Dock",)  # the first that would do alone
    # a hall whose rules have no longest walk still needs a way out
    rules = replace(got.rules, limits=tuple(x for x in got.rules.limits if x.measure != "walk_m"))
    assert "exit" in {p.kind for p in replace(got, rules=rules).problems}
    # with the dock open, one exit less keeps the walks within the rule's 45 m
    got = opened(hall, best, HallPhase((1, 2)), HallPhase((3, 4), doors=("Exit",)))
    assert not got.problems


# --- the files ---


def test_h11_the_tray_study_gives_the_same_fill_for_each_phase(hall, three):
    cabling = three.made.design.cabling
    records = study_files(hall, cabling, phase=three.of_route)["overhead"]
    by = Counter()
    for c in records.cables:
        assert c.phase == three.of_route(cabling.routes[c.route])
        by[c.phase] += c.quantity
    assert [by[n] for n in (1, 2, 3)] == [e.new_cables for e in three.ends]
    assert {c.phase for c in study_files(hall, cabling)["overhead"].cables} == {1}
    # the engine finds each way by itself; a few cabinets' cables keep it to seconds
    few = "*-SPINE1"
    study = study_files(hall, cabling, few, phase=three.of_route)["overhead"]
    study = tray_study_run(study).study
    some = replace(three, made=replace(three.made, design=replace(
        three.made.design, cabling=cabling.only(lambda r: r.a.endswith("SPINE1")
                                                or r.b.endswith("SPINE1")))))  # fmt: skip
    for n in (1, 2, 3):
        engine = {f.pathway: (f.fill_pct, f.limit_pct) for f in study.fills(phase=n) if f.cables}
        ours = {f.pathway: (f.fill_pct, f.limit_pct) for f in some.cabling(n).fills()}
        assert ours == engine


def test_h12_a_plan_for_each_phase_at_one_scale(three):
    d = phase_sheet(three)
    shapes = [s for s, *_ in leaf_shapes(d.items)]
    racks = [s for s in shapes if isinstance(s, Rect) and s.title.startswith("P0")]
    assert len(racks) == 3 * 80 and len({(round(s.w, 6), round(s.h, 6)) for s in racks}) == 1
    looks = {}
    for s in racks:
        looks.setdefault(s.title.partition(": ")[2], set()).add((s.fill, s.stroke, bool(s.dash)))
    assert set(looks) == {"live", "going in now", "still empty"}
    assert len({next(iter(v)) for v in looks.values()}) == 3 == sum(map(len, looks.values()))
    assert {dash for v in looks.values() for *_, dash in v} == {True, False}
    counts = Counter(s.title.partition(": ")[2] for s in racks)
    assert counts == {"going in now": 80, "live": 20 + 60, "still empty": 60 + 20}
    texts = [s.text for s in shapes if isinstance(s, Text)]
    for n, word in ((1, "now"), (2, "empty"), (3, "empty"), (4, "empty")):
        assert f"Pod {n}: {word}" in texts
    assert "Pod 1: live" in texts and "Small hall" in texts and "Phase 2 · 2027-06" in texts
    assert "Dock" in texts and "Exit" in texts and any("ictdesign.dev" in t for t in texts)
    assert any(s.startswith("Plans at 1:") for s in texts)
    for e in three.ends:
        lines = said(e)
        assert f"{e.cabinets} cabinets" in lines[1] and f"{e.cables:,} cables" in lines[1]
        assert e.fullest.pathway in lines[2]
        assert all(line.split(",")[0] in " ".join(texts) for line in lines[:2])
    trays = Counter(s.title.partition(": ")[2] for s in shapes
                    if isinstance(s, Polyline) and "tray:" in s.title)  # fmt: skip
    assert trays["laid now"] == len(three.of_tray)
    x0, y0, x1, y1 = d.bounds()
    assert x0 >= 0 and y0 >= 0 and x1 <= d.view[2] and y1 <= d.view[3]
    assert svg_file(d) == svg_file(phase_sheet(three))


def test_h12_doors_partitions_and_problems_are_on_the_sheet(hall, best):
    wall = Partition("Dust wall", 100, 6900, 21800, 100)
    got = opened(hall, best, HallPhase((1, 2)),
                 HallPhase((3, 4), doors=("Dock",), partition=(wall,)))  # fmt: skip
    texts = [s.text for s, *_ in leaf_shapes(phase_sheet(got).items) if isinstance(s, Text)]
    assert "Dock: opens in phase 2" in texts and "Dust wall" in texts
    assert sum(t.startswith("Problem: ") for t in texts) == len(got.problems)


def test_h12_many_phases_go_on_larger_paper(hall, best):
    one, four = (phase_sheet(opened(hall, best, *p)) for p in (
        (HallPhase(rest=True),), [HallPhase((n,)) for n in (1, 2, 3, 4)]))  # fmt: skip
    assert one.view[2:] == (420, 297) and four.view[2] >= one.view[2]


def test_numbers_in_words():
    assert numbered("pod", ()) == "no pods"
    assert numbered("pod", (3, 1, 2, 5, 6)) == "pods 1 to 3, 5 and 6"


def test_the_command_writes_the_phases(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    phases = ("[buildout]\n[[buildout.phase]]\npods = [1, 2]\nname = 'Day one'\n"
              "[[buildout.phase]]\nrest = true\nmdas = ['A']\n")  # fmt: skip
    (tmp_path / "hall.toml").write_text(SMALL.replace("[search]", phases + "[search]"))
    out = tmp_path / "out"
    code, text, _ = run(tmp_path / "hall.toml", "-o", out, "--quiet", "--study", "P01-SPINE1")
    assert code == 0
    assert "Layout 1 at the end of each phase:" in text
    assert "Note: Phase 1: 192 of its cables run to MDA A, which opens in phase 2." in text
    rows = list(csv.DictReader((out / "layout-1-phases-bom.csv").read_text().splitlines()))
    whole = list(csv.DictReader((out / "layout-1-bom.csv").read_text().splitlines()))
    assert {r["phase"] for r in rows} == {"1", "2"}
    assert sum(int(r["quantity"]) for r in rows) == sum(int(r["quantity"]) for r in whole)
    assert {c["phase"] for c in json.loads((out / "layout-1-study.json").read_text())["cables"]
            if "phase" in c} <= {1, 2}  # fmt: skip
    code, text, _ = run(tmp_path / "hall.toml", "--quiet", "--json")
    first, second = json.loads(text)["phases"]
    assert first["name"] == "Day one" and first["new_pods"] == [1, 2]
    assert second["cabinets"] == 84 and second["ways"][0]["past_live_pods"]
    assert first["it_kw"] > 0 and first["without_load"] > 0


UNDER = """
[raised_floor]
height = 600
weight_kg = {"*" = 900}

[underfloor]
cables = ["*"]
heat_kw = {"*" = 5}

[buildout]
[[buildout.phase]]
pods = [1]
[[buildout.phase]]
rest = true
"""


def test_the_floor_work_of_a_later_phase(tmp_path):
    """#1304: only what a phase adds under a live floor is work for it."""
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "hall.toml").write_text(SMALL + UNDER)
    hall = load(tmp_path / "hall.toml")
    made = finish(hall, search(**hall.request()).designs)[0]
    built = made.buildout
    work = built.floor_work(2, open_most=4)
    laid = {t for t, n in built.of_tray.items() if n == 2}
    said = " ".join(s.what for s in work.steps if s.kind == "runs")
    assert laid and all(t in said for t in laid)
    assert not any(t in said for t, n in built.of_tray.items() if n == 1)
    assert work.floor == made.under.floor  # the last phase ends with the whole floor
    assert 0 < len(work.before.cutouts) < len(work.floor.cutouts)
    assert 0 < len(work.before.changed) < len(work.floor.changed)
    assert work.after_share < 1  # its airflow panels take air from the first pod
    assert built.floor_work(2, open_most=4, spare_m3_per_h=1e6).after_share == 1
    live = {r.rack.name: r.box_mm for r in built.layout(1).racks}
    under = {t for p in work.problems if p.kind == "under-cabinet" for t in p.refs[1:]}
    assert not under & {t for s in work.steps for t in s.tiles}
    assert all(p.refs[0] in live for p in work.problems if p.kind == "under-cabinet")
    with pytest.raises(RuleError, match="Phase 1"):
        built.floor_work(1)
    code, _, err = run(tmp_path / "hall.toml", "-o", tmp_path / "out", "--quiet")
    assert code == 0, err
    rows = list(csv.DictReader((tmp_path / "out/layout-1-floor-work.csv").read_text().splitlines()))
    assert {r["phase"] for r in rows} == {"2"}


def test_a_hall_with_nothing_under_its_floor_has_no_floor_work(three):
    with pytest.raises(RuleError, match="underfloor"):
        three.floor_work(2)
