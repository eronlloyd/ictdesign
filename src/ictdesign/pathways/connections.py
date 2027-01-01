"""The last stretch of every service: from what runs over a cabinet to an opening in its roof, or
from under a raised floor to its bottom.

A rack type says where cables and hoses can go in (``spaces.racks.Opening``) and which vertical
cable managers it has (``spaces.racks.VerticalManager``), and a layout says
what runs overhead (``pathways.services``). ``connect`` joins them, one connection from each
service to each cabinet under it:

>>> from ictdesign.pathways.services import RowService, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> row = RackGroup("row-1", "Row 1")
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [PlacedRack(Rack(cabinet, name=f"A{n}"), 1000 + 600 * n, 1000, "south", row)
...          for n in (1, 2)]
>>> lay = Layout(Floor("Hall", rect(0, 0, 6000, 4000), ceiling_mm=4500), racks=racks)
>>> lay = over_row(lay, "Row 1", [
...     RowService("telecom-tray", 300, 3000), RowService("power-tray", 700, 2600),
...     RowService("coolant-supply", 960, 2600), RowService("coolant-return", 1130, 2600)])
>>> lay = connect(lay)
>>> for c in lay.connections[:4]:
...     print(c.rack, c.opening, "from", c.run, c.length_mm)
A1 rear left from Row 1 coolant supply 661.6
A1 rear left from Row 1 coolant return 708.2
A1 rear right from Row 1 power tray 669.8
A1 over the front from Row 1 telecom tray 1481.9
>>> check_connections(lay)
[]

The routing engine's search (``routing.core``) finds each one: down from a tray or a busway, or
out of its side and down, turning no tighter than the cable or hose allows, round every tray,
pipe and beam in its way, into the opening that costs the least. It keeps power, telecom and
coolant in openings of their own while there are enough. The biggest go first, since they bend
least.

Telecom goes where the cabinet keeps its cables:

- With vertical managers, it is shared evenly between them: through the roof opening over one
  inside the cabinet, or straight down into one at its side or in an open frame.
- With none, it flows over the front of the cabinet, one bundle to each horizontal cable manager
  in the rack and at least one, at the left and the right by turns.

A bundle too big for its way in is split into smaller ones of the same area together. An Open Rack
V3 (``ocp-orv3-44ou``) has a manager at each side of its front, and power and coolant go in at the
rear.

Power and coolant under a raised floor (an elevation below 0) come up instead, round the pedestals,
the stringers and the trays, through a panel and into an opening in the cabinet's floor. A cabinet
whose type lists none there is taken as open at the bottom, but for a rim (``base-rim-mm``). Give
``connect`` the ``floor``, and each one passes far enough inside its panel's edges. The panel's
opening for cables is its own: bundles from trays under the floor aren't drawn.

The sizes of whips, hoses and bundles in ``data/row_services.toml`` are stand-ins: replace them
with those of the products chosen.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..geometry.plan import bounding_box, boxes_overlap, grow_box
from ..precision import EPS, at_least, fmt
from ..problems import Problem
from ..routing.core import search
from ..units import in_to_mm
from .managers import PANEL_WIDTH_MM
from .services import ServiceError, service_rule

if TYPE_CHECKING:
    from ..geometry.plan import Box
    from ..spaces.floor import Layout, PlacedRack
    from ..spaces.racks import Opening, VerticalManager
    from ..spaces.raised_floor import RaisedFloor
    from .components import Component

__all__ = ["Link", "Connection", "Feeds", "OPEN_BASE", "OVER_FRONT", "link", "connect",
           "check_connections"]  # fmt: skip

Feeds = Callable[[str, str], "Link | None"]
"""What joins a cabinet, by its name, to a run over or under it, by its name; None when
nothing does."""

Point3 = tuple[float, float, float]
Box3 = tuple[float, float, float, float, float, float]

CLEAR_MM = 10.0  # between a connection and anything it passes
NEAR_MM = 700.0  # how far round a cabinet to look for what is in the way
REACH_MM = 150.0  # how far beside a cabinet a service may run and still feed it
_SHARED_MM = 2000.0  # how much longer a route may be to stay out of another service's opening
_INSIDE_MM = 60.0  # how far a connection is drawn into the cabinet
_STRAIGHT_MM = 0.5  # a connection this near the middle of its place goes straight in
FRONT_MM = 300.0  # how far down the front cables are drawn with no horizontal manager to go to
_FRONT_DEEP_MM = 150.0  # the room in front of a cabinet for the bundles that come down it
_MOST_BUNDLES = 12  # a run's cables are split into no more bundles than this at one cabinet
_LEAST_SIDE_MM = 55.0  # the least width beside the equipment for bundles down the front
OVER_FRONT = "over the front"  # the way into a cabinet with no vertical managers
OPEN_BASE = "open base"  # the way up into a cabinet with no opening listed in its floor
BESIDE_MM = 1000.0  # how much longer one may be to stay out of the way of cables over the front
SIDE_MM = 1000.0  # how much longer a route may be to keep a cabinet's two sides even
NEAREST = 24  # how many places in an open base to try first, the nearest to the run
_ARC_STEPS = 6
_ORDER = {"coolant": 0, "power": 1, "telecom": 2}


@dataclass(frozen=True, slots=True)
class Link:
    """What joins a service to a cabinet: its outside diameter and least bend radius."""

    od_mm: float
    bend_radius_mm: float


@dataclass(frozen=True, slots=True)
class Connection:
    """One whip, hose or bundle from a service to a cabinet: the ``run`` it leaves (a tray's or a
    ``ServiceRun``'s name), the ``rack`` and the ``opening`` it goes in by (a vertical manager's
    name where there is no roof over it, ``OVER_FRONT`` or ``OPEN_BASE``), and the line of its
    middle in plan and height, bends and all. ``bundle`` is its number among the ``bundles`` of one
    run into one cabinet."""

    run: str
    rack: str
    opening: str
    service: str
    points: tuple[Point3, ...]
    od_mm: float
    bend_radius_mm: float
    bundle: int = 1
    bundles: int = 1

    @property
    def name(self) -> str:
        """Its name: the run, the cabinet, and which bundle after the first."""
        more = f", bundle {self.bundle}" if self.bundle > 1 else ""
        return f"{self.run} to {self.rack}{more}"

    @property
    def length_mm(self) -> float:
        """Its length, to where it goes in and a little inside."""
        return round(sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:],
                                                         strict=False)), 1)  # fmt: skip


def link(slug: str) -> Link:
    """The stand-in for a ``telecom`` bundle, a ``power`` whip or a ``dn25`` or ``dn50`` hose, from
    ``data/row_services.toml``."""
    known = by_slug("row_services", "link")
    if slug not in known:
        raise ServiceError(f"No link {slug!r}: one of {', '.join(known)}.")
    return Link(known[slug]["od_mm"], known[slug]["bend_radius_mm"])


@dataclass(frozen=True, slots=True)
class _Source:
    """A run over the cabinets as a connection leaves it."""

    name: str
    service: str
    kind: str
    along: int  # the axis it runs along
    at_mm: float  # its centerline across that axis
    ends: tuple[float, float]
    low_mm: float
    high_mm: float
    half_mm: float
    tray: bool


def _sources(layout: Layout, parts: Sequence[Component]) -> list[_Source]:
    out = []
    for r in layout.service_runs:
        if r.elevation_mm < 0:
            continue
        (ax, ay), (bx, by) = r.points
        k = 0 if ay == by else 1
        ends = sorted((ax, bx) if k == 0 else (ay, by))
        out.append(_Source(r.name, r.service, r.kind, k, ay if k == 0 else ax,
                           (ends[0], ends[1]), r.elevation_mm, r.elevation_mm + r.height_mm,
                           r.width_mm / 2, False))  # fmt: skip
    for c in parts:
        if c.kind != "segment" or c.points[0][2] <= 0 or c.service == "shared":
            continue
        (ax, ay, z), (bx, by, _) = c.points
        if ax != bx and ay != by:
            continue
        k = 0 if ay == by else 1
        lo, hi = sorted((ax, bx) if k == 0 else (ay, by))
        at = ay if k == 0 else ax
        old = next((s for s in out if s.name == c.pathway and s.along == k and s.at_mm == at
                    and s.tray), None)  # fmt: skip
        if old:  # the sections of one run make one source
            out.remove(old)
            lo, hi = min(lo, old.ends[0]), max(hi, old.ends[1])
        out.append(_Source(c.pathway, c.service, "tray", k, at, (lo, hi), z, z + c.depth_mm,
                           c.width_mm / 2, True))  # fmt: skip
    return out


def _below(layout: Layout) -> tuple[list[_Source], list[tuple[str, Box3]]]:
    """What runs under a raised floor, upside down: heights are depths, so that a way up from it is
    found as one down from what runs overhead. First what feeds a cabinet, then all of it to go
    round."""
    from .components import components
    from .services import as_pathways

    ways = [w for w in [*layout.pathways, *as_pathways(layout)] if w.kind == "underfloor"]
    if not ways:
        return [], []
    kinds = {r.name: r.kind for r in layout.service_runs}
    parts = components(replace(layout, pathways=ways, service_runs=[], racks=[]))
    size = {c.pathway: (c.width_mm, c.depth_mm) for c in parts if c.kind == "segment"}
    feeds, solids = [], []
    for w in ways:
        wide, deep = size.get(w.name, (w.width_mm, w.depth_mm))
        low, high = -(w.elevation_mm + deep), -w.elevation_mm
        for x0, y0, x1, y1 in replace(w, width_mm=wide).boxes():
            solids.append((w.name, (x0, y0, low, x1, y1, high)))
        if w.service in ("power", "coolant") and len(w.points) == 2:
            (ax, ay), (bx, by) = w.points
            if ax != bx and ay != by:
                continue
            k = 0 if ay == by else 1
            lo, hi = sorted((ax, bx) if k == 0 else (ay, by))
            feeds.append(_Source(w.name, w.service, kinds.get(w.name, "tray"), k,
                                 ay if k == 0 else ax, (lo, hi), low, high, wide / 2,
                                 w.name not in kinds))  # fmt: skip
    return feeds, solids


def _framing(floor: RaisedFloor) -> list[tuple[str, Box3]]:
    """The pedestals and stringers of a raised floor, upside down as ``_below`` has things."""
    from ..spaces.raised_floor import floor_rule

    half = in_to_mm(floor.under.post_in) / 2
    out = [("", (p.x_mm - half, p.y_mm - half, 0.0, p.x_mm + half, p.y_mm + half,
                 float(floor.height_mm))) for p in floor.pedestals]  # fmt: skip
    deep = floor_rule("framing-depth-mm")
    for a, b in floor.stringers:
        x0, y0, x1, y1 = bounding_box((a, b))
        out.append(("", (x0 - half, y0 - half, 0.0, x1 + half, y1 + half, deep)))
    return out


def _by(taken: Sequence[Box], box: Box) -> list[Box]:
    """The openings that are near a cabinet."""
    return [b for b in taken if boxes_overlap(b, grow_box(box, CLEAR_MM))]


def _through(floor: RaisedFloor | None, taken: Sequence[Box], x: float, y: float,
             od_mm: float) -> bool:  # fmt: skip
    """Whether something this thick can come up through the floor at a place: far enough inside
    its panel, and clear of the openings that are ``taken``."""
    from ..spaces.raised_floor import floor_rule

    r = od_mm / 2 + CLEAR_MM
    if any(boxes_overlap((x - r, y - r, x + r, y + r), b) for b in taken):
        return False
    if floor is None:
        return True
    t = floor.tile_at((x, y))
    if t is None:
        return False
    edge = floor_rule("cutout-edge-mm") + r
    return bool(t.box[0] + edge <= x <= t.box[2] - edge and t.box[1] + edge <= y <= t.box[3] - edge)


def _solids(layout: Layout, sources: Sequence[_Source]) -> list[tuple[str, Box3]]:
    """What a connection has to go round, each with the name of the run it is, if one."""
    from ..supports.racking import tube

    out = []
    for s in sources:
        long, wide = s.ends, (s.at_mm - s.half_mm, s.at_mm + s.half_mm)
        x, y = (long, wide) if s.along == 0 else (wide, long)
        out.append((s.name, (x[0], y[0], s.low_mm, x[1], y[1], s.high_mm)))
    for r in layout.racking:
        side, half = tube(r.beam).side_mm, tube(r.beam).side_mm / 2
        for (ax, ay), (bx, by), z in r.pieces:
            out.append(("", (ax - half, ay - half, z - side, bx + half, by + half, z)))
        post = tube(r.post).side_mm / 2
        for px, py in r.posts:
            out.append(("", (px - post, py - post, 0.0, px + post, py + post, r.levels_mm[-1])))
    return out


@dataclass(frozen=True, slots=True)
class _Entry:
    """A way into a cabinet: its name, where it is on the cabinet's plan, the height a connection
    ends at, and whether that is outside the cabinet."""

    name: str
    left_mm: float
    back_mm: float
    width_mm: float
    depth_mm: float
    end_mm: float
    outside: bool = False
    managed: bool = False


def _under(o: Opening, m: VerticalManager, end_mm: float) -> _Entry | None:
    """What of a roof opening is over a vertical manager."""
    sides = []
    for at, size, to, wide in ((o.left_mm, o.width_mm, m.left_mm, m.width_mm),
                               (o.back_mm, o.depth_mm, m.back_mm, m.depth_mm)):  # fmt: skip
        lo, hi = max(at - size / 2, to - wide / 2), min(at + size / 2, to + wide / 2)
        if hi <= lo:
            return None
        sides.append(((lo + hi) / 2, hi - lo))
    (left, wide), (back, deep) = sides
    return _Entry(o.name, left, back, wide, deep, end_mm, managed=True)


def _front(p: PlacedRack, top: float) -> list[list[_Entry]]:
    """The ways over a cabinet's front, for each bundle in turn: at the left and the right of the
    equipment, down to each horizontal manager in the front, the highest first."""
    from ..spaces.rack_views import frame
    from .managers import side_width_mm

    kind = p.rack.rack_type
    f = frame(kind)
    heights = sorted((f.base_mm + (d.position - kind.starting_unit + d.device_type.u_height / 2)
                      * kind.unit_mm for d in p.rack.devices
                      if d.position is not None and d.face == "front" and d.device_type.role
                      and d.device_type.role.slug == "cable-management"),
                     reverse=True) or [top - FRONT_MM]  # fmt: skip
    wide = max(side_width_mm(f.width_mm) if f.width_mm > PANEL_WIDTH_MM else 0.0, _LEAST_SIDE_MM)
    back = -(CLEAR_MM + _FRONT_DEEP_MM / 2)
    out = []
    for n, z in enumerate(heights):
        ways = [_Entry(OVER_FRONT, left, back, wide, _FRONT_DEEP_MM, z, True)
                for left in (wide / 2, f.width_mm - wide / 2)]  # fmt: skip
        out.append(ways if n % 2 == 0 else ways[::-1])
    return out


def _up(p: PlacedRack, service: str) -> list[_Entry]:
    """The ways into a cabinet from under the floor for a service."""
    kind = p.rack.rack_type
    holes = [o for o in kind.openings if o.face == "floor"]
    if holes:
        return [_Entry(o.name, o.left_mm, o.back_mm, o.width_mm, o.depth_mm, -_INSIDE_MM)
                for o in holes if service in o.takes]  # fmt: skip
    wide, deep = kind.outer_width_mm or 0.0, kind.outer_depth_mm or 0.0
    rim = 2 * service_rule("base-rim-mm")
    if min(wide, deep) <= rim:
        return []
    return [_Entry(OPEN_BASE, wide / 2, deep / 2, wide - rim, deep - rim, -_INSIDE_MM)]


def _entries(p: PlacedRack, service: str, top: float) -> list[list[_Entry]]:
    """The ways into a cabinet for a service: one list, or for cables over the front one for each
    bundle, best first."""
    kind = p.rack.rack_type
    holes = [o for o in kind.openings if o.face == "roof" and service in o.takes]
    managers = [m for m in kind.managers if service in m.takes]
    end = top - _INSIDE_MM
    if not managers:
        if service == "telecom":
            return _front(p, top)
        return [[_Entry(o.name, o.left_mm, o.back_mm, o.width_mm, o.depth_mm, end)
                 for o in holes]]  # fmt: skip
    wide = p.rack.rack_type.outer_width_mm or 0.0
    out = []
    for m in managers:
        if not 0 < m.left_mm < wide:
            out.append(_Entry(m.name, m.left_mm, m.back_mm, m.width_mm, m.depth_mm, end,
                              True, True))  # fmt: skip
        elif over := [e for o in holes if (e := _under(o, m, end))]:
            out += over
        elif kind.form_factor != "4-post-cabinet" and not kind.openings:  # nothing over it
            out.append(_Entry(m.name, m.left_mm, m.back_mm, m.width_mm, m.depth_mm, end,
                              managed=True))  # fmt: skip
    return [out]


def _places(o: _Entry, od_mm: float) -> Iterator[tuple[float, float]]:
    """The places in an opening for something this thick, from its middle out, as offsets."""
    pitch = od_mm + CLEAR_MM
    across = max(0, math.floor((o.width_mm - od_mm) / pitch + EPS))
    back = max(0, math.floor((o.depth_mm - od_mm) / pitch + EPS))
    if od_mm > min(o.width_mm, o.depth_mm):
        return
    us = [(i - across / 2) * pitch for i in range(across + 1)]
    vs = [(i - back / 2) * pitch for i in range(back + 1)]
    yield from sorted(((u, v) for u in us for v in vs), key=lambda p: (math.hypot(*p), p))


@dataclass(slots=True)
class _Way:
    """The search for one connection, in the upright planes across the run at each place in an
    opening: ``c`` is the distance across the run there and ``z`` the height."""

    source: _Source
    top_mm: float  # where it ends
    goals: list[tuple[str, float, float, float]]  # opening, along, across, what it costs
    solids: list[Box3]
    link: Link
    sides: tuple[float, float]  # how far across it may go: over the cabinet, and to its run
    beside: dict[float, list[tuple[float, float, float, float]]] = field(default_factory=dict)
    planes: dict[float, tuple[tuple[float, float, float, float, bool], ...]] = field(
        default_factory=dict)  # fmt: skip

    def _near(self, a: float) -> list[tuple[float, float, float, float]]:
        """Where the middle of the connection can't be in the plane at ``a`` along the run, for the
        solids there: across from and to, and up."""
        if a not in self.beside:
            k, r = self.source.along, self.link.od_mm / 2 + CLEAR_MM - 0.01
            self.beside[a] = [(s[1 - k] - r, s[4 - k] + r, s[2] - r, s[5] + r) for s in self.solids
                              if s[k] < a + r and s[k + 3] > a - r]  # fmt: skip
        return self.beside[a]

    def _hit(self, a: float, p: tuple[float, float], q: tuple[float, float]) -> bool:
        """Whether a stretch at ``a`` along the run, from (across, z) ``p`` to ``q``, meets a
        solid."""
        lo_c, hi_c = (p[0], q[0]) if p[0] < q[0] else (q[0], p[0])
        lo_z, hi_z = (p[1], q[1]) if p[1] < q[1] else (q[1], p[1])
        for c0, c1, z0, z1 in self.beside.get(a) or self._near(a):
            if c0 < hi_c and c1 > lo_c and z0 < hi_z and z1 > lo_z:
                return True
        return False

    def _down_to(self, a: float, c: float, z: float) -> float:
        """How low a stretch straight down from (``c``, ``z``) can go."""
        return max((z1 for c0, c1, z0, z1 in self._near(a) if c0 < c < c1 and z0 < z),
                   default=-math.inf)  # fmt: skip

    def _across_to(self, a: float, c: float, z: float, sign: int) -> float:
        """How far a level stretch from (``c``, ``z``) can go, to more (``sign`` 1) or less."""
        near = [(c0, c1) for c0, c1, z0, z1 in self._near(a) if z0 < z < z1]
        if sign > 0:
            return min((c0 for c0, c1 in near if c1 > c), default=math.inf)
        return max((c1 for c0, c1 in near if c0 < c), default=-math.inf)

    def _levels(self, a: float) -> tuple[list[float], list[float]]:
        """Where it is worth turning: beside, over and under everything near."""
        s, need = self.source, self.link.bend_radius_mm
        r = self.link.od_mm / 2 + CLEAR_MM
        cs = {s.at_mm}
        zs = {self.top_mm + need, s.low_mm - need, (s.low_mm + s.high_mm) / 2}
        for b in self.solids:
            if b[s.along] < a + r and b[s.along + 3] > a - r:
                cs |= {b[1 - s.along] - r, b[4 - s.along] + r}
                zs |= {b[2] - r, b[5] + r, b[2] - r - need, b[5] + r + need}
        return sorted(c for c in cs if self.sides[0] <= c <= self.sides[1]), sorted(
            z for z in zs if self.top_mm < z < s.high_mm + 2 * need
        )

    def seen(self, a: float) -> tuple[tuple[float, float, float, float, bool], ...]:
        """All that the search sees in the plane at ``a`` along the run: what it turns beside, and
        whether it has to keep clear of it too."""
        if a not in self.planes:
            k, r = self.source.along, self.link.od_mm / 2 + CLEAR_MM
            self.planes[a] = tuple(sorted(
                {(s[1 - k], s[4 - k], s[2], s[5], s[k] < a + r - 0.01 and s[k + 3] > a - r + 0.01)
                 for s in self.solids if s[k] < a + r and s[k + 3] > a - r}))  # fmt: skip
        return self.planes[a]

    def _apart(self) -> list[int]:
        """The goals worth looking for: of those as far across, in planes that look the same, only
        the first of the cheapest can be the one found."""
        best: dict[Any, int] = {}
        for n, (_, a, c, cost) in enumerate(self.goals):
            m = best.setdefault((c, self.seen(a)), n)
            if cost < self.goals[m][3]:
                best[c, self.seen(a)] = n
        return sorted(best.values())

    def find(self) -> tuple[int, list[tuple[float, float]], float] | None:
        """The goal reached, the corners on the way as (across, z), and the height an S bend
        starts at (0 for none)."""
        s, need = self.source, self.link.bend_radius_mm
        grid = {a: self._levels(a) for a in {g[1] for g in self.goals}}
        mid = (s.low_mm + s.high_mm) / 2
        start = []
        pitch = self.link.od_mm + CLEAR_MM
        out = min(2, int((s.half_mm - self.link.od_mm / 2) // pitch)) if s.tray else 0
        for n in self._apart():
            g = self.goals[n]
            for i in range(-out, out + 1):  # cables leave a tray at its middle, or beside it
                start.append(((n, s.at_mm + i * pitch, s.low_mm, "down", 0.0), g[3] + abs(i)))
            if not s.tray:
                for way in ("less", "more"):
                    start.append(((n, s.at_mm, mid, way, s.half_mm), g[3]))

        def least(state: Any, cost: float) -> float:
            """What a way through here costs at least: straight on, with no more bends."""
            return float(cost + abs(self.goals[state[0]][2] - state[1])
                         + abs(state[2] - self.top_mm))  # fmt: skip

        def expand(state: Any, cost: float, most: float = math.inf
                   ) -> Iterator[tuple[Any, float, Any]]:  # fmt: skip
            """What comes next, but for ways that cost more than ``most``."""
            n, c, z, way, kept = state
            if way == "in":
                return
            _, a, goal, _ = self.goals[n]
            cs, zs = grid[a]
            if way == "down":
                off = abs(goal - c)
                if (
                    off < _STRAIGHT_MM
                    and z - self.top_mm >= kept
                    and cost + z - self.top_mm <= most
                ):
                    if not self._hit(a, (c, z), (c, self.top_mm)):
                        yield (n, goal, self.top_mm, "in", 0.0), cost + z - self.top_mm, None
                elif _STRAIGHT_MM <= off <= 2 * need:
                    high = math.sqrt(4 * need * off - off * off)
                    # The S starts as high as it can: at once, or below what is in its way.
                    for at in (z - kept, *(v for v in reversed(zs) if v < z - kept)):
                        if at - high < self.top_mm:
                            break
                        if not (
                            self._hit(a, (c, z), (c, at))
                            or self._hit(a, (c, at), (goal, at - high))
                            or self._hit(a, (goal, at - high), (goal, self.top_mm))
                        ):
                            far = z - self.top_mm + off * off / (2 * high) + off
                            if cost + far <= most:
                                yield (n, goal, self.top_mm, "in", 0.0), cost + far, at
                            break
                turns = []
                for turn, sign in (("less", -1), ("more", 1)):
                    first = c + sign * 2 * need  # the nearest place it can turn down again
                    on = 4 * need + abs(goal - first) - _STRAIGHT_MM + z - self.top_mm
                    if (self.sides[0] - EPS <= first <= self.sides[1] + EPS
                            and cost + on <= most + EPS):  # fmt: skip
                        turns.append(turn)
                low = self._down_to(a, c, z) if turns else 0.0
                for to in zs if turns else ():
                    if z - to >= kept + need and to >= max(low, self.top_mm + need - EPS):
                        for turn in turns:
                            yield (n, c, to, turn, need), cost + z - to + need, None
                return
            sign = -1 if way == "less" else 1
            far = self._across_to(a, c, z, sign)
            for to in (*cs, goal):
                if not self.sides[0] <= to <= self.sides[1]:
                    continue  # out into the aisle
                again = 2 * need if abs(goal - to) > 2 * need else 0.0  # it must turn twice more
                if (
                    (to - c) * sign >= kept + need
                    and cost + abs(to - c) + need + again + abs(goal - to) + z - self.top_mm
                    <= most + EPS
                    and (far - to) * sign >= 0
                ):
                    yield (n, to, z, "down", need), cost + abs(to - c) + need, None

        # Look among the cheap ways first, then among more: the one found is always the one a search
        # of them all finds, but most of them never need a look.
        straight = min(least(*x) for x in start)
        for more in (*(need * 2**n / 4 for n in range(8)), math.inf):
            now = [x for x in start if least(*x) <= straight + more]
            found = search(now, partial(expand, most=straight + more + EPS),
                           goal=lambda t: t[3] == "in")  # fmt: skip
            if found.state is not None:
                break
        else:
            return None
        path = found.path()
        bend = next((p for _, p in found.steps() if p is not None), 0.0)
        corners = [(t[1], t[2]) for t in path]
        return found.state[0], corners, bend


def _bent(corners: Sequence[tuple[float, float]], bend_at: float, radius: float,
          od: float) -> list[tuple[float, float]]:  # fmt: skip
    """The line through the corners with every bend round at ``radius``."""
    pts = list(corners)
    s_bend = []
    if bend_at:
        (c0, _), (c1, end) = pts[-2:]
        off = abs(c1 - c0)
        turn = math.acos(1 - off / (2 * radius))
        sign = 1 if c1 > c0 else -1
        steps = max(1, round(turn / math.radians(15)))
        for i in range(steps + 1):
            t = turn * i / steps
            s_bend.append((c0 + sign * radius * (1 - math.cos(t)), bend_at - radius * math.sin(t)))
        low = bend_at - 2 * radius * math.sin(turn)
        for i in range(steps, -1, -1):
            t = turn * i / steps
            s_bend.append((c1 - sign * radius * (1 - math.cos(t)), low + radius * math.sin(t)))
        pts = [*pts[:-1], (c0, bend_at)]
        tail = [(c1, end)]
    else:
        tail = []
    out = [pts[0]]
    for a, b, c in zip(pts, pts[1:], pts[2:], strict=False):
        ua = tuple((q - p) / math.dist(a, b) for p, q in zip(a, b, strict=True))
        ub = tuple((q - p) / math.dist(b, c) for p, q in zip(b, c, strict=True))
        if abs(ua[0] * ub[0] + ua[1] * ub[1]) > 0.5:
            continue  # straight on
        for i in range(_ARC_STEPS + 1):
            t = math.pi / 2 * i / _ARC_STEPS
            back, on = radius * (1 - math.sin(t)), radius * (1 - math.cos(t))
            out.append((b[0] - back * ua[0] + on * ub[0], b[1] - back * ua[1] + on * ub[1]))
    return [*out, *(s_bend or [pts[-1]]), *tail]


def _bundles(what: Link, s: _Source, ways: list[list[_Entry]]
             ) -> list[tuple[Link, _Source, list[_Entry], int, int]]:  # fmt: skip
    """A run's cables at one cabinet as the bundles that fit its ways in: one for each horizontal
    manager over the front, else one for each vertical manager, and more if those are too big."""
    count = max(len(ways), sum(e.managed for w in ways for e in w))
    room = max((min(e.width_mm, e.depth_mm) for w in ways for e in w), default=0.0)
    while count < _MOST_BUNDLES and what.od_mm / math.sqrt(count) > room:
        count += 1
    small = replace(what, od_mm=round(what.od_mm / math.sqrt(count), 1))
    return [(small, s, ways[n % len(ways)], n + 1, count) for n in range(count)]


def _found(way: _Way, box: tuple[float, float, float, float], known: dict[Any, Any]
           ) -> tuple[int, list[tuple[float, float]], float] | None:  # fmt: skip
    """``way.find``, once for all the cabinets where what it sees is the same but for where they
    stand: most of a row's are."""
    s, k = way.source, way.source.along
    at = box[1 - k]

    def off(v: float) -> float:
        return round(v - at, 2)

    planes = {a: tuple((off(c0), off(c1), *rest) for c0, c1, *rest in way.seen(a))
              for a in {g[1] for g in way.goals}}  # fmt: skip
    key = (off(s.at_mm), s.low_mm, s.high_mm, s.half_mm, s.tray, way.top_mm, way.link,
           off(way.sides[0]), off(way.sides[1]),
           tuple((off(c), cost, planes[a]) for _, a, c, cost in way.goals))  # fmt: skip
    if key not in known:
        got = way.find()
        known[key] = got and (got[0], [(c - at, z) for c, z in got[1]], got[2])
    if (got := known[key]) is None:
        return None
    n, corners, bend = got
    return n, [(c + at, z) for c, z in corners], bend


