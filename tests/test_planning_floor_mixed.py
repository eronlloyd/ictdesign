"""Halls that mix several kinds of block: GPU pods beside storage and general compute (X1 to X12 of
the test catalog of #994)."""

import doctest
import json
import random
from collections import Counter
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.cli import main
from ictdesign.draw import Text
from ictdesign.draw.parts import leaf_shapes
from ictdesign.ifc.model import ifc_model
from ictdesign.planning.floor import block_totals as totals_module
from ictdesign.planning.floor import mixed as mixed_module
from ictdesign.planning.floor import mixed_fit as fit_module
from ictdesign.planning.floor.block_totals import block_table, block_totals
from ictdesign.planning.floor.hall_file import HallFile, example, example_texts, load
from ictdesign.planning.floor.hall_netbox import hall_netbox
from ictdesign.planning.floor.hall_results import finish, loads_of, plan, results
from ictdesign.planning.floor.hall_set import hall_sheets
from ictdesign.planning.floor.hall_size import hall_sizes
from ictdesign.planning.floor.mirror import mirror, misfits
from ictdesign.planning.floor.mixed import BlockRule, PodBlock, check_blocks, mixed
from ictdesign.planning.floor.mixed_fit import counted
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, PodTrays
from ictdesign.planning.floor.quantities import quantities
from ictdesign.planning.floor.recheck import recheck_in
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.scorecard import SuLoad, score_hall
from ictdesign.serialize import dumps, loads
from ictdesign.spaces.floor import BuildingRoom, Keepout, rect
from ictdesign.spaces.racks import Rack, rack_type

from .mixed_rooms import every_count

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
BIG = Rack(rack_type("generic-cabinet-45u-800x1200"))
SMALL = Rack(rack_type("generic-cabinet-42u-600x1070"))
GPU = PodRacks(su=("NET", "GPU1", "GPU2"), sus=6, network=(("SPINE", 2),), mdas=0)
DISKS = PodRacks(su=("DISK",), sus=18, network=(("S-NET", 2),), mdas=0)
CPUS = PodRacks(su=("CPU",), sus=16, network=(("C-NET", 2),), mdas=0)

HALL = """
format = "ictdesign.hall-layout"
schema = 1
name = "Mixed hall"
rules = "rules.toml"
[room]
length_mm = 26000
width_mm = 26000
ceiling_mm = 4500
door = [
    {name = "Way in", x_mm = 0, y_mm = 600, width_mm = 100, depth_mm = 1800, height_mm = 2700},
    {name = "Exit", x_mm = 25900, y_mm = 24000, width_mm = 100, depth_mm = 1200},
]
[pods]
mda = 4
mdas = 1
[[block]]
name = "GPU"
su = ["NET", "GPU1", "GPU2"]
sus = 6
network = {SPINE = 2}
cabinet = "generic-cabinet-45u-800x1200"
[[block]]
name = "Storage"
su = ["DISK"]
sus = 18
network = {S-NET = 2}
count = 1
[[block]]
name = "Compute"
su = ["CPU"]
sus = 16
network = {C-NET = 2}
count = 1
[[assembly]]
name = "Cord"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 5 m"
od_mm = 3.0
[[assembly]]
name = "Trunk"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
od_mm = 10.7
[[cable]]
assembly = "Cord"
a = "GPU*"
b = "NET"
quantity = 12
within = "su"
[[cable]]
assembly = "Cord"
a = "DISK"
b = "S-NET"
quantity = 4
[[cable]]
assembly = "Cord"
a = "CPU"
b = "C-NET"
quantity = 2
[[cable]]
assembly = "Trunk"
a = "SPINE"
b = "S-NET"
quantity = 6
within = "hall"
[[cable]]
assembly = "Trunk"
a = "S-NET"
b = "MDA-*"
quantity = 2
within = "hall"
"""
POWER = """
[power]
it_kw = {"GPU*" = 40, "DISK" = 12, "CPU" = 15, "*" = 5}
liquid_pct = {"GPU*" = 80}
[[service]]
kind = "coolant-supply"
back_mm = 900
elevation_mm = 3300
size = "dn100"
[structure]
"""
COLD = '[containment]\naisle = "cold"\n'
HOT = '[containment]\naisle = "hot"\n'


def write(folder, text):
    (folder / "rules.toml").write_text(example_texts()[1])
    (folder / "hall.toml").write_text(text)
    return load(folder / "hall.toml")


@pytest.fixture(scope="module")
def found(tmp_path_factory):
    hall = write(tmp_path_factory.mktemp("mixed"), HALL + POWER)
    return hall, search(**hall.request())


