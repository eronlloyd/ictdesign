"""Perimeter security: a fence line split into detection zones, its gates, the vehicle barriers
and their crash ratings, the clear zones on each side and the standoff to a building.

Lay a site out in meters, as on the site plan. A ``Fence`` is a line or a closed outline;
``zones_along`` splits it into equal detection zones no longer than a sensor kind's
``max_zone_m`` in ``[[detection]]`` of ``data/security_perimeter.toml``, so an alarm says where
along the fence it came from:

>>> fence = Fence("Site fence", [(0, 0), (120, 0), (120, 80), (0, 80)])
>>> fence.length_m
400.0
>>> [(z.number, z.start_m, z.end_m) for z in zones_along(fence, "fence-vibration")]
[(1, 0.0, 100.0), (2, 100.0, 200.0), (3, 200.0, 300.0), (4, 300.0, 400.0)]

A vehicle barrier's rating is an ASTM F2656 designation: the test vehicle, its speed in mph and
how far the vehicle got past the barrier (P1, within 1 m). The older K ratings are read as the
F2656 ratings they match, and a rating meets another when its vehicle is as heavy, its speed
as high and its penetration no farther:

>>> rating("K12")
Rating(vehicle='M', speed_mph=50, penetration='P1')
>>> rating("M50-P1").meets(rating("M40-P2")), rating("P30-P1").meets(rating("M30-P1"))
(True, False)

``check`` finds stretches of fence no zone covers and zones that overlap, zones longer than
their sensor kind's, gates split across two zones, barriers and gates rated below what the
site needs, a barrier line closer to the building than the standoff, and things standing in
a clear zone:

>>> zones = zones_along(fence, "fence-vibration")
>>> gate = Gate("Main gate", at_m=98, width_m=8, rating="M50-P1")
>>> bollards = Barrier("Front bollards", [(30, 15), (90, 15)], "K8")
>>> office = [(30, 30), (90, 30), (90, 60), (30, 60)]
>>> for p in check(fence, zones, gates=[gate], barriers=[bollards], required="M50-P1",
...                building=office, standoff_m=25, obstacles=[(60, 4)]):
...     print(p.kind, p.message)
gate-zones Main gate spans zones 1 and 2; put a gate in one zone, or give it its own.
rating Front bollards is rated M40-P1 (K8); the site needs M50-P1.
standoff Front bollards is 15 m from the building; the standoff is 25 m.
clear-zone (60, 4) stands 4 m inside the fence, in the 9 m clear zone.

``perimeter_plan`` draws it all as a site plan: the zones along the fence in turn, each
numbered outside it, the gates and barriers with their ratings, the clear zones and the
standoff line round the building:

>>> d = perimeter_plan(fence, zones, gates=[gate], barriers=[bollards], building=office,
...                    standoff_m=25)
>>> sorted({s.layer for s in d.items})
['labels', 'security/perimeter', 'spaces']

Every rating, zone length and clear zone width is a planning value marked
``needs_validation``: take the barrier's test report, the maker's listing and the owner's
criteria.
"""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import KW_ONLY, dataclass
from functools import cache

from ..data import rows
from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.shapes import Circle, Polygon, Polyline, Text
from ..geometry.plan import (
    inside,
    line_length,
    line_substring,
    offset_curve,
    point_along,
    signed_area,
)
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .doors import DoorError

__all__ = [
    "DetectionKind",
    "Rating",
    "Fence",
    "Gate",
    "Barrier",
    "DetectionZone",
    "Problem",
    "detection_kind",
    "rating",
    "zones_along",
    "clear_zones",
    "distance_m",
    "check",
    "perimeter_plan",
]

type Point = tuple[float, float]


@cache
def _table(name: str) -> dict[str, dict]:
    return {r["slug"]: r for r in rows("security_perimeter", name)}


@dataclass(frozen=True, slots=True)
class DetectionKind:
    """A kind of perimeter detection sensor: how it is mounted and the longest zone
    (``max_zone_m``) one sensor or processor channel covers."""

    slug: str
    name: str
    mount: str
    max_zone_m: float
    source: str
    needs_validation: bool = False


