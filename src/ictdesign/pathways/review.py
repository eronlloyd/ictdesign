"""One object around a whole pathway route that checks all of it and shows where each issue is.

``route(layout, name)`` wraps a pathway, a list of pathways or a whole pathway system
(``pathways.systems``) in the class for its type: a ``TrayRoute`` for ladder, basket, solid,
ventilated and channel tray and for runway, a ``ConduitRoute`` for conduit, or a ``HookRoute`` for
J-hooks, loops and the other open supports. The route knows every piece it is made of
(``parts``), how long it is, what it weighs at most and how far apart its trapezes may stand,
and ``review`` runs every check the library has for that type.

What ``review`` returns are ``Issue`` records: the ``problem``, as every check gives it, and
*where* it is, as geometry above the plan: a ``point`` (a support), a ``line`` (the run that is
overloaded) or an ``area`` (the bend or the floor space at fault).

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3800, keepouts=[duct]))
>>> lay.pathways.append(Pathway("T-1", ((500, 1500), (6000, 1500), (8000, 4000)),
...                             product="generic:ladder-12x4", elevation_mm=2600))
>>> tray = route(lay, "T-1")
>>> tray.family, len(tray.parts), round(tray.length_mm)
('tray', 9, 8702)
>>> for i in tray.review():
...     print(i.number, i.shape, i.problem)
1 area error (tray-obstructed): T-1 runs through Duct (duct): go around, over or under it.
2 area warning (tray-angle): T-1 turns 51 degrees, and bends are commonly made at 30, 45, 60 and \
90: move the turn.
3 point warning (support-clash): A hanger rod of pathway:T-1:1:support:2 runs through Duct (duct): \
move the support along the tray or hang it from a bridge across.

``mark`` draws the issues on a plan, or on a 3D view given that view's projection, each with
its number:

>>> from ictdesign.pathways.detail import pathway_plan
>>> plan = mark(pathway_plan(lay), tray.review())

**A new pathway type** is a subclass of ``Route`` that names its ``carriers`` and lists its
``checks``: functions that take the route and what it carries, and return problems. The
geometry comes from what each problem refers to, so a check only has to name the part.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import pairwise
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from ..errors import ICTDesignError
from ..geometry.plan import bounding_box, clip_to_box, inside
from ..precision import fmt
from ..problems import Placed, Problem
from .components import (
    VERTICAL_KINDS,
    Component,
    carrier_of,
    check_ends,
    check_fittings,
    check_supports,
    check_waterfalls,
    check_widths,
    components,
    fitting_outline,
    runs,
)
from .firestop import check as check_firestop
from .firestop import penetrations
from .joints import check_joints
from .moves import check_moves
from .trapezes import Spacing, check_trapezes, rated_kg_per_m, trapeze_spacing

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..draw import Drawing
    from ..draw.sheets import Table
    from ..spaces.floor import Layout, Pathway
    from .routing import CablePlan
    from .tray import LoadInput

__all__ = ["Carried", "ConduitRoute", "HookRoute", "Issue", "RacewayRoute", "Route",
           "RouteError", "TrayRoute", "issue_table", "mark", "route"]  # fmt: skip

Point = tuple[float, float]
Point3 = tuple[float, float, float]
Shape = Literal["point", "line", "area"]
_WIDTH_TOLERANCE = 0.05  # a 12 in tray may be drawn 300 mm wide
COLORS = {"error": "#c2255c", "warning": "#e8590c"}  # not red: red is power and hot aisles


class RouteError(ICTDesignError):
    """Pathways that don't make one route the library can check."""


