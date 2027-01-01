"""The layouts of a mixed hall whose rules give a distribution area or a kind of block some of the
hall's rows (#1188).

A mixed hall (``planning.floor.mixed``) takes the same ``distribution.AreaRules`` as one whose pods
are all alike, and a ``BlockRule`` that keeps ``"rows"``: storage in rows 9 to 16 only, say. Rows
have numbers, so it matters which lines come first and how many main corridors there are.
``fit_ruled`` tries every order of the lines, with the numbers of lines in each part of it:

1. for each number of main corridors, it works out how many blocks the two rows beside each one can
   hold, dealt as the rules allow, and the least length that has room for them all;
2. it deals the most promising of those first, until none left could have more blocks.

``mixed_fit.fit_mixed`` and ``mixed_fit.mixed_plans`` come here when there is such a rule. The rule
that keeps a hall from what was asked is named, with the blocks that then don't fit.

>>> from ictdesign.planning.floor.distribution import AreaRule, AreaRules
>>> from ictdesign.planning.floor.mixed import BlockRule, PodBlock, mixed
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> gpu = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3"), sus=8, network=(("SPINE", 4),), mdas=0)
>>> disks = PodRacks(su=("DISK",), sus=30, network=(("S-NET", 2),), mdas=0)
>>> first = AreaRules((AreaRule("MDA", "1-2"),))
>>> next_to_it = BlockRule("rows", ("Storage",), "Short trunks", rows="5-12")
>>> racks = mixed([PodBlock("GPU", gpu), PodBlock("Storage", disks, count=1)], mda=4, mdas=1,
...               areas=first, rules=[next_to_it])
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> plan = fit_pods(Room(30_000, 24_000), sizes, racks).best
>>> [(p.block, p.corridor, p.lines) for p in plan.pods if p.block == "Storage"], plan.mdas[0].lines
([('Storage', 0, (2,))], (0,))
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cache, lru_cache
from itertools import combinations
from math import hypot, inf
from string import ascii_uppercase

from ...precision import COINCIDENT_MM, fmt
from .distribution import AreaRule, AreaRules, Dealer
from .mirror import mirror_room
from .mixed import BlockRule, MixedRacks
from .mixed_fit import (
    Counts,
    Holds,
    Made,
    Stood,
    _caps,
    _corridors,
    _end,
    _least,
    _short,
    _Stretches,
    _together,
    _too_few,
    counted,
    fit_bands,
    held,
)
from .pod_fit import _main_mm, _Way
from .pods import (
    PodPlan,
    PodTrays,
    Spots,
    Stand,
    _centers,
    _laid_out,
    _mda_spots,
    _spots,
    stand_mdas,
)
from .rows import Line, Room, Row, RowPlan, Spacing
from .rules import RuleError

__all__ = ["fit_ruled", "ruled_plans"]

_MOST_PLACES = 40  # the places for the MDAs that are laid out, those with the most blocks first
Long = tuple[tuple[int, int], ...]  # for each line, the cabinets in the two rows beside a corridor
Shut = frozenset[int]  # lines beside one main corridor that no block may use
Way = tuple[Counts, tuple[Line, ...], tuple[Row, ...]]


@dataclass(frozen=True, slots=True)
class _Start:
    """Where the pod that a rule for the MDA counts from would start: beside which main corridor,
    and at which line."""

    rule: AreaRule
    corridor: int
    line: int


class _Dealing:
    """Deals blocks and MDAs onto lines beside main corridors as the rules allow. ``on`` is the band
    of each line, ``across`` how many rows it has, and ``starts`` where the pods stand that rules
    for the MDA count from."""

    def __init__(self, racks: MixedRacks, usual_mm: tuple[int, int], on: Sequence[int],
                 across: int, mda_lines: Sequence[int], starts: Sequence[_Start] = ()):  # fmt: skip
        self.racks, self.on, self.across = racks, tuple(on), across
        self.bands = racks.bands(usual_mm)
        given = racks.areas or AreaRules()
        of_hall = {s.rule: _of_hall(s, across) for s in starts}
        waiting = [r for r in given.of("MDA") if r.pod is not None and r not in of_hall]
        kept = tuple(of_hall.get(r, r) for r in given.rule if r not in waiting)
        self.rules, self.places = AreaRules(kept, given.racks), given.place
        self.starts, self.mda_lines = tuple(starts), tuple(sorted(set(mda_lines)))
        self.free = bool(waiting)  # some MDAs' rows aren't known yet
        self.own = self.rules.of("MDA")
        self.mda = Dealer(self.rules, (), 1, (), across)
        self.dealers = [Dealer(self.rules, b.racks.su, b.racks.sus, b.racks.network, across,
                               racks.only(b.name)) for b in racks.block]  # fmt: skip
        halls = across // 2
        middle = sorted(range(halls), key=lambda m: (abs(m - (halls - 1) / 2), m))
        self.middle = frozenset(middle[: racks.mdas])
        self.alone, self.may = cache(self._alone), cache(self._may)
        # what fits where doesn't depend on the bands: other lines with as many rows share it
        self.known = _known(racks, across, self.starts)
        self.dealt, self.hold = cache(self._dealt), cache(self._hold)

    def _alone(self, corridor: int) -> Shut:
        """The lines beside a main corridor that the MDAs have to themselves."""
        return frozenset(
            n for n in range(len(self.on))
            if any(r.is_alone and n * self.across + 2 * corridor + side + 1 in r.numbers
                   for r in self.own for side in (0, 1))
        )  # fmt: skip

    def _may(self, corridor: int) -> list[bool]:
        """Whether an MDA may stand on each line beside a main corridor."""
        return [self.bands[b].mda and all(self.mda.may("MDA", (n, 2 * corridor + side))
                                          for side in (0, 1))
                for n, b in enumerate(self.on)]  # fmt: skip

    def fits(self, i: int, corridor: int, first: int, long: Long) -> bool:
        """Whether a block stands on so many lines from ``first`` on, looked up when known."""
        key = i, corridor, first, long
        if key not in self.known:
            self.known[key] = self._fits(*key)
        return self.known[key]

    def _fits(self, i: int, corridor: int, first: int, long: Long) -> bool:
        rows = {(first + n, 2 * corridor + side): long[n][side]
                for n in range(len(long)) for side in (0, 1)}  # fmt: skip
        d = self.dealers[i]
        if sum(n // d.size for n in rows.values()) < d.sus:
            return False
        if sum(rows.values()) < self.racks.block[i].racks.racks:
            return False
        return d.fit(list(rows), rows) is not None

    def stands(self, corridor: int, long: Long) -> list[tuple[int, ...]]:
        """The lines beside a main corridor that one MDA can take, each way."""
        out = []
        ruled = bool(self.own or self.free or self.places)
        if not self.racks.mdas or (not ruled and corridor not in self.middle):
            return []
        alone, can = self.alone(corridor), self.may(corridor)
        for a in range(len(self.on)):
            places = 0
            for z in range(a, len(self.on)):
                if not can[z] or self.on[z] != self.on[a] or (z in alone) != (a in alone):
                    break
                places += sum(long[z])
                many = z - a + 1
                here = tuple(range(a, z + 1))
                if places >= self.racks.mda and (a in alone or many in self.mda_lines
                                                 or (corridor, here) in self._fixed()):  # fmt: skip
                    out.append(here)
        if len(self.places) < self.racks.mdas:
            return out
        return [x for x in out if (corridor, x) in self._fixed() or any(
            not p.rows and p.corridor in (None, corridor + 1) for p in self.places)]  # fmt: skip

    def _fixed(self) -> list[Stand | None]:
        """The lines of each MDA whose rows are given."""
        return [p.lines(self.across, len(self.on)) for p in self.places]

    def _dealt(self, corridor: int, long: Long, shut: Shut) -> dict[Counts, Stood]:
        """The blocks that the lines beside a main corridor can hold, each number of them that no
        other is as good as, off the lines ``shut``. A block takes as few lines as it can."""
        racks, shut = self.racks, shut | self.alone(corridor)
        count = len(self.on)
        ways: list[dict[Counts, Stood]] = [{} for _ in range(count + 1)]
        ways[0] = {(0,) * len(racks.block): []}
        for a in range(count):
            here = {k: ways[a][k] for k in _least(ways[a])}
            for have, stood in here.items():
                ways[a + 1].setdefault(have, stood)
            if a in shut:
                continue
            for i in self.bands[self.on[a]].blocks:
                b = racks.block[i]
                for z in range(a + 1, count + 1):
                    if z - 1 in shut or self.on[z - 1] != self.on[a]:
                        break
                    if self.fits(i, corridor, a, long[a:z]):
                        at = (corridor, tuple(range(a, z)), b.name)
                        for have, stood in here.items():
                            if b.count is None or have[i] < b.count:
                                ways[z].setdefault((*have[:i], have[i] + 1, *have[i + 1 :]),
                                                   [*stood, at])  # fmt: skip
                        break
        return {k: ways[-1][k] for k in _least(ways[-1])}

    def _hold(self, corridor: int, long: Long) -> list[Counts]:
        """The blocks and, last, the MDAs that the lines beside a main corridor can hold."""
        out = {(*k, 0) for k in self.dealt(corridor, long, frozenset())}
        ruled = self.own or self.free or self.places
        most = self.racks.mdas if ruled else min(1, self.racks.mdas)
        stands = [frozenset(x) for x in self.stands(corridor, long)]
        # one that takes more lines than another it covers holds no more
        stands = [x for x in stands if not any(y < x for y in stands)]
        alone = self.alone(corridor)  # no block stands there anyway
        taken = {frozenset[int]()}
        for n in range(1, most + 1):
            taken = {t | x for t in taken for x in stands if not t & x}
            out |= {
                (*k, n) for t in {t - alone for t in taken} for k in self.dealt(corridor, long, t)
            }
        return _least(out)


@lru_cache(maxsize=8)
def _known(racks: MixedRacks, across: int, starts: tuple[_Start, ...]
           ) -> dict[tuple[int, int, int, Long], bool]:  # fmt: skip
    """Which blocks are known to fit where."""
    return {}


@lru_cache(maxsize=128)
def _dealing(racks: MixedRacks, usual_mm: tuple[int, int], on: tuple[int, ...], across: int,
             mda_lines: tuple[int, ...], starts: tuple[_Start, ...]) -> _Dealing:  # fmt: skip
    """The one for these lines, with all it has worked out: a search asks for the same lines under
    many sizes."""
    return _Dealing(racks, usual_mm, on, across, mda_lines, starts)


def _of_hall(at: _Start, across: int) -> AreaRule:
    """A rule that counts from a pod's rows, with the numbers those have in the hall."""
    rows = sorted((at.line + (n - 1) // 2) * across + 2 * at.corridor + (n - 1) % 2 + 1
                  for n in at.rule.numbers)  # fmt: skip
    return replace(at.rule, pod=None, rows=", ".join(map(str, rows)), alone=at.rule.is_alone)


def _from_pods(racks: MixedRacks) -> list[AreaRule]:
    """The rules for the MDA that count from a pod's rows, by the pod's number."""
    mine = racks.areas.of("MDA") if racks.areas else ()
    return sorted((r for r in mine if isinstance(r.pod, int)), key=lambda r: int(r.pod or 0))


def _first(racks: MixedRacks) -> tuple[_Start, ...]:
    """Where pod 1 would start: the hall's first line, beside its first main corridor."""
    return tuple(_Start(r, 0, 0) for r in _from_pods(racks) if r.pod == 1)


# --- blocks on rows ------------------------------------------------------------------------


def ruled_plans(rows: RowPlan, racks: MixedRacks, trays: PodTrays | None = None, *,
                mda_lines: Sequence[int] = (1, 2)) -> list[PodPlan]:  # fmt: skip
    """Blocks, MDAs and trays on a mixed plan's rows, each in the rows the rules leave it.

    Parameters
    ----------
    rows
        The rows, whose lines say which band they are in.
    racks
        The blocks, the MDAs and their rules.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take where a rule doesn't give it rows of its own.

    Returns
    -------
    list[PodPlan]
        The plans that have what every block asked for, the best first.

    Raises
    ------
    RuleError
        Nothing fits. The message says why.
    """
    spots, center, lines = _spots(rows), _centers(rows), rows.numbered
    across, count = len(rows.rows), len(lines)
    ruled: list[AreaRule | BlockRule] = [*(racks.areas.rule if racks.areas else ()), *racks.rule]
    for r in ruled:
        if (isinstance(r, BlockRule) or r.pod is None) and r.numbers and (
                r.numbers[0] > across * count):  # fmt: skip
            raise RuleError(f"{r.name}: there is no row {r.numbers[0]}; the last is "
                            f"{across * count}.")  # fmt: skip
    longs = [tuple((len(spots[n, 2 * m]), len(spots[n, 2 * m + 1])) for n in range(count))
             for m in range(across // 2)]  # fmt: skip
    usual, on = rows.spacing.cabinet_mm, [x.band for x in lines]
    choices: list[tuple[list[Stand], Stood]] = []
    most: Counts = ()
    why: RuleError | None = None
    for starts in _all_starts(racks, usual, on, across, mda_lines, longs):
        try:
            dealing = _dealing(racks, usual, tuple(on), across, tuple(mda_lines), starts)
            places = _places(dealing, rows, longs, spots, center)
        except RuleError as e:
            why = why or e
            continue
        for stand in places:
            ways: dict[Counts, Stood] = {(0,) * len(racks.block): []}
            for m, long in enumerate(longs):
                shut = frozenset(n for at, x in stand for n in x if at == m)
                ways = _together(racks, ways, dealing.dealt(m, long, shut))
            most = max([most, *ways], key=lambda c: _short(racks, c) if c else ())
            good = [k for k in ways if racks.met(k) and _follow(starts, sorted(ways[k]))]
            if good:
                choices.append((stand, sorted(ways[max(good, key=racks.rank)])))
    if not choices:
        raise why or RuleError(_too_few(racks, most))

    def rank(stood: Stood) -> tuple[int, ...]:
        return racks.rank([sum(p[2] == b.name for p in stood) for b in racks.block])

    choices.sort(key=lambda c: rank(c[1]), reverse=True)
    out = _laid_out(rows, racks, trays or PodTrays(), choices[:_MOST_PLACES], one_side=True)
    if not out:
        raise RuleError(_too_few(racks, most))
    return sorted(out, key=lambda p: tuple(-n for n in racks.rank(counted(racks, p))))


def _all_starts(racks: MixedRacks, usual: tuple[int, int], on: Sequence[int], across: int,
                mda_lines: Sequence[int], longs: Sequence[Long]
                ) -> list[tuple[_Start, ...]]:  # fmt: skip
    """Where each pod that a rule for the MDA counts from may start: for every way to deal the
    blocks without that rule."""
    out: list[tuple[_Start, ...]] = [()]
    for r in _from_pods(racks):
        more: dict[tuple[_Start, ...], None] = {}
        for starts in out:
            if r.pod == 1:
                more[(*starts, _Start(r, 0, 0))] = None
                continue
            dealing = _dealing(racks, usual, tuple(on), across, tuple(mda_lines), starts)
            ways: dict[Counts, Stood] = {(0,) * len(racks.block): []}
            for m, long in enumerate(longs):
                ways = _together(racks, ways, dealing.dealt(m, long, frozenset()))
            for stood in ways.values():
                if len(stood) >= int(r.pod or 0):
                    m, lines, _ = sorted(stood)[int(r.pod or 0) - 1]
                    more[(*starts, _Start(r, m, lines[0]))] = None
        out = list(more)
    return out


def _follow(starts: Sequence[_Start], stood: Stood) -> bool:
    """Whether each pod that a rule counts from stands beside its main corridor, right after the
    rows the rule gives the MDA."""
    for s in starts:
        n = int(s.rule.pod or 0)
        before = sum((m, x[0]) < (s.corridor, s.line) for m, x, _ in stood)
        if before != n - 1 or len(stood) < n or stood[n - 1][0] != s.corridor:
            return False
    return True


def _places(dealing: _Dealing, rows: RowPlan, longs: Sequence[Long], spots: Spots,
            center: Sequence[float]) -> list[list[Stand]]:  # fmt: skip
    """Every way to stand the MDAs."""
    racks, own = dealing.racks, dealing.own
    if not racks.mdas:
        return [[]]
    if not own and not dealing.places and len(longs) < racks.mdas:
        raise RuleError(f"{racks.mdas} MDAs need a main corridor each, and the room has "
                        f"{len(longs)}.")  # fmt: skip
    each = [(m, x) for m, long in enumerate(longs) for x in dealing.stands(m, long)]
    if dealing.places:
        out = stand_mdas(rows, racks, spots, center, each,
                         lambda m, lines: all(dealing.may(m)[n] for n in lines))  # fmt: skip
    else:
        out = [list(some) for some in combinations(each, racks.mdas)
               if all(a[0] != b[0] or (own and not set(a[1]) & set(b[1]))
                      for a, b in combinations(some, 2))]  # fmt: skip
    named = " and ".join(r.name for r in (racks.areas.of("MDA") if racks.areas else ()))
    if not out:
        what = f"an MDA of {racks.mda} racks has" if racks.mdas == 1 else (
            f"{racks.mdas} MDAs of {racks.mda} racks have")  # fmt: skip
        raise RuleError(f"{named + ': ' if named else ''}{what} no place in those rows, with rows "
                        "on both sides of a main corridor for cabinets of its size.")  # fmt: skip
    apart = max((r.apart_mm for r in own), default=0)
    if apart and racks.mdas > 1:
        gaps = [_gap_mm(x, rows, racks, spots, center) for x in out]
        out = [x for x, g in zip(out, gaps, strict=True) if g >= apart - COINCIDENT_MM]
        if not out:
            most, least = (fmt(v, "gap_mm", commas=True, places=0) for v in (max(gaps), apart))
            raise RuleError(f"{named}: two MDAs stand {most} apart at most, and the rule needs "
                            f"{least}.")  # fmt: skip
    return out


def _gap_mm(stands: Sequence[Stand], rows: RowPlan, racks: MixedRacks, spots: Spots,
            center: Sequence[float]) -> float:  # fmt: skip
    """The least distance between the cabinets of two MDAs."""
    boxes = [[s[3] for s in _mda_spots(rows, racks, spots, center, name, at)[: racks.mda]]
             for name, at in zip(ascii_uppercase, stands, strict=False)]  # fmt: skip
    return min(
        (hypot(max(q[0] - p[2], p[0] - q[2], 0), max(q[1] - p[3], p[1] - q[3], 0))
         for one, two in combinations(boxes, 2) for p in one for q in two),
        default=inf,
    )  # fmt: skip


# --- rows for the blocks -------------------------------------------------------------------


def _line_sets(room: Room, spacing: Spacing, racks: MixedRacks, mda_lines: Sequence[int]
               ) -> list[tuple[Line, ...]]:  # fmt: skip
    """The lines that may stand across a room, for each order of the bands and each number of lines
    of every part."""
    bands = racks.bands(spacing.cabinet_mm)
    caps = _caps(racks, bands, spacing, mda_lines)
    upside = mirror_room(room, "x" if room.turned else "y")
    out: dict[tuple[Line, ...], None] = {}
    for order in racks.orders(spacing.cabinet_mm):
        parts = [bands[n] for n in order]
        for there, back in ((room, False), (upside, True)) if room.columns else ((room, False),):
            for lines in fit_bands(there, spacing, parts, range(len(parts)),
                                   [caps[n] for n in order], every=True).values():  # fmt: skip
                lines = tuple(replace(x, band=order[x.band]) for x in lines)
                if back:
                    lines = tuple(
                        replace(x, y_mm=room.width_mm - x.y_mm - bands[x.band].cabinet_mm[1],
                                front=-x.front) for x in reversed(lines))  # fmt: skip
                out[lines] = None
    # lines after the last don't change the numbers of the others: those with more serve as well
    begin = {tuple((x.band, x.touched) for x in lines[:n])
             for lines in out for n in range(len(lines))}  # fmt: skip
    return [x for x in out if tuple((y.band, y.touched) for y in x) not in begin]


class _Rows:
    """Finds the rows along some lines that hold the most, for each number of main corridors."""

    def __init__(self, room: Room, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None,
                 mda_lines: Sequence[int]):  # fmt: skip
        self.room, self.s, self.racks, self.mda_lines = room, spacing, racks, mda_lines
        self.bands = racks.bands(spacing.cabinet_mm)
        self.main_mm, self.starts = _main_mm(spacing, trays), _first(racks)
        self.other = mirror_room(room, "y" if room.turned else "x")
        self.stretches, self.made = cache(self._stretches), cache(self._without)
        self.near: Counts = (0,) * len(racks.block)  # the nearest to what was asked
        least, most = spacing.row_cabinets
        sizes = [spacing.of_size(b.cabinet_mm) for b in self.bands]
        longest = min(room.length_mm, *(x.long_mm(most) for x in sizes))
        self.longest = tuple(x.fits(longest) for x in sizes)
        short = max(x.long_mm(max(1, least)) for x in sizes) * 2 + self.main_mm
        self.halls = max(1, (room.length_mm + spacing.corridor_mm[0])
                         // (short + spacing.corridor_mm[0]))  # fmt: skip

    def _stretches(self, back: bool, lines: tuple[Line, ...]) -> _Stretches:
        """Where rows can stand along some lines, each kind of line in ``of_line`` as a band."""
        there, kinds = self.other if back else self.room, self.of_line(lines)
        bands = [*self.bands, *(self.bands[x.band] for x in lines)] if lines else self.bands
        hit = [False] * len(self.bands) + [x.touched for x in lines]
        own = [replace(x, band=n) for x, n in zip(lines, kinds, strict=True)]
        return _Stretches(there, self.s, bands, hit[: len(bands)], own, self.main_mm)

    def of_line(self, lines: Sequence[Line]) -> list[int]:
        """The band of each line, or one of its own when a column touches it: it loses the places
        that its own columns take, and no other line does."""
        return [len(self.bands) + n if x.touched and self.room.columns else x.band
                for n, x in enumerate(lines)]  # fmt: skip

    def dealing(self, lines: Sequence[Line], halls: int) -> _Dealing:
        """What deals the blocks onto these lines."""
        return _dealing(self.racks, self.s.cabinet_mm, tuple(x.band for x in lines), 2 * halls,
                        tuple(self.mda_lines), self.starts)  # fmt: skip

    def bound(self, lines: Sequence[Line], halls: int) -> list[list[Counts]]:
        """The most blocks and MDAs that these lines could hold, were every row as long as it may
        be: beside all the main corridors, beside all but the first, and so on down to none."""
        try:
            dealing = self.dealing(lines, halls)
        except RuleError:
            return []
        long = tuple((self.longest[x.band],) * 2 for x in lines)
        out = [[(0,) * (len(self.racks.block) + 1)]]
        for m in reversed(range(halls)):
            out.append(_least(self._sum(a, b) for a in out[-1] for b in dealing.hold(m, long)))
        return out[::-1]

    def _without(self, made: Made) -> tuple[int, ...] | None:
        """How good the best that so many lines of each band hold without the rules is; None when
        it isn't what was asked."""
        along = _Stretches(self.room, self.s, self.bands, tuple(n > 0 for n in made[1]), (),
                           self.main_mm)  # fmt: skip
        hold = held(self.racks, tuple(self.bands), tuple(self.mda_lines), made)
        every = [c[:-1] for c in _corridors(along, self.racks, hold)]
        return max((self.racks.rank(c) for c in every if self.racks.met(c)), default=None)

    def without(self, lines: Sequence[Line]) -> tuple[int, ...] | None:
        """The same for some lines: no way to deal them by the rules is better."""
        each = [[sum(x.band == n and x.touched == hit for x in lines)
                 for n in range(len(self.bands))] for hit in (False, True)]  # fmt: skip
        return self.made((tuple(each[0]), tuple(each[1])))

    def _sum(self, a: Counts, b: Counts) -> Counts:
        most = [*(x.count for x in self.racks.block), self.racks.mdas]
        return tuple(x + y if c is None else min(x + y, c)
                     for x, y, c in zip(a, b, most, strict=True))  # fmt: skip

    def ways(self, lines: tuple[Line, ...], halls: int, got: tuple[int, ...] | None
             ) -> Iterator[Way]:  # fmt: skip
        """For each number of blocks better than ``got``, with every MDA, the rows that hold it in
        the least length, from either end of the room."""
        dealing = self.dealing(lines, halls)
        for back in (False, True):
            along = self.stretches(back, lines if self.room.columns else ())
            ways = self._corridors(along, lines, halls, dealing, back, got)
            for counts, way in ways.items():
                self.near = max(self.near, counts[:-1], key=lambda c: _short(self.racks, c))
                if counts[-1] < self.racks.mdas or not self.racks.met(counts[:-1]):
                    continue
                if rows := along.settled(way.rows, way.losses):
                    if back:
                        far = self.room.length_mm
                        rows = tuple(replace(r, x_mm=far - r.x_mm - (r.long_mm or 0))
                                     for r in reversed(rows))  # fmt: skip
                    yield counts[:-1], lines, rows

    def _corridors(self, along: _Stretches, lines: Sequence[Line], halls: int, dealing: _Dealing,
                   back: bool, got: tuple[int, ...] | None) -> dict[Counts, _Way]:  # fmt: skip
        """For each number of blocks and MDAs, the main corridors that hold it in the least length:
        those that can't come to more than ``got`` are left out as soon as that shows."""
        rest = self.bound(lines, halls)
        if back:  # the corridors that are left are then the first ones
            long = tuple((self.longest[x.band],) * 2 for x in lines)
            rest = [[(0,) * (len(self.racks.block) + 1)]]
            for m in range(halls):
                rest.append(_least(self._sum(a, b)
                                   for a in rest[-1] for b in dealing.hold(m, long)))  # fmt: skip
            rest.reverse()

        def hopeful(have: Counts, m: int) -> bool:
            every = (self._sum(have, x) for x in rest[m])
            return got is None or any(self.racks.rank(x[:-1]) > got for x in every)

        usual, kinds = self.s.fits, self.of_line(lines)

        def hold(m: int, one: Holds, two: Holds) -> list[Counts]:
            if back:  # the first row met from the other end is the hall's last
                m, one, two = halls - 1 - m, two, one
            return dealing.hold(m, tuple((one[k][x.touched], two[k][x.touched])
                                         for k, x in zip(kinds, lines, strict=True)))  # fmt: skip

        reach = {(0,) * (len(self.racks.block) + 1): _Way(along.first)}
        for m in range(halls):
            new: dict[Counts, _Way] = {}
            last = m == halls - 1
            starts: dict[int, list[tuple[Counts, _Way]]] = {}
            for have, way in reach.items():
                starts.setdefault(way.start, []).append((have, way))
            for start, ways in starts.items():
                found: dict[tuple[Counts, ...], tuple[int, _Way]] = {}
                for (one, two), (end, a, b) in along.beside(start).items():
                    can = tuple(hold(m, one, two))
                    if can not in found or end < found[can][0]:
                        rows = (Row(a[0], usual(a[1]), a[1]), Row(b[0], usual(b[1]), b[1]))
                        found[can] = end, _Way(0, rows, (a[2], b[2]))
                for can, (end, pair) in found.items():
                    begin = end if last else along.past(end)
                    if begin is None:
                        continue
                    for (have, way), more in ((x, y) for x in ways for y in can):
                        n = self._sum(have, more)
                        if n not in new or begin < new[n].start:
                            new[n] = _Way(begin, (*way.rows, *pair.rows),
                                          (*way.losses, *pair.losses))  # fmt: skip
            reach = {k: w for k, w in new.items() if hopeful(k, m + 1)}
        return {k: w for k, w in reach.items() if w.rows and _end(w) <= along.last}


def fit_ruled(room: Room, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None,
              mda_lines: Sequence[int], at_most: Counts) -> list[PodPlan]:  # fmt: skip
    """The plans of a mixed hall that keep the rules for its rows, the best first.

    Parameters
    ----------
    room
        The room.
    spacing
        The sizes to keep.
    racks
        The blocks, the MDAs and their rules.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take where a rule doesn't give it rows of its own.
    at_most
        The most of each block that the room holds without those rules.

    Returns
    -------
    list[PodPlan]
        The plans.

    Raises
    ------
    RuleError
        No layout keeps every rule with what was asked. The message names the rule, and the blocks
        that then don't fit.
    """
    found, near, why = _fitted(room, spacing, racks, trays, mda_lines, racks.rank(at_most))
    if found:
        return found
    said = why if why and near is None else _too_few(racks, near or (0,) * len(racks.block))
    blame = _to_blame(room, spacing, racks, trays, mda_lines)
    raise RuleError(said if said.startswith(blame) else f"{blame}: {said}")


def _fitted(room: Room, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None,
            mda_lines: Sequence[int], enough: tuple[int, ...]
            ) -> tuple[list[PodPlan], Counts | None, str]:  # fmt: skip
    """The plans found, or the most blocks that would fit and what kept them out."""
    look = _Rows(room, spacing, racks, trays, mda_lines)
    todo, sizes = [], []
    near: Counts = (0,) * len(racks.block)
    for lines in _line_sets(room, spacing, racks, mda_lines):
        for halls in range(1, look.halls + 1):
            sizes.append((halls, len(lines)))
            every = next(iter(look.bound(lines, halls)), [])
            for c in every:
                if c[-1] >= racks.mdas:
                    near = max(near, c[:-1], key=lambda c: _short(racks, c))
            good = [c[:-1] for c in every if racks.met(c[:-1]) and c[-1] >= racks.mdas]
            if good and (without := look.without(lines)) is not None:
                todo.append((min(without, max(map(racks.rank, good))), lines, halls))
    if not todo:
        _there(racks, sizes)
        return [], near, ""
    todo.sort(key=lambda x: x[0], reverse=True)
    plans: list[PodPlan] = []
    got: tuple[int, ...] | None = None
    why = ""
    for bound, lines, halls in todo:
        if got is not None and (got >= enough or bound <= got):
            break
        for counts, _, rows in sorted(look.ways(lines, halls, got), key=lambda x: racks.rank(x[0]),
                                      reverse=True):  # fmt: skip
            if got is not None and racks.rank(counts) <= got:
                break
            try:
                more = ruled_plans(RowPlan(room, spacing, lines, rows), racks, trays,
                                   mda_lines=mda_lines)  # fmt: skip
            except RuleError as e:
                why = why or str(e)
                continue
            plans += more
            got = max(got or (), *(racks.rank(counted(racks, p)) for p in more))
    plans.sort(key=lambda p: tuple(-n for n in racks.rank(counted(racks, p))))
    return plans, None if why else look.near, why


def _to_blame(room: Room, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None,
              mda_lines: Sequence[int]) -> str:  # fmt: skip
    """The rule without which the blocks would fit, or all of them when no one is to blame."""
    areas = racks.areas or AreaRules()
    rules: list[AreaRule | BlockRule] = [*areas.rule, *(r for r in racks.rule if r.keep == "rows")]
    for p in areas.place:
        others = tuple(q for q in areas.place if q != p)
        fewer = replace(racks, areas=replace(areas, place=others))
        if (len(areas.place) == 1 and not rules) or (fewer.ruled and _fitted(
                room, spacing, fewer, trays, mda_lines, ())[0]):  # fmt: skip
            return p.says
    if len(rules) == 1:
        return rules[0].name
    for r in rules:
        fewer = replace(racks, areas=replace(areas, rule=tuple(x for x in areas.rule if x != r)),
                        rule=tuple(x for x in racks.rule if x != r))  # fmt: skip
        if not fewer.ruled or _fitted(room, spacing, fewer, trays, mda_lines, ())[0]:
            return r.name
    return " and ".join([*(r.name for r in rules), *(p.says for p in areas.place)])


def _there(racks: MixedRacks, sizes: Sequence[tuple[int, int]]) -> None:
    """Refuse a place for an MDA beside a main corridor or in a row that no plan has, from how many
    main corridors and lines each has."""
    halls = max((m for m, _ in sizes), default=0)
    last = max((2 * m * n for m, n in sizes), default=0)
    for p in racks.areas.place if racks.areas and sizes else ():
        if p.corridor and p.corridor > halls:
            raise RuleError(f"{p.says}: there is no main corridor {p.corridor}; the room has "
                            f"{halls} at most.")  # fmt: skip
        if p.numbers and p.numbers[-1] > last:
            raise RuleError(f"{p.says}: there is no row {p.numbers[-1]}; the last is {last} "
                            "at most.")  # fmt: skip
