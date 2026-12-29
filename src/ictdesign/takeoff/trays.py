"""Finding straight ladder trays on a plan from their lines (#717).

A plan shows what is overhead in dashed lines. A CAD program plots every dash as a stroke of its
own, so nothing on the page says that a hundred strokes are one tray. ``find_trays`` puts them
back together in three steps:

1. dashes in line, of one look and evenly apart, are one dashed line, past a dash or two that is
   missing;
2. two such lines side by side, as long as each other, may be the rails of a tray;
3. rungs evenly apart between them, each reaching from rail to rail, make it a ladder tray.

A pair without rungs is something overhead that a plan doesn't name (a duct, a solid tray, a
beam): it is given back apart and never called a tray.

Other sheets draw what is overhead in solid lines, on a plan of its own beside the floor plan.
``repeats`` finds where the same room is drawn again, and ``solid_trays`` reads the trays there.

Trays that run square to the page are read; bends and the fittings where trays meet are not.

>>> from ictdesign.takeoff import read_sheet, revit_sheet
>>> s = revit_sheet(5)
>>> plan = s.part_map.pages[0].views[0].box_mm
>>> [run], pairs = find_trays(read_sheet(s.pdf), plan, s.ratio)
>>> round(run.length_mm * s.ratio), round(run.width_mm * s.ratio), run.rungs, pairs
(6384, 300, 21, [])
"""

import itertools
import math
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from .detect import TOL_MM
from .page import Segment, Sheet

__all__ = ["TrayRun", "find_trays", "repeats", "solid_trays"]

Box = tuple[float, float, float, float]
Span = tuple[float, float]

_DASH_MM = 8.0  # the longest stroke taken for a dash, on paper
GAP_MM = (0.3, 4.0)  # the gap between two dashes, on paper
_MIN_DASHES = 5  # in a rail
WIDTH_MM = (45.0, 1250.0)  # a tray's width: 2 in to 48 in, less a pen's width
RUNG_PITCH_MM = (100.0, 620.0)  # rungs are 6 to 18 in apart; drawn coarser on some plans
_MIN_RUNGS = 3
RUNG_MM = 60.0  # the widest rung, between its two edges
_WALL_BAND_MM = 8.0  # how far from a room's edge its walls' lines lie, on paper
_WALL_LINE_MM = 2.0  # the shortest line that says where a wall is, on paper
_MIN_WALL_LINES = 6
_WALL_SHARE = 0.4  # of a room's wall lines, found again in another view of it
_SOLID_WIDTH_MM = (140.0, 1250.0)  # solid lines nearer than 6 in are more often something else


@dataclass(frozen=True, slots=True)
class TrayRun:
    """A straight pair of dashed rails on the sheet: the ``box_mm`` round them (mm from the
    sheet's top left, y down), whether it runs across the page (``level``) or up it, the number
    of ``rungs`` found, and a ``confidence``: the share of its rungs and of its rails' dashes
    that are there. A pair without rungs has 0 of both."""

    box_mm: Box
    level: bool
    rungs: int = 0
    confidence: float = 0.0

    @property
    def length_mm(self) -> float:
        """Its length on paper."""
        return self.box_mm[2 if self.level else 3]

    @property
    def width_mm(self) -> float:
        """The distance between its rails on paper."""
        return self.box_mm[3 if self.level else 2]

    def holds(self, s: Segment) -> bool:
        """Whether a stroke lies in it, its rails included."""
        x, y, w, h = self.box_mm
        t = 2 * TOL_MM
        return all(x - t <= p[0] <= x + w + t and y - t <= p[1] <= y + h + t
                   for p in (s.a, s.b))  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Dashed:
    """A dashed line: where it is across its run, its ends and the share of it that is there."""

    at: float
    lo: float
    hi: float
    whole: float


def _union(spans: Sequence[Span]) -> list[Span]:
    out: list[Span] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1] + 2 * TOL_MM:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def spans_along(segments: Sequence[Segment], axis: int) -> list[tuple[float, list[Span]]]:
    """Strokes along an axis as spans on each coordinate they share, its own coordinate first."""
    rows: list[tuple[float, list[Span]]] = []
    own = [s for s in segments if abs(s.a[1 - axis] - s.b[1 - axis]) <= TOL_MM]
    for s in sorted(own, key=lambda s: s.a[1 - axis]):
        at, span = s.a[1 - axis], (min(s.a[axis], s.b[axis]), max(s.a[axis], s.b[axis]))
        if rows and at - rows[-1][0] <= 2 * TOL_MM:
            rows[-1][1].append(span)
        else:
            rows.append((at, [span]))
    return [(at, _union(spans)) for at, spans in rows]


