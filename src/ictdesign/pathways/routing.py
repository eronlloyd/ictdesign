"""Cables routed through a layout's trays: the route of each cable, the tray segments,
fittings and waterfalls it passes through, the fill of every segment, and what is too full.

``spaces.routes`` finds the shortest route between two racks through the pathways, and
``pathways.components`` cuts the pathways into keyed segments, fittings and waterfalls.
``route_cables(layout, cables)`` puts the two together for a list of ``Cable``s, each with its
two ends and a ``cabling.cables.CableLine`` (one cable, or a bundle of them): it routes every
cable, lists the components it passes by their keys, adds up the cables in every segment and
works out each segment's fill with ``pathways.tray`` (or ``pathways.conduit``), through
``components.fill``. A segment's fill counts every cable that passes along any part of it.

The ``CablePlan`` it returns has the routed cables, a ``SegmentFill`` for every segment that
carries cables, a cable ``schedule`` and the ``problems`` found:

* ``fill`` (an error): a segment over its fill limit, as ``pathways.tray`` sets it for the
  standard chosen;
* ``dense-fill`` (a warning): a segment over ``dense_pct``, by default the standard's target
  for the initial installation (TIA-569 / BICSI practice: 25%), so cables added later still
  fit.

The fill limits and targets are those of ``pathways.tray``; their values need validation
against the standards (pending). ``fill_plan(layout, plan)`` draws the floor plan with every
segment shaded by its fill.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Room", rect(0, 0, 12000, 6000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> a = lay.place(Rack(cab, name="MDA"), 1200, 1330)
>>> b = lay.place(Rack(cab, name="HDA"), 9000, 1330)
>>> lay.pathways.append(Pathway("Ladder", ((600, 1865), (11400, 1865)), 152.4, 2700,
...                             product="generic:ladder-6x4"))
>>> plan = route_cables(lay, [Cable("Trunk 1", "MDA", "HDA", CableLine.of("cat6a", 96))])
>>> [(s.key, s.count, round(s.fill_pct, 1), s.status) for s in plan.segments]
[('pathway:Ladder:1', 96, 28.3, 'dense')]
>>> print(plan.problems[0].message)
Ladder (pathway:Ladder:1) is 28.3 % full from 0.9 to 8.7 m along it, over the 25 % kept for the \
initial installation (TIA-569 / BICSI practice): route some of its 96 cables another way or use a \
wider tray.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from ..cabling.cables import CableLine
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, fmt, snap, within
from ..problems import Problem as BaseProblem
from .components import (
    _TRAY_FILL,
    SNAP_MM,
    VERTICAL_KINDS,
    Component,
    along,
    components,
    tray_load,
)
from .components import fill as component_fill
from .components import runs as joined_runs

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.trace import Trace
    from ..draw import Drawing
    from ..draw.label_rules import LabelRule
    from ..routing.bends import BendPoint
    from ..routing.search import Route as RoutingRoute
    from ..spaces.floor import Layout
    from ..spaces.routes import Leg, Route
    from .bends import Point3
    from .breakouts import PlacedBreakout

__all__ = ["Cable", "CablePlan", "Lane", "LaneFill", "Problem", "RoutedCable", "RoutingError",
           "SegmentFill", "Stretch", "TRACE_LINES", "bend_radius", "cables_from_trace",
           "fill_plan", "fit_bends",
           "route_cables"]  # fmt: skip

LEG_OD_MM = 2.0  # a breakout leg's outside diameter; design default, needs validation
_DAM_PCT = 50.0  # a bundle deeper than this share of the tray's depth dams cables dropping out
STATUSES = ("ok", "dense", "over", "unsized")


class RoutingError(ICTDesignError):
    """A cable that cannot be routed: an end that names no rack, or no route between them."""


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A problem a cable plan found (``ictdesign.problems.Problem``), with the plan point it is
    at (``at_mm``, x and y) when it is at one place, such as a fitting or a drop-out, so
    ``fill_plan`` can mark it; None for a whole segment."""

    at_mm: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class Cable:
    """A cable to route: its ``name``, its two ends ``a`` and ``b`` (a rack's index in the
    layout, the rack, or its name, grid location, TIA-606 identifier or facility ID), what it
    is (``line``: one cable, or a bundle of ``line.count`` cables run together), the slack
    left at each end, in meters, for the service loop and the run inside the rack, and the
    ``lane`` it takes in trays divided into lanes (``Lane``); left empty, its type picks
    one."""

    name: str
    a: object
    b: object
    line: CableLine
    slack_m: float = 0.0
    lane: str = ""  # the lane it takes in trays that have lanes; "" to go by its type

    def __post_init__(self):
        if not self.name:
            raise RoutingError("A cable needs a name.")
        if not (math.isfinite(self.slack_m) and self.slack_m >= 0):
            raise RoutingError(f"{self.name}: slack_m must be 0 or more.")

    def reversed(self) -> Cable:
        """The cable with its two ends swapped.

        Returns
        -------
        Cable
            The cable.
        """
        return replace(self, a=self.b, b=self.a)


@dataclass(frozen=True, slots=True)
class Lane:
    """A lane of a tray: its ``name``, its ``width_mm`` (None for the width the other lanes
    leave, as in ``pathways.tray.LaneInput``), and the ``cable_types`` (``cabling.cables``
    slugs such as ``cat6a``) that go in it unless a cable names its lane. A lane with no
    ``cable_types`` takes every cable no other lane takes; with two such lanes, each cable
    names its own. Lanes are laid out across the tray
    from its left, looking from its first point toward its last."""

    name: str
    width_mm: float | None = None
    cable_types: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.name:
            raise RoutingError("A lane needs a name.")


@dataclass(frozen=True, slots=True)
class LaneFill:
    """One lane of a stretch: its name and width, the cables in it and their count, its fill
    and limit in percent, the ``dense_pct`` it is held to, and its ``status``."""

    name: str
    width_mm: float
    cables: tuple[str, ...]
    count: int
    fill_pct: float
    limit_pct: float
    dense_pct: float | None
    status: str


