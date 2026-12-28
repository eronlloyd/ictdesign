"""Tray branches: how full each tray is as cables spread out from one start point.

``routing.assign`` says which runs every cable takes. ``branches`` reads that from one rack
outward: the cables that start there leave in one or more trays, and each place some of them
turn onto another tray starts a **branch**. A branch follows one tray one way, from where the
cables come onto it to where the last of them leaves:

* **Flows.** Cables of different types are tracked separately. Each is a **flow**, named by its
  cable's label unless ``flow`` says otherwise, with its own count, cross-section and share of
  the fill in every step, every branch and every drop.
* **Steps.** Between each place a cable joins or leaves, the tray's fill and stacking depth
  (measured as ``routing.assign`` measures them) against its limit. Cables in the tray that do
  not come from the start point count toward the fill, and are reported apart (``others``).
  ``assign`` judges a whole section of tray by every cable that touches it, so where cables
  leave part way along one, a step is less full than the ``Fill`` of its section.
* **Tray tiers.** Trays may be stacked, one tier over another (``tiers``), with each request in
  one of them (``tier``), as ``routing.tray_study`` does to try more or less tray along a
  route. Every step then has a ``TrayTier`` for each, judged on its own; the step's own fill is
  over all of them together, and its status the worst of them.
* **Exits.** Where cables leave the branch: a drop to a rack, or another branch.

Distances are along the cable from the start rack, its drop included and its slack left out.
A cable that reaches the same tray by two ways makes two branches of it, each with the other's
cables among its ``others``, so the fill is the tray's own in both.

``branch_views`` draws the result: over the floor plan, or unrolled by distance.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> from ictdesign.routing.catalog import hall
>>> lay = hall(2, 3)
>>> cat, fiber = CableLine.of("cat6a", 24), CableLine.custom(3.0, 12, label="MPO-12 cord")
>>> ends = ("R001", "R002", "R100", "R101")
>>> reqs = [Request(f"C-{k}", "rack:R000", f"rack:{k}", cat) for k in ends]
>>> reqs += [Request(f"F-{k}", "rack:R000", f"rack:{k}", fiber) for k in ends]
>>> tree = branches(assign(build(lay), lay, reqs), lay, "R000")
>>> for b in tree.branches:
...     print(b.number, b.parent, b.pathway, b.count, f"{b.steps[0].fill_pct:.1f}%")
1 None Row 0 72 7.9%
2 None Row 0 72 7.9%
3 1 Spine 72 7.9%
4 3 Row 1 72 7.9%
>>> [(s.flow, s.count) for s in tree.branch(4).shares]
[('Cat 6A UTP', 48), ('MPO-12 cord', 24)]
>>> [(x.to, x.count) for x in tree.branch(4).exits]
[('rack:R100', 36), ('rack:R101', 36)]
"""

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..pathways import grips
from ..pathways.tray import STANDARDS
from ..spaces.floor import Layout
from ..spaces.keys import find_rack, rack_key, rack_name
from .assign import Assignment, Request, _carrier, _State
from .graph import Edge, RoutingError

STATUSES = ("ok", "dense", "over")
"""A step's state: within the fill kept for the initial installation, past it, or over the
fill limit or the stacking depth."""


def flow_of(request: Request) -> str:
    """The flow a request's cables belong to by default: their cable's label."""
    return request.cable.label


@dataclass(frozen=True, slots=True)
class Share:
    """One flow's part of a step, a branch or an exit: its ``flow``, how many cables
    (``count``), their cross-section ``area_mm2``, and the ``fill_pct`` of the tray they take."""

    flow: str
    count: int
    area_mm2: float
    fill_pct: float


