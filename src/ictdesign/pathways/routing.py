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
Ladder (pathway:Ladder:1) is 28.3% full from 0.9 to 8.7 m along it, over the 25% kept for the \
initial installation (TIA-569 / BICSI practice): route some of its 96 cables another way or use a \
wider tray.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from .._compat import keywords
from ..cabling.cables import CableLine
from ..errors import ICTDesignError
from ..problems import Problem
from .components import Component, components
from .components import fill as component_fill

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.routes import Route

__all__ = ["Cable", "CablePlan", "RoutedCable", "RoutingError", "SegmentFill", "Stretch",
           "fill_plan", "route_cables"]  # fmt: skip

_EPS = 1.0  # mm: as pathways.components, points this close are the same point
STATUSES = ("ok", "dense", "over", "unsized")


class RoutingError(ICTDesignError):
    """A cable that cannot be routed: an end that names no rack, or no route between them."""


@dataclass(frozen=True, slots=True)
class Cable:
    """A cable to route: its ``name``, its two ends ``a`` and ``b`` (a rack's index in the
    layout, the rack, or its name, grid location, TIA-606 identifier or facility ID), what it
    is (``line``: one cable, or a bundle of ``line.count`` cables run together) and the slack
    left at each end, in meters, for the service loop and the run inside the rack."""

    name: str
    a: object
    b: object
    line: CableLine
    slack_m: float = 0.0

    def __post_init__(self):
        if not self.name:
            raise RoutingError("A cable needs a name.")
        if not (math.isfinite(self.slack_m) and self.slack_m >= 0):
            raise RoutingError(f"{self.name}: slack_m must be 0 or more.")


@dataclass(frozen=True, slots=True)
class RoutedCable:
    """A cable and its route (a ``spaces.routes.Route``), with the keys of the tray
    ``segments``, ``fittings`` and ``waterfalls`` it passes through, in order from end ``a``."""

    cable: Cable
    route: Route
    segments: tuple[str, ...]
    fittings: tuple[str, ...]
    waterfalls: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.cable.name

    @property
    def length_m(self) -> float:
        """The route's length, horizontal and vertical, with the slack at both ends."""
        return self.route.length_m


@dataclass(frozen=True, slots=True)
class Stretch:
    """A piece of a segment that the same cables run along: where it starts and ends, in mm
    from the segment's first point, the cables in it and their count, and its fill result,
    fill and limit in percent, ``dense_pct`` and ``status``, as for a ``SegmentFill``."""

    start_mm: float
    end_mm: float
    cables: tuple[str, ...]
    count: int
    result: Any
    fill_pct: float | None
    limit_pct: float | None
    dense_pct: float | None
    status: str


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
    ``pathways.components``, the ``problems`` found, and the fill ``standard`` used."""

    cables: tuple[RoutedCable, ...]
    segments: tuple[SegmentFill, ...]
    problems: tuple[Problem, ...] = ()
    standard: str = "tia"
    labels: dict = field(default_factory=dict, compare=False, repr=False)  # rack labels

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


def _on_line(a, b, p) -> float | None:
    """How far along the line a→b (mm) point p's foot lies, when p is within 1 mm of the
    line; the foot may fall past either end."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    if n == 0:
        return None
    ux, uy = dx / n, dy / n
    off = abs(-(p[0] - a[0]) * uy + (p[1] - a[1]) * ux)
    return (p[0] - a[0]) * ux + (p[1] - a[1]) * uy if off <= _EPS else None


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
            t0, t1 = _on_line(p, q, a), _on_line(p, q, b)
            if t0 is None or t1 is None:
                continue
            lo, hi = sorted((t0, t1))
            if min(hi, length) - max(lo, 0.0) > _EPS:
                hits.append(((max(lo, 0.0) + min(hi, length)) / 2, "s", c.key))
                seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
                sp, sq = _on_line(a, b, p), _on_line(a, b, q)
                lo_, hi_ = sorted((sp or 0.0, sq or 0.0))
                span = (max(lo_, 0.0), min(hi_, seg_len))
                old = spans.get(c.key)
                spans[c.key] = span if old is None else (min(old[0], span[0]),
                                                         max(old[1], span[1]))  # fmt: skip
        for c in fits:
            if leg.pathway not in c.pathways:
                continue
            t = _on_line(p, q, c.points[0][:2])
            if t is not None and -_EPS <= t <= length + _EPS:
                hits.append((t, "f", c.key))
        for _, kind, key in sorted(hits):
            out = seg_keys if kind == "s" else fit_keys
            if key not in out:
                out.append(key)
    return seg_keys, fit_keys, spans


