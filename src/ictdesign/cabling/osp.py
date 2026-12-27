"""Outside plant cable (#670, phase 3): the constructions of fiber and copper cable placed in
duct, lashed to strand, self-supporting on poles, buried or blown into microduct, and cables
placed through a site's pathways with their slack, reels and splice closures.

``data/osp_cables.toml`` lists typical constructions (``osp_cables``): loose tube and ribbon,
armored and direct buried, ADSS and figure-8, micro cable, flat drop and filled copper. Each
row says where it may go (``placements``: ``duct``, ``microduct``, ``lashed``,
``self-support``, ``buried``), its installation and long-term tension and bend radius limits,
whether it is armored, all-dielectric (so a buried run needs a tracer wire) or filled, and for a
self-supporting cable the longest span it is typically rated for. The values are typical of the
construction across makers' data sheets, not a product: check the data sheet of the cable you
buy (needs validation). ``cabling.constructions`` has makers' fiber cables by count, with their
published diameters and cross-sections.

``OspCable.line`` turns a type into a ``cabling.cables.CableLine``, so it can be pulled
(``pathways.underground.pull_cables``), lashed to a span (``pathways.aerial.Span.cables``) or
filled into a duct like any other cable. ``check_placement`` says whether a cable may go where
a design puts it.

>>> lt = osp_cable("loose-tube-144")
>>> lt.fibers, lt.od_mm, lt.placements
(144, 13.5, ('duct', 'lashed'))
>>> [c.slug for c in osp_cables(placement="self-support")]
['adss-144', 'figure-8-96', 'drop-flat-12']
>>> line = lt.line(2)
>>> line.count, line.od_mm, line.max_tension_n, line.min_bend_radius_mm
(2, 13.5, 2700.0, 270.0)
>>> check_placement("loose-tube-144", "buried")
['Loose tube, single jacket, all-dielectric, 144F may go in duct or lashed, not buried.']
>>> check_placement("adss-144", "self-support", span_m=180)
['ADSS, all-dielectric self-supporting, 144F spans 180 m; its type is typically rated for 150 m.']

**Placing a cable.** A ``Placement`` runs a cable through site pathways in order (duct routes
of ``pathways.underground``, spans of ``pathways.aerial``), kept in ``spaces.site.Site.cables``:
``segments`` says where each pathway starts and ends and how the cable goes there (in duct or
microduct, lashed or self-supporting). ``Slack`` is stored on the way: a coil in a hand hole
or on a pole, a snowshoe on the strand beside a pole, or closure slack, each at least twice the
cable's long-term bend radius across and small enough for its structure. ``marks`` gives the
sequential length marking at each structure and ``length_m`` the whole cable. With a
``reel_m``, ``reels`` cuts the cable at splice closures (``Closure``, in ``Site.closures``) so
no reel runs longer; each break splices every fiber of the cable in that closure, which
``check`` holds to its trays and entries, as it holds the closure's size to its hand hole's.

>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus", structures=[
...     Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway"),
...     Structure("HH-2", 300000, 0, "handhole-30x48x36-t22"),
...     Structure("HH-3", 700000, 0, "handhole-30x48x36-t22")],
...     poles=[Pole("P-1", 705000, 0, length_m=12.2), Pole("P-2", 750000, 0, length_m=12.2)])
>>> site.pathways += [
...     DuctRoute("D-1", ((0, 0), (300000, 0)), a="MH-1", b="HH-2", elevation_mm=-610),
...     DuctRoute("D-2", ((300000, 0), (700000, 0)), a="HH-2", b="HH-3", elevation_mm=-610),
...     DuctRoute("D-3", ((700000, 0), (705000, 0)), a="HH-3", b="P-1", elevation_mm=-610),
...     Span("S-1", ((705000, 0), (750000, 0)), a="P-1", b="P-2")]
>>> f = Placement("F-101", "loose-tube-144", ("D-1", "D-2", "D-3", "S-1"), reel_m=600,
...               slack=(Slack("HH-2", 15), Slack("HH-3", 15, "closure"),
...                      Slack("P-2", 30, "snowshoe")))
>>> site.cables.append(f)
>>> site.closures.append(Closure("SC-1", "HH-2"))
>>> [(s.start, s.end, s.placement) for s in segments(site, f)]  # doctest: +NORMALIZE_WHITESPACE
[('MH-1', 'HH-2', 'duct'), ('HH-2', 'HH-3', 'duct'), ('HH-3', 'P-1', 'duct'),
 ('P-1', 'P-2', 'lashed')]
>>> length_m(site, f), [(r.a, r.b, r.length_m) for r in reels(site, f)]
(810.0, [('MH-1', 'HH-2', 315.0), ('HH-2', 'P-2', 495.0)])
>>> splices(site, site.closures[0]), site.check()
(144, [])
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .cables import CableLine

if TYPE_CHECKING:
    from ..spaces.site import Site
    from .splices import SplicePlan

__all__ = ["CONSTRUCTIONS", "PLACEMENTS", "OspCableError", "OspCable", "osp_cables",
           "osp_cable", "check_placement", "SLACK_KINDS", "Slack", "Closure", "Placement",
           "Segment", "segments", "Mark", "marks", "length_m", "Reel", "reels", "splices",
           "splice_plan", "Problem", "check", "SCHEDULE_HEADER", "schedule"]  # fmt: skip

CONSTRUCTIONS = ("loose-tube", "ribbon", "armored", "direct-buried", "adss", "figure-8",
                 "micro", "drop", "filled-copper")  # fmt: skip
PLACEMENTS = ("duct", "microduct", "lashed", "self-support", "buried")


class OspCableError(ICTDesignError):
    """An outside plant cable type that is not there, or a placement it can't take."""


