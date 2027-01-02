"""The trapezes that hold a layout's overhead trays, conduit and services, as strut frames.

``trapezes(layout)`` turns the hung supports of ``pathways.components`` into frames of
``supports.frames``: a strut under each pathway on a pair of rods. With ``share=True``, pathways
that run side by side or one above another hang from one trapeze where their supports line up:
those at one height share its strut, and each other height is a tier of its own:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3600))
>>> for name, y, z in (("Data", 1000, 2800), ("Power", 1450, 2800), ("Fiber", 1000, 2400)):
...     lay.pathways.append(Pathway(name, ((500, y), (3500, y)), product="generic:ladder-12x4",
...                                 elevation_mm=z))
>>> len(trapezes(lay)), len(trapezes(lay, share=True))
(6, 2)
>>> t = trapezes(lay, share=True)[0]
>>> [(h.pathway, h.member) for h in t.holds]
[('Data', 'tier-1'), ('Power', 'tier-1'), ('Fiber', 'tier-2')]
>>> [m.length_mm for m in t.frame.members], len(t.frame.hangers)
([1008.8, 1008.8], 2)

Supports of two pathways don't always line up. Where a rod would go up through a pathway beside
its own, the shared trapeze's strut reaches past it on that side, so the rod passes outside:

>>> bus = Pathway("Busway", ((300, 1250), (3500, 1250)), 100, 3200, service="power")
>>> row = Layout(lay.floor, pathways=[lay.pathways[0], bus])
>>> for share in (False, True):
...     t = trapezes(row, share=share)[0]
...     print([h.pathway for h in t.holds], t.frame.members[0].length_mm, round(max(t.rods)[1]))
['Data'] 558.8 1249
['Data'] 706.4 1397

``check_trapezes`` puts the load on them and checks every strut, rod and anchor. With no cable
plan each tray counts at its own weight and its full rated load, the most anyone may put in it:

>>> t, r = check_trapezes(lay, share=True)[0]
>>> for p in r.problems:
...     print(p)
error (anchor-load): rod-1: the beam clamp holds 158.8 kg, over its 149.7 kg rating.
error (anchor-load): rod-2: the beam clamp holds 217.1 kg, over its 149.7 kg rating.

``fit_trapezes`` gives each one that is over the next size of rod and clamp that holds it:

>>> fitted = fit_trapezes(lay, share=True)
>>> [t.frame.hangers[0].size for t, _ in fitted], [p for _, r in fitted for p in r.problems]
(['3/4', '3/4'], [])

The pipes, busbars and busways of ``pathways.services`` hang with the trays, each at its own
weight and by its own spacing.

``pathways.assemblies.bom`` counts them, with ``share=True`` for shared ones.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..parts.assembly import Placement
from ..problems import Problem
from ..spaces.floor import TIER_MM
from ..supports.checks import FrameResult, Load, Rating, analyze, check_anchors, most_mm
from ..supports.frames import INSET_MM, OVERHANG_MM, ROD_TAIL_MM, Frame, Tier, trapeze
from ..supports.racking import rule
from ..supports.strut import SupportError, anchor, anchor_for, nut, profile, profiles, rods
from .components import (
    _TRAY_FILL,
    SNAP_MM,
    Component,
    ComponentError,
    Product,
    _clear_hangers,
    components,
    product,
    runs,
    support_loads,
    tray_load,
)
from .conduit_parts import empty_kg_per_m
from .services import as_pathways
from .tap_boxes import tap_kg_per_m

if TYPE_CHECKING:
    from ..spaces.floor import Layout
    from .routing import CablePlan
    from .tray import LoadInput

__all__ = ["TrapezeParts", "Held", "Trapeze", "trapeze_of", "trapezes",
           "rated_kg_per_m", "own_kg_per_m", "tributaries_mm", "carried_mm",
           "check_trapezes", "fit_trapezes", "is_over", "Spacing", "trapeze_spacing",
           "with_services"]  # fmt: skip

_LINE_UP_MM = 50.0  # supports this close along the run hang from one trapeze, about a strut's width
GAP_MM = 300.0  # the widest gap between two pathways side by side on one trapeze
ROD_GAP_MM = 40.0  # the least gap between two trays that a rod with its nuts and washers fits in
_NEXT_TO_END = 1.25  # what the middle support of three takes, over its halfway share
_PARALLEL_COS = 0.9999  # runs within about a degree of each other are parallel
_LEVEL_MM = 1.0  # undersides this close share a strut


@dataclass(frozen=True, slots=True)
class TrapezeParts:
    """What trapezes are made of: the strut's ``profile`` and ``hole`` pattern, the rods'
    ``size`` and the ``anchor`` type that holds them (``supports.strut``): with none given, the
    usual one for what is over the floor (``Structure.above``).

    ``tiers`` gives the strut of each tier from the top where they differ: two back to back under
    a heavy tray, or fiberglass (``41x41-frp-polyester``), which doesn't conduct, where a tray must
    stand off the building's steel. The rods are steel still. ``gap_rods`` puts a rod in every gap
    between trays side by side that all the tiers leave open, so a wide trapeze's struts span from
    tray to tray and not across all of them."""

    profile: str = "41x41-12ga"
    hole: str = "slotted"
    size: str = "3/8"
    anchor: str = ""
    tiers: tuple[str, ...] = ()
    gap_rods: bool = False


@dataclass(frozen=True, slots=True)
class Held:
    """A pathway on a trapeze: the support ``key`` it stands for, its ``pathway``, the frame's
    ``member`` under it, and where along that member it lies."""

    key: str
    pathway: str
    member: str
    start_mm: float
    end_mm: float


@dataclass(frozen=True, slots=True)
class Trapeze:
    """A trapeze in a layout: its ``frame``, across the run along its own x and at heights above
    the floor, where it is (``at``), and what it holds."""

    frame: Frame
    at: Placement
    holds: tuple[Held, ...]

    @property
    def key(self) -> str:
        """Its id: that of the support it is, when it holds one pathway, so that it has the same id
        drawn, modeled and counted; else ``trapeze:`` and the first support it stands for."""
        return self.holds[0].key if len(self.holds) == 1 else self.frame.name

    @property
    def rods(self) -> list[tuple[float, float]]:
        """Its hanger rods in plan."""
        return [self.at.point(h.x_mm, h.y_mm) for h in self.frame.hangers]


def _across(c: Component) -> tuple[float, float]:
    """The plan direction across the run a support is under."""
    u = c.arms[0] if c.arms else (1.0, 0.0)
    return u[1], -u[0]


def _offsets(a: Component, b: Component) -> tuple[float, float]:
    """How far ``b`` is from ``a``, across ``a``'s run and along it."""
    nx, ny = _across(a)
    dx, dy = b.points[0][0] - a.points[0][0], b.points[0][1] - a.points[0][1]
    return dx * nx + dy * ny, dy * nx - dx * ny


