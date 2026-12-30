"""Racking that stands on the floor and carries every tray over a pod, as warehouse racking does.

A ``Racking`` is a grid of square steel posts over the cabinets, joined at each level by beams both
ways. Nothing hangs from the building. Trays and aisle containment are ``Carried``: lines of load at
a height, which rest on the beams they cross. ``analyze_racking`` puts all of it on and checks every
beam and post:

>>> r = Racking("Pod 1", xs_mm=(0, 2400, 4800), ys_mm=(0, 1200, 2400), levels_mm=(2700, 3100))
>>> trays = [Carried(f"Tray {n}", (0, y), (4800, y), z, kg_per_m=112, width_mm=610)
...          for n, (y, z) in enumerate([(600, 2700), (1800, 2700), (600, 3100)], 1)]
>>> result = analyze_racking(r, trays)
>>> result.problems
()
>>> max(result.posts, key=lambda p: p.down_kg).down_kg
647.4

Diagonal braces would shut the aisles and the cabinets' doors, so there are none: the joints of
beams and posts are rigid, and the frame stands sideways by bending. Each line of posts is solved as
a plane frame with pinned feet, under the load and a sideways push of 2 % of what that line carries.
Posts are checked in compression and bending together, by the direct analysis method of
ANSI/AISC 360 (Chapter C): the frame is solved again with four fifths of its stiffness, and with the
bending its own load adds when it leans, so a frame whose beams are too slight to hold its posts up
is found out. A post is then as long as its story. How far it sways has the lean in it too.

A plainly welded joint gives way in the post's wall long before the beam does, so the moment at a
beam's end is held to that (``allowable_joint_n_m``). A joint with plates or stiffeners may hold
more: ``RackingResult.joint_moment_n_m`` is what it has to take.

Not checked, and for the structural engineer: earthquakes, the design of the joints and base plates,
the slab or raised floor under ``PostLoad``, and which storage rack or building code applies.
``RackingResult.unchecked`` has the list. The section data and factors
are in ``data/racking.toml`` and need validation (pending).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from typing import Any, Literal

from .._frozen import read_only
from ..data import by_slug
from ..errors import pick
from ..parts.assembly import Line, PartType
from ..precision import within
from ..problems import Problem
from ..units import in2_to_mm2, in_to_mm, lb_per_ft_to_kg_per_m, psi_to_mpa
from .checks import Check, Rating, _beam, _solve, most_mm
from .strut import G_N_PER_KG, SupportError

__all__ = ["NOT_CHECKED", "Tube", "tubes", "tube", "rule", "allowable_compression_kg", "Joist",
           "Racking", "Carried", "Resting", "PostLoad", "RackingResult",
           "analyze_racking", "allowable_joint_n_m", "joint_notes", "lightest"]  # fmt: skip

POST_KIND = "racking-post"  # the kind of ``spaces.floor.Keepout`` a post of a racking is
_ON_MM = 1.0  # a load this near a level rests on it
_SEAT_MM = 150.0  # how far past the last beam a load may reach
_NARROW = 0.85  # a beam this much of its post's width or less bends the post's wall
Point = tuple[float, float]

NOT_CHECKED = (
    "earthquakes",
    "the design of the joints between beams and posts, which are taken as fully rigid",
    "base plates and floor anchors",
    "the slab or raised floor under the posts",
    "a person standing on a beam, or a knock on a post",
)
"""What no check of a racking covers, for the structural engineer."""


@dataclass(frozen=True, slots=True)
class Tube:
    """A square steel tube: its side and wall, weight, and section."""

    slug: str
    name: str
    side_mm: float
    wall_mm: float
    weight_kg_per_m: float
    area_mm2: float
    inertia_mm4: float
    gyration_mm: float
    plastic_mm3: float
    source: str

    @property
    def moment_n_m(self) -> float:
        """Its allowable bending moment."""
        return _yield_mpa() * self.plastic_mm3 / rule("safety-factor") / 1000


@cache
@read_only
def tubes() -> dict[str, Tube]:
    """Every tube, by slug, lightest first."""
    found = [
        Tube(s, r["name"], round(in_to_mm(r["side_in"]), 1), round(in_to_mm(r["wall_in"]), 2),
             round(lb_per_ft_to_kg_per_m(r["weight_lb_per_ft"]), 2),
             round(in2_to_mm2(r["area_in2"]), 1), round(r["inertia_in4"] * in_to_mm(1) ** 4),
             round(in_to_mm(r["gyration_in"]), 2),
             round(r["plastic_modulus_in3"] * in_to_mm(1) ** 3), r["source"])
        for s, r in by_slug("racking", "tube").items()
    ]  # fmt: skip
    return {t.slug: t for t in sorted(found, key=lambda t: t.weight_kg_per_m)}


def tube(slug: str) -> Tube:
    """The tube with this slug, such as ``hss-4x4x1/4``."""
    if slug not in tubes():
        raise SupportError(f"No tube {slug!r}: use one of {', '.join(tubes())}.")
    return tubes()[slug]


def rule(slug: str) -> float:
    """A factor the checks use, from ``data/racking.toml``."""
    return pick(by_slug("racking", "rule"), slug, "racking rule")["value"]


def allowable_joint_n_m(post: str | Tube, beam: str | Tube, post_used_ratio: float = 0.0) -> float:
    """The most moment a beam's end may put on a post it is plainly welded to, with nothing to
    stiffen the post's wall, by ANSI/AISC 360 Chapter K. It is often far under the beam's own
    strength: a beam narrower than the post bends the post's wall in and out, and one as wide
    crushes its side walls. A post in the middle of a frame has a beam on either side, so it is
    taken as a cross joint.

    Parameters
    ----------
    post, beam
        The tubes, or their slugs.
    post_used_ratio
        The post's own stress over the most it is allowed, from 0; past about half it leaves less
        for the joint.

    Returns
    -------
    float
        The moment, no more than the beam itself may take.

    >>> allowable_joint_n_m("hss-4x4x3/16", "hss-3x3x3/16"), round(tube("hss-3x3x3/16").moment_n_m)
    (2413.2, 6131)
    >>> allowable_joint_n_m("hss-4x4x3/8", "hss-3x3x3/16")
    6131.0
    """
    post, beam = (tube(t) if isinstance(t, str) else t for t in (post, beam))
    fy, t, high = _yield_mpa(), post.wall_mm, beam.side_mm
    share = beam.side_mm / post.side_mm  # the beam's width, and its depth, over the post's width
    if share > 1:
        raise SupportError(f"{beam.name} is wider than {post.name}.")
    most = [beam.moment_n_m * 1000]
    if share <= _NARROW:
        left = min(1.3 - 0.4 * post_used_ratio / share, 1.0)
        bends = 1 / (2 * share) + 2 / math.sqrt(1 - share) + share / (1 - share)
        most.append(max(left, 0.0) * fy * t**2 * high * bends / rule("joint-safety-factor"))
    else:
        most.append(0.5 * 0.8 * fy * t * (high + 5 * t) ** 2 / rule("joint-safety-factor"))
        works = min(10 / (post.side_mm / t) * t / beam.wall_mm, 1.0)  # of the beam's flange
        plastic = beam.plastic_mm3 - (1 - works) * beam.side_mm * high * beam.wall_mm
        most.append(fy * plastic / rule("beam-end-safety-factor"))
    return round(min(most) / 1000, 1)


def _yield_mpa() -> float:
    return psi_to_mpa(by_slug("racking", "steel")["a500-b"]["yield_psi"])


def _modulus_mpa() -> float:
    return psi_to_mpa(by_slug("racking", "steel")["a500-b"]["modulus_psi"])


def _euler_mpa(t: Tube, length_mm: float) -> float:
    return math.pi**2 * _modulus_mpa() / (length_mm / t.gyration_mm) ** 2


def allowable_compression_kg(t: str | Tube, length_mm: float) -> float:
    """The most a tube carries end on, for an effective length (its height times a length factor),
    by ANSI/AISC 360 Section E3; 0 past the slenderness limit.

    >>> allowable_compression_kg("hss-4x4x1/4", 3000)
    28052.1
    """
    t = tube(t) if isinstance(t, str) else t
    if length_mm / t.gyration_mm > rule("slenderness-limit"):
        return 0.0
    fy, fe = _yield_mpa(), _euler_mpa(t, length_mm)
    stress = 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe
    return round(stress * t.area_mm2 / rule("safety-factor") / G_N_PER_KG, 1)


@dataclass(frozen=True, slots=True)
class Joist:
    """A piece between two beams, along x or y from ``start`` to ``end``, for what spans less than a
    bay: trays of wire basket need a support about every 1.5 m. It is the beams' tube, level with
    them, held at each end in a hung seat that doesn't keep it from turning."""

    start: Point
    end: Point

    def __post_init__(self):
        if not (self.start[0] < self.end[0]) ^ (self.start[1] < self.end[1]) or (
            self.start[0] > self.end[0] or self.start[1] > self.end[1]):  # fmt: skip
            raise SupportError("A joist runs along x or y, toward the higher number.")

    @property
    def axis(self) -> int:
        """The way it runs: 0 for x, 1 for y."""
        return 0 if self.start[1] == self.end[1] else 1

    @property
    def at_mm(self) -> float:
        """Where its line is, across the way it runs."""
        return self.start[1 - self.axis]

    @property
    def span_mm(self) -> float:
        """How far it spans."""
        return self.end[self.axis] - self.start[self.axis]