@dataclass(frozen=True, slots=True)
class OspCable:
    """An outside plant cable type: its ``construction``, fiber or pair count, outside
    diameter, weight, installation and long-term limits (None: not given), where it may go
    (``placements``), whether it is ``armored``, ``dielectric`` and ``filled``, and for a
    self-supporting cable its typical longest span (``max_span_m``)."""

    slug: str
    label: str
    construction: str
    fibers: int
    pairs: int
    od_mm: float
    weight_kg_per_m: float
    max_tension_n: float | None
    long_term_tension_n: float | None
    min_bend_radius_mm: float | None
    long_term_bend_radius_mm: float | None
    placements: tuple[str, ...]
    armored: bool
    dielectric: bool
    filled: bool
    max_span_m: float | None
    source: str

    def line(self, count: int = 1, *, label: str | None = None) -> CableLine:
        """``count`` cables of this type, as a ``cabling.cables.CableLine``.

        Parameters
        ----------
        count
            How many.
        label
            A label for reports; None for the type's.

        Returns
        -------
        CableLine
            The cables.
        """
        return CableLine.custom(self.od_mm, count, weight_kg_per_m=self.weight_kg_per_m,
                                max_tension_n=self.max_tension_n,
                                label=self.label if label is None else label,
                                min_bend_radius_mm=self.min_bend_radius_mm)  # fmt: skip


def _optional(row: dict, key: str) -> float | None:
    v = row.get(key)
    return None if v is None else float(v)