def _together(a: Component, b: Component) -> bool:
    (ax, ay), (bx, by) = _across(a), _across(b)
    if abs(ax * bx + ay * by) < _PARALLEL_COS or a.pathway == b.pathway:
        return False
    side, on = _offsets(a, b)
    return abs(on) <= _LINE_UP_MM and abs(side) - (a.width_mm + b.width_mm) / 2 <= GAP_MM


def _groups(hung: list[Component], share: bool) -> list[list[Component]]:
    if not share:
        return [[c] for c in hung]
    # those that can hang together are in squares of the floor that touch
    square = GAP_MM + _LINE_UP_MM + max((c.width_mm for c in hung), default=0.0)
    at = [(math.floor(c.points[0][0] / square), math.floor(c.points[0][1] / square)) for c in hung]
    left: dict[tuple[int, int], list[int]] = {}
    for n, where in enumerate(at):
        left.setdefault(where, []).append(n)
    out, taken = [], set()
    for first in range(len(hung)):
        if first in taken:
            continue
        taken.add(first)
        group = [first]
        for c in group:  # grows as it is read
            # Every support stays near the first, so a chain of them can't drift along the run.
            i, j = at[c]
            near = sorted(n for x in (i - 1, i, i + 1) for y in (j - 1, j, j + 1)
                          for n in left.get((x, y), ()) if n not in taken
                          and _together(hung[c], hung[n])
                          and abs(_offsets(hung[first], hung[n])[1]) <= _LINE_UP_MM)  # fmt: skip
            group += near
            taken.update(near)
        out.append([hung[n] for n in group])
    return out


def _gaps(spans: Sequence[tuple[float, float]], mid: float) -> list[float]:
    """The middle of each gap between trays side by side that a rod and its nuts fit in, from
    the trapeze's middle; trays above one another share the gaps they all leave."""
    out = []
    ordered = sorted(spans)
    end = ordered[0][1]
    for s, e in ordered[1:]:
        if s - end >= ROD_GAP_MM:
            out.append(round((s + end) / 2 - mid, 3))
        end = max(end, e)
    return out


@dataclass(frozen=True, slots=True)
class _Leg:
    """A straight length of an overhead pathway, which a rod must not go through."""

    pathway: str
    start: tuple[float, float]
    end: tuple[float, float]
    width_mm: float
    low_mm: float
    high_mm: float


