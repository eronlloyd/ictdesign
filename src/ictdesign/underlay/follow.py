"""Lay out a duct bank that follows a civil line: behind a curb at a set offset, from one
point to another, with a structure at each turn and none farther apart than a set spacing.

The line comes from a civil sheet read onto the site grid (``underlay.features.read_civil``):
the curb by default, or any kind of feature. The pieces of that kind that meet end to end are
joined first, so a curb and its curb return are one line. The route keeps to the side away
from the roadway, and the layout is checked: each run and structure must stay inside the
right-of-way and out of the roadway, and clear of the existing utilities
(``pathways.locates.check``).

>>> from ictdesign.underlay import calibrate, linework, synth
>>> from ictdesign.underlay.features import read_civil
>>> from ictdesign.underlay.follow import follow
>>> s = synth(5)
>>> mh1 = s.structures[0]
>>> cal = calibrate.from_scale(calibrate.read_scale(linework.read_words(s.pdf)),
...                            s.to_page(mh1.point), mh1.point)
>>> civil = read_civil(s.pdf, cal)
>>> f = follow(civil, (20_000, 106_000), (194_000, 160_000), prefix="MH-S", name="S")
>>> f.side, f.turns
('right', [(170.884, 90.0)])
>>> [(x.tag, x.point) for x in f.site.structures]  # doctest: +NORMALIZE_WHITESPACE
[('MH-S-1', (20000.0, 107500.0)), ('MH-S-2', (105442.0, 107500.0)),
 ('MH-S-3', (190301.1, 109699.0)), ('MH-S-4', (192500.0, 160000.0))]
>>> [(p.kind, p.severity) for p in f.problems]
[('separation', 'warning')]
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..geometry.plan import line_length, line_substring, offset_curve, point_along
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .ductbank import TRADE_MM, _least_sweep_mm
from .features import Civil

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.site import Site


__all__ = ["FollowError", "Followed", "Problem", "follow", "inside_row"]

Point = tuple[float, float]

JOIN_MM = 500.0  # how near two pieces' ends must be to join into one line
REACH_MM = 5000.0  # how far a start or end point may lie from the line it follows
_SWEEP_GAP_MM = 3000.0  # bends closer than this along the line are one turn
SAMPLE_MM = 2000.0  # how often a run is sampled for the right-of-way and roadway checks


class FollowError(ICTDesignError):
    """A line to follow that isn't on the sheet, or ends that aren't near it."""


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a followed layout: its ``kind`` (``right-of-way``, ``roadway``,
    or a kind of ``pathways.locates.check``), a ``message`` and the names it concerns. A
    crossing checked at a depth the rules assume, not one surveyed, is a warning."""


@dataclass
class Followed:
    """A layout that follows a civil line: the ``site`` it was laid on (the structures and
    runs added), the ``line`` followed and the ``path`` the ducts take (site mm), which
    ``side`` of the line it keeps to (``"left"`` or ``"right"`` of the line's direction), the
    ``turns`` (each a station m along the path and its angle), the ``structures`` and
    ``runs`` it added, by name, and the ``problems`` its checks found."""

    site: object
    line: tuple[Point, ...]
    path: tuple[Point, ...]
    side: str
    turns: list[tuple[float, float]] = field(default_factory=list)
    structures: list[str] = field(default_factory=list)
    runs: list[str] = field(default_factory=list)
    problems: list = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def length_m(self) -> float:
        """The path's length, m."""
        return line_length(self.path) / 1000


def _chains(lines: list[tuple[Point, ...]]) -> list[tuple[Point, ...]]:
    """The lines joined end to end where their ends meet (within ``JOIN_MM``)."""
    chains = [list(x) for x in lines if len(x) >= 2]
    joined = True
    while joined:
        joined = False
        for i, j in itertools.permutations(range(len(chains)), 2):
            a, b = chains[i], chains[j]
            for ra, rb in ((False, False), (True, False), (False, True), (True, True)):
                p = a[::-1] if ra else a
                q = b[::-1] if rb else b
                if math.dist(p[-1], q[0]) <= JOIN_MM:
                    chains[i] = p + q[1:]
                    del chains[j]
                    joined = True
                    break
            if joined:
                break
    return [tuple(c) for c in chains]


