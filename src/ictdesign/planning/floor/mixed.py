"""A hall that mixes several kinds of block: GPU pods beside storage and general compute (#1188).

A **block** is a kind of pod: its cabinets, what they share, the cabinet they stand in, and how
many of it the hall takes. ``MixedRacks`` holds the blocks and the MDAs, and goes wherever a
``planning.floor.pods.PodRacks`` does: ``pod_fit.fit_pods``, ``search.search`` and all that reads
their plans. A pod of a plan says which block it is (``Pod.block``).

* A block takes a number (``count``), at least a number (``at_least``) or, with neither, as many as
  fit. Every block gets what it asked for first. What is left goes to those that take more, in the
  order they are listed.
* A row has cabinets of one size. The rows of one size stand together in a **band** across the
  hall, and one band may stand in two parts, either side of the others.
* An aisle is as wide as the stricter of its two sides needs.
* A ``BlockRule`` keeps blocks ``together``, with no others between them, or ``apart``, never in
  one line of rows, or only in some ``rows`` of the hall. Rules for areas
  (``planning.floor.distribution``) hold for the pods of every block, and
  ``planning.floor.mixed_rules`` finds the layouts that keep both. ``check_blocks``
  says which rule a plan breaks, and why the rule is there.

The how-to guide
[Mix kinds of block in one hall](https://www.ictdesign.dev/howto/mixed-halls/) uses it.

>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> gpu = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3"), sus=8, network=(("SPINE", 4),), mdas=0)
>>> disks = PodRacks(su=("DISK",), sus=30, network=(("S-NET", 2),), mdas=0)
>>> racks = mixed([PodBlock("GPU", gpu), PodBlock("Storage", disks, count=1)], mda=4, mdas=1)
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> plan = fit_pods(Room(30_000, 24_000), sizes, racks).best
>>> [(p.number, p.block) for p in plan.pods]
[(1, 'Storage'), (2, 'GPU'), (3, 'GPU'), (4, 'GPU'), (5, 'GPU'), (6, 'GPU'), (7, 'GPU')]
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from itertools import permutations
from typing import TYPE_CHECKING, Literal

from ...problems import Problem
from ...spaces.floor import RackRole
from ...spaces.rack_views import frame
from ...spaces.racks import Rack
from .distribution import AreaRules, Dealer, row_numbers
from .pods import _MDA_ROLE, _NETWORK_ROLE, _SU_ROLE, PodRacks
from .rows import RowPlan, _slug
from .rules import RuleError

if TYPE_CHECKING:
    from .pods import PodPlan

__all__ = ["Band", "BlockRule", "MixedRacks", "PodBlock", "check_blocks", "mixed"]

Size = tuple[int, int]
KEPT = "SERVICE"  # a place kept for a cooling unit, which any block may have
_COLORS = (_SU_ROLE.color, "#7a5cd0", "#d1568f", "#0f9fb5", "#8a6d3b", "#6b7785")  # by block


@dataclass(frozen=True, slots=True)
class PodBlock:
    """One kind of block: its ``name``, what one is made of (``racks``, with no MDAs), and the
    ``cabinet`` it stands in, the hall's own when left out. The hall takes ``count`` of it, or
    ``at_least`` so many and more where they fit. ``aisle_mm`` is the narrowest aisle its rows
    may have on either side, where that is wider than the hall's."""

    name: str
    racks: PodRacks
    cabinet: Rack | None = field(default=None, hash=False)
    count: int | None = None
    at_least: int = 0
    aisle_mm: int = 0

    def __post_init__(self) -> None:
        if self.count is not None and (self.count < 1 or self.at_least):
            raise RuleError(f"{self.name}: count is 1 or more, and stands in place of at_least.")
        if self.at_least < 0 or self.aisle_mm < 0:
            raise RuleError(f"{self.name}: at_least and the aisle are 0 or more.")
        if self.racks.mdas:
            raise RuleError(f"{self.name}: the MDAs are the hall's, not a block's.")

    @property
    def least(self) -> int:
        """The fewest the hall has to hold."""
        return self.at_least if self.count is None else self.count

    def size_mm(self, usual_mm: Size) -> Size:
        """The width and depth of its cabinet, or the ``usual_mm`` ones."""
        if self.cabinet is None:
            return usual_mm
        f = frame(self.cabinet.rack_type)
        return round(f.width_mm), round(f.depth_mm)


