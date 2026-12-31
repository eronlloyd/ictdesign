"""Room sizes that suit a pod: the best lengths, the smallest rooms, and what matters more, a room's
length, its width or its shape (#1315).

A room holds more pods in steps, so two rooms of nearly the same size can use their floor very
differently. Every function here works on empty rooms, with no columns, doors or reserved areas,
and before any cable is laid. Use them to choose a size, then plan the real room.

* ``best_lengths``: the lengths along the rows at which rooms of any width use their floor best.
* ``snug_rooms``: for each number of pods, the room with the least floor that holds it.
* ``study_rooms``: many rooms side by side, and how much of the difference between them comes from
  their length, their width and their shape (length over width). It draws the answer as a chart.

For a number of pods you have already, ``planning.floor.hall_size`` compares rooms.

All three hold the floor under cabinets against ``planning.floor.floor_use.most_cabinet_share``, the
most that the sizes allow. The how-to guide
[Choose a room size for your pods](https://www.ictdesign.dev/howto/choose-a-room-size/) uses them.

>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Spacing
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> pod = PodRacks(su=("NET", "R1", "R2", "R3", "R4"), sus=8, network=(("SPINE", 4),), mda=8)
>>> for b in best_lengths(sizes, pod, most_length_mm=65_000):
...     print(b.length_mm, b.rows)
34290 (10, 12, 10, 12)
47490 (10, 12, 18, 26)
60690 (18, 26, 18, 26)
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from statistics import fmean

from ...draw.chart import Axis, LineChart, Series
from ...draw.drawing import Drawing
from ...precision import fmt
from .floor_use import most_cabinet_share
from .pod_fit import _Along, _corridors, _end, _main_mm, _Most, fit_pods
from .pods import PodPlan, PodRacks, PodTrays
from .rows import Room, Spacing
from .rules import RuleError

__all__ = ["BestLength", "RoomStudy", "SnugRoom", "StudiedRoom", "best_lengths", "snug_rooms",
           "study_rooms"]  # fmt: skip

_PARTS = ("length", "width", "ratio")
_CHART_MM, _GAP_MM = (112.0, 78.0), 8.0


@dataclass(frozen=True, slots=True)
class BestLength:
    """A room length that uses its floor better than any near it: ``length_mm`` along the rows, the
    cabinets in each of its ``rows``, end to end, and ``used_share``, the floor under cabinets over
    the most the sizes allow, from 0 to 1, in rooms of every width taken together."""

    length_mm: int
    rows: tuple[int, ...]
    used_share: float


@dataclass(frozen=True, slots=True)
class SnugRoom:
    """The room with the least floor for its number of pods, with the ``plan`` that fills it."""

    plan: PodPlan

    @property
    def pods(self) -> int:
        """The pods it holds."""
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
        """Its length over its width."""
        return self.length_mm / self.width_mm


@dataclass(frozen=True, slots=True)
class StudiedRoom:
    """A room in a study: its size, the most ``pods`` it can hold, and ``used_share``, the floor
    under their cabinets over the most the sizes allow, from 0 to 1."""

    length_mm: int
    width_mm: int
    pods: int
    used_share: float


@dataclass(frozen=True)
class RoomStudy:
    """The ``rooms`` of a study."""

    rooms: tuple[StudiedRoom, ...]

    @cached_property
    def _groups(self) -> dict[str, dict[float, list[float]]]:
        out: dict[str, dict[float, list[float]]] = {p: {} for p in _PARTS}
        for r in self.rooms:
            ratio = round(r.length_mm / r.width_mm, 1)
            sizes = r.length_mm / 1000, r.width_mm / 1000, ratio
            for part, at in zip(_PARTS, sizes, strict=True):
                out[part].setdefault(at, []).append(r.used_share)
        return out

    def _group(self, part: str) -> dict[float, list[float]]:
        if part not in _PARTS:
            raise RuleError(f"No part {part!r} of a room's size; use one of {', '.join(_PARTS)}.")
        return self._groups[part]

    def means(self, part: str) -> list[tuple[float, float]]:
        """How well rooms use their floor at each length, width or shape.

        Parameters
        ----------
        part
            ``"length"`` or ``"width"``, in meters, or ``"ratio"``, the length over the width to one
            decimal.

        Returns
        -------
        list[tuple[float, float]]
            Each value, and the mean ``used_share`` of the rooms that have it.

        Raises
        ------
        RuleError
            There is no such part.
        """
        return [(at, fmean(v)) for at, v in sorted(self._group(part).items())]

    def explained_pct(self, part: str) -> float:
        """How much of the difference between the rooms one part of their size explains, in percent:
        100 when all rooms with the same value use their floor equally well, and near 0 when the
        value says nothing. The parts overlap, so they don't add up to 100.

        Parameters
        ----------
        part
            ``"length"``, ``"width"`` or ``"ratio"``.

        Returns
        -------
        float
            The variance of the means over the variance of the rooms (the correlation ratio).

        Raises
        ------
        RuleError
            There is no such part.
        """
        groups = self._group(part).values()
        mean = fmean(r.used_share for r in self.rooms)
        every = sum((r.used_share - mean) ** 2 for r in self.rooms)
        if not every:
            return 0.0
        return 100 * sum(len(v) * (fmean(v) - mean) ** 2 for v in groups) / every

    def chart(self, title: str = "How well rooms use their floor") -> Drawing:
        """Three charts on one scale: by length, by width and by shape. A line with peaks says that
        part matters; a flat one says it doesn't.

        Parameters
        ----------
        title
            What to write in the drawing's title.

        Returns
        -------
        Drawing
            The charts, side by side.
        """
        names = {"length": ("Length", "Length along the rows (m)"),
                 "width": ("Width", "Width across the rows (m)"),
                 "ratio": ("Shape", "Length over width")}  # fmt: skip
        out = Drawing(title=title)
        for i, part in enumerate(_PARTS):
            name, axis = names[part]
            # a shape only a few rooms have says more about those rooms than about the shape
            least = len(self.rooms) / 400
            at = [(x, y) for x, y in self.means(part) if len(self._group(part)[x]) >= least]
            explains = fmt(self.explained_pct(part), "explained_pct", places=0)
            says = f"{name}: explains {explains} of the difference"
            chart = LineChart(
                tuple(x for x, _ in at), (Series(name, tuple(100 * y for _, y in at)),),
                title=says, x_axis=Axis(axis), markers=False,
                y_axis=Axis("Floor under cabinets, % of the most possible", lo=0, hi=100),
                width_mm=_CHART_MM[0], height_mm=_CHART_MM[1])  # fmt: skip
            out.layers = {**out.layers, **chart.layers()}
            out.add(chart.group(i * (_CHART_MM[0] + _GAP_MM), 0))
        wide = len(_PARTS) * (_CHART_MM[0] + _GAP_MM) - _GAP_MM
        out.view = (-4, -4, wide + 8, _CHART_MM[1] + 8)
        return out


def _widths(s: Spacing, most_mm: int) -> Iterator[tuple[int, int]]:
    """Each number of lines, and the least width that takes them."""
    lines, width = 1, 2 * s.wall_mm + s.cabinet_mm[1]
    while width <= most_mm:
        yield lines, width
        lines, width = lines + 1, width + s.aisle_mm[0] + s.cabinet_mm[1]


Least = tuple[int, int, tuple[int, ...]]  # pods, the least length for them, and its rows


def _least(s: Spacing, racks: PodRacks, mda_lines: Sequence[int], most_length_mm: int,
           most_width_mm: int, main_mm: int = 0) -> dict[int, list[Least]]:  # fmt: skip
    """For each least width, the shortest rooms: each longer one holds more pods."""
    along, out = _Along(Room(most_length_mm, most_width_mm), s, main_mm), {}
    for lines, width in _widths(s, most_width_mm):
        ways = _corridors(along, racks, _Most(racks, mda_lines, lines, 0))
        rooms = sorted((_end(way, along) + s.wall_mm, -pods, way) for pods, way in ways.items()
                       if pods and along.settle(way))  # fmt: skip
        kept: list[Least] = []
        for length, less, way in rooms:
            if not kept or -less > kept[-1][0]:
                kept.append((-less, length, tuple(r.cabinets for r in way.rows)))
        out[width] = kept
    if not any(out.values()):
        raise RuleError(f"No room up to {most_length_mm} by {most_width_mm} mm holds a pod of "
                        f"{racks.racks} cabinets and {racks.mdas} MDAs.")  # fmt: skip
    return out


def _share(s: Spacing, racks: PodRacks) -> Callable[[int, int, int], float]:
    """The floor under the cabinets of so many pods over the most possible, for a room's size."""
    cabinet, most = s.cabinet_mm[0] * s.cabinet_mm[1], most_cabinet_share(s)

    def share(pods: int, length_mm: int, width_mm: int) -> float:
        cabinets = pods * racks.racks + racks.mdas * racks.mda if pods else 0
        return cabinets * cabinet / (length_mm * width_mm) / most

    return share


