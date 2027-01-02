"""The best few routes between two racks, in order: the winner and its runners-up.

``shortest`` gives the one cheapest route. ``ranked(graph, a, b, count)`` gives the ``count``
cheapest, each a different sequence of nodes, in the same total order (violations, cost,
length, mated pairs, penetrations, hops, node ids), so the list is the same every time and its
first route is the one ``shortest`` gives.

It is Yen's algorithm on the search's own states (a node, the fitting the cable is inside and
the way it came in): each route after the first leaves an earlier one at some point and takes
the cheapest way on from there that no earlier route took. A route never passes the same state
twice, so it never goes round a loop of tray to come back to where it was.

>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("X3")
>>> [(r.length_mm, r.cost.hops) for r in ranked(build(f.layout), f.a, f.b, 2)]
[(9300, 10), (9300, 10)]
"""

from __future__ import annotations

import heapq
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from . import core
from .graph import Graph, RoutingError
from .search import Cost, Judge, Route, _bound, _expander, _key, _route, start

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine


Chain = tuple[tuple[str, str, str], ...]  # the edges between two states: key and ends
Step = tuple[Any, Any, Any]  # the state left, the edges taken, the label they end at


def _ids(taken: Any) -> Chain:
    return tuple((e.key, e.a, e.b) for e in taken)


def ranked(graph: Graph, a: str, b: str, count: int = 3, *, slack_mm: int = 0,
           cable: CableLine | None = None, bend_radius_mm: float | None = None,
           rules: Judge | None = None,
           avoid: frozenset[str] = frozenset()) -> tuple[Route, ...]:  # fmt: skip
    """The ``count`` cheapest routes from rack ``a`` to rack ``b``, cheapest first.

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    a
        The key of the rack they start from.
    b
        The key of the rack they end at.
    count
        How many routes at most, 1 or more.
    slack_mm
        The slack left at each end, added to the length.
    cable
        The cable, whose least bend radius every turn must keep.
    bend_radius_mm
        The least inside radius every turn must keep, in place of the cable's.
    rules
        The rules they keep, as for ``shortest``.
    avoid
        Keys of components no route may use.

    Returns
    -------
    tuple[Route, ...]
        The routes; fewer than ``count`` when there are no more, none when nothing joins them.

    Raises
    ------
    RoutingError
        If ``count`` is under 1, or a rack is not in the graph.
    """
    if count < 1:
        raise RoutingError("count is 1 or more.")
    need = bend_radius_mm
    if need is None and cable is not None:
        from ..pathways.routing import bend_radius

        need = bend_radius(cable)[0]
    need = need or 0.0
    expand = _expander(graph, a, b, need, rules, avoid)
    bound = _bound(graph, b)

    def onward(before: list[Step], here: Any, label: Any, used: set[Chain]) -> list[Step] | None:
        """The cheapest way from state ``here`` to ``b``, its first step not in ``used`` and
        through none of the states ``before``: each step as (state left, edges, label at its
        end), and the last label."""
        past = {here, *(s for s, _, _ in before)}

        def steps(state: Any, lab: Any) -> Iterator[Step]:
            for state2, lab2, taken in expand(state, lab):
                if state2 in past or (state == here and _ids(taken) in used):
                    continue
                yield state2, lab2, taken

        found = core.search([(here, label)], steps, goal=lambda s: s[0] == b, key=_key,
                            bound=bound)  # fmt: skip
        if found.state is None:
            return None
        states = found.path()
        more = [(s, taken, found.labels[t])
                for (s, taken), t in zip(found.steps(), states[1:], strict=True)]  # fmt: skip
        return [*before, *more]

    def lead_to(way: list[Step], i: int) -> tuple[Chain, ...]:
        return tuple(_ids(taken) for _, taken, _ in way[:i])

    origin = (start(a), (Cost(), (a,)))
    way = onward([], *origin, set())
    kept: list[list[Step]] = []
    heap: list[Any] = []
    seen: set[tuple[str, ...]] = set()
    tie = 0
    while way is not None:
        kept.append(way)
        seen.add(way[-1][2][1])
        if len(kept) == count:
            break
        for i, (here, _, _) in enumerate(way):
            lead = lead_to(way, i)
            used = {_ids(w[i][1]) for w in kept if len(w) > i and lead_to(w, i) == lead}
            label = way[i - 1][2] if i else origin[1]
            other = onward(way[:i], here, label, used)
            if other is not None:
                tie += 1
                heapq.heappush(heap, (_key(None, other[-1][2]), tie, other))
        way = None
        while heap and way is None:
            _, _, way = heapq.heappop(heap)
            if way[-1][2][1] in seen:
                way = None
    return tuple(
        _route(graph, a, b, w[-1][2][1], tuple(e for _, taken, _ in w for e in taken),
               w[-1][2][0], slack_mm, need, rules, avoid)
        for w in kept
    )  # fmt: skip


__all__ = ["ranked"]
