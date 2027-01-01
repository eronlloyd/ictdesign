"""The most blocks of a mixed hall that a room can hold, and the plans that hold them (#1188).

``pod_fit.fit_pods`` and ``pods.pod_plans`` come here when they get a ``mixed.MixedRacks``. The
work goes as it does for pods that are all alike, with more to keep track of:

1. ``fit_bands`` finds the lines across the room: for each order the bands may stand in, every
   number of lines of each band that fits, with how many of them columns touch.
2. For two rows beside a main corridor, the blocks their lines can hold are worked out for each
   band. Main corridors are then set along the room in the least length for each number of blocks.
3. The results that have what every block asked for are dealt, the best first, until none left
   could do better.

Step 2 leaves out the same rules as ``pod_fit`` does, so its count is a limit no layout under these
sizes, with its rows in bands, can pass.

>>> from ictdesign.planning.floor.mixed import PodBlock, mixed
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> gpu = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3"), sus=8, network=(("SPINE", 4),), mdas=0)
>>> disks = PodRacks(su=("DISK",), sus=30, network=(("S-NET", 2),), mdas=0)
>>> racks = mixed([PodBlock("GPU", gpu), PodBlock("Storage", disks, count=1)], mda=4, mdas=1)
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> fit = fit_mixed(Room(30_000, 24_000), sizes, racks)
>>> fit.most, fit.proven
((('GPU', 6), ('Storage', 1)), True)
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache, lru_cache
from itertools import groupby, pairwise, product

from .distribution import runs
from .mirror import mirror_room
from .mixed import Band, MixedRacks
from .pod_fit import PodFit, _Along, _main_mm, _meet, _Way
from .pods import (
    PodPlan,
    PodRacks,
    PodTrays,
    Spots,
    Stand,
    _centers,
    _holds,
    _laid_out,
    _nearest,
    _spots,
)
from .rows import (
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
    _join,
    _less,
    _line,
    _standing,
    _taken,
    _turns,
)
from .rows import _holds as _in_spans
from .rules import RuleError

__all__ = ["fit_bands", "fit_mixed", "mixed_plans"]

Counts = tuple[int, ...]  # how many of each block, or of each band's lines
Holds = tuple[Span, ...]  # the cabinets of a line of each band in a row, untouched and touched
Place = tuple[int, int, Counts]  # where a row stands, its length and its loss for each band
Made = tuple[Counts, Counts]  # the lines of each band no column touches, and those one does


Set = tuple[Counts, tuple[Line, ...], tuple[Row, ...]]  # the blocks some lines and rows may hold


# --- lines across the room -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _State:
    """A line reached: its place in the order of bands, its front, and the lines so far."""

    at: int
    front: int
    clean: Counts
    touched: Counts


def _more(counts: Counts, n: int) -> Counts:
    return (*counts[:n], counts[n] + 1, *counts[n + 1 :])


def _aisle(s: Spacing, one: Band, two: Band) -> Span:
    """The narrowest and the widest aisle between lines of two bands: what the stricter needs."""
    least = max(s.aisle_mm[0], one.aisle_mm, two.aisle_mm)
    return least, max(s.aisle_mm[1], least)


def fit_bands(room: Room, spacing: Spacing, bands: Sequence[Band], order: Sequence[int],
              most: Sequence[int | None] | None = None, *, every: bool = False,
              ) -> dict[Made, tuple[Line, ...]]:  # fmt: skip
    """The lines that fit across a room with their bands in one order.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep. A band's own aisle counts where it is wider.
    bands
        The bands, from ``MixedRacks.bands``.
    order
        The number of each band from the room's corner on; one that is there twice stands in two
        parts.
    most
        The most lines worth having of each band; None for no limit.
    every
        Give the numbers of lines that another passes in every band too.

    Returns
    -------
    dict[Made, tuple[Line, ...]]
        For each number of lines of every band, those no column touches and those one does, the
        lines nearest the corner. Only numbers that no other passes in every band are there, unless
        ``every`` asks for all of them.
    """
    s, posts, none = spacing, _bands(room), (0,) * len(bands)
    most = most or (None,) * len(bands)
    own = [s.of_size(b.cabinet_mm) for b in bands]
    stand = [_standing(room, x, posts) for x in own]
    first = _aisles_from([(0, 0)], posts, s.beside_column_mm, s.wall_mm, room.width_mm)
    behind = _aisle_starts(room.width_mm, posts, s.beside_column_mm, s.wall_mm, room.width_mm)
    start: dict[_State, list[Span]] = {}
    for (front, touched), may in stand[order[0]].items():
        if got := _both(first, may):
            one = _more(none, order[0])
            start[_State(0, front, none if touched else one, one if touched else none)] = got
    reach = [start]
    while reach[-1]:
        new: dict[_State, list[Span]] = {}
        for x, spans in reach[-1].items():
            b = order[x.at]
            depth = own[b].deep_mm
            for at in range(x.at, min(x.at + 2, len(order))):
                c = order[at]
                limit = most[c]
                if limit is not None and x.clean[c] + x.touched[c] >= limit:
                    continue
                to = _aisles_from([(p + depth, q + depth) for p, q in spans], posts,
                                  s.beside_column_mm, *_aisle(s, bands[b], bands[c]))  # fmt: skip
                for touched in (False, True):
                    if got := _both(to, stand[c][-x.front, touched]):
                        k = _State(at, -x.front, x.clean if touched else _more(x.clean, c),
                                   _more(x.touched, c) if touched else x.touched)  # fmt: skip
                        new[k] = _join([*new.get(k, ()), *got])
        reach.append(new)
    depth = own[order[-1]].deep_mm
    last = [(p - depth, q - depth) for p, q in behind]
    ends: dict[Made, tuple[int, int, _State]] = {}
    for n, states in enumerate(reach):
        for x, spans in states.items():
            if x.at == len(order) - 1 and (got := _both(spans, last)):
                k2 = (x.clean, x.touched)
                if k2 not in ends or (got[0][0], x.front) < (ends[k2][1], ends[k2][2].front):
                    ends[k2] = (n, got[0][0], x)
    return {k: _back(reach, stand, posts, s, bands, order, *ends[k])
            for k in (ends if every else _unpassed(ends))}  # fmt: skip


def _unpassed(every: Iterable[Made]) -> list[Made]:
    """The numbers of lines that no other is as good as in every band: as many lines, and no more
    of them touched."""
    out: list[Made] = []
    for x in sorted(every, key=lambda m: (-sum(m[0]) - sum(m[1]), sum(m[1]), m)):
        if not any(all(a >= c and a + b >= c + d for a, b, c, d in zip(*y, *x, strict=True))
                   for y in out):  # fmt: skip
            out.append(x)
    return out


def _back(reach: Sequence[Mapping[_State, list[Span]]],
          stand: Sequence[Mapping[tuple[int, bool], list[Span]]], posts: list[Span], s: Spacing,
          bands: Sequence[Band], order: Sequence[int], n: int, y: int, x: _State
          ) -> tuple[Line, ...]:  # fmt: skip
    """The lines that lead to this last one, each aisle as narrow as it may be."""
    out: list[Line] = []
    while True:
        b = order[x.at]
        touched = not _in_spans(stand[b][x.front, False], y)
        out.append(replace(_line(s, y, x.front, touched), cabinet_mm=bands[b].cabinet_mm, band=b))
        if not n:
            return tuple(reversed(out))
        n -= 1

        def less(counts: Counts, b: int = b) -> Counts:
            return (*counts[:b], counts[b] - 1, *counts[b + 1 :])

        clean = x.clean if touched else less(x.clean)
        hit = less(x.touched) if touched else x.touched
        found = []
        for at in (x.at, x.at - 1):
            before = _State(at, -x.front, clean, hit)
            if before not in reach[n]:
                continue
            c = bands[order[at]]
            starts = _aisle_starts(y, posts, s.beside_column_mm, *_aisle(s, c, bands[b]))
            depth = c.cabinet_mm[1] + s.behind_mm
            if got := _both([(p - depth, q - depth) for p, q in starts], reach[n][before]):
                found.append((got[-1][1] + depth, before, got[-1][1]))
        _, x, y = max(found, key=lambda f: f[0])


# --- rows along the lines ------------------------------------------------------------------


Key = tuple[int, int]  # a row's length in millimeters, and its side of the main corridor


class _Stretches(_Along):
    """Where rows can stand along the lines of a room whose bands have cabinets of any width. A
    row is as long as a whole number of one band's cabinets, and holds no fewer and no more of any
    band's than the sizes allow. ``hit`` says which bands have a line that a column touches: only
    those lose positions. Such a line loses what the columns common to every line of them take, the
    least it can. With ``lines``, it loses what every column in a line of its band takes, the most
    it can."""

    def __init__(self, room: Room, s: Spacing, bands: Sequence[Band], hit: Sequence[bool],
                 lines: Sequence[Line] = (), main_mm: int = 0):  # fmt: skip
        self.lines = lines
        self.known: dict[int, dict[tuple[Holds, Holds], tuple[int, Place, Place]]] = {}
        self.after: dict[int, list[tuple[int, int, Counts, Holds]]] = {}
        self.bands, self.hit = [s.of_size(b.cabinet_mm) for b in bands], hit
        self.at: dict[Key, dict[Counts, list[Span]]] = {}
        super().__init__(room, s, main_mm)

    def _rows(self, room: Room, columns: list[Span], shut: list[Span]) -> None:
        near = [columns] * len(self.bands)
        if self.lines:
            out, behind = self.s.door_swing_mm, self.s.behind_mm
            near = [sorted({(c[0], c[2]) for c in room.columns for x in self.lines if x.band == n
                            for low in [x.y_mm - behind * (x.front > 0)]
                            if c[1] < low + b.deep_mm + out and c[3] > low - out})
                    for n, b in enumerate(self.bands)]  # fmt: skip
        least, most = self.s.row_cabinets
        for long in sorted({x.long_mm(k) for x in {b.cabinet_mm[0]: b for b in self.bands}.values()
                            for k in range(max(1, least), most + 1)}):  # fmt: skip
            each = [(x, x.fits(long)) for x in self.bands]
            if not all(max(1, least) <= k <= most for _, k in each):
                continue
            free = _less([(self.first, self.last - long)],
                         [(a - long + 1, b - 1) for a, b in shut])  # fmt: skip
            for side in (0, 1):
                off = [0 if side else long - x.long_mm(k) for x, k in each]
                cuts = {0, room.length_mm + 1}
                for (x, k), o, at, hit in zip(each, off, near, self.hit, strict=True):
                    if hit:
                        cuts |= {v - o for v in _turns(room, at, x, k) if v > o}
                lost = [(a, b - 1, tuple(len(_taken(at, x, a + o, k)) if hit else 0
                                         for (x, k), o, at, hit in zip(each, off, near, self.hit,
                                                                       strict=True)))
                        for a, b in pairwise(sorted(cuts))]  # fmt: skip
                lost = [(run[0][0], run[-1][1], n) for n, g in groupby(lost, key=lambda x: x[2])
                        for run in [list(g)]]  # fmt: skip
                spans = {}
                for loss in sorted({n for *_, n in lost}, key=lambda n: (sum(n), n)):
                    may = _join((a, b) for a, b, n in lost
                                if all(i <= j for i, j in zip(n, loss, strict=True)))  # fmt: skip
                    if got := _meet(free, may):
                        spans[loss] = got
                if spans:
                    self.at[long, side] = spans

    def holds(self, long: int, loss: Counts) -> tuple[Span, ...]:
        """How many cabinets a line of each band has in a row, untouched and touched."""
        out = []
        for x, n in zip(self.bands, loss, strict=True):
            k = x.fits(long)
            out.append((k, k - n))
        return tuple(out)

    def rows_from(self, start: int, side: int) -> list[tuple[int, int, Counts]]:
        """Every length of row on one side of a corridor from ``start`` on: where it can first
        stand, for each loss that lets it stand earlier than a smaller one."""
        out = []
        for (long, mine), spans in self.at.items():
            if mine != side:
                continue
            seen: set[int] = set()
            for loss, there in spans.items():
                x = next((max(start, a) for a, b in there if b >= start), None)
                if x is not None and x not in seen:
                    seen.add(x)
                    out.append((x, long, loss))
        return out

    def beside(self, start: int) -> dict[tuple[Holds, Holds], tuple[int, Place, Place]]:
        """Every two rows beside a main corridor from ``start`` on, by the cabinets that a line of
        each band has in them: where they end, and the place, length and loss of each. Of those
        with as many cabinets, the ones that end first."""
        if start in self.known:
            return self.known[start]
        best = self.known[start] = {}
        for x1, long1, loss1 in self.rows_from(start, 0):
            middle = self.past(x1 + long1, main=True)
            if middle is None:
                continue
            if middle not in self.after:
                self.after[middle] = [(x, long, loss, self.holds(long, loss))
                                      for x, long, loss in self.rows_from(middle, 1)]  # fmt: skip
            one = self.holds(long1, loss1)
            for x2, long2, loss2, two in self.after[middle]:
                end = x2 + long2
                if (one, two) not in best or end < best[one, two][0]:
                    best[one, two] = (end, (x1, long1, loss1), (x2, long2, loss2))
        return best

    def settled(self, rows: Sequence[Row], losses: Sequence[Counts]) -> tuple[Row, ...] | None:
        """The rows moved along, from the last back, so that no corridor is wider than it may be.
        None when one still is."""
        most = self.s.corridor_mm[1]
        out = [rows[-1]]
        for n in range(len(rows) - 2, -1, -1):
            least = self.s.corridor_mm[0] if n % 2 else self.main_mm
            row, after = rows[n], out[-1].x_mm
            long = row.long_mm or 0
            latest = max(min(b, after) - least for a, b in self.ways if a + least <= after) - long
            x = max(min(latest, b) for a, b in self.at[long, n % 2][losses[n]] if a <= latest)
            if after - x - long > most:
                return None
            out.append(replace(row, x_mm=x))
        return tuple(reversed(out))


def _least(vectors: Iterable[Counts]) -> list[Counts]:
    """The numbers of blocks that no other is as good as in every place."""
    out: list[Counts] = []
    every = set(vectors)
    if len(every) < 2:
        return list(every)
    for v in sorted(every, key=lambda v: (-sum(v), v)):
        if not any(all(a >= b for a, b in zip(w, v, strict=True)) for w in out):
            out.append(v)
    return out


class _Hold:
    """The blocks and the MDA that the lines beside one main corridor can hold, in any order: each
    a number of every block, with the MDAs last. Where rules place the MDAs, more than one may
    stand beside a corridor, and all of them then count as soon as one has room: no fewer blocks
    fit beside them than that."""

    def __init__(self, racks: MixedRacks, bands: Sequence[Band], mda_lines: Sequence[int],
                 made: Made):  # fmt: skip
        self.racks, self.bands, self.mda_lines, self.made = racks, bands, mda_lines, made
        self.mdas = racks.mdas if racks.areas and racks.areas.of("MDA") else min(1, racks.mdas)
        self.either = cache(self._beside)
        self.of_band = cache(self._of_band)

    def beside(self, one: Holds, two: Holds) -> list[Counts]:
        """For two rows, whichever is first: either way round they hold as much."""
        return self.either(one, two) if one <= two else self.either(two, one)

    def _beside(self, one: tuple[Span, ...], two: tuple[Span, ...]) -> list[Counts]:
        """For two rows, each the cabinets of every band's lines, untouched and touched."""
        out: list[Counts] = [(0,) * (len(self.racks.block) + 1)]
        for n, sides in enumerate(zip(one, two, strict=True)):
            here = self.of_band(n, *sides)
            out = _least(self._sum(a, b) for a in out for b in here)
        return out

    def _sum(self, a: Counts, b: Counts) -> Counts:
        return tuple(self._cap(i, x + y) for i, (x, y) in enumerate(zip(a, b, strict=True)))

    def _cap(self, i: int, n: int) -> int:
        if i == len(self.racks.block):
            return min(n, self.mdas)
        most = self.racks.block[i].count
        return n if most is None else min(n, most)

    def _of_band(self, n: int, one: Span, two: Span) -> list[Counts]:
        band, blocks = self.bands[n], self.racks.block
        clean, touched = self.made[0][n], self.made[1][n]

        def fewest(sus: int, size: int, need: int) -> list[tuple[int, int]]:
            """The fewest untouched lines beside each number of touched ones that hold so much."""
            out: list[tuple[int, int]] = []
            whole = one[0] // size + two[0] // size, one[0] + two[0]
            less = one[1] // size + two[1] // size, one[1] + two[1]
            for b in range(touched + 1):
                for a in range(clean + 1):
                    if (a * whole[0] + b * less[0] >= sus
                            and a * whole[1] + b * less[1] >= need):  # fmt: skip
                        if not out or a < out[-1][0]:
                            out.append((a, b))
                        break
            return out

        zero = (0,) * (len(blocks) + 1)
        takes = [(i, t) for i in band.blocks
                 for t in fewest(blocks[i].racks.sus, len(blocks[i].racks.su),
                                 blocks[i].racks.racks)]  # fmt: skip
        most: dict[tuple[int, int], list[Counts]] = {}
        for a in range(clean + 1):
            for b in range(touched + 1):
                got = {zero}
                for i, (x, y) in takes:
                    if x <= a and y <= b:
                        for v in most[a - x, b - y]:
                            got.add((*v[:i], self._cap(i, v[i] + 1), *v[i + 1 :]))
                most[a, b] = _least(got)
        out = list(most[clean, touched])
        if band.mda:
            for long in self.mda_lines:
                for b in range(max(0, long - clean), min(long, touched) + 1):
                    if ((long - b) * (one[0] + two[0]) + b * (one[1] + two[1])
                            >= self.racks.mda):  # fmt: skip
                        out += [(*v[:-1], self.mdas) for v in most[clean - long + b, touched - b]]
        return _least(out)


