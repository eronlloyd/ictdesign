"""Floor-supported racking laid out for a hall: posts, beams and joists that hold every tray of a
``PodPlan`` and frame its closed aisles, from its rows, aisles, corridors and trays (#1111).

The rows have to keep gaps for the posts (``rows.Spacing.post_gap_mm``). Posts stand in those gaps,
at the front and the back of each row, so they are out of the aisles and the corridors. Beams join
them along the rows, over the aisles and over the main corridor. Where a column of the building
stands in a row, a post stands on either side of it in the place it took, and no beam runs through
it. No post stands in a reserved area (``planning.floor.areas``), and beams run over it. A joist
goes in wherever a tray needs a support between two beams, and over the end of a closed aisle with
no beam near it, to hang the doors from.

In a hall that mixes blocks (``planning.floor.mixed``), cabinets of another size may put the gaps
elsewhere along the row. The racking then splits between the two sizes, and each part has posts of
its own. What a tray needs over the aisle between two parts hangs from the building.

>>> from dataclasses import replace
>>> from ictdesign.planning.floor.pods import PodRacks, PodTrays, pod_plans
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Hall", rect(0, 0, 20000, 14000), ceiling_mm=4000))
>>> sizes = Spacing((1829, 2440), (1830, 3050), (6, 10), post_gap_mm=120, bay_cabinets=4)
>>> racks = PodRacks(("A", "B"), sus=8, mda=4, mdas=1)
>>> plan = pod_plans(row_plans(Room.of(hall), sizes, pairs=True)[0], racks, mda_lines=(1,))[0]
>>> fit = fit_racking(plan, plan.place(hall, Rack(rack_type("generic-cabinet-42u-600x1070"))))
>>> fit.hung, fit.problems
(0, ())

``fit_racking`` sizes the steel by ``pathways.racking.check_racking``, every tray at its full rated
load, and takes the lightest posts and beams that pass everywhere, one size of each for the hall.
``best_racking`` compares several plans and frames that way and ranks the ones that work.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from copy import copy
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Literal

from ...geometry.plan import bounding_box, boxes_overlap
from ...pathways.components import Component, components
from ...pathways.racking import (
    DOOR_REACH_MM,
    from_slab,
    hung_over,
    in_the_way,
    loads_on,
    put_up,
    ratings,
)
from ...precision import PARALLEL
from ...problems import Problem
from ...spaces.containment import closures
from ...spaces.floor import TIER_MM
from ...supports.racking import (
    Joist,
    PostLoad,
    Racking,
    RackingResult,
    analyze_racking,
    joint_notes,
    tube,
    tubes,
)
from ...supports.strut import SupportError
from .pods import PodPlan
from .rules import RuleError

if TYPE_CHECKING:
    from ...geometry.plan import Box, Point
    from ...spaces.floor import Layout
    from .rows import Door

__all__ = ["HallRacking", "RackingFit", "rackings", "fit_racking", "best_racking"]

CLEAR_MM = 10.0  # what steel keeps from a column of the building
PLATE_MM = 250.0  # a base plate's size across the row, with its anchors before and behind the post
_OFF_MM = (0, 50, -50, 100, -100, 150, -150, 200, -200, 250, -250, 300, -300)  # a header's shifts
_ROUNDS = 3  # joists change where a tray's other supports go: this often is enough to settle


@dataclass(frozen=True, slots=True)
class HallRacking:
    """What racking to lay out: the ``gap_mm`` a row keeps for each post, how many cabinets stand
    between two gaps (``bay_cabinets``) and the ``frames``: one racking for each ``pod``, or one for
    all the lines along a main ``corridor``, which also has beams over the aisles between pods. Each
    bay and each frame is tried. ``posts`` and ``beams`` are the tubes to choose from
    (``supports.racking.tubes``), all that fit the gap when left out. On a raised floor the posts
    go through to the ``"slab"``; ``footing`` is ``"panels"`` where a site doesn't allow that.
    ``plate_mm`` is each base plate's size along the row and across it; left out, it fills the gap
    but for 10 mm on each side, or is as narrow as the post, and is 250 mm across the row.
    ``tray_rating_kg_per_m`` is the most a meter of the trays bought may hold, from their maker, in
    place of the typical rating the check takes."""

    gap_mm: int = 120
    bay_cabinets: tuple[int, ...] = (4, 6)
    frames: tuple[Literal["corridor", "pod"], ...] = ("corridor", "pod")
    posts: tuple[str, ...] = ()
    beams: tuple[str, ...] = ()
    footing: Literal["slab", "panels"] = "slab"
    plate_mm: tuple[float, float] | None = None
    tray_rating_kg_per_m: float | None = None

    def __post_init__(self):
        if self.plate_mm and (len(self.plate_mm) != 2 or min(self.plate_mm) <= 0):
            raise RuleError("plate_mm: give a base plate's size along the row and across it.")
        if self.tray_rating_kg_per_m is not None and self.tray_rating_kg_per_m <= 0:
            raise RuleError("tray_rating_kg_per_m: give more than 0.")
        if self.footing not in ("slab", "panels"):
            raise RuleError('footing: racking stands on the "slab" or the "panels".')
        if not self.bay_cabinets or min(self.bay_cabinets) < 1:
            raise RuleError("bay_cabinets: a bay has a cabinet or more.")
        if not self.frames or set(self.frames) - {"corridor", "pod"}:
            raise RuleError('frames: racking is framed by "corridor", by "pod" or either.')
        if not self.pairs():
            raise RuleError(f"gap_mm: no post and beam to choose from fit a gap of "
                            f"{self.gap_mm} mm.")  # fmt: skip

    def plate(self, post: str) -> tuple[float, float]:
        """The base plate under a post of this tube: its size along the row and across it."""
        side = tube(post).side_mm
        return self.plate_mm or (max(self.gap_mm - 2 * CLEAR_MM, side), max(PLATE_MM, side))

    def pairs(self) -> list[tuple[str, str]]:
        """Each post with each beam no wider than it, the lightest steel first."""
        room = self.gap_mm - CLEAR_MM
        try:
            posts = [t for t in map(tube, self.posts or tubes()) if t.side_mm <= room]
            beams = [tube(b) for b in self.beams or tubes()]
        except SupportError as e:
            raise RuleError(str(e)) from None
        found = [(p, b) for p in posts for b in beams if b.side_mm <= p.side_mm]
        found.sort(key=lambda x: (2 * x[1].weight_kg_per_m + x[0].weight_kg_per_m, x[0].slug))
        return [(p.slug, b.slug) for p, b in found]


@dataclass(frozen=True, slots=True)
class RackingFit:
    """The racking of a hall: the ``layout`` with it up, a result for each racking, how many
    supports still have to hang from the building (``hung``) and the ``problems``, worst first."""

    plan: PodPlan
    frame: str
    layout: Layout
    results: tuple[RackingResult, ...]
    hung: int
    problems: tuple[Problem, ...]

    @property
    def posts(self) -> tuple[PostLoad, ...]:
        """Every post with what it puts on the floor."""
        return tuple(p for r in self.results for p in r.posts)

    @property
    def steel_kg(self) -> float:
        """What the posts, beams and joists weigh, the posts from where they stand."""
        return round(sum(from_slab(self.layout, r)[0].weight_kg
                         for r in self.layout.racking), 1)  # fmt: skip

    @property
    def heaviest_kg(self) -> float:
        """The most one post puts on the floor."""
        return max((p.down_kg for p in self.posts), default=0.0)

    @property
    def lengths(self) -> int:
        """How many different pieces there are to cut: each tube at each length."""
        cuts: set[tuple[str, int]] = set()
        for r in self.layout.racking:
            cuts |= {(r.post, round(from_slab(self.layout, r)[0].levels_mm[-1]))}
            cuts |= {(r.beam, round(abs(b[0] - a[0]) + abs(b[1] - a[1]))) for a, b, _ in r.pieces}
        return len(cuts)

    def order(self) -> tuple[float, ...]:
        """What ``best_racking`` ranks by, least first: supports still hung from the building,
        posts, steel, the load on the heaviest post and different pieces."""
        return self.hung, len(self.posts), self.steel_kg, self.heaviest_kg, self.lengths

    @property
    def works(self) -> bool:
        """Whether it passes every check and is in nothing's way, with every load on it known.
        ``unchecked`` has what that leaves out."""
        return not self.stops

    @property
    def stops(self) -> tuple[Problem, ...]:
        """The problems that keep it from working: the errors, and each load that nobody knows."""
        return tuple(p for p in self.problems
                     if p.severity == "error" or p.kind == "load-unknown")  # fmt: skip

    @property
    def unchecked(self) -> tuple[str, ...]:
        """What no check here covers, for the structural engineer."""
        return tuple(dict.fromkeys(u for r in self.results for u in r.unchecked))

    @property
    def notes(self) -> tuple[str, ...]:
        """What the lengths and the parts leave to whoever draws the joints."""
        return joint_notes(self.layout.racking)


def _swap(p: Point) -> Point:
    return p[1], p[0]


class _Group:
    """One racking in the rows' frame: where its posts stand along the rows, and before and behind
    each line of cabinets."""

    def __init__(self, plan: PodPlan, name: str, xs: Sequence[float],
                 lines: Sequence[tuple[float, float]]):  # fmt: skip
        self.plan, self.name, self.xs, self.lines = plan, name, list(xs), sorted(lines)
        self.half = plan.rows.spacing.post_gap_mm / 2

    @classmethod
    def along(cls, plan: PodPlan, name: str, corridor: int, lines: Iterable[int]) -> list[_Group]:
        """The racking on some lines along one main corridor. Where cabinets of another size put
        the gaps for the posts elsewhere, another begins: each line's posts stand in its own."""
        rows, half = plan.rows, plan.rows.spacing.post_gap_mm / 2
        places = [*range(len(rows.rows))]
        if rows.rows_from_far:
            places.reverse()
        parts: list[tuple[list[float], list[tuple[float, float]]]] = []
        for line in (rows.numbered[n] for n in sorted(lines)):
            s = rows.spacing_of(line)
            xs = sorted(x + g + half for m in places[2 * corridor : 2 * corridor + 2]
                        for x, k in [rows.stretch(line, m)] for g in s.gaps_mm(k))  # fmt: skip
            if not parts or parts[-1][0] != xs:
                parts.append((xs, []))
            parts[-1][1].append((line.y_mm + half, line.y_mm + s.cabinet_mm[1] - half))
        return [cls(plan, f"{name}, part {n}" if len(parts) > 1 else name, xs, at)
                for n, (xs, at) in enumerate(parts, 1)]  # fmt: skip

    def apart(self, joint: Door) -> list[_Group]:
        """This racking on the two sides of a joint, or itself when the joint isn't in it. A side
        with too few posts for a frame has none: its trays hang."""
        middle = sum(joint.span_mm) / 2
        if joint.at_row_ends:
            sides = [(self.xs, [y for y in self.lines if (y[0] < middle) == near])
                     for near in (True, False)]  # fmt: skip
        else:
            sides = [([x for x in self.xs if (x < middle) == near], self.lines)
                     for near in (True, False)]  # fmt: skip
        if not all(xs and lines for xs, lines in sides):
            return [self]
        out = []
        for n, (xs, lines) in enumerate(sides, 1):
            if len(xs) > 1:
                part = copy(self)
                part.name, part.xs, part.lines = f"{self.name}, side {n}", xs, lines
                out.append(part)
        return out

    def racking(self, levels_mm: Sequence[float], post: str, beam: str) -> Racking:
        """Its posts and beams, with the building's columns left clear."""
        columns, half = self.plan.rows.room.columns, self.half
        room = self.plan.rows.room
        way = self.plan.rows.spacing.wall_mm  # no post stands in the way along a wall inside
        along = [(a - way, b - way, c + way, d + way) for a, b, c, d in room.missing
                 if not room.outline]  # fmt: skip
        areas = (*room.areas, *along)  # no post stands in one; beams run over it
        extra: dict[float, set[float]] = {}  # posts beside a column in a line: x -> its ys
        for y0, y1 in self.lines:
            for c in columns:
                if c[1] < y1 + half and c[3] > y0 - half and self.xs[0] < c[0] < self.xs[-1]:
                    for x in (c[0] - half, c[2] + half):
                        if self._free(x, y0, y1):
                            extra.setdefault(x, set()).update((y0, y1))
        ys = [y for line in self.lines for y in line]
        stand = {(x, y) for x in self.xs for y in ys
                 if not any(_near((x, y), c, half) for c in (*columns, *areas))
                 and (not room.outline
                      or room.clear((x - half, y - half, x + half, y + half), way))}  # fmt: skip
        stand |= {(x, y) for x, at in extra.items() for y in at}
        xs = sorted({x for x, _ in stand})
        # A line across with one post left has no beam to hold it.
        for x in xs:
            left = [p for p in stand if p[0] == x]
            if len(left) < 2:
                stand -= set(left)
        xs = sorted({x for x, _ in stand})
        ys = sorted({y for _, y in stand})
        side = tube(beam).side_mm / 2 + CLEAR_MM
        broken = [(a, b) for a, b in _pairs(stand, xs, ys)
                  if any(boxes_overlap((a[0] - side, a[1] - side, b[0] + side, b[1] + side), c)
                         for c in (*columns, *room.missing))]  # fmt: skip
        without = [(x, y) for x in xs for y in ys if (x, y) not in stand]
        if self.plan.rows.room.turned:
            xs, ys = ys, xs
            without = [_swap(p) for p in without]
            broken = [(_swap(a), _swap(b)) for a, b in broken]
        dx, dy = self.plan.rows.room.origin_mm

        def at(p: Point) -> Point:
            return p[0] + dx, p[1] + dy

        return Racking(self.name, tuple(x + dx for x in xs), tuple(y + dy for y in ys),
                       tuple(levels_mm), post, beam, tuple(at(p) for p in without), (),
                       tuple((at(a), at(b)) for a, b in broken))  # fmt: skip

    def _free(self, x: float, y0: float, y1: float) -> bool:
        """Whether a post fits at ``x`` in a line: off the columns, the cabinets that stand there
        and the other posts."""
        half = self.half - CLEAR_MM
        if any(abs(x - o) < 2 * half for o in self.xs):
            return False
        box = (x - half, y0, x + half, y1)
        return not any(boxes_overlap(box, b) for *_, b in self.plan.rows.positions()) and not any(
            boxes_overlap(box, c)
            for c in (
                *self.plan.rows.room.columns,
                *self.plan.rows.room.areas,
                *self.plan.rows.room.missing,
            )
        )


