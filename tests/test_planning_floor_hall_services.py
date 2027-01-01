"""Power, coolant and busways over the rows of a planned hall (S1 to S12 of the test catalog of
#994, #1139)."""

import csv
import doctest
import io
import json
import math
import re
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.api import hall_plan
from ictdesign.cli import main
from ictdesign.draw import svg_file
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.pathways.components import components
from ictdesign.pathways.services import check_services
from ictdesign.pathways.trapezes import carried_mm, check_trapezes, fit_trapezes, with_services
from ictdesign.planning.floor import hall_services as services_module
from ictdesign.planning.floor import power_sheet as sheet_module
from ictdesign.planning.floor.hall_file import example_texts, loads
from ictdesign.planning.floor.hall_parts import materials, model
from ictdesign.planning.floor.hall_results import device_plans, finish, plan, results
from ictdesign.planning.floor.hall_services import HallPower, HallService
from ictdesign.planning.floor.overhead import check_overhead, overhead_section
from ictdesign.planning.floor.part_list import check_ids, ids_in
from ictdesign.planning.floor.power_sheet import power_sheet
from ictdesign.planning.floor.quantities import quantities
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.structural_loads import structural_loads
from ictdesign.spaces.cooling import fluid

from .test_planning_floor_phases import SMALL

# four pods of 20 cabinets and an MDA of 4, in a room with places for their cooling units
HALL = SMALL.replace("length_mm = 22000", "length_mm = 30000").replace("21900", "29900")
POWER = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
"""
PIPES = """
[[service]]
kind = "coolant-supply"
back_mm = 850
elevation_mm = 2900
size = "dn150"
[[service]]
kind = "coolant-return"
back_mm = 1050
elevation_mm = 2900
size = "dn150"
"""
GPU_KW, LIQUID = 120.0, 0.85  # NVIDIA's DGX GB200 rack
PIPE_KG_PER_M = 35.0


def planned(text, rules=None):
    """A hall and its best layout, finished."""
    hall = loads(text)
    rules = rules or loads_rules()
    found = search(**hall.request(rules))
    made = finish(hall, found.designs[:1], rules)
    return hall, rules, found, made


def loads_rules():
    from ictdesign.planning.floor.rules import loads as rules

    return rules(example_texts()[1])


@pytest.fixture(scope="module")
def whole():
    return planned(HALL + POWER + PIPES)


@pytest.fixture(scope="module")
def best(whole):
    return whole[3][0]


@pytest.fixture(scope="module")
def plain():
    """The same hall with neither."""
    return planned(HALL)


def served(best, *services, power=None):
    """The best layout's plan with other services over it."""
    d = best.design
    return services_module.serve(d.plan, d.layout, power, services)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-plan", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


def kinds(problems):
    return Counter(p.kind for p in problems)


@pytest.mark.parametrize("module", [services_module, sheet_module])
def test_the_examples_run(module):
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


# --- the file ---


def test_s1_a_hall_with_neither_is_as_before(plain, tmp_path):
    hall, rules, found, (made,) = plain
    assert hall.power is None and hall.service == () and hall.kept_positions() == 0
    assert made.served is None and not made.layout.connections and not made.layout.service_runs
    said = results(hall, rules, found, [made])
    assert "power" not in said and not any("cooling" in n for n in said["notes"])
    assert "SERVICE" not in dict(hall.request(rules)["racks"].network)
    # the commented lines of the example file change nothing
    text = example_texts()[0]
    assert "# [power]" in text and "# [[service]]" in text and loads(text).power is None
    # a hall without them leaves no power sheet behind
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "hall.toml").write_text(HALL)
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "layout-1-power.svg").write_text("old")
    code, _, _ = run(tmp_path / "hall.toml", "-o", tmp_path / "out", "--quiet")
    assert code == 0 and not (tmp_path / "out" / "layout-1-power.svg").exists()


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("[power]\n", "say what the cabinets draw"),
        ('[power]\nrack_systems = {"GPU*" = "nope"}\n', "power: .*nope"),
        ('[power]\nit_kw = {"*" = -1}\n', "power: "),
        ('[power]\nit_kw = {"*" = 5}\nliquid_pct = {"GPU*" = 80}\n', "GPU. has no load"),
        ('[power]\nit_kw = {"*" = 5}\npositions = -1\n', "0 positions or more"),
        ('[power]\nit_kw = {"*" = 5}\nbusway = "track-9a"\n', "track-9a"),
        ("[[service]]\nkind = 'telecom-tray'\nback_mm = 300\nelevation_mm = 3000\n", "trays"),
        ("[[service]]\nkind = 'steam'\nback_mm = 300\nelevation_mm = 3000\n", "steam"),
    ],
)
def test_what_cannot_be_is_an_error_that_says_so(text, says):
    with pytest.raises(RuleError, match=says):
        loads(HALL + text).kept_positions()