@lru_cache(maxsize=128)
def held(racks: MixedRacks, bands: tuple[Band, ...], mda_lines: tuple[int, ...],
         made: Made) -> _Hold:  # fmt: skip
    """What so many lines hold, with all that was worked out for it: a search asks for the same
    lines in many rooms and under many sizes."""
    return _Hold(racks, bands, mda_lines, made)


Pairs = list[tuple[int, int | None, tuple[Row, Row], tuple[Counts, Counts], list[Counts]]]


def _pairs(along: _Stretches, hold: _Hold) -> Callable[[int], Pairs]:
    usual = along.s.fits

    @cache
    def pairs(start: int) -> Pairs:
        """Every two rows beside a main corridor that begin at ``start``: where they end, where the
        next may begin, and what they can hold. Of those that hold the same, the shortest."""
        found: dict[tuple[Counts, ...], tuple[int, Place, Place]] = {}
        for key, at in along.beside(start).items():
            can = tuple(v for v in hold.beside(*key) if any(v))
            if can and (can not in found or at[0] < found[can][0]):
                found[can] = at
        return [(end, along.past(end),
                 (Row(a[0], usual(a[1]), a[1]), Row(b[0], usual(b[1]), b[1])),
                 (a[2], b[2]), list(can))
                for can, (end, a, b) in found.items()]  # fmt: skip

    return pairs


