"""Batteries: how long a string carries a load, and how many strings a runtime needs, by the
constant-power method of the IEEE battery sizing practices (#324). Factors from
``data/ups.toml``.

**Discharge tables.** A battery's runtime comes from its maker's constant-power table: the
watts each cell gives for a time to an end voltage. The library has no maker's data; give
yours as a ``DischargeTable``. The one below has example numbers only:

>>> t = DischargeTable(minutes=(5, 10, 15, 30, 60), watts_per_cell=(420, 290, 225, 140, 80),
...                    end_v_per_cell=1.75)
>>> round(t.watts_at(20), 1), round(t.minutes_at(200), 1)
(184.8, 17.8)

Between rows the table is read on log-log axes, as discharge curves are drawn; outside them
nothing is guessed.

**Runtime.** A ``Battery`` is ``strings`` of ``cells`` with a table. ``runtime_min`` works out
the watts each cell must give, through the inverter's efficiency, and reads the time off the
table; at end of life (``aged``) and in a cold room each cell must give more:

>>> b = Battery("UPS-A01 battery", cells=40, table=t, strings=1)
>>> round(runtime_min(b, 8000, efficiency=0.94), 1)
16.3
>>> round(runtime_min(b, 8000, efficiency=0.94, aged=True, temperature_c=15.6), 1)
9.7

**Sizing.** ``strings_for`` is the number of strings that carries a load for a runtime at end
of life, in the coldest room temperature, with a design margin: the aging factor 1.25 (a
battery is replaced at 80 % of its capacity), the temperature correction, and 10 %:

>>> strings_for(8000, 15, cells=40, table=t, efficiency=0.94, temperature_c=18.3)
2

``energy_runtime_min`` is a rough check from a battery's energy alone, for when no table is to
hand: it ignores the rate effects that make a fast discharge give less.

>>> energy_runtime_min(4800, 8000, efficiency=0.94)
33.8

The aging factor, design margin and temperature corrections (vented lead-acid at 1.215
specific gravity) are as a public restatement of IEEE practice gives them; VRLA and lithium-ion
cells need their maker's own (needs validation).
"""

import math
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from .._compat import keywords
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt, round_up

__all__ = ["BatteryError", "DischargeTable", "Battery", "temperature_factor", "aging_factor",
           "design_margin", "runtime_min", "strings_for", "energy_runtime_min"]  # fmt: skip


class BatteryError(ICTDesignError):
    """A battery, table or load the inputs cannot describe."""


@cache
def _factors() -> dict[str, dict]:
    return by_slug("ups", "factor")


def aging_factor() -> float:
    """1.25: a battery still carries its load at 80 % of its rated capacity."""
    return float(_factors()["aging"]["value"])


def design_margin() -> float:
    """1.10: a margin for load growth and for cells that age unevenly."""
    return float(_factors()["design-margin"]["value"])


def temperature_factor(temperature_c: float) -> float:
    """The capacity correction for the electrolyte at ``temperature_c``: more than 1 below
    25 °C, and 1 above it (no credit for a warm room). Vented lead-acid values.

    Parameters
    ----------
    temperature_c
        The electrolyte's temperature.

    Returns
    -------
    float
        The factor.

    Raises
    ------
    BatteryError
        The temperature is under the table's coldest.
    """
    row = _factors()["temperature"]
    temps, values = row["temperature_c"], row["value"]
    if temperature_c >= temps[-1]:
        return 1.0
    if temperature_c < temps[0]:
        raise BatteryError(f"No temperature correction below {temps[0]:g} °C; use the "
                           "maker's.")  # fmt: skip
    for (t0, v0), (t1, v1) in pairwise(zip(temps, values, strict=True)):
        if t0 <= temperature_c <= t1:
            return v0 + (v1 - v0) * (temperature_c - t0) / (t1 - t0)
    raise AssertionError("the temperature table is sorted")