def _over(s: _Source, p: PlacedRack, reach: float) -> bool:
    box = p.box_mm
    k = s.along
    middle = (box[k] + box[k + 2]) / 2
    return (s.ends[0] <= middle <= s.ends[1]
            and box[1 - k] - reach <= s.at_mm <= box[3 - k] + reach)  # fmt: skip


_NO_WAY = "something is in the way, or its bends have no room."


def _joins(sources: Sequence[_Source], links: Mapping[str, Link] | None,
           feeds: Feeds | None) -> Callable[[str, _Source], Link | None]:  # fmt: skip
    """What joins a cabinet to a run, as ``connect`` is asked for it."""
    if feeds:
        return lambda rack, s: feeds(rack, s.name)
    given = dict(links or {})
    if unknown := sorted(set(given) - {s.name for s in sources} - set(_ORDER)):
        raise ServiceError(f"Nothing called {', '.join(unknown)} runs over or under a cabinet.")
    usual = {"telecom": link("telecom"), "power": link("power"), "coolant": link("dn25")}
    return lambda _, s: given.get(s.name) or given.get(s.service) or usual[s.service]


_Known = dict[Any, "tuple[int, list[tuple[float, float]], float] | None"]
_Job = tuple[Link, _Source, list[_Entry], int, int]