def _middle(halls: int, mdas: int) -> list[int]:
    """The main corridors that the MDAs stand beside: those nearest the middle, the first of two
    that are as near."""
    return sorted(sorted(range(halls), key=lambda m: (abs(m - (halls - 1) / 2), m))[:mdas])


def _about_mdas(along: _Stretches, racks: MixedRacks, hold: _Hold, back: bool = False
                ) -> list[tuple[Counts, _Way]]:  # fmt: skip
    """For each number of blocks and of main corridors, those that may hold it in the least length
    with an MDA beside each of the middle ones. ``back`` says the room is seen from its far end."""
    caps = [b.count for b in racks.block]
    pairs = _pairs(along, hold)

    @cache
    def some(start: int, mda: bool) -> Pairs:
        """The same with an MDA beside the corridor, or with none."""
        return [(end, after, rows, losses, got) for end, after, rows, losses, can in pairs(start)
                for got in [[v[:-1] for v in can if v[-1]] if mda else _least(v[:-1] for v in can)]
                if any(map(any, got)) or (mda and got)]  # fmt: skip

    s, room_mm = along.s, along.last - along.first
    least = min(x.long_mm(max(1, s.row_cabinets[0])) for x in along.bands)
    most = (room_mm + s.corridor_mm[0]) // (2 * least + along.main_mm + s.corridor_mm[0])
    out: list[tuple[Counts, _Way]] = []
    for halls in range(max(1, racks.mdas), most + 1):
        beside = {halls - 1 - m if back else m for m in _middle(halls, racks.mdas)}
        reach = {(0,) * len(caps): _Way(along.first)}
        for m in range(halls):
            last, new = m == halls - 1, dict[Counts, _Way]()
            for have, way in reach.items():
                for end, start, rows, losses, can in some(way.start, m in beside):
                    begin = end if last else start
                    if begin is None:
                        continue
                    for more in can:
                        n = tuple(x + y if c is None else min(x + y, c)
                                  for x, y, c in zip(have, more, caps, strict=True))  # fmt: skip
                        if n not in new or begin < new[n].start:
                            new[n] = _Way(begin, (*way.rows, *rows), (*way.losses, *losses))
            reach = new
        out += reach.items()
    return out


