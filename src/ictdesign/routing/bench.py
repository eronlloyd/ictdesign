"""Benchmarks for the routing engine on generated data halls (#605, R14).

``measure`` builds a hall (``routing.catalog.hall``), routes one cable corner to corner and
assigns a batch of cables pseudo-randomly paired by a seed, and reports two kinds of number:
the states the searches settled and the edges they relaxed (``routing.core.counting``), which
are the same on every machine and under every hash seed, so a test can pin them; and the wall
times, which are not, so only the benchmark script (``scripts/bench_routing.py``) and the
nightly workflow report them.

>>> m = measure(2, 4, cables=6)
>>> m.cabinets, m.placed, m.route_settled > 0, m.assign_settled > m.route_settled
(8, 6, True, True)
"""

import random
import time
from dataclasses import asdict, dataclass

from .catalog import hall
from .core import counting

SIZES: tuple[tuple[int, int, int], ...] = ((4, 10, 50), (8, 20, 200), (20, 40, 400),
                                           (40, 80, 800))  # fmt: skip
"""The benchmark halls: rows, cabinets in each row and cables assigned; 40, 160, 800 and
3,200 cabinets."""

P1: tuple[int, int, int] = (20, 40, 1000)
"""Row P1 of the test catalog: 800 cabinets and 1,000 cables, whose work must stay within a
recorded budget."""


@dataclass(frozen=True, slots=True)
class Measure:
    """One benchmark: the hall's size (``cabinets``, graph ``nodes`` and ``edges``), the
    states settled and edges relaxed by one corner-to-corner route (``route_settled``,
    ``route_relaxed``) and by assigning ``cables`` cables (``assign_settled``,
    ``assign_relaxed``, ``placed`` of them routed), the route's length, the
    assignment's ``stamp``, and the wall time of each step in seconds."""

    rows: int
    per: int
    cabinets: int
    nodes: int
    edges: int
    cables: int
    placed: int
    route_length_mm: int
    route_settled: int
    route_relaxed: int
    assign_settled: int
    assign_relaxed: int
    stamp: str
    build_s: float
    route_s: float
    assign_s: float

    def counts(self) -> dict:
        """The numbers that are the same on every machine: all but the times."""
        return {k: v for k, v in asdict(self).items() if not k.endswith("_s")}


def measure(rows: int, per: int, *, cables: int = 50, seed: int = 0) -> Measure:
    """Build a hall of ``rows`` rows of ``per`` cabinets, route its first cabinet to its last
    and assign ``cables`` cat6a cables between cabinets paired by ``seed``."""
    from ..cabling.cables import CableLine
    from .assign import Request, assign
    from .graph import build
    from .search import shortest

    lay = hall(rows, per, seed=seed)
    t0 = time.perf_counter()
    g = build(lay)
    t1 = time.perf_counter()
    racks = sorted(g.racks)
    with counting() as one:
        r = shortest(g, racks[0], racks[-1])
    t2 = time.perf_counter()
    rng = random.Random(seed)
    cable = CableLine.of("cat6a", 1)
    reqs = []
    for k in range(cables):
        a, b = rng.sample(racks, 2)
        reqs.append(Request(f"C{k:05d}", a, b, cable))
    with counting() as many:
        done = assign(g, lay, reqs)
    t3 = time.perf_counter()
    placed = sum(p.route is not None for p in done.placed)
    times = (round(t1 - t0, 3), round(t2 - t1, 3), round(t3 - t2, 3))
    return Measure(rows, per, len(g.racks), len(g.nodes), len(g.edges), cables, placed,
                   r.length_mm, one[0], one[1], many[0], many[1], done.stamp, *times)  # fmt: skip


__all__ = ["P1", "SIZES", "Measure", "measure"]
