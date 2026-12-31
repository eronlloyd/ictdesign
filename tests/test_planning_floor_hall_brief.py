"""A short brief of a hall and the files it makes (#1185)."""

import io
import json
from pathlib import Path

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor.hall_brief import (
    GIVES,
    LEAVES_OUT,
    BriefDoor,
    HallBrief,
    systems,
)
from ictdesign.planning.floor.hall_file import load
from ictdesign.planning.floor.rules import RuleError

DOORS = (BriefDoor("west", 800), BriefDoor("east", 23400))
GUIDE = Path(__file__).parent.parent / "docs" / "howto" / "hall-brief.md"


def cords(brief):
    """The cords of the whole pod between each two kinds of cabinet."""
    hall = brief.hall()
    out = {}
    for c in hall.cable:
        if c.assembly == "MPO cord":
            senders = 8 if c.a == "GPU*" else 1
            out[c.a, c.b] = c.quantity * senders * hall.pods.network.get(c.b, 1)
    return out


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-brief", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("system", systems())
@pytest.mark.parametrize("sus", [1, 2, 4, 8])
def test_every_tier_carries_all_of_a_scalable_units_ports(system, sus):
    """576 GPUs an SU, each with one port on each plane, and no tier with less than that. Those of
    AMD Helios have three."""
    brief = HallBrief(50000, 26000, doors=DOORS, system=system, pod_sus=sus)
    assert brief.pod_gpus == 576 * sus
    assert set(cords(brief).values()) == {1728 if system == "amd-helios" else 576}
    assert brief.hall().pods.sus == sus


def test_a_gb200_pod_is_the_reference_architectures():
    hall = HallBrief(50000, 26000, doors=DOORS).hall()
    assert hall.pods.su == ("LEAF", "SPINE", *(f"GPU{i}" for i in range(1, 9)))
    assert hall.pods.network == {"CORE": 2, "SERVICE": 16}
    assert "OM4" in hall.assembly[0].build  # SR4 is multimode
    gb300 = HallBrief(50000, 26000, doors=DOORS, system="dgx-gb300").hall()
    assert "OS2" in gb300.assembly[0].build  # DR4 is singlemode


def test_a_helios_hall_has_places_of_its_own_size_and_weight():
    brief = HallBrief(50000, 26000, doors=DOORS, system="amd-helios")
    hall = brief.hall()
    assert (hall.cabinet.width_mm, hall.cabinet.depth_mm, hall.cabinet.height_mm) == (
        1200, 1300, 2288)  # fmt: skip
    assert hall.structure.weight_kg == {"GPU*": 3946}
    assert "MPO-16" in hall.assembly[0].build  # DR8 is on 16 fibers
    said = {a.name: a for a in brief.assumptions()}
    assert "HPE" in said["Heat the coolant takes"].why
    # nobody has published its fabric, so none of that is inferred
    assert said["Cabinets of a scalable unit"].how == "recommended"
    assert "no reference architecture" in said["Cabinets of a scalable unit"].why
    # 32 cabinets x 256 kW x 0.89 is 7,291 kW: six units and a spare in every pod
    found = brief.search()
    pods = [p for p in brief.cool(found.best).pods if p.liquid_kw]
    assert {(round(p.liquid_kw), p.cdus_needed, p.cdus) for p in pods} == {(7291, 6, 7)}


def test_cooling_units_get_positions_only_when_they_stand_in_the_rows():
    brief = HallBrief(50000, 26000, doors=DOORS)
    # 32 cabinets x 120 kW x 0.85 is 3,264 kW, at 10 K some 4,840 L/min: three units of 1,893,
    # and a spare, of three positions each
    assert (brief.cooling_positions, brief.service) == (12, 16)
    outside = HallBrief(50000, 26000, doors=DOORS, cooling="outside")
    assert outside.service == 0
    assert "SERVICE" not in outside.texts()["hall.toml"]
    assert not [a for a in outside.assumptions() if "cooling units" in a.name]


def test_columns_and_doors_stand_where_the_brief_says():
    doors = (BriefDoor("north", 1000), BriefDoor("south", 2000), BriefDoor("west", 0),
             BriefDoor("east", 3000, 1200))  # fmt: skip
    room = HallBrief(30000, 20000, column_rows=2, column_bay_mm=10000, doors=doors).hall().room
    assert [c.name for c in room.column] == ["A1", "B1", "A2", "B2"]
    assert room.column[0].x_mm + 200 == 10000
    assert room.column[0].y_mm + 200 == pytest.approx(20000 / 3)
    assert [(d.x_mm, d.y_mm) for d in room.door] == [
        (1000, -200), (2000, 20000), (-200, 0), (30000, 3000)
    ]  # fmt: skip
    assert room.door[3].depth_mm == 1200


