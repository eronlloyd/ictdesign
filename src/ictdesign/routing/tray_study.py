"""Tray studies: cable assemblies on given A-to-B routes, in stacked trays, and what moving
them does to the congestion.

``routing.assign`` finds each cable a way. Here the ways are given: a **study** takes

* the **assemblies** that may run, each a ``TrayAssembly``: a cable assembly
  (``cabling.assemblies.Assembly``) with what a tray needs to know of it: its cable's
  diameter, its length, and how wide its connectorized end is when it is pulled in;
* the **routes**, each a ``TrayRoute`` from one rack to another by way of tray nodes. A node is
  the centerpoint of each end of a tray section or fitting, or the edge of a waterfall over a
  rack (``tray_nodes`` numbers them, and ``branch_views.tray_node_plan`` draws them); between
  two that are given, the route takes the shortest way along the trays;
* the **loads**: how many of each assembly are on each route, in each **tray tier**, and the
  **phase** of the build they go in with.

A route has one tray tier or more: trays stacked one over another along the same way. A pathway
has as many tray tiers as the most of any route on it, and each is judged on its own, by the
rules ``routing.assign`` uses. (A *switch tier* is a layer of a network fabric; here ``tier``
always means a tray's.) Tray tiers add no length to a route: allow for the longer drop from an
upper one in ``slack_mm``.

**Assemblies come first.** A pre-connectorized assembly limits a tray by more than its jacket.
Its length is fixed, so ``lengths`` gives what each route leaves over to store, or how far it
falls short. And where it is pulled in and not laid in from above, its connectors go through
the tray in a grip several times as wide as the cable, over the cables already there: with
``grip_od_mm`` given, a tray tier's limit is the most fill that leaves the grip its room
(``branches.end_limit_pct``), when that is less than the standard's.

**Phases.** A hall fills as cabinets arrive, so a load has a ``phase``, 1 the first.
``fills(phase=2)``, ``branches(rack, phase=2)`` and ``problems(phase=2)`` give the trays as
phase 2 leaves them, with everything before it in place; only what phase 2 itself pulls in
needs room for its grip then, for the earlier trunks are already lying there. Without a phase
they give the worst case: everything in, and any trunk pulled in last. ``by_phase`` sets the
phases side by side.

A study never changes. ``add_tier``, ``remove_tier``, ``put``, ``move`` and ``spread`` each
give a new one, so any number of cases can be kept and set side by side with ``compare``.
Nothing is refused for want of room: an overfull tray is what a study is there to show, and
``problems`` lists each one, with the assemblies too short for their route or bent too tightly.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing.catalog import hall
>>> cat = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))
>>> one = tray_study(hall(2, 3), [cat], [TrayRoute("Row 1", "R000", "R102")],
...                  [Load("Cat 6A", "Row 1", 400)])
>>> [(f.pathway, f.tier, f.cables, f.fill_pct, f.status) for f in one.fills()]
[('Row 0', 1, 400, 60.8, 'over'), ('Row 1', 1, 400, 60.8, 'over'), ('Spine', 1, 400, 60.8, 'over')]

Another tray tier along the route, and half of the cables moved up to it:

>>> two = one.add_tier("Row 1").move("Cat 6A", 200, route="Row 1", to_tier=2)
>>> [(f.pathway, f.tier, f.cables, f.fill_pct, f.status) for f in two.fills()][:2]
[('Row 0', 1, 200, 30.4, 'dense'), ('Row 0', 2, 200, 30.4, 'dense')]
"""

from __future__ import annotations

import dataclasses
import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from ..cabling.assemblies import Assembly
from ..cabling.cables import CABLE_TYPES, CableLine
from ..cabling.pulling import pulling_head
from ..pathways.tray import STANDARDS
from ..spaces.floor import Layout
from ..spaces.keys import find_rack
from . import core
from .assign import Assignment, Placed, Request, _carrier, _fills, _State
from .branches import Branches, TrayPoint, _judge, _key, _rank, branches
from .graph import Edge, Graph, Node, RoutingError, build, digest
from .search import Cost, Route, _bends, _route, edge_cost, moves, start
from .search import _key as _order


