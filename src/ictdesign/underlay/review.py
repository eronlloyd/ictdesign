"""Reviewing a proposed duct bank against an owner's requirements (#743, phase 7): check it, mark
up what is wrong on the sheet, route the cables through it, and try the changes that fix what
can be fixed by rule.

The owner's requirements are a provisions document (``ictdesign.provisions``) of authority
``owner``: the library's example is the checklist ``osp-ductbank``
(``audit.checklist("osp-ductbank")``); a project's own loads with ``provisions.load``. Each row's
``check`` names a duct bank test:

* ``ductbank: <measure> <op> <number>``, a measure of each run compared with a number:
  ``spacing_m`` (length between the structures or buildings at its ends), ``bends_deg`` (all
  its bends, ``pathways.underground.bends``), ``ducts``, ``size_in`` (trade size), ``cover_mm``
  (the least cover along it), ``crossing_skew_deg`` (how far from square it crosses each curb)
  and ``spare_ducts`` (ducts left empty once the cables are in);
* ``ductbank: placement <slug>`` (each structure where the owner lets it stand: behind the
  curb, or in the roadway too for some kinds with a traffic-rated cover; the choices are
  ``underlay.placement``), ``ductbank: out_of_roadway`` (the same as ``placement
  behind-curb``), ``ductbank: separation``
  (clear of the other utilities, ``pathways.locates``), ``ductbank: underground`` (the checks
  of ``pathways.underground.check``) and ``ductbank: routed`` (every planned cable routes end to
  end and fits a duct, ``routing.site``).

``review(site, owner, civil=..., cables=...)`` runs every test and gives a ``Finding`` for each
thing tested: ``met``, ``missed``, or ``unknown`` where it rests on what the sheet doesn't show
(a crossing that is too close only at the depth assumed of a utility a plan gives no depth
for: pothole it). The findings roll up through ``provisions.assess``, so the review reads as
any assessment does. ``Review.works`` says whether the design meets every requirement it could
be checked against.

``markup(pdf, review, calibration)`` writes each finding that isn't met onto the sheet as a
cloud with what it misses, red for an issue and blue for something to verify, and
``revise(review)`` makes the changes a rule can make (a structure added part way along a run
that is too long, more ducts, more cover, a structure in the roadway given a traffic-rated
type where the owner's placement allows one there, or else moved out) and says what
is left for the designer; ``markup(..., changes=...)`` writes those as green text boxes.

>>> from ictdesign.audit import checklist
>>> from ictdesign.underlay import calibrate, synth
>>> from ictdesign.underlay.ductbank import read_ductbank
>>> from ictdesign.underlay.features import read_civil
>>> s = synth(4)
>>> cal = calibrate.fit([(s.to_page(x.point), x.point) for x in s.structures])
>>> civil = read_civil(s.pdf, cal)
>>> site = read_ductbank(civil).site
>>> cables = [Cable("F-1", "loose-tube-144", "Building A", "Building B")]
>>> r = review(site, checklist("osp-ductbank"), civil=civil, cables=cables)
>>> s.planted, sorted({f.point for f in r.findings if f.outcome == "missed"})
(('spacing', 'roadway'), ['ductbank/roadway', 'ductbank/spacing'])
>>> r.works
False
>>> fixed = revise(r)
>>> [c.point for c in fixed.changes], review(fixed.site, r.owner, civil=civil, cables=cables).works
(['ductbank/spacing', 'ductbank/roadway'], True)
"""

import copy
import itertools
import math
import operator
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..geometry.plan import line_length, line_substring, point_along
from ..precision import EPS
from ..provisions import Assessment, Document, assess

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..provisions import Deviation
    from ..routing.site import DuctAssignment
    from ..spaces.site import Site
    from .calibrate import Calibration
    from .features import Civil