def _near(p: Point, box: Box, off: float) -> bool:
    return box[0] - off < p[0] < box[2] + off and box[1] - off < p[1] < box[3] + off


def _pairs(stand: set[Point], xs: Sequence[float], ys: Sequence[float]
           ) -> Iterable[tuple[Point, Point]]:  # fmt: skip
    for y in ys:
        yield from pairwise([(x, y) for x in xs if (x, y) in stand])
    for x in xs:
        yield from pairwise([(x, y) for y in ys if (x, y) in stand])


def _groups(plan: PodPlan, frame: str) -> list[_Group]:
    """The rackings to stand: the lines of each pod and MDA, or all along a main corridor. One that
    an expansion joint of the building goes through is one on each side of it."""
    out = _whole_groups(plan, frame)
    for joint in (d for d in plan.rows.room.doors if d.joint):
        out = [part for g in out for part in g.apart(joint)]
    return out


def _whole_groups(plan: PodPlan, frame: str) -> list[_Group]:
    if frame == "pod":
        areas = [(f"Pod {p.number}", p.corridor, p.lines) for p in plan.pods]
        areas += [(f"MDA {m.letter}", m.corridor, m.lines) for m in plan.mdas]
        return [
            g for name, m, lines in areas for g in _Group.along(plan, f"{name} racking", m, lines)
        ]
    lines: dict[int, set[int]] = {}
    used_by = [(p.corridor, p.lines) for p in plan.pods] + [
        (m.corridor, m.lines) for m in plan.mdas
    ]
    for corridor, over in used_by:
        lines.setdefault(corridor, set()).update(over)
    return [g for m, used in sorted(lines.items())
            for g in _Group.along(plan, f"Corridor {m + 1} racking", m, used)]  # fmt: skip