@cache
def _types() -> dict[str, OspCable]:
    out = {}
    for r in data.rows("osp_cables", "cable"):
        if r["construction"] not in CONSTRUCTIONS:
            raise data.DataError(f"osp_cables {r['slug']}: unknown construction "
                                 f"{r['construction']!r}.")  # fmt: skip
        bad = [p for p in r["placements"] if p not in PLACEMENTS]
        if bad:
            raise data.DataError(f"osp_cables {r['slug']}: unknown placements {bad}.")
        out[r["slug"]] = OspCable(
            r["slug"], r["label"], r["construction"], r.get("fibers", 0), r.get("pairs", 0),
            float(r["od_mm"]), float(r["weight_kg_per_m"]), _optional(r, "max_tension_n"),
            _optional(r, "long_term_tension_n"), _optional(r, "min_bend_radius_mm"),
            _optional(r, "long_term_bend_radius_mm"), tuple(r["placements"]), r["armored"],
            r["dielectric"], r["filled"], _optional(r, "max_span_m"), r["source"],
        )  # fmt: skip
    return out


def osp_cables(*, placement: str | None = None,
               construction: str | None = None) -> tuple[OspCable, ...]:  # fmt: skip
    """The outside plant cable types of ``data/osp_cables.toml``.

    Parameters
    ----------
    placement
        Only the types that may go there (one of ``PLACEMENTS``); None for all.
    construction
        Only the types of this construction (one of ``CONSTRUCTIONS``); None for all.

    Returns
    -------
    tuple[OspCable, ...]
        The types, in file order.

    Raises
    ------
    OspCableError
        The placement or construction is not one the library knows.
    """
    if placement is not None and placement not in PLACEMENTS:
        raise OspCableError(f"Unknown placement {placement!r}; one of {', '.join(PLACEMENTS)}.")
    if construction is not None and construction not in CONSTRUCTIONS:
        raise OspCableError(f"Unknown construction {construction!r}; one of "
                            f"{', '.join(CONSTRUCTIONS)}.")  # fmt: skip
    return tuple(c for c in _types().values()
                 if (placement is None or placement in c.placements)
                 and (construction is None or c.construction == construction))  # fmt: skip


def osp_cable(slug: str) -> OspCable:
    """An outside plant cable type by its slug.

    Parameters
    ----------
    slug
        A row of ``data/osp_cables.toml``, such as ``loose-tube-144`` or ``adss-144``.

    Returns
    -------
    OspCable
        The type.

    Raises
    ------
    OspCableError
        There is no such type.
    """
    try:
        return _types()[slug]
    except KeyError:
        raise OspCableError(f"Unknown OSP cable type {slug!r}; one of "
                            f"{', '.join(_types())}.") from None  # fmt: skip


def check_placement(slug: str, placement: str, *, span_m: float | None = None) -> list[str]:
    """What is wrong with putting a cable type somewhere: a placement it can't take, and a
    self-supporting span longer than it is typically rated for.

    Parameters
    ----------
    slug
        The cable type.
    placement
        One of ``PLACEMENTS``.
    span_m
        For ``self-support``, the longest span it hangs in; None not to check it.

    Returns
    -------
    list[str]
        The messages; empty when it fits.

    Raises
    ------
    OspCableError
        The type or the placement is not one the library knows.
    """
    c = osp_cable(slug)
    if placement not in PLACEMENTS:
        raise OspCableError(f"Unknown placement {placement!r}; one of {', '.join(PLACEMENTS)}.")
    out = []
    if placement not in c.placements:
        where = " or ".join(_words(p) for p in c.placements)
        out.append(f"{c.label} may go {where}, not {_words(placement)}.")
    elif (placement == "self-support" and span_m is not None and c.max_span_m is not None
          and span_m > c.max_span_m + EPS):  # fmt: skip
        out.append(f"{c.label} spans {span_m:g} m; its type is typically rated for "
                   f"{c.max_span_m:g} m.")  # fmt: skip
    return out


def _words(placement: str) -> str:
    return {"duct": "in duct", "microduct": "in microduct", "lashed": "lashed",
            "self-support": "self-supporting", "buried": "buried"}[placement]  # fmt: skip


SLACK_KINDS = ("coil", "snowshoe", "closure")