@dataclass(frozen=True, slots=True)
class TrayAssembly:
    """An assembly a study may run: its ``name`` (the flow it is drawn as), one ``cable``, its
    ``length_m`` (None for bulk cable, cut to fit), and ``grip_od_mm``, the diameter of the
    pulling grip round its connectors when it is pulled in (None when it is laid in from
    above)."""

    name: str
    cable: CableLine
    length_m: float | None = None
    grip_od_mm: float | None = None

    def __post_init__(self):
        if self.grip_od_mm is not None and self.grip_od_mm < self.cable.od_mm:
            raise RoutingError(f"{self.name}: a grip of {self.grip_od_mm:g} mm is narrower than "
                               f"its cable, {self.cable.od_mm:.1f} mm.")  # fmt: skip

    @classmethod
    def of(cls, assembly: Assembly, od_mm: float | None = None, *, name: str = "",
           grip_od_mm: float | None = None,
           min_bend_radius_mm: float | None = None) -> TrayAssembly:  # fmt: skip
        """An assembly with what its record says of it: its cable's diameter (its ``od``, or
        its cable type's) and its pulling head, the maker's or estimated
        (``cabling.pulling``). ``od_mm`` and ``grip_od_mm`` given here win; one whose record
        has no diameter needs ``od_mm``.

        >>> from ictdesign.cabling.assemblies import assembly
        >>> TrayAssembly.of(assembly("cat6a-8p8c-3m")).name
        'Cat 6A patch cord, 3 m'
        >>> TrayAssembly.of(assembly("mpo12-trunk-om4-15m"), 3.0).length_m
        15.0
        """
        name = name or assembly.name
        if od_mm is not None:
            line = CableLine.custom(od_mm, 1, label=name, min_bend_radius_mm=min_bend_radius_mm)
        elif assembly.cable_od_mm is not None:
            line = CableLine.custom(assembly.cable_od_mm, 1, label=name,
                                    min_bend_radius_mm=min_bend_radius_mm)  # fmt: skip
        elif (kind := assembly.cable or assembly.type) in CABLE_TYPES:
            line = CableLine.of(kind, 1, label=name,
                                min_bend_radius_mm=min_bend_radius_mm)  # fmt: skip
        else:
            raise RoutingError(f"{name} does not say what cable it is made of: give its od_mm.")
        if grip_od_mm is None and assembly.head is not None:
            grip_od_mm = pulling_head(assembly).od_mm
        return cls(name, line, float(assembly.length_m), grip_od_mm)


@dataclass(frozen=True, slots=True)
class TrayRoute:
    """A way from rack ``a`` to rack ``b`` (``MDA`` or ``rack:MDA``) through the tray nodes of
    ``via`` in order, each by its number (``tray_nodes``) or its id. With none it is the
    shortest way."""

    name: str
    a: str
    b: str
    via: tuple[int | str, ...] = ()


@dataclass(frozen=True, slots=True)
class Load:
    """How many (``quantity``) of an ``assembly`` run on a ``route``, in one ``tier`` of its
    trays, 1 the lowest, installed in one ``phase`` of the build, 1 the first."""

    assembly: str
    route: str
    quantity: int
    tier: int = 1
    phase: int = 1


@dataclass(frozen=True, slots=True)
class TierFill:
    """One tray tier at its worst stretch (over its limit before within it, then the
    fullest): the ``cables`` there (``loads`` by
    assembly), ``fill_pct`` against ``limit_pct`` and ``target_pct`` (the limit lower than the
    standard's where the grip of the assembly ``limited_by`` must pass), how deep they stack
    (``depth_mm``), the ``status`` (``branches.STATUSES``), and the ``at`` of the section."""

    pathway: str
    tier: int
    cables: int
    loads: tuple[tuple[str, int], ...]
    fill_pct: float
    limit_pct: float | None
    target_pct: float | None
    depth_mm: float | None
    status: str
    at: str
    limited_by: str = ""


@dataclass(frozen=True, slots=True)
class Stretch:
    """One tray tier along one run of tray that the same cables follow: the ``edge`` of the
    routing graph it runs on and its ``fill``."""

    edge: Edge
    fill: TierFill