@dataclass(frozen=True, slots=True)
class RoutedCable:
    """A cable and its route (a ``spaces.routes.Route``), with the keys of the tray
    ``segments``, ``fittings`` and ``waterfalls`` it passes through, in order from end ``a``,
    the ``bends`` (fittings where it turns) and the pathways it ``drops`` out of at each end."""

    cable: Cable
    route: Route
    segments: tuple[str, ...]
    fittings: tuple[str, ...]
    waterfalls: tuple[str, ...]
    bends: tuple[str, ...] = ()  # the fittings where it turns, in order
    drops: tuple[str, ...] = ()  # the pathways it drops out of at end a and end b
    path: RoutingRoute | None = field(default=None, repr=False, compare=False)  # edge by edge

    @property
    def name(self) -> str:
        return self.cable.name

    @property
    def length_m(self) -> float:
        """The route's length, horizontal and vertical, with the slack at both ends."""
        return self.route.length_m

    def reversed(self) -> RoutedCable:
        """The cable from its end ``b`` to its end ``a``, by the same way.

        Returns
        -------
        RoutedCable
            The cable, with everything it passes through in the new order.
        """
        r = self.route
        return RoutedCable(
            self.cable.reversed(),
            replace(r, a=r.b, b=r.a, points=r.points[::-1], pathways=r.pathways[::-1]),
            self.segments[::-1], self.fittings[::-1], self.waterfalls[::-1], self.bends[::-1],
            self.drops[::-1], None if self.path is None else self.path.reversed())  # fmt: skip

    def bend_points(self, start: tuple[float, float] | None = None,
                    end: tuple[float, float] | None = None, *,
                    od_multiple: float | None = None) -> tuple[BendPoint, ...]:  # fmt: skip
        """Every bend the cable takes from rack to rack, in order: round each fitting, up or down,
        and off the tray into each rack, each with its angle, its radius and how that suits this
        cable: its ``risk`` is ``tight`` where the radius is under the cable's least
        (``bend_radius``), ``square`` over a tray's side (``routing.bends``), and ``unknown`` for a
        cable with no least radius to go by.

        Parameters
        ----------
        start
            A point on the plan (x, y) the cable passes, to start from; end ``a`` when None.
        end
            One to stop at; end ``b`` when None.
        od_multiple
            Judge the bends against this many times the cable's outside diameter, such as 10, in
            place of the multiple for its type.

        Returns
        -------
        tuple[BendPoint, ...]
            The bends.

        Raises
        ------
        RoutingError
            The cable doesn't pass a point given, or wasn't routed by ``route_cables``.
        """
        if self.path is None:
            raise RoutingError(f"{self.name} has no path to follow: route it with route_cables.")
        line = self.cable.line
        least_mm = None if od_multiple is None else od_multiple * line.od_mm
        try:
            found = self.path.bends(start, end, cable=line, bend_radius_mm=least_mm)
        except ICTDesignError as e:
            raise RoutingError(f"{self.name}: {e}") from None
        if least_mm is None and bend_radius(line)[0] is None:  # nothing to judge them against
            return tuple(b if b.risk == "square" else replace(b, risk="unknown", margin_mm=None)
                         for b in found)  # fmt: skip
        return found

    def total_bend_deg(self, start: tuple[float, float] | None = None,
                       end: tuple[float, float] | None = None) -> int:  # fmt: skip
        """What the cable's bends add up to, in degrees: rack to rack, or between two points it
        passes.

        Parameters
        ----------
        start
            As for ``bend_points``.
        end
            As for ``bend_points``.

        Returns
        -------
        int
            The total.
        """
        return sum(b.turn_deg for b in self.bend_points(start, end))

    def label(self, drawing: Drawing, text: str | LabelRule = "{name}: {total_bend_deg:g}°", *,
              od_multiple: float | None = None,
              project: Callable[[Point3], tuple[float, float, float]] | None = None,
              text_mm: float = 130.0) -> Drawing:  # fmt: skip
        """Put one label on the whole cable, beside the middle of its longest straight, on a plan
        or a 3D view. It is red when one of its bends is tight or square (``bend_points``).

        Parameters
        ----------
        drawing
            A view of the layout, as for ``bends.mark``. The label is added to it.
        text
            What it says, as a format string. ``{name}``, ``{length_m}``, ``{total_bend_deg}`` and
            ``{bends}``, how many there are, are filled in. Or a label rule
            (``draw.label_rules``), which says how the label looks, where it goes and whether it is
            repeated; it can ask for ``name``, ``length_m``, ``bends``, ``total_bend_deg`` and
            ``bend_risk``, the worst of its bends.
        od_multiple
            As for ``bend_points``.
        project
            A 3D view's ``ifc.view.projection`` with ``plan=True``; straight down by default.
        text_mm
            The height of the text, on the floor.

        Returns
        -------
        Drawing
            The drawing.

        Raises
        ------
        RoutingError
            It wasn't routed by ``route_cables``.
        SystemError
            ``text`` asks for something else.
        """
        from ..spaces.attributes import BEND_RISKS
        from .bends import _label, _label_by
        from .systems import _filled

        found = self.bend_points(od_multiple=od_multiple)
        if not isinstance(text, str):
            assert self.path is not None  # bend_points checked
            risks = {b.risk for b in found}
            return _label_by(drawing, text, {
                "id": f"cable:{self.name}", "kind": "cable", "part": "cable", "name": self.name,
                "length_m": round(self.length_m, 2), "bends": len(found),
                "total_bend_deg": self.total_bend_deg(),
                "bend_risk": next((r for r in BEND_RISKS if r in risks), "ok"),
            }, [self.path.points()], project, text_mm)  # fmt: skip
        said = _filled(text, {
            "name": lambda: self.name, "length_m": lambda: self.length_m,
            "total_bend_deg": self.total_bend_deg, "bends": lambda: len(found)})  # fmt: skip
        assert self.path is not None  # bend_points checked
        return _label(drawing, said, list(itertools.pairwise(self.path.points())),
                      tight=any(b.risk in ("tight", "square") for b in found),
                      project=project, text_mm=text_mm)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Stretch:
    """A piece of a segment that the same cables run along: where it starts and ends, in mm
    from the segment's first point, the cables in it and their count, and its fill result,
    fill and limit in percent, ``dense_pct`` and ``status``, as for a ``SegmentFill``. In a
    tray with lanes, ``lanes`` gives each lane's fill, and the fill, limit and status are the
    fullest lane's."""

    start_mm: float
    end_mm: float
    cables: tuple[str, ...]
    count: int
    result: Any
    fill_pct: float | None
    limit_pct: float | None
    dense_pct: float | None
    status: str
    lanes: tuple[LaneFill, ...] = ()


@dataclass(frozen=True, slots=True)
class SegmentFill:
    """One tray segment and the cables routed through it: its ``key`` and ``pathway``, and the
    names of all the ``cables`` that run along any part of it. Cables join and leave a segment
    at drop-outs, so it is cut into ``stretches`` that the same cables run along. The rest
    describes the fullest stretch: how many cables run along it (``count``, bundles counted in
    full), its fill result (a ``pathways.tray.TrayFillResult``, a
    ``pathways.conduit.ConduitFillResult`` or None for a carrier these do not size), the fill
    and its limit in percent, the ``dense_pct`` it is held to, and its ``status``: ``ok``,
    ``dense``, ``over`` or ``unsized``."""

    key: str
    pathway: str
    component: Component
    cables: tuple[str, ...]
    count: int
    result: Any
    fill_pct: float | None
    limit_pct: float | None
    dense_pct: float | None
    status: str
    stretches: tuple[Stretch, ...] = ()


@dataclass(frozen=True, slots=True)
class CablePlan:
    """Cables routed through a layout: the routed ``cables`` in the order given, a
    ``SegmentFill`` for every segment that carries any, in the order of
    ``pathways.components``, the ``problems`` found, and the fill ``standard`` used.

    ``laid`` holds the cables as they lie in the trays, which the segments name: the same ones,
    but each breakout given to ``route_cables`` as its trunk, up to the fan-out, and its legs."""

    cables: tuple[RoutedCable, ...]
    segments: tuple[SegmentFill, ...]
    problems: tuple[Problem, ...] = ()
    standard: str = "tia"
    labels: dict = field(default_factory=dict, compare=False, repr=False)  # rack labels
    laid: tuple[RoutedCable, ...] = field(default=(), compare=False, repr=False)

    def __str__(self) -> str:
        full = max((s for s in self.segments if s.fill_pct is not None),
                   key=lambda s: s.fill_pct or 0.0, default=None)  # fmt: skip
        worst = (
            f"; the fullest, {full.key}, {fmt(full.fill_pct or 0.0, 'fill_pct')}" if full else ""
        )
        found = len(self.problems)
        return (f"{len(self.cables)} cables routed over {len(self.segments)} segments{worst}; "
                f"{found} problem{'' if found == 1 else 's'}")  # fmt: skip

    def cable(self, name: str) -> RoutedCable:
        """The routed cable of that name."""
        for c in self.cables:
            if c.cable.name == name:
                return c
        raise RoutingError(f"No cable is named {name!r}.")

    def segment(self, key: str) -> SegmentFill:
        """The fill of the segment with that key."""
        for s in self.segments:
            if s.key == key:
                return s
        raise RoutingError(f"No cable runs in segment {key!r}.")

    def schedule(self) -> list[dict]:
        """A cable schedule: one row a cable, with its name, its ends, the pathways it runs
        in, its length in meters (with slack) and the fullest segment on its way."""
        fills = {s.key: s for s in self.segments}
        rows = []
        for c in self.cables:
            worst = max((fills[k] for k in c.segments if fills[k].fill_pct is not None),
                        key=lambda s: s.fill_pct or 0.0, default=None)  # fmt: skip
            rows.append({
                "cable": c.cable.name,
                "from": self.labels.get(c.route.a, str(c.route.a)),
                "to": self.labels.get(c.route.b, str(c.route.b)),
                "count": c.cable.line.count,
                "pathways": ", ".join(c.route.pathways),
                "length_m": c.length_m,
                "fullest_segment": worst.key if worst else "",
                "fullest_pct": round(worst.fill_pct or 0.0, 1) if worst else None,
            })  # fmt: skip
        return rows