@dataclass(frozen=True, slots=True)
class Racking:
    """Posts where the lines ``xs_mm`` and ``ys_mm`` cross in plan, but for those ``without``,
    joined both ways by beams whose tops are at ``levels_mm``. ``post`` and ``beam`` are tubes.
    ``joists`` lie between the beams at every level. A pair of posts in ``broken`` has no beam
    between them: a column of the building stands there. A post left with no beam along one way
    leans on those the other way. Under a raised floor its posts go through to the ``"slab"``; where
    a site doesn't allow that, ``footing`` is ``"panels"`` and they stand on the floor's panels.
    ``plate_mm`` is the size of each base plate along x and along y; with none chosen, a square one
    twice as wide as the post is drawn."""

    name: str
    xs_mm: tuple[float, ...]
    ys_mm: tuple[float, ...]
    levels_mm: tuple[float, ...]
    post: str = "hss-4x4x1/4"
    beam: str = "hss-3x3x3/16"
    without: tuple[Point, ...] = ()
    joists: tuple[Joist, ...] = ()
    broken: tuple[tuple[Point, Point], ...] = ()
    footing: Literal["slab", "panels"] = "slab"
    plate_mm: tuple[float, float] | None = None
    kind: str = field(default="racking", init=False)

    def __post_init__(self):
        tube(self.post), tube(self.beam)
        if self.footing not in ("slab", "panels"):
            raise SupportError(f"{self.name}: posts stand on the slab or the panels, not "
                               f"“{self.footing}”.")  # fmt: skip
        if self.plate_mm and min(self.plate_mm) < tube(self.post).side_mm - 0.1:
            raise SupportError(f"{self.name}: its base plate, {self.plate_mm[0]:g} by "
                               f"{self.plate_mm[1]:g} mm, is smaller than its post.")  # fmt: skip
        for what, vs in (("xs_mm", self.xs_mm), ("ys_mm", self.ys_mm)):
            if len(vs) < 2 or any(b <= a for a, b in pairwise(vs)):
                raise SupportError(f"{self.name}: {what} needs two or more places, in order.")
        if not self.levels_mm or any(b <= a for a, b in pairwise((0, *self.levels_mm))):
            raise SupportError(f"{self.name}: levels_mm needs heights above the floor, in order.")
        there = {(x, y) for x in self.xs_mm for y in self.ys_mm}
        if set(self.without) - there:
            raise SupportError(f"{self.name}: a post left out is not on the grid.")
        for axis in (0, 1):
            for _, posts in self._lines(axis):
                if len(posts) < 2:
                    raise SupportError(f"{self.name}: a line of posts needs at least two.")
        pairs = {(a, b) for a, b in self._pairs()}
        if set(self.broken) - pairs:
            raise SupportError(f"{self.name}: a broken beam is not between two posts in a row.")
        for axis in (0, 1):
            if not self._runs(axis):
                raise SupportError(f"{self.name}: it has no beam along {'xy'[axis]}.")
        for j in self.joists:
            lines = self._runs(1 - j.axis)
            for end in (j.start, j.end):
                if not any(v == end[j.axis] and posts[0] < j.at_mm < posts[-1]
                           for v, posts in lines):  # fmt: skip
                    raise SupportError(f"{self.name}: a joist ends at {end[0]:g}, {end[1]:g}, "
                                       "where there is no beam.")  # fmt: skip

    @property
    def posts(self) -> list[Point]:
        """Where its posts stand."""
        gone = set(self.without)
        return [(x, y) for x in self.xs_mm for y in self.ys_mm if (x, y) not in gone]

    @property
    def plate(self) -> tuple[float, float]:
        """A base plate's size along x and along y: ``plate_mm``, or a square one twice as wide as
        the post where none is chosen."""
        side = 2 * tube(self.post).side_mm
        return self.plate_mm or (side, side)

    @property
    def crowded(self) -> int:
        """How many posts have beams on all four sides at one height."""
        sides = Counter(p for a, b in self._pairs() if (a, b) not in set(self.broken)
                        for p in (a, b))  # fmt: skip
        return sum(n == 4 for n in sides.values())

    def label(self, post: Point) -> str:
        """A post's name: its place along x and along y on the grid, both from 1.

        >>> Racking("Pod 1", (0, 2400), (0, 1200), (2700,)).label((2400, 0))
        'Pod 1 post 2-1'
        """
        return f"{self.name} post {self.xs_mm.index(post[0]) + 1}-{self.ys_mm.index(post[1]) + 1}"

    @property
    def box_mm(self) -> tuple[float, float, float, float]:
        """The box around its posts in plan."""
        half = tube(self.post).side_mm / 2
        return (self.xs_mm[0] - half, self.ys_mm[0] - half,
                self.xs_mm[-1] + half, self.ys_mm[-1] + half)  # fmt: skip

    def level_under(self, z_mm: float) -> int | None:
        """The level whose beams something at this height rests on; None between levels."""
        return next((i for i, z in enumerate(self.levels_mm) if abs(z - z_mm) <= _ON_MM), None)

    def crossed(self, start: Point, end: Point, width_mm: float) -> list[float]:
        """Where the beams across a straight run are, along it: those that reach under both its
        sides. Empty for a run that is not along x or y."""
        if (start[0] == end[0]) == (start[1] == end[1]):
            return []
        along = 0 if start[1] == end[1] else 1
        a, b = sorted((start[along], end[along]))
        return [v for v in self.across(1 - along, start[1 - along], width_mm)
                if a - _ON_MM <= v <= b + _ON_MM]  # fmt: skip

    def across(self, axis: int, at_mm: float, width_mm: float) -> list[float]:
        """Where the beams and joists that run along x (``axis`` 0) or y (1) are: those that reach
        under all of something ``width_mm`` wide around ``at_mm``."""
        pieces = [(v, posts[0], posts[-1]) for v, posts in self._runs(axis)]
        pieces += [(j.at_mm, j.start[axis], j.end[axis]) for j in self.joists if j.axis == axis]
        return sorted({v for v, lo, hi in pieces if lo - _ON_MM <= at_mm - width_mm / 2
                       and at_mm + width_mm / 2 <= hi + _ON_MM})  # fmt: skip

    @property
    def clear_mm(self) -> float:
        """The height clear under its lowest beams."""
        return self.levels_mm[0] - tube(self.beam).side_mm

    def _lines(self, axis: int) -> list[tuple[float, list[float]]]:
        """The lines of posts along x (``axis`` 0) or y (1): where each line is, and its posts."""
        at = self.ys_mm if axis == 0 else self.xs_mm
        return [(v, [p[axis] for p in self.posts if p[1 - axis] == v]) for v in at]

    @property
    def beams(self) -> list[tuple[Point, Point, float]]:
        """Its beams, each from post to post with the height of its top."""
        gone = set(self.broken)
        return [(a, b, z) for a, b in self._pairs() if (a, b) not in gone for z in self.levels_mm]

    def _pairs(self) -> list[tuple[Point, Point]]:
        """Each two posts next to each other in a line."""
        out = []
        for axis in (0, 1):
            for v, posts in self._lines(axis):
                out += [((a, v), (b, v)) if axis == 0 else ((v, a), (v, b))
                        for a, b in pairwise(posts)]  # fmt: skip
        return out

    def _runs(self, axis: int) -> list[tuple[float, list[float]]]:
        """The lines of posts along x or y, cut where a beam is left out: those with a beam."""
        gone = set(self.broken)
        out = []
        for v, posts in self._lines(axis):
            run = posts[:1]
            for a, b in pairwise(posts):
                if (((a, v), (b, v)) if axis == 0 else ((v, a), (v, b))) in gone:
                    out.append((v, run))
                    run = []
                run.append(b)
            out.append((v, run))
        return [(v, run) for v, run in out if len(run) > 1]

    @property
    def pieces(self) -> list[tuple[Point, Point, float]]:
        """Its beams, then its joists at each level, as ``beams`` has them."""
        return [*self.beams, *((j.start, j.end, z) for j in self.joists for z in self.levels_mm)]

    @property
    def weight_kg(self) -> float:
        """The weight of its posts, beams and joists."""
        return round(sum(q * w for q, w in self._steel()), 1)

    def _steel(self) -> list[tuple[float, float]]:
        post, beam = tube(self.post), tube(self.beam)
        lengths = sum(math.dist(a, b) - post.side_mm for a, b, _ in self.beams) / 1000
        lengths += sum(mm * n for mm, n in self._joist_cuts().items()) / 1000
        return [(len(self.posts) * self.levels_mm[-1] / 1000, post.weight_kg_per_m),
                (lengths, beam.weight_kg_per_m)]  # fmt: skip

    def _joist_cuts(self) -> Counter[int]:
        """How many joists of each length to cut."""
        side = tube(self.beam).side_mm
        return Counter(round(j.span_mm - side) for j in self.joists for _ in self.levels_mm)

    def parts(self) -> tuple[Line, ...]:
        """Its posts and beams by length (joists count as beams), base plates, joints and floor
        anchors, for ``parts.assembly.bom``. Four anchors a base plate is typical (needs validation,
        pending). Bolts, end plates and shims are not in it."""
        out = []
        for t, role, (length, _) in zip((tube(self.post), tube(self.beam)), ("post", "beam"),
                                        self._steel(), strict=True):  # fmt: skip
            out.append(Line(PartType(f"generic:{t.slug.replace('/', '-')}-{role}",
                                     f"{t.name}, {role}", role, "element", "m", source=t.source),
                            round(length, 3)))  # fmt: skip
        n = len(self.posts)
        size = f", {self.plate[0]:g} x {self.plate[1]:g} mm" if self.plate_mm else ""
        out.append(Line(PartType("generic:racking-base-plate",
                                 f"Base plate for a racking post{size}", "base-plate",
                                 "accessory"), n))  # fmt: skip
        out.append(Line(PartType("generic:racking-beam-joint", "Rigid beam to post joint",
                                 "beam-joint", "accessory"), 2 * len(self.beams)))  # fmt: skip
        if self.joists:
            out.append(Line(PartType("generic:racking-joist-seat",
                                     "Hung seat for the end of a joist", "joist-seat",
                                     "accessory"),
                            2 * len(self.joists) * len(self.levels_mm)))  # fmt: skip
        out.append(Line(PartType("generic:racking-floor-anchor", "Floor anchor for a base plate",
                                 "floor-anchor", "hardware"), 4 * n))  # fmt: skip
        return tuple(out)

    def cut_list(self) -> list[tuple[int, str, int]]:
        """What to cut: (quantity, part, length in mm), posts first, then beams and joists, the
        longest of each first. Beams are from post face to post face and posts from the floor to
        the top of their highest beam, before any end plate or base plate (``joint_notes``). Over a
        raised floor use ``pathways.racking.cut_list``, which measures from the slab."""
        post, beam = tube(self.post), tube(self.beam)
        cuts = Counter(round(math.dist(a, b) - post.side_mm) for a, b, _ in self.beams)
        return [(len(self.posts), f"{post.name}, post", round(self.levels_mm[-1])),
                *((n, f"{beam.name}, {what}", mm)
                  for what, of in (("beam", cuts), ("joist", self._joist_cuts()))
                  for mm, n in sorted(of.items(), reverse=True))]  # fmt: skip