def tray_nodes(graph: Graph) -> dict[int, Node]:
    """The nodes a route may be given by, numbered from 1: the centerpoint of every end of a
    tray section or fitting (two that meet are one node), then every waterfall over a rack, at
    the edge of the tray its cables leave by. Each kind is numbered across the plan, top row
    first, so a rack added or moved leaves the numbers of the tray ends as they were.

    A route given a waterfall's node passes over that rack along its tray, or drops there when
    it is one of the route's own racks.

    >>> from ictdesign.routing.catalog import hall
    >>> for n, node in tray_nodes(build(hall(2, 3))).items():
    ...     print(n, node.id, node.at[:2])
    1 pathway:Spine:1:1/a (1000, 1200)
    2 fitting:Row 0:v0+Spine:r1/north (1000, 1243)
    3 fitting:Row 0:v0+Spine:r1/east (1457, 1700)
    4 pathway:Row 0:1/b (3900, 1700)
    5 fitting:Row 0:v0+Spine:r1/south (1000, 2157)
    6 fitting:Row 1:v0+Spine:v1/north (1000, 4243)
    7 fitting:Row 1:v0+Spine:v1/east (1457, 4700)
    8 pathway:Row 1:1/b (3900, 4700)
    9 rack:R000@Row 0/east/lip (1800, 1852)
    10 rack:R001@Row 0/east/lip (2500, 1852)
    11 rack:R002@Row 0/east/lip (3200, 1852)
    12 rack:R100@Row 1/east/lip (1800, 4852)
    13 rack:R101@Row 1/east/lip (2500, 4852)
    14 rack:R102@Row 1/east/lip (3200, 4852)
    """
    ends = [n for n in graph.nodes.values() if n.kind in ("port", "joint")]
    falls: dict[str, Node] = {}  # one for each way a cable comes to it: the first will do
    for n in graph.nodes.values():
        if n.kind == "drop" and n.id.endswith("/lip"):
            falls.setdefault(_over(n.id), n)

    def order(n: Node):
        return n.at[1], n.at[0], n.at[2], n.id

    return dict(enumerate([*sorted(ends, key=order), *sorted(falls.values(), key=order)], 1))


def _over(node: str) -> str:
    """The rack and pathway a waterfall's node belongs to: ``rack:A1@Row A`` of
    ``rack:A1@Row A/east/lip``."""
    return node.removesuffix("/lip").rpartition("/")[0] if node.endswith("/lip") else node


def _passes(graph: Graph, node: str) -> frozenset[str]:
    """The nodes a route goes through one of to pass ``node``: itself, or for a waterfall any
    of those its cables leave the tray by, whichever way they come."""
    if not node.endswith("/lip"):
        return frozenset((node,))
    lips = [n for n in graph.nodes if n.endswith("/lip") and _over(n) == _over(node)]
    out = {*lips, _over(node)}
    for lip in lips:
        out |= {e.other(lip) for e in graph.edges_at(lip)}
    return frozenset(n for n in out if n in graph.nodes and graph.nodes[n].kind != "rack")


class TrayFills:
    """What cables do to the trays of a ``layout``, by the fill ``standard`` or a project's own
    limit. The same cables in trays of the same make are measured once."""

    def __init__(
        self,
        layout: Layout,
        assemblies: Mapping[str, TrayAssembly],
        standard: str = "tia",
        fill_limit_pct: float | None = None,
        conduits: Mapping | None = None,
    ):
        self.assemblies, self._goal = assemblies, STANDARDS[standard].target
        self._state = _State(layout, standard, fill_limit_pct, conduits or {}, 0.0)
        self._make = {w.name: w.name if _carrier(w) == "conduit" else (
                          w.width_mm, w.depth_mm, w.carrier, w.product, w.divider)
                      for w in reversed(layout.pathways)}  # fmt: skip
        self._make |= {t.name: (t.width_mm, t.depth_mm, t.carrier, t.product, t.divider)
                       for w in layout.pathways for t in w.tray_tiers()[1:]}  # fmt: skip
        self._known: dict[tuple, tuple] = {}

    def fill(self, pathway: str, tier: int, mix: Mapping[str, int], where: str = "",
             pulled: Iterable[str] | None = None) -> TierFill:  # fmt: skip
        """One tray tier with a ``mix`` of cables in it.

        Parameters
        ----------
        pathway, tier, where
            The tray, its tray tier and the place in it, to name in the result.
        mix
            How many of each assembly, by name.
        pulled
            The assemblies whose grips have to pass; all of them when None.

        Returns
        -------
        TierFill
            The fill against its limit.
        """
        loads = tuple(sorted(mix.items()))
        through = mix if pulled is None else pulled
        grip, who = max(((self.assemblies[c].grip_od_mm or 0.0, c) for c in through),
                        default=(0.0, ""))  # fmt: skip
        tray = self._state.tray(pathway, tier)
        k = (self._make.get(tray, tray), tuple(mix.items()), grip)
        if k not in self._known:
            lines = [dataclasses.replace(self.assemblies[c].cable, count=n)
                     for c, n in mix.items()]  # fmt: skip
            rule = _judge(self._state, tray, lines, self._goal)[1]
            self._known[k] = (*_judge(self._state, tray, lines, self._goal, grip), rule)
        fill, limit, target, depth, status, rule = self._known[k]
        return TierFill(pathway, tier, sum(mix.values()), loads, round(fill, 2), round(limit, 2),
                        target, None if depth is None else round(depth, 1), status, where,
                        who if limit < rule else "")  # fmt: skip