@pytest.fixture(scope="module")
def made(found):
    hall, designs = found
    return finish(hall, designs.designs, joins=False)


def counts(plan):
    return Counter(p.block for p in plan.pods)


def of_kinds(plan):
    """The kinds of cabinet in each line of rows."""
    out = {}
    for c in plan.cabinets():
        out.setdefault(c.line, set()).add(c.kind)
    return out


def said(d):
    return [s.text for s, _ in leaf_shapes(d.items) if isinstance(s, Text)]


# --- X1: one kind of pod ----------------------------------------------------------------------


def test_x1_a_hall_with_one_kind_of_pod_is_as_it_was(tmp_path):
    hall = example()
    assert not hall.block
    racks = hall.request()["racks"]
    assert type(racks) is PodRacks and not racks.mixed
    got = fit_pods(Room(30_000, 20_000), SIZES, replace(GPU, mda=4, mdas=1))
    assert all(p.block == "" for p in got.best.pods)
    assert "cabinet_mm" not in repr(got.best) or "cabinet_mm=(600, 1070)" in repr(got.best)
    assert not any(x.cabinet_mm for x in got.best.rows.lines)
    assert not any(r.long_mm for r in got.best.rows.rows)
    assert block_totals(got.best) == () and check_blocks(got.best) == []


def test_x1_one_block_in_the_halls_own_cabinet_is_the_same_hall():
    room = Room(36_000, 24_000, columns=((12_000, 11_800, 12_400, 12_200),))
    alone = fit_pods(room, SIZES, replace(GPU, mda=4, mdas=1))
    one = fit_pods(room, SIZES, mixed([PodBlock("GPU", GPU)], mda=4, mdas=1))
    assert (len(one.best.pods), one.at_most) == (len(alone.best.pods), alone.at_most)


# --- X2 and X3: how many of each --------------------------------------------------------------


@pytest.mark.parametrize("want", [{"count": 1}, {"count": 2}, {"at_least": 1}, {}])
def test_x2_each_kind_is_there_as_often_as_asked_in_its_own_rows(want):
    racks = mixed([PodBlock("GPU", GPU, BIG), PodBlock("Storage", DISKS, **want)], mda=4, mdas=1)
    got = fit_pods(Room(26_000, 26_000), SIZES, racks).best
    n = counts(got)["Storage"]
    assert n == want["count"] if "count" in want else n >= want.get("at_least", 0)
    assert counts(got)["GPU"] >= 1
    assert check_blocks(got) == []
    for c in got.cabinets():
        big = c.kind in ("NET", "GPU1", "GPU2", "SPINE")
        assert (c.box[2] - c.box[0], c.box[3] - c.box[1]) == ((800, 1200) if big else (600, 1070))
    for kinds in of_kinds(got).values():
        assert kinds <= {"NET", "GPU1", "GPU2", "SPINE"} or not kinds & {"NET", "GPU1", "GPU2"}


def test_x2_every_block_has_all_its_cabinets_and_no_two_share_a_place():
    racks = mixed([PodBlock("GPU", GPU, BIG), PodBlock("Storage", DISKS, count=1),
                   PodBlock("Compute", CPUS, count=1)], mda=4, mdas=1)  # fmt: skip
    got = fit_pods(Room(26_000, 26_000), SIZES, racks).best
    kinds = Counter(c.kind for c in got.cabinets())
    n = counts(got)
    assert kinds == {"NET": 6 * n["GPU"], "GPU1": 6 * n["GPU"], "GPU2": 6 * n["GPU"],
                     "SPINE": 2 * n["GPU"], "DISK": 18, "S-NET": 2, "CPU": 16, "C-NET": 2,
                     "MDA": 4}  # fmt: skip
    boxes = [c.box for c in got.cabinets()]
    for i, a in enumerate(boxes):
        assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                       for b in boxes[:i])  # fmt: skip


def test_x3_too_many_of_a_kind_names_it_and_how_many_fit():
    racks = mixed([PodBlock("GPU", GPU, BIG, count=2), PodBlock("Storage", DISKS, count=9)],
                  mda=4, mdas=1)  # fmt: skip
    with pytest.raises(RuleError, match=r"can't hold every block asked for") as e:
        fit_pods(Room(26_000, 26_000), SIZES, racks)
    n = int(str(e.value).partition(": ")[2].split()[0])
    assert f"{n} of the 9 Storage fit beside 2 GPU" in str(e.value)
    fewer = replace(racks, block=(racks.block[0], replace(racks.block[1], count=n)))
    assert counts(fit_pods(Room(26_000, 26_000), SIZES, fewer).best) == {"GPU": 2, "Storage": n}


