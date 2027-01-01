"""Underground outside plant duct routes (#670, phase 1): the ducts between hand holes,
maintenance holes and buildings, along the plan and down a profile.

A ``DuctRoute`` is a run of ducts from structure ``a`` to structure ``b`` (``pathways.structures``,
or a building or site space of ``spaces.site``), kept in ``Site.pathways``. Its ``points`` trace
the trench, bore or envelope on the site grid, and its ``formation`` says how the ducts are laid
(``direct-buried``, ``duct-bank``, ``bore`` or ``microtrench``, ``data/underground.toml``):
``ducts`` of trade ``size`` (metric designator) and ``conduit`` type (a ``pathways.ductbank``
duct type) in ``rows``. Its ``width_mm`` and ``depth_mm`` follow from them unless given, and a
duct bank's take the envelope's cover.

**Profile.** ``elevation_mm`` is the top of the formation (the envelope's top, or the highest
duct's) above the site datum, and ``profile`` dips it along the route: ``(station_m, dz_mm)``
offsets from it, zero at both ends unless given. Grade runs straight from the ``grade_mm`` at
``a`` to the one at ``b``, through any surveyed ``grades`` (``(station_m, grade_mm)``).
``profile_points`` gives the grade, the top of the formation and the depth of cover at every
station where one of them changes, and ``check`` holds the least cover to a burial depth row of
``data/depth.toml`` (measured to the top of the formation, as ``pathways.ductbank`` measures it).

**Bends.** The ducts bend where the route turns in plan and where its profile changes slope,
and ``check`` holds a route's total bending between its two structures, and its sweeps' radius,
to the rule of ``data/underground.toml`` (ANSI/TIA-758 as specifications reproduce it; needs
validation). A route that bends more needs a structure part way.

**Pulls.** A route is one pull section, structure to structure: ``pull_run`` turns it into a
``pathways.pull.Run`` (straights along the plan, an up or down for each change of level along
the profile, and a bend at the sweep radius for each bend), and ``pull_cables`` pulls cables
through one of its ducts both ways, with the tension, sidewall pressure and bend radius limits
``pathways.pull`` checks.

**Entries.** Where a route meets a hand hole, maintenance hole or pull box, its ducts enter
through a wall: an end wall (across the structure's length) or a side wall, by the way it comes
in (``entries``). ``check`` finds a formation wider than the wall it enters, walls whose
entering formations add up to more than the wall, and ducts that enter above the structure's
cover or below its floor.

Routes are pathways, so ``pathways.systems`` groups them into named duct systems on the site,
as it groups tray on a floor; routes that end at the same structure are joined.

>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus")
>>> site.structures += [Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway", grade_mm=1000),
...                     Structure("MH-2", 80000, 0, "mh-4x6x7-h20", setting="roadway"),
...                     Structure("HH-3", 80000, 50000, "handhole-30x48x36-t22")]
>>> site.pathways += [
...     DuctRoute("DB-1", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", formation="duct-bank",
...               ducts=4, rows=2, elevation_mm=-650),
...     DuctRoute("DR-2", ((80000, 0), (80000, 50000)), a="MH-2", b="HH-3", ducts=2,
...               elevation_mm=-600, profile=((20, -900), (30, -900)))]
>>> db = site.pathways[0]
>>> round(db.width_mm), round(db.depth_mm), db.length_m
(457, 457, 80.0)
>>> [(p.station_m, p.cover_mm) for p in profile_points(site, db)]
[(0.0, 1650.0), (80.0, 650.0)]
>>> [(p.kind, p.refs) for p in check(site)]
[('cover', ('DR-2',)), ('sweep', ('DR-2',))]
>>> t = systems.create(site, "Campus ducts", connected_to="DB-1")
>>> t.pathway_names
('DB-1', 'DR-2')
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..schedules import csv_text
from . import ductbank
from . import pull as pulling

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..spaces.site import Site

__all__ = ["UndergroundError", "Formation", "formations", "formation", "Rule", "rule",
           "DuctRoute", "ProfilePoint", "profile_points", "bends", "end_grade_mm",
           "pull_run", "pull_cables", "Entry", "entries",
           "Problem", "check", "SCHEDULE_HEADER", "schedule", "schedule_csv"]  # fmt: skip

Point = tuple[float, float]

END_TOLERANCE_MM = 1000.0  # how far a route's end may stop from a building or space it names


class UndergroundError(ICTDesignError):
    """A duct route the library can't take."""