def _dashed(at: float, spans: list[Span]) -> list[_Dashed]:
    """The dashed lines on one coordinate."""
    dashes = [s for s in spans if s[1] - s[0] <= _DASH_MM]
    gaps = [b[0] - a[1] for a, b in itertools.pairwise(dashes)]
    near = [g for g in gaps if GAP_MM[0] <= g <= GAP_MM[1]]
    if len(dashes) < _MIN_DASHES or not near:
        return []
    dash, gap = statistics.median(b - a for a, b in dashes), statistics.median(near)
    runs: list[list[Span]] = [[dashes[0]]]
    for step, s in zip(gaps, dashes[1:], strict=True):
        if step <= gap + 3 * (dash + gap):  # up to three dashes missing
            runs[-1].append(s)
        else:
            runs.append([s])
    out = []
    for run in runs:
        lo, hi = run[0][0], run[-1][1]
        drawn = sum(b - a for a, b in run) / (hi - lo) / (dash / (dash + gap))
        if len(run) >= _MIN_DASHES and drawn > 0.5:
            out.append(_Dashed(at, lo, hi, min(1.0, drawn)))
    return out


def _rungs(crossing: list[tuple[float, list[Span]]], one: _Dashed, two: _Dashed,
           drawn_share: float = 0.4) -> list[float]:  # fmt: skip
    """Where a line goes from one rail to the other and no farther, along the rails: one with
    at least ``drawn_share`` of it drawn, less than all for a dashed one."""
    wide = two.at - one.at
    slack = min(2.6, 0.3 * wide)  # a dashed rung may end on a gap
    out = []
    for at, spans in crossing:
        if not min(one.lo, two.lo) - TOL_MM <= at <= max(one.hi, two.hi) + TOL_MM:
            continue
        near = [s for s in spans if s[1] > one.at + TOL_MM and s[0] < two.at - TOL_MM]
        if not near or near[0][0] < one.at - 0.5 or near[-1][1] > two.at + 0.5:
            continue  # nothing there, or a line that runs on past a rail
        if (near[0][0] - one.at <= slack and two.at - near[-1][1] <= slack
                and sum(b - a for a, b in near) >= drawn_share * wide):  # fmt: skip
            out.append(at)
    return out


def _pitch(at: list[float], ratio: float) -> float | None:
    """The rungs' spacing on paper, or None when they are too few or not even."""
    gaps = [b - a for a, b in itertools.pairwise(at)]
    if len(at) < _MIN_RUNGS:
        return None
    pitch = statistics.median_low(gaps)
    if not RUNG_PITCH_MM[0] <= pitch * ratio <= RUNG_PITCH_MM[1]:
        return None
    even = sum(abs(g / pitch - round(g / pitch)) * pitch <= 0.3 for g in gaps)
    return pitch if even >= 0.8 * len(gaps) else None


def _share(at: list[float], pitch: float, lo: float, hi: float) -> float:
    """How many of a tray's rungs are there: of those from its first to its last, and of those an
    end has room for past one more than a whole pitch."""
    ends = (at[0] - lo, hi - at[-1])
    want = round((at[-1] - at[0]) / pitch) + 1 + sum(max(0, int(e / pitch - 1)) for e in ends)
    return min(1.0, len(at) / want)


def _pairs_as_one(at: list[float], ratio: float) -> list[float]:
    """The middles of rungs drawn with both their edges, else the lines as they are."""
    out: list[float] = []
    for a in at:
        if out and (a - out[-1]) * ratio <= RUNG_MM:
            out[-1] = (out[-1] + a) / 2
        else:
            out.append(a)
    return out


