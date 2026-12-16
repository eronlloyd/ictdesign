"""Finding buried plant (#670, phase 5): the uniform locate colors, the other utilities buried on
a site and how far a site's duct routes keep from them, and how a buried route is made
locatable, with a tracer wire and warning tape.

``data/locates.toml`` holds the APWA Uniform Color Code (``colors``, ``color``): orange marks
communication, red electric, yellow gas and other fuel, blue potable water, purple reclaimed
water, green sewer, pink a survey and white a proposed excavation. A ``Utility`` is another
buried line on the site, in ``spaces.site.Site.utilities``: its kind (a color's slug), its
points on the site grid, the elevation of its center above the site datum and its size.

``approaches`` measures each duct route of the site (``pathways.underground.DuctRoute``)
against each utility: where they cross in plan, the vertical clear distance between the
route's formation and the utility; where they don't, the closest clear distance in plan, when
it is within three times what is needed. What is needed is a ``separation`` by the utility's
kind: the NESC's 300 mm of earth (75 mm of concrete, for a concrete-encased duct bank) from
supply, and typical owner numbers from the rest, to be replaced by the owner's.

``locating`` says how each route is found again once buried: a nonmetallic duct whose cables
are all dielectric needs a tracer wire, with access at the structures at its ends and test
stations between them no farther apart than the rule allows; a trenched route gets warning
tape below grade, clear of the formation by the rule's distance. A route says it leaves either
out with ``tracer=False`` or ``tape=False``; ``check`` warns when that leaves it unlocatable.

>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus", structures=[Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
...                                   Structure("HH-2", 200000, 0, "handhole-30x48x36-t22")])
>>> site.pathways.append(DuctRoute("D-1", ((0, 0), (200000, 0)), a="HH-1", b="HH-2",
...                                ducts=2, elevation_mm=-610))
>>> site.utilities += [Utility("W-1", "water", ((50000, -5000), (50000, 5000)), -1200, 200),
...                    Utility("E-1", "electric", ((0, 400), (200000, 400)), -900, 100)]
>>> [(a.utility, a.where, a.station_m, a.distance_mm, a.required_mm, a.ok)
...  for a in approaches(site)]  # doctest: +NORMALIZE_WHITESPACE
[('W-1', 'crossing', 50.0, 375.7, 300.0, True),
 ('E-1', 'parallel', 0.0, 197.6, 300.0, False)]
>>> color("electric").color, site.utilities[0].color.hex
('red', '#0072ce')
>>> lo = locating(site)[0]
>>> lo.dielectric, lo.tracer, lo.test_stations_m, lo.tape, lo.tape_depth_mm
(True, True, (100.0,), True, 305.0)
>>> [(p.kind, p.refs) for p in check(site)]
[('separation', ('D-1', 'E-1'))]
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:
    from ..spaces.site import Site
    from .underground import DuctRoute

__all__ = ["LocatesError", "LocateColor", "colors", "color", "UTILITY_KINDS", "Utility",
           "UtilitySeparation", "separation", "Approach", "approaches", "LocatingRule",
           "locating_rule", "Locating", "locating", "Problem", "check", "SCHEDULE_HEADER",
           "schedule"]  # fmt: skip

Point = tuple[float, float]


class LocatesError(ICTDesignError):
    """A locate color, utility or locating rule the library can't take."""


@dataclass(frozen=True, slots=True)
class LocateColor:
    """A color of the uniform locate color code: what it marks, and whether it is a kind of
    buried line (``utility``) or a survey or excavation mark."""

    slug: str
    color: str
    hex: str
    marks: str
    utility: bool
    source: str


@cache
def _colors() -> dict[str, LocateColor]:
    return {r["slug"]: LocateColor(r["slug"], r["color"], r["hex"], r["marks"], r["utility"],
                                   r["source"]) for r in data.rows("locates", "color")}  # fmt: skip


def colors() -> tuple[LocateColor, ...]:
    """The colors of the uniform locate color code, in file order.

    Returns
    -------
    tuple[LocateColor, ...]
        The colors.

    Examples
    --------
    >>> [(c.slug, c.color) for c in colors()][:3]
    [('electric', 'red'), ('communication', 'orange'), ('gas', 'yellow')]
    """
    return tuple(_colors().values())


def color(slug: str) -> LocateColor:
    """The locate color of a slug.

    Parameters
    ----------
    slug
        One of ``colors``: ``electric``, ``communication``, ``gas``, ``water``,
        ``reclaimed``, ``sewer``, ``survey`` or ``proposed``.

    Returns
    -------
    LocateColor
        The color.

    Raises
    ------
    LocatesError
        There is no such color.
    """
    try:
        return _colors()[slug]
    except KeyError:
        raise LocatesError(f"Unknown locate color {slug!r}; one of "
                           f"{', '.join(_colors())}.") from None  # fmt: skip