__all__ = ["ReviewError", "DuctbankTest", "MEASURES", "TESTS", "parse_test", "Cable",
           "Finding", "Review", "review", "Change", "Revision", "revise", "markup",
           "FINDINGS_HEADER", "findings_table"]  # fmt: skip

Point = tuple[float, float]
PREFIX = "ductbank:"
MEASURES = ("spacing_m", "bends_deg", "ducts", "size_in", "cover_mm", "crossing_skew_deg",
            "spare_ducts")  # fmt: skip
TESTS = ("out_of_roadway", "separation", "underground", "routed")
_ARG_TESTS = ("placement",)  # tests that take a slug
OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt,
       "==": operator.eq}  # fmt: skip
_OUT_OF_ROADWAY_MM = 2000.0  # how far behind the pavement's edge a moved structure goes
_TEST = re.compile(r"^ductbank:\s*(?P<what>[a-z_]+)\s*(?:(?P<op><=|>=|==|<|>)\s*"
                   r"(?P<n>-?\d+(?:\.\d+)?)|(?P<arg>[a-z][a-z0-9-]*))?\s*$")  # fmt: skip


class ReviewError(ICTDesignError):
    """A duct bank test that can't be read."""


@dataclass(frozen=True, slots=True)
class DuctbankTest:
    """A parsed duct bank test: a ``measure`` compared by ``op`` with ``n``, or a ``test``
    (with its ``arg``, such as a placement's slug)."""

    what: str
    op: str = ""
    n: float = 0.0
    arg: str = ""

    def ok(self, value: float) -> bool:
        """Whether a measured value passes."""
        return OPS[self.op](value + 0.0, self.n) or (
            self.op in ("<=", ">=") and abs(value - self.n) <= EPS
        )


def parse_test(check: str) -> DuctbankTest:
    """A provision's ``check`` as a duct bank test.

    Parameters
    ----------
    check
        The check, such as ``ductbank: spacing_m <= 150``.

    Returns
    -------
    DuctbankTest
        The test.

    Raises
    ------
    ReviewError
        If it isn't a duct bank test.

    Examples
    --------
    >>> parse_test("ductbank: spacing_m <= 150")
    DuctbankTest(what='spacing_m', op='<=', n=150.0)
    >>> parse_test("ductbank: routed").what
    'routed'
    >>> parse_test("ductbank: placement vaults-in-roadway")
    DuctbankTest(what='placement', op='', n=0.0, arg='vaults-in-roadway')
    """
    m = _TEST.match(check.strip())
    if not m:
        raise ReviewError(f"“{check}” isn't a duct bank test: write “ductbank: <measure> <op> "
                          "<number>”, “ductbank: <test>” or “ductbank: placement "
                          "<slug>”.")  # fmt: skip
    what, op, n, arg = m.group("what"), m.group("op") or "", m.group("n"), m.group("arg") or ""
    if what in MEASURES and op:
        return DuctbankTest(what, op, float(n))
    if what in TESTS and not op and not arg:
        return DuctbankTest(what)
    if what in _ARG_TESTS and arg:
        from .placement import PlacementError, placement

        try:
            placement(arg)
        except PlacementError as e:
            raise ReviewError(f"“{check}”: {e}") from None
        return DuctbankTest(what, arg=arg)
    raise ReviewError(f"“{check}”: measures are {', '.join(MEASURES)} (with a comparison); "
                      f"tests are {', '.join(TESTS)}, and placement <slug>.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Cable:
    """A cable planned through the duct bank: its ``name``, its type (``cable``, a row of
    ``cabling.osp.osp_cables``) and the places it runs between (``a``, ``b``)."""

    name: str
    cable: str
    a: str
    b: str


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing a test checked: the provision's ``point``, its ``outcome`` (``met``,
    ``missed`` or ``unknown``), the names it concerns (``refs``), a ``message`` in words, the
    site points it is about (``at``) and whether it rests on an ``assumed`` value."""

    point: str
    outcome: str
    refs: tuple[str, ...]
    message: str
    at: tuple[Point, ...] = ()
    assumed: bool = False


@dataclass
class Review:
    """A duct bank's review: the ``site`` checked (with the planned cables placed), the
    ``owner`` document, every ``finding``, the ``assessment`` they roll up to, the ``cables``
    planned and the ``assignment`` of ducts they got (or None when they didn't route)."""

    site: Any  # spaces.site.Site
    owner: Document
    findings: list[Finding]
    assessment: Assessment
    cables: tuple[Cable, ...] = ()
    assignment: "DuctAssignment | None" = None
    civil: object = None

    @property
    def issues(self) -> list[Finding]:
        """The findings that aren't met."""
        return [f for f in self.findings if f.outcome != "met"]

    @property
    def works(self) -> bool:
        """Whether the design misses none of the owner's requirements (things to verify
        aside)."""
        return not any(f.outcome == "missed" and self.owner[f.point].kind == "requirement"
                       for f in self.findings)  # fmt: skip


def _routes(site):
    from ..pathways.underground import DuctRoute

    return [w for w in site.pathways if isinstance(w, DuctRoute)]


def _trade_in(size: int) -> float:
    from ..pathways.sizes import TRADE_SIZES

    t = TRADE_SIZES[size].trade
    whole, _, frac = t.partition("-")
    if "/" in whole:
        a, b = whole.split("/")
        return float(a) / float(b)
    n = float(whole)
    if frac:
        a, b = frac.split("/")
        n += float(a) / float(b)
    return n


def _cross(p, q, r, s) -> Point | None:
    d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0])
    if abs(d) < EPS:
        return None
    t = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d
    u = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
    if 0 <= t <= 1 and 0 <= u <= 1:
        return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
    return None


