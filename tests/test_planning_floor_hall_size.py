"""How big a hall must be for a number of pods (#1331)."""

import io
import json
import shlex

import pytest

from ictdesign.cli import main
from ictdesign.draw import Text, svg_file
from ictdesign.planning.floor.columns import HallColumnGrid
from ictdesign.planning.floor.hall_file import load, write_example
from ictdesign.planning.floor.hall_size import LEAVES_OUT, _Rooms, hall_sizes
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.rows import Door, Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.racks import Rack, rack_type

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
POD = PodRacks(su=("NET", "R1", "R2", "R3", "R4"), sus=8, network=(("SPINE", 4),), mda=8)
GRID = HallColumnGrid(12_000)
# rooms small enough to look at every one of them
SMALL = {"most_length_mm": 50_000, "most_width_mm": 30_000}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-size", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


def pods_in(room):
    try:
        return len(fit_pods(room, SIZES, POD).best.pods)
    except RuleError:
        return 0


def test_the_first_size_by_hand():
    """Two rows of 10 and 12 twice over, half a pod in each pair: 34.29 m, so 35 m in whole meters.
    Six pods take six lines and the MDAs one: 7 cabinets deep, 6 aisles and the way round."""
    first = hall_sizes(SIZES, POD, 6, keep=1).options[0]
    assert 2 * 1200 + 3 * 1830 + 44 * 600 == 34_290
    assert 2 * 1200 + 7 * 1070 + 6 * 1829 == 20_864
    assert (first.length_mm, first.width_mm, first.pods) == (35_000, 21_000, 6)
    assert first.area_m2 == 735
    assert first.ratio == pytest.approx(35 / 21)


@pytest.mark.parametrize("columns", [None, GRID])
def test_no_smaller_room_was_missed(columns):
    """Every room of 4 m steps is planned on its own, and the best of them are the same."""
    step = 4000
    found = hall_sizes(SIZES, POD, 3, columns=columns, step_mm=step, keep=50, **SMALL)
    rooms = _Rooms(SIZES, POD, None, columns, (1, 2))
    hold = {(x, y) for x in range(step, 50_001, step) for y in range(step, 30_001, step)
            if x * y > 300e6 and pods_in(rooms.of(x, y)) >= 3}  # fmt: skip
    best = {(x, y) for x, y in hold
            if not any(a <= x and b <= y and (a, b) != (x, y) for a, b in hold)}  # fmt: skip
    assert best
    assert {(o.length_mm, o.width_mm) for o in found.options} == best
    assert found.found == len(best)


@pytest.mark.parametrize("columns", [None, GRID])
def test_the_limit_of_a_room_is_the_planners(columns):
    rooms = _Rooms(SIZES, POD, None, columns, (1, 2))
    for x, y in ((40_000, 11_000), (47_000, 21_000), (35_000, 26_000), (52_000, 24_000)):
        assert rooms.at_most(x, y) == fit_pods(rooms.of(x, y), SIZES, POD).at_most


def test_options_are_ranked_and_hold_their_pods():
    found = hall_sizes(SIZES, POD, 5, **SMALL)
    areas = [o.area_m2 for o in found.options]
    assert areas == sorted(areas)
    for o in found.options:
        assert o.pods >= 5
        assert 0 < o.cabinets_pct < 33  # the most these sizes allow
        assert o.open == o.plan.rows.cabinets - o.pods * POD.racks - 2 * POD.mda


def test_how_much_longer_for_the_next_pods():
    for o in hall_sizes(SIZES, POD, 4, **SMALL).options:
        longer = [pods_in(Room(o.length_mm + mm, o.width_mm)) for mm in range(1000, 12_001, 1000)]
        more = next((i for i, n in enumerate(longer) if n > o.pods), None)
        if more is None:
            assert (o.more_mm, o.more_pods) == (0, 0)
        else:
            assert (o.more_mm, o.more_pods) == ((more + 1) * 1000, longer[more])