@dataclass(frozen=True, slots=True)
class Carried:
    """What a route is checked for: a routed cable ``plan``, or ``kg_per_m`` along each pathway
    by its name, or nothing, where each tray counts at its full rated load. ``rating`` is the
    tray's rating from its data sheet, where that isn't its type's typical one.

    For conduits and J-hooks, ``cables`` lists what is in each pathway, by its name, and
    ``held_by`` names what holds them up: one of ``conduit_supports.supports_for`` or of
    ``jhooks.fasteners``. ``maker`` is whose J-hooks they are, and ``low_c`` and ``high_c`` are the
    coldest and the hottest a PVC conduit will be."""

    plan: CablePlan | None = None
    kg_per_m: Mapping[str, float] = field(default_factory=dict)
    rating: LoadInput | None = None
    cables: Mapping[str, Sequence[CableLine]] = field(default_factory=dict)
    held_by: str = ""
    maker: str = ""
    low_c: float = 10.0
    high_c: float = 32.0


@dataclass(frozen=True, slots=True)
class Issue:
    """One issue on a route: its ``number`` on the drawings and in the table, the ``problem``,
    and where it is: ``points`` in plan coordinates with z above the floor, which are one
    ``point``, a ``line`` or the outline of an ``area``."""

    number: int
    problem: Problem
    shape: Shape
    points: tuple[Point3, ...]

    @property
    def at(self) -> Point3:
        """The middle of it, where its number goes."""
        if self.shape == "line":
            half = sum(math.dist(a, b) for a, b in pairwise(self.points)) / 2
            for a, b in pairwise(self.points):
                d = math.dist(a, b)
                if d and half <= d:
                    x, y, z = (p + (q - p) * half / d for p, q in zip(a, b, strict=True))
                    return x, y, z
                half -= d
        n = len(self.points)
        x, y, z = (sum(p[i] for p in self.points) / n for i in range(3))
        return x, y, z

    def record(self) -> dict[str, Any]:
        """The issue as plain data, with its geometry as GeoJSON gives it."""
        pts = [[round(v, 1) for v in p] for p in self.points]
        geometry = {"point": {"type": "Point", "coordinates": pts[0]},
                    "line": {"type": "LineString", "coordinates": pts},
                    "area": {"type": "Polygon", "coordinates": [[*pts, pts[0]]]}}  # fmt: skip
        p = self.problem
        return {"number": self.number, "kind": p.kind, "severity": p.severity,
                "message": p.message, "refs": list(p.refs), "source": p.source,
                "geometry": geometry[self.shape]}  # fmt: skip


