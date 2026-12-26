"""The search for a hall's best layouts (E10, E11 and E13 to E15 of the test catalog of #994)."""

import dataclasses
import json

import pytest

from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.rows import Spacing
from ictdesign.planning.floor.rules import RuleError, loads
from ictdesign.planning.floor.search import Found, search, starts
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect

from .test_planning_floor_pod_cables import CABLES, COPPER, CORD, TRUNK, PodCable
from .test_planning_floor_pods import CABINET, GB200, SMALL
from .test_planning_floor_rows import hall as building

OURS = 'basis = "engineering"\ntied_to = "a test"\nwhy = "A test"\nask = "owner"\n'
SIZES = {"aisle-min": 1829, "aisle-max": 2440, "corridor-min": 1830, "corridor-max": 3050,
         "row-min": 10, "row-max": 26}  # fmt: skip


def rule_file(fill=50, more="", **sizes):
    text = 'format = "ictdesign.layout-rules"\nschema = 1\nname = "Test hall"\n'
    for name, value in (SIZES | {k.replace("_", "-"): v for k, v in sizes.items()}).items():
        unit = "cabinets" if name.startswith("row") else "mm"
        text += f'[[setting]]\nid = "{name}"\nname = "{name}"\nvalue = {value}\nunit = "{unit}"\n'
        text += OURS
    text += '[[limit]]\nid = "fill"\nname = "Fullest tray"\nmeasure = "tray_fill_pct"\n'
    text += f"at_most = {fill}\n{OURS}{more}"
    text += '[[goal]]\nid = "pods"\nname = "Pods"\nmeasure = "areas"\nargs = {name = "Pod *"}\n'
    text += 'want = "most"\n[[goal]]\nid = "least"\nname = "Fullest tray"\n'
    return loads(text + 'measure = "tray_fill_pct"\nwant = "least"\n')


DOORS = (Keepout("Way in", rect(0, 800, 100, 1800), "door"),
         Keepout("Exit", rect(49_900, 23_400, 100, 1200), "door"))  # fmt: skip
COLUMNS = tuple(Keepout(f"A{n}", rect(x, 12_800, 400, 400), "column")
                for n, x in enumerate((12_300, 24_800, 37_300), 1))  # fmt: skip


def hall(length_mm=50_000, width_mm=26_000, keepouts=COLUMNS + DOORS):
    return Layout(Floor("Hall 1", rect(0, 0, length_mm, width_mm), list(keepouts),
                        ceiling_mm=5000))  # fmt: skip


def look(rules=None, room=None, racks=SMALL, **kw):
    kw.setdefault("rows_along", "x")
    return search(room or hall(), rules or rule_file(), racks, CABLES, CABINET, **kw)


@pytest.fixture(scope="module")
def found():
    return look()


def said(f: Found) -> str:
    """All of a result, to compare it to the letter."""
    each = [(d.plan, d.limits, d.goals, d.start, d.left_out, d.layout.racks) for d in f.designs]
    return repr([each, f.at_most, f.finished, f.broken, f.digest])


def test_e10_four_processors_find_what_one_does(found):
    assert said(look(workers=4)) == said(found)
    assert said(look()) == said(found)


def test_e11_every_layout_keeps_every_rule(found):
    assert 2 <= len(found.designs) <= 5
    kinds = [(d.plan.rows.rows, d.plan.pods, d.plan.mdas) for d in found.designs]
    assert len({repr(k) for k in kinds}) == len(kinds)  # no two alike
    assert found.finished
    assert found.done == found.total == len(starts(Spacing.of(rule_file())))
    for d in found.designs:
        assert [p.message for p in d.layout.check()
                if p.kind in ("floor", "keepout", "overlap", "pathway")] == []  # fmt: skip
        again = rule_file().judge(d.cabling)
        assert again.ok
        assert (again.goals, again.limits) == (d.goals, d.limits)
        assert d.goals["pods"] == len(d.plan.pods) <= found.at_most
        assert max(f.fill_pct for f in d.cabling.study("*SPINE*").fills()) <= 50
    order = [(-d.goals["pods"], d.goals["least"]) for d in found.designs]
    assert order == sorted(order)
    assert found.best is found.designs[0]