def test_columns_cost_floor_and_go_with_the_room():
    bare = hall_sizes(SIZES, POD, 6, keep=1).options[0]
    found = hall_sizes(SIZES, POD, 6, columns=GRID, keep=1, most_length_mm=60_000)
    o = found.options[0]
    assert o.area_m2 >= bare.area_m2
    columns = [k for k in o.room.floor.keepouts if k.kind == "column"]
    assert len(columns) == len(o.plan.rows.room.columns) > 0
    placed = o.plan.place(o.room, Rack(rack_type("generic-cabinet-42u-600x1070")))
    assert len(placed.racks) == o.pods * POD.racks + 2 * POD.mda
    assert not [
        p for p in placed.review().problems if p.severity == "error" and "column" in p.message
    ]


def test_a_door_in_line_with_a_corridor_costs_no_pod():
    o = hall_sizes(SIZES, POD, 6, keep=1).options[0]
    a, b = o.corridors_mm[0]
    assert SIZES.corridor_mm[0] <= b - a <= SIZES.corridor_mm[1]
    beside = Door("N", ((a + b) // 2 - 900, (a + b) // 2 + 900), False)
    assert pods_in(Room(o.length_mm, o.width_mm, doors=(beside,))) == 6
    facing = Door("W", (1000, 2800), True)
    assert pods_in(Room(o.length_mm, o.width_mm, doors=(facing,))) < 6


def test_the_drawing_has_every_option():
    found = hall_sizes(SIZES, POD, 4, columns=GRID, **SMALL)
    d = found.drawing()
    said = [x.text for x, *_ in d.walk() if isinstance(x, Text)]
    for n, o in enumerate(found.options, 1):
        size = f"{n}. {o.length_mm // 1000} m by {o.width_mm // 1000} m: {o.area_m2:,.0f} m²"
        assert size in said
    assert "Assumed column" in said
    assert svg_file(d)


@pytest.mark.parametrize(("given", "says"), [
    ({"pods": 40, "most_length_mm": 40_000}, "No room up to 40 m by 60 m holds 40 pods"),
    ({"pods": 0}, "at least 1 pod"),
    ({"pods": 2, "step_mm": 0}, "a step of 1 mm"),
    ({"pods": 2, "columns": HallColumnGrid(12_000, move=True)}, "even grid"),
])  # fmt: skip
def test_what_it_cannot_do(given, says):
    with pytest.raises(RuleError, match=says):
        hall_sizes(SIZES, POD, **given)


@pytest.mark.parametrize("options", [
    (), ("--column-span", "12 m"), ("--pod-sus", "2", "--cooling", "outside"),
    ("--system", "dgx-gb300", "--rule", "aisle-min=2400"),
])  # fmt: skip
def test_the_next_command_holds_the_pods(options, tmp_path, monkeypatch):
    """The planner lays the cables and measures the walks too, with the doors it suggests."""
    code, out, _ = run(4, "--longest", "50 m", *options, "--json")
    data = json.loads(out)
    assert code == 0
    assert data["leaves_out"] == list(LEAVES_OUT)
    monkeypatch.chdir(tmp_path)
    assert main(shlex.split(data["next"])[1:], out=io.StringIO(), err=io.StringIO()) == 0
    found = search(**load(tmp_path / "hall-1" / "hall.toml").request())
    assert len(found.best.plan.pods) >= 4


def test_the_command_reads_a_halls_own_pod(tmp_path):
    write_example(tmp_path)
    plans = tmp_path / "sizes.svg"
    code, out, _ = run(3, "--hall", tmp_path / "hall.toml", "--keep", 2, "-o", plans)
    assert code == 0
    assert "3 pods of 44 cabinets\n" in out
    assert "Not counted:" in out
    assert "hall-brief" not in out
    assert plans.read_text().count("<svg") == 1


@pytest.mark.parametrize(("argv", "says"), [
    ((3, "--hall", "hall.toml", "--pod-sus", 2), "leave out --hall"),
    ((3, "--rule", "aisle-min"), "aisle-min"),
    ((3, "--longest", "wide"), "wide"),
    ((3, "--system", "abacus"), "abacus"),
])  # fmt: skip
def test_what_the_command_cannot_use(argv, says):
    code, _, err = run(*argv)
    assert code == 2
    assert says in err