def rackings(plan: PodPlan, layout: Layout, *, frame: Literal["pod", "corridor"] = "corridor",
             post: str = "hss-4x4x1/4", beam: str = "hss-3x3x3/16",
             prefix: str = "") -> list[Racking]:  # fmt: skip
    """The racking that holds a plan's trays, with joists where they need more supports.

    Parameters
    ----------
    plan
        The plan. Its rows keep gaps for the posts (``Spacing.post_gap_mm``).
    layout
        The layout it was placed in (``PodPlan.place``).
    frame
        One racking for each ``pod``, or for all the lines along a main ``corridor``.
    post, beam
        The tubes.
    prefix
        What goes before every name, as for ``PodPlan.place``.

    Returns
    -------
    list[Racking]
        Them, to give ``pathways.racking.put_up``.

    Raises
    ------
    RuleError
        The rows keep no gaps for posts, or the plan has no trays overhead.
    """
    if not plan.rows.spacing.post_gap_mm:
        raise RuleError("The rows keep no gaps for posts: give their Spacing a post_gap_mm.")
    if (trays := plan.trays.overhead) is None:
        raise RuleError("Racking carries trays overhead, and this plan has none there.")
    highest = max((t.tray_tier for t in trays.tier), default=1)
    levels = [trays.elevation_mm + TIER_MM * n for n in range(highest)]
    out = [replace(r, name=prefix + r.name) for g in _groups(plan, frame)
           for r in [g.racking(levels, post, beam)]]  # fmt: skip
    solid = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "column"]
    out = [replace(r, joists=tuple(_headers(r, layout, solid))) for r in out]
    for _ in range(_ROUNDS):
        parts = components(put_up(layout, *out).unstacked())
        hung = [c for c in parts if c.kind == "support" and c.mount == "trapeze"]
        more = [_joists(r, hung, solid) for r in out]
        if not any(more):
            break
        out = [replace(r, joists=(*r.joists, *j)) for r, j in zip(out, more, strict=True)]
    return out


