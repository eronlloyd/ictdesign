"""Rules for the rows of a mixed hall (Y5 and Y6 of #994, #1188)."""

import random
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.planning.floor.distribution import AreaRule, AreaRules
from ictdesign.planning.floor.hall_file import HallFile, loads
from ictdesign.planning.floor.mirror import mirror
from ictdesign.planning.floor.mixed import BlockRule, PodBlock, check_blocks, mixed
from ictdesign.planning.floor.mixed_fit import counted
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, PodTrays
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.racks import Rack, rack_type

from .mixed_rooms import ruled_count

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
GPU = PodRacks(("NET", "GPU1", "GPU2", "GPU3"), 8, (("SPINE", 4),), mdas=0)
DISKS = PodRacks(("DISK",), 30, (("S-NET", 2),), mdas=0)
HALL = Room(30_000, 24_000)
STORAGE = BlockRule("rows", ("Storage",), "Short trunks to the MDA", rows="5-8")


def hall_of(*areas, rules=(), racks=(), count=None, storage=1, mda=4, mdas=1):
    return mixed([PodBlock("GPU", GPU, count=count), PodBlock("Storage", DISKS, count=storage)],
                 mda=mda, mdas=mdas, areas=AreaRules(areas, racks), rules=rules)  # fmt: skip


def rows_of(plan, *, block=None, kind=None):
    """The numbers of the rows that a block, or a kind of cabinet, stands in."""
    pods = {p.number: p.block for p in plan.pods}
    return {plan.rows.row_number(c.line, c.row) for c in plan.cabinets()
            if (block is None or pods.get(c.pod) == block)
            and (kind is None or c.kind == kind)}  # fmt: skip


# --- Y5: every layout keeps the rule ----------------------------------------------------------


def test_y5_the_mda_in_the_first_rows_and_storage_in_the_next():
    racks = hall_of(AreaRule("MDA", "1-4"), rules=[STORAGE])
    fit = fit_pods(HALL, SIZES, racks)
    for plan in fit.plans:
        assert rows_of(plan, kind="MDA") <= {1, 2, 3, 4}
        assert not {1, 2, 3, 4} & (rows_of(plan, block="GPU") | rows_of(plan, block="Storage"))
        assert rows_of(plan, block="Storage") <= {5, 6, 7, 8}
        assert check_blocks(plan) == []
    assert Counter(p.block for p in fit.best.pods)["GPU"] >= 3


def test_y5_the_first_rows_of_pod_1_are_the_halls_first():
    ours = AreaRule("MDA", "1-2", pod=1)
    plan = fit_pods(HALL, SIZES, hall_of(ours)).best
    assert rows_of(plan, kind="MDA") <= {1, 2}
    assert plan.pods[0].corridor == plan.mdas[0].corridor == 0
    assert plan.pods[0].lines[0] == 1


def test_y5_an_mda_before_a_later_pod_has_so_many_pods_before_it():
    plan = fit_pods(HALL, SIZES, hall_of(AreaRule("MDA", "1-2", pod=3))).best
    m = plan.mdas[0]
    before = [p for p in plan.pods if (p.corridor, p.lines[0]) < (m.corridor, m.lines[0])]
    assert len(before) == 2
    assert plan.pods[2].corridor == m.corridor


def test_y5_the_network_racks_of_every_block_keep_to_their_rows_of_it():
    spines = AreaRule("HDA", "1-2", pod="*")
    plan = fit_pods(HALL, SIZES, hall_of(spines)).best
    first = {p.number: p.lines[0] for p in plan.pods}
    nets = [c for c in plan.cabinets() if c.kind in ("SPINE", "S-NET")]
    assert nets
    assert all(c.line == first[c.pod] for c in nets)


def test_y5_the_area_of_a_kind_can_be_ruled_for_one_block_alone():
    plan = fit_pods(HALL, SIZES, hall_of(AreaRule("ZDA", "1-4", alone=False),
                                         racks=(("DISK", "ZDA"),))).best  # fmt: skip
    assert rows_of(plan, kind="DISK") <= {1, 2, 3, 4}


