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
* the **loads**: how many of each assembly are on each route, in each **level** of tray.

A route has one level or more: trays stacked one over another along the same way. A tray has
as many levels as the most of any route on it, and each level is judged on its own, by the
rules ``routing.assign`` uses. (A *tier* is a layer of switches throughout ictdesign, so a
stacked tray is a level.) Levels add no length to a route: allow for the longer drop from an
upper level in ``slack_mm``.

**Assemblies come first.** A pre-connectorized assembly limits a tray by more than its jacket.
Its length is fixed, so ``lengths`` gives what each route leaves over to store, or how far it
falls short. And where it is pulled in and not laid in from above, its connectors go through
the tray in a grip several times as wide as the cable, over the cables already there: with
``grip_od_mm`` given, a level's limit is the most fill that leaves the grip its room
(``branches.end_limit_pct``), when that is less than the standard's.

A study never changes. ``add_level``, ``remove_level``, ``put``, ``move`` and ``spread`` each
give a new one, so any number of cases can be kept and set side by side with ``compare``.
Nothing is refused for want of room: an overfull tray is what a study is there to show, and
``problems`` lists each one, with the assemblies too short for their route or bent too tightly.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing.catalog import hall
>>> cat = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))
>>> one = tray_study(hall(2, 3), [cat], [TrayRoute("Row 1", "R000", "R102")],
...                  [Load("Cat 6A", "Row 1", 400)])
>>> [(f.pathway, f.level, f.cables, f.fill_pct, f.status) for f in one.fills()]
[('Row 0', 1, 400, 60.8, 'over'), ('Row 1', 1, 400, 60.8, 'over'), ('Spine', 1, 400, 60.8, 'over')]

Another level along the route, and half of the cables moved up to it:

>>> two = one.add_level("Row 1").move("Cat 6A", 200, route="Row 1", to_level=2)
>>> [(f.pathway, f.level, f.cables, f.fill_pct, f.status) for f in two.fills()][:2]
[('Row 0', 1, 200, 30.4, 'dense'), ('Row 0', 2, 200, 30.4, 'dense')]
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from ..cabling.assemblies import Assembly
from ..cabling.cables import CABLE_TYPES, CableLine
from ..cabling.pulling import pulling_head
from ..pathways.tray import STANDARDS
from ..spaces.floor import Layout
from . import core
from .assign import Assignment, Placed, Request, _fills, _State
from .branches import Branches, _judge, _key, _rank, branches
from .graph import Graph, Node, RoutingError, build, digest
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
    """How many (``quantity``) of an ``assembly`` run on a ``route``, in one ``level`` of its
    trays, 1 the lowest."""

    assembly: str
    route: str
    quantity: int
    level: int = 1


@dataclass(frozen=True, slots=True)
class LevelFill:
    """One level of a tray at its worst stretch (over its limit before within it, then the
    fullest): the ``cables`` there (``loads`` by
    assembly), ``fill_pct`` against ``limit_pct`` and ``target_pct`` (the limit lower than the
    standard's where the grip of the assembly ``limited_by`` must pass), how deep they stack
    (``depth_mm``), the ``status`` (``branches.STATUSES``), and the ``at`` of the section."""

    pathway: str
    level: int
    cables: int
    loads: tuple[tuple[str, int], ...]
    fill_pct: float
    limit_pct: float | None
    target_pct: float | None
    depth_mm: float | None
    status: str
    at: str
    limited_by: str = ""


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


def _rack(name: str) -> str:
    return name if name.startswith("rack:") else f"rack:{name}"