def test_x3_a_file_with_too_many_says_so_and_has_no_layout(tmp_path, capsys):
    hall = write(tmp_path, HALL.replace("count = 1\n[[block]]", "count = 9\n[[block]]"))
    with pytest.raises(RuleError, match=r": \d of the 9 Storage fit beside 1 Compute"):
        search(**hall.request())
    assert main(["hall-plan", str(tmp_path / "hall.toml")]) == 2
    assert "of the 9 Storage fit" in capsys.readouterr().err


# --- X4: aisles between rows of two depths ----------------------------------------------------


def test_x4_an_aisle_is_as_wide_as_the_stricter_side_needs():
    disks = PodBlock("Storage", DISKS, count=1, aisle_mm=2300)
    racks = mixed([PodBlock("GPU", GPU, BIG, count=2), disks], mdas=0)
    got = fit_pods(Room(26_000, 16_000), SIZES, racks).best
    rows = got.rows
    lines = [(x.y_mm, x.y_mm + rows.size_mm(x)[1], rows.size_mm(x)[1]) for x in rows.lines]
    assert {depth for *_, depth in lines} == {1200, 1070}
    for (_, end, one), (start, _, two) in pairwise(lines):
        stricter = 2300 if 1070 in (one, two) else 1829
        assert stricter <= start - end <= 2440
    assert misfits(rows, aisles_mm=racks.aisles_mm(rows)) == []
    # by hand: 1,200 mm at the wall, lines of 1,200, 1,200 and 1,070 mm, aisles of 1,829 and 2,300
    least = 1200 + 1200 + 1829 + 1200 + 2300 + 1070 + 1200
    assert len(fit_pods(Room(22_000, least), SIZES, racks_of(1, disks)).best.rows.lines) == 3
    with pytest.raises(RuleError):
        fit_pods(Room(22_000, least - 1), SIZES, racks_of(1, disks))


def racks_of(n, disks):
    """GPU pods that need two lines each in a 22 m room, and storage that needs one."""
    return mixed([PodBlock("GPU", replace(GPU, sus=8), BIG, count=n), replace(disks)], mdas=0)


# --- X5: every arrangement of a small room ----------------------------------------------------


def small_room(seed):
    """A room with two kinds of block, in units of 600 mm: what to try and what the engine does."""
    r, u = random.Random(seed), 600
    length, width = r.randint(12, 17), r.randint(9, 19)
    sizes = [(1, 2), r.choice([(2, 2), (1, 3), (2, 3)])]
    columns = []
    for _ in range(r.choice([0, 0, 1, 2])):
        x, y = r.randint(0, length - 1), r.randint(0, width - 1)
        columns.append((x, y, x + 1, y + 1))
    own = (0, r.choice([0, 0, 3]))
    need = [(2, r.randint(2, 4), r.randint(0, 2)), (1, r.randint(2, 6), r.randint(0, 1))]
    want = r.randint(1, 2)
    ways = every_count(length, width, columns, sizes, need, own)
    most = max((a for a, b in ways if b >= want), default=None)

    def pods(tag, su, sus, network):
        return PodRacks(tuple(f"{tag}{i}" for i in range(su)), sus,
                        ((f"{tag}N", network),) if network else (), mdas=0)  # fmt: skip

    kind = replace(SMALL.rack_type, outer_width_mm=sizes[1][0] * u, outer_depth_mm=sizes[1][1] * u)
    racks = mixed([PodBlock("A", pods("a", *need[0])), PodBlock("B", pods("b", *need[1]),
                   Rack(kind), count=want, aisle_mm=own[1] * u)], mdas=0)  # fmt: skip
    s = Spacing((2 * u, 3 * u), (2 * u, 3 * u), (2, 6), beside_column_mm=u, wall_mm=u,
                door_swing_mm=0, column_gap_mm=0, tray_mm=(0, u), tray_gap_mm=0,
                cabinet_mm=(u, 2 * u))  # fmt: skip
    room = Room(length * u, width * u, tuple(sorted(tuple(v * u for v in c) for c in columns)))
    return room, s, racks, most