@dataclass(frozen=True, slots=True)
class TrayTier:
    """One tray of a stack along a step: its ``number`` (1 the lowest), the ``shares`` of each
    flow in it, the ``others`` and their ``other_pct``, its own ``fill_pct``, stacking
    ``depth_mm`` and ``status``, and its own ``limit_pct``: lower than the standard's where a
    pulled assembly's grip must pass (``end_limit_pct``). ``size_mm`` is its width and depth where
    they aren't those of the tray at the bottom."""

    number: int
    shares: tuple[Share, ...]
    others: int
    other_pct: float
    fill_pct: float
    depth_mm: float | None
    status: str
    limit_pct: float = 0.0
    size_mm: tuple[float, float] | None = None


def _rank(tier) -> tuple[int, float]:
    """How bad a tray tier is: one over a limit lowered for a grip is worse than a fuller one
    within its own."""
    return STATUSES.index(tier.status), tier.fill_pct


@dataclass(frozen=True, slots=True)
class Step:
    """A stretch of a branch that the same cables run along, from ``start_mm`` to ``end_mm``
    from the start rack: the ``shares`` of each flow, the ``others`` (cables there that do not
    come from the start) and their ``other_pct``, and the tray's whole ``fill_pct`` against
    its ``limit_pct`` and the ``target_pct`` kept for the initial installation (None where the
    standard has none). ``depth_mm`` is how deep the cables stack (None in a conduit). Where the
    tray is stacked, the percentages are over all its ``tiers`` together, the depth is the
    deepest of them and the ``status`` the worst."""

    start_mm: int
    end_mm: int
    shares: tuple[Share, ...]
    others: int
    other_pct: float
    fill_pct: float
    limit_pct: float
    target_pct: float | None
    depth_mm: float | None
    status: str
    tiers: tuple[TrayTier, ...] = ()

    @property
    def count(self) -> int:
        """The cables from the start rack here."""
        return sum(s.count for s in self.shares)

    @property
    def fullest(self) -> TrayTier:
        """The tray tier of the worst status, the fullest of those, the lowest of equals."""
        return max(self.tiers, key=lambda v: (*_rank(v), -v.number))


@dataclass(frozen=True, slots=True)
class Exit:
    """Where cables leave a branch: ``to`` a rack (its key) or a ``branch`` (its number), at
    ``at_mm`` from the start rack, with the ``shares`` of each flow that goes."""

    to: str
    branch: int | None
    at_mm: int
    shares: tuple[Share, ...]

    @property
    def count(self) -> int:
        """The cables that leave here."""
        return sum(s.count for s in self.shares)


@dataclass(frozen=True, slots=True)
class Branch:
    """One tray followed one way from where cables come onto it: its ``number`` (in order of
    distance from the start), the ``parent`` branch it leaves (None from the start rack), the
    ``pathway``, the way it goes (``heading``: ``north`` is up the plan), the tray's
    ``width_mm`` and ``depth_mm``, its ``steps`` and its ``exits`` in order."""

    number: int
    parent: int | None
    pathway: str
    heading: str
    width_mm: float
    depth_mm: float
    steps: tuple[Step, ...]
    exits: tuple[Exit, ...]
    _cables: tuple["_Cable", ...] = field(repr=False, compare=False, default=())
    _edges: tuple[tuple[Edge, str, int], ...] = field(repr=False, compare=False, default=())

    @property
    def start_mm(self) -> int:
        """How far from the start rack the branch begins, along the cable."""
        return self.steps[0].start_mm

    @property
    def end_mm(self) -> int:
        """How far from the start rack its last cable leaves."""
        return self.steps[-1].end_mm

    @property
    def shares(self) -> tuple[Share, ...]:
        """Each flow where the branch starts."""
        return self.steps[0].shares

    @property
    def count(self) -> int:
        """The cables from the start rack where the branch starts."""
        return self.steps[0].count

    @property
    def densest(self) -> Step:
        """The step whose ``fullest`` tray tier is worst, the first of equals."""
        return max(self.steps, key=lambda s: (*_rank(s.fullest), -s.start_mm))

    @property
    def tiers(self) -> int:
        """How many tray tiers it has, one over another."""
        return len(self.steps[0].tiers)


