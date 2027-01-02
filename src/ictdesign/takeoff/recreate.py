"""Recreating a telecom room from a bare plan sheet as native objects (#717).

``recreate(pdf, examples)`` goes from lines to a ``spaces.floor.Layout`` in six steps:

1. read the page upright, and find the copies of each example symbol (``detect``);
2. find the room round the racks: the area closed by the heaviest line weight that closes one,
   doorways bridged. In a plan, what the view cuts (walls) is drawn heaviest;
3. settle the scale from everything the sheet says about it (``scale``);
4. find what else stands in the room (closed rectangles that are no known symbol, so nothing in
   front of a rack goes unseen) and the doors (a quarter circle with its hinge on a wall);
5. read the racks' heights from their elevation, when the sheet has one (``elevations``), and
   find the straight ladder trays overhead, from their dashed rails and rungs (``trays``);
6. build the layout in mm, with the room's northwest corner at (0, 0): racks as
   ``PlacedRack`` of the library's type with that footprint, other objects as ``Keepout``,
   trays as ``Pathway``, doors as ``WallOpening``.

What a plan can't show is assumed and said in ``notes``: door and tray heights, and the height
of a rack with no elevation. What was seen and not recreated is noted too.
``Takeoff.clearances`` runs the clearance test on the result, with the measurement's own error,
and ``markup`` writes it on the sheet for a reviewer.

>>> from ictdesign.takeoff import Example, recreate, revit_sheet
>>> s = revit_sheet(3)
>>> t = recreate(s.pdf, [Example("rack", s.example)])
>>> [(r.rack.name, r.x_mm, r.y_mm, r.facing) for r in t.layout.racks][:2]
[('A01', 900.0, 749.0, 'south'), ('A02', 1500.0, 749.0, 'south')]
"""

import itertools
import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, NamedTuple

from ..geometry.plan import polygon_area
from ..precision import fmt
from ..problems import Problem
from ..spaces.clearances import Clearance
from ..spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, rect
from ..spaces.racks import Rack, RackType, rack_types
from ..spaces.walls import WallOpening, walls
from .clearance import DEFAULT, Clear, clear, problems
from .detect import (
    TOL_MM,
    Detection,
    Detector,
    Example,
    Linework,
    SignatureDetector,
    TakeoffError,
    join,
    overlap,
    word_in,
)
from .elevations import RackHeight, rack_heights
from .page import Segment, Sheet, read_sheet
from .scale import Calibration, evidence, settle, ticks
from .trays import TrayRun, find_trays, repeats, solid_trays

__all__ = ["Quantity", "Takeoff", "markup", "recreate"]

Point = tuple[float, float]
Box = tuple[float, float, float, float]

_DOORWAY_MULTIPLE = 2.5  # the widest doorway bridged, in lengths of a rack symbol
SAME_SIZE_SHARE = 0.02  # a footprint within 2% of a rack type's is that type
_DOOR_HEIGHT_MM = 2100.0
TRAY_ABOVE_RACK_MM = 300.0  # as planning.fit places a row's tray; no public source gives one
_UNEXPLAINED = "lines it can't explain"
_OPPOSITE = {"south": "north", "north": "south", "east": "west", "west": "east"}
_LONG_MULTIPLE = 1.4  # a wall's face is at least this long, in lengths of a rack symbol
_RACK_TAG = re.compile(r"[A-Z]{1,4}[-. ]?\d{1,3}[A-Z]?")
_ARROW_MM = 5.0  # how far off a rack its front arrow may be drawn
_REVEAL = 0.6  # the deepest doorway closed across its face, in lengths of a rack symbol
_HATCH_MM = 3.0  # how far apart on paper a hatch's lines are at most
_HATCH_REACH_MM = 10.0  # how far along its slope a hatch's next line may be
_HATCH_LINES = 6  # a hatch has this many lines or more
_SLIT_MM = 1.0  # a room is never this narrow on paper
_TICK_END_MM = 2.5  # how far a dimension line may run on past its last tick
_LINING_MM = 1.5  # how far off a solid wall its lining may be drawn
_SOLID_SHARE = 0.35  # a room with solid walls has at least this much of them
_DASH_MM = 4.0  # a dash is no longer than this
_SHALLOW_MM = 0.8  # the least depth of a box on a wall, such as a busbar or a panel
_SOLID_EDGE_MM = 3.0  # shorter ones are an arrowhead's or a letter's
_POINT_MM = 0.1  # how far off on paper a line may be read
_FLAT_MM2 = 0.001  # twice the area of three points this small: they are in line