def _rack(layout, ref) -> int:
    """The index of the rack ``ref`` names in the layout."""
    from ..spaces.floor import PlacedRack

    if isinstance(ref, bool):
        raise RoutingError(f"{ref!r} does not name a rack.")
    if isinstance(ref, int):
        if not 0 <= ref < len(layout.racks):
            raise RoutingError(f"The layout has no rack {ref}.")
        return ref
    if isinstance(ref, PlacedRack):
        try:
            return layout.racks.index(ref)
        except ValueError:
            raise RoutingError("That rack is not in the layout.") from None
    found = [
        i
        for i, p in enumerate(layout.racks)
        if ref in (p.rack.name, p.facility_id, layout.location(p), layout.identifier(p))
    ]
    if not found:
        raise RoutingError(f"No rack in the layout is named {ref!r}.")
    if len(found) > 1:
        raise RoutingError(f"{len(found)} racks are named {ref!r}; give its index instead.")
    return found[0]


def _passes(legs, segs, fits):
    """The segments and fittings that a route's legs pass, in order, and the stretch of each
    segment it runs along (mm from the segment's first point)."""
    seg_keys: list[str] = []
    fit_keys: list[str] = []
    spans: dict[str, tuple[float, float]] = {}
    for leg in legs:
        p, q = leg.start, leg.end
        length = math.hypot(q[0] - p[0], q[1] - p[1])
        hits = []
        for c in segs.get(leg.pathway, ()):
            a, b = c.points[0][:2], c.points[1][:2]
            t0, t1 = along(p, q, a, bounded=False), along(p, q, b, bounded=False)
            if t0 is None or t1 is None:
                continue
            lo, hi = sorted((t0, t1))
            if min(hi, length) - max(lo, 0.0) > SNAP_MM:
                hits.append(((max(lo, 0.0) + min(hi, length)) / 2, "s", c.key))
                seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
                sp, sq = along(a, b, p, bounded=False), along(a, b, q, bounded=False)
                lo_, hi_ = sorted((sp or 0.0, sq or 0.0))
                span = (max(lo_, 0.0), min(hi_, seg_len))
                old = spans.get(c.key)
                spans[c.key] = span if old is None else (min(old[0], span[0]),
                                                         max(old[1], span[1]))  # fmt: skip
        for c in fits:
            if leg.pathway not in c.pathways or (c.kind in VERTICAL_KINDS
                                                 and c.pathway != leg.pathway):  # fmt: skip
                continue
            t = along(p, q, c.points[0][:2], bounded=False)
            if t is not None and -SNAP_MM <= t <= length + SNAP_MM:
                hits.append((t, "f", c.key))
        for _, kind, key in sorted(hits):
            out = seg_keys if kind == "s" else fit_keys
            if key not in out:
                out.append(key)
    return seg_keys, fit_keys, spans


def _parted(runs: Sequence[Leg], fan: PlacedBreakout) -> tuple[list[Leg], list[Leg]]:
    """A way through the trays cut where a breakout's body lies in it: the part its trunk runs,
    and the part a leg does. A body in a bend or a drop cuts it at the nearest point."""
    cuts = []
    for i, leg in enumerate(runs):
        size = math.dist(leg.start, leg.end)
        if leg.pathway == fan.pathway and size:
            ux, uy = _unit2(leg.start, leg.end)
            t = (fan.body[0] - leg.start[0]) * ux + (fan.body[1] - leg.start[1]) * uy
            t = min(max(t, 0.0), size)
            at = (leg.start[0] + ux * t, leg.start[1] + uy * t)
            cuts.append((math.dist(at, fan.body), i, at))
    if not cuts:
        return list(runs), []
    _, i, at = min(cuts)
    return ([*runs[:i], replace(runs[i], end=at)],
            [replace(runs[i], start=at), *runs[i + 1:]])  # fmt: skip


