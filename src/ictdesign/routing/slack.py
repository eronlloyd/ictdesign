"""Slack stores and loops (#605, R12; rows L1 to L5 of #534).

A **slack store** is a place where cable can be coiled: a vertical cable manager's slack spools
or a slack bay beside a cabinet (``at="rack:A01"``), or a tray's coil zone (``at="pathway:Feed"``).
It has the least coil diameter it gives (``coil_diameter_mm``, the spool's) and how much cable it
holds (``capacity_mm``, of cable length, every cable of a bundle counted).

A cable asks for slack (``Ask``) at its ``a`` or ``b`` end, or ``before-riser``: before the
first change of level on its way. ``place`` takes each cable of an assignment in the order it
was routed and puts each of its loops in a store:

* **At an end** (L1): a store at that end's rack. The loop's length adds to the cable's.
* **Before a riser** (L5): the last store on the way before the first riser edge, never one
  after it; a store at the ``a`` rack counts as the first place on the way.
* **Coil diameter** (L2): a store whose coil is under twice the cable's least bend radius
  (``pathways.routing.bend_radius``) is refused for it, and the next store tried; with none
  left, a problem names the stores refused and why.
* **Capacity** (L3): stores fill in assignment order; a store too full for a loop is passed
  over for the next, and the problem names it.
* **Droops** (L4): with ``droop_mm``, each drop over a waterfall gains a service loop of that
  length, coiled round the larger of the waterfall's radius and the cable's bend radius.

Every row's numbers are the caller's, so a plan states what it used.

``place`` never moves a cable. ``assign_with_slack`` does: where the cheapest way has a riser
and no store before it, it looks for the cheapest way that passes a store with room first.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> from ictdesign.routing.catalog import hall
>>> lay = hall(1, 3)
>>> a = assign(build(lay), lay, [Request("C1", "rack:R000", "rack:R002",
...                                      CableLine.of("cat6a", 1))])
>>> s = place(a, [Store("VCM-R000", "rack:R000", coil_diameter_mm=150, capacity_mm=60000)],
...           [Ask("C1", 3000, "a")])
>>> s.loops[0].store, s.loops[0].length_mm, s.length_mm("C1") - a.route("C1").length_mm
('VCM-R000', 3000, 3000)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..pathways.routing import bend_radius
from ..problems import Problem as BaseProblem
from .assign import Assignment, Placed, Request, _Capacity, _fills, _State, assign
from .graph import Edge, Graph, RoutingError, digest
from .rules import Rules
from .search import DONE, Route, _limited, _route, _search

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.floor import Layout


WHERE = ("a", "b", "before-riser")
STORE_KINDS = ("spools", "slack-bay", "coil-zone")


@dataclass(frozen=True, slots=True)
class Store:
    """A place to coil slack: its ``name``, where it is (``at``: a rack key, for spools or a
    slack bay beside that rack, or ``pathway:<name>`` for a coil zone on that tray), its
    ``kind``, the coil diameter it gives and the cable length it holds."""

    name: str
    at: str
    coil_diameter_mm: float
    capacity_mm: int
    kind: str = "spools"

    def __post_init__(self):
        if self.kind not in STORE_KINDS:
            raise RoutingError(f"Store {self.name}: kind is one of {', '.join(STORE_KINDS)}.")
        if not self.at.startswith(("rack:", "pathway:")):
            raise RoutingError(f"Store {self.name}: at is a rack key or pathway:<name>.")
        if self.coil_diameter_mm <= 0 or self.capacity_mm <= 0:
            raise RoutingError(f"Store {self.name}: coil_diameter_mm and capacity_mm are > 0.")


@dataclass(frozen=True, slots=True)
class Ask:
    """Slack asked for: ``length_mm`` of it on cable ``cable``, at its ``a`` or ``b`` end or
    ``before-riser``."""

    cable: str
    length_mm: int
    where: str = "a"

    def __post_init__(self):
        if self.where not in WHERE:
            raise RoutingError(f"Slack for {self.cable}: where is one of {', '.join(WHERE)}.")
        if self.length_mm <= 0:
            raise RoutingError(f"Slack for {self.cable}: length_mm must be more than 0.")


@dataclass(frozen=True, slots=True)
class Loop:
    """A loop placed: the ``cable``, the ``store`` (or the waterfall's key, for a droop), its
    ``length_mm`` (each cable of a bundle), the coil diameter, and ``where`` it was asked."""

    cable: str
    store: str
    length_mm: int
    coil_diameter_mm: float
    where: str


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Slack that found no store: ``kind`` ``no-store``, the cable in ``refs``."""


@dataclass(frozen=True)
class Plan:
    """What ``place`` did: the ``loops`` placed (in assignment order), the ``droops`` at
    waterfalls, the ``problems``, each store's cable length ``used`` and each cable's route
    length (``routed``)."""

    loops: tuple[Loop, ...]
    droops: tuple[Loop, ...]
    problems: tuple[Problem, ...]
    used: dict[str, int]
    routed: dict[str, int]

    def length_mm(self, cable: str) -> int:
        """Cable ``cable``'s length: its route, slack at both ends, loops and droops."""
        extra = sum(lp.length_mm for lp in (*self.loops, *self.droops) if lp.cable == cable)
        return self.routed[cable] + extra


def _position(route, store: Store, riser: int | None = None) -> int | None:
    """Where on ``route`` the store sits, as an edge index: -1 at its ``a`` rack, the last edge
    on its pathway (before edge ``riser``, when given), len(edges) at its ``b`` rack; None when
    it is not on the way."""
    if store.at == route.a:
        return -1
    if store.at == route.b:
        return len(route.edges)
    name = store.at.removeprefix("pathway:")
    at = [i for i, e in enumerate(route.edges[:riser]) if e.pathway == name and e.kind == "run"]
    return at[-1] if at else None


def place(assignment: Assignment, stores: Sequence[Store], asks: Sequence[Ask], *,
          droop_mm: int = 0) -> Plan:  # fmt: skip
    """Put each slack loop asked for in a store, cable by cable in the order ``assignment``
    (``routing.assign``) placed them, and a droop of ``droop_mm`` at each waterfall a cable
    drops over; see the module for the rules.

    Parameters
    ----------
    assignment
        The cables assigned (``routing.assign``).
    stores
        The slack stores, tried in the order given where two are as good.
    asks
        The slack asked for.
    droop_mm
        The service loop at each waterfall drop, 0 for none.

    Returns
    -------
    Plan
        The loops, droops, problems and what each store holds.

    Raises
    ------
    RoutingError
        If two stores share a name, or an ask names a cable that was not assigned.
    """
    names = [s.name for s in stores]
    if len(set(names)) != len(names):
        raise RoutingError("Two slack stores share a name.")
    placed = {p.request.name: p for p in assignment.placed}
    for ask in asks:
        if ask.cable not in placed:
            raise RoutingError(f"Slack asked for {ask.cable}, which was not assigned.")
    used = dict.fromkeys(names, 0)
    loops: list[Loop] = []
    droops: list[Loop] = []
    problems: list[Problem] = []
    routed: dict[str, int] = {}
    for p in assignment.placed:
        r, line = p.route, p.request.cable
        if r is None:
            continue
        name = p.request.name
        routed[name] = r.length_mm
        bend, _ = bend_radius(line)
        need = 2 * (bend or 0.0)
        for ask in (a for a in asks if a.cable == name):
            riser = next((i for i, e in enumerate(r.edges) if e.kind == "riser"), None)
            ranked = []
            for k, s in enumerate(stores):
                at = _position(r, s, riser if ask.where == "before-riser" else None)
                if at is None:
                    continue
                if (ask.where == "a" and s.at != r.a) or (ask.where == "b" and s.at != r.b):
                    continue
                if ask.where == "before-riser" and (riser is None or at >= riser):
                    continue
                ranked.append((-at if ask.where == "before-riser" else 0, k, s))
            why = []
            for _, _, s in sorted(ranked, key=lambda t: t[:2]):
                coil = ask.length_mm * line.count
                if s.coil_diameter_mm < need:
                    why.append(
                        f"{s.name}'s {s.coil_diameter_mm:g} mm coils are under the "
                        f"{need:g} mm this cable needs (twice its bend radius)"
                    )
                    continue
                if used[s.name] + coil > s.capacity_mm:
                    why.append(
                        f"{s.name} has {s.capacity_mm - used[s.name]} mm left of "
                        f"{s.capacity_mm} mm, under the {coil} mm asked"
                    )
                    continue
                used[s.name] += coil
                loops.append(Loop(name, s.name, ask.length_mm, s.coil_diameter_mm, ask.where))
                break
            else:
                where = {"a": f"at {r.a}", "b": f"at {r.b}",
                         "before-riser": "before its riser"}[ask.where]  # fmt: skip
                if ask.where == "before-riser" and riser is None:
                    where = "before a riser, but its way has none"
                reason = "; ".join(why) or "no store there"
                problems.append(Problem("no-store", f"{name}: no store for {ask.length_mm} mm "
                                        f"of slack {where}: {reason}.", refs=(name,)))  # fmt: skip
        if droop_mm > 0:
            for e in r.edges:
                if e.kind == "drop" and e.plane == "vertical" and e.radius_mm:
                    d = 2 * max(float(e.radius_mm), bend or 0.0)
                    droops.append(Loop(name, e.key, droop_mm, d, "droop"))
    return Plan(tuple(loops), tuple(droops), tuple(problems), used, routed)


def assign_with_slack(graph: Graph, layout: Layout, requests: Sequence[Request],
                      stores: Sequence[Store], asks: Sequence[Ask], *, droop_mm: int = 0,
                      rules: Rules | None = None, standard: str = "tia",
                      fill_limit_pct: float | None = None,
                      conduits: Mapping[str, tuple[str, int]] | None = None,
                      congestion_factor: float = 1.0,
                      iterations: int = 8) -> tuple[Assignment, Plan]:  # fmt: skip
    """Route the cables (``routing.assign``) and place their slack (``place``), sending a cable
    another way where its own has no store for the slack it asks for before a riser.

    Each such cable in turn, in the order routed, takes the cheapest way that passes a coil zone
    with room for its loop, wide enough for its bend radius, before its first riser. The other
    cables stay where they are, so it only takes runs with room left, and its loops count
    toward its ``max_length_mm``. It keeps its first way when there is no such way, when the way
    would pass the same place twice, or when moving it would leave as many loops without a store.

    >>> from ictdesign.cabling.cables import CableLine
    >>> from ictdesign.routing import build
    >>> from ictdesign.routing.catalog import hall
    >>> lay = hall(1, 3)
    >>> a, s = assign_with_slack(build(lay), lay, [Request("C1", "rack:R000", "rack:R002",
    ...                                                    CableLine.of("cat6a", 1))],
    ...                          [Store("VCM-R000", "rack:R000", 150, 60000)], [Ask("C1", 3000)])
    >>> s.length_mm("C1") - a.route("C1").length_mm
    3000

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    layout
        The layout it was built from.
    requests
        The cables to route; names must differ.
    stores
        The slack stores, as for ``place``.
    asks
        The slack asked for.
    droop_mm
        The service loop at each waterfall drop, 0 for none.
    rules
        As for ``routing.assign``, like the options after it.
    standard
        The tray fill standard.
    fill_limit_pct
        A project's own tray fill limit.
    conduits
        Each conduit pathway's type and metric size.
    congestion_factor
        How much a run's fill adds to its cost.
    iterations
        The most rounds of rip-up and reroute.

    Returns
    -------
    tuple[Assignment, Plan]
        The cables as routed in the end, and their slack.

    Raises
    ------
    RoutingError
        If two requests or two stores share a name, or an ask names a cable not in ``requests``.
    """
    rules = rules if rules is not None else Rules(layout)
    got = assign(graph, layout, requests, rules=rules, standard=standard,
                 fill_limit_pct=fill_limit_pct, conduits=conduits,
                 congestion_factor=congestion_factor, iterations=iterations)  # fmt: skip
    plan = place(got, stores, asks, droop_mm=droop_mm)
    setup = (layout, standard, fill_limit_pct, conduits or {}, congestion_factor)
    for k, p in enumerate(got.placed):
        mine = [a for a in asks if a.cable == p.request.name]
        short = [x for x in plan.problems if x.refs == (p.request.name,)]
        if p.route is None or not short or not any(a.where == "before-riser" for a in mine):
            continue
        state = _State(*setup)
        for q in got.placed:
            if q.route is not None and q is not p:
                state.add(q.route, q.request.cable, q.request.segregation)
        way = _past_a_store(graph, p, mine, stores, plan.used, rules, state)
        if way is None:
            continue
        state.add(way, p.request.cable, p.request.segregation)
        placed = (*got.placed[:k], Placed(p.request, way), *got.placed[k + 1 :])
        moved = replace(got, placed=placed, fills=tuple(_fills(state, placed)))
        again = place(moved, stores, asks, droop_mm=droop_mm)
        if len(again.problems) < len(plan.problems):
            got, plan = moved, again
    risers = {p.request.name for p in got.placed
              if p.route and any(e.kind == "riser" for e in p.route.edges)}  # fmt: skip
    plan = replace(plan, problems=tuple(
        replace(x, message=f"{x.message} No other way with room passes one that can take it.")
        if "before its riser" in x.message and x.refs[0] in risers else x
        for x in plan.problems))  # fmt: skip
    stamp = digest({"assignment": got.stamp, "stores": [repr(s) for s in stores],
                    "asks": [repr(a) for a in asks], "droop_mm": droop_mm,
                    "routes": [p.route.stamp if p.route else p.reason
                               for p in got.placed]})  # fmt: skip
    return replace(got, stamp=stamp), plan


def _past_a_store(graph: Graph, placed: Placed, asks: Sequence[Ask],
                  stores: Sequence[Store], used: Mapping[str, int], rules: Rules,
                  state: _State) -> Route | None:  # fmt: skip
    """The cheapest way for ``placed``'s cable past a coil zone that can take its loop, then up
    or down a riser; None when there is none."""
    req, old = placed.request, placed.route
    assert old is not None
    if not any(e.kind == "riser" for e in old.edges):
        return None  # no riser to leave slack before
    need = old.bend_radius_mm
    coil = min(a.length_mm for a in asks if a.where == "before-riser") * req.cable.count
    zones = {
        s.at.removeprefix("pathway:")
        for s in stores
        if s.at.startswith("pathway:")
        and s.coil_diameter_mm >= 2 * need
        and used[s.name] + coil <= s.capacity_mm
    }
    if not zones:
        return None

    def gate(step: int, e: Edge) -> int | None:
        if step == 0:
            if e.kind == "riser":
                return None  # a riser with no store before it
            return 1 if e.kind == "run" and e.pathway in zones else 0
        return DONE if e.kind == "riser" else step

    mine = rules.for_listing(req.listing) if req.listing else rules
    cap = _Capacity(mine, state, req.cable, frozenset(), segregation=req.segregation)
    limit = None
    if req.max_length_mm is None:
        found = _search(graph, req.a, req.b, need, cap, gate=gate)
    else:
        limit = req.max_length_mm - sum(a.length_mm for a in asks)
        found = _limited(graph, req.a, req.b, need, cap, frozenset(),
                         limit - 2 * req.slack_mm, gate)  # fmt: skip
    if found is None or len(set(found[1])) < len(found[1]):
        return None
    cost, path, taken = found
    return _route(graph, req.a, req.b, path, taken, cost, req.slack_mm, need, cap,
                  max_length_mm=limit, solver={"past": sorted(zones)})  # fmt: skip


__all__ = ["STORE_KINDS", "WHERE", "Ask", "Loop", "Plan", "Problem", "Store",
           "assign_with_slack", "place"]  # fmt: skip
