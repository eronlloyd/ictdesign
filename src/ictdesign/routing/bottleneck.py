"""Bottlenecks: the trays a set of cables must pass that can't hold them all.

When ``routing.assign`` leaves cables out for want of room, more searching may place them, or
nothing can. ``bottlenecks`` tells the two apart where it can prove it. Take some runs out of
the graph: every cable whose two ends that leaves apart must pass at least one of them, so no
routing places more of those cables than the runs hold together. Each ``Bottleneck`` names such
runs, the cables that ``need`` them and the cables they hold; the difference, ``short``, is left
out however the cables are routed.

The runs tried are each full run on its own, and each group of full runs that together close
off a part of the graph (two tray tiers side by side, say). The bottlenecks given share no
cable, so their ``short`` adds up to a proven least number of cables left out. It is a proof in
one direction only: no bottleneck found doesn't mean that the cables fit.

``assign`` stops negotiating once no more cables than that are left out, and ``demand.plan``
splits no more bundles than can still find room. ``assign`` keeps the bottlenecks it found:

>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import assign
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("F3")
>>> a = assign(build(f.layout), f.layout, f.requests, **f.options)
>>> [(b.pathways, b.need, b.holds, b.short) for b in a.bottlenecks]
[(('C1',), 7, 6, 1)]
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .graph import Graph

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from .assign import Request, _State

MOST = 100_000  # the most cables one line counts (``CableLine``)


@dataclass(frozen=True, slots=True)
class Bottleneck:
    """Runs that can't hold the cables that must pass them: their component ``keys`` and
    ``pathways``, the ``cable`` (its label), how many of it ``need`` to pass, how many the
    runs hold together at their limits (``holds``) and the ``requests`` those cables are, by
    name."""

    keys: tuple[str, ...]
    pathways: tuple[str, ...]
    cable: str
    need: int
    holds: int
    requests: tuple[str, ...] = ()

    @property
    def short(self) -> int:
        """The cables left out, however they are routed."""
        return self.need - self.holds


def _parts(graph: Graph, out: frozenset[str]) -> dict[str, int]:
    """Each node's part of the graph once the runs ``out`` are gone. A route never passes
    through a rack, so racks join nothing and have no part of their own."""
    part: dict[str, int] = {}
    for n, node in graph.nodes.items():
        if n in part or node.kind == "rack":
            continue
        part[n] = k = len(part)
        todo = [n]
        while todo:
            here = todo.pop()
            for e in graph.edges_at(here):
                nxt = e.other(here)
                if nxt in part or e.key in out or graph.nodes[nxt].kind == "rack":
                    continue
                part[nxt] = k
                todo.append(nxt)
    return part


def _reach(graph: Graph, rack: str, part: dict[str, int], out: frozenset[str]) -> set[int]:
    """The parts a cable may enter from ``rack``."""
    return {part[n] for e in graph.edges_at(rack)
            if e.key not in out and (n := e.other(rack)) in part}  # fmt: skip


def _apart(graph: Graph, requests: Iterable[Request], out: frozenset[str]) -> list[Request]:
    """The requests with no way between their ends but through the runs ``out``."""
    part = _parts(graph, out)
    ends = {r for req in requests for r in (req.a, req.b)}
    reach = {r: _reach(graph, r, part, out) for r in ends}
    straight = {frozenset((e.a, e.b)) for r in ends for e in graph.edges_at(r)
                if e.key not in out}  # fmt: skip
    return [q for q in requests
            if not reach[q.a] & reach[q.b] and frozenset((q.a, q.b)) not in straight]  # fmt: skip


def _holds(state: _State, pathway: str, line: CableLine) -> int | None:
    """The most cables like ``line`` that a run of ``pathway`` holds alone, or None where it
    has no fill rule."""
    # a conduit's limit is lowest for two cables (NEC Chapter 9), and a third of another kind
    # raises it again: take the limit for three from two on, which is never too strict
    limits = {n: got[1] for n in (1, 3)
              if (got := state.measure(pathway, [replace(line, count=n)]))}  # fmt: skip
    if not limits:
        return None

    def fits(n: int) -> bool:
        fill, _, depth = state.measure(pathway, [replace(line, count=n)])
        return fill <= limits[min(n, 2) * 2 - 1] and (
            depth is None or depth <= state.max_depth_mm)  # fmt: skip

    lo, hi = 0, 1
    while hi < MOST and fits(hi):
        lo, hi = hi, min(2 * hi, MOST)
    if hi == MOST and fits(hi):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid)
    return lo


def _groups(graph: Graph, full: frozenset[str]) -> list[frozenset[str]]:
    """The sets of full runs to try: each alone, and those around each part of the graph that
    taking them all out closes off."""
    around: dict[int, set[str]] = {}
    part = _parts(graph, full)
    for e in graph.edges:
        if e.key in full and e.a in part and e.b in part and part[e.a] != part[e.b]:
            around.setdefault(part[e.a], set()).add(e.key)
            around.setdefault(part[e.b], set()).add(e.key)
    found = {frozenset((k,)) for k in full} | {frozenset(v) for v in around.values()}
    return sorted(found, key=lambda s: (len(s), sorted(s)))


def bottlenecks(graph: Graph, requests: Sequence[Request], left_out: Sequence[Request],
                state: _State) -> tuple[tuple[Bottleneck, ...], int]:  # fmt: skip
    """The bottlenecks that ``left_out`` met, and the fewest cables any routing leaves out.

    Parameters
    ----------
    graph
        The routing graph.
    requests
        Every request that could have a route if there were room, those left out included.
    left_out
        The requests left out for want of room.
    state
        The cables in each run after the pass that left them out.

    Returns
    -------
    tuple
        The bottlenecks, the shortest of room first, no cable in two of them; and the cables
        certain to be left out when each request goes whole or not at all. That is at least
        the sum of their ``short``, since bundles seldom fill a run exactly.
    """
    runs = {e.key: e for e in graph.edges if e.kind == "run"}
    tried: list[tuple[dict[str, str], list[int], list[Request]]] = []
    for kind in sorted({(r.cable.label, r.cable.od_mm) for r in left_out}):
        mine = [r for r in requests if (r.cable.label, r.cable.od_mm) == kind]
        least = min((r.cable for r in left_out if (r.cable.label, r.cable.od_mm) == kind),
                    key=lambda c: c.count)  # fmt: skip
        full = frozenset(k for k, e in runs.items() if state.full(e, least)[0])
        room: dict[str, int | None] = {}
        for group in _groups(graph, full):
            ways = {k: runs[k].pathway for k in sorted(group)}
            for w in ways.values():
                if w not in room:
                    room[w] = _holds(state, w, least)
            caps = [room[w] for w in ways.values()]
            known = [c for c in caps if c is not None]
            if len(known) == len(caps):
                tried.append((ways, known, _apart(graph, mine, group)))

    found: list[Bottleneck] = []
    certain = 0
    used: set[str] = set()
    while True:
        best = None
        for ways, known, must in tried:
            rest = [r for r in must if r.name not in used]
            need = sum(r.cable.count for r in rest)
            short = need - sum(known)
            if short > 0 and (best is None or short > best[0]):
                best = (short, ways, known, rest, need)
        if best is None:
            return tuple(found), certain
        _, ways, known, rest, need = best
        size = math.gcd(*(r.cable.count for r in rest))  # a run holds whole bundles only
        certain += need - sum(size * (c // size) for c in known)
        used |= {r.name for r in rest}
        names = tuple(dict.fromkeys(ways.values()))
        found.append(Bottleneck(tuple(ways), names, rest[0].cable.label, need, sum(known),
                                tuple(r.name for r in rest)))  # fmt: skip


__all__ = ["Bottleneck", "bottlenecks"]
