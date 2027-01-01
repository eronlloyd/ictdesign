"""Pods, MDAs and cable trays put onto rows fitted to a room (#994).

``planning.floor.rows`` finds where cabinets can stand. This deals them out, under these words:

* A **main corridor** has a row on each side. Rows come in pairs, so a plan needs an even number.
* A **pod** is the scalable units (SUs) that share one compute fabric. It takes both rows beside
  one main corridor, over as many lines in a row as its cabinets need.
* An SU's cabinets stand side by side in one row. The pod's **network racks** stand nearest the
  main corridor, spread over its rows.
* An **MDA** takes the positions nearest the middle main corridors. Its lines hold nothing else.
* A **row tray** runs over each row in use, a **backbone tray** along each main corridor, and
  **cross trays** join the backbone trays: over an aisle, or over the way along a wall. A **row
  crossing** (``PodPlan.with_row_crossing``) runs across the rows of a pod between their ends: it
  joins their trays, or passes over them on a tray tier of its own.
* With ``PodTrays(backbone_trays=2)``, two backbone trays run over each main corridor, A and B, one
  along each side, so that the trunks to two MDAs can run apart. It is for a hall whose
  availability requirement asks for that: the main corridors must be wide enough for both.

``pod_plans`` tries every line an MDA can start on, and gives the plans with the most pods first.
For each it deals as many pods as those rows hold: taking lines in order, each pod as few as it
can, leaves none out. No cable is routed yet, so a tray here may still be too full.
A how-to guide,
[Deal pods, MDAs and trays onto the rows](https://www.ictdesign.dev/howto/pods-and-trays/), goes
with it.

>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> rows = row_plans(Room(20_000, 20_000), sizes, pairs=True, worth=racks.worth)[0]
>>> plan = pod_plans(rows, racks)[0]
>>> [(p.number, p.corridor, p.lines) for p in plan.pods], [m.lines for m in plan.mdas]
([(1, 0, (0, 1)), (2, 0, (3, 4))], [(2,)])
>>> [t.name for t in plan.pathways()][:3]
['Corridor 1 backbone tray', 'Row 1 tray', 'Row 2 tray']
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise, product
from math import ceil, floor, hypot
from string import ascii_uppercase

from ...geometry.plan import boxes_overlap
from ...pathways.components import LEAST_WATERFALL_MM, sweep_radius
from ...pathways.raceway_parts import leg_mm, size_slug
from ...pathways.trapezes import TrapezeParts
from ...pathways.tray_supports import support
from ...precision import COINCIDENT_MM, fmt, within
from ...spaces.floor import (
    TIER_MM,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    RackRole,
    Space,
)
from ...spaces.rack_views import frame
from ...spaces.racks import Rack
from ...supports.strut import profile
from .distribution import AreaRule, AreaRules, Dealer, runs, splits
from .rows import RowPlan, _slug
from .rules import RuleError

__all__ = ["FloorTrays", "Mda", "Pod", "PodCabinet", "PodPlan", "PodRacks", "PodTrays",
           "RowCrossing", "TrayLines", "TraySizes", "pod_plans"]  # fmt: skip

Box = tuple[float, float, float, float]
Span = tuple[float, float]
IN = 25.4
_AISLES = 2  # an MDA is reached from both sides: a cross tray each
_MOST_PLACES = 100  # the places tried for the MDAs under area rules, those with the most pods first


@dataclass(frozen=True, slots=True)
class PodRacks:
    """What a pod and an MDA are made of. ``su`` names the cabinets of one SU in the order they
    stand, from the main corridor outward; a pod has ``sus`` of them and shares ``network`` racks,
    each kind with how many. There are ``mdas`` MDAs of ``mda`` racks. ``areas`` says which
    distribution area each kind belongs to, and which rows each may stand in. ``together`` names
    the kinds that stand side by side where a row has room for it, each with how many in a run:
    three places of 600 mm that keep room for one wide cooling unit, for example."""

    su: tuple[str, ...]
    sus: int
    network: tuple[tuple[str, int], ...] = ()
    mda: int = 16
    mdas: int = 2
    areas: AreaRules | None = None
    together: tuple[tuple[str, int], ...] = ()

    def __post_init__(self):
        if not self.su or self.sus < 1:
            raise RuleError("A pod needs at least one SU, and an SU at least one cabinet.")
        if len(set(self.su)) < len(self.su) or len(dict(self.network)) < len(self.network):
            raise RuleError("Each cabinet of an SU, and each kind of network rack, needs its own "
                            "name.")  # fmt: skip
        if any(n < 1 for _, n in self.network) or self.mdas < 0 or (self.mdas and self.mda < 1):
            raise RuleError("Give at least one of each kind of network rack and MDA rack.")
        if odd := [k for k, n in self.together if n < 1 or k not in dict(self.network)]:
            raise RuleError(f"{odd[0]} can't stand together: it is no network rack, or its run is "
                            "shorter than 1.")  # fmt: skip
        if self.areas:
            self.areas.require(self.su, [k for k, _ in self.network], self.mdas)

    @property
    def network_racks(self) -> int:
        """The network racks one pod's SUs share."""
        return sum(n for _, n in self.network)

    @property
    def racks(self) -> int:
        """The cabinets of one pod."""
        return self.sus * len(self.su) + self.network_racks

    def dealer(self, across: int) -> Dealer | None:
        """What keeps the pods to the area rules on lines of ``across`` rows; None when there are
        no rules to keep to."""
        if not self.areas or not (self.areas.rule or self.areas.place):
            return None
        return Dealer(self.areas, self.su, self.sus, self.network, across)

    def area(self, kind: str) -> str:
        """The distribution area a kind of cabinet belongs to, ``MDA`` among the kinds."""
        areas = self.areas or AreaRules()
        return "MDA" if kind == "MDA" else areas.area(kind, kind in self.su)

    @property
    def mixed(self) -> bool:
        """Whether the hall mixes several kinds of block (``planning.floor.mixed``)."""
        return False

    def of(self, block: str) -> PodRacks:
        """What a pod of one ``block`` is made of: this, in a hall whose pods are all alike
        (``planning.floor.mixed`` has the others)."""
        return self

    def kinds(self) -> list[str]:
        """Every kind of cabinet: an SU's, the network racks and the MDA's."""
        return [*self.su, *(k for k, _ in self.network), *(["MDA"] if self.mdas else [])]

    def cabinet(self, block: str, usual: Rack) -> Rack:
        """The cabinet a pod of one ``block`` stands in: the hall's ``usual`` one, unless the hall
        mixes blocks and it has its own."""
        return usual

    def role(self, kind: str) -> RackRole:
        """The role of a kind of cabinet on a plan: its distribution area when ``areas`` is given,
        and otherwise whether it is in the MDA, a network rack or part of an SU."""
        if self.areas:
            return _AREA_ROLES[self.area(kind)]
        return _MDA_ROLE if kind == "MDA" else _SU_ROLE if kind in self.su else _NETWORK_ROLE

    def roles(self) -> list[RackRole]:
        """Every role its cabinets have, each once: the SUs' first, then the network racks' and
        the MDA's."""
        return list(dict.fromkeys(map(self.role, self.kinds())))

    def worth(self, cabinets: int) -> float:
        """What a row of so many cabinets is worth to ``rows.fit_rows``: the whole SUs it holds,
        and a little less than an SU's cabinet is worth for each position left over, where a network
        rack can stand. So a whole SU always counts for more than the loose positions."""
        return cabinets // len(self.su) + 0.8 * (cabinets % len(self.su)) / len(self.su)


@dataclass(frozen=True, slots=True)
class TraySizes:
    """The width and depth in inches of the row, backbone and cross trays of one ``tray_tier``,
    from 2 up, where they aren't those of tray tier 1. What is left out is as large as there."""

    tray_tier: int
    row_in: tuple[float, float] | None = None
    backbone_in: tuple[float, float] | None = None
    cross_in: tuple[float, float] | None = None


_KINDS = {"row_in": "row trays", "backbone_in": "backbone trays", "cross_in": "cross trays"}


