"""What a hall plan puts on its structure: loads at rest, on the move and hung overhead, held
against what the floor and the roof are rated for (#980).

``structural_loads`` takes a layout from the hall planner and what its cabinets weigh when full
(``RackWeight``), and works out:

* **At rest**: each cabinet on its footprint, on its footprint with half of the aisles beside it
  (or all of the floor to a wall), and on one foot, and the average over the hall.
* **On the move**: the most one wheel brings on the floor along the routes of
  ``planning.floor.equipment``, for a cabinet, a lift or any other ``Load``, with its impact.
* **Overhead**: each tray's weight per meter with its cables now, and with every tray tier filled
  to the limit; the load on each support; and what hangs from the structure above, in the square
  where the most of it hangs. Trays on racking load the floor through its posts instead.

``FloorRatings`` are the structural engineer's to give. A rating left out is assumed from
``data/structural_loads.toml``: the result still says how the hall compares, but as a warning, and
``assumptions`` names who has to confirm it. The type of floor decides which ratings govern.

These are the loads to hand to the structural engineer, not a design of the slab or the roof.
``load_types`` lists the other loads on a building, by their type in ASCE 7. A how-to guide,
[Check a hall's structural loads](https://www.ictdesign.dev/howto/structural-loads/), goes with it.

>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Hall", rect(0, 0, 6000, 4000)))
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [Rack(kind, name=f"GPU{i}") for i in range(1, 5)]
>>> _ = hall.row(racks, (1200, 1500), group=RackGroup("row-1", "Row 1"))
>>> weights = [RackWeight.of_system("GPU*", "dgx-gb200")]
>>> found = structural_loads(hall, weights, FloorRatings(distributed_kn_m2=12, concentrated_kn=9))
>>> rack = found.heaviest
>>> rack.weight_kg, rack.footprint_kn_m2, rack.with_aisles_kn_m2, rack.foot_kn
(1471.9, 22.48, 6.01, 3.61)
>>> [(c.name, c.load_value, c.rating_value, c.ok) for c in found.checks]
[('Cabinet and half its aisles', 6.01, 12, True), ('One foot of a cabinet', 3.61, 9, True)]
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import FORCE_N, by_slug, rows, value
from ..draw import Drawing, Layer, Polyline, Rect, Style, Text, text_width
from ..geometry.plan import Box, grow_box
from ..pathways.components import components
from ..pathways.racking import load_kg_per_m
from ..pathways.tap_boxes import tap_kg_per_m
from ..pathways.trapezes import rated_kg_per_m, tributaries_mm
from ..precision import EPS, fmt, within
from ..problems import Problem
from ..spaces.capacity import Parameter
from ..spaces.floor import Layout, Structure
from ..spaces.floor_checks import over_ratings
from ..units import STANDARD_GRAVITY, lb_to_kg, psf_to_pa
from .power_cooling import TAGS, _around, _round_up, _row_areas, _wrapped
from .reference import PlanningError

if TYPE_CHECKING:
    from ..supports.makers_grids import Hung
    from ..supports.racking import PostLoad
    from .floor.equipment import EquipmentRoutes
    from .floor.pod_cables import PodCabling
    from .floor.raised import RaisedHall
    from .power_cooling import Gear

__all__ = ["FLOOR_TYPES", "FloorRatings", "HallLoads", "HangingLoad", "LoadCheck", "LoadType",
           "MovingLoad", "OverheadLoad", "RackAtRest", "RackWeight", "add_loads", "load_types",
           "structural_loads"]  # fmt: skip

FLOOR_TYPES = tuple(by_slug("structural_loads", "floor_type"))
"""The kinds of floor: ``slab-on-grade``, ``suspended-slab`` and ``raised-floor``."""


def _rule(slug: str) -> float:
    return float(by_slug("structural_loads", "rule")[slug]["value"])


def _kn(kg: float) -> float:
    return kg * STANDARD_GRAVITY / 1000


# --- what goes in --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RackWeight:
    """What each cabinet named ``racks`` weighs with everything in it (``*`` stands for any
    letters). ``source`` says where the number comes from; ``assumed`` marks it as still to be
    confirmed."""

    racks: str
    weight_kg: float
    source: str = ""
    assumed: bool = True

    def __post_init__(self) -> None:
        if not 0 < self.weight_kg < math.inf:
            raise PlanningError(f"{self.racks}: {self.weight_kg} kg is not a cabinet's weight.")

    @classmethod
    def of_system(cls, racks: str, slug: str) -> RackWeight:
        """The weight of a rack-scale system, from ``data/structural_loads.toml``.

        Parameters
        ----------
        racks
            The cabinets' names, with ``*`` for any letters.
        slug
            The system, such as ``dgx-gb200``.

        Returns
        -------
        RackWeight
            Its weight fully loaded, and the document that gives it.

        Raises
        ------
        PlanningError
            No row has that system's weight.
        """
        known = by_slug("structural_loads", "rack")
        if slug not in known:
            raise PlanningError(f"No weight is known for “{slug}”; there are: {', '.join(known)}. "
                                "Give the maker's weight_kg.")  # fmt: skip
        r = known[slug]
        return cls(racks, round(lb_to_kg(r["weight_lb"]), 1), r["source"])


@dataclass(frozen=True, slots=True)
class FloorRatings:
    """What the floor and the structure above carry, from the structural engineer: a load spread
    over the floor, a load on one point, a load on one wheel, and a load hung from above. Each one
    left as None is assumed. ``floor_type`` is one of ``FLOOR_TYPES``. On a raised floor these are
    the ratings of the slab under it; its panels have their own. ``source`` names the drawing or
    the letter they come from."""

    floor_type: str = "suspended-slab"
    distributed_kn_m2: float | None = None
    concentrated_kn: float | None = None
    rolling_kn: float | None = None
    hanging_kn_m2: float | None = None
    source: str = ""

    def __post_init__(self) -> None:
        if self.floor_type not in FLOOR_TYPES:
            raise PlanningError(f"A floor is a {', '.join(FLOOR_TYPES[:-1])} or {FLOOR_TYPES[-1]}, "
                                f"not “{self.floor_type}”.")  # fmt: skip
        given = self.distributed_kn_m2, self.concentrated_kn, self.rolling_kn, self.hanging_kn_m2
        if any(v is not None and not 0 < v < math.inf for v in given):
            raise PlanningError("A floor's ratings are above zero.")


# field, its row in the data, its value there, and its unit
_RATINGS = (
    ("distributed_kn_m2", "distributed", "kN/m²"),
    ("concentrated_kn", "concentrated", "kN"),
    ("rolling_kn", "rolling", "kN"),
    ("hanging_kn_m2", "hanging", "kN/m²"),
)


@dataclass(frozen=True, slots=True)
class LoadType:
    """A type of load a building is designed for: its ``name``, the ``chapter`` of ASCE 7-22 it is
    in, who supplies it, what it means in a hall (``here``), and its ``value`` in the supplier's
    words, empty until they give one."""

    slug: str
    name: str
    chapter: str
    supplier: str
    here: str
    source: str
    value: str = ""


def load_types(given: Mapping[str, str] | None = None) -> tuple[LoadType, ...]:
    """Every type of load on the structure, for a list to go through with its engineers.

    Parameters
    ----------
    given
        The values they have given, by the type's slug, such as
        ``{"snow": "0.96 kN/m², drawing S-001"}``.

    Returns
    -------
    tuple[LoadType, ...]
        One for each type, in the order of ASCE 7's chapters.

    Raises
    ------
    PlanningError
        No type has a slug that was given.

    >>> [t.slug for t in load_types({"snow": "0.96 kN/m²"}) if t.value]
    ['snow']
    """
    given = given or {}
    every = rows("structural_loads", "load")
    if unknown := sorted(set(given) - {r["slug"] for r in every}):
        raise PlanningError(f"No type of load is called {', '.join(unknown)}; there are: "
                            f"{', '.join(r['slug'] for r in every)}.")  # fmt: skip
    return tuple(LoadType(r["slug"], r["name"], r["chapter"], r["supplier"], r["here"],
                          r["source"], given.get(r["slug"], "")) for r in every)  # fmt: skip


# --- what comes out ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RackAtRest:
    """A cabinet standing still: its weight, its load over its own footprint, over its footprint
    with half of the aisles beside it, and on one of its feet, all level."""

    name: str
    weight_kg: float
    footprint_kn_m2: float
    with_aisles_kn_m2: float
    foot_kn: float
    box_mm: Box


@dataclass(frozen=True, slots=True)
class MovingLoad:
    """A load on its way in: the most one of its wheels brings on the floor (``wheel_kn``), the
    same with its ``impact_factor`` (``design_kn``), and its longest route, when it was routed."""

    name: str
    weight_kg: float
    wheel_kn: float
    impact_factor: float
    design_kn: float
    route_m: float | None = None
    door: str = ""
    lines: tuple[tuple[tuple[float, float], ...], ...] = ()


@dataclass(frozen=True, slots=True)
class OverheadLoad:
    """A tray, busway or pipe overhead, in kg per meter: its own weight on every tray tier, its
    ``cables_kg_per_m`` now at the heaviest place, and ``full_kg_per_m``, all of it with every tray
    tier filled to its limit. ``rated_kg_per_m`` is the most its trays may carry, None when not
    known. ``support_kn`` is the most one support takes when they are full, and ``hung`` is false
    when all of its supports stand on racking."""

    name: str
    tray_tiers: int
    own_kg_per_m: float
    cables_kg_per_m: float
    full_kg_per_m: float
    rated_kg_per_m: float | None
    support_kn: float
    hung: bool


@dataclass(frozen=True, slots=True)
class HangingLoad:
    """What hangs from the structure above, trays, services and the devices given: ``weight_kg``
    in all with every tray full, and the load in the square where the most of it hangs
    (``box_mm``)."""

    weight_kg: float
    most_kn_m2: float
    box_mm: Box


@dataclass(frozen=True, slots=True)
class LoadCheck:
    """One load held against a rating: its ``name``, what brings it (``of``), the
    ``load_value`` and the ``rating_value`` in ``unit``. ``assumed`` says
    that nobody has given that rating yet, and ``governs`` that it decides for
    this type of floor."""

    kind: str
    name: str
    of: str
    load_value: float
    rating_value: float
    unit: str
    ok: bool
    assumed: bool = False
    governs: bool = True

    @property
    def used_pct(self) -> float:
        """The load as a share of the rating."""
        return round(100 * self.load_value / self.rating_value, 1)


@dataclass(frozen=True)
class HallLoads:
    """What ``structural_loads`` found. ``racks`` are the cabinets at rest, ``moves`` the loads on
    the move, ``overhead`` the trays and services, ``hanging`` what the structure above carries, or
    None. The cooling units and power racks of the hall are among the ``racks``.
    ``average_kn_m2`` is the weight of all the cabinets and racking over the floor. ``checks`` hold
    them against ``ratings``, with every rating filled in; ``assumptions`` are the numbers someone
    has to confirm, by name, and ``problems`` what is over its rating or unknown. A load over a
    rating that is only assumed, or that doesn't govern this type of floor, is a warning."""

    layout: Layout
    ratings: FloorRatings
    racks: tuple[RackAtRest, ...]
    moves: tuple[MovingLoad, ...]
    overhead: tuple[OverheadLoad, ...]
    hanging: HangingLoad | None
    average_kn_m2: float
    checks: tuple[LoadCheck, ...]
    assumptions: dict[str, Parameter]
    problems: tuple[Problem, ...]

    @property
    def heaviest(self) -> RackAtRest | None:
        """The cabinet that loads its floor the most, with half of its aisles."""
        return max(self.racks, key=lambda r: r.with_aisles_kn_m2, default=None)

    @property
    def ok(self) -> bool:
        """Nothing is over a rating that was given and governs."""
        return not any(p.is_error for p in self.problems)


