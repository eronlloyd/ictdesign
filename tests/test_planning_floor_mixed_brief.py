"""A short brief of a hall with several kinds of pod (Y1 to Y4 and Y10 of #994, #1188)."""

import io
import json
from collections import Counter

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor.brief_blocks import BriefBlock, own_names
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_cabinets import ComputeCabinet, HallCabinets, NetworkCabinet
from ictdesign.planning.floor.hall_file import load
from ictdesign.planning.floor.rules import RuleError

DISK = HallCabinets(
    ComputeCabinet("DISK", it_kw=12, weight_kg=1100, cables={"LEAF": 4}),
    (NetworkCabinet("LEAF", count=2, serves=12, it_kw=5),),
    cord="LC/UPC -> LC/UPC, OS2, 20 m", cord_od_mm=3,
)  # fmt: skip
CPU = HallCabinets(
    ComputeCabinet("CPU", it_kw=15, cables={"LEAF": 4}, size_mm=(800, 1200, 2000)),
    (NetworkCabinet("LEAF", count=1, serves=8, cables={"CORE": 8}),
     NetworkCabinet("CORE", count=2, serves=32)),
)  # fmt: skip
BLOCKS = (
    BriefBlock("GPU", "dgx-gb200", count=2),
    BriefBlock("Storage", cabinets=DISK, count=1, pod_sus=2, trunks=12),
    BriefBlock("Compute", cabinets=CPU, count=1, pod_sus=2),
)
DOORS = (BriefDoor("west", 800), BriefDoor("east", 27400))


