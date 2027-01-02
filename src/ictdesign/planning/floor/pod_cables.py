"""The cables of a hall's pods, and how full they make its trays (#994).

A ``PodCable`` says what cabinets of one kind send to those of another: which assembly, how many,
within an SU, a pod or the whole hall, and in which tray tier. ``cabling`` lays them all in the
trays of a ``planning.floor.pods.PodPlan``, each the shortest way: along its row tray, the backbone
tray and the nearer cross tray. Where a corridor has two backbone trays, MDA A's trunks take tray A
and MDA B's tray B, each with a cross tray of its own. It gives the fill of every stretch of tray,
by the same rule as ``routing.tray_study``, and every cable's length.

The plan's trays are straight, so no search is needed, and a hall of 3,000 cabinets takes under a
second. ``routing.tray_study`` takes minutes, for it finds each way through any trays, fitting by
fitting. ``PodCabling.study`` hands it the same cables, to check a plan that has been chosen, draw
it or change it by hand. The fills agree. A length here takes every turn square, so it is a little
longer than the study's, which rounds them: some 0.3 m a turn in 30 in tray.

A rule file can judge a ``PodCabling`` like a tray study, for its cables, its racks and its room
(``planning.floor.rules``).

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> plan = fit_pods(Room(30_000, 20_000), sizes, racks).best
>>> hall = plan.place(Layout(Floor("Hall", rect(0, 0, 30_000, 20_000), ceiling_mm=4000)),
...                   Rack(rack_type("generic-cabinet-42u-600x1070")))
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> got = cabling(plan, hall, [PodCable(cord, "R*", "NET", 36, within="su"),
...                            PodCable(cord, "NET", "SPINE", 27)])
>>> sum(x.quantity for x in got.loads), max(f.fill_pct for f in got.fills())
(8640, 4.66)
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import cached_property, lru_cache
from itertools import pairwise
from string import ascii_uppercase

from ...draw import Drawing, Layer, Rect, Text, text_width
from ...routing.graph import Node, build
from ...routing.tray_study import (
    Load,
    TierFill,
    TrayAssembly,
    TrayFills,
    TrayRoute,
    TrayStudy,
    tray_study,
    worst_fills,
)
from ...spaces.floor import Layout
from ...spaces.racks import RackType
from .pods import FloorTrays, Mda, PodCabinet, PodPlan, TrayLines, _spots
from .rows import RowPlan
from .rules import RuleError

__all__ = ["PodCable", "PodCabling", "PodRoute", "PodRun", "PodStretch", "add_fills",
           "add_tray_tiers", "cabling", "through_openings", "tray_strip"]  # fmt: skip

_like = lru_cache(maxsize=1 << 16)(fnmatchcase)  # a search asks the same of every plan
_WITHIN = ("su", "pod", "hall")
_BACKBONE = " backbone tray"  # what every backbone tray's name ends with
Box = tuple[float, float, float, float]
Point = tuple[float, float]
Leg = tuple[str, float, float]  # a tray, and from where to where along it
# from where to where along a tray, the assembly, how many, their route and their fabric
Laid = tuple[float, float, str, int, str, str]


@dataclass(frozen=True, slots=True)
class PodCable:
    """What cabinets ``a`` send to cabinets ``b``: ``quantity`` cables of one ``assembly``, in one
    ``tray_tier``, 1 the lowest.

    ``a`` and ``b`` name a kind of cabinet (``"LEAF"``, as ``PodRacks`` has it) or cabinets
    (``"MDA-A-*"``); ``*`` stands for any letters. Only cabinets of the same SU or pod are joined,
    or any in the hall, as ``within`` says. Each ``a`` sends ``quantity`` to every ``b`` there, or
    with ``in_turn`` to one of them: the first to the first, the second to the second, and round
    again. ``fabric`` is the network they belong to, such as production or out-of-band management,
    when a hall has several (``planning.floor.fabrics``). ``under`` puts them in the trays under a
    raised floor (``planning.floor.pods.FloorTrays``) in place of those overhead. ``beside`` keeps
    to the cabinets ``a`` in the rows beside backbone tray ``"A"`` or ``"B"``, for a plan with two
    over each main corridor: trunks to MDA A from racks beside tray A, and to MDA B from racks
    beside tray B, share no tray at all. Half of each pod's ``a`` have to stand there, so that one
    MDA doesn't get fewer trunks than the other."""

    assembly: TrayAssembly
    a: str
    b: str
    quantity: int
    within: str = "pod"
    in_turn: bool = False
    tray_tier: int = 1
    fabric: str = ""
    under: bool = False
    beside: str = ""

    def __post_init__(self):
        if self.beside not in ("", "A", "B"):
            raise RuleError("beside is the letter of a backbone tray, A or B, not "
                            f"{self.beside!r}.")  # fmt: skip
        if self.within not in _WITHIN:
            raise RuleError(f"Cables run within an {', a '.join(_WITHIN[:2])} or a {_WITHIN[2]}, "
                            f"not {self.within!r}.")  # fmt: skip
        if self.quantity < 1 or self.tray_tier < 1:
            raise RuleError(f"{self.assembly.name} from {self.a} to {self.b}: the quantity and the "
                            "tray tier count from 1.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class PodRoute:
    """The way from cabinet ``a`` to cabinet ``b``: its ``length_mm``, with both drops and the
    slack at both ends. Where two cross trays are equally near, routes take them by turns, and
    ``cross_tray`` names this one's. ``under`` says that it runs under a raised floor. ``backbone``
    is the letter of the backbone tray it takes, where there are two over each main corridor."""

    a: str
    b: str
    length_mm: float
    cross_tray: str = ""
    under: bool = False
    backbone: str = ""


@dataclass(frozen=True, slots=True)
class PodRun:
    """The ``quantity`` of one ``assembly`` that a ``fabric`` has on a ``route`` (by name), in one
    ``tray_tier``."""

    fabric: str
    assembly: str
    route: str
    quantity: int
    tray_tier: int = 1


@dataclass(frozen=True, slots=True)
class PodStretch:
    """A length of tray that the same cables follow, from ``start_mm`` to ``end_mm`` along the
    rows (or across them, for a backbone tray) in the rows' frame, and its ``fill``."""

    start_mm: float
    end_mm: float
    fill: TierFill


@dataclass(frozen=True)
class PodCabling:
    """The cables of a ``plan`` in the trays of its ``layout``: the ``assemblies``, each pair of
    cabinets joined (``routes``, by name), how many of each assembly run there (``loads``), and the
    same by fabric (``runs``). ``ways_in`` is how much longer a cable is at each cabinet
    than straight down from its tray, by ``through_openings``. Made by ``cabling``."""

    plan: PodPlan
    layout: Layout
    assemblies: Mapping[str, TrayAssembly]
    routes: Mapping[str, PodRoute]
    loads: tuple[Load, ...]
    slack_mm: int
    standard: str
    fill_limit_pct: float | None
    runs: tuple[PodRun, ...]
    _runs: Mapping[tuple[str, int], Sequence[Laid]] = field(repr=False, compare=False)
    _measured: dict[tuple[str, int], list[PodStretch]] = field(
        repr=False, compare=False, default_factory=dict
    )
    # the routes whose cables are pulled in now, over the others; all of them when None
    _pulled: frozenset[str] | None = field(repr=False, default=None)
    # how much longer a cable is at each cabinet than straight down from its tray, in mm
    ways_in: Mapping[str, float] = field(repr=False, default_factory=dict)

    @cached_property
    def _stretches(self) -> tuple[PodStretch, ...]:
        for (name, tier), runs in self._runs.items():
            if (name, tier) in self._measured:
                continue
            step: dict[float, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            going: dict[float, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for a, b, assembly, n, route, _ in runs:
                step[a][assembly] += n
                step[b][assembly] -= n
                if self._pulled and route in self._pulled:
                    going[a][assembly] += n
                    going[b][assembly] -= n
            now: dict[str, int] = defaultdict(int)
            new: dict[str, int] = defaultdict(int)
            out = self._measured[name, tier] = []
            for at, end in pairwise(sorted(step)):
                for assembly, n in step[at].items():
                    now[assembly] += n
                for assembly, n in going[at].items():
                    new[assembly] += n
                if mix := {c: n for c, n in sorted(now.items()) if n}:
                    where = f"{at:.0f} to {end:.0f} mm"
                    through = None if self._pulled is None else [c for c, n in new.items() if n]
                    out.append(PodStretch(at, end, self._trays.fill(name, tier, mix, where,
                                                                    through)))  # fmt: skip
        return tuple(s for k in sorted(self._runs) for s in self._measured[k])

    @cached_property
    def _trays(self) -> TrayFills:
        return TrayFills(self.layout, self.assemblies, self.standard, self.fill_limit_pct)

    def stretches(self) -> tuple[PodStretch, ...]:
        """Every length of tray that carries cables, by tray, tray tier and place."""
        return self._stretches

    def at(self, stretch: PodStretch) -> list[tuple[str, PodRoute, int]]:
        """What runs along a stretch: each assembly, its route and how many."""
        return [(assembly, self.routes[route], n)
                for *_, assembly, n, route, _ in self._along(stretch)]  # fmt: skip

    def _along(self, stretch: PodStretch) -> list[Laid]:
        """The cables that run the whole length of a stretch."""
        return [x for x in self._runs[stretch.fill.pathway, stretch.fill.tier]
                if x[0] <= stretch.start_mm and stretch.end_mm <= x[1]]  # fmt: skip

    def area_mm2(self, stretch: PodStretch) -> dict[str, float]:
        """The cross section of each fabric's cables along a stretch.

        Parameters
        ----------
        stretch
            One of ``stretches``.

        Returns
        -------
        dict[str, float]
            The sum of the cables' round sections, by fabric, in the order the fabrics were given.
        """
        by = dict.fromkeys(self.fabrics, 0.0)
        for *_, assembly, n, _, fabric in self._along(stretch):
            by[fabric] += n * math.pi / 4 * self.assemblies[assembly].cable.od_mm ** 2
        return {k: v for k, v in by.items() if v}

    def lies_in(self) -> set[tuple[str, str]]:
        """Each tray and each route, by name, whose cables lie in it, in any tray tier."""
        return {(tray, x[4]) for (tray, _), runs in self._runs.items() for x in runs}

    def spans(self, fabric: str) -> dict[str, list[tuple[float, float]]]:
        """Where a fabric's cables lie, in any tray tier.

        Parameters
        ----------
        fabric
            The fabric.

        Returns
        -------
        dict[str, list[tuple[float, float]]]
            For each tray, from where to where along it.
        """
        out: dict[str, list[tuple[float, float]]] = {}
        for tray in dict.fromkeys(name for name, _ in self._runs):
            spans: list[tuple[float, float]] = []
            there = {(x[0], x[1]) for (name, _), v in self._runs.items() if name == tray
                     for x in v if x[5] == fabric}  # fmt: skip
            for a, b in sorted(there):
                if spans and a <= spans[-1][1]:
                    spans[-1] = (spans[-1][0], max(b, spans[-1][1]))
                else:
                    spans.append((a, b))
            if spans:
                out[tray] = spans
        return out

    @property
    def fabrics(self) -> tuple[str, ...]:
        """The fabrics that have cables here, in the order they were given."""
        return tuple(dict.fromkeys(x.fabric for x in self.runs))

    def only(self, keep: Callable[[PodRoute], bool],
             pulled: Callable[[PodRoute], bool] | None = None) -> PodCabling:  # fmt: skip
        """The same plan with only some of its cables.

        Parameters
        ----------
        keep
            Whether a route's cables stay.
        pulled
            Whether a route's cables are being pulled in now, over those that lie there already:
            only their pulling heads then need room in the trays. All of them when left out, the
            worst case.

        Returns
        -------
        PodCabling
            The cabling without the others.
        """
        stay = {k for k, r in self.routes.items() if keep(r)}
        kept = self._keep(lambda route, _: route in stay)
        if pulled is None:
            return kept
        now = frozenset(k for k, r in kept.routes.items() if pulled(r))
        out = replace(kept, _pulled=now, _measured={})
        out.__dict__["_trays"] = self._trays
        return out

    def level(self, *, under: bool) -> PodCabling:
        """The same plan with only its trays under the floor and their cables, or only those
        overhead.

        Parameters
        ----------
        under
            Whether to keep those under the floor.

        Returns
        -------
        PodCabling
            The cabling without the others.
        """
        kind = "underfloor" if under else "overhead"
        ways = [w for w in self.layout.pathways if w.kind == kind]
        return replace(self.only(lambda r: r.under == under),
                       layout=replace(self.layout, pathways=ways))  # fmt: skip

    def on(self, *fabrics: str) -> PodCabling:
        """The same plan with only some of its fabrics turned on. Every cable that stays keeps its
        way and its length, so fabrics can be turned on and off to compare them.

        Parameters
        ----------
        *fabrics
            The fabrics to keep.

        Returns
        -------
        PodCabling
            The cabling without the others.

        Raises
        ------
        RuleError
            There is no such fabric, or none was given.
        """
        _known(fabrics, self.fabrics, "These cables")
        return self._keep(lambda _, fabric: fabric in fabrics)

    def _keep(self, stays: Callable[[str, str], bool]) -> PodCabling:
        """The same plan with the cables of some routes and fabrics."""
        left = tuple(x for x in self.runs if stays(x.route, x.fabric))
        used = {x.route for x in left}
        routes = {k: r for k, r in self.routes.items() if k in used}
        runs = {k: [x for x in v if stays(x[4], x[5])] for k, v in self._runs.items()}
        # a tray that keeps all its cables is as full as it was
        same = {k: v for k, v in self._measured.items() if len(runs[k]) == len(self._runs[k])}
        out = replace(self, routes=routes, _runs={k: v for k, v in runs.items() if v},
                      loads=_loads(left), runs=left, _measured=same)  # fmt: skip
        out.__dict__["_trays"] = self._trays
        return out

    def fills(self) -> tuple[TierFill, ...]:
        """Every tray tier that carries cables, at its worst stretch, by tray then tier, and after
        them those with a size of their own (``PodTrays.tier``) and no cables yet, at 0 %."""
        worst = worst_fills(s.fill for s in self._stretches)
        empty = [TierFill(w.name, n, 0, (), 0.0, None, None, 0.0, "ok", "")
                 for w in self.layout.pathways for n in range(2, len(w.upper) + 2)
                 if (w.name, n) not in worst]  # fmt: skip
        return (*worst.values(), *empty)

    def study(self, *names: str) -> TrayStudy:
        """The same cables as a tray study, each way found by the routing engine. A whole hall takes
        minutes.

        Parameters
        ----------
        *names
            Only the routes that start or end at a cabinet so named; ``*`` stands for any letters.
            All of them when none is given.

        Returns
        -------
        TrayStudy
            The study.

        Raises
        ------
        RuleError
            Some of the cables run overhead and some under the floor, and the engine would mix
            them: study each ``level`` alone.
        """
        if len({r.under for r in self.routes.values()}) > 1:
            raise RuleError("These cables run overhead and under the floor: study each level "
                            "alone, with level(under=True) and level(under=False).")  # fmt: skip
        chosen = {
            k
            for k, r in self.routes.items()
            if not names or any(fnmatchcase(e, n) for e in (r.a, r.b) for n in names)
        }
        loads = [x for x in self.loads if x.route in chosen]
        tiers: dict[str, int] = {}
        for x in loads:
            tiers[x.route] = max(tiers.get(x.route, 1), x.tier)
        return tray_study(self.layout, list(self.assemblies.values()),
                          [TrayRoute(k, r.a, r.b, via=self.via(r))
                           for k, r in self.routes.items() if k in chosen],
                          loads, tiers=tiers, slack_mm=self.slack_mm, standard=self.standard,
                          fill_limit_pct=self.fill_limit_pct)  # fmt: skip

    def via(self, route: PodRoute) -> tuple[str, ...]:
        """Where a route gets on its cross tray, if it could as well have taken another, or on and
        off each backbone and cross tray where there are two backbone trays: the tray nodes to give
        a tray study (``routing.tray_study.TrayRoute.via``).

        Parameters
        ----------
        route
            One of ``routes``.

        Returns
        -------
        tuple[str, ...]
            One node, or none for a route with one shortest way; two for each tray it is kept to.
        """
        if route.backbone:
            return self._kept_to(route)
        if not route.cross_tray:
            return ()
        corridor = next(c.row // 2 for c in self.plan.cabinets() if route.a.endswith(c.name))
        end = next(p.box_mm for p in self.layout.racks if p.rack.name == route.b)
        at = [n for n in self._ports.get(route.cross_tray, ())
              if f"Corridor {corridor + 1} " in n.id and _BACKBONE in n.id]  # fmt: skip
        return (min(at, key=lambda n: math.dist(n.at[:2], end[:2])).id,)

    def _kept_to(self, route: PodRoute) -> tuple[str, ...]:
        """The first and the last end of a fitting on each backbone and cross tray of a route."""
        ways, named = self._levels_of[False], self.cabinets  # two backbone trays are overhead
        a, b = (named[e] for e in (route.a, route.b))
        out: list[str] = []
        for tray, start, end in ways.trunk(a, b)[0]:
            p, q = (self.plan.rows.room.in_building((*v, *v))[:2] for v in (start, end))
            long = math.dist(p, q)
            on = [n for n in self._ports.get(tray, ())
                  if math.dist(p, n.at[:2]) + math.dist(n.at[:2], q) < long + 1]  # fmt: skip
            on.sort(key=lambda n: math.dist(p, n.at[:2]))
            out += [n.id for n in (on[0], on[-1])] if on else []
        return tuple(dict.fromkeys(out))

    def points(self, route: PodRoute) -> tuple[Point, ...]:
        """The way of a route on the floor plan, to draw it: from the middle of its first cabinet to
        the tray, along the middle of each tray, and to the middle of its last cabinet. The drops
        and the bends are left out, so it is shorter than the cable.

        Parameters
        ----------
        route
            One of ``routes``.

        Returns
        -------
        tuple[tuple[float, float], ...]
            The corners of the way, in the building's coordinates.
        """
        ways, named = self._levels_of[route.under], self.cabinets
        a, b = named[route.a], named[route.b]
        (xa, za), (xb, zb) = (((c.box[0] + c.box[2]) / 2, (c.box[1] + c.box[3]) / 2)
                              for c in (a, b))  # fmt: skip
        ya, yb = ways.y[a.line], ways.y[b.line]
        way: list[Point] = [(xa, za), (xa, ya)]
        if a.line != b.line or a.row // 2 != b.row // 2:
            for _, p, q in ways.trunk(a, b, route.cross_tray)[0]:
                way += [p, q]
        way += [(xb, yb), (xb, zb)]
        out: list[Point] = []
        for p in way:
            x, y = self.plan.rows.room.in_building((*p, *p))[:2]
            if not out or math.dist(out[-1], (x, y)) > 1:
                out.append((x, y))
        return tuple(out)

    @cached_property
    def cabinets(self) -> dict[str, PodCabinet]:
        """The plan's cabinets, by the names they have on the layout."""
        return {self._prefix + c.name: c for c in self.plan.cabinets()}

    @cached_property
    def _prefix(self) -> str:
        """What the layout has before the names of the plan's cabinets and trays."""
        end = next(iter(self.routes.values())).a
        return next(end.removesuffix(c.name) for c in self.plan.cabinets() if end.endswith(c.name))

    @cached_property
    def _levels_of(self) -> dict[bool, _Ways]:
        """The ways through the trays overhead (False) and under the floor (True)."""
        plan = self.plan
        return {isinstance(t, FloorTrays): _Ways(plan, self._prefix, 0, plan.tray_lines(t))
                for t in plan.trays.systems()}  # fmt: skip

    @cached_property
    def boxes(self) -> dict[str, Box]:
        """The left, top, right and bottom of each tray, by name."""
        return {w.name: w.boxes()[0] for w in self.layout.pathways}

    @cached_property
    def _ports(self) -> dict[str, list[Node]]:
        """The ends of the fittings on each cross tray."""
        out: dict[str, list[Node]] = defaultdict(list)
        for n in build(self.layout).nodes.values():
            if n.kind == "port" and n.pathway:
                out[n.pathway].append(n)
        return out


def cabling(plan: PodPlan, layout: Layout, cables: Iterable[PodCable], *, prefix: str = "",
            slack_mm: int = 0, standard: str = "tia",
            fill_limit_pct: float | None = None) -> PodCabling:  # fmt: skip
    """Lay a hall's cables in the trays of its plan.

    Parameters
    ----------
    plan
        The plan, from ``pods.pod_plans`` or ``pod_fit.fit_pods``.
    layout
        The layout the plan was placed on (``PodPlan.place``).
    cables
        What runs.
    prefix
        The prefix the plan was placed with.
    slack_mm
        The slack left at each end of every cable.
    standard
        The tray fill standard, as for ``routing.assign``.
    fill_limit_pct
        A project's own fill limit, in place of the standard's.

    Returns
    -------
    PodCabling
        The cables, their lengths and the trays' fills.

    Raises
    ------
    RuleError
        The plan has a row crossing, is not the one on the layout, two assemblies share a name, or
        some cables have no cabinet to run from or to, or no trays where they are to run.
    """
    if plan.crossings:
        raise RuleError("A row crossing gives cables more than one way: use routing.tray_study.")
    cabinets = plan.cabinets()
    there = {r.rack.name for r in layout.racks} | {w.name for w in layout.pathways}
    for name in (*(prefix + c.name for c in cabinets), *(prefix + w.name for w in plan.pathways())):
        if name not in there:
            raise RuleError(f"The layout has no {name}: give the one the plan was placed on.")
    assemblies: dict[str, TrayAssembly] = {}
    routes: dict[str, PodRoute] = {}
    held: dict[tuple[str, str, str, int], int] = defaultdict(int)
    runs: dict[tuple[str, int], list[Laid]] = defaultdict(list)
    laid: dict[str, tuple[list[Leg], float, str, str]] = {}
    trays = {isinstance(t, FloorTrays): t for t in plan.trays.systems()}
    levels: dict[bool, tuple[_Ways, dict[str, float]]] = {}
    for x in cables:
        if x.under not in trays:
            raise RuleError(f"{x.assembly.name} from {x.a} to {x.b} runs "
                            f"{'under the floor' if x.under else 'overhead'}, and the plan has no "
                            "trays there.")  # fmt: skip
        if x.under not in levels:
            at = plan.tray_lines(trays[x.under])
            levels[x.under] = _levels(plan, cabinets, layout, prefix, at)
        ways, drop = levels[x.under]
        if x.beside and not ways.two:
            raise RuleError(f"{x.assembly.name} from {x.a} to {x.b} starts beside backbone tray "
                            f"{x.beside}, and one tray runs over each main corridor here: lay two "
                            "with backbone_trays = 2.")  # fmt: skip
        below = " under the floor" if x.under and len(trays) > 1 else ""
        cable = assemblies.setdefault(x.assembly.name, x.assembly)
        if cable != x.assembly:
            raise RuleError(f"Two assemblies are named {cable.name}.")
        for a, b in _pairs(x, cabinets):
            route = f"{prefix}{a.name} to {prefix}{b.name}{below}"
            laid[route] = laid.get(route) or ways.between(a, b)
            legs, flat_mm, tied, letter = laid[route]
            down_mm = (drop[a.name] + drop[b.name]) / 2
            routes[route] = PodRoute(prefix + a.name, prefix + b.name, flat_mm + down_mm
                                     + 2 * slack_mm, tied, x.under, letter)  # fmt: skip
            held[x.fabric, cable.name, route, x.tray_tier] += x.quantity
            for tray, s, e in legs:
                runs[tray, x.tray_tier].append((s, e, cable.name, x.quantity, route, x.fabric))
    each = tuple(PodRun(f, c, r, n, t) for (f, c, r, t), n in held.items())
    return PodCabling(plan, layout, assemblies, routes, _loads(each), slack_mm, standard,
                      fill_limit_pct, each, runs)  # fmt: skip


def _loads(runs: Iterable[PodRun]) -> tuple[Load, ...]:
    """The cables of every fabric together, as a tray study has them."""
    held: dict[tuple[str, str, int], int] = defaultdict(int)
    for x in runs:
        held[x.assembly, x.route, x.tray_tier] += x.quantity
    return tuple(Load(c, r, n, t) for (c, r, t), n in held.items())


def _known(asked: Sequence[str], there: Iterable[str], what: str) -> None:
    """Refuse a fabric that isn't there, and no fabric at all."""
    said = ", ".join(there) or "none"
    if not asked:
        raise RuleError(f"{what}: turn on at least one fabric; there are: {said}.")
    for name in asked:
        if name not in there:
            raise RuleError(f"{what}: no fabric is called {name}; there are: {said}.")


def _pairs(x: PodCable, cabinets: Sequence[PodCabinet]) -> list[tuple[PodCabinet, PodCabinet]]:
    """The cabinets one kind of cable joins, in order."""

    def group(c: PodCabinet) -> tuple[int, ...] | None:
        if x.within == "hall":
            return ()
        if x.within == "pod":
            return (c.pod,) if c.pod else None
        return (c.pod, c.su) if c.su else None

    ends: dict[tuple[int, ...], tuple[list[PodCabinet], list[PodCabinet]]] = {}
    pods: dict[int, list[bool]] = {}  # whether each a of a pod is on the side asked for
    for c in cabinets:
        g = group(c)
        if g is not None:
            for k, name in enumerate((x.a, x.b)):
                if _like(c.kind, name) or _like(c.name, name):
                    if x.beside and not k:
                        here = "AB"[c.row % 2] == x.beside
                        pods.setdefault(c.pod, []).append(here)
                        if not here:
                            continue
                    ends.setdefault(g, ([], []))[k].append(c)
    for pod, there in pods.items():
        if sum(there) < max(1, len(there) // 2):
            where = f"pod {pod}" if pod else "the hall"
            raise RuleError(f"{x.assembly.name} from {x.a} to {x.b}: {where} has {sum(there)} of "
                            f"its {len(there)} {x.a} beside backbone tray {x.beside}, and half of "
                            "them have to stand there.")  # fmt: skip
    out = []
    for starts, stops in ends.values():
        for i, a in enumerate(starts if stops else ()):
            out += [(a, b) for b in ([stops[i % len(stops)]] if x.in_turn else stops)
                    if a.name != b.name]  # fmt: skip
    if not out:
        what = f"{x.fabric}, {x.assembly.name}" if x.fabric else x.assembly.name
        raise RuleError(f"{what}: no {x.a} and {x.b} are in the same {x.within}.")
    return out


def tray_strip(cabling: PodCabling, tray: str, start_mm: float, end_mm: float, lane: int = 0,
               lanes: int = 1) -> Box:  # fmt: skip
    """The part of a tray from one place along it to another, in the building's coordinates.

    Parameters
    ----------
    cabling
        The cables whose plan has the tray.
    tray
        The tray's name.
    start_mm, end_mm
        From where to where along it, as a ``PodStretch`` has them.
    lane, lanes
        Only one of so many equal strips side by side in the tray, counted from 0.

    Returns
    -------
    tuple[float, float, float, float]
        Its left, top, right and bottom.
    """
    room = cabling.plan.rows.room
    across = _BACKBONE in tray  # the rows' frame has backbone trays run across it
    strip = ((0, start_mm, room.length_mm, end_mm) if across else
             (start_mm, 0, end_mm, room.width_mm))  # fmt: skip
    x0, y0, x1, y1 = room.in_building(strip)
    w0, z0, w1, z1 = cabling.boxes[tray]
    if across != room.turned:  # it runs north to south in the building
        w0, w1 = w0 + (w1 - w0) * lane / lanes, w0 + (w1 - w0) * (lane + 1) / lanes
    else:
        z0, z1 = z0 + (z1 - z0) * lane / lanes, z0 + (z1 - z0) * (lane + 1) / lanes
    return max(x0, w0), max(y0, z0), min(x1, w1), min(y1, z1)


def add_fills(d: Drawing, cabling: PodCabling, *, tray_tier: int | None = None,
              layer: str = "fills") -> Drawing:  # fmt: skip
    """Color the trays of a floor plan by how much of its fill limit each stretch uses, with a key
    below the plan.

    Parameters
    ----------
    d
        The plan of the cabling's layout, from ``spaces.floor.floor_plan``.
    cabling
        The cables.
    tray_tier
        The tray tier to show. With none, the one nearest its limit at each place.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the fills added.
    """
    d.layers.setdefault(layer, Layer(label="Tray fill"))
    _add_strips(d, cabling, tray_tier, layer)
    if bounds := d.bounds():
        _add_key(d, bounds, layer)
    return d


def add_tray_tiers(d: Drawing, cabling: PodCabling, *, layer: str = "tray-tiers") -> Drawing:
    """The fill of each tray tier on a layer of its own over a floor plan, hidden at first, so that
    a reader can show one alone. Nothing is added when the hall has one tray tier.

    Parameters
    ----------
    d
        The plan of the cabling's layout.
    cabling
        The cables.
    layer
        The layer that holds them: tray tier 2 is on its ``/2``.

    Returns
    -------
    Drawing
        The plan, with the layers added.
    """
    tiers = sorted({s.fill.tier for s in cabling.stretches()})
    bounds = d.bounds()
    if len(tiers) < 2 or bounds is None:
        return d
    d.layers.setdefault(layer, Layer(label="Tray tiers"))
    for place, n in enumerate(tiers):
        one = f"{layer}/{n}"
        d.layers.setdefault(one, Layer(label=f"Tray tier {n}", visible=False))
        _add_strips(d, cabling, n, one)
        _add_key(d, bounds, one, f"Tray tier {n}, share of the fill limit in use:", place)
    return d


def _add_strips(d: Drawing, cabling: PodCabling, tray_tier: int | None, layer: str) -> None:
    """Each stretch of tray in the color of its fill, the fullest on top."""
    from ...routing.density_report import limit_share, share_color, share_words

    shown = [s for s in cabling.stretches() if tray_tier in (None, s.fill.tier)]
    for s in sorted(shown, key=lambda s: (s.fill.status == "over", limit_share(s.fill))):
        f = s.fill
        x0, y0, x1, y1 = tray_strip(cabling, f.pathway, s.start_mm, s.end_mm)
        share, over = limit_share(f), f.status == "over"
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=share_color(share, over), layer=layer,
                   title=f"{f.pathway}, tray tier {f.tier}: {f.cables:,} cables, {f.fill_pct:.1f} "
                         f"% full, {share_words(share)} of its limit"))  # fmt: skip


def _add_key(d: Drawing, bounds: Box, layer: str, says: str = "Share of the fill limit in use:",
             place: int = 0) -> None:  # fmt: skip
    """The key of the colors below ``bounds``, under ``place`` others."""
    from ...routing.density_report import OVER_COLOR, SHARE_COLORS

    x, _, right, y = bounds
    size = max((right - x) / 140, 150)
    y += size * 1.5 * (place + 1)
    d.add(Text(x, y + size / 2, says, size, anchor="start", layer=layer))
    x += text_width(says, size) + size
    was = 0.0
    for most, color in (*SHARE_COLORS, (math.inf, OVER_COLOR)):
        says = f"{was:g} to {most:g} %" if most < math.inf else "over the limit"
        d.add(Rect(x, y, size * 1.5, size, fill=color, layer=layer))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
        x += size * 3.5 + text_width(says, size)
        was = most


class _Ways:
    """The shortest way between any two cabinets of a plan, in one set of its trays: the first when
    ``at`` is left out."""

    def __init__(self, plan: PodPlan, prefix: str, lead_mm: float | Mapping[str, float],
                 at: TrayLines | None = None):  # fmt: skip
        at = at or plan.tray_lines(plan.trays.systems()[0])
        self.lead, self.turns = lead_mm, 0
        rows = plan.rows
        used = {(p.corridor, n) for p in plan.pods for n in p.lines}
        used |= {(m.corridor, n) for m in plan.mdas for n in m.lines}
        self.x = [at.over(m) for m in range(len(at.corridors))]  # one or two backbone trays
        self.two = bool(at.second)
        self.y, self.cross = at.lines, at.cross
        self.backbone = {(m, k): prefix + at.backbone_name(m, k)
                         for m, _ in used for k, _ in enumerate(at.over(m))}  # fmt: skip
        self.row = {(n, 2 * m + side): prefix + at.row_name(rows.row_number(n, 2 * m + side))
                    for m, n in used for side in (0, 1)}  # fmt: skip
        self.over = [prefix + at.cross_name(i) for i, _ in enumerate(self.cross, 1)]
        # with a wall in the way, the second row's tray may have to reach tray A by itself
        self.alone = _alone(rows) if self.two and rows.room.missing else set()
        self.own_cross = _own_cross(plan.mdas) if self.two else {}

    def _lead(self, c: PodCabinet) -> float:
        return self.lead if isinstance(self.lead, int | float) else self.lead[c.name]

    def tray(self, a: PodCabinet, b: PodCabinet) -> int:
        """Which backbone tray a cable takes, 0 or 1: its MDA's where one end is in an MDA, or the
        one beside the row it starts in."""
        if not self.two:
            return 0
        letter = _letter(a) or _letter(b)
        return ascii_uppercase.index(letter) % 2 if letter else a.row % 2

    def along_row(self, c: PodCabinet, k: int) -> list[Leg]:
        """From a cabinet along its row tray to backbone tray ``k`` of its main corridor."""
        row, x = (c.line, c.row), (c.box[0] + c.box[2]) / 2
        xs = self.x[c.row // 2]
        if len(xs) == 1 or c.row % 2 == 0 or k == 1 or row in self.alone:
            return [(self.row[row], x, xs[k])]
        return [(self.row[row], x, xs[1]), (self.row[c.line, c.row - 1], xs[1], xs[0])]

    def trunk(self, a: PodCabinet, b: PodCabinet, over: str = ""
              ) -> tuple[list[tuple[str, Point, Point]], str]:  # fmt: skip
        """The backbone and cross trays a cable takes between two lines or main corridors, each from
        one place to another in the rows' frame, and the cross tray where two would do:
        ``over`` says which one it is, when that is known already."""
        k, m, n = self.tray(a, b), a.row // 2, b.row // 2
        ya, yb, xm, xn = self.y[a.line], self.y[b.line], self.x[m][k], self.x[n][k]
        if m == n:
            return [(self.backbone[m, k], (xm, ya), (xm, yb))], ""
        tied, letter = "", _letter(a) or _letter(b)
        if over:
            i = self.over.index(over)
        elif self.two and letter:
            i = self.own_cross[letter]
        else:
            far = [abs(ya - at) + abs(yb - at) for at in self.cross]
            near = [i for i, mm in enumerate(far) if mm - min(far) < 1]
            i = near[0]
            if len(near) > 1 and self.two:  # by the tray, so that a study can be told the same
                i = near[k % len(near)]
            elif len(near) > 1:
                i = near[self.turns % len(near)]
                self.turns += 1
                tied = self.over[i]
        at = self.cross[i]
        return [(self.backbone[m, k], (xm, ya), (xm, at)), (self.over[i], (xm, at), (xn, at)),
                (self.backbone[n, k], (xn, at), (xn, yb))], tied  # fmt: skip

    def between(self, a: PodCabinet, b: PodCabinet) -> tuple[list[Leg], float, str, str]:
        """The stretch of each tray a cable takes, how far it is between the cabinets, the cross
        tray where two would do, and the letter of its backbone tray where there are two. The bend
        of a drop carries the cable some way along before it lies in the tray."""
        tied = letter = ""
        if (a.line, a.row) == (b.line, b.row):
            xa, xb = ((c.box[0] + c.box[2]) / 2 for c in (a, b))  # where their cables come up
            legs = [(self.row[a.line, a.row], xa, xb)]
        elif a.line == b.line and a.row // 2 == b.row // 2:  # straight over the main corridor
            legs = [*self.along_row(a, -1), *_back(self.along_row(b, -1))]
        else:
            k = self.tray(a, b)
            letter = ascii_uppercase[k] if self.two else ""
            trunk, tied = self.trunk(a, b)
            across = set(self.backbone.values())
            legs = [*self.along_row(a, k),
                    *((t, p[t in across], q[t in across]) for t, p, q in trunk),
                    *_back(self.along_row(b, k))]  # fmt: skip
        flat = sum(abs(s - e) for _, s, e in legs)
        out = []
        for i, (tray, s, e) in enumerate(legs):
            lo = self._lead(a) if i == 0 else 0
            hi = self._lead(b) if i == len(legs) - 1 else 0
            lo, hi = (s + lo, e - hi) if s < e else (e + hi, s - lo)
            if lo < hi:
                out.append((tray, lo, hi))
        return out, flat, tied, letter


def through_openings(cabling: PodCabling, layout: Layout) -> PodCabling:
    """A hall's cables with the length of each from where its bundle goes into the cabinet.

    Without this, a cable comes straight down from its tray to the top of the cabinet. Once the
    layout's ``connections`` say how each cabinet's cables leave the tray and go in, the length
    counts that way at each end: along the tray from the cabinet's middle to where the bundle
    leaves it, then the bundle's own length. Where a cabinet has more than one bundle, every cable
    counts the longest, since the bundle of each isn't said.

    Parameters
    ----------
    cabling
        The cables, from ``cabling``.
    layout
        The layout they are in, after ``pathways.connections.connect``.

    Returns
    -------
    PodCabling
        A copy with new lengths in its ``routes``. A cabinet with no bundles from a tray over it
        keeps the length it had.
    """
    service = {w.name: w.service for w in layout.pathways}
    racks = {r.rack.name: r.box_mm for r in layout.racks}
    way_in: dict[str, float] = {}
    for c in layout.connections:
        if c.service != "telecom" or c.run not in service or c.rack not in racks:
            continue
        x0, y0, x1, y1 = racks[c.rack]
        x, y, _ = c.points[0]
        ex, ey, _ = c.points[-1]
        # the bundle turns across the tray only, so what doesn't change is how far along it is
        along = abs(x - (x0 + x1) / 2) if abs(x - ex) <= abs(y - ey) else abs(y - (y0 + y1) / 2)
        way_in[c.rack] = max(way_in.get(c.rack, 0.0), along + c.length_mm)
    if not way_in:
        return cabling
    plan = cabling.plan
    cabinets = plan.cabinets()
    first = cabinets[0].name
    prefix = next((n.removesuffix(first) for n in racks if n.endswith(first)), "")
    trays = next((t for t in plan.trays.systems() if not isinstance(t, FloorTrays)), None)
    if trays is None:
        return cabling
    down = _levels(plan, cabinets, cabling.layout, prefix, plan.tray_lines(trays))[1]
    return with_ways_in(cabling, {prefix + name: way_in[prefix + name] - both / 2
                                  for name, both in down.items() if prefix + name in way_in}
                        )  # fmt: skip


def with_ways_in(cabling: PodCabling, ways_in: Mapping[str, float]) -> PodCabling:
    """The cables with the length of each changed by what its cabinets' ``ways_in`` say."""
    routes = {name: r if r.under else replace(
                  r, length_mm=r.length_mm + ways_in.get(r.a, 0.0) + ways_in.get(r.b, 0.0))
              for name, r in cabling.routes.items()}  # fmt: skip
    return replace(cabling, routes=routes, ways_in=ways_in)


def _back(legs: Iterable[Leg]) -> list[Leg]:
    """The same way from its far end."""
    return [(tray, e, s) for tray, s, e in reversed(list(legs))]


def _letter(c: PodCabinet) -> str:
    """The letter of the MDA a cabinet is in, if it is in one."""
    return c.name.split("-")[1] if c.kind == "MDA" else ""


def _alone(rows: RowPlan) -> set[tuple[int, int]]:
    """The second rows of a main corridor whose first row has no cabinet in that line."""
    spots = _spots(rows)
    return {(n, r) for (n, r), here in spots.items() if r % 2 and here and not spots[n, r - 1]}


def _own_cross(mdas: Sequence[Mda]) -> dict[str, int]:
    """The cross tray of each MDA's trunks, 0 or 1: those on backbone tray A take the one at the end
    of the hall where their MDAs stand, and those on tray B the other."""
    lines: tuple[list[int], list[int]] = ([], [])
    trays = {m.letter: ascii_uppercase.index(m.letter) % 2 for m in mdas}
    for m in mdas:
        lines[trays[m.letter]].append(min(m.lines))
    turned = all(lines) and min(lines[1]) < min(lines[0])
    return {letter: k ^ turned for letter, k in trays.items()}


def _levels(plan: PodPlan, cabinets: Sequence[PodCabinet], layout: Layout, prefix: str,
            at: TrayLines) -> tuple[_Ways, dict[str, float]]:  # fmt: skip
    """The ways in one set of trays, and what a cable with both ends at a cabinet like each one
    would add to its way there."""
    if not plan.racks.mixed:
        drops_mm, lead_mm = _drops(cabinets, layout, prefix, at)
        return _Ways(plan, prefix, lead_mm, at), dict.fromkeys((c.name for c in cabinets), drops_mm)
    kind = {r.rack.name: r.rack.rack_type for r in layout.racks}
    alike: dict[RackType, list[PodCabinet]] = {}
    for c in cabinets:
        alike.setdefault(kind[prefix + c.name], []).append(c)
    drops: dict[str, float] = {}
    leads: dict[str, float] = {}
    for some in alike.values():
        pair, there = _twin(some, layout, prefix, at, plan.rows.room.turned)
        drops_mm, lead_mm = _drops(pair, there, prefix, at)
        drops |= dict.fromkeys((c.name for c in some), drops_mm)
        leads |= dict.fromkeys((c.name for c in some), lead_mm)
    return _Ways(plan, prefix, leads, at), drops


def _twin(cabinets: list[PodCabinet], layout: Layout, prefix: str, at: TrayLines,
          turned: bool) -> tuple[Sequence[PodCabinet], Layout]:  # fmt: skip
    """Cabinets for ``_drops`` to compare. When no two in a row stand far enough apart, the first
    gets a twin farther along a longer tray."""
    rows: dict[tuple[int, int], list[PodCabinet]] = defaultdict(list)
    for c in cabinets:
        rows[c.line, c.row].append(c)
    for some in rows.values():
        x = [c.box[0] for c in some]
        if max(x) - min(x) > 3 * (some[0].box[2] - some[0].box[0]):
            return sorted(some, key=lambda c: c.box[0])[:: len(some) - 1], layout
    c = cabinets[0]
    x0, y0, x1, y1 = c.box
    far = 8 * (x1 - x0)
    rack = next(r for r in layout.racks if r.rack.name == prefix + c.name)
    name = f"{c.name} twin"
    dx, dy = (0, far) if turned else (far, 0)
    racks = [rack, replace(rack, rack=replace(rack.rack, name=prefix + name),
                           x_mm=rack.x_mm + dx, y_mm=rack.y_mm + dy)]  # fmt: skip
    trays = []
    for w in layout.pathways:
        (ax, ay), (bx, by) = sorted((w.points[0], w.points[-1]))
        trays.append(replace(w, points=((ax - dx, ay - dy), (bx + dx, by + dy))))
    two = [c, replace(c, name=name, box=(x0 + far, y0, x1 + far, y1))]
    return two, replace(layout, racks=racks, pathways=trays)


def _drops(cabinets: Sequence[PodCabinet], layout: Layout, prefix: str,
           at: TrayLines) -> tuple[float, float]:  # fmt: skip
    """What a cable's two drops add to its way, and how far along the tray the bend of one takes it,
    as the routing engine lays them: every cabinet and row tray is alike, so two cabinets in a row
    say it for all."""
    first: dict[tuple[int, int], PodCabinet] = {}
    for b in cabinets:
        a = first.setdefault((b.line, b.row), b)
        far = abs(a.box[0] - b.box[0])
        if far > 3 * (b.box[2] - b.box[0]):  # past the bends of both waterfalls
            break
    names = prefix + a.name, prefix + b.name
    racks = [r for r in layout.racks if r.rack.name in names]
    row = racks[0].group
    number = int(row.name.rpartition(" ")[2]) if row else 0
    trays = [w for w in layout.pathways if w.name == prefix + at.row_name(number)]
    small = Layout(layout.floor, racks=[replace(r, space=None) for r in racks], pathways=trays)
    route = tray_study(small, [], [TrayRoute("two", *names)]).routes["two"]
    lying = sum(e.length_mm for e in route.edges if e.kind == "run")
    return route.length_mm - far, (far - lying) / 2
