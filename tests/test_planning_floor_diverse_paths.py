"""Whether two MDAs' trunks run apart (#980, diverse paths)."""

import dataclasses
from contextlib import suppress

import pytest

from ictdesign.planning.floor.distribution import AreaRule, AreaRules
from ictdesign.planning.floor.diverse_paths import (
    _legs,
    add_shared_trays,
    diverse_paths,
    second_tray,
    shared_m,
)
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, PodTrays, pod_plans
from ictdesign.planning.floor.rows import Line, Room, Row, RowPlan, Spacing
from ictdesign.planning.floor.rules import Limit, RuleError, loads
from ictdesign.routing.diverse import shared
from ictdesign.spaces.floor import floor_plan

from .test_planning_floor_pod_cables import CORD, TRUNK, placed
from .test_planning_floor_pods import small_room
from .test_planning_floor_rows import SIZES

RACKS = PodRacks(("NET", "R1", "R2"), 2, (("SPINE", 2),), mda=2, mdas=2)
TRUNKS = [PodCable(TRUNK, "SPINE", f"MDA-{m}-*", 12, within="hall", in_turn=True, tray_tier=n)
          for n, m in enumerate("AB", 1)]  # fmt: skip


@pytest.fixture(scope="module")
def hall():
    ask = example().request()
    plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), ask["racks"]).best
    return cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])


@pytest.fixture(scope="module")
def study(hall):
    return hall.study("MDA-*")


def split(study):
    return [[r for n, r in study.routes.items() if m in n] for m in ("MDA-A", "MDA-B")]


def to_own_corridor(hall):
    """Each pod's trunks only to the MDA beside its own main corridor."""
    mda = {m.corridor: f"MDA-{m.letter}-" for m in hall.plan.mdas}
    own = {f"P{p.number:02d}-": mda[p.corridor] for p in hall.plan.pods}
    return hall.only(lambda r: r.b.startswith(own[r.a[:4]]))


def small(prefix="", cables=TRUNKS):
    """Three lines beside two main corridors, the MDAs on the middle one, a pod on each other."""
    lines = tuple(Line(y, 1, False) for y in (4000, 8000, 12_000))
    rows = RowPlan(dataclasses.replace(small_room(), columns=()), SIZES, lines,
                   (Row(3000, 4), Row(7400, 4), Row(11_800, 4), Row(16_200, 4)))  # fmt: skip
    plan = next(p for p in pod_plans(rows, RACKS, mda_lines=(1,))
                if [m.lines for m in p.mdas] == [(1,), (1,)])  # fmt: skip
    return cabling(plan, placed(plan, prefix=prefix), cables, prefix=prefix)


def test_the_shared_trays_are_the_routing_engines(hall, study):
    [found] = diverse_paths(hall)
    tags = shared(*split(study), kinds=["tray"])
    assert {t.split(":")[1] for t in tags} == {t.tray for t in found.trays}


def test_the_pods_cut_off_are_the_routing_engines(hall, study):
    [found] = diverse_paths(hall)
    lost = []
    for p in hall.plan.pods:
        mine = [r for n, r in study.routes.items() if n.startswith(f"P{p.number:02d}-")]
        risks = [{t for e in r.edges for t in e.risks if t.startswith(("tray:", "fitting:"))}
                 for r in mine]  # fmt: skip
        if set.intersection(*risks):
            lost.append(f"Pod {p.number}")
    assert found.cut_off == tuple(lost)
    assert len(lost) < len(hall.plan.pods)  # one pod keeps an MDA, so the check tells them apart


def test_a_small_hall_by_hand():
    laid = small()
    [found] = diverse_paths(laid)
    assert [(m.letter, m.corridor) for m in laid.plan.mdas] == [("A", 0), ("B", 1)]
    assert found.corridors == (1, 2)
    assert (found.a_trunks, found.b_trunks) == (len(laid.plan.pods) * 2 * 12,) * 2
    # one line a pod: all its trunks leave by the fitting over its rows, whichever way they go
    assert found.cut_off == tuple(f"Pod {p.number}" for p in laid.plan.pods)
    assert found.shared_m == pytest.approx(sum(t.length_m for t in found.trays))
    # A's trunks are in tray tier 1 and B's in tier 2: the same trays all the same
    assert found.trays


