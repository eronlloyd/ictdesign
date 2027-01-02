"""Why a route is the one it is: the narrative of a routing request, as data and as prose.

``explain(graph, a, b, ...)`` routes as ``shortest`` does and says how it got there:

* the rules it applied, each with its kind and source;
* what the rules took out of the search, and why;
* the route, its cost and what the rules found on it;
* the best **alternatives**: the routes that came next, cheapest first (``routing.ranked``),
  each with the first component of the winner it keeps off, then the components it can't do
  without; each says the part of the tie order it lost on (violations, cost, length, mated
  pairs, penetrations, hops, node ids) and by how much. With a ``max_length_mm`` they are the
  best route that avoids each component in turn, so a runner-up may be missing.

The same request always gives the same narrative, word for word.

>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("S3")
>>> n = explain(build(f.layout), f.a, f.b, rules=f.make_rules())
>>> n.alternatives[0].lost_on
'pruned'
>>> print(n.text().splitlines()[0])
Route from rack:A01 to rack:A02: 10.9 m, 10 hops, 0 violations.
"""

import dataclasses
from dataclasses import dataclass, fields
from typing import Any

from ..precision import fmt
from .graph import Graph, RoutingError
from .ranked import ranked
from .search import Cost, Route, edge_cost, shortest


@dataclass(frozen=True, slots=True)
class Alternative:
    """A route the winner beat: what it ``avoids`` (the first of the winner's component keys it
    keeps off, or "" when it takes another way through the same ones), the
    ``route`` (None when there is none), and the part of the order it ``lost_on`` with how much
    worse it is there (``by``). ``lost_on`` is ``pruned`` when the only way
    round it is a route the rules rule out."""

    avoids: str
    route: Route | None
    lost_on: str
    by: int


@dataclass(frozen=True)
class Narrative:
    """The narrative of one request: the ``route``, the ``rules`` applied (slug, kind,
    source), what they ``pruned`` and the ``alternatives``."""

    route: Route
    rules: tuple[tuple[str, str, str], ...]
    pruned: tuple
    alternatives: tuple[Alternative, ...]

    def data(self) -> dict:
        """The narrative as plain data, for JSON."""
        r = self.route
        return {
            "a": r.a, "b": r.b, "length_mm": r.length_mm, "stamp": r.stamp,
            "cost": {f.name: getattr(r.cost, f.name) for f in fields(r.cost)},
            "keys": list(r.keys),
            "rules": [list(x) for x in self.rules],
            "pruned": [[f.rule, f.key, f.message] for f in self.pruned],
            "findings": [[f.rule, f.action, f.key, f.message, f.severity] for f in r.findings],
            "alternatives": [{"avoids": x.avoids, "lost_on": x.lost_on, "by": x.by,
                              "keys": list(x.route.keys) if x.route else None,
                              "length_mm": x.route.length_mm if x.route else None}
                             for x in self.alternatives],
        }  # fmt: skip

    def text(self) -> str:
        """The narrative in sentences, one fact to a line."""
        r = self.route
        lines = [f"Route from {r.a} to {r.b}: {fmt(r.length_mm / 1000, 'length_m')}, "
                 f"{r.cost.hops} hops, "
                 f"{r.cost.violations} violations."]  # fmt: skip
        lines.append("Through " + ", ".join(k for k in r.keys if not k.startswith("rack:")) + ".")
        if self.rules:
            lines.append("Rules applied: " + ", ".join(f"{s} ({k})" for s, k, _ in self.rules)
                         + ".")  # fmt: skip
        for f in self.pruned:
            lines.append(f"Ruled out: {f.message}")
        for f in r.findings:
            lines.append(f"{_what(f)}: {f.message}")
        for x in self.alternatives:
            if x.route is None and x.lost_on == "pruned":
                lines.append(f"Avoiding {x.avoids}: no route the rules allow.")
            elif x.route is None:
                lines.append(f"Avoiding {x.avoids}: no route.")
            elif x.lost_on == "pruned":
                lines.append(f"Without its rules: {fmt(x.route.length_mm / 1000, 'length_m')}, "
                             f"ruled out at "
                             f"{x.avoids}.")  # fmt: skip
            else:
                what = f"Avoiding {x.avoids}" if x.avoids else "Another way through the same trays"
                if x.avoids == "nothing":
                    what = "The shortest"
                lines.append(f"{what}: {fmt(x.route.length_mm / 1000, 'length_m')}, lost on "
                             f"{x.lost_on.replace('_', ' ')} by {x.by}.")  # fmt: skip
                lines += [f"  {_what(f)}: {f.message}" for f in x.route.findings]
        return "\n".join(lines)