@dataclass(frozen=True, slots=True)
class Slack:
    """Slack stored on a placed cable: ``length_m`` of it at ``at`` (a structure or pole tag on
    its way), as a ``kind`` of ``SLACK_KINDS``: a ``coil`` in a hand hole or maintenance hole
    or on a pole, a ``snowshoe`` on the strand beside a pole, or ``closure`` slack for splicing.
    ``coil_diameter_mm`` is the coil's (None: twice the cable's long-term bend radius)."""

    at: str
    length_m: float
    kind: str = "coil"
    coil_diameter_mm: float | None = None

    def __post_init__(self):
        if self.kind not in SLACK_KINDS:
            raise OspCableError(f"Slack kind is one of {', '.join(SLACK_KINDS)}, "
                                f"not {self.kind!r}.")  # fmt: skip
        if self.length_m <= 0:
            raise OspCableError(f"Slack at {self.at} must be longer than 0 m.")


@dataclass(frozen=True, slots=True)
class Closure:
    """A splice closure placed at a structure or pole (``at``): its ``tag``, its ``type`` (a
    ``splice-closure`` row of ``data/enclosures.toml``) and splices made in it beyond the
    reel breaks of the cables placed through it (``splices``)."""

    tag: str
    at: str
    type: str = "dome-closure-144"
    splices: int = 0

    def __post_init__(self):
        from .enclosures import enclosure_type

        if enclosure_type(self.type).kind != "splice-closure":
            raise OspCableError(f"Closure {self.tag}: {self.type} is not a splice closure.")


@dataclass(frozen=True, slots=True)
class Mark:
    """Where a placed cable passes a structure or pole (``at``): its sequential length marking
    as it arrives (``arrive_m``) and as it leaves, past the slack stored there (``leave_m``)."""

    at: str
    arrive_m: float
    leave_m: float


@dataclass(frozen=True, slots=True)
class Placement:
    """An outside plant cable placed on the site: its ``name``, its ``cable`` type (a row of
    ``osp_cables``), the site pathways it runs through in order (``path``: duct routes and
    spans), the structure or pole it starts at (``a``; empty: worked out from the path), the
    ``slack`` stored on it, the longest length a reel holds (``reel_m``; None: one reel) and
    its sequential length marking where it starts (``start_m``).

    A cable whose pathways aren't on the site, such as one read from an inventory that records
    only lengths, gives its ``stations`` instead of a ``path``: the places it passes in order,
    each with the sheath marks it was measured at (`Mark`). Then `marks` returns them as given,
    `segments` gives no pathways, `length_m` and `reels` follow the marks, and slack lies
    between each station's two marks. `from_length` makes one from a single length.

    Examples
    --------
    >>> p = Placement("F-9", "loose-tube-72", (), stations=(
    ...     Mark("HQ", 1000.0, 1000.0), Mark("HH-4", 1180.0, 1195.0), Mark("Lab", 1240.0, 1240.0)))
    >>> marks(None, p)[1], length_m(None, p)
    (Mark(at='HH-4', arrive_m=1180.0, leave_m=1195.0), 240.0)
    >>> Placement.from_length("F-10", "loose-tube-72", "HQ", "Lab", 312.5).stations
    (Mark(at='HQ', arrive_m=0.0, leave_m=0.0), Mark(at='Lab', arrive_m=312.5, leave_m=312.5))
    """

    name: str
    cable: str
    path: tuple[str, ...]
    a: str = ""
    slack: tuple[Slack, ...] = ()
    reel_m: float | None = None
    start_m: float = 0.0
    stations: tuple[Mark, ...] = ()

    def __post_init__(self):
        osp_cable(self.cable)
        if self.reel_m is not None and self.reel_m <= 0:
            raise OspCableError(f"{self.name}: reel_m must be more than 0 m.")
        if not self.stations:
            if not self.path:
                raise OspCableError(f"{self.name}: a placement runs through at least one "
                                    "pathway, or gives its stations.")  # fmt: skip
            return
        if self.path or self.slack or self.a:
            raise OspCableError(f"{self.name}: a placement measured at its stations has no path, "
                                "start or slack; its slack lies between a station's two "
                                "marks.")  # fmt: skip
        if len(self.stations) < 2:
            raise OspCableError(f"{self.name}: give at least two stations, its two ends.")
        at = self.stations[0].arrive_m
        for m in self.stations:
            if m.arrive_m + EPS < at or m.leave_m + EPS < m.arrive_m:
                raise OspCableError(f"{self.name}: its marks must count up along the cable; "
                                    f"at {m.at} they run {m.arrive_m:g} to {m.leave_m:g} m "
                                    f"after {at:g} m.")  # fmt: skip
            at = m.leave_m
        for one, two in pairwise(self.stations):
            if one.at == two.at:
                raise OspCableError(f"{self.name}: {one.at} is given twice in a row.")

    @classmethod
    def from_length(
        cls,
        name: str,
        cable: str,
        a: str,
        b: str,
        length_m: float,
        *,
        start_m: float = 0.0,
        reel_m: float | None = None,
    ) -> Placement:
        """A placement known only by its ends and its length: two stations, ``a`` at
        ``start_m`` and ``b`` ``length_m`` on."""
        if length_m <= 0:
            raise OspCableError(f"{name}: a cable is longer than 0 m.")
        end = round(start_m + length_m, 3)
        return cls(name, cable, (), reel_m=reel_m,
                   stations=(Mark(a, start_m, start_m), Mark(b, end, end)))  # fmt: skip

    @property
    def type(self) -> OspCable:
        """Its cable type."""
        return osp_cable(self.cable)