def _corridors(along: _Stretches, racks: MixedRacks, hold: _Hold) -> dict[Counts, _Way]:
    """For each number of blocks, with every MDA, the main corridors that may hold it in the least
    length, whichever corridors the MDAs stand beside."""
    caps = [b.count for b in racks.block]
    none = (0,) * (len(caps) + 1)
    reach = {none: _Way(along.first)}
    todo = dict(reach)
    done: dict[Counts, _Way] = {}
    pairs = _pairs(along, hold)
    while todo:
        new: dict[Counts, _Way] = {}
        for have, way in todo.items():
            for end, start, rows, losses, can in pairs(way.start):
                for more in can:
                    n = tuple(x + y if c is None else min(x + y, c)
                              for x, y, c in zip(have, more, [*caps, racks.mdas],
                                                 strict=True))  # fmt: skip
                    if n == have:
                        continue
                    if n[-1] == racks.mdas and (n not in done or end < _end(done[n])):
                        done[n] = _Way(end, (*way.rows, *rows), (*way.losses, *losses))
                    if start is not None and (n not in new or start < new[n].start):
                        new[n] = _Way(start, (*way.rows, *rows), (*way.losses, *losses))
        todo = {k: w for k, w in new.items() if k not in reach or w.start < reach[k].start}
        reach |= todo
    return done