def _station(points: tuple[Point, ...], p: Point) -> tuple[float, float]:
    """The distance along a line to the point on it nearest ``p``, and how far ``p`` is
    from it."""
    best, best_d, run = 0.0, math.inf, 0.0
    for a, b in itertools.pairwise(points):
        dx, dy = b[0] - a[0], b[1] - a[1]
        k = dx * dx + dy * dy
        t = 0.0 if k == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / k))
        d = math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
        if d < best_d:
            best, best_d = run + t * math.sqrt(k), d
        run += math.sqrt(k)
    return best, best_d


def _heading(a: Point, b: Point) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def _turns(path: tuple[Point, ...], least_deg: float) -> list[tuple[float, float]]:
    """Each turn of a path: bends near one another (a flattened arc) taken together, kept
    when they add up to ``least_deg`` or more, as (station m at the turn's middle, angle)."""
    groups: list[list[tuple[float, float]]] = []  # (station mm, signed bend deg)
    run = 0.0
    for a, b, c in zip(path, path[1:], path[2:], strict=False):
        run += math.dist(a, b)
        bend = (_heading(b, c) - _heading(a, b) + 180) % 360 - 180
        if abs(bend) < EPS:
            continue
        if groups and run - groups[-1][-1][0] <= _SWEEP_GAP_MM:
            groups[-1].append((run, bend))
        else:
            groups.append([(run, bend)])
    out = []
    for g in groups:
        total = sum(x for _, x in g)
        if abs(total) >= least_deg - EPS:
            out.append((round((g[0][0] + g[-1][0]) / 2000, 3), round(abs(total), 1)))
    return out


def _crosses(p: Point, q: Point, r: Point, s: Point) -> bool:
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    d1, d2 = side(r, s, p), side(r, s, q)
    d3, d4 = side(p, q, r), side(p, q, s)
    return d1 * d2 < 0 and d3 * d4 < 0


def _nearest_on(polys, p: Point) -> Point | None:
    best, best_d = None, math.inf
    for poly in polys:
        for a, b in itertools.pairwise((*poly, poly[0])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            k = dx * dx + dy * dy or 1.0
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / k))
            q = (a[0] + t * dx, a[1] + t * dy)
            if math.dist(p, q) < best_d:
                best, best_d = q, math.dist(p, q)
    return best


def inside_row(civil: Civil, point: Point) -> bool | None:
    """Whether a site point is inside the right-of-way: no right-of-way line lies between it
    and the nearest edge of the roadway. None when the sheet shows no roadway or no
    right-of-way.

    Parameters
    ----------
    civil
        The civil sheet, read onto the site grid.
    point
        The point, site mm.

    Returns
    -------
    bool or None
        Whether it is inside.
    """
    rows = [f.points for f in civil.of("right-of-way")]
    road = _nearest_on(civil.pavement(), point)
    if not rows or road is None:
        return None
    if civil.in_roadway(point):
        return True
    return not any(
        _crosses(point, road, a, b) for line in rows for a, b in itertools.pairwise(line)
    )


def _samples(points: tuple[Point, ...]) -> list[Point]:
    total = line_length(points)
    n = max(1, math.ceil(total / SAMPLE_MM))
    return [point_along(points, total * i / n)[0] for i in range(n + 1)]


