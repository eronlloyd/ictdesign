"""Which rows each distribution area may stand in (D1 to D12 of the test catalog of #994)."""

import doctest
import hashlib
import itertools
import random
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.draw import Text
from ictdesign.planning.floor import distribution as module
from ictdesign.planning.floor.distribution import AreaRule, AreaRules
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.mirror import mirror_room, row_plans_for_both
from ictdesign.planning.floor.pod_fit import _candidates, fit_pods
from ictdesign.planning.floor.pods import (
    PodRacks,
    PodTrays,
    _ByRule,
    _centers,
    _nearest,
    _spots,
    pod_plans,
)
from ictdesign.planning.floor.rows import RowPlan, fit_lines, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search

from .test_planning_floor_pod_fit import every_pair_of_rows
from .test_planning_floor_pods import SMALL, small_room, wrong
from .test_planning_floor_rows import SIZES
from .test_planning_floor_rows import SMALL as TINY
from .test_planning_floor_rows import small_room as tiny_room

FIRST = AreaRule("MDA", "1-4", pod=1)
FOUR = PodRacks(("NET", "R1", "R2", "R3"), 8, (("SPINE", 4), ("CORE", 2)), mda=6, mdas=2)


def with_rules(racks, *rules, **kinds):
    return replace(racks, areas=AreaRules(rules, tuple(kinds.items())))


def rows_of(racks, room=None):
    return row_plans(room or small_room(), SIZES, pairs=True, worth=racks.worth)[0]


def stand(p, area):
    """The rows an area's racks stand in, by number."""
    return {p.rows.row_number(c.line, c.row) for c in p.cabinets() if p.racks.area(c.kind) == area}


def test_the_example_runs():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


# --- the rules -----------------------------------------------------------------------------


def look(text="", **more):
    h = loads(example_texts()[0] + text)
    rules = example().ruleset()
    return h, rules, search(**h.request(rules), **more)


FILE = """
[distribution]
racks = {SPINE = "HDA"}

[[distribution.rule]]
area = "MDA"
rows = "1-4"
pod = 1
"""


@pytest.fixture(scope="module")
def ruled():
    return look(FILE)


def test_d1_no_rules_leave_the_layouts_as_they_were():
    _, _, found = look()
    best = found.best.layout
    # where the cabinets of the example's five layouts stood before there were area rules
    where = repr([[(r.rack.name, r.box_mm, r.facing) for r in d.layout.racks]
                  for d in found.designs])  # fmt: skip
    assert hashlib.sha256(where.encode()).hexdigest()[:16] == "1000e875d0fa7ac4"
    assert {r.role.name for r in best.racks} == {"MDA", "Network", "Scalable unit"}
    rows = rows_of(SMALL)
    assert [(p.pods, p.mdas, p.cross_mm, p.cabinets()) for p in pod_plans(rows, SMALL)] == [
        (p.pods, p.mdas, p.cross_mm, p.cabinets())
        for p in pod_plans(rows, with_rules(SMALL, SPINE="IDA"))
    ]


@pytest.mark.parametrize("mdas", [1, 2])
def test_d2_d3_the_mda_has_the_first_four_rows_and_pod_1_the_next(mdas):
    racks = with_rules(replace(SMALL, mdas=mdas), FIRST)
    plans = pod_plans(rows_of(racks), racks)
    across = len(plans[0].rows.rows)
    assert across == 4
    # beside the first main corridor: two rows of the first line and two of the second
    first = {1, 2, across + 1, across + 2}
    for p in plans:
        assert wrong(p) == []
        assert stand(p, "MDA") <= first
        assert not first & (stand(p, "HDA") | stand(p, "EDA"))
        assert (p.pods[0].corridor, p.pods[0].lines[0]) == (0, 2)
        one = Counter(c.kind for c in p.cabinets() if c.pod == 1)
        assert one == Counter(dict.fromkeys(racks.su, racks.sus)) + Counter(dict(racks.network))
        assert sorted(n for m in p.mdas for n in m.lines) == [0, 1]


def test_d2_more_mdas_by_other_pods():
    racks = with_rules(SMALL, AreaRule("MDA", "1-2", pod=1), AreaRule("MDA", "1-2", pod=3))
    p = pod_plans(rows_of(racks), racks)[0]
    assert wrong(p) == []
    for m, number in zip(p.mdas, (1, 3), strict=True):
        pod = p.pods[number - 1]
        assert (m.corridor, m.lines) == (pod.corridor, (pod.lines[0] - 1,))