def _held(rooms: Sequence[Least], length_mm: int) -> Least | None:
    """The room of these with the most pods that is no longer than this."""
    i = bisect_right(rooms, length_mm, key=lambda r: r[1])
    return rooms[i - 1] if i else None


def best_lengths(spacing: Spacing, racks: PodRacks, *, most_length_mm: int = 100_000,
                 most_width_mm: int = 60_000, apart_mm: int = 5000,
                 mda_lines: Sequence[int] = (1, 2)) -> tuple[BestLength, ...]:  # fmt: skip
    """The room lengths that use their floor best, whatever the width.

    A length is kept when none within ``apart_mm`` of it does better, over all the floor of rooms
    from one line of cabinets up to the widest. A little under one of these lengths is the worst
    place to be: the last pods don't fit.

    Parameters
    ----------
    spacing
        The sizes to keep.
    racks
        What a pod and an MDA are made of.
    most_length_mm
        The longest room to look at.
    most_width_mm
        The widest room to look at.
    apart_mm
        How far to either side a length has to be the best.
    mda_lines
        How many lines an MDA may take.

    Returns
    -------
    tuple[BestLength, ...]
        The lengths, shortest first.

    Raises
    ------
    RuleError
        No room that small holds a pod.
    """
    least = _least(spacing, racks, mda_lines, most_length_mm + apart_mm, most_width_mm)
    share, found, wide = _share(spacing, racks), [], sum(least)
    for length in sorted({r[1] for rooms in least.values() for r in rooms}):
        held = {w: got for w, rooms in least.items() if (got := _held(rooms, length))}
        mean = sum(w * share(got[0], length, w) for w, got in held.items()) / wide
        # the widest room that is filled to this very length shows its rows
        rows = next(got[2] for got in reversed(held.values()) if got[1] == length)
        found.append(BestLength(length, rows, mean))
    return tuple(b for b in found if b.length_mm <= most_length_mm
                 and all(b.used_share >= o.used_share for o in found
                        if abs(b.length_mm - o.length_mm) <= apart_mm))  # fmt: skip


