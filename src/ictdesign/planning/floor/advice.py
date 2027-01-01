"""Advice for a goal a room misses: which rule to change, what it gains and who must agree (#994).

``advise`` takes the request of a ``planning.floor.search`` and the ``target_value`` the first
goal is to reach. It changes the rules one at a time to each value their ``try`` allows, and says of
each change whether it reaches the goal, and whose word it takes (the rule's ``ask``). A rule
without a ``try``, or that nobody may change, is never touched.

A search takes minutes and there may be many changes, so where the goal is to have the most pods
each change is first held to its limit: the pods no layout can pass under those sizes
(``planning.floor.pod_fit``). A change whose limit is under the goal can't reach it, and isn't
searched. The others are searched only for layouts that reach it. When all the changes made
together still can't, no combination of them can.

To ask about anything but the first goal, write it as a limit: "a fill of 40 % with 24 pods" is a
limit of 40 % on the fill, and 24 pods to reach. The how-to guide
[Ask what would reach a goal](https://www.ictdesign.dev/howto/reach-a-goal/) uses it.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.pod_cables import PodCable
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rules import loads
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> OURS = 'basis = "engineering", tied_to = "an example", why = "One", ask = "owner"'
>>> rules = loads('''
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Small hall"
... setting = [
...   {id = "aisle-min", name = "Narrowest aisle", value = 1829, unit = "mm", try = [1524], BY},
...   {id = "aisle-max", name = "Widest aisle", value = 2440, unit = "mm", BY},
...   {id = "corridor-min", name = "Narrowest corridor", value = 1830, unit = "mm", BY},
...   {id = "corridor-max", name = "Widest corridor", value = 3050, unit = "mm", try = [3660], BY},
...   {id = "row-min", name = "Shortest row", value = 10, unit = "cabinets", BY},
...   {id = "row-max", name = "Longest row", value = 26, unit = "cabinets", BY},
... ]
... goal = [{id = "pods", name = "Pods", measure = "areas", args = {name = "Pod *"}, want = "most"}]
... '''.replace("BY", OURS))
>>> hall = Layout(Floor("Hall", rect(0, 0, 30_000, 18_000),
...                     [Keepout("Way in", rect(0, 900, 100, 1000), "door")], ceiling_mm=4000))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> print(advise(hall, rules, racks, [PodCable(cord, "NET", "SPINE", 27)],
...              Rack(rack_type("generic-cabinet-42u-600x1070")), target_value=5, rows_along="x"))
Pods: 4 under the rules as they are; 5 asked for.
- Narrowest aisle from 1829 to 1524 mm: reaches 5. Ask: owner.
- Widest corridor from 3050 to 3660 mm: can't: no layout holds more than 4.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import combinations, product
from typing import Any

from ...precision import at_least, within
from ...spaces.floor import Layout
from ...spaces.racks import Rack
from .pod_cables import PodCable
from .pod_fit import fit_pods
from .pods import PodRacks, PodTrays
from .rows import Room
from .rules import FIXED, Goal, Limit, RuleError, RuleSet, Setting
from .search import Design, Found, Progress, search, sizes

__all__ = ["Advice", "Change", "Option", "Testing", "advise"]

# which way each size is looser: a layout that keeps the tighter one keeps the looser one too
_LOOSER = {"aisle-min": -1, "aisle-max": 1, "corridor-min": -1, "corridor-max": 1, "row-min": -1,
          "row-max": 1, "beside-column": -1, "wall": -1, "door-swing": -1, "column-gap": -1,
          "tray-gap": -1}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Change:
    """A ``rule`` (a setting or a limit, as it is now) and the ``value`` to give it."""

    rule: Setting | Limit
    value: int | float

    @property
    def before(self) -> int | float:
        """The rule's value now."""
        return _now(self.rule)

    def __str__(self) -> str:
        unit = f" {self.rule.unit}" if isinstance(self.rule, Setting) else ""
        return f"{self.rule.name} from {self.before:g} to {self.value:g}{unit}"


