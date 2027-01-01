"""Cable routes through a layout's pathways: where each rack drops out of a pathway, and the
shortest route and its length from one rack to another.

The pathways of a ``spaces.floor.Layout`` form a network. Each pathway runs along its
centerline at its own elevation. Pathways of the same kind (overhead or underfloor, never
power) join where their centerlines meet or cross in plan, with a rise or drop between their
elevations. A rack joins the network where a pathway passes over (or under) it. That point is
its drop-out, and the cable rises or drops between it and the top of the rack (or the floor).

``route(layout, a, b)`` finds the shortest route between two racks and gives its length,
horizontal and vertical, with ``slack_m`` added at each end for the service loop and the
run inside the rack. ``lengths(layout, to)`` gives the route from every rack to one rack,
such as the MDA's, for a first estimate of cable lengths. ``floor_plan(routes=...)`` draws
the routes. ``pathways.routing`` routes named cables this way and works out the fill of every
tray they pass through.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Room", rect(0, 0, 12000, 9600)))
>>> cab = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> a = lay.place(cab, 1200, 1330)
>>> b = lay.place(cab, 6000, 1330)
>>> lay.pathways.append(Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700))
>>> r = route(lay, a, b)
>>> round(r.horizontal_m, 2), round(r.vertical_m, 2)
(4.8, 1.4)
"""

import math
from dataclasses import dataclass
from typing import Any

from ..errors import ICTDesignError
from ..geometry.plan import bounding_box, boxes_overlap, grow_box
from ..precision import COINCIDENT_MM
from .floor import Layout, Pathway, PlacedRack, Point
from .rack_views import frame

_EPS = COINCIDENT_MM  # also the slack on the crossing test's parameters


@dataclass(frozen=True, slots=True)
class Drop:
    """Where a rack meets a pathway: the point on the pathway's centerline over (or under) the
    rack, and the rise or drop between them in mm."""

    rack: int  # index into layout.racks
    pathway: str
    point: Point
    vertical_mm: float
    index: int = -1  # the pathway's index into layout.pathways


@dataclass(frozen=True, slots=True)
class Route:
    """A cable route between two racks: its plan ``points`` (rack, drop-out, turns and
    junctions, drop-out, rack), the pathways it runs in, and its length in meters: horizontal,
    vertical, the slack at both ends and the total."""

    a: int
    b: int
    points: tuple[Point, ...]
    pathways: tuple[str, ...]
    horizontal_m: float
    vertical_m: float
    slack_m: float

    @property
    def length_m(self) -> float:
        return round(self.horizontal_m + self.vertical_m + self.slack_m, 3)


END_REACH_MM = 150.0  # a pathway ending this close short of a rack drops into it at its end


def _segments(w: Pathway) -> list[tuple[Point, Point]]:
    return list(zip(w.points, w.points[1:], strict=False))


def _project(p: Point, a: Point, b: Point) -> Point:
    """The nearest point to ``p`` on the segment from ``a`` to ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return a[0] + t * dx, a[1] + t * dy


def _cross(a: Point, b: Point, c: Point, d: Point) -> Point | None:
    """Where two square-turned segments meet, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < _EPS:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if -_EPS <= t <= 1 + _EPS and -_EPS <= u <= 1 + _EPS:
        return a[0] + t * r[0], a[1] + t * r[1]
    return None


def _height(p: PlacedRack) -> float:
    return frame(p.rack.rack_type).height_mm


