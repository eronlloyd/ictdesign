"""The last stretch of every service: from what runs over a cabinet to an opening in its roof.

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

The sizes of whips, hoses and bundles in ``data/row_services.toml`` are stand-ins: replace them
with those of the products chosen.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..geometry.plan import boxes_overlap, grow_box
from ..precision import EPS, at_least
from ..problems import Problem
from ..routing.core import search
from .managers import PANEL_WIDTH_MM
from .services import ServiceError

if TYPE_CHECKING:
    from ..spaces.floor import Layout, PlacedRack
    from ..spaces.racks import Opening, VerticalManager
    from .components import Component

__all__ = ["Link", "Connection", "OVER_FRONT", "link", "connect", "check_connections"]

Point3 = tuple[float, float, float]
Box3 = tuple[float, float, float, float, float, float]

CLEAR_MM = 10.0  # between a connection and anything it passes
NEAR_MM = 700.0  # how far round a cabinet to look for what is in the way
REACH_MM = 150.0  # how far beside a cabinet a service may run and still feed it
SHARED_MM = 2000.0  # how much longer a route may be to stay out of another service's opening
INSIDE_MM = 60.0  # how far a connection is drawn into the cabinet
FRONT_MM = 300.0  # how far down the front cables are drawn with no horizontal manager to go to
FRONT_DEEP_MM = 150.0  # the room in front of a cabinet for the bundles that come down it
MOST_BUNDLES = 12  # a run's cables are split into no more bundles than this at one cabinet
LEAST_SIDE_MM = 55.0  # the least width beside the equipment for bundles down the front
OVER_FRONT = "over the front"  # the way into a cabinet with no vertical managers
SIDE_MM = 1000.0  # how much longer a route may be to keep a cabinet's two sides even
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
    name where there is no roof over it, or ``OVER_FRONT``), and the line of its middle in plan and
    height, bends and all. ``bundle`` is its number among the ``bundles`` of one run into one
    cabinet."""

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
    wide = max(side_width_mm(f.width_mm) if f.width_mm > PANEL_WIDTH_MM else 0.0, LEAST_SIDE_MM)
    back = -(CLEAR_MM + FRONT_DEEP_MM / 2)
    out = []
    for n, z in enumerate(heights):
        ways = [_Entry(OVER_FRONT, left, back, wide, FRONT_DEEP_MM, z, True)
                for left in (wide / 2, f.width_mm - wide / 2)]  # fmt: skip
        out.append(ways if n % 2 == 0 else ways[::-1])
    return out