@dataclass(frozen=True, slots=True)
class Branches:
    """Every branch from ``start`` (a rack's key), in order of distance, the ``flows`` in them
    (the largest cross-section first), and the names of the cables ``unplaced`` that belong to
    the start rack but found no route, and the ``rule`` the fill is judged by."""

    start: str
    flows: tuple[str, ...]
    branches: tuple[Branch, ...]
    unplaced: tuple[str, ...] = ()
    rule: str = ""
    _loads: dict = field(repr=False, compare=False, default_factory=dict)
    _names: dict = field(repr=False, compare=False, default_factory=dict)

    def name(self, rack: str) -> str:
        """What the rack with this key is called."""
        return self._names.get(rack, rack.removeprefix("rack:"))

    def branch(self, number: int) -> Branch:
        """The branch of that number."""
        for b in self.branches:
            if b.number == number:
                return b
        raise RoutingError(f"There is no branch {number}; they run 1 to {len(self.branches)}.")

    def split(self, number: int) -> tuple[float, float] | None:
        """The parent tray's fill just before and just after branch ``number`` leaves it, in
        percent (0 after when nothing carries on); None for a branch from the start rack."""
        b = self.branch(number)
        if b.parent is None:
            return None
        parent = self.branch(b.parent)
        at = next(x.at_mm for x in parent.exits if x.branch == number)
        before = next(s for s in parent.steps if s.start_mm < at <= s.end_mm)
        after = next((s for s in parent.steps if s.start_mm >= at), None)
        return before.fill_pct, after.fill_pct if after else 0.0

    def rows(self) -> list[dict]:
        """A row for each flow in each tray tier where each branch starts, ready for a table or a
        spreadsheet: the flow's own count, cross-section and fill, then that whole tray's."""
        out = []
        for b in self.branches:
            s, d = b.steps[0], b.densest
            for v in s.tiers:
                for x in v.shares:
                    out.append({
                        "branch": b.number, "from": b.parent, "pathway": b.pathway,
                        "tray_tier": v.number, "at_m": round(s.start_mm / 1000, 2),
                        "flow": x.flow, "cables": x.count, "area_mm2": round(x.area_mm2),
                        "flow_fill_pct": x.fill_pct, "other_cables": v.others,
                        "tray_fill_pct": v.fill_pct, "target_pct": s.target_pct,
                        "limit_pct": v.limit_pct, "stack_mm": v.depth_mm,
                        "densest_pct": d.fullest.fill_pct,
                        "densest_at_m": round(d.start_mm / 1000, 2), "status": worst(b),
                    })  # fmt: skip
        return out


def worst(branch: Branch) -> str:
    """The worst status of any step of ``branch``."""
    return max((s.status for s in branch.steps), key=STATUSES.index)


@dataclass(slots=True)
class _Cable:
    """A request walked outward from the start: its flow, its edges as (edge, node it comes
    from), the stretches of tray it takes as (first, last) indexes into them, and the tray tier
    it lies in."""

    request: Request
    flow: str
    far: str
    edges: list
    runs: list
    tier: int = 1


def _walk(request: Request, route, start: str, flow: str, tier: int) -> _Cable:
    here, edges = route.a, []
    for e in route.edges:
        edges.append((e, here))
        here = e.other(here)
    far = route.b
    if route.a != start:
        edges = [(e, e.other(n)) for e, n in reversed(edges)]
        far = route.a
    runs: list[list[int]] = []
    for i, (e, _) in enumerate(edges):
        if e.kind != "run":
            continue
        if runs and edges[runs[-1][1]][0].pathway == e.pathway:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return _Cable(request, flow, far, edges, runs, tier)


def _key(e: Edge) -> tuple[str, str, str]:
    return e.a, e.b, e.key


