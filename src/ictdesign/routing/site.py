"""Routing on a site (#670, phase 4): the outside plant as a routing graph, so the engine that
routes cables through a building's trays routes them through duct routes and pole lines too.

``build(site)`` makes a ``routing.graph.Graph`` of a ``spaces.site.Site``:

* a **structure** node for each hand hole, maintenance hole, pull box and pedestal
  (``structure:<tag>``), each pole (``pole:<tag>``), building (``building:<name>``) and site
  space (``space:<name>``), at its place on the site grid and its grade (z above the site
  datum, in whole mm);
* a **run** edge for each duct route (``pathways.underground.DuctRoute``) and span
  (``pathways.aerial.Span``) between the two it joins, its key ``pathway:<name>``, its length
  along the plan, its points on the plan at the route's elevation, and its shared risks: the
  pathway itself (``duct-route:<name>`` or ``span:<name>``) and each named system it belongs to
  (``system:<name>``, ``pathways.systems``), so a duct bank or a pole line is one risk.

A cable turns any way at a structure node (it is racked or coiled there, not swept round a
fitting), so ``routing.search.shortest`` and ``routing.diverse.diverse`` work on the site graph
unchanged; their ends may be structure nodes as well as racks.

``route(site, a, b)`` finds the shortest way between two of the site's structures, poles,
buildings or spaces by name; ``diverse_routes`` finds two or more that share no pathway, no
structure or no system (``by``); ``path`` lists a route's pathway names in order, which a
``cabling.osp.Placement`` takes, and ``placement`` builds one along the shortest route.

>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.systems import PathwaySystem
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> hh = "handhole-30x48x36-t22"
>>> site = Site("Campus", structures=[Structure(t, x, y, hh) for t, x, y in (
...     ("HH-1", 0, 0), ("HH-2", 200000, 0), ("HH-3", 400000, 0), ("HH-4", 200000, 150000))])
>>> site.pathways += [DuctRoute(n, (p, q), a=a, b=b, elevation_mm=-610) for n, p, q, a, b in (
...     ("D-1", (0, 0), (200000, 0), "HH-1", "HH-2"),
...     ("D-2", (200000, 0), (400000, 0), "HH-2", "HH-3"),
...     ("D-3", (0, 0), (200000, 150000), "HH-1", "HH-4"),
...     ("D-4", (200000, 150000), (400000, 0), "HH-4", "HH-3"))]
>>> site.systems += [PathwaySystem("North bank", ("D-1", "D-2")),
...                  PathwaySystem("South bank", ("D-3", "D-4"))]
>>> r = route(site, "HH-1", "HH-3")
>>> path(r), r.length_mm
(('D-1', 'D-2'), 400000)
>>> d = diverse_routes(site, "HH-1", "HH-3", by="risk")
>>> [path(x) for x in d.routes], d.shared
([('D-1', 'D-2'), ('D-3', 'D-4')], ())
>>> placement(site, "F-1", "loose-tube-144", "HH-1", "HH-3").path
('D-1', 'D-2')
"""

from __future__ import annotations

import itertools
import math
from typing import TYPE_CHECKING

from .graph import Edge, Graph, Node, RoutingError, digest

if TYPE_CHECKING:
    from ..cabling.osp import Placement
    from ..spaces.site import Site
    from .diverse import Diverse
    from .search import Route

__all__ = ["build", "node_id", "route", "diverse_routes", "path", "placement"]


def _centroid(points) -> tuple[float, float]:
    xs, ys = zip(*points, strict=True)
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _ends(site: Site) -> dict[str, tuple[str, tuple[float, float, float]]]:
    """Every place a site pathway can end, by name: its node id and (x, y, z)."""
    out: dict[str, tuple[str, tuple[float, float, float]]] = {}
    for s in site.spaces:
        out[s.name] = (f"space:{s.name}", (*_centroid(s.outline), s.grade_mm))
    for b in site.buildings:
        out[b.name] = (f"building:{b.name}", (*_centroid(b.footprint), b.grade_mm))
    for p in site.poles:
        out[p.tag] = (f"pole:{p.tag}", (p.x_mm, p.y_mm, p.grade_mm))
    for s in site.structures:
        out[s.tag] = (f"structure:{s.tag}", (s.x_mm, s.y_mm, s.grade_mm))
    return out


def _i(p) -> tuple[int, int, int]:
    return (round(p[0]), round(p[1]), round(p[2]))