def joint_notes(rackings: Iterable[Racking]) -> tuple[str, ...]:
    """What the lengths and parts of some rackings leave to whoever draws their joints.

    >>> for note in joint_notes([Racking("Pod 1", (0, 2400), (0, 1200), (2700,))]):
    ...     print(note)
    Lengths are from face to face: take off what end plates, base plates and leveling need.
    """
    some = list(rackings)
    out = ["Lengths are from face to face: take off what end plates, base plates and leveling "
           "need."]  # fmt: skip
    if any(tube(r.beam).side_mm >= tube(r.post).side_mm - 0.1 for r in some):
        out.append("The beams are as wide as the posts, so there is no room for bolts beside a "
                   "beam: weld them in the shop, or choose a wider post.")  # fmt: skip
    if full := sum(r.crowded for r in some):
        out.append(f"Four beams meet at one height at {full} of {sum(len(r.posts) for r in some)} "
                   "posts: that joint has to be drawn.")  # fmt: skip
    if any(r.joists for r in some):
        out.append("The joists are level with the beams, so each end needs a hung seat or has to "
                   "be cut to fit.")  # fmt: skip
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Carried:
    """Something in a straight line on the racking, along x or y: a tray, or the roof of an aisle's
    containment. ``z_mm`` is its underside; it rests on that level, or hangs from the next one
    above. ``kg_per_m`` is all its load, for a tray its full rated load and its own weight.
    ``span_mm`` is the farthest apart its supports may be."""

    name: str
    start: Point
    end: Point
    z_mm: float
    kg_per_m: float
    width_mm: float
    span_mm: float | None = None

    def __post_init__(self):
        if (self.start[0] == self.end[0]) == (self.start[1] == self.end[1]):
            raise SupportError(f"{self.name}: a load on racking runs straight along x or y.")
        if self.kg_per_m < 0 or self.width_mm <= 0:
            raise SupportError(f"{self.name}: give a load of 0 or more and a width.")