def _ways(along: _Stretches, racks: MixedRacks, hold: _Hold, back: bool = False
          ) -> list[tuple[Counts, _Way]]:  # fmt: skip
    """The main corridors that may hold each number of blocks. Rules may put the MDAs anywhere."""
    if not racks.ruled:
        return _about_mdas(along, racks, hold, back)
    return [(n[:-1], way) for n, way in _corridors(along, racks, hold).items()]


def _end(way: _Way) -> int:
    return way.rows[-1].x_mm + (way.rows[-1].long_mm or 0)


# --- dealing -------------------------------------------------------------------------------


Stood = list[tuple[int, tuple[int, ...], str]]  # each pod's main corridor, lines and block


def mixed_plans(rows: RowPlan, racks: PodRacks, trays: PodTrays | None = None, *,
                mda_lines: Sequence[int] = (1, 2)) -> list[PodPlan]:  # fmt: skip
    """Blocks, MDAs and trays on a mixed plan's rows, for every place the MDAs can have beside the
    middle main corridors.

    Parameters
    ----------
    rows
        The rows, whose lines say which band they are in.
    racks
        The blocks and the MDAs.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take, each tried.

    Returns
    -------
    list[PodPlan]
        The plans that have what every block asked for, the best first.

    Raises
    ------
    RuleError
        Nothing fits. The message says why.
    """
    assert isinstance(racks, MixedRacks)
    spots, center = _spots(rows), _centers(rows)
    if racks.ruled:
        from .mixed_rules import ruled_plans

        return ruled_plans(rows, racks, trays, mda_lines=mda_lines)
    lines, halls = rows.numbered, len(rows.rows) // 2
    bands = racks.bands(rows.spacing.cabinet_mm)
    if halls < racks.mdas:
        raise RuleError(f"{racks.mdas} MDAs need a main corridor each, and the room has {halls}.")
    beside = _middle(halls, racks.mdas)
    stands: list[list[Stand]] = [] if beside else [[]]
    for long, a in product(sorted(set(mda_lines)), range(len(lines)) if beside else ()):
        keep = tuple(range(a, a + long))
        if keep[-1] < len(lines) and len({lines[n].band for n in keep}) == 1 and bands[
                lines[a].band].mda and all(len(_nearest(spots, m, keep, center[m])) >= racks.mda
                                           for m in beside):  # fmt: skip
            stands.append([(m, keep) for m in beside])
    if not stands:
        raise RuleError(f"No {' or '.join(map(str, sorted(set(mda_lines))))} lines beside the "
                        f"middle corridors have {racks.mda} positions for an MDA.")  # fmt: skip

    @cache
    def deal(m: int, run: tuple[int, ...]) -> dict[Counts, Stood]:
        return _deal(racks, bands[lines[run[0]].band], spots, m, run)

    choices, most = [], None
    for stand in stands:
        shut = {(m, n) for m, x in stand for n in x}
        ways: dict[Counts, Stood] = {(0,) * len(racks.block): []}
        for m in range(halls):
            for n in range(len(bands)):
                for run in runs(i for i, x in enumerate(lines)
                                if x.band == n and (m, i) not in shut):  # fmt: skip
                    ways = _together(racks, ways, deal(m, run))
        for counts in ways:
            most = max(most or counts, counts, key=lambda c: _short(racks, c))
        good = [c for c in ways if racks.met(c)]
        if good:
            best = max(good, key=racks.rank)
            choices.append((stand, sorted(ways[best])))
    if not choices:
        raise RuleError(_too_few(racks, most or ()))
    out = _laid_out(rows, racks, trays or PodTrays(), choices, one_side=True)
    return sorted(out, key=lambda p: tuple(-n for n in racks.rank(counted(racks, p))))


