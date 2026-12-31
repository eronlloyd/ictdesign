"""Which rows each distribution area of a hall may stand in (#994).

A data center's racks belong to **distribution areas**: the main (MDA), intermediate (IDA),
horizontal (HDA), zone (ZDA) and equipment (EDA) areas. ``AreaRules`` says which area each kind of
rack in a pod belongs to, and an ``AreaRule`` keeps one area to some of the hall's rows. Given to
``pods.PodRacks`` as its ``areas``, every plan, search and drawing made from it keeps to them.

Rows are numbered as the plan numbers them, line by line, or from where a pod starts:

* ``AreaRule("MDA", "1-4")`` keeps the MDAs to rows 1 to 4 of the hall.
* ``AreaRule("MDA", "1-4", pod=1)`` gives them the first four rows where pod 1 would start. The pod
  keeps all its cabinets, in the rows that follow.
* ``AreaRule("HDA", "3-4", pod="*")`` keeps the HDA racks of every pod to its own third and fourth
  rows.

An area can have more than one rule, and may then stand in the rows of any of them. The MDA has its
rows to itself unless ``alone`` is False; another area shares its rows unless ``alone`` is True.
An area with no rule may stand in any row that no other area has to itself. A how-to guide,
[Say which rows each area may use](https://www.ictdesign.dev/howto/area-rules/), goes with it.

>>> from ictdesign.planning.floor.pods import PodRacks, pod_plans
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> rules = AreaRules((AreaRule("MDA", "1-4", pod=1),), (("SPINE", "HDA"),))
>>> racks = PodRacks(("NET", "R1", "R2", "R3"), 8, (("SPINE", 4),), mda=4, mdas=1, areas=rules)
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> rows = row_plans(Room(20_000, 20_000), sizes, pairs=True, worth=racks.worth)[0]
>>> plan = pod_plans(rows, racks)[0]
>>> [m.lines for m in plan.mdas], [p.lines for p in plan.pods]
([(0, 1)], [(2, 3), (4, 5)])
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, pairwise, product

from .rules import RuleError

__all__ = ["AREAS", "AreaRule", "AreaRules", "row_numbers"]

AREAS = ("MDA", "IDA", "HDA", "ZDA", "EDA")
At = tuple[int, int]  # a line and a row beside it, both from 0


@lru_cache
def row_numbers(text: str) -> tuple[int, ...]:
    """The numbers in text such as ``"1-4, 9"``, in order; none when it can't be read."""
    out: set[int] = set()
    for part in text.split(","):
        m = re.fullmatch(r"\s*([1-9]\d{0,4})\s*(?:-\s*([1-9]\d{0,4})\s*)?", part)
        if not m or int(m[2] or m[1]) < int(m[1]):
            return ()
        out.update(range(int(m[1]), int(m[2] or m[1]) + 1))
    return tuple(sorted(out))


