"""The cables of a hall's pods, and how full they make its trays (#994).

A ``PodCable`` says what cabinets of one kind send to those of another: which assembly, how many,
within an SU, a pod or the whole hall, and in which tray tier. ``cabling`` lays them all in the
trays of a ``planning.floor.pods.PodPlan``, each the shortest way: along its row tray, the backbone
tray and the nearer cross tray. It gives the fill of every stretch of tray, by the same rule as
``routing.tray_study``, and every cable's length.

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
from .pods import PodCabinet, PodPlan, _centers, _tray_lines
from .rules import RuleError

__all__ = ["PodCable", "PodCabling", "PodRoute", "PodStretch", "add_fills", "cabling"]

_like = lru_cache(maxsize=1 << 16)(fnmatchcase)  # a search asks the same of every plan
WITHIN = ("su", "pod", "hall")
BACKBONE = " backbone tray"  # what every backbone tray's name ends with
Leg = tuple[str, float, float]  # a tray, and from where to where along it


@dataclass(frozen=True, slots=True)
class PodCable:
    """What cabinets ``a`` send to cabinets ``b``: ``quantity`` cables of one ``assembly``, in one
    ``tray_tier``, 1 the lowest.

    ``a`` and ``b`` name a kind of cabinet (``"LEAF"``, as ``PodRacks`` has it) or cabinets
    (``"MDA-A-*"``); ``*`` stands for any letters. Only cabinets of the same SU or pod are joined,
    or any in the hall, as ``within`` says. Each ``a`` sends ``quantity`` to every ``b`` there, or
    with ``in_turn`` to one of them: the first to the first, the second to the second, and round
    again."""

    assembly: TrayAssembly
    a: str
    b: str
    quantity: int
    within: str = "pod"
    in_turn: bool = False
    tray_tier: int = 1

    def __post_init__(self):
        if self.within not in WITHIN:
            raise RuleError(f"Cables run within an {', a '.join(WITHIN[:2])} or a {WITHIN[2]}, "
                            f"not {self.within!r}.")  # fmt: skip
        if self.quantity < 1 or self.tray_tier < 1:
            raise RuleError(f"{self.assembly.name} from {self.a} to {self.b}: the quantity and the "
                            "tray tier count from 1.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class PodRoute:
    """The way from cabinet ``a`` to cabinet ``b``: its ``length_mm``, with both drops and the
    slack at both ends. Where two cross trays are equally near, routes take them by turns, and
    ``cross_tray`` names this one's."""

    a: str
    b: str
    length_mm: float
    cross_tray: str = ""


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
    cabinets joined (``routes``, by name) and how many of each assembly run there (``loads``).
    Made by ``cabling``."""

    plan: PodPlan
    layout: Layout
    assemblies: Mapping[str, TrayAssembly]
    routes: Mapping[str, PodRoute]
    loads: tuple[Load, ...]
    slack_mm: int
    standard: str
    fill_limit_pct: float | None
    _runs: Mapping[tuple[str, int], Sequence[tuple[float, float, str, int, str]]] = field(
        repr=False, compare=False
    )
    _measured: dict[tuple[str, int], list[PodStretch]] = field(
        repr=False, compare=False, default_factory=dict
    )

    @cached_property
    def _stretches(self) -> tuple[PodStretch, ...]:
        for (name, tier), runs in self._runs.items():
            if (name, tier) in self._measured:
                continue
            step: dict[float, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for a, b, assembly, n, _ in runs:
                step[a][assembly] += n
                step[b][assembly] -= n
            now: dict[str, int] = defaultdict(int)
            out = self._measured[name, tier] = []
            for at, end in pairwise(sorted(step)):
                for assembly, n in step[at].items():
                    now[assembly] += n
                if mix := {c: n for c, n in sorted(now.items()) if n}:
                    where = f"{at:.0f} to {end:.0f} mm"
                    out.append(PodStretch(at, end, self._trays.fill(name, tier, mix, where)))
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
                for a, b, assembly, n, route in self._runs[stretch.fill.pathway, stretch.fill.tier]
                if a <= stretch.start_mm and stretch.end_mm <= b]  # fmt: skip

    def only(self, keep: Callable[[PodRoute], bool]) -> PodCabling:
        """The same plan with only some of its cables.

        Parameters
        ----------
        keep
            Whether a route's cables stay.

        Returns
        -------
        PodCabling
            The cabling without the others.
        """
        routes = {k: r for k, r in self.routes.items() if keep(r)}
        runs = {k: [x for x in v if x[4] in routes] for k, v in self._runs.items()}
        # a tray that keeps all its cables is as full as it was
        same = {k: v for k, v in self._measured.items() if len(runs[k]) == len(self._runs[k])}
        out = replace(self, routes=routes, _runs={k: v for k, v in runs.items() if v},
                      loads=tuple(x for x in self.loads if x.route in routes),
                      _measured=same)  # fmt: skip
        out.__dict__["_trays"] = self._trays
        return out

    def fills(self) -> tuple[TierFill, ...]:
        """Every tray tier that carries cables, at its worst stretch, by tray then tier."""
        return tuple(worst_fills(s.fill for s in self._stretches).values())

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
        """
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
                          [TrayRoute(k, r.a, r.b, via=self._via(r))
                           for k, r in self.routes.items() if k in chosen],
                          loads, tiers=tiers, slack_mm=self.slack_mm, standard=self.standard,
                          fill_limit_pct=self.fill_limit_pct)  # fmt: skip

    def _via(self, route: PodRoute) -> tuple[str, ...]:
        """Where the route gets on its cross tray, if it could as well have taken another."""
        if not route.cross_tray:
            return ()
        corridor = next(c.row // 2 for c in self.plan.cabinets() if route.a.endswith(c.name))
        end = next(p.box_mm for p in self.layout.racks if p.rack.name == route.b)
        at = [n for n in self._ports.get(route.cross_tray, ())
              if f"Corridor {corridor + 1} backbone tray" in n.id]  # fmt: skip
        return (min(at, key=lambda n: math.dist(n.at[:2], end[:2])).id,)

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
        some cables have no cabinet to run from or to.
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
    held: dict[tuple[str, str, int], int] = defaultdict(int)
    runs: dict[tuple[str, int], list[tuple[float, float, str, int, str]]] = defaultdict(list)
    laid: dict[str, tuple[list[Leg], float, str]] = {}
    drops_mm, lead_mm = _drops(cabinets, layout, prefix)
    ways = _Ways(plan, prefix, lead_mm)
    for x in cables:
        cable = assemblies.setdefault(x.assembly.name, x.assembly)
        if cable != x.assembly:
            raise RuleError(f"Two assemblies are named {cable.name}.")
        for a, b in _pairs(x, cabinets):
            route = f"{prefix}{a.name} to {prefix}{b.name}"
            legs, flat_mm, tied = laid.get(route) or ways.between(a, b)
            laid[route] = legs, flat_mm, tied
            routes[route] = PodRoute(prefix + a.name, prefix + b.name,
                                     flat_mm + drops_mm + 2 * slack_mm, tied)  # fmt: skip
            held[cable.name, route, x.tray_tier] += x.quantity
            for tray, s, e in legs:
                runs[tray, x.tray_tier].append((s, e, cable.name, x.quantity, route))
    loads = tuple(Load(c, r, n, t) for (c, r, t), n in held.items())
    return PodCabling(plan, layout, assemblies, routes, loads, slack_mm, standard,
                      fill_limit_pct, runs)  # fmt: skip


def _pairs(x: PodCable, cabinets: Sequence[PodCabinet]) -> list[tuple[PodCabinet, PodCabinet]]:
    """The cabinets one kind of cable joins, in order."""

    def group(c: PodCabinet) -> tuple[int, ...] | None:
        if x.within == "hall":
            return ()
        if x.within == "pod":
            return (c.pod,) if c.pod else None
        return (c.pod, c.su) if c.su else None

    ends: dict[tuple[int, ...], tuple[list[PodCabinet], list[PodCabinet]]] = {}
    for c in cabinets:
        g = group(c)
        if g is not None:
            for k, name in enumerate((x.a, x.b)):
                if _like(c.kind, name) or _like(c.name, name):
                    ends.setdefault(g, ([], []))[k].append(c)
    out = []
    for starts, stops in ends.values():
        for i, a in enumerate(starts if stops else ()):
            out += [(a, b) for b in ([stops[i % len(stops)]] if x.in_turn else stops)
                    if a.name != b.name]  # fmt: skip
    if not out:
        raise RuleError(f"{x.assembly.name}: no {x.a} and {x.b} are in the same {x.within}.")
    return out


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
    from ...routing.density_report import (
        OVER_COLOR,
        SHARE_COLORS,
        limit_share,
        share_color,
        share_words,
    )

    d.layers.setdefault(layer, Layer(label="Tray fill"))
    room, trays = cabling.plan.rows.room, {w.name: w for w in cabling.layout.pathways}
    shown = [s for s in cabling.stretches() if tray_tier in (None, s.fill.tier)]
    for s in sorted(shown, key=lambda s: (s.fill.status == "over", limit_share(s.fill))):
        f, (a, b) = s.fill, (s.start_mm, s.end_mm)
        strip = (0, a, room.length_mm, b) if BACKBONE in f.pathway else (a, 0, b, room.width_mm)
        x0, y0, x1, y1 = room.in_building(strip)
        w0, z0, w1, z1 = trays[f.pathway].boxes()[0]
        x0, y0, x1, y1 = max(x0, w0), max(y0, z0), min(x1, w1), min(y1, z1)
        share, over = limit_share(f), f.status == "over"
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=share_color(share, over), layer=layer,
                   title=f"{f.pathway}, tray tier {f.tier}: {f.cables:,} cables, {f.fill_pct:.1f} "
                         f"% full, {share_words(share)} of its limit"))  # fmt: skip
    bounds = d.bounds()
    if bounds is None:
        return d
    x, _, right, y = bounds
    size = max((right - x) / 140, 150)
    y += size * 1.5
    says = "Share of the fill limit in use:"
    d.add(Text(x, y + size / 2, says, size, anchor="start", layer=layer))
    x += text_width(says, size) + size
    was = 0.0
    for most, color in (*SHARE_COLORS, (math.inf, OVER_COLOR)):
        says = f"{was:g} to {most:g} %" if most < math.inf else "over the limit"
        d.add(Rect(x, y, size * 1.5, size, fill=color, layer=layer))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
        x += size * 3.5 + text_width(says, size)
        was = most
    return d