# --- the load ---


def test_s2_the_load_of_every_row_and_pod_is_a_hand_sum(best):
    power = best.served.power
    pods = [p for p in power.pods if p.name.startswith("Pod")]
    # 12 GPU cabinets, 6 NET and 2 SPINE
    it, liquid = 12 * GPU_KW + 8 * 10, 12 * GPU_KW * LIQUID
    assert [(p.heat_kw, p.liquid_kw, p.air_kw) for p in pods] == [(it, liquid, it - liquid)] * 4
    pg25 = fluid("pg25")
    flow = liquid * 60_000 / (pg25.density_kg_per_m3 * pg25.cp_kj_per_kg_c * 10)
    assert pods[0].flow_lpm == pytest.approx(flow, rel=1e-3)
    unit = power.gear[0].item
    assert liquid < unit.cooling_w / 1000 and flow < unit.flow_lpm  # so one does, and one spare
    assert [(p.cdus_needed, p.cdus) for p in pods] == [(1, 2)] * 4
    # each unit takes 74 kW of its own
    assert [p.feed_kw for p in pods] == [it + 2 * 74] * 4
    # 1,000 A at 415 V to 80 %; three of four paths carry the row
    busway_kw = math.sqrt(3) * 415 * 1000 * 0.8 / 1000
    rows = {r.name: r for r in power.rows}
    racks = best.served.rows["Row 2"]
    gpus = sum("GPU" in r.rack.name for r in racks)
    units = [g for g in power.gear if g.row == "Row 2"]
    assert rows["Row 2"].load_kw == gpus * GPU_KW + (len(racks) - gpus) * 10
    assert rows["Row 2"].busway_kw == pytest.approx(busway_kw, abs=0.1)
    assert rows["Row 2"].busways_per_path == math.ceil(
        (rows["Row 2"].load_kw + 74 * len(units)) / (3 * busway_kw))  # fmt: skip


def test_s2_a_cabinet_with_no_load_is_named(best):
    found = served(best, power=HallPower(rack_systems={"GPU*": "dgx-gb200"}, it_kw={"NET": 10}))
    (p,) = [p for p in found.check(found.layout, joins=False) if p.kind == "load"]
    assert "MDA-A-01" in p.refs and "P01-SPINE1" in p.refs and "P01-SU01-NET" not in p.refs


# --- the cooling units' places ---


def test_s3_each_pod_keeps_the_places_its_load_needs():
    hall = loads(HALL + POWER)
    assert hall.power.unit_positions() == 3  # 1,657 mm of 600 mm positions
    assert hall.kept_positions() == 2 * 3
    assert dict(hall.request(loads_rules())["racks"].network)["SERVICE"] == 6
    more = loads(HALL + POWER.replace("[power]", "[power]\npositions = 9"))
    assert more.kept_positions() == 9
    assert loads(HALL + POWER.replace("[power]", "[power]\npositions = 0")).kept_positions() == 0


def test_s3_the_units_stand_side_by_side_in_their_own_pods_places(best):
    gear = best.served.gear
    assert Counter(g.pod for g in gear) == {f"Pod {n}": 2 for n in (1, 2, 3, 4)}
    racks = [r.box_mm for r in best.layout.racks]
    assert not [g for g in gear for b in racks if boxes_overlap(g.box_mm, b)]
    assert not kinds(best.served.check(best.layout, best.design.cabling))["cdu"]


def test_s3_the_search_says_what_the_places_cost():
    # a room its four pods fill, with no places to spare
    small = HALL.replace("length_mm = 30000", "length_mm = 18000").replace("29900", "17900")
    hall, rules, found, made = planned(small + POWER)
    notes = results(hall, rules, found, made)["notes"]
    (note,) = [n for n in notes if "positions each pod keeps" in n]
    now, before = len(found.best.plan.pods), 4
    assert now < before
    assert f"{before} fit on the floor without them, and {now} with them" in note


# --- services over the rows ---


