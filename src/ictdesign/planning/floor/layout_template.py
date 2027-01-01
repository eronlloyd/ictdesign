"""A saved layout as the template of another hall: its rows kept, and its pods and MDAs (#980).

A search saves each layout as a record (``layout-1.json``). ``LayoutTemplate.of`` reads the rows of
cabinets, the pods and the MDAs back from one, and ``plans`` puts them in a room again:

* with ``keep = "pods"``, every pod and MDA stands where it did, with the cabinets, cables and trays
  asked for now. Use it to change a cable or a rule and see what the same layout makes of it;
* with ``keep = "rows"``, only the rows stand, and pods and MDAs are dealt onto them anew. Use it
  for another kind of pod, or for more or fewer MDAs.

The room may be another one. The rows keep their distance from its north-west corner, and a column
or a wall that takes a position there leaves it empty. Nothing is moved to make a layout fit: where
the rows break one of the rules' sizes, or a pod no longer has room, a ``RuleError`` says so.

``search`` takes a template in place of the many layouts it would try, and a hall's file names one
under ``[template]`` (``planning.floor.hall_file``). The how-to guide
[Use a saved layout as a template](https://www.ictdesign.dev/howto/layout-as-a-template/) goes with
it.

A layout holds cabinets and trays, and not the positions left empty. Where the rows' numbers skip a
line that nothing stands in, the line goes back in where it fits, so that every row keeps its
number. Empty lines past the last one in use are not in the file, and are not put back.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> request = example().request()
>>> best = search(**request, target_value=8).best
>>> template = LayoutTemplate.of(best.layout)
>>> len(template.lines), len(template.rows), len(template.pods), [m.letter for m in template.mdas]
(7, 4, 8, ['A', 'B'])
>>> again = search(**request, template=template).best
>>> again.plan == best.plan, again.goals == best.goals
(True, True)
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from ...geometry.plan import bounding_box
from ...spaces.floor import Layout, PlacedRack
from .pods import Mda, Pod, PodPlan, PodRacks, PodTrays, pod_plans
from .rows import (
    Box,
    Line,
    Room,
    Row,
    RowPlan,
    Spacing,
    Span,
    _aisle_starts,
    _aisles_from,
    _bands,
    _both,
    _line,
    _standing,
)
from .rules import RuleError, RuleSet

__all__ = ["KEEPS", "Keep", "LayoutTemplate"]

Keep = Literal["pods", "rows"]
KEEPS: tuple[Keep, ...] = ("pods", "rows")
_CABINET = re.compile(r"(?:P(\d+)|MDA-([A-Z]))-.+")  # as PodPlan.cabinets names them
_ROW = re.compile(r"Row (\d+)")
_MOST_ROWS = 100  # rows in one line, far more than any hall has


@dataclass(frozen=True, slots=True)
class _Cabinet:
    """A cabinet of the layout: the ``area`` it is in (a pod's number or an MDA's letter), its row's
    ``number`` and its ``box`` in the rows' frame."""

    area: int | str
    number: int
    box: Box
    front: int


