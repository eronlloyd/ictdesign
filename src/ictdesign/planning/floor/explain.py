"""What a hall plan's search found, as an animation: the result, what limits it, how near each rule
it is, every problem with the parts it is about, and what is still to confirm.

``explain`` writes the steps from the result itself, so a new search gets a new explanation and
nobody writes one. Its numbers are those of ``planning.scorecard``, of the hall's rules and of
``hall_results.problems``, which puts what is wrong before what is only worth a look:

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> shown = explain(hall, search(**hall.request(), target_value=8))
>>> print(shown.script())
1. Hall 1: 8 pods and 368 cabinets. No layout of this room can hold more than 9 pods
2. What limits the count: the doors. With none to keep clear, no more than 10 pods
3. Fullest tray: 22.3 %, where the rule is at most 50 %
4. Longest walk to a door: 37.69 m, where the rule is at most 45 m
5. To review: the trunks of MDA A and MDA B share 99.6 m of tray
6. One cut in the red trays takes a pod off both. That can happen to 7 of the 8 pods
7. Still to confirm: 25 assumed values, 13 of them by the telecom designer

``shown.svg()`` is the animation, one file to open in a browser. The steps are a
``draw.sequence.Sequence``, to change or to keep with the design.

This module is provisional: names may change before it is stable.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cached_property
from typing import TYPE_CHECKING, Any

from ...draw import Drawing, Rect
from ...draw.sequence import Action, Step, script, timeline
from ...draw.sequence import Sequence as Story
from ...precision import fmt
from ...refsheets.layout import credited
from ..scorecard import count_limits
from .assumptions import assumptions
from .diverse_paths import add_shared_trays, diverse_paths
from .hall_results import Finished, finish, plan, problems
from .handoff import limit_rows
from .rows import Spacing
from .rules import RuleError
from .walks import add_walk, walks

if TYPE_CHECKING:
    from ...draw.animate import Timeline
    from ...problems import Problem
    from .diverse_paths import SharedPaths
    from .hall_file import HallFile
    from .rules import RuleSet
    from .search import Found

__all__ = ["Explained", "explain", "parts_of"]

WALK, SHARED = "explain/walk", "explain/shared"  # the layers
_RINGS = 4  # more parts than this pulse, for rings would cover the plan
_MOST = 90  # letters of a problem before it is cut at a sentence


@dataclass(frozen=True)
class Explained:
    """An explanation of a result: the ``drawing`` of the plan, with what the steps show on it, and
    the ``sequence`` of steps."""

    drawing: Drawing
    sequence: Story

    @cached_property
    def timeline(self) -> Timeline:
        """The steps as an animation."""
        return timeline(self.sequence, self.drawing)

    def script(self) -> str:
        """The steps as a numbered list, for print and for a screen reader.

        Returns
        -------
        str
            A line for each step.
        """
        return script(self.sequence)

    def svg(self) -> bytes:
        """The animation as one file, with no script in it, that fills the window it is opened in.

        Returns
        -------
        bytes
            The SVG file's bytes.
        """
        return self.timeline.svg(full_size=False)


def explain(hall: HallFile, found: Found, *, rules: RuleSet | None = None,
            finished: Sequence[Finished] | None = None,
            most_problems: int = 6) -> Explained:  # fmt: skip
    """Explain the best layout a search found, step by step.

    Parameters
    ----------
    hall
        The hall it was found for.
    found
        What ``planning.floor.search`` returned.
    rules
        The rules it was judged by; the hall's own by default.
    finished
        What ``hall_results.finish`` made of its designs, when it was called already.
    most_problems
        The most kinds of problem to give a step each, worst first. One more step says how many
        are left.

    Returns
    -------
    Explained
        The plan and the steps.

    Raises
    ------
    RuleError
        The search found no layout, or ``most_problems`` is less than 1.
    """
    if most_problems < 1:
        raise RuleError(f"Show at least one problem, not {most_problems}.")
    if not found.designs:
        raise RuleError(f"{hall.name} has no layout to explain: the search found none.")
    rules = rules or hall.ruleset()
    made = (finish(hall, found.designs, rules) if finished is None else finished)[0]
    d = credited(plan(hall, made.design, made))
    shared = [x for x in diverse_paths(made.design.cabling) if x.trays or x.fittings]
    _add_marks(d, made, shared)
    steps = [_result(hall, found, made),
             *([] if hall.template else _limits(made, found, rules)),
             *_rules(made, rules, d), *_shared(made, shared)]  # fmt: skip
    wrong = [p for p in problems(hall, made, rules) if not (shared and p.kind in _PATHS)]
    steps += _problems(wrong, d, most_problems)
    steps += _open(hall, made, rules)
    return Explained(d, Story(f"{hall.name}: the result explained", tuple(_staged(steps, d))))


_PATHS = ("mda-corridor", "mda-tray", "mda-fitting")  # one step says these together


# --- the drawing -------------------------------------------------------------------------------


def _add_marks(d: Drawing, made: Finished, shared: Sequence[SharedPaths]) -> None:
    """The longest walk and the trays two MDAs share, each on a layer for its step to show."""
    with suppress(RuleError):  # no door, or no way to one: the problems say so
        add_walk(d, walks(made.layout).longest, layer=WALK, label="Longest walk")
    before = len(d.items)
    add_shared_trays(d, made.design.cabling, shared, layer=SHARED)
    # The step's caption says what the colors mean, so the key goes
    d.items[before:] = [i for i in d.items[before:] if getattr(i, "title", "")]
    d.items.insert(0, Rect(*d.view, fill="#ffffff"))  # a page to read it on


def _layers(d: Drawing) -> set[str]:
    return {d.layer_of(i, "0") for i in d.items}


def _staged(steps: Iterable[tuple[Step, str]], d: Drawing) -> Iterator[Step]:
    """The steps, each with its layer shown as it starts and the one before it hidden. They stay
    long enough to read, and mark only parts that the plan draws."""
    layers = [x for x in ("fills", WALK, SHARED) if x in _layers(d)]
    drawn = {i for some in _ids(d).values() for i in some}
    on = ""
    for n, (step, layer) in enumerate(steps):
        first: list[Action] = []
        if n == 0:
            first += [Action("hide", layer=x, for_s=0, start="with") for x in layers]
        elif layer != on:
            if on:
                first.append(Action("hide", layer=on, for_s=0.4))
            if layer:
                first.append(Action("show", layer=layer, for_s=0.6))
        on = layer
        marks = [replace(a, parts=seen) for a in step.actions
                 if (seen := tuple(i for i in a.parts if i in drawn))]  # fmt: skip
        pulses_s = sum(0.7 * (a.times or 3) + (a.each_s or 0) * (len(a.parts) - 1)
                       for a in marks if a.do == "pulse")  # fmt: skip
        read_s = 1 + len(step.caption.split()) / 3
        yield replace(step, actions=(*first, *marks),
                      pause_s=round(max(read_s - pulses_s, 1.5), 1))  # fmt: skip


# --- the steps, each with the layer it shows -----------------------------------------------------


def _count(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _result(hall: HallFile, found: Found, made: Finished) -> tuple[Step, str]:
    pods, racks = len(made.design.plan.pods), len(made.layout.racks)
    said = f"{hall.name}: {_count(pods, 'pod')} and {_count(racks, 'cabinet')}"
    if not hall.template and found.at_most is not None:
        said += (f". No layout of this room can hold more than {_count(found.at_most, 'pod')}"
                 if found.at_most > pods else ", the most this room can hold")  # fmt: skip
    return Step(
        "result",
        said,
        _mark(tuple(f"space:{x.name}" for x in made.layout.spaces if x.name.startswith("Pod "))),
    ), ""


def _limits(made: Finished, found: Found, rules: RuleSet) -> list[tuple[Step, str]]:
    """What would let more pods in if it weren't there."""
    plan_ = made.design.plan
    tested = count_limits(plan_, spacing=Spacing.of(rules), left_out=made.design.left_out,
                          broken=found.broken, rules=rules)  # fmt: skip
    kinds = {"Doors": "door", "Columns": "column"}
    out = []
    for x in tested:
        if not x.gain:
            continue
        parts = tuple(f"keepout:{k.name}" for k in made.layout.floor.keepouts
                      if k.kind == kinds.get(x.name))  # fmt: skip
        out.append((Step(f"limit-{x.name.lower().replace(' ', '-')}",
                         f"What limits the count: the {x.name.lower()}. {x.finding.rstrip('.')}",
                         _mark(parts)), ""))  # fmt: skip
    return out