@dataclass(frozen=True, slots=True)
class Formation:
    """How a route's ducts are laid (``data/underground.toml``); ``encased`` in concrete."""

    slug: str
    label: str
    encased: bool
    source: str


@cache
def _formations() -> dict[str, Formation]:
    return {r["slug"]: Formation(r["slug"], r["label"], r["encased"], r["source"])
            for r in data.rows("underground", "formation")}  # fmt: skip


def formations() -> tuple[Formation, ...]:
    """The formations, in file order.

    Returns
    -------
    tuple[Formation, ...]
        The formations.
    """
    return tuple(_formations().values())


def formation(slug: str) -> Formation:
    """The formation of a slug.

    Parameters
    ----------
    slug
        ``direct-buried``, ``duct-bank``, ``bore`` or ``microtrench``.

    Returns
    -------
    Formation
        The formation.

    Raises
    ------
    UndergroundError
        There is no such formation.
    """
    try:
        return _formations()[slug]
    except KeyError:
        known = ", ".join(_formations())
        raise UndergroundError(f"Unknown formation {slug!r}; one of {known}.") from None


@dataclass(frozen=True, slots=True)
class Rule:
    """The limits on a duct route between two structures: the most bending (``max_bends_deg``,
    plan and profile together) and the least sweep radius as a multiple of the duct's inside
    diameter (``sweep_factor``)."""

    slug: str
    label: str
    max_bends_deg: float
    sweep_factor: float
    source: str


@cache
def rule(slug: str = "tia-758") -> Rule:
    """A rule of ``data/underground.toml``.

    Parameters
    ----------
    slug
        The rule's slug.

    Returns
    -------
    Rule
        The rule.

    Raises
    ------
    UndergroundError
        There is no such rule.
    """
    for r in data.rows("underground", "rule"):
        if r["slug"] == slug:
            return Rule(r["slug"], r["label"], r["max_bends_deg"], r["sweep_factor"],
                        r["source"])  # fmt: skip
    raise UndergroundError(f"Unknown underground rule {slug!r}.")


