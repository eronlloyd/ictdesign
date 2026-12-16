"""Aerial outside plant (#670, phase 2): spans of messenger strand between poles, the cables
lashed to them, and the strand's sag and tension under ice, wind and temperature.

A ``Span`` is a length of strand from pole ``a`` to pole ``b`` (``pathways.structures.Pole``),
kept in ``spaces.site.Site.pathways`` with the duct routes, so ``pathways.systems`` groups spans
into named pole lines as it groups ducts. Its ``strand`` is a row of ``data/strand.toml`` (6M,
10M, 16M, 25M) and its ``cables`` are lashed to it (``cabling.cables.CableLine``). The strand,
its cables and any ice on them make a **bundle**: its weight is theirs, and its diameter, which
the wind and ice act on, is the strand's plus every cable's side by side (a conservative
projected area; give ``bundle_mm`` to use your own).

**Sag and tension.** Spans strung together between two dead ends share one tension: each has
the sag of the **ruling span**, ``sqrt(sum(L³) / sum(L))``, of its ``section``. The bare strand
is first sagged as ``data/aerial_loading.toml``'s stringing row says (1 % of the ruling span at
60 °F by default), then the cables are lashed and the loading case applied: ice, wind and the
loading's temperature. ``sag_tension`` solves the change of state between them, with the
parabolic length of a span, ``S = L + w²L³ / (24 H²)``, stretched by temperature and by
tension:

    S(H2, w2) = S(H1, w1) · (1 + α (t2 − t1) + (H2 − H1) / (E A))

where ``w`` is the bundle's weight per meter (iced, with the wind across it and the loading's
constant added), ``H`` the horizontal tension, ``α`` the strand's thermal expansion and ``EA``
its stiffness. The sag of a span ``L`` long at tension ``H`` is ``w L² / (8 H)``.

``check`` holds each section's loaded tension to the limit row (60 % of the strand's rated
breaking strength, NESC Rule 261 as specifications restate it). The loading districts are
NESC Rule 250B as USDA RUS bulletins restate it. All rows need validation, and the NESC rows
the licensing check of #670.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.structures import Pole
>>> from ictdesign.spaces.site import Site
>>> from ictdesign.units import ft_to_m
>>> site = Site("Campus", poles=[Pole(f"P-{i}", i * 45000, 0, length_m=ft_to_m(40))
...                              for i in range(4)])
>>> fiber = CableLine.of("fiber-osp", 1)
>>> site.pathways += [Span(f"S-{i}", ((i * 45000, 0), ((i + 1) * 45000, 0)), a=f"P-{i}",
...                        b=f"P-{i + 1}", cables=(fiber,), section="A") for i in range(3)]
>>> st = sag_tension("6m", 45, cables=(fiber,))
>>> round(st.stringing_n), round(st.loaded.tension_n), round(st.loaded.fraction, 2)
(993, 5745, 0.22)
>>> round(st.loaded.sag_m(45), 2)
0.87
>>> check(site)
[]
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..units import (
    STANDARD_GRAVITY,
    f_to_c,
    in_to_mm,
    lb_per_ft_to_kg_per_m,
    lbf_to_n,
    psf_to_pa,
    psi_to_mpa,
)

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..spaces.site import Site

__all__ = ["AerialError", "Strand", "strands", "strand", "Loading", "loadings", "loading",
           "Limit", "limit", "Stringing", "stringing", "Span", "ruling_span_m", "sections",
           "bundle", "Bundle", "State", "SagTension", "sag_tension",
           "Problem", "check", "SCHEDULE_HEADER", "schedule", "schedule_csv"]  # fmt: skip

_KG_PER_M3_PER_LB_PER_FT3 = 16.018463  # 1 lb/ft³ in kg/m³


class AerialError(ICTDesignError):
    """A span, strand or loading the library can't take."""


@dataclass(frozen=True, slots=True)
class Strand:
    """A messenger strand of ``data/strand.toml``: its diameter, weight, rated breaking
    strength, metal area, modulus of elasticity and coefficient of thermal expansion."""

    slug: str
    label: str
    diameter_mm: float
    weight_kg_per_m: float
    breaking_n: float
    area_mm2: float
    modulus_n_per_mm2: float
    thermal_per_c: float
    source: str

    @property
    def stiffness_n(self) -> float:
        """Its axial stiffness, E A, in N."""
        return self.modulus_n_per_mm2 * self.area_mm2


