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

**Attachments and clearances.** A span is placed by its ``heights_m``: where its strand is
attached on pole ``a`` and pole ``b``, above each pole's grade. The other owners' attachments
are listed on the pole (``pathways.structures.Attachment``: supply conductors, a neutral, a
streetlight bracket, another communication strand). ``clearances`` finds each placed span's
lowest point above the surface it runs ``over`` and its height over each of its ``crossings``
(a road, a driveway, rails, water: ``data/aerial_clearances.toml``), in the worse of two sag
states: 120 °F, and 32 °F with the loading district's radial ice and no wind. Its height ``x``
along a span ``L`` long is the chord between its attachments less the parabola's sag ``D``,
``h(x) = ha + (hb − ha) x / L − 4 D x (L − x) / L²``. ``spacing`` holds every communication
attachment below supply and neutral, and apart from streetlights and other communication
attachments, by the separation rows. ``check`` reports what falls short; the rules are
provisions of ``data/provisions/nesc.toml``, so ``provisions.covering`` finds the rule a
check tests. The rows restate NESC Rules 232 and 235 through USDA RUS bulletins and joint-use
practice, and need validation.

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
>>> from ictdesign.pathways.structures import Attachment
>>> site.poles[1].attachments = (Attachment(ft_to_m(30), "neutral", owner="Utility"),)
>>> site.pathways[1] = Span("S-1", ((45000, 0), (90000, 0)), a="P-1", b="P-2",
...                         cables=(fiber,), section="A", heights_m=(ft_to_m(28), ft_to_m(26)),
...                         crossings=(Crossing(20, "road", label="Main St"),))
>>> [(c.where, c.state, round(c.clearance_m, 2), round(c.required_m, 2))
...  for c in clearances(site)]
[('span', 'ice', 7.41, 4.72), ('Main St', 'ice', 7.48, 4.72)]
>>> [p.message for p in check(site)]
['On pole P-1, Utility neutral and S-1 are 0.61 m apart; they need 0.76 m.']
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..schedules import csv_text
from ..units import (
    STANDARD_GRAVITY,
    f_to_c,
    ft_to_m,
    in_to_mm,
    lb_per_ft_to_kg_per_m,
    lbf_to_n,
    psf_to_pa,
    psi_to_mpa,
)

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..spaces.site import Site
    from .structures import Attachment

__all__ = ["AerialError", "Strand", "strands", "strand", "Loading", "loadings", "loading",
           "Limit", "limit", "Stringing", "stringing", "Span", "ruling_span_m", "sections",
           "bundle", "Bundle", "State", "SagTension", "sag_tension",
           "Surface", "surfaces", "surface", "Separation", "separation", "ClearanceState",
           "clearance_states", "Crossing", "Clearance", "clearances", "Spacing", "spacing",
           "Problem", "check", "SCHEDULE_HEADER", "schedule", "schedule_csv", "SAG_CHART_HEADER",
           "SAG_CHART_TEMPERATURES_C", "sag_chart"]  # fmt: skip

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

    def iced_n_per_m(self, case: Loading) -> float:
        """The bundle's weight per meter with the loading case's radial ice and no wind.

        Parameters
        ----------
        case
            The loading case.

        Returns
        -------
        float
            The iced weight, N/m.
        """
        d, t = self.diameter_mm / 1000, case.ice_mm / 1000
        ice = math.pi / 4 * ((d + 2 * t) ** 2 - d**2) * case.ice_kg_per_m3 * STANDARD_GRAVITY
        return self.weight_n_per_m + ice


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
class Surface:
    """What a span runs over or crosses, and the least clearance of communication cable and
    messenger above it (``clearance_m``)."""

    slug: str
    label: str
    clearance_m: float
    source: str


@cache
def _surfaces() -> dict[str, Surface]:
    return {r["slug"]: Surface(r["slug"], r["label"], ft_to_m(r["clearance_ft"]), r["source"])
            for r in data.rows("aerial_clearances", "surface")}  # fmt: skip


def surfaces() -> tuple[Surface, ...]:
    """The surfaces of ``data/aerial_clearances.toml``.

    Returns
    -------
    tuple[Surface, ...]
        The surfaces, in file order.
    """
    return tuple(_surfaces().values())


def surface(slug: str) -> Surface:
    """A surface of ``data/aerial_clearances.toml``.

    Parameters
    ----------
    slug
        ``road``, ``driveway``, ``other``, ``pedestrian``, ``railroad`` or ``water``.

    Returns
    -------
    Surface
        The surface.

    Raises
    ------
    AerialError
        There is no such surface.
    """
    try:
        return _surfaces()[slug]
    except KeyError:
        raise AerialError(f"Unknown surface {slug!r}; one of {', '.join(_surfaces())}.") from None