@dataclass(frozen=True, slots=True)
class PodTrays:
    """The trays to lay: the width and depth in inches of the row, backbone and cross trays, what
    they are made of (``carrier``, as ``spaces.floor.Pathway`` takes it) and the height of their
    undersides. ``cross_trays`` is how many have to join the backbone trays, ``straight_mm`` the
    straight piece kept between two fittings, and ``gap_mm`` what a tray keeps from a column.
    ``held_by`` hangs them from another support than a trapeze (``pathways.tray_supports``).
    ``tier`` lays trays of other sizes stacked over them, ``spaces.floor.TIER_MM`` apart, with
    cables in them yet or not. A tray tier below the highest one listed is laid too.
    ``backbone_trays`` is how many run over each main corridor: with 2, tray A runs along the side
    of its first row and tray B along the other, every row tray meets both, and the two cross trays
    hang either side of all the pods."""

    row_in: tuple[float, float] = (24, 6)
    backbone_in: tuple[float, float] = (30, 6)
    cross_in: tuple[float, float] = (30, 6)
    carrier: str = "basket"
    elevation_mm: float = 2700.0
    cross_trays: int = _AISLES
    straight_mm: float = 50.0
    gap_mm: float = 50.0
    held_by: str = ""
    tier: tuple[TraySizes, ...] = ()
    backbone_trays: int = 1

    def __post_init__(self):
        self._stacked()
        if self.cross_trays not in (1, 2):
            raise RuleError("One or two cross trays join the backbone trays.")
        if self.backbone_trays not in (1, 2):
            raise RuleError("One or two backbone trays run over a main corridor.")
        if self.backbone_trays == 2 and self.cross_trays != 2:
            raise RuleError("Two backbone trays need two cross trays: with one, the trunks of both "
                            "MDAs would share it.")  # fmt: skip
        if self.held_by and support(self.held_by).mount not in ("center", "rod", "c", "rope"):
            raise RuleError(f"Row trays run over cabinets, away from the walls, so {self.held_by} "
                            "cannot hold them: use center-hanger.")  # fmt: skip

    def _stacked(self) -> None:
        """Refuse tray tiers listed twice, those of no size, and a tray too deep for the room under
        the one over it."""
        listed = [t.tray_tier for t in self.tier]
        if any(n < 2 for n in listed) or len(set(listed)) < len(listed):
            raise RuleError("trays: list each tray tier once, from 2 up; row_in, backbone_in and "
                            "cross_in are the sizes of tray tier 1.")  # fmt: skip
        room = TIER_MM - profile(TrapezeParts().profile).height_mm  # over it, its neighbor's strut
        for kind, name in _KINDS.items():
            stack = [getattr(self, kind), *self.upper_in(kind)]
            for n, (wide, deep) in enumerate(stack, 1):
                if min(wide, deep) <= 0:
                    raise RuleError(f"trays: the {name} of tray tier {n} need a width and a depth.")
                if n < len(stack) and not within(deep * IN, room):
                    raise RuleError(
                        f"trays: the {name} of tray tier {n} are {fmt(deep, 'depth_in')} in "
                        f"({fmt(deep * IN, 'depth_mm', places=0)}) deep, and tray tier {n + 1} "
                        f"leaves them {fmt(room, 'room_mm', places=0)}.")  # fmt: skip

    def upper_in(self, kind: str) -> tuple[tuple[float, float], ...]:
        """The width and depth in inches of one kind of tray in tray tier 2 and up.

        Parameters
        ----------
        kind
            ``row_in``, ``backbone_in`` or ``cross_in``.

        Returns
        -------
        tuple[tuple[float, float], ...]
            A size for each tray tier to the highest listed; none when none is.
        """
        given = {t.tray_tier: getattr(t, kind) for t in self.tier}
        return tuple(given.get(n) or getattr(self, kind)
                     for n in range(2, max(given, default=1) + 1))  # fmt: skip

    def over_rows(self, tray_tier: int) -> None:
        """Refuse a tray tier for a tray that passes over the row trays, when they use it or leave
        no room under it.

        Parameters
        ----------
        tray_tier
            The tray tier it is to hang on.

        Raises
        ------
        RuleError
            The row trays use it, or the tray under it is too deep.
        """
        stack = [self.row_in, *self.upper_in("row_in")]
        if tray_tier <= len(stack):
            raise RuleError(f"The row trays use tray tier {len(stack)}: a row crossing passes over "
                            f"them on tray tier {len(stack) + 1} or up.")  # fmt: skip
        deep = stack[-1][1] * IN
        room = TIER_MM * (tray_tier - len(stack)) - profile(TrapezeParts().profile).height_mm
        if not within(deep, room):
            raise RuleError(f"The row trays are {fmt(deep, 'depth_mm', places=0)} deep, and a row "
                            f"crossing on tray tier {tray_tier} leaves them "
                            f"{fmt(room, 'room_mm', places=0)}.")  # fmt: skip

    @property
    def widest(self) -> PodTrays:
        """The same trays with each kind as wide as its widest tray tier: what has to keep clear of
        columns, cabinets and one another's fittings."""
        if not self.tier:
            return self
        most = {k: max((getattr(self, k), *self.upper_in(k))) for k in _KINDS}
        return replace(self, tier=(), **most)

    def systems(self) -> tuple[PodTrays, ...]:
        """Each set of trays to lay, those overhead first."""
        return (self,)

    @property
    def overhead(self) -> PodTrays | None:
        """The trays over the cabinets, if there are any."""
        return next((t for t in self.systems() if not isinstance(t, FloorTrays)), None)

    @property
    def under_floor(self) -> FloorTrays | None:
        """The trays under a raised floor, if there are any."""
        return next((t for t in self.systems() if isinstance(t, FloorTrays)), None)

    def fittings_mm(self, one_in: tuple[float, float], two_in: tuple[float, float]) -> float:
        """The least distance between the centers of two trays that meet a third, wider or as
        wide, at a tee or a cross each: both fittings' reach and a straight piece."""
        reach = 0.0
        for size in (one_in, two_in):
            w = max(size, self.backbone_in)
            tray = Pathway("", ((0, 0), (1, 0)), w[0] * IN, depth_mm=w[1] * IN,
                           carrier=self.carrier)  # fmt: skip
            reach += sweep_radius(tray)[0] + tray.width_mm / 2
            if self.carrier == "raceway":  # its tees go on straight past the curve
                reach += leg_mm("tee", size_slug(tray.width_mm, w[1] * IN))
        return reach + self.straight_mm

    @property
    def apart_mm(self) -> float:
        """The least distance between the centers of two backbone trays over one main corridor:
        room for the fittings of both, on the row trays and on the cross trays."""
        t = self.widest
        return max(t.fittings_mm(size, size) for size in (t.backbone_in, t.row_in, t.cross_in))

    @property
    def beside_mm(self) -> float:
        """The least distance from the center of a backbone tray to the row beside it, where two run
        over a main corridor: the reach of its fittings, so that they stay off the cabinets."""
        t = self.widest
        return (t.fittings_mm(t.backbone_in, t.backbone_in) - t.straight_mm) / 2

    @property
    def main_corridor_mm(self) -> int:
        """The narrowest main corridor that two backbone trays and their fittings fit over; 0 with
        one tray, which goes over any corridor the rows leave."""
        overhead = self.overhead
        if overhead is None or overhead.backbone_trays == 1:
            return 0
        return ceil(overhead.apart_mm + 2 * overhead.beside_mm)


@dataclass(frozen=True, slots=True)
class FloorTrays(PodTrays):
    """The same trays under a raised floor. Each runs in the middle of a line of tiles, between two
    lines of pedestals: a row's under its cabinets, in the line nearest their middle, and the
    backbone and cross trays in the lines nearest their places overhead. ``tile_mm`` is a tile's
    side and ``start_mm`` a corner of any of them, in the building's coordinates. The insides of
    the fittings turn on ``bend_radius_mm``, tight enough to pass the pedestals. ``over`` are the
    trays to lay overhead as well, for a hall with both; there are none when left out."""

    row_in: tuple[float, float] = (18, 6)
    backbone_in: tuple[float, float] = (18, 6)
    cross_in: tuple[float, float] = (18, 6)
    elevation_mm: float = -280.0
    bend_radius_mm: float = 152.4
    tile_mm: float = 600.0
    start_mm: tuple[float, float] = (0.0, 0.0)
    over: PodTrays | None = None

    def __post_init__(self) -> None:
        PodTrays.__post_init__(self)
        if self.held_by:
            raise RuleError("Trays under a floor stand on the slab or on its pedestals: leave out "
                            "held_by.")  # fmt: skip
        if self.elevation_mm >= 0 or self.tile_mm <= 0:
            raise RuleError("Trays under a floor have an elevation below 0, and tiles a size.")
        if self.tier:
            raise RuleError("Trays under a floor are all of one size: leave out their tiers.")
        if self.backbone_trays != 1:
            raise RuleError("One backbone tray runs under each main corridor: two are for trays "
                            "overhead.")  # fmt: skip
        if isinstance(self.over, FloorTrays):
            raise RuleError("Give the trays overhead as over, not more trays under the floor.")

    def systems(self) -> tuple[PodTrays, ...]:
        """Each set of trays to lay, those overhead first."""
        return (self.over, self) if self.over else (self,)

    def lane(self, at_mm: float, start_mm: float, half_mm: float, shut: Iterable[Span],
             reach_mm: float) -> float:  # fmt: skip
        """The middle of the line of tiles nearest a place that has no column in a tray's way.

        Parameters
        ----------
        at_mm
            The place, across the tray.
        start_mm
            Where a tile begins, on the same axis.
        half_mm
            Half the tray's width.
        shut
            Where the columns are.
        reach_mm
            How far to look for a clear one; past it, the nearest will do.

        Returns
        -------
        float
            The middle of the line.
        """
        columns = [(a - half_mm - self.gap_mm, b + half_mm + self.gap_mm) for a, b in shut]
        first = floor((at_mm - start_mm) / self.tile_mm)
        around = ceil(reach_mm / self.tile_mm)
        lanes = sorted((start_mm + (first + k + 0.5) * self.tile_mm
                        for k in range(-around, around + 1)),
                       key=lambda v: (round(abs(v - at_mm), 3), v))  # fmt: skip
        good = (v for v in lanes if abs(v - at_mm) <= reach_mm
                and not any(a < v < b for a, b in columns))  # fmt: skip
        return next(good, lanes[0])


@dataclass(frozen=True, slots=True)
class TrayLines:
    """Where one set of a plan's ``trays`` runs in the rows' frame, and what each is called: the
    backbone tray of each main corridor (``corridors``), the row trays of each line (``lines``) and
    the ``cross`` trays. Where two backbone trays run over each main corridor, ``corridors`` has
    tray A of each and ``second`` has tray B."""

    trays: PodTrays
    corridors: tuple[float, ...]
    lines: tuple[float, ...]
    cross: tuple[float, ...]
    second: tuple[float, ...] = ()

    @property
    def _under(self) -> str:
        return "underfloor " if isinstance(self.trays, FloorTrays) else ""

    def row_name(self, number: int) -> str:
        """The name of a row's tray, by the row's number."""
        return f"Row {number} {self._under}tray"

    def backbone_name(self, corridor: int, tray: int = 0) -> str:
        """The name of a main corridor's tray, by the corridor's number from 0, and by the tray's
        (0 or 1) where there are two."""
        letter = f" {'AB'[tray]}" if self.second else ""
        return f"Corridor {corridor + 1} {self._under}backbone tray{letter}"

    def over(self, corridor: int) -> tuple[float, ...]:
        """Where a main corridor's one or two backbone trays run, by its number from 0."""
        return (self.corridors[corridor], *self.second[corridor : corridor + 1])

    def cross_name(self, number: int) -> str:
        """The name of a cross tray, by its number from 1."""
        return f"Underfloor cross tray {number}" if self._under else f"Cross tray {number}"