def test_the_best_is_the_best_of_every_plan_measured_in_full(found):
    """Plans are measured only as far as their place in the line asks; here each is in full."""
    from ictdesign.planning.floor.pod_cables import cabling
    from ictdesign.planning.floor.pod_fit import fit_pods
    from ictdesign.planning.floor.rows import Room
    from ictdesign.planning.floor.rules import rank

    rules, room = rule_file(), hall()
    plans = [
        p for _, s in starts(Spacing.of(rules)) for p in fit_pods(Room.of(room), s, SMALL).plans
    ]
    most = max(len(p.pods) for p in plans)
    every = [cabling(p, p.place(room, CABINET), CABLES) for p in plans if len(p.pods) == most]
    assert rank(rules, every)[0].goals == found.best.goals


@pytest.fixture
def one_start(monkeypatch):
    """Only the rules' own sizes, for a search whose every plan breaks a limit."""
    from ictdesign.planning.floor import search as module

    monkeypatch.setattr(module, "starts", lambda s: starts(s)[:1])


def test_pods_are_left_out_where_the_trays_are_too_full(found, one_start):
    tight = look(rule_file(fill=12), keep=1)
    best = tight.best
    assert tight.broken["fill"] > 0
    assert best.limits["fill"] <= 12 < found.best.goals["least"]
    assert best.left_out > 0
    assert [p.number for p in best.plan.pods] == [*range(1, len(best.plan.pods) + 1)]
    # the fill it was cut down to is the fill when the cables are laid afresh
    assert rule_file(fill=12).judge(best.cabling).ok


def test_pods_with_too_long_a_cable_are_left_out(found, one_start):
    more = ('[[limit]]\nid = "trunk"\nname = "Longest trunk"\nmeasure = "cable_length_m"\n'
            f'args = {{assembly = "Trunk"}}\nat_most = AT\n{OURS}')  # fmt: skip
    cables = found.best.cabling
    long = max(cables.routes[x.route].length_mm for x in cables.loads if x.assembly == "Trunk")
    most = round(long * 0.85 / 1000, 1)
    short = look(rule_file(more=more.replace("AT", str(most))), keep=1)
    assert short.best.left_out > 0
    assert 0 < short.best.limits["trunk"] <= most


def test_e14_a_room_that_holds_nothing_says_why(one_start):
    with pytest.raises(RuleError, match="can't hold a pod"):
        look(room=hall(12_000, 9000, DOORS[:1]))
    with pytest.raises(RuleError, match="Hall 1 has no door"):
        look(room=hall(keepouts=COLUMNS))
    none = look(rule_file(fill=0.01), keep=1)
    assert none.finished
    assert none.designs == ()
    with pytest.raises(RuleError, match=r"meets every limit. Plans that broke each: fill \d+"):
        _ = none.best


def test_e13_the_test_building_holds_24_pods_with_their_cables(one_start):
    """The 122 m building: 24 pods of 12 GB200 SUs and their cables, under the 50 % limit."""
    room = building()
    keepouts = [Keepout(f"C{n}", rect(a, b, c - a, d - b), "column")
                for n, (a, b, c, d) in enumerate(room.columns)]  # fmt: skip
    keepouts.append(Keepout("Way in", rect(0, 100, 100, 1000), "door"))
    layout = Layout(Floor("Hall", rect(0, 0, room.length_mm, room.width_mm), keepouts,
                          ceiling_mm=5000))  # fmt: skip
    turn = {"in_turn": True, "tray_tier": 2}
    cables = [PodCable(CORD, "R*", "LEAF", 72, "su"), PodCable(CORD, "LEAF", "SPINE", 576, "su"),
              PodCable(CORD, "SPINE", "CORE", 72), PodCable(CORD, "R*", "ETH", 72, **turn),
              PodCable(COPPER, "R*", "LEAF", 18, "su", tray_tier=2),
              PodCable(TRUNK, "ETH", "MDA-A-*", 12, "hall", **turn),
              PodCable(TRUNK, "ETH", "MDA-B-*", 12, "hall", **turn)]  # fmt: skip
    best = search(layout, rule_file(), GB200, cables, CABINET, rows_along="x", keep=1).best
    assert (best.goals["pods"], best.left_out) == (24, 0)
    assert best.limits["fill"] <= 50