@dataclass(frozen=True, slots=True)
class Option:
    """One or more ``changes``, and what came of them. ``value`` is what the goal measures in the
    ``best`` layout known, None when there is none. Where a change doesn't reach the goal, that is
    a layout the rules allow already. ``at_most`` is the most pods any layout could hold after the
    changes, where the goal counts pods. ``broken`` counts the plans that would have reached the
    goal but for a limit, by the limit's name.

    ``result`` is ``"reaches"``; ``"can't"`` when ``at_most`` proves it; ``"not found"`` when the
    search found nothing that good, which proves nothing; or ``"not tested"``, when the advice was
    stopped first."""

    changes: tuple[Change, ...]
    result: str
    best: Design | None
    value: float | None
    at_most: int | None = None
    broken: Mapping[str, int] = field(default_factory=dict)

    @property
    def ask(self) -> tuple[str, ...]:
        """Who has to agree, each once."""
        return tuple(dict.fromkeys(c.rule.ask for c in self.changes))


@dataclass(frozen=True, slots=True)
class Testing:
    """How far the advice is: the option being searched (``done`` before it, of ``total`` in this
    round), its ``changes``, none for the rules as they are, and how far its ``search`` is."""

    changes: tuple[Change, ...]
    done: int
    total: int
    search: Progress


@dataclass(frozen=True)
class Advice:
    """What it takes for a ``goal`` to reach its ``target_value``. ``now`` is the search under the
    rules as they are, and ``options`` the changes tested, the best advice first: those that reach
    the goal, by the fewest and then the smallest changes, then those
    not proven out of reach, then the rest.

    ``at_most`` is the most pods any layout could hold with every change made at once, where the
    goal counts pods. ``left`` names the rules with a ``try`` that nothing here can test, and
    why. ``finished`` is False when the advice was stopped."""

    goal: Goal
    target_value: float
    now: Found
    options: tuple[Option, ...]
    at_most: int | None
    left: Mapping[str, str]
    finished: bool

    @property
    def met(self) -> bool:
        """Whether the rules as they are reach the goal already."""
        return bool(self.now.designs) and _reaches(self.goal, self.value, self.target_value)

    @property
    def value(self) -> float | None:
        """What the goal measures under the rules as they are, None when no layout meets them."""
        return self.now.designs[0].goals[self.goal.id] if self.now.designs else None

    @property
    def reaching(self) -> tuple[Option, ...]:
        """The options that reach the goal."""
        return tuple(o for o in self.options if o.result == "reaches")

    def __str__(self) -> str:
        name, now = self.goal.name, "no layout" if self.value is None else f"{self.value:g}"
        out = [f"{name}: {now} under the rules as they are; {self.target_value:g} asked for."]
        if self.met:
            out[0] = (
                f"{name}: {now} under the rules as they are, which reaches {self.target_value:g}."
            )
        elif self.at_most is not None and self.at_most < self.target_value:
            out.append(f"No combination of the changes the rules allow can hold more than "
                       f"{self.at_most}.")  # fmt: skip
        elif self.finished and not self.options:
            out.append("The rules allow no change that could help.")
        for o in self.options:
            what = " and ".join(map(str, o.changes))
            got = "no layout" if o.value is None else f"{o.value:g}"
            said = {
                "reaches": f"reaches {got}. Ask: {', '.join(o.ask)}.",
                "can't": f"can't: no layout holds more than {o.at_most}.",
                "not found": "no layout found reaches it"
                + (f", and none can pass {o.at_most}." if o.at_most is not None else ".")
                + "".join(f" {limit} ruled out {n} plans." for limit, n in o.broken.items()),
                "not tested": "not tested: stopped first.",
            }[o.result]
            out.append(f"- {what}: {said}")
        out += [f"- {rule}: {why}" for rule, why in self.left.items()]
        return "\n".join(out)