def detection_kind(slug: str) -> DetectionKind:
    """A perimeter detection sensor kind by slug."""
    kinds = _table("detection")
    if slug not in kinds:
        raise DoorError(f"No detection kind {slug!r}; choose from {', '.join(kinds)}.")
    keys = DetectionKind.__slots__
    return DetectionKind(**{k: v for k, v in kinds[slug].items() if k in keys})


_RATING = re.compile(r"^([A-Z])(\d+)-(P\d)$")


@dataclass(frozen=True, slots=True)
class Rating:
    """An ASTM F2656 vehicle barrier rating: the test ``vehicle`` letter, its ``speed_mph`` and
    the ``penetration`` rating."""

    vehicle: str
    speed_mph: int
    penetration: str

    def __str__(self) -> str:
        return f"{self.vehicle}{self.speed_mph}-{self.penetration}"

    @property
    def mass_kg(self) -> float:
        """The test vehicle's mass."""
        return float(_table("vehicle")[self.vehicle]["mass_kg"])

    @property
    def penetration_m(self) -> float:
        """The farthest the vehicle may travel past the barrier (infinite for P4)."""
        m = float(_table("penetration")[self.penetration]["max_m"])
        return m if m > 0 else math.inf

    def meets(self, required: Rating | str) -> bool:
        """Whether this rating stops at least the vehicle, speed and penetration of
        ``required``."""
        r = rating(required)
        return (self.mass_kg >= r.mass_kg - EPS and self.speed_mph >= r.speed_mph
                and self.penetration_m <= r.penetration_m)  # fmt: skip


def rating(text: Rating | str) -> Rating:
    """A rating from its designation, such as ``M50-P1``, or an older K rating (``K12``)."""
    if isinstance(text, Rating):
        return text
    legacy = _table("legacy")
    t = legacy[text]["rating"] if text in legacy else text
    m = _RATING.match(t)
    if not m or m[1] not in _table("vehicle") or m[3] not in _table("penetration"):
        raise DoorError(f"{text!r} is not a rating such as M50-P1, or one of "
                        f"{', '.join(legacy)}.")  # fmt: skip
    return Rating(m[1], int(m[2]), m[3])


def _closed(points, closed: bool) -> list[Point]:
    pts = [(float(x), float(y)) for x, y in points]
    return [*pts, pts[0]] if closed else pts


@dataclass(frozen=True, slots=True)
class Fence:
    """A security fence through ``points`` (m): a ``closed`` outline by default, or an open
    line. ``height_m`` is its fabric height, for the plan's notes."""

    name: str
    points: tuple[Point, ...]
    _: KW_ONLY
    closed: bool = True
    height_m: float = 2.4

    def __post_init__(self):
        object.__setattr__(self, "points", tuple((float(x), float(y)) for x, y in self.points))
        if len(self.points) < (3 if self.closed else 2):
            raise DoorError(f"Fence {self.name!r} needs more points.")

    @property
    def line(self) -> list[Point]:
        """The fence as a line, the first point repeated at the end of a closed one."""
        return _closed(self.points, self.closed)

    @property
    def length_m(self) -> float:
        """Its length along the line."""
        return round(line_length(self.line), 6)


@dataclass(frozen=True, slots=True)
class Gate:
    """A gate in the fence: its center ``at_m`` along the fence, its ``width_m``, and the
    vehicle ``rating`` of a crash-rated gate (empty for a pedestrian or unrated gate)."""

    name: str
    _: KW_ONLY
    at_m: float
    width_m: float
    rating: str = ""


@dataclass(frozen=True, slots=True)
class Barrier:
    """A line of vehicle barriers (bollards, a crash-rated wall, planters) through ``points``
    (m), with its ``rating``."""

    name: str
    points: tuple[Point, ...]
    rating: str

    def __post_init__(self):
        object.__setattr__(self, "points", tuple((float(x), float(y)) for x, y in self.points))
        rating(self.rating)


