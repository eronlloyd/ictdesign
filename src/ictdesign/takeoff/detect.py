"""Finding objects on a bare sheet by their vector signature: one example of a symbol finds its
copies (#717, D0a).

A CAD program plots a symbol as the same few lines every time. A PDF keeps those lines but not
their grouping: they come in any order, some in pieces, some drawn twice, some shared with the
neighbor. So the match is by geometry, not by comparing paths. An ``Example`` is a box round one
copy, such as the one in the sheet's legend. Its lines are the signature. Each line end on the
sheet that could be one of the signature's (same line weight, color and direction) votes for
where a copy would stand, in each of the eight ways it may be turned and mirrored. Where votes
agree, the copy is checked line by line:

* ``covered_share``: how much of the signature's line length is drawn there;
* ``extra_share``: how much more linework of the same look is drawn inside it, which a
  look-alike has and a copy hasn't.

``confidence`` is the coverage less half the extra. It says how well the lines fit, and is not a
probability: findings on detections stay warnings until a person confirms them.

``Detector`` is the protocol a trained model would meet as well; ``SignatureDetector`` is the
library's own, with no dependency beyond reading the PDF.

>>> from ictdesign.takeoff import read_sheet, revit_sheet
>>> s = revit_sheet(3)
>>> found = SignatureDetector([Example("rack", s.example)]).detect(read_sheet(s.pdf))
>>> len(found), {d.facing for d in found}  # six in the plan and the legend's own
(7, {'south'})
"""

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from ..errors import ICTDesignError
from .page import Segment, Sheet

__all__ = ["Detection", "Detector", "Example", "SignatureDetector", "TakeoffError", "Linework"]

Point = tuple[float, float]
Box = tuple[float, float, float, float]

TOL_MM = 0.09  # how far apart on paper two drawings of one line may be: a 600 dpi plot grid
_WIDTH_TOL = 0.08  # how far line weights may differ, as a share
_VOTE_MM = 0.25  # the size of a voting cell
_MIN_CONFIDENCE = 0.85
FACES = ("south", "west", "north", "east")  # clockwise from the south


class TakeoffError(ICTDesignError):
    """A sheet the takeoff can't work from, or an example with nothing in it."""


@dataclass(frozen=True, slots=True)
class Example:
    """One copy of a symbol to look for: its ``kind`` (``"rack"``, or any other word for an
    object that stands on the floor), a box round it on the upright sheet (x, y, width, height in
    mm from the top left; a little too big does no harm, too small cuts lines off) and the side
    its front is on in that box."""

    kind: str
    box_mm: Box
    facing: str = "south"


@dataclass(frozen=True, slots=True)
class Detection:
    """An object found: its ``kind``, box (mm on the sheet, y down), the side its front faces
    on the sheet, its ``confidence`` (0 to 1) with the ``covered_share`` and
    ``extra_share`` behind it, whether it is ``mirrored``, the word on it (``name``), the
    ``method`` that found it, and ``ambiguous`` when another way to turn the symbol
    fits as well, so its front is a guess."""

    kind: str
    box_mm: Box
    facing: str = ""
    confidence: float = 1.0
    covered_share: float = 1.0
    extra_share: float = 0.0
    mirrored: bool = False
    name: str = ""
    method: str = "signature"
    ambiguous: bool = False

    @property
    def center_mm(self) -> Point:
        """The middle of its box."""
        x, y, w, h = self.box_mm
        return x + w / 2, y + h / 2


class Detector(Protocol):
    """Anything that finds objects on a sheet."""

    def detect(self, sheet: Sheet) -> list[Detection]:
        """The objects on the sheet."""
        ...