@dataclass(frozen=True)
class Route:
    """A whole route of one type of pathway: its ``name``, the ``layout`` it is in and the
    ``pathways`` it runs along. ``route`` makes one of the right subclass."""

    layout: Layout
    name: str
    pathways: tuple[Pathway, ...]

    family: ClassVar[str] = ""
    carriers: ClassVar[frozenset[str]] = frozenset()
    checks: ClassVar[tuple[Callable[[Route, Carried], Sequence[Problem]], ...]] = ()

    @cached_property
    def names(self) -> frozenset[str]:
        """The names of its pathways."""
        return frozenset(w.name for w in self.pathways)

    @cached_property
    def all_parts(self) -> list[Component]:
        """Every pathway component of the layout, this route's or not."""
        return components(self.layout)

    @cached_property
    def parts(self) -> list[Component]:
        """Every piece the route is made of, supports included."""
        return [c for c in self.all_parts if self.names & {c.pathway, *c.pathways}]

    @property
    def length_mm(self) -> float:
        """The length of its pathways, along their centerlines."""
        return sum(math.dist(a, b) for w in self.pathways for a, b in pairwise(w.points))

    def review(self, carried: Carried | None = None) -> list[Issue]:
        """Everything wrong with the route, errors first, each with its place.

        Parameters
        ----------
        carried
            What it carries; its full rated load by default.

        Returns
        -------
        list[Issue]
            The issues, numbered from 1.
        """
        carried = carried or Carried()
        found: dict[tuple[Any, ...], Problem] = {}
        for check in self.checks:
            for p in check(self, carried):
                if self._mine(p):
                    found.setdefault((p.kind, p.message, p.refs), p)
        order = sorted(found.values(), key=lambda p: not p.is_error)  # keeps each check's order
        return [Issue(n, p, *self._place(p)) for n, p in enumerate(order, 1)]

    @cached_property
    def _by_key(self) -> dict[str, Component]:
        return {c.key: c for c in (*runs(self.parts), *self.parts)}

    def _mine(self, p: Problem) -> bool:
        """Whether a problem of the layout is about this route."""
        return any(r in self._by_key or r in self.names or (isinstance(r, str) and self._part(r))
                   for r in p.refs)  # fmt: skip

    def _part(self, ref: str) -> Component | None:
        """The part a reference names, or the one it is a piece of."""
        while ref:
            if ref in self._by_key:
                return self._by_key[ref]
            ref = ref.rpartition(":")[0]
        return None

    def _place(self, p: Problem) -> tuple[Shape, tuple[Point3, ...]]:
        """Where a problem is, from what gives its place most closely: its own point or area,
        then the parts it names, then the pathway."""
        at = getattr(p, "area_mm", None)
        if at:
            return "area", at
        at = getattr(p, "at_mm", None)
        refs = [r for r in p.refs if isinstance(r, str)]
        part = next((c for r in refs if (c := self._part(r))), None)
        way = next((w for w in self.pathways if w.name in refs), None)
        if at is not None:
            z = part.points[-1][2] if part else way.elevation_mm if way else 0.0
            return "point", ((*at[:2], at[2] if len(at) > 2 else z),)
        if part is not None:
            return _part_shape(part)
        if way is None:  # a name of this route's system
            way = self.pathways[0]
        return "line", tuple((x, y, way.elevation_mm) for x, y in way.points)


def _part_shape(c: Component) -> tuple[Shape, tuple[Point3, ...]]:
    """Where a part is: a straight piece's centerline, a fitting's outline, or the point a
    support holds.

    Parameters
    ----------
    c
        The part.

    Returns
    -------
    tuple[str, tuple]
        ``point``, ``line`` or ``area``, and its points.
    """
    if c.kind in ("segment", "riser"):
        return "line", tuple(c.points[:2])
    x, y, z = c.points[-1]
    if c.kind in ("bend", "tee", "cross"):
        return "area", tuple((px, py, z) for px, py in fitting_outline(c)[0])
    if c.kind in VERTICAL_KINDS or c.kind == "reducer":
        h, r = c.width_mm / 2, max(c.reach_mm, c.width_mm / 2)
        ux, uy = c.arms[0] if c.arms else (1.0, 0.0)
        return "area", tuple((x + ux * r * i - uy * h * j, y + uy * r * i + ux * h * j, z)
                             for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)))  # fmt: skip
    return "point", ((x, y, z),)


def _whole(
    check: Callable[..., Sequence[Problem]],
) -> Callable[[Route, Carried], Sequence[Problem]]:
    """A check of a whole layout, as a check of a route."""

    def run(r: Route, _: Carried) -> Sequence[Problem]:
        return check(r.layout)

    return run


def _supports(r: Route, _: Carried) -> list[Problem]:
    return check_supports(r.layout, r.all_parts, share=True)


def _plan(_: Route, carried: Carried) -> list[Problem]:
    """What routing the cables found: fill, bends too tight, drops."""
    return list(carried.plan.problems) if carried.plan is not None else []


def _obstructed(r: Route, _: Carried) -> list[Problem]:
    """Where the route runs through a keepout that is in its way."""
    out: list[Problem] = []
    for w in r.pathways:
        prod = carrier_of(w)[1]
        z0, z1 = w.elevation_mm, w.elevation_mm + prod.depth_mm
        for k in r.layout.floor.keepouts:
            if z1 <= k.z_min_mm or (k.z_max_mm is not None and z0 >= k.z_max_mm):
                continue
            for a, b in pairwise(w.points):
                shared = _shared(a, b, prod.outer_mm / 2, k.outline)
                if shared is None or any(inside(shared[0], o) for o in k.openings):
                    continue
                out.append(Placed(f"{r.family}-obstructed", f"{w.name} runs through {k.name} "
                                  f"({k.kind}): go around, over or under it.", (w.name, k.name),
                                  area_mm=tuple((x, y, z1) for x, y in shared[1])))  # fmt: skip
    return out


