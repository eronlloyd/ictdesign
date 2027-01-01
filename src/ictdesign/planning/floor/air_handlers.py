"""Air handlers along the walls of a hall, for the heat the coolant doesn't take (#994, #1139).

Liquid-cooled cabinets still leave some of their heat to the room's air, and the network cabinets
all of it. ``air_handlers`` works out how many units of a given capacity carry it, with spares, and
looks for places along the walls that leave every door, main corridor and column clear, and a
way in front of each unit as wide as the one the hall's rules keep along its walls. No capacity
given, no unit is placed: many halls are cooled from beside or above the room.

``capacity`` picks the smallest size of ``data/rack_equipment.toml`` that gives what is asked:

>>> capacity(100).name, handlers_needed(530, 100, 1)
('Computer room air handler, chilled water, 102.6 kW', 7)

``planning.floor.hall_services.serve`` uses it for ``[power]``'s ``air_handler_kw``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING

from ...data import by_slug
from ...geometry.plan import Box, bounding_box, box_inside, boxes_overlap
from ...precision import EPS, fmt
from ...problems import Problem
from ...spaces.rack_equipment import Equipment, equipment
from ..power_cooling import Gear
from . import HallError

if TYPE_CHECKING:
    from ...spaces.floor import Layout

__all__ = ["AirHandlers", "air_handlers", "capacity", "handlers_needed"]

KIND = "air-handler"
_STEP_MM = 100.0  # how far apart the places tried are
_DOOR_DEEP_MM = 1500.0  # kept clear inside a door
_BESIDE_MM = 300.0  # and beside it
_KG_PER_M2 = 400.0  # what a unit with no weight given is taken to weigh on its footprint
WEIGHT_SOURCE = (f"ictdesign.dev stand-in, {_KG_PER_M2:g} kg for each square meter of footprint, "
                 "as the data sheet gives no weight (needs validation, pending)")  # fmt: skip


@dataclass(frozen=True, slots=True)
class AirHandlers:
    """The air handlers of a hall: the ``heat_kw`` its cabinets leave to the air, what one unit
    takes (``each_kw``), how many that is without a spare (``needed``), the ``spare`` ones, the
    unit (``item``) and the ``units`` that found a place."""

    heat_kw: float
    each_kw: float
    needed: int
    spare: int
    item: Equipment
    units: tuple[Gear, ...]

    def problem(self) -> Problem | None:
        """What is wrong when the walls have fewer places than there are units."""
        want, have = self.needed + self.spare, len(self.units)
        if have >= want:
            return None
        short = have < self.needed
        n = f"{have} of the {want}" if have else f"none of the {want}"
        return Problem("air-handler", f"The hall leaves {_kw(self.heat_kw)} to the room's air, "
                       f"which takes {self.needed} air handlers of {_kw(self.each_kw)} and "
                       f"{self.spare} spare: {n} fit along its walls clear of the doors, the "
                       "corridors and the way along the wall. Keep a wider way along the walls, or "
                       "stand them outside the hall.",
                       severity="error" if short else "warning")  # fmt: skip


def _kw(v: float) -> str:
    return fmt(v, "load_kw", commas=True, places=1)


def capacity(each_kw: float, size_mm: tuple[float, float, float] | None = None,
             weight_kg: float | None = None) -> Equipment:  # fmt: skip
    """An air handler that takes this much heat.

    Parameters
    ----------
    each_kw
        The heat one takes from the air.
    size_mm
        Its width along the wall, depth and height, when they are known.
    weight_kg
        Its weight in service.

    Returns
    -------
    Equipment
        The smallest of the library's that does, or one of the size given. With no weight given it
        has a stand-in, as ``max_weight_kg``.

    Raises
    ------
    HallError
        The capacity isn't more than 0, or no size of the library's has it and none is given.
    """
    if each_kw <= 0:
        raise HallError("an air handler takes more than 0 kW.")
    sizes = sorted((r["cooling_w"], k) for k, r in by_slug("rack_equipment", "item").items()
                   if r["kind"] == KIND)  # fmt: skip
    slug = next((k for w, k in sizes if w >= each_kw * 1000 - EPS), "")
    if not slug and not size_mm:
        raise HallError(
            f"the largest air handler with a known size takes {sizes[-1][0] / 1000:g} "
            "kW: give yours as air_handler_mm, its width, depth and height."
        )
    item = equipment(slug or sizes[-1][1])
    if size_mm:
        wide, deep, high = size_mm
        if min(size_mm) <= 0:
            raise HallError("air_handler_mm is a width, a depth and a height, each over 0.")
        item = replace(item, slug=f"air-handler-{each_kw:g}kw",
                       name=f"Air handler, {each_kw:g} kW", label=f"AHU {each_kw:g} kW",
                       width_mm=wide, depth_mm=deep, height_mm=high,
                       cooling_w=each_kw * 1000, source="The hall's file")  # fmt: skip
    w, _, d = item.size_mm()
    if weight_kg is not None:
        return replace(item, weight_kg=weight_kg)
    return replace(item, max_weight_kg=round(w * d / 1e6 * _KG_PER_M2))


def handlers_needed(heat_kw: float, each_kw: float, spare: int) -> int:
    """How many units take this heat, with the spare ones; none for no heat.

    Parameters
    ----------
    heat_kw
        The heat left to the room's air.
    each_kw
        What one takes.
    spare
        How many can be out of service.

    Returns
    -------
    int
        The number.
    """
    return math.ceil(heat_kw / each_kw - EPS) + spare if heat_kw > EPS else 0


def air_handlers(layout: Layout, heat_kw: float, item: Equipment, each_kw: float, spare: int, *,
                 way_mm: float = 1200.0) -> AirHandlers:  # fmt: skip
    """Stand a hall's air handlers along its walls.

    Parameters
    ----------
    layout
        The layout with its cabinets, columns, doors and what else stands on its floor.
    heat_kw
        The heat left to the room's air.
    item
        The unit, from ``capacity``.
    each_kw
        What one is counted on for.
    spare
        How many can be out of service.
    way_mm
        The clear way kept in front of each.

    Returns
    -------
    AirHandlers
        The units, spread along the walls: as far from each other as the places let them.
    """
    need = handlers_needed(heat_kw, each_kw, 0)
    want = need + spare if need else 0
    wide, _, deep = item.size_mm()
    open_ = _open_places(layout, wide, deep, way_mm) if want else []
    units: list[Box] = []
    while open_ and len(units) < want:
        units.append(open_[0] if not units else max(open_, key=lambda b: (
            round(min(_apart(b, u) for u in units)), -b[0], -b[1])))  # fmt: skip
        open_ = [b for b in open_ if not boxes_overlap(b, units[-1])]
        # spread out only while enough places are left for the rest
        if _most(open_) < want - len(units):
            units = _packed(_open_places(layout, wide, deep, way_mm))[:want]
            break
    units.sort(key=lambda b: (b[1], b[0]))
    gear = tuple(Gear(f"Air handler {n}", item, "", "", 0, b, 0.0) for n, b in enumerate(units, 1))
    return AirHandlers(round(heat_kw, 1), each_kw, need, spare if need else 0, item, gear)


def _apart(a: Box, b: Box) -> float:
    return math.dist(((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))


def _packed(places: Sequence[Box]) -> list[Box]:
    """Places that don't overlap, taken in their order along the walls."""
    out: list[Box] = []
    for b in places:
        if not any(boxes_overlap(b, o) for o in out):
            out.append(b)
    return out