@dataclass(frozen=True, slots=True)
class LayoutTemplate:
    """The rows, pods and MDAs of a layout, in the rows' own frame from the room's corner.

    ``turned`` says the rows run along the building's y. ``lines`` has the place and front of each
    line of cabinets (``Line.y_mm`` and ``Line.front``), or None for a line that nothing stands in,
    and ``rows`` where the cabinets of each row start and end. ``starts_mm`` holds the places in
    each row that have a cabinet in some line. ``pods`` and ``mdas`` are numbered as the layout
    numbers them, from the far side or the far end in a mirrored hall (``lines_from_far``,
    ``rows_from_far``, ``mirror_of``)."""

    name: str
    turned: bool
    cabinet_mm: Span
    lines: tuple[Span | None, ...]
    rows: tuple[Span, ...]
    starts_mm: tuple[tuple[int, ...], ...]
    pods: tuple[Pod, ...]
    mdas: tuple[Mda, ...]
    lines_from_far: bool = False
    rows_from_far: bool = False
    mirror_of: str = ""

    @classmethod
    def of(cls, layout: Layout, name: str = "") -> LayoutTemplate:
        """The template in a layout that a search found.

        Parameters
        ----------
        layout
            The layout, such as ``serialize.load("layout-1.json")`` gives.
        name
            What to call it in messages, such as its file; the layout's own name by default.

        Returns
        -------
        LayoutTemplate
            Its rows, pods and MDAs.

        Raises
        ------
        RuleError
            It has no pods of one size of cabinet in numbered rows, as a layout of a search has.
        """
        name = name or layout.name or layout.floor.name
        every, turned = _cabinets(layout, name)
        sizes = {(c.box[2] - c.box[0], c.box[3] - c.box[1]) for c in every}
        if len(sizes) > 1:
            raise RuleError(f"{name} has cabinets of several sizes: only a hall whose cabinets "
                            "are all of one size can be a template.")  # fmt: skip
        across = _rows_a_line(every, name)
        at = {c: divmod(c.number - 1, across) for c in every}
        lines: dict[int, Span] = {}
        for c, (n, _) in at.items():
            lines[n] = c.box[1], c.front
        by_row: dict[int, list[Box]] = defaultdict(list)
        for c, (_, r) in at.items():
            by_row[r].append(c.box)
        if missing := sorted(set(range(across)) - by_row.keys()):
            raise RuleError(f"{name} has no cabinet beside main corridor {missing[0] // 2 + 1}, "
                            "so where its rows are isn't known.")  # fmt: skip
        ys = [lines[n][0] for n in sorted(lines)]
        xs = [min(b[0] for b in by_row[r]) for r in range(across)]
        ends = _ends(layout, at, turned)
        rows, starts = [], []
        for r in range(across):
            a, b = min(x[0] for x in by_row[r]), max(x[2] for x in by_row[r])
            low, high = ends[r // 2]
            outer = a < xs[r ^ 1]  # the row before its main corridor ends at the area's low side
            rows.append((min(a, low), b) if outer else (a, max(b, high)))
            starts.append(tuple(sorted({x[0] for x in by_row[r]})))
        lines_far, rows_far = ys != sorted(ys), xs != sorted(xs)
        places = [lines.get(n) for n in range(max(lines) + 1)]
        return cls(
            name,
            turned,
            next(iter(sizes)),
            tuple(places[::-1] if lines_far else places),
            tuple(rows[::-1] if rows_far else rows),
            tuple(starts[::-1] if rows_far else starts),
            *_areas(layout, at, lines, turned),
            lines_far,
            rows_far,
            layout.mirrored_from,
        )

    def plans(self, room: Room, sizes: Iterable[Spacing], rules: RuleSet, racks: PodRacks,
              trays: PodTrays, *, mda_lines: Sequence[int] = (1, 2),
              keep: Keep = "pods") -> list[PodPlan]:  # fmt: skip
        """The template in a room.

        Parameters
        ----------
        room
            The room, with its rows along the template's axis.
        sizes
            The sizes to keep (``search.sizes``): one, or one for each bay of racking to try. The
            first that the cabinets stand in is used.
        rules
            The rules the sizes are from, to say who may change one.
        racks
            What a pod and an MDA are made of.
        trays
            The trays to lay.
        mda_lines
            How many lines an MDA may take, each tried, when only the rows are kept.
        keep
            ``"pods"`` or ``"rows"``.

        Returns
        -------
        list[PodPlan]
            The one plan with its pods, or with its rows alone every plan that
            ``pods.pod_plans`` deals on them, the most pods first.

        Raises
        ------
        RuleError
            It doesn't fit. The message says why.
        """
        from .moving import _again, _spaced

        if keep not in KEEPS:
            raise RuleError(f'keep is "pods" or "rows", not {keep}.')
        if racks.mixed:
            raise RuleError(f"{self.name} can't be the template of a hall that mixes blocks: all "
                            "its pods are alike.")  # fmt: skip
        rows = self._rows(room, tuple(sizes))
        wrong = [p.message for p in _spaced(rows, rows.spacing, rules)] + _along(rows)
        if wrong:
            raise RuleError(f"The rows of {self.name} break the rules here. " + " ".join(wrong))
        if keep == "rows":
            return pod_plans(rows, racks, trays, mda_lines=mda_lines)
        if len(self.mdas) != racks.mdas:
            raise RuleError(f"{self.name} has {len(self.mdas)} MDAs and {racks.mdas} are asked "
                            'for: keep = "rows" deals them again.')  # fmt: skip
        for p, m in ((p, m) for p in (racks.areas.place if racks.areas else ()) for m in self.mdas
                     if m.letter == p.name):  # fmt: skip
            at = p.lines(len(rows.rows), len(rows.lines))
            if at not in (None, (m.corridor, m.lines)) or p.corridor not in (None, m.corridor + 1):
                raise RuleError(f"{p.says}: it stands elsewhere in {self.name}, which keeps its "
                                'pods: keep = "rows" deals them again.')  # fmt: skip
        try:
            return [_again(PodPlan(rows, racks, trays, self.pods, self.mdas), rows)]
        except RuleError as e:
            raise RuleError(f"{self.name}: {e} "
                            'keep = "rows" deals the pods again.') from None  # fmt: skip

    def _rows(self, room: Room, sizes: Sequence[Spacing]) -> RowPlan:
        """Its rows in the room, by the first of some sizes that puts a position at every place
        that has a cabinet."""
        for s in sizes:
            if s.cabinet_mm != self.cabinet_mm:
                raise RuleError("The cabinets of {} are {} by {} mm and the hall's {} by {} mm: a "
                                "template keeps the size.".format(
                                    self.name, *self.cabinet_mm, *s.cabinet_mm))  # fmt: skip
            rows = [self._row(i, s) for i in range(len(self.rows))]
            if None in rows:
                continue
            lines = self._lines(room, s)
            return RowPlan(room, s, lines, tuple(r for r in rows if r), self.lines_from_far,
                           self.rows_from_far, self.mirror_of)  # fmt: skip
        raise RuleError(f"The cabinets of {self.name} don't stand where these rows have "
                        "positions: it was made with other gaps for the posts of racking, or "
                        "moved by hand.")  # fmt: skip

    def _row(self, i: int, s: Spacing) -> Row | None:
        """One row, by where its cabinets stand. None when they can't stand so."""
        (a, b), at = self.rows[i], self.starts_mm[i]
        # odd rows start at a main corridor. That end is a cabinet's, without its gap for a post;
        # the other is the area's, which has it.
        low, high = (a - s.post_gap_mm, b) if i % 2 else (a, b + s.post_gap_mm)
        least = s.fits(high - low)
        # a column may take the positions by the corridor in every line: then the row is longer
        for k in range(least, least + 3):
            x = high - s.long_mm(k) if i % 2 else low
            if {x + p for p in s.places_mm(k)}.issuperset(at):
                return Row(x, k)
        return None

    def _lines(self, room: Room, s: Spacing) -> tuple[Line, ...]:
        """Its lines in the room, with an empty one where the numbers skip a line."""
        bands = _bands(room)
        out: list[Line] = []
        skipped = 0
        for at in self.lines:
            if at is None:
                skipped += 1
                continue
            y, front = at
            floor, reach = _floor(s, y, front), s.deep_mm + s.door_swing_mm
            hit = any(a - reach < floor < b + s.door_swing_mm for a, b in bands)
            line = Line(y, front, hit)
            if skipped:
                out += self._between(room, s, out[-1] if out else None, line, skipped)
            skipped = 0
            out.append(line)
        return tuple(out)

    def _between(self, room: Room, s: Spacing, before: Line | None, after: Line,
                 count: int) -> list[Line]:  # fmt: skip
        """So many empty lines before a line, and after another or the wall, as far along as they
        fit, each facing the way its neighbors don't. Places are where the floor of a line starts,
        with what is kept behind its cabinets."""
        bands, depth, stand = _bands(room), s.deep_mm, _standing(room, s, _bands(room))
        fronts = [after.front * (-1) ** (count - i) for i in range(count)]
        ends = [(_floor(s, before.y_mm, before.front) + depth,) * 2] if before else [(0, 0)]
        sizes = s.aisle_mm if before else (s.wall_mm, room.width_mm)
        reach: list[list[Span]] = []
        for front in fronts:
            may = _aisles_from(ends, bands, s.beside_column_mm, *sizes)
            free = [*stand[front, False], *stand[front, True]]
            reach.append(_both(may, sorted(free)))
            ends, sizes = [(a + depth, b + depth) for a, b in reach[-1]], s.aisle_mm
        out: list[Line] = []
        y = _floor(s, after.y_mm, after.front)
        for front, spans in zip(reversed(fronts), reversed(reach), strict=True):
            starts = _aisle_starts(y, bands, s.beside_column_mm, *s.aisle_mm)
            found = _both([(a - depth, b - depth) for a, b in starts], spans)
            if not found:
                raise RuleError(f"{self.name} skips {count} empty lines of rows, and the rules "
                                "leave them no place.")  # fmt: skip
            y = found[-1][1]
            out.append(_line(s, y, front, any(a <= y <= b for a, b in stand[front, True])))
        return out[::-1]


def _floor(s: Spacing, y_mm: int, front: int) -> int:
    """Where the floor of a line starts, with what is kept behind its cabinets for rear doors."""
    return y_mm - s.behind_mm * (front > 0)


# --- reading a layout ----------------------------------------------------------------------


def _cabinets(layout: Layout, name: str) -> tuple[list[_Cabinet], bool]:
    """The cabinets of the pods and MDAs, and whether the rows run along the building's y."""
    found: list[tuple[PlacedRack, int | str, int]] = []
    for p in layout.racks:
        what = _CABINET.fullmatch(p.rack.name)
        its = _ROW.fullmatch(p.group.name if p.group else "")
        if what and its:
            found.append((p, int(what[1]) if what[1] else what[2], int(its[1])))
    if not any(isinstance(area, int) for _, area, _ in found):
        raise RuleError(f"{name} has no pods in numbered rows: a template is a layout that "
                        "hall-plan saved.")  # fmt: skip
    turned = found[0][0].facing in ("west", "east")
    x0, y0, *_ = layout.floor.bounds
    out = []
    for p, area, row in found:
        if (p.facing in ("west", "east")) != turned:
            raise RuleError(f"{name} has rows that run both ways: a template's run one way.")
        a, b, c, d = (round(v) for v in _less(p.box_mm, x0, y0))
        box = (b, a, d, c) if turned else (a, b, c, d)
        out.append(_Cabinet(area, row, box, 1 if p.facing in ("south", "east") else -1))
    return out, turned


def _less(box: Sequence[float], x: float, y: float) -> tuple[float, float, float, float]:
    return box[0] - x, box[1] - y, box[2] - x, box[3] - y


def _rows_a_line(every: Sequence[_Cabinet], name: str) -> int:
    """How many rows a line has: the least even number that puts every cabinet of a line at one
    place across the rows, and the rows of a line one after the other."""
    for across in range(2, _MOST_ROWS + 1, 2):
        lines, spans = defaultdict(set), defaultdict(list)
        for c in every:
            n, r = divmod(c.number - 1, across)
            lines[n].add((c.box[1], c.front))
            spans[r].append((c.box[0], c.box[2]))
        ys = [next(iter(v))[0] for _, v in sorted(lines.items())]
        if any(len(v) > 1 for v in lines.values()) or len(set(ys)) < len(ys):
            continue
        if ys not in (sorted(ys), sorted(ys, reverse=True)):
            continue
        at = [(min(a for a, _ in v), max(b for _, b in v)) for _, v in sorted(spans.items())]
        if all(a[1] <= b[0] for a, b in pairwise(at)) or all(b[1] <= a[0] for a, b in pairwise(at)):
            return across
    raise RuleError(f"{name} has rows that aren't numbered line by line, as hall-plan does.")


def _ends(layout: Layout, at: dict[_Cabinet, Span], turned: bool) -> dict[int, Span]:
    """How far the rows beside each main corridor go, from the outlines of the pods and MDAs: they
    take in the positions that stand empty."""
    corridor = {_space(c.area): r // 2 for c, (_, r) in at.items()}
    out: dict[int, Span] = {}
    for s in layout.spaces:
        if s.name in corridor:
            a, _, c, _ = _framed(layout, s.outline, turned)
            m = corridor[s.name]
            low, high = out.get(m, (a, c))
            out[m] = min(low, a), max(high, c)
    far = {r // 2 for _, r in at.values()} - out.keys()
    if far:
        raise RuleError(f"{layout.name or layout.floor.name} has cabinets of a pod or an MDA and "
                        "no space for it.")  # fmt: skip
    return out


def _space(area: int | str) -> str:
    return f"Pod {area}" if isinstance(area, int) else f"MDA {area}"


def _framed(layout: Layout, outline: Sequence[tuple[float, float]], turned: bool) -> Box:
    x0, y0, *_ = layout.floor.bounds
    a, b, c, d = (round(v) for v in _less(bounding_box(outline), x0, y0))
    return (b, a, d, c) if turned else (a, b, c, d)


def _areas(layout: Layout, at: dict[_Cabinet, Span], lines: dict[int, Span], turned: bool
           ) -> tuple[tuple[Pod, ...], tuple[Mda, ...]]:  # fmt: skip
    """The main corridor and the lines of each pod and MDA. A line inside an area's outline is the
    area's, with a cabinet in it or not, unless another area has cabinets there."""
    stand: dict[int | str, set[Span]] = defaultdict(set)  # the corridor and line of its cabinets
    for c, (n, r) in at.items():
        stand[c.area].add((r // 2, n))
    outline = {s.name: _framed(layout, s.outline, turned) for s in layout.spaces}
    pods, mdas = [], []
    for area in sorted(stand, key=lambda a: (isinstance(a, str), a)):
        corridor = min(stand[area])[0]
        others = {x for a, v in stand.items() if a != area for x in v}
        _, y0, _, y1 = outline[_space(area)]
        its = tuple(sorted(n for n, (y, _) in lines.items()
                           if y0 <= y < y1 and (corridor, n) not in others))  # fmt: skip
        if isinstance(area, str):
            mdas.append(Mda(area, corridor, its))
        else:
            pods.append(Pod(area, corridor, its))
    return tuple(pods), tuple(mdas)


# --- what the rules say along the rows -----------------------------------------------------


def _along(rows: RowPlan) -> list[str]:
    """What is wrong with where the rows start and end, by the sizes to keep."""
    s, room, out = rows.spacing, rows.room, []
    spans = [(r.x_mm, r.x_mm + rows.long_mm(r)) for r in rows.rows]
    for what, gap in (("before the first row", spans[0][0]),
                      ("after the last row", room.length_mm - spans[-1][1])):  # fmt: skip
        if gap < s.wall_mm:
            out.append(f"The way {what} of a line is {gap:,} mm wide; the least is "
                       f"{s.wall_mm:,} mm.")  # fmt: skip
    for n, (one, two) in enumerate(pairwise(spans), 1):
        gap = two[0] - one[1]
        if not s.corridor_mm[0] <= gap <= s.corridor_mm[1]:
            out.append(f"The corridor after row {n} of a line is {gap:,} mm wide; the rules allow "
                       f"{s.corridor_mm[0]:,} to {s.corridor_mm[1]:,} mm.")  # fmt: skip
    for n, r in enumerate(rows.rows, 1):
        if not s.row_cabinets[0] <= r.cabinets <= s.row_cabinets[1]:
            out.append(f"Row {n} of a line has {r.cabinets} positions; the rules allow "
                       f"{s.row_cabinets[0]} to {s.row_cabinets[1]}.")  # fmt: skip
    for d in room.doors:
        if not d.at_row_ends and any(a < d.span_mm[1] and b > d.span_mm[0] for a, b in spans):
            out.append(f"A row would stand in front of {d.name}.")
    return out