def test_trunks_that_share_nothing_pass(hall):
    [found] = diverse_paths(to_own_corridor(hall))
    assert found.diverse
    assert (found.corridors, found.trays, found.fittings, found.cut_off) == ((), (), (), ())
    assert found.problems() == []


def test_shared_paths_warn_unless_they_are_required():
    [found] = diverse_paths(small())
    found = dataclasses.replace(found, fittings=(("Pod 1", "Corridor 1 backbone tray"),))
    asked = found.problems(required=True)
    assert {p.kind for p in asked} == {"mda-corridor", "mda-tray", "mda-fitting"}
    assert {p.severity for p in asked} == {"error"}
    # diverse paths are preferred: the same findings, as advice
    assert found.problems() == [dataclasses.replace(p, severity="warning") for p in asked]


def test_a_corridor_can_be_shared_with_no_tray(hall):
    # B's trunks from corridor 1 only, A's from corridor 2 only: they cross over each other
    mda = {m.letter: m.corridor for m in hall.plan.mdas}
    corridor = {f"P{p.number:02d}-": p.corridor for p in hall.plan.pods}
    got = hall.only(lambda r: "MDA" in r.b and corridor[r.a[:4]] != mda[r.b[4]])
    [found] = diverse_paths(got)
    assert not found.diverse
    assert found.corridors == (1, 2)
    assert found.cut_off == ()  # no pod has trunks to both


def test_an_mda_with_no_trunks_is_not_passed(hall):
    [found] = diverse_paths(hall.only(lambda r: "MDA-A" in r.b))
    assert not found.diverse
    [p] = found.problems()
    assert (p.kind, p.severity, p.refs) == ("mda-trunks", "warning", ("MDA B",))
    assert found.problems(required=True)[0].severity == "error"  # not shown to be diverse


def test_cables_between_the_mdas_count_for_neither():
    tie = PodCable(CORD, "MDA-A-*", "MDA-B-*", 6, within="hall")
    assert diverse_paths(small(cables=[*TRUNKS, tie])) == diverse_paths(small())
    [found] = diverse_paths(small(cables=[tie]))
    assert (found.a_trunks, found.b_trunks, found.trays) == (0, 0, ())


def test_a_prefix_changes_only_the_names():
    [plain], [named] = diverse_paths(small()), diverse_paths(small("H2 "))
    assert (named.a, named.b) == ("H2 MDA A", "H2 MDA B")
    assert named.corridors == plain.corridors
    assert named.cut_off == tuple("H2 " + p for p in plain.cut_off)
    assert [t.tray for t in named.trays] == ["H2 " + t.tray for t in plain.trays]


def test_one_mda_has_nothing_to_compare():
    ask = example().request()
    racks = dataclasses.replace(ask["racks"], mdas=1)
    plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), racks).best
    laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"][:3])
    assert diverse_paths(laid) == ()


def test_the_measure_is_the_checks_length(hall, study):
    rules = loads("""
        format = "ictdesign.layout-rules"
        schema = 1
        name = "Apart"
        [[limit]]
        id = "apart"
        name = "Tray both MDAs share"
        measure = "shared_tray_m"
        args = {a = "MDA-A*", b = "MDA-B*"}
        at_most = 0
        basis = "engineering"
        tied_to = "an example"
        why = "One cut must not take both"
        ask = "owner"
        """)
    [found] = diverse_paths(hall)
    judged = rules.judge(hall)
    assert judged.limits["apart"] == pytest.approx(found.shared_m)
    assert not judged.ok
    assert rules.judge(to_own_corridor(hall)).ok
    # the engine's trays, without their fittings
    assert 0 < shared_m(study, "MDA-A*", "MDA-B*") < found.shared_m


def test_the_drawing_colors_every_shared_tray(hall):
    found = diverse_paths(hall)
    d = floor_plan(hall.layout, clearances=False, problems=False)
    before = len(d.items)
    add_shared_trays(d, hall, found)
    new = [i for i in d.items[before:] if getattr(i, "title", "")]
    assert len(new) == len(found[0].trays)
    assert {i.layer for i in d.items[before:]} == {"shared-trays"}


