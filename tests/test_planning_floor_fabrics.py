"""Fabrics over one hall, on and off by scenario (F1 to F10 of the test catalog of #994)."""

import csv
import doctest
import hashlib
import io
import json
import math
from dataclasses import replace

import pytest

from ictdesign import api
from ictdesign.cli import main
from ictdesign.draw import Rect, Text
from ictdesign.planning.floor import fabrics as module
from ictdesign.planning.floor.fabrics import Scenario, add_fabrics, cable_list, compare
from ictdesign.planning.floor.hall_file import example, example_texts, load, loads
from ictdesign.planning.floor.hall_results import every_cable, finish, plan, results
from ictdesign.planning.floor.mirror import mirror_room, row_plans_for_both
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import pod_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.floor import floor_plan

from .test_planning_floor_pod_cables import CABLES, COPPER, CORD, TRUNK, one_pod, placed, wire
from .test_planning_floor_pods import SMALL, small_plan, small_room
from .test_planning_floor_rows import SIZES

PRODUCTION = tuple(replace(c, fabric="Production") for c in CABLES if c.assembly is not COPPER)
OOBM = (
    PodCable(COPPER, "R*", "NET", 18, within="su", fabric="OOBM"),
    PodCable(COPPER, "NET", "SPINE", 2, tray_tier=2, fabric="OOBM"),
)
STORAGE = (PodCable(TRUNK, "NET", "MDA-A-*", 6, "hall", True, 2, "Storage"),)

MAP = """
format = "ictdesign.fabric-map"
schema = 1
name = "OOBM"

[[assembly]]
name = "Patch cord"
build = "8P8C -> 8P8C, Cat6A, 30 m"

[[cable]]
assembly = "Patch cord"
a = "GPU*"
b = "NET"
quantity = 30
within = "su"
"""
STORE = """
[[cable]]
fabric = "Storage"
assembly = "MPO trunk"
a = "NET"
b = "MDA-A-*"
quantity = QUANTITY
within = "hall"
in_turn = true
tray_tier = 2
"""
OURS = example_texts()[0].replace("[[cable]]", '[[cable]]\nfabric = "Production"')


def test_the_example_runs():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def fills(got):
    return {(f.pathway, f.tier): f for f in got.fills()}


# --- the cables ----------------------------------------------------------------------------


def test_f1_a_hall_with_no_fabrics_is_as_it_was():
    h, rules = loads(example_texts()[0]), example().ruleset()
    found = search(**h.request(rules))
    # the example's cabinets and fills before there were fabrics
    where = repr([[(r.rack.name, r.box_mm, r.facing) for r in d.layout.racks]
                  for d in found.designs])  # fmt: skip
    assert hashlib.sha256(where.encode()).hexdigest()[:16] == "1000e875d0fa7ac4"
    full = repr([[(f.pathway, f.tier, f.cables, f.fill_pct) for f in d.cabling.fills()]
                 for d in found.designs])  # fmt: skip
    assert hashlib.sha256(full.encode()).hexdigest()[:16] == "a55a1d3e59a15fcd"
    assert (h.fabrics(), h.scenarios(), h.planned()) == ((), (), None)
    assert "scenarios" not in results(h, rules, found)
    assert "fabrics" not in h.request(rules)
    assert not any(k.startswith("fabrics") for k in plan(h, found.best).layers)