def test_d3_other_areas_keep_to_their_rows():
    """Spines in the first two rows of their pod, which the SUs leave to them, cores in the next
    two."""
    racks = with_rules(FOUR, AreaRule("HDA", "1-2", pod="*", alone=True),
                       AreaRule("IDA", "3-4", pod="*"), CORE="IDA")  # fmt: skip
    p = pod_plans(rows_of(racks), racks)[0]
    assert wrong(p) == []
    for pod in p.pods:
        at = {}
        for c in p.cabinets():
            if c.pod == pod.number:
                n = 2 * (c.line - pod.lines[0]) + c.row % 2 + 1
                at.setdefault(p.racks.area(c.kind), set()).add(n)
        assert at["HDA"] <= {1, 2} and at["IDA"] <= {3, 4} and not at["EDA"] & {1, 2}


def test_d4_the_same_rows_by_the_halls_numbers_and_by_a_pods():
    by_pod = with_rules(SMALL, FIRST)
    rows = rows_of(SMALL)
    a = len(rows.rows)
    by_hall = with_rules(SMALL, AreaRule("MDA", f"1-2, {a + 1}-{a + 2}"))
    one, two = (pod_plans(rows, r) for r in (by_pod, by_hall))
    assert [(p.pods, p.mdas, p.cross_mm) for p in one] == [
        (p.pods, p.mdas, p.cross_mm) for p in two
    ]
    assert one[0].cabinets() == two[0].cabinets()


def test_d5_exactly_enough_positions_then_one_too_few():
    rows = rows_of(SMALL)
    rule = AreaRule("MDA", "1-2", pod=1)
    spots = _spots(rows)
    enough = len(spots[0, 0]) + len(spots[0, 1])
    exact = with_rules(replace(SMALL, mda=enough, mdas=1), rule)
    assert len(stand(pod_plans(rows, exact)[0], "MDA")) == 2
    # a column takes one position of the first row
    x0, y0, x1, y1 = spots[0, 0][-1][3]
    column = (x0 + 200, y0 + 200, x1 - 200, y1 - 200)
    less = replace(rows, room=replace(rows.room, columns=(column,)))
    assert less.cabinets == rows.cabinets - 1
    with pytest.raises(RuleError, match=f"needs {enough} positions, and those rows have "
                                        f"{enough - 1}"):  # fmt: skip
        pod_plans(less, exact)