@dataclass(frozen=True, slots=True)
class DischargeTable:
    """A maker's constant-power discharge table: watts per cell for each time, in minutes, to
    ``end_v_per_cell``. Times rise and watts fall."""

    minutes: tuple[float, ...]
    watts_per_cell: tuple[float, ...]
    end_v_per_cell: float

    def __post_init__(self):
        if len(self.minutes) != len(self.watts_per_cell) or len(self.minutes) < 2:
            raise BatteryError("A table needs two or more rows, a time and watts in each.")
        pairs = list(zip(self.minutes, self.watts_per_cell, strict=True))
        if any(m <= 0 or w <= 0 for m, w in pairs):
            raise BatteryError("Times and watts are more than 0.")
        rising = all(a < b for a, b in zip(self.minutes, self.minutes[1:], strict=False))
        falling = all(a > b for a, b in zip(self.watts_per_cell, self.watts_per_cell[1:],
                                            strict=False))  # fmt: skip
        if not (rising and falling):
            raise BatteryError("A table's times rise and its watts fall, row by row.")

    def _between(self, xs, ys, x):
        for x0, x1, y0, y1 in zip(xs, xs[1:], ys, ys[1:], strict=False):
            lo, hi = sorted((x0, x1))
            if lo <= x <= hi:
                f = (math.log(x) - math.log(x0)) / (math.log(x1) - math.log(x0))
                return math.exp(math.log(y0) + f * (math.log(y1) - math.log(y0)))
        return None

    def watts_at(self, minutes: float) -> float:
        """The watts per cell for ``minutes``, read off the table."""
        found = self._between(self.minutes, self.watts_per_cell, minutes)
        if found is None:
            raise BatteryError(f"{minutes:g} min is outside the table ({self.minutes[0]:g} to "
                               f"{self.minutes[-1]:g} min).")  # fmt: skip
        return found

    def minutes_at(self, watts_per_cell: float) -> float:
        """How long a cell gives ``watts_per_cell``, read off the table."""
        found = self._between(self.watts_per_cell, self.minutes, watts_per_cell)
        if found is None:
            raise BatteryError(
                f"{fmt(watts_per_cell, 'per_cell_w')} per cell is outside the table "
                f"({self.watts_per_cell[-1]:g} to {self.watts_per_cell[0]:g} W)."
            )
        return found


@dataclass(frozen=True, slots=True)
class Battery:
    """``strings`` in parallel, each of ``cells`` in series, discharged per ``table``."""

    name: str
    cells: int
    table: DischargeTable
    strings: int = 1

    def __post_init__(self):
        if self.cells < 1 or self.strings < 1:
            raise BatteryError(f"{self.name}: give at least one cell and one string.")


def _per_cell_w(load_w: float, cells: int, strings: int, efficiency: float) -> float:
    if load_w <= 0:
        raise BatteryError("A load must be more than 0 W.")
    if not 0 < efficiency <= 1:
        raise BatteryError("Efficiency is between 0 and 1.")
    return load_w / efficiency / cells / strings


@keywords("efficiency", "temperature_c", "aged")
def runtime_min(b: Battery, load_w: float, *, efficiency: float = 1.0, temperature_c: float = 25.0,
                aged: bool = False) -> float:  # fmt: skip
    """How long ``b`` carries ``load_w`` through an inverter of ``efficiency``: new by
    default, or at end of life (``aged``), at ``temperature_c``.

    Parameters
    ----------
    b
        The battery.
    load_w
        The load, at the inverter's output.
    efficiency
        The inverter's efficiency.
    temperature_c
        The electrolyte's temperature.
    aged
        Whether to take the battery at end of life.

    Returns
    -------
    float
        The runtime, in minutes.
    """
    w = _per_cell_w(load_w, b.cells, b.strings, efficiency)
    w *= temperature_factor(temperature_c) * (aging_factor() if aged else 1.0)
    return b.table.minutes_at(w)


@keywords("efficiency", "temperature_c", "aging", "margin")
def strings_for(load_w: float, runtime_min: float, cells: int, table: DischargeTable,
                *, efficiency: float = 1.0, temperature_c: float = 25.0,
                aging: bool = True, margin: bool = True) -> int:  # fmt: skip
    """The strings of ``cells`` that carry ``load_w`` for ``runtime_min``: with the aging
    factor, the temperature correction for the coldest ``temperature_c`` and the design margin
    unless they are turned off.

    Parameters
    ----------
    load_w
        The load, at the inverter's output.
    runtime_min
        The runtime needed.
    cells
        The cells in each string.
    table
        The cell's discharge table.
    efficiency
        The inverter's efficiency.
    temperature_c
        The coldest electrolyte temperature.
    aging
        Whether to apply the aging factor.
    margin
        Whether to apply the design margin.

    Returns
    -------
    int
        How many strings.
    """
    need = _per_cell_w(load_w, cells, 1, efficiency) * temperature_factor(temperature_c)
    need *= (aging_factor() if aging else 1.0) * (design_margin() if margin else 1.0)
    return round_up(need / table.watts_at(runtime_min))


@keywords("efficiency", "usable_fraction")
def energy_runtime_min(energy_wh: float, load_w: float, *, efficiency: float = 1.0,
                       usable_fraction: float = 1.0) -> float:  # fmt: skip
    """A rough runtime from a battery's energy: ``energy_wh × usable_fraction × efficiency /
    load_w``, in minutes. It ignores rate effects, so it overstates short runtimes: use a
    discharge table to size a battery.

    Parameters
    ----------
    energy_wh
        The battery's energy.
    load_w
        The load.
    efficiency
        The inverter's efficiency.
    usable_fraction
        The share of the energy that can be used.

    Returns
    -------
    float
        The runtime, in minutes.
    """
    if energy_wh <= 0 or not 0 < usable_fraction <= 1:
        raise BatteryError("Give an energy above 0 Wh and a usable fraction from 0 to 1.")
    return round(energy_wh * usable_fraction / _per_cell_w(load_w, 1, 1, efficiency) * 60, 1)
