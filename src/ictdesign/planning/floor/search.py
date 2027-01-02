"""Search a room for its best layouts under a rule file, and keep what it finds (#994).

``search`` starts many times over: with the rows along each side of the room, and with sizes a
little tighter than the rules ask, because rows made for the most cabinets don't always hold the
most pods or the emptiest trays. Each start fits rows and deals pods (``planning.floor.pod_fit``),
lays their cables (``planning.floor.pod_cables``) and measures the plans against the rules, best
first, until it has as many good ones as it was asked for. Plans that can't beat the first start's
are left unmeasured. Where a tray is too full or a cable too long, it leaves out the pods that add
most to it and measures again. No layout it returns breaks a limit.

The same room, rules and cables always give the same layouts, on one processor or many. With a
``folder``, each start is kept as it ends, so a search that was stopped goes on from there, and one
that ended is only read. The search doesn't try every layout there is: ``at_most`` says how many
pods none could pass, and so how much there may be left to find.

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
...   {id = "aisle-min", name = "Narrowest aisle", value = 1829, unit = "mm", BASIS},
...   {id = "aisle-max", name = "Widest aisle", value = 2440, unit = "mm", BASIS},
...   {id = "corridor-min", name = "Narrowest corridor", value = 1830, unit = "mm", BASIS},
...   {id = "corridor-max", name = "Widest corridor", value = 3050, unit = "mm", BASIS},
...   {id = "row-min", name = "Shortest row", value = 10, unit = "cabinets", BASIS},
...   {id = "row-max", name = "Longest row", value = 26, unit = "cabinets", BASIS},
... ]
... goal = [
...   {id = "pods", name = "Pods", measure = "areas", args = {name = "Pod *"}, want = "most"},
...   {id = "fill", name = "Fullest tray", measure = "tray_fill_pct", want = "least"},
... ]
... '''.replace("BASIS", OURS))
>>> hall = Layout(Floor("Hall", rect(0, 0, 30_000, 20_000),
...                     [Keepout("Way in", rect(0, 900, 100, 1000), "door")], ceiling_mm=4000))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> found = search(hall, rules, racks, [PodCable(cord, "NET", "SPINE", 27)],
...                Rack(rack_type("generic-cabinet-42u-600x1070")), rows_along="x")
>>> found.finished, found.at_most, found.best.goals["pods"]
(True, 5, 5)
"""

from __future__ import annotations

import hashlib
import heapq
import json
import multiprocessing
import re
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from fnmatch import fnmatchcase
from multiprocessing.pool import AsyncResult
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import __version__
from ...spaces.floor import Layout
from ...spaces.racks import Rack
from .check_in import CheckInChoice
from .layout_template import KEEPS, Keep, LayoutTemplate
from .mixed import MixedRacks
from .pod_cables import PodCable, PodCabling, PodStretch, cabling
from .pod_fit import fit_pods
from .pods import Mda, Pod, PodPlan, PodRacks, PodTrays
from .rows import Line, Room, Row, RowPlan, Spacing
from .rules import Goal, Limit, RuleError, RuleSet, _take

if TYPE_CHECKING:
    from .hall_services import OverRows

__all__ = ["Design", "Found", "Progress", "search", "starts"]

VERSION = 1  # a change that finds other layouts for the same request takes the next number
# the measures that read only where things stand
_OF_DOORS = (
    "walk_m",
    "check_in_walk_m",
    "open_floor_m2",
    "door_mm",
)  # those the doors' uses and places change
OF_LAYOUT = (
    *("racks", "areas", "gap_m", "walk_m", "check_in_walk_m", "open_floor_m2"),
    *("aisle_mm", "corridor_mm", "row_m", "door_mm", "ceiling_mm"),
)
Start = tuple[str, str, Spacing]  # its name, the axis its rows run along, and its sizes
PAST_COLUMNS = "services-past-columns"  # counts the plans ``over_rows`` left out
FILLS = ("tray_fill_pct", "limit_used_pct")


@dataclass(frozen=True)
class Design:
    """One layout that meets every limit: its ``cabling`` (with its ``plan`` and ``layout``), what
    each limit and goal measured, the ``start`` that found it, and how many pods were ``left_out``
    so that the cables fit."""

    cabling: PodCabling
    limits: Mapping[str, float]
    goals: Mapping[str, float]
    start: str
    left_out: int = 0

    @property
    def plan(self) -> PodPlan:
        """The rows, pods, MDAs and trays."""
        return self.cabling.plan

    @property
    def layout(self) -> Layout:
        """The room with everything placed in it."""
        return self.cabling.layout