def test_f2_two_fabrics_by_hand():
    p = one_pod()  # two SUs of NET, R1 and R2, and two spines, in two rows
    two = [PodCable(CORD, "NET", "SPINE", 100, fabric="Production"),
           PodCable(COPPER, "R*", "NET", 10, within="su", fabric="OOBM")]  # fmt: skip
    got = cabling(p, placed(p), two)
    assert got.fabrics == ("Production", "OOBM")
    by = {f: [(r.route, r.quantity) for r in got.runs if r.fabric == f] for f in got.fabrics}
    assert by["Production"] == [
        ("P01-SU01-NET to P01-SPINE1", 100), ("P01-SU01-NET to P01-SPINE2", 100),
        ("P01-SU02-NET to P01-SPINE1", 100), ("P01-SU02-NET to P01-SPINE2", 100)]  # fmt: skip
    assert by["OOBM"] == [
        ("P01-SU01-R1 to P01-SU01-NET", 10), ("P01-SU01-R2 to P01-SU01-NET", 10),
        ("P01-SU02-R1 to P01-SU02-NET", 10), ("P01-SU02-R2 to P01-SU02-NET", 10)]  # fmt: skip
    tray = next(w for w in got.layout.pathways if w.name == "Row 1 tray")
    room_mm2 = tray.width_mm * tray.depth_mm
    # each row: 200 cords cross the corridor; 20 patch cords come from R1 and R2 at the most
    for name, most in (("Production", 200 * math.pi * 1.5**2), ("OOBM", 20 * math.pi * 3.775**2)):
        alone = got.on(name)
        assert {f.pathway for f in alone.fills()} == {"Row 1 tray", "Row 2 tray"}
        assert max(f.fill_pct for f in alone.fills()) <= 100 * most / room_mm2 + 0.01
    assert got.on("Production").fills()[0].fill_pct == pytest.approx(
        100 * 200 * math.pi * 1.5**2 / room_mm2, abs=0.01)  # fmt: skip


def test_f3_fabrics_together_are_the_sum_of_each_alone():
    p = fit_pods(small_room([(12_300, 12_800, 12_700, 13_200)]), SIZES, SMALL).best
    got = cabling(p, placed(p), (*PRODUCTION, *OOBM), slack_mm=500)
    alone = {f: got.on(f) for f in got.fabrics}
    shared = 0
    for s in got.stretches():
        area = got.area_mm2(s)
        for f, one in alone.items():
            inside = [x for x in one.stretches()
                      if (x.fill.pathway, x.fill.tier) == (s.fill.pathway, s.fill.tier)
                      and x.start_mm <= s.start_mm and s.end_mm <= x.end_mm]  # fmt: skip
            assert area.get(f, 0) == pytest.approx(
                sum(one.area_mm2(x).get(f, 0) for x in inside))  # fmt: skip
        tray = next(w for w in got.layout.pathways if w.name == s.fill.pathway)
        assert s.fill.fill_pct == pytest.approx(
            100 * sum(area.values()) / (tray.width_mm * tray.depth_mm), abs=0.02)  # fmt: skip
        shared += len(area) == 2
    assert shared  # some trays carry both, in one tray tier
    study = {(f.pathway, f.tier): f.fill_pct for f in got.study().fills() if f.cables}
    assert {k: f.fill_pct for k, f in fills(got).items()} == pytest.approx(study, abs=0.1)


def test_f4_a_fabric_off_and_on_again():
    p = small_plan()
    got = cabling(p, placed(p), (*PRODUCTION, *OOBM, *STORAGE))
    off = got.on("Production", "Storage")
    assert off.runs == tuple(r for r in got.runs if r.fabric != "OOBM")
    assert {k: got.routes[k] for k in off.routes} == off.routes
    again = got.on("Production", "OOBM", "Storage")
    assert repr(again) == repr(got)
    assert (again.loads, again.stretches()) == (got.loads, got.stretches())
    # a fabric keeps its ways when it is laid with others, or when others are turned off
    assert got.on("Storage").routes.items() <= got.routes.items()


# --- scenarios -----------------------------------------------------------------------------