@dataclass(frozen=True, slots=True)
class Quantity:
    """One line of a takeoff's quantities: the ``kind`` of thing, the ``item`` (a rack type, a
    footprint, a door width), how many or how much in ``unit`` (``ea``, ``m`` or ``m2``), the
    names it covers and the least ``confidence`` among them, None for what isn't detected as an
    object (a door, the room)."""

    kind: str
    item: str
    quantity: int | float
    unit: str = "ea"
    names: tuple[str, ...] = ()
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class Takeoff:
    """A room recreated from a sheet: the native ``layout`` and its ``openings``; what was
    detected, on the sheet (``detections``: racks and objects in the room, with their
    confidence; ``elsewhere``: copies outside it, such as the legend's); the room's box on the
    sheet; the ``calibration``; the ``notes`` of what was assumed or left out; the solid
    linework in the room that nothing explains (``unexplained``, on the sheet); the ``trays``
    over it on the sheet, by the name of their pathway in the layout; and the ``heights`` read
    from a rack elevation, by rack."""

    layout: Layout
    openings: tuple[WallOpening, ...]
    detections: tuple[Detection, ...]
    elsewhere: tuple[Detection, ...]
    room_mm: Box
    calibration: Calibration
    page: int = 0
    notes: tuple[str, ...] = ()
    names: dict[str, Detection] = field(default_factory=dict, repr=False)
    unexplained: tuple[Segment, ...] = field(default=(), repr=False)
    trays: dict[str, TrayRun] = field(default_factory=dict, repr=False)
    heights: dict[str, RackHeight] = field(default_factory=dict, repr=False)

    def quantities(self) -> tuple[Quantity, ...]:
        """What the room holds, counted: racks by type, other objects by kind and footprint (to
        the nearest 10 mm), doors by width, the length of tray by width, then the room's floor
        area and the length of its walls along their inside face, doorways included. Copies
        outside the room (``elsewhere``) aren't counted.

        >>> from ictdesign.takeoff import Example, recreate, revit_sheet
        >>> s = revit_sheet(5)
        >>> for q in recreate(s.pdf, [Example("rack", s.example)]).quantities()[:2]:
        ...     print(q.quantity, q.unit, q.kind, q.item)
        6 ea rack Cabinet, 42U, 600 × 1070 mm
        1 ea column 300 × 300 mm
        """
        groups: dict[tuple[str, str], list[str]] = defaultdict(list)
        models = {r.rack.name: r.rack.rack_type.model for r in self.layout.racks}
        for name, d in self.names.items():
            if d.kind == "rack":
                item = models[name]
            else:
                w, h = (round(v * self.calibration.ratio / 10) * 10 for v in d.box_mm[2:])
                item = f"{max(w, h)} × {min(w, h)} mm"
            groups[d.kind, item].append(name)
        out = [Quantity(kind, item, len(names), "ea", tuple(names),
                        min(self.names[n].confidence for n in names))
               for (kind, item), names in groups.items()]  # fmt: skip
        out.sort(key=lambda q: (q.kind != "rack", q.kind == "unidentified", q.kind, q.item))
        doors: dict[float, list[str]] = defaultdict(list)
        for o in self.openings:
            doors[o.width_mm].append(o.name)
        out += [Quantity("door", f"{width:g} mm wide", len(names), "ea", tuple(names))
                for width, names in sorted(doors.items())]  # fmt: skip
        runs: dict[float, list[Pathway]] = defaultdict(list)
        for way in self.layout.pathways:
            runs[way.width_mm].append(way)
        out += [Quantity("tray", f"ladder, {fmt(width, 'width_mm')} wide",
                         round(sum(math.dist(*w.points) for w in ways) / 1000, 2), "m",
                         tuple(w.name for w in ways),
                         min(self.trays[w.name].confidence for w in ways))
                for width, ways in sorted(runs.items())]  # fmt: skip
        floor = self.layout.floor
        around = sum(w.length_mm for w in walls(floor.outline)) / 1000
        return (*out, Quantity("room", "floor area", round(floor.area_m2, 2), "m2"),
                Quantity("room", "wall length, inside face", round(around, 2), "m"))  # fmt: skip

    def uncertainty_mm(self, length_mm: float) -> float:
        """How far off a length measured on the recreated layout may be: both of its ends as
        read on paper, and the scale's own spread."""
        c = self.calibration
        return 2 * _POINT_MM * c.ratio + c.spread_share * length_mm

    def clearances(self, required: Clearance | str = DEFAULT) -> list[Clear]:
        """The clear distance in front of and behind each rack, held against ``required``. Where
        lines that nothing explains stand in the space, it is ``unknown``, never ``met``."""
        from ..spaces.clearances import clearance

        need = clearance(required) if isinstance(required, str) else required
        found = clear(self.layout, need,
                      uncertainty_mm=self.uncertainty_mm(max(need.front_mm, need.rear_mm)),
                      confidence={n: d.confidence for n, d in self.names.items()})  # fmt: skip
        return [replace(c, outcome="unknown", against=_UNEXPLAINED)
                if c.outcome == "met" and self._crossed(c) else c for c in found]  # fmt: skip

    def _crossed(self, c: Clear) -> bool:
        """Whether unexplained lines are in the space ``c`` asks for."""
        d = self.names[c.rack]
        x, y, w, h = d.box_mm
        side = d.facing if c.side == "front" else _OPPOSITE[d.facing]
        deep = c.required_mm / self.calibration.ratio
        zx, zy, zw, zh = {
            "south": (x, y + h, w, deep),
            "north": (x, y - deep, w, deep),
            "east": (x + w, y, deep, h),
            "west": (x - deep, y, deep, h),
        }[side]
        t = 0.3
        return any(max(s.a[0], s.b[0]) > zx + t and min(s.a[0], s.b[0]) < zx + zw - t
                   and max(s.a[1], s.b[1]) > zy + t and min(s.a[1], s.b[1]) < zy + zh - t
                   for s in self.unexplained)  # fmt: skip

    def problems(self, required: Clearance | str = DEFAULT) -> list[Problem]:
        """The scale's problems and the clearances missed or too close to call: warnings, since
        they rest on a detection."""
        return [*self.calibration.problems,
                *problems(self.clearances(required), detected=True)]  # fmt: skip


# --- the room ----------------------------------------------------------------------------------


class _Room(NamedTuple):
    """A room's outline on the sheet, the lightest pen its walls are drawn with, and the pen
    that marks what the view cuts (infinite when no pen does)."""

    outline: tuple[Point, ...]
    pen: float
    cut_pen: float


def _levels(values: list[float]) -> list[float]:
    """Values that are one line's, merged."""
    out: list[list[float]] = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= 2 * TOL_MM:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(g) / len(g) for g in out]


def _spans(lines: list[Segment], axis: int, bridge: float) -> dict[float, list[Point]]:
    """The level (axis 0) or upright (axis 1) lines as drawn spans on each merged coordinate,
    gaps up to ``bridge`` closed."""
    own = sorted(((s.a[1 - axis] + s.b[1 - axis]) / 2, min(s.a[axis], s.b[axis]),
                  max(s.a[axis], s.b[axis])) for s in lines
                 if abs(s.a[1 - axis] - s.b[1 - axis]) <= TOL_MM
                 and s.length_mm > 0.15)  # fmt: skip
    places = [at for at, _, _ in own]
    out: dict[float, list[Point]] = {}
    for at in _levels(places):
        first, last = at - 2 * TOL_MM, at + 2 * TOL_MM
        near = own[bisect_left(places, first) : bisect_right(places, last)]
        spans = sorted((lo, hi) for _, lo, hi in near)
        joined: list[Point] = []
        for lo, hi in spans:
            if joined and lo <= joined[-1][1] + bridge:
                joined[-1] = (joined[-1][0], max(joined[-1][1], hi))
            else:
                joined.append((lo, hi))
        out[at] = joined
    return out


def _room(sheet: Sheet, racks: list[Detection], pen: float) -> tuple[Point, ...] | None:
    """The outline round the racks that lines at least about ``pen`` wide close, or None."""
    lines = [s for s in sheet.segments if s.width_mm >= pen * 0.95
             and min(abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])) <= TOL_MM]  # fmt: skip
    bridge = _DOORWAY_MULTIPLE * max(max(d.box_mm[2:]) for d in racks)
    return _closed(sheet, racks, _spans(lines, 0, bridge), _spans(lines, 1, bridge))


def _closed(sheet: Sheet, racks: list[Detection], level: dict[float, list[Point]],
            upright: dict[float, list[Point]], slit_mm: float = 0.0,
            solids: Sequence[Sequence[Point]] = (),
            ) -> tuple[Point, ...] | None:  # fmt: skip
    """The outline round the racks that level and upright spans close, or None. Nothing passes
    a gap narrower than ``slit_mm``, such as the one between a wall and its lining, or through
    one of the ``solids``."""
    if len(level) < 2 or len(upright) < 2:
        return None
    ends = [e for spans in level.values() for s in spans for e in s]
    tops = [e for spans in upright.values() for s in spans for e in s]
    xs, ys = _levels([*upright, *ends]), _levels([*level, *tops])

    beside: dict[tuple[int, float], list[Point]] = {}

    def drawn(axis: int, at: float, lo: float, hi: float) -> bool:
        if (axis, at) not in beside:
            beside[axis, at] = [s for k, v in (level, upright)[axis].items()
                                if abs(k - at) <= 3 * TOL_MM for s in v]  # fmt: skip
        mid = (lo + hi) / 2
        return any(a <= mid <= b for a, b in beside[axis, at])

    def cell(p: Point) -> tuple[int, int]:
        return (sum(x <= p[0] for x in xs) - 1, sum(y <= p[1] for y in ys) - 1)

    fills = [(f, box) for f in solids if max((box := _bounds(f))[2:]) >= _SOLID_EDGE_MM]
    columns: dict[int, list[tuple[Sequence[Point], Box]]] = {}

    def filled(at: tuple[int, int]) -> bool:
        i, j = at
        if not (0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1):
            return False
        x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        if i not in columns:
            # A solid as wide as the column: an arrowhead in it is no wall.
            columns[i] = [(f, b) for f, b in fills if b[0] <= xs[i] + TOL_MM
                          and xs[i + 1] - TOL_MM <= b[0] + b[2]]  # fmt: skip
        return any(by <= y <= by + h and _within((x, y), f) for f, (_, by, _, h) in columns[i])

    start = cell(racks[0].center_mm)
    seen, todo = {start}, [start]
    while todo:
        i, j = todo.pop()
        if not (0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1):
            return None  # it leaks out of the drawing: this pen closes nothing round the racks
        x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[j + 1]
        for step, walled in (((i - 1, j), drawn(1, x0, y0, y1)),
                             ((i + 1, j), drawn(1, x1, y0, y1)),
                             ((i, j - 1), drawn(0, y0, x0, x1)),
                             ((i, j + 1), drawn(0, y1, x0, x1))):  # fmt: skip
            if not walled and step not in seen and not filled(step):
                seen.add(step)
                todo.append(step)
    if slit_mm:
        seen = _open(seen, start, xs, ys, slit_mm)
    if not any(cell(d.center_mm) in seen for d in racks):
        return None
    area = sum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) for i, j in seen)
    if area > 0.5 * sheet.size_mm[0] * sheet.size_mm[1]:
        return None  # the sheet's own border
    return _trace(seen, xs, ys)


