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
  size from ``conduits`` or, by default, EMT of the trade size nearest its width.

A run also costs more the fuller it is (its length times its fill, times
``congestion_factor``), so later cables spread across parallel pathways rather than all
taking the shortest. This is one greedy pass: each cable is routed once, on the fill the
cables before it left, and never moved again (no rip-up and re-route, as negotiated
congestion does over many passes). A cable placed early can therefore take room a later
one needed. With ``congestion_factor=0`` a cable takes the shortest run with room.

A cable no route can take is reported with an **irreducible conflicting rule set**: rules
(``fill``, ``stacking-depth``, ``bend-radius`` or a hard rule's slug) that together leave
it no route, while dropping any one of them would give it one. It is found by dropping rules
one at a time, so it is irreducible but not always the smallest such set.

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

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine
from ..pathways import conduit as conduit_fill
from ..pathways import tray as tray_fill
from ..spaces.floor import Layout
from .graph import Edge, Graph, RoutingError, digest
from .rules import Finding, Rules, _length, rule_rows
from .search import Cost, Route, shortest

_TRAYS = {"": "ladder", "ladder": "ladder", "runway": "ladder", "channel": "ladder",
          "ventilated": "ladder", "wireway": "solid", "solid": "solid",
          "basket": "basket"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Request:
    """A cable to route: its ``name``, the racks it joins (``a``, ``b``, keys such as
    ``rack:A01``), the cable (a ``CableLine``, often one cable) and its slack at each end."""

    name: str
    a: str
    b: str
    cable: CableLine
    slack_mm: int = 0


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
    ``fills`` and a ``stamp`` of the whole."""

    order: tuple[str, ...]
    placed: tuple[Placed, ...]
    fills: tuple[Fill, ...]
    stamp: str

    def route(self, name: str) -> Route | None:
        """The route of the cable ``name``."""
        return next(p.route for p in self.placed if p.request.name == name)


def _conduit_of(layout: Layout, name: str, conduits: Mapping) -> tuple[str, int]:
    if name in conduits:
        return conduits[name]
    w = next(p for p in layout.pathways if p.name == name)
    size = min(conduit_fill.CONDUIT_SIZES, key=lambda s: (abs(s - w.width_mm), s))
    return "emt", size


class _Capacity:
    """Rules plus room: what ``shortest`` reads as ``rules`` for one cable, given the cables
    already in each run, with some of the rules switched ``off`` (for the conflict set). The
    cables in place don't change while one cable is routed, so what it makes of each edge is
    worked out once."""

    def __init__(self, base: Rules, assign: _State, line: CableLine, off: frozenset[str]):
        self.base, self.state, self.line, self.off = base, assign, line, off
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
            rule, why = self.state.full(e, self.line)
            if why and rule not in self.off:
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
        return Cost(violations=bad, cost_mm=pen + busy, penetrations=cuts)

    def pruned(self, graph: Graph) -> list[Finding]:
        return [f for e in graph.edges for f in self.judge(e) if f.action == "pruned"]

    def check(self, route) -> list[Finding]:
        return [f for f in self.base.check(route) if f.rule not in self.off]


class _State:
    """The cables in each run so far, and how full that leaves it."""

    def __init__(self, layout: Layout, standard: str, fill_limit_pct: float | None,
                 conduits: Mapping, congestion_factor: float):  # fmt: skip
        self.layout, self.standard, self.limit = layout, standard, fill_limit_pct
        self.conduits, self.congestion_factor = conduits, congestion_factor
        self.lines: dict[str, list[CableLine]] = {}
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

    def measure(self, pathway: str, lines: list[CableLine]):
        """(fill %, limit %, stacking depth or None) of ``lines`` in ``pathway``; None for a
        carrier with no fill rule here (J-hooks, free air)."""
        mix = tuple(sorted(Counter((x.label, x.od_mm) for x in lines for _ in range(x.count))
                           .items()))  # fmt: skip
        if (pathway, mix) not in self._measured:
            self._measured[pathway, mix] = self._measure(pathway, lines)
        return self._measured[pathway, mix]

    def _measure(self, pathway: str, lines: list[CableLine]):
        w = self._way(pathway)
        if w is None or not lines:
            return None
        if w.carrier == "conduit":
            slug, size = _conduit_of(self.layout, pathway, self.conduits)
            c = conduit_fill.calculate(slug, size, lines)
            return c.fill_pct, c.limit_pct, None
        tray = _TRAYS.get(w.carrier)
        if tray is None:
            return None
        r = tray_fill.calculate(self.standard, tray, w.width_mm, w.depth_mm, lines)
        depth = r.total_area_mm2 / (w.width_mm * self.packing)
        return r.fill_pct, self.limit if self.limit is not None else r.limit_pct, depth

    def full(self, e: Edge, line: CableLine) -> tuple[str, str]:
        """The rule (``fill`` or ``stacking-depth``) ``line`` breaks in run ``e`` with the
        cables already there, and why (two empty strings when it fits)."""
        got = self.measure(e.pathway, [*self.lines.get(e.key, []), line])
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
        got = self.measure(self.pathway.get(key, ""), self.lines.get(key, []))
        return 0.0 if got is None else got[0] / 100

    def add(self, route: Route, line: CableLine) -> None:
        for k in dict.fromkeys(e.key for e in route.edges if e.kind == "run"):
            self.lines.setdefault(k, []).append(line)
            self.pathway[k] = next(e.pathway for e in route.edges if e.key == k)


def assign(graph: Graph, layout: Layout, requests: Sequence[Request], *, rules: Rules | None = None,
           standard: str = "tia", fill_limit_pct: float | None = None,
           conduits: Mapping[str, tuple[str, int]] | None = None,
           congestion_factor: float = 1.0) -> Assignment:  # fmt: skip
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
        Each conduit pathway's type and metric size, by name (``("pvc80", 35)``).
    congestion_factor
        How much a run's fill adds to its cost (times its length); 0 for none.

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
    state = _State(layout, standard, fill_limit_pct, conduits or {}, congestion_factor)
    order = sorted(requests, key=lambda r: (-(r.cable.od_mm**2) * r.cable.count, r.name))
    placed = []
    for req in order:
        cap = _Capacity(rules, state, req.cable, frozenset())
        try:
            route = shortest(graph, req.a, req.b, slack_mm=req.slack_mm, cable=req.cable,
                             rules=cap)  # fmt: skip
        except RoutingError as e:
            placed.append(Placed(req, None, str(e), _conflict(graph, req, rules, state)))
            continue
        state.add(route, req.cable)
        placed.append(Placed(req, route))
    fills = _fills(state, placed)
    stamp = digest({"graph": graph.stamp, "order": [r.name for r in order],
                    "routes": [p.route.stamp if p.route else p.reason for p in placed],
                    "standard": standard, "fill_limit_pct": fill_limit_pct,
                    "conduits": sorted((k, list(v)) for k, v in (conduits or {}).items()),
                    "congestion_factor": congestion_factor})  # fmt: skip
    return Assignment(tuple(r.name for r in order), tuple(placed), tuple(fills), stamp)


def _fills(state: _State, placed: Sequence[Placed]) -> list[Fill]:
    """Each run's fill once every placed cable is in, in key order."""
    fills = []
    for key in sorted(state.lines):
        got = state.measure(state.pathway[key], state.lines[key])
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
        cap = _Capacity(rules, state, req.cable, off)
        need = None if "bend-radius" in on else -1.0
        try:
            if need is None:
                shortest(graph, req.a, req.b, cable=req.cable, rules=cap)
            else:
                shortest(graph, req.a, req.b, bend_radius_mm=0.0, rules=cap)
        except RoutingError:
            return False
        return True

    everything = {
        "fill",
        "stacking-depth",
        "bend-radius",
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