@dataclass(frozen=True, slots=True)
class Progress:
    """How far a search is: ``done`` starts of ``total``, and what the goals measure in the
    ``best`` layout so far, if there is one."""

    done: int
    total: int
    best: Mapping[str, float] | None


@dataclass(frozen=True)
class Found:
    """What a search found: its ``designs``, best first. No layout under these sizes holds more
    than ``at_most`` pods. ``finished`` is False when the search was stopped, and ``done`` of its
    ``total`` starts had ended. ``broken`` counts the plans that broke each limit, by its id, and
    under ``services-past-columns`` those where a column leaves a busway or a pipe over a row no
    way past; a plan that could not have been among the best isn't measured.
    ``why`` is the first reason a plan couldn't be measured. ``crowded`` names the area rule
    (``planning.floor.distribution``) or the fabrics (``planning.floor.fabrics``) that first put
    too many cables in a tray, with the fill and the limit; it is empty when none did. ``digest``
    is the fingerprint of all that was asked."""

    designs: tuple[Design, ...]
    at_most: int
    finished: bool
    done: int
    total: int
    broken: Mapping[str, int]
    why: str
    digest: str
    crowded: str = ""

    @property
    def reason(self) -> str:
        """What is known of why no layout, or no better one, was found; empty when nothing is."""
        return " ".join(x for x in (self.crowded, self.why) if x)

    @property
    def best(self) -> Design:
        """The best layout.

        Raises
        ------
        RuleError
            No layout meets every limit. The message counts what each limit ruled out.
        """
        if self.designs:
            return self.designs[0]
        by = ", ".join(f"{k} {n}" for k, n in Counter(self.broken).most_common())
        said = f". Plans that broke each: {by}." if by else ": the search was stopped too soon."
        raise RuleError(f"No layout found meets every limit{said} {self.reason}".rstrip())


def sizes(rules: RuleSet, post_gap_mm: int = 0,
          bay_cabinets: Sequence[int] = (4,), rack: Rack | None = None, behind_mm: int = 0
          ) -> list[Spacing]:  # fmt: skip
    """The sizes the rules give, with the gaps for the posts of racking: one for each bay.

    Parameters
    ----------
    rules
        The rules.
    post_gap_mm
        The gap for each post; 0 for none.
    bay_cabinets
        How many cabinets stand between two gaps.
    rack
        The cabinet for every place; one of 600 by 1070 mm by default.
    behind_mm
        The floor every row keeps behind its cabinets for rear-door coolers; 0 for none.

    Returns
    -------
    list[Spacing]
        One for each of ``bay_cabinets``, or one when there are no gaps.

    Raises
    ------
    RuleError
        A size is out of range, or there is no bay.
    """
    s = replace(Spacing.of(rules, rack), behind_mm=behind_mm)
    if not post_gap_mm:
        return [s]
    if not bay_cabinets:
        raise RuleError("bay_cabinets: a bay has a cabinet or more.")
    return [replace(s, post_gap_mm=post_gap_mm, bay_cabinets=n)
            for n in dict.fromkeys(bay_cabinets)]  # fmt: skip


def starts(spacing: Spacing) -> list[tuple[str, Spacing]]:
    """The sizes a search starts from: those given, then some a little tighter, one at a time. A
    layout made under any of them keeps to the first.

    Parameters
    ----------
    spacing
        The sizes to keep.

    Returns
    -------
    list[tuple[str, Spacing]]
        What was changed, and the sizes.
    """
    s, (least, most) = spacing, spacing.aisle_mm
    room = most - least
    out = [("the rules' own sizes", s)]
    for k in (1.04, 1.08, 1.125, 1.17, 1.25):
        v = round(s.beside_column_mm * k)
        out.append((f"{v} mm beside a column", replace(s, beside_column_mm=v)))
    for part in (0.12, 0.25):
        v = least + round(room * part)
        out.append((f"aisles from {v} mm", replace(s, aisle_mm=(v, most))))
    for part in (0.25, 0.5):
        v = most - round(room * part)
        out.append((f"aisles up to {v} mm", replace(s, aisle_mm=(least, v))))
    v = s.tray_gap_mm + 25
    out.append((f"{v} mm from a column to a tray", replace(s, tray_gap_mm=v)))
    first: dict[Spacing, str] = {}
    for name, x in out:
        first.setdefault(x, name)
    return [(name, x) for x, name in first.items()]