def branches(assignment: Assignment, layout: Layout, start: str, *,
             flow: Callable[[Request], str] = flow_of, standard: str = "tia",
             fill_limit_pct: float | None = None, conduits: Any = None,
             tier: Callable[[Request], int] | None = None,
             tiers: Mapping[str, int] | None = None,
             grip_od_mm: Callable[[Request], float | None] | None = None) -> Branches:  # fmt: skip
    """Follow every cable of ``start`` outward and measure each tray at each branch.

    Parameters
    ----------
    assignment
        The cables assigned (``routing.assign``), all of them: those that do not touch the
        start still take room in its trays.
    layout
        The layout they were routed through.
    start
        The rack to start from, by key (``rack:MDA``) or by the name in it (``MDA``).
    flow
        The flow each request belongs to; its cable's label by default. Cables of one flow
        are counted together, so name flows by cable type, by service or by any other split.
    standard
        The tray fill standard, as ``assign`` was given it.
    fill_limit_pct
        A project's own fill limit, as ``assign`` was given it.
    conduits
        Each conduit's type and size, as ``assign`` was given them.
    tier
        The tray tier each request lies in, 1 the lowest; all in tray tier 1 by default.
    tiers
        How many tray tiers each pathway has, by name; one where it is not named.
    grip_od_mm
        The diameter of the pulling grip round each request's connectors, where it is pulled
        in and not laid in from above: it lowers the limit of every tray it is pulled through
        (``end_limit_pct``). None by default, for every cable laid in.

    Returns
    -------
    Branches
        The branches, in order of distance from the start.

    Raises
    ------
    RoutingError
        No cable placed starts or ends at ``start``, or one lies in a tray tier its pathway
        does not have.
    """
    start = find_rack(layout, start)
    state = _State(layout, standard, fill_limit_pct, conduits or {}, 0.0)
    target = STANDARDS[standard].target
    loads: dict[tuple, list[Request]] = {}
    mine, unplaced = [], []
    for p in assignment.placed:
        if p.route is None:
            if start in (p.request.a, p.request.b):
                unplaced.append(p.request.name)
            continue
        for e in {_key(e): e for e in p.route.edges if e.kind == "run"}.values():
            n = tier(p.request) if tier else 1
            if not 1 <= n <= (tiers or {}).get(e.pathway, 1):
                raise RoutingError(f"{p.request.name} is in tray tier {n} of {e.pathway}, which "
                                   f"has {(tiers or {}).get(e.pathway, 1)}.")  # fmt: skip
            loads.setdefault(_key(e), []).append(p.request)
        if start in (p.route.a, p.route.b):
            mine.append(_walk(p.request, p.route, start, flow(p.request),
                              tier(p.request) if tier else 1))  # fmt: skip
    if not mine:
        raise RoutingError(f"No routed cable starts or ends at {start}.")

    mine = [c for c in mine if c.runs]  # a cable that takes no run is on no tray
    if not mine:
        raise RoutingError(f"No cable of {start} runs in a tray.")

    # the tree: a branch for each tray come onto, keyed by the way there
    made: dict[tuple, dict] = {}
    for c in mine:
        way: tuple = ()
        for i, j in c.runs:
            e, here = c.edges[i]
            up, way = way, (*way, (e.pathway, here, e.other(here)))
            b = made.setdefault(way, {"up": up, "cables": [], "edges": [], "pathway": e.pathway})
            b["cables"].append((c, i, j))
            if j - i + 1 > len(b["edges"]):
                before = sum(x.length_mm for x, _ in c.edges[:i])
                b["edges"] = []
                for x, n in c.edges[i : j + 1]:
                    b["edges"].append((x, n, before))
                    before += x.length_mm

    area: dict[str, float] = {}
    for c in mine:
        area[c.flow] = area.get(c.flow, 0.0) + c.request.cable.area_total_mm2
    flows = tuple(sorted(area, key=lambda f: (-area[f], f)))
    order = sorted(made, key=lambda w: (made[w]["edges"][0][2], len(w), w))
    number = {w: n for n, w in enumerate(order, 1)}
    on = tier or (lambda _: 1)
    out = [_branch(number, w, made, flows, loads, state, target, layout, on, tiers or {},
                   grip_od_mm or (lambda _: None))
           for w in order]  # fmt: skip
    rule = STANDARDS[standard].label if fill_limit_pct is None else "The project's own fill limit"
    return Branches(start, flows, tuple(out), tuple(sorted(unplaced)), rule, loads,
                    {rack_key(layout, p): rack_name(layout, p) for p in layout.racks})  # fmt: skip


