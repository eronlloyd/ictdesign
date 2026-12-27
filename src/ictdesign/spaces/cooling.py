"""How much coolant and air a rack's heat needs (#925, steps 6 and 8). Data from
``data/cooling.toml``.

Heat is carried away as flow times density times specific heat times the temperature rise, so
the flow a rack needs is its heat over the other three:

>>> flow_lpm(120, 10)
172.8
>>> airflow_m3_per_h(10, 12)
2485

A liquid cooled rack still gives some of its heat to the room: the parts with no cold plate.
``split`` works out both, for a rack whose cold plates take ``liquid_fraction`` of the heat:

>>> s = split(120, 0.85)
>>> s.liquid_kw, s.air_kw, s.flow_lpm, s.room_air_enough
(102.0, 18.0, 146.9, False)

The last value says whether what is left is within what a contained aisle cools by air. It
isn't here: 18 kW of air heat is itself more than most rooms are built for.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import within

__all__ = ["CoolingError", "Fluid", "Split", "fluid", "limit", "flow_lpm", "airflow_m3_per_h",
           "split"]  # fmt: skip


class CoolingError(ICTDesignError):
    """A heat load, rise or fluid that can't be worked with."""


@dataclass(frozen=True, slots=True)
class Fluid:
    """What carries the heat: its density and specific heat."""

    slug: str
    name: str
    density_kg_per_m3: float
    cp_kj_per_kg_c: float
    source: str = ""


@dataclass(frozen=True, slots=True)
class Split:
    """A rack's heat shared between its liquid loop and the room's air."""

    heat_kw: float
    liquid_kw: float
    air_kw: float
    flow_lpm: float
    airflow_m3_per_h: float
    room_air_enough: bool


@cache
def _fluids() -> dict[str, Fluid]:
    return {k: Fluid(**r) for k, r in by_slug("cooling", "fluid").items()}


def fluid(slug: str) -> Fluid:
    """``"water"`` or ``"air"``.

    Raises
    ------
    CoolingError
        There is no such fluid: make a ``Fluid`` from its maker's values.
    """
    found = _fluids().get(slug)
    if found is None:
        raise CoolingError(f"No fluid {slug!r} (use {', '.join(_fluids())}, or make a Fluid).")
    return found


def limit(slug: str) -> float:
    """A planning number of ``data/cooling.toml``.

    >>> limit("intake-high-c")
    27
    """
    return by_slug("cooling", "limit")[slug]["value"]


def _flow_m3_per_s(heat_kw: float, rise_c: float, by: Fluid) -> float:
    if heat_kw < 0 or rise_c <= 0:
        raise CoolingError("Give heat of 0 kW or more and a temperature rise above 0 °C.")
    return heat_kw / (by.density_kg_per_m3 * by.cp_kj_per_kg_c * rise_c)


def flow_lpm(heat_kw: float, rise_c: float, by: Fluid | None = None) -> float:
    """The liquid flow that carries ``heat_kw`` at a rise of ``rise_c`` from supply to return.

    Parameters
    ----------
    heat_kw
        The heat the loop takes.
    rise_c
        How much warmer the return is than the supply.
    by
        The coolant; water by default.

    Returns
    -------
    float
        The flow, in liters per minute.

    Raises
    ------
    CoolingError
        The heat is negative or the rise isn't above 0.
    """
    return round(_flow_m3_per_s(heat_kw, rise_c, by or fluid("water")) * 60_000, 1)


def airflow_m3_per_h(heat_kw: float, rise_c: float) -> int:
    """The airflow that carries ``heat_kw`` at a rise of ``rise_c`` from intake to exhaust, at
    sea level.

    Raises
    ------
    CoolingError
        The heat is negative or the rise isn't above 0.
    """
    return round(_flow_m3_per_s(heat_kw, rise_c, fluid("air")) * 3600)


def split(heat_kw: float, liquid_fraction: float, *, liquid_rise_c: float = 10.0,
          air_rise_c: float = 12.0) -> Split:  # fmt: skip
    """A rack's heat shared between liquid and air.

    Parameters
    ----------
    heat_kw
        The rack's heat, which is its electrical power.
    liquid_fraction
        The share its cold plates take, 0 to 1, from the maker's data.
    liquid_rise_c, air_rise_c
        The temperature rise through each.

    Returns
    -------
    Split
        Each share and the flow it needs.

    Raises
    ------
    CoolingError
        The share isn't from 0 to 1, or a heat or rise is out of range.
    """
    if not 0 <= liquid_fraction <= 1:
        raise CoolingError("The liquid share is from 0 to 1.")
    liquid = heat_kw * liquid_fraction
    air = heat_kw - liquid
    return Split(heat_kw, round(liquid, 2), round(air, 2), flow_lpm(liquid, liquid_rise_c),
                 airflow_m3_per_h(air, air_rise_c),
                 within(air, limit("air-cooled-rack-kw")))  # fmt: skip
