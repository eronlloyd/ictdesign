"""What a hall's layout yields, and two layouts side by side (#980)."""

import io
import json
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.cli import main
from ictdesign.planning.floor.hall_file import example, load, write_example
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pods import Mda, Pod, PodPlan, PodRacks, PodTrays, pod_plans
from ictdesign.planning.floor.rows import Line, Room, Row, RowPlan, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.reference import PlanningError
from ictdesign.planning.scorecard import (
    SuLoad,
    _side_tables,
    compare,
    count_limits,
    score,
    score_hall,
    score_sheets,
)
from ictdesign.routing.tray_study import TrayAssembly
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"))
SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1829, 3050), row_cabinets=(10, 26))


def wire(name, od_mm):
    return TrayAssembly(name, CableLine.custom(od_mm, 1, label=name))


CORD, COPPER, TRUNK = wire("Cord", 3.0), wire("Copper", 7.55), wire("Trunk", 10.7)


@pytest.fixture(scope="module")
def small():
    hall = example()
    return hall, search(**hall.request())


# --- one pod, by hand ----------------------------------------------------------------------


def by_hand(**kw):
    """One line, two rows of four 600 by 1070 mm cabinets either side of a 2 m corridor in a 20 by
    10 m room. The pod is two SUs of three and one spine, so 7 of the 8 positions are taken."""
    room = Room(20_000, 10_000)
    rows = RowPlan(room, SIZES, (Line(5000, 1),), (Row(5600, 4), Row(10_000, 4)))
    plan = pod_plans(rows, PodRacks(("NET", "R1", "R2"), 2, (("SPINE", 1),), mdas=0))[0]
    door = Keepout("Way in", rect(0, 4000, 100, 1000), "door")
    layout = plan.place(Layout(Floor("Hall", rect(0, 0, 20_000, 10_000), [door])), CABINET)
    laid = cabling(plan, layout, [PodCable(CORD, "R*", "NET", 10, "su")])
    return score(laid, **kw)


def test_the_yield_of_one_pod_by_hand():
    s = by_hand(su=SuLoad(144, 240, "by hand"))
    got = {m.id: m.value for m in s.measures}
    assert (got["pods"], got["sus"], got["gpus"]) == (1, 2, 288)
    assert got["it_mw"] == pytest.approx(0.48)
    assert got["density"] == pytest.approx(480 / 200)
    assert (got["cabinets"], got["stranded"], got["columns"]) == (7, 1, 0)
    # one line has no aisle of its own, so the narrowest allowed counts
    assert got["white_space_used"] == pytest.approx(7 * 0.6 * (1.07 + 1.829) / 200 * 100)
    assert got["cable_su"] == pytest.approx(got["cable"] * 1000 / 2)


def test_the_floor_load_by_hand_and_its_rating():
    s = by_hand(rack_kg={"R*": 1500, "*": 500})
    kn = 1500 * 9.80665 / 1000
    assert s["load_cabinet"].value == pytest.approx(kn / (0.6 * 1.07))
    beside = kn / (0.6 * (1.07 + 1.829))
    assert s["load_aisles"].value == pytest.approx(beside)
    assert s["load_hall"].value == pytest.approx((4 * 1500 + 3 * 500) * 9.80665 / 1000 / 200)
    assert s["load_aisles"].ok is None  # no rating: given, not checked
    assert not s["load_aisles"].assumed
    for rating, ok in ((beside + 0.001, True), (beside, True), (beside - 0.001, False)):
        rated = by_hand(rack_kg={"R*": 1500, "*": 500}, floor_rating_kn_m2=rating)
        assert rated["load_aisles"].ok is ok
        assert rated.ok is ok


def test_what_was_not_given_is_left_out_or_marked():
    s = by_hand()
    assert s["gpus"].value is None
    assert s["it_mw"].text == "-"
    assert s["load_cabinet"].assumed  # all that the cabinet is rated to hold
    items = [a.item for a in s.assumptions]
    assert "Room, columns and doors" in items
    assert "Floor rating" in items
    assert "Room, columns and doors" not in [
        a.item for a in by_hand(room_source="hall.ifc").assumptions
    ]
    with pytest.raises(RuleError, match="above zero"):
        by_hand(rack_kg={"R*": 0})


def test_an_su_of_a_reference_architecture():
    su = SuLoad.of("dgx-gb200")  # eight NVL72 racks at 120 kW
    assert (su.gpus, su.it_kw) == (576, 960)
    with pytest.raises(PlanningError, match="No reference architecture"):
        SuLoad.of("abacus")


# --- the 18-pod hall, and its MDAs moved into pod 1 ----------------------------------------