@dataclass(frozen=True, slots=True)
class DuctRoute:
    """A run of ducts between two structures on the site grid: its ``name`` and ``points``
    (from ``a`` to ``b``, each a structure tag or a building or site space name), how its
    ``ducts`` are laid (``formation``, in ``rows``), their trade ``size`` and ``conduit``
    type (a ``pathways.ductbank`` duct type), the top of the formation above the site datum
    (``elevation_mm``) with its ``profile`` dips and surveyed ``grades``, the sweeps'
    ``sweep_radius_mm``, the ``depth_rule`` of ``data/depth.toml`` its cover is held to, and
    the ``innerducts`` in each duct with their inside diameter (``innerduct_mm``), and whether
    it leaves out the tracer wire or warning tape ``pathways.locates`` would give it
    (``tracer=False``, ``tape=False``). ``width_mm`` and ``depth_mm`` (the formation's size)
    follow from the ducts when 0. The other fields are those every pathway has, so
    ``pathways.systems`` takes a route as it takes a tray."""

    name: str
    points: tuple[Point, ...]
    a: str = ""
    b: str = ""
    formation: str = "direct-buried"
    ducts: int = 1
    rows: int = 1
    size: int = 103
    conduit: str = "pvc40"
    elevation_mm: float = -900.0
    profile: tuple[tuple[float, float], ...] = ()  # (station m, dz mm) off elevation_mm
    grades: tuple[tuple[float, float], ...] = ()  # (station m, grade mm) between the ends
    sweep_radius_mm: float = 914.4  # 36 in
    depth_rule: str = "owner"
    innerducts: int = 0  # in each duct; 0 for none
    innerduct_mm: float = 0.0  # each innerduct's inside diameter
    tracer: bool | None = None  # False: no tracer wire, even where pathways.locates needs one
    tape: bool | None = None  # False: no warning tape, even where pathways.locates needs it
    width_mm: float = 0.0
    depth_mm: float = 0.0
    service: str = "telecom"
    kind: str = "underground"
    carrier: str = "conduit"
    product: str = ""
    source_id: str = ""

    def __post_init__(self):
        f = formation(self.formation)
        if len(self.points) < 2:
            raise UndergroundError(f"{self.name}: a duct route runs between two points or more.")
        if self.conduit not in ductbank.DUCT_TYPES:
            raise UndergroundError(f"{self.name}: {self.conduit!r} is not a duct type; one of "
                                   f"{', '.join(ductbank.DUCT_TYPES)}.")  # fmt: skip
        if self.size not in ductbank.OUTSIDE_DIAMETERS_MM:
            raise UndergroundError(f"{self.name}: {self.size} is not a duct size; one of "
                                   f"{', '.join(map(str, ductbank.SIZES))}.")  # fmt: skip
        inner = self.innerduct_mm
        if self.innerducts < 0 or (self.innerducts and not 0 < inner < self.inside_mm):
            raise UndergroundError(
                f"{self.name}: innerducts need an inside diameter more than 0 and less than the "
                f"duct's {self.inside_mm:.0f} mm.")  # fmt: skip
        if self.ducts < 1 or not 1 <= self.rows <= self.ducts:
            raise UndergroundError(f"{self.name}: give one duct or more, in 1 to {self.ducts} "
                                   "rows.")  # fmt: skip
        if self.depth_rule not in ductbank.DEPTH_REQUIREMENTS:
            raise UndergroundError(f"{self.name}: {self.depth_rule!r} is not a depth rule; one "
                                   f"of {', '.join(ductbank.DEPTH_REQUIREMENTS)}.")  # fmt: skip
        for s, _ in self.profile + self.grades:
            if not 0 <= s <= self.length_m + EPS:
                raise UndergroundError(f"{self.name}: station {s:g} m is off the route "
                                       f"(0 to {self.length_m:g} m).")  # fmt: skip
        od, gap = ductbank.OUTSIDE_DIAMETERS_MM[self.size], ductbank.DEFAULT_SPACING_MM
        cols = math.ceil(self.ducts / self.rows)
        cover = 2 * ductbank.DEFAULT_COVER_MM if f.encased else 0.0
        if not self.width_mm:
            object.__setattr__(self, "width_mm", cols * od + (cols - 1) * gap + cover)
        if not self.depth_mm:
            object.__setattr__(self, "depth_mm", self.rows * od + (self.rows - 1) * gap + cover)

    @property
    def length_m(self) -> float:
        """Its length along the plan, in m."""
        return round(sum(math.dist(p, q) for p, q in zip(self.points, self.points[1:],
                                                          strict=False)) / 1000, 3)  # fmt: skip

    @property
    def stations_m(self) -> tuple[float, ...]:
        """The station of each of its points, in m from ``a``."""
        out, run = [0.0], 0.0
        for p, q in zip(self.points, self.points[1:], strict=False):
            run += math.dist(p, q)
            out.append(round(run / 1000, 3))
        return tuple(out)

    @property
    def inside_mm(self) -> float:
        """A duct's inside diameter, in mm."""
        od = ductbank.OUTSIDE_DIAMETERS_MM[self.size]
        return od - 2 * ductbank._wall(ductbank.DUCT_TYPES[self.conduit], self.size, od)

    def top_mm(self, station_m: float) -> float:
        """The top of the formation at ``station_m``, above the site datum.

        Parameters
        ----------
        station_m
            The station, m from ``a``.

        Returns
        -------
        float
            The elevation, mm.
        """
        pts = dict(self.profile)
        pts.setdefault(0.0, 0.0)
        pts.setdefault(self.length_m, 0.0)
        return self.elevation_mm + _interpolate(sorted(pts.items()), station_m)