@dataclass(frozen=True, slots=True)
class BlockRule:
    """Which ``blocks``, by name with ``*`` for any letters, stand ``together``, with no other
    block or MDA between them, or ``apart``, with no line of rows that has two of them, or only in
    some ``rows`` of the hall, by number (``"1-4, 9"``); and ``why``. Other blocks may use those
    rows too."""

    keep: Literal["together", "apart", "rows"]
    blocks: tuple[str, ...]
    why: str
    rows: str = ""

    def __post_init__(self) -> None:
        if self.keep not in ("together", "apart", "rows"):
            raise RuleError(f"block_rule: keep is together, apart or rows, not {self.keep}.")
        if self.keep == "rows" and not self.numbers:
            raise RuleError(f"block_rule: rows {self.rows!r} can't be read: give numbers from 1, "
                            'such as "1-4, 9".')  # fmt: skip
        if self.keep != "rows" and self.rows:
            raise RuleError(f'block_rule: rows go with keep = "rows", not {self.keep}.')
        if not self.blocks or not self.why.strip():
            raise RuleError("block_rule: give the blocks it is for, and why.")

    def of(self, names: Iterable[str]) -> list[str]:
        """The names it is for."""
        return [n for n in names if any(fnmatchcase(n, like) for like in self.blocks)]

    @property
    def numbers(self) -> tuple[int, ...]:
        """The numbers of its rows, in order."""
        return row_numbers(self.rows)

    @property
    def name(self) -> str:
        """The rule in words, for messages."""
        who = " and ".join(self.blocks)
        if self.keep == "rows":
            return f"{who} in row{'s' * (len(self.numbers) > 1)} {self.rows} of the hall"
        return f"{who} {self.keep}"


@dataclass(frozen=True, slots=True)
class _BlockRacks(PodRacks):
    """What a block is made of, dealt as the hall's ``rules`` for areas allow and in the rows
    ``only``."""

    rules: AreaRules = field(default_factory=AreaRules)
    only: frozenset[int] | None = None

    def dealer(self, across: int) -> Dealer | None:
        """What keeps its pods to the rules."""
        return Dealer(self.rules, self.su, self.sus, self.network, across, self.only)


@dataclass(frozen=True, slots=True)
class Band:
    """Lines of rows of one kind: the size of their cabinets, the narrowest aisle beside them (0
    for the hall's own), the ``blocks`` that may stand there, by their place in the list, and
    whether the MDAs do."""

    cabinet_mm: Size
    aisle_mm: int
    blocks: tuple[int, ...]
    mda: bool = False