def _open(cells: set[tuple[int, int]], start: tuple[int, int], xs: list[float], ys: list[float],
          slit_mm: float) -> set[tuple[int, int]]:  # fmt: skip
    """The cells joined to ``start`` once those in a run narrower than ``slit_mm`` are dropped."""

    def narrow(c: tuple[int, int], axis: int) -> bool:
        lo = hi = c[axis]
        at = xs if axis == 0 else ys
        while ((lo - 1, c[1]) if axis == 0 else (c[0], lo - 1)) in cells:
            lo -= 1
        while ((hi + 1, c[1]) if axis == 0 else (c[0], hi + 1)) in cells:
            hi += 1
        return at[hi + 1] - at[lo] < slit_mm

    wide = {c for c in cells if not narrow(c, 0) and not narrow(c, 1)}
    kept, todo = {start}, [start]
    while todo:
        i, j = todo.pop()
        for c in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
            if c in wide and c not in kept:
                kept.add(c)
                todo.append(c)
    return kept


def _trace(cells: set[tuple[int, int]], xs: list[float], ys: list[float]) -> tuple[Point, ...]:
    """The outer edge of a set of grid cells, its straight runs joined, from the top left."""
    nexts: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for i, j in cells:
        for other, a, b in (((i, j - 1), (i, j), (i + 1, j)),
                            ((i + 1, j), (i + 1, j), (i + 1, j + 1)),
                            ((i, j + 1), (i + 1, j + 1), (i, j + 1)),
                            ((i - 1, j), (i, j + 1), (i, j))):  # fmt: skip
            if other not in cells:
                nexts[a].append(b)
    first = min(nexts, key=lambda n: (n[1], n[0]))
    ring, at = [first], nexts[first].pop()
    while at != first:
        ring.append(at)
        at = nexts[at].pop()
    pts = [(xs[i], ys[j]) for i, j in ring]
    keep = [q for p, q, r in zip(pts[-1:] + pts[:-1], pts, pts[1:] + pts[:1], strict=True)
            if (q[0] - p[0]) * (r[1] - q[1]) != (q[1] - p[1]) * (r[0] - q[0])]  # fmt: skip
    return tuple(keep)


def _solid_edges(sheet: Sheet) -> list[Segment]:
    return [Segment(a, b, 0.0, "") for shape in sheet.solids
            for a, b in itertools.pairwise((*shape, shape[0]))
            if math.dist(a, b) >= _SOLID_EDGE_MM]  # fmt: skip


def _solid_share(sheet: Sheet, outline: Sequence[Point]) -> float:
    """How much of an outline runs along solids, within a wall lining's thickness."""
    rows = [_spans(_solid_edges(sheet), axis, 0.0) for axis in (0, 1)]
    along = total = 0.0
    for a, b in itertools.pairwise((*outline, outline[0])):
        k = 0 if abs(a[1] - b[1]) < abs(a[0] - b[0]) else 1
        lo, hi = sorted((a[k], b[k]))
        total += hi - lo
        along += max((sum(max(0.0, min(hi, q) - max(lo, p)) for p, q in spans)
                      for at, spans in rows[k].items() if abs(at - a[1 - k]) <= _LINING_MM),
                     default=0.0)  # fmt: skip
    return along / total


def _dashes(sheet: Sheet, axis: int) -> set[Segment]:
    """The level (axis 0) or upright (axis 1) strokes that are dashes of a dashed line."""
    rows: dict[tuple[int, tuple], list[Segment]] = defaultdict(list)
    for s in sheet.segments:
        if s.length_mm <= _DASH_MM and abs(s.a[1 - axis] - s.b[1 - axis]) <= TOL_MM:
            rows[round(s.a[1 - axis] / TOL_MM), s.style].append(s)
    out = set()
    for (at, style), row in rows.items():
        near = [s for k in (at - 1, at, at + 1) for s in rows.get((k, style), ())]
        los = sorted(min(s.a[axis], s.b[axis]) for s in near)
        his = sorted(max(s.a[axis], s.b[axis]) for s in near)

        def any_in(at: list[float], lo: float, hi: float) -> bool:
            n = bisect_right(at, lo)
            return n < len(at) and at[n] < hi

        for s in row:  # as _dash says it, by looking up what follows and what leads
            lo, hi = sorted((s.a[axis], s.b[axis]))
            if any_in(los, hi + 0.3, hi + 2.5) or any_in(his, lo - 2.5, lo - 0.3):
                out.add(s)
    return out


class _Notes(NamedTuple):
    """What on a sheet is drawn in long lines but is no wall: dimensions, by their ticks, and
    the leaves of open doors, by their swings. Found once for a sheet."""

    marks: dict[tuple[int, int], list[Point]]  # by the square millimeter they are in
    arcs: list["_Arc"]

    @classmethod
    def of(cls, sheet: Sheet) -> "_Notes":
        marks: dict[tuple[int, int], list[Point]] = defaultdict(list)
        for m in ticks(sheet):
            marks[math.floor(m[0]), math.floor(m[1])].append(m)
        return cls(dict(marks), _quarter_circles(sheet))

    def dimension(self, s: Segment, axis: int) -> bool:
        """Whether a line runs from tick to tick."""
        reach = math.ceil(_TICK_END_MM)

        def ticked(e: Point) -> bool:
            i, j = math.floor(e[0]), math.floor(e[1])
            return any(abs(m[1 - axis] - s.a[1 - axis]) <= 0.2
                       and abs(m[axis] - e[axis]) <= _TICK_END_MM
                       for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                       for m in self.marks.get((i + dx, j + dy), ()))  # fmt: skip

        return s.length_mm > 5 and ticked(s.a) and ticked(s.b)

    def leaf(self, s: Segment) -> bool:
        """Whether a line is a side of an open door: from the end of its swing to the wall."""
        return any(0.95 * c.radius <= s.length_mm <= 1.25 * c.radius
                   and min(math.dist(p, e) for p in (s.a, s.b) for e in c.ends) <= 0.06 * c.radius
                   for c in self.arcs)  # fmt: skip