@dataclass(frozen=True, slots=True)
class ProfilePoint:
    """A station of a route's profile: the finished grade there and the top of the formation,
    both above the site datum, and the depth of cover between them, in mm."""

    station_m: float
    grade_mm: float
    top_mm: float
    cover_mm: float


def _interpolate(pts: list[tuple[float, float]], s: float) -> float:
    if s <= pts[0][0]:
        return pts[0][1]
    for (s0, v0), (s1, v1) in itertools.pairwise(pts):
        if s <= s1:
            return v0 if s1 == s0 else v0 + (v1 - v0) * (s - s0) / (s1 - s0)
    return pts[-1][1]


def _end(site: Site, name: str):
    """The structure, pole, building or site space ``name`` names on the site, or None."""
    for x in site.structures:
        if x.tag == name:
            return x
    for x in site.poles:
        if x.tag == name:
            return x
    for x in site.buildings:
        if x.name == name:
            return x
    for x in site.spaces:
        if x.name == name:
            return x
    return None


def end_grade_mm(site: Site, name: str) -> float:
    """The finished grade at an end of a route: its structure's, pole's, building's or site
    space's ``grade_mm``, 0 for none.

    Parameters
    ----------
    site
        The site.
    name
        A structure tag, or a building or site space name.

    Returns
    -------
    float
        The grade above the site datum, mm.
    """
    x = _end(site, name)
    return getattr(x, "grade_mm", 0.0) if x is not None else 0.0


def profile_points(site: Site, route: DuctRoute) -> tuple[ProfilePoint, ...]:
    """The route's profile: grade, top of the formation and cover at its ends, its points,
    its profile's and its surveyed grades' stations, in station order.

    Parameters
    ----------
    site
        The site it is on (for the grades at its ends).
    route
        The route.

    Returns
    -------
    tuple[ProfilePoint, ...]
        The stations.
    """
    length = route.length_m
    grades = dict(route.grades)
    grades.setdefault(0.0, end_grade_mm(site, route.a))
    grades.setdefault(length, end_grade_mm(site, route.b))
    gpts = sorted(grades.items())
    stations = sorted({round(s, 3) for s in (*route.stations_m, *(s for s, _ in route.profile),
                                              *grades)})  # fmt: skip
    out = []
    for s in stations:
        g, t = _interpolate(gpts, s), route.top_mm(s)
        out.append(ProfilePoint(s, round(g, 3), round(t, 3), round(g - t, 3)))
    return tuple(out)


def bends(route: DuctRoute) -> list[tuple[str, float, float]]:
    """Where the route's ducts bend: each turn in plan and each change of slope in its profile,
    as ``(plane, station_m, degrees)``, plan turns first.

    Parameters
    ----------
    route
        The route.

    Returns
    -------
    list[tuple[str, float, float]]
        The bends.

    Examples
    --------
    >>> r = DuctRoute("D", ((0, 0), (10000, 0), (10000, 10000)), elevation_mm=-600,
    ...               profile=((4, -1000), (6, -1000)))
    >>> [(plane, s, round(d, 1)) for plane, s, d in bends(r)]
    [('plan', 10.0, 90.0), ('profile', 4.0, 14.0), ('profile', 6.0, 4.1)]
    """
    out = []
    stations = route.stations_m
    for i in range(1, len(route.points) - 1):
        (x0, y0), (x1, y1), (x2, y2) = route.points[i - 1 : i + 2]
        h0, h1 = math.atan2(y1 - y0, x1 - x0), math.atan2(y2 - y1, x2 - x1)
        turn = abs(math.degrees((h1 - h0 + math.pi) % (2 * math.pi) - math.pi))
        if turn > EPS:
            out.append(("plan", stations[i], turn))
    pts = dict(route.profile)
    pts.setdefault(0.0, 0.0)
    pts.setdefault(route.length_m, 0.0)
    prof = sorted(pts.items())
    slopes = [math.atan2(v1 - v0, (s1 - s0) * 1000)
              for (s0, v0), (s1, v1) in itertools.pairwise(prof)]  # fmt: skip
    for k in range(1, len(slopes)):
        d = abs(math.degrees(slopes[k] - slopes[k - 1]))
        if d > EPS:
            out.append(("profile", float(prof[k][0]), d))
    return out