def _skews(route, civil) -> list[tuple[float, Point]]:
    """Each place a run crosses a curb: how far from square, and where."""
    out = []
    curbs = [f.points for f in civil.of("curb")]
    for p, q in zip(route.points, route.points[1:], strict=False):
        for c in curbs:
            for r, s in itertools.pairwise(c):
                x = _cross(p, q, r, s)
                if x is None:
                    continue
                a1 = math.atan2(q[1] - p[1], q[0] - p[0])
                a2 = math.atan2(s[1] - r[1], s[0] - r[0])
                ang = abs(math.degrees(a1 - a2)) % 180
                ang = min(ang, 180 - ang)  # 0..90 between the two lines
                out.append((round(90 - ang, 1), x))
    return out


def _measure(test: DuctbankTest, site, civil, assignment) -> list[tuple[Any, ...]]:
    """(outcome, refs, message, at, assumed) for each thing a test checks."""
    from ..pathways import locates, underground

    out: list[tuple[Any, ...]] = []
    what = test.what
    if what in ("spacing_m", "bends_deg", "ducts", "size_in", "cover_mm", "spare_ducts"):
        for w in _routes(site):
            if what == "spacing_m":
                v, unit, label = w.length_m, "m", f"runs {w.length_m:.1f} m from {w.a} to {w.b}"
            elif what == "bends_deg":
                v = round(sum(d for *_, d in underground.bends(w)), 1)
                unit, label = "°", f"bends {v:.0f}° between {w.a} and {w.b}"
            elif what == "ducts":
                v, unit, label = w.ducts, "", f"has {w.ducts} ducts"
            elif what == "size_in":
                v, unit, label = _trade_in(w.size), "in", f"has {_trade_in(w.size):g} in ducts"
            elif what == "cover_mm":
                low = min(underground.profile_points(site, w), key=lambda q: q.cover_mm)
                v, unit = round(low.cover_mm), "mm"
                label = f"has {v:.0f} mm ({v / 25.4:.0f} in) of cover at its shallowest"
            else:
                if assignment is None:
                    out.append(("unknown", (w.name,), f"{w.name}: spare ducts unknown; the cables "
                                "didn't route.", w.points, False))  # fmt: skip
                    continue
                used = assignment.occupants(w.name)
                v, unit = w.ducts - len(used), ""
                label = f"has {v} spare of {w.ducts} ducts with the planned cables in"
            ok = test.ok(v)
            sep = "" if unit in ("", "°") else " "
            need = f"; the owner asks {test.op} {test.n:g}{sep}{unit}"
            out.append(("met" if ok else "missed", (w.name,), f"{w.name} {label}"
                        + ("" if ok else need) + ".", w.points, False))  # fmt: skip
    elif what == "crossing_skew_deg":
        if civil is None or not civil.of("curb"):
            return [("unknown", (), "No curbs read from the sheet: street crossings can't be "
                     "checked.", (), False)]  # fmt: skip
        for w in _routes(site):
            skews = _skews(w, civil)
            if not skews:
                continue
            worst, at = max(skews)
            ok = test.ok(worst)
            out.append(("met" if ok else "missed", (w.name,),
                        f"{w.name} crosses the curb {worst:.0f}° from square"
                        + ("" if ok else f"; the owner asks {test.op} {test.n:g}°") + ".",
                        (at,), False))  # fmt: skip
    elif what in ("out_of_roadway", "placement"):
        from .placement import placement

        if civil is None or not civil.pavement():
            return [("unknown", (), "No pavement outline read from the sheet: structures can't "
                     "be checked against the roadway.", (), False)]  # fmt: skip
        rule = placement(test.arg or "behind-curb")
        for s in site.structures:
            ok, msg = rule.allows(s, in_roadway=civil.in_roadway(s.point))
            out.append(("met" if ok else "missed", (s.tag,), msg, (s.point,), False))
    elif what == "separation":
        assumed = {u.name for u in site.utilities if u.label}
        for a in locates.approaches(site):
            route = next(w for w in _routes(site) if w.name == a.route)
            where = (point_along(route.points, a.station_m * 1000)[0],)
            depth = a.where == "crossing" and a.utility in assumed
            outcome = "met" if a.ok else "unknown" if depth else "missed"
            how = "crosses" if a.where == "crossing" else "runs beside"
            msg = (
                f"{a.route} {how} {a.utility} ({a.kind}) {a.station_m:.1f} m along, "
                f"{a.distance_mm:.0f} mm clear; {a.required_mm:.0f} mm needed"
            )
            if depth:
                msg += (
                    "; at the depth assumed of a line the sheet gives no depth for: pothole "
                    "to verify"
                    if not a.ok
                    else " (at an assumed depth)"
                )
            out.append((outcome, (a.route, a.utility), msg + ".", where, depth))
        if not out:
            out.append(("met", (), "No other utility near the duct bank.", (), False))
    elif what == "underground":
        problems = underground.check(site)
        for p in problems:
            w = next((x for x in _routes(site) if x.name in p.refs), None)
            out.append(("missed", tuple(p.refs), p.message, w.points if w else (), False))
        if not problems:
            out.append(("met", (), "The runs pass pathways.underground.check.", (), False))
    elif what == "routed":
        return []  # filled in by review(), which routes the cables
    return out