def _most(places: Sequence[Box]) -> int:
    return len(_packed(places))


def _open_places(layout: Layout, wide: float, deep: float, way: float) -> list[Box]:
    """Every place against a wall for a unit that is clear, in order round the room."""
    outline = layout.floor.outline
    shut = [p.box_mm for p in layout.racks]
    shut += _corridors(layout)
    for o in layout.floor.keepouts:
        if o.kind == "door":
            shut.append(_at_door(bounding_box(o.outline)))
        elif o.on_floor:
            shut.append(bounding_box(o.outline))
    out = []
    for a, b in pairwise([*outline, outline[0]]):
        if a[0] != b[0] and a[1] != b[1]:
            continue  # a slanted wall
        k = 0 if a[1] == b[1] else 1
        lo, hi = sorted((a[k], b[k]))
        for n in range(int((hi - lo - wide) // _STEP_MM) + 1) if hi - lo >= wide else ():
            at = lo + n * _STEP_MM
            for side in (1, -1):
                reach = sorted((a[1 - k], a[1 - k] + side * (deep + way)))
                clear = _box(k, at, at + wide, *reach)
                if not box_inside(clear, outline):
                    continue
                if not any(boxes_overlap(clear, s) for s in shut):
                    out.append(_box(k, at, at + wide,
                                    *sorted((a[1 - k], a[1 - k] + side * deep))))  # fmt: skip
    return out


def _box(k: int, a: float, b: float, c: float, d: float) -> Box:
    return (a, c, b, d) if k == 0 else (c, a, d, b)


def _at_door(b: Box) -> Box:
    """A door with the floor inside and beside it that stays clear."""
    k = 0 if b[2] - b[0] >= b[3] - b[1] else 1  # the wall it is in runs this way
    return _box(k, b[k] - _BESIDE_MM, b[k + 2] + _BESIDE_MM,
                b[1 - k] - _DOOR_DEEP_MM, b[3 - k] + _DOOR_DEEP_MM)  # fmt: skip


def _corridors(layout: Layout) -> list[Box]:
    """The main corridors between the rows' ends, on to the walls."""
    rows: dict[str, list[Box]] = {}
    along = 0
    for p in layout.racks:
        if p.group:
            rows.setdefault(p.group.name, []).append(p.box_mm)
            along = 0 if p.facing in ("north", "south") else 1
    spans = sorted((min(b[along] for b in r), max(b[along + 2] for b in r)) for r in rows.values())
    if not spans:
        return []
    joined = [spans[0]]
    for a, b in spans[1:]:
        if a <= joined[-1][1]:
            joined[-1] = joined[-1][0], max(joined[-1][1], b)
        else:
            joined.append((a, b))
    x0, y0, x1, y1 = layout.floor.bounds
    c, d = (y0, y1) if along == 0 else (x0, x1)
    return [_box(along, one[1], other[0], c, d) for one, other in pairwise(joined)]
