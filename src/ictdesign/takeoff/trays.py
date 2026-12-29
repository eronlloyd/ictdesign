"""Finding straight ladder trays on a plan from their dashed lines (#717).

A plan shows what is overhead in dashed lines. A CAD program plots every dash as a stroke of its
own, so nothing on the page says that a hundred strokes are one tray. ``find_trays`` puts them
back together in three steps:

1. dashes in line, of one look and evenly apart, are one dashed line, past a dash or two that is
   missing;
2. two such lines side by side, as long as each other, may be the rails of a tray;
3. rungs evenly apart between them, each reaching from rail to rail, make it a ladder tray.

A pair without rungs is something overhead that a plan doesn't name (a duct, a solid tray, a
beam): it is given back apart and never called a tray. Trays that run square to the page are
read; bends, tees and trays drawn in solid lines are not yet.

>>> from ictdesign.takeoff import read_sheet, revit_sheet
>>> s = revit_sheet(5)
>>> plan = s.part_map.pages[0].views[0].box_mm
>>> [run], pairs = find_trays(read_sheet(s.pdf), plan, s.ratio)
>>> round(run.length_mm * s.ratio), round(run.width_mm * s.ratio), run.rungs, pairs
(6384, 300, 21, [])
"""

import itertools
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from .detect import TOL_MM
from .page import Segment, Sheet

__all__ = ["TrayRun", "find_trays"]

Box = tuple[float, float, float, float]
Span = tuple[float, float]

DASH_MM = 8.0  # the longest stroke taken for a dash, on paper
GAP_MM = (0.3, 4.0)  # the gap between two dashes, on paper
MIN_DASHES = 5  # in a rail
WIDTH_MM = (45.0, 1250.0)  # a tray's width: 2 in to 48 in, less a pen's width
RUNG_PITCH_MM = (100.0, 620.0)  # rungs are 6 to 18 in apart; drawn coarser on some plans
MIN_RUNGS = 3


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
    dashes = [s for s in spans if s[1] - s[0] <= DASH_MM]
    gaps = [b[0] - a[1] for a, b in itertools.pairwise(dashes)]
    near = [g for g in gaps if GAP_MM[0] <= g <= GAP_MM[1]]
    if len(dashes) < MIN_DASHES or not near:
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
        if len(run) >= MIN_DASHES and drawn > 0.5:
            out.append(_Dashed(at, lo, hi, min(1.0, drawn)))
    return out


def _rungs(crossing: list[tuple[float, list[Span]]], one: _Dashed, two: _Dashed) -> list[float]:
    """Where a line goes from one rail to the other and no farther, along the rails."""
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
                and sum(b - a for a, b in near) >= 0.4 * wide):  # fmt: skip
            out.append(at)
    return out


def _pitch(at: list[float], ratio: float) -> float | None:
    """The rungs' spacing on paper, or None when they are too few or not even."""
    gaps = [b - a for a, b in itertools.pairwise(at)]
    if len(at) < MIN_RUNGS:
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