def review(
    site: "Site",
    owner: Document,
    *,
    civil: "Civil | None" = None,
    cables: Iterable[Cable] = (),
    deviations: "Iterable[Deviation]" = (),
    not_applicable: Any = (),
) -> Review:
    """Check a duct bank against an owner's requirements, with the planned cables routed
    through it.

    Parameters
    ----------
    site
        The duct bank as a ``spaces.site.Site`` (``ductbank.read_ductbank``); left as it is.
    owner
        The owner's requirements: a provisions document whose checks are duct bank tests.
    civil
        The sheet's civil features (``features.read_civil``), for the curbs and the roadway.
    cables
        The planned ``Cable``\\s.
    deviations
        Requirements set aside on purpose (``provisions.Deviation``).
    not_applicable
        Points that don't apply to this design.

    Returns
    -------
    Review
        The findings and their assessment.
    """
    from ..routing.graph import RoutingError
    from ..routing.site import assign_ducts, placement

    site = copy.deepcopy(site)
    site.cables = []
    cables = tuple(cables)
    routed: list[tuple[Any, ...]] = []
    for c in cables:
        try:
            site.cables.append(placement(site, c.name, c.cable, c.a, c.b))
        except (RoutingError, ICTDesignError) as e:
            routed.append(("missed", (c.name,), f"{c.name} doesn't route from {c.a} to {c.b}: "
                           f"{e}", (), False))  # fmt: skip
    assignment = None
    if site.cables and not routed:
        assignment = assign_ducts(site)
        for p in assignment.problems:
            routed.append(("missed", tuple(p.refs), p.message, (), False))
        if not assignment.problems:
            for pl in site.cables:
                routed.append(("met", (pl.name,), f"{pl.name} routes through "
                               f"{', '.join(pl.path)}.", (), False))  # fmt: skip
    findings: list[Finding] = []
    for pv in owner.walk():
        if not pv.check.startswith(PREFIX):
            continue
        test = parse_test(pv.check)
        rows = routed if test.what == "routed" else _measure(test, site, civil, assignment)
        findings += [Finding(pv.point, *r) for r in rows]
    results: dict[str, bool | None] = {}
    tested = {f.point for f in findings}
    for point in tested:
        outs = {f.outcome for f in findings if f.point == point}
        results[point] = False if "missed" in outs else (None if "unknown" in outs else True)
    na = set(not_applicable) | {
        p.point for p in owner.walk() if p.check.startswith(PREFIX) and p.point not in tested
    }
    a = assess(owner, results, deviations=deviations, not_applicable=sorted(na))
    return Review(site, owner, findings, a, cables, assignment, civil)


