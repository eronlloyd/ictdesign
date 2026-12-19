"""Pole lines along a site's streets (#758, iteration 2): poles set in the right of way, spans
of strand between them, and what each span crosses, so aerial routes run on the poles.

``pole_lines(site)`` gives the site a pole line along each street a cable can follow
(``spaces.streets.ROUTED``), the way the plant stands in an older town:

* **Which streets.** Every street and alley, except a street whose lots are served from the
  alleys behind them: when most of a street's lots are nearer an alley than the street itself,
  as rowhouses backing onto an alley are, the street's line runs in the alley instead and the
  street keeps no poles. A street with no lots of its own (a cross street of the core grid)
  keeps its line, which joins the alleys.
* **Where on the street.** Each pole stands ``setback_m`` inside the edge of the street's right
  of way, on the right of the street's direction (``offset_m`` gives a street kind's own
  offset from the centerline); an alley's poles stand at its middle less ``setback_m`` from
  each edge.
* **How far apart.** Poles are spread evenly along each run between two junctions, no more
  than ``span_m`` apart. At each junction of two lines one **corner pole** stands on the
  corner, past the cross street's right of way, and both lines take it; a span from it to the
  other line's next pole crosses the street. A dead end keeps a pole at its end.
* **What a span crosses.** A span that crosses a street, the rail line or the creek records it
  (``pathways.aerial.Crossing``: ``road``, ``railroad`` or ``water``), so
  ``pathways.aerial.clearances`` checks the strand's height over it. Spans are attached
  ``height_m`` above grade, and a span over rails at ``rail_height_m`` on taller poles.
* **Guys.** A dead end, and a pole where the line turns more than ``guy_angle_deg``, gets a
  down guy at the strand's height, its lead as long as that height, pointing away from where
  the spans pull (``pathways.structures.Guy``), for ``pathways.pole_loading`` to check.

Each line is a ``pathways.systems.PathwaySystem`` named ``<street> pole line``, its spans in
order, and each line is a tension section of its own. Poles are numbered ``P-001`` on, line by
line; spans ``S-0001`` on.

>>> from ictdesign.spaces.towns import town
>>> site = pole_lines(town(300, seed=1))
>>> len(site.poles), len(site.pathways), len(site.systems)
(147, 157, 14)
>>> sorted({c.surface for s in site.pathways for c in s.crossings})
['railroad', 'road', 'water']
>>> [s.name for s in site.systems if "Alley" in s.name]
['North Alley pole line', 'Main Alley pole line']
>>> sum(1 for p in site.poles if p.guys)
30
"""

from __future__ import annotations

import bisect
import dataclasses
import itertools
import math
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..precision import EPS
from ..units import ft_to_m

if TYPE_CHECKING:
    from ..spaces.site import Site

__all__ = ["PoleLineError", "pole_lines", "lines", "SPAN_M", "SETBACK_M", "HEIGHT_M",
           "RAIL_HEIGHT_M", "POLE_LENGTH_M", "RAIL_POLE_LENGTH_M", "GUY_ANGLE_DEG"]  # fmt: skip

Point = tuple[float, float]

SPAN_M = 45.0
"""The longest span between two poles of a line, m (about 150 ft)."""
SETBACK_M = 1.0
"""How far inside the edge of the right of way a pole stands, m."""
HEIGHT_M = ft_to_m(20)
"""Where the strand is attached above grade, m."""
RAIL_HEIGHT_M = ft_to_m(30)
"""Where the strand of a span over rails is attached above grade, m."""
POLE_LENGTH_M = ft_to_m(40)
"""The length of a pole, m."""
RAIL_POLE_LENGTH_M = ft_to_m(45)
"""The length of a pole at either end of a span over rails, m."""
GUY_ANGLE_DEG = 10.0
"""A pole where its line turns more than this is guyed, as every dead end is, degrees."""

_SURFACE = {"rail": "railroad", "creek": "water"}  # a crossing's surface by feature kind