def search(room: Layout, rules: RuleSet, racks: PodRacks, cables: Sequence[PodCable], rack: Rack,
           trays: PodTrays | None = None, *, rows_along: str = "xy",
           mda_lines: Sequence[int] = (1, 2), slack_mm: int = 0, standard: str = "tia",
           keep: int = 5, target_value: float | None = None,
           post_gap_mm: int = 0, bay_cabinets: Sequence[int] = (4,),
           fabrics: Sequence[str] = (), check_in: CheckInChoice | None = None,
           over_rows: OverRows | None = None, behind_mm: int = 0,
           template: LayoutTemplate | None = None, template_keep: Keep = "pods", workers: int = 1,
           folder: str | Path | None = None,
           progress: Callable[[Progress], object] | None = None,
           stop: Callable[[], bool] | None = None) -> Found:  # fmt: skip
    """Find the best layouts of a room.

    Parameters
    ----------
    room
        The empty room, with its columns and doors (``ifc.site.site_from_ifc``, ``Layout.crop``).
    rules
        The rules. Their settings give the sizes (``Spacing.of``), and their limits and goals
        judge each plan. They need at least one goal.
    racks
        What a pod and an MDA are made of.
    cables
        What the cabinets send to each other.
    rack
        The cabinet to place.
    trays
        The trays to lay; ``PodTrays()`` by default.
    rows_along
        The building's axes the rows may run along: ``"x"``, ``"y"`` or both.
    mda_lines
        How many lines an MDA may take, each tried.
    slack_mm
        The slack left at each end of every cable.
    standard
        The tray fill standard, as for ``routing.assign``.
    keep
        The most layouts to return.
    target_value
        Look only for layouts whose first goal measures this or better. It is much faster, since
        no other plan has its cables laid.
    post_gap_mm
        The gap every row keeps for the posts of racking (``planning.floor.racking``); 0 for none.
    bay_cabinets
        How many cabinets stand between two of those gaps, each number tried.
    fabrics
        The fabrics of ``cables`` that are on; the others lie in no tray. All of them by default.
    check_in
        How to choose the check-in door of each layout (``planning.floor.check_in``), when the
        room leaves it open.
    over_rows
        What runs over the rows besides trays (``planning.floor.hall_services.OverRows``). A plan
        where a column leaves one of them no way past, or too little room, is left out, and
        ``Found.broken`` counts it under ``services-past-columns``.
    behind_mm
        The floor every row keeps behind its cabinets for rear-door coolers; 0 for none.
    template
        A saved layout to start from in place of looking for rows
        (``planning.floor.layout_template``). Its rows run as they did, whatever ``rows_along``
        says, and ``Found.at_most`` is the most pods on them.
    template_keep
        What of the template to keep: ``"pods"`` for all of it, and ``"rows"`` to deal pods and
        MDAs onto its rows anew.
    workers
        How many processes to run. With more than one, a script that is run directly keeps its own
        work under ``if __name__ == "__main__":``.
    folder
        Where to keep the results, as one JSON file for each request.
    progress
        Called with a ``Progress`` as each start ends.
    stop
        Asked often; the search ends soon after it returns True, with the best so far.

    Returns
    -------
    Found
        The layouts, best first.

    Raises
    ------
    RuleError
        No pod fits the room, the template doesn't, it has no door, or the request can't be read.
        The message says why.
    """
    if not rules.goals:
        raise RuleError(f"{rules.name}: a search needs a goal to tell a better layout by.")
    if not rows_along or set(rows_along) - set("xy") or keep < 1 or workers < 1:
        raise RuleError('Rows run along "x", "y" or "xy", and a search keeps and runs at least 1.')
    if not check_in and not any(k.kind == "door" for k in room.floor.keepouts):
        raise RuleError(f"{room.floor.name} has no door: nobody could get in, or out.")
    if template_keep not in KEEPS:
        raise RuleError(f'template_keep is "pods" or "rows", not {template_keep}.')
    ask = _Ask(room, rules, racks, tuple(cables), rack, trays or PodTrays(),
               tuple(sorted(set(mda_lines))), slack_mm, standard, keep, target_value,
               post_gap_mm, tuple(fabrics), check_in, over_rows, behind_mm, template,
               template_keep, tuple(bay_cabinets) if template else ())  # fmt: skip
    bays = {s: f", a post every {s.bay_cabinets} cabinets" if post_gap_mm else ""
            for s in sizes(rules, post_gap_mm, bay_cabinets, rack, behind_mm)}  # fmt: skip
    todo = [(f"rows along {axis}, {name}{bay}", axis, x) for axis in dict.fromkeys(rows_along)
            for s, bay in bays.items() for name, x in starts(s)]  # fmt: skip
    if template:
        axis = "y" if template.turned else "x"
        todo = [(f"rows along {axis}, as in {template.name}", axis, next(iter(bays)))]
    kept = _Kept(Path(folder) if folder else None, ask)
    done: dict[str, dict] = {k: v for k, v in kept.read().items() if k in {t[0] for t in todo}}
    partial: dict[str, dict] = {}
    halt = stop or (lambda: False)

    def report() -> None:
        if progress:
            best = _merge(ask, todo, done)[:1]
            progress(Progress(len(done), len(todo), best[0][1]["goals"] if best else None))

    for name, got in _run(ask, todo, dict(done), workers, halt) if len(done) < len(todo) else ():
        if got["finished"]:
            done[name] = got
            kept.write(done)
            report()
        else:
            partial[name] = got
    everything = done | partial
    base = [everything[n] for n, *_ in todo if n in everything]
    finished = len(done) == len(todo)
    if finished and not any(x["at_most"] for x in base):
        raise RuleError(next(x["why"] for x in base))
    broken: Counter[str] = Counter()
    for x in base:
        broken.update(x["broken"])
    why = next((x["why"] for x in base if x["at_most"] and x["why"]), "")
    designs = tuple(ask.design(name, x) for name, x in _merge(ask, todo, everything)[:keep])
    return Found(designs, max((x["at_most"] for x in base), default=0), finished, len(done),
                 len(todo), dict(broken), why, kept.digest,
                 next((x["crowded"] for x in base if x.get("crowded")), ""))  # fmt: skip