@dataclass(frozen=True, slots=True)
class Change:
    """A change ``revise`` made: the requirement it answers (``point``), the names it touched,
    what it did in words and where (site points)."""

    point: str
    refs: tuple[str, ...]
    message: str
    at: tuple[Point, ...] = ()


@dataclass
class Revision:
    """The duct bank as ``revise`` changed it (``site``), its ``changes``, and the issues it
    leaves for the designer (``left``)."""

    site: Any  # spaces.site.Site
    changes: list[Change] = field(default_factory=list)
    left: list[Finding] = field(default_factory=list)


def _split(site, route, max_m: float, changes: list[Change]) -> None:
    from ..pathways.structures import Structure

    parts = math.ceil(route.length_m / max_m + EPS)
    if parts < 2:
        return
    near = next((s for s in site.structures if s.tag in (route.a, route.b)), None)
    kind = near.type if near else "mh-4x6x7-h20"
    total = line_length(route.points)
    cuts = [total * i / parts for i in range(1, parts)]
    tags, prefix = [], (near.tag.split("-")[0] if near else "MH")
    for i, d in enumerate(cuts, 1):
        p, _ = point_along(route.points, d)
        tag = f"{prefix}-{route.name.split('-')[-1]}{chr(64 + i)}"
        site.structures.append(Structure(tag, round(p[0], 1), round(p[1], 1), kind))
        tags.append((tag, p))
    ends = [route.a, *[t for t, _ in tags], route.b]
    stops = [0.0, *cuts, total]
    i = site.pathways.index(route)
    pieces = []
    for k in range(len(ends) - 1):
        pts = tuple(line_substring(route.points, stops[k], stops[k + 1]))
        name = route.name if k == 0 else f"{route.name}{chr(64 + k)}"
        pieces.append(replace(route, name=name, points=pts, a=ends[k], b=ends[k + 1],
                              profile=(), grades=()))  # fmt: skip
    site.pathways[i : i + 1] = pieces
    changes.append(Change("ductbank/spacing", (route.name, *[t for t, _ in tags]),
                          f"Added {', '.join(t for t, _ in tags)} part way along {route.name} "
                          f"({route.length_m:.0f} m), so no run is longer than {max_m:g} m.",
                          tuple(p for _, p in tags)))  # fmt: skip