def _legs(layout: Layout, parts: Sequence[Component]) -> list[_Leg]:
    size = {c.pathway: (c.width_mm, c.depth_mm) for c in parts if c.kind == "segment"}
    out = []
    for w in layout.pathways:
        if w.kind == "overhead":
            wide, deep = size.get(w.name, (w.width_mm, w.depth_mm))
            out += [_Leg(w.name, a, b, wide, w.elevation_mm, w.elevation_mm + deep)
                    for a, b in pairwise(w.points)]  # fmt: skip
    return out


def _beside(first: Component, legs: Sequence[_Leg], low_mm: float, high_mm: float
            ) -> list[tuple[float, float]]:  # fmt: skip
    """The span across the run of each leg that runs along it past ``first``, between two
    heights. One that crosses the run is left out: no width of strut gets a rod round it."""
    nx, ny = _across(first)
    x, y = first.points[0][:2]
    near = ROD_GAP_MM / 2
    out = []
    for g in legs:
        if g.high_mm <= low_mm or g.low_mm >= high_mm:
            continue
        (ax, ay), (bx, by) = ((px - x, py - y) for px, py in (g.start, g.end))
        a, b = sorted((ay * nx - ax * ny, by * nx - bx * ny))
        if b - a < _PARALLEL_COS * math.dist(g.start, g.end) or not a - near <= 0 <= b + near:
            continue
        side = ax * nx + ay * ny
        out.append((side - g.width_mm / 2, side + g.width_mm / 2))
    return out


def _in_a(spans: Sequence[tuple[float, float]], at: float) -> tuple[float, float] | None:
    """The span that a rod there goes through, or passes with no room for its nuts."""
    near = ROD_GAP_MM / 2
    return next((s for s in spans if s[0] - near < at < s[1] + near), None)