def build(site: Site) -> Graph:
    """The site's routing graph: a structure node for each structure, pole, building and site
    space, and a run edge for each duct route and span between two of them. A pathway whose
    ends are not both on the site is left out (``Site.check`` reports it).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    Graph
        The graph, its nodes and edges in id order.
    """
    ends = _ends(site)
    systems: dict[str, list[str]] = {}
    for s in site.systems:
        for name in s.pathways:
            systems.setdefault(name, []).append(s.name)
    nodes = {nid: Node(nid, "structure", _i(at)) for nid, at in ends.values()}
    edges = []
    for w in site.pathways:
        if w.a not in ends or w.b not in ends:
            continue
        (na, _), (nb, _) = ends[w.a], ends[w.b]
        z = w.elevation_mm
        pts = tuple(_i((x, y, z)) for x, y in w.points)
        kind = "span" if getattr(w, "kind", "") == "aerial" else "duct-route"
        risks = (f"{kind}:{w.name}", *(f"system:{n}" for n in sorted(systems.get(w.name, ()))))
        if nb < na:
            na, nb, pts = nb, na, pts[::-1]
        length = round(sum(math.dist(p[:2], q[:2]) for p, q in itertools.pairwise(pts)))
        edges.append(Edge(na, nb, "run", f"pathway:{w.name}", length, pathway=w.name,
                          points=pts, risks=risks))  # fmt: skip
    edges.sort(key=lambda e: (e.a, e.b, e.key))
    rows = sorted(repr(w) for w in site.pathways) + sorted(repr(s) for s in site.systems)
    return Graph(dict(sorted(nodes.items())), tuple(edges), digest(rows))


def node_id(site: Site, name: str) -> str:
    """The graph node of a structure, pole, building or site space, by its name.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    name
        Its tag or name.

    Returns
    -------
    str
        The node id, such as ``structure:HH-1``.

    Raises
    ------
    RoutingError
        Nothing on the site has that name.
    """
    ends = _ends(site)
    if name not in ends:
        raise RoutingError(f"{name} is not a structure, pole, building or space on the site.")
    return ends[name][0]


def route(site: Site, a: str, b: str, *, graph: Graph | None = None, **kw) -> Route:
    """The shortest route between two places on the site, by name.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    a
        Where it starts: a structure, pole, building or site space.
    b
        Where it ends.
    graph
        The site's graph, if already built.
    **kw
        Passed to ``routing.search.shortest`` (``rules``, ``avoid``, ``max_length_mm``).

    Returns
    -------
    Route
        The route.

    Raises
    ------
    RoutingError
        A name is not on the site, or no pathway joins them.
    """
    from .search import shortest

    g = graph or build(site)
    return shortest(g, node_id(site, a), node_id(site, b), bend_radius_mm=0, **kw)


def diverse_routes(site: Site, a: str, b: str, *, n: int = 2, by: str = "risk",
                   graph: Graph | None = None, **kw) -> Diverse:  # fmt: skip
    """Two or more routes between two places on the site that share as little as they can:
    no pathway (``by="edge"``), no structure on the way (``"node"``) or no pathway and no
    named system, a duct bank or a pole line (``"risk"``).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    a
        Where they start.
    b
        Where they end.
    n
        How many routes.
    by
        What they may not share.
    graph
        The site's graph, if already built.
    **kw
        Passed to ``routing.diverse.diverse``.

    Returns
    -------
    Diverse
        The routes and what they share.
    """
    from .diverse import diverse

    g = graph or build(site)
    return diverse(g, node_id(site, a), node_id(site, b), n=n, by=by, bend_radius_mm=0, **kw)


def path(r: Route) -> tuple[str, ...]:
    """A site route's pathway names, in order from its start.

    Parameters
    ----------
    r
        A route on a site graph.

    Returns
    -------
    tuple[str, ...]
        The pathway names.
    """
    return tuple(e.pathway for e in r.edges)


def placement(site: Site, name: str, cable: str, a: str, b: str, **kw) -> Placement:
    """A ``cabling.osp.Placement`` of ``cable`` along the shortest route from ``a`` to ``b``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    name
        The cable's name.
    cable
        Its type, a row of ``cabling.osp.osp_cables``.
    a
        Where it starts.
    b
        Where it ends.
    **kw
        Passed to ``Placement`` (``slack``, ``reel_m``, ``start_m``).

    Returns
    -------
    Placement
        The placement, starting at ``a``.
    """
    from ..cabling.osp import Placement

    return Placement(name, cable, path(route(site, a, b)), a=a, **kw)