@dataclass(frozen=True, slots=True)
class Segment:
    """One pathway of a placement: from structure ``start`` to ``end``, ``length_m`` long, as
    ``placement`` (one of ``PLACEMENTS``)."""

    pathway: str
    start: str
    end: str
    length_m: float
    placement: str


def _pathways(site) -> dict:
    return {w.name: w for w in site.pathways}


def _mode(w, c: OspCable) -> str:
    if getattr(w, "kind", "") == "aerial":
        return "self-support" if "lashed" not in c.placements else "lashed"
    return "microduct" if c.construction == "micro" else "duct"


def segments(site: Site, placement: Placement) -> list[Segment]:
    """The placement's pathways in order, each from the structure it enters to the one it
    leaves.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placement
        The placement.

    Returns
    -------
    list[Segment]
        One per pathway.

    Raises
    ------
    OspCableError
        A pathway is not on the site, or does not start where the one before it ends.
    """
    if placement.stations:
        return []
    ways = _pathways(site)
    missing = [n for n in placement.path if n not in ways]
    if missing:
        raise OspCableError(f"{placement.name}: {', '.join(missing)} is not a pathway on the site.")
    route = [ways[n] for n in placement.path]
    first = route[0]
    if placement.a:
        here = placement.a
    elif len(route) > 1 and first.a in (route[1].a, route[1].b):
        here = first.b
    else:
        here = first.a
    out = []
    c = placement.type
    for w in route:
        if here == w.a:
            there = w.b
        elif here == w.b:
            there = w.a
        else:
            raise OspCableError(f"{placement.name}: {w.name} runs {w.a} to {w.b}, not from "
                                f"{here}.")  # fmt: skip
        out.append(Segment(w.name, here, there, w.length_m, _mode(w, c)))
        here = there
    return out


def marks(site: Site, placement: Placement) -> list[Mark]:
    """The placement's sequential length markings at each structure on its way, from
    ``start_m`` at its start; slack stored at a structure lies between its two marks.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placement
        The placement.

    Returns
    -------
    list[Mark]
        One per structure, in order.
    """
    if placement.stations:
        return list(placement.stations)
    segs = segments(site, placement)
    stops = [segs[0].start, *(s.end for s in segs)]
    runs = [0.0, *(s.length_m for s in segs)]
    out, at = [], placement.start_m
    for tag, run in zip(stops, runs, strict=True):
        at += run
        stored = sum(s.length_m for s in placement.slack if s.at == tag)
        out.append(Mark(tag, round(at, 3), round(at + stored, 3)))
        at += stored
    return out