@keywords("standard", "dense_pct")
def route_cables(layout, cables: Sequence[Cable], *, standard: str = "tia",
                 dense_pct: float | None = None) -> CablePlan:  # fmt: skip
    """Route every cable through the layout's pathways by the shortest route
    (``spaces.routes``) and work out the fill of every tray segment it passes through.

    ``standard`` is a ``pathways.tray`` rule set (``tia`` or ``nec``). A segment over its
    limit is a ``fill`` error; one over ``dense_pct`` (by default the standard's target for
    the initial installation, none for ``nec``) is a ``dense-fill`` warning. Raises
    ``RoutingError`` for an end that names no rack, a rack with no pathway, or two ends no
    route joins."""
    from ..spaces.keys import rack_key
    from ..spaces.routes import legs, network

    if dense_pct is not None and not (math.isfinite(dense_pct) and 0 < dense_pct <= 100):
        raise RoutingError("dense_pct must be more than 0 and at most 100.")
    names = [c.name for c in cables]
    for n in names:
        if names.count(n) > 1:
            raise RoutingError(f"Two cables are named {n!r}; give each its own name.")
    parts = components(layout)
    segs: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "segment":
            segs.setdefault(c.pathway, []).append(c)
    fits = [c for c in parts if c.kind in ("bend", "tee", "cross", "connector", "reducer")]
    falls = {(c.mount, c.pathway): c.key for c in parts if c.kind == "waterfall"}
    net = network(layout)
    routed: list[RoutedCable] = []
    labels: dict[int, str] = {}
    along_: dict[tuple[str, str], tuple[float, float]] = {}
    for cable in cables:
        ia, ib = _rack(layout, cable.a), _rack(layout, cable.b)
        if ia == ib:
            raise RoutingError(f"{cable.name} starts and ends at the same rack.")
        try:
            r, runs = legs(layout, ia, ib, slack_m=cable.slack_m, net=net)
        except ICTDesignError as e:
            raise RoutingError(f"{cable.name}: {e}") from None
        seg_keys, fit_keys, spans = _passes(runs, segs, fits)
        first, last = runs[0].pathway if runs else "", runs[-1].pathway if runs else ""
        wf = [falls[k] for k in ((rack_key(layout, layout.racks[ia]), first),
                                 (rack_key(layout, layout.racks[ib]), last))
              if k in falls]  # fmt: skip
        for i in (ia, ib):
            labels[i] = layout.label(layout.racks[i])
        routed.append(RoutedCable(cable, r, tuple(seg_keys), tuple(fit_keys), tuple(wf)))
        for k, span in spans.items():
            along_[(cable.name, k)] = span
    fills: list[SegmentFill] = []
    problems: list[Problem] = []
    for c in parts:
        if c.kind != "segment":
            continue
        through = [rc.cable for rc in routed if c.key in rc.segments]
        if not through:
            continue
        stretches = _stretches(c, through, along_, standard, dense_pct)
        worst = max(stretches, key=lambda t: (t.fill_pct or 0.0, t.count))
        fills.append(SegmentFill(c.key, c.pathway, c, tuple(t.name for t in through),
                                 worst.count, worst.result, worst.fill_pct, worst.limit_pct,
                                 worst.dense_pct, worst.status, stretches))  # fmt: skip
        pct, limit, dense, count, result = (worst.fill_pct, worst.limit_pct, worst.dense_pct,
                                            worst.count, worst.result)  # fmt: skip
        refs = (c.key, *worst.cables)
        where = f"{c.pathway} ({c.key}) is {pct:.1f}% full"
        if len(stretches) > 1:
            where += f" from {worst.start_mm / 1000:.1f} to {worst.end_mm / 1000:.1f} m along it"
        if worst.status == "over":
            problems.append(Problem("fill", f"{where}, over its {limit:g}% limit "
                                    f"({_label(standard)}): route some of its {count} cables "
                                    "another way or use a wider or deeper tray.", refs,
                                    "error", result.reference))  # fmt: skip
        elif worst.status == "dense":
            basis = "a designer's limit" if dense_pct is not None else _label(standard)
            problems.append(Problem("dense-fill", f"{where}, over the {dense:g}% kept for the "
                                    f"initial installation ({basis}): route some of its {count} "
                                    "cables another way or use a wider tray.", refs, "warning",
                                    "" if dense_pct is not None else result.reference))  # fmt: skip
    return CablePlan(tuple(routed), tuple(fills), tuple(problems), standard, labels)


def _covers(span: tuple[float, float], at: float) -> bool:
    return span[0] - _EPS <= at <= span[1] + _EPS


