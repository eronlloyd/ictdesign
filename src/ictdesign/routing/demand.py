"""Cables from the network that needs them (#605, R11): demand from a fabric, routed as
bundles, cut to stock lengths, and a bill of materials.

``demand(topology)`` reads a ``network.topology.Topology`` (``network.rail`` and
``network.clos`` build one, each device placed in its rack by ``location``) and gathers its
links between racks into one ``Bundle`` per rack pair and part: the preterminated assembly
each link takes (``data/stock_lengths.toml``), chosen by its optic's connector, fibers and
fiber, or for a link with no optic by its media. Links inside one rack are counted apart
(``Demand.local``): they never leave the rack.

``plan(graph, layout, demand)`` routes each bundle as one request (``routing.assign``),
splitting a bundle in two only where its runs have no room for it whole, and each bundle's
cables no longer than the reach of its optic or the longest stock length, whichever is less
(``Request.max_length_mm``). Each routed length is rounded up to the part's shortest stock
length that holds it (``Cut``), and ``Plan.bill`` counts the parts by length.

>>> from ictdesign.network.topology import Device, NetLink, Topology
>>> from ictdesign.routing import build
>>> from ictdesign.routing.catalog import hall
>>> lay = hall(1, 4)
>>> t = Topology("F", devices=[Device("n1", "server", location="R000"),
...                            Device("leaf1", "leaf", location="R003")],
...              links=[NetLink("n1", "leaf1", 400, count=8, optic="ndr-400g-sr4")])
>>> d = demand(t)
>>> [(b.a, b.b, b.part, b.count) for b in d.bundles]
[('rack:R000', 'rack:R003', 'mpo12-mmf', 8)]
>>> p = plan(build(lay), lay, d)
>>> [(c.count, c.routed_mm, c.stock_m) for c in p.cuts], p.bill
([(8, 3192, 5)], (('mpo12-mmf', 5, 8),))
"""

import functools
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .. import data
from .._frozen import read_only
from ..errors import ICTDesignError
from ..spaces.floor import Layout
from .assign import Assignment, Request, assign
from .graph import Graph

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..network.topology import Topology


@functools.cache
@read_only
def parts() -> dict[str, dict]:
    """The rows of ``data/stock_lengths.toml``, by slug."""
    return {r["slug"]: r for r in data.rows("stock_lengths", "part")}