def counted(racks: MixedRacks, plan: PodPlan) -> Counts:
    """How many of each block a plan has, in their order."""
    have = Counter(p.block for p in plan.pods)
    return tuple(have[b.name] for b in racks.block)


def _short(racks: MixedRacks, counts: Counts) -> Counts:
    """How near so many of each block is to what was asked, more being better: the kinds that all
    fit count first."""
    met = sum(n >= b.least for n, b in zip(counts, racks.block, strict=False))
    return (met, sum(min(n, b.least) for n, b in zip(counts, racks.block, strict=False)), *counts)


def _too_few(racks: MixedRacks, counts: Counts) -> str:
    """Which blocks the room can't hold, and how many of them it does."""
    short = [f"{n} of the {b.least} {b.name}" for n, b in zip(counts, racks.block, strict=False)
             if n < b.least]  # fmt: skip
    rest = [
        f"{n} {b.name}" for n, b in zip(counts, racks.block, strict=False) if n >= b.least and n
    ]
    beside = f" beside {' and '.join(rest)}" if rest else ""
    if not short:
        return "The room can't hold the blocks and the MDAs together."
    return f"The room can't hold every block asked for: {' and '.join(short)} fit{beside}."


def _deal(racks: MixedRacks, band: Band, spots: Spots, corridor: int, run: Sequence[int]
          ) -> dict[Counts, Stood]:  # fmt: skip
    """The ways to share out lines that stand side by side, by how many of each block they hold.
    A block takes as few lines in a row as it can."""
    ways: list[dict[Counts, Stood]] = [{} for _ in range(len(run) + 1)]
    ways[0] = {(0,) * len(racks.block): []}
    for a in range(len(run)):
        here = {k: ways[a][k] for k in _least(ways[a])}
        for i in band.blocks:
            b = racks.block[i]
            z = next((z for z in range(a + 1, len(run) + 1)
                      if _holds(b.racks, spots, corridor, run[a:z])), None)  # fmt: skip
            if z is None:
                continue
            for have, stood in here.items():
                if b.count is None or have[i] < b.count:
                    ways[z].setdefault((*have[:i], have[i] + 1, *have[i + 1 :]),
                                       [*stood, (corridor, tuple(run[a:z]), b.name)])  # fmt: skip
        for have, stood in here.items():
            ways[a + 1].setdefault(have, stood)
    return {k: ways[-1][k] for k in _least(ways[-1])}