def _follow(graph: Graph, nodes: Mapping[int, Node], r: TrayRoute, slack_mm: int) -> Route:
    """The route ``r`` gives: the shortest through its nodes in order."""
    a, b = _rack(r.a), _rack(r.b)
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
    ``levels`` of tray along each route. Make one with ``tray_study``."""

    layout: Layout
    graph: Graph
    assemblies: Mapping[str, TrayAssembly]
    routes: Mapping[str, Route]
    loads: tuple[Load, ...]
    levels: Mapping[str, int]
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

    def _with(self, loads: Mapping[tuple[str, str, int], int], levels=None) -> TrayStudy:
        levels = dict(self.levels if levels is None else levels)
        for (c, r, v), n in loads.items():
            if c not in self.assemblies:
                raise RoutingError(f"There is no assembly {c}; there are "
                                   f"{', '.join(self.assemblies)}.")  # fmt: skip
            self._names([r])
            if not 1 <= v <= levels[r]:
                raise RoutingError(f"Route {r} has {levels[r]} level(s) of tray, so no level {v}: "
                                   "add one with add_level.")  # fmt: skip
            if n < 0 or n != int(n):
                raise RoutingError(f"{c} on {r}: a quantity is a whole number, not {n}.")
        kept = tuple(Load(c, r, n, v) for (c, r, v), n in sorted(loads.items()) if n)
        return dataclasses.replace(self, loads=kept, levels=levels)

    def _held(self) -> dict[tuple[str, str, int], int]:
        return {(x.assembly, x.route, x.level): x.quantity for x in self.loads}

    def quantity(self, assembly: str, route: str, level: int | None = None) -> int:
        """How many of ``cable`` are on ``route``, in one level or in all."""
        return sum(x.quantity for x in self.loads if (x.assembly, x.route) == (assembly, route)
                   and level in (None, x.level))  # fmt: skip

    def add_level(self, *routes: str) -> TrayStudy:
        """Another level of tray along each of ``routes`` (all by default), over those there
        and empty until cables are moved to it."""
        names = self._names(routes)
        return self._with(self._held(), {r: n + (r in names) for r, n in self.levels.items()})

    def remove_level(self, *routes: str) -> TrayStudy:
        """The top level of tray along each of ``routes`` (all by default) taken away, its
        cables put in the level below. A tray keeps a level another route on it still has."""
        names = self._names(routes)
        for r in names:
            if self.levels[r] == 1:
                raise RoutingError(f"Route {r} has one level of tray: none to take away.")
        levels = {r: n - (r in names) for r, n in self.levels.items()}
        held: dict[tuple[str, str, int], int] = {}
        for (c, r, v), n in self._held().items():
            k = (c, r, min(v, levels[r]))
            held[k] = held.get(k, 0) + n
        return self._with(held, levels)

    def put(self, assembly: str, route: str, quantity: int, *, level: int = 1) -> TrayStudy:
        """``quantity`` of ``assembly`` on ``route`` in ``level``, in place of what was there."""
        return self._with({**self._held(), (assembly, route, level): quantity})

    def move(self, assembly: str, quantity: int, *, route: str, level: int = 1,
             to_route: str | None = None, to_level: int | None = None) -> TrayStudy:  # fmt: skip
        """``quantity`` of ``assembly`` taken from ``route`` and ``level`` to another route
        between the same racks, another level, or both. The total stays the same."""
        to = (assembly, to_route or route, level if to_level is None else to_level)
        held = self._held()
        self._names([route, to[1]])
        r, s = self.routes[route], self.routes[to[1]]
        if {r.a, r.b} != {s.a, s.b}:
            raise RoutingError(f"Route {to[1]} does not join the racks route {route} does, so "
                               "its cables cannot move there.")  # fmt: skip
        have = held.get((assembly, route, level), 0)
        if not 0 <= quantity <= have:
            raise RoutingError(f"Route {route} has {have} of {assembly} in level {level}, so "
                               f"{quantity} cannot move.")  # fmt: skip
        held[assembly, route, level] = have - quantity
        held[to] = held.get(to, 0) + quantity
        return self._with(held)

    def spread(self, *routes: str) -> TrayStudy:
        """Each assembly on ``routes`` (all by default) shared evenly among the route's levels,
        any left over to the lowest."""
        names = self._names(routes)
        held = {k: n for k, n in self._held().items() if k[1] not in names}
        for r in names:
            for c in self.assemblies:
                each, over = divmod(self.quantity(c, r), self.levels[r])
                for v in range(1, self.levels[r] + 1):
                    held[c, r, v] = each + (v <= over)
        return self._with(held)

    # --- results ---

    @property
    def stacks(self) -> dict[str, int]:
        """How many levels each tray on a route has, by pathway: the most of any route on it."""
        out: dict[str, int] = {}
        for name, r in self.routes.items():
            for e in r.edges:
                if e.kind == "run":
                    out[e.pathway] = max(out.get(e.pathway, 1), self.levels[name])
        return out

    def _placed(self, level: int | None = None) -> tuple[tuple[Placed, ...], dict[str, int]]:
        placed, at = [], {}
        for x in self.loads:
            if level in (None, x.level):
                r = self.routes[x.route]
                name = f"{x.assembly} on {x.route}, level {x.level}"
                line = dataclasses.replace(self.assemblies[x.assembly].cable, count=x.quantity)
                placed.append(Placed(Request(name, r.a, r.b, line, r.slack_mm), r))
                at[name] = x.level
        return tuple(placed), at

    def assignment(self, level: int = 1) -> Assignment:
        """The cables of one level as ``routing.assign`` gives them, for anything that reads
        an ``Assignment``."""
        placed, _ = self._placed(level)
        state = _State(self.layout, self.standard, self.fill_limit_pct, self.conduits, 0.0)
        ways = [self.routes[x.route] for x in self.loads if x.level == level]
        for p, r in zip(placed, ways, strict=True):
            state.add(r, p.request.cable)
        names = tuple(p.request.name for p in placed)
        stamp = digest([[p.request.name, p.request.cable.count, r.stamp]
                        for p, r in zip(placed, ways, strict=True)])  # fmt: skip
        return Assignment(names, placed, tuple(_fills(state, placed)), stamp)

    def branches(self, start: str) -> Branches:
        """The cables of the rack ``start`` followed outward (``routing.branches``), every
        assembly a flow and every tray with its levels."""
        placed, at = self._placed()
        grips = {c.name: c.grip_od_mm for c in self.assemblies.values()}
        return branches(Assignment((), placed, (), ""), self.layout, start,
                        standard=self.standard, fill_limit_pct=self.fill_limit_pct,
                        conduits=self.conduits, level=lambda r: at[r.name],
                        levels=self.stacks, grip_od_mm=lambda r: grips[r.cable.label])  # fmt: skip

    def fills(self) -> tuple[LevelFill, ...]:
        """Every level of every tray on a route, at its worst stretch, by pathway then level."""
        state = _State(self.layout, self.standard, self.fill_limit_pct, self.conduits, 0.0)
        goal = STANDARDS[self.standard].target
        on: dict[tuple[str, int], dict[tuple, dict[str, int]]] = {}
        for x in self.loads:
            for e in self.routes[x.route].edges:
                if e.kind == "run":
                    got = on.setdefault((e.pathway, x.level), {}).setdefault(_key(e), {})
                    got[x.assembly] = got.get(x.assembly, 0) + x.quantity
        out = []
        for pathway, n in sorted(self.stacks.items()):
            for v in range(1, n + 1):
                best = LevelFill(pathway, v, 0, (), 0.0, None, None, 0.0, "ok", "")
                for (_, _, key), mix in sorted(on.get((pathway, v), {}).items()):
                    lines = [dataclasses.replace(self.assemblies[c].cable, count=k)
                             for c, k in mix.items()]  # fmt: skip
                    grip, who = max((self.assemblies[c].grip_od_mm or 0.0, c) for c in mix)
                    rule = _judge(state, pathway, lines, goal)[1]
                    fill, limit, target, depth, status = _judge(state, pathway, lines, goal, grip)
                    now = LevelFill(pathway, v, sum(mix.values()), tuple(sorted(mix.items())),
                                    round(fill, 2), round(limit, 2), target,
                                    None if depth is None else round(depth, 1), status, key,
                                    who if limit < rule else "")  # fmt: skip
                    if not best.cables or _rank(now) > _rank(best):
                        best = now
                out.append(best)
        return tuple(out)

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

    def problems(self) -> list[str]:
        """What is wrong with the case, in words: levels over their limit, assemblies too short
        for their route, turns tighter than a cable allows, and racks on the routes that do
        not face the edge of their tray (``pathways.components.check_waterfalls``)."""
        from ..pathways.components import check_waterfalls
        from ..pathways.routing import bend_radius

        out = [f"{f.pathway}, level {f.level}: {f.cables:,} cables fill {f.fill_pct:.1f}% "
               f"and stack {f.depth_mm or 0:.0f} mm deep; the limit is {f.limit_pct:.1f}%"
               + (f", so the grip on {f.limited_by} can pass." if f.limited_by else ".")
               for f in self.fills() if f.status == "over"]  # fmt: skip
        out += [f"{x['assembly']} is {x['length_m']:g} m long, too short for route {x['route']}: "
                f"{x['route_m']:.1f} m." for x in self.lengths() if x["spare_m"] < 0]  # fmt: skip
        for c, r in sorted({(x.assembly, x.route) for x in self.loads}):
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
               levels: int | Mapping[str, int] = 1, slack_mm: int = 0, standard: str = "tia",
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
        How many of each assembly are on each route and level. Loads of the same assembly, route
        and level add up.
    levels
        How many levels of tray run along each route: one number for all, or by route name (1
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
        assembly, route or level there is not.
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
        ways[r.name] = _follow(graph, nodes, r, slack_mm)
    given = dict.fromkeys(ways, levels) if isinstance(levels, int) else dict(levels)
    for name, n in given.items():
        if name not in ways:
            raise RoutingError(f"There is no route {name}; there are {', '.join(ways)}.")
        if n < 1:
            raise RoutingError(f"Route {name} needs at least one level of tray, not {n}.")
    bare = TrayStudy(layout, graph, known, ways, (), {k: given.get(k, 1) for k in ways},
                     standard, fill_limit_pct, dict(conduits or {}))  # fmt: skip
    held: dict[tuple[str, str, int], int] = {}
    for x in loads:
        k = (x.assembly, x.route, x.level)
        held[k] = held.get(k, 0) + x.quantity
    return bare._with(held)


def compare(before: TrayStudy, after: TrayStudy) -> list[dict]:
    """Two cases side by side, a row for each level of each tray: its cables and fill at its
    worst stretch in each, the ``change`` in percentage points, and its status. A level only one
    case has is None in the other.

    >>> from ictdesign.routing.catalog import hall
    >>> one = tray_study(hall(1, 3), [TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))],
    ...                  [TrayRoute("R", "R000", "R002")], [Load("Cat 6A", "R", 200)])
    >>> for row in compare(one, one.add_level().spread()):
    ...     print(row["level"], row["before_pct"], row["after_pct"], row["change_pct"])
    1 30.4 15.2 -15.2
    2 None 15.2 None
    """
    a = {(f.pathway, f.level): f for f in before.fills()}
    b = {(f.pathway, f.level): f for f in after.fills()}
    out = []
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        out.append({
            "pathway": k[0], "level": k[1],
            "before_cables": x.cables if x else None, "after_cables": y.cables if y else None,
            "before_pct": x.fill_pct if x else None, "after_pct": y.fill_pct if y else None,
            "change_pct": round(y.fill_pct - x.fill_pct, 2) if x and y else None,
            "before_status": x.status if x else None, "after_status": y.status if y else None,
        })  # fmt: skip
    return out


__all__ = ["LevelFill", "Load", "TrayAssembly", "TrayRoute", "TrayStudy", "compare", "tray_nodes",
           "tray_study"]  # fmt: skip