def hall_of_18(mdas, free):
    """Four main corridors by five bays of four lines, rows of 20 cabinets. ``free`` are the bays
    without a pod."""
    lines = tuple(Line(3465 + 2899 * n, 1 if n % 2 == 0 else -1) for n in range(20))
    rows = tuple(Row(1830 + 13_830 * n, 20) for n in range(8))
    length, width = 112_470, 63_081
    racks = PodRacks(("LEAF", "SPINE", *(f"GPU{n}" for n in range(1, 9))), 12,
                     (("CORE", 8), ("ETH", 4)))  # fmt: skip
    bays = [b for b in range(20) if b not in free]
    pods = tuple(Pod(n, b // 5, tuple(range(b % 5 * 4, b % 5 * 4 + 4)))
                 for n, b in enumerate(bays, 1))  # fmt: skip
    cross = tuple((lines[n].y_mm + 1070 + lines[n + 1].y_mm) / 2 for n in (7, 11))
    plan = PodPlan(RowPlan(Room(length, width), SIZES, lines, rows), racks, PodTrays(), pods,
                   mdas, cross)  # fmt: skip
    door = Keepout("Way in", rect(0, 800, 100, 1800), "door")
    empty = Layout(Floor("Hall", rect(0, 0, length, width), [door], ceiling_mm=5000))
    turn = {"in_turn": True, "tray_tier": 2}
    cables = [PodCable(CORD, "GPU*", "LEAF", 72, "su"), PodCable(CORD, "LEAF", "SPINE", 576, "su"),
              PodCable(CORD, "SPINE", "CORE", 72), PodCable(CORD, "GPU*", "ETH", 72, **turn),
              PodCable(COPPER, "GPU*", "LEAF", 18, "su", tray_tier=2),
              PodCable(TRUNK, "ETH", "MDA-A-*", 12, "hall", **turn),
              PodCable(TRUNK, "ETH", "MDA-B-*", 12, "hall", **turn)]  # fmt: skip
    laid = cabling(plan, plan.place(empty, CABINET), cables, slack_mm=2000)
    return score(laid, su=SuLoad.of("dgx-gb200"), rack_kg={"GPU*": 1472})


@pytest.fixture(scope="module")
def mda_moved():
    middle = hall_of_18((Mda("A", 1, (9,)), Mda("B", 2, (9,))), (7, 12))
    pod_1 = hall_of_18((Mda("A", 0, (0,)), Mda("B", 0, (1,))), (0, 19))
    return compare(middle, pod_1)


def test_moving_the_mdas_into_pod_1_overfills_a_corridor_tray(mda_moved):
    one, two = mda_moved.one, mda_moved.two
    assert one["gpus"].value == two["gpus"].value == 124_416
    assert one["it_mw"].value == pytest.approx(207.36)
    assert one["tray_fill"].value < 50
    assert one.ok
    # past the cross tray: 1,440 trunks of 10.7 mm alone take 111 % of a 30 by 6 in tray
    assert two["tray_fill"].value > 1440 * 3.14159 / 4 * 10.7**2 / (762 * 152.4) * 100
    assert two["tray_fill"].note == "Corridor 1 backbone tray, tray tier 2"
    assert not two.ok
    assert "Corridor 1 backbone tray" in two.problems[0]
    assert two["mda_gap"].value == pytest.approx(1.829)
    better = {r.id: r.better for r in mda_moved.rows}
    assert better["pods"] is None
    assert {better[k] for k in ("tray_fill", "trays_over", "mda_gap", "longest:Trunk")} == {0}


def test_this_layout_not_the_room_limits_18_pods(mda_moved):
    room = mda_moved.one.limits[0]
    assert room.at_most >= room.fits > 18
    assert mda_moved.one.limited_by.startswith("This layout, not the room")


# --- what limited the count ----------------------------------------------------------------


def test_each_thing_is_tested_by_taking_it_away(small):
    hall, found = small
    s = score_hall(hall, found)
    limits = {x.name: x for x in s.limits}
    assert limits["Room"].at_most == found.at_most == 9
    assert (limits["Doors"].at_most, limits["Doors"].gain) == (10, 1)
    assert limits["Columns"].gain == limits["Row length"].gain == 0
    assert "doors (10)" in s.limited_by


def test_pods_left_out_for_the_cables_are_what_limited_the_count(small):
    hall, found = small
    s = score_hall(hall, replace(found, designs=(replace(found.best, left_out=2),),
                                 broken={"tray-fill": 1}))  # fmt: skip
    assert s.limited_by == "The cables: 2 pods left out so that they fit."
    assert ("Fullest tray", "It ruled out 1 plan of the search.") in [
        (x.name, x.finding) for x in s.limits
    ]


def test_the_count_can_be_left_untested_and_the_measures_stay_the_same(small, monkeypatch):
    whole = score(small[1].best)

    def never(*args, **kwargs):
        raise AssertionError("it was tested")

    monkeypatch.setattr("ictdesign.planning.scorecard.count_limits", never)
    s = score(small[1].best, test_count=False)
    assert (s.measures, s.problems) == (whole.measures, whole.problems)
    assert (s.limited_by, s.limits) == ("", ())
    (limited, _) = _side_tables(s)
    assert limited.rows[0].text == "Not tested."
    assert score_sheets(s).ordered()


def test_sizes_that_hold_no_pod_say_so(small):
    plan = small[1].best.plan
    tight = replace(plan.rows.spacing, aisle_mm=(12_000, 12_000), wall_mm=9000)
    (room, *_) = count_limits(plan, spacing=tight)
    assert (room.at_most, room.finding) == (None, "These sizes hold no pod in this room.")


# --- two layouts ---------------------------------------------------------------------------


def test_a_layout_is_level_with_itself(small):
    s = score_hall(*small)
    assert {r.better for r in compare(s, s).rows} == {None}
    assert not [r for r in compare(s, s).rows if r.difference.strip("0.") not in ("", "-")]


def test_the_rules_are_held_and_their_assumed_values_listed(small):
    hall, found = small
    s = score_hall(hall, found)
    assert s.ok
    assert s["walk"].limit == 45
    said = {a.item: (a.value, a.confirm) for a in s.assumptions}
    assert said["Narrowest aisle"] == ("1829 mm", "owner")
    strict = hall.ruleset().changed("tray-fill", 20).changed("walk", 30)
    broken = score(found.best, rules=strict)
    assert len(broken.problems) == 2  # each said once
    assert not broken["walk"].ok
    with pytest.raises(RuleError, match="has no layout 9"):
        score_hall(hall, found, 8)


# --- sheets and command --------------------------------------------------------------------


def test_the_sheets_open_with_the_scorecard_and_end_with_the_assumptions(small):
    one, two = (score_hall(*small, n) for n in (0, 2))
    alone, both = score_sheets(one), score_sheets(one, two)
    assert [s.number for s in alone.ordered()] == ["T-101", "T-601"]
    assert [s.number for s in both.ordered()] == ["T-001", "T-101", "T-102", "T-601"]
    assert not [p for p in both.check() if p.severity == "error"]
    assert both.project.notice_text().endswith("ictdesign.dev · CC BY 4.0")
    (view,) = alone.ordered()[0].views
    words = {it.text for it, *_ in view.drawing.walk() if hasattr(it, "text")}
    assert {"Pod 1", "Pod 8", "MDA A", "MDA B", "Scalable unit"} <= words
    columns = [c for c in one.cabling.layout.floor.keepouts if c.kind == "column"]
    x, y = columns[0].outline[0]
    assert [it for it, *_ in view.drawing.walk() if (x, y) in getattr(it, "points", ())]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-score", *map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def files(tmp_path_factory, small):
    folder = tmp_path_factory.mktemp("hall")
    write_example(folder)
    search(**load(folder / "hall.toml").request(), folder=folder / "searched")
    return folder


def test_the_command_compares_two_layouts_of_a_hall(files, small):
    kept = ("--searched", files / "searched")
    code, out, _ = run(files / "hall.toml", *kept, "--layout", 1, "--layout", 3, "--json")
    assert code == 0
    data = json.loads(out)
    assert next(r for r in data["comparison"] if r["id"] == "pods")["values"] == ["8", "7"]
    code, out, _ = run(files / "hall.toml", files / "hall.toml", *kept, "--ra", "dgx-gb200")
    assert code == 0
    assert "A is Hall 1, layout 1." in out


def test_the_command_writes_one_layouts_yield(files):
    pytest.importorskip("reportlab")
    code, out, _ = run(files / "hall.toml", "--searched", files / "searched", "--su-gpus", 288,
                       "--su-kw", 480, "--floor-rating", 5, "-o", files / "yield.pdf")  # fmt: skip
    assert code == 1  # over the floor's rating
    assert "Problem: Heaviest cabinet and half its aisles" in out
    assert (files / "yield.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (("--su-gpus", 288), "--su-kw together"),
        (("--ra", "abacus"), "No reference architecture"),
        (("--rack-kg", "GPU"), "such as GPU"),
        (("--layout", 9), "no layout 9"),
        (("--layout", 1, "--layout", 2, "--layout", 3), "two at most"),
    ],
)
def test_the_command_says_what_is_wrong(files, argv, says):
    code, _, err = run(files / "hall.toml", "--searched", files / "searched", *argv)
    assert code == 2
    assert says in err


def test_the_command_takes_two_halls_at_most(files):
    code, _, err = run(*[files / "hall.toml"] * 3)
    assert code == 2
    assert "or two to compare" in err