# --- the work ------------------------------------------------------------------------------


def _settle(r: FloorRatings) -> tuple[FloorRatings, dict[str, Parameter]]:
    """The ratings with every gap filled, and what filled them."""
    given: dict[str, Any] = {}
    out: dict[str, Parameter] = {}
    for field, slug, unit in _RATINGS:
        if getattr(r, field) is None:
            row = by_slug("structural_loads", "rating")[slug]
            n = (row[field] if field in row
                 else round((value(row, slug, FORCE_N) or 0.0) / 1000, 2))  # fmt: skip
            given[field] = n
            out[field] = Parameter(n, "structural", "assumed", row["source"],
                                   f"{row['name'].lower()} up to {n:g} {unit}")  # fmt: skip
    return replace(r, **given), out


def _at_rest(
    layout: Layout,
    weights: Sequence[RackWeight],
    feet: int,
    kinds: Mapping[str, str],
    assumed: dict[str, Parameter],
    problems: list[Problem],
) -> list[RackAtRest]:
    areas = _row_areas(layout, _rule("aisle-share-mm"), to_wall=1.0)
    out, rated, empty, used = [], [], [], set()
    for p in layout.racks:
        name, kind = p.rack.name, p.rack.rack_type
        called = (name, kinds.get(name, name))
        w = next((x for x in weights if any(fnmatchcase(c, x.racks) for c in called)), None)
        if w is not None:
            kg = w.weight_kg
            used.add(w)
        elif kind.max_weight_kg is not None:
            kg = kind.max_weight_kg + (kind.weight_kg or 0.0)
            rated.append((name, kg))
        else:
            kg = p.weight_kg
            empty.append(name)
        x0, y0, x1, y1 = p.box_mm
        kn = _kn(kg)
        out.append(RackAtRest(name, kg, round(kn / ((x1 - x0) * (y1 - y0) / 1e6), 2),
                              round(kn / areas[name], 2), round(kn / feet, 2),
                              p.box_mm))  # fmt: skip
    for w in weights:
        if w in used and w.assumed:
            assumed[f"weight of {w.racks}"] = Parameter(
                w.weight_kg, "owner", "assumed", w.source, f"{w.racks} {w.weight_kg:,g} kg"
            )
    if rated:
        kg = max(kg for _, kg in rated)
        assumed["weight of other cabinets"] = Parameter(
            kg, "owner", "assumed", "All that their type is rated to hold",
            f"{len(rated):,} other cabinets as full as they may be, up to {kg:,g} kg")  # fmt: skip
    if empty:
        problems.append(Problem("weight-unknown", f"{len(empty):,} cabinets have no weight given "
                                f"and count with what is in them now, such as {empty[0]}.",
                                tuple(empty), "warning"))  # fmt: skip
    return out


