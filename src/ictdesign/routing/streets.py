"""Routing along street centerlines: the guide outside plant follows before its pathways are
drawn.

Before there are duct routes or pole lines on a site, a cable's route is planned along the
streets that will carry it. ``build(site, stops)`` makes a ``routing.graph.Graph`` of the
site's street centerlines (``spaces.streets``):

* a **junction** node where two streets meet or cross (``junction:<A>/<B>``, then ``#2`` and
  on where the same two meet again, as a loop street does its collector) and at each end
  of a street (``end:<street>``), and a **tap** node where each stop meets its street;
* a **run** edge along each street between the nodes on it, its key ``street:<name>`` and its
  shared risk the street itself (``street:<name>``): one dig-in or one fallen pole line takes
  out what shares the street;
* for a stop off the centerline, such as a parcel's centroid or a building, a node at the stop
  (``stop:<name>``) and a **lateral** run edge (``lateral:<name>``) square to the street from
  the tap.

Every node is a ``structure`` node, where a cable turns any way, as at a hand hole, so
``routing.search.shortest``, ``routing.diverse.diverse`` and ``routing.core.search`` work on it
unchanged. A stop lands on the street it names, else on the nearest one; a stop whose tap
falls on a junction or another stop's tap shares that node.

``StreetGraph.route(a, b)`` routes between two stops by name; ``StreetGraph.tree(root)`` is
the tree of shortest ways from one stop to every node (one search), and ``StreetGraph.reach``
the distance from a stop to every node, which placement reads (``network.pon.ftth``).

>>> from ictdesign.spaces.site import Site
>>> from ictdesign.spaces.streets import Street
>>> site = Site("Grid", streets=[
...     Street("Oak St", ((0, 0), (300000, 0))),
...     Street("Elm St", ((0, 100000), (300000, 100000))),
...     Street("1st Ave", ((0, 0), (0, 100000))),
...     Street("2nd Ave", ((300000, 0), (300000, 100000)))])
>>> g = build(site, [Stop("CO", (-20000, 0)), Stop("House", (150000, 120000), "Elm St")])
>>> g.nodes["House"], g.nodes["CO"]
('stop:House', 'stop:CO')
>>> r = g.route("CO", "House")
>>> r.length_mm, [e.key for e in r.edges]
(290000, ['lateral:CO', 'street:1st Ave', 'street:Elm St', 'lateral:House'])
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..precision import EPS
from . import core
from .graph import Edge, Graph, Node, RoutingError, digest

if TYPE_CHECKING:
    from ..spaces.site import Site
    from .search import Route

__all__ = ["Stop", "StreetGraph", "build", "along"]

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Stop:
    """A place served from the streets: its ``name``, its ``point`` on the site grid (mm),
    and the ``street`` it is reached from ("" for the nearest)."""

    name: str
    point: Point
    street: str = ""


@dataclass(frozen=True)
class StreetGraph:
    """A site's street graph (``graph``) and the node each stop is at (``nodes``, by stop
    name), with the stop's ``taps``: the node on the street its lateral leaves from (the stop's
    own node when it stands on the street)."""

    graph: Graph
    nodes: dict[str, str]
    taps: dict[str, str]
    _reach: dict = field(default_factory=dict, repr=False, compare=False)

    def route(self, a: str, b: str, **kw: Any) -> Route:
        """The shortest route between two stops, by name (``routing.search.shortest``).

        Parameters
        ----------
        a
            The stop it starts from.
        b
            The stop it ends at.
        **kw
            Passed to ``routing.search.shortest`` (``rules``, ``avoid``, ``max_length_mm``).

        Returns
        -------
        Route
            The route.

        Raises
        ------
        RoutingError
            A stop is unknown, or no street joins them.
        """
        from .search import shortest

        return shortest(self.graph, self._node(a), self._node(b), bend_radius_mm=0, **kw)

    def tree(self, root: str) -> dict[str, tuple[int, Edge | None]]:
        """The tree of shortest ways from a stop (or a node id) to every node it reaches, in
        one search: each node's distance (mm) and the edge it is reached by (None at the root),
        ties broken by the order nodes are reached, so the same graph gives the same tree.

        Parameters
        ----------
        root
            A stop's name, or a node id.

        Returns
        -------
        dict[str, tuple[int, Edge | None]]
            Node id to (distance, edge from its parent).
        """
        start = self._node(root)
        g = self.graph

        def expand(n, d):
            for e in g.edges_at(n):
                yield e.other(n), d + e.length_mm, e

        found = core.search([(start, 0)], expand)
        return {n: (d, found.came[n][1] if n in found.came else None)
                for n, d in sorted(found.labels.items())}  # fmt: skip

    def reach(self, root: str) -> dict[str, int]:
        """The distance (mm) along the streets from a stop (or a node id) to every node it
        reaches, kept once worked out.

        Parameters
        ----------
        root
            A stop's name, or a node id.

        Returns
        -------
        dict[str, int]
            Node id to distance.
        """
        start = self._node(root)
        if start not in self._reach:
            self._reach[start] = {n: d for n, (d, _) in self.tree(start).items()}
        return self._reach[start]

    def path(self, root: str, tree: dict[str, tuple[int, Edge | None]], node: str) -> list[Edge]:
        """The edges from ``root`` to ``node`` in a ``tree`` from it, in order.

        Parameters
        ----------
        root
            The tree's root, by stop name or node id.
        tree
            The tree, from ``tree(root)``.
        node
            A stop's name, or a node id.

        Returns
        -------
        list[Edge]
            The edges.
        """
        start, n = self._node(root), self._node(node)
        out = []
        while n != start:
            e = tree[n][1]
            if e is None:  # pragma: no cover (only the root has no edge)
                break
            out.append(e)
            n = e.other(n)
        return out[::-1]

    def _node(self, name: str) -> str:
        if name in self.nodes:
            return self.nodes[name]
        if name in self.graph.nodes:
            return name
        raise RoutingError(f"{name} is not a stop or a node of the street graph.")


def _key(p: Point) -> tuple[int, int]:
    return (round(p[0]), round(p[1]))


def _box(points) -> tuple[float, float, float, float]:
    """The bounds of some points: x min, y min, x max, y max."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _meet(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    """Whether two bounds overlap or touch, to within a millimeter."""
    return a[0] <= b[2] + 1 and b[0] <= a[2] + 1 and a[1] <= b[3] + 1 and b[1] <= a[3] + 1


def _cross(a: Point, b: Point, c: Point, d: Point) -> Point | None:
    """Where segments ab and cd meet (touching ends included), or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if den == 0:
        return None  # parallel: streets that overlap share no junction
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:  # touching ends count
        return (a[0] + t * r[0], a[1] + t * r[1])
    return None