def worst_fills(fills: Iterable[TierFill]) -> dict[tuple[str, int], TierFill]:
    """Each tray tier at its worst stretch: over its limit before within it, then the fullest.

    Parameters
    ----------
    fills
        The fills, any number for each tray tier.

    Returns
    -------
    dict[tuple[str, int], TierFill]
        The worst, by pathway and tray tier.
    """
    worst: dict[tuple[str, int], TierFill] = {}
    for f in fills:
        k = (f.pathway, f.tier)
        if k not in worst or _rank(f) > _rank(worst[k]):
            worst[k] = f
    return worst


def _follow(
    layout: Layout, graph: Graph, nodes: Mapping[int, Node], r: TrayRoute, slack_mm: int
) -> Route:
    """The route ``r`` gives: the shortest through its nodes in order."""
    a, b = find_rack(layout, r.a), find_rack(layout, r.b)
    for k in (a, b):
        if k not in graph.nodes or graph.nodes[k].kind != "rack":
            raise RoutingError(f"Route {r.name}: {k} has no tray over it.")
    via = []
    for v in r.via:
        if v not in nodes and v not in graph.nodes:
            raise RoutingError(f"Route {r.name}: there is no tray node {v}; tray_nodes lists "
                               f"them, 1 to {len(nodes)}.")  # fmt: skip
        via.append(_passes(graph, nodes[v].id if isinstance(v, int) else v))

    def search(need: float) -> core.Found:
        def expand(state, label):
            n, here = state
            cost, path = label
            for e, on in moves(graph, here, a, b, need):
                k = n + (n < len(via) and on[0] in via[n])
                if on[0] != b or k == len(via):
                    yield (k, on), (cost + edge_cost(e), (*path, on[0])), e

        return core.search([((0, start(a)), (Cost(), (a,)))], expand,
                           goal=lambda s: s == (len(via), s[1]) and s[1][0] == b,
                           key=lambda s, label: _order(s[1], label))  # fmt: skip

    found = search(0.0)
    if found.state is None:  # square turns only where there is no other way
        found = search(-1.0)
    if found.state is None:
        n = max(k for k, _ in found.labels)
        was = r.via[n - 1] if n else r.a
        to = r.via[n] if n < len(via) else r.b
        raise RoutingError(f"Route {r.name}: no tray leads on from {was} to {to} without the "
                           "cable doubling back.")  # fmt: skip
    cost, path = found.labels[found.state]
    if len(set(path)) < len(path):
        raise RoutingError(f"Route {r.name} passes the same node twice: check the order of "
                           "its nodes.")  # fmt: skip
    return _route(graph, a, b, path, tuple(e for _, e in found.steps()), cost, slack_mm, 0.0)