def drops(layout: Layout) -> list[Drop]:
    """Where each rack meets each telecom pathway that passes over or under it.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Drop]
        The drops.
    """
    ways = []  # what each pathway asks of a rack, worked out once and not for every rack
    for n, w in enumerate(layout.pathways):
        if w.service == "power" or len(w.points) < 2:
            continue
        runs = list(zip(_segments(w), w.boxes(), strict=True))
        probes = []  # just past each end, for a pathway that stops short of the rack
        for end, toward in ((w.points[-1], w.points[-2]), (w.points[0], w.points[1])):
            if d := math.dist(end, toward):
                ux, uy = (end[0] - toward[0]) / d, (end[1] - toward[1]) / d
                probes.append((end, (end[0] + ux * END_REACH_MM, end[1] + uy * END_REACH_MM)))
        near = bounding_box([*(q for _, (x0, y0, x1, y1) in runs for q in ((x0, y0), (x1, y1))),
                             *(q for _, q in probes)])  # fmt: skip
        ways.append((n, w, runs, probes, near))
    out = []
    for i, p in enumerate(layout.racks):
        x0, y0, x1, y1 = box = p.box_mm
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        height = _height(p)
        x0, y0, x1, y1 = grown = grow_box(box, 50)
        for n, w, runs, probes, near in ways:
            if near[0] > x1 or near[2] < x0 or near[1] > y1 or near[3] < y0:
                continue
            at = next((_project(c, a, b) for (a, b), run in runs if boxes_overlap(grown, run)),
                      None)  # fmt: skip
            if at is None:  # its end waterfall's lip at the rack's face
                at = next((end for end, (x, y) in probes if x0 <= x <= x1 and y0 <= y <= y1), None)
            if at is not None:
                vertical = w.elevation_mm - height if w.kind == "overhead" else abs(w.elevation_mm)
                out.append(Drop(i, w.name, at, max(vertical, 0.0), n))
    return out


def network(layout: Layout) -> Any:
    """The layout's routing graph (``routing.build``), worked out once, for ``route``, ``legs``
    and ``lengths`` to reuse over many routes in a layout that does not change."""
    from ..routing import build

    return build(layout)


def _engine(layout: Layout, ia: int, ib: int, net):
    """The routing engine's shortest route from rack ``ia`` to rack ``ib``, its errors given
    with the racks' labels."""
    from ..routing import RoutingError, shortest
    from .keys import rack_key

    graph = net if net is not None else network(layout)
    ka, kb = rack_key(layout, layout.racks[ia]), rack_key(layout, layout.racks[ib])
    try:
        return shortest(graph, ka, kb, bend_radius_mm=-1.0)  # any turn the pathways take
    except RoutingError as e:
        text = str(e)
        for k, i in ((ka, ia), (kb, ib)):
            text = text.replace(k, layout.label(layout.racks[i]))
        raise ICTDesignError(text) from None


def _route(layout: Layout, ia: int, ib: int, slack_m: float, r) -> Route:
    """The ``Route`` an engine route ``r`` gives: its plan points from rack center to rack
    center (every sweep and bend traced), the pathways in order, and its length split into
    what it climbs and drops (``vertical_m``) and the rest."""

    def center(p: PlacedRack) -> Point:
        x0, y0, x1, y1 = p.box_mm
        return (x0 + x1) / 2, (y0 + y1) / 2

    pts: list[Point] = [center(layout.racks[ia])]
    for x, y, _ in r.points():
        if (x, y) != pts[-1]:
            pts.append((x, y))
    end = center(layout.racks[ib])
    if pts[-1] != end:
        pts.append(end)
    from ..routing.graph import display_names

    names = display_names(layout)
    used = tuple(dict.fromkeys(names.get(e.pathway, e.pathway) for e in r.edges if e.pathway))
    rise = r.rise_mm
    return Route(ia, ib, tuple(pts), used, round((r.cost.length_mm - rise) / 1000, 3),
                 round(rise / 1000, 3), round(2 * slack_m, 3))  # fmt: skip


def route(
    layout: Layout,
    a: PlacedRack | int,
    b: PlacedRack | int,
    slack_m: float = 0.0,
    _cache: Any = None,
) -> Route:
    """The shortest route between racks ``a`` and ``b`` through the pathways, with ``slack_m``
    at each end.

    Parameters
    ----------
    layout
        The floor layout.
    a
        One rack, or its index.
    b
        The other rack, or its index.
    slack_m
        The slack at each end.
    _cache
        Used internally; leave it out.

    Returns
    -------
    Route
        The route.

    Raises
    ------
    ICTDesignError
        A rack has no pathway, or no route joins them.
    """
    ia = a if isinstance(a, int) else layout.racks.index(a)
    ib = b if isinstance(b, int) else layout.racks.index(b)
    return _route(layout, ia, ib, slack_m, _engine(layout, ia, ib, _cache))