def brief_of(*blocks, **more):
    return HallBrief(40_000, 30_000, doors=DOORS, blocks=blocks or BLOCKS, **more)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main([*map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def found():
    return brief_of().search()


def test_y2_a_brief_with_three_kinds_makes_a_file_with_a_block_for_each(tmp_path):
    hall = load(brief_of().write(tmp_path / "hall")[0])
    assert [(b.name, b.count, b.sus) for b in hall.block] == [
        ("GPU", 2, 4), ("Storage", 1, 2), ("Compute", 1, 2)]  # fmt: skip
    assert hall.power.rack_systems == {"GPU*": "dgx-gb200"}
    assert hall.power.it_kw == {"DISK*": 12, "STORAGELEAF*": 5, "CPU*": 15, "*": 16}
    assert hall.structure.weight_kg == {"DISK*": 1100}
    # the distribution areas have the usual cabinet, and only the wider ones say theirs
    assert hall.block[2].cabinet.width_mm == 800
    assert (hall.block[0].cabinet, hall.block[1].cabinet) == ("", "")


def test_y2_a_wider_rack_keeps_its_own_size_cord_and_weight_in_a_mix(tmp_path):
    blocks = (BriefBlock("Helios", "amd-helios", count=1), *BLOCKS[:2])
    hall = load(brief_of(*blocks).write(tmp_path / "hall")[0])
    assert [b.cabinet and b.cabinet.width_mm for b in hall.block] == [1200, "", ""]
    helios, gb200 = hall.power.rack_systems
    assert hall.power.rack_systems == {helios: "amd-helios", gb200: "dgx-gb200"}
    assert hall.structure.weight_kg == {helios: 3946, "DISK*": 1100}
    builds = {a.name: a.build for a in hall.assembly}
    assert builds["Helios cord"].startswith("MPO-16")
    assert builds["GPU cord"].startswith("MPO-12")


def test_y2_the_file_is_planned_with_no_change_by_hand(tmp_path):
    (tmp_path / "storage.toml").write_text(DISK.text())
    (tmp_path / "compute.toml").write_text(CPU.text())
    folder = tmp_path / "hall"
    code, out, err = run(
        "hall-brief", folder, "--length", "40 m", "--width", "30 m", "--door", "west 0.8 m",
        "--door", "east 27.4 m", "--block", "GPU=dgx-gb200, count=2",
        "--block", f"Storage={tmp_path / 'storage.toml'}, count=1, sus=2, trunks=12",
        "--block", f"Compute={tmp_path / 'compute.toml'}, count=1, sus=2",
    )  # fmt: skip
    assert (code, err) == (0, "")
    assert (folder / "hall.toml").read_text() == brief_of().texts()["hall.toml"]
    assert out.startswith("Kind of pod")
    code, out, _ = run("hall-plan", folder / "hall.toml", "--quiet", "--json")
    assert code == 0
    assert json.loads(out)["layouts"]


def test_y2_every_kind_is_there_as_often_as_asked(found):
    assert Counter(p.block for p in found.best.plan.pods) == {"GPU": 2, "Storage": 1, "Compute": 1}


def test_y2_every_kind_that_needs_cooling_units_finds_places_for_them(found):
    pods = {p.name: p for p in brief_of().cool(found.best).pods}
    # 32 cabinets x 120 kW at 85 % take three units and a spare; the others are cooled by air
    want = {f"Pod {p.number}": 4 if p.block == "GPU" else 0 for p in found.best.plan.pods}
    assert {n: pods[n].cdus for n in want if n in pods} == {n: want[n] for n in want if n in pods}


def test_y3_what_a_kind_leaves_out_is_listed_with_its_kind_a_reason_and_who_confirms():
    every = brief_of().assumptions()
    assert all(a.why and a.ask and a.value for a in every)
    by_kind = {b.name: {a.name for a in every if a.block == b.name} for b in BLOCKS}
    # Storage said how many trunks leave it, and the others didn't
    trunks = "Trunks to the distribution areas"
    assert [trunks in by_kind[n] for n in ("GPU", "Storage", "Compute")] == [True, False, True]
    assert "Scalable units in a pod" in by_kind["GPU"]
    assert "Scalable units in a pod" not in by_kind["Storage"]
    assert "Power of a STORAGELEAF cabinet" not in by_kind["Storage"]
    assert "Power of a COMPUTELEAF or COMPUTECORE cabinet" in by_kind["Compute"]
    # the rules and the distribution areas are the hall's
    assert {a.name for a in every if not a.block} >= {"Distribution areas", "Narrowest aisle"}
    count = brief_of(BriefBlock("GPU", "dgx-gb200"), BriefBlock("More", "dgx-gb300", at_least=1))
    said = {a.block: a.value for a in count.assumptions() if a.name == "How many pods"}
    assert said == {"GPU": "As many as fit", "More": "1 or more, as many as fit"}


def test_y3_a_value_that_is_given_reaches_the_file():
    cables = brief_of().hall().cable
    trunks = Counter()
    for c in cables:
        if c.assembly == "MPO trunk":
            trunks[c.a] += c.quantity
    assert trunks == {"CORE": 48, "STORAGELEAF*": 24, "COMPUTECORE": 48}
    none = brief_of(BriefBlock("Storage", cabinets=DISK, count=1, trunks=0)).hall()
    assert not [c for c in none.cable if c.assembly == "MPO trunk"]


def test_y4_cabinets_that_two_kinds_call_the_same_each_have_their_own_name(found):
    hall = brief_of().hall()
    kinds = [{*b.su, *b.network} - {"SERVICE"} for b in hall.block]
    assert not any(a & b for i, a in enumerate(kinds) for b in kinds[:i])
    assert {"STORAGELEAF1", "STORAGELEAF2"} <= kinds[1]
    assert {"COMPUTELEAF", "COMPUTECORE"} <= kinds[2]
    renamed = {a.block: a.value for a in brief_of().assumptions()
               if a.name == "Cabinets with another name"}  # fmt: skip
    assert renamed == {"Storage": "STORAGELEAF for LEAF",
                       "Compute": "COMPUTELEAF for LEAF, COMPUTECORE for CORE"}  # fmt: skip


def test_y4_every_cable_still_goes_where_it_should(found):
    block = {c.name: next((p.block for p in found.best.plan.pods if p.number == c.pod), "MDA")
             for c in found.best.plan.cabinets()}  # fmt: skip
    ends = Counter()
    ways = found.best.cabling.routes
    for r in found.best.cabling.runs:
        a, b = block[ways[r.route].a], block[ways[r.route].b]
        assert a == b or b == "MDA"
        ends[a, b] += r.quantity
    # by hand: 24 disk cabinets with 4 cables each, 2 x 2 leaves with 24 trunks; 16 compute
    # cabinets with 4 and 2 leaves with 8, and 2 cores with 48 trunks
    assert ends["Storage", "Storage"] == 24 * 4
    assert ends["Storage", "MDA"] == 4 * 24
    assert ends["Compute", "Compute"] == 16 * 4 + 2 * 8
    assert ends["Compute", "MDA"] == 2 * 48


def test_y4_the_same_system_twice_and_names_that_start_alike():
    twice = brief_of(BriefBlock("Large", "dgx-gb200", count=1),
                     BriefBlock("Small", "dgx-gb200", count=1, pod_sus=2)).hall()  # fmt: skip
    assert twice.power.rack_systems == {"GPU*": "dgx-gb200", "SMALLGPU*": "dgx-gb200"}
    assert "SMALLCORE" in twice.block[1].network
    names = own_names([("A", ["LEAF", "GPU"]), ("Leaf 2", ["LEAFY", "GP"]), ("a", ["LEAF"])])
    new = [n for x in names for n in x.values()]
    assert not any(a != b and a.startswith(b) for a in new for b in new)
    assert len(set(new)) == len(new) == 5
    assert all(n.isalpha() and n.isupper() and len(n) <= 12 for n in new)


def test_rows_are_as_long_for_every_width_of_cabinet():
    rules = {a.rule: a.setting for a in brief_of().assumptions() if a.rule.startswith("row-")}
    # 10 cabinets of 600 mm are 7.5 of 800 mm, and 26 of 600 mm stay the most
    assert rules == {"row-min": 8, "row-max": 26}


def test_y10_the_brief_sums_up_each_kind(tmp_path):
    gpu, disks, cpus = brief_of().kinds
    assert (gpu.asked, gpu.cabinets, gpu.kept, gpu.gpus) == ("2", 42, 16, 2304)
    assert gpu.it_kw == 32 * 120 + 10 * 16
    assert (disks.cabinets, disks.kept, disks.it_kw) == (28, 0, 24 * 12 + 4 * 5)
    assert (cpus.cabinets, cpus.it_kw) == (20, 16 * 15 + 4 * 16)
    size = ("--length", "40 m", "--width", "30 m", "--json")
    code, out, _ = run("hall-brief", tmp_path / "h", *size, "--block", "GPU=dgx-gb200, count=2",
                       "--block", "More=dgx-gb300, count=1")  # fmt: skip
    data = json.loads(out)
    assert code == 0
    assert [(k["name"], k["count"]) for k in data["kinds"]] == [("GPU", 2), ("More", 1)]
    assert {a["block"] for a in data["assumptions"]} == {"GPU", "More", ""}


@pytest.mark.parametrize(("text", "says"), [
    ("GPU", "give the kind of pod a name"),
    ("GPU=dgx-gb200, many=2", "no “many”"),
    ("GPU=dgx-gb200, count=two", "whole number"),
    ("GPU=dgx-gb200, aisle=wide", "a size"),
    ("GPU=dgx-gb200, count=0", "count is 1 or more"),
    ("GPU=dgx-gb200, sus=0", "at least 1 scalable unit"),
    ("GPU=no-such.toml", "can't be read"),
    ("12=dgx-gb200", "a letter"),
])  # fmt: skip
def test_a_kind_that_cannot_be_read_says_why(text, says):
    with pytest.raises(RuleError, match=says):
        BriefBlock.read(text)


@pytest.mark.parametrize(("make", "says"), [
    (lambda: brief_of(BriefBlock("GPU", "dgx-h100")), "^GPU: .*dgx-gb200"),
    (lambda: brief_of(BLOCKS[0], BLOCKS[0]), "Two kinds of pod are called GPU"),
    (lambda: brief_of(cabinets=DISK), "give each its own cabinets"),
    (lambda: BriefBlock("GPU", "dgx-gb200", DISK), "one of the two"),
    (lambda: BriefBlock("GPU", "dgx-gb200", trunks=-1), "0 or more"),
])  # fmt: skip
def test_a_brief_with_kinds_that_cannot_be_says_why(make, says):
    with pytest.raises(RuleError, match=says):
        make()


def test_the_command_refuses_a_kind_beside_a_system(tmp_path):
    size = ("--length", "40 m", "--width", "30 m", "--block", "GPU=dgx-gb200")
    code, _, err = run("hall-brief", tmp_path / "h", *size, "--pod-sus", 2)
    assert code != 0
    assert "each --block says" in err


def test_an_aisle_of_its_own_reaches_the_file():
    hall = brief_of(BriefBlock.read("GPU=dgx-gb200, count=1, aisle=2.2 m")).hall()
    assert hall.block[0].aisle_mm == 2200