def _long_lines(
    sheet: Sheet, racks: list[Detection], axis: int, notes: _Notes
) -> dict[float, list[Point]]:
    """What may be a wall's face where no pen tells walls apart: the lines much longer than a
    rack and the edges of solids, with the shorter pieces in line beside them, by coordinate."""
    symbol = max(max(d.box_mm[2:]) for d in racks)
    dashes = _dashes(sheet, axis)  # a clearance zone's or a hidden edge's, never a wall's
    lines = [s for s in sheet.segments if s not in dashes
             and not any(_holds(d.box_mm, s) for d in racks)
             and not notes.dimension(s, axis) and not notes.leaf(s)]  # fmt: skip
    edges = _solid_edges(sheet)
    solid = [(k, *span) for k, spans in _spans(edges, axis, 0.0).items() for span in spans]
    reach = _DOORWAY_MULTIPLE * symbol
    out = {}
    for at, spans in _spans([*lines, *edges], axis, 0.05).items():
        drawn = [s for s in spans if s[1] - s[0] >= 1]
        beside = [(lo, hi) for k, lo, hi in solid if abs(at - k) <= 2 * TOL_MM]
        kept = [s for s in drawn if s[1] - s[0] >= _LONG_MULTIPLE * symbol
                or any(lo < s[1] and hi > s[0] for lo, hi in beside)]  # fmt: skip
        # A short piece counts beside a long one: the wall's end past a door.
        for row in (drawn, drawn[::-1]):
            for s in row:
                if s not in kept and any(max(s[0] - k[1], k[0] - s[1]) <= reach for k in kept):
                    kept.append(s)
        if kept:
            out[at] = sorted(kept)
    return out


def _filled_room(sheet: Sheet, racks: list[Detection], notes: _Notes) -> tuple[Point, ...] | None:
    """The room inside solid walls, as AutoCAD sheets often draw them: closed by long lines and
    solids' edges, with the narrowest doorways bridged that close it. An alcove wider than the
    door stays part of the room."""
    level, upright = (_long_lines(sheet, racks, axis, notes) for axis in (0, 1))
    symbol = max(max(d.box_mm[2:]) for d in racks)
    widest = _DOORWAY_MULTIPLE * symbol

    def bridged(rows: dict[float, list[Point]], across: dict[float, list[Point]],
                gap: float) -> dict[float, list[Point]]:  # fmt: skip
        """The spans with gaps up to ``gap`` closed, between two or on to a line across."""
        out = {}
        for at, spans in rows.items():
            stops = [k for k, v in across.items() if any(a - 0.5 <= at <= b + 0.5 for a, b in v)]
            joined: list[Point] = []
            for lo, hi in spans:
                before = [k for k in stops if lo - gap <= k < lo]
                after = [k for k in stops if hi < k <= hi + gap]
                lo, hi = max(before, default=lo), min(after, default=hi)
                if joined and lo <= joined[-1][1] + gap:
                    joined[-1] = (joined[-1][0], max(joined[-1][1], hi))
                else:
                    joined.append((lo, hi))
            out[at] = joined
        return out

    found: list[tuple[Point, ...]] = []
    for n in range(10):
        gap = widest * n / 9
        outline = _closed(sheet, racks, bridged(level, upright, gap),
                          bridged(upright, level, gap), _SLIT_MM, sheet.solids)  # fmt: skip
        if outline is None or min(_bounds(outline)[2:]) <= symbol:
            continue
        # A doorway first closed across its back is closed across the face of the wall instead.
        if not found or (polygon_area(found[0]) - polygon_area(outline)
                         <= _REVEAL * symbol * widest):  # fmt: skip
            found.append(outline)
    if not found:
        return None
    best = min(found, key=polygon_area)
    return best if _solid_share(sheet, best) >= _SOLID_SHARE else None


def _find_room(sheet: Sheet, racks: list[Detection], notes: _Notes) -> _Room:
    """The room round the racks: closed by the heaviest line weight that closes one, else by
    solid walls."""
    pens = sorted({round(s.width_mm, 3) for s in sheet.segments if s.length_mm > 5}, reverse=True)
    symbol = max(max(d.box_mm[2:]) for d in racks)
    filled = _filled_room(sheet, racks, notes) if sheet.solids else None
    for pen in pens:
        outline = _room(sheet, racks, pen)
        if outline is None:
            continue
        _x, _y, w, h = _bounds(outline)
        if min(w, h) <= symbol:  # a rack's own outline
            continue
        if filled and _solid_share(sheet, outline) < _solid_share(sheet, filled) - TOL_MM:
            break  # the pen closed across a wall: where walls are filled, those are surer
        return _Room(outline, pen, pen)
    if filled is not None:
        return _Room(filled, min(pens), math.inf)
    raise TakeoffError("No wall lines close a room round the racks. A room with sloping or "
                       "curved walls, or one open to a corridor, isn't read yet.")  # fmt: skip


def _bounds(outline: Sequence[Point]) -> Box:
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


# --- what else is there ------------------------------------------------------------------------


def _regular(at: list[float]) -> bool:
    """Whether three or more lines are evenly spaced (some may be missing): a floor pattern."""
    gaps = [b - a for a, b in itertools.pairwise(at)]
    if len(gaps) < 2:
        return False
    step = min(gaps)
    return step > 2 and all(abs(g / step - round(g / step)) * step < 0.3 for g in gaps)


def _holds(box: Box, s: Segment, slack: float = 0.2) -> bool:
    x, y, w, h = box
    return all(x - slack <= p[0] <= x + w + slack and y - slack <= p[1] <= y + h + slack
               for p in (s.a, s.b))  # fmt: skip


def _dash(s: Segment, group: list[Segment]) -> bool:
    """Whether a stroke is one dash of a dashed line: something overhead or hidden. Another of
    much the same length follows or leads it in line, a small gap away."""
    if s.length_mm > _DASH_MM:
        return False
    ux, uy = (s.b[0] - s.a[0]) / s.length_mm, (s.b[1] - s.a[1]) / s.length_mm
    for t in group:
        if t is s or t.length_mm > _DASH_MM:
            continue
        ends = [((p[0] - s.a[0]) * ux + (p[1] - s.a[1]) * uy,
                 abs((p[0] - s.a[0]) * uy - (p[1] - s.a[1]) * ux)) for p in (t.a, t.b)]  # fmt: skip
        if max(e[1] for e in ends) > 2 * TOL_MM:
            continue
        lo, hi = min(e[0] for e in ends), max(e[0] for e in ends)
        if 0.3 < lo - s.length_mm < 2.5 or 0.3 < -hi < 2.5:
            return True
    return False


