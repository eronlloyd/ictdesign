"""The one search core every route search in ictdesign runs on (#605, R7).

``search`` is label-setting search (Dijkstra's, or A* when given a bound): it settles states
cheapest first, and each state keeps only its best label and the state it came from, so a
path is read back once, at the end, never copied at each step. The four searches built on it
keep their own graphs, costs and tie orders, and so their answers:

* ``routing.search``, the routing engine's turn-expanded search (cost tuples, then the node
  ids, so ties cannot happen; A* with a straight-line bound);
* ``spaces.routes``, the plan network the drawings, NetBox and IFC exports measure with
  (lengths in mm, ties by the order steps were found);
* ``routing.horizontal``, laying out a J-hook run on the ceiling grid, and the cheapest ways
  from a telecom room over supports and open ceiling.

A label is any value that orders totally and only grows along a path. ``key`` orders the
heap: by default the label itself, then the order states were reached; a search whose tie
order names its states passes ``key`` to say so. With ``bound``, a lower bound on what is
still to pay, the heap orders by label plus bound (A*): the bound must never overestimate and
never fall by more than a step costs (consistent), so every state is still settled at its
best label and the answer is the one Dijkstra's would give.

>>> graph = {"a": [("b", 2), ("c", 1)], "c": [("b", 1)], "b": []}
>>> found = search([("a", 0)], lambda s, c: [(t, c + w, None) for t, w in graph[s]],
...                goal=lambda s: s == "b")
>>> found.state, found.labels["b"], found.path()
('b', 2, ['a', 'b'])
"""

import contextlib
import contextvars
import heapq
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

_TALLY: contextvars.ContextVar[list[int] | None] = contextvars.ContextVar("tally", default=None)


@contextlib.contextmanager
def counting() -> Iterator[list[int]]:
    """Count the states every search settles inside the block, and the steps it tries from them
    (the edges relaxed) (#605, R14).

    The counts are the work a search does, free of the machine it runs on, so a benchmark can
    pin them: the same layout and requests settle the same states on any computer and under any
    hash seed. Yields a list of the two running totals, states settled and steps tried; blocks
    nest, and an inner block's work counts in the outer one too.

    >>> with counting() as work:
    ...     _ = search([("a", 0)], lambda s, c: [("b", c + 1, None)] if s == "a" else [])
    >>> work
    [2, 1]
    """
    outer = _TALLY.get()
    mine = [0, 0]
    token = _TALLY.set(mine)
    try:
        yield mine
    finally:
        _TALLY.reset(token)
        if outer is not None:
            outer[0] += mine[0]
            outer[1] += mine[1]


@dataclass
class Found:
    """What a search found: the goal ``state`` it reached (None when it reached none, or was
    given no goal), each settled or reached state's best ``labels``, and how each was reached
    (``came``: the state before it and the step's payload)."""

    state: Any
    labels: dict[Any, Any]
    came: dict[Any, tuple[Any, Any]] = field(default_factory=dict)

    def steps(self, state: Any = None) -> list[tuple[Any, Any]]:
        """The steps to ``state`` (the goal by default), in order: each the state it left
        and its payload."""
        n = self.state if state is None else state
        out = []
        while n in self.came:
            before, payload = self.came[n]
            out.append((before, payload))
            n = before
        out.reverse()
        return out

    def path(self, state: Any = None) -> list[Any]:
        """The states from a source to ``state`` (the goal by default), in order."""
        n = self.state if state is None else state
        return [s for s, _ in self.steps(n)] + [n]


def search(sources: Iterable[tuple[Any, Any]],
           expand: Callable[[Any, Any], Iterable[tuple[Any, Any, Any]]], *,
           goal: Callable[[Any], bool] | None = None,
           key: Callable[[Any, Any], Any] | None = None,
           bound: Callable[[Any, Any], Any] | None = None) -> Found:  # fmt: skip
    """Settle states cheapest first from ``sources`` until one meets ``goal``.

    Parameters
    ----------
    sources
        The states to start from, each with its label.
    expand
        Each step from a settled state with its label: the next state, its label and a payload
        (what the step was, kept with the state it reaches).
    goal
        Whether a state is the goal; with none, every reachable state is settled.
    key
        How the heap orders a reached state and its label; the label itself by default, then
        the order states were reached in.
    bound
        A lower bound on the label still to come from a state (A*), as a function of the state
        and its label giving the value the heap orders by; it must be consistent.

    Returns
    -------
    Found
        The goal reached, and every label and step found on the way.
    """
    order = key if key is not None else (lambda s, lab: lab)
    if bound is not None:
        inner = order
        order = lambda s, lab: inner(s, bound(s, lab))  # noqa: E731 (one line, read once)
    labels: dict[Any, Any] = {}
    came: dict[Any, tuple[Any, Any]] = {}
    heap: list = []
    seq = 0
    for state, label in sources:
        if state not in labels or label < labels[state]:
            labels[state] = label
            seq += 1
            heapq.heappush(heap, (order(state, label), seq, state, label))
    done: set[Any] = set()
    tried = 0
    while heap:
        _, _, state, label = heapq.heappop(heap)
        if state in done or label != labels[state]:
            continue
        done.add(state)
        if goal is not None and goal(state):
            _tally(len(done), tried)
            return Found(state, labels, came)
        for nxt, lab, payload in expand(state, label):
            tried += 1
            if nxt in done or (nxt in labels and not lab < labels[nxt]):
                continue
            labels[nxt] = lab
            came[nxt] = (state, payload)
            seq += 1
            heapq.heappush(heap, (order(nxt, lab), seq, nxt, lab))
    _tally(len(done), tried)
    return Found(None, labels, came)


def _tally(settled: int, tried: int) -> None:
    tally = _TALLY.get()
    if tally is not None:
        tally[0] += settled
        tally[1] += tried


__all__ = ["Found", "counting", "search"]