class PoleLineError(ICTDesignError):
    """A site has no streets to set poles along, or a value is out of range."""


def _half_m(kind: str) -> float:
    from ..data import rows

    return next(r["half_m"] for r in rows("towns", "right_of_way") if r["slug"] == kind)


def _runs(points) -> list[float]:
    return [0.0, *itertools.accumulate(math.dist(p, q) for p, q in itertools.pairwise(points))]


def _at(points, runs: list[float], s: float) -> tuple[Point, Point]:
    """The point ``s`` mm along a polyline and its direction there (a unit vector)."""
    s = min(max(s, 0.0), runs[-1])
    i = min(max(bisect.bisect_right(runs, s) - 1, 0), len(points) - 2)
    (ax, ay), (bx, by) = points[i], points[i + 1]
    n = math.dist(points[i], points[i + 1]) or 1.0
    t = (s - runs[i]) / n
    return (ax + t * (bx - ax), ay + t * (by - ay)), ((bx - ax) / n, (by - ay) / n)


def _right(p: Point, d: Point, o: float) -> Point:
    """The point ``o`` mm to the right of ``p`` facing ``d``: with y south, right is (-dy, dx)."""
    return (p[0] - d[1] * o, p[1] + d[0] * o)


def _cross(a: Point, b: Point, c: Point, d: Point) -> float | None:
    """How far along ab (0 to 1) it crosses cd, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if den == 0:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    return t if 0 < t < 1 and 0 <= u <= 1 else None


def _dist(p: Point, points) -> float:
    best = math.inf
    for a, b in itertools.pairwise(points):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = dx * dx + dy * dy
        t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
        best = min(best, math.dist(p, (a[0] + t * dx, a[1] + t * dy)))
    return best


def lines(site: Site, *, alleys: bool = True) -> list:
    """The streets ``pole_lines`` sets poles along (see the module), in the site's order.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with ``streets`` and ``parcels``.
    alleys
        Run the line in the alleys behind lots that back onto one; False keeps every street.

    Returns
    -------
    list[Street]
        The streets.
    """
    from ..spaces.streets import ROUTED

    routed = [s for s in site.streets if s.kind in ROUTED]
    back = [s for s in routed if s.kind == "alley"]
    if not alleys:
        return [s for s in routed if s.kind != "alley"]
    keep = []
    for s in routed:
        lots = [p for p in site.parcels if p.street == s.name]
        if s.kind != "alley" and lots and back:
            rear = sum(1 for p in lots if min(_dist(p.centroid, a.points) for a in back)
                       < _dist(p.centroid, s.points))  # fmt: skip
            if rear * 2 > len(lots):
                continue  # its lots are served from the alleys behind them
        keep.append(s)
    return keep


def pole_lines(site: Site, *, span_m: float = SPAN_M, setback_m: float = SETBACK_M,
               offset_m: dict[str, float] | None = None, alleys: bool = True,
               height_m: float = HEIGHT_M, rail_height_m: float = RAIL_HEIGHT_M,
               pole_length_m: float = POLE_LENGTH_M,
               rail_pole_length_m: float = RAIL_POLE_LENGTH_M, pole_class: str = "4",
               strand: str = "6m", guy_angle_deg: float = GUY_ANGLE_DEG) -> Site:  # fmt: skip
    """The site with a pole line along its streets (see the module): its poles, spans and a
    pathway system for each line added to what it had.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with ``streets`` (and ``parcels``, to choose the alleys).
    span_m
        The longest span, m.
    setback_m
        How far inside the edge of the right of way a pole stands, m.
    offset_m
        A pole's offset from the centerline by street kind, m, in place of the right of way
        (``data/towns.toml``) less ``setback_m``.
    alleys
        Run lines in the alleys behind lots that back onto one.
    height_m
        Where the strand is attached above grade, m.
    rail_height_m
        Where the strand of a span over rails is attached, m.
    pole_length_m
        The length of each pole, m.
    rail_pole_length_m
        The length of a pole at either end of a span over rails, m.
    pole_class
        Each pole's class.
    strand
        The messenger strand (``data/strand.toml``), of the spans and the guys.
    guy_angle_deg
        Guy a pole where its line turns more than this, and every dead end; less than 0 sets
        no guys.

    Returns
    -------
    Site
        A copy of the site with the poles, spans and pole line systems added.

    Raises
    ------
    PoleLineError
        The site has no streets to set poles along, or a length is 0 or less.
    """
    from ..routing.streets import along, build
    from .aerial import Crossing, Span
    from .structures import Guy, Pole
    from .systems import PathwaySystem

    if min(span_m, height_m, rail_height_m, pole_length_m, rail_pole_length_m) <= 0:
        raise PoleLineError("Spans, heights and pole lengths are more than 0 m.")
    if setback_m < 0:
        raise PoleLineError("A pole's setback is 0 m or more.")
    chosen = lines(site, alleys=alleys)
    if not chosen:
        raise PoleLineError(f"{site.name} has no streets to set poles along.")
    offsets = dict(offset_m or {})
    span = span_m * 1000
    for s in chosen:
        if s.kind not in offsets:
            offsets[s.kind] = max(_half_m(s.kind) - setback_m, 0.0)

    # where the lines meet: from the routing graph of the lines alone
    graph = build(dataclasses.replace(site, streets=chosen, parcels=[], buildings=[]))
    by_name = {s.name: s for s in chosen}
    meets: dict[str, list[tuple[float, str]]] = {s.name: [] for s in chosen}
    joined: dict[str, list[str]] = {}
    for nid, node in graph.graph.nodes.items():
        if not nid.startswith("junction:"):
            continue
        at = node.at[:2]
        names = [s.name for s in chosen if _dist(at, s.points) < 1]  # three may meet at one
        joined[nid] = names
        for n in names:
            meets[n].append((along(by_name[n].points, at)[0], nid))

    # a corner pole at each junction, where the first two lines' pole lines meet
    corner: dict[str, Point] = {}
    for nid, names in joined.items():
        at = graph.graph.nodes[nid].at[:2]
        sides = []
        for n in names[:2]:
            line = by_name[n]
            runs = _runs(line.points)
            s0 = next(r for r, k in meets[n] if k == nid)
            _, d = _at(line.points, runs, s0 + (-1 if s0 >= runs[-1] - 1 else 1))
            sides.append((d, offsets[line.kind] * 1000))
        (d1, o1), (d2, o2) = sides
        n1, n2 = (-d1[1], d1[0]), (-d2[1], d2[0])  # their right-hand normals
        det = n1[0] * n2[1] - n1[1] * n2[0]
        if abs(det) < 0.2:  # nearly parallel: the first line's side
            corner[nid] = (at[0] + n1[0] * o1, at[1] + n1[1] * o1)
        else:  # the point o1 to the right of the first and o2 to the right of the second
            u = (o1 * n2[1] - o2 * n1[1]) / det
            v = (n1[0] * o2 - n2[0] * o1) / det
            corner[nid] = (at[0] + u, at[1] + v)

    poles: list = []
    spans: list = []
    systems: list = []
    tags: dict[tuple[int, int], str] = {}
    xy: dict[str, Point] = {}

    def pole_at(p: Point) -> str:
        k = (round(p[0]), round(p[1]))
        if k not in tags:
            tags[k] = f"P-{len(tags) + 1:03d}"
            xy[tags[k]] = k
            poles.append(tags[k])
        return tags[k]

    crossed = [s for s in site.streets if s.kind != "alley"]  # streets, rails and water
    for s in chosen:
        runs = _runs(s.points)
        o = offsets[s.kind] * 1000
        stops = sorted(set(meets[s.name]))
        keys = [(0.0, ""), *stops, (runs[-1], "")]
        chain: list[Point] = []
        for (r0, j0), (r1, j1) in itertools.pairwise(keys):
            if j0:
                chain.append(corner[j0])
            if r1 - r0 <= 0:
                continue
            n = max(1, math.ceil((r1 - r0) / span))
            for k in range(n + 1):
                if (k == 0 and j0) or (k == n and j1):
                    continue  # the corner pole stands there
                p, d = _at(s.points, runs, r0 + (r1 - r0) * k / n)
                chain.append(_right(p, d, o))
        corners = set(corner.values())
        kept: list[Point] = []
        for p in chain:  # a pole a few meters from a corner pole gives way to it
            if (
                kept
                and math.dist(kept[-1], p) < span / 5
                and not (p in corners and kept[-1] in corners)
            ):
                if p in corners:
                    kept[-1] = p
                continue
            kept.append(p)
        chain = kept
        even: list[Point] = chain[:1]
        for p, q in itertools.pairwise(chain):  # no span longer than span_m, even round a corner
            n = math.ceil(math.dist(p, q) / span - EPS)
            even += [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n)
                     for k in range(1, n + 1)]  # fmt: skip
        names = [pole_at(p) for p in even]
        members = []
        for a_tag, b_tag in itertools.pairwise(names):
            if a_tag == b_tag:
                continue
            pa, pb = xy[a_tag], xy[b_tag]
            crossings = []
            for t in crossed:
                if t.name == s.name:
                    continue
                for c, d in itertools.pairwise(t.points):
                    f = _cross(pa, pb, c, d)
                    if f is not None:
                        crossings.append(
                            Crossing(
                                round(f * math.dist(pa, pb) / 1000, 2),
                                _SURFACE.get(t.kind, "road"),
                                label=t.name,
                            )
                        )
            crossings.sort(key=lambda c: c.station_m)
            rail = any(c.surface == "railroad" for c in crossings)
            h = rail_height_m if rail else height_m
            name = f"S-{len(spans) + 1:04d}"
            spans.append(Span(name, (pa, pb), a=a_tag, b=b_tag, strand=strand,
                              section=f"{s.name} pole line", heights_m=(h, h),
                              crossings=tuple(crossings)))  # fmt: skip
            members.append(name)
        if members:
            systems.append(PathwaySystem(f"{s.name} pole line", members, "telecom"))
    # a down guy at each dead end and each pole where the line turns more than guy_angle_deg,
    # its lead as long as its height, away from where the spans pull
    pull: dict[str, list[float]] = {t: [0.0, 0.0, 0.0] for t in poles}
    for w in spans:
        for end, other, h in ((w.a, w.points[1], w.heights_m[0]), (w.b, w.points[0],
                                                                    w.heights_m[1])):  # fmt: skip
            here = xy[end]
            n = math.dist(here, other)
            pull[end][0] += (other[0] - here[0]) / n
            pull[end][1] += (other[1] - here[1]) / n
            pull[end][2] = max(pull[end][2], h)
    least = 2 * math.sin(math.radians(guy_angle_deg) / 2)  # the pull of two spans that turn so
    guys: dict[str, tuple] = {}
    for t, (px, py, h) in pull.items():
        if guy_angle_deg >= 0 and math.hypot(px, py) > least - EPS:
            bearing = math.degrees(math.atan2(py, -px))  # away from the pull; y runs south
            guys[t] = (Guy(round(h, 2), round(h, 2), round(bearing % 360, 1), strand=strand,
                           label="down guy"),)  # fmt: skip
    tall = {t for w in spans if any(c.surface == "railroad" for c in w.crossings)
            for t in (w.a, w.b)}  # fmt: skip
    placed = [Pole(tag, *xy[tag], rail_pole_length_m if tag in tall else pole_length_m,
                   pole_class=pole_class, guys=guys.get(tag, ())) for tag in poles]  # fmt: skip
    return dataclasses.replace(site, poles=[*site.poles, *placed],
                               pathways=[*site.pathways, *spans],
                               systems=[*site.systems, *systems])  # fmt: skip