def length_m(site: Site, placement: Placement) -> float:
    """The placement's whole cable length: its pathways and the slack stored on it.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placement
        The placement.

    Returns
    -------
    float
        The length, m.
    """
    m = marks(site, placement)
    return round(m[-1].leave_m - m[0].arrive_m, 3)


@dataclass(frozen=True, slots=True)
class Reel:
    """A reel of a placed cable: from structure ``a`` to ``b``, ``length_m`` long."""

    cable: str
    index: int
    a: str
    b: str
    length_m: float


def _closures_at(site, tag: str) -> list[Closure]:
    return [c for c in getattr(site, "closures", ()) if c.at == tag]


def reels(site: Site, placement: Placement) -> list[Reel]:
    """The placement cut into reels no longer than ``reel_m``: each reel runs on until the
    next structure would take it past ``reel_m``, and breaks at the last structure before
    that with a splice closure. Slack stored at a break goes with the reel that ends there.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placement
        The placement.

    Returns
    -------
    list[Reel]
        The reels, in order; a reel past ``reel_m`` is one with no closure to break at
        (``check`` reports it).
    """
    ms = marks(site, placement)
    if placement.reel_m is None:
        return [Reel(placement.name, 1, ms[0].at, ms[-1].at, length_m(site, placement))]
    limit = placement.reel_m + EPS
    out: list[Reel] = []
    start, begin = 0, ms[0].arrive_m
    candidate = None
    for i in range(1, len(ms)):
        if ms[i].leave_m - begin > limit and candidate is not None:
            out.append(Reel(placement.name, len(out) + 1, ms[start].at, ms[candidate].at,
                            round(ms[candidate].leave_m - begin, 3)))  # fmt: skip
            start, begin, candidate = candidate, ms[candidate].leave_m, None
        if i < len(ms) - 1 and _closures_at(site, ms[i].at):
            candidate = i
    out.append(Reel(placement.name, len(out) + 1, ms[start].at, ms[-1].at,
                    round(ms[-1].leave_m - begin, 3)))  # fmt: skip
    return out


def splices(site: Site, closure: Closure) -> int:
    """The splices in a closure: every fiber of each placed cable whose reels break there,
    and the closure's own ``splices``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    closure
        The closure.

    Returns
    -------
    int
        The splices.
    """
    n = closure.splices
    for p in getattr(site, "cables", ()):
        breaks = [r.b for r in reels(site, p)[:-1]]
        n += breaks.count(closure.at) * p.type.fibers
    return n


def splice_plan(site: Site, closure: Closure) -> SplicePlan:
    """The closure's splice plan as the site gives it: each placed fiber cable whose reels
    break at the closure, the reel arriving on the A side and the next reel on the B side,
    spliced straight through fiber for fiber; and each fiber cable that starts or ends there,
    on the B or A side, with no splices yet. A cable that only passes through (expressed,
    not cut) is left out. Splices fill the closure type's trays in order.

    A reel is named ``<cable> reel <n>`` when its cable has more than one; a cable on one
    reel keeps its name. Fibers are taken in tubes of 12.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    closure
        The closure.

    Returns
    -------
    SplicePlan
        The plan, to change and check with ``cabling.splices``.
    """
    from .enclosures import enclosure_type
    from .splices import FiberCable, SplicePlan

    t = enclosure_type(closure.type)
    plan = SplicePlan(
        [], [], tray_capacity=t.splices_per_tray, name=f"{closure.tag} at {closure.at}"
    )

    for p in getattr(site, "cables", ()):
        fibers = p.type.fibers
        if not fibers:
            continue
        rs = reels(site, p)

        def name(r: Reel, many: bool = len(rs) > 1, cable: str = p.name) -> str:
            return f"{cable} reel {r.index}" if many else cable

        for r, after in pairwise(rs):
            if r.b == closure.at:
                a, b = FiberCable(name(r), fibers), FiberCable(name(after), fibers)
                plan.a.append(a)
                plan.b.append(b)
                plan.join(a, 1, b, 1, count=fibers)
        if rs[0].a == closure.at:
            plan.b.append(FiberCable(name(rs[0]), fibers))
        elif rs[-1].b == closure.at:
            plan.a.append(FiberCable(name(rs[-1]), fibers))
    return plan


