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
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import groupby, pairwise

from ...draw import Drawing, Group, Polygon, Rect, Text, Transform, text_width
from ...precision import fmt
from ...spaces.floor import Floor, Layout, rect
from .columns import HallColumnGrid, column_grid, columns_in
from .floor_use import floor_use
from .hall_services import KEPT
from .pod_fit import _Along, _corridors, _main_mm, _Most, fit_pods
from .pods import PodCabinet, PodPlan, PodRacks, PodTrays
from .room_sizes import _least
from .rows import Room, Spacing, fit_lines
from .rules import RuleError

__all__ = ["LEAVES_OUT", "HallSize", "HallSizes", "hall_sizes"]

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
    ``more_pods``; both are 0 when none was found within 12 m."""

    plan: PodPlan
    room: Layout
    more_mm: int = 0
    more_pods: int = 0

    @property
    def pods(self) -> int:
        """The pods it holds, which may be more than were asked for."""
        return len(self.plan.pods)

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
        s = self.plan.rows.spacing
        return tuple((a.x_mm + s.long_mm(a.cabinets), b.x_mm)
                     for a, b in pairwise(self.plan.rows.rows))  # fmt: skip

    @property
    def open(self) -> int:
        """The places in its rows that no pod or MDA uses."""
        return self.plan.open


@dataclass(frozen=True, slots=True)
class HallSizes:
    """The ``options`` for a hall that holds ``pods``, the least floor first. ``found`` is how many
    there were before the rest were left out, ``step_mm`` how far apart the sizes tried are, and
    ``columns`` the grid each room was planned around."""

    pods: int
    options: tuple[HallSize, ...]
    found: int
    step_mm: int
    columns: HallColumnGrid | None = None

    def drawing(self) -> Drawing:
        """The plans of the options, side by side at one scale.

        Returns
        -------
        Drawing
            Each room with its size, its pods and what is left over.
        """
        many = _count(self.pods, "pod")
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


def _count(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _m(mm: float) -> str:
    return fmt(mm / 1000, "length_m", places=2)


def _text(x: float, y: float, text: str, color: str) -> Text:
    return Text(x, y, text, size=_TEXT_MM, color=color, anchor="start", valign="baseline")


def _said(n: int, o: HallSize) -> tuple[str, str, str]:
    """What is written over and under one option's plan."""
    more = (f"{_m(o.more_mm)} longer holds {_count(o.more_pods, 'pod')}" if o.more_mm else
            f"No more pods within {_m(_WITHIN_MM)} longer")  # fmt: skip
    return (f"{n}. {_m(o.length_mm)} by {_m(o.width_mm)}: "
            f"{fmt(o.area_m2, 'area_m2', False, commas=True, places=0)} m²",
            f"{_count(o.pods, 'pod')}, {fmt(o.cabinets_pct, 'cabinets_pct', places=0)} of the "
            f"floor under cabinets, {_count(o.open, 'place')} left over",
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


def hall_sizes(spacing: Spacing, racks: PodRacks, pods: int, trays: PodTrays | None = None, *,
               columns: HallColumnGrid | None = None, keep: int = 6, step_mm: int = 1000,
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
        How many pods the hall must hold.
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
        No room up to the largest holds the pods, or ``columns`` asks to move the columns, which
        ``planning.floor.columns.settle`` does for one room.
    """
    if min(pods, keep, step_mm) < 1:
        raise RuleError("Give at least 1 pod, 1 option to keep and a step of 1 mm.")
    if racks.mixed:
        raise RuleError("A hall is sized for pods that are all alike: leave the [[block]]s out of "
                        "its file, and give [pods] one kind.")  # fmt: skip
    if columns and columns.move:
        raise RuleError("columns: sizes are compared on an even grid. Leave move out here, and use "
                        "it when you plan the room you choose.")  # fmt: skip
    rooms = _Rooms(spacing, racks, trays, columns, mda_lines)
    plans = list(_shortest(rooms, pods, step_mm, most_length_mm, most_width_mm))
    if not plans:
        around = " around its columns" if columns else ""
        raise RuleError(f"No room up to {_m(most_length_mm)} by {_m(most_width_mm)} holds "
                        f"{_count(pods, 'pod')} of {racks.racks} cabinets{around}: allow a longer "
                        "or a wider one, or split them over two halls.")  # fmt: skip
    plans.sort(key=lambda p: (p.rows.room.length_mm * p.rows.room.width_mm, p.rows.room.length_mm))
    options = []
    for plan in plans[:keep]:
        length, width = plan.rows.room.length_mm, plan.rows.room.width_mm
        longer = range(length + step_mm, length + _WITHIN_MM + 1, step_mm)
        o = HallSize(plan, rooms.layout(length, width))
        if more := rooms.holding(o.pods + 1, longer, width):
            o = replace(o, more_mm=more.rows.room.length_mm - length, more_pods=len(more.pods))
        options.append(o)
    return HallSizes(pods, tuple(options), len(plans), step_mm, columns)


def _shortest(rooms: _Rooms, pods: int, step_mm: int, most_length_mm: int, most_width_mm: int
              ) -> Iterator[PodPlan]:  # fmt: skip
    """The shortest room of each width that holds the pods, where no narrower one is as short."""
    # no room with columns is shorter than the empty one of its width
    least = _least(rooms.spacing, rooms.racks, rooms.mda_lines, most_length_mm, most_width_mm)
    short = most_length_mm + 1
    for width in range(step_mm, most_width_mm + 1, step_mm):
        empty = min((r[1] for w, every in least.items() if w <= width for r in every
                     if r[0] >= pods), default=None)  # fmt: skip
        if empty is None:
            continue
        lengths = range(math.ceil(empty / step_mm) * step_mm, short, step_mm)
        if plan := rooms.holding(pods, lengths, width):
            yield plan
            short = plan.rows.room.length_mm
