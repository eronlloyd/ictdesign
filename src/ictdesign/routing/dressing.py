"""Tray dressing (#605, R21): where each cable lies across a tray, so that it leaves where it
drops off without crossing the cables that stay.

``routing.assign`` says which runs a cable takes; ``dress`` lays the cables of each tray out
across its cross-section, as an installer dresses them. Along a tray, a cable is an interval:
from where it comes onto the tray to where it leaves, and at each end the side it comes or goes
by (``left`` or ``right``, looking along the tray from its first point to its last; ``end``
when it carries on along the tray's line, through a fitting to the next tray). The layout is
track assignment along each tray:

* **Lanes.** Cables of different kinds (``fiber``, ``copper``, ``coax``, or a request's
  segregation class) keep to lanes of their own, each as wide as its share of the tray's
  cable area at the tray's densest point, kinds in name order from the left.
* **Order.** Within a lane, a cable that leaves or joins by the left lies to the left of those
  that do not, and among those, one that is never on the tray where another crosses to the
  left edge lies outside it (``_side``): so cables that drop first lie outermost on the side
  they drop from, as with left-edge track assignment. Cables that only pass along lie in the
  middle, and those of the right side mirror the left. A cable that joins by one side and
  leaves by the other must cross the lane (``moves``); every crossing left is counted
  (``crossings``) and named.
* **Layers.** At each point, a lane holds as many cables side by side as its width takes; the
  rest lie in layers above, the cables that leave first on top, up to the stacking depth
  (``data/routing_rules.toml``, ``stacking-depth``).
* **Sections.** Between each place a cable joins or leaves, the tray's fill (measured as
  ``routing.assign`` measures it) against its limit, and the densest section named.

``section_view(tray, at_mm)`` draws the cross-section at a point: the tray, its lanes and each
cable in its place.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> from ictdesign.routing.catalog import hall
>>> lay = hall(1, 4)
>>> line = CableLine.of("cat6a", 1)
>>> reqs = [Request(f"C{k}", "rack:R000", f"rack:R00{k}", line) for k in (1, 2, 3)]
>>> tray = dress(assign(build(lay), lay, reqs), lay)[0]
>>> tray.pathway, tray.order, tray.crossings
('Row 0', (('copper', ('C1', 'C2', 'C3')),), ())
"""

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..spaces.floor import Layout
from .assign import Assignment, Request, _State

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


SIDES = ("left", "right", "end")
"""The ways a cable joins or leaves a tray: across its left or right side, looking along it
from its first point, or along its line (``end``)."""


def kind_of(request: Request) -> str:
    """The lane a request's cable keeps to: its segregation class when it has one, else
    ``copper`` (twisted pair), ``coax`` or ``fiber`` by its cable type (``fiber`` for a cable
    of no known type, such as a preterminated assembly)."""
    if request.segregation:
        return request.segregation
    t = request.cable.cable_type or ""
    if t.startswith("cat"):
        return "copper"
    if t.startswith("rg"):
        return "coax"
    return "fiber"


@dataclass(frozen=True, slots=True)
class Lie:
    """Where one cable lies on a tray: the cable's ``name``, its ``lane`` and ``track`` (0 the
    leftmost in the lane), from ``start_mm`` to ``end_mm`` along the tray, joining by
    ``joins`` and leaving by ``leaves`` (``SIDES``), and its diameter ``od_mm``."""

    name: str
    lane: str
    track: int
    start_mm: int
    end_mm: int
    joins: str
    leaves: str
    od_mm: float


@dataclass(frozen=True, slots=True)
class Section:
    """A stretch of tray between two places a cable joins or leaves: from ``start_mm`` to
    ``end_mm``, the ``cables`` on it, its ``fill_pct`` against ``limit_pct``, and the
    ``layers`` its fullest lane needs."""

    start_mm: int
    end_mm: int
    cables: tuple[str, ...]
    fill_pct: float
    limit_pct: float
    layers: int


