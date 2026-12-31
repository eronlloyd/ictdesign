"""Your own cabinets in a hall's brief, and places of any size in the planner (#1187)."""

import io
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor.hall_brief import LEAVES_OUT, BriefDoor, HallBrief
from ictdesign.planning.floor.hall_cabinets import (
    ComputeCabinet,
    HallCabinets,
    NetworkCabinet,
    load,
    loads,
)
from ictdesign.planning.floor.hall_file import HallCabinet
from ictdesign.planning.floor.hall_file import loads as hall_from
from ictdesign.planning.floor.rows import Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.serialize import dumps
from ictdesign.serialize import loads as record
from ictdesign.spaces.racks import Rack, rack_type

GUIDE = Path(__file__).parent.parent / "docs" / "howto" / "hall-brief.md"
DOORS = (BriefDoor("west", 800), BriefDoor("east", 23400))
RENDER = ComputeCabinet("RENDER", it_kw=40, liquid_pct=70, weight_kg=1400,
                        size_mm=(800, 1200, 2200), cables={"LEAF": 16})  # fmt: skip
LEAF = NetworkCabinet("LEAF", count=1, serves=8, it_kw=12, cables={"CORE": 64})
CORE = NetworkCabinet("CORE", count=2, serves=32)
OWN = HallCabinets(RENDER, (LEAF, CORE))


def brief(own=OWN, **more):
    return HallBrief(50000, 26000, doors=DOORS, cabinets=own, **more)


def test_the_hall_has_the_cabinets_and_cables_described():
    hall = brief().hall()
    assert hall.pods.su == ("LEAF", *(f"RENDER{i}" for i in range(1, 9)))
    assert (hall.pods.sus, hall.pods.network["CORE"]) == (4, 2)
    cords = [(c.a, c.b, c.quantity, c.within) for c in hall.cable if c.assembly == "MPO cord"]
    assert cords == [("RENDER*", "LEAF", 16, "su"), ("LEAF", "CORE", 32, "pod")]
    assert {c.a for c in hall.cable if c.assembly == "MPO trunk"} == {"CORE"}
    assert hall.power.it_kw == {"RENDER*": 40, "LEAF": 12, "*": 16}
    assert hall.power.liquid_pct == {"RENDER*": 70}
    assert hall.structure.weight_kg == {"RENDER*": 1400}


def test_a_pair_in_every_scalable_unit_shares_the_cables():
    pair = HallCabinets(replace(RENDER, cables={"LEAF": 15}), (NetworkCabinet("LEAF", 2, 8),))
    hall = brief(pair).hall()
    assert hall.pods.su[:3] == ("LEAF1", "LEAF2", "RENDER1")
    assert pair.shared(4) == {}
    # 15 to two cabinets is 8 to each, rounded up; the trunks then start at the leaves
    assert [(c.a, c.b, c.quantity) for c in hall.cable][:2] == [
        ("RENDER*", "LEAF*", 8), ("LEAF*", "MDA-A-*", 24)]  # fmt: skip


@pytest.mark.parametrize(("sus", "cores"), [(1, 2), (4, 2), (5, 4), (8, 4)])
def test_a_pod_gets_a_whole_pair_for_every_32_begun(sus, cores):
    assert OWN.shared(sus) == {"CORE": cores}


def test_the_planned_hall_is_of_these_cabinets_and_can_be_cooled():
    b = brief(column_rows=1)
    found = b.search()
    layout = found.best.layout
    assert {p.size_mm for p in layout.racks} == {(800, 1200)}
    # 32 x 40 kW x 0.7 is 896 kW: one unit and its spare, each 1,657 mm wide, so three places
    assert b.cooling_positions == 6
    pods = [p for p in b.cool(found.best).pods if p.liquid_kw]
    assert len(pods) == found.best.goals["pods"] == 5
    assert {(p.liquid_kw, p.cdus_needed, p.cdus) for p in pods} == {(896, 1, 2)}


def test_rows_keep_their_length_with_wider_cabinets():
    given = {a.rule: a for a in brief().assumptions() if a.rule}
    assert (given["row-min"].setting, given["row-max"].setting) == (8, 19)  # 6 m and 15.6 m
    assert "600 mm" in given["row-max"].why
    assert given["row-max"].why in brief().texts()["rules.toml"]
    mine = {a.rule: a for a in brief(rules={"row-max": 24}).assumptions()}["row-max"]
    assert (mine.setting, mine.how) == (24, "given")


def test_what_was_not_given_is_listed_and_what_was_is_not():
    names = [a.name for a in brief().assumptions()]
    assert "Power of a CORE cabinet" in names
    assert not {"Size of every cabinet", "GPUs in a pod"} & set(names)
    bare = HallCabinets(
        ComputeCabinet("NODE", 10, {"LEAF": 4}, gpus=8), (NetworkCabinet("LEAF", 1, 8),)
    )
    b = brief(bare)
    more = {a.name: a.value for a in b.assumptions()}
    assert more["Size of every cabinet"] == "600 by 1070 mm, 2,000 mm high"
    assert (more["GPUs in a pod"], b.pod_gpus) == ("256", 256)
    assert b.leaves_out == LEAVES_OUT
    assert not any("Floor loads" in x for x in brief().leaves_out)
    assert b.hall().structure is None
    assert b.service == b.hall().kept_positions() == 0  # cooled by air