def _shared(a: Point, b: Point, half: float, outline: Sequence[Point]
            ) -> tuple[Point, list[Point]] | None:  # fmt: skip
    """The part of an outline within ``half`` of the run from ``a`` to ``b``, with its middle;
    None where they don't overlap by more than a millimeter."""
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    turned = [((x - a[0]) * ux + (y - a[1]) * uy, (y - a[1]) * ux - (x - a[0]) * uy)
              for x, y in outline]  # fmt: skip
    ring = clip_to_box(turned, (0.0, -half, length, half))
    if len(ring) < 3:
        return None
    x0, y0, x1, y1 = bounding_box(ring)
    if x1 - x0 <= 1 or y1 - y0 <= 1:
        return None

    def back(s: float, t: float) -> Point:
        return a[0] + s * ux - t * uy, a[1] + s * uy + t * ux

    return back((x0 + x1) / 2, (y0 + y1) / 2), [back(*q) for q in ring]


def _firestop(r: Route, _: Carried) -> list[Problem]:
    at = {p.tag: (p.x_mm, p.y_mm) for p in penetrations(r.layout)}
    height = {w.name: w.elevation_mm for w in r.pathways}
    out: list[Problem] = []
    for p in check_firestop(r.layout):
        tag, *others = p.refs
        way = next((o for o in others if o in height), None)
        if tag in at and way:
            out.append(Placed(p.kind, p.message, (way, *p.refs), p.severity, p.source,
                              at_mm=(*at[tag], height[way])))  # fmt: skip
    return out


def _overloaded(r: Route, carried: Carried) -> list[Problem]:
    """Runs that carry more than the tray is rated for at its support span."""
    from .trapezes import _rated
    from .tray import rating_at_span

    out: list[Problem] = []
    first = {c.pathway: c for c in reversed(r.parts) if c.kind == "segment"}
    for w in r.pathways:
        c, kg = first.get(w.name), carried.kg_per_m.get(w.name)
        if c is None or kg is None:
            continue
        rated = _rated(c, carried.rating)
        most = rating_at_span(*rated, c.product.span_m) if rated else rated_kg_per_m(c)
        if most is not None and kg > most:
            out.append(Problem("tray-load", f"{c.pathway} carries "
                               f"{kg:.0f} kg/m, over the "
                               f"{most:.0f} kg/m it is rated for at a "
                               f"{fmt(c.product.span_m, 'span_m', places=2)} "
                               "span: use a heavier class, or a second tray.",
                               (w.name,)))  # fmt: skip
    return out


def _sized(r: Route, _: Carried) -> list[Problem]:
    """Pathways whose width isn't their tray's, which plans and floor checks go by."""
    out: list[Problem] = []
    for w in r.pathways:
        prod = carrier_of(w)[1]
        if w.product and abs(w.width_mm - prod.width_mm) > _WIDTH_TOLERANCE * prod.width_mm:
            out.append(Problem("tray-width", f"{w.name} is {fmt(w.width_mm, 'mm')} wide "
                               f"and its tray, {prod.name}, is {fmt(prod.width_mm, 'mm')}: "
                               "give the pathway its tray's width.", (w.name,),
                               "warning"))  # fmt: skip
    return out