def _hatching(group: list[Segment]) -> set[Segment]:
    """The strokes of a hatched area: sloping, parallel, close together and evenly spaced. A
    drafter fills a zone with them; they are no object's outline."""
    out: set[Segment] = set()
    slopes: dict[int, list[tuple[float, float, Segment]]] = defaultdict(list)
    for s in group:
        turn = math.degrees(math.atan2(s.b[1] - s.a[1], s.b[0] - s.a[0])) % 180
        for slope in (45, 135):
            if abs(turn - slope) <= 5:
                u, v = math.cos(math.radians(slope)), math.sin(math.radians(slope))
                mid = (s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2
                slopes[slope].append((mid[1] * u - mid[0] * v, mid[0] * u + mid[1] * v, s))
    for rows in slopes.values():
        if len(rows) < _HATCH_LINES:
            continue
        for at, along, s in rows:
            near = [o - at for o, a, _ in rows if abs(o - at) <= 2 * _HATCH_MM + 0.1
                    and abs(a - along) <= _HATCH_REACH_MM]  # fmt: skip
            if any(0.3 <= abs(g) <= _HATCH_MM and any(
                    abs(h - k * g) <= 0.1 for h in near)
                   for g in near for k in (-1, 2)):  # fmt: skip
                out.add(s)
    return out


def _mounted(lines: list[Segment], walls_: list[Segment]) -> list[Box]:
    """The boxes that stand against a wall of the room: two lines out from the wall and one that
    joins their ends. The wall, or its lining, is the fourth side, and may hide the box's own."""
    out = []
    for axis in (0, 1):
        faces, sides = _spans(lines, axis, 2 * TOL_MM), _spans(lines, 1 - axis, 2 * TOL_MM)
        for wall in walls_:
            at = wall.a[1 - axis]
            if abs(at - wall.b[1 - axis]) > TOL_MM:
                continue
            ends = sorted((wall.a[axis], wall.b[axis]))
            for face, spans in faces.items():
                deep = abs(face - at)
                if not _SHALLOW_MM <= deep:
                    continue
                near, far = sorted((face, at))
                out_from = [
                    v
                    for v, runs in sides.items()
                    if any(
                        lo <= near + 0.3 + (_LINING_MM if near == at else 0)
                        and hi >= far - 0.3 - (_LINING_MM if far == at else 0)
                        for lo, hi in runs
                    )
                ]
                for lo, hi in spans:
                    if lo < ends[0] - 0.3 or hi > ends[1] + 0.3 or hi - lo < _SHALLOW_MM:
                        continue
                    if all(any(abs(v - e) <= 0.3 for v in out_from) for e in (lo, hi)):
                        out.append((lo, near, hi - lo, far - near) if axis == 0
                                   else (near, lo, far - near, hi - lo))  # fmt: skip
    return out


def _rectangles(sheet: Sheet, room: Sequence[Point], known: list[Detection], wall_pen: float,
                cut_pen: float, explained: Collection[Segment] = (),
                ) -> tuple[list[Detection], list[Segment]]:  # fmt: skip
    """Closed rectangles in the room that are no known symbol, the outermost of each, and the
    linework left over that nothing explains: not a wall, a floor pattern or a dashed line. One
    drawn at ``cut_pen`` or heavier is cut by the view, as a column is. What hangs on a wall,
    as a panel or a busbar does, counts with its wall for a side (``_mounted``). The
    ``explained`` strokes are left out."""
    x, y, w, h = _bounds(room)
    inside = Linework(sheet.segments).inside((x, y, w, h))

    def of_known(s: Segment) -> bool:
        return any(_holds(d.box_mm, s) for d in known)

    def in_room(s: Segment) -> bool:
        """Not behind a wall, where an outline with an alcove leaves its box some corners."""
        mid = ((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2)
        return any(_within((mid[0] + dx, mid[1] + dy), room)
                   for dx, dy in ((0, 0), (0.2, 0), (-0.2, 0), (0, 0.2), (0, -0.2)))  # fmt: skip

    edges = [Segment(a, b, wall_pen, "") for a, b in itertools.pairwise((*room, room[0]))]
    walls_ = Linework(edges)
    looks: dict[tuple, list[Segment]] = defaultdict(list)
    for s in inside:
        on_wall = s.width_mm >= wall_pen * 0.95 and walls_.covered(s, look=False) > 0.9
        if not of_known(s) and not on_wall and s not in explained:
            looks[s.style].append(s)
    out: list[Detection] = []
    loose: list[Segment] = []
    for style, group in sorted(looks.items(), reverse=True):
        level = _spans(group, 0, 2 * TOL_MM)
        upright = _spans(group, 1, 2 * TOL_MM)
        if _regular(sorted(level)) and _regular(sorted(upright)):
            continue
        hatched = _hatching(group)
        loose += [s for s in group if s not in hatched and not _dash(s, group)]
        for (y0, tops), (y1, feet) in itertools.combinations(sorted(level.items()), 2):
            if y1 - y0 < 3:
                continue
            for a, b in tops:
                sides = [v for v, spans in upright.items() if a - 0.3 <= v <= b + 0.3
                         and any(p <= y0 + 0.3 and q >= y1 - 0.3 for p, q in spans)
                         and any(p - 0.3 <= v <= q + 0.3 for p, q in feet)]  # fmt: skip
                if len(sides) < 2 or max(sides) - min(sides) < 3:
                    continue
                x0, x1 = min(sides), max(sides)
                if not any(p <= x0 + 0.3 and q >= x1 - 0.3 for p, q in feet):
                    continue
                cut = style[0] >= cut_pen * 0.95
                out.append(Detection("column" if cut else "unidentified",
                                     (x0, y0, x1 - x0, y1 - y0), method="rectangle"))  # fmt: skip
    out += [Detection("unidentified", b, method="rectangle") for b in _mounted(loose, edges)]
    out.sort(key=lambda d: -d.box_mm[2] * d.box_mm[3])
    kept: list[Detection] = []
    for d in out:
        cx, cy = d.center_mm
        if not any(k.box_mm[0] <= cx <= k.box_mm[0] + k.box_mm[2]
                   and k.box_mm[1] <= cy <= k.box_mm[1] + k.box_mm[3] for k in kept):  # fmt: skip
            kept.append(replace(d, name=word_in(d.box_mm, sheet)))
    left = [s for s in join(loose) if not any(_holds(k.box_mm, s) for k in kept)
            and walls_.covered(s, look=False) < 0.9 and in_room(s)]  # fmt: skip
    return kept, left


@dataclass(frozen=True, slots=True)
class _Arc:
    """A quarter circle: its center and ends (mm on the sheet) and radius."""

    center: Point
    ends: tuple[Point, Point]
    radius: float


def _circle(a: Point, b: Point, c: Point) -> tuple[Point, float] | None:
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < _FLAT_MM2:
        return None
    s = [p[0] ** 2 + p[1] ** 2 for p in (a, b, c)]
    x = (s[0] * (b[1] - c[1]) + s[1] * (c[1] - a[1]) + s[2] * (a[1] - b[1])) / d
    y = (s[0] * (c[0] - b[0]) + s[1] * (a[0] - c[0]) + s[2] * (b[0] - a[0])) / d
    return (x, y), math.dist((x, y), a)


def _quarter_circles(sheet: Sheet) -> list[_Arc]:
    """The quarter circles on the sheet, put together from the short pieces they plot as."""

    def key(p: Point) -> tuple[int, int]:
        return round(p[0] * 10), round(p[1] * 10)

    at: dict[tuple[int, int], list[int]] = defaultdict(list)
    short = [
        s
        for s in sheet.segments
        if 0.3 < s.length_mm < 15 and min(abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])) > 0.02
    ]
    for n, s in enumerate(short):
        for p in (s.a, s.b):
            for dx, dy in itertools.product((-1, 0, 1), repeat=2):
                k = key(p)
                at[(k[0] + dx, k[1] + dy)].append(n)
    seen: set[int] = set()
    out = []
    for n in range(len(short)):
        if n in seen:
            continue
        chain, todo = {n}, [n]
        while todo:
            s = short[todo.pop()]
            for p in (s.a, s.b):
                for m in at[key(p)]:
                    if m not in chain and _turns(s, short[m]) < 30:
                        chain.add(m)
                        todo.append(m)
        seen |= chain
        if len(chain) < 5:
            continue
        pts = [p for m in chain for p in (short[m].a, short[m].b)]
        a = max(pts, key=lambda p: math.dist(p, pts[0]))
        b = max(pts, key=lambda p: math.dist(p, a))
        mid = min(pts, key=lambda p: abs(math.dist(p, a) - math.dist(p, b)))
        if (fit := _circle(a, mid, b)) is None:
            continue
        center, r = fit
        if max(abs(math.dist(p, center) - r) for p in pts) > 0.02 * r + TOL_MM:
            continue
        sweep = 2 * math.degrees(math.asin(min(1.0, math.dist(a, b) / 2 / r)))
        if 80 <= sweep <= 100:
            out.append(_Arc(center, (a, b), r))
    return out