def test_y5_the_rule_holds_in_a_mirrored_hall():
    racks = hall_of(AreaRule("MDA", "1-2"), rules=[replace(STORAGE, rows="3-8")])
    plan = fit_pods(HALL, SIZES, racks).best
    for axis in ("x", "y"):
        other = replace(plan, rows=mirror(plan.rows, HALL, axis))
        assert rows_of(other, kind="MDA") <= {1, 2}
        assert check_blocks(other) == []


@pytest.mark.parametrize(("areas", "rules", "said"), [
    # storage needs 32 places, and two rows beside one corridor have 52 at the most
    ((), [replace(STORAGE, rows="1")], "^Storage in row 1 of the hall: .*0 of the 1 Storage"),
    ((AreaRule("MDA", "90-91"),), [], "^MDA in rows 90-91 of the hall: "),
    ((AreaRule("MDA", "1-2"),), [replace(STORAGE, rows="1-2")],
     "^(MDA|Storage) in rows 1-2 of the hall.*0 of the 1 Storage"),
])  # fmt: skip
def test_y5_a_rule_that_cannot_be_kept_is_named_with_the_kind(areas, rules, said):
    with pytest.raises(RuleError, match=said):
        fit_pods(HALL, SIZES, hall_of(*areas, rules=rules))


def test_y5_a_plan_that_breaks_the_rule_says_which_rows_and_why():
    plan = fit_pods(HALL, SIZES, hall_of()).best
    there = min(rows_of(plan, block="Storage"))
    rule = BlockRule("rows", ("Stor*",), "Short trunks", rows=str(there))
    wrong = check_blocks(replace(plan, racks=replace(plan.racks, rule=(rule,))))
    assert [p.kind for p in wrong] == ["block-rows"]
    assert f"stands in row {there + 1}, and" in wrong[0].message
    assert f"Stor* in row {there} of the hall: Short trunks" in wrong[0].message


@pytest.mark.parametrize(("make", "said"), [
    (lambda: BlockRule("rows", ("A",), "why"), "can't be read"),
    (lambda: BlockRule("apart", ("A",), "why", rows="1"), "rows go with"),
    (lambda: hall_of(rules=[STORAGE, replace(STORAGE, rows="1-2")]), "leave Storage no row"),
])  # fmt: skip
def test_a_rule_that_cannot_be_is_refused(make, said):
    with pytest.raises(RuleError, match=said):
        make()


def test_y5_two_mdas_keep_their_distance():
    apart = AreaRule("MDA", "1-8", alone=False, apart_mm=5000)
    plan = fit_pods(HALL, SIZES, hall_of(apart, mdas=2)).best
    a, b = ([c.box for c in plan.cabinets() if c.name.startswith(f"MDA-{x}")] for x in "AB")
    gap = min(max(q[0] - p[2], p[0] - q[2], q[1] - p[3], p[1] - q[3]) for p in a for q in b)
    assert gap >= 5000 / 2**0.5
    with pytest.raises(RuleError, match=r"two MDAs stand .* apart at most"):
        fit_pods(HALL, SIZES, hall_of(replace(apart, apart_mm=50_000), mdas=2))


# --- Y6: every arrangement of a small room ----------------------------------------------------