def test_the_files_say_what_the_brief_says(tmp_path):
    brief = HallBrief(50000, 26000, doors=DOORS, rules={"walk": 60, "aisle-min": 1676.4},
                      name='The "north" hall')  # fmt: skip
    files = brief.write(tmp_path / "new")
    hall = load(files[0])
    assert hall.name == 'The "north" hall'
    assert (hall.pods, hall.room, hall.cable) == (
        brief.hall().pods, brief.hall().room, brief.hall().cable)  # fmt: skip
    rules = hall.ruleset()
    assert {r.id: r.at_most for r in rules.limits}["walk"] == 60
    assert {r.id: r.value for r in rules.settings}["aisle-min"] == 1676.4
    given = {a.rule: a for a in brief.assumptions() if a.how == "given"}
    assert set(given) == {"walk", "aisle-min"}
    assert (given["walk"].value, given["walk"].ask) == ("60 m", "architect")
    with pytest.raises(RuleError, match="there already"):
        brief.write(tmp_path / "new")


def test_every_assumption_has_a_reason_and_someone_to_ask():
    every = HallBrief(50000, 26000, doors=DOORS).assumptions()
    assert all(a.why and a.ask and a.value for a in every)
    text = " ".join(a.why for a in every) + HallBrief(50000, 26000).texts()["rules.toml"]
    assert "for this hall" not in text  # that is the example's own


@pytest.mark.parametrize(("change", "says"), [
    ({"system": "dgx-h100"}, "dgx-gb200"),
    ({"cooling": "roof"}, "rows or outside"),
    ({"length_mm": 0}, "length_mm"),
    ({"length_mm": float("nan")}, "length_mm"),
    ({"column_rows": -1}, "column_rows"),
    ({"column_rows": 1, "column_bay_mm": 300}, "touch"),
    ({"pod_sus": 0}, "scalable unit"),
    ({"doors": (BriefDoor("west", 25000),)}, "west door ends 26.8 m"),
    ({"rules": {"no-such": 1}}, "no-such"),
])  # fmt: skip
def test_a_brief_that_cannot_be_says_why(change, says):
    with pytest.raises(RuleError, match=says):
        HallBrief(**{"length_mm": 50000, "width_mm": 26000, **change})


@pytest.mark.parametrize("text", ["up 1 m", "west", "west far", "west 3"])
def test_a_door_that_cannot_be_read_says_why(text):
    with pytest.raises(RuleError):
        BriefDoor.read(text)


def test_a_search_can_be_stopped_and_one_more_door_can_help():
    brief = HallBrief(50000, 18000, doors=(BriefDoor("west", 800),), pod_sus=2)
    assert not brief.search().designs
    assert not brief.search(seconds=0).finished
    assert brief.another_door() == (BriefDoor("north", 24100), 8)
    assert brief.another_door(more_than=99) is None


def test_the_command_writes_the_files_and_lists_what_it_assumed(tmp_path):
    size = ("--length", "50 m", "--width", "18 m", "--door", "west 0.8 m", "--pod-sus", 2)
    code, out, _ = run(tmp_path / "a", *size, "--rule", "walk=45", "--another-door", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["pod_gpus"] == 1152
    assert data["another_door"] == {"wall": "north", "at_mm": 24100, "pods": 8}
    assert data["leaves_out"] == list(LEAVES_OUT)
    assert load(data["files"][0]).pods.sus == 2
    code, out, _ = run(tmp_path / "b", *size)
    assert code == 0
    assert all(x in out for x in LEAVES_OUT)
    assert "Longest walk to a door" in out


@pytest.mark.parametrize("wrong", [
    ("--rule", "walk"), ("--door", "roof 1 m"), ("--length", "wide"), ("--system", "none")
])  # fmt: skip
def test_the_command_refuses_what_it_cannot_use(tmp_path, wrong):
    code, _, err = run(tmp_path / "a", "--length", "50 m", "--width", "26 m", *wrong)
    assert code == 2
    assert err
    assert not (tmp_path / "a").exists()


def test_the_guide_says_what_comes_out_and_what_does_not():
    rows = [r.strip("| \n").split(" | ") for r in GUIDE.read_text().splitlines() if "|" in r]
    start = rows.index(["It gives you", "It leaves out"]) + 2
    table = rows[start : start + len(GIVES)]
    assert [r[0] for r in table] == list(GIVES)
    assert [r[1] for r in table] == list(LEAVES_OUT)