@dataclass(frozen=True)
class TrayStudy:
    """One case: the ``assemblies`` and ``routes`` by name, the ``loads`` on them, and the
    ``tiers`` of tray along each route. Make one with ``tray_study``."""

    layout: Layout
    graph: Graph
    assemblies: Mapping[str, TrayAssembly]
    routes: Mapping[str, Route]
    loads: tuple[Load, ...]
    tiers: Mapping[str, int]
    standard: str = "tia"
    fill_limit_pct: float | None = None
    conduits: Mapping = field(default_factory=dict)

    # --- changes ---

    def _names(self, routes: Iterable[str]) -> tuple[str, ...]:
        names = tuple(routes) or tuple(self.routes)
        for r in names:
            if r not in self.routes:
                raise RoutingError(f"There is no route {r}; there are {', '.join(self.routes)}.")
        return names

    def _with(self, loads: Mapping[tuple[str, str, int, int], int], tiers=None) -> TrayStudy:
        tiers = dict(self.tiers if tiers is None else tiers)
        for (c, r, v, p), n in loads.items():
            if c not in self.assemblies:
                raise RoutingError(f"There is no assembly {c}; there are "
                                   f"{', '.join(self.assemblies)}.")  # fmt: skip
            self._names([r])
            if not 1 <= v <= tiers[r]:
                raise RoutingError(f"Route {r} has {tiers[r]} tray tier(s), so no tray tier {v}: "
                                   "add one with add_tier.")  # fmt: skip
            if p < 1 or p != int(p):
                raise RoutingError(f"{c} on {r}: phases are counted from 1, not {p}.")
            if n < 0 or n != int(n):
                raise RoutingError(f"{c} on {r}: a quantity is a whole number, not {n}.")
        kept = tuple(Load(c, r, n, v, p) for (c, r, v, p), n in sorted(loads.items()) if n)
        return dataclasses.replace(self, loads=kept, tiers=tiers)

    def _held(self) -> dict[tuple[str, str, int, int], int]:
        return {(x.assembly, x.route, x.tier, x.phase): x.quantity for x in self.loads}

    def quantity(self, assembly: str, route: str, tier: int | None = None,
                 phase: int | None = None) -> int:  # fmt: skip
        """How many of ``assembly`` are on ``route``, in one tray tier or in all, installed in
        one phase or in all."""
        return sum(x.quantity for x in self.loads if (x.assembly, x.route) == (assembly, route)
                   and tier in (None, x.tier) and phase in (None, x.phase))  # fmt: skip

    @property
    def phases(self) -> tuple[int, ...]:
        """The phases that install something, in order."""
        return tuple(sorted({x.phase for x in self.loads}))

    def _by(self, phase: int | None) -> list[Load]:
        """The loads in place once ``phase`` is done: all of them when it is None."""
        return [x for x in self.loads if phase is None or x.phase <= phase]

    def add_tier(self, *routes: str) -> TrayStudy:
        """Another tray tier along each of ``routes`` (all by default), over those there
        and empty until cables are moved to it."""
        names = self._names(routes)
        return self._with(self._held(), {r: n + (r in names) for r, n in self.tiers.items()})

    def remove_tier(self, *routes: str) -> TrayStudy:
        """The top tray tier along each of ``routes`` (all by default) taken away, its
        cables put in the one below. A tray keeps a tray tier another route on it still has."""
        names = self._names(routes)
        for r in names:
            if self.tiers[r] == 1:
                raise RoutingError(f"Route {r} has one tray tier: none to take away.")
        tiers = {r: n - (r in names) for r, n in self.tiers.items()}
        held: dict[tuple[str, str, int, int], int] = {}
        for (c, r, v, p), n in self._held().items():
            k = (c, r, min(v, tiers[r]), p)
            held[k] = held.get(k, 0) + n
        return self._with(held, tiers)

    def put(self, assembly: str, route: str, quantity: int, *, tier: int = 1,
            phase: int = 1) -> TrayStudy:  # fmt: skip
        """``quantity`` of ``assembly`` on ``route`` in ``tier``, installed in ``phase``, in
        place of what was there."""
        return self._with({**self._held(), (assembly, route, tier, phase): quantity})

    def move(self, assembly: str, quantity: int, *, route: str, tier: int = 1, phase: int = 1,
             to_route: str | None = None, to_tier: int | None = None,
             to_phase: int | None = None) -> TrayStudy:  # fmt: skip
        """``quantity`` of ``assembly`` taken from ``route``, ``tier`` and ``phase`` to another
        route between the same racks, another tray tier, another phase, or any of them
        together. The total stays the same."""
        to = (assembly, to_route or route, tier if to_tier is None else to_tier,
              phase if to_phase is None else to_phase)  # fmt: skip
        held = self._held()
        self._names([route, to[1]])
        r, s = self.routes[route], self.routes[to[1]]
        if {r.a, r.b} != {s.a, s.b}:
            raise RoutingError(f"Route {to[1]} does not join the racks route {route} does, so "
                               "its cables cannot move there.")  # fmt: skip
        have = held.get((assembly, route, tier, phase), 0)
        if not 0 <= quantity <= have:
            when = f" from phase {phase}" if self.phases != (1,) else ""
            raise RoutingError(f"Route {route} has {have} of {assembly} in tray tier {tier}{when}, "
                               f"so {quantity} cannot move.")  # fmt: skip
        held[assembly, route, tier, phase] = have - quantity
        held[to] = held.get(to, 0) + quantity
        return self._with(held)

    def spread(self, *routes: str) -> TrayStudy:
        """Each assembly on ``routes`` (all by default) shared evenly among the route's tray tiers,
        any left over to the lowest, in the phase it was in."""
        names = self._names(routes)
        held = {k: n for k, n in self._held().items() if k[1] not in names}
        for r in names:
            for c, p in itertools.product(self.assemblies, self.phases):
                each, over = divmod(self.quantity(c, r, phase=p), self.tiers[r])
                for v in range(1, self.tiers[r] + 1):
                    held[c, r, v, p] = each + (v <= over)
        return self._with(held)

    # --- results ---

    @property
    def stacks(self) -> dict[str, int]:
        """How many tray tiers each tray on a route has, by pathway: the most of any route on it,
        or as many as the tray has sizes for (``spaces.floor.Pathway.upper``)."""
        laid = {w.name: len(w.upper) + 1 for w in self.layout.pathways}
        out: dict[str, int] = {}
        for name, r in self.routes.items():
            for e in r.edges:
                if e.kind == "run":
                    out[e.pathway] = max(out.get(e.pathway) or laid.get(e.pathway, 1),
                                         self.tiers[name])  # fmt: skip
        return out

    def _placed(
        self, tier: int | None = None, phase: int | None = None
    ) -> tuple[tuple[Placed, ...], dict[str, Load]]:
        placed, at = [], {}
        for x in self._by(phase):
            if tier in (None, x.tier):
                r = self.routes[x.route]
                name = f"{x.assembly} on {x.route}, tray tier {x.tier}"
                name += f", phase {x.phase}" if self.phases != (1,) else ""
                line = dataclasses.replace(self.assemblies[x.assembly].cable, count=x.quantity)
                placed.append(Placed(Request(name, r.a, r.b, line, r.slack_mm), r))
                at[name] = x
        return tuple(placed), at

    def assignment(self, tier: int = 1) -> Assignment:
        """The cables of one tray tier as ``routing.assign`` gives them, for anything that reads
        an ``Assignment``."""
        placed, _ = self._placed(tier)
        state = _State(self.layout, self.standard, self.fill_limit_pct, self.conduits, 0.0)
        ways = [self.routes[x.route] for x in self.loads if x.tier == tier]
        for p, r in zip(placed, ways, strict=True):
            state.add(r, p.request.cable)
        names = tuple(p.request.name for p in placed)
        stamp = digest([[p.request.name, p.request.cable.count, r.stamp]
                        for p, r in zip(placed, ways, strict=True)])  # fmt: skip
        return Assignment(names, placed, tuple(_fills(state, placed)), stamp)

    def branches(self, start: str | Sequence[str] | TrayPoint, *,
                 phase: int | None = None) -> Branches:  # fmt: skip
        """The cables of the rack ``start`` (or several racks, or a ``TrayPoint`` on a tray)
        followed outward (``routing.branches``), every
        assembly a flow and every tray with its tray tiers: as ``phase`` leaves them, or with
        everything in."""
        placed, at = self._placed(phase=phase)

        def grip(r: Request) -> float | None:
            x = at[r.name]
            return self.assemblies[x.assembly].grip_od_mm if phase in (None, x.phase) else None

        return branches(Assignment((), placed, (), ""), self.layout, start,
                        standard=self.standard, fill_limit_pct=self.fill_limit_pct,
                        conduits=self.conduits, tier=lambda r: at[r.name].tier,
                        tiers=self.stacks, grip_od_mm=grip)  # fmt: skip

    def stretches(self, *, phase: int | None = None) -> tuple[Stretch, ...]:
        """Every tray tier on a route, stretch by stretch: each run of tray from one drop, joint or
        fitting to the next that carries cables, by pathway, tray tier and place, as ``phase``
        leaves it, or with everything in."""
        measured = TrayFills(self.layout, self.assemblies, self.standard, self.fill_limit_pct,
                             self.conduits)  # fmt: skip
        on: dict[tuple[str, int, tuple], dict[str, int]] = {}
        pulled: dict[tuple[str, int, tuple], set[str]] = {}  # what needs room for a grip there
        edges = {}
        for x in self._by(phase):
            for e in self.routes[x.route].edges:
                if e.kind == "run":
                    k = (e.pathway, x.tier, _key(e))
                    edges[_key(e)] = e
                    got = on.setdefault(k, {})
                    got[x.assembly] = got.get(x.assembly, 0) + x.quantity
                    if phase in (None, x.phase):
                        pulled.setdefault(k, set()).add(x.assembly)
        out = []
        for (pathway, v, at), mix in sorted(on.items()):
            out.append(Stretch(edges[at], measured.fill(
                pathway, v, mix, at[2], pulled.get((pathway, v, at), ()))))  # fmt: skip
        return tuple(out)

    def fills(self, *, phase: int | None = None) -> tuple[TierFill, ...]:
        """Every tray tier on a route, at its worst stretch, by pathway then tier: as ``phase``
        leaves it, or with everything in."""
        worst = worst_fills(s.fill for s in self.stretches(phase=phase))
        return tuple(
            worst.get((pathway, v)) or TierFill(pathway, v, 0, (), 0.0, None, None, 0.0, "ok", "")
            for pathway, n in sorted(self.stacks.items())
            for v in range(1, n + 1)
        )

    def by_phase(self) -> list[dict]:
        """A row for each tray tier of each pathway as each phase leaves it: the ``cables`` at
        its worst stretch, their ``fill_pct`` against its ``limit_pct`` and ``target_pct``, the
        ``status``, and the assembly whose grip sets the limit (``limited_by``). The row whose
        ``phase`` is None is the worst case: everything in, and any trunk pulled in last."""
        out = []
        for p in (*self.phases, None):
            for f in self.fills(phase=p):
                out.append({"pathway": f.pathway, "tray_tier": f.tier, "phase": p,
                            "cables": f.cables, "fill_pct": f.fill_pct, "limit_pct": f.limit_pct,
                            "target_pct": f.target_pct, "status": f.status,
                            "limited_by": f.limited_by})  # fmt: skip
        return out

    def lengths(self) -> list[dict]:
        """Each assembly on each route: its ``length_m`` against the route's (slack included),
        and the ``spare_m`` each leaves to store, below zero where it is too short. Bulk cable
        is cut to fit and has no row."""
        out = []
        for c, r in sorted({(x.assembly, x.route) for x in self.loads}):
            have, need = self.assemblies[c].length_m, self.routes[r].length_mm / 1000
            if have is not None:
                out.append({"assembly": c, "route": r, "quantity": self.quantity(c, r),
                            "length_m": have, "route_m": round(need, 2),
                            "spare_m": round(have - need, 2)})  # fmt: skip
        return out

    def problems(self, *, phase: int | None = None) -> list[str]:
        """What is wrong with the case, as ``phase`` leaves it or with everything in, in words:
        tray tiers over their limit, assemblies too short for their route, turns tighter than a
        cable allows, and racks on the routes that do not face the edge of their tray
        (``pathways.components.check_waterfalls``)."""
        from ..pathways.components import check_waterfalls
        from ..pathways.routing import bend_radius

        here = sorted({(x.assembly, x.route) for x in self._by(phase)})
        out = [f"{f.pathway}, tray tier {f.tier}: {f.cables:,} cables fill {f.fill_pct:.1f}% "
               f"and stack {f.depth_mm or 0:.0f} mm deep; the limit is {f.limit_pct:.1f}%"
               + (f", so the grip on {f.limited_by} can pass." if f.limited_by else ".")
               for f in self.fills(phase=phase) if f.status == "over"]  # fmt: skip
        out += [f"{x['assembly']} is {x['length_m']:g} m long, too short for route {x['route']}: "
                f"{x['route_m']:.1f} m." for x in self.lengths()
                if x["spare_m"] < 0 and (x["assembly"], x["route"]) in here]  # fmt: skip
        for c, r in here:
            route = self.routes[r]
            need = bend_radius(self.assemblies[c].cable)[0] or 0.0
            tight = [e.key for e in route.edges if not _bends(e, need)]
            if tight:
                out.append(f"{c} needs a bend radius of {need:.0f} mm, and route {r} turns more "
                           f"tightly at {', '.join(tight)}.")  # fmt: skip
        ends = {k for r in self.routes.values() for k in (r.a, r.b)}
        out += [p.message for p in check_waterfalls(self.layout) if ends & set(p.refs)]
        return out