def _out_of_roadway(site, civil, tag: str, changes: list[Change],
                    point: str = "ductbank/roadway") -> None:  # fmt: skip
    s = next(x for x in site.structures if x.tag == tag)
    best, best_d = None, math.inf
    for poly in civil.pavement():
        pts = (*poly, poly[0])
        for a, b in itertools.pairwise(pts):
            dx, dy = b[0] - a[0], b[1] - a[1]
            k = dx * dx + dy * dy or 1.0
            t = max(0.0, min(1.0, ((s.x_mm - a[0]) * dx + (s.y_mm - a[1]) * dy) / k))
            q = (a[0] + t * dx, a[1] + t * dy)
            d = math.dist(q, s.point)
            if d < best_d:
                best, best_d = q, d
    if best is None or best_d < EPS:
        return
    ux, uy = (best[0] - s.x_mm) / best_d, (best[1] - s.y_mm) / best_d
    new = (round(best[0] + ux * _OUT_OF_ROADWAY_MM, 1), round(best[1] + uy * _OUT_OF_ROADWAY_MM, 1))
    i = site.structures.index(s)
    site.structures[i] = replace(s, x_mm=new[0], y_mm=new[1])
    for j, w in enumerate(site.pathways):
        ends = list(w.points)
        if w.a == tag:
            ends[0] = new
        if w.b == tag:
            ends[-1] = new
        if ends != list(w.points):
            site.pathways[j] = replace(w, points=tuple(ends), profile=(), grades=())
    changes.append(
        Change(
            point,
            (tag,),
            f"Moved {tag} {math.dist(s.point, new) / 1000:.1f} m, "
            f"{_OUT_OF_ROADWAY_MM / 1000:g} m behind the edge of pavement.",
            (new,),
        )
    )


def _placed(site, civil, tag: str, slug: str, point: str, changes: list[Change]) -> None:
    """A structure the placement doesn't allow where it stands: a traffic-rated type swapped
    in where the placement lets one stand in the roadway, else moved out of it."""
    from .placement import placement, rated_type

    i, s = next((i, x) for i, x in enumerate(site.structures) if x.tag == tag)
    new = rated_type(s, placement(slug))
    if new is None:
        _out_of_roadway(site, civil, tag, changes, point)
        return
    site.structures[i] = replace(s, type=new.slug, setting="roadway")
    changes.append(Change(point, (tag,), f"{tag}: {s.structure_type.label} made {new.label}, "
                          "rated for the roadway.", (s.point,)))  # fmt: skip


