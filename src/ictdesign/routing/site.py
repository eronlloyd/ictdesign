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

**Duct assignment.** ``assign_ducts(site)`` gives every placed cable (``Site.cables``) a
position in each duct route on its way, a duct of the formation (``A1``) or an innerduct in it
(``A1/2``): each cable keeps the position it had in the route before, so it stays in the same
duct through a run of maintenance holes, and otherwise takes the first position that fits it.
A cable with no room, and one that has to change position, are reported; ``duct_schedule``
lists every position with its cables and fill.

**Building to building.** ``campus_route(site, a, b)`` runs from one building's entrance room
to another's: in through each building's entrance conduit (``spaces.entrance``, in its floor
layouts, placed on the site by ``SiteBuilding.site_point``) and through the plant between
them. It checks that each point of entrance meets the site pathway that reaches the building
and, for an outside plant cable, that it runs no further inside than unlisted cable may.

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
>>> site.cables += [placement(site, f"F-{i}", "loose-tube-144", "HH-1", "HH-3")
...                 for i in range(1, 4)]
>>> a = assign_ducts(site)
>>> [(c, [p.name for _, p in ps]) for c, ps in a.positions.items()]
[('F-1', ['A1', 'A1']), ('F-2', ['A1', 'A1']), ('F-3', ['A1', 'A1'])]
>>> duct_schedule(site, a)[:1]
[('D-1', 'A1', 'F-1, F-2, F-3', '5')]
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..precision import EPS
from ..problems import Problem as BaseProblem
from .graph import Edge, Graph, Node, RoutingError, digest

if TYPE_CHECKING:
    from ..cabling.osp import Placement
    from ..spaces.site import Site
    from .diverse import Diverse
    from .search import Route

__all__ = ["build", "node_id", "route", "diverse_routes", "path", "placement", "Position",
           "Problem", "DuctAssignment", "assign_ducts", "DUCT_SCHEDULE_HEADER",
           "duct_schedule", "Leg", "CampusRoute", "campus_route"]  # fmt: skip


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


def route(site: Site, a: str, b: str, *, graph: Graph | None = None, **kw: Any) -> Route:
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
                   graph: Graph | None = None, **kw: Any) -> Diverse:  # fmt: skip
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


def placement(site: Site, name: str, cable: str, a: str, b: str, **kw: Any) -> Placement:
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