def tray_study(layout: Layout, assemblies: Sequence[TrayAssembly | Assembly],
               routes: Sequence[TrayRoute], loads: Sequence[Load] = (), *,
               tiers: int | Mapping[str, int] = 1, slack_mm: int = 0, standard: str = "tia",
               fill_limit_pct: float | None = None, conduits: Mapping | None = None,
               graph: Graph | None = None) -> TrayStudy:  # fmt: skip
    """Set up a study of ``assemblies`` on given ``routes``.

    Parameters
    ----------
    layout
        The floor layout, with its trays and racks.
    assemblies
        What may run, each a ``TrayAssembly`` or an ``Assembly`` whose cable type gives
        its diameter.
    routes
        The routes, each named.
    loads
        How many of each assembly are on each route and tray tier, and the phase they go in
        with. Loads of the same assembly, route, tray tier and phase add up.
    tiers
        How many tray tiers run along each route: one number for all, or by route name (1
        where it is not named).
    slack_mm
        The slack left at each end of every route.
    standard
        The tray fill standard, as for ``routing.assign``.
    fill_limit_pct
        A project's own fill limit, in place of the standard's.
    conduits
        Each conduit's type and size, as for ``routing.assign``.
    graph
        The layout's routing graph, when it is already built.

    Returns
    -------
    TrayStudy
        The case.

    Raises
    ------
    RoutingError
        Two assemblies or routes share a name, a route's nodes do not join, or a load names a
        assembly, route or tray tier there is not.
    """
    graph = graph or build(layout)
    nodes = tray_nodes(graph)
    known: dict[str, TrayAssembly] = {}
    for c in assemblies:
        c = c if isinstance(c, TrayAssembly) else TrayAssembly.of(c)
        if c.name in known:
            raise RoutingError(f"Two assemblies are named {c.name}.")
        line = dataclasses.replace(c.cable, label=c.name, count=1)
        known[c.name] = dataclasses.replace(c, cable=line)
    ways: dict[str, Route] = {}
    for r in routes:
        if r.name in ways:
            raise RoutingError(f"Two routes are named {r.name}.")
        ways[r.name] = _follow(layout, graph, nodes, r, slack_mm)
    given = dict.fromkeys(ways, tiers) if isinstance(tiers, int) else dict(tiers)
    for name, n in given.items():
        if name not in ways:
            raise RoutingError(f"There is no route {name}; there are {', '.join(ways)}.")
        if n < 1:
            raise RoutingError(f"Route {name} needs at least one tray tier, not {n}.")
    bare = TrayStudy(layout, graph, known, ways, (), {k: given.get(k, 1) for k in ways},
                     standard, fill_limit_pct, dict(conduits or {}))  # fmt: skip
    held: dict[tuple[str, str, int, int], int] = {}
    for x in loads:
        k = (x.assembly, x.route, x.tier, x.phase)
        held[k] = held.get(k, 0) + x.quantity
    return bare._with(held)