def revise(rv: Review) -> Revision:
    """The changes a rule can make to clear a review's issues: a structure added part way
    along each run longer than the spacing allows, the ducts, trade size and cover raised to
    what the owner asks, and each structure in the roadway where the owner's placement doesn't
    allow it given a traffic-rated type (when the placement lets one stand there) or else moved
    out behind the edge of pavement (its runs' ends with it). What no rule fixes (a skewed
    crossing, a utility too close, a cable that doesn't fit) is ``left`` for the designer.

    Parameters
    ----------
    rv
        The review.

    Returns
    -------
    Revision
        The changed site, the changes and what is left.
    """
    from ..pathways.underground import DuctRoute

    site = copy.deepcopy(rv.site)
    site.cables = []
    changes: list[Change] = []
    tests = {p.point: parse_test(p.check) for p in rv.owner.walk() if p.check.startswith(PREFIX)}
    fixed: set[tuple[str, tuple]] = set()
    missed = [f for f in rv.findings if f.outcome == "missed" and f.point in tests]
    # Values first, so a run split afterwards keeps them; then splits; then moves.
    for f in missed:
        t = tests[f.point]
        if t.what not in ("ducts", "size_in", "cover_mm"):
            continue
        i, w = next(((i, x) for i, x in enumerate(site.pathways) if x.name == f.refs[0]),
                    (None, None))  # fmt: skip
        if w is None:
            continue
        if t.what == "ducts":
            n = math.ceil(t.n)
            site.pathways[i] = replace(w, ducts=n, rows=2 if n >= 4 and n % 2 == 0 else 1,
                                       width_mm=0.0, depth_mm=0.0)  # fmt: skip
            msg = f"{w.name}: {w.ducts} ducts made {n}."
        elif t.what == "size_in":
            site.pathways[i] = replace(w, size=103, width_mm=0.0, depth_mm=0.0)
            msg = f"{w.name}: ducts made 4 in."
        else:
            site.pathways[i] = replace(w, elevation_mm=-t.n, profile=(), grades=())
            msg = f"{w.name}: laid deeper, {t.n:.0f} mm ({t.n / 25.4:.0f} in) of cover."
        mid = (point_along(w.points, line_length(w.points) / 2)[0],)
        changes.append(Change(f.point, f.refs, msg, mid))
        fixed.add((f.point, f.refs))
    for f in missed:
        t = tests[f.point]
        if t.what == "spacing_m":
            w = next((x for x in site.pathways if x.name == f.refs[0]), None)
            if isinstance(w, DuctRoute):
                _split(site, w, t.n, changes)
                fixed.add((f.point, f.refs))
    for f in missed:
        t = tests[f.point]
        if t.what in ("out_of_roadway", "placement") and rv.civil is not None:
            _placed(site, rv.civil, f.refs[0], t.arg or "behind-curb", f.point, changes)
            fixed.add((f.point, f.refs))
    left = [f for f in rv.issues if (f.point, f.refs) not in fixed]
    return Revision(site, changes, left)