def _rules(made: Finished, rules: RuleSet, d: Drawing) -> list[tuple[Step, str]]:
    """Each limit beside what the layout measures. The settings are sizes the search kept to."""
    measured = {x.id: x.measure for x in rules.limits}
    some = {x.id for x in rules.limits if x.args}  # of some trays or doors: no mark for the rest
    on, out = _layers(d), []
    for r in limit_rows(rules, made):
        if r.rule not in measured:
            continue
        said = f"{r.name}: {r.measured}, where the rule is {r.value}"
        if not r.met:
            said = f"To fix: {said[0].lower()}{said[1:]}"
        what, layer = measured[r.rule], ""
        marks: tuple[Action, ...] = ()
        if what == "tray_fill_pct" and "fills" in on and r.rule not in some:
            layer = "fills"
            full = max(made.design.cabling.fills(), key=lambda f: f.fill_pct)
            marks = (Action("point_at", (f"pathway:{full.pathway}",), stay="step"),)
        elif what == "walk_m" and WALK in on and r.rule not in some:
            layer = WALK
        out.append((Step(f"rule-{r.rule}", said, marks), layer))
    return out


def _shared(made: Finished, every: Sequence[SharedPaths]) -> list[tuple[Step, str]]:
    """What two MDAs share, and the pods that one cut takes off both."""
    out, pods = [], len(made.design.plan.pods)
    for n, x in enumerate(every, 1):
        name = f"paths-{n}"
        length = fmt(x.shared_m, "length_m", places=1)
        out.append((Step(name, f"To review: the trunks of {x.a} and {x.b} share {length} of tray",
                         _mark((f"space:{x.a}", f"space:{x.b}"))), SHARED))  # fmt: skip
        if x.cut_off:
            red = "the red trays" if any(t.cut_off for t in x.trays) else "a fitting they share"
            out.append((Step(f"{name}-cut", f"One cut in {red} takes a pod off both. That can "
                             f"happen to {len(x.cut_off)} of the {_count(pods, 'pod')}",
                             _mark(tuple(f"space:{p}" for p in x.cut_off))), SHARED))  # fmt: skip
    return out