def route_cables(
    layout: Layout,
    cables: Sequence[Cable],
    *,
    standard: str = "tia",
    dense_pct: float | None = None,
    lanes: Mapping[str, Sequence[Lane]] | None = None,
    radius_kits: Mapping[str, float] | None = None,
    dam_pct: float = _DAM_PCT,
    breakouts: Mapping[str, PlacedBreakout] | None = None,
    leg_od_mm: float = LEG_OD_MM,
) -> CablePlan:
    """Route every cable through the layout's pathways by the shortest route
    (``spaces.routes``) and work out the fill of every tray segment it passes through.

    ``standard`` is a ``pathways.tray`` rule set (``tia`` or ``nec``). A segment over its
    limit is a ``fill`` error; one over ``dense_pct`` (by default the standard's target for
    the initial installation, none for ``nec``) is a ``dense-fill`` warning. Raises
    ``RoutingError`` for an end that names no rack, a rack with no pathway, or two ends no
    route joins.

    ``lanes`` divides trays into lanes, by pathway name: each cable takes the lane it names,
    else the lane for its cable type, else the lane that takes any cable, and each lane's fill
    is worked out and checked on its own, as ``pathways.tray.calculate_lanes`` does.

    Every turn a cable takes at a fitting, and every drop-out, is checked against the cable's
    least bend radius (``bend_radius``): a fitting's inside radius is its product's, else the
    carrier's usual one (``components.fitting_radius``), or the radius of a bend radius kit
    fitted there (``radius_kits``, by fitting key or pathway name, in mm). A bend too tight
    is a ``bend-radius`` error; a drop-out from an open overhead tray with no waterfall is a
    ``drop`` warning.

    At each drop-out, the cables that run on past it form a bundle that the dropping cables
    leave across (across the lanes between theirs and the drop's side, in a tray with
    lanes). Where that bundle is deeper than ``dam_pct`` percent of the tray's depth, the
    dropping cables pile up over it: a ``cable-dam`` warning. The bundle's depth is its cables'
    cross-section spread over the width it lies in; this is a design heuristic, not a
    standard's rule.

    ``breakouts`` gives the cables that are breakouts, by name, as ``pathways.breakouts`` or
    ``pathways.trace_routes`` places them. Such a cable fills the trays as far as its fan-out
    body, and from there on each of its legs does, ``leg_od_mm`` across, to its own rack. In the
    fills and the problems they are named *B1 leg 1*, *B1 leg 2* and so on after the cable. In
    ``cables`` it stays one cable, with the way to its first leg's rack."""
    from ..spaces.routes import network, traced

    if dense_pct is not None and not (math.isfinite(dense_pct) and 0 < dense_pct <= 100):
        raise RoutingError("dense_pct must be more than 0 and at most 100.")
    if not (math.isfinite(dam_pct) and 0 < dam_pct <= 100):
        raise RoutingError("dam_pct must be more than 0 and at most 100.")
    names = [c.name for c in cables]
    fans = dict(breakouts or {})
    names += [f"{k} leg {n}" for k, fan in fans.items() for n in range(1, len(fan.legs) + 1)]
    for n in names:
        if names.count(n) > 1:
            raise RoutingError(f"Two cables are named {n!r}; give each its own name.")
    if lost := [n for n in fans if n not in names]:
        raise RoutingError(f"No cable is named {lost[0]!r}, which breakouts places.")
    if fans and not (math.isfinite(leg_od_mm) and leg_od_mm > 0):
        raise RoutingError("leg_od_mm must be more than 0.")
    lanes = {k: tuple(v) for k, v in (lanes or {}).items() if v}
    known = {w.name for w in layout.pathways}
    for k, ls in lanes.items():
        if k not in known:
            raise RoutingError(f"Lanes are given for {k!r}, which is not a pathway of the layout.")
        lane_names = [ln.name for ln in ls]
        if len(set(lane_names)) < len(lane_names):
            raise RoutingError(f"{k}: two lanes have the same name.")
    parts = joined_runs(components(layout))
    segs: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "segment":
            segs.setdefault(c.pathway, []).append(c)
    fits = [c for c in parts if c.kind in ("bend", "tee", "cross", "connector", "reducer",
                                           *VERTICAL_KINDS)]  # fmt: skip
    falls: dict[tuple[str, str], list[str]] = {}  # one over each vertical manager
    for c in parts:
        if c.kind == "waterfall":
            falls.setdefault((c.mount, c.pathway), []).append(c.key)
    net = network(layout)
    routed: list[RoutedCable] = []
    laid: list[RoutedCable] = []  # the same, each breakout as its trunk and its legs
    labels: dict[int, str] = {}
    along_: dict[tuple[str, str], tuple[float, float]] = {}
    for cable in cables:
        ia, ib = _rack(layout, cable.a), _rack(layout, cable.b)
        if ia == ib:
            raise RoutingError(f"{cable.name} starts and ends at the same rack.")
        try:
            r, runs, found = traced(layout, ia, ib, cable.slack_m, net)
        except ICTDesignError as e:
            raise RoutingError(f"{cable.name}: {e}") from None
        seg_keys, _, spans = _passes(runs, segs, fits)
        fit_keys, turns = _fittings(found)
        first, last = runs[0].pathway if runs else "", runs[-1].pathway if runs else ""
        wf = _falls(falls, layout, ia, first) + _falls(falls, layout, ib, last)
        for i in (ia, ib):
            labels[i] = layout.label(layout.racks[i])
        routed.append(RoutedCable(cable, r, tuple(seg_keys), tuple(fit_keys), wf,
                                  turns, (first, last), found))  # fmt: skip
        fan = fans.get(cable.name)
        if fan is None:
            laid.append(routed[-1])
        else:
            if fan.a != ia:
                raise RoutingError(f"{cable.name} starts at {labels[ia]}, but its breakout at "
                                   f"{layout.label(layout.racks[fan.a])}.")  # fmt: skip
            seg_keys, near, spans = _passes(_parted(runs, fan)[0], segs, fits)
            laid.append(replace(routed[-1], segments=tuple(seg_keys), fittings=tuple(near),
                                waterfalls=_falls(falls, layout, ia, first),
                                bends=tuple(k for k in turns if k in near),
                                drops=(first, "")))  # fmt: skip
            legs, leg_spans = _legs(layout, cable, fan, leg_od_mm, net, segs, fits, falls)
            laid += legs
            along_ |= leg_spans
        for k, span in spans.items():
            along_[(cable.name, k)] = span
    fills: list[SegmentFill] = []
    problems: list[Problem] = []
    for c in parts:
        if c.kind != "segment":
            continue
        through = [rc.cable for rc in laid if c.key in rc.segments]
        if not through:
            continue
        stretches = _stretches(c, through, along_, standard, dense_pct, lanes.get(c.pathway, ()))
        worst = max(stretches, key=lambda t: (t.fill_pct or 0.0, t.count))
        fills.append(SegmentFill(c.key, c.pathway, c, tuple(t.name for t in through),
                                 worst.count, worst.result, worst.fill_pct, worst.limit_pct,
                                 worst.dense_pct, worst.status, stretches))  # fmt: skip
        problems += _problems(c, stretches, standard, dense_pct)
    problems += _bend_problems(laid, parts, layout, radius_kits or {})
    problems += _dams(laid, parts, layout, along_, lanes, dam_pct)
    return CablePlan(tuple(routed), tuple(fills), tuple(problems), standard, labels,
                     tuple(laid))  # fmt: skip


def _falls(falls: Mapping[tuple[str, str], list[str]], layout: Layout, rack: int,
           pathway: str) -> tuple[str, ...]:  # fmt: skip
    """The waterfalls a cable takes from ``pathway`` to a rack, if there are any: one over each of
    the rack's vertical managers, which share its conductors."""
    from ..spaces.keys import rack_key

    return tuple(falls.get((rack_key(layout, layout.racks[rack]), pathway), ()))


def _legs(layout: Layout, cable: Cable, fan: PlacedBreakout, od_mm: float, net: Any,
          segs: dict[str, list[Component]], fits: list[Component],
          falls: Mapping[tuple[str, str], list[str]],
          ) -> tuple[list[RoutedCable], dict[tuple[str, str], tuple[float, float]]]:  # fmt: skip
    """A breakout's legs as cables of their own from its body on, and where each runs along every
    segment it passes."""
    from ..spaces.routes import traced

    out: list[RoutedCable] = []
    spans: dict[tuple[str, str], tuple[float, float]] = {}
    for n, leg in enumerate(fan.legs, 1):
        line = CableLine.custom(od_mm, leg.connectors, label=f"{cable.line.label} leg")
        one = Cable(f"{cable.name} leg {n}", fan.a, leg.rack, line, lane=cable.lane)
        r, runs, found = traced(layout, fan.a, leg.rack, 0.0, net)
        beyond = _parted(runs, fan)[1]
        seg_keys, near, own = _passes(beyond, segs, fits)
        turns = _fittings(found)[1]
        last = beyond[-1].pathway if beyond else ""
        bends = tuple(k for k in turns if k in near)
        out.append(RoutedCable(one, r, tuple(seg_keys), tuple(near),
                               _falls(falls, layout, leg.rack, last),
                               bends, ("", last), found))  # fmt: skip
        spans |= {(one.name, k): span for k, span in own.items()}
    return out, spans


# The cable each kind of TRACE connection is routed as, by its schedule media, unless the
# designer gives another (``cables_from_trace(..., lines=)``): only copper has a premises cable
# type in data/cables.toml, so fiber, twinax and active optical connections need one given.
TRACE_LINES = {"copper": "cat6a"}


def cables_from_trace(
    doc: Trace,
    layout: Layout,
    *,
    lines: Mapping[str, CableLine] | None = None,
    slack_m: float = 0.0,
) -> list[Cable]:
    """The ``Cable``s to route for a TRACE record's connections between two racks of a layout.

    Each data connection (``cabling.trace.Trace``; the power plane is left out) whose ends are
    in two different racks becomes a ``Cable`` named by its TRACE identifier (its ``label``,
    else ``AD02-42:MPO1 / AD03-42:MPO1``), from the rack of its first A-end port to the rack
    of its first B-end port. A rack of the record is found in the layout by its identifier
    (``1DC.AD02``, or ``AD02`` within the space) as a rack's name, grid location, TIA-606
    identifier or facility ID. What the cable is comes from the connection's media in the
    schedule (``copper``, ``single-mode``, ``multimode``, ``twinax``, ``active optical``):
    ``lines`` maps a media to its ``CableLine`` (one cable), over ``TRACE_LINES``, which has
    only Category 6A for copper; a fiber connection with no line given is an error, as the
    library has no premises fiber cable type to assume. Cords within one rack are skipped.

    Parameters
    ----------
    doc
        The TRACE record (``cabling.trace.Trace``).
    layout
        The floor layout with the record's racks placed.
    lines
        The ``CableLine`` for each media, over the defaults.
    slack_m
        The slack at each end of every cable, in meters.

    Returns
    -------
    list[Cable]
        The cables, in the record's order.
    """
    from ..cabling.trace import is_power, port

    given = {m: CableLine.of(t, 1) for m, t in TRACE_LINES.items()} | dict(lines or {})
    rack_of = {p.name: r.id for r in doc.racks for p in r.devices}
    rows = doc.schedule()
    out = []
    for i, c in enumerate(doc.connections):
        if is_power(c) or not c.a or not c.b:
            continue
        a, b = rack_of.get(port(c.a[0]).device), rack_of.get(port(c.b[0]).device)
        if a is None or b is None or a == b:
            continue
        media = rows[i]["media"]
        if media not in given:
            raise RoutingError(f"Connection {rows[i]['id']} is {media or 'of unknown media'}: "
                               f"pass lines={{{media or 'media'!r}: CableLine...}} to say what "
                               "cable it is.")  # fmt: skip
        out.append(Cable(rows[i]["id"], _trace_rack(layout, a), _trace_rack(layout, b),
                         given[media], slack_m=slack_m))  # fmt: skip
    return out