def test_a_description_is_kept_as_a_file(tmp_path):
    full = HallCabinets(RENDER, (LEAF, CORE), "LC/UPC -> LC/UPC, OS2, 20 m", 2.0)
    path = full.save(tmp_path / "own.toml")
    assert load(path) == full
    cord = brief(load(path)).hall().assembly[0]
    assert (cord.build, cord.od_mm) == (full.cord, 2.0)
    with pytest.raises(RuleError, match="there already"):
        full.save(path)
    with pytest.raises(RuleError, match="can't be read"):
        load(tmp_path / "none.toml")


@pytest.mark.parametrize(("make", "says"), [
    (lambda: replace(RENDER, name="Render"), "capital letters"),
    (lambda: replace(RENDER, name="SU"), "SU"),
    (lambda: replace(RENDER, it_kw=0), "it_kw"),
    (lambda: replace(RENDER, it_kw=float("nan")), "it_kw"),
    (lambda: replace(RENDER, liquid_pct=101), "liquid_pct"),
    (lambda: replace(RENDER, weight_kg=0), "weight_kg"),
    (lambda: replace(RENDER, cables={}), "how many cables"),
    (lambda: replace(RENDER, cables={"LEAF": 0}), "1 cable or more"),
    (lambda: replace(RENDER, size_mm=(80, 1200, 2200)), "width_mm"),
    (lambda: replace(CORE, liquid_pct=50), "share of it_kw"),
    (lambda: replace(CORE, serves=0), "1 cabinet or more"),
    (lambda: HallCabinets(RENDER, ()), "network cabinet"),
    (lambda: HallCabinets(RENDER, (CORE,)), "not LEAF; there are: CORE"),
    (lambda: HallCabinets(RENDER, (LEAF, CORE, replace(CORE, name="CORES"))), "start with"),
    (lambda: HallCabinets(RENDER, (LEAF, CORE), "no such cord"), "cord"),
    (lambda: HallCabinets(RENDER, (LEAF, CORE), "", 3.0), "goes with a cord"),
    (lambda: loads(OWN.text().replace("it_kw", "kw")), "kw"),
    (lambda: loads("schema = 1"), "ictdesign.hall-cabinets"),
])  # fmt: skip
def test_a_cabinet_that_cannot_be_says_why(make, says):
    with pytest.raises(RuleError, match=re.escape(says)):
        make()


def test_the_command_plans_with_the_file(tmp_path):
    path = OWN.save(tmp_path / "own.toml")
    size = ["--length", "50 m", "--width", "26 m", "--cabinets", str(path)]
    out, err = io.StringIO(), io.StringIO()
    assert main(["hall-brief", str(tmp_path / "a"), *size, "--json"], out=out, err=err) == 0
    data = json.loads(out.getvalue())
    assert "Raised floors and the way in for equipment" in data["leaves_out"]
    assert "RENDER8" in (tmp_path / "a" / "hall.toml").read_text()
    more = ["--system", "dgx-gb300"]
    assert main(["hall-brief", str(tmp_path / "b"), *size, *more], out=out, err=err) == 2
    assert "leave out" in err.getvalue()


def test_the_guide_shows_the_file_its_code_writes():
    shown = re.search(r"```toml\n(.*?)```", GUIDE.read_text(), re.S)
    assert shown
    assert shown[1] == OWN.text()


# --- places of any size, for every hall's file --------------------------------------------------


@pytest.mark.parametrize("cabinet", [
    '"generic-cabinet-45u-800x1200"', "{ width_mm = 800, depth_mm = 1200, height_mm = 2130 }"
])  # fmt: skip
def test_a_hall_is_planned_for_the_cabinet_its_file_names(cabinet):
    b = HallBrief(50000, 26000, doors=DOORS, rules={"row-max": 19})
    usual = '"generic-cabinet-42u-600x1070"'
    hall = hall_from(b.texts()["hall.toml"].replace(usual, cabinet))
    best = search(**hall.request(b.ruleset())).best
    assert best.goals["pods"] >= 1
    assert {p.size_mm for p in best.layout.racks} == {(800, 1200)}
    assert dumps(record(dumps(best.layout))) == dumps(best.layout)


def test_a_cabinet_by_its_size_has_the_units_its_height_leaves_room_for():
    assert HallCabinet(600, 1070, 2000).rack_type().u_height == 42
    assert HallCabinet(800, 1200, 2130).rack_type().u_height == 45
    with pytest.raises(RuleError, match="whole number"):
        HallCabinet(600.5, 1070, 2000)


def test_a_cabinet_of_part_millimeters_says_why_it_cannot_be_planned():
    odd = Rack(replace(rack_type("generic-cabinet-42u-600x1070"), outer_width_mm=600.5))
    with pytest.raises(RuleError, match="whole millimeters"):
        Spacing.of(brief().ruleset(), odd)