def _problems(wrong: Sequence[Problem], d: Drawing, most: int) -> list[tuple[Step, str]]:
    """A step for each kind of problem, with the first of them in words and the parts of all."""
    kinds: dict[tuple[str, str], list[Problem]] = {}
    for p in wrong:
        kinds.setdefault((p.severity, p.kind), []).append(p)
    ids, out = _ids(d), []
    for n, ((severity, _), some) in enumerate(kinds.items(), 1):
        if n > most:
            out.append((Step("problems-more", "And "
                             f"{_count(len(kinds) - most, 'more kind')} of problem, in the notes "
                             "on the result"), ""))  # fmt: skip
            break
        said = _short(some[0].message)
        if some[1:]:
            said += f". So for {len(some) - 1} more"
        named, *others = [parts_of(p, ids) for p in some]
        what = "To fix" if severity == "error" else "To review"
        out.append((Step(f"problem-{n}", f"{what}: {said}", _mark(named, others)), ""))
    return out


def _open(hall: HallFile, made: Finished, rules: RuleSet) -> list[tuple[Step, str]]:
    left = assumptions(hall, made, rules).assumed
    if not left:
        return []
    [(who, n)] = Counter(v.ask for v in left).most_common(1)
    said = f"Still to confirm: {_count(len(left), 'assumed value')}"
    return [(Step("open", f"{said}, {n} of them by the {who}"), "")]


def _mark(parts: tuple[str, ...], others: Iterable[tuple[str, ...]] = ()) -> tuple[Action, ...]:
    """Rings around the parts a caption names, when they are few, and a pulse for more of them and
    for the parts of the other problems like it, all within three seconds."""
    rings = parts if len(parts) <= _RINGS else ()
    pulse = tuple(dict.fromkeys(i for some in (parts, *others) for i in some if i not in rings))
    out = [Action("ring", rings, stay="step")] if rings else []
    if pulse:
        out.append(Action("pulse", pulse, times=2, each_s=min(0.2, 2 / len(pulse)),
                          start="with" if rings else "after"))  # fmt: skip
    return tuple(out)


def _short(message: str) -> str:
    """A problem's words, without the sentences that would make its caption long."""
    first, *more = re.split(r"(?<=[.;]) (?=\S)", message.strip())
    for s in more:
        if len(first) + len(s) > _MOST:
            break
        first += f" {s}"
    return first.rstrip(".;")


# --- the parts a problem is about ----------------------------------------------------------------


def _ids(d: Drawing) -> dict[str, tuple[str, ...]]:
    """The ids on a drawing by the name in each, as ``Row 1`` of ``rack-group:Row 1``."""
    out: dict[str, list[str]] = {}

    def visit(items: Iterable[Any]) -> None:
        for i in items:
            meta = getattr(i, "meta", None)
            kind, _, name = (meta.id if meta else "").partition(":")
            if name and kind in _KINDS:
                out.setdefault(name, []).append(f"{kind}:{name}")
            visit(getattr(i, "items", ()))

    visit(d.items)
    return {k: tuple(dict.fromkeys(v)) for k, v in out.items()}


_KINDS = ("space", "keepout", "rack", "rack-group", "pathway")


def parts_of(problem: Problem, ids: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
    """The parts of a drawing that a problem is about.

    Parameters
    ----------
    problem
        The problem. Its ``refs`` name its parts; for one that names none the drawing has, they are
        the names in its message.
    ids
        The ids of the drawing's parts, by name.

    Returns
    -------
    tuple[str, ...]
        Their ids, in the problem's order; none when the drawing has none of them.
    """
    names = [str(r) for r in problem.refs if str(r) in ids]
    if not names:
        # The longest names first, so that "Row 1" isn't found in "Row 1 tray"
        some = sorted(ids, key=len, reverse=True)
        found = re.finditer(rf"(?<!\w)(?:{'|'.join(map(re.escape, some))})(?!\w)", problem.message)
        names = [m.group() for m in found] if some else []
    return tuple(dict.fromkeys(i for n in names for i in ids[n]))