def test_s4_a_service_runs_over_its_rows_at_its_distance_behind_the_front(best):
    found = served(
        best,
        HallService("coolant-supply", 850, 3000, "dn100", rows="1-3"),
        HallService("dc-busbar", 500, 3300, rows="4"),
        HallService("ac-busway", 300, 3300, "track-400a", rows="1"),
        HallService("power-tray", 200, 3500, "generic:ladder-12x4", rows="2"),
    )
    lay = found.layout
    by_row = {}
    for name, row in found.row_of.items():
        by_row.setdefault(row, set()).add(name)
    assert by_row == {
        "Row 1": {"Row 1 coolant supply", "Row 1 ac busway"},
        "Row 2": {"Row 2 coolant supply", "Row 2 power tray"},
        "Row 3": {"Row 3 coolant supply"},
        "Row 4": {"Row 4 DC busbar"},
    }
    back = {"coolant supply": 850, "DC busbar": 500, "ac busway": 300, "power tray": 200}
    lines = [(r.name, r.points) for r in lay.service_runs]
    lines += [(w.name, w.points) for w in lay.pathways if w.name in found.row_of]
    assert len(lines) == 6
    facing = set()
    for name, ((x0, y0), (x1, y1)) in lines:
        row = found.row_of[name]
        racks = found.rows[row]
        boxes = [r.box_mm for r in racks]
        assert y0 == y1
        assert min(x0, x1) <= min(b[0] for b in boxes)
        assert max(x0, x1) >= max(b[2] for b in boxes)
        away = back[name.removeprefix(f"{row} ")]
        north = racks[0].facing == "north"
        facing.add(north)
        front = boxes[0][1] if north else boxes[0][3]
        assert y0 == pytest.approx(front + away if north else front - away)
    assert facing == {True, False}


def test_s4_left_out_the_rows_are_those_that_use_it(best):
    cooled = {r.name.removesuffix(" coolant supply") for r in best.layout.service_runs
              if r.kind == "coolant-supply" and r.name in best.served.row_of}  # fmt: skip
    with_gpus = {row for row, racks in best.served.rows.items()
                 if any("GPU" in r.rack.name for r in racks)}  # fmt: skip
    assert cooled == with_gpus and "Row 5" not in cooled  # an MDA's


def test_s5_what_cannot_run_there_is_named_with_its_limit(best):
    with pytest.raises(RuleError, match=r"service coolant-supply: .*dn999"):
        HallService("coolant-supply", 850, 3000, "dn999")
    with pytest.raises(RuleError, match=r"service power-tray: .*nope"):
        HallService("power-tray", 850, 3000, "generic:nope")
    with pytest.raises(RuleError, match='rows is a list of numbers such as "1-4, 9"'):
        HallService("dc-busbar", 850, 3000, rows="first")
    found = served(
        best,
        HallService("coolant-supply", 850, 1800, "dn100", rows="1"),
        HallService("coolant-return", 850, 3950, "dn100", rows="2"),
        HallService("dc-busbar", 500, 3300, rows="3, 44"),
    )
    said = {p.kind: p.message for p in found.check(found.layout, joins=False)}
    assert said["no-row"] == "The dc busbar runs over Row 44, and the layout has 10 rows."
    assert said["service-low"] == (
        "Row 1 coolant supply is 1,800 mm high, lower than the 2,000 mm cabinets of Row 1."
    )
    assert said["service-high"] == (
        "Row 2 coolant return reaches 4,064 mm over Row 2, over the 4,000 mm ceiling."
    )


def test_s6_what_runs_into_a_service_is_named_with_the_gap(best):
    assert not check_overhead(best.layout)
    tray = next(w for w in best.layout.pathways if w.name == "Row 1 tray")
    found = served(
        best,
        HallService("coolant-supply", 535, tray.elevation_mm, "dn100", rows="1"),
        HallService("coolant-return", 850, 3300, "dn100", rows="2"),
        HallService("dc-busbar", 850, 3300 - 252, rows="2"),
        HallService("coolant-supply", 535, 3300, "dn100", rows="3", drip_pan=True),
        HallService("coolant-supply", 535, 3300, "dn100", rows="4"),
    )
    said = {}
    for p in check_services(found.layout):
        said.setdefault(p.kind, []).append(p)
    (clash,) = said["service-clash"]
    assert set(clash.refs) == {"Row 1 coolant supply", "Row 1 tray"}
    gap = next(p for p in said["service-gap"] if "Row 2 DC busbar" in p.refs)
    assert re.search(r"Row 2 \w.* is 20 mm from Row 2 .*; keep \d+ mm\.", gap.message)
    over = {p.refs for p in said["pipe-above"]}
    assert ("Row 4 coolant supply", "Row 4 tray") in over
    assert ("Row 2 coolant return", "Row 2 DC busbar") in over
    assert not [p for p in over if p[0].startswith("Row 3")]  # it has a drip pan