@cache
def _strands() -> dict[str, Strand]:
    out = {}
    for r in data.rows("strand", "strand"):
        out[r["slug"]] = Strand(r["slug"], r["label"], in_to_mm(r["diameter_in"]),
                                lb_per_ft_to_kg_per_m(r["weight_lb_per_ft"]),
                                lbf_to_n(r["breaking_lbf"]), in_to_mm(1) ** 2 * r["area_in2"],
                                psi_to_mpa(r["modulus_psi"]), r["thermal_per_f"] * 9 / 5,
                                r["source"])  # fmt: skip
    return out


def strands() -> tuple[Strand, ...]:
    """The strand sizes, lightest first.

    Returns
    -------
    tuple[Strand, ...]
        The strands.
    """
    return tuple(_strands().values())


def strand(slug: str) -> Strand:
    """The strand of a slug.

    Parameters
    ----------
    slug
        ``6m``, ``10m``, ``16m`` or ``25m``.

    Returns
    -------
    Strand
        The strand.

    Raises
    ------
    AerialError
        There is no such strand.
    """
    try:
        return _strands()[slug]
    except KeyError:
        raise AerialError(f"Unknown strand {slug!r}; one of {', '.join(_strands())}.") from None


@dataclass(frozen=True, slots=True)
class Loading:
    """A loading case: radial ``ice_mm``, ``wind_pa`` on the iced projected area, the
    temperature, the constant added to the loaded weight and the ice's density."""

    slug: str
    label: str
    ice_mm: float
    wind_pa: float
    temperature_c: float
    constant_n_per_m: float
    ice_kg_per_m3: float
    source: str


@cache
def _loadings() -> dict[str, Loading]:
    n_per_m = lbf_to_n(1) / 0.3048
    return {r["slug"]: Loading(r["slug"], r["label"], in_to_mm(r["ice_in"]),
                               psf_to_pa(r["wind_psf"]), f_to_c(r["temperature_f"]),
                               r["constant_lb_per_ft"] * n_per_m,
                               r.get("ice_density_lb_per_ft3", 57) * _KG_PER_M3_PER_LB_PER_FT3,
                               r["source"])
            for r in data.rows("aerial_loading", "loading")}  # fmt: skip


def loadings() -> tuple[Loading, ...]:
    """The loading cases, in file order.

    Returns
    -------
    tuple[Loading, ...]
        The cases.
    """
    return tuple(_loadings().values())


def loading(slug: str) -> Loading:
    """The loading case of a slug.

    Parameters
    ----------
    slug
        ``heavy``, ``medium`` or ``light``.

    Returns
    -------
    Loading
        The case.

    Raises
    ------
    AerialError
        There is no such case.
    """
    try:
        return _loadings()[slug]
    except KeyError:
        known = ", ".join(_loadings())
        raise AerialError(f"Unknown loading {slug!r}; one of {known}.") from None


@dataclass(frozen=True, slots=True)
class Limit:
    """The most a strand may be loaded, as a fraction of its rated breaking strength."""

    slug: str
    label: str
    max_fraction: float
    source: str


@cache
def limit(slug: str = "nesc-messenger") -> Limit:
    """A tension limit of ``data/aerial_loading.toml``.

    Parameters
    ----------
    slug
        The limit's slug.

    Returns
    -------
    Limit
        The limit.

    Raises
    ------
    AerialError
        There is no such limit.
    """
    for r in data.rows("aerial_loading", "limit"):
        if r["slug"] == slug:
            return Limit(r["slug"], r["label"], r["max_fraction"], r["source"])
    raise AerialError(f"Unknown tension limit {slug!r}.")


@dataclass(frozen=True, slots=True)
class Stringing:
    """How a bare strand is first tensioned: ``sag_pct`` of the span at ``temperature_c``."""

    slug: str
    label: str
    sag_pct: float
    temperature_c: float
    source: str


