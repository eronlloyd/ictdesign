"""How big a data hall must be for a number of pods: room sizes side by side, the least floor first
(#1331).

At the start of a project the walls can still move, and an architect asks how much floor the pods
need. ``hall_sizes`` tries rooms of every length and width, in whole steps such as 1 m, and keeps
those where no other holds the pods and is shorter without being wider, or narrower without being
longer. Each room is planned with ``planning.floor.pod_fit``, so its rows, pods, MDAs and trays do
fit. For each, ``HallSize`` has:

* its floor, its shape, and the share of the floor under cabinets;
* the places in its rows left over;
* its corridors, where a door costs no pod;
* how much longer it must be to hold more pods.

With a longest span (``planning.floor.columns.HallColumnGrid``) each room is planned around an even
grid of columns that keeps to it. Columns cost floor, so give the span as soon as it is known.

This is a first look. ``LEAVES_OUT`` says what isn't counted, for whoever shows a size to say with
it. ``planning.floor.room_sizes`` looks at rooms of every size with no number of pods in mind.
In a hall that mixes kinds of pod (``planning.floor.mixed``), give how many of each it must hold, by
name: every room then has them all, and is made longer for one more of the first kind.

``ictutils hall-size`` does the same from a command line, for a GPU system by name. The how-to guide
[Size a hall for a number of pods](https://www.ictdesign.dev/howto/size-a-hall/) uses both.

>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Spacing
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> pod = PodRacks(su=("NET", "R1", "R2", "R3", "R4"), sus=8, network=(("SPINE", 4),), mda=8)
>>> for o in hall_sizes(sizes, pod, 6, most_length_mm=65_000, keep=3).options:
...     print(o.length_mm, o.width_mm, o.pods, round(o.area_m2), o.more_mm, o.more_pods)
35000 21000 6 735 7000 7
48000 18000 7 864 11000 8
61000 15000 7 915 4000 9
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import groupby, pairwise

from ...draw import Drawing, Group, Polygon, Rect, Text, Transform, text_width
from ...precision import fmt
from ...spaces.floor import Floor, Layout, rect
from .columns import HallColumnGrid, column_grid, columns_in
from .floor_use import floor_use
from .hall_services import KEPT
from .mixed import MixedRacks
from .mixed_fit import _caps, _end, _Stretches, _ways, fit_bands, held
from .pod_fit import _Along, _corridors, _main_mm, _Most, fit_pods
from .pods import PodCabinet, PodPlan, PodRacks, PodTrays
from .room_sizes import _least
from .rows import Room, Spacing, fit_lines
from .rules import RuleError

__all__ = ["LEAVES_OUT", "HallSize", "HallSizes", "hall_sizes", "of_each"]

# what no size here counts, for whoever shows one to say with it
LEAVES_OUT = (
    "Doors and the ways out: a door that faces a row takes its places, and can cost pods",
    "Cables: their lengths, their reach and how full the trays get",
    "Power and cooling equipment, but for the places a pod keeps for it in the rows",
    "Floor loads, and the space above and below the rows",
    "Cost: a longer wall or a wider span may cost more than the floor it saves",
)
_WITHIN_MM = 12_000  # how much longer a room is made to look for more pods
_PLANS_MM, _ONE_MM, _APART_MM = 270.0, 128.0, 8.0  # the drawing: all plans, the longest, a gap
_HEAD_MM, _FOOT_MM, _TEXT_MM = 6.0, 9.5, 2.8
_INK, _MUTED, _COLUMN, _EMPTY = "#1b1f24", "#5b6470", "#3b424c", "#ffffff"


@dataclass(frozen=True, slots=True)
class HallSize:
    """A room that holds the pods, with the ``plan`` that fits them, and the empty ``room`` with its
    columns, to place the plan in (``plan.place``). Made ``more_mm`` longer along its rows, it holds
    ``more_pods``; both are 0 when none was found within 12 m. In a hall that mixes kinds of pod,
    ``more_of`` is the kind that ``more_pods`` counts."""

    plan: PodPlan
    room: Layout
    more_mm: int = 0
    more_pods: int = 0
    more_of: str = ""

    @property
    def pods(self) -> int:
        """The pods it holds, which may be more than were asked for."""
        return len(self.plan.pods)

    @property
    def kinds(self) -> dict[str, int]:
        """How many pods of each kind it holds, in a hall that mixes them; empty in another."""
        racks, have = self.plan.racks, Counter(p.block for p in self.plan.pods)
        return {b.name: have[b.name] for b in racks.block} if isinstance(racks, MixedRacks) else {}

    @property
    def length_mm(self) -> int:
        """Its length along the rows."""
        return self.plan.rows.room.length_mm

    @property
    def width_mm(self) -> int:
        """Its width across the rows."""
        return self.plan.rows.room.width_mm

    @property
    def area_m2(self) -> float:
        """Its floor."""
        return self.length_mm * self.width_mm / 1e6

    @property
    def ratio(self) -> float:
        """Its longer side over its shorter one."""
        return max(self.length_mm, self.width_mm) / min(self.length_mm, self.width_mm)

    @property
    def cabinets_pct(self) -> float:
        """The share of its floor under cabinets and the places its pods keep, in percent."""
        return floor_use(self.plan).share_pct("cabinets")

    @property
    def corridors_mm(self) -> tuple[tuple[int, int], ...]:
        """Where each corridor across the rows starts and ends, along the room's length. A door in
        either wall beside the rows that opens within one takes no place from them."""
        rows = self.plan.rows
        return tuple((a.x_mm + rows.long_mm(a), b.x_mm) for a, b in pairwise(rows.rows))

    @property
    def open(self) -> int:
        """The places in its rows that no pod or MDA uses."""
        return self.plan.open


@dataclass(frozen=True, slots=True)
class HallSizes:
    """The ``options`` for a hall that holds ``pods``, the least floor first. ``found`` is how many
    there were before the rest were left out, ``step_mm`` how far apart the sizes tried are, and
    ``columns`` the grid each room was planned around. In a hall that mixes kinds of pod, ``kinds``
    has how many of each it must hold, and ``pods`` is all of them together."""

    pods: int
    options: tuple[HallSize, ...]
    found: int
    step_mm: int
    columns: HallColumnGrid | None = None
    kinds: Mapping[str, int] = field(default_factory=dict)

    def drawing(self) -> Drawing:
        """The plans of the options, side by side at one scale.

        Returns
        -------
        Drawing
            Each room with its size, its pods and what is left over.
        """
        many = of_each(self.kinds) or _count(self.pods, "pod")
        d = Drawing(title=f"Room sizes for {many}")
        scale = _ONE_MM / max(o.length_mm for o in self.options)
        x = y = down = 0.0
        for n, o in enumerate(self.options, 1):
            lines = _said(n, o)
            wide = max(o.length_mm * scale, *(text_width(t, _TEXT_MM) for t in lines))
            if x and x + wide > _PLANS_MM:
                x, y, down = 0.0, y + down + _APART_MM, 0.0
            d.add(_text(x, y + _TEXT_MM, lines[0], _INK),
                  Group(tuple(_plan(o, scale)), Transform.translate(x, y + _HEAD_MM)))  # fmt: skip
            foot = y + _HEAD_MM + o.width_mm * scale
            for i, text in enumerate(lines[1:], 1):
                d.add(_text(x, foot + i * _TEXT_MM * 1.5, text, _MUTED))
            x += wide + _APART_MM
            down = max(down, _HEAD_MM + o.width_mm * scale + _FOOT_MM)
        self._key(d, y + down + _APART_MM / 2)
        return d.fit(4)

    def _key(self, d: Drawing, y: float) -> None:
        """What the colors are, under the plans."""
        racks = self.options[0].plan.racks
        kinds = [(r.name, r.color) for r in racks.roles()]
        if KEPT in dict(racks.network):
            kinds.append(("Kept for cooling or power units", _EMPTY))
        if any(o.plan.rows.room.columns for o in self.options):
            kinds.append(("Assumed column", _COLUMN))
        x, size = 0.0, _TEXT_MM
        for name, fill in kinds:
            d.add(Rect(x, y, size * 1.5, size, fill=fill, stroke=_MUTED, width=0.15),
                  _text(x + size * 2, y + size * 0.85, name, _INK))  # fmt: skip
            x += size * 2 + text_width(name, size) + 6


def of_each(kinds: Mapping[str, int]) -> str:
    """How many pods of each kind, in words.

    Parameters
    ----------
    kinds
        How many there are, by the name of the kind.

    Returns
    -------
    str
        Such as ``8 GPU, 1 Storage``, without the kinds that have none.

    >>> of_each({"GPU": 8, "Storage": 1, "Compute": 0})
    '8 GPU, 1 Storage'
    """
    return ", ".join(f"{n:,} {name}" for name, n in kinds.items() if n)


def _count(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _m(mm: float) -> str:
    return fmt(mm / 1000, "length_m", places=2)


def _text(x: float, y: float, text: str, color: str) -> Text:
    return Text(x, y, text, size=_TEXT_MM, color=color, anchor="start", valign="baseline")


def _said(n: int, o: HallSize) -> tuple[str, str, str]:
    """What is written over and under one option's plan."""
    next_up = f"{o.more_pods:,} {o.more_of}" if o.more_of else _count(o.more_pods, "pod")
    more = (f"{_m(o.more_mm)} longer holds {next_up}" if o.more_mm else
            f"No more {o.more_of or 'pods'} within {_m(_WITHIN_MM)} longer")  # fmt: skip
    return (f"{n}. {_m(o.length_mm)} by {_m(o.width_mm)}: "
            f"{fmt(o.area_m2, 'area_m2', False, commas=True, places=0)} m²",
            f"{of_each(o.kinds) or _count(o.pods, 'pod')}, "
            f"{fmt(o.cabinets_pct, 'cabinets_pct', places=0)} of the floor under cabinets, "
            f"{_count(o.open, 'place')} left over",
            more)  # fmt: skip