def _others(done: Sequence[tuple[Box, list[Box3]]], room: Box) -> list[Box3]:
    """What joins the cabinets done already, near one."""
    g = CLEAR_MM  # a neighbor's bundle may come right beside, in a manager of its own
    return [(b[0] + g, b[1] + g, b[2], b[3] - g, b[4] - g, b[5])
            for around, there in done if boxes_overlap(room, around) for b in there]  # fmt: skip


def _at(p: PlacedRack, name: str, top: float, jobs: list[_Job], near: Sequence[tuple[str, Box3]],
        others: list[Box3], known: _Known, cables: Collection[str] = (),
        fits: Callable[[float, float, float], bool] = lambda x, y, od_mm: True
        ) -> tuple[list[Connection], list[Box3]]:  # fmt: skip
    """The connections of one cabinet, down to ``top`` from what runs over it, and the room they
    take. ``near`` is what to go round, ``others`` its neighbors' connections, ``cables`` the
    openings kept for telecom, and ``fits`` says whether one can end at a place."""
    box = p.box_mm
    jobs.sort(key=lambda j: (-j[0].bend_radius_mm, _ORDER[j[1].service],
                             j[1].kind != "coolant-supply", j[1].name, j[3]))  # fmt: skip
    in_front = any(e.name == OVER_FRONT for _, s, into, *_ in jobs for e in into)
    middle = (p.rack.rack_type.outer_depth_mm or 0.0) / 2
    tries = []
    for aside in (BESIDE_MM, 0.0) if in_front else (0.0,):
        got: list[Connection] = []
        used: list[tuple[str, str, float, float, float]] = []  # opening, service, x, y, od
        made: list[Box3] = []
        for what, s, into, bundle, bundles in jobs:
            goals, ends = [], []
            for turn, e in enumerate(into):
                shared = e.name != OPEN_BASE and any(
                    u[0] == e.name and u[1] != s.service for u in used
                )
                shared |= s.service != "telecom" and e.name in cables
                extra = _SHARED_MM if shared else 0.0
                if in_front and s.service != "telecom" and e.back_mm < middle:
                    extra += aside
                if s.service == "telecom":  # keep the sides even
                    extra += SIDE_MM * (turn if e.name == OVER_FRONT else
                                        sum(u[0] == e.name for u in used))  # fmt: skip
                spots = [(dv, *p.local(e.left_mm + du, e.back_mm + dv))
                         for du, dv in _places(e, what.od_mm)]  # fmt: skip
                far = max((abs(v[2 - s.along] - s.at_mm) for v in spots), default=0.0)
                for dv, x, y in spots:
                    if fits(x, y, what.od_mm) and all(
                        at_least(math.hypot(x - ux, y - uy), (od + what.od_mm) / 2 + CLEAR_MM)
                        for _, _, ux, uy, od in used
                    ):
                        a, c = (x, y) if s.along == 0 else (y, x)
                        # the outer of two into one place goes first, or it shuts the other out
                        outer = 0.0
                        if s.service == "telecom" and bundles > len(into):
                            outer = 2 * (dv if e.name == OVER_FRONT else far - abs(c - s.at_mm))
                        goals.append((e.name, a, c, extra + outer))
                        ends.append(e)
            solids = [b for n, b in near if n != s.name] + others + made
            if into and into[0].outside:
                solids.append((box[0], box[1], 0.0, box[2], box[3], top))
            k, r = 1 - s.along, what.od_mm / 2
            across = [s.at_mm, *(g[2] for g in goals)]
            sides = min(box[k] + r, *across), max(box[k + 2] - r, *across)
            stop = min((e.end_mm for e in ends), default=0.0)
            inside = 0.0 if ends and ends[0].name == OVER_FRONT else _INSIDE_MM
            found = None
            if into and into[0].name == OPEN_BASE:  # many places: the nearest are mostly enough
                goals.sort(key=lambda g: (abs(g[2] - s.at_mm), g))
                found = _found(_Way(s, stop + inside, goals[:NEAREST], solids, what, sides),
                               box, known) if goals else None  # fmt: skip
            if found is None and goals:
                found = _found(_Way(s, stop + inside, goals, solids, what, sides), box, known)
            if found is None:
                continue
            n, corners, bend = found
            hole, a, _, _ = goals[n]
            line = _bent(corners, bend, what.bend_radius_mm, what.od_mm)
            line.append((line[-1][0], stop))
            pts: list[Point3] = []
            for c, z in line:
                q = (a, c) if s.along == 0 else (c, a)
                at = (round(q[0], 1), round(q[1], 1), round(z, 1))
                if not pts or math.dist(at, pts[-1]) > 0.2:
                    pts.append(at)
            got.append(Connection(s.name, name, hole, s.service, tuple(pts), what.od_mm,
                                  what.bend_radius_mm, bundle, bundles))  # fmt: skip
            end = (a, goals[n][2]) if s.along == 0 else (goals[n][2], a)
            used.append((hole, s.service, *end, what.od_mm))
            made += [(min(q[0], w[0]) - r, min(q[1], w[1]) - r, min(q[2], w[2]),
                      max(q[0], w[0]) + r, max(q[1], w[1]) + r, max(q[2], w[2]))
                     for q, w in pairwise(pts)]  # fmt: skip
        holes = {(c.opening, c.service) for c in got}
        crowded = len(holes) - len({hole for hole, _ in holes})
        tries.append((got, made, crowded))
        if len(got) == len(jobs) and not crowded:
            break  # else see if they do better in front of the cabinet's middle
    got, made, _ = max(tries, key=lambda t: (len(t[0]), -t[2]))
    return got, made