def _gear(layout: Layout, gear: Sequence[Gear], racks: Sequence[RackAtRest], feet: int,
          assumed: dict[str, Parameter], problems: list[Problem]) -> list[RackAtRest]:  # fmt: skip
    """The cooling units and power racks at rest, with half of the aisles their row has."""
    in_row = {p.group.name: p.rack.name for p in layout.racks if p.group}
    at = {r.name: r for r in racks}
    out, unknown = [], []
    for g in gear:
        kg = g.item.weight_kg or g.item.max_weight_kg
        if kg is None:
            unknown.append(g.name)
            continue
        x0, y0, x1, y1 = g.box_mm
        kn, own = _kn(kg), (x1 - x0) * (y1 - y0) / 1e6
        area = own
        near = at.get(in_row.get(g.row, ""))
        if near and near.with_aisles_kn_m2 and near.footprint_kn_m2:
            area = own * near.footprint_kn_m2 / near.with_aisles_kn_m2
        out.append(RackAtRest(g.name, kg, round(kn / own, 2), round(kn / area, 2),
                              round(kn / feet, 2), g.box_mm))  # fmt: skip
    if out:
        kinds = dict.fromkeys(f"{g.item.name} {g.item.weight_kg or g.item.max_weight_kg:,g} kg"
                              for g in gear if g.name not in unknown)  # fmt: skip
        assumed["weight of cooling units"] = Parameter(
            max(r.weight_kg for r in out), "mechanical", "assumed", gear[0].item.source,
            f"{', '.join(kinds)}, on {feet} feet each")  # fmt: skip
    if unknown:
        problems.append(Problem("weight-unknown", f"{len(unknown):,} of the units on the floor "
                                f"have no weight and are left out, such as {unknown[0]}.",
                                tuple(unknown), "warning"))  # fmt: skip
    return out