def advise(room: Layout, rules: RuleSet, racks: PodRacks, cables: Sequence[PodCable], rack: Rack,
           trays: PodTrays | None = None, *, target_value: float, together: int = 1,
           rows_along: str = "xy", mda_lines: Sequence[int] = (1, 2),
           progress: Callable[[Testing], object] | None = None,
           stop: Callable[[], bool] | None = None, **how: Any) -> Advice:  # fmt: skip
    """Find which change to the rules would reach a value of their first goal.

    Parameters
    ----------
    room, rules, racks, cables, rack, trays, rows_along, mda_lines
        As for ``search``. Rules to test have a ``try``.
    target_value
        What the first goal is to measure, or better.
    together
        The most rules to change at once. Two are tried together only when no one change reaches
        the goal, three only when no two do, and so on.
    progress
        Called with a ``Testing`` as each start of each search ends.
    stop
        Asked often; the advice ends soon after it returns True, with what is known so far.
    how
        Any other option of ``search``, such as ``workers`` and ``folder``. With a ``folder``,
        the same question is not searched twice.

    Returns
    -------
    Advice
        What the rules reach now, and each change tested.

    Raises
    ------
    RuleError
        The request can't be read, as for ``search``, or ``together`` is under 1.
    """
    if how.get("template"):
        raise RuleError("A template keeps its rows where they are, so no change to the rules finds "
                        "others: give advice on the hall without it.")  # fmt: skip
    if together < 1:
        raise RuleError("Change at least one rule: together is 1 or more.")
    halt = stop or (lambda: False)

    def look(under: RuleSet, changes: tuple[Change, ...], done: int, total: int) -> Found:
        """The search under some rules. With changes, it looks only for layouts that reach the
        goal, and ends once it has one."""
        there = False

        def report(p: Progress) -> None:
            nonlocal there
            there = bool(changes and p.best and _reaches(goal, p.best[goal.id], target_value))
            if progress:
                progress(Testing(changes, done, total, p))

        ask = partial(search, room, under, racks, cables, rack, trays, rows_along=rows_along,
                      mda_lines=mda_lines,
                      target_value=target_value if changes else None, **how)  # fmt: skip
        if changes and how.get("folder"):  # what was kept may reach it already
            kept = ask(stop=lambda: True)
            if kept.designs and _reaches(goal, kept.best.goals[goal.id], target_value):
                return kept
        return ask(progress=report, stop=lambda: there or halt())

    def most(under: RuleSet) -> tuple[int, str]:
        """The most pods any layout holds under some sizes, and why there are none."""
        out, why = 0, ""
        every = sizes(under, how.get("post_gap_mm", 0), how.get("bay_cabinets", (4,)), rack,
                      how.get("behind_mm", 0))  # fmt: skip
        for axis, spacing in product(dict.fromkeys(rows_along), every):
            try:
                fit = fit_pods(Room.of(room, axis), spacing, racks, trays or PodTrays(),
                               mda_lines=tuple(sorted(set(mda_lines))))  # fmt: skip
                out = max(out, fit.at_most)
            except RuleError as e:  # no pod fits this way round
                why = why or str(e)
        return out, why

    if not rules.goals:
        raise RuleError(f"{rules.name}: advice needs a goal to reach.")
    goal = rules.goals[0]
    of_pods = (goal.measure, goal.want, goal.args.get("name")) == ("areas", "most", "Pod *")
    each, left = _allowed(rules)
    ceiling, _ = most(_with(rules, [changes[-1] for changes in each]))
    if ceiling and not (fits := most(rules))[0]:
        now = Found((), 0, True, 0, 0, {}, fits[1], "")  # a change may still make room for a pod
    else:
        now = look(rules, (), 0, 1)  # which says why, when no change can
    advice = Advice(goal, target_value, now, (), ceiling if of_pods else None, left, now.finished)
    if advice.met or not now.finished or (of_pods and ceiling < target_value):
        return advice
    known: list[tuple[tuple[Change, ...], Sequence[Design]]] = [((), now.designs)]
    options: list[Option] = []
    for n in range(1, min(together, len(each)) + 1):
        todo = [c for rules_ in combinations(each, n) for c in product(*rules_)]
        for k, changes in enumerate(todo):
            if any(o.result == "reaches" and _within(o.changes, changes) for o in options):
                continue  # a smaller change does it already
            under = _with(rules, changes)
            found: tuple[Design, ...] = ()
            top, broken = None, {}
            if halt():
                result = "not tested"
            else:
                top = most(under)[0]
                result = "can't" if not top or (of_pods and top < target_value) else "not found"
            if result == "not found":
                f = look(under, changes, k, len(todo))
                found = f.designs
                broken = {x.name: f.broken[x.id] for x in rules.limits if x.id in f.broken}
                if not f.finished and halt():
                    result = "not tested"
            known.append((changes, found))
            # what a tighter change found keeps these rules too
            every = [d for c, ds in known if _within(c, changes) for d in ds]
            best = min(every, key=lambda d: _order(rules, d), default=None)
            value = best.goals[goal.id] if best else None
            if _reaches(goal, value, target_value):
                result = "reaches"
            options.append(
                Option(changes, result, best, value, top if of_pods or not top else None, broken)
            )
        if halt() or any(o.result == "reaches" for o in options):
            break
    options.sort(key=lambda o: _rank(goal, o))
    tested = all(o.result != "not tested" for o in options)
    return replace(advice, options=tuple(options), finished=tested and not halt())