def test_f5_scenarios_side_by_side():
    p, rules = small_plan(), example().ruleset()
    got = cabling(p, placed(p), (*PRODUCTION, *OOBM, *STORAGE))
    names = {"Production": ("Production",), "With OOBM": ("Production", "OOBM"),
             "All": ("Production", "OOBM", "Storage")}  # fmt: skip
    side = compare(got, [Scenario(*x) for x in names.items()], rules)
    for x in side:
        on = got.on(*names[x.scenario.name])
        assert x.cables == sum(n.quantity for n in on.loads)
        # a tray with trunks keeps room for their grips, so its limit is lower
        worst = max(on.fills(), key=lambda f: f.fill_pct / min(f.limit_pct, 50))
        most = min(worst.limit_pct, 50)
        assert (x.fill_pct, x.limit_pct, x.keeps) == (
            worst.fill_pct, most, worst.fill_pct <= most)  # fmt: skip
        assert sum(x.adds.values()) == pytest.approx(100)
        assert x.adds_most in names[x.scenario.name]
    assert [x.cables for x in side] == sorted(x.cables for x in side)
    # with a fat enough fabric, it is named and the limit is broken
    fat = cabling(p, placed(p), (*PRODUCTION, replace(STORAGE[0], quantity=400)))
    [one, every] = compare(
        fat, [Scenario("One", ("Production",)), Scenario("All", fat.fabrics)], rules
    )
    assert one.keeps and one.adds_most == "Production"
    assert not every.keeps and every.adds_most == "Storage" and every.fill_pct > 50
    tight = rules.changed(next(r.id for r in rules.limits if r.measure == "tray_fill_pct"), 1)
    [x] = compare(got, [Scenario("One", ("Production",))], tight)
    assert (x.limit_pct, x.keeps) == (1, False)  # the rule file's limit counts too


def hall(quantity, scenario=""):
    text = OURS + (f'scenario = "{scenario}"\n' if scenario else "")
    text += STORE.replace("QUANTITY", str(quantity))
    return loads(text + '\n[[scenario]]\nname = "Day one"\nfabrics = ["Production"]\n')


def test_f6_the_search_names_the_fabric_that_overfills_a_tray(monkeypatch):
    from ictdesign.planning.floor import search as searching

    monkeypatch.setattr(searching, "starts", lambda s, first=searching.starts: first(s)[:1])
    rules = example().ruleset()
    [limit] = [x for x in rules.limits if x.measure == "tray_fill_pct"]
    h = hall(20)
    found = search(**h.request(rules))
    assert found.broken[limit.id]
    assert found.crowded.startswith("With Production and Storage on, Row ")
    assert " % full; the limit is 50 %. Storage adds most to it." in found.crowded
    without = hall(20, "Day one")
    assert without.request(rules)["fabrics"] == ("Production",)
    day_one = search(**without.request(rules))
    assert not day_one.broken and not day_one.crowded
    best = day_one.best
    assert best.cabling.fabrics == ("Production",)
    assert found.best.goals["pods"] < best.goals["pods"]
    # the layout it keeps is one the first search leaves out
    side = {x.scenario.name: x.keeps
            for x in compare(every_cable(without, best), without.scenarios(), rules)}  # fmt: skip
    assert side == {"Day one": True, "All fabrics": False}
    said = results(without, rules, day_one)
    assert said["planned_for"] == "Day one"
    assert [x["keeps"] for x in said["scenarios"]] == [True, False]


# --- the files -----------------------------------------------------------------------------


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "oobm.toml").write_text(MAP)
    ours = OURS.replace('rules = "rules.toml"', 'rules = "rules.toml"\nfabric_maps = ["oobm.toml"]')
    (tmp_path / "one.toml").write_text(ours)
    (tmp_path / "two.toml").write_text(ours.replace("sus = 8", "sus = 6"))
    (tmp_path / "bad.toml").write_text(ours.replace('"GPU', '"CPU'))
    return tmp_path


def test_f7_one_map_for_several_halls(folder):
    one, two = (load(folder / f"{n}.toml") for n in ("one", "two"))
    mine = [[c for c in h.cables() if c.fabric == "OOBM"] for h in (one, two)]
    assert mine[0] == mine[1] and [(c.a, c.b, c.quantity) for c in mine[0]] == [("GPU*", "NET", 30)]
    assert one.fabrics() == ("Production", "OOBM")
    with pytest.raises(RuleError) as e:
        load(folder / "bad.toml").cables()
    assert ("oobm.toml: cable[0]: OOBM runs from GPU* to NET, and the hall has no GPU* rack; it "
            "has: NET, CPU1, CPU2, CPU3, CPU4, SPINE, MDA.") in str(e.value)  # fmt: skip


