"""The average light level in a room from its fixtures, by the lumen method (#946).

The lumen method spreads the light of every fixture over the room: fixtures times the lumens
of each, times the share that reaches the work plane (the coefficient of utilization, from the
fixture's data sheet for the room's shape and finishes) and the share left as lamps age and
dirt gathers (the light loss factor), over the area. It gives an average for a plain room with
an even layout; aisles between cabinets need a point-by-point study.

>>> f = Fixture("LED strip, 1200 mm", light_lm=4000, input_w=30)
>>> average_lux(f, 4, area_m2=19.4, utilization_factor=0.65, loss_factor=0.8)
428.9
>>> fixtures_for(500, f, area_m2=19.4, utilization_factor=0.65, loss_factor=0.8)
5
>>> room_index(5.8, 3.35, mounting_m=1.7)
1.25

``grid`` sets them out evenly, half a space from the walls:

>>> grid(5800, 3350, columns=2, rows=1)
((1450.0, 1675.0), (4350.0, 1675.0))
"""

import math
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..precision import EPS

__all__ = ["LightLevelError", "Fixture", "average_lux", "fixtures_for", "room_index",
           "grid"]  # fmt: skip


class LightLevelError(ICTDesignError):
    """A fixture or room the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class Fixture:
    """A light fixture: the lumens it gives and the watts it takes, from its data sheet."""

    name: str
    light_lm: float
    input_w: float

    def __post_init__(self):
        if self.light_lm <= 0 or self.input_w <= 0:
            raise LightLevelError(f"{self.name}: its lumens and watts are above 0.")


def _share(utilization_factor: float, loss_factor: float, area_m2: float) -> float:
    if not 0 < utilization_factor <= 1.2 or not 0 < loss_factor <= 1 or area_m2 <= 0:
        raise LightLevelError("Utilization is above 0 and at most 1.2, the loss factor above 0 "
                              "and at most 1, and the area above 0.")  # fmt: skip
    return utilization_factor * loss_factor / area_m2


def average_lux(fixture: Fixture, count: int, *, area_m2: float, utilization_factor: float,
                loss_factor: float) -> float:  # fmt: skip
    """The average light level on the work plane.

    Parameters
    ----------
    fixture
        The fixture.
    count
        How many of them.
    area_m2
        The room's floor area.
    utilization_factor
        The share of the light that reaches the work plane.
    loss_factor
        The share of the light left at the end of a maintenance period.

    Returns
    -------
    float
        Lux.
    """
    if count < 0:
        raise LightLevelError("The number of fixtures is not negative.")
    return round(count * fixture.light_lm * _share(utilization_factor, loss_factor, area_m2), 1)


def fixtures_for(target_lux: float, fixture: Fixture, *, area_m2: float, utilization_factor: float,
                 loss_factor: float) -> int:  # fmt: skip
    """The fewest fixtures that give an average of ``target_lux``.

    Parameters
    ----------
    target_lux
        The light level the design needs, from its own standard.
    fixture
        The fixture.
    area_m2
        The room's floor area.
    utilization_factor
        The share of the light that reaches the work plane.
    loss_factor
        The share of the light left at the end of a maintenance period.

    Returns
    -------
    int
        The number of fixtures.
    """
    if target_lux <= 0:
        raise LightLevelError("The target light level is above 0 lux.")
    each_lux = fixture.light_lm * _share(utilization_factor, loss_factor, area_m2)
    return math.ceil(target_lux / each_lux - EPS)


def room_index(length_m: float, width_m: float, *, mounting_m: float) -> float:
    """The room index a fixture's utilization table is read by: its area over its half
    perimeter times the height of the fixtures above the work plane.

    Parameters
    ----------
    length_m
        The room's length.
    width_m
        The room's width.
    mounting_m
        The height of the fixtures above the work plane.

    Returns
    -------
    float
        The room index.
    """
    if min(length_m, width_m, mounting_m) <= 0:
        raise LightLevelError("The room's sizes and the mounting height are above 0.")
    return round(length_m * width_m / (mounting_m * (length_m + width_m)), 2)


def grid(length_mm: float, width_mm: float, *, columns: int, rows: int
         ) -> tuple[tuple[float, float], ...]:  # fmt: skip
    """Centers of an even grid of fixtures, from the room's corner, each row in turn.

    Parameters
    ----------
    length_mm
        The room's length, along x.
    width_mm
        The room's width, along y.
    columns
        Fixtures along the length.
    rows
        Fixtures along the width.

    Returns
    -------
    tuple[tuple[float, float], ...]
        Each fixture's (x, y), in mm.
    """
    if min(length_mm, width_mm) <= 0 or min(columns, rows) < 1:
        raise LightLevelError("The room's sizes are above 0 and the grid is at least 1 by 1.")
    return tuple((length_mm * (c + 0.5) / columns, width_mm * (r + 0.5) / rows)
                 for r in range(rows) for c in range(columns))  # fmt: skip