def _shares(cables, flows, per_mm2: float) -> tuple[Share, ...]:
    """The cables gathered by flow, ``per_mm2`` percent of fill to each mm²."""
    out = []
    for f in flows:
        lines = [c.request.cable for c in cables if c.flow == f]
        if lines:
            a = sum(x.area_total_mm2 for x in lines)
            out.append(Share(f, sum(x.count for x in lines), round(a, 1), round(a * per_mm2, 2)))
    return tuple(out)


def end_limit_pct(width_mm: float, depth_mm: float, grip_od_mm: float, *,
                  conduit: bool = False) -> float:  # fmt: skip
    """The most fill, in percent, that still lets an assembly's connectorized end be pulled
    through in a grip ``grip_od_mm`` wide: over the cables already in a tray
    (``pathways.grips.pulled_fill``), or beside them in a conduit (``sleeve_fill``). 0 when
    the grip cannot pass at all. A model from published grips and ducts, not a standard's rule.

    >>> round(end_limit_pct(304.8, 101.6, 50.8), 1), round(end_limit_pct(304.8, 152.4, 50.8), 1)
    (16.7, 27.8)
    """
    if conduit:
        return 100 * grips.sleeve_fill(width_mm, grip_od_mm)
    if grips.CLEARANCE_RATIO * grip_od_mm > width_mm:
        return 0.0
    return 100 * grips.pulled_fill(depth_mm, grip_od_mm)


def _judge(
    state, pathway: str, lines, target, grip_od_mm: float | None = None
) -> tuple[float, float, float | None, float | None, str]:
    """(fill %, limit %, target %, stacking depth, status) of ``lines`` in one tray,
    the limit no more than lets the widest grip pulled in (``grip_od_mm``) through."""
    fill, limit, depth = state.measure(pathway, lines) or (0.0, 0.0, None)
    if grip_od_mm and limit:
        w = state._way(pathway)
        limit = min(limit, end_limit_pct(w.width_mm, w.depth_mm, grip_od_mm,
                                         conduit=_carrier(w) == "conduit"))  # fmt: skip
    goal = target * 100 if target and depth is not None else None
    deep = depth is not None and depth > state.max_depth_mm
    status = ("over" if fill > limit or deep
              else "dense" if goal is not None and fill > goal else "ok")  # fmt: skip
    return fill, limit, goal, depth, status