def _turns(a: Segment, b: Segment) -> float:
    """The angle between two segments' directions, degrees."""
    u = math.atan2(a.b[1] - a.a[1], a.b[0] - a.a[0])
    v = math.atan2(b.b[1] - b.a[1], b.b[0] - b.a[0])
    return abs((math.degrees(u - v) + 90) % 180 - 90)


def _doors(arcs: list[_Arc], outline: Sequence[Point], ratio: float, to_model) -> list[WallOpening]:
    """The quarter circles hinged on one of the room's walls, as doors."""
    out: list[WallOpening] = []
    room = walls(outline)
    for arc in arcs:
        width = arc.radius * ratio
        if not 500 <= width <= 1500:
            continue
        hinge = to_model(arc.center)
        best = None
        for w, (closed, opened) in itertools.product(
                room, (arc.ends, arc.ends[::-1])):  # fmt: skip
            nx, ny = w.outward
            tx, ty = (w.end[0] - w.start[0]) / w.length_mm, (w.end[1] - w.start[1]) / w.length_mm

            def off(p: Point, w=w, nx=nx, ny=ny) -> float:
                return (p[0] - w.start[0]) * nx + (p[1] - w.start[1]) * ny

            def along(p: Point, w=w, tx=tx, ty=ty) -> float:
                return (p[0] - w.start[0]) * tx + (p[1] - w.start[1]) * ty

            shut, wide = to_model(closed), to_model(opened)
            # Hinge and shut end in the wall (up to 400 mm thick), the leaf square to it.
            if abs(off(hinge) - off(shut)) > 0.1 * width or not -50 <= off(hinge) <= 400:
                continue
            h, s = along(hinge), along(shut)
            if min(h, s) < -50 or max(h, s) > w.length_mm + 50:
                continue
            swing: Literal["in", "out"] = "out" if off(wide) > off(hinge) else "in"
            best = WallOpening(w.number, round(width), _DOOR_HEIGHT_MM, name=f"Door {len(out) + 1}",
                               offset_mm=round(max(0.0, min(h, s))),
                               hinge="start" if h < s else "end", swing=swing)  # fmt: skip
            break
        if best is not None:
            out.append(best)
    return out


# --- all of it ---------------------------------------------------------------------------------


def _type_of(width_mm: float, depth_mm: float, notes: list[str]) -> RackType:
    """The library's rack type with this footprint, else one made to measure."""
    for r in rack_types().values():
        if r.outer_width_mm and r.outer_depth_mm and (
                abs(width_mm / r.outer_width_mm - 1) <= SAME_SIZE_SHARE
                and abs(depth_mm / r.outer_depth_mm - 1) <= SAME_SIZE_SHARE):  # fmt: skip
            note = f"Racks taken as “{r.model}”, the library's type with that footprint."
            if note not in notes:
                notes.append(note)
            return r
    w, d = round(width_mm / 5) * 5.0, round(depth_mm / 5) * 5.0
    note = f"No rack type is {w:g} × {d:g} mm: made to measure, as 42U."
    if note not in notes:
        notes.append(note)
    return RackType(f"Measured, {w:g} × {d:g} mm", 42, outer_width_mm=w, outer_depth_mm=d,
                    source="Measured on the drawing")  # fmt: skip


def _front(d: Detection, sheet: Sheet) -> tuple[Detection, set[Segment]]:
    """A rack whose symbol looks the same turned round, faced to the side that has the front
    arrow: two short equal strokes that meet on the rack's middle line, just off its edge. Gives
    the arrow's strokes too."""
    w, h = d.box_mm[2:]
    cx, cy = d.center_mm
    k = 0 if d.facing in ("north", "south") else 1  # the axis along the rack's width
    half, middle = (h if k == 0 else w) / 2, (cx, cy)
    sides = set()
    arrow: set[Segment] = set()
    short = [s for s in sheet.segments if 0.8 <= s.length_mm <= 5
             and all(abs(p[k] - middle[k]) <= 4 for p in (s.a, s.b))
             and all(half < abs(p[1 - k] - middle[1 - k]) <= half + _ARROW_MM for p in (s.a, s.b))
             and min(abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])) > 0.4 * s.length_mm]  # fmt: skip
    for s, t in itertools.combinations(short, 2):
        for tip, end in ((s.a, s.b), (s.b, s.a)):
            for tip2, end2 in ((t.a, t.b), (t.b, t.a)):
                mirrored = (abs(end[k] + end2[k] - 2 * middle[k]) <= 0.6
                            and abs(end[1 - k] - end2[1 - k]) <= 0.3)  # fmt: skip
                if mirrored and math.dist(tip, tip2) <= 0.2 and abs(tip[k] - middle[k]) <= 0.3:
                    sides.add(tip[1 - k] > middle[1 - k])
                    arrow |= {s, t}
    if len(sides) != 1:
        return d, set()
    after = sides.pop()
    facing = ("south" if after else "north") if k == 0 else ("east" if after else "west")
    return replace(d, facing=facing, ambiguous=False), arrow


def _heights(sheet: Sheet, layout: Layout, box: Box, cal: Calibration,
             notes: list[str]) -> dict[str, RackHeight]:  # fmt: skip
    """Give each rack the height its elevation on the sheet shows, and the ones of the same type
    without an elevation that height too when those that have one agree. Returns the heights read,
    by rack."""
    types = {r.rack.name: r.rack.rack_type for r in layout.racks}
    sizes = {name: (m.outer_width_mm or 0.0, m.outer_depth_mm or 0.0) for name, m in types.items()}
    # A half-size print's scale texts are all wrong by the same factor as the plan's.
    # When only the plan's text is wrong, the elevation agrees with the plan at full size.
    texts = [e.ratio / cal.ratio for e in cal.evidence if e.kind == "text"]
    read: dict[str, RackHeight] = {}
    for print_scale in (1.0, *(t for t in texts if abs(t - 1) > SAME_SIZE_SHARE)):
        for h in rack_heights(sheet, sizes, box, print_scale=print_scale):
            read.setdefault(h.rack, h)
    by_model: dict[str, set[int]] = defaultdict(set)
    apart: dict[str, RackHeight] = {}
    if not any(n in {w.text for w in sheet.words} for n in types) and len(set(sizes.values())) == 1:
        # The plan names no rack: an elevation as wide as its racks shows them all the same.
        size = next(iter(sizes.values()))
        tags = {w.text: size for w in sheet.words if _RACK_TAG.fullmatch(w.text)}
        apart = {h.rack: h for h in rack_heights(sheet, tags, box)}
        by_model[layout.racks[0].rack.rack_type.model] = {h.height_mm for h in apart.values()}
    for name, h in read.items():
        by_model[types[name].model].add(h.height_mm)
    like: list[str] = []
    guessed: list[str] = []
    for r in layout.racks:
        name, model = r.rack.name, r.rack.rack_type
        same = by_model.get(model.model, set())
        if name in read:
            high = read[name].height_mm
        elif len(same) == 1:
            high = next(iter(same))
            like.append(name)
        else:
            guessed.append(name)
            continue
        if model.outer_height_mm != high:
            taller = replace(model, model=f"{model.model}, {high} mm high",
                             outer_height_mm=float(high))  # fmt: skip
            r.rack = replace(r.rack, rack_type=taller)
    if read:
        heights = ", ".join(f"{name} {h.height_mm} mm" for name, h in read.items())
        notes.append(f"Heights read from the rack elevation: {heights}.")
    if apart and like:
        shown = ", ".join(f"{n} {h.height_mm} mm" for n, h in apart.items())
        notes.append(f"The plan names no rack; the elevation shows {shown}, as wide as the plan's: "
                     "all taken as that high.")  # fmt: skip
    elif like:
        notes.append(f"No elevation shows {', '.join(like)}: taken as high as the others of the "
                     "same footprint.")  # fmt: skip
    if guessed:
        notes.append(f"No height was found for {', '.join(guessed)}: taken from the rack type.")
    return read or apart