@dataclass(frozen=True)
class _Ask:
    """Everything a start needs, the same for all."""

    room: Layout
    rules: RuleSet
    racks: PodRacks
    cables: tuple[PodCable, ...]
    rack: Rack
    trays: PodTrays
    mda_lines: tuple[int, ...]
    slack_mm: int
    standard: str
    keep: int
    target_value: float | None = None
    post_gap_mm: int = 0
    fabrics: tuple[str, ...] = ()
    check_in: CheckInChoice | None = None
    over_rows: OverRows | None = None
    behind_mm: int = 0
    template: LayoutTemplate | None = None
    template_keep: Keep = "pods"
    template_bays: tuple[int, ...] = ()

    def doors(self, layout: Layout) -> Layout:
        """A layout with its check-in door chosen, when that is left open."""
        return self.check_in.settle(layout, self.rules) if self.check_in else layout

    @property
    def bar(self) -> tuple[float, ...] | None:
        """The last place in the line that is good enough, when a target sets one."""
        if self.target_value is None:
            return None
        most = self.rules.goals[0].want == "most"
        return (-self.target_value if most else self.target_value, float("inf"))

    def cabling(self, plan: PodPlan, layout: Layout) -> PodCabling:
        every = cabling(plan, layout, self.cables,
                        slack_mm=self.slack_mm, standard=self.standard)  # fmt: skip
        return every.on(*self.fabrics) if self.fabrics else every

    def design(self, start: str, x: dict) -> Design:
        """A layout again, from what was kept of it."""
        plan = _plan(self, start, x["plan"])
        return Design(
            self.cabling(plan, self.doors(plan.place(self.room, self.rack))),
            x["limits"],
            x["goals"],
            start,
            x["left_out"],
        )


_HELD = 32  # plans that keep their cabinets and cables while they wait: some 2 MB each, in a hall
# of 1,000 cabinets, and most are asked for again soon