def pull_run(route: DuctRoute, *, friction: float = pulling.DEFAULT_FRICTION) -> pulling.Run:
    """The route as one pull section from ``a`` to ``b``: a straight for each length between
    bends, an up or down for each change of level along its profile, and a bend round its sweep
    radius at each bend (plan first, then profile, where both fall at one station).

    Parameters
    ----------
    route
        The route.
    friction
        The coefficient of friction, with pulling lubricant by default.

    Returns
    -------
    pathways.pull.Run
        The run.

    Raises
    ------
    UndergroundError
        The route has more sections than ``pathways.pull`` takes: put a structure part way.

    Examples
    --------
    >>> r = DuctRoute("D", ((0, 0), (60000, 0), (60000, 40000)), elevation_mm=-900)
    >>> [(s.kind, round(s.length_m or s.angle_deg, 1)) for s in pull_run(r).sections]
    [('straight', 60.0), ('bend', 90.0), ('straight', 40.0)]
    """
    turns = sorted(bends(route), key=lambda b: (b[1], b[0] != "plan"))
    stops = sorted({0.0, route.length_m, *(b[1] for b in turns)})
    radius_m = route.sweep_radius_mm / 1000
    out: list[pulling.Section] = []
    for s0, s1 in itertools.pairwise(stops):
        run_m = s1 - s0
        while run_m > EPS:
            piece = min(run_m, pulling.MAX_LENGTH_M)
            out.append(pulling.Section.straight(round(piece, 3)))
            run_m -= piece
        dv = (route.top_mm(s1) - route.top_mm(s0)) / 1000
        if abs(dv) >= 0.001:
            out.append(pulling.Section.up(round(dv, 3)) if dv > 0
                       else pulling.Section.down(round(-dv, 3)))  # fmt: skip
        for _plane, at, deg in turns:
            if abs(at - s1) <= EPS and s1 < route.length_m:
                out.append(pulling.Section.bend(round(deg, 3), radius_m))
    if len(out) > pulling.MAX_SECTIONS:
        raise UndergroundError(f"{route.name} makes {len(out)} pull sections; a pull takes "
                               f"{pulling.MAX_SECTIONS}, so put a structure part way.")  # fmt: skip
    return pulling.Run(tuple(out), friction)


def pull_cables(route: DuctRoute, pulls: Iterable[tuple[str, Iterable[CableLine]]], *,
                friction: float = pulling.DEFAULT_FRICTION) -> pulling.PullSummary:  # fmt: skip
    """Pull cables through the route's ducts, from ``a`` to ``b`` and back: one pull for each
    ``(label, cables)`` of ``pulls``, the cables of one pull going through one duct together.

    Parameters
    ----------
    route
        The route.
    pulls
        ``(label, cables)`` pairs, ``cables`` a sequence of ``cabling.cables.CableLine``.
    friction
        The coefficient of friction.

    Returns
    -------
    pathways.pull.PullSummary
        Each pull's tensions both ways, and whether every one is within its limits.

    Examples
    --------
    >>> from ictdesign.cabling.cables import CableLine
    >>> r = DuctRoute("D", ((0, 0), (150000, 0), (150000, 60000)), elevation_mm=-900)
    >>> s = pull_cables(r, [("F-1", [CableLine.of("fiber-osp", 1)])])
    >>> p = s.pulls[0]
    >>> p.direction, round(p.tension_n), s.passes
    ('feed at B, pull out at A', 64, True)
    """
    run = pull_run(route, friction=friction)
    return pulling.PullSummary(run, [pulling.pull(label, list(lines), route.inside_mm, run)
                                     for label, lines in pulls])  # fmt: skip