def test_a_cable_may_name_one_cabinet():
    h = loads(OURS)
    for end in ("MDA-A-*", "MDA-B-08", "P01-SU03-GPU2", "P*-SPINE4", "MDA"):
        assert h._has(end), end
    for end in ("MDA-C-*", "MDA-A-09", "P01-SU09-*", "P*-SPINE5", "PDU"):
        assert not h._has(end), end


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('"OOBM"', '"Production"', "oobm.toml: there is already a fabric called Production; "
                                   "there are: Production."),
        ('name = "OOBM"\n', "", "name"),
        ('"ictdesign.fabric-map"', '"ictdesign.hall-layout"',
         'a fabric map starts with format = "ictdesign.fabric-map" and schema = 1.'),
        ("quantity = 30", 'quantity = 30\nfabric = "Other"',
         "cable[0]: this is the map of OOBM, not Other."),
        ('assembly = "Patch', 'assembly = "Red', "oobm.toml: cable[0]: no assembly is called Red"),
        (MAP[1:], "x", "can't be read as TOML"),
        (MAP[MAP.index("[[assembly]]"):], "assembly = []\ncable = []",
         "gives the fabric's name and its cables"),
    ],
)  # fmt: skip
def test_f8_a_map_that_cannot_be_used(folder, old, new, said):
    text = (folder / "oobm.toml").read_text().lstrip()
    assert old in text
    (folder / "oobm.toml").write_text(text.replace(old, new, 1))
    with pytest.raises(RuleError) as e:
        load(folder / "one.toml").cables()
    assert said in str(e.value)


def test_f8_a_map_that_is_not_there(folder):
    (folder / "oobm.toml").unlink()
    with pytest.raises(RuleError, match=r"oobm\.toml can't be read"):
        load(folder / "one.toml").cables()


@pytest.mark.parametrize(
    ("more", "said"),
    [
        ('[[scenario]]\nname = "Day one"\nfabrics = ["Backup"]',
         "scenario Day one: no fabric is called Backup; there are: Production."),
        ('[[scenario]]\nname = "Day one"\nfabrics = []', "at least one fabric"),
        ('[[scenario]]\nname = "A"\nfabrics = ["Production"]\n' * 2,
         "scenario A: there is already one with that name"),
        ('scenario = "Night"', "search.scenario: no scenario is called Night; there are: "),
    ],
)  # fmt: skip
def test_f8_a_scenario_that_cannot_be(more, said):
    with pytest.raises(RuleError) as e:
        loads(OURS + more).request(example().ruleset())
    assert said in str(e.value)


def test_f8_every_cable_of_a_hall_with_fabrics_names_one():
    text = OURS.replace('fabric = "Production"\n', "", 1)
    with pytest.raises(RuleError, match=r"cable\[0\]: say which fabric it belongs to"):
        loads(text).cables()
    p = small_plan()
    got = cabling(p, placed(p), PRODUCTION)
    with pytest.raises(RuleError, match="at least one fabric; there are: Production"):
        got.on()
    with pytest.raises(RuleError, match=r"Backup: .*no fabric is called Backup"):
        compare(got, [Scenario("Backup", ("Backup",))])
    with pytest.raises(RuleError, match="OOBM, Copper: no R1 and SPINE are in the same su"):
        cabling(p, placed(p), [PodCable(COPPER, "R1", "SPINE", 1, within="su", fabric="OOBM")])


def test_two_fabrics_cannot_mean_two_things_by_one_assembly():
    p = small_plan()
    other = PodCable(wire("Cord", 5.0), "NET", "SPINE", 1, fabric="OOBM")
    with pytest.raises(RuleError, match="Two assemblies are named Cord"):
        cabling(p, placed(p), [*PRODUCTION, other])


# --- mirrored, drawn and saved -------------------------------------------------------------


@pytest.mark.parametrize("axis", ["x", "y"])
def test_f9_a_fabric_in_a_mirrored_hall(axis):
    room = small_room([(12_300, 12_800, 12_700, 13_200)])
    both = row_plans_for_both(room, mirror_room(room, axis), SIZES, axis, pairs=True,
                              worth=SMALL.worth)[0]  # fmt: skip
    a, b = (cabling(p, placed(p), (*PRODUCTION, *OOBM))
            for p in (pod_plans(r, SMALL)[0] for r in both))  # fmt: skip
    assert a.runs == b.runs
    assert {k: r.length_mm for k, r in a.routes.items()} == pytest.approx(
        {k: r.length_mm for k, r in b.routes.items()})  # fmt: skip
    for f in a.fabrics:
        ours, theirs = (sorted(x.fill_pct for x in c.on(f).fills()) for c in (a, b))
        assert ours == pytest.approx(theirs)