def follow(civil: Civil, start: Point, end: Point, *, kind: str = "curb",
           offset_mm: float = 1500.0, side: str | None = None, spacing_m: float = 150.0,
           turn_deg: float = 30.0, structure: str = "mh-4x6x7-h20", prefix: str = "MH",
           name: str = "D", ducts: int = 4, size_in: int = 4, formation: str = "duct-bank",
           cover_mm: float = 914.4, placement: str = "behind-curb", a: str = "", b: str = "",
           site: Site | None = None) -> Followed:  # fmt: skip
    """A duct bank laid along a civil line, ``offset_mm`` from it, from the point on the line
    nearest ``start`` to the one nearest ``end``.

    A structure stands at each end (unless ``a`` or ``b`` names what the end meets, such as a
    building or a structure already on the site), at the middle of each turn of ``turn_deg``
    or more (the bends of a flattened curb return count as one turn), and part way along any
    stretch longer than ``spacing_m``, evenly. Each run between structures is a
    ``pathways.underground.DuctRoute``, its sweeps at the least radius TIA-758 allows.

    Parameters
    ----------
    civil
        The civil sheet, read onto the site grid.
    start, end
        Points near the line, site mm.
    kind
        The kind of feature to follow (``underlay.features``): ``curb``, ``right-of-way``,
        ``sidewalk``, ``property`` ...
    offset_mm
        How far from the line the ducts run.
    side
        ``"behind"`` (the side away from the roadway, the default when None) or ``"road"``
        (into the roadway, for a duct bank under the street), or ``"left"`` or ``"right"`` of
        the line's direction from ``start`` to ``end`` (x east, y south).
    spacing_m
        The longest run between structures.
    turn_deg
        The least turn that takes a structure.
    structure
        The structure type (``data/osp_structures.toml``).
    prefix
        The structures' tag prefix; numbers carry on from those already on the site.
    name
        The runs' name prefix (``D-1``, ``D-2`` ...); numbers carry on likewise.
    ducts, size_in, formation, cover_mm
        Each run's ducts, their trade size (in), their formation and the cover over them.
    placement
        Where the owner lets structures stand (``underlay.placement``): ``behind-curb``,
        ``vaults-in-roadway`` (maintenance holes may stand in the roadway with a
        traffic-rated cover) or ``rated-in-roadway``. A structure laid in the roadway is
        given a rated type the placement allows when ``structure`` isn't one; one that still
        may not stand there is a problem.
    a, b
        What the start and the end meet, when not a new structure.
    site
        The ``spaces.site.Site`` to lay it on; a new one when None. Its utilities are the
        sheet's (``Civil.utilities``) when it has none.

    Returns
    -------
    Followed
        The layout and what its checks found.

    Raises
    ------
    FollowError
        When the sheet has no line of that kind, ``start`` and ``end`` aren't near one line,
        or no side is given and the sheet shows no roadway to keep away from.
    """
    from ..pathways import locates
    from ..pathways.structures import Structure
    from ..pathways.underground import DuctRoute
    from ..spaces.site import Site
    from .placement import PlacementError, rated_type
    from .placement import placement as placement_of

    if side not in (None, "behind", "road", "left", "right"):
        raise FollowError(f"side is 'behind', 'road', 'left', 'right' or None, not {side!r}.")
    try:
        rule = placement_of(placement)
    except PlacementError as e:
        raise FollowError(str(e)) from None
    if str(size_in) not in TRADE_MM:
        raise FollowError(f"{size_in} in is not a duct trade size; one of {', '.join(TRADE_MM)}.")
    chains = _chains([f.points for f in civil.of(kind)])
    if not chains:
        raise FollowError(f"The sheet has no {kind} line to follow.")
    fits = []
    for c in chains:
        (s0, d0), (s1, d1) = _station(c, start), _station(c, end)
        if d0 <= REACH_MM and d1 <= REACH_MM:
            fits.append((d0 + d1, c, s0, s1))
    if not fits:
        raise FollowError(f"No one {kind} line passes within {REACH_MM / 1000:g} m of both the "
                          "start and the end.")  # fmt: skip
    _, chain, s0, s1 = min(fits, key=lambda x: x[0])
    line = tuple(line_substring(chain, min(s0, s1), max(s0, s1)))
    if s1 < s0:
        line = line[::-1]
    if line_length(line) < EPS:
        raise FollowError("The start and the end meet the line at the same place.")

    notes: list[str] = []
    left = tuple(offset_curve(line, offset_mm))
    right = tuple(offset_curve(line, -offset_mm))
    if side in (None, "behind", "road"):
        if not civil.pavement():
            raise FollowError("The sheet shows no roadway: give the side as left or right.")

        def in_road(p):
            return sum(civil.in_roadway(q) for q in _samples(p))

        behind = "left" if in_road(left) <= in_road(right) else "right"
        side = behind if side != "road" else ("right" if behind == "left" else "left")
    path = left if side == "left" else right

    if site is None:
        site = Site("Followed")
    if not site.utilities:
        site.utilities = civil.utilities()

    turns = _turns(path, turn_deg)
    total_m = line_length(path) / 1000
    stops = [0.0, *[t for t, _ in turns], total_m]
    stations = [0.0]
    for x, y in itertools.pairwise(stops):
        parts = max(1, math.ceil((y - x) / spacing_m - EPS))
        stations += [x + (y - x) * k / parts for k in range(1, parts + 1)]

    def next_number(names, pre):
        nums = [int(n.split("-")[-1]) for n in names
                if n.startswith(f"{pre}-") and n.split("-")[-1].isdigit()]  # fmt: skip
        return itertools.count(max(nums, default=0) + 1)

    tags = next_number([s.tag for s in site.structures], prefix)
    run_n = next_number([w.name for w in site.pathways], name)
    sweep = _least_sweep_mm(TRADE_MM[str(size_in)])
    rows = 2 if ducts >= 4 and ducts % 2 == 0 else 1
    ends: list[str] = []
    added: list[str] = []
    swapped: list[str] = []
    for i, st in enumerate(stations):
        given = a if i == 0 else b if i == len(stations) - 1 else ""
        if given:
            ends.append(given)
            continue
        p, _ = point_along(path, st * 1000)
        tag = f"{prefix}-{next(tags)}"
        on_road = civil.in_roadway(p)
        s = Structure(tag, round(p[0], 1), round(p[1], 1), structure)
        if on_road:
            s = replace(s, setting="roadway")
        if on_road and not rule.allows(s, in_roadway=True)[0]:
            better = rated_type(s, rule)
            if better is not None:
                s = replace(s, type=better.slug)
                swapped.append(tag)
        site.structures.append(s)
        ends.append(tag)
        added.append(tag)
    runs = []
    for k in range(len(stations) - 1):
        pts = tuple((round(x, 1), round(y, 1)) for x, y in
                    line_substring(path, stations[k] * 1000, stations[k + 1] * 1000))  # fmt: skip
        run = DuctRoute(f"{name}-{next(run_n)}", pts, ends[k], ends[k + 1], formation=formation,
                        ducts=ducts, rows=rows, size=TRADE_MM[str(size_in)],
                        sweep_radius_mm=sweep, elevation_mm=-cover_mm,
                        source_id=f"follow:{kind}")  # fmt: skip
        site.pathways.append(run)
        runs.append(run)
    notes.append(f"Sweeps at {sweep:.0f} mm, the least TIA-758 allows for {size_in} in duct.")

    problems: list = []
    if inside_row(civil, path[0]) is None:
        notes.append("The sheet shows no right-of-way or no roadway: the layout isn't checked "
                     "against them.")  # fmt: skip
    else:
        for r in runs:
            outside = [p for p in _samples(r.points) if not inside_row(civil, p)]
            if outside:
                problems.append(Problem("right-of-way", f"{r.name} leaves the right-of-way "
                                        f"({len(outside)} of its sampled points lie outside).",
                                        (r.name,)))  # fmt: skip
    if swapped:
        from ..pathways.structures import rating

        notes.append(f"{', '.join(swapped)} in the roadway: made types rated "
                     f"{rating(rule.roadway_rating).label}, as placement {rule.slug} "
                     "allows.")  # fmt: skip
    for tag in added:
        s = next(x for x in site.structures if x.tag == tag)
        ok, msg = rule.allows(s, in_roadway=civil.in_roadway(s.point))
        if not ok:
            problems.append(Problem("roadway", msg, (tag,)))
    names = {r.name for r in runs}
    for lp in locates.check(site):
        refs = tuple(map(str, lp.refs))
        if not names & set(refs):
            continue
        if lp.kind == "separation" and " crosses " in lp.message:  # depth assumed, not surveyed
            problems.append(Problem(lp.kind, lp.message[:-1] + ", at the depth the sheet's "
                                    "rules assume: pothole to verify.", refs, "warning",
                                    lp.source))  # fmt: skip
        else:
            problems.append(lp)
    return Followed(site, line, path, side, turns, added, [r.name for r in runs], problems,
                    notes)  # fmt: skip