def _together(racks: MixedRacks, one: Mapping[Counts, Stood], two: Mapping[Counts, Stood]
              ) -> dict[Counts, Stood]:  # fmt: skip
    """Two parts of a hall as one; pods over what a block asks for are left out."""
    out: dict[Counts, Stood] = {}
    for (a, x), (b, y) in product(one.items(), two.items()):
        every, have, stood = [*x, *y], [0] * len(a), []
        for p in every:
            i = racks.index(p[2])
            most = racks.block[i].count
            if most is None or have[i] < most:
                have[i] += 1
                stood.append(p)
        assert all(h <= i + j for h, i, j in zip(have, a, b, strict=True))
        out.setdefault(tuple(have), stood)
    return {k: out[k] for k in _least(out)}


# --- both ----------------------------------------------------------------------------------


def _caps(racks: MixedRacks, bands: Sequence[Band], s: Spacing, mda_lines: Sequence[int]
          ) -> list[int | None]:  # fmt: skip
    """The most lines of each band that can be of use: None where a block takes as many as fit."""
    out: list[int | None] = []
    for band in bands:
        blocks = [racks.block[i] for i in band.blocks]
        if any(b.count is None for b in blocks):
            out.append(None)
            continue
        least = max(1, s.row_cabinets[0] - 2)  # beside a column
        need = max(mda_lines) if band.mda else 0
        for b in blocks:
            r = b.racks
            size = len(r.su)
            need += (b.count or 0) * max(-(-r.racks // (2 * least)),
                                         -(-r.sus // (2 * max(1, least // size))))  # fmt: skip
        out.append(need)
    return out


def fit_mixed(room: Room, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None = None, *,
              mda_lines: Sequence[int] = (1, 2)) -> PodFit:  # fmt: skip
    """Rows, blocks, MDAs and trays that have what every block asked for, and as many more as fit
    of those that take more.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep. Its cabinet is the hall's own, which the MDAs stand in.
    racks
        The blocks and the MDAs.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take, each tried.

    Returns
    -------
    PodFit
        The plans, the best first, and the most of each block that could ever fit.

    Raises
    ------
    RuleError
        The room can't hold every block asked for. The message says which don't fit, and how many
        of them do.
    """
    bands = racks.bands(spacing.cabinet_mm)
    main_mm = _main_mm(spacing, trays)
    caps = _caps(racks, bands, spacing, mda_lines)
    orders = racks.orders(spacing.cabinet_mm)
    if not orders:
        raise RuleError("The block rules can't all be kept: no order of the rows has the blocks "
                        "together that they name.")  # fmt: skip
    found: dict[Made, list[tuple[Line, ...]]] = {}
    upside = mirror_room(room, "x" if room.turned else "y")
    sides = ((room, False), (upside, True)) if room.columns else ((room, False),)
    for order, (there, back) in product(orders, sides):  # other lines may meet other columns
        for made, lines in fit_bands(there, spacing, bands, order, caps).items():
            if back:
                lines = tuple(
                    replace(x, y_mm=room.width_mm - x.y_mm - bands[x.band].cabinet_mm[1],
                            front=-x.front) for x in reversed(lines))  # fmt: skip
            if lines not in found.setdefault(made, []):
                found[made].append(lines)
    other = mirror_room(room, "y" if room.turned else "x")
    every: set[Counts] = set()

    @cache
    def least(back: bool, hit: tuple[bool, ...]) -> _Stretches:
        return _Stretches(other if back else room, spacing, bands, hit, main_mm=main_mm)

    def set_out(made: Made, hold: _Hold, sets: Sequence[tuple[Line, ...]], exact: bool
                ) -> Iterator[Set]:  # fmt: skip
        """Rows for some lines, from either end of the room. When ``exact``, for one set of lines
        and the columns that stand in them."""
        hit = tuple(n > 0 for n in made[1])
        for there, back in ((room, False), (other, True)):
            along = (
                _Stretches(there, spacing, bands, hit, sets[0], main_mm)
                if exact
                else least(back, hit)
            )
            for counts, way in _ways(along, racks, hold, back):
                if not exact:
                    every.add(counts)
                if not racks.met(counts):
                    continue
                rows = along.settled(way.rows, way.losses)
                if rows and back:
                    rows = tuple(replace(r, x_mm=room.length_mm - r.x_mm - (r.long_mm or 0))
                                 for r in reversed(rows))  # fmt: skip
                if rows:
                    yield from ((counts, lines, rows) for lines in sets)

    holds = {m: held(racks, tuple(bands), tuple(mda_lines), m) for m in _unpassed(found)}
    todo = [x for m, hold in holds.items() for x in set_out(m, hold, found[m], False)]
    good = [c for c in every if racks.met(c)]
    if not good:
        near = max(every, key=lambda c: _short(racks, c), default=(0,) * len(racks.block))
        raise RuleError(_too_few(racks, near))
    best = max(good, key=racks.rank)
    names = [b.name for b in racks.block]
    most = tuple(zip(names, best, strict=True))
    if racks.ruled:
        from .mixed_rules import fit_ruled

        return PodFit(tuple(fit_ruled(room, spacing, racks, trays, mda_lines, best)),
                      max(map(sum, good)), most)  # fmt: skip
    plans: list[PodPlan] = []
    why: RuleError | None = None
    got: tuple[int, ...] = ()
    seen = set()

    def deal(todo: list[Set]) -> None:
        """Deal the blocks onto rows, the most promising first, until none left could do better."""
        nonlocal why, got
        for counts, lines, rows in sorted(todo, key=lambda x: racks.rank(x[0]), reverse=True):
            if got and racks.rank(counts) <= got:
                break
            if (lines, rows) in seen:
                continue
            seen.add((lines, rows))
            try:
                more = mixed_plans(RowPlan(room, spacing, lines, rows), racks, trays,
                                   mda_lines=mda_lines)  # fmt: skip
            except RuleError as e:
                why = why or e
                continue
            plans.extend(more)
            got = max(got, *(racks.rank(counted(racks, p)) for p in more))

    deal(todo)
    if got < racks.rank(best) or not plans:  # columns that differ from line to line cost some
        deal([x for m, hold in holds.items() if any(m[1]) for lines in found[m]
              for x in set_out(m, hold, [lines], True)])  # fmt: skip
    if not plans:
        raise why or RuleError("The rows that would hold the blocks leave a corridor wider than "
                               f"{spacing.corridor_mm[1]} mm: allow a wider one.")  # fmt: skip
    plans.sort(key=lambda p: tuple(-n for n in racks.rank(counted(racks, p))))
    return PodFit(tuple(plans), max(map(sum, good)), most)