@dataclass(frozen=True, slots=True)
class Resting:
    """A load of ``kg`` on one beam, spread over ``width_mm`` of it around ``at``. The beam runs
    along x (``axis`` 0) or y (1) through ``at``, at the level ``z_mm`` or the next one above."""

    name: str
    at: Point
    axis: int
    z_mm: float
    width_mm: float
    kg: float

    def __post_init__(self):
        if self.axis not in (0, 1) or self.kg < 0 or self.width_mm <= 0:
            raise SupportError(f"{self.name}: give an axis of 0 or 1, a load and a width.")


@dataclass(frozen=True, slots=True)
class PostLoad:
    """What one post puts on the floor: straight down, and sideways under the 2 % push."""

    x_mm: float
    y_mm: float
    down_kg: float
    sideways_kg: float


@dataclass(frozen=True, slots=True)
class RackingResult:
    """The racking worked out: the hardest-worked ``checks`` of each kind, the load under every
    post, the most moment a beam's joint takes, the problems, and what was left ``unchecked``. No
    problems doesn't mean that it is safe to build: that is the structural engineer's to say.
    ``ratings`` has the load each tray in a layout counted at (``pathways.racking``)."""

    racking: str
    checks: tuple[Check, ...]
    posts: tuple[PostLoad, ...]
    joint_moment_n_m: float
    problems: tuple[Problem, ...]
    unchecked: tuple[str, ...] = NOT_CHECKED
    ratings: tuple[Rating, ...] = ()