def _angle(a: Point, b: Point) -> float:
    """A line's direction, 0 to 180 degrees; level or upright when it is within tolerance."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dy) <= TOL_MM and abs(dx) > abs(dy):
        return 0.0
    if abs(dx) <= TOL_MM:
        return 90.0
    return math.degrees(math.atan2(dy, dx)) % 180


def _same_look(a: Segment, b: Segment) -> bool:
    return a.color == b.color and abs(a.width_mm - b.width_mm) <= _WIDTH_TOL * max(
        a.width_mm, b.width_mm
    )


def _union(spans: Iterable[tuple[float, float]], gap: float = 0.0) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


class Linework:
    """A sheet's segments, indexed by direction and place, to ask how much of a line is drawn."""

    def __init__(self, segments: Sequence[Segment]):
        self.segments = list(segments)
        self._bins: dict[tuple[int, int], list[Segment]] = defaultdict(list)
        for s in self.segments:
            angle = _angle(s.a, s.b)
            self._bins[(round(angle) % 180, self._offset(s, angle))].append(s)

    @staticmethod
    def _offset(s: Segment, angle: float) -> int:
        if angle == 0.0:
            return math.floor(s.a[1])
        if angle == 90.0:
            return math.floor(s.a[0])
        return -1  # sloping lines are few: one bin a degree

    def along(self, line: Segment, *, look: bool = True) -> list[tuple[float, float]]:
        """The spans of ``line``, in mm from its start, that the sheet draws, in any number of
        pieces, by strokes of the same look (or of any, with ``look=False``)."""
        angle = _angle(line.a, line.b)
        at = self._offset(line, angle)
        length = line.length_mm
        ux, uy = (line.b[0] - line.a[0]) / length, (line.b[1] - line.a[1]) / length
        degrees = (0,) if angle in (0.0, 90.0) else (-2, -1, 0, 1, 2)
        spans = []
        for d, n in itertools.product(degrees, (0,) if at == -1 else (-1, 0, 1)):
            for s in self._bins.get(((round(angle) + d) % 180, at + n), ()):
                if look and not _same_look(s, line):
                    continue
                ends = []
                for p in (s.a, s.b):
                    dx, dy = p[0] - line.a[0], p[1] - line.a[1]
                    if abs(dx * uy - dy * ux) > 2 * TOL_MM:
                        break
                    ends.append(dx * ux + dy * uy)
                if len(ends) == 2:
                    lo, hi = max(0.0, min(ends)), min(length, max(ends))
                    if hi > lo:
                        spans.append((lo, hi))
        return _union(spans, 2 * TOL_MM)

    def covered(self, line: Segment, *, look: bool = True) -> float:
        """How much of ``line`` is drawn, 0 to 1."""
        drawn = sum(hi - lo for lo, hi in self.along(line, look=look))
        return min(1.0, drawn / line.length_mm)

    def inside(self, box: Box) -> list[Segment]:
        """The segments wholly in a box (x, y, width, height), its edges included."""
        x, y, w, h = box
        t = 2 * TOL_MM

        def holds(p: Point) -> bool:
            return x - t <= p[0] <= x + w + t and y - t <= p[1] <= y + h + t

        return [s for s in self.segments if holds(s.a) and holds(s.b)]


def join(segments: Sequence[Segment]) -> list[Segment]:
    """Segments with the pieces of one line put back together and doubles dropped: those of the
    same look, in line, that touch or overlap."""
    groups: dict[tuple, list[Segment]] = defaultdict(list)
    for s in segments:
        for key, group in groups.items():
            if key[0] == s.style and _in_line(group[0], s):
                group.append(s)
                break
        else:
            groups[(s.style, len(groups))].append(s)
    out = []
    for group in groups.values():
        longest = max(group, key=lambda s: s.length_mm)
        (ax, ay), length = longest.a, longest.length_mm
        ux, uy = (longest.b[0] - ax) / length, (longest.b[1] - ay) / length
        spans = []
        for s in group:
            t = [(p[0] - ax) * ux + (p[1] - ay) * uy for p in (s.a, s.b)]
            spans.append((min(t), max(t)))
        out += [Segment((ax + ux * lo, ay + uy * lo), (ax + ux * hi, ay + uy * hi),
                        longest.width_mm, longest.color)
                for lo, hi in _union(spans, 2 * TOL_MM)]  # fmt: skip
    return out


def _in_line(a: Segment, b: Segment) -> bool:
    if a.length_mm < b.length_mm:
        a, b = b, a
    ux, uy = (a.b[0] - a.a[0]) / a.length_mm, (a.b[1] - a.a[1]) / a.length_mm
    return all(abs((p[0] - a.a[0]) * uy - (p[1] - a.a[1]) * ux) <= TOL_MM for p in (b.a, b.b))


def _pose(p: Point, turns: int, mirror: bool) -> Point:
    """A point mirrored left to right, then turned clockwise on the page by quarter turns."""
    x, y = (-p[0], p[1]) if mirror else p
    for _ in range(turns):
        x, y = -y, x
    return x, y