@dataclass(frozen=True, slots=True)
class AreaRule:
    """The ``rows`` an ``area`` may stand in, by number: ``"1-4, 9"``.

    They are the hall's rows, or with ``pod`` they are counted from the first row of that pod, or of
    every pod (``"*"``). The MDA takes a pod's number, and the other areas, which each pod has
    racks of, take ``"*"``. ``alone`` says whether no other area may stand in them: by default the
    MDA has its rows to itself, and the others share theirs. ``apart_mm`` is the least distance
    between two MDAs, from cabinet to cabinet."""

    area: str
    rows: str
    pod: int | str | None = None
    alone: bool | None = None
    apart_mm: float = 0

    def __post_init__(self) -> None:
        if self.area not in AREAS:
            raise RuleError(f"{self.area!r} is no distribution area: use one of "
                            f"{', '.join(AREAS)}.")  # fmt: skip
        if not self.numbers:
            raise RuleError(f"{self.area}: rows {self.rows!r} can't be read: give numbers from 1, "
                            'such as "1-4, 9".')  # fmt: skip
        main = self.area == "MDA"
        if main and not (self.pod is None or (type(self.pod) is int and self.pod > 0)):
            raise RuleError("MDA: pod is the number of the pod whose first rows it takes, from 1.")
        if not main and self.pod not in (None, "*"):
            raise RuleError(f'{self.area}: every pod has its own racks, so pod is "*", for the '
                            "rows of each, or left out.")  # fmt: skip
        if self.apart_mm < 0 or (self.apart_mm and not main):
            raise RuleError(f"{self.area}: apart_mm is the least distance between two MDAs.")

    @property
    def numbers(self) -> tuple[int, ...]:
        """The numbers of its rows, in order."""
        return row_numbers(self.rows)

    @property
    def is_alone(self) -> bool:
        """Whether no other area may stand in its rows."""
        return self.area == "MDA" if self.alone is None else self.alone

    @property
    def name(self) -> str:
        """The rule in words, for messages."""
        of = "every pod" if self.pod == "*" else f"pod {self.pod}" if self.pod else "the hall"
        return f"{self.area} in row{'s' * (len(self.numbers) > 1)} {self.rows} of {of}"


@dataclass(frozen=True, slots=True)
class AreaRules:
    """Each ``rule``, and the area each kind of rack belongs to (``racks``, by the names
    ``PodRacks`` gives them). A kind that isn't named has the usual one: a pod's shared network
    racks are HDA, and the cabinets of an SU are EDA."""

    rule: tuple[AreaRule, ...] = ()
    racks: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        for kind, area in self.racks:
            if area not in AREAS:
                raise RuleError(f"{kind}: {area!r} is no distribution area: use one of "
                                f"{', '.join(AREAS)}.")  # fmt: skip
            if area == "MDA":
                raise RuleError(f"{kind}: a pod's racks are not in the MDA, which has racks of its "
                                "own.")  # fmt: skip
        if len(dict(self.racks)) < len(self.racks):
            raise RuleError("A kind of rack belongs to one area.")
        # Rules that count from a pod's rows are told apart when the pods are dealt.
        for one, two in combinations([r for r in self.rule if r.pod is None], 2):
            a, b = set(one.numbers), set(two.numbers)
            if one.area != two.area and (
                    (one.is_alone and two.is_alone and a & b)
                    or (one.is_alone and b <= a) or (two.is_alone and a <= b)):  # fmt: skip
                raise RuleError(f"{one.name} and {two.name} can't both be: they need the same row, "
                                f"{min(a & b)}.")  # fmt: skip

    def of(self, area: str) -> tuple[AreaRule, ...]:
        """The rules of one area."""
        return tuple(r for r in self.rule if r.area == area)

    def require(self, su: Sequence[str], network: Iterable[str], mdas: int) -> None:
        """Raise a ``RuleError`` for a kind of rack that a pod doesn't have, or a rule for an area
        that no rack belongs to.

        Parameters
        ----------
        su, network
            The kinds of cabinet in an SU, and of network rack.
        mdas
            How many MDAs there are.
        """
        kinds = [*su, *network]
        if extra := sorted({k for k, _ in self.racks} - set(kinds)):
            raise RuleError(f"{extra[0]}: a pod has no such rack: it has {', '.join(kinds)}.")
        used = {self.area(k, k in su) for k in kinds} | ({"MDA"} if mdas else set())
        for r in self.rule:
            if r.area not in used:
                raise RuleError(f"{r.name}: no rack belongs to that area.")

    def area(self, kind: str, in_su: bool) -> str:
        """The area a kind of rack belongs to.

        Parameters
        ----------
        kind
            Its name.
        in_su
            Whether it is a cabinet of an SU.

        Returns
        -------
        str
            One of ``AREAS``.
        """
        return dict(self.racks).get(kind, "EDA" if in_su else "HDA")


