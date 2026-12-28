"""Guide lines: one line that joins separate pathways into a route.

A route often changes kind on its way: a tray, then conduits over a closed ceiling, then the
tray again, or J-hooks. Each is a ``Pathway`` of its own, and no fitting joins them. A
``GuideLine`` runs through them all. It is a line of the design (``layout.guide_lines``), never a
part: it is in no drawing, model or bill of materials.

``routing.build`` lets cables pass at each **handoff**: where one pathway on the line ends and
the next begins, no more than ``transitions.REACH_MM`` apart and going the same way.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.transitions import through_conduits
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> tray = Pathway("T-1", ((500, 1500), (11500, 1500)), 304.8, 2700,
...                product="generic:ladder-12x4")
>>> over = through_conduits(tray, rect(4000, 0, 4000, 3000), [CableLine.of("cat6a", 120)])
>>> level = Layout(Floor("Level 1", rect(0, 0, 12000, 3000), ceiling_mm=3900))
>>> level.pathways += over.pathways
>>> line = draw(level, "Route 1", tray.points)
>>> line.pathways
('T-1', 'T-1 conduit-A1', 'T-1 conduit-A2', 'T-1 after')
>>> for h in handoffs(level, line):
...     print(f"{h.a} to {h.b}: {h.gap_mm:.0f} mm")
T-1 to T-1 conduit-A1: 100 mm
T-1 to T-1 conduit-A2: 100 mm
T-1 conduit-A1 to T-1 after: 100 mm
T-1 conduit-A2 to T-1 after: 100 mm
>>> check(level)
[]

``check`` finds a break in the line, a pathway that has left it, and a corner at a handoff:

>>> level.pathways[-1] = Pathway("T-1 after", ((9300, 1500), (11500, 1500)), 304.8, 2700,
...                              product="generic:ladder-12x4")
>>> print(check(level)[0].message)
Route 1 breaks between T-1 conduit-A1 and T-1 after: they are 1000 mm apart, and cables can cross \
152 mm at most.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..precision import EPS, fmt
from ..problems import Problem
from ..spaces.floor import Layout, Pathway
from .components import SNAP_MM, carrier_of
from .transitions import REACH_MM

__all__ = [
    "MAX_TURN_DEG", "WITHIN_MM", "GuideLine", "GuideLineError", "Handoff", "check", "draw",
    "handoffs",
]  # fmt: skip

WITHIN_MM = 600.0  # how far off its line a pathway may run: a design default
MAX_TURN_DEG = 30.0  # the most a route may turn between two pathways, as routing.search takes it


class GuideLineError(ICTDesignError, ValueError):
    """A guide line that can't be drawn as it is given."""


@dataclass(frozen=True, slots=True)
class GuideLine:
    """A line through separate pathways that make one route: its ``name``, its ``points`` in
    plan, the names of the ``pathways`` on it, in order along it, and how far off it they
    may run (``within_mm``, to a pathway's middle)."""

    name: str
    points: tuple[Point, ...]
    pathways: tuple[str, ...] = ()
    within_mm: float = WITHIN_MM


@dataclass(frozen=True, slots=True)
class _End:
    """One end of a pathway: where it is, the way a cable goes on out of it, and how far along
    the guide line."""

    way: Pathway
    at: Point
    out: Point
    station_mm: float

    @property
    def size_mm(self) -> tuple[float, float]:
        """The width and the height of the pathway's opening."""
        prod = carrier_of(self.way)[1]
        return ((prod.outer_mm, prod.outer_mm) if prod.carrier == "conduit"
                else (self.way.width_mm, self.way.depth_mm))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Handoff:
    """Where cables pass from pathway ``a`` to pathway ``b`` on a guide line, with no fitting
    between: from ``start`` to ``end`` in plan, across ``gap_mm`` from the opening of one to
    the opening of the other, turning ``turn_deg``. ``way_in`` and ``way_out`` are the ways the
    cables go as they leave the one and enter the other, as unit vectors."""

    a: str
    b: str
    start: Point
    end: Point
    gap_mm: float
    turn_deg: float
    way_in: Point
    way_out: Point

    @property
    def passes(self) -> bool:
        """Whether cables can cross: near enough, and with no corner."""
        return self.gap_mm <= REACH_MM + EPS and self.turn_deg <= MAX_TURN_DEG + EPS