def test_the_hall_plan_says_it():
    from ictdesign.planning.floor.hall_results import results
    from ictdesign.planning.floor.search import search

    hall = example()
    request = hall.request()
    said = results(hall, request["rules"], search(**request, target_value=8))
    [path] = said["paths"]
    assert (path["a"], path["b"], path["diverse"], path["corridors"]) == (
        "MDA A", "MDA B", False, [1, 2])  # fmt: skip
    [note] = [n for n in said["notes"] if "MDA B" in n]
    assert f"{path['shared_tray_m']:.1f} m of tray" in note
    assert all(p in note for p in path["cut_off"])
    assert "Diverse paths are preferred" in note
    # a limit on the shared tray settles it, so the note doesn't say it
    limit = Limit("apart", "Shared", "shared_tray_m", "owner", "asked", "owner", at_most=500,
                  args={"a": "MDA-A*", "b": "MDA-B*"})  # fmt: skip
    limited = dataclasses.replace(request["rules"], limits=(*request["rules"].limits, limit))
    said = results(hall, limited, search(**request | {"rules": limited}, target_value=8))
    [note] = [n for n in said["notes"] if "MDA B" in n]
    assert "preferred" not in note


# --- two backbone trays over each main corridor (#1189) ---


NARROW = PodTrays(backbone_in=(24, 6), cross_in=(24, 6), backbone_trays=2)
ENDS = AreaRules((AreaRule("MDA", "1-2, 27-28"),))  # an MDA at each end of the hall


def two(trays=NARROW, areas=ENDS, beside=True):
    """The example hall with two backbone trays: the MDAs at its ends, and with ``beside`` each
    spine's trunks to the MDA of the tray beside it."""
    ask = example().request()
    trunks = [dataclasses.replace(c, beside="AB"["MDA-B" in c.b] if beside else "")
              if c.a == "SPINE" else c for c in ask["cables"]]  # fmt: skip
    racks = dataclasses.replace(ask["racks"], areas=areas)
    sizes = dataclasses.replace(Spacing.of(ask["rules"]), row_cabinets=(10, 22))
    for plan in fit_pods(Room.of(ask["room"]), sizes, racks, trays).plans:
        with suppress(RuleError):  # a pod whose spines don't stand evenly on both sides
            return cabling(plan, plan.place(ask["room"], ask["rack"]), trunks)
    raise AssertionError("no plan has spines on both sides of every pod")


@pytest.fixture(scope="module")
def apart():
    return two()


def test_two_backbone_trays_can_share_no_tray_and_no_fitting(apart):
    [found] = diverse_paths(apart)
    assert (found.trays, found.fittings, found.cut_off, found.shared_m) == ((), (), (), 0)
    assert found.a_trunks == found.b_trunks > 0
    # they are over the same corridors, which the check still says
    assert found.corridors == (1, 2)
    assert [p.kind for p in found.problems()] == ["mda-corridor"]
    # the routing engine finds nothing in common either, in any fitting
    assert shared(*split(apart.study("MDA-*")), kinds=["tray", "fitting"]) == ()


@pytest.mark.parametrize("areas", [None, ENDS])
def test_the_engine_takes_the_trays_each_trunk_was_given(areas):
    laid = two(areas=areas, beside=False)
    study = laid.study("MDA-*")
    legs = _legs(laid)
    for name, r in study.routes.items():
        assert {e.pathway for e in r.edges if e.kind in ("run", "drop")} == set(legs[name])
        assert -10 <= laid.routes[name].length_mm - r.length_mm <= 5 * 340  # turns taken square


def test_each_mdas_trunks_keep_to_their_own_backbone_and_cross_trays(apart):
    order = sorted(apart.plan.mdas, key=lambda m: m.lines)
    for (name, legs), mda in ((x, m) for x in _legs(apart).items() for m in order):
        if f"MDA-{mda.letter}" in name:
            assert {t[-1] for t in legs if "backbone" in t} == {mda.letter}
            assert {t for t in legs if "Cross" in t} <= {f"Cross tray {order.index(mda) + 1}"}


def test_without_their_own_spines_only_row_trays_are_shared():
    [found] = diverse_paths(two(beside=False))
    assert found.trays
    assert all(t.tray.startswith("Row") for t in found.trays)