@dataclass(frozen=True, slots=True)
class Pod:
    """A pod: its ``number`` from 1, its main ``corridor`` and its ``lines``, both from 0 as the
    plan numbers them. In a hall that mixes blocks (``planning.floor.mixed``), ``block`` is the one
    it is."""

    number: int
    corridor: int
    lines: tuple[int, ...]
    block: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class Mda:
    """A main distribution area: its ``letter``, its main ``corridor`` and its ``lines``."""

    letter: str
    corridor: int
    lines: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RowCrossing:
    """A tray across the rows of one pod, between their ends: the ``pod``, the ``side`` of its
    main corridor (0 or 1) and where its center runs along the rows. It hangs at the row trays'
    height and meets each at a cross fitting, unless it has a ``tray_tier`` of its own over
    theirs."""

    pod: int
    side: int
    x_mm: float
    tray_tier: int = 1


@dataclass(frozen=True, slots=True)
class PodCabinet:
    """A cabinet and what it is: its ``name`` (``P01-SU03-R2``, ``P01-CORE4``, ``MDA-A-01``), its
    ``kind`` (the name in ``PodRacks``, or ``MDA``), its ``pod`` and ``su`` (0 when it has none),
    its ``line``, ``row`` and ``place`` in the plan, and its footprint in the rows' frame."""

    name: str
    kind: str
    pod: int
    su: int
    line: int
    row: int
    place: int
    box: Box


Spot = tuple[int, int, int, Box]  # line, row, place, footprint: as RowPlan.positions gives them