UTILITY_KINDS = tuple(c.slug for c in colors() if c.utility)


@dataclass(frozen=True, slots=True)
class Utility:
    """Another buried line on the site: its ``name``, ``kind`` (one of ``UTILITY_KINDS``), its
    ``points`` on the site grid, the elevation of its center above the site datum
    (``elevation_mm``), its outside size (``size_mm``, 0 for a line), its ``owner`` and a
    ``label``. A line whose depth isn't known yet still counts in plan."""

    name: str
    kind: str
    points: tuple[Point, ...]
    elevation_mm: float = -900.0
    size_mm: float = 0.0
    owner: str = ""
    label: str = ""

    def __post_init__(self):
        if self.kind not in UTILITY_KINDS:
            raise LocatesError(f"{self.name}: {self.kind!r} is not a utility kind; one of "
                               f"{', '.join(UTILITY_KINDS)}.")  # fmt: skip
        if len(self.points) < 2:
            raise LocatesError(f"{self.name}: a utility runs between two points or more.")
        if self.size_mm < 0:
            raise LocatesError(f"{self.name}: a size is 0 or more.")

    @property
    def color(self) -> LocateColor:
        """Its locate color."""
        return color(self.kind)


@dataclass(frozen=True, slots=True)
class UtilitySeparation:
    """The clear distance a duct route keeps from a utility of a kind: side by side in plan
    (``parallel_mm``), above or below where they cross (``crossing_mm``), and what is enough
    instead from a concrete-encased duct bank (``concrete_mm``, None: no such allowance)."""

    utility: str
    parallel_mm: float
    crossing_mm: float
    concrete_mm: float | None
    source: str

    def required_mm(self, where: str, *, encased: bool = False) -> float:
        """What is needed at a crossing or side by side.

        Parameters
        ----------
        where
            ``crossing`` or ``parallel``.
        encased
            The duct route is a concrete-encased duct bank.

        Returns
        -------
        float
            The clear distance, mm.
        """
        if encased and self.concrete_mm is not None:
            return self.concrete_mm
        return self.crossing_mm if where == "crossing" else self.parallel_mm


@cache
def _separations() -> dict[str, UtilitySeparation]:
    return {r["utility"]: UtilitySeparation(r["utility"], float(r["parallel_mm"]),
                                            float(r["crossing_mm"]),
                                            float(r["concrete_mm"]) if "concrete_mm" in r
                                            else None, r["source"])
            for r in data.rows("locates", "separation")}  # fmt: skip


def separation(kind: str) -> UtilitySeparation:
    """The separation of a duct route from a utility of a kind.

    Parameters
    ----------
    kind
        One of ``UTILITY_KINDS``.

    Returns
    -------
    UtilitySeparation
        The separation.

    Raises
    ------
    LocatesError
        No separation is listed for the kind.

    Examples
    --------
    >>> s = separation("electric")
    >>> s.required_mm("crossing"), s.required_mm("crossing", encased=True)
    (300.0, 75.0)
    """
    try:
        return _separations()[kind]
    except KeyError:
        raise LocatesError(f"No separation is listed from {kind!r}; one of "
                           f"{', '.join(_separations())}.") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Approach:
    """Where a duct route comes near a utility: ``where`` they cross (``crossing``: the
    vertical clear distance) or run beside each other (``parallel``: the closest clear distance
    in plan), at ``station_m`` along the route, how far apart they are and how far they need to
    be (mm), whether that is ``ok``, and the separation's ``source``. A distance below 0 is an
    overlap."""

    route: str
    utility: str
    kind: str
    where: str
    station_m: float
    distance_mm: float
    required_mm: float
    ok: bool
    source: str