def _station(line: Sequence[Point], p: Point) -> tuple[float, float]:
    """How far along ``line`` its nearest point to ``p`` is, and how far off it ``p`` is."""
    best, walked = (math.inf, 0.0), 0.0
    for (ax, ay), (bx, by) in pairwise(line):
        n = math.dist((ax, ay), (bx, by))
        if n <= EPS:
            continue
        ux, uy = (bx - ax) / n, (by - ay) / n
        t = min(max((p[0] - ax) * ux + (p[1] - ay) * uy, 0.0), n)
        off = math.dist(p, (ax + t * ux, ay + t * uy))
        if off < best[0] - EPS:
            best = off, walked + t
        walked += n
    return best[1], best[0]


def _unit(a: Point, b: Point) -> Point:
    n = math.dist(a, b)
    return (b[0] - a[0]) / n, (b[1] - a[1]) / n


def _ends(line: GuideLine, way: Pathway) -> tuple[_End, _End]:
    """A pathway's two ends, the one nearer the start of the line first."""
    pts = [way.points[0], *(b for a, b in pairwise(way.points) if math.dist(a, b) > EPS)]
    if len(pts) < 2:
        raise GuideLineError(f"{way.name} has no length, so {line.name} can't run through it.")
    ends = [_End(way, p, _unit(q, p), _station(line.points, p)[0])
            for p, q in ((pts[0], pts[1]), (pts[-1], pts[-2]))]  # fmt: skip
    first, last = sorted(ends, key=lambda e: e.station_mm)
    return first, last


def _handoff(a: _End, b: _End) -> Handoff:
    """From the far end of one pathway to the near end of another."""
    dx, dy = b.at[0] - a.at[0], b.at[1] - a.at[1]
    along = abs(dx * a.out[0] + dy * a.out[1])
    aside = abs(dx * a.out[1] - dy * a.out[0])
    (wa, ha), (wb, hb) = a.size_mm, b.size_mm
    za, zb = a.way.elevation_mm, b.way.elevation_mm
    beside = max(aside - (wa + wb) / 2, 0.0)
    above = max(zb - (za + ha), za - (zb + hb), 0.0)
    on = (-b.out[0], -b.out[1])
    dot = a.out[0] * on[0] + a.out[1] * on[1]
    return Handoff(a.way.name, b.way.name, a.at, b.at, math.hypot(along, beside, above),
                   math.degrees(math.acos(max(-1.0, min(1.0, dot)))), a.out, on)  # fmt: skip


def _touch(a: _End, b: _End) -> bool:
    """Whether two ends meet, so that a connector or a change of level joins them."""
    return math.dist(a.at, b.at) <= SNAP_MM


def _named(layout: Layout, line: GuideLine) -> dict[str, Pathway]:
    ways = {w.name: w for w in reversed(layout.pathways)}
    return {n: ways[n] for n in line.pathways if n in ways}


def _pairs(layout: Layout, line: GuideLine) -> list[tuple[_End, _End]]:
    """Each end that looks along the line at the pathways that begin next: those that start
    within reach of where the nearest of them does."""
    ends = [_ends(line, w) for w in _named(layout, line).values()]
    out: list[tuple[_End, _End]] = []

    def pair(a: _End, b: _End) -> None:
        if (a, b) not in out:
            out.append((a, b))

    for _, far in ends:
        from_mm = far.station_mm - REACH_MM
        ahead = [e for e, _ in ends if e.way is not far.way and e.station_mm >= from_mm]
        if ahead:
            first = min(e.station_mm for e in ahead)
            for e in ahead:
                if e.station_mm <= first + REACH_MM:
                    pair(far, e)
    for near, _ in ends:  # and looking back, so that every beginning has what comes before it
        to_mm = near.station_mm + REACH_MM
        behind = [e for _, e in ends if e.way is not near.way and e.station_mm <= to_mm]
        if behind:
            last = max(e.station_mm for e in behind)
            for e in behind:
                if e.station_mm >= last - REACH_MM:
                    pair(e, near)
    return sorted(out, key=lambda p: (p[0].station_mm, p[0].way.name, p[1].station_mm,
                                      p[1].way.name))  # fmt: skip


def handoffs(layout: Layout, line: GuideLine) -> list[Handoff]:
    """Where cables pass from one pathway on a guide line to the next with no fitting.

    Parameters
    ----------
    layout
        The floor layout.
    line
        The guide line.

    Returns
    -------
    list[Handoff]
        The handoffs cables can cross, in order along the line. Pathways that meet are joined
        by their fittings already, and are left out.
    """
    found = [_handoff(a, b) for a, b in _pairs(layout, line) if not _touch(a, b)]
    return [h for h in found if h.passes]