def _on_the_move(routes: Iterable[EquipmentRoutes], impact_factor: float) -> list[MovingLoad]:
    out = []
    for r in routes:
        ends: dict[str, list[str]] = defaultdict(list)
        for p in r.layout.racks:
            ends[p.group.name if p.group else p.rack.name].append(p.rack.name)
        stopped = {x.rack for x in r.cut_off}
        lines = []
        for names in ends.values():  # the far end of each row: together they cover the way in
            there = [r.to_rack(n) for n in dict.fromkeys((names[0], names[-1])) if n not in stopped]
            if there:
                lines.append(max(there, key=lambda x: x.length_mm).points)
        far = r.longest
        out.append(MovingLoad(r.load.name, r.load.weight_kg, round(r.load.wheel_kn, 2),
                              impact_factor, round(r.load.wheel_kn * impact_factor, 2),
                              round(far.length_m, 2) if far else None,
                              far.door if far else "", tuple(lines)))  # fmt: skip
    return out


def _cables(
    cabling: PodCabling | None,
) -> tuple[dict[str, tuple[int, float, float]], list[str], dict[tuple[str, int], float]]:
    """For each tray, its tray tiers, the most its cables weigh now in kg/m, all tray tiers
    together, and in one tray tier filled to its limit; the assemblies with no weight given; and
    each tray tier filled to its limit where they are of several sizes."""
    if cabling is None:
        return {}, [], {}
    kg: dict[str, float] = {}
    guessed = []
    for name, a in cabling.assemblies.items():
        if a.cable.weight_kg_per_m is None:
            guessed.append(name)
            kg[name] = math.pi / 4 * (a.cable.od_mm / 1000) ** 2 * _rule("cable-density-kg-m3")
        else:
            kg[name] = a.cable.weight_kg_per_m
    area = {n: math.pi / 4 * a.cable.od_mm**2 for n, a in cabling.assemblies.items()}
    # what all of a tray's section is, from its fullest place, where rounding counts the least
    sized = {w.name for w in cabling.layout.pathways if w.upper}
    each: dict[tuple[str, int], float] = defaultdict(float)
    section: dict[tuple[str, int], float] = {}
    for s in sorted(cabling.stretches(), key=lambda s: s.fill.fill_pct):
        if s.fill.fill_pct:
            taken = sum(area[c] * n for c, n in s.fill.loads)
            tier = s.fill.tier if s.fill.pathway in sized else 0
            section[s.fill.pathway, tier] = taken / s.fill.fill_pct * 100
    tiers: dict[str, set[int]] = defaultdict(set)
    step: dict[str, dict[float, float]] = defaultdict(lambda: defaultdict(float))
    full: dict[str, float] = defaultdict(float)
    for s in cabling.stretches():
        f, w = s.fill, sum(kg[c] * n for c, n in s.fill.loads)
        tiers[f.pathway].add(f.tier)
        step[f.pathway][s.start_mm] += w
        step[f.pathway][s.end_mm] -= w
        filled = sum(area[c] * n for c, n in f.loads)
        most = (f.limit_pct or 0) / 100 * section.get(
            (f.pathway, f.tier if f.pathway in sized else 0), 0.0)  # fmt: skip
        # a tray over its limit stays as heavy as it is
        full[f.pathway] = max(full[f.pathway], w * max(most / filled, 1.0))
        if f.pathway in sized:
            k = (f.pathway, f.tier)
            each[k] = max(each[k], w * max(most / filled, 1.0))
    out = {}
    for tray, at in step.items():
        now = most = 0.0
        for x in sorted(at):
            now += at[x]
            most = max(most, now)
        out[tray] = (len(tiers[tray]), most, full[tray])
    return out, sorted(guessed), each