def _trace_rack(layout, rack_id: str) -> int:
    """The layout's rack for a TRACE rack identifier, with or without its space."""
    try:
        return _rack(layout, rack_id)
    except RoutingError:
        if "." not in rack_id:
            raise
        return _rack(layout, rack_id.rpartition(".")[2])


def _problems(c: Component, stretches: tuple[Stretch, ...], standard: str,
              dense_pct: float | None) -> list[Problem]:  # fmt: skip
    """The fill problems of a segment: one for each lane (or the whole tray) at its fullest
    stretch."""
    units: dict[str, list[tuple[Stretch, Stretch | LaneFill]]] = {}
    for t in stretches:
        if t.result is None:
            continue
        for u in t.lanes or (t,):
            units.setdefault(u.name if isinstance(u, LaneFill) else "", []).append((t, u))
    out = []
    for lane, found in units.items():
        t, u = max(found, key=lambda tu: (tu[1].fill_pct or 0.0, tu[1].count))
        pct, limit, dense = u.fill_pct, u.limit_pct, u.dense_pct
        count, status, cables = u.count, u.status, u.cables
        if pct is None or status not in ("over", "dense"):
            continue
        refs = (c.key, *cables)
        where = f"{c.pathway} ({c.key})" + (f", lane {lane}," if lane else "")
        where += f" is {fmt(pct, 'pct')} full"
        if len(stretches) > 1:
            begin = fmt(t.start_mm / 1000, "m", unit=False)
            where += f" from {begin} to {fmt(t.end_mm / 1000, 'm')} along it"
        wider = "a wider lane" if lane else "a wider tray"
        if status == "over":
            out.append(Problem("fill", f"{where}, over its {limit:g} % limit "
                               f"({_label(standard)}): route some of its {count} cables "
                               f"another way or use {wider} or a deeper tray.", refs,
                               "error", t.result.reference))  # fmt: skip
        else:
            basis = "a designer's limit" if dense_pct is not None else _label(standard)
            out.append(Problem("dense-fill", f"{where}, over the {dense:g} % kept for the "
                               f"initial installation ({basis}): route some of its {count} "
                               f"cables another way or use {wider}.", refs, "warning",
                               "" if dense_pct is not None else t.result.reference))  # fmt: skip
    return out


def _lane_of(cable: Cable, lanes: Sequence[Lane], pathway: str) -> Lane:
    """The lane a cable takes in a tray with ``lanes``."""
    if cable.lane:
        for ln in lanes:
            if ln.name == cable.lane:
                return ln
        raise RoutingError(f"{cable.name} names lane {cable.lane!r}, which {pathway} does not "
                           f"have (it has {', '.join(ln.name for ln in lanes)}).")  # fmt: skip
    for ln in lanes:
        if cable.line.cable_type and cable.line.cable_type in ln.cable_types:
            return ln
    general = [ln for ln in lanes if not ln.cable_types]
    if len(general) == 1:
        return general[0]
    if general:
        raise RoutingError(f"{cable.name} could go in any of {pathway}'s lanes "
                           f"{', '.join(ln.name for ln in general)}: name its lane.")  # fmt: skip
    raise RoutingError(f"No lane of {pathway} takes {cable.name} ({cable.line.label}): name "
                       "its lane, or add a lane with no cable_types.")  # fmt: skip


def bend_radius(line: CableLine) -> tuple[float | None, str]:
    """A cable's least bend radius installed in a pathway (no pulling load), in mm, and its
    source: a multiple of its diameter for its type (``data/bend_radius.toml``), else its
    published radius while pulled, which is larger, else None when nothing is known."""
    from .. import data

    for row in data.rows("bend_radius", "cable"):
        if line.cable_type in row["cable_types"]:
            r = row["od_multiple"] * line.od_mm
            return max(r, row.get("min_mm", 0.0)), row["source"]
    if line.min_bend_radius_mm is not None:
        return line.min_bend_radius_mm, "the cable's least bend radius while pulled"
    return None, ""


def _fittings(found) -> tuple[list[str], tuple[str, ...]]:
    """The fittings an engine route (``routing.Route``) passes through, in order, and those
    where it turns (``bends``): in plan round a bend, tee or cross, or up or down through a
    change of level's two vertical bends. A short change of level the cable rolls over in one
    offset counts both its fittings."""
    passed: list[str] = []
    turns: list[str] = []
    here = found.a
    for e in found.edges:
        start, here = here, e.other(here)
        if e.kind != "fitting":
            continue
        if e.key.endswith(":offset"):
            base = e.key[: -len(":offset")]
            pts = e.points if e.a == start else e.points[::-1]
            up = pts[-1][2] > pts[0][2]
            keys = [base + ":bottom", base + ":top"] if up else [base + ":top", base + ":bottom"]
            turned = True
        else:
            keys, turned = [e.key], e.turn_deg > 0
        for k in keys:
            if k not in passed:
                passed.append(k)
            if turned and k not in turns:
                turns.append(k)
    return passed, tuple(turns)


def _unit2(a, b) -> tuple[float, float]:
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d else (0.0, 0.0)


def fit_bends(layout: Layout, cables: Sequence[Cable]) -> Layout:
    """The layout with each pathway's ``bend_radius_mm`` raised, where the cables routed
    through its bends, tees and crosses need more, to the largest least bend radius among them
    (``bend_radius``), as a conduit run is bent to suit its cables. Pathways no cable turns in,
    or whose fittings already sweep wide enough, keep their radius.

    >>> from ictdesign.cabling.cables import CableLine
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> from ictdesign.spaces.racks import Rack, rack_type
    >>> lay = Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3000))
    >>> cab = rack_type("generic-cabinet-42u-600x1070")
    >>> a = lay.place(Rack(cab, name="A"), 1000, 600)
    >>> b = lay.place(Rack(cab, name="B"), 6400, 4000, facing="west")
    >>> lay.pathways.append(Pathway("Tray", ((800, 1100), (6900, 1100), (6900, 5000)), 304.8,
    ...                             2400))
    >>> osp = CableLine("Feeder", 40.0, 1, 1.5, 2700, "fiber-osp")
    >>> fitted = fit_bends(lay, [Cable("Feed", "A", "B", osp)])
    >>> fitted.pathways[0].bend_radius_mm
    400.0
    """
    from .components import sweep_radius

    plan = route_cables(layout, cables)
    parts = {c.key: c for c in joined_runs(components(layout))}
    need: dict[str, float] = {}
    for rc in plan.cables:
        r = bend_radius(rc.cable.line)[0]
        if r is None:
            continue
        for key in rc.bends:
            for name in parts[key].pathways:
                need[name] = max(need.get(name, 0.0), r)
    ways = []
    for w in layout.pathways:
        r = need.get(w.name)
        ways.append(replace(w, bend_radius_mm=float(r)) if r is not None and r > sweep_radius(w)[0]
                    else w)  # fmt: skip
    return replace(layout, pathways=ways)