def _joists(racking: Racking, hung: Sequence[Component], solid: Sequence[Box]) -> list[Joist]:
    """A joist under each hung support that has a beam on both sides to rest one on."""
    out: list[Joist] = []
    for c in hung:
        (x, y, z), (ux, uy) = c.points[1], c.arms[0]
        if racking.level_under(z) is None or min(abs(ux), abs(uy)) > PARALLEL:
            continue
        axis = 1 if abs(ux) > 0.5 else 0  # the way the joist runs, across the tray
        at, mid = (x, y) if axis == 1 else (y, x)
        if j := _joist(racking, axis, at, mid, c.width_mm, out, solid):
            out.append(j)
    return out


def _headers(racking: Racking, layout: Layout, solid: Sequence[Box]) -> list[Joist]:
    """A joist over each end of a closed aisle with no beam near enough to hang its doors from."""
    out: list[Joist] = []
    x0, y0, x1, y1 = racking.box_mm
    for c in closures(layout) if layout.containment else ():
        a, b = c.box_mm[:2], c.box_mm[2:]
        axis = 0 if c.upright else 1  # the way the joist runs, across the aisle
        mid = (a[axis] + b[axis]) / 2
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if not (x0 <= middle[0] <= x1 and y0 <= middle[1] <= y1):
            continue
        wide = b[axis] - a[axis]
        for end in (a[1 - axis], b[1 - axis]):
            lines = racking.across(axis, mid, c.door_mm)
            if any(abs(v - end) <= DOOR_REACH_MM for v in lines):
                continue
            # Beside a column it moves over, as far as the doors still reach.
            tries = (_joist(racking, axis, end + off, mid, wide, out, solid) for off in _OFF_MM)
            if j := next(filter(None, tries), None):
                out.append(j)
    return out


