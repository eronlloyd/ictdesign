"""An independent check of a finished route: it shares no code with the search, so a bug there
can't hide itself here.

``verify(route, layout)`` re-derives what it can from the route's own geometry (the points
each edge traces) and the layout, and re-tests the hard rules a route must keep:

* **connected**: each edge joins the node before it to the node after it, and where one edge
  ends the next begins, within ``pathways.components.SNAP_MM``;
* **ends**: it starts at rack ``a`` and ends at rack ``b``, and the drawn ends lie over (or
  under) those racks in plan;
* **length**: its length is its edges' lengths plus the slack at both ends; each straight
  edge is as long as the distance between its ends, and each curved one no shorter than that;
* **no square turn**: nowhere along it, inside an edge or where two meet, does it change
  direction by more than ``KINK_DEG`` at one point (a sweep is drawn in steps of 15 degrees
  or less), and no turn is round a radius of 0;
* **bend radius**: every turn keeps the radius it was routed to keep;
* **no pruned edge**: with ``rules``, no hard rule takes out an edge it uses.

``verify_assignment(assignment)`` checks each placed route the same way and that every run's
fill is within its limit and lists the cables whose routes pass through it.

Each returns a list of problems in words: empty when the route is sound.

>>> from ictdesign.routing import build, shortest
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("G4")
>>> verify(shortest(build(f.layout), f.a, f.b), f.layout)
[]
"""

import itertools
import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..pathways.components import SNAP_MM
from ..precision import fmt
from ..spaces.floor import Layout
from ..spaces.keys import rack_key

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .assign import Assignment
    from .rules import Rules
    from .search import Route


KINK_DEG = 30.0  # the most a route may change direction at one drawn point
_GAP_MM = SNAP_MM + 1.0  # ends this close are one point (whole-mm rounding at each end)


def _direction(p, q) -> tuple[float, float, float] | None:
    d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
    n = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
    return None if n < 1.0 else (d[0] / n, d[1] / n, d[2] / n)


def _angle_deg(u, v) -> float:
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))
    return math.degrees(math.acos(dot))


def _polyline(points: Sequence) -> float:
    return sum(math.dist(p, q) for p, q in itertools.pairwise(points))


def _traced(route) -> list[tuple]:
    """Each edge with its points in the direction the route takes it."""
    out = []
    for here, e in zip(route.nodes, route.edges, strict=False):
        pts = list(e.points) if e.a == here else list(e.points)[::-1]
        out.append((e, pts))
    return out


def verify(route: "Route", layout: Layout, *, rules: "Rules | None" = None) -> list[str]:
    """The problems with ``route`` (a ``routing.Route``) in ``layout``, checked without the
    search's code; empty when it keeps every rule.

    Parameters
    ----------
    route
        The route.
    layout
        The layout it was routed through.
    rules
        The ``routing.rules.Rules`` it was routed under, if any: no edge may be one a hard rule
        takes out.

    Returns
    -------
    list of str
        The problems, in the order the checks run.
    """
    out: list[str] = []
    nodes, edges = route.nodes, route.edges
    if len(nodes) != len(edges) + 1:
        return [f"{len(nodes)} nodes for {len(edges)} edges: a route has one more node."]
    for i, e in enumerate(edges):
        if {e.a, e.b} != {nodes[i], nodes[i + 1]}:
            out.append(f"{e.key} doesn't join {nodes[i]} to {nodes[i + 1]}.")
    if nodes[0] != route.a or nodes[-1] != route.b:
        out.append(f"It runs {nodes[0]} to {nodes[-1]}, not {route.a} to {route.b}.")
    traced = _traced(route)
    for (e1, p1), (e2, p2) in itertools.pairwise(traced):
        if math.dist(p1[-1], p2[0]) > _GAP_MM:
            out.append(f"A gap of {fmt(math.dist(p1[-1], p2[0]), 'length_mm', places=0)} between "
                       f"{e1.key} and "
                       f"{e2.key}.")  # fmt: skip
    racks = {rack_key(layout, p): p for p in layout.racks}
    for key, end in ((route.a, traced[0][1][0] if traced else None),
                     (route.b, traced[-1][1][-1] if traced else None)):  # fmt: skip
        p = racks.get(key, racks.get(key.split("/", 1)[0]))  # a port's rack (routing.equipment)
        if p is None:
            out.append(f"{key} is not a rack of the layout.")
            continue
        x0, y0, x1, y1 = p.box_mm
        if end is not None and not (x0 - _GAP_MM <= end[0] <= x1 + _GAP_MM
                                    and y0 - _GAP_MM <= end[1] <= y1 + _GAP_MM):  # fmt: skip
            out.append(f"It ends at ({end[0]:.0f}, {end[1]:.0f}), off {key}.")
    total = sum(e.length_mm for e in edges) + 2 * route.slack_mm
    if route.length_mm != total:
        out.append(f"Its length is {route.length_mm} mm; its edges and slack add to {total} mm.")
    for e, pts in traced:
        key = e.key
        chord = math.dist(pts[0], pts[-1])
        if e.length_mm < chord - _GAP_MM:
            out.append(f"{key} is {e.length_mm} mm long, shorter than the "
                       f"{fmt(chord, 'length_mm', places=0)} "
                       "between its ends.")  # fmt: skip
        if len(pts) == 2 and abs(e.length_mm - chord) > _GAP_MM:
            out.append(
                f"{key} is straight but {e.length_mm} mm long, not "
                f"{fmt(chord, 'length_mm', places=0)}."
            )
    path = [p for _, pts in traced for p in pts]
    ways = [d for p, q in itertools.pairwise(path) if (d := _direction(p, q))]
    for u, v in itertools.pairwise(ways):
        if _angle_deg(u, v) > KINK_DEG:
            out.append(f"It turns {_angle_deg(u, v):.0f} degrees at one point: a square turn.")
            break
    need = route.bend_radius_mm
    for e in edges:
        if not e.turn_deg or e.radius_mm is None:
            continue
        if e.radius_mm <= 0:
            out.append(f"{e.key} turns {e.turn_deg} degrees round a square corner.")
        elif e.radius_mm < need:
            out.append(f"{e.key} turns round {e.radius_mm} mm, under the {need:g} mm it needs.")
    if rules is not None:
        for e in edges:
            for f in rules.judge(e):
                if f.action == "pruned":
                    out.append(f"It takes {e.key}, which {f.rule} takes out: {f.message}")
    return out


def verify_assignment(assignment: "Assignment", layout: Layout) -> list[str]:
    """The problems with an ``routing.Assignment``: each placed route's (``verify``), then
    each run's fill over its limit or listing other cables than the routes through it.

    Parameters
    ----------
    assignment
        The assignment.
    layout
        The layout it was routed through.

    Returns
    -------
    list of str
        The problems, each placed cable's first, then the fills'.
    """
    out: list[str] = []
    through: dict[str, set[str]] = {}
    for p in assignment.placed:
        if p.route is None:
            continue
        out += [f"{p.request.name}: {m}" for m in verify(p.route, layout)]
        for e in p.route.edges:
            if e.kind == "run":
                through.setdefault(e.key, set()).add(p.request.name)
    for f in assignment.fills:
        if f.fill_pct > f.limit_pct:
            out.append(f"{f.key} is {f.fill_pct:.6g}% full, over its {f.limit_pct:g}% limit.")
        if set(f.cables) != through.get(f.key, set()):
            out.append(f"{f.key} lists {sorted(f.cables)}, but "
                       f"{sorted(through.get(f.key, set()))} pass through it.")  # fmt: skip
    return out


__all__ = ["KINK_DEG", "verify", "verify_assignment"]