@dataclass(frozen=True, slots=True)
class Position:
    """A place in a duct route: the ``duct`` by its position in the formation (``A1``: row A
    from the top, column 1 from the left) and its ``innerduct`` (1 on; 0 for the duct
    itself, when it has none)."""

    duct: str
    innerduct: int = 0

    @property
    def name(self) -> str:
        """``A1``, or ``A1/2`` for an innerduct."""
        return f"{self.duct}/{self.innerduct}" if self.innerduct else self.duct


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something site routing found: ``duct-full`` (no position left that takes a cable),
    ``duct-change`` (a warning: a cable changes position at a structure), ``entrance`` (no
    entrance conduit, or one away from the site pathway) or ``unlisted`` (outside plant cable
    run too far inside), a ``message`` and the names it concerns (``refs``)."""


@dataclass(frozen=True)
class DuctAssignment:
    """Where each placed cable runs in each duct route on its way: ``positions`` maps a
    cable's name to ``(route name, Position)`` in order, and ``problems`` holds what could not
    be placed or had to move."""

    positions: dict[str, tuple[tuple[str, Position], ...]]
    problems: tuple[Problem, ...]

    def occupants(self, route_name: str) -> dict[str, list[str]]:
        """The cables in each position of a duct route, by position name.

        Parameters
        ----------
        route_name
            The duct route.

        Returns
        -------
        dict[str, list[str]]
            Position name to cable names, in assignment order.
        """
        out: dict[str, list[str]] = {}
        for cable, places in self.positions.items():
            for r, pos in places:
                if r == route_name:
                    out.setdefault(pos.name, []).append(cable)
        return out


def _positions(w) -> list[Position]:
    from ..pathways.ductbank import position_name

    cols = math.ceil(w.ducts / w.rows)
    ducts = [position_name(i // cols, i % cols) for i in range(w.ducts)]
    if w.innerducts:
        return [Position(d, k) for d in ducts for k in range(1, w.innerducts + 1)]
    return [Position(d) for d in ducts]


def _fits(w, pos: Position, inside: list, line) -> bool:
    from ..pathways.conduit import fill_limit

    if pos.innerduct:
        d = w.innerduct_mm
        return not inside and (line.od_mm / d) ** 2 <= fill_limit(1) + EPS
    lines = [*inside, line]
    area = sum(x.od_mm**2 for x in lines)
    return area / w.inside_mm**2 <= fill_limit(len(lines)) + EPS


def assign_ducts(site: Site, placements: Iterable[Placement] | None = None) -> DuctAssignment:
    """Assign each placed cable a position in every duct route on its way: in the order the
    cables were placed, each keeps the position it had in the route before (its duct and
    innerduct through a run of maintenance holes, as tray dressing keeps a cable's lane), and
    otherwise takes the first position that fits it: an empty innerduct its size allows
    (``pathways.conduit.fill_limit`` for one cable), or a duct with no innerducts whose fill
    with it stays within the limit for that many cables. Spans are skipped.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placements
        The ``cabling.osp.Placement`` to assign; None for ``site.cables``.

    Returns
    -------
    DuctAssignment
        The positions, and a problem for each cable with no room and each change of position.
    """
    from ..cabling.osp import segments

    ways = {w.name: w for w in site.pathways}
    held: dict[tuple[str, str], list] = {}
    positions: dict[str, tuple[tuple[str, Position], ...]] = {}
    problems: list[Problem] = []
    for p in site.cables if placements is None else placements:
        line = p.type.line()
        places: list[tuple[str, Position]] = []
        last: Position | None = None
        for seg in segments(site, p):
            w = ways[seg.pathway]
            if getattr(w, "kind", "") != "underground":
                continue
            order = _positions(w)
            if last is not None and last in order:
                order = [last, *(x for x in order if x != last)]
            pos = next((x for x in order if _fits(w, x, held.get((w.name, x.name), []), line)),
                       None)  # fmt: skip
            if pos is None:
                problems.append(Problem("duct-full", f"{p.name} finds no room in {w.name}: "
                                        "every duct or innerduct that would take it is full.",
                                        (p.name, w.name)))  # fmt: skip
                last = None
                continue
            if last is not None and pos != last:
                problems.append(Problem("duct-change", f"{p.name} moves from {last.name} to "
                                        f"{pos.name} at {seg.start}, entering {w.name}.",
                                        (p.name, seg.start), "warning"))  # fmt: skip
            held.setdefault((w.name, pos.name), []).append(line)
            places.append((w.name, pos))
            last = pos
        positions[p.name] = tuple(places)
    return DuctAssignment(positions, tuple(problems))


DUCT_SCHEDULE_HEADER = ("Duct route", "Position", "Cables", "Fill (%)")


def duct_schedule(site: Site, assignment: DuctAssignment | None = None) -> list[tuple]:
    """The duct assignment schedule: a row for each duct route's position, in formation
    order, with its cables and fill (empty positions show as spare).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    assignment
        The assignment; None to assign ``site.cables``.

    Returns
    -------
    list[tuple]
        The rows, with the columns of ``DUCT_SCHEDULE_HEADER``.
    """
    from ..cabling.osp import osp_cable

    a = assignment or assign_ducts(site)
    types = {p.name: p.cable for p in site.cables}
    rows = []
    for w in site.pathways:
        if getattr(w, "kind", "") != "underground":
            continue
        occupied = a.occupants(w.name)
        for pos in _positions(w):
            names = occupied.get(pos.name, [])
            inside = w.innerduct_mm if pos.innerduct else w.inside_mm
            area = sum(osp_cable(types[n]).od_mm ** 2 for n in names if n in types)
            rows.append((w.name, pos.name, ", ".join(names) or "spare",
                         f"{area / inside**2 * 100:.0f}"))  # fmt: skip
    return rows


@dataclass(frozen=True, slots=True)
class Leg:
    """One leg of a campus route: ``where`` it runs (a building's name, or ``site``), what it
    runs through (an entrance conduit's tag, or the site pathways' names) and its
    ``length_m``."""

    where: str
    through: tuple[str, ...]
    length_m: float


@dataclass(frozen=True)
class CampusRoute:
    """A route from one building's entrance room to another's: the entrance conduit inside
    ``a``, the outside plant between them (``site_route``), the entrance conduit inside ``b``
    (``legs``, in that order), and what it found (``problems``)."""

    a: str
    b: str
    legs: tuple[Leg, ...]
    site_route: Route
    problems: tuple[Problem, ...]

    @property
    def length_m(self) -> float:
        """The whole route, entrance room to entrance room, in m."""
        return round(sum(x.length_m for x in self.legs), 3)

    @property
    def path(self) -> tuple[str, ...]:
        """The site pathways it takes, in order (for a ``cabling.osp.Placement``)."""
        return path(self.site_route)


def _entrance(building, tag: str | None):
    """The building's entrance conduit: the one tagged ``tag``, else its first campus conduit
    (no provider) that is not spare, else its first that is not spare; with its layout."""
    from ..spaces.entrance import EntranceConduit

    found = [(lay, c) for lay in building.layouts for c in lay.entrance
             if isinstance(c, EntranceConduit)]  # fmt: skip
    if tag is not None:
        return next(((lay, c) for lay, c in found if c.tag == tag), None)
    for want in (lambda c: not c.spare and not c.provider, lambda c: not c.spare):
        hit = next(((lay, c) for lay, c in found if want(c)), None)
        if hit:
            return hit
    return None


def campus_route(site: Site, a: str, b: str, *, a_conduit: str | None = None,
                 b_conduit: str | None = None, cable: str | None = None,
                 rules_slug: str = "tia-569", **kw: Any) -> CampusRoute:  # fmt: skip
    """The route of a campus cable from building ``a``'s entrance room to building ``b``'s:
    in through each building's entrance conduit (``spaces.entrance.EntranceConduit`` in its
    floor layouts: ``a_conduit``/``b_conduit`` by tag, else its first campus conduit that is
    not spare), and through the outside plant between the buildings on the shortest route.

    It reports a building with no entrance conduit (the route then ends at the building), a
    point of entrance more than ``pathways.underground.END_TOLERANCE_MM`` from where the
    site's pathway reaches the building (a warning), and, for an outside plant ``cable`` (a
    row of ``cabling.osp.osp_cables``, all unlisted for use inside), an entrance conduit
    longer than the entrance rules let unlisted cable run from the point of entrance.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    a
        The building it starts in.
    b
        The building it ends in.
    a_conduit
        The entrance conduit in ``a``, by tag; None for its first campus conduit.
    b_conduit
        The entrance conduit in ``b``.
    cable
        The outside plant cable type, to check against the unlisted limit; None not to.
    rules_slug
        The entrance rules of ``data/entrance.toml``.
    **kw
        Passed to ``route``.

    Returns
    -------
    CampusRoute
        The route.

    Raises
    ------
    RoutingError
        A building is not on the site, or no pathway joins them.
    """
    from ..cabling.osp import osp_cable
    from ..pathways.underground import END_TOLERANCE_MM
    from ..spaces.entrance import rules

    buildings = {x.name: x for x in site.buildings}
    for name in (a, b):
        if name not in buildings:
            raise RoutingError(f"{name} is not a building on the site.")
    r = route(site, a, b, **kw)
    limit = rules(rules_slug)
    problems: list[Problem] = []
    inside: dict[str, Leg | None] = {}
    for name, tag, edge in ((a, a_conduit, r.edges[0]), (b, b_conduit, r.edges[-1])):
        x = buildings[name]
        hit = _entrance(x, tag)
        if hit is None:
            what = f"no entrance conduit {tag}" if tag else "no entrance conduit"
            problems.append(Problem("entrance", f"{name} has {what} in its floor layouts; the "
                                    "route ends at the building.", (name,)))  # fmt: skip
            inside[name] = None
            continue
        _lay, c = hit
        poe = x.site_point(c.points[0])
        node = f"building:{name}"
        end = edge.points[0] if edge.a == node else edge.points[-1]
        gap = math.dist(poe, end[:2])
        if gap > END_TOLERANCE_MM:
            problems.append(Problem("entrance", f"{name}'s point of entrance for {c.tag} is "
                                    f"{gap / 1000:.1f} m from where {edge.pathway} reaches the "
                                    "building.", (name, c.tag, edge.pathway),
                                    "warning"))  # fmt: skip
        inside[name] = Leg(name, (c.tag,), c.length_m)
        if cable is not None and c.length_m > limit.unlisted_max_m + EPS:
            problems.append(Problem("unlisted", f"{osp_cable(cable).label} runs {c.length_m:g} m "
                                    f"inside {name} through {c.tag}; unlisted outside plant cable "
                                    f"may run {limit.unlisted_max_m:g} m from the point of "
                                    "entrance. Splice to listed cable sooner, or bring the "
                                    "entrance room closer.", (name, c.tag),
                                    source=limit.source))  # fmt: skip
    legs = [x for x in (inside[a], Leg("site", path(r), r.length_mm / 1000), inside[b]) if x]
    return CampusRoute(a, b, tuple(legs), r, tuple(problems))