def _joist(racking: Racking, axis: int, at: float, mid: float, width_mm: float,
           others: Sequence[Joist], solid: Sequence[Box]) -> Joist | None:  # fmt: skip
    """A joist along ``axis`` at ``at``, between the beams on either side of what it holds; none
    where there is no beam to rest it on or other steel or a column is in its place."""
    side = tube(racking.beam).side_mm
    lines = [v for v, posts in racking._runs(1 - axis) if posts[0] + side < at < posts[-1] - side]
    lo = max((v for v in lines if v <= mid - width_mm / 2), default=None)
    hi = min((v for v in lines if v >= mid + width_mm / 2), default=None)
    if lo is None or hi is None or any(lo < v < hi for v in lines):
        return None
    j = Joist((at, lo), (at, hi)) if axis == 1 else Joist((lo, at), (hi, at))
    box = _around(j, side / 2)
    held = [_around(o, side / 2) for o in (*racking.joists, *others)]
    half = side / 2
    held += [(a[0] - half, a[1] - half, b[0] + half, b[1] + half)
             for a, b, _ in racking.beams if (0 if a[1] == b[1] else 1) == axis]  # fmt: skip
    return None if any(boxes_overlap(box, b) for b in (*held, *solid)) else j


def _around(j: Joist, half: float) -> Box:
    """A joist's box, short of the beams it ends on."""
    (x0, y0), (x1, y1) = j.start, j.end
    if j.axis == 0:
        return x0 + half, y0 - half, x1 - half, y1 + half
    return x0 - half, y0 + half, x1 + half, y1 - half