def snug_rooms(spacing: Spacing, racks: PodRacks, trays: PodTrays | None = None, *,
               most_length_mm: int = 100_000, most_width_mm: int = 60_000,
               mda_lines: Sequence[int] = (1, 2)) -> tuple[SnugRoom, ...]:  # fmt: skip
    """The room with the least floor for each number of pods.

    Each is checked with ``fit_pods``, so its pods, MDAs and trays do fit. A number of pods is left
    out when a room with no more floor holds more.

    Parameters
    ----------
    spacing
        The sizes to keep.
    racks
        What a pod and an MDA are made of.
    trays
        The trays to lay; ``PodTrays()`` by default.
    most_length_mm
        The longest room to look at.
    most_width_mm
        The widest room to look at.
    mda_lines
        How many lines an MDA may take.

    Returns
    -------
    tuple[SnugRoom, ...]
        The rooms, the fewest pods first.

    Raises
    ------
    RuleError
        No room that small holds a pod with its trays.
    """
    least = _least(spacing, racks, mda_lines, most_length_mm, most_width_mm,
                   _main_mm(spacing, trays))  # fmt: skip
    line_mm = spacing.aisle_mm[0] + spacing.cabinet_mm[1]
    why: list[RuleError] = []

    def fitted(pods: int, length: int, width: int) -> SnugRoom | None:
        """The narrowest room from this width on, short of one more line, that holds the pods."""

        def at(width_mm: int) -> SnugRoom | None:
            try:
                room = Room(length, width_mm)
                plan = fit_pods(room, spacing, racks, trays, mda_lines=mda_lines).best
            except RuleError as e:
                why.append(e)
                return None
            return SnugRoom(plan) if len(plan.pods) >= pods else None

        if got := at(width):
            return got
        # a cross tray may need an aisle wider than the narrowest
        low, high = width, min(width + line_mm - 1, most_width_mm)
        got = at(high)
        while got and high - low > 1:
            middle = (low + high) // 2
            if closer := at(middle):
                got, high = closer, middle
            else:
                low = middle
        return got

    best: list[SnugRoom] = []
    sizes = sorted(((r[0], r[1], w) for w, rooms in least.items() for r in rooms),
                   key=lambda r: (-r[0], r[1] * r[2]))  # fmt: skip
    for pods, length, width in sizes:
        if best and length * width / 1e6 >= best[-1].area_m2:
            continue
        got = fitted(pods, length, width)
        if got and (not best or got.area_m2 < best[-1].area_m2):
            if best and best[-1].pods <= got.pods:
                best.pop()
            best.append(got)
    if not best:
        raise why[0] if why else RuleError("No room holds the pods its rows have places for.")
    return tuple(reversed(best))