@cache
def stringing(slug: str = "one-percent") -> Stringing:
    """A stringing row of ``data/aerial_loading.toml``.

    Parameters
    ----------
    slug
        The row's slug.

    Returns
    -------
    Stringing
        The row.

    Raises
    ------
    AerialError
        There is no such row.
    """
    for r in data.rows("aerial_loading", "stringing"):
        if r["slug"] == slug:
            return Stringing(r["slug"], r["label"], r["sag_pct"], f_to_c(r["temperature_f"]),
                             r["source"])  # fmt: skip
    raise AerialError(f"Unknown stringing {slug!r}.")


@dataclass(frozen=True, slots=True)
class Bundle:
    """A strand with its lashed cables: their weight per meter (``weight_n_per_m``, bare) and
    the diameter the wind and ice act on (``diameter_mm``)."""

    weight_n_per_m: float
    diameter_mm: float

    def loaded_n_per_m(self, case: Loading) -> float:
        """The bundle's weight per meter under a loading case: iced, with the wind across it
        and the case's constant added.

        Parameters
        ----------
        case
            The loading case.

        Returns
        -------
        float
            The loaded weight, N/m.
        """
        d, t = self.diameter_mm / 1000, case.ice_mm / 1000
        ice = math.pi / 4 * ((d + 2 * t) ** 2 - d**2) * case.ice_kg_per_m3 * STANDARD_GRAVITY
        wind = case.wind_pa * (d + 2 * t)
        return math.hypot(self.weight_n_per_m + ice, wind) + case.constant_n_per_m


def bundle(strand_slug: str, cables: Sequence[CableLine] = (), *,
           bundle_mm: float | None = None) -> Bundle:  # fmt: skip
    """The bundle of a strand and the cables lashed to it.

    Parameters
    ----------
    strand_slug
        The strand.
    cables
        The cables lashed to it; each needs a weight.
    bundle_mm
        The diameter the wind and ice act on; None for the strand's plus every cable's.

    Returns
    -------
    Bundle
        The bundle.

    Raises
    ------
    AerialError
        A cable has no weight.
    """
    s = strand(strand_slug)
    kg = s.weight_kg_per_m
    for c in cables:
        if c.weight_kg_per_m is None:
            raise AerialError(f"{c.label} has no weight per meter; give it one to lash it.")
        kg += c.weight_kg_per_m * c.count
    d = bundle_mm if bundle_mm is not None else s.diameter_mm + sum(c.od_mm * c.count
                                                                    for c in cables)  # fmt: skip
    return Bundle(kg * STANDARD_GRAVITY, d)


@dataclass(frozen=True, slots=True)
class State:
    """A strand's state: at ``temperature_c``, carrying ``weight_n_per_m``, at horizontal
    ``tension_n``, which is ``fraction`` of its rated breaking strength."""

    temperature_c: float
    weight_n_per_m: float
    tension_n: float
    fraction: float

    def sag_m(self, span_m: float) -> float:
        """The sag at mid-span of a span ``span_m`` long, in this state.

        Parameters
        ----------
        span_m
            The span's length.

        Returns
        -------
        float
            The sag, m.
        """
        return self.weight_n_per_m * span_m**2 / (8 * self.tension_n)


@dataclass(frozen=True, slots=True)
class SagTension:
    """A tension section worked out: its ruling span, the bare strand's stringing tension, and
    its states: ``lashed`` (cables on, at the stringing temperature) and ``loaded`` (under the
    loading case)."""

    strand: str
    ruling_span_m: float
    stringing_n: float
    lashed: State
    loaded: State
    case: str

    def at(self, temperature_c: float) -> State:
        """The lashed, unloaded state at another temperature, for a sag chart.

        Parameters
        ----------
        temperature_c
            The temperature.

        Returns
        -------
        State
            The state.
        """
        return _change(strand(self.strand), self.ruling_span_m, self.lashed,
                       self.lashed.weight_n_per_m, temperature_c)  # fmt: skip


def _length(w: float, span: float, h: float) -> float:
    return span + w**2 * span**3 / (24 * h**2)


def _change(s: Strand, span: float, before: State, w: float, t: float) -> State:
    """The state after a change of weight to ``w`` and temperature to ``t``, by bisection on
    the parabolic change of state equation (its left side falls as the tension rises)."""
    s0 = _length(before.weight_n_per_m, span, before.tension_n)
    ea, dt = s.stiffness_n, t - before.temperature_c

    def gap(h: float) -> float:
        return _length(w, span, h) - s0 * (1 + s.thermal_per_c * dt + (h - before.tension_n) / ea)

    lo, hi = EPS, 1.0
    while gap(hi) > 0:
        hi *= 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if gap(mid) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo <= EPS * hi:
            break
    h = (lo + hi) / 2
    return State(t, w, h, h / s.breaking_n)