@dataclass(frozen=True, slots=True)
class MixedRacks(PodRacks):
    """What the pods of a mixed hall are made of. What a ``PodRacks`` has is the first block's,
    with the hall's MDAs, which stand in the hall's own cabinet; ``block`` has every block and
    ``rule`` what keeps them together or apart. ``mixed`` makes one."""

    block: tuple[PodBlock, ...] = ()
    rule: tuple[BlockRule, ...] = ()

    def __post_init__(self) -> None:
        names = [b.name for b in self.block]
        if not names:
            raise RuleError("A mixed hall has at least one block.")
        if self.mdas < 0 or (self.mdas and self.mda < 1):
            raise RuleError("Give at least one of each kind of MDA rack.")
        if twice := [n for n, k in Counter(names).items() if k > 1]:
            raise RuleError(f"Two blocks are called {twice[0]}.")
        kinds = Counter(k for b in self.block for k in _kinds(b.racks) if k != KEPT)
        kinds.update(["MDA"] if self.mdas else [])
        if twice := [k for k, n in kinds.items() if n > 1]:
            raise RuleError(f"Two blocks have a cabinet called {twice[0]}: give each its own name, "
                            "so that cables and loads can tell them apart.")  # fmt: skip
        if self.areas:
            self.areas.require([k for b in self.block for k in b.racks.su],
                               [k for b in self.block for k, _ in b.racks.network],
                               self.mdas)  # fmt: skip
        for r in self.rule:
            if not r.of(names):
                raise RuleError(f"block_rule: no block is called {' or '.join(r.blocks)}; there "
                                f"are: {', '.join(names)}.")  # fmt: skip
        for n in names:
            if self.only(n) == frozenset():
                both = " and ".join(r.name for r in self.rule if r.keep == "rows" and r.of([n]))
                raise RuleError(f"{both} can't all be: they leave {n} no row.")

    @property
    def mixed(self) -> bool:
        """Whether the hall mixes several kinds of block."""
        return True

    @property
    def ruled(self) -> bool:
        """Whether a rule keeps an area or a block to some of the hall's rows."""
        return bool(self.areas and (self.areas.rule or self.areas.place)) or any(
            r.keep == "rows" for r in self.rule
        )

    def of(self, block: str) -> PodRacks:
        """What a block is made of."""
        racks = self.block[self.index(block)].racks
        if not self.ruled:
            return racks
        return _BlockRacks(racks.su, racks.sus, racks.network, racks.mda, 0, None, racks.together,
                           self.areas or AreaRules(), self.only(block))  # fmt: skip

    def only(self, block: str) -> frozenset[int] | None:
        """The numbers of the hall's rows that the rules leave a block; None for all of them."""
        mine = [set(r.numbers) for r in self.rule if r.keep == "rows" and r.of([block])]
        return frozenset(set.intersection(*mine)) if mine else None

    def cabinet(self, block: str, usual: Rack) -> Rack:
        """The cabinet a block stands in: its own, or the hall's ``usual`` one."""
        return (self.block[self.index(block)].cabinet if block else None) or usual

    def index(self, block: str) -> int:
        """A block's place in the list."""
        return next(i for i, b in enumerate(self.block) if b.name == block)

    def area(self, kind: str) -> str:
        """The distribution area a kind of cabinet belongs to, ``MDA`` among the kinds."""
        areas = self.areas or AreaRules()
        return "MDA" if kind == "MDA" else areas.area(kind, self._in_su(kind))

    def role(self, kind: str) -> RackRole:
        """The role of a kind of cabinet on a plan: its block, or a network rack or the MDA."""
        if not self._in_su(kind):
            return _MDA_ROLE if kind == "MDA" else _NETWORK_ROLE
        n = self.index(self.block_of(kind))
        return RackRole(_slug(self.block[n].name), self.block[n].name, _COLORS[n % len(_COLORS)])

    def _in_su(self, kind: str) -> bool:
        return any(kind in b.racks.su for b in self.block)

    def kinds(self) -> list[str]:
        """Every kind of cabinet, the blocks' in order and then the MDA."""
        every = [k for b in self.block for k in _kinds(b.racks)]
        return [*dict.fromkeys(every), *(["MDA"] if self.mdas else [])]

    def block_of(self, kind: str) -> str:
        """The block a kind of cabinet is part of; empty for the MDA."""
        return next((b.name for b in self.block if kind in _kinds(b.racks)), "")

    def bands(self, usual_mm: Size) -> tuple[Band, ...]:
        """The bands the lines of rows divide into: one for each size of cabinet and each width of
        aisle, and more where a rule keeps blocks out of each other's rows.

        Parameters
        ----------
        usual_mm
            The width and depth of the hall's own cabinet.

        Returns
        -------
        tuple[Band, ...]
            The bands, the first block's first.
        """
        names = [b.name for b in self.block]
        groups = [set(r.of(names)) for r in self.rule if r.keep == "together"]
        apart = [set(r.of(names)) for r in self.rule if r.keep == "apart"]

        def key(name: str) -> tuple[bool, ...]:
            return tuple(name in g for g in groups)

        out: list[tuple[Size, int, list[int], bool]] = []
        for i, b in enumerate(self.block):
            size = b.size_mm(usual_mm)
            for s, aisle, mine, _ in out:
                there = [names[j] for j in mine]
                if (s, aisle) == (size, b.aisle_mm) and key(there[0]) == key(b.name) and not any(
                        b.name in g and g & set(there) for g in apart):  # fmt: skip
                    mine.append(i)
                    break
            else:
                out.append((size, b.aisle_mm, [i], False))
        if self.mdas:
            for n, (s, aisle, mine, _) in enumerate(out):
                if (s, aisle) == (usual_mm, 0) and not any(key(names[mine[0]])):
                    out[n] = (s, aisle, mine, True)
                    break
            else:
                out.append((usual_mm, 0, [], True))
        return tuple(Band(s, aisle, tuple(mine), mda) for s, aisle, mine, mda in out)

    def orders(self, usual_mm: Size) -> list[tuple[int, ...]]:
        """The orders the bands may stand in across the hall, each band's number once, or one of
        them twice, that keep the ``together`` rules. One whose blocks may all be missing can be
        left out."""
        bands = self.bands(usual_mm)
        need = [b.mda or any(self.block[i].least for i in b.blocks) for b in bands]
        every = list(permutations(range(len(bands))))
        if len(bands) > 1:
            every += [(*o[:at], n, *o[at:]) for o in list(every) for n in range(len(bands))
                      for at in range(len(o) + 1)
                      if n not in o[max(at - 1, 0) : at + 1] and o.index(n) < at]  # fmt: skip
            every += [o for k in range(1, len(bands)) for o in permutations(range(len(bands)), k)
                      if all(n in o for n, x in enumerate(need) if x)]  # fmt: skip
        names = [b.name for b in self.block]
        for r in self.rule:
            if r.keep == "together":
                mine = set(r.of(names))
                theirs = {n for n, b in enumerate(bands) if {names[i] for i in b.blocks} & mine}
                every = [o for o in every if _one_run([n in theirs for n in o])]
        return list(dict.fromkeys(every))

    def aisles_mm(self, rows: RowPlan) -> list[int]:
        """The narrowest aisle beside each line of rows, in the lines' order.

        Parameters
        ----------
        rows
            The rows of a plan made with these blocks.

        Returns
        -------
        list[int]
            For ``mirror.misfits``.
        """
        bands = self.bands(rows.spacing.cabinet_mm)
        return [max(bands[x.band].aisle_mm, rows.spacing.aisle_mm[0]) for x in rows.lines]

    def met(self, counts: Sequence[int]) -> bool:
        """Whether so many of each block is what was asked."""
        return all(n >= b.least and (b.count is None or n <= b.count)
                   for n, b in zip(counts, self.block, strict=True))  # fmt: skip

    def rank(self, counts: Sequence[int]) -> tuple[int, ...]:
        """How good so many of each block is, more being better: those that take as many as fit, in
        their order."""
        return tuple(n for n, b in zip(counts, self.block, strict=True) if b.count is None)