def _trapezes(r: Route, carried: Carried) -> list[Problem]:
    """Every trapeze that is over its strut's, rods' or anchors' rating, marked where it hangs."""
    out: list[Problem] = []
    more = {n: kg for n, kg in carried.kg_per_m.items() if n in r.names}
    # A load given for a pathway stands in for its tray's rated load, so it is not added to it.
    for t, result in check_trapezes(r.layout, r.all_parts, plan=carried.plan, share=True,
                                    kg_per_m=more, instead=True):  # fmt: skip
        held = [h for h in t.holds if h.pathway in r.names]
        if not held:
            continue
        x, y = t.at.x_mm, t.at.y_mm
        for p in result.problems:
            part = next((c for c in r.parts if c.key == held[0].key), None)
            z = part.points[-1][2] if part else 0.0
            out.append(Placed(p.kind, f"{held[0].pathway}, {held[0].key.rpartition(':')[2]}: "
                              f"{p.message}", (held[0].key,), p.severity, p.source,
                              at_mm=(x, y, z)))  # fmt: skip
    return out


@dataclass(frozen=True)
class TrayRoute(Route):
    """A route of cable tray, of any kind, or cable runway."""

    family: ClassVar[str] = "tray"
    carriers: ClassVar[frozenset[str]] = frozenset(
        ("ladder", "basket", "solid", "ventilated", "channel", "runway")
    )
    checks: ClassVar[tuple[Callable[[Route, Carried], Sequence[Problem]], ...]] = (
        _obstructed, _sized, _whole(check_moves), _whole(check_ends), _whole(check_fittings),
        _whole(check_widths),
        _supports, _whole(check_waterfalls), _whole(check_joints), _firestop, _plan, _overloaded,
        _trapezes,
    )  # fmt: skip

    def spacing(self, kg_per_m: float, *, rating: LoadInput | None = None,
                **parts: Any) -> dict[str, Spacing]:  # fmt: skip
        """The greatest distance between trapezes along each of its pathways, by name.

        Parameters
        ----------
        kg_per_m
            The load along the route: cables and tray.
        rating
            The tray's rating, as for ``trapezes.trapeze_spacing``.
        **parts
            The rest of what ``trapezes.trapeze_spacing`` takes.

        Returns
        -------
        dict[str, Spacing]
            The spacing and what sets it.
        """
        return {w.name: trapeze_spacing(carrier_of(w)[1], kg_per_m, rating=rating, **parts)
                for w in self.pathways}  # fmt: skip


def _raceways(r: Route, carried: Carried) -> list[Problem]:
    """Raceway sizes, fittings and exits no one makes, and exits with too many cords."""
    from .raceways import check

    return [*check(r.layout, carried.plan)]


@dataclass(frozen=True)
class RacewayRoute(Route):
    """A route of fiber raceway."""

    family: ClassVar[str] = "raceway"
    carriers: ClassVar[frozenset[str]] = frozenset(("raceway",))
    checks: ClassVar[tuple[Callable[[Route, Carried], Sequence[Problem]], ...]] = (
        _obstructed, _sized, _whole(check_moves), _whole(check_fittings), _raceways, _supports,
        _firestop, _plan, _overloaded, _trapezes,
    )  # fmt: skip


def _cables(r: Route, carried: Carried) -> dict[str, Sequence[CableLine]]:
    return {n: lines for n, lines in carried.cables.items() if n in r.names}


def _filled(r: Route, carried: Carried) -> list[Problem]:
    """Conduits with more cable than the fill limit."""
    from .conduit import calculate

    out: list[Problem] = []
    for w in r.pathways:
        lines, prod = carried.cables.get(w.name), carrier_of(w)[1]
        if not lines or not prod.conduit or prod.size is None:
            continue
        got = calculate(prod.conduit, prod.size, lines)
        if not got.passes:
            fits = (f"use {prod.conduit.upper()} {got.min_size}" if got.min_size
                    else "split the cables between two conduits")  # fmt: skip
            fill, most = (fmt(v, "pct", places=0) for v in (got.fill_pct, got.limit_pct))
            out.append(Problem("conduit-fill", f"{w.name} is {fill} full, over the {most} limit "
                               f"for {got.total_count} cables: {fits}.", (w.name,),
                               source=got.reference))  # fmt: skip
    return out