def connect(layout: Layout, *, links: Mapping[str, Link] | None = None,
            reach_mm: float = REACH_MM, feeds: Feeds | None = None,
            floor: RaisedFloor | None = None, taken: Sequence[Box] = ()) -> Layout:  # fmt: skip
    """The layout with every service over a cabinet joined to an opening in its roof, and power and
    coolant under it to its bottom.

    Parameters
    ----------
    layout
        The layout. It is left as it is, and what it had in ``connections`` is replaced.
    links
        What to join each with, by the run's name or by what it carries (``telecom``, ``power``,
        ``coolant``), in place of the stand-ins.
    reach_mm
        How far beside a cabinet a service may run and still feed it.
    feeds
        What joins each cabinet to each run, in place of ``links``, when not every cabinet takes
        every service: no hose goes to one that is cooled by air.
    floor
        The raised floor, to come up inside its panels, round its pedestals and stringers.
    taken
        Openings in its panels that are for something else.

    Returns
    -------
    Layout
        A copy with its ``connections``. ``check_connections`` tells which could not be made.
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name
    from .components import components

    sources = _sources(layout, components(layout))
    below, under = _below(layout)
    joins = _joins([*sources, *below], links, feeds)
    fixed = _solids(layout, sources)
    if below and floor:
        under += _framing(floor)
    out: list[Connection] = []
    known: _Known = {}
    # each cabinet done, and what joins it: from above, and from below
    beside: list[tuple[Box, list[Box3]]] = []
    beneath: list[tuple[Box, list[Box3]]] = []
    for p in layout.racks:
        top, name = top_mm(p), rack_name(layout, p)
        box = p.box_mm
        room = grow_box(box, NEAR_MM)
        near = [(n, b) for n, b in fixed
                if b[5] > top and boxes_overlap(room, (b[0], b[1], b[3], b[4]))]  # fmt: skip
        mine = [s for s in sources if s.low_mm > top and _over(s, p, reach_mm)]
        cables = {e.name for ways in _entries(p, "telecom", top) for e in ways if e.managed}
        jobs = []
        for s in mine:
            what = joins(name, s)
            if what is None:
                continue
            ways = _entries(p, s.service, top)
            if s.service == "telecom":
                jobs += _bundles(what, s, ways)
            else:
                jobs.append((what, s, ways[0], 1, 1))
        got, made = _at(p, name, top, jobs, near, _others(beside, room), known, cables)
        out += got
        beside.append((box, made))
        rising = [
            (what, s, _up(p, s.service), 1, 1)
            for s in below
            if s.low_mm > 0 and _over(s, p, reach_mm) and (what := joins(name, s))
        ]
        if rising:
            near = [(n, b) for n, b in under if boxes_overlap(room, (b[0], b[1], b[3], b[4]))]
            got, made = _at(p, name, 0.0, rising, near, _others(beneath, room), known,
                            fits=partial(_through, floor, _by(taken, box)))  # fmt: skip
            out += [replace(c, points=tuple((x, y, -z) for x, y, z in c.points)) for c in got]
            beneath.append((box, made))
    return replace(layout, connections=out)


def _in_another(layout: Layout, p: PlacedRack, m: VerticalManager) -> str:
    """The rack a vertical manager at the side of ``p`` stands in, if any."""
    from ..spaces.keys import rack_name

    if 0 < m.left_mm < (p.rack.rack_type.outer_width_mm or math.inf):
        return ""
    a, b = (p.local(m.left_mm + u * m.width_mm / 2, m.back_mm + u * m.depth_mm / 2)
            for u in (-1, 1))  # fmt: skip
    box = (min(a[0], b[0]) + 1, min(a[1], b[1]) + 1, max(a[0], b[0]) - 1, max(a[1], b[1]) - 1)
    return next((rack_name(layout, q) for q in layout.racks
                 if q is not p and boxes_overlap(box, q.box_mm)), "")  # fmt: skip


def _ends_in(p: PlacedRack, e: _Entry, c: Connection) -> bool:
    x, y = p.local(e.left_mm, e.back_mm)
    return e.name == c.opening and math.dist((x, y), c.points[-1][:2]) <= (
        math.hypot(e.width_mm, e.depth_mm) / 2)  # fmt: skip


def _no_room(p: PlacedRack, ways: Sequence[_Entry], what: Link,
             there: Sequence[Connection],
             fits: Callable[[float, float, float], bool] = lambda x, y, od_mm: True
             ) -> tuple[str, str] | None:  # fmt: skip
    """Why a cabinet's openings don't take one more of these: they are too small, or too full."""
    size = fmt(what.od_mm, "od_mm", places=0)
    spots = [p.local(e.left_mm + u, e.back_mm + v) for e in ways for u, v in _places(e, what.od_mm)]
    if not spots:
        return "no-opening", f"its openings for it are too small for {size}."
    spots = [v for v in spots if fits(*v, what.od_mm)]
    if not spots:
        return "panel-edge", (f"no panel under it has room for {size} far enough from its edges "
                              "and its other openings.")  # fmt: skip
    ends = [(c.points[-1][0], c.points[-1][1], c.od_mm) for c in there]
    if any(all(at_least(math.hypot(x - u, y - v), (od + what.od_mm) / 2 + CLEAR_MM)
               for u, v, od in ends) for x, y in spots):  # fmt: skip
        return None
    return "opening-full", (f"its openings for it are full, with {len(there)} "
                            f"{'connection' if len(there) == 1 else 'connections'} in place, and "
                            f"another {size} doesn't fit.")  # fmt: skip


def _side_by_side(room_mm: float, od_mm: float) -> int:
    """How many things this thick fit side by side."""
    return max(0, math.floor((room_mm + CLEAR_MM) / (od_mm + CLEAR_MM) + EPS))


def _what_would(p: PlacedRack, ways: Sequence[_Entry], mine: Sequence[Connection],
                there: Sequence[Connection]) -> str:  # fmt: skip
    """What would take the bundles that a cabinet has no room for."""
    od, short = mine[0].od_mm, mine[0].bundles - len(mine)
    size = f"{'It is' if short == 1 else 'They are'} {fmt(od, 'od_mm', places=0)} thick"
    left = "the one left" if short == 1 else f"the {short} left"
    if _no_room(p, ways, Link(od, mine[0].bend_radius_mm), there) is None:
        return f"There is room for {left}, but something is in the way."
    if ways[0].name != OVER_FRONT:
        best = max(ways, key=lambda e: len(list(_places(e, od))))
        more = math.ceil(short / max(1, len(list(_places(best, od)))))
        what = "another opening" if more == 1 else f"{more} more openings"
        return f"{size}: {what} like “{best.name}” would take {left}."
    wide = _front_for(od * math.sqrt(mine[0].bundles), ways[0].width_mm)
    return (f"{size}: a cabinet at least {fmt(wide, 'width_mm', places=0)} wide has room for all "
            "its cables down its front.")  # fmt: skip


def _front_for(od_mm: float, strip_mm: float) -> int:
    """The least width of a cabinet with room beside its equipment, at both sides, for cables as
    thick as this in one bundle, in as many bundles as the room there makes of them. ``strip_mm``
    is the room that is too little."""
    strip = math.floor(strip_mm)
    while True:
        strip += 1
        most = min(strip, _FRONT_DEEP_MM)
        many = max(1, math.ceil((od_mm / most) ** 2 - EPS))
        each = od_mm / math.sqrt(many)
        if 2 * _side_by_side(strip, each) * _side_by_side(_FRONT_DEEP_MM, each) >= many:
            wide: int = math.ceil(PANEL_WIDTH_MM) + 2 * strip
            return wide


def check_connections(layout: Layout, *, reach_mm: float = REACH_MM,
                      links: Mapping[str, Link] | None = None,
                      feeds: Feeds | None = None, floor: RaisedFloor | None = None,
                      taken: Sequence[Box] = ()) -> list[Problem]:  # fmt: skip
    """Services that do not reach a cabinet under or over them, and openings that power, telecom or
    coolant share.

    Parameters
    ----------
    layout
        The layout, after ``connect``.
    reach_mm, links, feeds, floor, taken
        As ``connect`` was given them.

    Returns
    -------
    list[Problem]
        ``no-opening`` (the cabinet has none for the service, or none large enough),
        ``opening-full`` (what is there leaves no room), ``panel-edge`` (the panels under the
        cabinet leave none), ``no-connection`` (something is in the
        way), ``connection-moved`` (it no longer ends in its cabinet's opening) and
        ``opening-shared``, a warning, and ``manager-clash`` (a vertical manager at a cabinet's
        side stands in the next one).
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name
    from .components import components

    made: dict[tuple[str, str], list[Connection]] = {}
    for c in layout.connections:
        made.setdefault((c.run, c.rack), []).append(c)
    out: list[Problem] = []
    sources, below = _sources(layout, components(layout)), _below(layout)[0]
    joins = _joins([*sources, *below], links, feeds)
    by_rack: dict[str, list[Connection]] = {}
    for c in layout.connections:
        by_rack.setdefault(c.rack, []).append(c)
    for p in layout.racks:
        name, top = rack_name(layout, p), top_mm(p)
        for m in p.rack.rack_type.managers:
            if hit := _in_another(layout, p, m):
                out.append(Problem("manager-clash", f"The {m.name} of {name} stands in {hit}: "
                                   "leave room for it between them.", (name, hit)))  # fmt: skip
        inside: dict[str, set[str]] = {}
        for s in sources:
            if s.low_mm <= top or not _over(s, p, reach_mm):
                continue
            what = joins(name, s)
            if what is None:
                continue
            ways = [e for w in _entries(p, s.service, top) for e in w]
            mine = made.get((s.name, name), [])
            if not ways:
                why = ("no opening in its roof over its vertical managers" if any(
                    s.service in m.takes for m in p.rack.rack_type.managers)
                    else "no opening in its roof")  # fmt: skip
                out.append(Problem("no-opening", f"{name} has {why} for {s.service}, which "
                                   f"{s.name} brings.", (name, s.name), "warning"))  # fmt: skip
            elif not mine:
                small = _bundles(what, s, [ways])[0][0] if s.service == "telecom" else what
                kind, why = (_no_room(p, ways, small, by_rack.get(name, ()))
                             or ("no-connection", _NO_WAY))  # fmt: skip
                out.append(Problem(kind, f"No way was found from {s.name} into {name}: {why}",
                                   (name, s.name)))  # fmt: skip
            elif len(mine) < mine[0].bundles:
                out.append(Problem("no-connection", f"{len(mine)} of the {mine[0].bundles} bundles "
                                   f"from {s.name} into {name} fit. "
                                   f"{_what_would(p, ways, mine, by_rack.get(name, ()))}",
                                   (name, s.name)))  # fmt: skip
            for c in mine if ways else ():
                inside.setdefault(c.opening, set()).add(s.service)
                if not any(_ends_in(p, e, c) for e in ways):
                    out.append(Problem("connection-moved", f"{c.name} no longer ends in an opening "
                                       "of its cabinet: connect the layout again.",
                                       (name, s.name)))  # fmt: skip
        for s in below:
            if s.low_mm <= 0 or not _over(s, p, reach_mm) or not (what := joins(name, s)):
                continue
            ways, mine = _up(p, s.service), made.get((s.name, name), [])
            if not ways:
                out.append(Problem("no-opening", f"{name} has no opening in its floor for "
                                   f"{s.service}, which {s.name} brings.", (name, s.name),
                                   "warning"))  # fmt: skip
            elif not mine:
                there = [c for c in by_rack.get(name, ()) if c.points[0][2] < 0]
                kind, why = _no_room(p, ways, what, there,
                                     partial(_through, floor, _by(taken, p.box_mm))) or (
                    "no-connection", _NO_WAY)  # fmt: skip
                out.append(Problem(kind, f"No way was found from {s.name} up into {name}: {why}",
                                   (name, s.name)))  # fmt: skip
            for c in mine if ways else ():
                if c.opening != OPEN_BASE:
                    inside.setdefault(c.opening, set()).add(s.service)
                if not any(_ends_in(p, e, c) for e in ways):
                    out.append(Problem("connection-moved", f"{c.name} no longer ends in its "
                                       "cabinet: connect the layout again.",
                                       (name, s.name)))  # fmt: skip
        for hole, services in inside.items():
            if len(services) > 1:
                out.append(Problem("opening-shared", f"{' and '.join(sorted(services))} share the "
                                   f"{hole} opening of {name}.", (name,), "warning"))  # fmt: skip
    return out