def sag_tension(strand_slug: str, ruling_span_m: float, *, cables: Sequence[CableLine] = (),
                case: str = "heavy", stringing_slug: str = "one-percent",
                bundle_mm: float | None = None) -> SagTension:  # fmt: skip
    """The sag and tension of a tension section: its bare strand strung as ``stringing_slug``
    says at its ruling span, then the ``cables`` lashed on, then the loading ``case``.

    Parameters
    ----------
    strand_slug
        The strand.
    ruling_span_m
        The section's ruling span (``ruling_span_m``).
    cables
        The cables lashed to the strand.
    case
        The loading case of ``data/aerial_loading.toml``.
    stringing_slug
        The stringing row.
    bundle_mm
        The bundle's diameter; None for the strand's plus every cable's.

    Returns
    -------
    SagTension
        The section's states.

    Raises
    ------
    AerialError
        The ruling span is not more than 0.
    """
    if ruling_span_m <= 0:
        raise AerialError("A ruling span must be more than 0 m.")
    s, row = strand(strand_slug), stringing(stringing_slug)
    b = bundle(strand_slug, cables, bundle_mm=bundle_mm)
    w0 = s.weight_kg_per_m * STANDARD_GRAVITY
    h0 = w0 * ruling_span_m / (8 * row.sag_pct / 100)
    bare = State(row.temperature_c, w0, h0, h0 / s.breaking_n)
    lashed = _change(s, ruling_span_m, bare, b.weight_n_per_m, row.temperature_c)
    c = loading(case)
    loaded = _change(s, ruling_span_m, lashed, b.loaded_n_per_m(c), c.temperature_c)
    return SagTension(strand_slug, ruling_span_m, h0, lashed, loaded, case)


@dataclass(frozen=True, slots=True)
class Span:
    """A span of strand on the site grid from pole ``a`` to pole ``b`` (its two ``points``),
    its ``strand``, the ``cables`` lashed to it, the tension ``section`` it is strung in
    (spans of one section share a ruling span; empty: a section of its own), the bundle's
    diameter if not worked out (``bundle_mm``) and the strand's height at ``a`` above the site
    datum (``elevation_mm``, 0 until attachments are placed). ``width_mm`` and ``depth_mm``
    are the bundle's diameter; the other fields are those every pathway has, so
    ``pathways.systems`` groups spans into pole lines."""

    name: str
    points: tuple[tuple[float, float], ...]
    a: str = ""
    b: str = ""
    strand: str = "6m"
    cables: tuple = ()
    section: str = ""
    bundle_mm: float | None = None
    elevation_mm: float = 0.0
    width_mm: float = 0.0
    depth_mm: float = 0.0
    service: str = "telecom"
    kind: str = "aerial"
    carrier: str = "strand"
    product: str = ""
    source_id: str = ""

    def __post_init__(self):
        strand(self.strand)
        if len(self.points) != 2:
            raise AerialError(f"{self.name}: a span runs straight between two points.")
        if self.length_m <= 0:
            raise AerialError(f"{self.name}: a span must be longer than 0 m.")
        d = bundle(self.strand, self.cables, bundle_mm=self.bundle_mm).diameter_mm
        if not self.width_mm:
            object.__setattr__(self, "width_mm", d)
        if not self.depth_mm:
            object.__setattr__(self, "depth_mm", d)

    @property
    def length_m(self) -> float:
        """Its length along the plan, in m."""
        return round(math.dist(*self.points) / 1000, 3)

    @property
    def section_name(self) -> str:
        """The tension section it is in: ``section``, else its own name."""
        return self.section or self.name


def ruling_span_m(lengths_m: Sequence[float]) -> float:
    """The ruling span of spans strung together: ``sqrt(sum(L³) / sum(L))``.

    Parameters
    ----------
    lengths_m
        The spans' lengths, m.

    Returns
    -------
    float
        The ruling span, m.

    Examples
    --------
    >>> round(ruling_span_m([30, 45, 60]), 2)
    49.75
    """
    return math.sqrt(sum(x**3 for x in lengths_m) / sum(lengths_m))