@dataclass(frozen=True, slots=True)
class Separation:
    """The least vertical distance at the pole between a communication attachment and another
    of ``kind`` (``separation_m``), and whether the communication one must sit below it."""

    slug: str
    label: str
    kind: str
    separation_m: float
    below: bool
    source: str


@cache
def _separations() -> dict[str, Separation]:
    return {r["kind"]: Separation(r["slug"], r["label"], r["kind"],
                                  in_to_mm(r["separation_in"]) / 1000, r["below"], r["source"])
            for r in data.rows("aerial_clearances", "separation")}  # fmt: skip


def separation(kind: str) -> Separation:
    """The separation a communication attachment keeps from an attachment of ``kind``.

    Parameters
    ----------
    kind
        One of ``pathways.structures.ATTACHMENT_KINDS``.

    Returns
    -------
    Separation
        The row.

    Raises
    ------
    AerialError
        There is no row for that kind.
    """
    try:
        return _separations()[kind]
    except KeyError:
        raise AerialError(f"No separation for attachment kind {kind!r}.") from None


@dataclass(frozen=True, slots=True)
class ClearanceState:
    """A state a span's sag is taken in for clearance: the strand at ``temperature_c``, iced
    with the loading case's radial ice (``iced``) and no wind."""

    slug: str
    label: str
    temperature_c: float
    iced: bool
    source: str


def clearance_states() -> tuple[ClearanceState, ...]:
    """The clearance states of ``data/aerial_clearances.toml`` (``hot`` and ``ice``).

    Returns
    -------
    tuple[ClearanceState, ...]
        The states, in file order.
    """
    return tuple(ClearanceState(r["slug"], r["label"], f_to_c(r["temperature_f"]), r["iced"],
                                r["source"])
                 for r in data.rows("aerial_clearances", "sag_state"))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Crossing:
    """Something a span crosses ``station_m`` along it from pole ``a``: its ``surface`` (a row
    of ``surfaces``), the height of that surface above the site datum where it is crossed
    (``grade_mm``; None: the ground between the two poles' grades) and a ``label``."""

    station_m: float
    surface: str = "road"
    grade_mm: float | None = None
    label: str = ""

    def __post_init__(self):
        surface(self.surface)
        if self.station_m < 0:
            raise AerialError("A crossing's station must be 0 m or more along the span.")


@dataclass(frozen=True, slots=True)
class Span:
    """A span of strand on the site grid from pole ``a`` to pole ``b`` (its two ``points``),
    its ``strand``, the ``cables`` lashed to it, the tension ``section`` it is strung in
    (spans of one section share a ruling span; empty: a section of its own), the bundle's
    diameter if not worked out (``bundle_mm``), where the strand is attached on its two poles
    (``heights_m``, above each pole's grade; empty until placed), the surface it runs
    ``over`` (a row of ``surfaces``), what it crosses on the way (``crossings``) and the
    strand's height at ``a`` above the site datum (``elevation_mm``, 0 if not given).
    ``width_mm`` and ``depth_mm`` are the bundle's diameter; the other fields are those every
    pathway has, so ``pathways.systems`` groups spans into pole lines."""

    name: str
    points: tuple[tuple[float, float], ...]
    a: str = ""
    b: str = ""
    strand: str = "6m"
    cables: tuple = ()
    section: str = ""
    bundle_mm: float | None = None
    heights_m: tuple[float, ...] = ()
    over: str = "other"
    crossings: tuple[Crossing, ...] = ()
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
        if self.heights_m and (len(self.heights_m) != 2 or min(self.heights_m) <= 0):
            raise AerialError(f"{self.name}: heights_m is the strand's height above grade at "
                              "a and at b, both more than 0 m.")  # fmt: skip
        surface(self.over)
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
class Clearance:
    """A span's lowest point above what it runs over (``where`` is ``span``) or above a
    crossing (``where`` is the crossing's label): ``station_m`` from pole ``a``, the clearance
    there (``clearance_m``) in the worse ``state``, and the ``required_m`` of its ``surface``."""

    span: str
    where: str
    station_m: float
    clearance_m: float
    required_m: float
    surface: str
    state: str
    source: str

    @property
    def ok(self) -> bool:
        """Whether the clearance is at least the required one."""
        return self.clearance_m + EPS >= self.required_m


def _sag_states(group: list[Span], st: SagTension, case: str) -> list[tuple[str, State]]:
    s, c = strand(group[0].strand), loading(case)
    b = bundle(group[0].strand, group[0].cables, bundle_mm=group[0].bundle_mm)
    out = []
    for row in clearance_states():
        w = b.iced_n_per_m(c) if row.iced else b.weight_n_per_m
        out.append((row.slug, _change(s, st.ruling_span_m, st.lashed, w, row.temperature_c)))
    return out