class _Try:
    """One plan in line to be judged: the goals measured so far, best first in the line."""

    def __init__(self, ask: _Ask, plan: PodPlan, left_out: int = 0):
        self.ask, self.plan, self.left_out = ask, plan, left_out
        self.goals: dict[str, float] = {}
        self.limits: dict[str, float] = {}
        self.measured = 0
        self.wrong: Limit | None = None  # the limit it broke, once that is known
        self._layout: Layout | None = None
        self._doors: Layout | None = None
        self._cabling: PodCabling | None = None

    @property
    def layout(self) -> Layout:
        if self._layout is None:
            self._layout = self.plan.place(self.ask.room, self.ask.rack)
        return self._layout

    @property
    def doors(self) -> Layout:
        """The layout with its check-in door, which takes a walk from each door to choose."""
        if self._doors is None:
            self._doors = self.ask.doors(self.layout)
        return self._doors

    @property
    def cabling(self) -> PodCabling:
        if self._cabling is None:
            self._cabling = self.ask.cabling(self.plan, self.layout)
        return self._cabling

    def rest(self) -> None:
        """Let go of the cabinets and cables until the plan's turn comes: hundreds may wait."""
        self._layout = self._doors = self._cabling = None

    def _take(self, rule: Limit | Goal, got: dict[str, float]) -> float:
        if rule.id not in got:
            # laying the cables takes longer than placing the cabinets
            of = self.doors if rule.measure in _OF_DOORS else self.layout
            got[rule.id] = _take(rule, of if rule.measure in OF_LAYOUT else self.cabling)
        return got[rule.id]

    def next_goal(self) -> bool:
        """Measure one more goal; False when all are."""
        goals = self.ask.rules.goals
        if self.measured == len(goals):
            return False
        self._take(goals[self.measured], self.goals)
        self.measured += 1
        return True

    def order(self) -> tuple[float, ...]:
        """Its place in the line, as far as it is measured."""
        return _order(self.ask.rules.goals[: self.measured], self.goals)

    def after(self) -> tuple[float, ...]:
        """The earliest place in the line a plan with fewer pods could take. When the first goal
        counts the pods it is after all with as many, and the others are seen to first."""
        first = self.ask.rules.goals[0]
        if first.measure != "areas" or first.want != "most" or not all(
                fnmatchcase(f"Pod {p.number}", first.args.get("name", "*"))
                for p in self.plan.pods):  # fmt: skip
            return ()
        return (0.5 - self.goals[first.id],)

    def broken(self) -> Limit | None:
        """The first limit the plan breaks."""
        return next((x for x in self.ask.rules.limits
                     if not x.met(self._take(x, self.limits))), None)  # fmt: skip


def _order(goals: Sequence[Goal], got: Mapping[str, float]) -> tuple[float, ...]:
    """The goals as numbers of which less is better, as far as they are measured."""
    return tuple(-got[g.id] if g.want == "most" else got[g.id] for g in goals if g.id in got)


def _fit(ask: _Ask, axis: str, spacing: Spacing) -> tuple[tuple[PodPlan, ...], int, str]:
    """The plans of one start, the most pods any could have, and why there are none."""
    try:
        if ask.template:
            each = sizes(ask.rules, ask.post_gap_mm, ask.template_bays or (4,), ask.rack,
                         ask.behind_mm)  # fmt: skip
            plans = ask.template.plans(Room.of(ask.room, axis), each, ask.rules, ask.racks,
                                       ask.trays, mda_lines=ask.mda_lines,
                                       keep=ask.template_keep)  # fmt: skip
            return tuple(plans), max(len(p.pods) for p in plans), ""
        fit = fit_pods(Room.of(ask.room, axis), spacing, ask.racks, ask.trays,
                       mda_lines=ask.mda_lines)  # fmt: skip
    except RuleError as e:
        return (), 0, str(e)
    return fit.plans, fit.at_most, ""


def _judge(ask: _Ask, plans: Sequence[PodPlan], halt: Callable[[], bool],
           bar: tuple[float, ...] | None = None) -> dict[str, Any]:  # fmt: skip
    """The best of some plans, as they are kept: plain numbers and names.

    A plan is measured only as far as it takes to know its place in the line: goal by goal, and
    its limits only when nothing left could come before it. Plans behind the ``bar``, which the
    first start or a target sets, could not be among the best, and are left."""
    out: dict[str, Any] = {"finished": True, "why": "", "broken": {}, "found": []}
    broken: Counter[str] = Counter()
    seen = {_places(p) for p in plans}
    line: list[tuple[tuple[float, ...], int, _Try]] = []
    resting: deque[_Try] = deque()  # those whose cabinets and cables are still held

    def rest(t: _Try) -> None:
        resting.append(t)
        if len(resting) > _HELD:
            resting.popleft().rest()

    count = 0
    for p in plans:
        heapq.heappush(line, ((), count, _Try(ask, p)))
        count += 1
    while line and len(out["found"]) < ask.keep:
        if halt():
            out["finished"] = False
            break
        at, n, t = heapq.heappop(line)
        if t in resting:
            resting.remove(t)
        if bar and at > bar:
            break
        if t.wrong:
            less = _trimmed(t, t.wrong)
            if less and _places(less.plan) not in seen:
                seen.add(_places(less.plan))
                heapq.heappush(line, ((), count, less))
                count += 1
            continue
        try:
            more = True
            while more and not (line and line[0][:2] < (t.order(), n)):
                more = t.next_goal()
            if more:
                rest(t)
                heapq.heappush(line, (t.order(), n, t))
                continue
            wrong = t.broken()
        except RuleError as e:  # a rack no walk reaches, say
            out["why"] = out["why"] or str(e)
            rule = str(e).partition(":")[0]
            broken.update([rule] if rule in {x.id for x in ask.rules.limits} else [])
            continue
        if wrong is None and ask.over_rows and (
                said := ask.over_rows.stopped(t.plan, t.layout, t.cabling)):  # fmt: skip
            out["why"] = out["why"] or said
            broken[PAST_COLUMNS] += 1
            continue
        if wrong is None:
            out["found"].append(
                {
                    "goals": dict(t.goals),
                    "limits": dict(t.limits),
                    "left_out": t.left_out,
                    "plan": _data(t.plan),
                }
            )
            continue
        broken[wrong.id] += 1
        if "crowded" not in out and (said := _crowded(t, wrong)):
            out["crowded"] = said
        t.wrong = wrong
        rest(t)
        heapq.heappush(line, (t.after(), n, t))
    out["broken"] = dict(sorted(broken.items()))
    return out