@dataclass(frozen=True, slots=True)
class Entry:
    """Where a route's ducts come into a below-grade structure: the ``structure``, the
    ``route``, the ``wall`` (``end`` across its length, or ``side``) and how wide that wall is
    inside (``wall_mm``), and the formation's top and bottom there above the site datum
    beside the structure's cover (its grade) and floor."""

    structure: str
    route: str
    wall: str
    wall_mm: float
    width_mm: float
    top_mm: float
    bottom_mm: float
    grade_mm: float
    floor_mm: float


def entries(site: Site) -> list[Entry]:
    """Every place a duct route comes into a hand hole, maintenance hole or pull box, route by
    route, ``a`` end first.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Entry]
        The entries.
    """
    out = []
    for w in site.pathways:
        if not isinstance(w, DuctRoute):
            continue
        for end, (p, q), station in ((w.a, w.points[:2], 0.0),
                                     (w.b, w.points[:-3:-1], w.length_m)):  # fmt: skip
            x = _end(site, end) if end else None
            if x is None or not getattr(x, "below_grade", False):
                continue
            t = x.structure_type
            a = math.radians(x.rotation_deg)
            vx, vy = p[0] - q[0], p[1] - q[1]  # the way the ducts come in
            along = abs(vx * math.cos(a) - vy * math.sin(a))  # along the structure's length
            across = abs(vx * math.sin(a) + vy * math.cos(a))
            wall, span = (("end", t.inside_width_mm) if along >= across
                          else ("side", t.inside_length_mm))  # fmt: skip
            top = w.top_mm(station)
            out.append(Entry(x.tag, w.name, wall, span, w.width_mm, top, top - w.depth_mm,
                             x.grade_mm, x.grade_mm - t.inside_depth_mm))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site's duct routes: its ``kind`` (``end``, ``cover``, ``bends``,
    ``sweep``, ``wall``, ``entry``), a ``message`` and the names it concerns (``refs``)."""


def _gap_to(p: Point, polygon) -> float:
    from ..geometry.plan import inside

    if inside(p, polygon):
        return 0.0
    best = math.inf
    for a, b in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = (
            0.0
            if not dx and not dy
            else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        )
        best = min(best, math.dist(p, (a[0] + t * dx, a[1] + t * dy)))
    return best


def _reach_mm(x) -> float:
    """How far from a structure's or pole's center a route's end may stop."""
    t = getattr(x, "structure_type", None)
    if t is None:
        return END_TOLERANCE_MM
    return math.hypot(t.inside_length_mm, t.inside_width_mm) / 2 + END_TOLERANCE_MM