def _stretches(
    c: Component, through: list[Cable], spans, standard: str, dense_pct: float | None
) -> tuple[Stretch, ...]:
    """A segment cut where cables join or leave it, with the fill of each piece."""
    seg_len = c.length_mm
    cuts = sorted({0.0, seg_len, *(v for t in through for v in spans[(t.name, c.key)])})
    out: list[Stretch] = []
    for t0, t1 in itertools.pairwise(cuts):
        if t1 - t0 <= _EPS:
            continue
        mid = (t0 + t1) / 2
        here = [t for t in through if _covers(spans[(t.name, c.key)], mid)]
        names = tuple(t.name for t in here)
        if out and out[-1].cables == names:  # the same cables: one stretch
            out[-1] = replace(out[-1], end_mm=round(t1, 3))
            continue
        if not here:
            out.append(Stretch(round(t0, 3), round(t1, 3), (), 0, None, None, None, None, "ok"))
            continue
        result = component_fill(c, [t.line for t in here], standard=standard)
        count = sum(t.line.count for t in here)
        if result is None:
            out.append(Stretch(round(t0, 3), round(t1, 3), names, count, None, None, None,
                               None, "unsized"))  # fmt: skip
            continue
        dense = dense_pct if dense_pct is not None else getattr(result, "target_pct", None)
        pct = result.fill_pct
        status = ("over" if not result.passes else
                  "dense" if dense is not None and pct > dense + 1e-9 else "ok")  # fmt: skip
        out.append(Stretch(round(t0, 3), round(t1, 3), names, count, result, pct,
                           result.limit_pct, dense, status))  # fmt: skip
    return tuple(out)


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


FILL_COLORS = {"ok": "#2e7d32", "dense": "#e0a100", "over": "#c62828", "unsized": "#7a7a7a"}
_NAMES = {"ok": "Within the target", "dense": "Dense: over the target", "over": "Over the limit",
          "unsized": "Not sized (wireway, J-hooks)"}  # fmt: skip


@keywords("routes", "title")
def fill_plan(layout, plan: CablePlan, *, routes: bool = True, title: str | None = None):
    """The floor plan (``spaces.floor.floor_plan``) with every stretch of tray that carries
    cables shaded by its fill (within the target, dense, over the limit, or not sized), each
    segment's fullest stretch tagged with its fill in percent, the routed cables drawn when
    ``routes`` is True, and a legend for the shading in an open corner."""
    from ..draw import Rect, Style, Text
    from ..draw.layout import open_corner
    from ..draw.text import text_width
    from ..spaces.floor import floor_plan

    d = floor_plan(layout, routes=[c.route for c in plan.cables] if routes else None,
                   title=title or f"{layout.name or layout.floor.name}: tray fill")  # fmt: skip
    for status, color in FILL_COLORS.items():
        d.styles[f"fill-{status}"] = Style(fill=color, stroke=color, width=12.0, opacity=0.35,
                                           layer="pathways/fill")  # fmt: skip
        d.styles[f"fill-{status}-tag"] = Style(fill="#ffffff", stroke=color, width=14.0,
                                               layer="pathways/fill")  # fmt: skip
    d.styles["fill-label"] = Style(color="#1b1b1b", layer="pathways/fill")
    taken = [p.box_mm for p in layout.racks]
    for s in plan.segments:
        c = s.component
        (x0, y0, _), (x1, y1, _) = c.points[:2]
        seg_len = c.length_mm or 1.0
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        h = c.width_mm / 2
        worst = None
        for t in s.stretches:
            if not t.cables:
                continue
            ax, ay = x0 + ux * t.start_mm, y0 + uy * t.start_mm
            bx, by = x0 + ux * t.end_mm, y0 + uy * t.end_mm
            left, right = min(ax, bx), max(ax, bx)
            top, bottom = min(ay, by), max(ay, by)
            if abs(uy) < abs(ux):  # along x
                top, bottom = top - h, bottom + h
            else:
                left, right = left - h, right + h
            title_ = (f"{s.key}, {t.start_mm / 1000:.1f} to {t.end_mm / 1000:.1f} m: {t.count} "
                      "cables" + (f", {t.fill_pct:.1f}% full of {t.limit_pct:g}%"
                                  if t.fill_pct is not None else ", not sized"))  # fmt: skip
            d.add(Rect(left, top, right - left, bottom - top, style=f"fill-{t.status}",
                       title=title_))  # fmt: skip
            if worst is None or (t.fill_pct or 0.0) > (worst[0].fill_pct or 0.0):
                worst = (t, (ax, ay), (bx, by), title_)
        if worst is None:
            continue
        t, a, b, title_ = worst
        text = f"{t.fill_pct:.0f}%" if t.fill_pct is not None else "n/a"
        tw, th = text_width(text, 130) + 80, 220
        cx, cy = _tag_at(a, b, tw, th, taken)
        taken.append((cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2))
        d.add(Rect(cx - tw / 2, cy - th / 2, tw, th, rx=40, style=f"fill-{t.status}-tag",
                   title=title_))  # fmt: skip
        d.add(Text(cx, cy, text, 130, style="fill-label"))
    rows = [("Tray fill", None)] + [(_NAMES[k], k) for k in STATUSES]
    lw = 600 + max(text_width(t, 150) for t, _ in rows)
    lh = 300 + 420 * len(STATUSES)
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
    return d.fit(300)