def _trimmed(t: _Try, wrong: Limit) -> _Try | None:
    """The plan without the pods that add most to the limit its cables break, one after another
    until they keep it. None when no pod can stay, or it isn't the cables. A hall that mixes blocks
    keeps as many of each as it asked for."""
    keep = {p.number for p in t.plan.pods}
    racks, block = t.plan.racks, {p.number: p.block for p in t.plan.pods}
    asked = {b.name: b.least for b in racks.block} if isinstance(racks, MixedRacks) else {}
    areas = t.plan.racks.areas
    # The MDA stands by these pods, so they stay, and so do the ones before them.
    stay = max((r.pod for r in areas.rule if isinstance(r.pod, int)), default=0) if areas else 0
    pod = {c.name: c.pod for c in t.plan.cabinets()}
    got = t.cabling
    while len(keep) > 1:
        have = Counter(block[q] for q in keep)
        adds = {q: v for q, v in _adds(got, wrong, pod).items()
                if q > stay and have[block[q]] > asked.get(block[q], 0)}  # fmt: skip
        if not adds:
            return None
        keep.discard(max(adds, key=lambda q: (adds[q], q)))
        got = got.only(lambda r: {pod[r.a], pod[r.b]} <= keep | {0})
        if wrong.met(_take(wrong, got)):
            left = [p for p in t.plan.pods if p.number in keep]
            pods = tuple(replace(p, number=n) for n, p in enumerate(left, 1))
            out = t.left_out + len(t.plan.pods) - len(pods)
            return _Try(t.ask, replace(t.plan, pods=pods), out)
    return None


def _adds(got: PodCabling, wrong: Limit, pod: Mapping[str, int]) -> dict[int, float]:
    """What each pod adds to a limit its cables break: the area of its cables in the fullest
    stretch, or its longest cable."""
    adds: dict[int, float] = defaultdict(float)
    args = wrong.args
    if wrong.at_most is not None and wrong.measure in FILLS:
        worst = _worst(got, wrong)
        assert worst is not None  # it broke the limit
        for assembly, r, n in got.at(worst):
            for q in {pod[r.a], pod[r.b]}:
                adds[q] += n * got.assemblies[assembly].cable.od_mm ** 2
    elif wrong.at_most is not None and wrong.measure == "cable_length_m" and (
            args.get("stat", "max") == "max"):  # fmt: skip
        for x in got.loads:
            if fnmatchcase(x.assembly, args.get("assembly", "*")):
                r = got.routes[x.route]
                for q in {pod[r.a], pod[r.b]}:
                    adds[q] = max(adds[q], r.length_mm)
    adds.pop(0, None)  # the MDAs stay
    return adds


def _worst(got: PodCabling, wrong: Limit) -> PodStretch | None:
    """The fullest stretch of tray that a limit on the fill reads."""
    name, tier = wrong.args.get("pathway", "*"), wrong.args.get("tray_tier")
    share = wrong.measure == "limit_used_pct"
    there = [s for s in got.stretches()
             if fnmatchcase(s.fill.pathway, name) and tier in (None, s.fill.tier)]  # fmt: skip
    return max(there, key=lambda s: s.fill.fill_pct / ((share and s.fill.limit_pct) or 1),
               default=None)  # fmt: skip