@dataclass(frozen=True)
class PodPlan:
    """``pods``, ``mdas`` and trays on a plan's ``rows``. ``cross_mm`` holds the centers of the
    cross trays across the lines. Numbers are the row plan's own, so a mirrored hall's pods and
    MDAs are numbered as the mirror image of the first's."""

    rows: RowPlan
    racks: PodRacks
    trays: PodTrays
    pods: tuple[Pod, ...]
    mdas: tuple[Mda, ...]
    cross_mm: tuple[float, ...] = ()
    crossings: tuple[RowCrossing, ...] = ()

    @property
    def sus(self) -> int:
        """How many SUs it holds."""
        return sum(self.racks.of(p.block).sus for p in self.pods)

    @property
    def open(self) -> int:
        """The positions left empty: room for storage, management or spares."""
        return self.rows.cabinets - len(self.cabinets())

    def cabinets(self) -> list[PodCabinet]:
        """Every cabinet: the MDAs', then each pod's network racks and SUs."""
        spots, center = _spots(self.rows), _centers(self.rows)
        out = []
        for m in self.mdas:
            near = _mda_spots(self.rows, self.racks, spots, center, m.letter, (m.corridor, m.lines))
            near = near[: self.racks.mda]
            out += [PodCabinet(f"MDA-{m.letter}-{i:02d}", "MDA", 0, 0, *s)
                    for i, s in enumerate(near, 1)]  # fmt: skip
        for p in self.pods:
            out += _fill(self.racks.of(p.block), p, spots)
        return out

    def tray_lines(self, trays: PodTrays) -> TrayLines:
        """Where one set of the plan's trays runs, and the trays' names.

        Parameters
        ----------
        trays
            One of ``trays.systems()``.

        Returns
        -------
        TrayLines
            The places, in the rows' frame.
        """
        rows = self.rows
        x, y = _centers(rows), _tray_lines(rows)
        if not isinstance(trays, FloorTrays):
            if trays.backbone_trays == 1:
                return TrayLines(trays, tuple(x), tuple(y), self.cross_mm)
            a, b = zip(*_two_trays(rows, trays), strict=True)
            return TrayLines(trays, a, tuple(y), self.cross_mm, b)
        room, spacing, spans = rows.room, rows.spacing, _row_spans(rows)
        along, across = (1, 0) if room.turned else (0, 1)  # the rows' axes in the building
        x_start, y_start = (trays.start_mm[k] - room.origin_mm[k] for k in (along, across))
        ends = [v for s in spans for v in s]
        in_line = [(c[1], c[3]) for c in room.columns if c[0] < max(ends) and c[2] > min(ends)]
        rows_at = [trays.lane(line.y_mm + depth / 2, y_start, trays.row_in[0] * IN / 2, in_line,
                              depth / 2) for line in rows.numbered
                   for depth in [rows.size_mm(line)[1]]]  # fmt: skip
        used = [*rows_at, *self.cross_mm]
        beside = [(c[0], c[2]) for c in room.columns if c[1] < max(used) and c[3] > min(used)]
        halls = [trays.lane(v, x_start, trays.backbone_in[0] * IN / 2, beside,
                            spacing.corridor_mm[0] / 2) for v in x]  # fmt: skip
        between = [(c[1], c[3]) for c in room.columns if c[0] < max(halls) and c[2] > min(halls)]
        cross = [trays.lane(v, y_start, trays.cross_in[0] * IN / 2, between,
                            spacing.aisle_mm[0] / 2) for v in self.cross_mm]  # fmt: skip
        return TrayLines(trays, tuple(halls), tuple(rows_at), tuple(cross))

    def pathways(self) -> list[Pathway]:
        """The trays, in the building's coordinates: each main corridor's backbone tray and the
        row trays that meet it, each named after its row, then the cross trays and the row
        crossings. A row tray runs over its whole row. Where a corridor has two backbone trays, the
        first row's tray goes on over tray A to tray B. Those overhead come before those under a
        raised floor."""
        return [w for t in self.trays.systems() for w in self._laid(self.tray_lines(t))]

    def _laid(self, at: TrayLines) -> list[Pathway]:
        t, rows = at.trays, self.rows
        tray, ends = at.lines, _row_spans(rows)
        lines: dict[int, set[int]] = {}
        areas: tuple[Pod | Mda, ...] = (*self.pods, *self.mdas)
        for area in areas:
            lines.setdefault(area.corridor, set()).update(area.lines)
        out = []
        spots = _spots(rows) if rows.room.missing else {}
        for m, used in sorted(lines.items()):
            if spots:
                used = {n for n in used if spots[n, 2 * m] or spots[n, 2 * m + 1]}
            over = at.over(m)
            across = [*(tray[n] for n in used), *at.cross]
            if min(across) < max(across):
                out += [self._tray(t, at.backbone_name(m, k), (x, min(across)), (x, max(across)),
                                   "backbone_in") for k, x in enumerate(over)]  # fmt: skip
            for n, side in product(sorted(used), (0, 1)):
                # the first row's tray goes on to tray B; where there is none, the other's to A
                x = over[0] if side and spots and not spots[n, 2 * m] else over[-1]
                far: float = max(ends[2 * m + side], key=lambda v: abs(v - x))
                if spots:  # a wall may cut the row short, or take all of it
                    here = [v for s in spots[n, 2 * m + side] for v in (s[3][0], s[3][2])]
                    if not here:
                        continue
                    far = max(here) if side else min(here)
                name = at.row_name(rows.row_number(n, 2 * m + side))
                out.append(self._tray(t, name, (x, tray[n]), (far, tray[n]), "row_in"))
        xs = [x for m in lines for x in at.over(m)]
        for i, y in enumerate(at.cross, 1):
            out.append(self._tray(t, at.cross_name(i), (min(xs), y), (max(xs), y), "cross_in"))
        for c in () if isinstance(t, FloorTrays) else self.crossings:
            ys = [tray[n] for n in self.pods[c.pod - 1].lines]
            if c.tray_tier > 1:  # past the outer row trays: one that ends over a tray joins it
                half = t.row_in[0] * IN / 2
                ys = [min(ys) - half, max(ys) + half]
            w = self._tray(t, f"Pod {c.pod} row crossing {'AB'[c.side]}",
                           (c.x_mm, min(ys)), (c.x_mm, max(ys)), "row_in")  # fmt: skip
            if c.tray_tier > 1:
                w = replace(w, elevation_mm=w.elevation_mm + TIER_MM * (c.tray_tier - 1), upper=())
            out.append(w)
        return out

    def trays_fit(self) -> bool:
        """Whether every tray hangs inside the room's walls, which it may not in a room that isn't
        a rectangle."""
        walls = [self.rows.room.in_building(c) for c in self.rows.room.missing]
        return not any(boxes_overlap(box, (a, b, c, d)) for w in self.pathways()
                       for t in w.tray_tiers() for box in t.boxes()
                       for a, b, c, d in walls)  # fmt: skip

    def backbones_clear(self) -> bool:
        """Whether every backbone tray overhead keeps its gap from the columns, in each tray
        tier."""
        t, room = self.trays.overhead, self.rows.room
        if t is None:
            return True
        at, reach = self.tray_lines(t), t.widest.backbone_in[0] * IN / 2 + t.gap_mm
        if not any(c[0] < x + reach and c[2] > x - reach for x in (*at.corridors, *at.second)
                   for c in room.columns):  # fmt: skip
            return True
        names = {at.backbone_name(m, k) for m in range(len(at.corridors))
                 for k, _ in enumerate(at.over(m))}  # fmt: skip
        kept = [room.in_building((a - t.gap_mm, b - t.gap_mm, c + t.gap_mm, d + t.gap_mm))
                for a, b, c, d in room.columns]  # fmt: skip
        return not any(
            boxes_overlap(box, (a, b, c, d))
            for w in self._laid(at)
            if w.name in names
            for u in w.tray_tiers()
            for box in u.boxes()
            for a, b, c, d in kept
        )

    def _tray(self, t: PodTrays, name: str, a: Span, b: Span, kind: str) -> Pathway:
        size_in = getattr(t, kind)
        x0, y0, *_ = self.rows.room.in_building((*a, *a))
        x1, y1, *_ = self.rows.room.in_building((*b, *b))
        w = Pathway(name, ((x0, y0), (x1, y1)), round(size_in[0] * IN, 1),
                    elevation_mm=t.elevation_mm, depth_mm=round(size_in[1] * IN, 1),
                    carrier=t.carrier, held_by=t.held_by,
                    upper=tuple((round(wide * IN, 1), round(deep * IN, 1))
                                for wide, deep in t.upper_in(kind)))  # fmt: skip
        if isinstance(t, FloorTrays):
            w = replace(w, kind="underfloor", bend_radius_mm=t.bend_radius_mm)
        return w

    def with_row_crossing(self, pod: int, side: int, *, tray_tier: int = 1) -> PodPlan:
        """The plan with a tray across a pod's rows on one side of its main corridor, as near the
        middle of the rows as it fits: a second way between those rows, off the backbone tray.

        At the row trays' height it meets each of them at a cross fitting. On a tray tier of its
        own it passes over them with no fitting, so a cable gets to it only from a cabinet under
        it, past the edge of the row tray.

        Parameters
        ----------
        pod
            The pod's number.
        side
            0 for the rows before the main corridor, 1 for those after it.
        tray_tier
            1 to meet the row trays. A higher one, over every tray tier they have, to pass over
            them: each is ``spaces.floor.TIER_MM`` over the one below.

        Returns
        -------
        PodPlan
            A copy with the crossing.

        Raises
        ------
        RuleError
            There is no such pod or side, the plan has no trays overhead, the pod has one line, the
            crossing is there already, no place leaves room for its fittings and clears the
            columns, or the row trays take its tray tier, the room under it, or the room for its
            cables to come down to the cabinets.
        """
        if not 1 <= pod <= len(self.pods) or side not in (0, 1):
            raise RuleError(f"There is no pod {pod} with a side {side}.")
        p, t, rows = self.pods[pod - 1], self.trays.overhead, self.rows
        if t is None:
            raise RuleError("A row crossing is a tray overhead, and this plan has none there.")
        over = tray_tier != 1
        if over:
            t.over_rows(tray_tier)
        t = t.widest
        if len(p.lines) < 2:
            raise RuleError(f"Pod {pod} has one line of rows, so there is nothing to join.")
        if any((c.pod, c.side) == (pod, side) for c in self.crossings):
            raise RuleError(f"Pod {pod} already has a row crossing on that side.")
        x = self.tray_lines(t).over(p.corridor)[-side]
        a, b = _row_spans(rows)[2 * p.corridor + side]
        if rows.room.missing:  # only as far as every row goes
            spots = _spots(rows)
            each = [[s[3] for s in spots[n, 2 * p.corridor + side]] for n in p.lines]
            if not all(each):
                raise RuleError(f"Pod {pod} has rows on that side for some of its lines only.")
            if a > x:
                b = int(min(max(s[2] for s in boxes) for boxes in each))
            else:
                a = int(max(min(s[0] for s in boxes) for boxes in each))
        ys = [_tray_lines(rows)[n] for n in p.lines]
        half, off = t.row_in[0] * IN / 2, t.fittings_mm(t.row_in, t.backbone_in)
        # past the backbone tray's fittings at one end, its own at the other
        own = t.fittings_mm(t.row_in, t.row_in) / 2
        lo, hi = (a + own, min(b, x - off)) if a < x else (max(a, x + off), b - own)
        if over:  # no fittings to keep room for: only its own width over the cabinets
            lo, hi = a + half, b - half
            line = _lines(rows)
            beside = min(max(y - half - line[n].y_mm,
                             line[n].y_mm + rows.size_mm(line[n])[1] - y - half)
                         for n, y in zip(p.lines, ys, strict=True))  # fmt: skip
            if not within(LEAST_WATERFALL_MM, beside):
                raise RuleError(f"Row trays {fmt(t.row_in[0], 'width_in')} in wide leave "
                                f"{fmt(max(beside, 0.0), 'clear_mm', places=0)} of a cabinet "
                                "uncovered, and the cables of a row crossing over them need "
                                f"{fmt(LEAST_WATERFALL_MM, 'clear_mm', places=0)} to come down "
                                "beside them.")  # fmt: skip
        y0, y1 = min(ys) - half - t.gap_mm, max(ys) + half + t.gap_mm
        shut = [(c[0], c[2]) for c in rows.room.columns if c[1] < y1 and c[3] > y0]
        at = _clear(lo, hi, (a + b) / 2, half + t.gap_mm, shut)
        if at is None:
            what = "columns" if over else "columns or the backbone tray's fittings"
            raise RuleError(f"Pod {pod} has no place for a row crossing on that side: {what} are "
                            "in its way everywhere.")  # fmt: skip
        return replace(self, crossings=(*self.crossings, RowCrossing(pod, side, at, tray_tier)))

    def place(self, layout: Layout, rack: Rack, *, prefix: str = "") -> Layout:
        """The layout with every cabinet, tray, pod and MDA on it, to draw, check or export with
        ``spaces.floor``. Each cabinet has its own name, its row as its group and its part as its
        role; each pod and MDA is a space.

        Parameters
        ----------
        layout
            The layout the room came from. It is left as it is.
        rack
            The cabinet to stand in each position.
        prefix
            What goes before every name, such as ``"H2 "``, to tell two halls on one layout apart.

        Returns
        -------
        Layout
            A copy of the layout with these after its own.

        Raises
        ------
        RuleError
            The cabinet is not the size the rows were fitted for, or a name is taken.
        """
        rows, cabinets = self.rows, self.cabinets()
        stands = {p.number: self.racks.cabinet(p.block, rack) for p in self.pods}
        size = {p.number: rows.size_mm(rows.numbered[p.lines[0]]) for p in self.pods}
        for one, (wide, depth) in [(rack, rows.spacing.cabinet_mm),
                                   *((stands[n], size[n]) for n in stands)]:  # fmt: skip
            f = frame(one.rack_type)
            if (f.width_mm, f.depth_mm) != (wide, depth):
                raise RuleError(f"The rows are for cabinets of {wide} by {depth} mm; {one.label} "
                                f"is {f.width_mm:g} by {f.depth_mm:g} mm.")  # fmt: skip
        trays = [replace(w, name=prefix + w.name) for w in self.pathways()]
        there = {p.rack.name for p in layout.racks} | {w.name for w in layout.pathways}
        new = [prefix + c.name for c in cabinets] + [w.name for w in trays]
        if taken := sorted(there & set(new)):
            raise RuleError(f"The layout already has a {taken[0]}: pass a prefix for these.")
        x0, y0, x1, y1 = rows.room.in_building((0, 0, rows.room.length_mm, rows.room.width_mm))
        whole = next((s for s in layout.spaces if s.kind == "computer-room"
                      and s.holds((x0 + 1, y0 + 1, x1 - 1, y1 - 1))), None)  # fmt: skip
        areas: dict[tuple[str, int], Space] = {}
        for m in self.mdas:
            areas["MDA", ord(m.letter)] = Space("mda", f"{prefix}MDA {m.letter}",
                                                self._outline(m), parent=whole)  # fmt: skip
        first = next(iter(areas.values()), None)
        for p in self.pods:
            areas["pod", p.number] = Space("eda", f"{prefix}Pod {p.number}", self._outline(p),
                                           parent=whole, served_by=first,
                                           block=p.block)  # fmt: skip
        ways = ("west", "east") if rows.room.turned else ("north", "south")
        lines = _lines(rows)
        groups: dict[tuple[int, int], RackGroup] = {}  # a row's cabinets share theirs
        placed = []
        for c in cabinets:
            x, y, *_ = rows.room.in_building(c.box)
            group = groups.get((c.line, c.row))
            if group is None:
                row = f"{prefix}Row {rows.row_number(c.line, c.row)}"
                group = groups[c.line, c.row] = RackGroup(_slug(row), row)
            area = areas["pod", c.pod] if c.pod else areas["MDA", ord(c.name.split("-")[1])]
            role = _MDA_ROLE if not c.pod else self.racks.role(c.kind)
            placed.append(PlacedRack(replace(stands.get(c.pod, rack), name=prefix + c.name), x, y,
                                     ways[lines[c.line].front > 0], group, role,
                                     space=area))  # fmt: skip
        return replace(layout, racks=[*layout.racks, *placed],
                       pathways=[*layout.pathways, *trays],
                       spaces=[*layout.spaces, *areas.values()],
                       mirrored_from=rows.mirror_of or layout.mirrored_from)  # fmt: skip

    def _outline(self, area: Pod | Mda) -> tuple[tuple[float, float], ...]:
        if self.rows.room.missing:
            return self._stepped(area)
        lines, spans = _lines(self.rows), _row_spans(self.rows)
        ys = [
            y
            for n in area.lines
            for y in (lines[n].y_mm, lines[n].y_mm + self.rows.size_mm(lines[n])[1])
        ]
        xs = [v for side in (0, 1) for v in spans[2 * area.corridor + side]]
        a, b, c, d = self.rows.room.in_building((min(xs), min(ys), max(xs), max(ys)))
        return ((a, b), (c, b), (c, d), (a, d))

    def _stepped(self, area: Pod | Mda) -> tuple[tuple[float, float], ...]:
        """The outline of an area whose rows a wall may cut short: as wide at each line as the
        line's cabinets."""
        spots, lines = _spots(self.rows), _lines(self.rows)
        strips = []  # from the first line down: how wide each is, and where it starts and ends
        for n in sorted(area.lines, key=lambda n: lines[n].y_mm):
            boxes = [s[3] for side in (0, 1) for s in spots[n, 2 * area.corridor + side]]
            if not boxes:
                continue
            y, depth = lines[n].y_mm, self.rows.size_mm(lines[n])[1]
            strips.append([min(b[0] for b in boxes), max(b[2] for b in boxes), y, y + depth])
        for one, two in pairwise(strips):  # the aisle between goes with the narrower line
            if two[1] - two[0] < one[1] - one[0]:
                two[2] = one[3]
            else:
                one[3] = two[2]
        left = [p for a, _, y0, y1 in strips for p in ((a, y0), (a, y1))]
        right = [p for _, c, y0, y1 in strips for p in ((c, y0), (c, y1))]
        corners = [*right, *reversed(left)]
        around = [q for p, q, r in zip([corners[-1], *corners], corners,
                                       [*corners[1:], corners[0]], strict=False)
                  if q != p and not (p[0] == q[0] == r[0] or p[1] == q[1] == r[1])]  # fmt: skip
        return tuple(self.rows.room.in_building((*p, *p))[:2] for p in around)  # type: ignore[misc]