def _strips(layout: Layout, cabling: PodCabling | None, kg_per_m: Mapping[str, float],
            assumed: dict[str, Parameter], problems: list[Problem]
            ) -> tuple[list[OverheadLoad], list[tuple[Box, float]]]:  # fmt: skip
    """The trays and services overhead, and the strips of them that hang, each with its weight."""
    parts = components(layout)
    length = tributaries_mm(parts)
    cables, guessed, each = _cables(cabling)
    if guessed:
        assumed["cable_kg_per_m"] = Parameter(
            _rule("cable-density-kg-m3"), "telecom", "assumed",
            by_slug("structural_loads", "rule")["cable-density-kg-m3"]["source"],
            f"weight of {', '.join(guessed)} from its diameter")  # fmt: skip
    by: dict[str, list[Any]] = defaultdict(list)
    for c in parts:
        if c.kind == "support":
            by[c.pathway].append(c)
    taps = tap_kg_per_m(layout)
    out: list[OverheadLoad] = []
    strips: list[tuple[Box, float]] = []
    unknown, weak, unweighed = [], [], False
    for w in layout.pathways:
        if w.kind != "overhead" or not by[w.name]:
            continue
        given = next((v for k, v in kg_per_m.items() if fnmatchcase(w.name, k)), None)
        first = by[w.name][0]
        given = first.product.kg_per_m if given is None else given
        rated = rated_kg_per_m(first)
        tiers, now, one = cables.get(w.name, (1, 0.0, None))
        tray = bool(w.product) and rated is not None  # cables are laid in a power tray too
        if w.service == "power" and given is None and not tray:
            unknown.append(w.name)
            continue
        if w.service == "power" and not tray:  # a busway: its weight, and nothing laid in it
            own, one, rated = (given or 0.0) + taps.get(w.name, 0.0), 0.0, None
        else:
            own = load_kg_per_m(first, given) - (rated or 0.0)
            unweighed |= given is None
            one = rated or 0.0 if one is None else one
        own, whole = tiers * own, tiers * one
        if w.upper:  # a tray's own weight goes with its width; an empty one may be filled
            stack = [w.tray_tier(n) for n in range(1, max(tiers, len(w.upper) + 1) + 1)]
            own *= sum(t.width_mm for t in stack) / w.width_mm / tiers
            whole = sum(each.get((w.name, n), one) for n in range(1, len(stack) + 1))
            tiers = len(stack)
        total = own + whole
        most, hung = 0.0, False
        for c in by[w.name]:
            m = length.get(c.key, 0.0) / 1000
            most = max(most, total * m)
            if c.mount.startswith("racking:"):
                continue
            hung = True
            (x, y, _), (ux, uy) = c.points[0], c.arms[0]
            dx, dy = ((m * 500, c.width_mm / 2) if abs(ux) >= abs(uy)
                      else (c.width_mm / 2, m * 500))  # fmt: skip
            strips.append(((x - dx, y - dy, x + dx, y + dy), total * m))
        if rated is not None and not within(one, rated):
            weak.append((one / rated, w.name, one, rated))
        out.append(OverheadLoad(w.name, tiers, round(own, 1), round(now, 1),
                                round(total, 1), None if rated is None else round(rated, 1),
                                round(_kn(most), 2), hung))  # fmt: skip
    for r in layout.service_runs:
        if r.elevation_mm < 0:
            continue  # under a raised floor: on the slab, and nothing hangs
        on = any(k.levels_mm[-1] + 1.0 >= r.elevation_mm and _meet(k.box_mm, r.box_mm)
                 for k in layout.racking)  # fmt: skip
        each_m = r.kg_per_m + taps.get(r.name, 0.0)
        kg = each_m * math.dist(*r.points) / 1000
        if not on:
            strips.append((r.box_mm, kg))
        out.append(OverheadLoad(r.name, 1, round(each_m, 1), 0.0, round(each_m, 1), None,
                                0.0, not on))  # fmt: skip
    if weak:
        _, name, one, rated = max(weak)
        problems.append(Problem("tray", f"{len(weak):,} trays would carry more cable than they are "
                                f"rated for if filled to the limit, {name} the most: {one:.0f} "
                                f"kg/m in a tray rated for {rated:.0f}. Choose stronger trays, "
                                "closer supports or a lower limit.", tuple(n for _, n, *_ in weak),
                                "warning"))  # fmt: skip
    if unknown:
        problems.append(Problem("load-unknown", f"{len(unknown):,} busways or power trays have no "
                                f"weight and are left out, such as {unknown[0]}: give it in "
                                "kg_per_m.", tuple(unknown), "warning"))  # fmt: skip
    if unweighed:
        row = by_slug("racking", "rule")["tray-weight-kg-m2"]
        assumed["tray_kg_per_m2"] = Parameter(row["value"], "telecom", "assumed", row["source"],
                                              f"trays of {row['value']:g} kg/m²")  # fmt: skip
    return out, strips


