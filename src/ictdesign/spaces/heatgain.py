"""The heat a small room gains, and the cooling units that carry it away (#946).

A telecom hut or an equipment room on an outside wall is heated by its equipment and through
its walls, roof and floor. ``heat_gain`` adds them up in steady state: each ``Surface``'s area
times its U-value times the temperature across it, the air that comes in, the equipment, lights
and people. It counts sensible heat, the heat a thermometer shows, and not moisture. Steady
state has no thermal mass, so it takes every peak as falling together, which is the safe side
for a small building; a design of record is a mechanical engineer's.

A surface in the sun is hotter than the air. ``sun_air_c`` gives the outside temperature that
stands for both (the sol-air temperature of the ASHRAE *Handbook: Fundamentals*, without its
correction for the sky), for a surface's ``outside_c``:

>>> roof_c = sun_air_c(35, sun_w_per_m2=900, absorbed_fraction=0.5)
>>> roof_c
61.5
>>> surfaces = [Surface("Walls", 50, 0.4), Surface("Roof", 22, 0.25, outside_c=roof_c)]
>>> g = heat_gain(surfaces, inside_c=25, outside_c=35, equipment_w=1300, lighting_w=120)
>>> g.parts
(('Walls', 200.0), ('Roof', 200.8), ('Equipment', 1300), ('Lighting', 120))
>>> g.total_w, g.total_btu_per_h
(1820.8, 6212.8)

``check`` holds ``CoolingUnit``\\s to it, with the largest one out when the design asks for a
spare:

>>> units = [CoolingUnit("AC-1", 3500), CoolingUnit("AC-2", 3500)]
>>> check(g, units, spares=1)
[]
>>> check(g, units[:1], spares=1)[0].message
'With 1 unit out, 0 W of cooling is left for 1820.8 W of heat: add or enlarge units.'

The same sum on a cold night, with the equipment off, is negative: the heating it needs.

>>> heat_gain([Surface("Walls", 50, 0.4)], inside_c=10, outside_c=-15).total_w
-500.0
"""

from dataclasses import dataclass

from ..errors import ICTDesignError
from ..power.ups import W_TO_BTU_PER_H
from ..precision import at_least
from ..problems import Problem

__all__ = ["HeatGainError", "Surface", "HeatGain", "CoolingUnit", "sun_air_c", "heat_gain",
           "check"]  # fmt: skip

_AIR_WH_PER_M3_K = 0.335  # what a cubic meter of air holds per kelvin: 1.206 kJ at 20 °C, sea level


class HeatGainError(ICTDesignError):
    """A room, surface or cooling unit the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class Surface:
    """Part of the room's envelope: its area less its openings, its U-value and the
    temperature outside it (``outside_c``; the outdoor air's when None). A floor on the ground
    takes the ground's temperature."""

    name: str
    area_m2: float
    u_w_per_m2_k: float
    outside_c: float | None = None

    def __post_init__(self):
        if self.area_m2 <= 0 or self.u_w_per_m2_k <= 0:
            raise HeatGainError(f"{self.name}: its area and U-value are above 0.")


@dataclass(frozen=True, slots=True)
class HeatGain:
    """The heat a room gains, by part, in W; a part that loses heat is negative."""

    parts: tuple[tuple[str, float], ...]

    @property
    def total_w(self) -> float:
        """The sum of the parts, in W."""
        return round(sum(w for _, w in self.parts), 1)

    @property
    def total_btu_per_h(self) -> float:
        """The sum of the parts, in BTU/h."""
        return round(self.total_w * W_TO_BTU_PER_H, 1)


@dataclass(frozen=True, slots=True)
class CoolingUnit:
    """A cooling unit: the sensible heat it removes at the design's temperatures, from the
    maker's table, which is less than its nominal capacity."""

    name: str
    sensible_w: float

    def __post_init__(self):
        if self.sensible_w <= 0:
            raise HeatGainError(f"{self.name}: its sensible capacity is above 0 W.")


def sun_air_c(outside_c: float, *, sun_w_per_m2: float, absorbed_fraction: float,
              film_w_per_m2_k: float = 17.0) -> float:  # fmt: skip
    """The outside temperature that heats a surface as the air and the sun on it do together.

    Parameters
    ----------
    outside_c
        The outdoor air's temperature.
    sun_w_per_m2
        The sun's power on the surface.
    absorbed_fraction
        The share of it the surface takes in, from 0 to 1.
    film_w_per_m2_k
        How well the outside air carries heat from the surface; the default is the usual summer
        design value.

    Returns
    -------
    float
        Degrees Celsius.
    """
    if sun_w_per_m2 < 0 or not 0 <= absorbed_fraction <= 1 or film_w_per_m2_k <= 0:
        raise HeatGainError("The sun is not negative, the absorbed fraction is from 0 to 1 and the "
                            "film coefficient is above 0.")  # fmt: skip
    return round(outside_c + sun_w_per_m2 * absorbed_fraction / film_w_per_m2_k, 1)


def heat_gain(surfaces: list[Surface], *, inside_c: float, outside_c: float,
              equipment_w: float = 0.0, lighting_w: float = 0.0, people_w: float = 0.0,
              air_m3_h: float = 0.0) -> HeatGain:  # fmt: skip
    """The sensible heat a room gains in steady state.

    Parameters
    ----------
    surfaces
        The room's walls, roof, floor and doors.
    inside_c
        The temperature to hold.
    outside_c
        The outdoor air's temperature on the design day.
    equipment_w
        The equipment's heat: what the UPS takes in, since its losses stay in the room too.
    lighting_w
        The lights' power.
    people_w
        The sensible heat of the people in the room.
    air_m3_h
        Outdoor air that comes in, by ventilation and leaks.

    Returns
    -------
    HeatGain
        Each part's heat; parts of 0 W are left out.
    """
    if min(equipment_w, lighting_w, people_w, air_m3_h) < 0:
        raise HeatGainError("Heat from equipment, lights and people, and the air that comes "
                            "in, are not negative.")  # fmt: skip
    parts = [
        (s.name, round(s.area_m2 * s.u_w_per_m2_k
                       * ((outside_c if s.outside_c is None else s.outside_c) - inside_c), 1))
        for s in surfaces
    ]  # fmt: skip
    parts += [("Outdoor air", round(air_m3_h * _AIR_WH_PER_M3_K * (outside_c - inside_c), 1)),
              ("Equipment", equipment_w), ("Lighting", lighting_w),
              ("People", people_w)]  # fmt: skip
    return HeatGain(tuple(p for p in parts if p[1]))


def check(gain: HeatGain, units: list[CoolingUnit], *, spares: int = 0) -> list[Problem]:
    """Whether ``units`` remove ``gain`` with the ``spares`` largest of them out.

    Parameters
    ----------
    gain
        The room's heat.
    units
        Its cooling units.
    spares
        How many units may be out at once.

    Returns
    -------
    list[Problem]
        Empty when the rest carry the room.
    """
    if spares < 0:
        raise HeatGainError("The number of spare units is not negative.")
    running = sorted(units, key=lambda u: u.sensible_w)[: max(len(units) - spares, 0)]
    left_w = sum(u.sensible_w for u in running)
    if at_least(left_w, gain.total_w):
        return []
    out = f"With {spares} unit{'s' if spares > 1 else ''} out, " if spares else ""
    message = (f"{out}{left_w:g} W of cooling is left for {gain.total_w:g} W of heat: add or "
               "enlarge units.")  # fmt: skip
    return [Problem("cooling", message, tuple(u.name for u in units))]
