"""Cable tray fill for communications (control and signal) cables.

Two rule sets can be selected:

* ``nec``: NEC 392.22(A) for multiconductor control and/or signal cables only. The sum of
  the cable cross-sectional areas may not exceed 50% of the tray's interior cross-section
  for ladder and ventilated trays, or 40% for solid-bottom trays. Wire mesh (basket) trays
  are open-bottomed and are given the 50% limit here; the code text names ladder and
  ventilated trough trays, so the UI says to confirm this with the authority having
  jurisdiction. A depth of 6 in is
  used for the area when the tray's usable depth is greater than 6 in.
* ``tia``: TIA-569 / BICSI design practice, as described in secondary sources: a 50% maximum
  fill, a 25% target for the initial installation (so cables can be added later), and the
  same 6 in depth limit. Published figures vary between sources and editions (some give 40%
  as the ceiling), so the limits live in one place here and the UI says to verify them.

NEC Table 392.22(A), the power-cable fill table, is deliberately not included.

Dimensions are in mm, areas in mm² and loads in kg per meter of tray. Tray sizes and load
ratings are published in inches and lb/ft, and are converted exactly when this module loads.

The cable load is the sum of the cable weights per meter of tray, compared with the tray's
working load at the support span it is built to. A working load is given as a NEMA load/span
class (``12B``: 75 lb/ft at a 12 ft span; NEMA VE 1, which NEMA now publishes as BI 50015), as a
manufacturer's rating at the span it
was published for, or taken as a typical value for the tray type. A rating applies at its own
span or any shorter one (no credit is taken for shorter spans, which a manufacturer's table may
give). At a longer span it is reduced by the square of the spans, as the bending load of a
uniformly loaded span grows with the span squared, and flagged for confirmation with the
manufacturer. Published working loads already include the 1.5 safety factor and are cable
loads; the tray's own weight, when given, is added only to the load on each support.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .. import data
from .._compat import keywords
from ..cabling.cables import CableLine, Compartment, FillError, merge_lines
from ..precision import EPS, fmt
from ..units import STANDARD_GRAVITY, ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m
from . import pull as pulling

# Nominal inside widths and usable depths, published in inches (data/tray_sizes.toml).
_SIZES = data.by_slug("tray_sizes", "family")
TRAY_WIDTHS_IN = tuple(_SIZES["tray"]["widths_in"])
TRAY_DEPTHS_IN = tuple(_SIZES["tray"]["depths_in"])
TRAY_WIDTHS_MM = tuple(in_to_mm(w) for w in TRAY_WIDTHS_IN)
_TRAY_DEPTHS_MM = tuple(in_to_mm(d) for d in TRAY_DEPTHS_IN)
_RACEWAY_WIDTHS_MM = tuple(in_to_mm(w) for w in _SIZES["raceway"]["widths_in"])
DEPTH_CAP_MM = in_to_mm(6.0)  # deeper trays are calculated as if 6 in deep
_MAX_TRAY_WIDTH_MM = in_to_mm(48.0)
_MAX_TRAY_DEPTH_MM = in_to_mm(12.0)


@dataclass(frozen=True, slots=True)
class TrayType:
    """A cable tray type: its NEC 392.22(A) fill limit, typical working load rating and what
    it assumes, and the span the rating is for."""

    label: str
    nec_fraction: float  # NEC 392.22(A) limit for control/signal cables
    load_kg_per_m: float  # typical working load rating
    load_basis: str  # what the typical rating assumes

    rated_span_m: float = ft_to_m(12.0)  # span the typical rating is for


_NEMA_12A = "typical, NEMA VE 1 class 12A at a 12 ft support span"
TRAY_TYPES = {
    "ladder": TrayType("Ladder", 0.50, lb_per_ft_to_kg_per_m(50.0), _NEMA_12A),
    "basket": TrayType("Basket", 0.50, lb_per_ft_to_kg_per_m(30.0),
                       "typical for small wire baskets at a 5 ft span", ft_to_m(5.0)),
    "solid": TrayType("Solid", 0.40, lb_per_ft_to_kg_per_m(50.0), _NEMA_12A),
    "raceway": TrayType("Fiber raceway", 0.50, lb_per_ft_to_kg_per_m(4.8),
                        "a 4 x 4 in fiber raceway at a 5 ft span", ft_to_m(5.0)),
}  # fmt: skip
_MAX_LOAD_KG_PER_M = lb_per_ft_to_kg_per_m(1000.0)
_BASKET_SPAN_M = ft_to_m(5.0)  # the support span a basket's typical rating is for
_CHANNEL_SPAN_M = ft_to_m(8.0)  # the support span usual for channel (data/pathway_components.toml)


@dataclass(frozen=True, slots=True)
class LoadClass:
    """A NEMA VE 1 load/span class: the working load at the span, published in lb/ft and ft."""

    name: str
    span_m: float
    load_kg_per_m: float


# NEMA VE 1 load/span classes, from data/nema_ve1.toml: 12B is 75 lb/ft at a 12 ft span.
_VE1 = data.load("nema_ve1")
LOAD_CLASSES = {
    f"{span}{letter}": LoadClass(f"{span}{letter}", ft_to_m(span), lb_per_ft_to_kg_per_m(load))
    for span in _VE1["spans_ft"]
    for letter, load in _VE1["loads_lb_per_ft"].items()
}
_DEFAULT_SPAN_M = ft_to_m(12.0)
_MIN_SPAN_M, MAX_SPAN_M = ft_to_m(1.0), ft_to_m(30.0)
_MAX_TRAY_WEIGHT_KG_PER_M = lb_per_ft_to_kg_per_m(50.0)


@dataclass(frozen=True, slots=True)
class LoadInput:
    """How the tray is supported and rated. Give ``load_class``, or ``rating_kg_per_m`` at
    ``rating_span_m`` (a manufacturer's working load; the support span when not given), or
    neither for the tray type's typical rating."""

    span_m: float = _DEFAULT_SPAN_M
    load_class: str | None = None
    rating_kg_per_m: float | None = None
    rating_span_m: float | None = None
    tray_weight_kg_per_m: float | None = None
    rating_basis: str = ""  # where the rating comes from, for the result's load_basis

    def __post_init__(self):
        for name, value in (("support span", self.span_m), ("rating span", self.rating_span_m)):
            if value is not None and not (
                math.isfinite(value) and _MIN_SPAN_M - EPS <= value <= MAX_SPAN_M + EPS
            ):
                raise FillError(
                    f"The {name} must be between {fmt(_MIN_SPAN_M, 'm', unit=False)} "
                    f"and {fmt(MAX_SPAN_M, 'm')}."
                )
        if self.load_class is not None:
            if self.load_class.upper() not in LOAD_CLASSES:
                raise FillError(
                    f"“{self.load_class}” is not a NEMA VE 1 load class "
                    f"(use {', '.join(LOAD_CLASSES)})."
                )
            if self.rating_kg_per_m is not None:
                raise FillError("Give a load class or a working load, not both.")
        r = self.rating_kg_per_m
        if r is not None and not (math.isfinite(r) and 0 < r <= _MAX_LOAD_KG_PER_M + EPS):
            raise FillError(
                f"The tray load rating must be more than 0 and at most {_MAX_LOAD_KG_PER_M:g} kg/m."
            )
        t = self.tray_weight_kg_per_m
        if t is not None and not (math.isfinite(t) and 0 < t <= _MAX_TRAY_WEIGHT_KG_PER_M + EPS):
            raise FillError(
                f"The tray weight must be more than 0 and at most "
                f"{_MAX_TRAY_WEIGHT_KG_PER_M:.3g} kg/m."
            )


def rating_at_span(load_kg_per_m: float, rated_span_m: float, span_m: float) -> float:
    """A working load published at ``rated_span_m``, at the support span ``span_m``.

    Parameters
    ----------
    load_kg_per_m
        The published working load.
    rated_span_m
        The span it is published at.
    span_m
        The support span.

    Returns
    -------
    float
        The working load at the span, in kg/m.
    """
    if span_m <= rated_span_m + EPS:
        return load_kg_per_m
    return load_kg_per_m * (rated_span_m / span_m) ** 2


@dataclass(frozen=True, slots=True)
class BasketRating:
    """A maker's working load for a basket tray of ``width_mm``, at ``span_m``."""

    slug: str
    width_mm: float
    depth_mm: float
    load_kg_per_m: float
    span_m: float
    source: str


def _basket_ratings() -> tuple[BasketRating, ...]:
    """Every basket tray working load of ``data/basket_loads.toml``, narrowest first."""
    out = [BasketRating(r["slug"], r["width_mm"], r["depth_mm"],
                        r["load_dan_per_m"] * 10 / STANDARD_GRAVITY, r["span_m"], r["source"])
           for r in data.rows("basket_loads", "rating")]  # fmt: skip
    return tuple(sorted(out, key=lambda b: b.width_mm))


def basket_rating(width_mm: float, span_m: float = _BASKET_SPAN_M) -> LoadInput | None:
    """A maker's working load for a basket tray of ``width_mm`` at the support span
    ``span_m`` (5 ft by default), from the widest rated basket no wider than it; None for a
    tray wider than any rated one by more than 5 %, which keeps the typical rating.

    >>> r = basket_rating(in_to_mm(24))
    >>> round(r.rating_kg_per_m, 1), r.rating_span_m
    (93.5, 1.5)

    Parameters
    ----------
    width_mm
        The tray's width.
    span_m
        The support span.

    Returns
    -------
    LoadInput | None
        The rating, to give ``calculate`` as ``load``.
    """
    rated = _basket_ratings()
    if not rated or width_mm > rated[-1].width_mm * 1.05:
        return None
    fit = [b for b in rated if b.width_mm <= width_mm * 1.02] or [rated[0]]
    b = fit[-1]
    return LoadInput(span_m=span_m, rating_kg_per_m=b.load_kg_per_m, rating_span_m=b.span_m)


@dataclass(frozen=True, slots=True)
class ChannelRating:
    """A maker's working loads for a channel tray of ``width_mm``: ``loads`` is each support span
    it lists, in m, with the working load there in kg/m, shortest span first."""

    slug: str
    material: str  # aluminum or steel
    width_mm: float
    depth_mm: float
    loads: tuple[tuple[float, float], ...]
    source: str

    def at_span(self, span_m: float) -> tuple[float, float]:
        """The listed (span, load) to rate the channel by at ``span_m``: the next shorter span's,
        whose load is reduced to ``span_m``, or the next longer one's where that carries more."""
        shorter = [x for x in self.loads if x[0] <= span_m + EPS]
        longer = [x for x in self.loads if x[0] > span_m + EPS]
        return max(shorter[-1:] + longer[:1], key=lambda x: rating_at_span(x[1], x[0], span_m))


def _channel_ratings() -> tuple[ChannelRating, ...]:
    """Every channel tray working load of ``data/channel_loads.toml``, narrowest first."""
    out = [ChannelRating(r["slug"], r["material"], in_to_mm(r["width_in"]), in_to_mm(r["depth_in"]),
                         tuple((ft_to_m(s), lb_per_ft_to_kg_per_m(w)) for s, w in
                               zip(r["spans_ft"], r["loads_lb_per_ft"], strict=True)),
                         r["source"])
           for r in data.rows("channel_loads", "rating")]  # fmt: skip
    return tuple(sorted(out, key=lambda c: c.width_mm))


def channel_rating(width_mm: float, span_m: float = _CHANNEL_SPAN_M,
                   material: str | None = None) -> LoadInput:  # fmt: skip
    """A maker's working load for a channel tray of ``width_mm`` at the support span ``span_m``
    (8 ft by default), from the widest rated channel no wider than it (the narrowest, for a
    narrower one). Between the spans the maker lists, ``calculate`` reduces the load at the next
    shorter one by the square of the spans, and no lower than the load at the next longer one.

    >>> r = channel_rating(in_to_mm(4))
    >>> r.rating_basis
    'b-line-aluminum-4 at a 6 ft support span (data/channel_loads.toml)'
    >>> kg_per_m = rating_at_span(r.rating_kg_per_m, r.rating_span_m, r.span_m)
    >>> round(kg_per_m / lb_per_ft_to_kg_per_m(1), 1)  # lb/ft; a class 12A ladder carries 50
    18.0

    Parameters
    ----------
    width_mm
        The channel's width.
    span_m
        The support span.
    material
        ``aluminum`` or ``steel``; the weaker of the two when not given.

    Returns
    -------
    LoadInput
        The rating, to give ``calculate`` as ``load``.
    """
    rated = [c for c in _channel_ratings() if material in (None, c.material)]
    if not rated:
        raise FillError(f"No channel is rated in “{material}” (use aluminum or steel).")
    widest = max((c.width_mm for c in rated if c.width_mm <= width_mm * 1.02),
                 default=rated[0].width_mm)  # fmt: skip
    c = min(
        (c for c in rated if c.width_mm == widest),
        key=lambda c: rating_at_span(c.at_span(span_m)[1], c.at_span(span_m)[0], span_m),
    )
    rated_span, load = c.at_span(span_m)
    return LoadInput(span_m=span_m, rating_kg_per_m=load, rating_span_m=rated_span,
                     rating_basis=f"{c.slug} at a {rated_span / ft_to_m(1):.3g} ft support span "
                                  "(data/channel_loads.toml)")  # fmt: skip


def _rating(tray: TrayType, load: LoadInput) -> tuple[float, float, str, str | None]:
    """Working load as published, the span it is for, its basis ("" if not given), class."""
    if load.load_class is not None:
        c = LOAD_CLASSES[load.load_class.upper()]
        return c.load_kg_per_m, c.span_m, f"NEMA VE 1 class {c.name}", c.name
    if load.rating_kg_per_m is not None:
        return load.rating_kg_per_m, load.rating_span_m or load.span_m, load.rating_basis, None
    return tray.load_kg_per_m, tray.rated_span_m, tray.load_basis, None


@dataclass(frozen=True, slots=True)
class Standard:
    """A tray fill standard: its label and reference, the recommended initial fill, and a fixed
    limit that overrides the tray type's own."""

    label: str
    reference: str
    target: float | None = None  # recommended initial fill, as a fraction
    fixed_max: float | None = None  # overrides the per-tray-type limit when set

    def max_fraction(self, tray_slug: str) -> float:
        return self.fixed_max or TRAY_TYPES[tray_slug].nec_fraction


STANDARDS = {
    "nec": Standard(
        "NEC 392.22(A)",
        "NEC 392.22(A), multiconductor control and/or signal cables only: 50% of the interior "
        "cross-section for ladder trays, 40% for solid-bottom trays, using at most 6 in of depth. "
        "Basket (wire mesh) trays are given the 50% open-tray limit; confirm this with the "
        "authority having jurisdiction.",
    ),
    "tia": Standard(
        "TIA-569 / BICSI practice",
        "TIA-569 / BICSI design practice: 50% maximum fill, a 25% target for the initial "
        "installation, and at most 6 in of cable depth.",
        target=0.25,
        fixed_max=0.50,
    ),
}


# --- lanes -------------------------------------------------------------------------------------

MAX_LANES = 8
_MIN_LANE_WIDTH_MM = in_to_mm(1.0)


@dataclass(frozen=True, slots=True)
class LaneInput:
    """A lane of a cable tray: its width (None takes what is left) and the cables in it."""

    width_mm: float | None  # None takes the remaining width
    lines: list[CableLine]
    name: str = ""


def resolve_lane_widths(lanes: Sequence[LaneInput],
                        tray_width_mm: float) -> tuple[list[float], float]:  # fmt: skip
    """Width of each lane, and the tray width left unused (mm).

    Parameters
    ----------
    lanes
        The lanes.
    tray_width_mm
        The tray's width.

    Returns
    -------
    tuple[list[float], float]
        (each lane's width, the width left).
    """
    for lane in lanes:
        if lane.width_mm is not None and not (
            math.isfinite(lane.width_mm) and lane.width_mm >= _MIN_LANE_WIDTH_MM - EPS
        ):
            raise FillError(f"A lane must be at least {_MIN_LANE_WIDTH_MM:g} mm wide.")
    fixed = sum(lane.width_mm for lane in lanes if lane.width_mm is not None)
    open_lanes = sum(1 for lane in lanes if lane.width_mm is None)
    if open_lanes > 1:
        raise FillError("Only one lane can take the remaining width; give the others a width.")
    if fixed > tray_width_mm + EPS:
        raise FillError(
            f"The lanes add up to {fixed:g} mm, which is wider than the {tray_width_mm:g} mm tray."
        )
    if open_lanes:
        leftover = tray_width_mm - fixed
        if leftover < _MIN_LANE_WIDTH_MM - EPS:
            raise FillError(
                f"The other lanes leave only {max(leftover, 0):g} mm for the remaining lane "
                f"(at least {_MIN_LANE_WIDTH_MM:g} mm is needed)."
            )
        return [leftover if lane.width_mm is None else lane.width_mm for lane in lanes], 0.0
    return [lane.width_mm for lane in lanes], tray_width_mm - fixed  # type: ignore[misc]


@dataclass(frozen=True, slots=True)
class TrayFillResult:
    """A tray's fill: the standard and tray type, the tray's size and usable area, the cables
    and lanes, and the fill against the limit."""

    standard_slug: str
    standard_label: str
    reference: str
    tray_slug: str
    tray_label: str
    width_mm: float
    depth_mm: float
    calc_depth_mm: float
    tray_area_mm2: float  # usable cross-section of the lanes
    lines: list[CableLine]  # every cable, merged by type
    lanes: list[Compartment]
    lane_widths_mm: list[float]
    unused_width_mm: float
    total_count: int
    total_area_mm2: float
    fill_pct: float
    limit_pct: float
    target_pct: float | None
    passes: bool  # every lane is within its limit
    within_target: bool | None
    max_area_mm2: float
    remaining_area_mm2: float
    min_width_mm: float | None  # narrowest standard width at this depth that passes (one lane)
    cable_weight_kg_per_m: float  # per meter of tray, from the cables whose weight is known
    unweighted_count: int  # cables with no weight (custom cables without one)
    load_rating_kg_per_m: float
    load_basis: str  # the class or typical basis, or a given rating's rating_basis ("")
    pull: pulling.PullSummary | None = None  # pulling tension per lane, when a route was given
    span_m: float = _DEFAULT_SPAN_M  # support span
    load_class: str | None = None  # NEMA VE 1 class, when one was chosen
    published_load_kg_per_m: float = 0.0  # the rating as published, at rated_span_m
    rated_span_m: float = _DEFAULT_SPAN_M
    tray_weight_kg_per_m: float | None = None

    @property
    def load_extrapolated(self) -> bool:
        """The support span is longer than the rating's: reduced, and to be confirmed."""
        return self.span_m > self.rated_span_m + EPS

    @property
    def support_load_kg(self) -> float:
        """Load on each support: the cables and, when given, the tray over one span."""
        per_m = self.cable_weight_kg_per_m + (self.tray_weight_kg_per_m or 0.0)
        return per_m * self.span_m

    @property
    def load_pct(self) -> float:
        return self.cable_weight_kg_per_m / self.load_rating_kg_per_m * 100

    @property
    def load_passes(self) -> bool:
        return self.cable_weight_kg_per_m <= self.load_rating_kg_per_m + EPS

    @property
    def load_default(self) -> bool:
        return bool(self.load_basis)

    @property
    def all_lines(self) -> list[CableLine]:
        return self.lines

    @property
    def subdivided(self) -> bool:
        """True when the tray is split into lanes (or part of it is left unused)."""
        return len(self.lanes) > 1 or self.unused_width_mm > EPS

    @property
    def depth_capped(self) -> bool:
        return self.depth_mm > self.calc_depth_mm + EPS

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def bar_passes(self) -> bool:
        return self.passes

    @property
    def container_area_mm2(self) -> float:
        return self.tray_area_mm2


def _area(width_mm: float, depth_mm: float) -> float:
    return width_mm * min(depth_mm, DEPTH_CAP_MM)


@keywords("load_kg_per_m", "run", "load")
def calculate_lanes(
    standard_slug: str,
    tray_slug: str,
    width_mm: float,
    depth_mm: float,
    lanes: Sequence[LaneInput],
    *,
    load_kg_per_m: float | None = None,
    run: pulling.Run | None = None,
    load: LoadInput | None = None,
) -> TrayFillResult:
    """Fill, cable load against the working load at the support span (``load``), and, when
    ``run`` (the tray route) is given, the pull of each lane's cables along it.
    ``load_kg_per_m`` is short for a working load at the support span.

    Parameters
    ----------
    standard_slug
        The fill standard's slug.
    tray_slug
        The tray type's slug.
    width_mm
        The tray's width.
    depth_mm
        The tray's depth.
    lanes
        The lanes.
    load_kg_per_m
        A working load at the support span, short for ``load``.
    run
        The tray route, to work out the pulls.
    load
        How the tray is supported and rated.

    Returns
    -------
    TrayFillResult
        The result.
    """
    standard = STANDARDS.get(standard_slug)
    if standard is None:
        raise FillError(f"“{standard_slug}” is not a supported standard (use nec or tia).")
    tray = TRAY_TYPES.get(tray_slug)
    if tray is None:
        raise FillError(f"“{tray_slug}” is not a supported tray type.")
    if not (math.isfinite(width_mm) and 0 < width_mm <= _MAX_TRAY_WIDTH_MM + EPS):
        raise FillError(
            f"The tray width must be more than 0 and at most {_MAX_TRAY_WIDTH_MM:g} mm."
        )
    if not (math.isfinite(depth_mm) and 0 < depth_mm <= _MAX_TRAY_DEPTH_MM + EPS):
        raise FillError(
            f"The tray depth must be more than 0 and at most {_MAX_TRAY_DEPTH_MM:g} mm."
        )
    if load_kg_per_m is not None:
        if load is not None:
            raise FillError("Give the working load in `load`, not as well as load_kg_per_m.")
        load = LoadInput(rating_kg_per_m=load_kg_per_m)
    load = load or LoadInput()
    published, rated_span, basis, load_class = _rating(tray, load)
    if not lanes:
        raise FillError("Add at least one lane.")
    if len(lanes) > MAX_LANES:
        raise FillError(f"Use at most {MAX_LANES} lanes.")
    if not any(lane.lines for lane in lanes):
        raise FillError("Add at least one cable.")

    limit = standard.max_fraction(tray_slug)
    widths, unused = resolve_lane_widths(lanes, width_mm)
    calc_depth = min(depth_mm, DEPTH_CAP_MM)
    target = standard.target * 100 if standard.target else None
    compartments = [
        Compartment(
            label=lane.name or f"Lane {i}",
            lines=list(lane.lines),
            container_area_mm2=w * calc_depth,
            limit_pct=limit * 100,
            target_pct=target,
            kind="lane",
            inner_mm=w,
            remaining_width=lane.width_mm is None and len(lanes) > 1,
        )
        for i, (lane, w) in enumerate(zip(lanes, widths, strict=True), 1)
    ]
    merged, _ = merge_lines([c.lines for c in compartments])
    cable_area = sum(line.area_total_mm2 for line in merged)
    area = sum(c.container_area_mm2 for c in compartments)
    fill = cable_area / area

    min_width = None
    if len(lanes) == 1 and unused == 0:
        for candidate in _RACEWAY_WIDTHS_MM if tray_slug == "raceway" else TRAY_WIDTHS_MM:
            if cable_area / _area(candidate, depth_mm) <= limit + EPS:
                min_width = candidate
                break

    pulls = None
    if run is not None:
        groups = [(c.label, c.lines) for c in compartments if c.lines]
        pulls = pulling.PullSummary(run, [pulling.pull(label, ls, None, run)
                                          for label, ls in groups])  # fmt: skip
    return TrayFillResult(
        standard_slug=standard_slug,
        standard_label=standard.label,
        reference=standard.reference,
        tray_slug=tray_slug,
        tray_label=tray.label,
        width_mm=width_mm,
        depth_mm=depth_mm,
        calc_depth_mm=calc_depth,
        tray_area_mm2=area,
        lines=merged,
        lanes=compartments,
        lane_widths_mm=widths,
        unused_width_mm=unused,
        total_count=sum(line.count for line in merged),
        total_area_mm2=cable_area,
        fill_pct=fill * 100,
        limit_pct=limit * 100,
        target_pct=target,
        passes=all(c.passes for c in compartments),
        within_target=(all(c.within_target for c in compartments) if standard.target else None),
        max_area_mm2=area * limit,
        remaining_area_mm2=area * limit - cable_area,
        min_width_mm=min_width,
        cable_weight_kg_per_m=sum(line.weight_total_kg_per_m or 0.0 for line in merged),
        unweighted_count=sum(line.count for line in merged if line.weight_kg_per_m is None),
        load_rating_kg_per_m=rating_at_span(published, rated_span, load.span_m),
        load_basis=basis,
        pull=pulls,
        span_m=load.span_m,
        load_class=load_class,
        published_load_kg_per_m=published,
        rated_span_m=rated_span,
        tray_weight_kg_per_m=load.tray_weight_kg_per_m,
    )


@keywords("load_kg_per_m", "run", "load")
def calculate(
    standard_slug: str,
    tray_slug: str,
    width_mm: float,
    depth_mm: float,
    lines: Sequence[CableLine],
    *,
    load_kg_per_m: float | None = None,
    run: pulling.Run | None = None,
    load: LoadInput | None = None,
) -> TrayFillResult:
    """Fill for the whole tray as a single lane.

    Parameters
    ----------
    standard_slug
        The fill standard's slug.
    tray_slug
        The tray type's slug.
    width_mm
        The tray's width.
    depth_mm
        The tray's depth.
    lines
        The cables.
    load_kg_per_m
        A working load at the support span, short for ``load``.
    run
        The tray route, to work out the pull.
    load
        How the tray is supported and rated.

    Returns
    -------
    TrayFillResult
        The result.
    """
    return calculate_lanes(
        standard_slug,
        tray_slug,
        width_mm,
        depth_mm,
        [LaneInput(None, list(lines))],
        load_kg_per_m=load_kg_per_m,
        run=run,
        load=load,
    )