def _kinds(racks: PodRacks) -> tuple[str, ...]:
    return (*racks.su, *(k for k, _ in racks.network))


def _one_run(there: Sequence[bool]) -> bool:
    """Whether those that are there stand side by side."""
    at = [i for i, x in enumerate(there) if x]
    return not at or at[-1] - at[0] + 1 == len(at)


def mixed(blocks: Sequence[PodBlock], *, mda: int = 16, mdas: int = 2,
          areas: AreaRules | None = None, rules: Sequence[BlockRule] = (),
          ) -> MixedRacks:  # fmt: skip
    """What a mixed hall is made of.

    Parameters
    ----------
    blocks
        Its kinds of block. Those that take as many as fit come first in the order listed.
    mda
        The racks in an MDA.
    mdas
        How many MDAs it has.
    areas
        The distribution area of each kind of cabinet, and which rows each area may stand in.
    rules
        Which blocks stand together or apart, or only in some rows.

    Returns
    -------
    MixedRacks
        For ``pod_fit.fit_pods`` or ``search.search``.

    Raises
    ------
    RuleError
        There is no block, two share a name or a kind of cabinet, or a rule names no block.
    """
    if not blocks:
        raise RuleError("A mixed hall has at least one block.")
    first = blocks[0].racks
    return MixedRacks(first.su, first.sus, first.network, mda, mdas, areas, first.together,
                      tuple(blocks), tuple(rules))  # fmt: skip