def _height(w: Span, sag_m: float, x_m: float) -> float:
    """The strand's height above the straight line between the two poles' grades, at
    ``x_m`` along the span: the chord between its attachments less the parabola's sag."""
    span, (ha, hb) = w.length_m, w.heights_m
    return ha + (hb - ha) * x_m / span - 4 * sag_m * x_m * (span - x_m) / span**2


def clearances(site: Site, *, case: str = "heavy") -> list[Clearance]:
    """Each placed span's clearances: its lowest point above the surface it runs ``over``,
    and its height over each of its ``crossings``, in the worse of the clearance states
    (``clearance_states``: hot, and iced under ``case``). A span is placed when it has
    ``heights_m`` and both its poles are on the site; the ground between the poles is taken
    as straight between their grades.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case whose ice the iced state carries.

    Returns
    -------
    list[Clearance]
        The clearances, span by span.
    """
    poles = {p.tag: p for p in site.poles}
    out: list[Clearance] = []
    for group in sections(site).values():
        placed = [w for w in group if w.heights_m and w.a in poles and w.b in poles]
        if not placed:
            continue
        st = _worked(group, case)
        states = _sag_states(group, st, case)
        for w in placed:
            span = w.length_m
            ga, gb = poles[w.a].grade_mm / 1000, poles[w.b].grade_mm / 1000
            ha, hb = w.heights_m
            worst = None
            for name, state in states:
                sag = state.sag_m(span)
                # lowest point of the height above the ground line: where its slope is 0
                x = min(max(span / 2 - (hb - ha) * span / (8 * sag), 0.0), span) if sag else 0.0
                h = _height(w, sag, x)
                if worst is None or h < worst[1]:
                    worst = (x, h, name)
            assert worst is not None
            over = surface(w.over)
            out.append(Clearance(w.name, "span", round(worst[0], 2), round(worst[1], 3),
                                 over.clearance_m, over.slug, worst[2], over.source))  # fmt: skip
            for i, c in enumerate(w.crossings):
                x = min(c.station_m, span)
                ground = ga + (gb - ga) * x / span
                lift = 0.0 if c.grade_mm is None else c.grade_mm / 1000 - ground
                low = min((_height(w, state.sag_m(span), x) - lift, n) for n, state in states)
                under = surface(c.surface)
                out.append(Clearance(w.name, c.label or f"crossing {i + 1}", round(x, 2),
                                     round(low[0], 3), under.clearance_m, under.slug, low[1],
                                     under.source))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Spacing:
    """Two attachments on a pole, ``upper`` and ``lower`` (labels), ``distance_m`` apart, what
    the separation row asks between them (``required_m``), whether the communication one is
    above an attachment it must be below (``inverted``) and whether all is well (``ok``)."""

    pole: str
    upper: str
    lower: str
    distance_m: float
    required_m: float
    inverted: bool
    ok: bool
    source: str


def _attachments(site: Site) -> dict[str, list[Attachment]]:
    """Every pole's attachments: its own list and each placed span's strand at its height."""
    from .structures import Attachment

    out = {p.tag: list(p.attachments) for p in site.poles}
    for w in site.pathways:
        if isinstance(w, Span) and w.heights_m:
            for end, h in zip((w.a, w.b), w.heights_m, strict=True):
                same = (x.kind == "communication" and abs(x.height_m - h) <= EPS
                        for x in out.get(end, ()))  # fmt: skip
                if end in out and not any(same):
                    out[end].append(Attachment(h, "communication", label=w.name))
    return out


def _label(a: Attachment) -> str:
    return a.label or f"{a.owner} {a.kind}".strip()