def _plan(o: HallSize, scale: float) -> list[Rect | Polygon | Text]:
    """A room and what stands in it, small: a run of cabinets of one kind is one box."""
    room, racks = o.plan.rows.room, o.plan.racks

    def box(b: Sequence[float], fill: str, stroke: str | None = None, width: float = 0.0) -> Rect:
        a, c, e, f = (v * scale for v in b)
        return Rect(a, c, e - a, f - c, fill=fill, stroke=stroke, width=width)

    out: list[Rect | Polygon | Text] = [
        box((0, 0, room.length_mm, room.width_mm), fill=_EMPTY, stroke=_INK, width=0.5)
    ]
    cabinets = sorted(o.plan.cabinets(), key=lambda c: (c.line, c.row, c.box))

    def shown(c: PodCabinet) -> tuple[int, int, str]:
        return c.line, c.row, _EMPTY if c.kind == KEPT else racks.role(c.kind).color

    for (*_, fill), run in groupby(cabinets, key=shown):
        boxes = [c.box for c in run]
        # a run stops at a gap, such as the one a column leaves
        while boxes:
            n = next((i for i in range(1, len(boxes)) if boxes[i][0] > boxes[i - 1][2]), len(boxes))
            out.append(box((*boxes[0][:2], *boxes[n - 1][2:]), fill=fill, stroke=_MUTED,
                           width=0.1))  # fmt: skip
            boxes = boxes[n:]
    out += [box(c, fill=_COLUMN) for c in room.columns]
    for p in o.plan.pods:
        at = [(x * scale, y * scale) for x, y in o.plan._outline(p)]
        xs, ys = [x for x, _ in at], [y for _, y in at]
        out += [Polygon(tuple(at), fill="none", stroke=_INK, width=0.25),
                Text((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, str(p.number),
                     size=_TEXT_MM, color=_INK, halo=_EMPTY)]  # fmt: skip
    return out


class _Rooms:
    """Rooms of any size under one set of sizes, each planned once."""

    def __init__(self, spacing: Spacing, racks: PodRacks, trays: PodTrays | None,
                 columns: HallColumnGrid | None, mda_lines: Sequence[int]):  # fmt: skip
        self.spacing, self.racks, self.trays = spacing, racks, trays
        self.columns, self.mda_lines = columns, mda_lines
        main_mm = _main_mm(spacing, trays)
        # columns along the rows depend on the length alone, and those across them on the width
        self._along = cache(lambda length: _Along(self.of(length, length), spacing, main_mm))
        self._most = cache(self._count)
        self.plan = cache(self._planned)

    def layout(self, length_mm: int, width_mm: int) -> Layout:
        """The empty room, with its even grid of columns."""
        outline = rect(0, 0, length_mm, width_mm)
        grid = columns_in(column_grid(self.columns, outline), outline) if self.columns else []
        return Layout(Floor("Hall", outline, grid))

    def of(self, length_mm: int, width_mm: int) -> Room:
        """The room as the planner takes it."""
        return Room.of(self.layout(length_mm, width_mm))

    def _count(self, length_mm: int, clean: int, touched: int) -> int:
        most = _Most(self.racks, self.mda_lines, clean, touched)
        return max(_corridors(self._along(length_mm), self.racks, most), default=0)

    def at_most(self, length_mm: int, width_mm: int) -> int:
        """The pods that no plan of the room can pass, as ``PodFit.at_most`` has it. Rooms of one
        length share most of the work, which planning each on its own would do again."""
        # a side no longer than the longest span leaves the room with no columns at all
        square = Room(width_mm, width_mm)
        if self.of(length_mm, width_mm).columns:
            square = self.of(width_mm, width_mm)
        across = fit_lines(square, self.spacing)
        touched = [(len(lines), sum(x.touched for x in lines)) for lines in across]
        return max((self._most(length_mm, n - t, t) for n, t in touched), default=0)

    def _planned(self, length_mm: int, width_mm: int) -> PodPlan | None:
        try:
            return fit_pods(self.of(length_mm, width_mm), self.spacing, self.racks, self.trays,
                            mda_lines=self.mda_lines).best  # fmt: skip
        except RuleError:
            return None

    def holding(self, pods: int, lengths_mm: range, width_mm: int) -> PodPlan | None:
        """The plan of the shortest room of these lengths that holds so many pods."""
        for length in lengths_mm:
            if self.at_most(length, width_mm) >= pods:
                plan = self.plan(length, width_mm)
                if plan and len(plan.pods) >= pods:
                    return plan
        return None


class _MixedRooms(_Rooms):
    """The same for a hall that mixes kinds of pod: ``pods`` counts those of the first kind, beside
    as many of the others as ``racks`` asks for."""

    racks: MixedRacks

    def __init__(self, spacing: Spacing, racks: MixedRacks, trays: PodTrays | None,
                 columns: HallColumnGrid | None, mda_lines: Sequence[int],
                 most_length_mm: int):  # fmt: skip
        super().__init__(spacing, racks, trays, columns, mda_lines)
        self.bands = racks.bands(spacing.cabinet_mm)
        long = Room(most_length_mm, most_length_mm)
        self.long = _Stretches(long, spacing, self.bands, [False] * len(self.bands), (),
                               _main_mm(spacing, trays))  # fmt: skip
        self.fitted, self.end_mm = cache(self._fitted), cache(self._shortest_end_mm)

    def asked(self, pods: int, *, more: bool = False) -> MixedRacks:
        """The blocks with so many of the first, or so many and more where they fit."""
        first, *rest = self.racks.block
        many = {"count": None, "at_least": pods} if more else {"count": pods, "at_least": 0}
        return replace(self.racks, block=(replace(first, **many), *rest))

    def _shortest_end_mm(self, pods: int, clean: tuple[int, ...]) -> int | None:
        """Where the rows of the shortest empty room end that hold the mix on so many lines of each
        band."""
        racks = self.asked(pods)
        hold = held(racks, tuple(self.bands), tuple(self.mda_lines),
                    (clean, (0,) * len(clean)))  # fmt: skip
        every = _ways(self.long, racks, hold)
        return min((_end(way) for n, way in every if racks.met(n)), default=None)

    def empty_mm(self, pods: int, width_mm: int) -> int | None:
        """No room of this width that holds the mix is shorter, with columns or without."""
        racks, room = self.asked(pods), Room(width_mm, width_mm)
        caps = _caps(racks, self.bands, self.spacing, self.mda_lines)
        made = {clean for order in racks.orders(self.spacing.cabinet_mm)
                for clean, _ in fit_bands(room, self.spacing, self.bands, order, caps)}  # fmt: skip
        ends = [end for clean in made if (end := self.end_mm(pods, clean)) is not None]
        return min(ends) + self.spacing.wall_mm if ends else None

    def _fitted(self, pods: int, length_mm: int, width_mm: int) -> PodPlan | None:
        room = self.of(length_mm, width_mm)
        try:
            for more in (False, True):  # a room too small for the mix shows sooner without more
                plan = fit_pods(room, self.spacing, self.asked(pods, more=more), self.trays,
                                mda_lines=self.mda_lines).best  # fmt: skip
        except RuleError:
            return None
        return plan

    def holding(self, pods: int, lengths_mm: range, width_mm: int) -> PodPlan | None:
        """The plan of the shortest room of these lengths that holds the mix."""
        least = self.empty_mm(pods, width_mm)
        if least is None:
            return None
        found = (self.fitted(pods, n, width_mm) for n in lengths_mm if n >= least)
        return next(filter(None, found), None)


def _mix(racks: MixedRacks, pods: int | Mapping[str, int]) -> MixedRacks:
    """The blocks with how many of each the hall must hold: what ``pods`` gives, or else what the
    block itself asks for. A number alone is for the one block that asks for none."""
    asks = {b.name: b.least for b in racks.block}
    if isinstance(pods, int):
        open_ones = [name for name, n in asks.items() if not n]
        if len(open_ones) != 1:
            raise RuleError("The hall mixes kinds of pod: say how many of each it must hold, by "
                            "name, or leave the number open for one of them only.")  # fmt: skip
        pods = {open_ones[0]: pods}
    if strange := [name for name in pods if name not in asks]:
        raise RuleError(f"There is no kind of pod called {strange[0]}; there are: "
                        f"{', '.join(asks)}.")  # fmt: skip
    asks |= pods
    if short := [name for name, n in asks.items() if n < 1]:
        raise RuleError(f"{short[0]}: say how many of its pods the hall must hold.")
    return replace(racks, block=tuple(replace(b, count=asks[b.name], at_least=0)
                                      for b in racks.block))  # fmt: skip


def hall_sizes(spacing: Spacing, racks: PodRacks, pods: int | Mapping[str, int],
               trays: PodTrays | None = None, *, columns: HallColumnGrid | None = None,
               keep: int = 6, step_mm: int = 1000,
               most_length_mm: int = 100_000, most_width_mm: int = 60_000,
               mda_lines: Sequence[int] = (1, 2)) -> HallSizes:  # fmt: skip
    """Room sizes that hold a number of pods, the least floor first.

    Every length and width in whole steps is looked at. For each width the shortest room that holds
    the pods is taken, and left out when a narrower one is as short. With columns a longer room may
    hold fewer pods than a shorter one, since the grid moves with the walls: each size stands for
    itself.

    Parameters
    ----------
    spacing
        The sizes to keep.
    racks
        What a pod and an MDA are made of.
    pods
        How many pods the hall must hold. In a hall that mixes kinds of pod
        (``planning.floor.mixed``), how many of each, by name: a kind that is left out has as many
        as its block asks for, and a number alone is for the one block that asks for none.
    trays
        The trays to lay; ``PodTrays()`` by default.
    columns
        The longest span and the size of a column. Without it the rooms have no columns.
    keep
        How many options to give.
    step_mm
        How far apart the lengths tried are, and the widths. A finer step takes longer.
    most_length_mm
        The longest room, along its rows.
    most_width_mm
        The widest room, across its rows.
    mda_lines
        How many lines an MDA may take.

    Returns
    -------
    HallSizes
        The options.

    Raises
    ------
    RuleError
        No room up to the largest holds the pods, a kind of pod has no number, or ``columns`` asks
        to move the columns, which ``planning.floor.columns.settle`` does for one room.
    """
    if min(keep, step_mm, *(pods.values() if isinstance(pods, Mapping) else [pods])) < 1:
        raise RuleError("Give at least 1 pod, 1 option to keep and a step of 1 mm.")
    kinds: dict[str, int] = {}
    if isinstance(racks, MixedRacks):
        racks = _mix(racks, pods)
        kinds = {b.name: b.least for b in racks.block}
        pods = racks.block[0].least
    elif isinstance(pods, Mapping):
        raise RuleError("The pods are all alike: give how many the hall must hold as one number.")
    if columns and columns.move:
        raise RuleError("columns: sizes are compared on an even grid. Leave move out here, and use "
                        "it when you plan the room you choose.")  # fmt: skip
    rooms = (_MixedRooms(spacing, racks, trays, columns, mda_lines, most_length_mm + _WITHIN_MM)
             if isinstance(racks, MixedRacks) else
             _Rooms(spacing, racks, trays, columns, mda_lines))  # fmt: skip
    plans = list(_shortest(rooms, pods, step_mm, most_length_mm, most_width_mm))
    if not plans:
        around = " around its columns" if columns else ""
        what = of_each(kinds) or f"{_count(pods, 'pod')} of {racks.racks} cabinets"
        raise RuleError(f"No room up to {_m(most_length_mm)} by {_m(most_width_mm)} holds "
                        f"{what}{around}: allow a longer "
                        "or a wider one, or split them over two halls.")  # fmt: skip
    plans.sort(key=lambda p: (p.rows.room.length_mm * p.rows.room.width_mm, p.rows.room.length_mm))
    options = []
    for plan in plans[:keep]:
        length, width = plan.rows.room.length_mm, plan.rows.room.width_mm
        longer = range(length + step_mm, length + _WITHIN_MM + 1, step_mm)
        o = HallSize(plan, rooms.layout(length, width))
        have = o.kinds[next(iter(kinds))] if kinds else o.pods
        if kinds:
            o = replace(o, more_of=next(iter(kinds)))
        if more := rooms.holding(have + 1, longer, width):
            many = sum(p.block == o.more_of for p in more.pods)
            o = replace(o, more_mm=more.rows.room.length_mm - length, more_pods=many)
        options.append(o)
    return HallSizes(sum(kinds.values()) or pods, tuple(options), len(plans), step_mm, columns,
                     kinds)  # fmt: skip


def _shortest(rooms: _Rooms, pods: int, step_mm: int, most_length_mm: int, most_width_mm: int
              ) -> Iterator[PodPlan]:  # fmt: skip
    """The shortest room of each width that holds the pods, where no narrower one is as short."""
    # no room with columns is shorter than the empty one of its width
    short = most_length_mm + 1
    least = {}
    if not isinstance(rooms, _MixedRooms):
        least = _least(rooms.spacing, rooms.racks, rooms.mda_lines, most_length_mm, most_width_mm)
    for width in range(step_mm, most_width_mm + 1, step_mm):
        empty = (rooms.empty_mm(pods, width) if isinstance(rooms, _MixedRooms) else
                 min((r[1] for w, every in least.items() if w <= width for r in every
                      if r[0] >= pods), default=None))  # fmt: skip
        if empty is None:
            continue
        lengths = range(math.ceil(empty / step_mm) * step_mm, short, step_mm)
        if plan := rooms.holding(pods, lengths, width):
            yield plan
            short = plan.rows.room.length_mm