def test_x5_the_engine_finds_as_many_as_trying_every_arrangement():
    trays = PodTrays(row_in=(12, 4), backbone_in=(12, 4), gap_mm=0)
    seen, wrong = Counter(), []
    for seed in range(200):
        room, s, racks, most = small_room(seed)
        try:
            fit = fit_pods(room, s, racks, trays)
        except RuleError as e:
            if most is not None and "cross tray" not in str(e):  # the enumeration has no trays
                wrong.append((seed, most, str(e)))
            continue
        got = counted(racks, fit.best)
        assert check_blocks(fit.best) == [] and misfits(
            fit.best.rows, aisles_mm=racks.aisles_mm(fit.best.rows)) == []  # fmt: skip
        if got[0] != most or dict(fit.most)["A"] < got[0]:
            wrong.append((seed, most, got))
        seen[got[0]] += 1
    assert not wrong
    assert set(seen) >= {0, 1, 2, 3}  # rooms with little and with plenty of space


# --- X6: the most of one kind -----------------------------------------------------------------


def test_x6_the_most_gpu_pods_once_the_others_have_what_they_asked_for():
    others = [PodBlock("Storage", DISKS, count=2), PodBlock("Compute", CPUS, count=1)]
    room = Room(26_000, 30_000)
    fit = fit_pods(room, SIZES, mixed([PodBlock("GPU", GPU, BIG), *others], mda=4, mdas=1))
    n = counts(fit.best)
    assert (n["Storage"], n["Compute"]) == (2, 1)
    assert fit.proven and dict(fit.most)["GPU"] == n["GPU"]
    exact = [PodBlock("GPU", GPU, BIG, count=n["GPU"] + 1), *others]
    with pytest.raises(RuleError, match="can't hold every block"):
        fit_pods(room, SIZES, mixed(exact, mda=4, mdas=1))


def test_x6_a_goal_can_count_one_kind(found):
    from ictdesign.planning.floor.rules import measures

    design = found[1].designs[0]
    count = measures()["areas"].function
    n = counts(design.plan)
    assert count(design.layout, name="Pod *", block="GPU") == n["GPU"]
    assert count(design.layout, name="Pod *") == len(design.plan.pods)


def test_x6_cables_never_take_away_a_block_that_was_asked_for(tmp_path):
    text = HALL.replace('a = "DISK"\nb = "S-NET"\nquantity = 4', 'a = "DISK"\nb = "S-NET"\n'
                        'quantity = 1500')  # fmt: skip
    got = search(**write(tmp_path, text).request())
    assert not got.designs and got.broken["tray-fill"]


# --- X7: cables between kinds -----------------------------------------------------------------