def _branch(number, way, made, flows, loads, state, target, layout, on, stacks, grip) -> Branch:
    b = made[way]
    stack = stacks.get(b["pathway"], 1)
    w = next(p for p in layout.pathways if p.name == b["pathway"])
    trays = [w.tray_tier(n) for n in range(1, stack + 1)]
    sizes = [None if t is w else (t.width_mm, t.depth_mm) for t in trays]
    # what a tray tier's fill counts for in the whole stack's: an equal part, or by its area
    whole = sum(t.width_mm * t.depth_mm for t in trays)
    parts = [t.width_mm * t.depth_mm / whole if w.upper else 1 / stack for t in trays]
    edges = b["edges"]
    runs = [(k, e, at) for k, (e, _, at) in enumerate(edges) if e.kind == "run"]
    steps: list[Step] = []
    last = None
    rate = 0.0
    for n, (k, e, at) in enumerate(runs):
        here = [c for c, i, j in b["cables"] if j - i >= k]
        names = {c.request.name for c in here}
        others = [r for r in loads[_key(e)] if r.name not in names]
        end = runs[n + 1][2] if n + 1 < len(runs) else at + e.length_mm
        now = (names, {r.name for r in others})
        if now == last:  # the same cables: the same step, over a splice or round a corner
            steps[-1] = _until(steps[-1], end)
            continue
        last = now
        judged, got = [], []
        for n_tier in range(1, stack + 1):
            mine = [c for c in here if on(c.request) == n_tier]
            rest = [r for r in others if on(r) == n_tier]
            lines = [c.request.cable for c in mine] + [r.cable for r in rest]
            if not lines:
                got.append(TrayTier(n_tier, (), 0, 0.0, 0.0, 0.0, "ok",
                                    size_mm=sizes[n_tier - 1]))  # fmt: skip
                continue
            tray = state.tray(b["pathway"], n_tier)
            _, limit, *_ = _judge(state, tray, lines, target)
            wide = max((grip(r) or 0.0 for r in [*(c.request for c in mine), *rest]), default=0.0)
            fill, own, goal, depth, status = _judge(state, tray, lines, target, wide)
            each = fill / sum(x.area_total_mm2 for x in lines)
            judged.append((fill, limit, goal, depth, each, parts[n_tier - 1]))
            got.append(TrayTier(
                n_tier, _shares(mine, flows, each), sum(r.cable.count for r in rest),
                round(sum(r.cable.area_total_mm2 for r in rest) * each, 2), round(fill, 2),
                None if depth is None else round(depth, 1), status, round(own, 2),
                sizes[n_tier - 1]))  # fmt: skip
        fill = (sum(j[0] * j[5] for j in judged) if w.upper
                else sum(j[0] for j in judged) / stack)  # fmt: skip
        _, limit, goal, depth, each, part = max(judged, key=lambda j: j[0])
        rate = each * part if w.upper else each / stack
        other = sum(r.cable.area_total_mm2 for r in others)
        steps.append(Step(at, end, _shares(here, flows, rate), sum(r.cable.count for r in others),
                          round(other * rate, 2), round(fill, 2), limit, goal,
                          None if depth is None else round(depth, 1),
                          max((v.status for v in got), key=STATUSES.index),
                          tuple(got)))  # fmt: skip
    ends: dict[tuple, list] = {}
    for c, i, j in b["cables"]:
        n = next(k for k, r in enumerate(c.runs) if r[0] == i)
        if n + 1 < len(c.runs):
            e, here = c.edges[c.runs[n + 1][0]]
            child = number[(*way, (e.pathway, here, e.other(here)))]
            to = (e.pathway, child)
        else:
            to = (c.far, None)
        ends.setdefault((j - i, to), []).append(c)
    exits = []
    for (k, (name, child)), cs in ends.items():
        e, _, at = edges[k]
        exits.append(Exit(name, child, at + e.length_mm, _shares(cs, flows, rate)))
    exits.sort(key=lambda x: (x.at_mm, x.branch or 0, x.to))
    return Branch(number[way], number.get(b["up"]), b["pathway"], _heading(edges),
                  w.width_mm, w.depth_mm,
                  tuple(steps), tuple(exits), tuple(c for c, _, _ in b["cables"]),
                  tuple(edges))  # fmt: skip


def _heading(edges) -> str:
    """The way the first run of ``edges`` that goes anywhere in plan goes, to the nearest
    quarter."""
    for e, here, _ in edges:
        pts = e.points if e.a == here else e.points[::-1]
        for p, q in itertools.pairwise(pts):
            dx, dy = q[0] - p[0], q[1] - p[1]
            if abs(dx) >= abs(dy) and dx:
                return "east" if dx > 0 else "west"
            if dy:
                return "south" if dy > 0 else "north"
    return ""


def _until(s: Step, end_mm: int) -> Step:
    return Step(s.start_mm, end_mm, s.shares, s.others, s.other_pct, s.fill_pct, s.limit_pct,
                s.target_pct, s.depth_mm, s.status, s.tiers)  # fmt: skip


__all__ = ["STATUSES", "Branch", "Branches", "Exit", "TrayTier",
           "Share", "Step", "branches", "end_limit_pct", "flow_of", "worst"]  # fmt: skip