@pytest.mark.parametrize("turned", [False, True])
def test_f10_each_fabric_has_a_layer_in_its_trays(turned):
    p = fit_pods(replace(small_room(), turned=turned), SIZES, SMALL).best
    got = cabling(p, placed(p), (*PRODUCTION, *OOBM, *STORAGE))
    on = got.on("Production", "Storage")
    d = add_fabrics(floor_plan(got.layout), on, "Day two", order=got.fabrics)
    assert [d.layers[f"fabrics/{n}"].label for n in (1, 3)] == ["Production", "Storage"]
    assert "fabrics/2" not in d.layers  # OOBM is off, and Storage keeps its place
    boxes = {w.name: w.boxes()[0] for w in got.layout.pathways}
    colors = {}
    for i in d.items:
        if isinstance(i, Rect) and i.layer.startswith("fabrics/") and i.title:
            f, _, tray = i.title.partition(": ")
            x0, y0, x1, y1 = boxes[tray]
            assert x0 <= i.x and y0 <= i.y and i.x + i.w <= x1 + 1e-6 and i.y + i.h <= y1 + 1e-6
            assert min(i.w, i.h) < min(x1 - x0, y1 - y0) / 6 or max(i.w, i.h) < 1000
            colors.setdefault(f, set()).add(i.fill)
            assert tray in on.spans(f)
    assert colors.keys() == {"Production", "Storage"}
    assert len(set.union(*colors.values())) == 2
    texts = {i.text for i in d.items if isinstance(i, Text) and i.layer.startswith("fabrics")}
    n = sum(r.quantity for r in on.runs if r.fabric == "Storage")
    assert {"Scenario: Day two. Fabrics in each tray:", f"Storage ({n:,} cables)"} <= texts


def test_f10_the_command_names_the_scenario_and_saves_each_cable(folder):
    out = io.StringIO()
    file = folder / "one.toml"
    code = main(["hall-plan", str(file), "-o", str(folder / "out"), "--json", "--quiet"],
                out=out, err=io.StringIO(), stdin=io.StringIO())  # fmt: skip
    said = json.loads(out.getvalue())
    assert code == 0 and said["planned_for"] == "All fabrics"
    assert [x["scenario"] for x in said["scenarios"]] == ["Production alone", "OOBM alone",
                                                          "All fabrics"]  # fmt: skip
    svg = (folder / "out" / "layout-1.svg").read_text()
    assert "Scenario: All fabrics." in svg and 'inkscape:label="OOBM"' in svg
    with (folder / "out" / "layout-1-cables.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    h = load(file)
    best = search(**h.request()).best
    assert [tuple(r.values()) for r in rows] == [
        tuple(map(str, r)) for r in cable_list(every_cable(h, best))[1:]
    ]
    assert {r["fabric"] for r in rows} == {"Production", "OOBM"}
    assert sum(int(r["quantity"]) for r in rows) == said["scenarios"][-1]["cables"]
    assert finish(h, [best])[0].layout.racks == best.layout.racks
    out = io.StringIO()
    main(["hall-plan", str(file), "--quiet"], out=out, err=io.StringIO(), stdin=io.StringIO())
    assert "Fabrics in layout 1, planned for All fabrics:" in out.getvalue()


def test_the_tool_compares_fabrics_and_reads_no_maps(folder):
    text = OURS + '\n[[scenario]]\nname = "Day one"\nfabrics = ["Production"]\n'
    r = api.hall_plan(text, example_texts()[1])
    assert [x["scenario"] for x in r["scenarios"]] == ["Day one"]
    with pytest.raises(api.ApiError, match="can't open fabric maps"):
        api.hall_plan((folder / "one.toml").read_text(), example_texts()[1])