class Dealer:
    """Deals pods onto the rows beside one main corridor so that every rack stands where its area
    may. ``across`` is how many rows a line has. The rows are as ``pods._spots`` gives them. With
    ``only``, the pods keep to the rows of the hall with those numbers."""

    def __init__(self, rules: AreaRules, su: Sequence[str], sus: int,
                 network: Sequence[tuple[str, int]], across: int,
                 only: frozenset[int] | None = None):  # fmt: skip
        self.only = only
        self.rules, self.sus, self.size, self.across = rules, sus, len(su), across
        self.su_areas = {rules.area(k, True) for k in su}
        self.need: dict[str, int] = {}  # network racks of each area
        for k, n in network:
            a = rules.area(k, False)
            self.need[a] = self.need.get(a, 0) + n

    def may(self, area: str, at: At, first: int | None = None) -> bool:
        """Whether an area may stand in a row, for a pod that starts at the line ``first``."""

        def there(r: AreaRule) -> bool:
            line, row = at
            if r.pod is None:
                return line * self.across + row + 1 in r.numbers
            return r.pod == "*" and first is not None and (
                2 * (line - first) + row % 2 + 1 in r.numbers)  # fmt: skip

        if self.only is not None and at[0] * self.across + at[1] + 1 not in self.only:
            return False
        own = [r for r in self.rules.of(area) if area != "MDA" or r.pod is None]
        if own and not any(map(there, own)):
            return False
        return not any(r.is_alone and there(r) for r in self.rules.rule if r.area != area)

    def fit(self, rows: Sequence[At], long: Mapping[At, int]) -> dict[At, int] | None:
        """How many SUs each row of one pod may take, so that its network racks have a place too:
        the most first where fewest of them may stand. None when the pod doesn't fit."""
        first = rows[0][0]
        may = {r: frozenset(a for a in self.need if self.may(a, r, first)) for r in rows}
        most = {r: long[r] // self.size if all(self.may(a, r, first) for a in self.su_areas) else 0
                for r in rows}  # fmt: skip
        if sum(most.values()) < self.sus:
            return None
        # Rows that the same areas may use are as good as each other.
        groups: dict[frozenset[str], list[At]] = {}
        for r in rows:
            groups.setdefault(may[r], []).append(r)
        kinds = sorted(groups, key=lambda k: (len(k), sorted(k)))
        room = [sum(most[r] for r in groups[k]) for k in kinds]
        free = [sum(long[r] for r in groups[k]) for k in kinds]
        for take in product(*(range(n, -1, -1) for n in room[:-1])):
            last = self.sus - sum(take)
            if 0 <= last <= room[-1]:
                left = {k: f - self.size * n
                        for k, f, n in zip(kinds, free, (*take, last), strict=True)}  # fmt: skip
                if self.hosts(left, self.need):
                    return self._share(rows, groups, dict(zip(kinds, (*take, last), strict=True)),
                                       most)  # fmt: skip
        return None

    @staticmethod
    def hosts(left: Mapping[frozenset[str], int], need: Mapping[str, int]) -> bool:
        """Whether the positions left hold the racks of every area, each where it may stand: any
        areas together need no more than the rows open to one of them have."""
        areas = [a for a, n in need.items() if n]
        return all(
            sum(n for k, n in left.items() if k & set(some)) >= sum(need[a] for a in some)
            for m in range(1, len(areas) + 1)
            for some in combinations(areas, m)
        )

    @staticmethod
    def _share(rows: Sequence[At], groups: Mapping[frozenset[str], list[At]],
               take: Mapping[frozenset[str], int], most: Mapping[At, int]
               ) -> dict[At, int]:  # fmt: skip
        """The SUs of each group over its rows: those not needed are left out nearest the pod's
        middle."""
        mid = (rows[0][0] + rows[-1][0]) / 2
        out = dict(most)
        for k, mine in groups.items():
            extra = sum(most[r] for r in mine) - take[k]
            for r in sorted(mine, key=lambda r: (abs(r[0] - mid), r)):
                drop = min(extra, out[r])
                out[r] -= drop
                extra -= drop
        return out

    def seat(self, rows: Sequence[At], long: Mapping[At, int], sus: Mapping[At, int],
             kinds: Sequence[str]) -> list[At]:  # fmt: skip
        """The row of each network rack, in the order of ``kinds``: spread over the rows its area
        may use, the pod's middle first, and never so that a later rack has no place."""
        first, mid = rows[0][0], (rows[0][0] + rows[-1][0]) / 2
        may = {r: frozenset(a for a in self.need if self.may(a, r, first)) for r in rows}
        central = sorted(rows, key=lambda r: (abs(r[0] - mid), r))
        spare = {r: long[r] - self.size * sus[r] for r in rows}
        need, net, out = dict(self.need), dict.fromkeys(rows, 0), []
        for kind in kinds:
            area = self.rules.area(kind, False)
            need[area] -= 1
            for r in sorted((r for r in central if area in may[r] and net[r] < spare[r]),
                            key=lambda r: net[r]):  # fmt: skip
                net[r] += 1
                left: dict[frozenset[str], int] = {}
                for q in rows:
                    left[may[q]] = left.get(may[q], 0) + spare[q] - net[q]
                if self.hosts(left, need):
                    out.append(r)
                    break
                net[r] -= 1
        return out

    def deal(self, corridor: int, lines: Sequence[int], long: Mapping[At, int]
             ) -> list[tuple[int, ...]]:  # fmt: skip
        """The most pods some lines in a row hold beside a main corridor, each over as few lines
        as it can, from the first line on."""
        n = len(lines)
        ends: list[int | None] = []  # where a pod that starts at each line is whole
        for i in range(n):
            rows: list[At] = []
            end = None
            for j in range(i, n):
                rows += [(lines[j], 2 * corridor + side) for side in (0, 1)]
                if self.fit(rows, long) is not None:
                    end = j + 1
                    break
            ends.append(end)
        best = [0] * (n + 1)
        for i in range(n - 1, -1, -1):
            e = ends[i]
            best[i] = max(best[i + 1], 0 if e is None else 1 + best[e])
        out, i = [], 0
        while i < n and best[i]:
            e = ends[i]
            if e is not None and best[i] == 1 + best[e]:
                out.append(tuple(lines[i:e]))
                i = e
            else:
                i += 1
        return out