def fit_racking(plan: PodPlan, layout: Layout, want: HallRacking | None = None, *,
                frame: Literal["pod", "corridor"] = "corridor",
                prefix: str = "") -> RackingFit:  # fmt: skip
    """The racking for a plan with the lightest posts and beams that carry every tray's full rated
    load.

    Parameters
    ----------
    plan
        The plan, its rows with gaps for the posts.
    layout
        The layout it was placed in, with its aisles closed if they are to be: the racking carries
        their roofs and doors.
    want
        The tubes to choose from; ``HallRacking()`` by default.
    frame
        As for ``rackings``.
    prefix
        What goes before every name.

    Returns
    -------
    RackingFit
        The racking. When no tubes to choose from pass, it is the one with the heaviest, and its
        ``problems`` say why.
    """
    want = want or HallRacking()
    pairs = want.pairs()
    post, beam = pairs[0]
    frames = [replace(r, footing=want.footing) for r in
              rackings(plan, layout, frame=frame, post=post, beam=beam, prefix=prefix)]  # fmt: skip
    up = put_up(layout, *frames).unstacked()
    parts = components(up)
    most = want.tray_rating_kg_per_m
    rated = {w.name: most for w in up.pathways if w.kind == "overhead"} if most else None
    loads = [loads_on(up, r, parts, rated_kg_per_m=rated) for r in frames]
    results: list[RackingResult] = []
    for i, (post, beam) in enumerate(pairs):
        results = []
        for r, (carried, _) in zip(frames, loads, strict=True):
            stood = from_slab(layout, replace(r, post=post, beam=beam), carried)
            results.append(analyze_racking(*stood))
            # Heavier steel does not help what lies on no beam.
            weak = any(p.kind != "not-carried" for p in results[-1].problems)
            if weak and i + 1 < len(pairs):
                break
        else:
            break
    plate = want.plate(post)
    if plan.rows.room.turned:
        plate = plate[1], plate[0]
    frames = [replace(r, post=post, beam=beam, plate_mm=plate) for r in frames]
    problems = [p for r in results for p in r.problems] + [p for _, w in loads for p in w]
    problems += [p for r in frames for p in (*in_the_way(layout, r), *hung_over(r, parts))]
    results = [replace(x, ratings=ratings(r, parts, rated))
               for x, r in zip(results, frames, strict=False)]  # fmt: skip
    hung = sum(c.kind == "support" and c.mount == "trapeze" for c in parts)
    problems.sort(key=lambda p: p.severity != "error")
    return RackingFit(plan, frame, put_up(layout, *frames), tuple(results), hung, tuple(problems))


def best_racking(plans: Iterable[PodPlan], place: Callable[[PodPlan], Layout],
                 want: HallRacking | None = None) -> list[RackingFit]:  # fmt: skip
    """The racking that works for some plans, best first: those that hang the fewest supports from
    the building, then with the fewest posts, the least steel, the lowest load on a post and the
    fewest different pieces.

    Parameters
    ----------
    plans
        Plans to compare, such as one for each of ``want.bay_cabinets``.
    place
        Puts a plan in its room, and closes its aisles if they are to be.
    want
        The tubes to choose from and the ways to frame each plan.

    Returns
    -------
    list[RackingFit]
        Those that carry every tray's full rated load and are in nothing's way.

    Raises
    ------
    RuleError
        None does; it says what is wrong with the nearest.
    """
    want = want or HallRacking()
    fits = [fit_racking(plan, layout, want, frame=frame)
            for plan in plans for layout in [place(plan)] for frame in want.frames]  # fmt: skip
    good = sorted((f for f in fits if f.works), key=RackingFit.order)
    if fits and not good:
        near = min(fits, key=lambda f: len(f.stops))
        raise RuleError(f"No racking works. The nearest: {near.stops[0].message}")
    return good