def part_for(optic: str = "", media: str = "") -> str:
    """The slug of the part a link takes: by its ``optic`` (a slug of ``data/optics.toml``:
    its connector, fibers per connector and fiber type), else by its ``media``.

    >>> part_for("ndr-400g-dr4"), part_for("800gbase-sr8"), part_for(media="cat6a")
    ('mpo12-smf', 'mpo16-mmf', 'cat6a-patch')
    """
    if optic:
        from ..network.topology import optic as optic_row

        o = optic_row(optic)
        for slug, row in parts().items():
            if (row.get("connector"), row.get("fibers"), row.get("fiber")) == (
                o["connector"], o["fibers_per_connector"], o["fiber"]):  # fmt: skip
                return slug
        raise ICTDesignError(f"No part in data/stock_lengths.toml takes the optic {optic}.")
    for slug, row in parts().items():
        if media and row.get("media") == media:
            return slug
    raise ICTDesignError(f"No part in data/stock_lengths.toml for a link on {media or 'no media'}"
                         " with no optic.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Bundle:
    """The cables of one ``part`` between racks ``a`` and ``b`` (keys, ``rack:SU1-R01``):
    ``count`` of them, for the ``links`` named ``<a device>-<b device>``, none longer than
    ``reach_mm`` (the optic's reach; None when it has none)."""

    a: str
    b: str
    part: str
    count: int
    links: tuple[str, ...]
    reach_mm: int | None

    @property
    def name(self) -> str:
        """The bundle's name: its racks and part."""
        return f"{self.a.removeprefix('rack:')}~{self.b.removeprefix('rack:')}~{self.part}"


@dataclass(frozen=True, slots=True)
class Demand:
    """The ``bundles`` a fabric needs between racks, in order of their names, and how many
    links stay inside a rack (``local``, by part)."""

    bundles: tuple[Bundle, ...]
    local: tuple[tuple[str, int], ...]


def demand(topology: "Topology", *, racks: Mapping[str, str] | None = None,
           part: Callable | None = None) -> Demand:  # fmt: skip
    """The bundles ``topology``'s links need between racks.

    Parameters
    ----------
    topology
        The network (``network.topology.Topology``), each device's ``location`` its rack.
    racks
        A rack key for each location (``{"SU1-R01": "rack:A01"}``); ``rack:<location>`` for
        any not given.
    part
        The part a link takes (a function of the ``NetLink``, giving a slug of
        ``data/stock_lengths.toml``); ``part_for(link.optic, link.media)`` by default.
    """
    from ..network.topology import optic as optic_row

    racks = racks or {}
    where = {d.name: d.location for d in topology.devices}
    pick = part or (lambda k: part_for(k.optic, k.media))
    found: dict[tuple[str, str, str], list] = {}
    local: dict[str, int] = {}
    for k in topology.links:
        slug = pick(k)
        if slug not in parts():
            raise ICTDesignError(f"{slug} is not a part of data/stock_lengths.toml.")
        la, lb = where.get(k.a, ""), where.get(k.b, "")
        if not la or not lb:
            raise ICTDesignError(f"The link {k.a}-{k.b} has an end in no rack (no location).")
        if la == lb:
            local[slug] = local.get(slug, 0) + k.count
            continue
        a, b = sorted((racks.get(la, f"rack:{la}"), racks.get(lb, f"rack:{lb}")))
        reach = round(optic_row(k.optic)["reach_m"] * 1000) if k.optic else None
        got = found.setdefault((a, b, slug), [0, [], reach])
        got[0] += k.connectors if k.optic else k.count  # a cable to each connector
        got[1].append(f"{k.a}-{k.b}")
        if reach is not None:
            got[2] = reach if got[2] is None else min(got[2], reach)
    bundles = [Bundle(a, b, slug, n, tuple(sorted(names)), reach)
               for (a, b, slug), (n, names, reach) in found.items()]  # fmt: skip
    bundles.sort(key=lambda x: x.name)
    return Demand(tuple(bundles), tuple(sorted(local.items())))


@dataclass(frozen=True, slots=True)
class Cut:
    """What one routed bundle (or a part of one, ``name`` ending ``/1``, ``/2``… when split)
    takes: ``count`` of its ``part`` at ``stock_m``, for a route of ``routed_mm`` (slack
    included), leaving ``spare_mm`` each to dress or store."""

    name: str
    part: str
    count: int
    routed_mm: int
    stock_m: float
    spare_mm: int


@dataclass(frozen=True)
class Plan:
    """The ``assignment`` of the bundles, each placed bundle's ``cuts``, the ``bill`` of
    materials (part, stock length in m, quantity; by part, then length), the cables left
    out (``unplaced``: each bundle's name, how many of its cables, the first reason) and the
    rounds of splitting the plan kept (``split``)."""

    assignment: Assignment
    cuts: tuple[Cut, ...]
    bill: tuple[tuple[str, float, int], ...]
    unplaced: tuple[tuple[str, int, str], ...]
    split: int

    @property
    def stamp(self) -> str:
        """A stamp of the plan: the assignment's, with the stock rows it cut to."""
        from .graph import digest

        used = sorted({c.part for c in self.cuts})
        return digest({"assignment": self.assignment.stamp,
                       "parts": {k: parts()[k] for k in used}})  # fmt: skip


def stock(part: str, length_mm: int) -> float | None:
    """The shortest stock length of ``part`` (m) that holds ``length_mm``, or None when even
    the longest does not."""
    for m in sorted(parts()[part]["lengths_m"]):
        if m * 1000 >= length_mm:
            return m
    return None


def _request(bundle: Bundle, name: str, count: int, slack_mm: int) -> Request:
    from ..cabling.cables import CableLine

    row = parts()[bundle.part]
    longest = round(max(row["lengths_m"]) * 1000)
    limit = longest if bundle.reach_mm is None else min(longest, bundle.reach_mm)
    line = CableLine.custom(row["od_mm"], count, label=row["label"],
                            min_bend_radius_mm=row["min_bend_radius_mm"])  # fmt: skip
    return Request(name, bundle.a, bundle.b, line, slack_mm=slack_mm, max_length_mm=limit)


def plan(graph: Graph, layout: Layout, need: Demand, *, slack_mm: int = 0, splits: int = 6,
         **kw: Any) -> Plan:  # fmt: skip
    """Route ``need``'s bundles through ``layout``, cut them to stock lengths and count the
    parts.

    Parameters
    ----------
    graph
        The routing graph (``routing.build``).
    layout
        The layout it was built from.
    need
        The bundles (``demand``).
    slack_mm
        The slack left at each end of every cable.
    splits
        How many times, at most, the bundles left out for want of room (fill or stacking
        depth) are each split in two and every bundle routed again; the plan is the earliest
        round that placed the most cables. Splitting stops early once the trays are proven to
        hold no more (``routing.bottleneck``).
    **kw
        Passed on to ``routing.assign`` (``rules``, ``standard``, ``fill_limit_pct``…).
    """
    groups: list[tuple[Bundle, str, int]] = [(b, b.name, b.count) for b in need.bundles]
    split = 0
    best = None
    while True:
        reqs = [_request(b, name, n, slack_mm) for b, name, n in groups]
        done = assign(graph, layout, reqs, **kw)
        laid = sum(p.request.cable.count for p in done.placed if p.route is not None)
        if best is None or laid > best[0]:
            best = (laid, done, groups, split)  # the earliest round that placed the most
        crowded = {p.request.name for p in done.placed
                   if p.route is None and p.request.cable.count > 1
                   and {"fill", "stacking-depth"} & set(p.conflict)}  # fmt: skip
        if not crowded or split >= splits:
            break
        crowded = _worth_splitting(done, crowded)
        if not crowded:
            break  # the trays hold no more, however the bundles are split
        split += 1
        again = []
        for b, name, n in groups:
            if name in crowded:
                half = math.ceil(n / 2)
                again += [(b, f"{name}/1", half), (b, f"{name}/2", n - half)]
            else:
                again.append((b, name, n))
        groups = again
    _, done, groups, split = best
    cuts: list[Cut] = []
    unplaced: dict[str, list] = {}
    bill: dict[tuple[str, float], int] = {}
    by_name = {name: (b, n) for b, name, n in groups}
    for p in done.placed:
        b, n = by_name[p.request.name]
        if p.route is None:
            got = unplaced.setdefault(b.name, [0, p.reason])
            got[0] += n
            continue
        m = stock(b.part, p.route.length_mm)
        if m is None:  # the search keeps within the longest stock length
            raise ICTDesignError(f"{p.request.name} is longer than any stock {b.part}.")
        cuts.append(Cut(p.request.name, b.part, n, p.route.length_mm, m,
                        round(m * 1000) - p.route.length_mm))  # fmt: skip
        bill[(b.part, m)] = bill.get((b.part, m), 0) + n
    cuts.sort(key=lambda c: c.name)
    return Plan(done, tuple(cuts), tuple((k[0], k[1], v) for k, v in sorted(bill.items())),
                tuple((k, n, why) for k, (n, why) in sorted(unplaced.items())), split)  # fmt: skip


def _worth_splitting(done: Assignment, crowded: set[str]) -> set[str]:
    """The ``crowded`` bundles worth splitting. Those that must pass a proven bottleneck
    (``Assignment.bottlenecks``) can gain only what is left out past its ``short``, so only
    enough of them for that are split, in name order; every other crowded bundle is."""
    counts = {p.request.name: p.request.cable.count for p in done.placed}
    keep = set(crowded)
    for b in done.bottlenecks:
        mine = sorted(crowded & set(b.requests))
        gain = sum(counts[name] for name in mine) - b.short
        for name in mine:
            if gain <= 0:
                keep.discard(name)
            gain -= counts[name]
    return keep


__all__ = ["Bundle", "Cut", "Demand", "Plan", "demand", "part_for", "parts", "plan", "stock"]