def along(points: tuple[Point, ...], p: Point) -> tuple[float, Point]:
    """How far along a polyline (mm) its nearest point to ``p`` is, and that point.

    Parameters
    ----------
    points
        The polyline.
    p
        A point.

    Returns
    -------
    tuple[float, Point]
        The distance along it, and the nearest point on it.
    """
    best = (math.inf, 0.0, p)
    run = 0.0
    for a, b in itertools.pairwise(points):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = dx * dx + dy * dy
        t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
        q = (a[0] + t * dx, a[1] + t * dy)
        gap = math.dist(p, q)
        if gap < best[0]:
            best = (gap, run + t * math.sqrt(n), q)
        run += math.sqrt(n)
    return best[1], best[2]


def build(site: Site, stops: Iterable[Stop] = (), *, crossings: bool = True) -> StreetGraph:
    """The routing graph of a site's street centerlines, with a tap for each stop.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with ``streets``.
    stops
        The places to serve (``Stop``), each reached from its street, or the nearest.
    crossings
        Join two streets wherever they cross; False joins them only at points of both, as pole
        lines meet only at the poles they share and a span crossing another passes over it.

    Returns
    -------
    StreetGraph
        The graph and the node of each stop.

    Raises
    ------
    RoutingError
        The site has no streets, two stops share a name, or a stop names a street the site
        doesn't have.
    """
    from ..spaces.streets import ROUTED

    streets = [s for s in site.streets if s.kind in ROUTED]  # never along a rail line or creek
    if not streets:
        raise RoutingError(f"{site.name} has no streets to route along.")
    by_name = {s.name: s for s in streets}
    ids: dict[tuple[int, int], str] = {}  # a point's node, by its whole-mm point
    cuts: dict[str, list[tuple[float, tuple[int, int]]]] = {s.name: [] for s in streets}

    used: dict[str, int] = {}  # how many nodes take each name, so two never share an id

    def at(p: Point, id_: str) -> tuple[int, int]:
        k = _key(p)
        if k not in ids:
            used[id_] = used.get(id_, 0) + 1
            ids[k] = id_ if used[id_] == 1 else f"{id_}#{used[id_]}"
        return k

    boxes = {s.name: _box(s.points) for s in streets}
    for s, t in itertools.combinations(streets, 2):
        if not _meet(boxes[s.name], boxes[t.name]):
            continue
        for (a, b), (c, d) in itertools.product(itertools.pairwise(s.points),
                                                itertools.pairwise(t.points)):  # fmt: skip
            if not _meet(_box((a, b)), _box((c, d))):
                continue
            p = _cross(a, b, c, d)
            if (
                p is not None
                and not crossings
                and not (
                    min(math.dist(p, a), math.dist(p, b)) < 1
                    and min(math.dist(p, c), math.dist(p, d)) < 1
                )
            ):
                continue  # one passes over the other
            if p is not None:
                k = at(p, f"junction:{'/'.join(sorted((s.name, t.name)))}")
                cuts[s.name].append((along(s.points, p)[0], k))
                cuts[t.name].append((along(t.points, p)[0], k))
    for s in streets:
        run = 0.0
        for i, p in enumerate(s.points):
            if i:
                run += math.dist(s.points[i - 1], p)
            end = i in (0, len(s.points) - 1)
            k = at(p, f"end:{s.name}" if end and i == 0 else
                   f"end:{s.name}#2" if end else f"bend:{s.name}#{i}")  # fmt: skip
            cuts[s.name].append((run, k))
    nodes: dict[str, str] = {}
    taps: dict[str, str] = {}
    laterals: list[tuple[str, tuple[int, int], Point]] = []
    for stop in stops:
        if stop.name in nodes:
            raise RoutingError(f"Two stops are named {stop.name}.")
        if stop.street and stop.street not in by_name:
            raise RoutingError(f"{stop.name} names {stop.street}, which is not a street of "
                               f"{site.name}.")  # fmt: skip
        pool = [by_name[stop.street]] if stop.street else streets
        street = min(pool, key=lambda s: (math.dist(along(s.points, stop.point)[1], stop.point),
                                          s.name))  # fmt: skip
        run, q = along(street.points, stop.point)
        if round(math.dist(q, stop.point)) == 0:  # on the centerline, to the mm
            k = at(q, f"stop:{stop.name}")
            cuts[street.name].append((run, k))
            nodes[stop.name] = taps[stop.name] = ids[k]
        else:
            k = at(q, f"tap:{stop.name}")
            cuts[street.name].append((run, k))
            taps[stop.name] = ids[k]
            nodes[stop.name] = f"stop:{stop.name}"
            laterals.append((stop.name, k, stop.point))
    graph_nodes = {id_: Node(id_, "structure", (k[0], k[1], 0)) for k, id_ in ids.items()}
    edges: list[Edge] = []
    for s in streets:
        line = sorted(set(cuts[s.name]))
        seen: list[tuple[float, tuple[int, int]]] = []
        for run, k in line:
            if seen and seen[-1][1] == k:
                continue
            seen.append((run, k))
        runs = [0.0, *itertools.accumulate(math.dist(p, q)
                                           for p, q in itertools.pairwise(s.points))]  # fmt: skip
        for (r0, k0), (r1, k1) in itertools.pairwise(seen):
            inner = [_key(p) for p, r in zip(s.points, runs, strict=True) if r0 < r < r1]
            pts = [k0, *inner, k1]
            length = round(sum(math.dist(p, q) for p, q in itertools.pairwise(pts)))
            if length == 0:
                continue
            a, b = ids[k0], ids[k1]
            if b < a:
                a, b, pts = b, a, pts[::-1]
            edges.append(Edge(a, b, "run", f"street:{s.name}", length, pathway=s.name,
                              points=tuple((x, y, 0) for x, y in pts),
                              risks=(f"street:{s.name}",)))  # fmt: skip
    for name, k, p in laterals:
        here = f"stop:{name}"
        graph_nodes[here] = Node(here, "structure", (round(p[0]), round(p[1]), 0))
        a, b, pts = ids[k], here, [k, _key(p)]
        if b < a:
            a, b, pts = b, a, pts[::-1]
        edges.append(Edge(a, b, "run", f"lateral:{name}", round(math.dist(k, p)),
                          points=tuple((x, y, 0) for x, y in pts),
                          risks=(f"lateral:{name}",)))  # fmt: skip
    edges.sort(key=lambda e: (e.a, e.b, e.key))
    rows = sorted(repr(s) for s in streets) + sorted(repr(s) for s in stops)
    graph = Graph(dict(sorted(graph_nodes.items())), tuple(edges), digest(rows))
    return StreetGraph(graph, nodes, taps)
