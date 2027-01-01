"""What a hall's floor is used for, and what a longer room would hold (#980).

``floor_use`` splits the floor of a pod plan into cabinets, aisles, corridors, the way along the
walls, places in the rows with no cabinet, reserved areas and columns. The parts don't overlap, and
add up to the room.

No hall can put all of its floor under cabinets. ``most_cabinet_share`` is the most the sizes allow:
the share in a hall without end, with the longest rows and the narrowest aisles and corridors. Hold
a plan's share against that, not against 100 %.

What a room holds goes up in steps: another set of rows fits, or it doesn't. ``length_steps``
finds how much longer the room must be, along its rows, to hold more pods, and how much shorter it
could be and hold as many. The how-to guide
[Compare two hall layouts](https://www.ictdesign.dev/howto/compare-hall-layouts/) uses all three.

>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> plan = fit_pods(Room(30_000, 20_000), sizes, racks).best
>>> use = floor_use(plan)
>>> round(use.cabinets_m2, 1), round(use.share_pct("cabinets"), 1), round(use.room_m2)
(118.1, 19.7, 600)
>>> round(most_cabinet_share(sizes) * 100, 1)
33.0
>>> length_steps(plan)
LengthSteps(pods=5, spare_mm=4100, more_mm=11500, more_pods=8)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, fields, replace
from functools import cache
from itertools import pairwise
from math import ceil, floor

from ...geometry.plan import polygon_area
from .outline import check_walls, outside
from .pod_fit import _holds, fit_pods
from .pods import PodPlan, PodRacks, PodTrays
from .rows import Box, Room, Spacing
from .rules import RuleError

__all__ = ["FloorUse", "LengthSteps", "floor_use", "length_steps", "most_cabinet_share"]

_STRIDE_MM, STEP_MM = 1000, 100  # the lengths tried, and how closely the found one is known


@dataclass(frozen=True, slots=True)
class FloorUse:
    """A room's floor by what it is used for, in square meters. ``aisles_m2`` lie between two lines
    of cabinets and ``corridors_m2`` between two rows of a line, from the first line to the last.
    ``edge_m2`` is all outside the rows, along the walls. ``open_m2`` is floor in the rows with no
    cabinet on it."""

    cabinets_m2: float
    open_m2: float
    aisles_m2: float
    corridors_m2: float
    edge_m2: float
    reserved_m2: float
    columns_m2: float

    @property
    def room_m2(self) -> float:
        """The whole floor."""
        return sum(self._parts().values())

    def _parts(self) -> dict[str, float]:
        return {f.name.removesuffix("_m2"): getattr(self, f.name) for f in fields(self)}

    def share_pct(self, part: str) -> float:
        """The share of the floor that one part takes, in percent.

        Parameters
        ----------
        part
            Its name without the unit, such as ``"aisles"``.

        Returns
        -------
        float
            The share.

        Raises
        ------
        RuleError
            There is no such part.
        """
        parts = self._parts()
        if part not in parts:
            raise RuleError(f"No part {part!r} of a floor; use one of {', '.join(parts)}.")
        return parts[part] / self.room_m2 * 100


@dataclass(frozen=True, slots=True)
class LengthSteps:
    """What a room's length does to its count: the ``pods`` that fit as it is, before any cable is
    laid; how much shorter it could be and hold as many (``spare_mm``); and how much longer it must
    be (``more_mm``) to hold ``more_pods``, both 0 when no length that was tried does."""

    pods: int
    spare_mm: int
    more_mm: int
    more_pods: int


def floor_use(plan: PodPlan) -> FloorUse:
    """Split a plan's floor by what it is used for.

    Parameters
    ----------
    plan
        The plan.

    Returns
    -------
    FloorUse
        The parts, which add up to the room.
    """
    rows, room = plan.rows, plan.rows.room
    whole = (0, 0, room.length_mm, room.width_mm)
    lines = sorted((x.y_mm, x.y_mm + rows.size_mm(x)[1]) for x in rows.lines)
    along = sorted((r.x_mm, r.x_mm + rows.long_mm(r)) for r in rows.rows)
    x0, x1, y0, y1 = along[0][0], along[-1][1], lines[0][0], lines[-1][1]
    columns = [_shared(c, whole) for c in room.columns]
    areas = [_shared(a, whole) for a in room.areas]

    def free(box: Box) -> int:
        """The floor of a box inside the walls that no column or reserved area takes."""
        gone = sum(_area(_shared(b, box)) for b in (*room.missing, *columns))
        return _area(box) - gone - _without(columns, [_shared(a, box) for a in areas])

    in_rows = sum(free((a, c, b, d)) for a, b in along for c, d in lines)
    aisles = sum(free((a, c, b, d)) for a, b in along for (_, c), (d, _) in pairwise(lines))
    corridors = sum(free((a, y0, b, y1)) for (_, a), (b, _) in pairwise(along))
    boxes = [c.box for c in plan.cabinets()]
    cabinets = round(sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes))
    held = sum(map(_area, columns)), _without(columns, areas)
    inside = (round(polygon_area(room.outline)) if room.outline
              else _area(whole) - sum(map(_area, room.missing)))  # fmt: skip
    edge = inside - sum(held) - free((x0, y0, x1, y1))
    parts = (cabinets, in_rows - cabinets, aisles, corridors, edge, held[1], held[0])
    return FloorUse(*(mm2 / 1e6 for mm2 in parts))


def most_cabinet_share(spacing: Spacing) -> float:
    """The most of a floor that cabinets can stand on under these sizes, from 0 to 1: the share in a
    hall without end or walls, with the longest rows and the narrowest aisles and corridors.

    Parameters
    ----------
    spacing
        The sizes.

    Returns
    -------
    float
        The share.
    """
    (wide, deep), most = spacing.cabinet_mm, spacing.row_cabinets[1]
    return (most * wide / (spacing.long_mm(most) + spacing.corridor_mm[0])
            * deep / (spacing.deep_mm + spacing.aisle_mm[0]))  # fmt: skip


def length_steps(plan: PodPlan, *, spacing: Spacing | None = None,
                 mda_lines: Sequence[int] = (1, 2),
                 within_mm: int = 20_000) -> LengthSteps:  # fmt: skip
    """How far a room's length along its rows is from the next that holds more pods, and from the
    shortest that holds as many.

    Columns and reserved areas stay where they are, and doors at the rows' ends move with their
    wall. Each length is tried with ``fit_pods``, before any cable is laid: every meter, then to
    100 mm. One that holds more only between two of those is missed, which columns can cause.

    Parameters
    ----------
    plan
        A plan of the room.
    spacing
        The sizes to keep; the plan's own by default.
    mda_lines
        How many lines an MDA may take.
    within_mm
        How much longer or shorter to look.

    Returns
    -------
    LengthSteps
        The steps on either side of the room's length.
    """
    return _steps(plan.rows.room, spacing or plan.rows.spacing, plan.racks, plan.trays,
                  tuple(mda_lines), within_mm)  # fmt: skip


@cache  # two layouts of a room share it, and it takes seconds
def _steps(room: Room, sizes: Spacing, racks: PodRacks, trays: PodTrays,
           mda_lines: tuple[int, ...], within_mm: int) -> LengthSteps:  # fmt: skip
    def at(length_mm: int) -> Room:
        kept = tuple(c for c in room.columns if c[0] < length_mm)
        # what is missing beside the wall that moves stays missing beside it
        gone = tuple((a, b, length_mm if c == room.length_mm else min(c, length_mm), d)
                     for a, b, c, d in room.missing if a < length_mm)  # fmt: skip
        shape: tuple[tuple[float, float], ...] = ()
        if room.outline:  # the corners in the far half go with the wall that moves
            by = length_mm - room.length_mm
            shape = tuple((x + by if x > room.length_mm / 2 else x, y) for x, y in room.outline)
            check_walls(shape)
            gone = tuple((floor(a), floor(b), ceil(c), ceil(d)) for a, b, c, d in outside(shape))
        there: Room = replace(room, length_mm=length_mm, columns=kept, missing=gone,
                              outline=shape)  # fmt: skip
        return there

    def pods(length_mm: int) -> int:
        try:  # a room shrunk until its walls cross holds nothing
            fit = fit_pods(at(length_mm), sizes, racks, trays, mda_lines=mda_lines)
        except RuleError:
            return 0
        return len(fit.best.pods)

    def holds(length_mm: int, count: int) -> bool:
        try:
            there = at(length_mm)
        except RuleError:
            return False
        return _holds(there, sizes, racks, trays, count, mda_lines=mda_lines)

    now, size = pods(room.length_mm), room.length_mm
    # a reserved area keeps its place, so the room can't end before it does
    least = max(size - within_mm, sizes.cabinet_mm[0], *(a[2] for a in room.areas), 0)
    spare = _change(size - least, lambda mm: not holds(size - mm, now)) if now else None
    more = _change(within_mm, lambda mm: holds(size + mm, now + 1))
    return LengthSteps(now, size - least if spare is None else max(spare - STEP_MM, 0),
                       more or 0, pods(size + more) if more else 0)  # fmt: skip


def _change(most_mm: int, changed: Callable[[int], bool]) -> int | None:
    """How far to go until something has changed: the first stride at which it has, then the least
    step in that stride. None when it hasn't by ``most_mm``."""
    before = 0
    while before < most_mm:
        at = min(before + _STRIDE_MM, most_mm)
        if changed(at):
            while at - before > STEP_MM:
                middle = before + max((at - before) // STEP_MM // 2, 1) * STEP_MM
                before, at = (before, middle) if changed(middle) else (middle, at)
            return at
        before = at
    return None


def _shared(a: Box, b: Box) -> Box:
    x, y = max(a[0], b[0]), max(a[1], b[1])
    return x, y, max(x, min(a[2], b[2])), max(y, min(a[3], b[3]))


def _area(b: Box) -> int:
    return (b[2] - b[0]) * (b[3] - b[1])


def _without(columns: Iterable[Box], areas: Iterable[Box]) -> int:
    """The floor of the areas, less the columns that stand in them."""
    cols = list(columns)
    return sum(_area(a) - sum(_area(_shared(c, a)) for c in cols) for a in areas)