def _crowded(t: _Try, wrong: Limit) -> str:
    """The area rule whose racks send the most cable through the tray that breaks a limit on the
    fill, and the fabric that adds most to it, with the fill and the limit; empty when it isn't the
    fill, or there is neither."""
    areas = t.plan.racks.areas
    named = any(t.cabling.fabrics)
    if not (areas or named) or wrong.measure not in FILLS or wrong.at_most is None:
        return ""
    worst = _worst(t.cabling, wrong)
    assert worst is not None  # it broke the limit
    area_of = {c.name: t.plan.racks.area(c.kind) for c in t.plan.cabinets()}
    adds: dict[str, float] = defaultdict(float)
    for assembly, r, n in t.cabling.at(worst):
        for area in {area_of[r.a], area_of[r.b]}:
            adds[area] += n * t.cabling.assemblies[assembly].cable.od_mm ** 2
    ruled = [a for a in adds if areas and areas.of(a)]
    most = ""
    if named:
        parts = t.cabling.area_mm2(worst)
        most = f" {max(parts, key=lambda f: parts[f])} adds most to it."
    if areas and ruled:
        cause = f"With the {areas.of(max(ruled, key=lambda a: (adds[a], a)))[0].name}"
    elif named:
        cause = f"With {_and(t.cabling.fabrics)} on"
    else:
        return ""
    unit = "% full" if wrong.measure == "tray_fill_pct" else "% of its fill limit"
    return (f"{cause}, {worst.fill.pathway} would be {t.limits[wrong.id]:.0f} {unit}; "
            f"the limit is {wrong.at_most:g} %.{most}")  # fmt: skip