def splits(run: Sequence[int], many: int, long: Sequence[int] | None
           ) -> Iterator[tuple[tuple[int, ...], ...]]:  # fmt: skip
    """The ways ``many`` MDAs can stand on lines in a row, each on lines of its own, in order.

    Parameters
    ----------
    run
        The lines.
    many
        How many MDAs.
    long
        How many lines each may take, with the others left to the pods. None shares all of the
        lines out.

    Yields
    ------
    tuple[tuple[int, ...], ...]
        The lines of each MDA.
    """
    if not many:
        yield ()
        return
    if long is None:
        for cuts in combinations(range(1, len(run)), many - 1):
            at = (0, *cuts, len(run))
            yield tuple(tuple(run[a:b]) for a, b in pairwise(at))
        return
    for a in range(len(run)):
        for n in long:
            if a + n <= len(run):
                for rest in splits(run[a + n :], many - 1, long):
                    yield tuple(run[a : a + n]), *rest


def runs(lines: Iterable[int]) -> list[tuple[int, ...]]:
    """Lines as runs with none missing between.

    Parameters
    ----------
    lines
        Their numbers.

    Returns
    -------
    list[tuple[int, ...]]
        The runs, in order.
    """
    out: list[list[int]] = []
    for n in sorted(lines):
        if out and out[-1][-1] == n - 1:
            out[-1].append(n)
        else:
            out.append([n])
    return [tuple(x) for x in out]