@dataclass(frozen=True, slots=True)
class Leg:
    """One straight run of a route along one pathway, from ``start`` to ``end`` (plan
    points)."""

    pathway: str
    start: Point
    end: Point


def legs(
    layout: Layout,
    a: PlacedRack | int,
    b: PlacedRack | int,
    *,
    slack_m: float = 0.0,
    net: Any = None,
) -> tuple[Route, tuple[Leg, ...]]:
    """The shortest route between racks ``a`` and ``b``, as ``route`` gives it, and its straight
    runs along the pathways in order, one a pathway's run from turn to turn (rises and drops
    between tiers left out). ``net`` is the
    layout's ``network``, when one has been worked out."""
    ia = a if isinstance(a, int) else layout.racks.index(a)
    ib = b if isinstance(b, int) else layout.racks.index(b)
    r, out, _ = traced(layout, ia, ib, slack_m, net)
    return r, out


def traced(
    layout: Layout, ia: int, ib: int, slack_m: float = 0.0, net: Any = None
) -> tuple[Route, tuple[Leg, ...], Any]:
    """``legs`` between racks ``ia`` and ``ib`` (indexes into ``layout.racks``), with the
    routing engine's route (``routing.Route``) they come from, edge by edge."""
    from ..routing.graph import display_names

    r = _engine(layout, ia, ib, net)
    out: list[Leg] = []
    lips: list[tuple[int, Point]] = []  # where a drop sweeps across the tray, by legs before it
    here = r.a
    for e in r.edges:
        pts = e.points if e.a == here else e.points[::-1]
        here = e.other(here)
        if e.kind == "drop" and e.plane == "plan":
            lips.append((len(out), (pts[0][0], pts[0][1]) if not out else (pts[-1][0], pts[-1][1])))
        if e.kind != "run":
            continue
        leg = Leg(e.pathway, (pts[0][0], pts[0][1]), (pts[-1][0], pts[-1][1]))
        if leg.start == leg.end:
            continue
        if out and _straight_on(out[-1], leg):
            leg = Leg(leg.pathway, out.pop().start, leg.end)
        out.append(leg)
    for n, lip in lips:  # the cable is in the tray as it sweeps off: count that stretch too
        if out and n == 0:
            out[0] = Leg(out[0].pathway, _reach(out[0].end, out[0].start, lip), out[0].end)
        elif out and n == len(out):
            out[-1] = Leg(out[-1].pathway, out[-1].start, _reach(out[-1].start, out[-1].end, lip))
    names = display_names(layout)
    shown = tuple(Leg(names.get(g.pathway, g.pathway), g.start, g.end) for g in out)
    return _route(layout, ia, ib, slack_m, r), shown, r