@dataclass(frozen=True, slots=True)
class DetectionZone:
    """A numbered detection zone covering the fence from ``start_m`` to ``end_m`` with
    sensors of ``kind``."""

    number: int
    kind: str
    start_m: float
    end_m: float

    def __post_init__(self):
        detection_kind(self.kind)
        if self.end_m <= self.start_m:
            raise DoorError(f"Zone {self.number} ends before it starts.")

    @property
    def length_m(self) -> float:
        return round(self.end_m - self.start_m, 6)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A fence, zone, gate or barrier that breaks a rule; ``refs`` name it, and ``source`` the
    row the rule rests on."""


def zones_along(fence: Fence, kind: str, *, max_m: float | None = None,
                first: int = 1) -> list[DetectionZone]:  # fmt: skip
    """The fence split into equal zones of ``kind``, each no longer than ``max_m`` (the kind's
    ``max_zone_m`` by default), numbered from ``first``."""
    limit = max_m if max_m is not None else detection_kind(kind).max_zone_m
    if limit <= 0:
        raise DoorError("max_m must be above 0.")
    total = fence.length_m
    n = max(1, math.ceil(total / limit - EPS))
    step = total / n
    return [DetectionZone(first + i, kind, round(i * step, 6), round((i + 1) * step, 6))
            for i in range(n)]  # fmt: skip


def clear_zones(fence: Fence, *, inside_m: float | None = None,
                outside_m: float | None = None) -> tuple[list[Point], list[Point]]:  # fmt: skip
    """The inner and outer edges of the clear zones of a closed ``fence``, ``inside_m`` and
    ``outside_m`` from it (the ``[[clear_zone]]`` widths by default)."""
    if not fence.closed:
        raise DoorError("Clear zones need a closed fence.")
    ins = inside_m if inside_m is not None else _table("clear_zone")["inside"]["width_m"]
    out = outside_m if outside_m is not None else _table("clear_zone")["outside"]["width_m"]
    return (offset_curve(fence.points, -ins, closed=True),
            offset_curve(fence.points, out, closed=True))  # fmt: skip


def _to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    d2 = dx * dx + dy * dy
    t = 0.0 if d2 <= EPS else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / d2))
    return math.dist(p, (a[0] + dx * t, a[1] + dy * t))


def distance_m(p: Point, line: list[Point] | tuple[Point, ...]) -> float:
    """The shortest distance from ``p`` to a line through ``line``'s points."""
    return min(_to_segment(p, a, b) for a, b in itertools.pairwise(line))


def _between(a: list[Point], b: list[Point]) -> float:
    return min(min(distance_m(p, b) for p in a), min(distance_m(p, a) for p in b))