def _conduit_held(r: Route, carried: Carried) -> list[Problem]:
    from .conduit_supports import check_conduits

    found = check_conduits(r.layout, _cables(r, carried), parts=r.parts,
                           support=carried.held_by or "strut-clamp")  # fmt: skip
    return [p for one in found for p in one.problems]


def _moves(r: Route, carried: Carried) -> list[Problem]:
    from .conduit_supports import check_expansion

    return check_expansion(r.layout, low_c=carried.low_c, high_c=carried.high_c)


def _pulls(r: Route, _: Carried) -> list[Problem]:
    """The length and the bends between pull points, and the pull boxes."""
    from .drops import PullBox, check

    height = {w.name: w.elevation_mm for w in r.pathways}
    at = {i.tag: (i.x_mm, i.y_mm, height[i.pathway]) for i in r.layout.pathway_items
          if isinstance(i, PullBox) and i.pathway in height}  # fmt: skip
    return [Placed(p.kind, p.message, p.refs, p.severity, p.source, at_mm=at[p.refs[0]])
            if p.refs and p.refs[0] in at else p for p in check(r.layout)]  # fmt: skip


@dataclass(frozen=True)
class ConduitRoute(Route):
    """A route of conduit, of any type."""

    family: ClassVar[str] = "conduit"
    carriers: ClassVar[frozenset[str]] = frozenset(("conduit",))
    checks: ClassVar[tuple[Callable[[Route, Carried], Sequence[Problem]], ...]] = (
        _obstructed, _filled, _pulls, _supports, _conduit_held, _moves, _firestop,
    )  # fmt: skip


def _hooks(r: Route, carried: Carried) -> list[Problem]:
    from .jhooks import check_climbs, check_hooks

    hooks = {c.pathway for c in r.all_parts if c.kind == "jhook"}
    cables = {n: lines for n, lines in carried.cables.items() if n in hooks}
    found = check_hooks(r.layout, cables, parts=r.all_parts, maker=carried.maker,
                        fastener=carried.held_by or "beam-clamp")  # fmt: skip
    ways = {w.name: w for w in r.pathways}
    climbs = [Placed(p.kind, p.message, p.refs, p.severity, p.source,
                     at_mm=_meeting(*(ways[str(n)] for n in p.refs)))
              for p in check_climbs(r.layout, r.names)]  # fmt: skip
    return [*(p for one in found if one.name in r.names for p in one.problems), *climbs]


def _meeting(a: Pathway, b: Pathway) -> tuple[float, float, float]:
    """Where two pathways' ends meet in plan, halfway up between them."""
    ends = (b.points[0], b.points[-1])
    x, y = min((a.points[0], a.points[-1]), key=lambda p: min(math.dist(p, q) for q in ends))
    return (x, y, (a.elevation_mm + b.elevation_mm) / 2)


@dataclass(frozen=True)
class HookRoute(Route):
    """A route of J-hooks, loops, U-hooks, slings or bridle rings: cable with no tray."""

    family: ClassVar[str] = "hook"
    carriers: ClassVar[frozenset[str]] = frozenset(("jhook",))
    checks: ClassVar[tuple[Callable[[Route, Carried], Sequence[Problem]], ...]] = (
        _obstructed, _hooks, _firestop,
    )  # fmt: skip


FAMILIES: tuple[type[Route], ...] = (TrayRoute, RacewayRoute, ConduitRoute, HookRoute)