@dataclass(frozen=True)
class Dressed:
    """One tray dressed: its ``pathway`` name, ``width_mm`` and ``depth_mm``, the ``lanes``
    (kind, width in mm, left to right), the ``order`` of cables across each lane, each
    cable's ``lies``, the ``sections`` along it, the cables that cross their lane to leave
    (``moves``), every crossing (``crossings``: the cable, the cable it crosses, where) and the
    most ``layers`` any lane needs anywhere."""

    pathway: str
    width_mm: float
    depth_mm: float
    lanes: tuple[tuple[str, float], ...]
    order: tuple[tuple[str, tuple[str, ...]], ...]
    lies: tuple[Lie, ...]
    sections: tuple[Section, ...]
    moves: tuple[str, ...]
    crossings: tuple[tuple[str, str, int], ...]
    layers: int

    @property
    def densest(self) -> Section | None:
        """The section with the highest fill (the first, along the tray, of equals)."""
        return max(self.sections, key=lambda s: (s.fill_pct, -s.start_mm), default=None)

    def on(self, at_mm: float) -> list[Lie]:
        """The cables on the tray at ``at_mm`` along it, left to right by lane and track."""
        lanes = [k for k, _ in self.lanes]
        here = [x for x in self.lies if x.start_mm <= at_mm <= x.end_mm]
        return sorted(here, key=lambda x: (lanes.index(x.lane), x.track))

    def stack(self, at_mm: float) -> dict[str, list[list[str]]]:
        """The cables at ``at_mm`` in each lane, layer by layer from the bottom, each layer
        left to right: the cables that leave last lie at the bottom."""
        widths = dict(self.lanes)
        out: dict[str, list[list[str]]] = {}
        for lane in widths:
            mine = [x for x in self.on(at_mm) if x.lane == lane]
            if not mine:
                continue
            od = max(x.od_mm for x in mine)
            per = max(1, math.floor(widths[lane] / od))
            by_leaving = sorted(mine, key=lambda x: (-x.end_mm, x.track))  # last to leave first
            rows = [by_leaving[i : i + per] for i in range(0, len(by_leaving), per)]
            out[lane] = [[x.name for x in sorted(row, key=lambda x: x.track)] for row in rows]
        return out


def _polyline(points):
    """Cumulative lengths along a plan polyline."""
    acc = [0.0]
    for p, q in itertools.pairwise(points):
        acc.append(acc[-1] + math.dist(p, q))
    return acc


def _project(points, acc, p) -> tuple[float, tuple[float, float], tuple[float, float]]:
    """Where plan point ``p`` falls along the polyline: the distance along it, the nearest
    point and the direction of the segment there (unit vector)."""
    best = None
    for i, (a, b) in enumerate(itertools.pairwise(points)):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n2 = dx * dx + dy * dy
        t = 0.0 if not n2 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
        q = (a[0] + t * dx, a[1] + t * dy)
        d = math.dist(p, q)
        if best is None or d < best[0] - 1e-9:
            n = math.sqrt(n2) or 1.0
            best = (d, acc[i] + t * math.sqrt(n2), q, (dx / n, dy / n))
    assert best is not None
    return best[1], best[2], best[3]


def _side(points, acc, at, beyond, half: float) -> str:
    """The side a cable at plan point ``at`` on the tray goes to when it reaches ``beyond``:
    ``left``, ``right``, or ``end`` when it stays within the tray's width of its line."""
    _, q, (ux, uy) = _project(points, acc, at)
    vx, vy = beyond[0] - q[0], beyond[1] - q[1]
    lateral = ux * vy - uy * vx  # positive to the left of the tray's direction
    if abs(lateral) <= half:
        return "end"
    return "left" if lateral > 0 else "right"


def _stretches(route, name: str):
    """Each stretch of ``route`` on pathway ``name``'s runs: the first and last run edges'
    indexes in the route."""
    idx = [i for i, e in enumerate(route.edges) if e.kind == "run" and e.pathway == name]
    out, start = [], None
    for k, i in enumerate(idx):
        if start is None:
            start = i
        nxt = idx[k + 1] if k + 1 < len(idx) else None
        if nxt is None or any(route.edges[j].kind == "run" for j in range(i + 1, nxt)):
            out.append((start, i))
            start = None
    return out


def _ends(route, i: int, j: int):
    """The plan points where the route comes onto the stretch of edges ``i`` to ``j`` and
    leaves it, and the points just beyond each (where it comes from and goes to)."""
    pts = route.points()
    here = route.a
    walked = []  # each edge's points in the route's direction
    for e in route.edges:
        walked.append(e.points if e.a == here else e.points[::-1])
        here = e.other(here)
    first, last = walked[i][0][:2], walked[j][-1][:2]
    before = walked[i - 1][0][:2] if i > 0 else pts[0][:2]
    after = walked[j + 1][-1][:2] if j + 1 < len(walked) else pts[-1][:2]
    return first, before, last, after


def _outermost(cables: list[dict], side: str) -> list[dict]:
    """Cables of one side of a lane, from that edge inward: each time the one present at the
    fewest of the others' crossing points on this side (ties by where it crosses, then its
    name), so a cable never lies outside one crossing to the edge while it is still there."""
    left = list(cables)
    out = []
    while left:

        def blocks(c):
            return sum(1 for o in left if o is not c
                       for q in o["sided"][side] if c["start"] < q < c["end"])  # fmt: skip

        pick = min(left, key=lambda c: (blocks(c), min(c["sided"][side]), c["name"]))
        out.append(pick)
        left.remove(pick)
    return out