@pytest.mark.parametrize("workers", [1, 2])
def test_e15_a_search_stopped_early_gives_the_best_so_far(tmp_path, found, workers):
    ends = []
    some = look(folder=tmp_path, progress=ends.append, stop=lambda: len(ends) == 3, workers=workers)
    assert (some.finished, some.done, some.total) == (False, 3, found.total)
    assert [e.done for e in ends] == [1, 2, 3]
    assert some.best.goals == ends[-1].best
    # and goes on from there
    rest = []
    assert said(look(folder=tmp_path, progress=rest.append)) == said(found)
    assert [e.done for e in rest] == [*range(4, found.total + 1)]


def test_a_search_stopped_inside_its_first_start(found):
    asked = iter(range(10**9))
    some = look(stop=lambda: next(asked) > 60)
    assert not some.finished
    assert some.done == 0
    none = look(stop=lambda: True)
    assert (none.designs, none.done) == ((), 0)
    with pytest.raises(RuleError, match="stopped too soon"):
        _ = none.best


def test_results_are_kept_by_what_was_asked(tmp_path, found):
    look(folder=tmp_path)
    (file,) = tmp_path.glob("*.json")
    assert file.stem == found.digest
    text = file.read_bytes()
    calls = []
    assert said(look(folder=tmp_path, progress=calls.append)) == said(found)
    assert calls == []  # only read
    assert file.read_bytes() == text
    for other in ({'rules': rule_file(fill=49)}, {'keep': 4}, {'slack_mm': 1},
                  {'racks': dataclasses.replace(SMALL, mda=9)},
                  {'room': hall(50_001)}):  # fmt: skip
        assert look(**other, stop=lambda: True).digest != found.digest
    data = json.loads(text)
    assert data["format"] == "ictdesign.layout-search"
    file.write_text("{")
    with pytest.raises(RuleError, match="is damaged"):
        look(folder=tmp_path)


def test_a_room_can_be_searched_both_ways():
    room = hall(26_000, 50_000, [Keepout("Way in", rect(800, 0, 1800, 100), "door")])
    both = look(room=room, rows_along="xy", keep=1)
    assert both.total == 2 * len(starts(Spacing.of(rule_file())))
    assert both.best.start.startswith("rows along y")
    assert both.best.plan.rows.room.turned


def test_the_starts_only_tighten_the_rules():
    sizes = Spacing.of(rule_file())
    first, *more = starts(sizes)
    assert first == ("the rules' own sizes", sizes)
    assert more
    for _, s in more:
        assert s.aisle_mm[0] >= sizes.aisle_mm[0]
        assert s.aisle_mm[1] <= sizes.aisle_mm[1]
        assert s.beside_column_mm >= sizes.beside_column_mm
        assert s.tray_gap_mm >= sizes.tray_gap_mm
    assert len({s for _, s in starts(dataclasses.replace(sizes, aisle_mm=(1829, 1829)))}) == 7


def test_a_request_that_makes_no_sense_is_refused():
    no_goal = dataclasses.replace(rule_file(), goals=())
    with pytest.raises(RuleError, match="needs a goal"):
        look(no_goal)
    for bad in ({"rows_along": "z"}, {"rows_along": ""}, {"keep": 0}, {"workers": 0}):
        with pytest.raises(RuleError, match="Rows run along"):
            look(**bad)
    ghost = [PodCable(CORD, "GHOST", "NET", 1)]
    none = search(hall(), rule_file(), PodRacks(("NET", "R1"), 2, mdas=0), ghost, CABINET)
    with pytest.raises(RuleError, match="no GHOST"):
        _ = none.best


def test_a_target_leaves_out_only_what_falls_short_of_it(found):
    pods = found.best.goals["pods"]
    some = look(target_value=pods)
    assert [d.goals for d in some.designs] == [
        d.goals for d in found.designs if d.goals["pods"] >= pods
    ]
    assert some.best.plan == found.best.plan
    none = look(target_value=pods + 1)
    assert (none.designs, none.finished, none.at_most) == ((), True, found.at_most)
    assert said(look(target_value=pods, workers=2)) == said(some)