def draw(layout: Layout, name: str, points: Sequence[Point], *,
         pathways: Sequence[str] | None = None,
         within_mm: float = WITHIN_MM) -> GuideLine:  # fmt: skip
    """Draw a guide line on a layout.

    Parameters
    ----------
    layout
        The floor layout; the line is added to its ``guide_lines``.
    name
        What to call it.
    points
        The line in plan.
    pathways
        The names of the pathways on it, in any order. None takes every telecom pathway that
        runs along it, no more than ``within_mm`` off it anywhere.
    within_mm
        How far off the line a pathway's middle may run.

    Returns
    -------
    GuideLine
        The line, with its pathways in order along it.

    Raises
    ------
    GuideLineError
        If the name is taken, the line has no length, or a pathway isn't there.
    """
    pts = tuple((float(x), float(y)) for x, y in points)
    if any(g.name == name for g in layout.guide_lines):
        raise GuideLineError(f"There is a guide line named {name} already.")
    if sum(math.dist(a, b) for a, b in pairwise(pts)) <= EPS:
        raise GuideLineError(f"{name} needs two points or more that are apart.")
    ways = {w.name: w for w in reversed(layout.pathways)}
    if pathways is None:
        names = [n for n, w in ways.items() if w.service != "power"
                 and all(_station(pts, p)[1] <= within_mm + EPS for p in w.points)]  # fmt: skip
    else:
        names = list(dict.fromkeys(pathways))
        if missing := [n for n in names if n not in ways]:
            raise GuideLineError(f"The layout has no pathway named {', '.join(missing)}.")
    if not names:
        raise GuideLineError(f"No pathway runs along {name}, within "
                             f"{fmt(within_mm, 'mm', places=0)} of it.")  # fmt: skip
    order = {w.name: k for k, w in enumerate(layout.pathways)}
    line = GuideLine(name, pts, tuple(names), within_mm)
    names.sort(key=lambda n: (_ends(line, ways[n])[0].station_mm, order[n]))
    line = GuideLine(name, pts, tuple(names), within_mm)
    layout.guide_lines.append(line)
    return line


def check(layout: Layout) -> list[Problem]:
    """Where a guide line's route doesn't hold together.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Problem]
        ``guide-missing`` (a pathway on the line is no longer in the layout), ``guide-stray``
        (one has left the line), ``guide-break`` (an end too far from the next pathway for
        cables to cross) and ``guide-corner`` (a turn between two pathways, where nothing holds
        the cables to a bend radius).
    """
    out = []
    for line in layout.guide_lines:
        ways = _named(layout, line)
        for n in line.pathways:
            if n not in ways:
                out.append(Problem("guide-missing", f"{line.name} runs through {n}, which is no "
                                   "longer in the layout.", (line.name, n)))  # fmt: skip
        for n, w in ways.items():
            off = max(_station(line.points, p)[1] for p in w.points)
            if off > line.within_mm + EPS:
                out.append(Problem("guide-stray", f"{n} runs {fmt(off, 'mm', places=0)} off "
                                   f"{line.name}, more than {fmt(line.within_mm, 'mm', places=0)}: "
                                   "move one of them.", (line.name, n)))  # fmt: skip
        out += _breaks(layout, line)
    return out


def _breaks(layout: Layout, line: GuideLine) -> list[Problem]:
    """One problem for each end that finds no pathway to hand its cables to, about the nearest."""
    pairs = [(a, b, _touch(a, b), _handoff(a, b)) for a, b in _pairs(layout, line)]
    told: dict[tuple[str, str], Problem] = {}
    for side in (0, 1):
        for end in dict.fromkeys(p[side] for p in pairs):
            mine = [p for p in pairs if p[side] == end]
            if any(touch or h.passes for _, _, touch, h in mine):
                continue
            h = min((h for _, _, _, h in mine), key=lambda h: h.gap_mm)
            if h.gap_mm > REACH_MM + EPS:
                kind, why = (
                    "guide-break",
                    (
                        f"{line.name} breaks between {h.a} and {h.b}: they are "
                        f"{fmt(h.gap_mm, 'mm', places=0)} apart, and cables can cross "
                        f"{fmt(REACH_MM, 'mm', places=0)} at most."
                    ),
                )
            else:
                kind, why = (
                    "guide-corner",
                    (
                        f"{line.name} turns {fmt(h.turn_deg, 'deg', places=0)} between {h.a} "
                        f"and {h.b}, where nothing holds the cables to a bend: turn in one of them."
                    ),
                )
            told.setdefault((h.a, h.b), Problem(kind, why, (line.name, h.a, h.b)))
    return list(told.values())
