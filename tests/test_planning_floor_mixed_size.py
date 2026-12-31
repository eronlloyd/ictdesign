"""How big a hall must be for a mix of pods (Y9 and Y10 of #994, #1188)."""

import io
import json
import shlex
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.draw import Text
from ictdesign.planning.floor.columns import HallColumnGrid
from ictdesign.planning.floor.distribution import AreaRule, AreaRules
from ictdesign.planning.floor.hall_file import load
from ictdesign.planning.floor.hall_size import hall_sizes, of_each
from ictdesign.planning.floor.mixed import BlockRule, PodBlock, mixed
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.racks import Rack, rack_type

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
BIG = Rack(rack_type("generic-cabinet-45u-800x1200"))
GPU = PodRacks(("NET", "GPU1", "GPU2", "GPU3"), 8, (("SPINE", 4),), mdas=0)
DISKS = PodRacks(("DISK",), 30, (("S-NET", 2),), mdas=0)
CPUS = PodRacks(("CPU",), 20, (("C-NET", 2),), mdas=0)
MIX = {"GPU": 8, "Storage": 1, "Compute": 1}
STORAGE = """format = "ictdesign.hall-cabinets"
schema = 1
cord = "LC/UPC -> LC/UPC, OS2, 20 m"
cord_od_mm = 3
[compute]
name = "DISK"
it_kw = 12
weight_kg = 1100
cables = {LEAF = 4}
[[network]]
name = "LEAF"
count = 2
serves = 12
"""


def racks_of(big=False, rules=(), areas=None, **counts):
    many = {"GPU": None, "Storage": 1, "Compute": 1} | counts
    blocks = [PodBlock("GPU", GPU, BIG if big else None, count=many["GPU"]),
              PodBlock("Storage", DISKS, count=many["Storage"]),
              PodBlock("Compute", CPUS, count=many["Compute"])]  # fmt: skip
    return mixed(blocks, mda=4, mdas=1, rules=rules, areas=areas)


def holds(length_mm, width_mm, racks, spacing=SIZES):
    """Whether the planner itself fits the mix in a room."""
    try:
        return bool(fit_pods(Room(length_mm, width_mm), spacing, racks).plans)
    except RuleError:
        return False


# --- Y9: the smallest rooms -------------------------------------------------------------------


@pytest.mark.parametrize("big", [False, True])
def test_y9_every_size_holds_the_mix_and_one_step_smaller_does_not(big):
    found = hall_sizes(SIZES, racks_of(big), MIX)
    exact = racks_of(big, **MIX)
    assert found.kinds == MIX and found.pods == 10 and len(found.options) == 6
    assert [o.area_m2 for o in found.options] == sorted(o.area_m2 for o in found.options)
    for o in found.options:
        assert o.kinds["GPU"] >= 8 and (o.kinds["Storage"], o.kinds["Compute"]) == (1, 1)
        assert holds(o.length_mm, o.width_mm, exact)
        assert not holds(o.length_mm - 1000, o.width_mm, exact)
        # narrower, it would have to be longer: a size of its own, or none within the limits
        assert not holds(o.length_mm, o.width_mm - 1000, exact)


@pytest.mark.parametrize("rules", [(), (BlockRule("apart", ("GPU", "Storage"), "Noise"),)])
def test_y9_no_smaller_room_was_missed(rules):
    """Every room of 4 m steps is planned on its own, and the best of them are the same."""
    step, longest, widest = 4000, 48_000, 28_000
    exact = racks_of(rules=rules, GPU=2)
    found = hall_sizes(SIZES, exact, {}, step_mm=step, keep=50, most_length_mm=longest,
                       most_width_mm=widest)  # fmt: skip
    hold = {(x, y) for x in range(step, longest + 1, step) for y in range(step, widest + 1, step)
            if holds(x, y, exact)}  # fmt: skip
    best = {(x, y) for x, y in hold
            if not any(a <= x and b <= y and (a, b) != (x, y) for a, b in hold)}  # fmt: skip
    assert best
    assert {(o.length_mm, o.width_mm) for o in found.options} == best


def test_y9_how_much_longer_for_one_more_of_the_first_kind():
    for o in hall_sizes(SIZES, racks_of(), MIX, keep=3).options:
        assert o.more_of == "GPU"
        more = racks_of(GPU=o.kinds["GPU"] + 1)
        near = next((mm for mm in range(1000, 12_001, 1000)
                     if holds(o.length_mm + mm, o.width_mm, more)), 0)  # fmt: skip
        assert o.more_mm == near
        assert (o.more_pods > o.kinds["GPU"]) == bool(near)