# --- coolant ---


def test_s7_the_flow_and_the_smallest_pipe_that_does(whole, best):
    flows = {f.row: f for f in best.served.flows()}
    pg25 = fluid("pg25")
    for row, f in flows.items():
        gpus = sum("GPU" in r.rack.name for r in best.served.rows[row])
        kw = gpus * GPU_KW * LIQUID
        assert f.liquid_kw == kw
        flow = kw * 60_000 / (pg25.density_kg_per_m3 * pg25.cp_kj_per_kg_c * 10)
        assert f.flow_lpm == pytest.approx(flow, rel=1e-3)
        assert f.problem() is None
    small = served(best, HallService("coolant-supply", 850, 2900, "dn100"), power=whole[0].power)
    wrong = [p for p in small.check(small.layout, joins=False) if p.kind == "pipe-size"]
    assert {p.refs[0] for p in wrong} == {"Row 2", "Row 4", "Row 8", "Row 10"}
    assert "Row 2 needs 1,512 L/min of coolant for 1,020 kW" in wrong[0].message
    assert "one is meant for 1,300 L/min; dn150 is the smallest that does" in wrong[0].message
    # over the most a pipe takes is an error, not a warning
    hot = replace(whole[0].power, rise_c=5)
    small = served(best, HallService("coolant-supply", 850, 2900, "dn100"), power=hot)
    worst = [p for p in small.check(small.layout, joins=False) if p.refs[0] == "Row 2"]
    assert [(p.kind, p.severity) for p in worst if p.kind == "pipe-size"] == [
        ("pipe-size", "error")
    ]


# --- to each cabinet ---


def test_s8_every_cabinet_gets_what_it_needs(best):
    lay = best.layout
    kind = {r.rack.name: r for r in lay.racks}
    got = {k: Counter() for k in kind}
    for c in lay.connections:
        got[c.rack][c.service] += 1
        assert c.bend_radius_mm > 0 and c.points[0][2] > c.points[-1][2]
    for name, n in got.items():
        assert n["power"] == 4, name  # a whip from each path
        assert n["coolant"] == (2 if "GPU" in name else 0), name  # an air-cooled one gets no hose
        assert n["telecom"] >= 1, name
    # the hose and the bundle are the cabinet's own: 102 kW, and 72 cords of 3 mm at half full
    od = {(c.service, c.rack): c.od_mm for c in lay.connections}
    assert od["telecom", "P01-SU01-GPU1"] == pytest.approx(math.sqrt(72 * 9 / 0.5), abs=0.1)
    assert od["coolant", "P01-SU01-GPU1"] == 67


def test_s8_a_cabinet_that_cannot_take_them_is_named(best):
    said = best.served.check(best.layout, best.design.cabling)
    left = [p for p in said if p.kind == "no-connection"]
    assert left and all(
        "bundles from" in p.message and "mm wide has room" in p.message for p in left
    )
    fits = Counter(c.rack for c in best.layout.connections if c.service == "telecom")
    p = next(p for p in left if p.refs[0] == "MDA-A-01")
    assert p.message.startswith(f"{fits['MDA-A-01']} of the ")
    # with no opening in its roof there is no way in
    racks = [replace(r, rack=replace(r.rack, rack_type=replace(r.rack.rack_type, openings=())))
             if r.rack.name == "P01-SU01-GPU1" else r for r in best.layout.racks]  # fmt: skip
    shut = best.served.connect(replace(best.layout, racks=racks, connections=[]),
                               best.design.cabling)  # fmt: skip
    named = {p.refs[0] for p in best.served.check(shut, best.design.cabling) if p.refs}
    assert "P01-SU01-GPU1" in named


# --- what holds them ---