def _cross(p: Point, q: Point, r: Point, s: Point) -> tuple[float, float] | None:
    """Where segment ``p q`` crosses segment ``r s``: the fractions along each, or None."""
    d1 = (q[0] - p[0], q[1] - p[1])
    d2 = (s[0] - r[0], s[1] - r[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) <= EPS:
        return None
    w = (r[0] - p[0], r[1] - p[1])
    t = (w[0] * d2[1] - w[1] * d2[0]) / den
    u = (w[0] * d1[1] - w[1] * d1[0]) / den
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
        return t, u
    return None


def _closest(p: Point, a: Point, b: Point) -> tuple[float, float]:
    """The distance from ``p`` to segment ``a b`` and the fraction along it of the closest
    point."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n <= EPS else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy)), t


def _route_pairs(points: tuple[Point, ...]):
    run = 0.0
    for p, q in itertools.pairwise(points):
        yield run, p, q
        run += math.dist(p, q)


def _routes(site: Site) -> list[DuctRoute]:
    from .underground import DuctRoute

    return [w for w in site.pathways if isinstance(w, DuctRoute)]


def _encased(route: DuctRoute) -> bool:
    from .underground import formation

    return formation(route.formation).encased


def _approach(route: DuctRoute, u: Utility, within: float) -> list[Approach]:
    rule = separation(u.kind)
    encased = _encased(route)
    out = []
    for run, p, q in _route_pairs(route.points):
        for r, s in zip(u.points, u.points[1:], strict=False):
            hit = _cross(p, q, r, s)
            if hit is None:
                continue
            station = round((run + hit[0] * math.dist(p, q)) / 1000, 3)
            top = route.top_mm(station)
            bottom = top - route.depth_mm
            half = u.size_mm / 2
            gap = max(u.elevation_mm - half - top, bottom - (u.elevation_mm + half))
            need = rule.required_mm("crossing", encased=encased)
            out.append(Approach(route.name, u.name, u.kind, "crossing", station, round(gap, 1),
                                need, gap + EPS >= need, rule.source))  # fmt: skip
    if out:
        return out
    best: tuple[float, float] | None = None  # (center distance, station mm)
    for run, p, q in _route_pairs(route.points):
        seg = math.dist(p, q)
        for r, s in zip(u.points, u.points[1:], strict=False):
            cands = [(*_closest(x, p, q), True) for x in (r, s)]
            cands += [(*_closest(x, r, s), False) for x in (p, q)]
            for k, (d, t, on_route) in enumerate(cands):
                at = run + (t * seg if on_route else (0.0 if k == 2 else seg))
                if best is None or d < best[0] - EPS:
                    best = (d, at)
    if best is None:
        return []
    gap = best[0] - route.width_mm / 2 - u.size_mm / 2
    need = rule.required_mm("parallel", encased=encased)
    if gap > within * need:
        return []
    return [Approach(route.name, u.name, u.kind, "parallel", round(best[1] / 1000, 3),
                     round(gap, 1), need, gap + EPS >= need, rule.source)]  # fmt: skip


def approaches(site: Site, *, within_factor: float = 3.0) -> list[Approach]:
    """Where the site's duct routes come near its utilities: every crossing in plan, and,
    where a route and a utility don't cross, their closest point when it is within
    ``within_factor`` times the separation needed. Distances are clear distances, between the
    outsides of the route's formation (``width_mm`` by ``depth_mm`` below its top) and of the
    utility (``size_mm`` across).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    within_factor
        How many times the needed separation a parallel approach is reported within.

    Returns
    -------
    list[Approach]
        By route, then utility, in site order.
    """
    return [a for w in _routes(site) for u in site.utilities
            for a in _approach(w, u, within_factor)]  # fmt: skip


@dataclass(frozen=True, slots=True)
class LocatingRule:
    """How a buried route is made locatable: the ``tracer`` conductor, the longest run of
    tracer between access points (``max_access_m``), the formations that get warning tape, its
    depth below grade and the least distance between the tape and the formation's top."""

    slug: str
    label: str
    tracer: str
    max_access_m: float
    tape_formations: tuple[str, ...]
    tape_depth_mm: float
    tape_above_mm: float
    source: str


@cache
def _rules() -> dict[str, LocatingRule]:
    return {r["slug"]: LocatingRule(r["slug"], r["label"], r["tracer"], float(r["max_access_m"]),
                                    tuple(r["tape_formations"]), float(r["tape_depth_mm"]),
                                    float(r["tape_above_mm"]), r["source"])
            for r in data.rows("locates", "locating")}  # fmt: skip


def locating_rule(slug: str = "owner") -> LocatingRule:
    """A locating rule of ``data/locates.toml``.

    Parameters
    ----------
    slug
        The rule.

    Returns
    -------
    LocatingRule
        The rule.

    Raises
    ------
    LocatesError
        There is no such rule.
    """
    try:
        return _rules()[slug]
    except KeyError:
        raise LocatesError(f"Unknown locating rule {slug!r}; one of "
                           f"{', '.join(_rules())}.") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Locating:
    """How one duct route is found once buried: whether its ducts are ``metallic`` and its
    cables all ``dielectric`` (an empty duct counts as dielectric), so whether it needs a
    ``tracer``; the tracer's length, its access points (the route's ends) and the stations of
    the test stations between them; whether it gets warning ``tape`` and at what depth below
    grade; the least cover over the formation; and whether the route leaves the tracer or tape
    out (``tracer_left_out``, ``tape_left_out``)."""

    route: str
    cables: tuple[str, ...]
    metallic: bool
    dielectric: bool
    tracer: bool
    tracer_m: float
    access: tuple[str, ...]
    test_stations_m: tuple[float, ...]
    tape: bool
    tape_depth_mm: float
    min_cover_mm: float
    tracer_left_out: bool = False
    tape_left_out: bool = False
    source: str = field(default="", compare=False)


def _cables_in(site: Site, name: str) -> list:
    return [p for p in site.cables if name in p.path]


def locating(site: Site, *, rule_slug: str = "owner") -> list[Locating]:
    """How each of the site's duct routes is made locatable once buried.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    rule_slug
        The locating rule.

    Returns
    -------
    list[Locating]
        One per duct route, in site order.
    """
    from ..cabling.osp import osp_cable
    from .underground import profile_points

    rule = locating_rule(rule_slug)
    out = []
    for w in _routes(site):
        placed = _cables_in(site, w.name)
        metallic = w.conduit == "rmc"
        dielectric = all(osp_cable(p.cable).dielectric for p in placed)
        needs_tracer = dielectric and not metallic
        tracer = needs_tracer and w.tracer is not False
        n = math.ceil(w.length_m / rule.max_access_m - EPS) if tracer else 0
        stations = tuple(round(w.length_m * k / n, 3) for k in range(1, n))
        needs_tape = w.formation in rule.tape_formations
        tape = needs_tape and w.tape is not False
        cover = min(p.cover_mm for p in profile_points(site, w))
        out.append(Locating(w.name, tuple(p.name for p in placed), metallic, dielectric, tracer,
                            w.length_m if tracer else 0.0, tuple(x for x in (w.a, w.b) if x),
                            stations, tape, rule.tape_depth_mm if tape else 0.0, round(cover, 1),
                            needs_tracer and not tracer, needs_tape and not tape,
                            rule.source))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with how a site's buried plant keeps from other utilities or is found
    again: its ``kind`` (``separation``, ``tracer``, ``tape``), a ``message`` and the names it
    concerns (``refs``)."""


def check(site: Site, *, rule_slug: str = "owner") -> list[Problem]:
    """What is wrong with the site's buried plant: a duct route closer to a utility than its
    separation (``approaches``), a route left without the tracer it needs, or without its
    warning tape, and tape that can't sit at its depth clear of the formation (``locating``).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    rule_slug
        The locating rule.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    for a in approaches(site):
        if not a.ok:
            how = "crosses" if a.where == "crossing" else "runs beside"
            clear = (f"{a.distance_mm:.0f} mm clear" if a.distance_mm > 0
                     else "touching or overlapping it")  # fmt: skip
            out.append(Problem("separation", f"{a.route} {how} {a.kind} utility {a.utility} "
                               f"{a.station_m:.1f} m from its start, {clear}; it needs "
                               f"{a.required_mm:.0f} mm.", (a.route, a.utility),
                               source=a.source))  # fmt: skip
    rule = locating_rule(rule_slug)
    for lo in locating(site, rule_slug=rule_slug):
        if lo.tracer_left_out:
            out.append(Problem("tracer", f"{lo.route} is nonmetallic duct with only dielectric "
                               "cable and no tracer wire: once buried, it can't be located.",
                               (lo.route,), "warning", rule.source))  # fmt: skip
        if lo.tape_left_out:
            out.append(Problem("tape", f"{lo.route} is trenched and has no warning tape.",
                               (lo.route,), "warning", rule.source))  # fmt: skip
        if lo.tape and lo.min_cover_mm - lo.tape_depth_mm < rule.tape_above_mm - EPS:
            out.append(Problem("tape", f"{lo.route} has {lo.min_cover_mm:.0f} mm of cover at its "
                               f"shallowest; tape {lo.tape_depth_mm:.0f} mm below grade is not "
                               f"{rule.tape_above_mm:.0f} mm above it. Lay the route deeper or "
                               "the tape shallower.", (lo.route,), "warning",
                               rule.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Route", "Utility", "Kind", "Where", "Station (m)", "Clear (mm)",
                   "Required (mm)", "OK")  # fmt: skip


def schedule(site: Site) -> list[tuple]:
    """The approaches of the site's duct routes to its utilities, one row each: route,
    utility, its kind, crossing or parallel, station, clear and required distance, and
    whether it is enough.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[tuple]
        The rows, under ``SCHEDULE_HEADER``.
    """
    return [(a.route, a.utility, a.kind, a.where, a.station_m, a.distance_mm, a.required_mm,
             "yes" if a.ok else "no") for a in approaches(site)]  # fmt: skip