def test_d5_rows_that_cannot_be_shared_out():
    racks = with_rules(replace(SMALL, mda=30, mdas=2), FIRST)
    rows = rows_of(racks)
    per_line = sum(len(_spots(rows)[0, side]) for side in (0, 1))
    assert per_line < 40 <= 2 * per_line
    racks = replace(racks, mda=per_line * 2 // 3, mdas=3)
    with pytest.raises(RuleError, match="can't be shared out so"):
        pod_plans(rows, racks)


def test_d6_two_mdas_at_their_least_distance():
    racks = with_rules(SMALL, FIRST)
    rows = rows_of(racks)
    p = pod_plans(rows, racks)[0]
    boxes = [[c.box for c in p.cabinets() if c.name.startswith(f"MDA-{x}")] for x in "AB"]
    apart = min(max(b[1] - a[3], a[1] - b[3]) for a in boxes[0] for b in boxes[1])
    assert apart == p.rows.lines[1].y_mm - p.rows.lines[0].y_mm - 1070  # the aisle between them
    keeps = with_rules(SMALL, replace(FIRST, apart_mm=apart))
    assert pod_plans(rows, keeps)[0].mdas == p.mdas
    with pytest.raises(RuleError, match=f"stand {apart:,} mm apart at most, and the rule needs "
                                        f"{apart + 1:,} mm"):  # fmt: skip
        pod_plans(rows, with_rules(SMALL, replace(FIRST, apart_mm=apart + 1)))


def test_d7_rules_that_cannot_both_be():
    both = "MDA in rows 1-4 of the hall and HDA in rows 3-6 of the hall can't both be: .* row, 3"
    with pytest.raises(RuleError, match=both):
        AreaRules((AreaRule("MDA", "1-4"), AreaRule("HDA", "3-6", alone=True)))
    with pytest.raises(RuleError, match="need the same row, 2"):
        AreaRules((AreaRule("MDA", "1-4"), AreaRule("HDA", "2-3")))
    AreaRules((AreaRule("MDA", "1-4"), AreaRule("HDA", "3-6")))  # rows 5 and 6 are left
    rows = rows_of(SMALL)
    racks = with_rules(SMALL, FIRST, AreaRule("HDA", "1-2", alone=True))
    with pytest.raises(RuleError, match="MDA in rows 1-4 of pod 1 and HDA in rows 1-2 of the hall"):
        pod_plans(rows, racks)


def test_d7_rows_and_pods_the_hall_does_not_have():
    rows = rows_of(SMALL)
    last = len(rows.lines) * len(rows.rows)
    cases = [
        (AreaRule("MDA", str(last + 1)), f"there is no row {last + 1}; the last is {last}"),
        (AreaRule("EDA", f"1-{last + 2}"), f"there is no row {last + 2}; the last is {last}"),
        (AreaRule("MDA", "1-2", pod=90), "MDA in rows 1-2 of pod 90: the hall has [0-9]+ pods"),
        (AreaRule("MDA", "1-90", pod=1), "of pod 1: there is no row [0-9]+; the last is"),
        (AreaRule("MDA", "1-3", pod=1), "row 3 needs row 4"),
    ]
    for rule, said in cases:
        with pytest.raises(RuleError, match=said):
            pod_plans(rows, with_rules(SMALL, rule))


def test_d7_no_room_left_for_the_pod_itself():
    rows = rows_of(SMALL)
    racks = with_rules(replace(SMALL, mdas=1), AreaRule("MDA", f"1-{2 * len(rows.lines)}", pod=1))
    with pytest.raises(RuleError, match="have no room for pod 1"):
        pod_plans(rows, racks)


def test_d8_a_kind_with_no_area_has_the_usual_one():
    racks = with_rules(FOUR, CORE="IDA")
    areas = {k: racks.area(k) for k in ("NET", "R1", "SPINE", "CORE", "MDA")}
    assert areas == {"NET": "EDA", "R1": "EDA", "SPINE": "HDA", "CORE": "IDA", "MDA": "MDA"}
    with pytest.raises(RuleError, match="SPINE: 'XDA' is no distribution area"):
        with_rules(FOUR, SPINE="XDA")
    with pytest.raises(RuleError, match="LEAF: a pod has no such rack: it has NET, R1"):
        with_rules(FOUR, LEAF="HDA")
    with pytest.raises(RuleError, match="ZDA in rows 1-2 of the hall: no rack belongs"):
        with_rules(FOUR, AreaRule("ZDA", "1-2"))


@pytest.mark.parametrize(
    ("bad", "said"),
    [
        ({"area": "MDF"}, "'MDF' is no distribution area"),
        ({"rows": "4-1"}, "rows '4-1' can't be read"),
        ({"rows": "0"}, "can't be read"),
        ({"rows": "one"}, "can't be read"),
        ({"pod": "*"}, "pod is the number"),
        ({"pod": 0}, "pod is the number"),
        ({"area": "HDA", "pod": 2}, 'pod is "\\*"'),
        ({"area": "HDA", "apart_mm": 5}, "between two MDAs"),
        ({"apart_mm": -1}, "between two MDAs"),
    ],
)
def test_a_rule_that_cannot_be_read_is_refused(bad, said):
    with pytest.raises(RuleError, match=said):
        AreaRule(**({"area": "MDA", "rows": "1-4"} | bad))


# --- the search ----------------------------------------------------------------------------


def test_d9_a_rule_that_overfills_a_tray_is_named(monkeypatch):
    from ictdesign.planning.floor import search as searching

    monkeypatch.setattr(searching, "starts", lambda s, first=searching.starts: first(s)[:1])
    h = loads(example_texts()[0].replace("quantity = 12\n", "quantity = 90\n") + FILE)
    rules = example().ruleset()
    found = search(**h.request(rules))
    [limit] = [x for x in rules.limits if x.measure == "tray_fill_pct"]
    assert found.broken[limit.id]
    assert found.crowded.startswith("With the MDA in rows 1-4 of pod 1, Corridor ")
    assert found.crowded.endswith(f"the limit is {limit.at_most:g} %.")
    for d in found.designs:
        assert d.limits[limit.id] <= limit.at_most
        assert (d.plan.pods[0].corridor, d.plan.pods[0].lines[0]) == (0, 2)  # pod 1 stays
    if found.designs:
        assert found.crowded in results(h, rules, found)["notes"][1]


def holds(racks, long, rows, may):
    """Whether a pod fits some rows, by trying every place for its SUs and seating every rack."""
    size, kinds = len(racks.su), [k for k, n in racks.network for _ in range(n)]
    most = [long[r] // size if all(may(k, r) for k in racks.su) else 0 for r in rows]
    for sus in itertools.product(*(range(n + 1) for n in most)):
        if sum(sus) != racks.sus:
            continue
        seats = [r for r, n in zip(rows, sus, strict=True) for _ in range(long[r] - size * n)]
        of = {}  # the rack on each seat

        def place(i, seen, of=of, seats=seats):
            for j, r in enumerate(seats):
                if j not in seen and may(kinds[i], r):
                    seen.add(j)
                    if j not in of or place(of[j], seen):
                        of[j] = i
                        return True
            return False

        if all(place(i, set()) for i in range(len(kinds))):
            return True
    return False


def every_deal(rows, racks, rules):
    """The most pods on some rows with the MDAs in rows of their own that ``rules`` gives: every
    way to share out those rows and to cut the others into pods."""
    spots, across = _spots(rows), len(rows.rows)
    long = {k: len(v) for k, v in spots.items()}
    [mda] = [r for r in rules if r.area == "MDA"]
    lines, halls = range(len(rows.lines)), across // 2
    mine = {((n - 1) % across // 2, (n - 1) // across) for n in mda.numbers}
    if any(n >= len(lines) for _, n in mine):
        return None
    # each MDA on lines in a row beside one corridor
    can = [
        (m, range(a, b))
        for m in range(halls)
        for a, b in itertools.combinations(range(len(lines) + 1), 2)
        if all((m, n) in mine for n in range(a, b))
        and sum(long[n, 2 * m + s] for n in range(a, b) for s in (0, 1)) >= racks.mda
    ]
    if not any(all(m != q or not set(x) & set(y) for (m, x), (q, y) in itertools.combinations(c, 2))
               for c in itertools.combinations(can, racks.mdas)):  # fmt: skip
        return None

    def may(kind, r, first):
        number, own = r[0] * across + r[1] + 1, racks.area(kind)
        in_pod = 2 * (r[0] - first) + r[1] % 2 + 1
        there = [(x, (number if x.pod is None else in_pod) in x.numbers) for x in rules]
        mine = [ok for x, ok in there if x.area == own]
        return (not mine or any(mine)) and not any(
            ok for x, ok in there if x.area != own and x.is_alone)  # fmt: skip

    total = 0
    for m in range(halls):
        best = [0] * (len(lines) + 1)
        for end in range(1, len(lines) + 1):
            best[end] = best[end - 1]
            for a in range(end):
                if any((m, n) in mine for n in range(a, end)):
                    continue
                here = [(n, 2 * m + s) for n in range(a, end) for s in (0, 1)]
                if holds(racks, long, here, lambda k, r, a=a: may(k, r, a)):
                    best[end] = max(best[end], best[a] + 1)
        total += best[-1]
    return total


def dealt(rows, racks):
    """The most pods the library deals under a rule for the MDA, whatever trays fit."""
    by = _ByRule(
        rows, racks, racks.dealer(len(rows.rows)), _spots(rows), _centers(rows), len(rows.lines)
    )
    return max(sum(map(len, pods.values())) for _, pods in by.choices((1, 2)))


def test_d10_as_many_pods_as_every_way_to_deal_them():
    r, tried, fewer, wide = random.Random(10), 0, 0, 0
    while tried < 60 or wide < 15:
        room = tiny_room(r)
        plain = PodRacks(("A", "B")[: r.randint(1, 2)], r.randint(1, 3),
                         (("N", r.randint(1, 2)), ("C", r.randint(1, 2))),
                         mda=r.randint(1, 4), mdas=r.randint(1, 2))  # fmt: skip
        main = AreaRule("MDA", r.choice(("1-2", "3-4", "1-4")))
        rules = [main]
        if r.random() < 0.7:
            rules.append(AreaRule("IDA", r.choice(("1", "2", "1-2", "3-4")), pod="*",
                                  alone=r.random() < 0.3))  # fmt: skip
        racks = with_rules(plain, *rules, C="IDA")
        found = _candidates(room, TINY, racks, (1, 2))
        at_most = found[0][0] if found else 0
        every = [RowPlan(room, TINY, lines, rows) for lines in fit_lines(room, TINY)
                 for rows in every_pair_of_rows(room, TINY)]  # fmt: skip
        two = [rows for rows in every if len(rows.rows) == 4]  # two main corridors
        for rows in r.sample(every, min(len(every), 6)) + r.sample(two, min(len(two), 6)):
            most = every_deal(rows, racks, rules)
            if most is None:
                with pytest.raises(RuleError):
                    dealt(rows, racks)
                continue
            assert dealt(rows, racks) == most <= at_most, (room, racks, rows)
            shared = dealt(rows, with_rules(plain, replace(main, alone=False)))
            assert most <= shared <= at_most
            fewer += most < shared
            tried += most > 0
            wide += most > 0 and len(rows.rows) == 4
    assert fewer


def test_d10_a_rule_never_adds_a_pod_to_a_hall():
    """Where each MDA keeps a main corridor of its own, as every MDA does without rules."""
    room = small_room([(x, 12_800, x + 400, 13_200) for x in (12_300, 24_800, 37_300)])
    free = fit_pods(room, SIZES, SMALL)
    rows = free.best.rows
    most = len(pod_plans(rows, SMALL)[0].pods)
    for numbers in ("1-4", "5-8", "9-12"):
        plans = pod_plans(rows, with_rules(SMALL, AreaRule("MDA", numbers)))
        assert all([m.corridor for m in p.mdas] == [0, 1] and wrong(p) == [] for p in plans)
        assert len(plans[0].pods) <= most
    # A rule can also put both beside one corridor, which leaves the other whole for pods.
    both = fit_pods(room, SIZES, with_rules(SMALL, FIRST))
    assert [m.corridor for m in both.best.mdas] == [0, 0]
    assert len(free.best.pods) == 10 and len(both.best.pods) == both.at_most == 11


# --- mirrored, drawn and saved ---------------------------------------------------------------


def test_d11_the_rule_holds_in_a_mirrored_hall():
    one = small_room([(12_300, 12_800, 12_700, 13_200)])
    racks = with_rules(SMALL, FIRST)
    for axis, k, size in (("x", 0, 50_000), ("y", 1, 26_000)):
        both = row_plans_for_both(one, mirror_room(one, axis), SIZES, axis, pairs=True,
                                  worth=racks.worth)[0]  # fmt: skip
        first, second = (pod_plans(r, racks)[0] for r in both)
        assert stand(first, "MDA") == stand(second, "MDA")
        for a, b in zip(first.cabinets(), second.cabinets(), strict=True):
            assert (a.name, a.box[k]) == (b.name, size - b.box[k + 2])


def test_d12_the_plan_and_the_record_show_each_area(ruled):
    h, rules, found = ruled
    best = found.best
    assert best.plan.pods[0].lines[0] == 2
    [made] = finish(h, [best], rules)
    colors = {r.role.name: r.role.color for r in made.layout.racks}
    assert set(colors) == {"MDA", "HDA", "EDA"} and len(set(colors.values())) == 3
    again = serialize.from_dict(serialize.to_dict(made.layout))
    kinds = {c.name: best.plan.racks.area(c.kind) for c in best.plan.cabinets()}
    assert {r.rack.name: r.role.name for r in again.racks} == kinds
    shown = {i.text for i in plan(h, best, made).items if isinstance(i, Text)}
    assert {"MDA", "HDA", "EDA"} <= shown
    notes = " ".join(results(h, rules, found, [made])["notes"])
    assert "(asked for: MDA in rows 1-4 of pod 1)" in notes
    assert "the usual one: NET EDA, GPU1 EDA" in notes


def test_a_wall_beside_the_mda_puts_both_cross_trays_on_its_other_side():
    racks = with_rules(replace(SMALL, mdas=1), AreaRule("MDA", "1-2", pod=1))
    p = pod_plans(rows_of(racks), racks, PodTrays())[0]
    assert len(p.cross_mm) == 2
    near = _nearest(_spots(p.rows), 0, (0,), _centers(p.rows)[0])
    assert len(near) >= racks.mda