def _flush(racks: list[PlacedRack], tol_mm: float) -> None:
    """Racks drawn side by side set flush and in line: apart, overlapping or out of line by no
    more than the drawing's own error. Each takes its place from the one before it."""
    for k in (0, 1):  # rows along x, then along y
        faces = ("north", "south") if k == 0 else ("east", "west")
        row = sorted((r for r in racks if r.facing in faces), key=lambda r: r.box_mm[k])
        for n, r in enumerate(row):
            for q in row[:n]:
                a, b = q.box_mm, r.box_mm
                if (abs(b[k] - a[k + 2]) <= tol_mm and abs(b[1 - k] - a[1 - k]) <= tol_mm
                        and abs(b[3 - k] - a[3 - k]) <= tol_mm):  # fmt: skip
                    if k == 0:
                        r.x_mm, r.y_mm = a[2], a[1]
                    else:
                        r.x_mm, r.y_mm = a[0], a[3]


def recreate(pdf: bytes | str | Path, examples: Sequence[Example] = (), *, page: int = 0,
             detector: Detector | None = None, ratio: float | None = None,
             tray_above_rack_mm: float = TRAY_ABOVE_RACK_MM) -> Takeoff:  # fmt: skip
    """The telecom room on a plan sheet as native objects.

    Parameters
    ----------
    pdf
        The PDF's bytes or path: vector, from any program.
    examples
        A box round one copy of each symbol to find, at least a rack.
    page
        The page, from 0.
    detector
        Another detector, instead of ``SignatureDetector(examples)``.
    ratio
        The scale (model mm in a paper mm) when you know it, instead of the sheet's.
    tray_above_rack_mm
        The gap from the top of the tallest rack to the underside of the trays, which a plan
        doesn't give. The default is 300 mm, as ``planning.fit`` places a row's tray.

    Returns
    -------
    Takeoff
        The layout, and what it rests on.

    Raises
    ------
    TakeoffError
        If the page is a scan, no rack is found, no room closes round them or nothing gives
        the scale.
    """
    sheet = read_sheet(pdf, page)
    if not sheet.segments:
        raise TakeoffError("The page has no linework: it is a scan, which isn't read yet.")
    found = (detector or SignatureDetector(examples)).detect(sheet)
    racks = [d for d in found if d.kind == "rack"]
    if not racks:
        raise TakeoffError("No rack was found: check the example's box and facing.")
    # The room with the most racks in it. The legend's symbol stands in none.
    best: _Room | None = None
    most: list[Detection] = []
    left = sorted(racks, key=lambda d: any(overlap(d.box_mm, e.box_mm) > 0.5 for e in examples))
    failed: TakeoffError | None = None
    sight = _Notes.of(sheet)
    while left:
        try:
            # Round this rack; the others' outlines are told from walls by knowing them.
            room = _find_room(sheet, [left[0], *(d for d in found if d is not left[0])], sight)
        except TakeoffError as e:
            failed = e
            left = left[1:]
            continue
        within = [d for d in left if _within(d.center_mm, room.outline)]
        if len(within) > len(most):
            best, most = room, within
        left = [d for d in left[1:] if d not in within]
    if best is None:
        raise failed or TakeoffError("No room was found round the racks.")
    outline = best.outline
    box = _bounds(outline)
    elsewhere = [d for d in found if not _within(d.center_mm, outline)]
    fronts = [_front(d, sheet) if d.ambiguous else (d, set())
              for d in found if d not in elsewhere]  # fmt: skip
    here = [d for d, _ in fronts]
    arrows = {s for _, strokes in fronts for s in strokes}

    sizes = {(round(w, 2), round(h, 2)) if d.facing in ("north", "south")
             else (round(h, 2), round(w, 2)) for d in most for w, h in (d.box_mm[2:],)}  # fmt: skip
    if ratio is None:
        cal = settle(evidence(sheet, box, racks=sizes))
    else:
        cal = Calibration(float(ratio), "given", 0.0, ())

    def to_model(p: Point) -> Point:
        return (p[0] - box[0]) * cal.ratio, (p[1] - box[1]) * cal.ratio

    others, loose = _rectangles(sheet, outline, here, best.pen, best.cut_pen, arrows)
    notes: list[str] = ["North taken as up the page; facings are on the page."]
    floor = Floor("Recreated room", tuple((round(x), round(y)) for x, y in map(to_model, outline)))
    layout = Layout(floor, name=f"Recreated from page {page + 1}")
    names: dict[str, Detection] = {}
    detections: list[Detection] = []
    counts: dict[str, int] = defaultdict(int)
    for d in [*here, *others]:
        counts[d.kind] += 1
        name = d.name or f"{d.kind} {counts[d.kind]}"
        if name in names:
            notes.append(f"Two objects are named {name}; the second is {name} (2).")
            name = f"{name} (2)"
        d = replace(d, name=name)
        names[name] = d
        detections.append(d)
        x, y = to_model(d.box_mm[:2])
        w, h = d.box_mm[2] * cal.ratio, d.box_mm[3] * cal.ratio
        if d.kind == "rack":
            across, deep = (w, h) if d.facing in ("north", "south") else (h, w)
            model = _type_of(across, deep, notes)
            placed = PlacedRack(Rack(model, name=name), 0.0, 0.0, d.facing)
            pw, ph = placed.size_mm  # keep the middle where it was drawn
            placed.x_mm, placed.y_mm = round(x + (w - pw) / 2) + 0.0, round(y + (h - ph) / 2) + 0.0
            layout.racks.append(placed)
            if d.ambiguous:
                notes.append(f"{name}: its symbol looks the same turned round, so its front is "
                             "a guess.")  # fmt: skip
        else:
            shape = rect(round(x), round(y), round(w), round(h))
            floor.keepouts.append(Keepout(name, shape, d.kind))
    _flush(layout.racks, 2 * _POINT_MM * cal.ratio)
    heights = _heights(sheet, layout, box, cal, notes)
    unknown = [n for n, d in names.items() if d.kind == "unidentified"]
    if unknown:
        notes.append("Kept clear of but not identified: " + ", ".join(unknown) + ".")
    # Trays are looked for in the room only: a legend's or an elevation's lines are none.
    runs, pairs = find_trays(sheet, box, cal.ratio)
    pairs, zones = ([r for r in pairs if _beside(r, here) is b] for b in (False, True))
    shift = (0.0, 0.0)
    if not runs:
        runs, shift = _overhead(sheet, box, cal.ratio, notes)

    def from_view(p: Point) -> Point:
        mx, my = to_model((p[0] - shift[0], p[1] - shift[1]))
        return min(max(mx, 0.0), box[2] * cal.ratio), min(max(my, 0.0), box[3] * cal.ratio)

    trays = _trays(runs, layout, cal.ratio, from_view, tray_above_rack_mm, notes)
    loose = [s for s in loose if not any(r.holds(s) for r in (*runs, *pairs, *zones))]
    for r in pairs:
        long = fmt(r.length_mm * cal.ratio / 1000, "length_m", places=1)
        notes.append(f"Two dashed lines {round(r.width_mm * cal.ratio / 5) * 5} mm apart and "
                     f"{long} long have no rungs: something overhead that isn't identified or "
                     "recreated.")  # fmt: skip
    if loose:
        notes.append(f"{len(loose)} lines in the room are not explained; a clearance they cross "
                     "is unknown.")  # fmt: skip
    openings = _doors(_quarter_circles(sheet), floor.outline, cal.ratio, to_model)
    if openings:
        notes.append(f"Door heights taken as {_DOOR_HEIGHT_MM:g} mm: a plan gives none.")
    else:
        notes.append("No door was found.")
    notes.append("Floor load rating and ceiling height are the library's defaults: a plan gives "
                 "neither.")  # fmt: skip
    return Takeoff(layout, tuple(openings), tuple(detections), tuple(elsewhere), box, cal, page,
                   tuple(notes), names, tuple(loose), trays, heights)  # fmt: skip