def sections(site: Site) -> dict[str, list[Span]]:
    """The site's spans by tension section, in the order they first appear.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    dict[str, list[Span]]
        Section name to its spans.
    """
    out: dict[str, list[Span]] = {}
    for w in site.pathways:
        if isinstance(w, Span):
            out.setdefault(w.section_name, []).append(w)
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site's spans: its ``kind`` (``end``, ``strand``, ``tension``), a
    ``message`` and the names it concerns (``refs``)."""


def _worked(group: list[Span], case: str) -> SagTension:
    cables = tuple(c for c in group[0].cables)
    return sag_tension(group[0].strand, ruling_span_m([w.length_m for w in group]),
                       cables=cables, case=case, bundle_mm=group[0].bundle_mm)  # fmt: skip


def check(site: Site, *, case: str = "heavy", limit_slug: str = "nesc-messenger") -> list[Problem]:
    """What is wrong with the site's spans: an end that is not a pole on the site or stops away
    from it, spans of one section on different strands or with different cables, and a
    section whose loaded tension passes the limit.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.
    limit_slug
        The tension limit.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .underground import END_TOLERANCE_MM, _end

    lim = limit(limit_slug)
    out: list[Problem] = []
    for name, group in sections(site).items():
        for w in group:
            for end, p in ((w.a, w.points[0]), (w.b, w.points[1])):
                x = _end(site, end) if end else None
                if x is None or getattr(x, "kind", "") != "pole":
                    what = (
                        f"names {end}, which is not a pole on the site" if end else "names no pole"
                    )
                    out.append(Problem("end", f"{w.name}'s end at {p} {what}.", (w.name, end)))
                elif (gap := math.dist(p, x.point)) > END_TOLERANCE_MM:
                    out.append(Problem("end", f"{w.name} ends {gap / 1000:.1f} m from pole "
                                       f"{end}.", (w.name, end), "warning"))  # fmt: skip
        first = group[0]
        odd = [w.name for w in group[1:] if (w.strand, w.cables, w.bundle_mm)
               != (first.strand, first.cables, first.bundle_mm)]  # fmt: skip
        if odd:
            out.append(Problem("strand", f"Section {name} mixes strands or cables: "
                               f"{', '.join(odd)} differ from {first.name}; a section is one "
                               "strand with one load.", (name, *odd)))  # fmt: skip
            continue
        st = _worked(group, case)
        if st.loaded.fraction > lim.max_fraction + EPS:
            out.append(Problem("tension", f"Section {name} on {strand(first.strand).label} strand "
                               f"reaches {st.loaded.tension_n / 1000:.1f} kN under "
                               f"{loading(case).label.lower()}, {st.loaded.fraction:.0%} of its "
                               f"rated breaking strength; {lim.label} allows "
                               f"{lim.max_fraction:.0%}. Use heavier strand or shorter spans.",
                               (name, *(w.name for w in group)), source=lim.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Span", "From", "To", "Length (m)", "Strand", "Cables", "Section",
                   "Ruling span (m)", "Loaded tension (kN)", "Of breaking (%)",
                   "Loaded sag (m)")  # fmt: skip


def schedule(site: Site, *, case: str = "heavy") -> list[tuple]:
    """The span schedule: a row for each span, with the columns of ``SCHEDULE_HEADER``, its
    section's loaded tension and its own loaded sag under ``case``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out = []
    for _name, group in sections(site).items():
        st = _worked(group, case)
        for w in group:
            cables = ", ".join(f"{c.count} × {c.label}" for c in w.cables)
            out.append((w.name, w.a, w.b, f"{w.length_m:.1f}", strand(w.strand).label, cables,
                        w.section_name, f"{st.ruling_span_m:.1f}",
                        f"{st.loaded.tension_n / 1000:.2f}", f"{st.loaded.fraction * 100:.0f}",
                        f"{st.loaded.sag_m(w.length_m):.2f}"))  # fmt: skip
    return out


def schedule_csv(site: Site, *, case: str = "heavy") -> str:
    """The span schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(site, case=case))
    return buffer.getvalue()