def _entries(site, closure: Closure) -> int:
    n = 0
    for p in getattr(site, "cables", ()):
        n += 2 * [r.b for r in reels(site, p)[:-1]].count(closure.at)
    return n


def _structure(site, tag: str):
    for s in site.structures:
        if s.tag == tag:
            return s
    return None


def _pole(site, tag: str):
    return next((p for p in site.poles if p.tag == tag), None)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the site's placed cables or closures: its ``kind`` (``path``,
    ``placement``, ``slack``, ``reel``, ``closure``, ``closure-fit``, ``splices``), a
    ``message`` and the names it concerns (``refs``)."""


def _check_placement(site, p: Placement) -> list[Problem]:
    out: list[Problem] = []
    try:
        segs = segments(site, p)
    except OspCableError as e:
        return [Problem("path", str(e), (p.name,))]
    if p.stations:
        return _check_stations(site, p)
    c = p.type
    ways = _pathways(site)
    for s in segs:
        span = ways[s.pathway].length_m if s.placement == "self-support" else None
        out += [Problem("placement", f"{p.name} through {s.pathway}: {m}", (p.name, s.pathway),
                        source=c.source) for m in check_placement(p.cable, s.placement,
                                                                  span_m=span)]  # fmt: skip
    stops = {segs[0].start, *(s.end for s in segs)}
    for sl in p.slack:
        if sl.at not in stops:
            out.append(Problem("slack", f"{p.name} stores slack at {sl.at}, which is not on its "
                               "way.", (p.name, sl.at)))  # fmt: skip
            continue
        if sl.kind == "snowshoe" and _pole(site, sl.at) is None:
            out.append(Problem("slack", f"{p.name}: a snowshoe hangs on strand beside a pole; "
                               f"{sl.at} is not a pole.", (p.name, sl.at)))  # fmt: skip
        bend = c.long_term_bend_radius_mm
        coil = sl.coil_diameter_mm or (2 * bend if bend else None)
        if coil is None:
            continue
        if bend and coil + EPS < 2 * bend:
            out.append(Problem("slack", f"{p.name}'s coil at {sl.at} is {coil:.0f} mm across; "
                               f"{c.label} needs at least {2 * bend:.0f} mm.", (p.name, sl.at),
                               source=c.source))  # fmt: skip
        st = _structure(site, sl.at)
        if st is not None:
            t = st.structure_type
            room = min(t.inside_length_mm, t.inside_width_mm)
            if coil > room + EPS:
                out.append(Problem("slack", f"{p.name}'s {coil:.0f} mm coil does not fit in "
                                   f"{sl.at}, {room:.0f} mm across inside.",
                                   (p.name, sl.at)))  # fmt: skip
    return out + _reel_problems(site, p)


def _reel_problems(site, p: Placement) -> list[Problem]:
    return [Problem("reel", f"{p.name} reel {r.index} ({r.a} to {r.b}) is {r.length_m:.0f} m, "
                    f"longer than its {p.reel_m:g} m reel, with no splice closure on the way to "
                    "break it at. Place a closure.", (p.name, r.a, r.b))
            for r in reels(site, p)
            if p.reel_m is not None and r.length_m > p.reel_m + EPS]  # fmt: skip


def _check_stations(site, p: Placement) -> list[Problem]:
    places = {s.tag for s in site.structures} | {q.tag for q in site.poles}
    places |= {b.name for b in site.buildings} | {s.name for s in site.spaces}
    places |= set(site.rooms())
    out = [Problem("path", f"{p.name} is measured at {m.at}, which is not on the site.",
                   (p.name, m.at)) for m in p.stations if m.at not in places]  # fmt: skip
    return out + _reel_problems(site, p)


def check(site: Site) -> list[Problem]:
    """What is wrong with the site's placed cables (``Site.cables``) and splice closures
    (``Site.closures``): a path that does not join up, a cable through a pathway it can't
    take, slack off its way or coiled too tight or too large for its structure, a reel too long
    with nowhere to break it, a closure at a structure the site doesn't have or that it does
    not fit in, and a closure with more splices or cables than it holds.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .enclosures import enclosure_type

    out: list[Problem] = []
    for p in getattr(site, "cables", ()):
        out += _check_placement(site, p)
    if any(p.kind == "path" for p in out):
        return out
    for cl in getattr(site, "closures", ()):
        t = enclosure_type(cl.type)
        st, pole = _structure(site, cl.at), _pole(site, cl.at)
        if st is None and pole is None:
            out.append(Problem("closure", f"Closure {cl.tag} is at {cl.at}, which is not a "
                               "structure or pole on the site.", (cl.tag, cl.at)))  # fmt: skip
            continue
        if st is not None and t.length_mm:
            it = st.structure_type
            long_side = max(it.inside_length_mm, it.inside_width_mm)
            short_side = min(it.inside_length_mm, it.inside_width_mm)
            if t.length_mm > long_side + EPS or t.width_mm > short_side + EPS:
                out.append(Problem("closure-fit", f"Closure {cl.tag} ({t.length_mm:.0f} x "
                                   f"{t.width_mm:.0f} mm) does not fit in {cl.at}, "
                                   f"{it.inside_length_mm:.0f} x {it.inside_width_mm:.0f} mm "
                                   "inside.", (cl.tag, cl.at), source=t.source))  # fmt: skip
        n, holds = splices(site, cl), t.trays * t.splices_per_tray
        if n > holds:
            out.append(Problem("splices", f"Closure {cl.tag} has {n} splices; a {t.name.lower()} "
                               f"holds {holds}.", (cl.tag,), source=t.source))  # fmt: skip
        e = _entries(site, cl)
        if e > t.cable_entries:
            out.append(Problem("splices", f"Closure {cl.tag} takes {e} cable ends; it has "
                               f"{t.cable_entries} entries.", (cl.tag,),
                               source=t.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Cable", "Type", "Count", "From", "To", "Route", "Length (m)", "Slack (m)",
                   "Reels", "Marks (m)")  # fmt: skip


def schedule(site: Site) -> list[tuple]:
    """The outside plant cable schedule: a row for each placed cable, with the columns of
    ``SCHEDULE_HEADER``; ``Reels`` lists each reel's length, ``Marks`` the sequential marking
    at its two ends.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    rows = []
    for p in getattr(site, "cables", ()):
        c, ms = p.type, marks(site, p)
        count = f"{c.fibers}F" if c.fibers else f"{c.pairs} pr"
        slack = sum(m.leave_m - m.arrive_m for m in ms)
        rs = " + ".join(f"{r.length_m:.0f}" for r in reels(site, p))
        route = ", ".join(p.path) or "measured: " + " – ".join(m.at for m in ms)
        rows.append((p.name, c.label, count, ms[0].at, ms[-1].at, route,
                     f"{length_m(site, p):.1f}", f"{slack:.1f}", rs,
                     f"{ms[0].arrive_m:.0f} to {ms[-1].leave_m:.0f}"))  # fmt: skip
    return rows