def dress(assignment: Assignment, layout: Layout, *, standard: str = "tia",
          fill_limit_pct: float | None = None,
          kind: Callable[[Request], str] = kind_of) -> tuple[Dressed, ...]:  # fmt: skip
    """Dress every tray ``assignment`` put cables in, in pathway order.

    Parameters
    ----------
    assignment
        The cables assigned (``routing.assign``).
    layout
        The layout it was routed through.
    standard
        The tray fill standard, as ``assign`` was given it.
    fill_limit_pct
        A project's own fill limit, as ``assign`` was given it.
    kind
        The lane each request keeps to (``kind_of`` by default).
    """
    state = _State(layout, standard, fill_limit_pct, {}, 0.0)
    out = []
    for w in layout.pathways:
        if not _is_tray(w):
            continue
        pts = [tuple(p) for p in w.points]
        acc = _polyline(pts)
        half = w.width_mm / 2
        cables = []
        for p in assignment.placed:
            if p.route is None:
                continue
            for n, (i, j) in enumerate(_stretches(p.route, w.name)):
                first, before, last, after = _ends(p.route, i, j)
                s, _, _ = _project(pts, acc, first)
                t, _, _ = _project(pts, acc, last)
                joins = _side(pts, acc, first, before, half) if i > 0 else "end"
                leaves = _side(pts, acc, last, after, half) if j + 1 < len(p.route.edges) else "end"
                if s > t:
                    s, t = t, s
                    joins, leaves = leaves, joins
                name = p.request.name if n == 0 else f"{p.request.name}#{n + 1}"
                ev: dict[str, list[int]] = {"left": [], "right": []}
                for side, q in ((joins, s), (leaves, t)):
                    if side in ev:
                        ev[side].append(round(q))
                cables.append({"name": name, "start": round(s), "end": round(t),
                               "joins": joins, "leaves": leaves, "events": ev,
                               "kind": kind(p.request), "line": p.request.cable})  # fmt: skip
        if not cables:
            continue
        out.append(_lay(w, cables, state))
    return tuple(out)


def _is_tray(w) -> bool:
    from .assign import _TRAYS, _carrier

    return _carrier(w) in _TRAYS