def corner_legs(layout: Layout, a: int, b: int, *, net: Any = None) -> tuple[Leg, ...]:
    """The route between racks ``a`` and ``b`` (indexes into ``layout.racks``) as straight legs
    from corner to corner along the pathways' centerlines, for a drawing that lays them out:
    each leg ends at the middle of the bend, tee or change of level where the next begins, and
    the first and last at the racks' drop points. ``legs`` gives the runs between the fittings.

    Parameters
    ----------
    layout
        The floor layout.
    a
        The rack the route starts from.
    b
        The rack it ends at.
    net
        The layout's ``network``, when one has been worked out.

    Returns
    -------
    tuple[Leg, ...]
        The legs, in order from ``a``.
    """
    from ..pathways.components import components
    from ..routing.graph import display_names, told_apart

    r = _engine(layout, a, b, net)
    told = told_apart(layout)
    fitted = {c.key: c for c in components(told) if c.reach_mm}
    names = display_names(layout)
    feet = {(d.rack, told.pathways[d.index].name): d.point for d in drops(layout)}
    ways: list[str] = []  # the pathway of the leg up to each turning point, and of the last
    turns: list[tuple[str, list[Point], set[str]]] = []  # each fitting: key, centers, pathways
    way = ""
    for e in r.edges:
        c = fitted.get(e.key)
        if e.kind in ("run", "drop"):
            way = way or e.pathway
        elif c is not None:
            key = c.key.rpartition(":")[0] if c.vertical else c.key
            if not turns or turns[-1][0] != key:  # a change of level's two bends are one turn
                ways.append(way)
                turns.append((key, [], set(c.pathways) | {c.pathway}))
                way = ""
            turns[-1][1].append((c.points[0][0], c.points[0][1]))
        elif e.key.endswith(":offset"):  # both bends of a change of level, in one edge
            key = e.key.removesuffix(":offset")
            ends = [fitted[f"{key}:{end}"] for end in ("top", "bottom")]
            ways.append(way)
            turns.append((key, [(c.points[0][0], c.points[0][1]) for c in ends],
                          {n for c in ends for n in (c.pathway, *c.pathways)}))  # fmt: skip
            way = ""
    ways.append(way)
    for i in range(1, len(turns)):  # fittings that touch: the leg is of the pathway they share
        ways[i] = ways[i] or min(turns[i - 1][2] & turns[i][2], default=ways[i - 1])
    drop = [e for e in r.edges if e.kind == "drop"]
    ways[0] = ways[0] or (drop[0].pathway if drop else "")
    ways[-1] = ways[-1] or (drop[-1].pathway if drop else "")
    middles = [(sum(x for x, _ in at) / len(at), sum(y for _, y in at) / len(at))
               for _, at, _ in turns]  # fmt: skip
    pts = [feet[a, ways[0]], *middles, feet[b, ways[-1]]]
    out: list[Leg] = []
    for n, way in enumerate(ways):
        leg = Leg(way, pts[n], pts[n + 1])
        if math.dist(leg.start, leg.end) <= _EPS:
            continue
        if out and _straight_on(out[-1], leg):
            leg = Leg(way, out.pop().start, leg.end)
        out.append(leg)
    return tuple(Leg(names.get(g.pathway, g.pathway), g.start, g.end) for g in out)


def _reach(a: Point, b: Point, p: Point) -> Point:
    """End ``b`` of the line from ``a``, moved on along it to the foot of point ``p`` when that
    lies past ``b``."""
    n = math.dist(a, b)
    if not n:
        return b
    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
    return (round(a[0] + ux * t), round(a[1] + uy * t)) if t > n else b


def _straight_on(a: Leg, b: Leg) -> bool:
    """Whether leg ``b`` carries straight on from leg ``a`` along the same pathway."""
    if a.pathway != b.pathway or a.end != b.start:
        return False
    (x0, y0), (x1, y1), (x2, y2) = a.start, a.end, b.end
    return abs((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) < _EPS and (
        (x1 - x0) * (x2 - x1) + (y1 - y0) * (y2 - y1) > 0
    )


def lengths(layout: Layout, to: PlacedRack | int, *, slack_m: float = 0.0) -> list[Route]:
    """The route from every other rack with a pathway to rack ``to``; racks with no route are
    left out.

    Parameters
    ----------
    layout
        The floor layout.
    to
        The rack, or its index.
    slack_m
        The slack at each end.

    Returns
    -------
    list[Route]
        The routes.
    """
    cache = network(layout)
    it = to if isinstance(to, int) else layout.racks.index(to)
    out = []
    for i in range(len(layout.racks)):
        if i == it:
            continue
        try:
            out.append(route(layout, i, it, slack_m, _cache=cache))
        except ValueError:
            continue
    return out


__all__ = [
    "END_REACH_MM",
    "Drop",
    "Leg",
    "Route",
    "corner_legs",
    "drops",
    "legs",
    "lengths",
    "network",
    "route",
    "traced",
]