def test_x7_cables_between_kinds_are_as_long_as_the_routing_engine_lays_them(found):
    c = found[1].designs[0].cabling
    ends = {n.name: n.kind for n in c.plan.cabinets()}
    between = {k: r for k, r in c.routes.items() if {ends[r.a], ends[r.b]} == {"SPINE", "S-NET"}}
    assert len(between) == 2 * counts(c.plan)["GPU"] * 2
    some = list(between.items())[:: max(len(between) // 3, 1)]
    alike = [next(kr for kr in c.routes.items() if {ends[kr[1].a], ends[kr[1].b]} == want)
             for want in ({"DISK", "S-NET"}, {"CPU", "C-NET"}, {"NET", "GPU1"})]  # fmt: skip
    study = c.study(*{r.a for _, r in (*some, *alike)})
    for k, r in some:  # each turn is taken square, as in a hall with one kind of pod
        assert -10 <= r.length_mm - study.routes[k].length_mm <= 4 * 340
    for k, r in alike:  # in one row
        assert r.length_mm == pytest.approx(study.routes[k].length_mm, abs=10)


def test_x7_a_cable_between_kinds_by_hand(found):
    c = found[1].designs[0].cabling
    at = {n.name: n for n in c.plan.cabinets()}
    lines = c.plan.tray_lines(c.plan.trays.systems()[0])
    one = next(r for r in c.routes.values() if at[r.a].kind == "SPINE" and at[r.b].kind == "S-NET")
    a, b = at[one.a], at[one.b]
    x = lines.corridors[a.row // 2]
    assert a.row // 2 == b.row // 2  # the room has one main corridor
    along = [abs((n.box[0] + n.box[2]) / 2 - x) for n in (a, b)]
    flat = sum(along) + abs(lines.lines[a.line] - lines.lines[b.line])
    # each end drops from the tray to its own cabinet, 2,130 mm high or 2,000
    deep, low = (one.length_mm - flat, 2 * (2700 - 2130))
    assert low < deep < low + 1500


def test_x7_fills_count_every_kind_and_the_bill_lists_the_cables(found, made):
    hall, designs = found
    c = designs.designs[0].cabling
    n = counts(c.plan)
    held = Counter()
    for x in c.loads:
        held[x.assembly] += x.quantity
    assert held == {"Cord": n["GPU"] * 6 * 2 * 12 + 18 * 2 * 4 + 16 * 2 * 2,
                    "Trunk": n["GPU"] * 2 * 2 * 6 + 2 * 4 * 2}  # fmt: skip
    shared = max((s for s in c.stretches() if "backbone" in s.fill.pathway),
                 key=lambda s: s.fill.fill_pct)  # fmt: skip
    every = sum(k * c.assemblies[a].cable.od_mm ** 2 for a, _, k in c.at(shared))
    assert shared.fill.cables == sum(k for *_, k in c.at(shared)) and every > 0
    out = results(hall, hall.ruleset(), designs, made)
    assert {x["assembly"]: x["quantity"] for x in out["bill"]} == held


# --- X8: which kinds stand together -----------------------------------------------------------


TENANT = "One tenant's rows are in one fenced area."
AIR = "Air-cooled rows stay out of a liquid-cooled pod's lines."


def test_x8_a_rule_is_kept_and_a_plan_that_breaks_it_says_why():
    ours = BlockRule("together", ("Storage", "Compute"), TENANT)
    out = BlockRule("apart", ("Storage", "Compute"), AIR)
    blocks = [PodBlock("GPU", GPU, count=2), PodBlock("Storage", DISKS, count=1),
              PodBlock("Compute", CPUS, count=1)]  # fmt: skip
    room = Room(26_000, 26_000)
    kept = fit_pods(room, SIZES, mixed(blocks, mdas=0, rules=[ours, out]))
    for p in kept.plans:
        assert check_blocks(p) == []
        lines = sorted((n, q.block) for q in p.pods for n in q.lines)
        ranks = [k for k, (_, b) in enumerate(lines) if b != "GPU"]
        assert ranks == list(range(ranks[0], ranks[-1] + 1))
    # the same hall with a GPU pod between the two
    best = kept.best
    swap = {b: [q for q in best.pods if q.block == b] for b in ("GPU", "Storage", "Compute")}
    pods = {q.number: q for q in best.pods}
    gpu, disks = swap["GPU"][0], swap["Compute"][0]
    pods[gpu.number] = replace(gpu, block="Compute")
    pods[disks.number] = replace(disks, block="GPU")
    wrong = check_blocks(replace(best, pods=tuple(pods.values())))
    assert [p for p in wrong if TENANT in p.message]


def test_x8_two_kinds_in_one_line_break_the_rule_that_keeps_them_apart():
    blocks = [PodBlock("GPU", GPU, count=1), PodBlock("Storage", DISKS, count=1)]
    got = fit_pods(Room(48_000, 4_000), SIZES, mixed(blocks, mdas=0),
                   PodTrays(cross_trays=1)).best  # fmt: skip
    assert [q.lines for q in got.pods] == [(0,), (0,)]
    rules = (BlockRule("apart", ("GPU", "Storage"), AIR),)
    wrong = check_blocks(replace(got, racks=replace(got.racks, rule=rules)))
    assert wrong[0].kind == "block-apart" and AIR in wrong[0].message


def test_x8_a_rule_in_the_file_is_kept(tmp_path):
    rule = f"""[[block_rule]]
keep = "together"
blocks = ["Storage", "Compute"]
why = "{TENANT}"
"""
    hall = write(tmp_path, HALL + rule)
    assert hall.request()["racks"].rule == (
        BlockRule("together", ("Storage", "Compute"), TENANT),)  # fmt: skip
    for d in search(**hall.request()).designs:
        assert check_blocks(d.plan) == []


# --- X9: power, coolant, air and weight -------------------------------------------------------


def test_x9_power_heat_and_weight_add_up_by_kind(found, made):
    hall, best = found[0], made[0]
    weighed = loads_of(hall, best)
    every = {t.block: t for t in block_totals(best.design.plan, best.served, weighed)}
    n = counts(best.design.plan)["GPU"]
    assert list(every) == ["GPU", "Storage", "Compute", "MDA"]
    gpu, disks, cpus, mda = every.values()
    assert gpu.it_kw == n * (6 * 2 * 40 + 6 * 5 + 2 * 5)
    assert gpu.liquid_kw == n * 6 * 2 * 40 * 0.8
    assert (disks.it_kw, disks.liquid_kw) == (18 * 12 + 2 * 5, 0)
    assert (cpus.it_kw, cpus.liquid_kw) == (16 * 15 + 2 * 5, 0)
    assert (mda.pods, mda.cabinets, mda.it_kw) == (0, 4, 20)
    for t in every.values():
        assert t.it_kw == pytest.approx(t.liquid_kw + t.air_kw)
    power = best.served.power
    assert sum(t.it_kw for t in every.values()) == pytest.approx(power.heat_kw)
    assert sum(t.feed_kw for t in every.values()) == pytest.approx(power.feed_kw, abs=0.5)
    assert sum(t.weight_kg for t in every.values()) == pytest.approx(
        sum(r.weight_kg for r in weighed.racks))  # fmt: skip
    assert max(t.floor_kn_m2 for t in every.values()) == weighed.heaviest.with_aisles_kn_m2


def test_x9_only_the_rows_that_need_coolant_get_it(found, made):
    best = made[0]
    of = {c.name: c.kind for c in best.design.plan.cabinets()}
    wet = {best.served.row_of[r.name] for r in best.layout.service_runs}
    rows = {row: {of.get(p.rack.name, "") for p in racks}
            for row, racks in best.served.rows.items()}  # fmt: skip
    assert wet == {row for row, kinds in rows.items() if kinds & {"GPU1", "GPU2"}}
    assert {g.pod for g in best.served.gear} == {
        f"Pod {p.number}" for p in best.design.plan.pods if p.block == "GPU"}  # fmt: skip


def test_x9_each_kind_keeps_places_only_for_the_units_it_needs(found):
    racks = found[0].request()["racks"]
    kept = {b.name: dict(b.racks.network).get("SERVICE", 0) for b in racks.block}
    assert kept["GPU"] > 0 and kept["Storage"] == kept["Compute"] == 0
    assert found[0].kept_positions() == kept["GPU"]


# --- X10: closed aisles -----------------------------------------------------------------------


def test_x10_an_aisle_closes_where_both_sides_suit_and_the_row_that_does_not_is_named(tmp_path):
    named = []
    for n, which in enumerate((COLD, HOT)):
        folder = tmp_path / str(n)
        folder.mkdir()
        hall = write(folder, HALL + which)
        got = search(**hall.request())
        done = finish(hall, got.designs, joins=False)
        layout = done[0].layout
        high = {}
        for p in layout.racks:
            high.setdefault(p.group.slug, set()).add(p.rack.rack_type.outer_height_mm)
        assert layout.containment
        for c in layout.containment:
            assert high[c.a] == high[c.b]
        open_ = hall.open_between_blocks(layout)
        for low, tall, gap in open_:
            assert low != tall and gap == 130
        notes = results(hall, hall.ruleset(), got, done)["notes"]
        assert sum("stays open" in x and "130 mm shorter" in x for x in notes) == len(open_)
        named += open_
    assert named  # the hot or the cold aisle between the two sizes


def test_x10_cabinets_of_two_depths_but_one_height_do_close():
    from ictdesign.spaces.containment import close_aisles, uneven_rows
    from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup

    one, two = RackGroup("row-1", "Row 1"), RackGroup("row-2", "Row 2")
    deep = Rack(replace(SMALL.rack_type, outer_depth_mm=1200))
    tall = Rack(replace(SMALL.rack_type, outer_height_mm=2200))
    for other, says in ((deep, None), (tall, ("Row 1", "Row 2", 200))):
        racks = [PlacedRack(SMALL, 3000 + 600 * i, 2000, "south", one) for i in range(4)]
        racks += [PlacedRack(other, 3000 + 600 * i, 4900, "north", two) for i in range(4)]
        closed = close_aisles(Layout(Floor("Room", rect(0, 0, 9000, 8000)), racks=racks))
        assert uneven_rows(closed, closed.containment[0].a, closed.containment[0].b) == says


# --- X11: what comes out ----------------------------------------------------------------------


def test_x11_the_plan_has_a_color_and_a_name_for_each_kind(found, made):
    hall, best = found[0], made[0]
    roles = {p.role.name: p.role.color for p in best.layout.racks if p.role}
    assert {"GPU", "Storage", "Compute", "Network", "MDA"} <= set(roles)
    assert len(set(roles.values())) == len(roles)
    texts = said(plan(hall, best.design, best))
    assert {"GPU", "Storage", "Compute"} <= set(texts)
    assert any(x.endswith(", Storage") for x in texts)


def test_x11_parts_results_scorecard_ifc_and_netbox_are_by_kind(found, made):
    hall, got = found
    best = made[0]
    n = counts(best.design.plan)
    parts = {q.used_for: q.quantity for q in quantities(best.design.layout).lines
             if "cabinet" in q.part}  # fmt: skip
    assert (parts["Storage"], parts["Compute"], parts["GPU"]) == (18, 16, n["GPU"] * 18)
    out = results(hall, hall.ruleset(), got, made)
    assert [b["block"] for b in out["blocks"]] == ["GPU", "Storage", "Compute", "MDA"]
    assert out["layouts"][0]["pods"] == {"GPU": n["GPU"], "Storage": 1, "Compute": 1}
    one = score_hall(hall, got, su=SuLoad(72, 120.0, "made up"))
    assert (one["pods:GPU"].value, one["pods:Storage"].value) == (n["GPU"], 1)
    assert one["gpus"].value == n["GPU"] * 6 * 72
    model = ifc_model(best.layout)
    spaces = Counter(b for s in model.spaces for b in n if b in str(s.psets))
    assert spaces == n
    said_in = [x["custom_fields"].get("space_block")
               for x in hall_netbox(best.layout, "hq")["locations"]]  # fmt: skip
    assert Counter(filter(None, said_in)) == n


def test_x11_the_set_and_the_table_list_each_kind(found, made):
    hall, best = found[0], made[0]
    table = block_table(block_totals(best.design.plan, best.served))
    assert [r[0] for r in table.rows] == ["GPU", "Storage", "Compute", "MDA", "Hall"]
    titles = [t.title for s in hall_sheets(hall, best).sheets for t, *_ in s.tables]
    assert "By kind of block" in titles


def test_x11_a_mixed_layout_is_the_same_when_saved_and_read(found, made):
    layout = made[0].layout
    assert dumps(loads(dumps(layout))) == dumps(layout)
    assert {s.block for s in loads(dumps(layout)).spaces} >= {"GPU", "Storage", "Compute"}


def test_x11_the_command_lists_each_kind(tmp_path, capsys):
    write(tmp_path, HALL)
    assert main(["hall-plan", str(tmp_path / "hall.toml"), "-o", str(tmp_path / "out")]) == 0
    text = capsys.readouterr().out
    assert "Each kind of block in layout 1:" in text
    assert (tmp_path / "out" / "layout-1.svg").exists()
    # what was found before is read back, blocks and all
    assert main(["hall-plan", str(tmp_path / "hall.toml"), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["layouts"][0]["pods"]["Storage"] == 1


# --- X12: mirrored, in phases, checked again --------------------------------------------------


@pytest.mark.parametrize("axis", ["x", "y"])
def test_x12_mirrored_every_kind_stays_what_it_is(found, axis):
    got = found[1].designs[0].plan
    room = replace(got.rows.room, doors=())
    there = mirror(replace(got.rows, room=room), room, axis)
    other = replace(got, rows=there)
    assert misfits(there, aisles_mm=got.racks.aisles_mm(there)) == []
    was = {c.name: (c.kind, c.box) for c in got.cabinets()}
    size = room.length_mm if (axis == "x") != room.turned else room.width_mm
    along = (axis == "x") != room.turned
    for c in other.cabinets():
        kind, (x0, y0, x1, y1) = was[c.name]
        assert c.kind == kind
        assert c.box == ((size - x1, y0, size - x0, y1) if along
                         else (x0, size - y1, x1, size - y0))  # fmt: skip


def test_x12_a_phase_can_open_one_kind_first(tmp_path):
    text = (
        HALL
        + """
[[buildout.phase]]
blocks = ["Storage", "Compute"]
[[buildout.phase]]
rest = true
"""
    )
    hall = write(tmp_path, text)
    best = finish(hall, search(**hall.request()).designs[:1], joins=False)[0]
    of = {p.number: p.block for p in best.design.plan.pods}
    first, second = best.buildout.ends
    assert {of[p] for p in first.pods} == {"Storage", "Compute"}
    assert {of[p] for p in second.new_pods} == {"GPU"}
    phases = (replace(hall.buildout.phase[0], blocks=("Disk",)), hall.buildout.phase[1])
    wrong = replace(hall, buildout=replace(hall.buildout, phase=phases))
    with pytest.raises(RuleError, match=r"phase 1 opens block Disk, and the layout's are: "
                       "Compute, GPU, Storage"):  # fmt: skip
        finish(wrong, [best.design], joins=False)


def test_x12_a_newer_model_names_the_blocks_that_no_longer_fit(found, made):
    layout = made[0].design.layout
    layout = replace(layout, building=BuildingRoom("a.ifc", "1"))
    p = next(p for p in layout.racks if p.space.block == "Storage")
    x, y, *_ = p.box_mm
    room = replace(found[0].layout(), building=BuildingRoom("a.ifc", "2"))
    column = Keepout("C1", rect(x + 100, y + 100, 300, 300), "column", source_id="ifc:c1")
    room = replace(room, floor=replace(room.floor, keepouts=[*room.floor.keepouts, column]))
    got = recheck_in(layout, room)
    assert any(", Storage, stands on" in q.message for q in got.problems)


# --- the file ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("change", "says"), [
    (("mda = 4", 'su = ["X"]\nsus = 2\nmda = 4'), "leave su, sus and network out"),
    (('name = "Compute"', 'name = "Storage"'), "Two blocks are called Storage"),
    (('su = ["CPU"]', 'su = ["DISK"]'), "Two blocks have a cabinet called DISK"),
    (('cabinet = "generic-cabinet-45u-800x1200"', 'cabinet = "none"'), "block GPU: cabinet"),
    (("sus = 16", "sus = 0"), "block Compute"),
    (("sus = 16", "sus = 16\nat_least = 2"), "stands in place of at_least"),
])  # fmt: skip
def test_what_is_wrong_with_a_block_is_said(tmp_path, change, says):
    with pytest.raises(RuleError, match=says):
        write(tmp_path, HALL.replace(*change, 1)).request()


def test_a_hall_has_pods_or_blocks(tmp_path):
    for text, says in ((HALL.partition("[[block]]")[0], "give su and sus, or a"),
                       (HALL.partition("[[block]]")[0].replace(
                           "mda = 4", 'su = ["X"]\nsus = 2') + '[[block_rule]]\nkeep = "apart"\n'
                        'blocks = ["A"]\nwhy = "x"\n', "no .*block")):  # fmt: skip
        with pytest.raises(RuleError, match=says):
            write(tmp_path, text)


def test_a_hall_is_sized_for_one_kind_of_pod(found):
    ask = found[0].request()
    with pytest.raises(RuleError, match="all alike"):
        hall_sizes(SIZES, ask["racks"], 4, ask["trays"])


@pytest.mark.parametrize("module", [mixed_module, fit_module, totals_module])
def test_module_examples(module):
    assert doctest.testmod(module).failed == 0


def test_the_file_type_has_blocks():
    assert {"block", "block_rule"} <= set(HallFile.__dataclass_fields__)


def test_x9_a_block_has_a_cabinet_of_its_own_size_and_its_places_are_that_wide(tmp_path):
    sized = "{width_mm = 1000, depth_mm = 1200, height_mm = 2300}"
    named = f'cabinet = "{BIG.rack_type.slug}"'
    powered = (
        HALL
        + """[power]
it_kw = {"GPU*" = 40, "*" = 6}
liquid_pct = {"GPU*" = 80}
"""
    )
    assert named in HALL
    hall = write(tmp_path, powered.replace(named, f"cabinet = {sized}"))
    gpu, disks, _ = hall.request()["racks"].block
    f = gpu.cabinet.rack_type
    assert (f.outer_width_mm, f.outer_depth_mm, f.outer_height_mm) == (1000, 1200, 2300)
    assert disks.cabinet is None
    usual = write(tmp_path, powered.replace(named, ""))
    # the same cooling units take fewer places where each is 1,000 mm wide and not 600
    assert 0 < hall.kept_positions() < usual.kept_positions()


def test_x7_two_backbone_trays_fit_over_a_mixed_hall_and_its_trunks_split(tmp_path):
    text = HALL.replace("length_mm = 26000", "length_mm = 56000").replace("mdas = 1", "mdas = 2")
    hall = write(tmp_path, text.replace("x_mm = 25900", "x_mm = 55900") + """[trays]
backbone_trays = 2
backbone_in = [24, 6]
cross_in = [24, 6]
""")  # fmt: skip
    best = search(**hall.request()).best
    trays = best.plan.trays
    assert trays.backbone_trays == 2 and best.plan.backbones_clear()
    rows = best.plan.rows.rows
    for one, two in zip(rows[::2], rows[1::2], strict=True):  # the main corridors
        assert two.x_mm - one.x_mm - one.long_mm >= trays.main_corridor_mm
    routes = best.cabling.routes
    to = {x: {r.backbone for n, r in routes.items() if f"MDA-{x}" in n} for x in "AB"}
    assert to == {"A": {"A"}, "B": {"B"}}
    assert check_blocks(best.plan) == []