def solid_trays(sheet: Sheet, box_mm: Box, ratio: float) -> list[TrayRun]:
    """The straight ladder trays drawn in solid lines in a part of a sheet, as an overhead plan
    draws them: two rails of one look with the same ends, and rungs of that look evenly apart
    from rail to rail, each one line or two. Other evenly divided boxes look the same, so look
    only in a view that is known to show what is overhead.

    Parameters
    ----------
    sheet
        The sheet.
    box_mm
        The box to look in, on the sheet.
    ratio
        The scale, model mm in a paper mm.

    Returns
    -------
    list[TrayRun]
        The trays, from the top left.
    """
    x, y, w, h = box_mm
    t = 2 * TOL_MM
    looks: dict[tuple[float, str], list[Segment]] = defaultdict(list)
    for s in sheet.segments:
        if all(x - t <= p[0] <= x + w + t and y - t <= p[1] <= y + h + t for p in (s.a, s.b)):
            looks[s.style].append(s)
    found: list[tuple[int, TrayRun]] = []
    for axis, group in itertools.product((0, 1), looks.values()):
        crossing = spans_along(group, 1 - axis)
        shortest = _MIN_RUNGS * RUNG_PITCH_MM[0] / ratio
        rails = [_Dashed(at, lo, hi, 1.0) for at, spans in spans_along(group, axis)
                 for lo, hi in spans if hi - lo >= shortest]  # fmt: skip
        for one, two in itertools.combinations(rails, 2):
            wide = two.at - one.at
            if not _SOLID_WIDTH_MM[0] <= wide * ratio <= WIDTH_MM[1]:
                continue
            # A rail may run on into a wall's lining or a tray across it.
            if max(abs(one.lo - two.lo), abs(one.hi - two.hi)) > 1.0:
                continue
            lo, hi = max(one.lo, two.lo), min(one.hi, two.hi)
            rungs = _pairs_as_one(_rungs(crossing, one, two, 0.95), ratio)
            inner = [r for r in rungs if lo + 0.5 < r < hi - 0.5]
            pitch = _pitch(inner, ratio)
            if pitch is None or hi - lo < wide:
                continue
            box = (lo, one.at, hi - lo, wide) if axis == 0 else (one.at, lo, wide, hi - lo)
            sure = round(_share(inner, pitch, lo, hi), 3)
            found.append((len(inner), TrayRun(box, axis == 0, len(inner), sure)))
    kept: list[TrayRun] = []
    for _n, run in sorted(found, key=lambda f: (-f[0], f[1].width_mm)):
        bx, by, bw, bh = run.box_mm
        if not any(bx + bw / 2 > k.box_mm[0] and bx + bw / 2 < k.box_mm[0] + k.box_mm[2]
                   and by + bh / 2 > k.box_mm[1] and by + bh / 2 < k.box_mm[1] + k.box_mm[3]
                   for k in kept):  # fmt: skip
            kept.append(run)
    return sorted(kept, key=lambda r: (r.box_mm[1], r.box_mm[0]))


def repeats(sheet: Sheet, room_mm: Box) -> list[tuple[float, float]]:
    """How far away the same room is drawn again at the same scale, as (right, down) on the
    sheet, nearest first: where its walls' lines are found again with one shift between them. A
    sheet often has a room's floor plan, its walls and what is overhead side by side.

    Parameters
    ----------
    sheet
        The sheet.
    room_mm
        The box round the room, on the sheet.

    Returns
    -------
    list[tuple[float, float]]
        A shift for each other view, none if the room is drawn once.
    """
    x, y, w, h = room_mm
    band = _WALL_BAND_MM

    def at_wall(s: Segment) -> bool:
        ps = (s.a, s.b)
        if not all(x - band <= px <= x + w + band and y - band <= py <= y + h + band
                   for px, py in ps):  # fmt: skip
            return False
        return (any(all(abs(p[0] - e) <= band for p in ps) for e in (x, x + w))
                or any(all(abs(p[1] - e) <= band for p in ps) for e in (y, y + h)))  # fmt: skip

    long = [s for s in sheet.segments if s.length_mm >= _WALL_LINE_MM]
    walls = [s for s in long if at_wall(s)]
    if len(walls) < _MIN_WALL_LINES:
        return []
    # Lines by their run and rise, in steps of 0.1 mm, so that a line meets only its likes.
    alike: dict[tuple[int, int], list[Segment]] = defaultdict(list)
    for s in long:
        alike[round((s.b[0] - s.a[0]) * 10), round((s.b[1] - s.a[1]) * 10)].append(s)
    votes: dict[tuple[int, int], dict[int, tuple[float, float]]] = defaultdict(dict)
    for n, s in enumerate(walls):
        run, rise = round((s.b[0] - s.a[0]) * 10), round((s.b[1] - s.a[1]) * 10)
        for i, j in itertools.product((-1, 0, 1), repeat=2):
            for o in alike.get((run + i, rise + j), ()):
                dx, dy = o.a[0] - s.a[0], o.a[1] - s.a[1]
                if abs(dx) < w and abs(dy) < h:
                    continue  # it would lie over the room itself
                for a, b in itertools.product((-1, 0, 1), repeat=2):
                    votes[round(dx * 2) + a, round(dy * 2) + b].setdefault(n, (dx, dy))
    out: list[tuple[float, float]] = []
    for _key, seen in sorted(votes.items(), key=lambda v: (-len(v[1]), v[0])):
        if len(seen) < _WALL_SHARE * len(walls):
            break
        dx = statistics.median(d[0] for d in seen.values())
        dy = statistics.median(d[1] for d in seen.values())
        if all(abs(dx - e) >= w or abs(dy - f) >= h for e, f in out):
            out.append((dx, dy))
    return sorted(out, key=lambda d: math.hypot(*d))