Spread = tuple[float, float, float]  # start, end, N per mm


def analyze_racking(racking: Racking, carried: Iterable[Carried | Resting]) -> RackingResult:
    """The racking under everything it carries, its own weight included.

    Parameters
    ----------
    racking
        The racking.
    carried
        The trays, containment and anything else on it: whole lines, or loads on single beams.

    Returns
    -------
    RackingResult
        The checks, the load of each post on the floor, and the problems.
    """
    problems: list[Problem] = []
    beam, post = tube(racking.beam), tube(racking.post)
    own = beam.weight_kg_per_m / 1000 * G_N_PER_KG
    # (axis, line, its first post, level) -> the loads on that run of beams, along the axis
    # and, until ``_joists`` passes them on, (joist, level) -> the loads on it
    loads: dict[Any, list[Spread]] = {}
    for c in carried:
        if isinstance(c, Resting):
            _rest(racking, c, loads, problems)
        else:
            _put(racking, c, loads, problems)
    checks: list[Check] = []
    _joists(racking, loads, checks)
    down: dict[Point, float] = dict.fromkeys(
        racking.posts, post.weight_kg_per_m / 1000 * racking.levels_mm[-1] * G_N_PER_KG
    )
    rows = range(len(racking.levels_mm))
    frames: dict[Any, tuple[list[float], list[list[Spread]], list[Point]]] = {}
    for axis in (0, 1):
        for at, posts in racking._runs(axis):
            on = [[(posts[0], posts[-1], own), *loads.get((axis, at, posts[0], i), ())]
                  for i in rows]  # fmt: skip
            spots = [(v, at) if axis == 0 else (at, v) for v in posts]
            frames[axis, at, posts[0]] = (posts, on, spots)
            _check_beams(racking, axis, at, posts, on, checks)
    # What each post carries, story by story, standing still: from the beams of both its frames.
    stories = [(p, i) for p in racking.posts for i in rows]
    still = {k: _frame(posts, racking.levels_mm, on, [0.0] * len(rows), post, beam)
             for k, (posts, on, _) in frames.items()}  # fmt: skip
    weight = dict.fromkeys(stories, 0.0)
    for k, (_, _, spots) in frames.items():
        for j, p in enumerate(spots):
            down[p] += still[k].thrust_n[j][0]
            for i in rows:
                weight[p, i] += still[k].thrust_n[j][i]
    # Each line of posts is pushed by its share of what stands on it: nothing joins the lines to
    # pass a push from one to the next.
    push = rule("sideways-share")
    pushes = {}
    for axis in (0, 1):
        here = {k: spots for k, (_, _, spots) in frames.items() if k[0] == axis}
        framed = {p for spots in here.values() for p in spots}
        added = {(p, i): n - weight.get((p, i + 1), 0.0) for (p, i), n in weight.items()}
        # A post with no beam this way leans on the others, which then hold its load too.
        more = [sum(added[p, i] for p in racking.posts) / sum(added[p, i] for p in framed)
                for i in rows]  # fmt: skip
        for k, spots in here.items():
            pushes[k] = [push * more[i] * sum(added[p, i] for p in spots) for i in rows]
    # Each post's bending about its two axes, story by story, under the load and the push.
    bends = {k: [[0.0, 0.0], [0.0, 0.0]] for k in stories}
    thrust = dict.fromkeys(stories, 0.0)
    shear = dict.fromkeys(racking.posts, 0.0)
    sway = joint = 0.0
    for k, (posts, on, spots) in frames.items():
        pushed = [_frame(posts, racking.levels_mm, on, [w * way for w in pushes[k]], post, beam)
                  for way in (1, -1)]  # fmt: skip
        sway = max(sway, *(abs(f.sway_mm) for f in pushed))
        joint = max(joint, *(f.joint_nmm for f in (still[k], *pushed)))
        for j, p in enumerate(spots):
            shear[p] = max(shear[p], *(abs(f.shear_n[j]) for f in pushed))
            for i in rows:
                thrust[p, i] += max(f.thrust_n[j][i] for f in pushed)
    # Again, leaning under its own load: what each post carries from both its frames is known now.
    steady, leaning = True, joint
    for axis in (0, 1):
        framed = {p for k, (_, _, spots) in frames.items() if k[0] == axis for p in spots}
        more = [sum(thrust[p, i] for p in racking.posts) / sum(thrust[p, i] for p in framed)
                for i in rows]  # fmt: skip
        for k, (posts, on, spots) in frames.items():
            if k[0] != axis:
                continue
            lean = [[thrust[p, i] * more[i] for i in rows] for p in spots]
            found = [_frame(posts, racking.levels_mm, on, [w * way for w in pushes[k]], post, beam,
                            lean) for way in (0, 1, -1)]  # fmt: skip
            steady &= found[0].steady
            leaning = max(leaning, *(f.joint_nmm for f in found))
            for j, p in enumerate(spots):
                for i in rows:
                    bends[p, i][axis] = [found[0].moment_nmm[j][i],
                                         max(f.moment_nmm[j][i] for f in found[1:])]  # fmt: skip
            if steady:  # how far it moves is at the load it has, with all its stiffness
                leant = [_frame(posts, racking.levels_mm, on, [w * way for w in pushes[k]], post,
                                beam, lean, as_built=True) for way in (1, -1)]  # fmt: skip
                sway = max(sway, *(abs(f.sway_mm) for f in leant))
    if steady:
        checks.append(_check_posts(racking, bends, thrust, problems))
    else:
        problems.append(Problem("racking-post", f"{racking.name}: it would fall sideways under its "
                                "load. Use larger tubes.", (racking.name,), "error",
                                _SOURCE))  # fmt: skip
    height = racking.levels_mm[-1]
    checks.append(Check(racking.name, "sway", round(sway, 1),
                        round(height / rule("sway-ratio"), 1), "mm"))  # fmt: skip
    if steady:
        joint = leaning
    used = _post_stress(racking, bends, thrust) if steady else 1.0
    checks.append(Check(racking.name, "joint", round(joint / 1000, 1),
                        allowable_joint_n_m(post, beam, used), "N·m"))  # fmt: skip
    for k in checks:
        if not within(k.value, k.limit):
            problems.append(Problem(_KIND[k.kind], f"{k.part}: {_SAYS[k.kind]} {k.value:g} "
                                    f"{k.unit}, over its {k.limit:g} {k.unit}.", (k.part,),
                                    "error", _SOURCE))  # fmt: skip
    out = tuple(
        PostLoad(x, y, round(n / G_N_PER_KG, 1), round(shear[x, y] / G_N_PER_KG, 1))
        for (x, y), n in down.items()
    )
    return RackingResult(racking.name, tuple(checks), out, round(joint / 1000, 1),
                         tuple(problems))  # fmt: skip


