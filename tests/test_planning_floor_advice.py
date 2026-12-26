"""Advice on which rule to change to reach a goal, and who must agree (#994)."""

import pytest

from ictdesign.planning.floor.advice import advise
from ictdesign.planning.floor.pod_cables import PodCable
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.rules import RuleError, loads
from ictdesign.planning.floor.search import search
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect

from .test_planning_floor_pod_cables import CORD
from .test_planning_floor_pods import CABINET

SIZES = {"aisle-min": 1829, "aisle-max": 2440, "corridor-min": 1830, "corridor-max": 3050,
         "row-min": 10, "row-max": 26}  # fmt: skip
RACKS = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
CABLES = [PodCable(CORD, "NET", "SPINE", 27)]
PODS = '{id="pods",name="Pods",measure="areas",args={name="Pod *"},want="most"}'
FULLEST = '{id="full",name="Fullest tray",measure="tray_fill_pct",want="least"}'


def rules(tries=None, asks=None, limit="", goals=f"{PODS},{FULLEST}", more="", **sizes):
    """A rule file; ``tries`` and ``asks`` are by the id of a setting."""
    tries, asks = tries or {}, asks or {}
    ours = 'basis="engineering",tied_to="a test",why="A test"'
    every = [
        f'{{id="{k}",name="{k}",value={v},unit="{"cabinets" if k.startswith("row") else "mm"}",'
        + (f"try={tries[k]}," if k in tries else "")
        + f'ask="{asks.get(k, "owner")}",{ours}}}'
        for k, v in (SIZES | {k.replace("_", "-"): v for k, v in sizes.items()}).items()
    ]
    return loads(f'format="ictdesign.layout-rules"\nschema=1\nname="Hall"\n'
                 f'setting=[{",".join(every)}{more.replace("OURS", ours)}]\n'
                 f'limit=[{limit.replace("OURS", ours)}]\ngoal=[{goals}]\n')  # fmt: skip


def hall(width_mm=17_600, length_mm=30_000):
    door = Keepout("Way in", rect(0, 900, 100, 1000), "door")
    return Layout(Floor("Hall", rect(0, 0, length_mm, width_mm), [door], ceiling_mm=4000))


def ask(file, reach=5, room=None, **kw):
    kw.setdefault("rows_along", "x")
    return advise(room or hall(), file, RACKS, CABLES, CABINET, target_value=reach, **kw)


def look(file, room=None):
    return search(room or hall(), file, RACKS, CABLES, CABINET, rows_along="x")


def changes(option):
    return {c.rule.id: c.value for c in option.changes}


WAYS = rules({"aisle-min": [1676, 1524], "corridor-max": [3660]}, {"aisle-min": "fire marshal"})


def test_it_names_the_change_that_reaches_the_goal_and_who_must_agree():
    got = ask(WAYS)
    assert (got.value, got.met, got.finished) == (4, False, True)
    first = got.options[0]
    assert (changes(first), first.result, first.value) == ({"aisle-min": 1524}, "reaches", 5)
    assert first.ask == ("fire marshal",)
    assert got.reaching == (first,)
    assert str(got).splitlines()[:2] == [
        "Pods: 4 under the rules as they are; 5 asked for.",
        "- aisle-min from 1829 to 1524 mm: reaches 5. Ask: fire marshal.",
    ]


def test_the_layout_behind_the_advice_keeps_the_changed_rules():
    (option,) = ask(WAYS).reaching
    best = option.best
    assert WAYS.changed("aisle-min", 1524).judge(best.cabling).ok
    assert len(best.plan.pods) == 5
    assert [p.message for p in best.layout.check()
            if p.kind in ("floor", "keepout", "overlap", "pathway")] == []  # fmt: skip


def test_a_change_it_rules_out_does_not_reach_the_goal_in_a_full_search():
    out = [o for o in ask(WAYS).options if o.result == "can't"]
    assert [changes(o) for o in out] == [{"aisle-min": 1676}, {"corridor-max": 3660}]
    for o in out:
        ((rule, value),) = changes(o).items()
        found = look(WAYS.changed(rule, value))
        assert found.best.goals["pods"] <= o.at_most < 5


def test_a_looser_rule_never_does_worse():
    """What the tighter rules found counts for the looser ones too (E8)."""
    got = ask(WAYS)
    assert all(o.value >= got.value for o in got.options)


def test_nothing_is_changed_that_the_rules_do_not_offer():
    got = ask(rules())
    assert (got.options, got.at_most) == ((), 4)
    fixed = rules(asks={"aisle-min": "nobody"})
    assert ask(fixed).options == ()
    with pytest.raises(RuleError, match="nothing to try"):
        rules({"aisle-min": [1524]}, {"aisle-min": "nobody"})


def test_a_goal_out_of_reach_is_said_at_once():
    seen = []
    got = ask(WAYS, reach=9, progress=lambda p: seen.append(p.changes))
    assert set(seen) == {()}  # only the rules as they are were searched
    assert got.at_most < 9
    assert "No combination of the changes the rules allow can hold more than 5." in str(got)