def _beside(pair: TrayRun, racks: Sequence[Detection]) -> bool:
    """Whether a pair of dashed lines runs along the two faces of a row of racks: the edges of
    the clearance zones before and behind it, not something overhead."""
    k = 1 if pair.level else 0
    lo, hi = pair.box_mm[k], pair.box_mm[k] + pair.box_mm[2 + k]
    return any(abs(d.box_mm[k] - lo) <= 0.3 and abs(d.box_mm[k] + d.box_mm[2 + k] - hi) <= 0.3
               for d in racks)  # fmt: skip


def _overhead(sheet: Sheet, box: Box, ratio: float, notes: list[str]
              ) -> tuple[list[TrayRun], Point]:  # fmt: skip
    """The trays drawn in solid lines on another view of the room, and how far that view is
    from the floor plan. A tray may run on into a wall's lining, so look a little past the
    room."""
    best: tuple[list[TrayRun], Point] = [], (0.0, 0.0)
    views = 0
    for dx, dy in repeats(sheet, box):
        x, y, w, h = box[0] + dx, box[1] + dy, box[2], box[3]
        m = _LINING_MM
        runs = solid_trays(sheet, (x - m, y - m, w + 2 * m, h + 2 * m), ratio)
        views += bool(runs)
        if len(runs) > len(best[0]):
            best = runs, (dx, dy)
    if best[0]:
        notes.append("Trays read from another plan of the same room on the sheet, laid over the "
                     "floor plan by its walls.")  # fmt: skip
    if views > 1:
        notes.append(f"{views} other plans of the room show trays; the one with the most is used.")
    return best


def _trays(runs: Sequence[TrayRun], layout: Layout, ratio: float, to_model, above_rack_mm: float,
           notes: list[str]) -> dict[str, TrayRun]:  # fmt: skip
    """Put each tray in the layout, all at one height over the tallest rack, and give them by
    name."""
    from ..spaces.hall import Heights, top_mm

    if not runs:
        return {}
    under = max(top_mm(r) for r in layout.racks) + above_rack_mm
    out: dict[str, TrayRun] = {}
    for n, r in enumerate(runs, 1):
        x, y, w, h = r.box_mm
        ends = (((x, y + h / 2), (x + w, y + h / 2)) if r.level
                else ((x + w / 2, y), (x + w / 2, y + h)))  # fmt: skip
        (x0, y0), (x1, y1) = (to_model(p) for p in ends)
        way = Pathway(f"Tray {n}", ((round(x0), round(y0)), (round(x1), round(y1))),
                      width_mm=round(r.width_mm * ratio / 5) * 5.0, elevation_mm=under,
                      carrier="ladder")  # fmt: skip
        layout.pathways.append(way)
        out[way.name] = r
    top = under + layout.pathways[0].depth_mm
    notes.append(f"Trays taken as {fmt(layout.pathways[0].depth_mm, 'depth_mm')} deep, their "
                 f"underside at {fmt(under, 'height_mm')}, {fmt(above_rack_mm, 'gap_mm')} over the "
                 "tallest rack: a plan gives neither.")  # fmt: skip
    room, need = layout.floor.ceiling_mm - top, Heights().above_pathway_mm
    if room < need:
        notes.append(f"At that height a tray has {fmt(room, 'gap_mm', places=0)} to the ceiling, "
                     f"itself assumed; {fmt(need, 'gap_mm', places=0)} is usual to "
                     "lay cables.")  # fmt: skip
    return out


def _within(p: Point, outline: Sequence[Point]) -> bool:
    from ..geometry.plan import inside

    return inside(p, outline)


def markup(pdf: bytes | str | Path, takeoff: Takeoff, *,
           required: Clearance | str = DEFAULT) -> bytes:  # fmt: skip
    """The sheet with the takeoff written on it as markups a PDF reviewer can accept or reject:
    a blue box round each rack found, a green one round each other object and an orange one
    round each tray, with what it was taken for and the confidence, a red cloud round each rack
    short of clearance, and a note with the scale and its evidence.

    Parameters
    ----------
    pdf
        The PDF the takeoff was made from.
    takeoff
        The takeoff.
    required
        The clearance to hold the racks against.

    Returns
    -------
    bytes
        The marked PDF.
    """
    from ..markups import add_markup

    data = pdf if isinstance(pdf, bytes) else Path(pdf).read_bytes()
    author = "ictdesign.dev"
    for d in takeoff.detections:
        front = f", front {d.facing}" if d.kind == "rack" else ""
        data = add_markup(data, takeoff.page, kind="rectangle", box_mm=d.box_mm,
                          text=f"{d.name}: {d.kind}{front}, confidence {d.confidence:.2f}",
                          author=author, subject="Detected",
                          color="blue" if d.kind == "rack" else "green")  # fmt: skip
    for way in takeoff.layout.pathways:
        run = takeoff.trays[way.name]
        data = add_markup(data, takeoff.page, kind="rectangle", box_mm=run.box_mm,
                          text=f"{way.name}: ladder tray, {fmt(way.width_mm, 'width_mm')} wide, "
                               f"underside at {fmt(way.elevation_mm, 'height_mm')} assumed, "
                               f"confidence {run.confidence:.2f}",
                          author=author, subject="Detected", color="#e07000")  # fmt: skip
    for c in takeoff.clearances(required):
        if c.outcome == "met":
            continue
        [p] = problems([c], detected=True)
        x, y, w, h = takeoff.names[c.rack].box_mm
        data = add_markup(data, takeoff.page, kind="cloud", box_mm=(x - 2, y - 2, w + 4, h + 4),
                          text=p.message, author=author, subject="Clearance",
                          color="red")  # fmt: skip
    cal = takeoff.calibration
    lines = [
        f"Scale 1:{cal.ratio:.4g}, from {cal.basis}.",
        *(p.message for p in cal.problems),
        *(p.message for p in problems(takeoff.clearances(required), detected=True)),
    ]
    x, y, w, h = takeoff.room_mm
    note = " ".join(lines)
    data = add_markup(data, takeoff.page, kind="text",
                      box_mm=(x + w + 20, y, 120, 4 * math.ceil(len(note) / 60) + 6), text=note,
                      author=author, subject="Takeoff", color="red", wrap=True)  # fmt: skip
    return data