def _same_turned(signature: list[Segment]) -> bool:
    """Whether a symbol looks the same turned half round, so that it doesn't show its front. A
    plotter's rounding can make one way round fit a copy a little better than the other. Pieces
    drawn over a longer line, as the dashes of a clearance zone are, don't belong to the symbol."""
    lines = Linework(signature)
    own = [s for s in signature
           if Linework([t for t in signature if t.length_mm > 1.5 * s.length_mm]
                       ).covered(s, look=False) < 0.95]  # fmt: skip
    return all(lines.covered(Segment(_pose(s.a, 2, False), _pose(s.b, 2, False), s.width_mm,
                                     s.color)) >= 0.95 for s in own)  # fmt: skip


def _ends(s: Segment) -> tuple[Point, Point]:
    """Its ends in one order whichever way it was drawn: left first, or top first."""
    if abs(s.a[0] - s.b[0]) <= TOL_MM:
        return (s.a, s.b) if s.a[1] <= s.b[1] else (s.b, s.a)
    return (s.a, s.b) if s.a[0] <= s.b[0] else (s.b, s.a)


class SignatureDetector:
    """Finds every copy of each ``Example`` on a sheet, turned by quarter turns or mirrored, at
    the example's own size, with a confidence of ``min_confidence`` or more."""

    def __init__(self, examples: Sequence[Example], *, min_confidence: float = _MIN_CONFIDENCE):
        if not examples:
            raise TakeoffError("Give an example: a box round one copy of each symbol to find.")
        for e in examples:
            if e.facing not in FACES:
                raise TakeoffError(f"An example faces {', '.join(FACES)}, not {e.facing!r}.")
        self.examples = tuple(examples)
        self.min_confidence = min_confidence

    def detect(self, sheet: Sheet) -> list[Detection]:
        """Every copy, best first where two overlap, then from the top left of the sheet.

        Parameters
        ----------
        sheet
            The sheet.

        Returns
        -------
        list[Detection]
            The copies, the examples themselves among them.

        Raises
        ------
        TakeoffError
            If an example's box has fewer than three lines in it.
        """
        work = Linework(sheet.segments)
        found: list[Detection] = []
        for e in self.examples:
            found += self._copies(work, e)
        found.sort(key=lambda d: (-d.confidence, d.mirrored))
        kept: list[Detection] = []
        for d in found:
            rival = next((k for k in kept if overlap(k.box_mm, d.box_mm) > 0.3), None)
            if rival is None:
                kept.append(d)
            elif (rival.kind == d.kind and rival.facing != d.facing
                  and rival.confidence - d.confidence < 0.02):  # fmt: skip
                kept[kept.index(rival)] = _ambiguous(rival)
        kept = [_named(d, sheet) for d in kept]
        return sorted(kept, key=lambda d: (round(d.box_mm[1]), round(d.box_mm[0])))

    def _copies(self, work: Linework, e: Example) -> list[Detection]:
        x, y, w, h = e.box_mm
        lines = join(work.inside(e.box_mm))
        if len(lines) < 3:
            raise TakeoffError(f"The example of a {e.kind} at ({x:.0f}, {y:.0f}) mm has "
                               f"{len(lines)} lines in it; draw its box round a whole "
                               "symbol.")  # fmt: skip
        # A box drawn by hand is a little too big: the symbol's size is its lines', not the box's.
        xs = [p[0] for s in lines for p in (s.a, s.b)]
        ys = [p[1] for s in lines for p in (s.a, s.b)]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        cx, cy = min(xs) + w / 2, min(ys) + h / 2
        signature = [Segment((s.a[0] - cx, s.a[1] - cy), (s.b[0] - cx, s.b[1] - cy),
                             s.width_mm, s.color) for s in lines]  # fmt: skip
        same = _same_turned(signature)
        out = []
        by_look: dict[tuple, list[tuple[float, Point, Point]]] = defaultdict(list)
        for s in work.segments:
            by_look[s.style].append((_angle(s.a, s.b), *_ends(s)))
        for turns, mirror in itertools.product(range(4), (False, True)):
            posed = [Segment(_pose(s.a, turns, mirror), _pose(s.b, turns, mirror), s.width_mm,
                             s.color) for s in signature]  # fmt: skip
            half = (w / 2, h / 2) if turns % 2 == 0 else (h / 2, w / 2)
            for px, py in self._places(posed, by_look):
                d = self._check(work, e, posed, (px, py), half, turns, mirror)
                if d.confidence >= self.min_confidence:
                    out.append(_ambiguous(d) if same else d)
        return out

    @staticmethod
    def _places(posed: list[Segment], by_look) -> list[Point]:
        """Where a copy may stand: middles that enough line ends agree on."""
        votes: dict[tuple[int, int], dict[tuple[int, int], Point]] = defaultdict(dict)
        for i, s in enumerate(posed):
            angle, ends = _angle(s.a, s.b), _ends(s)
            for style, lines in by_look.items():
                if style[1] != s.color or abs(style[0] - s.width_mm) > (
                    _WIDTH_TOL * s.width_mm + 0.01
                ):
                    continue
                for other, *at in lines:
                    if abs((other - angle + 90) % 180 - 90) > 2:
                        continue
                    for k in (0, 1):
                        px, py = at[k][0] - ends[k][0], at[k][1] - ends[k][1]
                        cell = (round(px / _VOTE_MM), round(py / _VOTE_MM))
                        votes[cell][(i, k)] = (px, py)
        need = max(3, round(0.4 * 2 * len(posed)))
        out: list[Point] = []
        for (cx, cy), _ in sorted(votes.items(), key=lambda kv: -len(kv[1])):
            near: dict[tuple[int, int], Point] = {}
            for dx, dy in itertools.product((-1, 0, 1), repeat=2):
                near.update(votes.get((cx + dx, cy + dy), {}))
            if len(near) < need:
                continue
            xs, ys = sorted(p[0] for p in near.values()), sorted(p[1] for p in near.values())
            p = (xs[len(xs) // 2], ys[len(ys) // 2])
            if all(math.dist(p, q) > 2 * _VOTE_MM for q in out):
                out.append(p)
        return out

    @staticmethod
    def _check(work: Linework, e: Example, posed: list[Segment], at: Point, half: Point,
               turns: int, mirror: bool) -> Detection:  # fmt: skip
        lines = [Segment((s.a[0] + at[0], s.a[1] + at[1]), (s.b[0] + at[0], s.b[1] + at[1]),
                         s.width_mm, s.color) for s in posed]  # fmt: skip
        total = sum(s.length_mm for s in lines)
        coverage = sum(work.covered(s) * s.length_mm for s in lines) / total
        box = (at[0] - half[0], at[1] - half[1], 2 * half[0], 2 * half[1])
        extra = 0.0
        if coverage > 0.6:
            own = Linework(lines)
            more = [s for s in join(work.inside(box))
                    if any(_same_look(s, t) for t in lines) and own.covered(s) < 0.5]  # fmt: skip
            # Broken pieces shorter than a real line of the symbol are dashes that cross it.
            least = 0.2 * min(half)
            extra = min(1.0, sum(s.length_mm for s in more if s.length_mm > least) / total)
        facing = FACES[(FACES.index(e.facing) + turns) % 4]
        if mirror and e.facing in ("east", "west"):
            facing = FACES[(FACES.index(facing) + 2) % 4]
        return Detection(e.kind, box, facing, round(max(0.0, coverage - extra / 2), 3),
                         round(coverage, 3), round(extra, 3), mirror)  # fmt: skip


def overlap(a: Box, b: Box) -> float:
    """The area two boxes share as a share of the smaller."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h / min(a[2] * a[3], b[2] * b[3]) if w > 0 and h > 0 else 0.0


def _ambiguous(d: Detection) -> Detection:
    from dataclasses import replace

    return replace(d, ambiguous=True)


def word_in(box: Box, sheet: Sheet) -> str:
    """The word nearest the middle of a box among those in it, or ``""``."""
    x, y, w, h = box
    inside = [t for t in sheet.words
              if x <= t.center_mm[0] <= x + w and y <= t.center_mm[1] <= y + h]  # fmt: skip
    if not inside:
        return ""
    return min(inside, key=lambda t: math.dist(t.center_mm, (x + w / 2, y + h / 2))).text


def _named(d: Detection, sheet: Sheet) -> Detection:
    from dataclasses import replace

    return replace(d, name=word_in(d.box_mm, sheet))
