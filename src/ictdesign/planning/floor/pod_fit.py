"""The most pods a room can hold, and plans that come close (#994).

``planning.floor.rows`` fits as many cabinets as it can, and ``planning.floor.pods`` deals pods
onto them. The most cabinets are not always the most pods: a pod takes whole lines, so a row one
cabinet too short can cost a pod in every corridor. ``fit_pods`` picks the rows for the pods they
will hold, and says how many no layout can pass:

1. The lines come from ``rows.fit_lines``: the most for each number of lines that columns touch.
2. For two rows beside a main corridor, the most pods their lines can hold is worked out from how
   many cabinets each row keeps on a line a column touches and on one it doesn't. Main corridors
   are then set along the room, the most pods in the least length, for every number of pods.
3. Each result is dealt with ``pods.pod_plans``, the most pods first, until none left could do
   better.

Step 2 leaves out rules that can only lower the count: that a pod's lines are next to each other,
that the MDAs stand beside the middle corridors, how wide a corridor may be at most, and that the
cross trays need an aisle. It is exact in all else, to the millimeter. So its count is a true limit
(``PodFit.at_most``): when a plan reaches it, no layout under these sizes holds more. No cable is
routed here, so neither the plans nor the limit know how full a tray gets. The how-to guide
[Deal pods, MDAs and trays onto the rows](https://www.ictdesign.dev/howto/pods-and-trays/) uses it.

>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> fit = fit_pods(Room(30_000, 20_000), sizes, racks)
>>> len(fit.best.pods), fit.at_most, fit.proven
(5, 5, True)
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise, product
from typing import Any

from ...precision import fmt
from .mirror import mirror_room
from .mixed import MixedRacks
from .pods import PodPlan, PodRacks, PodTrays, pod_plans
from .rows import (
    Box,
    Room,
    Row,
    RowPlan,
    Spacing,
    Span,
    _gaps,
    _join,
    _less,
    _lost,
    _turns,
    fit_lines,
)
from .rows import row_plans as _row_plans
from .rules import RuleError

__all__ = ["PodFit", "fit_pods"]


@dataclass(frozen=True)
class PodFit:
    """What ``fit_pods`` found: its ``plans``, the most pods first, and ``at_most``, the pods no
    layout of the room can pass under the same sizes. In a hall that mixes blocks, ``most`` is the
    most of each, by name, once every block has what it asked for."""

    plans: tuple[PodPlan, ...]
    at_most: int
    most: tuple[tuple[str, int], ...] = ()

    @property
    def best(self) -> PodPlan:
        """The first plan."""
        return self.plans[0]

    @property
    def proven(self) -> bool:
        """Whether no layout holds more pods than the best plan."""
        if self.most:
            have = Counter(p.block for p in self.best.pods)
            return all(have[block] == n for block, n in self.most)
        return len(self.best.pods) >= self.at_most


Beside = tuple[Row, Row]  # the rows either side of a main corridor
Loss = tuple[Any, ...]  # for each row, the most positions a touched line may lose in it


@dataclass(frozen=True, slots=True)
class _Way:
    """Main corridors set so far: where the next row may start, and the rows with their losses."""

    start: int
    rows: tuple[Row, ...] = ()
    losses: Loss = ()


class _Along:
    """Where rows can stand along the lines of a room."""

    def __init__(self, room: Room, s: Spacing, main_mm: int = 0):
        self.s, self.main_mm = s, max(main_mm, s.corridor_mm[0])  # the narrowest main corridor
        # every touched line loses at least what the columns common to all bands take
        bands: dict[Span, set[Span]] = {}
        for a, b, c, d in room.columns:
            bands.setdefault((b, d), set()).add((a, c))
        columns = sorted(set.intersection(*bands.values())) if bands else []
        gaps = _gaps(room)
        ends = [g for g in gaps if g[1] - g[0] >= s.wall_mm]
        self.ways = [g for g in gaps if g[1] - g[0] >= s.corridor_mm[0]]
        self.first = ends[0][0] + s.wall_mm if ends else room.length_mm
        self.last = ends[-1][1] - s.wall_mm if ends else 0
        doors = [d.span_mm for d in room.doors if not d.at_row_ends]
        # spans[cabinets][loss]: the starts of a row that loses no more than that, off the doors
        self.spans: dict[int, dict[int, list[Span]]] = {}
        self._rows(room, columns, doors)
        # the same starts come up again and again, from one way to the next and between line plans
        self.rows_known = cache(self._from)
        self.past_known = cache(self.past)

    def _rows(self, room: Room, columns: list[Span], doors: list[Span]) -> None:
        """Work out where a row of each length can start."""
        s = self.s
        for k in range(max(1, s.row_cabinets[0]), s.row_cabinets[1] + 1):
            long = s.long_mm(k)
            free = _less([(self.first, self.last - long)],
                         [(a - long + 1, b - 1) for a, b in doors])  # fmt: skip
            cuts = [0, *(at for at in _turns(room, columns, s, k) if at), room.length_mm + 1]
            taken = _lost(tuple(columns), s, k)
            lost = [(a, b - 1, taken[a]) for a, b in pairwise(cuts)]
            self.spans[k] = {}
            for most in sorted({n for *_, n in lost}):
                may = _join((a, b) for a, b, n in lost if n <= most)
                self.spans[k][most] = _meet(free, may)

    def _from(self, start: int) -> tuple[tuple[Row, int, int], ...]:
        """Every length of row from ``start`` on: where it can first stand for each loss, that
        loss, and where the row ends."""
        out = []
        for k, spans in self.spans.items():
            before, long = None, self.s.long_mm(k)
            for loss, free in spans.items():
                x = next((max(start, a) for a, b in free if b >= start), None)
                if x is not None and x != before:
                    out.append((Row(x, k), loss, x + long))
                    before = x
        return tuple(out)

    def past(self, end: int, *, main: bool = False) -> int | None:
        """Where the row after a corridor that begins at ``end`` can start at the earliest: the
        ``main`` corridor of a pair of rows, or the one between two pairs."""
        least = self.main_mm if main else self.s.corridor_mm[0]
        return next((max(a, end) + least for a, b in self.ways if max(a, end) + least <= b), None)

    def settle(self, way: _Way) -> tuple[Row, ...] | None:
        """The rows moved along, from the last back, so that no corridor is wider than it may be.
        None when one still is."""
        most = self.s.corridor_mm[1]
        out = [way.rows[-1]]
        for row, loss in zip(way.rows[-2::-1], way.losses[-2::-1], strict=True):
            least = self.main_mm if len(out) % 2 else self.s.corridor_mm[0]
            after, long = out[-1].x_mm, self.s.long_mm(row.cabinets)
            latest = max(min(b, after) - least for a, b in self.ways if a + least <= after) - long
            spans = self.spans[row.cabinets][loss]
            i = bisect_right(spans, latest, key=lambda s: s[0]) - 1
            x = min(latest, spans[i][1])
            if after - x - long > most:
                return None
            out.append(Row(x, row.cabinets))
        return tuple(reversed(out))


def _meet(one: Sequence[Span], two: Sequence[Span]) -> list[Span]:
    """What two lists of spans, each in order, share."""
    out, i, j = [], 0, 0
    while i < len(one) and j < len(two):
        a, b = max(one[i][0], two[j][0]), min(one[i][1], two[j][1])
        if a <= b:
            out.append((a, b))
        if one[i][1] < two[j][1]:
            i += 1
        else:
            j += 1
    return out


Side = tuple[int, int]  # one line beside a main corridor: its whole SUs and its positions


class _Most:
    """The most pods the lines beside one main corridor can hold, in any order."""

    def __init__(self, racks: PodRacks, mda_lines: Sequence[int], clean: int, touched: int):
        self.racks, self.mda_lines, self.clean, self.touched = racks, mda_lines, clean, touched
        # area rules may put more than one MDA beside a corridor
        self.ruled = bool(racks.areas and racks.areas.of("MDA"))
        self.pods = cache(self._pods)

    def _pods(self, whole: Side, less: Side) -> tuple[int | None, ...]:
        """The most pods, and the most beside each number of MDAs (None where they don't fit), when
        a line no column touches holds ``whole`` and one that a column does ``less``."""
        r, clean, touched = self.racks, self.clean, self.touched
        takes: list[tuple[int, int]] = []  # the fewest lines of each kind for one pod
        for b in range(touched + 1):
            for a in range(clean + 1):
                if (a * whole[0] + b * less[0] >= r.sus
                        and a * whole[1] + b * less[1] >= r.racks):  # fmt: skip
                    if not takes or a < takes[-1][0]:
                        takes.append((a, b))
                    break
        most = [[0] * (touched + 1) for _ in range(clean + 1)]
        for a in range(clean + 1):
            for b in range(touched + 1):
                most[a][b] = max((1 + most[a - x][b - y] for x, y in takes if x <= a and y <= b),
                                 default=0)  # fmt: skip
        if self.ruled:
            return tuple(max((most[clean - a][touched - b] for a in range(clean + 1)
                              for b in range(touched + 1) if a + b >= m
                              and a * whole[1] + b * less[1] >= m * r.mda), default=None)
                         for m in range(r.mdas + 1))  # fmt: skip
        beside = max((most[clean - n + b][touched - b] for n in self.mda_lines
                      for b in range(max(0, n - clean), min(n, touched) + 1)
                      if (n - b) * whole[1] + b * less[1] >= r.mda), default=None)  # fmt: skip
        return most[clean][touched], beside


def _corridors(along: _Along, racks: PodRacks, most: _Most) -> dict[int, _Way]:
    """For each number of pods, the main corridors that may hold it in the least length."""
    size = len(racks.su)
    # (pods, MDAs) so far: the way that lets the next row start earliest
    reach = {(0, 0): _Way(along.first)}
    todo = dict(reach)
    done: dict[int, tuple[int, _Way]] = {}  # where its last row ends, and the way
    while todo:
        new: dict[tuple[int, int], _Way] = {}
        for (pods, mdas), way in todo.items():
            for one, l1, stop in along.rows_known(way.start):
                middle = along.past_known(stop, main=True)
                if middle is None:
                    continue
                k1 = one.cabinets
                su1, left1 = k1 // size, (k1 - l1) // size
                for two, l2, end in along.rows_known(middle):
                    k2 = two.cabinets
                    whole = (su1 + k2 // size, k1 + k2)
                    less = (left1 + (k2 - l2) // size, k1 + k2 - l1 - l2)
                    start = along.past_known(end)
                    for m, more in enumerate(most.pods(whole, less), mdas):
                        if more is None or m > racks.mdas:
                            continue
                        n = pods + more
                        ends = m == racks.mdas and (n not in done or end < done[n][0])
                        on = start is not None and (
                            (n, m) not in new or start < new[n, m].start)  # fmt: skip
                        if not ends and not on:
                            continue
                        rows, losses = (*way.rows, one, two), (*way.losses, l1, l2)
                        if ends:
                            done[n] = end, _Way(end, rows, losses)
                        if start is not None and on:
                            new[n, m] = _Way(start, rows, losses)
        todo = {k: w for k, w in new.items() if k not in reach or w.start < reach[k].start}
        reach |= todo
    return {n: way for n, (_, way) in done.items()}


def _end(way: _Way, along: _Along) -> int:
    return way.rows[-1].x_mm + along.s.long_mm(way.rows[-1].cabinets)


def _candidates(room: Room, s: Spacing, racks: PodRacks, mda_lines: Sequence[int],
                main_mm: int = 0) -> list[tuple[int, RowPlan | None]]:  # fmt: skip
    """The most pods some rows may hold, and the rows (None when a corridor stays too wide), for
    every number of pods, set out from either end of the room."""
    out: list[tuple[int, RowPlan | None]] = []
    other = mirror_room(room, "y" if room.turned else "x")
    rooms = (_Along(room, s, main_mm), False), (_Along(other, s, main_mm), True)
    for lines in fit_lines(room, s):
        touched = sum(x.touched for x in lines)
        most = _Most(racks, mda_lines, len(lines) - touched, touched)
        for along, back in rooms:
            for pods, way in _corridors(along, racks, most).items():
                rows = along.settle(way)
                if rows and back:
                    rows = tuple(Row(room.length_mm - r.x_mm - s.long_mm(r.cabinets), r.cabinets)
                                 for r in reversed(rows))  # fmt: skip
                out.append((pods, RowPlan(room, s, lines, rows) if rows else None))
    return sorted(out, key=lambda c: -c[0])


def _part(room: Room, x0: int, x1: int) -> Room:
    """The stretch of a room from ``x0`` to ``x1`` along the rows, as a room of its own."""

    def boxes(every: Sequence[Box]) -> tuple[Box, ...]:
        return tuple((max(a, x0) - x0, b, min(c, x1) - x0, d) for a, b, c, d in every
                     if a < x1 and c > x0)  # fmt: skip

    doors = [d if d.at_row_ends else replace(d, span_mm=(max(d.span_mm[0], x0) - x0,
                                                         min(d.span_mm[1], x1) - x0))
             for d in room.doors
             if d.at_row_ends or (d.span_mm[0] < x1 and d.span_mm[1] > x0)]  # fmt: skip
    return Room(x1 - x0, room.width_mm, boxes(room.columns), tuple(doors), room.turned)


def _beside_walls(room: Room, s: Spacing, racks: PodRacks, mda_lines: Sequence[int],
                  main_mm: int = 0) -> list[tuple[int, RowPlan | None]]:  # fmt: skip
    """Rows set out from each wall across the lines that stands inside the room's bounds, with a
    corridor over it, so that the wall takes no part of a row."""
    out: list[tuple[int, RowPlan | None]] = []
    bare = replace(racks, mdas=0, areas=None)
    walls = [round(x) for x, _ in room.outline] or [v for g in room.missing for v in (g[0], g[2])]
    for x in sorted({v for v in walls if 0 < v < room.length_mm}):
        halves = [_Along(p, s, main_mm)
                  for p in (_part(room, 0, x), _part(room, x, room.length_mm))]  # fmt: skip
        for lines in fit_lines(room, s):
            touched = sum(e.touched for e in lines)
            most = _Most(bare, mda_lines, len(lines) - touched, touched)
            one, two = (_corridors(half, bare, most) for half in halves)
            for (n, a), (m, b) in product(one.items(), two.items()):
                left, right = halves[0].settle(a), halves[1].settle(b)
                if left is None or right is None:
                    continue
                rows = (*left, *(Row(r.x_mm + x, r.cabinets) for r in right))
                wide = rows[len(left)].x_mm - left[-1].x_mm - s.long_mm(left[-1].cabinets)
                if s.corridor_mm[0] <= wide <= s.corridor_mm[1]:
                    out.append((n + m, RowPlan(room, s, lines, rows)))
    return out


def _main_mm(spacing: Spacing, trays: PodTrays | None) -> int:
    """The narrowest main corridor that the trays over it need, 0 when any will do. Refused when
    that is wider than ``spacing`` allows."""
    need, most = trays.main_corridor_mm if trays else 0, spacing.corridor_mm[1]
    if trays and need > most:
        wide = trays.overhead.widest.backbone_in[0] if trays.overhead else 0
        raise RuleError(f"Two backbone trays {fmt(wide, 'width_in')} in wide and their fittings "
                        f"need a main corridor of {need:,} mm, and the widest allowed is "
                        f"{most:,} mm: allow a wider one, or use narrower trays.")  # fmt: skip
    return need


def fit_pods(room: Room, spacing: Spacing, racks: PodRacks, trays: PodTrays | None = None, *,
             mda_lines: Sequence[int] = (1, 2)) -> PodFit:  # fmt: skip
    """Rows, pods, MDAs and trays for the most pods in a room, and the most it could ever hold.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep.
    racks
        What a pod and an MDA are made of.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take, each tried.

    Returns
    -------
    PodFit
        The plans, the most pods first, and the limit. The same room, sizes and racks always give
        the same.

    Raises
    ------
    RuleError
        No pod fits. The message says why.
    """
    if isinstance(racks, MixedRacks):
        from .mixed_fit import fit_mixed

        return fit_mixed(room, spacing, racks, trays, mda_lines=mda_lines)
    return _fit(room, spacing, racks, trays, mda_lines)


def _holds(room: Room, spacing: Spacing, racks: PodRacks, trays: PodTrays | None, pods: int, *,
           mda_lines: Sequence[int] = (1, 2)) -> bool:  # fmt: skip
    """Whether ``fit_pods`` finds a plan with that many pods, without looking for the best one: the
    limit alone often says no, and the first plan that is good enough says yes."""
    try:
        if isinstance(racks, MixedRacks):
            fit = fit_pods(room, spacing, racks, trays, mda_lines=mda_lines)
        else:
            fit = _fit(room, spacing, racks, trays, mda_lines, enough=pods)
    except RuleError:
        return pods <= 0
    return bool(fit.plans) and len(fit.best.pods) >= pods


def _fit(room: Room, spacing: Spacing, racks: PodRacks, trays: PodTrays | None,
         mda_lines: Sequence[int], enough: int | None = None) -> PodFit:  # fmt: skip
    """``fit_pods`` for one kind of pod. With ``enough``, it stops at a plan with that many pods,
    and gives no plans when the limit is lower."""
    main_mm = _main_mm(spacing, trays)
    todo = _candidates(room, spacing, racks, mda_lines, main_mm)
    if not todo or not todo[0][0]:
        raise RuleError(f"The room can't hold a pod: {racks.sus} SUs of {len(racks.su)} cabinets, "
                        f"each in one row, {racks.network_racks} network racks and "
                        f"{racks.mdas} MDAs.")  # fmt: skip
    at_most = todo[0][0]
    if enough is not None and at_most < enough:
        return PodFit((), at_most)
    want = at_most if enough is None else min(enough, at_most)
    if room.missing:
        todo = sorted([*_beside_walls(room, spacing, racks, mda_lines, main_mm), *todo],
                      key=lambda c: -c[0])  # fmt: skip
    found: list[PodPlan] = []
    why: RuleError | None = None

    def deal(rows: RowPlan) -> None:
        nonlocal why
        try:
            found.extend(pod_plans(rows, racks, trays, mda_lines=mda_lines))
        except RuleError as e:
            why = why or e

    seen: list[RowPlan] = []
    for pods, rows in todo:
        best = max((len(p.pods) for p in found), default=0)
        if pods <= best or (enough is not None and best >= want):
            break
        if rows and rows not in seen:
            seen.append(rows)
            deal(rows)
    if not found or max(len(p.pods) for p in found) < want:
        for rows in _row_plans(room, spacing, pairs=True, worth=racks.worth):
            deal(rows)
    if not found:
        raise why or RuleError("The rows that would hold a pod leave a corridor wider than "
                               f"{spacing.corridor_mm[1]} mm: allow a wider one.")  # fmt: skip
    return PodFit(tuple(sorted(found, key=lambda p: -len(p.pods))), at_most)
