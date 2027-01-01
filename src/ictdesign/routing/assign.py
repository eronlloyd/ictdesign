"""Many cables at once: each routed in a stated order, through pathways with room for it.

``assign(graph, layout, requests)`` routes each ``Request`` (a named cable between two racks)
in turn, largest cross-section first (then by name), so the order is part of the answer and
never an accident of the input. Each cable may only take a run with room for it once the
cables before it are in:

* a tray (ladder, basket, solid…) within its fill limit (``pathways.tray.calculate``, by the
  ``standard`` given, or ``fill_limit_pct`` for a project's own limit), and within the
  stacking depth: the cables' cross-section spread over the tray's width at the packing
  fraction of ``data/routing_rules.toml`` (row ``stacking-depth``), no deeper than its limit;
* a conduit within its NEC Chapter 9 fill (``pathways.conduit.calculate``), its type and
  size from ``conduits``, else its product's, else EMT of the trade size nearest its width;
* J-hooks on a guide line within the count their size holds (``pathways.jhooks.holds``). Check
  the load on them afterwards, with ``pathways.jhooks.check_hooks``.

A run also costs more the fuller it is (its length times its fill, times
``congestion_factor``), so later cables spread across parallel pathways rather than all
taking the shortest.

**Rip-up and reroute.** The first pass is greedy: each cable is routed once, on the fill the
cables before it left, so a cable placed early can take room a later one needed. When that
pass leaves a cable out for want of room (its conflict holds ``fill`` or ``stacking-depth``),
negotiated congestion takes over for at most ``iterations`` rounds (8 by default; never a
wall-clock limit): every cable is routed again each round, a run with no room costing more
each round instead of being taken out, and every run left over its limit gains a history cost
of its length. A final pass then routes with hard limits and those history costs, and the
better of the two passes is kept (fewer cables left out, a bundle counting each of its cables,
then the tie order), so rip-up never does worse than the greedy pass. The stamp records the
iterations allowed, the rounds taken and the history costs. A route's ``cost`` includes the
congestion and history it paid. ``iterations=0`` gives the greedy pass alone, and
``routing.exact`` measures either against the best assignment there is.

**Bottlenecks.** Where the trays plainly can't hold the cables that must pass them, no round
can help. ``routing.bottleneck`` proves it where it can, by counting the cables that have no
way round some full runs against what those runs hold; once no more cables are left out than it
proves must be, negotiation is skipped. ``Assignment.bottlenecks`` names the runs, the cables
that need them and the cables they hold.

**Rules per cable.** Each ``Request`` is judged by its own ``listing`` (a plenum takes only
plenum-listed cables, an unlisted outside plant cable only so far inside), and a run never
carries cables of two ``segregation`` classes unless its pathway has a divider (row
``segregation``).

A cable no route can take is reported with an **irreducible conflicting rule set**: rules
(``segregation``, ``fill``, ``stacking-depth``, ``bend-radius`` or a hard rule's slug) that
together leave it no route, while dropping any one of them would give it one. It is found by
dropping rules one at a time, so it is irreducible but not always the smallest such set.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("F3")
>>> a = assign(build(f.layout), f.layout, f.requests, **f.options)
>>> [p.request.name for p in a.placed if p.route], [p.request.name for p in a.placed if not p.route]
(['C1', 'C2', 'C3', 'C4', 'C5', 'C6'], ['C7'])
>>> a.placed[-1].conflict
('fill',)
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine
from ..pathways import conduit as conduit_fill
from ..pathways import jhooks
from ..pathways import tray as tray_fill
from ..pathways.components import product
from ..spaces.floor import Layout, Pathway
from ..units import in_to_mm
from .bottleneck import Bottleneck, bottlenecks
from .graph import Edge, Graph, RoutingError, digest
from .rules import Finding, Rules, _length, rule_rows
from .search import Cost, Route, shortest

_TRAYS = {"": "ladder", "ladder": "ladder", "runway": "ladder", "channel": "ladder",
          "ventilated": "ladder", "wireway": "solid", "solid": "solid",
          "basket": "basket", "raceway": "raceway"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Request:
    """A cable to route: its ``name``, the racks it joins (``a``, ``b``, keys such as
    ``rack:A01``), the cable (a ``CableLine``, often one cable) and its slack at each end.
    ``listing`` is its NEC listing (``cmp``, ``cmr``, ``ofnp``, ``osp``…), judged by the rules
    for this cable alone ("" for the rules' default); ``segregation`` its class, if it has one:
    a run never carries cables of two classes unless its pathway has a divider;
    ``max_length_mm`` the longest it may be, slack included (a link's or a part's reach),
    kept inside the search (``shortest``)."""

    name: str
    a: str
    b: str
    cable: CableLine
    slack_mm: int = 0
    listing: str = ""
    segregation: str = ""
    max_length_mm: int | None = None


@dataclass(frozen=True, slots=True)
class Placed:
    """A request and what became of it: its ``route``, or None with the ``reason`` and the
    irreducible set of rules (``conflict``) that leaves it none."""

    request: Request
    route: Route | None
    reason: str = ""
    conflict: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Fill:
    """A run's fill once every cable is in: its component ``key``, its ``pathway``, the cables
    through it, its ``fill_pct`` against ``limit_pct`` and, for a tray, the stacking
    ``depth_mm``."""

    key: str
    pathway: str
    cables: tuple[str, ...]
    fill_pct: float
    limit_pct: float
    depth_mm: float | None = None


@dataclass(frozen=True)
class Assignment:
    """The cables in the ``order`` routed, each ``placed`` (in that order), each run's
    ``fills`` and a ``stamp`` of the whole. ``bottlenecks`` are the runs proven unable to hold
    the cables that must pass them, whatever the routing; empty when none was proven."""

    order: tuple[str, ...]
    placed: tuple[Placed, ...]
    fills: tuple[Fill, ...]
    stamp: str
    bottlenecks: tuple[Bottleneck, ...] = ()

    def route(self, name: str) -> Route | None:
        """The route of the cable ``name``."""
        return next(p.route for p in self.placed if p.request.name == name)


def _carrier(w: Pathway) -> str:
    """What a pathway is: its ``carrier``, else its product's ("" when it names neither)."""
    return w.carrier or (product(w.product).carrier if w.product else "")


def _conduit_of(layout: Layout, name: str, conduits: Mapping) -> tuple[str, int]:
    if name in conduits:
        return conduits[name]
    w = next(p for p in layout.pathways if p.name == name)
    if w.product and (prod := product(w.product)).conduit:
        return prod.conduit, prod.size
    size = min(conduit_fill.CONDUIT_SIZES, key=lambda s: (abs(s - w.width_mm), s))
    return "emt", size


def _hook_share(w: Pathway, lines: list[CableLine]) -> tuple[float, float, None]:
    """How much of a hook's count ``lines`` take, against all of it (``pathways.jhooks``)."""
    slug = product(w.product).slug if w.product else ""
    if slug in jhooks.open_supports():
        most = jhooks.holds_open(slug, lines)
    else:  # as ``jhooks.check_hooks`` takes its size
        size = min(jhooks.sizes_in(), key=lambda s: abs(in_to_mm(s) - w.width_mm))
        most = jhooks.holds(size, lines)
    return 100 * sum(x.count for x in lines) / most if most else math.inf, 100.0, None


class _Capacity:
    """Rules plus room: what ``shortest`` reads as ``rules`` for one cable, given the cables
    already in each run, with some of the rules switched ``off`` (for the conflict set). The
    cables in place don't change while one cable is routed, so what it makes of each edge is
    worked out once."""

    def __init__(self, base: Rules, assign: _State, line: CableLine, off: frozenset[str],
                 history: Mapping[str, int] | None = None, present: int = 0,
                 segregation: str = ""):  # fmt: skip
        self.base, self.state, self.line, self.off = base, assign, line, off
        self.segregation = segregation
        self.history, self.present = history or {}, present
        self.rows, self.barriers = base.rows, base.barriers
        self.plenums, self.cable_listing = base.plenums, base.cable_listing
        self._judged: dict[tuple[str, str, str], tuple[Finding, ...]] = {}
        self._extra: dict[tuple[str, str, str], Cost] = {}

    def judge(self, e: Edge) -> tuple[Finding, ...]:
        k = (e.key, e.a, e.b)
        if k not in self._judged:
            self._judged[k] = self._judge(e)
        return self._judged[k]

    def _judge(self, e: Edge) -> tuple[Finding, ...]:
        found = tuple(f for f in self.base.judge(e) if f.rule not in self.off)
        if e.kind == "run":
            rule, why = self.state.full(e, self.line, self.segregation)
            if why and rule not in self.off:
                if self.present:  # negotiating: a full run costs more, it is not taken out
                    over = e.length_mm * self.present
                    found += (Finding(rule, "penalty", e.key, why, self.state.source, over),)
                else:
                    found += (Finding(rule, "pruned", e.key, why, self.state.source),)
        return found

    def allows(self, e: Edge) -> bool:
        return not any(f.action == "pruned" for f in self.judge(e))

    def extra(self, e: Edge) -> Cost:
        k = (e.key, e.a, e.b)
        if k not in self._extra:
            self._extra[k] = self._extra_of(e)
        return self._extra[k]

    def _extra_of(self, e: Edge) -> Cost:
        found = self.judge(e)
        pen = sum(f.cost_mm for f in found if f.action == "penalty")
        cuts = sum(1 for f in found if f.action == "penetration")
        bad = sum(1 for f in found if f.action == "problem")
        busy = 0
        if e.kind == "run" and self.state.congestion_factor:
            busy = round(e.length_mm * self.state.fraction(e.key) * self.state.congestion_factor)
        if e.kind == "run":
            busy += self.history.get(e.key, 0)
        return Cost(violations=bad, cost_mm=pen + busy, penetrations=cuts)

    def pruned(self, graph: Graph) -> list[Finding]:
        return [f for e in graph.edges for f in self.judge(e) if f.action == "pruned"]

    def check(self, route) -> list[Finding]:
        return [f for f in self.base.check(route) if f.rule not in self.off]


def _count(lines: Sequence[CableLine]) -> tuple:
    """``lines``' cables by (label, diameter), in order."""
    got: dict[tuple[str, float], int] = {}
    for x in lines:
        got[x.label, x.od_mm] = got.get((x.label, x.od_mm), 0) + x.count
    return tuple(sorted(got.items()))


class _State:
    """The cables in each run so far, and how full that leaves it."""

    def __init__(self, layout: Layout, standard: str, fill_limit_pct: float | None,
                 conduits: Mapping, congestion_factor: float):  # fmt: skip
        self.layout, self.standard, self.limit = layout, standard, fill_limit_pct
        self.conduits, self.congestion_factor = conduits, congestion_factor
        self.lines: dict[str, list[CableLine]] = {}
        self.mixes: dict[str, dict[tuple[str, float], int]] = {}  # each run's cables by kind
        self.classes: dict[str, set[str]] = {}  # the segregation classes in each run
        self.pathway: dict[str, str] = {}
        row = rule_rows()["stacking-depth"]
        self.max_depth_mm, self.packing = _length(row, "depth"), row["packing"]
        self.source = tray_fill.STANDARDS[standard].reference
        self._measured: dict = {}
        self._ways: dict = {}
        for w in reversed(layout.pathways):  # so the first of a name wins
            self._ways[w.name] = w

    def _way(self, name: str):
        return self._ways.get(name)

    def tray(self, pathway: str, tier: int) -> str:
        """The name to measure one tray tier of a pathway by: the pathway's, or its own when the
        tray tier has a size of its own (``spaces.floor.Pathway.upper``)."""
        w = self._ways.get(pathway)
        if w is None or not w.upper:
            return pathway
        t = w.tray_tier(tier)
        self._ways.setdefault(t.name, t)
        return t.name

    def measure(self, pathway: str, lines: list[CableLine], mix: tuple | None = None):
        """(fill %, limit %, stacking depth or None) of ``lines`` in ``pathway``; None for a
        carrier with no fill rule here (free air). For J-hooks, the cables as a share of the
        count the hook holds. ``mix`` is the lines' cables by
        (label, diameter) when the caller has it (``_mix``), so it isn't counted again."""
        if mix is None:
            mix = _count(lines)
        if (pathway, mix) not in self._measured:
            self._measured[pathway, mix] = self._measure(pathway, lines)
        return self._measured[pathway, mix]

    def _mix(self, key: str, line: CableLine | None = None) -> tuple:
        """The cables in run ``key`` by (label, diameter), with ``line`` added: kept as the
        cables go in, so a check costs the kinds of cable, not every cable in the run."""
        got = dict(self.mixes.get(key, {}))
        if line is not None:
            k = (line.label, line.od_mm)
            got[k] = got.get(k, 0) + line.count
        return tuple(sorted(got.items()))

    def _measure(self, pathway: str, lines: list[CableLine]):
        w = self._way(pathway)
        if w is None or not lines:
            return None
        if _carrier(w) == "conduit":
            slug, size = _conduit_of(self.layout, pathway, self.conduits)
            c = conduit_fill.calculate(slug, size, lines)
            return c.fill_pct, c.limit_pct, None
        if _carrier(w) == "jhook":
            return _hook_share(w, lines)
        tray = _TRAYS.get(_carrier(w))
        if tray is None:
            return None
        r = tray_fill.calculate(self.standard, tray, w.width_mm, w.depth_mm, lines)
        depth = r.total_area_mm2 / (w.width_mm * self.packing)
        return r.fill_pct, self.limit if self.limit is not None else r.limit_pct, depth

    def full(self, e: Edge, line: CableLine, segregation: str = "") -> tuple[str, str]:
        """The rule (``segregation``, ``fill`` or ``stacking-depth``) ``line`` breaks in run
        ``e`` with the cables already there, and why (two empty strings when it fits)."""
        others = self.classes.get(e.key, set()) - {segregation}
        if segregation and others:
            w = self._way(e.pathway)
            if w is None or not w.divider:
                return "segregation", (
                    f"{e.key} carries {', '.join(sorted(others))} cables and "
                    f"no divider, so no {segregation} cable may join them."
                )
        mix = self._mix(e.key, line)
        if (e.pathway, mix) in self._measured:
            got = self._measured[e.pathway, mix]
        else:
            got = self.measure(e.pathway, [*self.lines.get(e.key, []), line], mix)
        if got is None:
            return "", ""
        fill, limit, depth = got
        if fill > limit:
            return "fill", f"{e.key} would be {fill:.6g}% full, over its {limit:g}% limit."
        if depth is not None and depth > self.max_depth_mm:
            message = (f"{e.key} would stack {depth:.0f} mm deep, over "
                       f"{self.max_depth_mm:.0f} mm (at {fill:.1f}% fill).")  # fmt: skip
            return "stacking-depth", message
        return "", ""

    def fraction(self, key: str) -> float:
        got = self.measure(self.pathway.get(key, ""), self.lines.get(key, []), self._mix(key))
        return 0.0 if got is None else got[0] / 100

    def add(self, route: Route, line: CableLine, segregation: str = "") -> None:
        for k in dict.fromkeys(e.key for e in route.edges if e.kind == "run"):
            self.lines.setdefault(k, []).append(line)
            mix = self.mixes.setdefault(k, {})
            mix[line.label, line.od_mm] = mix.get((line.label, line.od_mm), 0) + line.count
            if segregation:
                self.classes.setdefault(k, set()).add(segregation)
            self.pathway[k] = next(e.pathway for e in route.edges if e.key == k)


def assign(graph: Graph, layout: Layout, requests: Sequence[Request], *, rules: Rules | None = None,
           standard: str = "tia", fill_limit_pct: float | None = None,
           conduits: Mapping[str, tuple[str, int]] | None = None,
           congestion_factor: float = 1.0, iterations: int = 8) -> Assignment:  # fmt: skip
    """Route every request in turn, largest first, each through runs with room for it.

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    layout
        The layout it was built from.
    requests
        The cables to route; names must differ.
    rules
        The rules every route keeps (``routing.rules.Rules``); the layout's by default.
    standard
        The tray fill standard (``pathways.tray.STANDARDS``: ``tia`` or ``nec``).
    fill_limit_pct
        A project's own tray fill limit, in place of the standard's.
    conduits
        Each conduit pathway's type and metric size, by name (``("pvc80", 35)``), where its
        product doesn't say.
    congestion_factor
        How much a run's fill adds to its cost (times its length); 0 for none.
    iterations
        The most rounds of negotiated congestion before the final pass (rip-up and reroute);
        0 for the one greedy pass alone.

    Returns
    -------
    Assignment
        The assignment.

    Raises
    ------
    RoutingError
        Two requests have the same name.
    """
    names = [r.name for r in requests]
    if len(set(names)) < len(names):
        raise RoutingError("Two cables have the same name; give each its own.")
    rules = rules if rules is not None else Rules(layout)
    order = sorted(requests, key=lambda r: (-(r.cable.od_mm**2) * r.cable.count, r.name))
    setup = (layout, standard, fill_limit_pct, conduits or {}, congestion_factor)
    history: dict[str, int] = {}
    rounds = 0
    placed, state = _pass(graph, order, rules, setup, history)
    short, certain = _short(graph, placed, state)
    if iterations and _crowded(placed) > certain:
        # some cable found no room (not just no way): negotiate, route again with what that
        # taught, and keep whichever pass did better, so rip-up never does worse than greedy
        history, rounds = _negotiate(graph, order, rules, setup, iterations)
        if history:
            again = _pass(graph, order, rules, setup, history)
            if _score(again[0]) < _score(placed):
                placed, state = again
                short, _ = _short(graph, placed, state)
            else:
                history = {}
    fills = _fills(state, placed)
    stamp = digest({"graph": graph.stamp, "order": [r.name for r in order],
                    "routes": [p.route.stamp if p.route else p.reason for p in placed],
                    "standard": standard, "fill_limit_pct": fill_limit_pct,
                    "conduits": sorted((k, list(v)) for k, v in (conduits or {}).items()),
                    "congestion_factor": congestion_factor,
                    "iterations": iterations, "rounds": rounds,
                    "history": sorted(history.items())})  # fmt: skip
    return Assignment(tuple(r.name for r in order), tuple(placed), tuple(fills), stamp, short)


def _pass(graph: Graph, order: Sequence[Request], rules: Rules, setup: tuple,
          history: Mapping[str, int]) -> tuple[list[Placed], _State]:  # fmt: skip
    """One pass: each cable in ``order`` routed once, through runs with room for it, each run
    costing its ``history`` cost more (``setup``: layout, standard, fill limit, conduits,
    congestion factor, as ``_State`` takes them)."""
    state = _State(*setup)
    placed = []
    for req in order:
        mine = rules.for_listing(req.listing) if req.listing else rules
        cap = _Capacity(mine, state, req.cable, frozenset(), history, segregation=req.segregation)
        try:
            route = shortest(graph, req.a, req.b, slack_mm=req.slack_mm, cable=req.cable,
                             rules=cap, max_length_mm=req.max_length_mm)  # fmt: skip
        except RoutingError as e:
            placed.append(Placed(req, None, str(e), _conflict(graph, req, mine, state)))
            continue
        state.add(route, req.cable, req.segregation)
        placed.append(Placed(req, route))
    return placed, state


_ROOM = frozenset({"fill", "stacking-depth", "segregation"})  # the rules about room


def _crowded(placed: Sequence[Placed]) -> int:
    """The cables left out for want of room, a bundle counting each of its cables."""
    return sum(p.request.cable.count for p in placed if p.route is None and _ROOM & set(p.conflict))


def _short(graph: Graph, placed: Sequence[Placed],
           state: _State) -> tuple[tuple[Bottleneck, ...], int]:  # fmt: skip
    """The bottlenecks a pass met and the fewest cables any pass leaves out for want of room
    (``routing.bottleneck``); none when it left none out."""
    out = [p.request for p in placed if p.route is None and _ROOM & set(p.conflict)]
    if not out:
        return (), 0
    could = [p.request for p in placed if p.route is not None or _ROOM & set(p.conflict)]
    return bottlenecks(graph, could, out, state)


def _score(placed: Sequence[Placed]) -> tuple:
    """A pass's score, lower better: the cables left out (a bundle counts each of its cables),
    then the routes' costs summed part by part (the tie order)."""
    left = sum(p.request.cable.count for p in placed if p.route is None)
    return left, sum((p.route.cost for p in placed if p.route), Cost())


def _negotiate(graph: Graph, order: Sequence[Request], rules: Rules, setup: tuple,
               iterations: int) -> tuple[dict[str, int], int]:  # fmt: skip
    """Negotiated congestion: route every cable in ``order`` again each round, a full run
    costing more the later the round instead of being taken out, and after each round add to
    the history cost of every run left over its limit. Stops when a round leaves no run over
    its limit, when every cable takes the way it took the round before (the history no longer
    moves anything), or after ``iterations`` rounds. Returns each run's history cost (whole mm) and
    the rounds taken; the final pass then routes with hard limits and these costs."""
    history: dict[str, int] = {}
    last: list[tuple[str, ...] | None] = []
    for k in range(1, iterations + 1):
        state = _State(*setup)
        ways: list[tuple[str, ...] | None] = []
        for req in order:
            mine = rules.for_listing(req.listing) if req.listing else rules
            cap = _Capacity(mine, state, req.cable, frozenset(), history, present=k,
                            segregation=req.segregation)  # fmt: skip
            try:
                route = shortest(graph, req.a, req.b, slack_mm=req.slack_mm, cable=req.cable,
                                 rules=cap, max_length_mm=req.max_length_mm)  # fmt: skip
            except RoutingError:
                ways.append(None)
                continue
            state.add(route, req.cable, req.segregation)
            ways.append(route.nodes)
        if ways == last:
            return history, k  # every cable took the way it took last round: settled
        last = ways
        over = []
        for key in sorted(state.lines):
            got = state.measure(state.pathway[key], state.lines[key], state._mix(key))
            if got is None:
                continue
            fill, limit, depth = got
            if fill > limit or (depth is not None and depth > state.max_depth_mm):
                over.append(key)
        if not over:
            return history, k
        length: dict[str, int] = {}  # each run's whole length: drops split it into pieces
        for e in graph.edges:
            if e.kind == "run":
                length[e.key] = length.get(e.key, 0) + e.length_mm
        for key in over:
            history[key] = history.get(key, 0) + length[key]
    return history, iterations


def _fills(state: _State, placed: Sequence[Placed]) -> list[Fill]:
    """Each run's fill once every placed cable is in, in key order."""
    fills = []
    for key in sorted(state.lines):
        got = state.measure(state.pathway[key], state.lines[key], state._mix(key))
        if got is None:
            continue
        who = tuple(p.request.name for p in placed if p.route and key in p.route.keys)
        fills.append(Fill(key, state.pathway[key], who, round(got[0], 2), got[1],
                          None if got[2] is None else round(got[2], 1)))  # fmt: skip
    return fills


def _conflict(graph: Graph, req: Request, rules: Rules, state: _State) -> tuple[str, ...]:
    """An irreducible set of rules that leaves ``req`` no route: start from every rule that took
    an edge out (and the bend radius), and drop each in turn that is not needed for that. Every
    rule left is needed; another set may be smaller (finding the smallest is a harder search)."""

    def routes(on: set[str]) -> bool:
        off = frozenset(everything - on)
        cap = _Capacity(rules, state, req.cable, off, segregation=req.segregation)
        need = None if "bend-radius" in on else -1.0
        limit = req.max_length_mm if "length" in on else None
        try:
            if need is None:
                shortest(graph, req.a, req.b, slack_mm=req.slack_mm, cable=req.cable, rules=cap,
                         max_length_mm=limit)  # fmt: skip
            else:
                shortest(graph, req.a, req.b, slack_mm=req.slack_mm, bend_radius_mm=0.0,
                         rules=cap, max_length_mm=limit)  # fmt: skip
        except RoutingError:
            return False
        return True

    everything = {
        "segregation",
        "fill",
        "stacking-depth",
        "bend-radius",
        *(("length",) if req.max_length_mm is not None else ()),
        *(f.rule for e in graph.edges for f in rules.judge(e) if f.action == "pruned"),
    }
    if not routes(set()):
        return ()  # no route at all, whatever the rules: not a conflict of rules
    keep = set(everything)
    for r in sorted(everything):
        if not routes(keep - {r}):
            keep.discard(r)
    return tuple(sorted(keep))


__all__ = ["Assignment", "Fill", "Placed", "Request", "assign"]