def test_s9_hangers_carry_each_service_at_its_own_weight(best):
    lay = best.layout
    pipe = next(r for r in lay.service_runs if r.name == "Row 2 coolant supply")
    # 168.3 mm outside, 3.4 mm wall, full of coolant
    bore = 0.1683 - 2 * 0.0034036
    steel = math.pi / 4 * (0.168275**2 - bore**2) * 8000
    coolant = math.pi / 4 * bore**2 * 1020
    assert pipe.kg_per_m == pytest.approx(steel + coolant, rel=0.02)
    # the trapezes of a pipe alone carry all of it between them, and one in the middle of a pipe
    # that runs on over it is checked for up to a quarter more than its halfway share
    usual = replace(pipe, support_mm=None)
    alone = replace(lay, pathways=[], service_runs=[usual], connections=[], service_fittings=[])
    frames = check_trapezes(alone)
    length_m = math.dist(*pipe.points) / 1000
    share_m = sum(carried_mm(components(with_services(alone)[0])).values()) / 1000
    assert length_m < share_m < 1.25 * length_m
    rods_kg = sum(a.load_kg for _, r in frames for a in r.anchors)
    assert rods_kg == pytest.approx(share_m * pipe.kg_per_m, rel=0.03)  # and the struts' own


def test_s9_no_rod_goes_through_a_service(best):
    hung, _ = with_services(best.layout)
    solid = [(w, b) for w in hung.pathways for b in w.boxes()]
    assert len([w for w in hung.pathways if "coolant" in w.name and "Row" in w.name]) == 16
    for t, _ in fit_trapezes(best.layout, share=True):
        for h, (x, y) in zip(t.frame.hangers, t.rods, strict=True):
            for w, (x0, y0, x1, y1) in solid:
                beside = w.elevation_mm >= h.top_mm or w.elevation_mm + w.depth_mm <= h.bottom_mm
                assert beside or not (x0 < x < x1 and y0 < y < y1), (t.frame.name, w.name)


def test_s10_the_hung_load_has_the_services_in_it(best):
    lay = replace(best.layout, tap_boxes=[], service_fittings=[])
    whole, bare = structural_loads(lay), structural_loads(replace(lay, service_runs=[]))
    more = sum(math.dist(*r.points) / 1000 * r.kg_per_m for r in lay.service_runs)
    assert whole.hanging.weight_kg - bare.hanging.weight_kg == pytest.approx(more, rel=0.001)
    pipe = next(x for x in whole.overhead if x.name == "Row 2 coolant supply")
    assert pipe.full_kg_per_m == next(r.kg_per_m for r in lay.service_runs)
    # the busways are in both, at their own weight
    assert next(x for x in bare.overhead if "busway" in x.name).full_kg_per_m == pytest.approx(27.7)
    # and the cooling units stand on the floor
    rack = structural_loads(lay, gear=best.served.gear).racks[-1]
    assert rack.name in {g.name for g in best.served.gear} and rack.weight_kg == 3129.8


# --- phases ---

PHASES = """
[buildout]
[[buildout.phase]]
pods = [1, 2]
[[buildout.phase]]
rest = true
"""


def test_s11_a_rows_services_go_in_with_the_first_pod_that_uses_it(best):
    _, _, _, (made,) = planned(HALL + POWER + PIPES + PHASES)
    b = made.buildout
    row_of, mains = made.served.row_of, {m.name: m.pod for m in made.served.mains}
    pod_rows = {}
    for r in made.layout.racks:
        if r.space and r.space.name.startswith("Pod"):
            pod_rows.setdefault(r.group.name, set()).add(int(r.space.name.split()[1]))
    assert set(b.of_service) == {*row_of, *mains}
    for name, phase in b.of_service.items():
        if name in mains:
            assert phase == (1 if mains[name] in ("Pod 1", "Pod 2") else 2), name
            continue
        pods = pod_rows.get(row_of[name], set())
        assert phase == (1 if pods & {1, 2} or not pods else 2), name
    first, last = b.layout(1), b.layout(2)
    assert {r.name for r in first.service_runs} == {
        r.name for r in made.layout.service_runs if b.of_service[r.name] == 1
    }
    there = {r.rack.name for r in first.racks}
    assert {c.rack for c in first.connections} <= there
    # the last phase is the finished hall
    assert {r.name for r in last.service_runs} == {r.name for r in best.layout.service_runs}
    assert len(last.connections) == len(best.layout.connections)
    ends = b.ends
    assert ends[0].power.it_kw == 2 * 1520 + 40
    assert ends[-1].power.it_kw == best.served.power.heat_kw
    assert Counter(g.split()[1] for g in ends[0].gear) == {"1": 2, "2": 2}
    # and the parts of the phases add up to the hall's
    whole = Counter()
    for phase in b.materials:
        for n, _, part, *_ in phase:
            whole[part] += n
    assert whole["generic:cdu-2mw"] == 8 and whole["generic:coolant-hose-67"] == 96