def _and(names: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _places(plan: PodPlan) -> tuple:
    """What tells one plan from another, whatever sizes it was made under."""
    rows = plan.rows
    return (rows.room.turned, rows.lines, rows.rows, plan.pods, plan.mdas, plan.cross_mm)


def _run(ask: _Ask, todo: Sequence[Start], done: Mapping[str, dict], workers: int,
         halt: Callable[[], bool]) -> Iterator[tuple[str, dict]]:  # fmt: skip
    """Each start's name and what it found, in order, for those not done yet. The same plan comes
    from many starts: only the first judges it."""
    seen: set[tuple] = set()
    first = done.get(todo[0][0])

    def bar() -> tuple[float, ...] | None:
        """The place in the line of the last layout the first start keeps, if it has them all. Every
        other start waits for it, so that they leave the same plans however many run."""
        if not first or len(first["found"]) < ask.keep:
            return ask.bar
        return _order(ask.rules.goals, first["found"][-1]["goals"])  # no worse than any target

    def new(plans: Sequence[PodPlan]) -> list[PodPlan]:
        out = [p for p in plans if _places(p) not in seen]
        seen.update(map(_places, out))
        return out

    if workers == 1:
        for name, axis, spacing in todo:
            if halt():
                return
            plans, at_most, why = _fit(ask, axis, spacing)
            mine = new(plans)
            if name not in done:
                got = _judge(ask, mine, halt, bar())
                first = first or got
                yield name, got | {"at_most": at_most, "why": why or got["why"]}
        return
    with multiprocessing.Pool(workers, _begin, (ask,)) as pool:  # leaving it ends its processes

        def wait(x: AsyncResult) -> Any:
            """What a process makes, or None when the search is stopped first."""
            while not halt():
                x.wait(0.2)
                if x.ready():
                    return x.get()
            return None

        fits = [pool.apply_async(_work, ("fit", axis, spacing)) for _, axis, spacing in todo]
        judged: list[tuple[str, tuple, AsyncResult]] = []
        for (name, *_), x in zip(todo, fits, strict=True):
            fit = wait(x)
            if fit is None:
                return
            mine = new(fit[0])
            if name not in done:
                judged.append((name, fit, pool.apply_async(_work, ("judge", mine, bar()))))
                if not first:
                    first = wait(judged[0][2])
                    if first is None:
                        return
        for name, (_, at_most, why), x in judged:
            got = wait(x)
            if got is None:
                return
            yield name, got | {"at_most": at_most, "why": why or got["why"]}


_mine: _Ask | None = None  # what this process works on, when it is one of several


def _begin(ask: _Ask) -> None:
    global _mine
    _mine = ask


def _work(what: str, *args: Any) -> Any:
    assert _mine is not None
    if what == "fit":
        return _fit(_mine, *args)
    plans, bar = args
    return _judge(_mine, plans, lambda: False, bar)


def _merge(ask: _Ask, todo: Sequence[Start],
           got: Mapping[str, dict]) -> list[tuple[str, dict]]:  # fmt: skip
    """The layouts of every start, best first. Of those that differ only in where a line stands,
    by the width of an aisle or so, the best. Equal ones keep the starts' order."""
    every = [(name, x) for name, *_ in todo if name in got for x in got[name]["found"]]
    every.sort(key=lambda e: _order(ask.rules.goals, e[1]["goals"]))
    out, seen = [], set()
    for name, x in every:
        plan = x["plan"]
        k = json.dumps([name.partition(",")[0], len(plan["lines"]),
                        *(plan[part] for part in ("rows", "pods", "mdas"))])  # fmt: skip
        if k not in seen:
            seen.add(k)
            out.append((name, x))
    return out


# --- what is kept --------------------------------------------------------------------------


def _data(plan: PodPlan) -> dict:
    """A plan as numbers and names, but for what the request says already."""
    return {
        "spacing": asdict(plan.rows.spacing),
        "lines": [
            [x.y_mm, x.front, x.touched, *([x.cabinet_mm, x.band] if x.cabinet_mm else [])]
            for x in plan.rows.lines
        ],
        "rows": [[x.x_mm, x.cabinets, *([x.long_mm] if x.long_mm else [])] for x in plan.rows.rows],
        "pods": [[p.corridor, list(p.lines), *([p.block] if p.block else [])] for p in plan.pods],
        "mdas": [[m.letter, m.corridor, list(m.lines)] for m in plan.mdas],
        "cross_mm": list(plan.cross_mm),
        **({"mirrored": [plan.rows.lines_from_far, plan.rows.rows_from_far, plan.rows.mirror_of]}
           if plan.rows.lines_from_far or plan.rows.rows_from_far or plan.rows.mirror_of else {}),
    }  # fmt: skip


def _plan(ask: _Ask, start: str, x: dict) -> PodPlan:
    axis = start.removeprefix("rows along ")[0]
    sizes: Any = {k: tuple(v) if isinstance(v, list) else v for k, v in x["spacing"].items()}
    rows = RowPlan(Room.of(ask.room, axis), Spacing(**sizes),
                   tuple(Line(y, front, hit, tuple(own[0]) if own else None, *own[1:])
                         for y, front, hit, *own in x["lines"]),
                   tuple(Row(*v) for v in x["rows"]), *x.get("mirrored", ()))  # fmt: skip
    return PodPlan(rows, ask.racks, ask.trays,
                   tuple(Pod(n, m, tuple(at), *block)
                         for n, (m, at, *block) in enumerate(x["pods"], 1)),
                   tuple(Mda(a, m, tuple(at)) for a, m, at in x["mdas"]),
                   tuple(x["cross_mm"]))  # fmt: skip


class _Kept:
    """The results of one request in a folder, if there is one: a file named by the request's
    fingerprint, written whole as each start ends."""

    def __init__(self, folder: Path | None, ask: _Ask):
        # Which file a room was read from changes nothing that is found in it.
        room = replace(ask.room, building=None, mirrored_from="")
        asked = replace(ask, rules=RuleSet(ask.rules.digest), room=room)
        text = re.sub(r" at 0x[0-9a-f]+", "", repr((VERSION, __version__, asked)))
        # what says nothing new is left out, so that searches kept before still count
        for nothing in (", hinge='', opens=''", ", uses=(), access=''", ", under=False",
                        ", tier=()", ", upper=()", ", building=None, mirrored_from=''",
                        ", together=()", ", check_in=None", ", joints=()",
                        ", turned_deg=0.0", ", block=''", ", backbone_trays=1", ", beside=''",
                        ", over_rows=None", ", behind_mm=0", ", rear_door=()",
                        ", rear_door_kw=None", ", rear_door_rise_c=None", ", rear_door_mm=None",
                        ", rear_door_kg=None", ", building_rise_c=None",
                        ", template=None, template_keep='pods', template_bays=()"):  # fmt: skip
            text = text.replace(nothing, "")
        self.digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        self.path = folder / f"{self.digest}.json" if folder else None

    def read(self) -> dict[str, dict]:
        if not self.path or not self.path.exists():
            return {}
        try:
            d = json.loads(self.path.read_text("utf-8"))
            return d["starts"] if d["digest"] == self.digest else {}
        except (ValueError, KeyError, TypeError):
            raise RuleError(f"{self.path} is damaged: delete it, and the search starts "
                            "again.") from None  # fmt: skip

    def write(self, starts: Mapping[str, dict]) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"format": "ictdesign.layout-search", "schema": 1,
                           "digest": self.digest, "starts": starts}, indent=1)  # fmt: skip
        part = self.path.with_suffix(".part")
        part.write_text(text + "\n", "utf-8")
        part.replace(self.path)