def test_a_goal_met_already_needs_no_change():
    got = ask(WAYS, reach=4)
    assert (got.met, got.options) == (True, ())
    assert str(got) == "Pods: 4 under the rules as they are, which reaches 4."


def test_a_tighter_value_and_a_setting_no_search_uses_are_said_to_be_left():
    odd = ',{id="mda-rows",name="MDA lines",value=1,unit="lines",try=[2],ask="owner",OURS}'
    got = ask(rules({"aisle-min": [2000]}, more=odd))
    assert got.options == ()
    assert set(got.left) == {"aisle-min", "mda-rows"}
    assert "- mda-rows: not tested: the search for layouts doesn't use this setting." in str(got)


FILL = '{id="fill",name="Fill",measure="tray_fill_pct",at_most=AT,try=[TRY],ask="owner",OURS}'


def test_a_limit_can_be_the_rule_in_the_way():
    most = look(rules()).best.limits | look(rules()).best.goals
    tight = rules(limit=FILL.replace("AT", f"{most['full'] - 0.5}").replace("TRY", "49, 50"))
    got = ask(tight, reach=4)
    assert got.value is None or got.value < 4
    (option,) = got.reaching  # the smaller change does it, so the larger isn't offered
    assert changes(option) == {"fill": 49}
    assert option.best.limits["fill"] <= 49
    assert [changes(o) for o in got.options] == [{"fill": 49}]


def test_it_says_which_limit_ruled_plans_out():
    full = look(rules()).best.goals["full"]
    tight = rules(
        {"aisle-min": [1524]}, limit=FILL.replace("AT", f"{full - 0.5}").replace("TRY", "")
    )
    (option,) = ask(tight).options
    assert option.result == "not found"
    assert option.broken["Fill"] > 0
    assert f"Fill ruled out {option.broken['Fill']} plans." in str(ask(tight))


def test_two_rules_are_changed_together_only_when_asked_and_when_no_one_change_does_it():
    room = hall(length_mm=26_000)
    file = rules({"aisle-min": [1524], "corridor-min": [1524]}, {"corridor-min": "fire marshal"},
                 corridor_min=2700)  # fmt: skip
    one = ask(file, room=room)
    assert one.reaching == ()
    assert one.at_most >= 5
    two = ask(file, room=room, together=2)
    (option,) = two.reaching
    assert changes(option) == {"aisle-min": 1524, "corridor-min": 1524}
    assert option.ask == ("owner", "fire marshal")
    assert changes(two.options[0]) == changes(option)
    assert len(ask(WAYS, together=2).options) == 3  # one change was enough


def test_the_goal_may_be_the_least_of_something():
    file = rules({"corridor-max": [3660]}, goals=FULLEST)
    now = ask(file, reach=100)
    assert now.met
    assert now.at_most is None
    got = ask(file, reach=0.001)
    assert [o.result for o in got.options] == ["not found"]
    assert got.options[0].value <= got.value


def test_it_can_be_stopped_and_goes_on_from_what_it_kept(tmp_path):
    seen = []
    some = ask(WAYS, folder=tmp_path, progress=seen.append, stop=lambda: len(seen) == 2)
    assert (some.finished, some.options) == (False, ())
    whole = ask(WAYS, folder=tmp_path)
    again = []
    assert str(ask(WAYS, folder=tmp_path, progress=again.append)) == str(whole) == str(ask(WAYS))
    assert again == []  # only read


def test_stopped_among_the_changes_it_says_which_were_not_tested():
    late = []
    some = ask(WAYS, progress=lambda p: late.append(p.changes), stop=lambda: any(late[-1:]))
    assert not some.finished
    results = {tuple(changes(o)): o.result for o in some.options}
    assert results[("corridor-max",)] == "not tested"
    assert "stopped first" in str(some)


def test_more_processors_give_the_same_advice():
    assert str(ask(WAYS, workers=2)) == str(ask(WAYS))


def test_what_cannot_be_asked():
    with pytest.raises(RuleError, match="at least one rule"):
        ask(WAYS, together=0)
    with pytest.raises(RuleError, match="needs a goal"):
        ask(rules(goals=""))


def test_a_limit_lists_values_to_try_as_numbers():
    for bad in ("[1]", '"a"'):
        with pytest.raises(RuleError, match="try is a list of values"):
            rules(limit=FILL.replace("AT", "50").replace("TRY", bad))


def test_a_change_can_make_room_for_the_first_pod():
    room = hall(length_mm=16_600)
    file = rules({"corridor-min": [1524]}, corridor_min=2700)
    with pytest.raises(RuleError, match="can't hold a pod"):
        look(file, room)
    got = ask(file, reach=1, room=room)
    assert got.value is None
    assert str(got).startswith("Pods: no layout under the rules as they are; 1 asked for.")
    assert [changes(o) for o in got.reaching] == [{"corridor-min": 1524}]
    with pytest.raises(RuleError, match="can't hold a pod"):  # with no change to help, why
        ask(rules(corridor_min=2700), reach=1, room=room)