def small_room(seed):
    """A room with two kinds of block, an MDA in some rows and one kind kept to others."""
    r, u = random.Random(seed), 600
    length, width = r.randint(12, 16), r.randint(11, 19)
    sizes = [(1, 2), r.choice([(2, 2), (1, 3), (2, 3)])]
    columns = []
    for _ in range(r.choice([0, 0, 1, 2])):
        x, y = r.randint(0, length - 1), r.randint(0, width - 1)
        columns.append((x, y, x + 1, y + 1))
    own = (0, r.choice([0, 0, 3]))
    need = [(2, r.randint(2, 4), r.randint(0, 2)), (1, r.randint(2, 6), r.randint(0, 1))]
    places, main = r.randint(1, 6), r.choice(["1-2", "3-4", "1-4", "3-6"])
    keep = r.choice(["1-2", "3-6", "3-4", "5-8", "1-12", "2-7"])

    def numbers(text):
        a, b = map(int, text.split("-"))
        return set(range(a, b + 1))

    ways = ruled_count(length, width, columns, sizes, need, own, (places, numbers(main)),
                       numbers(keep))  # fmt: skip
    most = max((a for a, b in ways if b >= 1), default=None)

    def pods(tag, su, sus, network):
        return PodRacks(tuple(f"{tag}{i}" for i in range(su)), sus,
                        ((f"{tag}N", network),) if network else (), mdas=0)  # fmt: skip

    usual = rack_type("generic-cabinet-42u-600x1070")
    kind = replace(usual, outer_width_mm=sizes[1][0] * u, outer_depth_mm=sizes[1][1] * u)
    racks = mixed([PodBlock("A", pods("a", *need[0])), PodBlock("B", pods("b", *need[1]),
                   Rack(kind), count=1, aisle_mm=own[1] * u)], mda=places, mdas=1,
                  areas=AreaRules((AreaRule("MDA", main),)),
                  rules=[BlockRule("rows", ("B",), "A test", rows=keep)])  # fmt: skip
    s = Spacing((2 * u, 3 * u), (2 * u, 3 * u), (2, 6), beside_column_mm=u, wall_mm=u,
                door_swing_mm=0, column_gap_mm=0, tray_mm=(0, u), tray_gap_mm=0,
                cabinet_mm=(u, 2 * u))  # fmt: skip
    room = Room(length * u, width * u, tuple(sorted(tuple(v * u for v in c) for c in columns)))
    return room, s, racks, most


@pytest.mark.parametrize("part", range(4))
def test_y6_the_engine_finds_as_many_as_trying_every_arrangement(part):
    trays = PodTrays(row_in=(12, 4), backbone_in=(12, 4), gap_mm=0)
    seen, wrong = Counter(), []
    for seed in range(part * 40, part * 40 + 40):
        room, s, racks, most = small_room(seed)
        try:
            fit = fit_pods(room, s, racks, trays)
        except RuleError as e:
            if most is not None and "cross tray" not in str(e):  # the enumeration has no trays
                wrong.append((seed, most, str(e)))
            continue
        got = counted(racks, fit.best)
        assert check_blocks(fit.best) == []
        if got[0] != most:
            wrong.append((seed, most, got))
        seen[got[0]] += 1
    assert not wrong
    assert len(seen) > 1


# --- in the hall's file -----------------------------------------------------------------------


def test_y5_the_file_takes_both_rules():
    hall = loads('''
format = "ictdesign.hall-layout"
schema = 1
name = "Ruled"
rules = "rules.toml"
[room]
length_mm = 30000
width_mm = 24000
ceiling_mm = 4000
[pods]
mda = 4
mdas = 1
[[block]]
name = "GPU"
su = ["NET", "GPU1", "GPU2", "GPU3"]
sus = 8
network = {SPINE = 4}
[[block]]
name = "Storage"
su = ["DISK"]
sus = 30
network = {S-NET = 2}
count = 1
[[block_rule]]
keep = "rows"
rows = "5-8"
blocks = ["Storage"]
why = "Short trunks"
[distribution]
[[distribution.rule]]
area = "MDA"
rows = "1-4"
''')  # fmt: skip
    assert isinstance(hall, HallFile)
    racks = hall._racks()
    assert racks.ruled
    assert racks.only("Storage") == {5, 6, 7, 8}
    assert racks.only("GPU") is None
    assert racks.areas.of("MDA")[0].rows == "1-4"