def _bend_problems(routed: list[RoutedCable], parts: list[Component], layout,
                   kits: Mapping[str, float]) -> list[Problem]:  # fmt: skip
    """Bends tighter than the cables turning in them need, and drop-outs with no waterfall."""
    from .components import DROPS_OUT, fitting_radius, sweep_radius

    by_key = {c.key: c for c in parts}
    ways = {w.name: w for w in layout.pathways}
    out: list[Problem] = []
    at: dict[str, list[RoutedCable]] = {}
    for rc in routed:
        for k in rc.bends:
            at.setdefault(k, []).append(rc)
    for key, rcs in at.items():
        c = by_key[key]
        kit = kits.get(key, kits.get(c.pathway))
        radius: float | None
        if kit is not None:
            radius, basis, source = kit, "a bend radius kit", ""
        else:
            w = ways[c.pathway]
            radius, source = sweep_radius(w)
            if c.radius_mm is not None:
                radius = c.radius_mm
            basis = ("set on the pathway" if w.bend_radius_mm is not None
                     else "its product" if c.product.radius_mm is not None
                     else f"usual for {c.carrier}" if fitting_radius(c.carrier)[0] is not None
                     else "1 x width, as Revit draws it")  # fmt: skip
        if radius is None:
            continue
        need = [(rc, *bend_radius(rc.cable.line)) for rc in rcs]
        tight = [
            (rc, r, src)
            for rc, r, src in need
            if r is not None and not within(r, radius, COINCIDENT_MM)
        ]
        if not tight:
            continue
        worst = max(tight, key=lambda t: t[1])
        what = f"a square junction ({basis})" if radius == 0 else (
            f"a {fmt(radius, 'mm')} inside radius ({basis})")  # fmt: skip
        names = ", ".join(rc.cable.name for rc, _, _ in tight)
        verb = "turns" if len(tight) == 1 else "turn"
        out.append(Problem("bend-radius", f"{names} {verb} at {key} over {what}, tighter than "
                           f"the {fmt(worst[1], 'mm')} {worst[0].cable.name} needs: fit a bend "
                           "radius kit or a fitting of a larger radius.",
                           (key, *(rc.cable.name for rc, _, _ in tight)), "error",
                           "; ".join(x for x in (worst[2], source) if x),
                           _center(c)))  # fmt: skip
    out += _drop_problems(routed)
    ways = {w.name: w for w in layout.pathways}
    falls = {(c.mount, c.pathway) for c in parts if c.kind in ("waterfall", "box-connector")}
    from ..spaces.keys import rack_key

    bare: dict[tuple[str, str], list[str]] = {}
    where: dict[tuple[str, str], tuple[float, float]] = {}
    for rc in routed:
        for rack, pathway in ((rc.route.a, rc.drops[0]), (rc.route.b, rc.drops[1])):
            w = ways.get(pathway)
            if w is None or w.kind != "overhead":
                continue
            carrier = _carrier_of(parts, pathway)
            rk = rack_key(layout, layout.racks[rack])
            if carrier in DROPS_OUT and (rk, pathway) not in falls:
                bare.setdefault((rk, pathway), []).append(rc.cable.name)
                x0, y0, x1, y1 = layout.racks[rack].box_mm
                where[(rk, pathway)] = ((x0 + x1) / 2, (y0 + y1) / 2)
    for (rk, pathway), dropping in bare.items():
        out.append(Problem("drop", f"{', '.join(dropping)} drop out of {pathway} to "
                           f"{rk.removeprefix('rack:')} with no waterfall: fit one so the "
                           "cables do not bend over the tray's edge.", (pathway, *dropping),
                           "warning", "", where[(rk, pathway)]))  # fmt: skip
    return out


def _drop_problems(routed: list[RoutedCable]) -> list[Problem]:
    """Cables that need more room than they have where they leave a tray for a rack: over the
    waterfall there, or as they turn off the tray toward it."""
    at: dict[tuple[str, int], list[tuple[RoutedCable, BendPoint]]] = {}
    for rc in routed:
        for b in rc.bend_points() if rc.path is not None else ():
            # a breakout's trunk leaves the tray only at its start, and a leg only at its end
            end = 0 if b.distance_mm < rc.route.length_m * 500 else 1
            if b.kind == "drop" and b.risk == "tight" and rc.drops[end]:
                at.setdefault((b.plane, b.radius_mm or 0), []).append((rc, b))
    out = []
    for (plane, radius_mm), found in sorted(at.items(), key=lambda kv: kv[0]):
        rc, worst = max(found, key=lambda f: f[1].need_mm)
        names = list(dict.fromkeys(f[0].cable.name for f in found))
        keys = list(dict.fromkeys(f[1].key for f in found))
        verb = "bends" if len(names) == 1 else "bend"
        over = plane == "vertical"
        how = "over a waterfall of" if over else "off the tray round"
        fix = ("fit a waterfall of a larger radius" if over
               else "move the tray or the rack so there is more room to turn")  # fmt: skip
        out.append(Problem("bend-radius", f"{', '.join(names)} {verb} {how} "
                           f"{fmt(radius_mm, 'mm')} at "
                           f"{', '.join(k.removeprefix('rack:') for k in keys)}, tighter than "
                           f"the {fmt(worst.need_mm, 'mm')} {rc.cable.name} needs: {fix}.",
                           (*keys, *names), "error" if over else "warning",
                           bend_radius(rc.cable.line)[1],
                           (float(worst.at[0]), float(worst.at[1]))))  # fmt: skip
    return out


def _center(c: Component) -> tuple[float, float]:
    """A fitting's plan point: its center, where its arms meet."""
    return (round(c.points[0][0], 1), round(c.points[0][1], 1))


def _along(c: Component, t: float) -> tuple[float, float]:
    """The plan point ``t`` mm along segment ``c`` from its first point."""
    (x0, y0, _), (x1, y1, _) = c.points[:2]
    ux, uy = _unit2((x0, y0), (x1, y1))
    return (round(x0 + ux * t, 1), round(y0 + uy * t, 1))


def _carrier_of(parts: list[Component], pathway: str) -> str:
    return next((c.carrier for c in parts if c.pathway == pathway and c.kind == "segment"), "")