def _box(cal, page_h_pt: float, at, pad_mm: float = 4.0, least_mm: float = 10.0):
    from .calibrate import PT_MM

    pts = [cal.to_page(p) for p in at]
    xs = [p[0] * PT_MM for p in pts]
    ys = [(page_h_pt - p[1]) * PT_MM for p in pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = max(x1 - x0 + 2 * pad_mm, least_mm), max(y1 - y0 + 2 * pad_mm, least_mm)
    return (round(cx - w / 2, 2), round(cy - h / 2, 2), round(w, 2), round(h, 2))


def _per_run(rv: Review, point: str) -> bool:
    t = parse_test(rv.owner[point].check)
    return t.what in ("ducts", "size_in", "cover_mm", "bends_deg", "spare_ducts")


def _notes_box(rv: Review, calibration, h: float, n: int):
    """The place of the ``n``-th general note: down the left of the plan, from its top."""
    from .calibrate import PT_MM

    pts = [calibration.to_page(p) for w in _routes(rv.site) for p in w.points]
    x = min(p[0] for p in pts) * PT_MM
    top = min((h - p[1]) * PT_MM for p in pts)
    return (round(x, 2), round(max(top - 60, 20) + 18 * n, 2))


def markup(
    pdf: bytes,
    rv: Review,
    calibration: "Calibration",
    page: int = 0,
    *,
    changes: Iterable[Change] = (),
    author: str = "ictdesign.dev review",
) -> bytes:
    """The sheet with the review's findings that aren't met marked up (red: an issue; blue:
    something to verify) and each ``Change`` written beside what it changes, in green.

    A finding about one place (a structure, a crossing, a utility too close) is a cloud over
    it; a finding about a run is a cloud over the run; one that every run shares (every run
    with too little cover) is one text box for them all, as a reviewer writes a general
    comment. Findings about the same place share a cloud. Each markup's text names the
    requirement, what was found and the requirement's summary.

    Parameters
    ----------
    pdf
        The civil sheet.
    rv
        The review.
    calibration
        The sheet's tie to the site grid.
    page
        The page, from 0.
    changes
        Changes to show (``Revision.changes``).
    author
        Who the markups are by.

    Returns
    -------
    bytes
        The marked-up PDF.
    """
    from ..markups.write import add_markup
    from .calibrate import PT_MM
    from .linework import page_size

    _, h = page_size(pdf, page)
    runs = {w.name for w in _routes(rv.site)}
    out = pdf
    general = 0

    def text_box(text: str, x: float, y: float, color: str, subject: str) -> bytes:
        lines = max(1, math.ceil(len(text) * 0.52 * 9 / ((110 / PT_MM) - 6)))
        return add_markup(
            out,
            page,
            kind="text",
            box_mm=(x, y, 110.0, (lines * 11 + 6) * PT_MM),
            text=text,
            author=author,
            subject=subject,
            color=color,
            wrap=True,
        )

    by_point: dict[tuple[str, str], list[Finding]] = {}
    for f in rv.issues:
        by_point.setdefault((f.point, f.outcome), []).append(f)
    clouds: dict[tuple, list[Finding]] = {}
    for (point, outcome), fs in by_point.items():
        p = rv.owner[point]
        verb = "verify" if outcome == "unknown" else "issue"
        if _per_run(rv, point) and {f.refs[0] for f in fs} >= runs and len(runs) > 1:
            x, y = _notes_box(rv, calibration, h, general)
            general += 1
            text = (f"{p.authority.title()} {p.point} ({verb}), every run: {fs[0].message} "
                    f"[{p.summary}]")  # fmt: skip
            out = text_box(text, x, y, "red" if outcome == "missed" else "blue",
                           f"Duct bank review: {point.split('/')[-1]}")  # fmt: skip
            continue
        for f in fs:
            if f.at:
                clouds.setdefault((f.at, outcome), []).append(f)
    for (at, outcome), fs in clouds.items():
        verb = "verify" if outcome == "unknown" else "issue"
        text = " ".join(f"{rv.owner[f.point].authority.title()} {f.point} ({verb}): {f.message}"
                        for f in fs)  # fmt: skip
        out = add_markup(out, page, kind="cloud", box_mm=_box(calibration, h, at), text=text,
                         author=author,
                         subject=f"Duct bank review: {fs[0].point.split('/')[-1]}",
                         color="red" if outcome == "missed" else "blue")  # fmt: skip
    by_change: dict[str, list[Change]] = {}
    for c in changes:
        by_change.setdefault(c.point, []).append(c)
    for point, cs in by_change.items():
        if _per_run(rv, point) and {c.refs[0] for c in cs} >= runs and len(runs) > 1:
            x, y = _notes_box(rv, calibration, h, general)
            general += 1
            msg = cs[0].message.split(": ", 1)[-1]
            out = text_box(f"Change, every run: {msg}", x, y, "green",
                           f"Duct bank change: {point.split('/')[-1]}")  # fmt: skip
            continue
        for c in cs:
            if c.at:
                x, y, w, _ = _box(calibration, h, c.at, least_mm=6.0)
                out = text_box(f"Change: {c.message}", x + w + 3, y, "green",
                               f"Duct bank change: {point.split('/')[-1]}")  # fmt: skip
    return out


FINDINGS_HEADER = ("Requirement", "Outcome", "Concerns", "Finding")


def findings_table(rv: Review, *, all_findings: bool = False) -> list[tuple[str, str, str, str]]:
    """The review's findings as rows: requirement, outcome, what it concerns and the finding;
    only those not met unless ``all_findings``.

    Parameters
    ----------
    rv
        The review.
    all_findings
        Whether to list the findings that are met too.

    Returns
    -------
    list[tuple[str, str, str, str]]
        The rows, in requirement order.
    """
    rows = rv.findings if all_findings else rv.issues
    return [(f.point, f.outcome, ", ".join(f.refs), f.message) for f in rows]