# --- what comes out ---


def test_s12_the_parts_list_counts_them(best):
    lines = {part: n for n, _, part, *_ in materials(best)}
    assert lines["generic:cdu-2mw"] == 8
    assert lines["generic:coolant-hose-67"] == 48 * 2
    assert lines["generic:power-whip-32"] == 84 * 4
    pipes = [r for r in best.layout.service_runs if r.size == "dn150"]
    assert lines["pipe:dn150"] == pytest.approx(sum(math.dist(*r.points) for r in pipes) / 1000,
                                                abs=0.001)  # fmt: skip
    q = quantities(best.layout)
    assert "pipe:dn150" in {x.part for x in q.lines}
    assert not any("pipes" in n for n in q.notes)


def test_a_unit_has_one_id_on_the_plan_and_in_the_model(whole, best):
    units = {f"keepout:{g.name}" for g in best.served.gear}
    drawn, there = ids_in(plan(whole[0], best.design, best)), ids_in(model(best))
    assert units and units <= set(drawn) and units <= set(there)
    assert check_ids(drawn, there) == []


def test_s12_the_building_model_has_them_with_their_own_types(best):
    m = model(best)
    of = Counter((e.ifc_class, e.predefined) for e in m.elements)
    names = {e.name: e for e in m.elements}
    assert names["Row 2 coolant supply"].ifc_class == "IfcPipeSegment"
    assert of["IfcHeatExchanger", "PLATE"] == 8
    bus = [e for e in m.elements if e.predefined == "BUSBARSEGMENT"]
    assert bus and all(e.ifc_class == "IfcCableSegment" for e in bus)
    assert not [e for e in m.elements if e.predefined == "CABLETRUNKINGSEGMENT"]


def test_s12_the_drawings_show_them(whole, best):
    hall = whole[0]
    drawn = svg_file(plan(hall, best.design, best)).decode()
    assert "Pod 1 CDU 1" in drawn and "Coolant supply" in drawn
    section = svg_file(overhead_section(best.layout)).decode()
    assert "coolant" in section and "busway" in section
    assert "power" not in device_plans(best)
    sheet = svg_file(power_sheet(best.served, best.layout, hall.name)).decode()
    text = re.sub(r"<[^>]+>", " ", sheet)
    for words in ("Small hall: power and cooling", "1,520 *", "1,224 *", "2 (1 needed) *",
                  "to be confirmed", "GPU* racks 120 kW"):  # fmt: skip
        assert words in text, words
    # with every value given, there is no star
    own = replace(hall.power, rack_systems={}, it_kw={"GPU*": 120, "*": 10},
                  liquid_pct={"GPU*": 85}, rise_c=10, cdu_spare=1, voltage_v=415,
                  utilization_pct=80, paths=4, spare_paths=1)  # fmt: skip
    found = services_module.serve(best.design.plan, best.design.layout, own, ())
    text = re.sub(r"<[^>]+>", " ", svg_file(power_sheet(found, found.layout)).decode())
    assert "1,520 " in text and "1,520 *" not in text


def test_s12_the_command_and_the_tool_say_them(whole, tmp_path):
    hall, rules, found, made = whole
    said = results(hall, rules, found, made)
    assert said["power"]["it_kw"] == 6120 and len(said["power"]["assumed"]) >= 5
    assert said["power"]["connections"]["coolant"] == 96
    assert json.loads(json.dumps(said["power"])) == said["power"]
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "hall.toml").write_text(HALL + POWER + PIPES)
    code, out, _ = run(tmp_path / "hall.toml", "-o", tmp_path / "out", "--json", "--quiet",
                       "--model")  # fmt: skip
    assert code == 0 and json.loads(out)["power"]["it_kw"] == 6120
    assert (tmp_path / "out" / "layout-1-power.svg").is_file()
    parts = list((tmp_path / "out").glob("*parts*.csv"))
    assert any("generic:cdu-2mw" in str(list(csv.reader(p.open()))) for p in parts)
    r = hall_plan(HALL + POWER + PIPES, example_texts()[1])
    assert r["power"]["it_kw"] == 6120