def test_y9_a_room_with_columns_or_rules_or_gaps_for_posts_is_no_smaller():
    ask = {"keep": 1, "most_length_mm": 50_000, "most_width_mm": 30_000}
    bare = hall_sizes(SIZES, racks_of(), {"GPU": 3}, **ask).options[0]
    grid = hall_sizes(SIZES, racks_of(), {"GPU": 3}, columns=HallColumnGrid(9_000), **ask)
    assert grid.options[0].area_m2 >= bare.area_m2 and grid.options[0].plan.rows.room.columns
    ruled = racks_of(areas=AreaRules((AreaRule("MDA", "1-2"),)))
    o = hall_sizes(SIZES, ruled, {"GPU": 3}, **ask).options[0]
    assert o.area_m2 >= bare.area_m2
    assert {o.plan.rows.row_number(c.line, c.row) for c in o.plan.cabinets()
            if c.kind == "MDA"} <= {1, 2}  # fmt: skip
    posts = replace(SIZES, post_gap_mm=120)
    o = hall_sizes(posts, racks_of(big=True), {"GPU": 3}, **ask).options[0]
    assert holds(o.length_mm, o.width_mm, racks_of(big=True, GPU=3), posts)
    a, b = o.corridors_mm[0]
    assert posts.corridor_mm[0] <= b - a <= posts.corridor_mm[1]


@pytest.mark.parametrize(("racks", "pods", "says"), [
    (racks_of(), {}, "GPU: say how many of its pods"),
    (racks_of(GPU=2), 4, "how many of each it must hold"),
    (racks_of(), {"GPU": 2, "Tape": 1}, "no kind of pod called Tape; there are: GPU, Storage"),
    (racks_of(), {"GPU": 0}, "at least 1 pod"),
    (racks_of(), 90, "holds 90 GPU, 1 Storage, 1 Compute: allow a longer"),
    (GPU, {"GPU": 2}, "as one number"),
])  # fmt: skip
def test_y9_what_it_cannot_do(racks, pods, says):
    with pytest.raises(RuleError, match=says):
        hall_sizes(SIZES, racks, pods, most_length_mm=40_000, most_width_mm=40_000)


# --- Y10: by kind -------------------------------------------------------------------------------


def test_y10_the_drawing_names_every_kind():
    found = hall_sizes(SIZES, racks_of(), 3, keep=2)
    d = found.drawing()
    said = [x.text for x, *_ in d.walk() if isinstance(x, Text)]
    assert d.title == "Room sizes for 3 GPU, 1 Storage, 1 Compute"
    assert {"Storage", "Compute", "MDA"} <= set(said)
    for o in found.options:
        assert any(x.startswith(f"{of_each(o.kinds)}, ") for x in said)
        if o.more_mm:
            assert f"{o.more_mm // 1000} m longer holds {o.more_pods} GPU" in said


@pytest.fixture
def files(tmp_path, monkeypatch):
    (tmp_path / "storage.toml").write_text(STORAGE)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main([*map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("pods", [(3,), ()])
def test_y10_the_command_sizes_a_mix_and_its_next_command_holds_it(files, pods):
    gpu = "GPU=dgx-gb200" if pods else "GPU=dgx-gb200, count=3"
    ask = ("hall-size", *pods, "--block", gpu, "--block", "Storage=storage.toml, count=1, sus=2",
           "--longest", "50 m", "--keep", 1)  # fmt: skip
    code, out, err = run(*ask)
    assert code == 0, err
    assert out.startswith("3 GPU, 1 Storage: 6,912 GPUs, 12.4 MW in the compute racks\n")
    data = json.loads(run(*ask, "--json")[1])
    assert data["kinds"] == {"GPU": 3, "Storage": 1} and data["pods"] == 4
    assert data["options"][0]["kinds"]["GPU"] >= 3 and data["options"][0]["more_of"] == "GPU"
    code, _, err = run(*shlex.split(data["next"])[1:])
    assert code == 0, err
    hall = load(files / "hall-1" / "hall.toml")
    plan = search(**hall.request()).best.plan
    assert sum(p.block == "GPU" for p in plan.pods) >= 3
    assert sum(p.block == "Storage" for p in plan.pods) == 1
    # the hall's own file has the mix too
    code, out, err = run("hall-size", *pods, "--hall", "hall-1/hall.toml", "--keep", 1)
    if pods:  # its file says at least 3, so there is no number to give
        assert code == 2 and "how many of each" in err
    else:
        assert code == 0 and out.startswith("3 GPU, 1 Storage\n")


@pytest.mark.parametrize(("argv", "says"), [
    ((), "say how many pods"),
    (("--block", "GPU=dgx-gb200", "--pod-sus", 2), "leave out --system and --pod-sus"),
    (("--block", "GPU=dgx-gb200", "--hall", "x.toml"), "leave out --hall"),
    (("--block", "GPU=dgx-gb200", "--block", "Storage=storage.toml"), "say how many of its pods"),
])  # fmt: skip
def test_y10_what_the_command_cannot_use(files, argv, says):
    code, _, err = run("hall-size", *argv)
    assert code == 2 and says in err