def _what(f) -> str:
    """A finding's action as a narrative line starts it: ``Problem (minor)`` for a minor one."""
    what = f.action.capitalize()
    return f"{what} (minor)" if f.severity == "minor" else what


def _lost_on(win: Route, alt: Route) -> tuple[str, int]:
    for f in fields(Cost):
        a, b = getattr(win.cost, f.name), getattr(alt.cost, f.name)
        if a != b:
            return f.name, b - a
    return "node_ids", 0


def explain(graph: Graph, a: str, b: str, *, alternatives: int = 3, **kw: Any) -> Narrative:
    """Route from rack ``a`` to rack ``b`` as ``shortest`` does (``kw`` goes to it) and say
    why: the rules, what they pruned, and up to ``alternatives`` routes it beat.

    Parameters
    ----------
    graph
        The routing graph.
    a
        The key of the rack it starts from.
    b
        The key of the rack it ends at.
    alternatives
        How many alternatives to keep.
    **kw
        Passed on to ``shortest`` (``rules``, ``cable``, ``bend_radius_mm``, ``slack_mm``).

    Returns
    -------
    Narrative
        The narrative.
    """
    win = shortest(graph, a, b, **kw)
    rules = kw.get("rules")
    applied: tuple[tuple[str, str, str], ...] = ()
    pruned: tuple = ()
    if rules is not None:
        applied = tuple((s, r["kind"], r["source"]) for s, r in rules.rows.items())
        pruned = tuple({f.key: f for f in rules.pruned(graph)}.values())
    loose = {k: v for k, v in kw.items() if k != "rules"}
    pruned_alts = []
    if rules is not None:  # the cheapest route with no rules, when it is not the winner
        try:
            free = shortest(graph, a, b, **loose)
        except RoutingError:
            free = None
        if free is not None and free.nodes != win.nodes:
            hit = sorted({f.key for f in pruned if f.key in free.keys})
            if hit:
                pruned_alts.append(Alternative(", ".join(hit), free, "pruned", 0))
            else:  # allowed, but the rules made it dearer: score it as they do
                cost = Cost()
                for e in free.edges:
                    cost = cost + edge_cost(e) + rules.extra(e)
                soft = tuple(f for e in free.edges for f in rules.judge(e)
                             if f.action in ("penalty", "penetration", "problem"))  # fmt: skip
                scored = dataclasses.replace(free, cost=cost, findings=soft)
                pruned_alts.append(Alternative("nothing", scored, *_lost_on(win, scored)))
    seen = {win.nodes, *(x.route.nodes for x in pruned_alts if x.route)}
    found: list[Alternative] = []
    if alternatives and kw.get("max_length_mm") is None:
        keyed = {k: v for k, v in kw.items() if k != "max_length_mm"}
        for alt in ranked(graph, a, b, alternatives + 1, **keyed)[1:]:
            if alt.nodes not in seen:
                seen.add(alt.nodes)
                off = next((k for k in win.keys if k not in alt.keys), "")
                found.append(Alternative(off, alt, *_lost_on(win, alt)))
    for key in win.keys:
        if key in graph.nodes and graph.nodes[key].kind == "rack":  # it can't avoid its ends
            continue
        avoid = frozenset({key})
        try:
            alt = shortest(graph, a, b, avoid=avoid, **kw)
        except RoutingError:
            try:
                shortest(graph, a, b, avoid=avoid, **loose)
            except RoutingError:
                found.append(Alternative(key, None, "none", 0))
            else:
                found.append(Alternative(key, None, "pruned", 0))
            continue
        if alt.nodes in seen:
            continue
        seen.add(alt.nodes)
        found.append(Alternative(key, alt, *_lost_on(win, alt)))
    order = sorted(found, key=lambda x: (x.route is None, x.route.cost if x.route else Cost(),
                                          x.route.nodes if x.route else (), x.avoids))  # fmt: skip
    return Narrative(win, applied, pruned, tuple(pruned_alts + order)[:alternatives])


__all__ = ["Alternative", "Narrative", "explain"]