def _now(rule: Setting | Limit) -> int | float:
    if isinstance(rule, Setting):
        assert not isinstance(rule.value, tuple)
        return rule.value
    kept = rule.at_least if rule.at_most is None else rule.at_most
    assert kept is not None
    return kept


def _way(rule: Setting | Limit) -> int:
    """1 where more is looser, -1 where less is."""
    if isinstance(rule, Setting):
        return _LOOSER[rule.id]
    return 1 if rule.at_least is None else -1


def _allowed(rules: RuleSet) -> tuple[list[list[Change]], dict[str, str]]:
    """The changes to each rule that may be tried, the smallest first, and the rules with a
    ``try`` that can't be tested. A tighter value is left out: it can't reach more."""
    out, left = [], {}
    every: list[Setting | Limit] = [*rules.settings, *rules.limits]
    for r in every:
        if not r.tries or r.ask == FIXED:
            continue
        if isinstance(r, Setting) and r.id not in _LOOSER:
            left[r.id] = "not tested: the search for layouts doesn't use this setting."
            continue
        way = _way(r)
        looser = {v for v in r.tries if not isinstance(v, tuple) and (v - _now(r)) * way > 0}
        if looser:
            out.append([Change(r, v) for v in sorted(looser, key=lambda v: v * way)])
        else:
            left[r.id] = "not tested: no value it may try is looser than it is now."
    return out, left


def _with(rules: RuleSet, changes: Sequence[Change]) -> RuleSet:
    for c in changes:
        rules = rules.changed(c.rule.id, c.value)
    return rules


def _within(small: Sequence[Change], large: Sequence[Change]) -> bool:
    """Whether a layout that keeps the rules after some changes keeps them after others: each
    rule is at least as loose."""
    has = {c.rule.id: c for c in large}
    return all(c.rule.id in has and (has[c.rule.id].value - c.value) * _way(c.rule) >= 0
               for c in small)  # fmt: skip


def _reaches(goal: Goal, value: float | None, reach: float) -> bool:
    if value is None:
        return False
    return at_least(value, reach) if goal.want == "most" else within(value, reach)


def _order(rules: RuleSet, d: Design) -> tuple[float, ...]:
    return tuple(-d.goals[g.id] if g.want == "most" else d.goals[g.id] for g in rules.goals)


def _rank(goal: Goal, o: Option) -> tuple:
    """An option's place in the advice."""
    size = sum(abs(c.value - c.before) / (abs(c.before) or 1) for c in o.changes)
    got = float("inf") if o.value is None else -o.value if goal.want == "most" else o.value
    small = (len(o.changes), size)
    if o.result == "reaches":
        return (0, *small, got)
    return (("not found", "not tested", "can't").index(o.result) + 1, got, *small)