_SOURCE = "data/racking.toml: ANSI/AISC 360 and our own limits (needs validation, pending)"
_KIND = {"bending": "racking-beam", "sag": "racking-sag", "post": "racking-post",
         "sway": "racking-sway", "joint": "racking-joint"}  # fmt: skip
_SAYS = {"bending": "a beam bends to", "sag": "a beam sags", "post": "a post is used to",
         "sway": "it moves sideways", "joint": "a beam welded to a post puts on it"}  # fmt: skip


def _level(racking: Racking, c, problems: list[Problem]) -> int | None:
    level = next((i for i, z in enumerate(racking.levels_mm) if z >= c.z_mm - _ON_MM), None)
    if level is None:
        problems.append(Problem("not-carried", f"{c.name} at {c.z_mm:g} mm is above the top level "
                                f"of {racking.name}.", (c.name, racking.name)))  # fmt: skip
    return level


def _land(racking: Racking, axis: int, at: float, level: int, spread: Spread,
          loads: dict) -> bool:  # fmt: skip
    """Put a load on the line of beams, or the joist, that runs along ``axis`` at ``at``: whether
    there is one under all of it."""
    lo, hi, _ = spread
    for v, posts in racking._runs(axis):
        if abs(v - at) <= _ON_MM and posts[0] - _ON_MM <= lo and hi <= posts[-1] + _ON_MM:
            loads.setdefault((axis, v, posts[0], level), []).append(spread)
            return True
    for j in racking.joists:
        if (j.axis == axis and abs(j.at_mm - at) <= _ON_MM and j.start[axis] - _ON_MM <= lo
                and hi <= j.end[axis] + _ON_MM):  # fmt: skip
            loads.setdefault((j, level), []).append(spread)
            return True
    return False


def _joists(racking: Racking, loads: dict, checks: list[Check]) -> None:
    """Every joist under its load and its own weight, and what each end puts on its beam."""
    t = tube(racking.beam)
    own = t.weight_kg_per_m / 1000 * G_N_PER_KG
    for j in racking.joists:
        a, b, half = j.start[j.axis], j.end[j.axis], t.side_mm / 2
        for i in range(len(racking.levels_mm)):
            here = [(a, b, own), *loads.pop((j, i), ())]
            _check_beam(racking, j.axis, j.at_mm, a, b, i, here, checks)
            far = sum(q * (e - s) * ((s + e) / 2 - a) for s, e, q in here) / (b - a)
            total = sum(q * (e - s) for s, e, q in here)
            for end, n in ((a, total - far), (b, far)):
                _land(racking, 1 - j.axis, end, i,
                      (j.at_mm - half, j.at_mm + half, n / t.side_mm), loads)  # fmt: skip


def _rest(racking: Racking, c: Resting, loads: dict, problems: list[Problem]) -> None:
    """``c`` on the one beam it names."""
    level = _level(racking, c, problems)
    if level is None:
        return
    mid = c.at[c.axis]
    lo, hi = mid - c.width_mm / 2, mid + c.width_mm / 2
    if _land(racking, c.axis, c.at[1 - c.axis], level, (lo, hi, c.kg * G_N_PER_KG / c.width_mm),
             loads):  # fmt: skip
        return
    problems.append(Problem("not-carried", f"{c.name} has no beam of {racking.name} under it.",
                            (c.name, racking.name)))  # fmt: skip


def _put(racking: Racking, c: Carried, loads: dict, problems: list[Problem]) -> None:
    """``c`` shared out to the beams it crosses. Each carries it from halfway to the beam before to
    halfway to the next, or what it takes of a tray that runs on over them all, if that is more: a
    tray's splices may hold it straight or let it bend. So the beams hold a little more than the
    whole between them, and each is checked for its own worst."""
    along = 0 if c.start[1] == c.end[1] else 1
    across = 1 - along
    a, b = sorted((c.start[along], c.end[along]))
    side = c.start[across]
    lo, hi = side - c.width_mm / 2, side + c.width_mm / 2
    level = _level(racking, c, problems)
    if level is None:
        return
    under = racking.crossed(c.start, c.end, c.width_mm)
    if len(under) < 2:
        problems.append(Problem("not-carried", f"{c.name} crosses {len(under)} of the beams of "
                                f"{racking.name}; it needs two.",
                                (c.name, racking.name)))  # fmt: skip
        return
    if max(under[0] - a, b - under[-1]) > _SEAT_MM + c.width_mm:
        problems.append(Problem("not-carried", f"{c.name} runs "
                                f"{max(under[0] - a, b - under[-1]):.0f} mm past the last beam of "
                                f"{racking.name}.", (c.name, racking.name)))  # fmt: skip
    gap = max(q - p for p, q in pairwise(under))
    if c.span_mm is not None and not within(gap, c.span_mm):
        problems.append(Problem("tray-span", f"{c.name} spans {gap:.0f} mm between beams, over the "
                                f"{c.span_mm:.0f} mm it is rated for.",
                                (c.name, racking.name)))  # fmt: skip
    for v, long in zip(under, most_mm(under, a, b), strict=True):
        n = c.kg_per_m * long / 1000 * G_N_PER_KG
        _land(racking, across, v, level, (lo, hi, n / c.width_mm), loads)