def _entries(p: PlacedRack, service: str, top: float) -> list[list[_Entry]]:
    """The ways into a cabinet for a service: one list, or for cables over the front one for each
    bundle, best first."""
    kind = p.rack.rack_type
    holes = [o for o in kind.openings if o.face == "roof" and service in o.takes]
    managers = [m for m in kind.managers if service in m.takes]
    end = top - INSIDE_MM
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

    def _hit(self, a: float, p: tuple[float, float], q: tuple[float, float]) -> bool:
        """Whether a stretch at ``a`` along the run, from (across, z) ``p`` to ``q``, meets a
        solid."""
        r = self.link.od_mm / 2 + CLEAR_MM - 0.01
        lo_c, hi_c = min(p[0], q[0]) - r, max(p[0], q[0]) + r
        lo_z, hi_z = min(p[1], q[1]) - r, max(p[1], q[1]) + r
        k = self.source.along
        for s in self.solids:
            if (s[k] < a + r and s[k + 3] > a - r and s[1 - k] < hi_c and s[4 - k] > lo_c
                    and s[2] < hi_z and s[5] > lo_z):  # fmt: skip
                return True
        return False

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
        return sorted(cs), sorted(z for z in zs if self.top_mm < z < s.high_mm + 2 * need)

    def find(self) -> tuple[int, list[tuple[float, float]], float] | None:
        """The goal reached, the corners on the way as (across, z), and the height an S bend
        starts at (0 for none)."""
        s, need = self.source, self.link.bend_radius_mm
        grid = [self._levels(g[1]) for g in self.goals]
        mid = (s.low_mm + s.high_mm) / 2
        start = []
        pitch = self.link.od_mm + CLEAR_MM
        out = min(2, int((s.half_mm - self.link.od_mm / 2) // pitch)) if s.tray else 0
        for n, g in enumerate(self.goals):
            for i in range(-out, out + 1):  # cables leave a tray at its middle, or beside it
                start.append(((n, s.at_mm + i * pitch, s.low_mm, "down", 0.0), g[3] + abs(i)))
            if not s.tray:
                for way in ("less", "more"):
                    start.append(((n, s.at_mm, mid, way, s.half_mm), g[3]))

        def expand(state: Any, cost: float) -> Iterator[tuple[Any, float, None]]:
            n, c, z, way, kept = state
            if way == "in":
                return
            _, a, goal, _ = self.goals[n]
            cs, zs = grid[n]
            if way == "down":
                off = abs(goal - c)
                if off < 0.5 and z - self.top_mm >= kept:
                    if not self._hit(a, (c, z), (c, self.top_mm)):
                        yield (n, goal, self.top_mm, "in", 0.0), cost + z - self.top_mm, None
                elif 0.5 <= off <= 2 * need:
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
                            yield (n, goal, self.top_mm, "in", 0.0), cost + far, at
                            break
                for to in zs:
                    if z - to >= kept + need and not self._hit(a, (c, z), (c, to)):
                        for turn in ("less", "more"):
                            yield (n, c, to, turn, need), cost + z - to + need, None
                return
            sign = -1 if way == "less" else 1
            for to in (*cs, goal):
                if not self.sides[0] <= to <= self.sides[1]:
                    continue  # out into the aisle
                if (to - c) * sign >= kept + need and not self._hit(a, (c, z), (to, z)):
                    yield (n, to, z, "down", need), cost + abs(to - c) + need, None

        found = search(start, expand, goal=lambda t: t[3] == "in")
        if found.state is None:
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
    while count < MOST_BUNDLES and what.od_mm / math.sqrt(count) > room:
        count += 1
    small = replace(what, od_mm=round(what.od_mm / math.sqrt(count), 1))
    return [(small, s, ways[n % len(ways)], n + 1, count) for n in range(count)]


def _over(s: _Source, p: PlacedRack, reach: float) -> bool:
    box = p.box_mm
    k = s.along
    middle = (box[k] + box[k + 2]) / 2
    return (s.ends[0] <= middle <= s.ends[1]
            and box[1 - k] - reach <= s.at_mm <= box[3 - k] + reach)  # fmt: skip


def connect(layout: Layout, *, links: Mapping[str, Link] | None = None,
            reach_mm: float = REACH_MM) -> Layout:  # fmt: skip
    """The layout with every service over a cabinet joined to an opening in its roof.

    Parameters
    ----------
    layout
        The layout. It is left as it is, and what it had in ``connections`` is replaced.
    links
        What to join each with, by the run's name or by what it carries (``telecom``, ``power``,
        ``coolant``), in place of the stand-ins.
    reach_mm
        How far beside a cabinet a service may run and still feed it.

    Returns
    -------
    Layout
        A copy with its ``connections``. ``check_connections`` tells which could not be made.
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name
    from .components import components

    given = dict(links or {})
    sources = _sources(layout, components(layout))
    if unknown := sorted(set(given) - {s.name for s in sources} - set(_ORDER)):
        raise ServiceError(f"Nothing called {', '.join(unknown)} runs overhead.")
    usual = {"telecom": link("telecom"), "power": link("power"), "coolant": link("dn25")}
    fixed = _solids(layout, sources)
    out: list[Connection] = []
    beside: list[
        tuple[tuple[float, float, float, float], list[Box3]]
    ] = []  # each cabinet done, and what joins it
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
            what = given.get(s.name) or given.get(s.service) or usual[s.service]
            ways = _entries(p, s.service, top)
            if s.service == "telecom":
                jobs += _bundles(what, s, ways)
            else:
                jobs.append((what, s, ways[0], 1, 1))
        jobs.sort(key=lambda j: (-j[0].bend_radius_mm, _ORDER[j[1].service],
                                 j[1].kind != "coolant-supply", j[1].name, j[3]))  # fmt: skip
        used: list[tuple[str, str, float, float, float]] = []  # opening, service, x, y, od
        g = CLEAR_MM  # a neighbor's bundle may come right beside, in a manager of its own
        others = [(b[0] + g, b[1] + g, b[2], b[3] - g, b[4] - g, b[5])
                  for around, there in beside if boxes_overlap(room, around)
                  for b in there]  # fmt: skip
        made: list[Box3] = []
        beside.append((box, made))
        for what, s, into, bundle, bundles in jobs:
            goals, ends = [], []
            for turn, e in enumerate(into):
                shared = any(u[0] == e.name and u[1] != s.service for u in used)
                shared |= s.service != "telecom" and e.name in cables
                extra = SHARED_MM if shared else 0.0
                if s.service == "telecom":  # keep the sides even
                    extra += SIDE_MM * (turn if e.name == OVER_FRONT else
                                        sum(u[0] == e.name for u in used))  # fmt: skip
                for du, dv in _places(e, what.od_mm):
                    x, y = p.local(e.left_mm + du, e.back_mm + dv)
                    if all(at_least(math.hypot(x - ux, y - uy), (od + what.od_mm) / 2 + CLEAR_MM)
                           for _, _, ux, uy, od in used):  # fmt: skip
                        a, c = (x, y) if s.along == 0 else (y, x)
                        goals.append((e.name, a, c, extra))
                        ends.append(e)
            solids = [b for n, b in near if n != s.name] + others + made
            if into and into[0].outside:
                solids.append((box[0], box[1], 0.0, box[2], box[3], top))
            k, r = 1 - s.along, what.od_mm / 2
            across = [s.at_mm, *(g[2] for g in goals)]
            sides = min(box[k] + r, *across), max(box[k + 2] - r, *across)
            stop = min((e.end_mm for e in ends), default=0.0)
            inside = 0.0 if ends and ends[0].name == OVER_FRONT else INSIDE_MM
            found = (_Way(s, stop + inside, goals, solids, what, sides).find()
                     if goals else None)  # fmt: skip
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
            out.append(Connection(s.name, name, hole, s.service, tuple(pts), what.od_mm,
                                  what.bend_radius_mm, bundle, bundles))  # fmt: skip
            used.append((hole, s.service, pts[-1][0], pts[-1][1], what.od_mm))
            made += [(min(q[0], w[0]) - r, min(q[1], w[1]) - r, min(q[2], w[2]),
                      max(q[0], w[0]) + r, max(q[1], w[1]) + r, max(q[2], w[2]))
                     for q, w in pairwise(pts)]  # fmt: skip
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


def check_connections(layout: Layout, *, reach_mm: float = REACH_MM) -> list[Problem]:
    """Services that do not reach a cabinet under them, and openings that power, telecom or
    coolant share.

    Parameters
    ----------
    layout
        The layout, after ``connect``.
    reach_mm
        As for ``connect``.

    Returns
    -------
    list[Problem]
        ``no-opening`` (the cabinet has none for the service), ``no-connection`` (none could be
        reached), ``connection-moved`` (it no longer ends in its cabinet's opening) and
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
    sources = _sources(layout, components(layout))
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
            ways = [e for w in _entries(p, s.service, top) for e in w]
            mine = made.get((s.name, name), [])
            if not ways:
                why = ("no opening in its roof over its vertical managers" if any(
                    s.service in m.takes for m in p.rack.rack_type.managers)
                    else "no opening in its roof")  # fmt: skip
                out.append(Problem("no-opening", f"{name} has {why} for {s.service}, which "
                                   f"{s.name} brings.", (name, s.name), "warning"))  # fmt: skip
            elif not mine:
                out.append(Problem("no-connection", f"No way was found from {s.name} into {name}: "
                                   "its openings are full, or something is in the way.",
                                   (name, s.name)))  # fmt: skip
            elif len(mine) < mine[0].bundles:
                out.append(Problem("no-connection", f"Not every bundle from {s.name} found a way "
                                   f"into {name}.", (name, s.name)))  # fmt: skip
            for c in mine if ways else ():
                inside.setdefault(c.opening, set()).add(s.service)
                if not any(_ends_in(p, e, c) for e in ways):
                    out.append(Problem("connection-moved", f"{c.name} no longer ends in an opening "
                                       "of its cabinet: connect the layout again.",
                                       (name, s.name)))  # fmt: skip
        for hole, services in inside.items():
            if len(services) > 1:
                out.append(Problem("opening-shared", f"{' and '.join(sorted(services))} share the "
                                   f"{hole} opening of {name}.", (name,), "warning"))  # fmt: skip
    return out