def route(layout: Layout, of: str | Sequence[str]) -> Route:
    """The route along a pathway, several pathways or a pathway system.

    Parameters
    ----------
    layout
        The layout.
    of
        A pathway system's name, a pathway's name, or several pathways' names.

    Returns
    -------
    Route
        The route, of the class for its type of pathway.

    Raises
    ------
    RouteError
        No pathway has that name, or the pathways are of types that are checked apart.
    """
    ways = {w.name: w for w in layout.pathways}
    if isinstance(of, str):
        name = of
        system = next((s for s in layout.systems if s.name == of), None)
        names = [n for n in system.pathways if n in ways] if system else [of]
    else:
        names = list(of)
        name = ", ".join(names)
    missing = [n for n in names if n not in ways]
    if missing or not names:
        raise RouteError(f"No pathway or system is named {', '.join(missing) or name}.")
    carried_by = {n: carrier_of(ways[n])[0] for n in names}
    for family in FAMILIES:
        if set(carried_by.values()) <= family.carriers:
            return family(layout, name, tuple(ways[n] for n in names))
    kinds = ", ".join(sorted(set(carried_by.values())))
    raise RouteError(
        f"{name} is made of {kinds}. A route is of one type the library reviews: "
        f"{', '.join(f.family for f in FAMILIES)}."
    )


def mark(drawing: Drawing, issues: Sequence[Issue], *,
         project: Callable[[Point3], tuple[float, float, float]] | None = None,
         text_mm: float = 130.0) -> Drawing:  # fmt: skip
    """The issues drawn over a view of the layout: a ring round a point, a band along a line, a
    tinted area, and each issue's number beside it, clear of the others.

    Parameters
    ----------
    drawing
        A plan of the layout (``pathways.detail.pathway_plan``) or a 3D view of its model
        (``ifc.view.model_view``). The marks are added to it.
    issues
        What ``Route.review`` found.
    project
        A 3D view's ``ifc.view.projection`` with ``plan=True``; straight down by default.
    text_mm
        The height of the numbers, on the floor.

    Returns
    -------
    Drawing
        The drawing.
    """
    from ..draw import Circle, Polygon, Polyline
    from ..draw.tags import Tag, place

    def flat(p: Point3) -> tuple[float, float]:
        if project is None:
            return p[0], p[1]
        x, y, _ = project(p)
        return x, y

    layer = "issues"
    tags = [Tag(flat(i.at), str(i.number), layer=layer) for i in issues]
    for i in reversed(issues):  # so an error is drawn over a warning in the same place
        color = COLORS[i.problem.severity]
        pts = tuple(flat(p) for p in i.points)
        tip = f"{i.number}. {i.problem.message}"
        if i.shape == "point":
            drawing.add(Circle(*pts[0], r=text_mm * 0.9, stroke=color, width=text_mm / 7,
                               layer=layer, title=tip))  # fmt: skip
        elif i.shape == "line":
            drawing.add(Polyline(pts, stroke=color, width=text_mm / 3, layer=layer, title=tip))
        else:
            drawing.add(Polygon(pts, fill=color + "33", stroke=color, width=text_mm / 8,
                                layer=layer, title=tip))  # fmt: skip
    for p, i in zip(place(tags, size=text_mm), issues, strict=True):
        drawing.add(Circle(*p.center, r=p.half_w, fill="#ffffff", layer=layer,
                           stroke=COLORS[i.problem.severity], width=text_mm / 8))  # fmt: skip
        drawing.add(*p.shapes())
    return drawing


def issue_table(issues: Sequence[Issue]) -> Table:
    """The issues as a table for a sheet: each number, how bad it is and what to do.

    Parameters
    ----------
    issues
        What ``Route.review`` found.

    Returns
    -------
    draw.sheets.Table
        The table.
    """
    from ..draw.sheets import Column, Table

    rows = [(str(i.number), i.problem.severity.capitalize(), i.problem.message)
            for i in issues]  # fmt: skip
    return Table("Issues", [Column("No.", 10, "middle"), Column("Severity", 18),
                            Column("What to change", 130)], rows)  # fmt: skip