def compare(before: TrayStudy, after: TrayStudy) -> list[dict]:
    """Two cases side by side, a row for each tray tier of each pathway: its cables and fill at its
    worst stretch in each, the ``change`` in percentage points, and its status. A tray tier only one
    case has is None in the other.

    >>> from ictdesign.routing.catalog import hall
    >>> one = tray_study(hall(1, 3), [TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))],
    ...                  [TrayRoute("R", "R000", "R002")], [Load("Cat 6A", "R", 200)])
    >>> for row in compare(one, one.add_tier().spread()):
    ...     print(row["tray_tier"], row["before_pct"], row["after_pct"], row["change_pct"])
    1 30.4 15.2 -15.2
    2 None 15.2 None
    """
    a = {(f.pathway, f.tier): f for f in before.fills()}
    b = {(f.pathway, f.tier): f for f in after.fills()}
    out = []
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        out.append({
            "pathway": k[0], "tray_tier": k[1],
            "before_cables": x.cables if x else None, "after_cables": y.cables if y else None,
            "before_pct": x.fill_pct if x else None, "after_pct": y.fill_pct if y else None,
            "change_pct": round(y.fill_pct - x.fill_pct, 2) if x and y else None,
            "before_status": x.status if x else None, "after_status": y.status if y else None,
        })  # fmt: skip
    return out


__all__ = ["Load", "Stretch", "TierFill", "TrayAssembly", "TrayFills", "TrayRoute", "TrayStudy",
           "compare", "tray_nodes", "tray_study", "worst_fills"]  # fmt: skip