class _Ways:
    """The shortest way between any two cabinets of a plan, in its trays."""

    def __init__(self, plan: PodPlan, prefix: str, lead_mm: float):
        self.lead, self.turns = lead_mm, 0
        rows = plan.rows
        used = {(p.corridor, n) for p in plan.pods for n in p.lines}
        used |= {(m.corridor, n) for m in plan.mdas for n in m.lines}
        self.x, self.y, self.cross = _centers(rows), _tray_lines(rows), plan.cross_mm
        self.backbone = {m: f"{prefix}Corridor {m + 1} backbone tray" for m, _ in used}
        self.row = {(n, 2 * m + side): f"{prefix}Row {rows.row_number(n, 2 * m + side)} tray"
                    for m, n in used for side in (0, 1)}  # fmt: skip
        self.over = [f"{prefix}Cross tray {i}" for i, _ in enumerate(self.cross, 1)]

    def between(self, a: PodCabinet, b: PodCabinet) -> tuple[list[Leg], float, str]:
        """The stretch of each tray a cable takes, how far it is between the cabinets, and the cross
        tray where two would do. The bend of a drop carries the cable some way along before it
        lies in the tray."""
        tied = ""
        (xa, ya), (xb, yb) = ((  # where each cabinet's cables come up
            (c.box[0] + c.box[2]) / 2, self.y[c.line]) for c in (a, b))  # fmt: skip
        ra, rb = (a.line, a.row), (b.line, b.row)
        if ra == rb:
            legs = [(self.row[ra], xa, xb)]
        else:
            m, n = a.row // 2, b.row // 2
            legs = [(self.row[ra], xa, self.x[m]), (self.row[rb], self.x[n], xb)]
            if m == n:
                legs.insert(1, (self.backbone[m], ya, yb))
            else:
                far = [abs(ya - at) + abs(yb - at) for at in self.cross]
                near = [k for k, mm in enumerate(far) if mm - min(far) < 1]
                k = near[0]
                if len(near) > 1:
                    k = near[self.turns % len(near)]
                    self.turns += 1
                    tied = self.over[k]
                at = self.cross[k]
                legs[1:1] = [(self.backbone[m], ya, at), (self.over[k], self.x[m], self.x[n]),
                             (self.backbone[n], at, yb)]  # fmt: skip
        flat = sum(abs(s - e) for _, s, e in legs)
        out = []
        for i, (tray, s, e) in enumerate(legs):
            lo = self.lead if i == 0 else 0
            hi = self.lead if i == len(legs) - 1 else 0
            lo, hi = (s + lo, e - hi) if s < e else (e + hi, s - lo)
            if lo < hi:
                out.append((tray, lo, hi))
        return out, flat, tied


def _drops(cabinets: Sequence[PodCabinet], layout: Layout, prefix: str) -> tuple[float, float]:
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
    trays = [w for w in layout.pathways if row and w.name == f"{row.name} tray"]
    small = Layout(layout.floor, racks=[replace(r, space=None) for r in racks], pathways=trays)
    route = tray_study(small, [], [TrayRoute("two", *names)]).routes["two"]
    lying = sum(e.length_mm for e in route.edges if e.kind == "run")
    return route.length_mm - far, (far - lying) / 2