def spacing(site: Site) -> list[Spacing]:
    """Every communication attachment's distance on its pole to each other attachment, with
    what ``separation`` asks: below supply and neutral by their distance, and apart from a
    streetlight bracket or another communication attachment by theirs. A span's strand is an
    attachment at its ``heights_m``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Spacing]
        The pairs, pole by pole, highest first.
    """
    out: list[Spacing] = []
    for tag, items in _attachments(site).items():
        ranked = sorted(items, key=lambda a: -a.height_m)
        for i, upper in enumerate(ranked):
            for lower in ranked[i + 1 :]:
                if "communication" not in (upper.kind, lower.kind):
                    continue
                comm, other = (lower, upper) if lower.kind == "communication" else (upper, lower)
                rule = separation(other.kind)
                gap = upper.height_m - lower.height_m
                inverted = rule.below and comm is upper
                ok = gap + EPS >= rule.separation_m and not inverted
                out.append(Spacing(tag, _label(upper), _label(lower), round(gap, 3),
                                   rule.separation_m, inverted, ok, rule.source))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site's spans: its ``kind`` (``end``, ``strand``, ``tension``,
    ``attachment``, ``clearance``, ``separation``), a ``message`` and the names it concerns
    (``refs``)."""


def _worked(group: list[Span], case: str) -> SagTension:
    cables = tuple(c for c in group[0].cables)
    return sag_tension(group[0].strand, ruling_span_m([w.length_m for w in group]),
                       cables=cables, case=case, bundle_mm=group[0].bundle_mm)  # fmt: skip


def check(site: Site, *, case: str = "heavy", limit_slug: str = "nesc-messenger") -> list[Problem]:
    """What is wrong with the site's spans: an end that is not a pole on the site or stops away
    from it, spans of one section on different strands or with different cables, a section
    whose loaded tension passes the limit, an attachment above its pole's top, a span lower
    than its surface's clearance (``clearances``) and communication attachments too close to
    others on a pole, or above supply (``spacing``).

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
    if any(p.kind == "end" or p.kind == "strand" for p in out):
        return out
    for tag, items in _attachments(site).items():
        pole = next(p for p in site.poles if p.tag == tag)
        for a in items:
            if a.height_m > pole.height_m + EPS:
                out.append(Problem("attachment", f"{_label(a)} is attached {a.height_m:.2f} m up "
                                   f"pole {tag}, which stands {pole.height_m:.2f} m above "
                                   "grade.", (tag, _label(a))))  # fmt: skip
    for c in clearances(site, case=case):
        if not c.ok:
            at = "at its lowest point" if c.where == "span" else f"over {c.where}"
            out.append(Problem("clearance", f"{c.span} is {c.clearance_m:.2f} m above "
                               f"{surface(c.surface).label.lower()} {at} ({c.station_m:.1f} m "
                               f"from its first pole, {c.state} state); it needs "
                               f"{c.required_m:.2f} m. Raise its attachments or shorten the "
                               "span.", (c.span,), source=c.source))  # fmt: skip
    for g in spacing(site):
        if not g.ok:
            why = (f"{g.upper} is above {g.lower}; communication goes at least "
                   f"{g.required_m:.2f} m below it" if g.inverted else
                   f"{g.upper} and {g.lower} are {g.distance_m:.2f} m apart; they need "
                   f"{g.required_m:.2f} m")  # fmt: skip
            out.append(Problem("separation", f"On pole {g.pole}, {why}.",
                               (g.pole, g.upper, g.lower), source=g.source))  # fmt: skip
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


SAG_CHART_HEADER = ("Section", "Ruling span (m)", "Span", "Length (m)", "Temperature (°C)",
                    "Tension (kN)", "Sag (m)")  # fmt: skip
SAG_CHART_TEMPERATURES_C = (-20.0, -10.0, 0.0, 10.0, 20.0, 30.0, 40.0, 50.0)


def sag_chart(site: Site, *, temperatures_c: Sequence[float] = SAG_CHART_TEMPERATURES_C,
              stringing_slug: str = "one-percent") -> list[tuple]:  # fmt: skip
    """The sag chart for stringing the site's spans: for each tension section, at each
    temperature, the tension of the strand with its cables lashed on and each span's sag, as
    the crew checks them when the strand is pulled up (no ice or wind).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    temperatures_c
        The temperatures, °C.
    stringing_slug
        The stringing rule the bare strand is pulled up to.

    Returns
    -------
    list[tuple]
        The rows, under ``SAG_CHART_HEADER``: by section, then temperature, then span.

    Examples
    --------
    >>> from ictdesign.pathways.structures import Pole
    >>> from ictdesign.spaces.site import Site
    >>> site = Site("Line", poles=[Pole("P-1", 0, 0, 12.2), Pole("P-2", 45000, 0, 12.2)])
    >>> site.pathways.append(Span("S-1", ((0, 0), (45000, 0)), a="P-1", b="P-2"))
    >>> [(r[4], r[5], r[6]) for r in sag_chart(site, temperatures_c=(-10, 30))]
    [('-10', '1.57', '0.28'), ('30', '0.82', '0.55')]
    """
    out = []
    for name, group in sections(site).items():
        first = group[0]
        st = sag_tension(first.strand, ruling_span_m([w.length_m for w in group]),
                         cables=tuple(first.cables), stringing_slug=stringing_slug,
                         bundle_mm=first.bundle_mm)  # fmt: skip
        s = strand(first.strand)
        for t in temperatures_c:
            state = _change(s, st.ruling_span_m, st.lashed, st.lashed.weight_n_per_m, t)
            for w in group:
                out.append((name, f"{st.ruling_span_m:.1f}", w.name, f"{w.length_m:.1f}",
                            f"{t:g}", f"{state.tension_n / 1000:.2f}",
                            f"{state.sag_m(w.length_m):.2f}"))  # fmt: skip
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
    from ..spaces.keys import pathway_key

    ids = [pathway_key(w) for group in sections(site).values() for w in group]
    return csv_text(SCHEDULE_HEADER, schedule(site, case=case), ids)
