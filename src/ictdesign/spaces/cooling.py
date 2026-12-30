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

**Liquid to the rack** (#937). A CDU stands on the floor with the weight of its coolant, a
rear-door heat exchanger adds its depth and gap behind each rack, and each rack's branch line
from the row header is sized by its heat:

>>> c = cdu()
>>> c.footprint_mm, c.wet_kg
((1657.3, 1074.2), 3129.8)
>>> rear_door().added_depth_mm
426.72
>>> branch_line_for(120).slug, branch_line_for(40).slug
('dn50', 'dn25')
>>> try:
...     branch_line_for(250)
... except CoolingError as e:
...     print(e)
250 kW is more than a dn50 branch line carries (about 214 kW): feed the rack by two lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from ..data import by_slug
from ..errors import ICTDesignError, pick
from ..precision import within

__all__ = ["CoolingError", "Fluid", "Split", "fluid", "limit", "flow_lpm", "airflow_m3_per_h",
           "split", "Cdu", "cdu", "RearDoor", "rear_door", "BranchLine", "branch_lines",
           "branch_line_for"]  # fmt: skip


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
    return pick(by_slug("cooling", "limit"), slug, "cooling limit")["value"]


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


_IN_MM = 25.4
_LB_KG = 0.45359237


@dataclass(frozen=True, slots=True)
class Cdu:
    """A coolant distribution unit placed on the floor."""

    slug: str
    name: str
    width_in: float
    height_in: float
    depth_in: float
    wet_lb: float
    dry_lb: float
    heat_kw: float
    flow_lpm: float  # 500 US gallons a minute
    source: str = ""

    @property
    def footprint_mm(self) -> tuple[float, float]:
        """Its width and depth, in millimeters."""
        return round(self.width_in * _IN_MM, 1), round(self.depth_in * _IN_MM, 1)

    @property
    def wet_kg(self) -> float:
        """Its weight full of coolant, the one a floor carries."""
        return round(self.wet_lb * _LB_KG, 1)


@dataclass(frozen=True, slots=True)
class RearDoor:
    """A rear-door heat exchanger hung behind an IT rack."""

    slug: str
    name: str
    height_mm: float
    width_mm: float
    depth_mm: float
    gap_mm: float
    source: str = ""

    @property
    def added_depth_mm(self) -> float:
        """What it adds behind the rack: its depth and the least gap."""
        return round(self.depth_mm + self.gap_mm, 2)


@dataclass(frozen=True, slots=True)
class BranchLine:
    """A TCS branch line from the row header to one rack, and about the heat it carries."""

    slug: str
    name: str
    heat_kw: float
    flow_m_per_s: float
    rise_c: float
    source: str = ""


def _one(table: str, slug: str, what: str) -> dict:
    found = by_slug("cooling", table).get(slug)
    if found is None:
        raise CoolingError(f"No {what} {slug!r} (use {', '.join(by_slug('cooling', table))}).")
    return found


def cdu(slug: str = "deschutes-2mw") -> Cdu:
    """A CDU of ``data/cooling.toml`` by its slug.

    Raises
    ------
    CoolingError
        No CDU has that slug.
    """
    return Cdu(**_one("cdu", slug, "CDU"))


def rear_door(slug: str = "deschutes-rdhx") -> RearDoor:
    """A rear-door heat exchanger of ``data/cooling.toml`` by its slug.

    Raises
    ------
    CoolingError
        No rear door has that slug.
    """
    return RearDoor(**_one("rear_door", slug, "rear door"))


def branch_lines() -> tuple[BranchLine, ...]:
    """The branch line sizes, smallest first."""
    return tuple(sorted((BranchLine(**r) for r in by_slug("cooling", "branch_line").values()),
                        key=lambda b: b.heat_kw))  # fmt: skip


def branch_line_for(heat_kw: float) -> BranchLine:
    """The smallest branch line that carries a rack's liquid ``heat_kw`` at its typical flow
    and rise.

    Raises
    ------
    CoolingError
        The heat is negative, or more than the largest line carries.
    """
    if heat_kw < 0:
        raise CoolingError("Give heat of 0 kW or more.")
    lines = branch_lines()
    for line in lines:
        if within(heat_kw, line.heat_kw):
            return line
    top = lines[-1]
    raise CoolingError(f"{heat_kw:g} kW is more than a {top.slug} branch line carries (about "
                       f"{top.heat_kw:g} kW): feed the rack by two lines.")  # fmt: skip