def check(
    fence: Fence,
    zones: list[DetectionZone] | tuple[DetectionZone, ...],
    *,
    gates: list[Gate] | tuple[Gate, ...] = (),
    barriers: list[Barrier] | tuple[Barrier, ...] = (),
    required: Rating | str = "",
    building: list[Point] | tuple[Point, ...] = (),
    standoff_m: float = 0.0,
    obstacles: list[Point] | tuple[Point, ...] = (),
    clear_inside_m: float | None = None,
    clear_outside_m: float | None = None,
) -> list[Problem]:
    """What is wrong with the fence's ``zones``, its ``gates`` and the ``barriers``: against
    the ``required`` rating, the ``standoff_m`` from ``building`` (a polygon) and the clear
    zones that ``obstacles`` (points) must stay out of."""
    found: list[Problem] = []
    total = fence.length_m
    run = 0.0
    for z in sorted(zones, key=lambda z: z.start_m):
        if z.start_m > run + EPS:
            found.append(Problem("zone-gap", f"No zone covers {run:g} m to {z.start_m:g} m "
                                 f"along {fence.name}.", (fence.name,)))  # fmt: skip
        elif z.start_m < run - EPS:
            found.append(Problem("zone-overlap", f"Zone {z.number} starts at {z.start_m:g} m, "
                                 f"inside the zone before it.", (z.number,)))  # fmt: skip
        run = max(run, z.end_m)
        k = detection_kind(z.kind)
        if z.length_m > k.max_zone_m + EPS:
            found.append(Problem("zone-length", f"Zone {z.number} is {z.length_m:g} m; a "
                                 f"{k.name.lower()} zone is up to {k.max_zone_m:g} m.",
                                 (z.number,), "warning", k.source))  # fmt: skip
    if run < total - EPS:
        found.append(Problem("zone-gap", f"No zone covers {run:g} m to {total:g} m along "
                             f"{fence.name}.", (fence.name,)))  # fmt: skip
    for g in gates:
        lo, hi = g.at_m - g.width_m / 2, g.at_m + g.width_m / 2
        hit = sorted(z.number for z in zones if z.start_m < hi - EPS and z.end_m > lo + EPS)
        if len(hit) > 1:
            found.append(Problem("gate-zones", f"{g.name} spans zones "
                                 f"{', '.join(map(str, hit[:-1]))} and {hit[-1]}; put a gate "
                                 "in one zone, or give it its own.", (g.name,)))  # fmt: skip
    if required:
        need = rating(required)
        rated = [(g.name, g.rating) for g in gates] + [(b.name, b.rating) for b in barriers]
        for name, given in rated:
            got = rating(given) if given else None
            if got is None or not got.meets(need):
                said = (
                    "unrated"
                    if got is None
                    else (f"rated {got}" + (f" ({given})" if given != str(got) else ""))
                )
                found.append(Problem("rating", f"{name} is {said}; the site needs {need}.",
                                     (name,), "error",
                                     _table("vehicle")[need.vehicle]["source"]))  # fmt: skip
    if building and standoff_m > 0:
        outline = _closed(building, True)
        for b in barriers:
            d = _between(list(b.points), outline)
            if d < standoff_m - EPS:
                msg = f"{b.name} is {d:g} m from the building; the standoff is {standoff_m:g} m."
                found.append(Problem("standoff", msg, (b.name,), "error"))
    if obstacles and fence.closed:
        widths = {"inside": clear_inside_m, "outside": clear_outside_m}
        for side, w in widths.items():
            if w is None:
                widths[side] = _table("clear_zone")[side]["width_m"]
        for p in obstacles:
            side = "inside" if inside(p, fence.points) else "outside"
            d = distance_m(p, fence.line)
            w = widths[side]
            if w is not None and d < w - EPS:
                where = f"{p[0]:g}, {p[1]:g}"
                msg = f"({where}) stands {d:g} m {side} the fence, in the {w:g} m clear zone."
                src = _table("clear_zone")[side]["source"]
                found.append(Problem("clear-zone", msg, (where,), "warning", src))
    return found


INK, PAPER, MUTED, CLEAR = "#1a1a1a", "#ffffff", "#6b7280", "#eef2f6"
ZONE_COLORS = ("#2b6cb0", "#63b3ed")  # alternate along the fence, so each zone reads
GATE, BARRIER, _STANDOFF = "#c05621", "#1a1a1a", "#c53030"


def _mm(points) -> tuple[tuple[float, float], ...]:
    return tuple((x * 1000, y * 1000) for x, y in points)