def _meet(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _hanging(layout: Layout, strips: Sequence[tuple[Box, float]]) -> HangingLoad | None:
    """The weight in each square of the ceiling, from the room's corner, and the heaviest."""
    if not strips:
        return None
    size, (ox, oy, rx, ry) = _rule("hanging-cell-mm"), layout.floor.bounds
    nx, ny = (max(1, math.ceil(v / size - EPS)) for v in (rx - ox, ry - oy))
    cells: dict[tuple[int, int], float] = defaultdict(float)
    for (x0, y0, x1, y1), kg in strips:
        whole = (x1 - x0) * (y1 - y0)
        if whole <= 0:
            continue
        for i in range(math.floor((x0 - ox) / size), math.floor((x1 - ox) / size) + 1):
            for j in range(math.floor((y0 - oy) / size), math.floor((y1 - oy) / size) + 1):
                a = min(x1, ox + (i + 1) * size) - max(x0, ox + i * size)
                b = min(y1, oy + (j + 1) * size) - max(y0, oy + j * size)
                if a > 0 and b > 0:  # what reaches past a wall counts in the square inside it
                    at = min(max(i, 0), nx - 1), min(max(j, 0), ny - 1)
                    cells[at] += kg * a * b / whole
    (i, j), kg = max(cells.items(), key=lambda c: (c[1], -c[0][1], -c[0][0]))
    box = ox + i * size, oy + j * size, ox + (i + 1) * size, oy + (j + 1) * size
    # the squares at the far walls keep their full size: a sliver there isn't a heavy place
    return HangingLoad(round(sum(kg for _, kg in strips), 1),
                       round(_kn(kg) / (size * size / 1e6), 2), box)  # fmt: skip


def structural_loads(layout: Layout, weights: Sequence[RackWeight] = (),
                     ratings: FloorRatings | None = None, *, cabling: PodCabling | None = None,
                     routes: Iterable[EquipmentRoutes] = (), raised: RaisedHall | None = None,
                     posts: Iterable[PostLoad] = (), kg_per_m: Mapping[str, float] | None = None,
                     impact_factor: float | None = None, kinds: Mapping[str, str] | None = None,
                     gear: Sequence[Gear] = (), hung: Sequence[Hung] = ()
                     ) -> HallLoads:  # fmt: skip
    """Work out what a hall puts on its floor and on the structure above, and check it.

    Parameters
    ----------
    layout
        The hall with its cabinets, its trays and its racking up.
    weights
        What the cabinets weigh when full; the first that matches a cabinet's name counts. Any other
        is taken to hold all that its type is rated for.
    ratings
        What the floor and the structure above carry. What is left out is assumed.
    cabling
        The cables in the trays. Without it, each tray counts with its full rated load.
    routes
        The routes of each load that has to get in (``planning.floor.equipment``), such as a
        cabinet on its mover or a lift.
    raised
        The raised floor under the hall (``planning.floor.raised``), which checks its panels under
        every foot and wheel. The ratings are then the slab's.
    posts
        What each racking post puts on the floor (``RackingFit.posts``).
    kg_per_m
        What a pathway weighs itself, by its name, with ``*`` for any letters. A busway that
        names its product (``busway:track-1000a``) has its weight already; others need it.
    impact_factor
        What a wheel's load is multiplied by for joints and sills.
    kinds
        The kind of each cabinet, by its name; ``weights`` may then name kinds.
    gear
        The cooling units and power racks on the floor (``PowerCooling.gear``), each at its weight
        in service.
    hung
        What else hangs from the structure above, such as cameras and lights
        (``planning.floor.hang.drop_loads``).

    Returns
    -------
    HallLoads
        The loads, the checks and what was assumed.

    Raises
    ------
    PlanningError
        ``impact_factor`` is below 1, or the floor is a raised one and isn't given, or the other
        way round.
    """
    given = ratings or FloorRatings(floor_type="raised-floor" if raised else "suspended-slab")
    if (given.floor_type == "raised-floor") != (raised is not None):
        raise PlanningError("A raised-floor needs its panels checked: give raised, from "
                            "planning.floor.raised.check_raised, and only then.")  # fmt: skip
    r, assumed = _settle(given)
    if impact_factor is None:
        impact_factor = _rule("impact")
        assumed["impact"] = Parameter(impact_factor, "structural", "assumed",
                                      by_slug("structural_loads", "rule")["impact"]["source"],
                                      f"moving loads times {impact_factor:g}")  # fmt: skip
    if not 1 <= impact_factor < math.inf:
        raise PlanningError(f"An impact factor of {impact_factor:g} would make a load lighter: "
                            "give 1 or more.")  # fmt: skip
    problems: list[Problem] = []
    feet = max(layout.floor.structure.casters, 1)
    racks = _at_rest(layout, weights, feet, kinds or {}, assumed, problems)
    if gear:
        stood = _gear(layout, gear, racks, feet, assumed, problems)
        racks += stood
        if raised and stood:
            most = fmt(max(x.weight_kg for x in stood), "mass_kg", commas=True, places=0)
            what = ("cooling units, power racks and rear doors"
                    if any(g.item.kind == "rear-door" for g in gear)
                    else "cooling units and power racks")  # fmt: skip
            problems.append(Problem("gear-on-floor", f"The raised floor isn't checked under "
                                    f"{len(stood):,} {what}, up to {most} each: "
                                    "ask its maker, or stand them on the slab.",
                                    tuple(x.name for x in stood), "warning"))  # fmt: skip
    moves = _on_the_move(routes, impact_factor)
    overhead, strips = _strips(layout, cabling, kg_per_m or {}, assumed, problems)
    hanging = _hanging(layout, strips + [(grow_box(h.box, 0.5), h.kg) for h in hung])
    if hanging is None:
        assumed.pop("hanging_kn_m2", None)
    if not moves:
        assumed.pop("impact", None)
    if not moves or raised:
        assumed.pop("rolling_kn", None)
    posts = tuple(posts)

    assert r.distributed_kn_m2 is not None
    assert r.hanging_kn_m2 is not None
    floor = Structure(r.distributed_kn_m2, r.concentrated_kn, r.rolling_kn, casters=feet)
    governs = by_slug("structural_loads", "floor_type")[r.floor_type]["governs"]
    checks: list[LoadCheck] = []

    def hold(kind: str, name: str, of: str, load: float) -> None:
        field, _, unit = next(x for x in _RATINGS if x[1] == kind)
        rating = getattr(r, field)
        if kind == "hanging":
            ok = within(load, rating)
        else:
            ask = {"distributed": "spread_kn_m2", "concentrated": "foot_kn", "rolling": "wheel_kn"}
            ok = not over_ratings(floor, **{ask[kind]: load})
        guess, decides = field in assumed, kind == "hanging" or kind in governs
        checks.append(LoadCheck(kind, name, of, load, rating, unit, ok, guess, decides))
        if ok:
            return
        carries = "structure above" if kind == "hanging" else "floor"
        says = (f"{name}, {of}: {load:g} {unit} is over the {rating:g} {unit} "
                + (f"assumed for the {carries}. Ask the structural engineer for its rating."
                   if guess else f"the {carries} is rated for."))  # fmt: skip
        if not decides:
            says += " On this type of floor other loads govern, so take it as advice."
        problems.append(Problem(kind, says, (of,), "warning" if guess or not decides else "error",
                                assumed[field].source if guess else given.source))  # fmt: skip

    if racks:
        top = max(racks, key=lambda x: x.with_aisles_kn_m2)
        own = 0.0
        if raised:
            from ..spaces.raised_floor import floor_rule

            own = round(psf_to_pa(floor_rule("dead-load-psf")) / 1000, 2)
        more = " with the raised floor" if raised else ""
        hold("distributed", f"Cabinet and half its aisles{more}", top.name,
             round(top.with_aisles_kn_m2 + own, 2))  # fmt: skip
        if not raised:
            foot = max(racks, key=lambda x: x.foot_kn)
            hold("concentrated", "One foot of a cabinet", foot.name, foot.foot_kn)
    if raised:
        p = raised.result.heaviest
        hold("concentrated", "One pedestal", p.name, round(p.load_kn, 2))
        problems += [replace(x, kind=f"raised-floor {x.kind}") for x in raised.problems]
    if posts:
        post = max(posts, key=lambda x: x.down_kg)
        at = f"at {fmt(post.x_mm, 'x_mm', False)}, {fmt(post.y_mm, 'y_mm')}"
        hold("concentrated", "One racking post", at,
             round(_kn(post.down_kg), 2))  # fmt: skip
    if moves and not raised:
        m = max(moves, key=lambda x: x.design_kn)
        hold("rolling", "One wheel on the way in", m.name, m.design_kn)
    if hanging:
        x0, y0, x1, y1 = hanging.box_mm
        hold("hanging", "Hung load where there is the most",
             f"over {x0 / 1000:g} to {x1 / 1000:g} m, {y0 / 1000:g} to {y1 / 1000:g} m",
             hanging.most_kn_m2)  # fmt: skip
    if not any(c.kind == "concentrated" for c in checks):
        assumed.pop("concentrated_kn", None)
    if not racks:
        assumed.pop("distributed_kn_m2", None)
    weight = sum(x.weight_kg for x in racks) + sum(p.down_kg for p in posts)
    problems.sort(key=lambda p: not p.is_error)
    return HallLoads(layout, r, tuple(racks), tuple(moves), tuple(overhead), hanging,
                     round(_kn(weight) / layout.floor.area_m2, 2), tuple(checks), assumed,
                     tuple(problems))  # fmt: skip


# --- drawing -------------------------------------------------------------------------------

_LOAD_COLORS = ("#dbe7f3", "#a9c6e3", "#6d9fcd", "#3474ae", "#174a7c")  # light to dark: more load
WAY, _HUNG = "#c2410c", "#7e22ce"


def add_loads(d: Drawing, found: HallLoads, *, layer: str = "structural-loads") -> Drawing:
    """Shade each row of a floor plan by the load it puts on the floor, draw where the
    heaviest wheel rolls in and the square where the most hangs, and write the checks below.

    Parameters
    ----------
    d
        The plan of ``found.layout``, from ``spaces.floor.floor_plan``.
    found
        The loads.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the loads added.
    """
    d.layers.setdefault(layer, Layer(label="Structural loads"))
    # the trays' tags would cover the shades; each tray keeps its name as its title
    d.layers[TAGS] = replace(d.layers.get(TAGS, Layer()), visible=False)
    d.styles |= {f"load-{n}": Style(fill=c) for n, c in enumerate(_LOAD_COLORS, 1)}
    bounds = d.bounds()
    if bounds is None or not found.racks:
        return d
    size = max((bounds[2] - bounds[0]) / 140, 60)
    step = _round_up(max(r.with_aisles_kn_m2 for r in found.racks) / len(_LOAD_COLORS))
    runs: list[tuple[int, list[RackAtRest]]] = []  # neighbors in a row with one shade
    group = dict.fromkeys((r.name for r in found.racks), "")
    group |= {p.rack.name: p.group.name if p.group else "" for p in found.layout.racks}
    for r in found.racks:
        n = min(max(math.ceil(r.with_aisles_kn_m2 / step - EPS), 1), len(_LOAD_COLORS))
        last = runs[-1] if runs else None
        if (last and last[0] == n and group[r.name] and group[r.name] == group[last[1][-1].name]
                and _beside(last[1][-1].box_mm, r.box_mm)):  # fmt: skip
            last[1].append(r)
        else:
            runs.append((n, [r]))
    for n, run in runs:
        x0, y0, x1, y1 = _around(r.box_mm for r in run)
        most = max(r.with_aisles_kn_m2 for r in run)
        names = " to ".join(dict.fromkeys((run[0].name, run[-1].name)))
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=f"load-{n}", layer=layer,
                   title=f"{names}: up to {most:g} kN/m² with half the aisles"))  # fmt: skip
    drawn: set[tuple[Any, Any]] = set()
    if found.moves:
        m = max(found.moves, key=lambda x: x.design_kn)  # the others go much the same way
        for line in m.lines:
            for a, b in pairwise(line):
                if (a, b) not in drawn:
                    drawn.add((a, b))
                    d.add(Polyline((a, b), stroke=WAY, width=size / 4, layer=layer,
                                   title=f"{m.name}: {m.design_kn:g} kN on one wheel"))  # fmt: skip
    if found.hanging:
        x0, y0, x1, y1 = found.hanging.box_mm
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill="none", stroke=_HUNG, width=size / 4, layer=layer,
                   title=f"Most hung load: {found.hanging.most_kn_m2:g} kN/m²"))  # fmt: skip
    x, y = bounds[0], bounds[3] + size * 1.5
    says = "Cabinet with half its aisles, kN/m²:"
    d.add(Text(x, y + size / 2, says, size, anchor="start", layer=layer))
    x += text_width(says, size) + size
    keys = [(c, "none", f"{step * i:g} to {step * (i + 1):g}") for i, c in enumerate(_LOAD_COLORS)]
    if drawn:
        keys.append(("none", WAY, f"{m.name} rolls here"))
    if found.hanging:
        keys.append(("none", _HUNG, "most hung load"))
    for fill, stroke, says in keys:
        d.add(Rect(x, y, size * 1.5, size, fill=fill, stroke=stroke, width=size / 5, layer=layer))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
        x += size * 3.5 + text_width(says, size)
    y += size * 2.4
    for c in found.checks:
        verdict = "within" if c.ok else "OVER"
        rating = "an assumed" if c.assumed else "the rated"
        says = (f"{c.name}, {c.of}: {c.load_value:g} {c.unit}, {verdict} {rating} "
                f"{c.rating_value:g} {c.unit} ({c.used_pct:g} %)")  # fmt: skip
        d.add(Text(bounds[0], y + size / 2, says, size, anchor="start", layer=layer,
                   color="#111827" if c.ok else "#b91c1c"))  # fmt: skip
        y += size * 1.5
    if open_ := [a.note for a in found.assumptions.values() if a.status != "confirmed"]:
        names = "; ".join(open_)
        d = _wrapped(d, f"Assumed, to be confirmed: {names}.", bounds[0], y + size * 0.4,
                     bounds[2] - bounds[0], size, layer)  # fmt: skip
    return d.fit(size) if d.view else d


def _beside(a: Box, b: Box) -> bool:
    """Whether two cabinets touch, side by side in a row."""
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3]) < 1.0