def _lay(w, cables: list[dict], state: _State) -> Dressed:
    cuts = sorted({c["start"] for c in cables} | {c["end"] for c in cables})
    spans = list(itertools.pairwise(cuts)) or [(cuts[0], cuts[0])]
    # lanes: each kind's share of the cable area where the tray is fullest
    kinds = sorted({c["kind"] for c in cables})
    area = dict.fromkeys(kinds, 0.0)
    for a, b in spans:
        here = [c for c in cables if c["start"] <= a and c["end"] >= b]
        got = {k: sum(c["line"].area_total_mm2 for c in here if c["kind"] == k) for k in kinds}
        if sum(got.values()) > sum(area.values()):
            area = got
    total = sum(area.values()) or 1.0
    lanes = tuple((k, round(w.width_mm * area[k] / total, 1) if len(kinds) > 1 else w.width_mm)
                  for k in kinds)  # fmt: skip
    order, lies, moves = [], [], []
    for k, _ in lanes:
        mine = [c for c in cables if c["kind"] == k]
        for c in mine:  # a side matters only where another cable of the lane is on the tray
            c["sided"] = {side: [q for q in c["events"][side]
                                 if any(o is not c and o["start"] < q < o["end"] for o in mine)]
                          for side in ("left", "right")}  # fmt: skip
        lefts = [c for c in mine if c["sided"]["left"] and not c["sided"]["right"]]
        rights = [c for c in mine if c["sided"]["right"] and not c["sided"]["left"]]
        both = [c for c in mine if c["sided"]["left"] and c["sided"]["right"]]
        middle = sorted((c for c in mine if not c["sided"]["left"] and not c["sided"]["right"]),
                        key=lambda c: c["name"])  # fmt: skip
        movers = sorted(both, key=lambda c: c["name"])
        moves += [c["name"] for c in movers]
        row = (_outermost(lefts, "left") + middle + movers
               + _outermost(rights, "right")[::-1])  # fmt: skip
        order.append((k, tuple(c["name"] for c in row)))
        for track, c in enumerate(row):
            lies.append(Lie(c["name"], k, track, c["start"], c["end"], c["joins"], c["leaves"],
                            c["line"].od_mm))  # fmt: skip
    crossings = _crossings(cables, dict(order))
    widths = dict(lanes)
    sections, most = [], 0
    for a, b in spans:
        here = [c for c in cables if c["start"] <= a and c["end"] >= b and b > a]
        if not here:
            continue
        got = state.measure(w.name, [c["line"] for c in here])
        fill, limit = (round(got[0], 2), got[1]) if got else (0.0, 0.0)
        layers = 0
        for k in kinds:
            mine = [c for c in here if c["kind"] == k]
            if mine:
                od = max(c["line"].od_mm for c in mine)
                per = max(1, math.floor(widths[k] / od))
                layers = max(layers, -(-len(mine) // per))
        most = max(most, layers)
        sections.append(Section(a, b, tuple(sorted(c["name"] for c in here)), fill, limit,
                                layers))  # fmt: skip
    return Dressed(w.name, w.width_mm, w.depth_mm, lanes, tuple(order),
                   tuple(sorted(lies, key=lambda x: x.name)), tuple(sections),
                   tuple(sorted(moves)), crossings, most)  # fmt: skip


def _crossings(cables: list[dict], order: dict[str, tuple[str, ...]]):
    """Every place a cable crosses another of its lane to reach the side it joins or leaves
    by: (the cable, the one it crosses, where along the tray)."""
    where = {c["name"]: c for c in cables}
    out = []
    for names in order.values():
        for pos, name in enumerate(names):
            c = where[name]
            for side, others in (("left", names[:pos]), ("right", names[pos + 1 :])):
                for q in c["events"][side]:
                    for o in others:
                        oc = where[o]
                        if oc["start"] < q < oc["end"]:
                            out.append((name, o, q))
    return tuple(sorted(out))


def section_view(tray: Dressed, at_mm: float, *, title: str | None = None) -> "Drawing":
    """The tray's cross-section at ``at_mm`` along it, looking along the tray from its first
    point: its outline, each lane, and each cable in its layer, the cables of the left side
    packed from the left wall and those of the right side from the right, colored by the side
    they leave by (left blue, right orange, along the tray gray). The title names the point.

    Returns
    -------
    draw.Drawing
        The drawing, in mm, the tray's floor at y = 0 and its cables above it (negative y).
    """
    from ..draw import Circle, Drawing, Line, Style, Text

    label = title or f"{tray.pathway} at {at_mm / 1000:.2f} m"
    d = Drawing(title=label)
    d.styles["tray"] = Style(stroke="#495057", width=3.0, layer="dressing/tray")
    d.styles["lane"] = Style(stroke="#adb5bd", width=1.0, dash=True, layer="dressing/lanes")
    d.styles["cable"] = Style(stroke="#212529", width=0.6, layer="dressing/cables")
    d.styles["label"] = Style(color="#495057", layer="dressing/labels")
    colors = {"left": "#4dabf7", "right": "#ffa94d", "end": "#ced4da"}
    w, h = tray.width_mm, tray.depth_mm
    d.add(Line(0, 0, 0, -h, style="tray"), Line(0, 0, w, 0, style="tray"),
          Line(w, 0, w, -h, style="tray"))  # fmt: skip
    d.add(Text(w / 2, -h - 14, label, 9, style="label"))
    x0 = 0.0
    stacks = tray.stack(at_mm)
    lies = {x.name: x for x in tray.on(at_mm)}
    for n, (lane, width) in enumerate(tray.lanes):
        if n:
            d.add(Line(x0, 0, x0, -h, style="lane"))
        d.add(Text(x0 + width / 2, 12, lane, 8, style="label"))
        for level, row in enumerate(stacks.get(lane, [])):
            right = [m for m in row if "right" in (lies[m].leaves, lies[m].joins)
                     and lies[m].leaves != "left"]  # fmt: skip
            left = [m for m in row if m not in right]
            r = max(lies[m].od_mm for m in row) / 2
            y = -(r + 2 * r * level)
            spots = [(m, x0 + r + 2 * r * k) for k, m in enumerate(left)]
            spots += [(m, x0 + width - r - 2 * r * k) for k, m in enumerate(reversed(right))]
            for m, cx in spots:
                x = lies[m]
                d.add(Circle(cx, y, x.od_mm / 2, fill=colors[x.leaves], style="cable",
                             title=f"{m}: {lane}, track {x.track}, leaves {x.leaves} at "
                                   f"{x.end_mm / 1000:.2f} m"))  # fmt: skip
        x0 += width
    return d.fit(margin=8)


__all__ = ["SIDES", "Dressed", "Lie", "Section", "dress", "kind_of", "section_view"]