def _check_beams(racking: Racking, axis: int, at: float, posts: Sequence[float],
                 on: Sequence[Sequence[Spread]], checks: list[Check]) -> None:  # fmt: skip
    """The worst beam in bending and in sag so far, each worked out on two simple supports."""
    for i, spreads in enumerate(on):
        for a, b in pairwise(posts):
            _check_beam(racking, axis, at, a, b, i, spreads, checks)


def _check_beam(racking: Racking, axis: int, at: float, a: float, b: float, level: int,
                spreads: Sequence[Spread], checks: list[Check]) -> None:  # fmt: skip
    """One beam or joist, from ``a`` to ``b``, in place of the worst so far if it is worse."""
    t = tube(racking.beam)
    here = [(max(s, a) - a, min(e, b) - a, q) for s, e, q in spreads if s < b and e > a]
    span = b - a
    solved = _beam(span, _modulus_mpa() * t.inertia_mm4, [0, span], [], here)
    where = "xy"[axis] + f" from {a:g} to {b:g} at {at:g}, level {level + 1}"
    for c in (
        Check(f"{racking.name} beam along {where}", "bending",
              round(max(solved.moment_nmm) / 1000, 1), round(t.moment_n_m, 1), "N·m"),
        Check(f"{racking.name} beam along {where}", "sag",
              round(max(solved.sag_mm), 2), round(span / rule("sag-ratio"), 2), "mm"),
    ):  # fmt: skip
        was = next((o for o in checks if o.kind == c.kind), None)
        if was is None:
            checks.append(c)
        elif c.value / c.limit > was.value / was.limit:
            checks[checks.index(was)] = c


def _post_stress(racking: Racking, bends: dict, thrust: dict) -> float:
    """The most any post is stressed, over the 0.6 of its yield that ANSI/AISC 360 Chapter K
    measures by."""
    t = tube(racking.post)
    allowed = 0.6 * _yield_mpa()
    section = t.inertia_mm4 / (t.side_mm / 2)
    return max(thrust[k] / (allowed * t.area_mm2)
               + max(x1 + y0, x0 + y1) / (allowed * section)
               for k, ((x0, x1), (y0, y1)) in bends.items())  # fmt: skip


def _check_posts(racking: Racking, bends: dict, thrust: dict, problems: list[Problem]) -> Check:
    """The hardest-worked post, in compression with bending both ways (ANSI/AISC 360 Section H1),
    as a percentage of what it may take. The push acts one way at a time."""
    t = tube(racking.post)
    levels = (0.0, *racking.levels_mm)
    worst = Check(f"{racking.name} posts", "post", 0.0, 100.0, "%")
    slim = False
    for (p, i), pair in bends.items():
        length = levels[i + 1] - levels[i]
        most = allowable_compression_kg(t, length) * G_N_PER_KG
        if not most:
            slim = True
            continue
        (x0, x1), (y0, y1) = pair
        bend = max(x1 + y0, x0 + y1) / (t.moment_n_m * 1000)
        part = thrust[p, i] / most
        used = part + 8 / 9 * bend if part >= 0.2 else part / 2 + bend
        if used * 100 > worst.value:
            worst = Check(f"{racking.name} post at {p[0]:g}, {p[1]:g}", "post",
                          round(used * 100, 1), 100.0, "%")  # fmt: skip
    if slim:
        problems.append(Problem("racking-post", f"{racking.name}: {t.name} is too slender for "
                                "posts this tall between levels. Use a larger tube.",
                                (racking.name,), "error", t.source))  # fmt: skip
    return worst


@dataclass(frozen=True, slots=True)
class _Solved:
    """A plane frame solved: per post and story its most moment and thrust, per post its shear at
    the floor, the top's sideways movement and the most moment at a beam's end."""

    moment_nmm: list[list[float]]
    thrust_n: list[list[float]]
    shear_n: list[float]
    sway_mm: float
    joint_nmm: float
    steady: bool = True  # whether it stands under its own load