def perimeter_plan(
    fence: Fence,
    zones: list[DetectionZone] | tuple[DetectionZone, ...],
    *,
    gates: list[Gate] | tuple[Gate, ...] = (),
    barriers: list[Barrier] | tuple[Barrier, ...] = (),
    building: list[Point] | tuple[Point, ...] = (),
    standoff_m: float = 0.0,
    clear_inside_m: float | None = None,
    clear_outside_m: float | None = None,
    bollard_spacing_m: float = 1.5,
    title: str = "",
) -> Drawing:
    """A site plan of the perimeter: the clear zones beside a closed fence (shaded), the
    detection zones along it in alternating colors, each numbered outside the fence, the gates
    and barriers (bollards every ``bollard_spacing_m``) labeled with their ratings, and the
    building with its standoff line. Site coordinates are in m; the drawing is in mm."""
    d = Drawing(units="mm", title=title or f"{fence.name}: perimeter plan",
                layers=standard_layers("spaces", "security", "labels"))  # fmt: skip
    xs = [x for x, _ in fence.points]
    ys = [y for _, y in fence.points]
    font = max(max(xs) - min(xs), max(ys) - min(ys)) * 1000 / 70
    layer = "security/perimeter"
    if fence.closed:
        inner, outer = clear_zones(fence, inside_m=clear_inside_m, outside_m=clear_outside_m)
        same = signed_area(outer) * signed_area(inner) > 0
        inner_back = inner[::-1] if same else list(inner)  # wound the other way, it is a hole
        band = [*outer, outer[0], *inner_back, inner_back[0]]
        d.add(Polygon(_mm(band), fill=CLEAR, stroke="", layer=layer, title="Clear zone"))
        for edge in (outer, inner):
            d.add(Polygon(_mm(edge), fill="", stroke=MUTED, width=font / 12, dash=True,
                          layer=layer))  # fmt: skip
    if building:
        d.add(Polygon(_mm(building), fill="#d1d5db", stroke=INK, width=font / 6, layer="spaces"))
        bx = [x for x, _ in building]
        by = [y for _, y in building]
        d.add(Text(sum(bx) / len(bx) * 1000, sum(by) / len(by) * 1000, "Building", font,
                   layer="labels"))  # fmt: skip
        if standoff_m > 0:
            ring = offset_curve(list(building), standoff_m, closed=True)
            d.add(Polygon(_mm(ring), fill="", stroke=_STANDOFF, width=font / 8, dash=True,
                          layer=layer, title=f"Standoff {standoff_m:g} m"))  # fmt: skip
            top = min(ring, key=lambda p: (p[1], p[0]))
            d.add(Text(top[0] * 1000, top[1] * 1000 - font * 0.8,
                       f"Standoff {standoff_m:g} m", font * 0.8, color=_STANDOFF,
                       anchor="start", halo=PAPER, layer="labels"))  # fmt: skip
    line = fence.line
    for i, z in enumerate(sorted(zones, key=lambda z: z.start_m)):
        part = line_substring(line, z.start_m, z.end_m)
        d.add(Polyline(_mm(part), stroke=ZONE_COLORS[i % 2], width=font / 3, layer=layer,
                       title=f"Zone {z.number}: {detection_kind(z.kind).name}, "
                       f"{z.length_m:g} m"))  # fmt: skip
        (mx, my), angle = point_along(line, (z.start_m + z.end_m) / 2)
        nx, ny = -math.sin(math.radians(angle)), math.cos(math.radians(angle))
        off = font * 1.6 / 1000
        if fence.closed and inside((mx + nx * off, my + ny * off), fence.points):
            nx, ny = -nx, -ny
        d.add(Text((mx + nx * off) * 1000, (my + ny * off) * 1000, f"Z{z.number}", font,
                   color=ZONE_COLORS[0], halo=PAPER, layer="labels"))  # fmt: skip
    for g in gates:
        part = line_substring(line, g.at_m - g.width_m / 2, g.at_m + g.width_m / 2)
        d.add(Polyline(_mm(part), stroke=PAPER, width=font / 2.5, layer=layer))
        d.add(Polyline(_mm(part), stroke=GATE, width=font / 6, layer=layer, title=g.name))
        for end in (part[0], part[-1]):
            d.add(Circle(end[0] * 1000, end[1] * 1000, font / 4, fill=GATE, layer=layer))
        (gx, gy), angle = point_along(line, g.at_m)
        nx, ny = -math.sin(math.radians(angle)), math.cos(math.radians(angle))
        off = font * 1.6 / 1000
        if not (fence.closed and inside((gx + nx * off, gy + ny * off), fence.points)):
            nx, ny = -nx, -ny  # the gate's label goes inside, clear of the zone numbers
        label = g.name + (f"\n{g.rating}" if g.rating else "")
        d.add(Text((gx + nx * off) * 1000, (gy + ny * off) * 1000, label, font * 0.8,
                   color=GATE, halo=PAPER, layer="labels"))  # fmt: skip
    for b in barriers:
        pts = list(b.points)
        d.add(Polyline(_mm(pts), stroke=BARRIER, width=font / 12, dash=True, layer=layer))
        n = max(1, int(line_length(pts) // bollard_spacing_m))
        for k in range(n + 1):
            (x, y), _ = point_along(pts, line_length(pts) * k / n)
            d.add(Circle(x * 1000, y * 1000, font / 4, fill=BARRIER, layer=layer,
                         title=b.name))  # fmt: skip
        r = rating(b.rating)
        name = f"{b.name}, {r}" + (f" ({b.rating})" if b.rating != str(r) else "")
        (sx, sy), _ = point_along(pts, line_length(pts) / 2)
        d.add(Text(sx * 1000, sy * 1000 - font * 1.2, name, font * 0.8, halo=PAPER,
                   layer="labels"))  # fmt: skip
    return d.fit(font * 3)