def _dams(routed: list[RoutedCable], parts: list[Component], layout, spans,
          lanes: Mapping[str, Sequence[Lane]], dam_pct: float) -> list[Problem]:  # fmt: skip
    """Drop-outs where the cables leaving cross a bundle running on past them that is deeper
    than ``dam_pct`` of the tray's depth."""
    segs = [c for c in parts if c.kind == "segment"]
    falls = {(c.mount, c.pathway): c for c in parts if c.kind == "waterfall"}
    from ..spaces.keys import rack_key

    drops: dict[tuple[str, float, int], list[RoutedCable]] = {}
    for rc in routed:
        for end, rack, pathway in ((0, rc.route.a, rc.drops[0]), (-1, rc.route.b, rc.drops[1])):
            q = rc.route.points[end]  # the rack's center: the drop-out is across from it
            for c in segs:
                if c.pathway != pathway or (rc.cable.name, c.key) not in spans:
                    continue
                a, b = c.points[0][:2], c.points[1][:2]
                ux, uy = _unit2(a, b)
                t = (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
                if -SNAP_MM <= t <= c.length_mm + SNAP_MM:
                    drops.setdefault((c.key, round(t, 1), rack), []).append(rc)
                    break
    by_key = {c.key: c for c in segs}
    out: list[Problem] = []
    for (key, t, rack), dropping in drops.items():
        c = by_key[key]
        names = {rc.cable.name for rc in dropping}
        on = [rc for rc in routed if rc.cable.name not in names
              and (rc.cable.name, key) in spans
              and spans[(rc.cable.name, key)][0] < t - SNAP_MM
              and spans[(rc.cable.name, key)][1] > t + SNAP_MM]  # fmt: skip
        if not on:
            continue
        ls = tuple(lanes.get(c.pathway, ()))
        groups: list[tuple[list[RoutedCable], list[RoutedCable], float]] = []
        if ls:
            from .tray import LaneInput, resolve_lane_widths

            widths, _ = resolve_lane_widths([LaneInput(ln.width_mm, [], ln.name) for ln in ls],
                                            c.width_mm)  # fmt: skip
            fall = falls.get((rack_key(layout, layout.racks[rack]), c.pathway))
            (x0, y0, _), (x1, y1, _) = c.points[:2]
            ux, uy = _unit2((x0, y0), (x1, y1))
            left = fall is None or (fall.arms[0][0] * uy - fall.arms[0][1] * ux) > 0
            for i, ln in enumerate(ls):
                leaving = [rc for rc in dropping if _lane_of(rc.cable, ls, c.pathway) is ln]
                if not leaving:
                    continue
                cross = range(i) if left else range(i + 1, len(ls))
                crossed = {ls[k].name for k in cross}
                crossing = [rc for rc in on if _lane_of(rc.cable, ls, c.pathway).name in crossed]
                if crossing:
                    groups.append((leaving, crossing, sum(widths[k] for k in cross)))
        else:
            groups.append((dropping, on, c.width_mm))
        rk = rack_key(layout, layout.racks[rack]).removeprefix("rack:")
        for leaving, crossing, width in groups:
            depth = sum(rc.cable.line.area_total_mm2 for rc in crossing) / width
            if within(depth, c.depth_mm * dam_pct / 100):
                continue
            n_on = sum(rc.cable.line.count for rc in crossing)
            n_off = sum(rc.cable.line.count for rc in leaving)
            lane_note = " in the lanes between theirs and the drop" if ls else ""
            out.append(Problem("cable-dam", f"{n_off} cables drop out of {c.pathway} ({key}) "
                               f"to {rk} across {n_on} cables running on past them{lane_note}, "
                               f"a bundle about {fmt(depth, 'mm')} deep, over {dam_pct:g} % of the "
                               f"{fmt(c.depth_mm, 'mm')} tray: the dropping cables pile up over it "
                               "(a cable dam). Give them a lane on the drop's side, or route "
                               "the cables running past in another tray.",
                               (key, *sorted(rc.cable.name for rc in leaving)),
                               "warning", "", _along(c, t)))  # fmt: skip
    return out


def _covers(span: tuple[float, float], at: float) -> bool:
    return span[0] - SNAP_MM <= at <= span[1] + SNAP_MM


def _stretches(
    c: Component,
    through: list[Cable],
    spans,
    standard: str,
    dense_pct: float | None,
    lanes: Sequence[Lane] = (),
) -> tuple[Stretch, ...]:
    """A segment cut where cables join or leave it, with the fill of each piece."""
    seg_len = c.length_mm
    cuts = sorted({0.0, seg_len, *(v for t in through for v in spans[(t.name, c.key)])})
    out: list[Stretch] = []
    for t0, t1 in itertools.pairwise(cuts):
        if t1 - t0 <= SNAP_MM:
            continue
        mid = (t0 + t1) / 2
        here = [t for t in through if _covers(spans[(t.name, c.key)], mid)]
        names = tuple(t.name for t in here)
        if out and out[-1].cables == names:  # the same cables: one stretch
            out[-1] = replace(out[-1], end_mm=snap(t1))
            continue
        if not here:
            out.append(Stretch(snap(t0), snap(t1), (), 0, None, None, None, None, "ok"))
            continue
        count = sum(t.line.count for t in here)
        if lanes and c.carrier in _TRAY_FILL:
            out.append(_laned(c, here, lanes, standard, dense_pct, snap(t0), snap(t1)))
            continue
        result = component_fill(c, [t.line for t in here], standard=standard)
        if result is None:
            out.append(Stretch(snap(t0), snap(t1), names, count, None, None, None,
                               None, "unsized"))  # fmt: skip
            continue
        dense = dense_pct if dense_pct is not None else getattr(result, "target_pct", None)
        pct = result.fill_pct
        status = ("over" if not result.passes else
                  "dense" if dense is not None and not within(pct, dense) else "ok")  # fmt: skip
        out.append(Stretch(snap(t0), snap(t1), names, count, result, pct,
                           result.limit_pct, dense, status))  # fmt: skip
    return tuple(out)


def _laned(c: Component, here: list[Cable], lanes: Sequence[Lane], standard: str,
           dense_pct: float | None, t0: float, t1: float) -> Stretch:  # fmt: skip
    """A stretch of a tray with lanes, each lane's fill worked out on its own."""
    from ..cabling.cables import FillError
    from .tray import LaneInput, calculate_lanes

    taken: dict[str, list[Cable]] = {ln.name: [] for ln in lanes}
    for t in here:
        taken[_lane_of(t, lanes, c.pathway).name].append(t)
    try:
        result = calculate_lanes(standard, _TRAY_FILL[c.carrier], c.width_mm, c.depth_mm,
                                 [LaneInput(ln.width_mm, [t.line for t in taken[ln.name]],
                                            ln.name) for ln in lanes],
                                 load=tray_load(c))  # fmt: skip
    except FillError as e:
        raise RoutingError(f"{c.pathway}: {e}") from None
    fills = []
    for ln, comp, w in zip(lanes, result.lanes, result.lane_widths_mm, strict=True):
        ts = taken[ln.name]
        dense = dense_pct if dense_pct is not None else comp.target_pct
        pct = comp.fill_pct
        status = ("over" if not comp.passes else
                  "dense" if dense is not None and not within(pct, dense) else "ok")  # fmt: skip
        fills.append(LaneFill(ln.name, w, tuple(t.name for t in ts),
                              sum(t.line.count for t in ts), pct, comp.limit_pct, dense,
                              status))  # fmt: skip
    worst = max(fills, key=lambda f: (_RANK[f.status], f.fill_pct))
    return Stretch(t0, t1, tuple(t.name for t in here), sum(t.line.count for t in here), result,
                   worst.fill_pct, worst.limit_pct, worst.dense_pct, worst.status,
                   tuple(fills))  # fmt: skip


_RANK = {"ok": 0, "dense": 1, "over": 2}


def _label(standard: str) -> str:
    from .tray import STANDARDS

    return STANDARDS[standard].label if standard in STANDARDS else standard


# --- drawing ------------------------------------------------------------------------------------


def _tag_at(a, b, w: float, h: float, taken: list) -> tuple[float, float]:
    """A point along a→b for a ``w`` × ``h`` tag clear of the boxes ``taken``: the one nearest
    the middle that is clear, else the middle."""
    for f in sorted((k / 20 for k in range(1, 20)), key=lambda f: abs(f - 0.5)):
        x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        box = (x - w / 2 - 60, y - h / 2 - 60, x + w / 2 + 60, y + h / 2 + 60)
        if not any(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3]
                   for t in taken):  # fmt: skip
            return x, y
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


_KINDS = {"bend-radius": "Bend radius", "cable-dam": "Cable dam", "drop": "No waterfall"}
FILL_COLORS = {"ok": "#2e7d32", "dense": "#e0a100", "over": "#c62828", "unsized": "#7a7a7a"}
_NAMES = {"ok": "Within the target", "dense": "Dense: over the target", "over": "Over the limit",
          "unsized": "Not sized (wireway, J-hooks)"}  # fmt: skip


def _swept_routes(layout, plan: CablePlan) -> list:
    """The plan's cable routes with each corner swept as the cables turn in the fittings: round
    the tightest centerline radius among the layout's swept trays (a fitting's inside radius,
    ``components.sweep_radius``, plus half its width), so no route is drawn square."""
    from dataclasses import replace

    from ..routing.views import swept
    from .components import sweep_radius

    radii = [r + w.width_mm / 2 for w in layout.pathways if (r := sweep_radius(w)[0]) > 0]
    if not radii:
        return [c.route for c in plan.cables]
    return [replace(c.route, points=swept(c.route.points, min(radii))) for c in plan.cables]