_MDA_ROLE = RackRole("mda", "MDA", "#2a78d6")
_NETWORK_ROLE = RackRole("network", "Network", "#eda100")
_SU_ROLE = RackRole("su", "Scalable unit", "#1baf7a")
_AREA_ROLES = {a: RackRole(a.lower(), a, color) for a, color in (
    ("MDA", _MDA_ROLE.color), ("IDA", "#7a5cd0"), ("HDA", _NETWORK_ROLE.color), ("ZDA", "#d1568f"),
    ("EDA", _SU_ROLE.color))}  # fmt: skip


# --- the row plan, as it numbers itself ----------------------------------------------------


def _lines(plan: RowPlan):
    return plan.numbered


def _tray_lines(plan: RowPlan) -> list[float]:
    """The center of the tray over each line."""
    near, far = plan.spacing.tray_mm
    off = (near + far) / 2
    return [x.y_mm + (off if x.front < 0 else plan.size_mm(x)[1] - off) for x in _lines(plan)]


def _row_spans(plan: RowPlan) -> list[Span]:
    """Where each row starts and ends along the lines."""
    out: list[Span] = [(r.x_mm, r.x_mm + plan.long_mm(r)) for r in plan.rows]
    return out[::-1] if plan.rows_from_far else out


def _centers(plan: RowPlan) -> list[float]:
    """Where each main corridor's backbone tray runs: the middle of its widest strip with no
    column. Of two as wide, the one nearest its first row."""
    spans, out = _row_spans(plan), []
    for m in range(len(spans) // 2):
        one, two = spans[2 * m], spans[2 * m + 1]
        lo, hi = min(one[1], two[1]), max(one[0], two[0])
        strips: list[Span] = []
        x: float = lo
        for a, b in sorted({(c[0], c[2]) for c in plan.room.columns if c[0] < hi and c[2] > lo}):
            strips.append((x, a))
            x = max(x, b)
        strips.append((x, hi))
        if plan.rows_from_far:
            strips.reverse()
        widest = max(strips, key=lambda s: s[1] - s[0])
        out.append((widest[0] + widest[1]) / 2)
    return out


def _two_trays(plan: RowPlan, trays: PodTrays) -> list[Span]:
    """Where the two backbone trays of each main corridor run, A beside its first row and B beside
    the other: each as near its own side as its fittings and the columns let it."""
    spans, t, out = _row_spans(plan), trays.widest, []
    apart, beside = t.apart_mm, t.beside_mm
    half = t.backbone_in[0] * IN / 2 + t.gap_mm
    for m in range(len(spans) // 2):
        one, two = spans[2 * m], spans[2 * m + 1]
        lo, hi = min(one[1], two[1]), max(one[0], two[0])
        shut = [(c[0], c[2]) for c in plan.room.columns if c[0] < hi and c[2] > lo]
        left, right = (_clear(lo + beside, hi - beside, v, half, shut) for v in (lo, hi))
        if left is None or right is None or right - left < apart - COINCIDENT_MM:
            why = "" if hi - lo < trays.main_corridor_mm else ", clear of its columns"
            wide = fmt(hi - lo, "width_mm", commas=True, places=0)
            raise RuleError(
                f"Two backbone trays {fmt(t.backbone_in[0], 'width_in')} in wide and their "
                f"fittings need a main corridor of {trays.main_corridor_mm:,} mm{why}; main "
                f"corridor {m + 1} is {wide}.")  # fmt: skip
        out.append((left, right) if one[0] < two[0] else (right, left))
    return out


def _spots(plan: RowPlan) -> dict[tuple[int, int], list[Spot]]:
    """The positions of each line and row, from the main corridor outward."""
    out: dict[tuple[int, int], list[Spot]] = {
        (n, r): [] for n in range(len(plan.lines)) for r in range(len(plan.rows))
    }
    for s in plan.positions():
        out[s[0], s[1]].append(s)
    if plan.room.missing:
        out = _reached(plan, out)
    return {k: v if k[1] % 2 else v[::-1] for k, v in out.items()}


def _past(plan: RowPlan, line: int, x: float) -> tuple[float, float]:
    """How far a line's tray can run either way from its main corridor's middle, at ``x``, before it
    meets a wall."""
    at = _lines(plan)[line]
    y0, y1 = at.y_mm, at.y_mm + plan.size_mm(at)[1]
    beside = [c for c in plan.room.missing if c[1] < y1 and c[3] > y0]
    return (max((c[2] for c in beside if c[0] < x), default=0),
            min((c[0] for c in beside if c[2] > x), default=plan.room.length_mm))  # fmt: skip


def _reached(plan: RowPlan, spots: dict[tuple[int, int], list[Spot]]
             ) -> dict[tuple[int, int], list[Spot]]:  # fmt: skip
    """The positions that the trays reach from their main corridor without passing a wall. The
    lines beside a corridor are those its backbone tray joins in one run: where a wall parts them,
    the run with the most positions."""
    tray, beside = _tray_lines(plan), plan.spacing.wall_mm / 2
    out: dict[tuple[int, int], list[Spot]] = {k: [] for k in spots}
    for m, x in enumerate(_centers(plan)):
        shut = [c for c in plan.room.missing if c[0] < x + beside and c[2] > x - beside]

        def clear(a: float, b: float, shut: Sequence[Box] = shut) -> bool:
            return not any(c[1] < max(a, b) + beside and c[3] > min(a, b) - beside for c in shut)

        together: list[list[int]] = []
        for n in range(len(plan.lines)):
            if not clear(tray[n], tray[n]):
                continue
            if together and together[-1][-1] == n - 1 and clear(tray[n - 1], tray[n]):
                together[-1].append(n)
            else:
                together.append([n])
        kept = []
        for lines in together:
            found: dict[tuple[int, int], list[Spot]] = {}
            for n in lines:
                lo, hi = _past(plan, n, x)
                for r in (2 * m, 2 * m + 1):
                    found[n, r] = [s for s in spots.get((n, r), ()) if s[3][0] >= lo
                                   and s[3][2] <= hi]  # fmt: skip
            kept.append(found)
        best = max(kept, key=lambda f: sum(map(len, f.values())), default={})
        out |= best
    return out


def _nearest(spots: dict[tuple[int, int], list[Spot]], corridor: int, lines: Iterable[int],
             center: float) -> list[Spot]:  # fmt: skip
    """The positions of some lines beside a main corridor, nearest its backbone tray first."""
    found = [s for n in lines for side in (0, 1) for s in spots[n, 2 * corridor + side]]
    return sorted(found, key=lambda s: (abs((s[3][0] + s[3][2]) / 2 - center), s[0], s[1]))


def _mda_spots(rows: RowPlan, racks: PodRacks, spots: dict[tuple[int, int], list[Spot]],
               center: Sequence[float], letter: str, stand: tuple[int, Iterable[int]]
               ) -> list[Spot]:  # fmt: skip
    """The positions of an MDA's lines, nearest the backbone tray first: those inside its part of
    the room, when it has one."""
    corridor, lines = stand
    near = _nearest(spots, corridor, lines, center[corridor])
    place = racks.areas.place_of(letter) if racks.areas else None
    if place is None or place.box_mm is None:
        return near
    x, y = rows.room.origin_mm
    return [s for s in near for a, b, c, d in [rows.room.in_building(s[3])]
            if place.holds((a - x, b - y, c - x, d - y))]  # fmt: skip


# --- dealing -------------------------------------------------------------------------------


def _holds(racks: PodRacks, spots, corridor: int, lines: Sequence[int]) -> bool:
    """Whether these lines beside a main corridor hold a pod."""
    long = [len(spots[n, 2 * corridor + side]) for n in lines for side in (0, 1)]
    return sum(k // len(racks.su) for k in long) >= racks.sus and sum(long) >= racks.racks


def _deal(racks: PodRacks, spots, corridor: int, lines: Iterable[int]) -> list[tuple[int, ...]]:
    """Lines in order, cut into pods as soon as each is whole."""
    out, now = [], []
    for n in lines:
        now.append(n)
        if _holds(racks, spots, corridor, now):
            out.append(tuple(now))
            now = []
    return out


def _fill(racks: PodRacks, pod: Pod, spots: dict[tuple[int, int], list[Spot]]
          ) -> list[PodCabinet]:  # fmt: skip
    """A pod's cabinets. Every row takes the whole SUs it holds; those the pod doesn't need are
    left out nearest its middle, and the network racks share out what is left."""
    rows = [(n, 2 * pod.corridor + side) for n in pod.lines for side in (0, 1)]
    # the kinds mixed evenly, so that no row holds all of one
    kinds = [k for _, _, k in sorted(((i + 0.5) / n, at, k)
             for at, (k, n) in enumerate(racks.network) for i in range(n))]  # fmt: skip
    dealer = racks.dealer(1 + max(r for _, r in spots))
    long = {r: len(spots[r]) for r in rows}
    # a pod dealt before the rules changed may no longer keep to them: it stands as without rules
    if dealer and (split := dealer.fit(rows, long)) is not None:
        net = dict.fromkeys(rows, 0)
        seats = []
        for r in dealer.seat(rows, long, split, kinds):
            seats.append(spots[r][net[r]])
            net[r] += 1
        seats = _side_by_side(racks, spots, rows, kinds, seats, net)
        return _named(racks, pod.number, spots, rows, kinds, seats, net, split)
    mid = (pod.lines[0] + pod.lines[-1]) / 2
    central = sorted(rows, key=lambda r: (abs(r[0] - mid), r))
    size = len(racks.su)
    sus = {r: len(spots[r]) // size for r in rows}
    extra = sum(sus.values()) - racks.sus
    for r in central:
        drop = min(extra, sus[r])
        sus[r] -= drop
        extra -= drop
    spare = {r: len(spots[r]) - size * sus[r] for r in rows}
    net = dict.fromkeys(rows, 0)
    runs = []  # the row of each whole run of a kind that stands together
    for kind, run in racks.together:
        for _ in range(dict(racks.network)[kind] // run):
            if wide := [r for r in central if net[r] + run <= spare[r]]:
                r = min(wide, key=lambda r: net[r])
                net[r] += run
                runs += [(kind, r)] * run
    for _ in range(racks.network_racks - len(runs)):
        r = min((r for r in central if net[r] < spare[r]), key=lambda r: net[r])
        net[r] += 1
    if not racks.together:
        seats = [s for r in rows for s in spots[r][: net[r]]]
        return _named(racks, pod.number, spots, rows, kinds, seats, net, sus)
    left = dict(net)
    of: dict[int, tuple[int, int]] = {}  # the row of each rack, the runs' first
    for kind, r in runs:
        n = next(n for n, k in enumerate(kinds) if k == kind and n not in of)
        of[n] = r
        left[r] -= 1
    free = iter([r for r in rows for _ in range(left[r])])
    every = [of[n] if n in of else next(free) for n in range(len(kinds))]
    at = dict.fromkeys(rows, 0)
    seats = []
    for r in every:
        seats.append(spots[r][at[r]])
        at[r] += 1
    seats = _side_by_side(racks, spots, rows, kinds, seats, net)
    return _named(racks, pod.number, spots, rows, kinds, seats, net, sus)


def _side_by_side(racks: PodRacks, spots: Mapping[tuple[int, int], list[Spot]],
                  rows: Sequence[tuple[int, int]], kinds: Sequence[str], seats: Sequence[Spot],
                  net: Mapping[tuple[int, int], int]) -> list[Spot]:  # fmt: skip
    """The seats with the kinds that stand ``together`` last among the network racks of each row,
    each kind in one run."""
    order = {k: n for n, (k, _) in enumerate(racks.together, 1)}
    if not order:
        return list(seats)
    out = list(seats)
    for r in rows:
        mine = spots[r][: net[r]]
        there = [n for n, s in enumerate(seats) if s in mine]
        for n, s in zip(sorted(there, key=lambda n: order.get(kinds[n], 0)), mine, strict=True):
            out[n] = s
    return out


def _named(racks: PodRacks, p: int, spots: dict[tuple[int, int], list[Spot]],
           rows: Sequence[tuple[int, int]], kinds: Sequence[str], seats: Sequence[Spot],
           net: dict[tuple[int, int], int], sus: dict[tuple[int, int], int]
           ) -> list[PodCabinet]:  # fmt: skip
    """The cabinets of pod ``p``: a network rack of each of ``kinds`` on its seat, then the SUs of
    each row, past its network racks."""
    count = dict.fromkeys(kinds, 0)
    out = []
    for k, s in zip(kinds, seats, strict=True):
        count[k] += 1
        out.append(PodCabinet(f"P{p:02d}-{k}{count[k]}", k, p, 0, *s))
    su = 0
    for r in rows:
        free = iter(spots[r][net[r] :])
        for _ in range(sus[r]):
            su += 1
            out += [PodCabinet(f"P{p:02d}-SU{su:02d}-{k}", k, p, su, *next(free))
                    for k in racks.su]  # fmt: skip
    return out


# --- trays ---------------------------------------------------------------------------------


def _clear(lo: float, hi: float, want: float, off: float, columns: Iterable[Span]) -> float | None:
    """The place from ``lo`` to ``hi`` nearest ``want`` at least ``off`` from every column."""
    if lo > hi:
        return None
    shut = [(a - off, b + off) for a, b in columns]
    at = [min(max(want, lo), hi), lo, hi, *(v for s in shut for v in s)]
    good = [v for v in at if lo <= v <= hi and not any(a < v < b for a, b in shut)]
    return min(good, key=lambda v: (abs(v - want), v), default=None)


def _cross_places(plan: RowPlan, trays: PodTrays) -> list[float | None]:
    """Where a cross tray fits before the first line, between each two and after the last (None
    where it doesn't), in the order the plan numbers its lines. It hangs clear of every cabinet,
    the row trays' fittings and the columns between the first and the last backbone tray."""
    room, center = plan.room, _centers(plan)
    over = _two_trays(plan, trays) if trays.backbone_trays == 2 else [(x, x) for x in center]
    half = trays.cross_in[0] * IN / 2
    off = trays.fittings_mm(trays.cross_in, trays.row_in)
    if room.missing and (spots := _spots(plan)):  # the corridors with cabinets beside them
        over = [x for m, x in enumerate(over)
                if any(v for (_, r), v in spots.items() if r // 2 == m)] or over  # fmt: skip
    x0, x1 = min(map(min, over)) - half - trays.gap_mm, max(map(max, over)) + half + trays.gap_mm
    shut = [(c[1], c[3]) for c in (*room.columns, *room.missing) if c[0] < x1 and c[2] > x0]
    tray = _tray_lines(replace(plan, lines_from_far=False))
    out: list[float | None] = []
    for n in range(len(plan.lines) + 1):
        lo, hi = trays.gap_mm + half, room.width_mm - trays.gap_mm - half
        a, b = 0, room.width_mm
        if n:
            a = plan.lines[n - 1].y_mm + plan.size_mm(plan.lines[n - 1])[1]
            lo = max(a + half, tray[n - 1] + off)
        if n < len(plan.lines):
            b = plan.lines[n].y_mm
            hi = min(b - half, tray[n] - off)
        out.append(_clear(lo, hi, (a + b) / 2, half + trays.gap_mm, shut))
    return out[::-1] if plan.lines_from_far else out


def _crosses(places: Sequence[float | None], mdas: Sequence[Mda], lines: int,
             count: int, *, one_side: bool = False) -> tuple[float, ...] | None:  # fmt: skip
    """The cross trays nearest either side of the MDAs (of the middle line when there are none).
    None when there are not as many as there have to be. With ``one_side``, for MDAs that rules put
    beside a wall, both may be on the same side of them."""
    first = min((m.lines[0] for m in mdas), default=lines // 2)
    last = max((m.lines[-1] for m in mdas), default=lines // 2 - 1)
    before = [y for y in places[: first + 1] if y is not None][-1:]
    after = [y for y in places[last + 1 :] if y is not None][:1]
    if one_side and count == 2 and len(before) + len(after) < 2:
        before = [y for y in places[: first + 1] if y is not None][-2 + len(after) :]
        after = [y for y in places[last + 1 :] if y is not None][: 2 - len(before)]
    found = [*before, *after]
    if count == 1 and len(found) == 2:
        near = [abs(i - (first + last + 1) / 2) for y in found for i in [places.index(y)]]
        found = [found[near[1] < near[0]]]
    return tuple(found) if len(found) == count else None


def _outside(places: Sequence[float | None], lines: Iterable[int]) -> tuple[float, ...] | None:
    """The cross tray nearest either side of all the ``lines`` in use, or as near the hall's ends as
    one fits: the pods between them then have a way out at each end. None without two places."""
    used = sorted(lines)
    there = [i for i, y in enumerate(places) if y is not None]
    if len(there) < 2:
        return None
    before = max((i for i in there if i <= used[0]), default=there[0])
    after = min((i for i in there if i > used[-1]), default=there[-1])
    found = [y for i in (before, after) if (y := places[i]) is not None]
    return tuple(found) if before != after else None


# --- everything together -------------------------------------------------------------------


Stand = tuple[int, tuple[int, ...]]  # an MDA's main corridor and its lines
Dealt = Mapping[int, list[tuple[int, ...]]]  # the lines of each pod, by main corridor
Spots = dict[tuple[int, int], list[Spot]]


def _in_the_room(rows: RowPlan, spots: Spots) -> list[frozenset[int]]:
    """The lines that have a cabinet beside each main corridor; none when the room is a rectangle,
    where every line has."""
    if not rows.room.missing:
        return []
    return [frozenset(n for (n, r), v in spots.items() if r // 2 == m and v)
            for m in range(len(rows.rows) // 2)]  # fmt: skip


def _in_the_middle(rows: RowPlan, racks: PodRacks, dealer: Dealer | None, spots: Spots,
                   center: Sequence[float], count: int, mda_lines: Sequence[int],
                   ) -> list[tuple[list[Stand], Dealt]]:  # fmt: skip
    """Each place for the MDAs beside the middle main corridors, one beside each, with the pods
    dealt round them."""
    halls = len(center)
    there = _in_the_room(rows, spots)
    if halls < racks.mdas:
        raise RuleError(f"{racks.mdas} MDAs need a main corridor each, and the room has {halls}.")
    long_rows = {k: len(v) for k, v in spots.items()}

    def deal(m: int, lines: Iterable[int]) -> list[tuple[int, ...]]:
        if there:
            lines = [n for n in lines if n in there[m]]
        if dealer:
            return dealer.deal(m, tuple(lines), long_rows)
        return _deal(racks, spots, m, lines)

    def may(m: int, lines: Iterable[int]) -> bool:
        return not dealer or all(dealer.may("MDA", (n, 2 * m + side))
                                 for n in lines for side in (0, 1))  # fmt: skip

    may_stand: Sequence[int] = range(halls)
    if there:
        may_stand = [m for m in may_stand if len(_nearest(spots, m, there[m], center[m]))
                     >= racks.mda] if racks.mdas else []  # fmt: skip
        if len(may_stand) < racks.mdas:
            raise RuleError(f"{racks.mdas} MDAs need a main corridor each with {racks.mda} "
                            f"positions, and the room has {len(may_stand)}.")  # fmt: skip
    beside = sorted(sorted(may_stand, key=lambda m: (abs(m - (halls - 1) / 2), m))[: racks.mdas])
    whole = {m: deal(m, range(count)) for m in range(halls) if m not in beside}
    starts: dict[tuple[int, int, int], list[tuple[int, ...]]] = {}  # corridor, lines, first line
    for m, long in product(beside, sorted(set(mda_lines))):
        for a in range(count - long + 1):
            keep = range(a, a + long)
            if there and not there[m].issuperset(keep):
                continue
            if len(_nearest(spots, m, keep, center[m])) >= racks.mda and may(m, keep):
                starts[m, long, a] = [*deal(m, range(a)), *deal(m, range(a + long, count))]
    choices: dict[tuple[tuple[int, int], ...], None] = {}  # (lines, first line) of each MDA
    for long in sorted(set(mda_lines)):
        can = [[a for a in range(count - long + 1) if (m, long, a) in starts] for m in beside]
        if not all(can):
            continue
        choices |= dict.fromkeys(((long, a),) * len(beside) for a in can[0]
                                 if all(a in x for x in can)) if beside else {(): None}  # fmt: skip
        middle = (count - long) / 2
        choices[tuple((long, min(x, key=lambda a: (-len(starts[m, long, a]), abs(a - middle), a)))
                      for m, x in zip(beside, can, strict=True))] = None  # fmt: skip
    if not choices:
        raise RuleError(f"No {' or '.join(map(str, sorted(set(mda_lines))))} lines beside the "
                        f"middle corridors have {racks.mda} positions for an MDA.")  # fmt: skip
    out: list[tuple[list[Stand], Dealt]] = []
    for choice in choices:
        at = list(zip(beside, choice, strict=True))
        out.append(([(m, tuple(range(a, a + long))) for m, (long, a) in at],
                    whole | {m: starts[m, long, a] for m, (long, a) in at}))  # fmt: skip
    return out


class _ByRule:
    """The places the area rules leave the MDAs, with the pods dealt round them."""

    def __init__(self, rows: RowPlan, racks: PodRacks, dealer: Dealer, spots: Spots,
                 center: Sequence[float], count: int):  # fmt: skip
        self.there = _in_the_room(rows, spots)
        self.racks, self.dealer, self.spots, self.center = racks, dealer, spots, center
        self.count, self.halls = count, len(center)
        self.long = {k: len(v) for k, v in spots.items()}
        self.kept: dict[tuple[int, frozenset[int]], list[tuple[int, ...]]] = {}
        assert racks.areas
        self.rows, self.rules, self.places = rows, racks.areas.of("MDA"), racks.areas.place
        self.others = [r for r in racks.areas.rule if r.area != "MDA" and r.is_alone]

    def deal(self, taken: Iterable[tuple[int, int]]) -> Dealt:
        """The pods of every main corridor, off the lines ``taken``, each a corridor and a line."""
        out = {}
        for m in range(self.halls):
            shut = frozenset(n for c, n in taken if c == m)
            if (m, shut) not in self.kept:
                lines = self.there[m] if self.there else frozenset(range(self.count))
                self.kept[m, shut] = [p for run in runs(lines - shut)
                                      for p in self.dealer.deal(m, run, self.long)]  # fmt: skip
            out[m] = self.kept[m, shut]
        return out

    def lines(self) -> tuple[dict[tuple[int, int], bool], list[tuple[AreaRule, int, int]]]:
        """The lines the MDAs may take, each a corridor and a line, with whether no pod may, and
        the corridor and first line of each rule that counts from a pod."""
        open_: dict[tuple[int, int], bool] = {}
        begin = []
        across = 2 * self.halls
        for r in sorted(self.rules, key=lambda r: (r.pod is not None, r.pod or 0)):
            if r.pod is None:
                m0, first, wide = 0, 0, across
            else:
                pods = [(m, p) for m, x in self.deal(k for k, v in open_.items() if v).items()
                        for p in x]  # fmt: skip
                assert isinstance(r.pod, int)
                if r.pod > len(pods):
                    raise RuleError(f"{r.name}: the hall has {len(pods)} "
                                    f"pod{'s' * (len(pods) != 1)}.")  # fmt: skip
                (m0, lines), wide = pods[r.pod - 1], 2
                first = lines[0]
                begin.append((r, m0, first))
            for n in r.numbers:
                line, row = first + (n - 1) // wide, 2 * m0 + (n - 1) % wide
                if line >= self.count:  # of a pod; the hall's rows are counted already
                    raise RuleError(f"{r.name}: there is no row {n}; the last is "
                                    f"{(self.count - first) * wide}.")  # fmt: skip
                other = n + 1 if n % 2 else n - 1
                if other not in r.numbers:
                    raise RuleError(f"{r.name}: an MDA takes the rows on both sides of a main "
                                    f"corridor, so row {n} needs row {other}.")  # fmt: skip
                if x := next((x for x in self.others if x.pod is None
                              and line * across + row + 1 in x.numbers), None):  # fmt: skip
                    raise RuleError(f"{r.name} and {x.name} can't both be: they need the same row, "
                                    f"{line * across + row + 1}.")  # fmt: skip
                at = (row // 2, line)
                open_[at] = open_.get(at, False) or r.is_alone
        return open_, begin

    def _placed(self, open_: Mapping[tuple[int, int], bool], mda_lines: Sequence[int]
                ) -> list[list[Stand]]:  # fmt: skip
        """Every way to stand the MDAs where some have a place of their own. The others stand on
        lines the rules leave them, by any main corridor when there is no rule."""

        def may(m: int, lines: Iterable[int]) -> bool:
            if self.there and not self.there[m].issuperset(lines):
                return False
            if self.rules and any((m, n) not in open_ for n in lines):
                return False
            return all(self.dealer.may("MDA", (n, 2 * m + side)) for n in lines for side in (0, 1))

        runs_ = [(m, tuple(range(a, a + n))) for m in range(self.halls)
                 for n in sorted(set(mda_lines)) for a in range(self.count - n + 1)]  # fmt: skip
        return stand_mdas(self.rows, self.racks, self.spots, self.center, runs_, may)

    def choices(self, mda_lines: Sequence[int]) -> list[tuple[list[Stand], Dealt]]:
        open_, begin = self.lines()
        mine = {k for k, v in open_.items() if v}
        parts = [(m, run, None if alone else sorted(set(mda_lines)))
                 for m in range(self.halls) for alone in (True, False)
                 for run in runs(n for (c, n), v in open_.items() if c == m and v == alone)
                 ]  # fmt: skip
        fits = self._placed(open_, mda_lines) if self.places else list(
            self._stands(parts, self.racks.mdas))  # fmt: skip
        if not fits:
            raise RuleError(self._too_few(open_))
        apart = max((r.apart_mm for r in self.rules), default=0)
        if apart and self.racks.mdas > 1:
            gaps = [self._gap_mm(s) for s in fits]
            fits = [s for s, g in zip(fits, gaps, strict=True) if g >= apart - COINCIDENT_MM]
            if not fits:
                most, least = (fmt(v, "gap_mm", commas=True, places=0) for v in (max(gaps), apart))
                raise RuleError(f"{self._named()}: two MDAs stand {most} apart at most, "
                                f"and the rule needs {least}.")  # fmt: skip
        out, left = [], None
        for s in fits:
            dealt = self.deal(mine | {(m, n) for m, x in s for n in x})
            left = next((r for r, m, first in begin if r.is_alone
                         and not self._follows(dealt, r, m, first)), None)  # fmt: skip
            if not left:
                out.append((s, dealt))
        if not out and left:
            raise RuleError(f"{left.name}: the rows that follow beside that main corridor have no "
                            f"room for pod {left.pod}.")  # fmt: skip
        out.sort(key=lambda x: -sum(map(len, x[1].values())))
        if self.places:  # of those with as many pods, the free MDAs nearest the middle first
            out.sort(
                key=lambda x: (
                    -sum(map(len, x[1].values())),
                    sum(len(n) for _, n in x[0]),
                    sum(abs(n[0] + n[-1] - self.count + 1) for _, n in x[0]),
                )
            )
        return out[:_MOST_PLACES]

    def _stands(self, parts: Sequence[tuple[int, tuple[int, ...], list[int] | None]], many: int
                ) -> Iterator[list[Stand]]:  # fmt: skip
        """Every way to share the MDAs out over the lines they may take, where each has positions
        enough."""
        if not parts:
            if not many:
                yield []
            return
        (m, run, long), rest = parts[0], parts[1:]
        for here in range(min(many, len(run)) + 1):
            for cut in splits(run, here, long):
                if all(len(_nearest(self.spots, m, x, self.center[m])) >= self.racks.mda
                       for x in cut):  # fmt: skip
                    for more in self._stands(rest, many - here):
                        yield [*((m, x) for x in cut), *more]

    def _named(self) -> str:
        return " and ".join(r.name for r in self.rules)

    def _too_few(self, open_: Iterable[tuple[int, int]]) -> str:
        need = self.racks.mdas * self.racks.mda
        got = sum(self.long[n, 2 * m + side] for m, n in open_ for side in (0, 1))
        what = f"{self.racks.mdas} MDAs of {self.racks.mda} racks need"
        if self.racks.mdas == 1:
            what = f"an MDA of {self.racks.mda} racks needs"
        if got < need:
            return f"{self._named()}: {what} {need} positions, and those rows have {got}."
        return (f"{self._named()}: {what} {self.racks.mda} positions each beside one main "
                f"corridor, in rows of their own, and those rows, with {got} in all, can't be "
                "shared out so.")  # fmt: skip

    def _gap_mm(self, stands: Sequence[Stand]) -> float:
        """The least distance between the cabinets of two MDAs."""
        boxes = [[s[3] for s in _mda_spots(self.rows, self.racks, self.spots, self.center, name,
                                           at)[: self.racks.mda]]
                 for name, at in zip(ascii_uppercase, stands, strict=False)]  # fmt: skip
        return min(hypot(max(q[0] - p[2], p[0] - q[2], 0), max(q[1] - p[3], p[1] - q[3], 0))
                   for one, two in combinations(boxes, 2) for p in one for q in two)  # fmt: skip

    @staticmethod
    def _follows(dealt: Dealt, r: AreaRule, corridor: int, first: int) -> bool:
        """Whether the pod a rule counts from still stands beside its corridor, after the MDA."""
        pods = [(m, p) for m, x in sorted(dealt.items()) for p in x]
        assert isinstance(r.pod, int)
        return (r.pod <= len(pods) and pods[r.pod - 1][0] == corridor
                and pods[r.pod - 1][1][0] > first)  # fmt: skip


def stand_mdas(rows: RowPlan, racks: PodRacks, spots: Spots, center: Sequence[float],
               runs: Sequence[Stand], may: Callable[[int, Iterable[int]], bool]
               ) -> list[list[Stand]]:  # fmt: skip
    """Every way to stand the MDAs in the order of their letters, where some have a place of their
    own: none on lines that another has, and those with none of their own beside another main
    corridor where there is one.

    Parameters
    ----------
    rows, racks
        The rows, and what the MDAs are made of.
    spots, center
        The positions of each row, and where the main corridors' backbone trays run.
    runs
        The lines an MDA may take where its rows aren't given, each with its main corridor.
    may
        Whether an MDA may stand on some lines beside a main corridor.

    Raises
    ------
    RuleError
        An MDA's place can't be. The message says which and why.
    """
    assert racks.areas
    across, halls = len(rows.rows), len(rows.rows) // 2
    each: list[list[Stand]] = []
    fixed = []
    for letter in ascii_uppercase[: racks.mdas]:
        place = racks.areas.place_of(letter)
        mine = list(runs)
        says = f"MDA {letter}"
        if place:
            if place.corridor is not None and place.corridor > halls:
                raise RuleError(f"{says}: there is no main corridor {place.corridor}; the rows "
                                f"have {halls}.")  # fmt: skip
            if at := place.lines(across, len(rows.lines)):
                mine = [at]
            elif place.corridor is not None:
                mine = [x for x in mine if x[0] == place.corridor - 1]
        open_ = [x for x in mine if may(*x)]
        if not open_:
            raise RuleError(f"{says}: no MDA may stand there: a rule or another kind of cabinet "
                            "has those rows.")  # fmt: skip
        have = [len(_mda_spots(rows, racks, spots, center, letter, x)) for x in open_]
        good = [x for x, n in zip(open_, have, strict=True) if n >= racks.mda]
        if not good:
            where = f"rows {place.rows}" if place and place.rows else "the lines it may take"
            if place and place.box_mm:
                where += ", inside its part of the room,"
            raise RuleError(f"{says}: {where} have {max(have)} positions at most, clear of "
                            "columns, doors and reserved areas, and it needs "
                            f"{racks.mda}.")  # fmt: skip
        each.append(good)
        fixed.append(place is not None)
    out: list[list[Stand]] = [[]]
    for good, is_fixed in sorted(zip(each, fixed, strict=True), key=lambda x: not x[1]):
        out = [[*some, x] for some in out for x in good
               if not any(x[0] == m and set(x[1]) & set(n) for m, n in some)]  # fmt: skip
        if not is_fixed:
            own = [s for s in out if s[-1][0] not in {m for m, _ in s[:-1]}]
            out = own or out
    if not out:
        raise RuleError("MDA places: two MDAs need the same rows.")
    order = sorted(range(len(each)), key=lambda i: not fixed[i])  # back to the letters' order
    return [[s[order.index(i)] for i in range(len(each))] for s in out]


def _said(areas: AreaRules) -> str:
    return " and ".join([*(r.name for r in areas.rule), *(p.says for p in areas.place)])


def _tray_fits(rows: RowPlan, trays: PodTrays) -> None:
    """Refuse a row tray wider than the rows keep clear for it."""
    wide_in, (near, far) = trays.systems()[0].widest.row_in[0], rows.spacing.tray_mm
    if wide_in * IN > far - near:
        raise RuleError(f"A row tray {wide_in:g} in wide is wider than the {far - near} mm "
                        "the rows keep clear for it (Spacing.tray_mm).")  # fmt: skip


def _laid_out(rows: RowPlan, racks: PodRacks, laid: PodTrays,
              choices: Iterable[tuple[Sequence[Stand], Sequence[tuple[int, tuple[int, ...], str]]]],
              *, one_side: bool) -> list[PodPlan]:  # fmt: skip
    """The plan of each choice whose trays fit: where the MDAs stand, and each pod's main corridor,
    lines and block. Raises when trays are what keeps every one out."""
    _tray_fits(rows, laid)
    t = laid.systems()[0].widest  # trays overhead and below: the plan needs room overhead
    places, out, shut, tight = _cross_places(rows, t), [], False, False
    for stand, found in choices:
        mdas = tuple(Mda(ascii_uppercase[i], m, x) for i, (m, x) in enumerate(stand))
        if not found:
            continue
        cross: tuple[float, ...] | None = ()
        if len({m for m, *_ in (*found, *stand)}) > 1:
            if t.backbone_trays == 2:
                used = [n for _, x in stand for n in x] + [n for _, x, _ in found for n in x]
                cross = _outside(places, used)
            else:
                cross = _crosses(places, mdas, len(rows.lines), t.cross_trays, one_side=one_side)
        if cross is None:
            shut = True
            continue
        pods = tuple(Pod(n, *at) for n, at in enumerate(found, 1))
        made = PodPlan(rows, racks, laid, pods, mdas, cross)
        if rows.room.missing and not made.trays_fit():
            shut = True
            continue
        if not made.backbones_clear():
            tight = True
            continue
        out.append(made)
    if not out and tight:
        raise RuleError("No main corridor has room between its columns for a backbone tray "
                        f"{fmt(t.backbone_in[0], 'width_in')} in wide and "
                        f"{fmt(t.gap_mm, 'gap_mm', places=0)} each side.")  # fmt: skip
    if not out and shut:
        raise RuleError(f"No aisle beside the MDAs has room for a cross tray {t.cross_in[0]:g} in "
                        "wide, its fittings and the columns: allow a wider aisle, or one cross "
                        "tray.")  # fmt: skip
    return out


def pod_plans(rows: RowPlan, racks: PodRacks, trays: PodTrays | None = None, *,
              mda_lines: Sequence[int] = (1, 2)) -> list[PodPlan]:  # fmt: skip
    """Pods, MDAs and trays on a plan's rows, for every place the MDAs can have.

    Parameters
    ----------
    rows
        The rows, from ``rows.row_plans(..., pairs=True, worth=racks.worth)``.
    racks
        What a pod and an MDA are made of.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take, each tried.

    Returns
    -------
    list[PodPlan]
        The plans, the most pods first, then the fewest lines and the most central place for the
        MDAs. It has the MDAs side by side on every line that suits both, and each where its own
        main corridor holds the most pods.

    Raises
    ------
    RuleError
        Nothing fits. The message says why.
    """
    if racks.mixed:
        from .mixed_fit import mixed_plans

        return mixed_plans(rows, racks, trays, mda_lines=mda_lines)
    laid = trays or PodTrays()
    count, halls = len(rows.lines), len(rows.rows) // 2
    if len(rows.rows) % 2 or not halls:
        raise RuleError(f"Pods stand in pairs of rows, and this plan has {len(rows.rows)} rows a "
                        "line: ask row_plans for pairs=True.")  # fmt: skip
    _tray_fits(rows, laid)
    spots, center = _spots(rows), _centers(rows)
    dealer = racks.dealer(len(rows.rows))
    ruled = bool(racks.areas and racks.areas.for_mda)
    every = count * len(rows.rows)
    for r in racks.areas.rule if racks.areas else ():
        if r.pod is None and r.numbers[-1] > every:
            raise RuleError(f"{r.name}: there is no row {r.numbers[-1]}; the last is {every}.")
    if ruled:
        assert dealer
        choices = _ByRule(rows, racks, dealer, spots, center, count).choices(mda_lines)
    else:
        choices = _in_the_middle(rows, racks, dealer, spots, center, count, mda_lines)
    out = _laid_out(rows, racks, laid,
                    [(stand, [(m, x, "") for m in range(halls) for x in dealt[m]])
                     for stand, dealt in choices],
                    one_side=ruled or bool(rows.room.missing))  # fmt: skip
    if not out:
        by = f", under {_said(racks.areas)}" if dealer and racks.areas else ""
        raise RuleError(f"No main corridor holds a pod: it takes {racks.sus} SUs of "
                        f"{len(racks.su)} cabinets, each in one row, and {racks.network_racks} "
                        f"network racks beside the MDAs' own lines{by}.")  # fmt: skip

    def rank(p: PodPlan):
        off = sum(abs(m.lines[0] + m.lines[-1] - count + 1) for m in p.mdas)
        return -len(p.pods), sum(len(m.lines) for m in p.mdas), off, [m.lines for m in p.mdas]

    return sorted(out, key=rank)