def study_rooms(spacing: Spacing, racks: PodRacks, *,
                length_mm: tuple[int, int] = (25_000, 95_000),
                width_mm: tuple[int, int] = (14_000, 58_000),
                area_m2: tuple[float, float] = (800, 3000), step_mm: int = 500,
                mda_lines: Sequence[int] = (1, 2)) -> RoomStudy:  # fmt: skip
    """Compare rooms of every size in a range.

    The pods counted are the most that a room's rows have places for, as ``PodFit.at_most`` is. A
    room too small for one pod is left out.

    Parameters
    ----------
    spacing
        The sizes to keep.
    racks
        What a pod and an MDA are made of.
    length_mm
        The shortest and the longest room.
    width_mm
        The narrowest and the widest.
    area_m2
        The least and the most floor. A small room uses its floor worse than a large one of any
        shape, so a narrow range compares shapes better.
    step_mm
        How far apart the lengths tried are, and the widths.
    mda_lines
        How many lines an MDA may take.

    Returns
    -------
    RoomStudy
        The rooms.

    Raises
    ------
    RuleError
        No room of these sizes holds a pod.
    """
    least = _least(spacing, racks, mda_lines, length_mm[1], width_mm[1])
    snug, share, rooms = list(least), _share(spacing, racks), []
    for width in range(width_mm[0], width_mm[1] + 1, step_mm):
        # a wider room takes all that a narrower one does
        fits = snug[: bisect_right(snug, width)]
        for length in range(length_mm[0], length_mm[1] + 1, step_mm):
            if area_m2[0] <= length * width / 1e6 <= area_m2[1]:
                held = [got[0] for w in fits if (got := _held(least[w], length))]
                if held:
                    pods = max(held)
                    rooms.append(StudiedRoom(length, width, pods, share(pods, length, width)))
    if not rooms:
        raise RuleError("No room of these sizes holds a pod.")
    return RoomStudy(tuple(rooms))