def check(site: Site, *, rule_slug: str = "tia-758") -> list[Problem]:
    """What is wrong with the site's duct routes: an end that names nothing on the site or
    stops away from what it names, cover shallower than the route's depth rule, more bending
    between two structures than the rule allows, sweeps tighter than it allows, and where they
    come into structures: a formation wider than its wall, a wall whose formations add up to
    more than it, and ducts that come in above the cover or below the floor.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    rule_slug
        The rule of ``data/underground.toml``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    r = rule(rule_slug)
    out: list[Problem] = []
    for w in site.pathways:
        if not isinstance(w, DuctRoute):
            continue
        for end, p in ((w.a, w.points[0]), (w.b, w.points[-1])):
            x = _end(site, end) if end else None
            if x is None:
                what = f"names {end}, which is not on the site" if end else "names no structure"
                out.append(Problem("end", f"{w.name}'s end at {p} {what}.", (w.name, end)))
                continue
            shape = getattr(x, "footprint", None) or getattr(x, "outline", None)
            if isinstance(shape, tuple):  # a building or site space: reach its outline
                gap, ok = _gap_to(p, shape), _gap_to(p, shape) <= END_TOLERANCE_MM
            else:  # a structure or pole: reach it
                gap = math.dist(p, x.point)
                ok = gap <= _reach_mm(x)
            if not ok:
                out.append(Problem("end", f"{w.name} ends {gap / 1000:.1f} m from {end}; bring "
                                   "it to what it names.", (w.name, end), "warning"))  # fmt: skip
        need = ductbank.DEPTH_REQUIREMENTS[w.depth_rule]
        low = min(profile_points(site, w), key=lambda q: q.cover_mm)
        if low.cover_mm < need.min_depth_mm - EPS:
            out.append(Problem("cover", f"{w.name} has {low.cover_mm / 1000:.2f} m of cover at "
                               f"station {low.station_m:g} m; {need.label} asks "
                               f"{need.min_depth_mm / 1000:.2f} m.", (w.name,),
                               source=need.source))  # fmt: skip
        total = sum(d for *_, d in bends(w))
        if total > r.max_bends_deg + EPS:
            out.append(Problem("bends", f"{w.name} bends {total:.0f}° between {w.a or '?'} and "
                               f"{w.b or '?'}; {r.label} allows {r.max_bends_deg:g}°, so put a "
                               "structure part way.", (w.name,), source=r.source))  # fmt: skip
        least = r.sweep_factor * w.inside_mm
        if bends(w) and w.sweep_radius_mm < least - EPS:
            out.append(Problem("sweep", f"{w.name}'s sweeps are {w.sweep_radius_mm:.0f} mm in "
                               f"radius; {r.label} asks {least:.0f} mm ({r.sweep_factor:g} "
                               "times the duct's inside diameter).", (w.name,),
                               source=r.source))  # fmt: skip
    walls: dict[tuple[str, str, int], list[Entry]] = {}
    for e in entries(site):
        if e.width_mm > e.wall_mm + EPS:
            out.append(Problem("wall", f"{e.route} is {e.width_mm:.0f} mm wide; the {e.wall} wall "
                               f"of {e.structure} it comes in by is {e.wall_mm:.0f} mm inside.",
                               (e.route, e.structure)))  # fmt: skip
        if e.top_mm > e.grade_mm + EPS or e.bottom_mm < e.floor_mm - EPS:
            out.append(Problem("entry", f"{e.route} comes into {e.structure} from "
                               f"{e.top_mm / 1000:.2f} to {e.bottom_mm / 1000:.2f} m; its walls "
                               f"run from {e.grade_mm / 1000:.2f} m down to its floor at "
                               f"{e.floor_mm / 1000:.2f} m.", (e.route, e.structure)))  # fmt: skip
        walls.setdefault((e.structure, e.wall, 0), []).append(e)
    for (tag, wall, _), group in walls.items():
        total = sum(e.width_mm for e in group)
        if len(group) > 1 and total > group[0].wall_mm + EPS:
            names = tuple(e.route for e in group)
            out.append(Problem("wall", f"{', '.join(names)} come into the {wall} walls of {tag} "
                               f"{total:.0f} mm wide together; the walls are "
                               f"{group[0].wall_mm:.0f} mm inside.", (*names, tag)))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Route", "From", "To", "Formation", "Ducts", "Length (m)", "Least cover (m)",
                   "Bends (°)")  # fmt: skip


def schedule(site: Site) -> list[tuple]:
    """The duct route schedule: a row for each duct route, with the columns of
    ``SCHEDULE_HEADER``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out = []
    for w in site.pathways:
        if not isinstance(w, DuctRoute):
            continue
        low = min(q.cover_mm for q in profile_points(site, w))
        ducts = f"{w.ducts} × {w.size} {ductbank.DUCT_TYPES[w.conduit].label}"
        out.append((w.name, w.a, w.b, formation(w.formation).label, ducts, f"{w.length_m:.1f}",
                    f"{low / 1000:.2f}", f"{sum(d for *_, d in bends(w)):.0f}"))  # fmt: skip
    return out


def schedule_csv(site: Site) -> str:
    """The duct route schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    from ..spaces.keys import pathway_key

    ids = [pathway_key(w) for w in site.pathways if isinstance(w, DuctRoute)]
    return csv_text(SCHEDULE_HEADER, schedule(site), ids)