def _past_them(lo: float, hi: float, spans: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """What a trapeze from ``lo`` to ``hi`` must reach across for its outer rods to pass outside
    the ``spans``: each side goes out only as far as it has to."""
    rod = OVERHANG_MM - INSET_MM
    while hit := _in_a(spans, lo - rod):
        lo = hit[0]
    while hit := _in_a(spans, hi + rod):
        hi = hit[1]
    return lo, hi


def trapeze_of(group: Sequence[Component], made_of: TrapezeParts | None = None,
               legs: Sequence[_Leg] = ()) -> Trapeze:  # fmt: skip
    """One trapeze for supports that line up (one support, for a trapeze of its own). Its strut
    reaches past any of the ``legs`` of other pathways that its rods would go through."""
    made_of = made_of or TrapezeParts()
    first = group[0]
    spans = []
    for c in group:
        side = _offsets(first, c)[0]
        spans.append((side - c.width_mm / 2, side + c.width_mm / 2))
    levels: list[float] = []
    for z in sorted((c.points[1][2] for c in group), reverse=True):
        if not levels or levels[-1] - z > _LEVEL_MM:
            levels.append(z)
    top = max(c.points[0][2] for c in group)
    held = {c.pathway for c in group}
    struts = [*made_of.tiers[: len(levels)], *[made_of.profile] * len(levels)]
    foot = levels[-1] - profile(struts[len(levels) - 1]).height_mm - ROD_TAIL_MM
    others = _beside(first, [g for g in legs if g.pathway not in held], foot, top)
    lo, hi = _past_them(min(s for s, _ in spans), max(e for _, e in spans), others)
    nx, ny = _across(first)
    x, y = first.points[0][:2]
    mid = (lo + hi) / 2
    at = Placement(round(x + nx * mid, 3), round(y + ny * mid, 3), 0,
                   round(math.degrees(math.atan2(-ny, nx)) % 360, 6))  # fmt: skip
    inner = [x for x in _gaps(spans, mid) if not _in_a(others, x + mid)] if made_of.gap_rods else ()
    frame = trapeze(f"trapeze:{first.key}", [Tier(z, hi - lo) for z in levels], top,
                    profile=made_of.profile, hole=made_of.hole, size=made_of.size,
                    anchor=made_of.anchor or anchor_for(),
                    tier_profiles=made_of.tiers[:len(levels)],
                    inner_rods_mm=inner)  # fmt: skip
    start = frame.members[0].length_mm / 2 - (hi - lo) / 2
    holds = []
    for c, (s, e) in zip(group, spans, strict=True):
        tier = min(range(len(levels)), key=lambda i: abs(levels[i] - c.points[1][2])) + 1
        holds.append(Held(c.key, c.pathway, f"tier-{tier}", round(start + s - lo, 3),
                          round(start + e - lo, 3)))  # fmt: skip
    return Trapeze(frame, at, tuple(holds))


def with_services(layout: Layout, parts: Sequence[Component] | None = None
                  ) -> tuple[Layout, list[Component]]:  # fmt: skip
    """The layout with its pipes, busbars and busways of ``pathways.services`` among its pathways,
    and the parts of all of them, as the same trapezes hold them.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    parts
        Its ``pathways.components.components``, when they were found already.

    Returns
    -------
    tuple[Layout, list[Component]]
        A copy to work supports out from, not to draw or buy, and the parts: the layout's own
        first.
    """
    parts = components(layout) if parts is None else list(parts)
    if not layout.service_runs:
        return layout, parts
    ways = as_pathways(layout)
    more = components(replace(layout, pathways=ways, service_runs=[]))
    more = _clear_hangers(more, ways, layout.pathways)  # the layout's trays may pass over them
    whole = replace(layout, pathways=[*layout.pathways, *ways], service_runs=[])
    return whole, [*parts, *more]


def trapezes(layout: Layout, parts: Sequence[Component] | None = None, *, share: bool = False,
             made_of: TrapezeParts | None = None) -> list[Trapeze]:  # fmt: skip
    """The layout's trapezes, one for each hung support or, with ``share``, one for all the
    supports that line up: parallel runs, within ``_LINE_UP_MM`` of each other along the run and
    ``GAP_MM`` apart side by side. A shared trapeze whose rods would go up through a pathway
    beside its own is wide enough to pass it. Stands on the floor are left out.

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pathway components; ``components(layout)`` by default.
    share
        Hang pathways that line up from one trapeze.
    made_of
        The strut, rods and anchors; 1-5/8 in slotted strut on 3/8 in rods by default.

    Returns
    -------
    list[Trapeze]
        The trapezes, in the order of the first support each stands for.
    """
    layout, parts = with_services(layout, parts)
    hung = [c for c in parts if c.kind == "support" and c.mount == "trapeze"
            and c.points[0][2] > c.points[1][2]]  # fmt: skip
    legs = _legs(layout, parts) if share else ()
    made_of = _anchored(layout, made_of)
    return [trapeze_of(g, made_of, legs) for g in _groups(hung, share)]


@dataclass(frozen=True)
class _Hung:
    """A layout's hung supports for ``check_trapezes``, in the groups that share a trapeze, found
    once however many parts are tried on them."""

    layout: Layout
    parts: list[Component]
    groups: list[list[Component]]
    legs: Sequence[_Leg]
    length_mm: dict[str, float]


def _hung(layout: Layout, parts: Sequence[Component] | None, share: bool,
          holding: Container[str] | None = None) -> _Hung:  # fmt: skip
    """The supports of a layout; those of the trapezes ``holding`` one of some runs if given."""
    layout, parts = with_services(layout, parts)
    hung = [c for c in parts if c.kind == "support" and c.mount == "trapeze"
            and c.points[0][2] > c.points[1][2]]  # fmt: skip
    groups = _groups(hung, share)
    if holding is not None:
        groups = [g for g in groups if any(c.pathway in holding for c in g)]
    return _Hung(layout, parts, groups, _legs(layout, parts) if share else (), carried_mm(parts))


def _anchored(layout: Layout, made_of: TrapezeParts | None) -> TrapezeParts:
    """The parts with the usual anchor for what is over this floor, where none is chosen."""
    made_of = made_of or TrapezeParts()
    if made_of.anchor:
        return made_of
    return replace(made_of, anchor=anchor_for(layout.floor.structure.above))


def rated_kg_per_m(c: Component) -> float | None:
    """The most load a tray may carry at its support span, from ``components.tray_load``; None
    for a carrier with no rating (conduit, wireway).

    >>> from ictdesign.pathways.components import product
    >>> ladder = Component("k", "segment", "Ladder", "ladder", product("generic:ladder-12x4"),
    ...                    ((0, 0, 0), (1000, 0, 0)), 304.8, 101.6)
    >>> round(rated_kg_per_m(ladder), 1)
    74.4
    """
    from .tray import rating_at_span

    rated = _rated(c)
    return rating_at_span(*rated, c.product.span_m) if rated else None


def _rated(c: Component, rating: LoadInput | None = None) -> tuple[float, float] | None:
    """A tray's working load in kg/m and the span it is published at, in meters."""
    from .tray import LOAD_CLASSES, TRAY_TYPES

    kind = TRAY_TYPES.get(_TRAY_FILL.get(c.carrier, ""))
    if kind is None:
        return None
    load = rating or tray_load(c)
    if load.load_class is not None:
        found = LOAD_CLASSES[load.load_class.upper()]
        return found.load_kg_per_m, found.span_m
    if load.rating_kg_per_m is not None:
        return load.rating_kg_per_m, load.rating_span_m or load.span_m
    return kind.load_kg_per_m, kind.rated_span_m


_typical = rated_kg_per_m  # for functions with an argument of its name


def own_kg_per_m(c: Component) -> float:
    """What a meter of a pathway itself weighs, with nothing in it: its product's weight, a
    conduit's, or 25 kg for each square meter of a tray's plan area, an assumption of ours (rule
    ``tray-weight-kg-m2`` in ``data/racking.toml``).

    >>> from ictdesign.pathways.components import product
    >>> ladder = Component("k", "segment", "Ladder", "ladder", product("generic:ladder-12x4"),
    ...                    ((0, 0, 0), (1000, 0, 0)), 304.8, 101.6)
    >>> round(own_kg_per_m(ladder), 2)
    7.62
    """
    if c.product.kg_per_m is not None:
        return c.product.kg_per_m
    if c.product.conduit:
        return empty_kg_per_m(c.product)
    # a diagonal strut under a tee is longer than its tray is wide
    wide_mm = min(c.width_mm, c.product.width_mm) if c.kind == "support" else c.width_mm
    return rule("tray-weight-kg-m2") * wide_mm / 1000


def tributaries_mm(parts: Sequence[Component]) -> dict[str, float]:
    """The length of pathway each support carries, by its key: from halfway to the support
    before it to halfway to the next. The first and last carry to the run's end and on to the
    center of a fitting there. A riser's supports share its length evenly with the two that
    hold the bends at its ends. They add up to the whole pathway, for what hangs from a building
    in all, so a support under a wide fitting has none of it here; ``carried_mm`` is what to check
    each support for."""
    return dict.fromkeys(_under_fittings(parts), 0.0) | _lengths(parts, _halves)


def carried_mm(parts: Sequence[Component]) -> dict[str, float]:
    """The length of pathway to check each support for, by its key: as ``tributaries_mm``, or more
    where a tray that runs on over its supports leans on the ones in the middle
    (``supports.checks.most_mm``). The middle one of three takes up to 1.25 times the halfway
    share."""
    return _lengths(parts, most_mm) | _under_fittings(parts)


def _under_fittings(parts: Sequence[Component]) -> dict[str, float]:
    """What the supports under a wide fitting take of it, out to each of its mouths."""
    under: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "support" and c.key.startswith("fitting:"):
            under.setdefault(c.key.rsplit(":support:", 1)[0], []).append(c)
    out: dict[str, float] = {}
    for f in parts:
        if held := under.get(f.key):
            share = sum(map(f.reach_along, f.arms)) / len(held)
            out |= {c.key: round(share, 1) for c in held}
    return out


def _halves(at_mm: Sequence[float], start_mm: float, end_mm: float) -> list[float]:
    mids = [start_mm, *((a + b) / 2 for a, b in pairwise(at_mm)), end_mm]
    return [b - a for a, b in pairwise(mids)]


def _lengths(parts: Sequence[Component],
             share: Callable[[Sequence[float], float, float], list[float]]
             ) -> dict[str, float]:  # fmt: skip
    supports: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "support":
            supports.setdefault(c.key.split(":support:")[0], []).append(c)
    fittings = [c for c in parts if c.reach_mm > 0]
    out: dict[str, float] = {}
    for run in runs(parts):
        if run.kind == "riser":
            held = supports.get(run.key, ())
            out |= {c.key: round(run.length_mm / (len(held) + 1), 1) for c in held}
        if run.kind != "segment":
            continue
        a, b = run.points[0], run.points[1]
        found = sorted((math.dist(a[:2], c.points[0][:2]), c.key)
                       for c in supports.get(run.key, ()))  # fmt: skip
        if found:
            longs = share([t for t, _ in found], -_past(a, run, fittings),
                          run.length_mm + _past(b, run, fittings))  # fmt: skip
            out |= {key: round(v, 1) for (_, key), v in zip(found, longs, strict=True)}
    return out


def _past(end: tuple[float, float, float], run: Component, fittings: Sequence[Component]) -> float:
    """How far past a run's end it reaches into a fitting there, to the fitting's center."""
    for f in fittings:
        if run.pathway in (f.pathways or (f.pathway,)):
            away = math.dist(f.points[0], end)
            if abs(away - f.reach_mm) <= SNAP_MM:
                return away
    return 0.0


def check_trapezes(
    layout: Layout,
    parts: Sequence[Component] | None = None,
    *,
    plan: CablePlan | None = None,
    share: bool = False,
    made_of: TrapezeParts | None = None,
    kg_per_m: Mapping[str, float] | None = None,
    rated_kg_per_m: Mapping[str, float] | None = None,
    sag_ratio: float | None = None,
    anchor_kg: Mapping[str, float] | None = None,
    instead: bool = False,
) -> list[tuple[Trapeze, FrameResult]]:
    """Every trapeze with the load on its strut, rods and anchors, and what is over.

    Each support carries its pathway from halfway to the support before it to halfway to the
    next, or what it takes of a tray that runs on over them, if that is more (``carried_mm``),
    spread over the pathway's width. The pathway's own weight is in it (``own_kg_per_m``). A busway
    that names its product (``busway:track-1000a``) counts at its own weight, with that of the
    layout's ``tap_boxes`` on it, and so does each of its ``service_runs``, a pipe full of coolant.
    ``supports.checks`` says what is checked and what is not.

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pathway components; ``components(layout)`` by default.
    plan
        A ``pathways.routing.CablePlan``: load each pathway with the cables it routes there, in
        place of each tray's full rated load.
    share, made_of
        As for ``trapezes``.
    kg_per_m
        By a pathway's name, the weight of a tray itself, in place of our assumption
        (``own_kg_per_m``), or of the cables in a conduit or the tap boxes on a busway, in place of
        the layout's, whose own weight is always counted.
    rated_kg_per_m
        The most a pathway may hold in each meter, by its name, from its maker. Without it a tray
        counts at the typical rating of its kind (``rated_kg_per_m``), which a stronger tray, or one
        with closer supports, is rated above. A ``plan`` goes before both.
    instead
        Take ``kg_per_m`` as all the weight on those pathways, in place of each one's own and its
        rated or planned load. A conduit's own weight is still added.
    sag_ratio, anchor_kg
        As for ``supports.checks.analyze``.

    Returns
    -------
    list[tuple[Trapeze, FrameResult]]
        Each trapeze and its result, with the load each pathway counted at in ``ratings``. A
        pathway whose load isn't known, such as a conduit with no
        ``plan`` and no ``kg_per_m`` for its cables, is a ``load-unknown`` warning in it.
    """
    return _check(_hung(layout, parts, share), made_of=made_of, plan=plan, kg_per_m=kg_per_m,
                  rated_kg_per_m=rated_kg_per_m, sag_ratio=sag_ratio, anchor_kg=anchor_kg,
                  instead=instead)  # fmt: skip


def _check(hung: _Hung, *, made_of: TrapezeParts | None = None, plan: CablePlan | None = None,
           kg_per_m: Mapping[str, float] | None = None,
           rated_kg_per_m: Mapping[str, float] | None = None, sag_ratio: float | None = None,
           anchor_kg: Mapping[str, float] | None = None, instead: bool = False,
           ) -> list[tuple[Trapeze, FrameResult]]:  # fmt: skip
    """``check_trapezes`` for supports that were found already."""
    layout, parts, length_mm = hung.layout, hung.parts, hung.length_mm
    made_of = _anchored(layout, made_of)
    more = {**tap_kg_per_m(layout), **(kg_per_m or {})}
    most = rated_kg_per_m or {}
    unknown = sorted({*more, *most} - {w.name for w in layout.pathways})
    if unknown:
        raise ComponentError(f"No pathway named {', '.join(unknown)}.")
    by_key = {c.key: c for c in parts}
    planned: dict[str, float] = {}
    light: dict[str, int] = {}
    if plan is not None:
        for ld in support_loads(layout, plan, parts)[0]:
            planned[ld.key] = ld.cable_kg / ld.tributary_m if ld.tributary_m else 0.0
            light[ld.key] = ld.unweighted
    out = []
    for t in (trapeze_of(g, made_of, hung.legs) for g in hung.groups):
        loads, problems, ratings = [], [], []
        for h in t.holds:
            part = by_key[h.key]
            pipe, given = part.product.conduit, more.get(h.pathway)
            alone = part.product.kg_per_m is not None  # a busway or a pipe, all there is on it
            own = own_kg_per_m(part)
            if given is not None:
                own = own + given if pipe or alone else given
            held: float | None = 0.0
            if not (alone or (instead and given is not None)):
                if plan is not None:
                    held = planned.get(h.key, 0.0)
                else:
                    held = most.get(h.pathway) or _typical(part)
            if held is None and given is None:
                problems.append(Problem(
                    "load-unknown", f"What {h.pathway} holds isn't known, so {h.key} is checked "
                    f"with the empty {'conduit' if pipe else 'pathway'}: give the cables' weight "
                    "in kg_per_m.", (h.key, h.pathway), "warning"))  # fmt: skip
            if held:
                known = plan is not None or h.pathway in most
                ratings.append(Rating(h.pathway, round(held, 1), known, round(own, 1)))
            if light.get(h.key):
                problems.append(Problem(
                    "load-unknown", f"{light[h.key]} cables in {h.pathway} at {h.key} have no "
                    "known weight and are left out.", (h.key, h.pathway), "warning"))  # fmt: skip
            kg = ((held or 0.0) + own) * length_mm[h.key] / 1000
            loads.append(Load(h.member, kg, h.start_mm, h.end_mm, h.pathway))
        r = analyze(t.frame, loads, sag_ratio=sag_ratio, anchor_kg=anchor_kg)
        above = layout.floor.structure.above
        if above:
            problems = [*check_anchors(t.frame, above), *problems]
        elif any(anchor(a.anchor).structure == "steel" for a in r.anchors):
            r = replace(
                r,
                unchecked=(
                    *r.unchecked,
                    "whether there is steel overhead for its "
                    "beam clamps: give the floor's structure what is above",
                ),
            )
        out.append((t, replace(r, problems=(*r.problems, *problems), ratings=tuple(ratings))))
    return out


def is_over(r: FrameResult) -> bool:
    """Whether a part of a trapeze is over its rating; a load nobody knows doesn't count, nor an
    anchor of the wrong kind, which no larger part puts right."""
    return any(p.kind not in ("load-unknown", "anchor-structure") for p in r.problems)


def _has_nut(size: str, gauge: int) -> bool:
    try:
        nut(size, gauge)
    except SupportError:
        return False
    return True


def _heavier(made_of: TrapezeParts) -> Iterator[TrapezeParts]:
    """The parts from these up: each larger rod that the anchor and the channel nuts come for,
    then the same with two struts back to back."""
    rated = {s for s, _ in anchor(made_of.anchor).loads_kg}
    gauge = profile(made_of.profile).gauge
    sizes = [s for s in rods() if s in rated and _has_nut(s, gauge)]
    sizes = sizes[sizes.index(made_of.size) :] if made_of.size in sizes else [made_of.size]
    double = f"{made_of.profile}-double"
    for strut in (made_of.profile, *([double] if double in profiles() else [])):
        for size in sizes:
            yield replace(made_of, profile=strut, size=size)


def fit_trapezes(layout: Layout, parts: Sequence[Component] | None = None, *,
                 made_of: TrapezeParts | None = None, **how: Any
                 ) -> list[tuple[Trapeze, FrameResult]]:  # fmt: skip
    """Every trapeze on the lightest parts that hold its load: a larger rod with its anchor and
    nuts first, then two struts back to back too.

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pathway components; ``components(layout)`` by default.
    made_of
        The lightest parts to use. Its ``anchor`` type stays, as that goes by the structure
        above, and so do the struts named in ``tiers``.
    how
        The other arguments of ``check_trapezes``, such as ``share`` and ``kg_per_m``.

    Returns
    -------
    list[tuple[Trapeze, FrameResult]]
        Each trapeze and its result. One that nothing here holds keeps the heaviest parts tried,
        and its problems.
    """
    return fit_hung(layout, parts, made_of=made_of, **how)


def fit_hung(layout: Layout, parts: Sequence[Component] | None = None, *,
             holding: Container[str] | None = None, share: bool = False,
             made_of: TrapezeParts | None = None, **how: Any
             ) -> list[tuple[Trapeze, FrameResult]]:  # fmt: skip
    """``fit_trapezes`` for the trapezes that hold at least one of some runs, by their names."""
    hung = _hung(layout, parts, share, holding)
    out: list[tuple[Trapeze, FrameResult]] = []
    over = list(range(len(hung.groups)))
    for tried in _heavier(_anchored(layout, made_of)):
        found = _check(replace(hung, groups=[hung.groups[i] for i in over]), made_of=tried, **how)
        if out:
            for i, x in zip(over, found, strict=True):
                out[i] = x
        else:
            out = found
        over = [i for i in over if is_over(out[i][1])]
        if not over:
            break
    return out


@dataclass(frozen=True, slots=True)
class Spacing:
    """How far apart trapezes may stand: ``max_mm``, what ``governs`` it, and every limit found
    (``limits_mm``), from the one that governs up."""

    max_mm: float
    governs: str
    limits_mm: tuple[tuple[str, float], ...]


_WHY = {"bending": "the strut's bending", "sag": "the strut's sag", "weld": "the strut's welds",
        "nut-pull-out": "the channel nuts", "rod-load": "the rods"}  # fmt: skip


def trapeze_spacing(tray: Product | str, kg_per_m: float, *, tiers: int = 1,
                    rating: LoadInput | None = None, limit_mm: float | None = None,
                    drop_mm: float = 1000.0, made_of: TrapezeParts | None = None,
                    sag_ratio: float | None = None,
                    anchor_kg: Mapping[str, float] | None = None) -> Spacing:  # fmt: skip
    """The greatest distance between trapezes for a straight run of tray and its load.

    It is the least of three things: the longest span at which the tray still carries the load
    (its rating falls with the square of the span), the length of run one trapeze's strut, rods
    and anchors hold, and the tray's usual support span. A trapeze is taken to carry half the
    span each side of it, and a quarter more, for the one next to a run's end
    (``supports.checks.most_mm``). Supports at fittings, splices and the run's
    ends are closer than this: ``pathways.components`` places those.

    >>> s = trapeze_spacing("generic:ladder-12x4", 40)
    >>> round(s.max_mm), s.governs
    (3658, "the tray's usual support span")

    A heavier class of ladder (NEMA VE 1 class 12C) carries more, so what holds it governs:

    >>> from ictdesign.pathways.tray import LoadInput
    >>> s = trapeze_spacing("generic:ladder-24x4", 110, rating=LoadInput(load_class="12C"))
    >>> round(s.max_mm), s.governs
    (2153, 'the anchors')

    Parameters
    ----------
    tray
        The tray, or its key in the pathway catalog.
    kg_per_m
        The load along it, in kg/m: the cables, and the tray's own weight.
    tiers
        How many such trays hang one above another on the same rods.
    rating
        The tray's rating, from its data sheet or its NEMA VE 1 class; its type's typical
        rating by default.
    limit_mm
        The longest span allowed, in place of the product's ``span_m``.
    drop_mm
        The length of the rods.
    made_of
        The trapeze's strut, rods and anchors.
    sag_ratio, anchor_kg
        As for ``supports.checks.analyze``.

    Returns
    -------
    Spacing
        The distance and what sets it. ``max_mm`` is 0 where the load is more than the tray is
        rated for at any span.
    """
    t = tray if isinstance(tray, Product) else product(tray)
    if not (math.isfinite(kg_per_m) and kg_per_m > 0):
        raise ComponentError("The load must be more than 0 kg/m.")
    limit = t.span_m * 1000 if limit_mm is None else limit_mm
    if not limit > 0:
        raise ComponentError("The longest span must be more than 0 mm.")
    if tiers < 1:
        raise ComponentError("A trapeze must hold at least one tier.")
    usual = "the tray's usual support span" if limit_mm is None else "the longest span allowed"
    found = [(usual, limit)]
    probe = Component("spacing", "segment", t.name, t.carrier, t,
                      ((0, 0, 0), (1000, 0, 0)), t.width_mm, t.depth_mm)  # fmt: skip
    rated = _rated(probe, rating)
    if rated is not None:
        load, span_m = rated
        most = span_m * 1000 * math.sqrt(load / kg_per_m) if kg_per_m <= load else 0.0
        found.append(("the tray's rated load", most))
    made_of = made_of or TrapezeParts()
    frame = trapeze("spacing", [Tier(3000 + TIER_MM * i, t.width_mm) for i in range(tiers)],
                    3000 + TIER_MM * (tiers - 1) + drop_mm,
                    profile=made_of.profile, hole=made_of.hole, size=made_of.size,
                    anchor=made_of.anchor or anchor_for(),
                    tier_profiles=made_of.tiers[:tiers])  # fmt: skip
    start = (frame.members[0].length_mm - t.width_mm) / 2
    # Every check grows in a straight line with the load, so two loads give each its limit.
    none, some = (
        _used(analyze(frame, [Load(m.name, kg, start, start + t.width_mm) for m in frame.members],
                      sag_ratio=sag_ratio, anchor_kg=anchor_kg))
        for kg in (0, 100)
    )  # fmt: skip
    for what, used in some.items():
        per_kg = (used - none.get(what, 0.0)) / 100
        if per_kg > 0:
            holds_kg = max(1 - none.get(what, 0.0), 0) / per_kg
            found.append((what, holds_kg / kg_per_m * 1000 / _NEXT_TO_END))
    found.sort(key=lambda f: f[1])
    return Spacing(found[0][1], found[0][0], tuple(found))


def _used(r: FrameResult) -> dict[str, float]:
    """The most used of each kind of check, as a fraction of its limit, by what it is on."""
    out: dict[str, float] = {}
    for what, value, limit in (
        *((_WHY[c.kind], c.value, c.limit) for c in r.checks),
        *(("the anchors", a.load_kg, a.rated_kg) for a in r.anchors),
    ):
        out[what] = max(out.get(what, 0.0), value / limit)
    return out