def find_trays(sheet: Sheet, box_mm: Box, ratio: float) -> tuple[list[TrayRun], list[TrayRun]]:
    """The straight ladder trays drawn dashed in a part of a sheet.

    Parameters
    ----------
    sheet
        The sheet.
    box_mm
        The box to look in, on the sheet: a room, or a whole plan.
    ratio
        The scale, model mm in a paper mm, which says whether a width can be a tray's.

    Returns
    -------
    tuple[list[TrayRun], list[TrayRun]]
        The trays, and the pairs of dashed lines without rungs, which are something overhead that
        the lines don't name. Both from the top left.
    """
    x, y, w, h = box_mm
    t = 2 * TOL_MM
    inside = [s for s in sheet.segments
              if all(x - t <= p[0] <= x + w + t and y - t <= p[1] <= y + h + t
                     for p in (s.a, s.b))]  # fmt: skip
    looks: dict[tuple[float, str], list[Segment]] = defaultdict(list)
    for s in inside:
        looks[s.style].append(s)
    trays: list[TrayRun] = []
    pairs: list[TrayRun] = []
    for axis in (0, 1):
        crossing = [line for group in looks.values() for line in spans_along(group, 1 - axis)]
        crossing.sort(key=lambda line: line[0])
        for group in looks.values():
            rails = [d for at, spans in spans_along(group, axis) for d in _dashed(at, spans)]
            found: list[tuple[bool, float, tuple[int, int], TrayRun]] = []
            for (i, one), (j, two) in itertools.combinations(enumerate(rails), 2):
                wide = two.at - one.at
                shared = min(one.hi, two.hi) - max(one.lo, two.lo)
                lo, hi = min(one.lo, two.lo), max(one.hi, two.hi)
                # A tray is longer than wide; a dashed box may be anything.
                if (not WIDTH_MM[0] <= wide * ratio <= WIDTH_MM[1] or shared < 0.8 * (hi - lo)
                        or hi - lo < 1.5 * wide):  # fmt: skip
                    continue
                box = (lo, one.at, hi - lo, wide) if axis == 0 else (one.at, lo, wide, hi - lo)
                rungs = _rungs(crossing, one, two)
                pitch = _pitch(rungs, ratio)
                if pitch is None:
                    found.append((True, wide, (i, j), TrayRun(box, axis == 0)))
                    continue
                sure = round(_share(rungs, pitch, lo, hi) * min(one.whole, two.whole), 3)
                run = TrayRun(box, axis == 0, len(rungs), sure)
                found.append((False, wide, (i, j), run))
            taken: set[int] = set()  # each line is a rail once: with rungs first, then the nearest
            for bare, _wide, ends, run in sorted(found, key=lambda f: f[:3]):
                if not taken & set(ends):
                    taken |= set(ends)
                    (pairs if bare else trays).append(run)

    def place(r: TrayRun) -> tuple[float, float]:
        return r.box_mm[1], r.box_mm[0]

    return sorted(trays, key=place), sorted(pairs, key=place)