def test_trunks_that_cross_at_one_fitting_are_cut_off_by_it():
    # MDAs in the middle: past them, A's trunks turn where B's go straight on
    laid = small_two()
    [found] = diverse_paths(laid)
    study = laid.study("MDA-*")
    lost = []
    for p in laid.plan.pods:
        mine = [r for n, r in study.routes.items() if n.startswith(f"P{p.number:02d}-")]
        risks = [{t for e in r.edges for t in e.risks if t.startswith(("tray:", "fitting:"))}
                 for r in mine]  # fmt: skip
        if set.intersection(*risks):
            lost.append(f"Pod {p.number}")
    assert found.cut_off == tuple(lost)


def small_two():
    lines = tuple(Line(y, 1, False) for y in (4000, 8000, 12_000))
    rows = RowPlan(dataclasses.replace(small_room(), columns=()), SIZES, lines,
                   (Row(3000, 4), Row(8000, 4), Row(13_000, 4), Row(18_000, 4)))  # fmt: skip
    plan = next(p for p in pod_plans(rows, RACKS, NARROW, mda_lines=(1,))
                if [m.lines for m in p.mdas] == [(1,), (1,)])  # fmt: skip
    return cabling(plan, placed(plan), TRUNKS)


def test_what_the_second_tray_adds(apart, hall):
    more = second_tray(apart)
    one = dataclasses.replace(apart.plan, trays=dataclasses.replace(NARROW, backbone_trays=1))
    long = [sum(abs(a - b) for w in p.pathways() for a, b in zip(*w.points, strict=True)) / 1000
            for p in (one, apart.plan)]  # fmt: skip
    assert more.tray_m == pytest.approx(long[1] - long[0])
    assert more.tray_m > 40
    assert more.supports > 0
    assert (more.corridor_mm, more.was_mm) == (2489, 1830)
    assert second_tray(hall) is None


def test_beside_needs_two_trays_and_a_rack_there(apart):
    trunk = PodCable(TRUNK, "SPINE", "MDA-A-*", 12, within="hall", beside="A")
    with pytest.raises(RuleError, match="backbone_trays = 2"):
        small(cables=[trunk])
    with pytest.raises(RuleError, match="A or B, not 'C'"):
        dataclasses.replace(trunk, beside="C")
    laid = small_two()
    with pytest.raises(RuleError, match="pod 1 has 0 of its 1 P01-SPINE1 beside backbone tray B"):
        cabling(laid.plan, laid.layout,
                [dataclasses.replace(trunk, a="P01-SPINE1", beside="B")])  # fmt: skip


def test_a_hall_file_can_require_them_apart(tmp_path):
    from ictdesign.planning.floor.hall_file import load, write_example
    from ictdesign.planning.floor.hall_results import results
    from ictdesign.planning.floor.search import search

    file = next(p for p in write_example(tmp_path) if p.name == "hall.toml")
    text = file.read_text("utf-8")
    for letter in "AB":
        to = f'b = "MDA-{letter}-*"\n'
        text = text.replace(to, f'{to}beside = "{letter}"\n')
    text = text.replace(
        "[search]",
        """[trays]
backbone_in = [24, 6]
cross_in = [24, 6]
backbone_trays = 2

[[distribution.rule]]
area = "MDA"
rows = "1-2, 27-28"

[search]""",
    )
    file.write_text(text, "utf-8")
    hall = load(file)
    request = hall.request()
    limit = Limit("apart", "Shared", "shared_tray_m", "owner", "asked", "owner", at_most=0,
                  args={"a": "MDA-A*", "b": "MDA-B*"})  # fmt: skip
    rules = dataclasses.replace(request["rules"], limits=(*request["rules"].limits, limit))
    rules = rules.changed("row-max", 22)
    said = results(hall, rules, search(**request | {"rules": rules}, target_value=7))
    [path] = said["paths"]
    assert (path["shared_tray_m"], path["cut_off"]) == (0, [])
    [note] = [n for n in said["notes"] if n.startswith("the second backbone tray")]
    assert "2,489 mm wide or wider, where the rules allow 1,830 mm" in note