def fill_plan(
    layout: Layout,
    plan: CablePlan,
    *,
    routes: bool = True,
    title: str | None = None,
    markers: bool = True,
) -> Drawing:
    """The floor plan (``spaces.floor.floor_plan``) with every stretch of tray that carries
    cables shaded by its fill (within the target, dense, over the limit, or not sized), each
    segment's fullest stretch tagged with its fill in percent, the routed cables drawn when
    ``routes`` is True, and a legend for the shading in an open corner. A tray with lanes is
    shaded lane by lane, with dashed dividers between its lanes, their names at its start,
    and its tag naming its fullest lane.

    With ``markers`` (the default), each problem found at one place (a bend tighter than its
    cables, a cable dam, a drop with no waterfall: ``Problem.at_mm``) is marked there by a
    numbered circle, red for an error and amber for a warning, its message as the circle's
    tooltip, and listed by number under the legend. Fill problems are the shading itself."""
    from ..draw import Circle, Line, Meta, Polyline, Rect, Style, Text
    from ..draw.layout import open_corner
    from ..draw.text import text_width
    from ..spaces.floor import floor_plan

    d = floor_plan(layout, routes=_swept_routes(layout, plan) if routes else None,
                   title=title or f"{layout.name or layout.floor.name}: tray fill")  # fmt: skip
    if routes:
        names = iter([c.name for c in plan.cables])
        d.items[:] = [replace(it, meta=Meta(id=f"cable:{next(names)}", kind="cable"))
                      if isinstance(it, Polyline) and it.style.startswith("route-") else it
                      for it in d.items]  # fmt: skip
    tags = "cabling/labels" if routes else "pathways/fill"  # over the cables, to be read
    for status, color in FILL_COLORS.items():
        d.styles[f"fill-{status}"] = Style(fill=color, stroke=color, width=12.0, opacity=0.35,
                                           layer="pathways/fill")  # fmt: skip
        d.styles[f"fill-{status}-tag"] = Style(fill="#ffffff", stroke=color, width=14.0,
                                               layer=tags)  # fmt: skip
    d.styles["fill-label"] = Style(color="#1b1b1b", layer=tags)
    d.styles["lane-divider"] = Style(stroke="#1b1b1b", width=14.0, dash=True,
                                     layer="pathways/fill")  # fmt: skip
    d.styles["lane-label"] = Style(color="#1b1b1b", layer="pathways/fill")
    taken = [p.box_mm for p in layout.racks]
    for s in plan.segments:
        c = s.component
        (x0, y0, _), (x1, y1, _) = c.points[:2]
        seg_len = c.length_mm or 1.0
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        h = c.width_mm / 2
        nx, ny = uy, -ux  # the tray's left, looking from its first point to its last
        worst = None
        for t in s.stretches:
            if not t.cables:
                continue
            ax, ay = x0 + ux * t.start_mm, y0 + uy * t.start_mm
            bx, by = x0 + ux * t.end_mm, y0 + uy * t.end_mm
            full = ", not sized"
            if t.fill_pct is not None:
                limit = fmt(t.limit_pct or 0.0, "limit_pct")
                full = f", {fmt(t.fill_pct, 'fill_pct')} full of {limit}"
            title_ = (f"{s.key}, {fmt(t.start_mm / 1000, 'length_m', unit=False, places=1)} to "
                      f"{fmt(t.end_mm / 1000, 'length_m', places=1)}: "
                      f"{t.count} cables{full}")  # fmt: skip
            bands = [(h, -h, t.status, title_)]
            if t.lanes:
                bands, off = [], h
                for ln in t.lanes:
                    bands.append((off, off - ln.width_mm, ln.status,
                                  f"{title_}; lane {ln.name}: {ln.count} cables, "
                                  f"{fmt(ln.fill_pct, 'fill_pct')}"))  # fmt: skip
                    off -= ln.width_mm
            for o0, o1, status, tip in bands:
                xs = [ax + nx * o0, ax + nx * o1, bx + nx * o0, bx + nx * o1]
                ys = [ay + ny * o0, ay + ny * o1, by + ny * o0, by + ny * o1]
                d.add(Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys),
                           style=f"fill-{status}", title=tip,
                           meta=Meta(id=s.key, kind="segment")))  # fmt: skip
            if worst is None or (t.fill_pct or 0.0) > (worst[0].fill_pct or 0.0):
                worst = (t, (ax, ay), (bx, by), title_)
        laned = next((t.lanes for t in s.stretches if t.lanes), ())
        off = h
        for k, ln in enumerate(laned):
            if k:  # a divider between this lane and the one before
                d.add(Line(x0 + nx * off, y0 + ny * off, x1 + nx * off, y1 + ny * off,
                           style="lane-divider"))  # fmt: skip
            mid = off - ln.width_mm / 2
            d.add(Text(x0 + ux * 150 + nx * mid, y0 + uy * 150 + ny * mid, ln.name, 90,
                       anchor="start", rotate=0.0 if abs(ux) >= abs(uy) else 90.0,
                       style="lane-label"))  # fmt: skip
            off -= ln.width_mm
        if worst is None:
            continue
        t, a, b, title_ = worst
        text = fmt(t.fill_pct, "fill_pct", places=0) if t.fill_pct is not None else "n/a"
        if t.lanes:  # name the fullest lane
            text = f"{max(t.lanes, key=lambda ln: ln.fill_pct).name} {text}"
        tw, th = text_width(text, 130) + 80, 220
        cx, cy = _tag_at(a, b, tw, th, taken)
        taken.append((cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2))
        d.add(Rect(cx - tw / 2, cy - th / 2, tw, th, rx=40, style=f"fill-{t.status}-tag",
                   title=title_))  # fmt: skip
        d.add(Text(cx, cy, text, 130, style="fill-label"))
    marked = [p for p in plan.problems if markers and getattr(p, "at_mm", None) is not None]
    notes = [f"{n} {_KINDS.get(p.kind, p.kind)}: {p.refs[0] if p.refs else ''}"
             for n, p in enumerate(marked, 1)]  # fmt: skip
    for status, color in (("error", FILL_COLORS["over"]), ("warning", FILL_COLORS["dense"])):
        if not marked:
            break
        d.styles[f"marker-{status}"] = Style(fill="#ffffff", stroke=color, width=30.0,
                                             layer="checks")  # fmt: skip
    if marked:
        d.styles["marker-label"] = Style(color="#1b1b1b", layer="checks")
    for n, p in enumerate(marked, 1):
        x, y = p.at_mm or (0.0, 0.0)  # always set: marked holds only problems with a place
        d.add(Circle(x, y, 170, style=f"marker-{p.severity}", title=f"{n}: {p.message}"))
        d.add(Text(x, y, str(n), 150, style="marker-label"))
    rows = [("Tray fill", None)] + [(_NAMES[k], k) for k in STATUSES]
    lw = max(
        600 + max(text_width(t, 150) for t, _ in rows),
        max((text_width(t, 130) for t in notes), default=0.0),
    )
    lh = 300 + 420 * len(STATUSES) + (300 + 260 * len(notes) if notes else 0)
    d.fit(300)
    at = open_corner(d, lw, lh, gap=400)
    if at is None:  # no open corner: beside the plan, clear of it by its measured extent
        bounds = d.bounds()
        at = (bounds[2] + 600, bounds[1] + 300) if bounds else (0.0, 0.0)
    lx, ly = at
    d.add(Text(lx, ly + 80, "Tray fill", 160, anchor="start", style="fill-label"))
    ly += 300
    for status in STATUSES:
        d.add(Rect(lx, ly, 440, 260, style=f"fill-{status}"))
        d.add(Text(lx + 600, ly + 130, _NAMES[status], 150, anchor="start", style="fill-label"))
        ly += 420
    if notes:
        d.add(Text(lx, ly + 80, "Problems", 160, anchor="start", style="fill-label"))
        ly += 300
        for text in notes:
            d.add(Text(lx, ly + 100, text, 130, anchor="start", style="marker-label"))
            ly += 260
    return d.fit(300)