def _frame(posts: Sequence[float], levels: Sequence[float], on: Sequence[Sequence[Spread]],
           push_n: Sequence[float], post: Tube, beam: Tube,
           lean_n: Sequence[Sequence[float]] | None = None, *,
           as_built: bool = False) -> _Solved:  # fmt: skip
    """A line of posts and its beams as a rigid plane frame on pinned feet, by the stiffness
    method. Node (post j, height i) has three movements: sideways, down and turning.

    With ``lean_n``, the compression in each post story by story, it is ANSI/AISC 360's direct
    analysis for allowable strength: the stiffness cut to four fifths, and less for a post past half
    its yield load, and the load times 1.6 pushing on the posts as they lean. ``as_built`` leaves
    all of that out, for how far it moves under the load it has."""
    e = _modulus_mpa() * (rule("stiffness-left") if lean_n and not as_built else 1.0)
    factor = 1.0 if as_built else rule("load-factor")
    rows = len(levels) + 1
    heights = (0.0, *levels)
    size = 3 * rows * len(posts)

    def dof(j: int, i: int) -> int:
        return 3 * (rows * j + i)

    k = [[0.0] * size for _ in range(size)]
    f = [0.0] * size
    members = []

    def add(a: int, b: int, length: float, t: Tube, upright: bool, fixed: list[float],
            axial: float = 0.0) -> None:  # fmt: skip
        used = min(axial / (_yield_mpa() * t.area_mm2), 0.99)
        soft = 4 * used * (1 - used) if used > 0.5 and not as_built else 1.0
        ax, bi = e * t.area_mm2 / length, e * soft * t.inertia_mm4 / length**3
        g = axial / (30 * length)  # what the compression takes off
        # Along the member, across it and turning, at each end.
        ke = [[0.0] * 6 for _ in range(6)]
        ke[0][0] = ke[3][3] = ax
        ke[0][3] = ke[3][0] = -ax
        for r, row in zip((1, 2, 4, 5), (
            (12, 6 * length, -12, 6 * length),
            (6 * length, 4 * length**2, -6 * length, 2 * length**2),
            (-12, -6 * length, 12, -6 * length),
            (6 * length, 2 * length**2, -6 * length, 4 * length**2),
        ), strict=True):  # fmt: skip
            for c, v in zip((1, 2, 4, 5), row, strict=True):
                ke[r][c] = v * bi
        for r, row in zip((1, 2, 4, 5) if g else (), (
            (36, 3 * length, -36, 3 * length),
            (3 * length, 4 * length**2, -3 * length, -(length**2)),
            (-36, -3 * length, 36, -3 * length),
            (3 * length, -(length**2), -3 * length, 4 * length**2),
        ), strict=False):  # fmt: skip
            for c, v in zip((1, 2, 4, 5), row, strict=True):
                ke[r][c] -= v * g
        # A beam runs along x with "across" down. A post runs up: along is -down, across is x, and
        # its turning keeps the same hand as the beams'.
        spots = (
            [a + 1, a, a + 2, b + 1, b, b + 2] if upright else [a, a + 1, a + 2, b, b + 1, b + 2]
        )
        signs = [-1, 1, 1, -1, 1, 1] if upright else [1] * 6
        for r in range(6):
            f[spots[r]] += signs[r] * fixed[r]
            for c in range(6):
                k[spots[r]][spots[c]] += signs[r] * signs[c] * ke[r][c]
        members.append((ke, spots, signs, fixed, upright))

    for j in range(len(posts)):
        for i in range(rows - 1):
            add(dof(j, i), dof(j, i + 1), heights[i + 1] - heights[i], post, True, [0.0] * 6,
                factor * lean_n[j][i] if lean_n else 0.0)  # fmt: skip
    for i in range(1, rows):
        for j in range(len(posts) - 1):
            a, b = posts[j], posts[j + 1]
            add(dof(j, i), dof(j + 1, i), b - a, beam, False, _held(a, b, on[i - 1]))
        for j in range(len(posts)):
            f[dof(j, i)] += push_n[i - 1] / len(posts)
    band = 3 * rows + 3
    solid = [row[:] for row in k]
    for j in range(len(posts)):
        for d in (dof(j, 0), dof(j, 0) + 1):  # the foot can turn but not move
            for c in range(max(0, d - band), min(size, d + band + 1)):
                k[d][c] = k[c][d] = 0.0
            k[d][d], f[d] = solid[d][d], 0.0
    u = _solve(k, f, band)
    steady = all(k[i][i] > 0 for i in range(size))  # its pivots, after the elimination
    moment = [[0.0] * (rows - 1) for _ in posts]
    thrust = [[0.0] * (rows - 1) for _ in posts]
    shear = [0.0] * len(posts)
    joint = 0.0
    for m, (ke, spots, signs, fixed, upright) in enumerate(members):
        ends = [sum(ke[r][c] * signs[c] * u[spots[c]] for c in range(6)) - fixed[r]
                for r in range(6)]  # fmt: skip
        if upright:
            j, i = divmod(m, rows - 1)
            moment[j][i] = max(abs(ends[2]), abs(ends[5]))
            thrust[j][i] = ends[0]
            if i == 0:
                shear[j] = ends[1]
        else:
            joint = max(joint, abs(ends[2]), abs(ends[5]))
    top = max(abs(u[dof(j, rows - 1)]) for j in range(len(posts)))
    return _Solved(moment, thrust, shear, top, joint, steady)


def _held(a: float, b: float, spreads: Sequence[Spread]) -> list[float]:
    """The loads on a beam from ``a`` to ``b`` as forces and moments at its two ends, were they held
    fast: each spread load times the beam's shape functions, integrated."""
    length = b - a
    out = [0.0] * 6
    for s, e, q in spreads:
        p0, p1 = (max(s, a) - a) / length, (min(e, b) - a) / length
        if p1 <= p0:
            continue
        d1, d2, d3, d4 = (p1**n - p0**n for n in (1, 2, 3, 4))
        w = q * length
        out[1] += w * (d1 - d3 + d4 / 2)
        out[2] += w * length * (d2 / 2 - 2 * d3 / 3 + d4 / 4)
        out[4] += w * (d3 - d4 / 2)
        out[5] += w * length * (d4 / 4 - d3 / 3)
    return out


def lightest(racking: Racking, carried: Sequence[Carried]) -> tuple[Racking, RackingResult] | None:
    """The racking with the lightest posts and beams that carry the load, or None when no listed
    tube does. A post is no wider than the base plates given.

    Parameters
    ----------
    racking
        The racking; its own ``post`` and ``beam`` are not kept.
    carried
        What it carries.

    Returns
    -------
    tuple[Racking, RackingResult] | None
        The racking and its result.
    """
    from dataclasses import replace

    widest = min(racking.plate_mm or (math.inf,)) + 0.1
    tries = [replace(racking, post=p, beam=b) for p in tubes() for b in tubes()
             if tube(b).side_mm <= tube(p).side_mm <= widest]  # fmt: skip
    for r in sorted(tries, key=lambda r: r.weight_kg):
        found = analyze_racking(r, carried)
        if not found.problems:
            return r, found
    return None