def check_blocks(plan: PodPlan) -> list[Problem]:
    """What is wrong with the blocks of a plan: too few or too many of one, and each block rule it
    breaks, with the rule's reason.

    Parameters
    ----------
    plan
        The plan. One whose pods are all alike has nothing to check.

    Returns
    -------
    list[Problem]
        ``block-count``, ``block-together``, ``block-apart``, ``block-rows`` and
        ``block-cabinet``, for a pod in rows of another size of cabinet.
    """
    racks = plan.racks
    if not isinstance(racks, MixedRacks):
        return []
    out = []
    names = [b.name for b in racks.block]
    have = Counter(p.block for p in plan.pods)
    for b in racks.block:
        n = have[b.name]
        if n < b.least or (b.count is not None and n > b.count):
            want = f"{b.count}" if b.count is not None else f"at least {b.at_least}"
            out.append(Problem("block-count", f"The hall has {n} of {b.name}, and {want} is "
                               "asked for.", (b.name,)))  # fmt: skip
    usual = plan.rows.spacing.cabinet_mm
    lines = plan.rows.numbered
    for p in plan.pods:
        size = racks.block[racks.index(p.block)].size_mm(usual)
        if any(plan.rows.size_mm(lines[n]) != size for n in p.lines):
            out.append(Problem("block-cabinet", f"Pod {p.number}, {p.block}, stands in rows for "
                               "cabinets of another size.", (p.block,)))  # fmt: skip
    on: list[set[str]] = [set() for _ in lines]
    for p in plan.pods:
        for n in p.lines:
            on[n].add(p.block)
    for m in plan.mdas:
        for n in m.lines:
            on[n].add("the MDA")
    for r in racks.rule:
        mine = set(r.of(names))
        if r.keep == "rows":
            stand = {(c.pod, plan.rows.row_number(c.line, c.row)) for c in plan.cabinets()}
            for p in plan.pods:
                if p.block in mine and (
                    off := sorted(n for q, n in stand if q == p.number and n not in r.numbers)
                ):
                    out.append(Problem("block-rows", f"Pod {p.number}, {p.block}, stands in "
                                       f"row{'s' * (len(off) > 1)} {', '.join(map(str, off))}, and "
                                       f"the rule is {r.name}: {r.why}", (p.block,)))  # fmt: skip
            continue
        if r.keep == "apart":
            for n, there in enumerate(on, 1):
                if len(both := sorted(there & mine)) > 1:
                    out.append(Problem("block-apart", f"Line {n} of the rows has "
                                       f"{' and '.join(both)}, which stay apart: {r.why}",
                                       tuple(both)))  # fmt: skip
            continue
        at = [n for n, there in enumerate(on) if there & mine]
        if not at:
            continue
        between = set().union(*on[at[0] : at[-1] + 1]) - mine
        if between:
            out.append(Problem("block-together", f"{' and '.join(sorted(mine))} stand together, "
                               f"and {' and '.join(sorted(between))} stands among them: {r.why}",
                               tuple(sorted(mine))))  # fmt: skip
    return out
