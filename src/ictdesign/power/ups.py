"""UPS sizing, rack scale and up: the load a UPS carries, its modules and redundancy, the power
it draws and the heat it leaves, and how long its battery holds (#324). Modes from
``data/ups.toml``; batteries from ``power.batteries``.

**A UPS.** A ``Ups`` is ``modules`` power modules of ``module_kw`` and ``module_kva`` each,
under a redundancy (the names ``spaces.capacity`` uses: N, N+1, N+2, 2N, 2N+1), in a mode
(passive standby, line interactive, double conversion, or eco). A rack UPS is one module.
Its efficiency is the maker's curve, load fraction against efficiency:

>>> u = Ups("UPS-A01", module_kw=10, module_kva=10, mode="double-conversion",
...         efficiency=((0.25, 0.92), (0.5, 0.945), (0.75, 0.95), (1.0, 0.95)))
>>> u.iec_class, u.usable_modules, u.capacity_kw
('VFI', 1, 10)

**Loads.** ``calculate()`` takes the loads in watts, or the library's results that know their
draw: a ``spaces.racks.Rack`` (its planned draw), a PoE ``power.poe.BudgetResult`` (the
switch's AC input) or a ``power.circuits.CircuitResult`` (its load). It gives the load in W
and VA, the share of the usable capacity, the power drawn and the heat left in the room:

>>> r = calculate(u, [6000, 1500])
>>> r.load_w, round(r.load_va), r.utilization_pct, r.efficiency, r.input_w, r.heat_btu_per_h
(7500.0, 7895, 75.0, 0.95, 7894.74, 1346.9)

**Redundancy.** With N+1 or 2N, the usable capacity is what is left with the spares out, and
``failed_module_pct`` is how hard each module works when one has failed:

>>> n1 = Ups("UPS-1", module_kw=50, module_kva=50, modules=4, redundancy="N+1",
...          efficiency=((0.5, 0.96), (1.0, 0.96)))
>>> rr = calculate(n1, [140_000])
>>> n1.capacity_kw, rr.module_pct, rr.failed_module_pct, rr.passes
(150, 70.0, 93.3, True)
>>> calculate(n1, [160_000]).failures[0]
'UPS-1 carries 160 kW; with N+1 its usable capacity is 150 kW (3 of 4 modules of 50 kW).'

**Runtime.** With a ``battery``, ``check`` reads its runtime off the maker's table, new and
at end of life, and checks it against ``runtime_target_min``:

>>> from ictdesign.power.batteries import Battery, DischargeTable
>>> t = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
>>> ub = Ups("UPS-A01", 10, 10, battery=Battery("BAT-A01", cells=40, table=t, strings=2),
...          efficiency=((0.5, 0.945), (1.0, 0.95)))
>>> rb = calculate(ub, [7500], runtime_target_min=15)
>>> round(rb.runtime_min, 1), round(rb.runtime_aged_min, 1), rb.passes
(46.1, 35.0, True)

The mode names and their IEC 62040-3 classes are as a maker's white paper gives them; the
efficiency curve and the battery's table are the maker's (needs validation).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING

from .._compat import renamed_function
from ..copper.poe import DEFAULT_POWER_FACTOR
from ..data import rows
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, at_least, fmt, within
from ..spaces.capacity import REDUNDANCY
from .batteries import Battery, runtime_min

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.racks import Rack
    from .circuits import CircuitResult
    from .poe import BudgetResult


__all__ = ["UpsError", "Mode", "mode", "modes", "Ups", "UpsResult", "load_w", "calculate", "check",
           "W_TO_BTU_PER_H"]  # fmt: skip

W_TO_BTU_PER_H = 3.412142


class UpsError(ICTDesignError):
    """A UPS or load the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class Mode:
    """A UPS design and its IEC 62040-3 input dependency class."""

    slug: str
    name: str
    iec_class: str
    static_bypass: bool
    source: str


@cache
def _modes() -> dict[str, Mode]:
    return {r["slug"]: Mode(**r) for r in rows("ups", "mode")}


def modes() -> list[Mode]:
    """Every UPS operating mode in ``data/ups.toml``, in table order."""
    return list(_modes().values())


def mode(name: str) -> Mode:
    """A mode by slug: ``"standby"``, ``"line-interactive"``, ``"double-conversion"``,
    ``"eco"``.

    Parameters
    ----------
    name
        The mode's slug.

    Returns
    -------
    Mode
        The mode.
    """
    found = _modes().get(name.strip().lower())
    if found is None:
        raise UpsError(f"“{name}” is not a UPS mode (use {', '.join(_modes())}).")
    return found


def _usable(modules: int, redundancy: str) -> int:
    return {"N": modules, "N+1": modules - 1, "N+2": modules - 2, "2N": modules // 2,
            "2N+1": (modules - 1) // 2}[redundancy]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Ups:
    """A UPS of ``modules`` power modules, its redundancy and mode, the maker's efficiency
    curve (load fraction of the installed modules, efficiency), and its battery."""

    name: str
    module_kw: float
    module_kva: float
    modules: int = 1
    redundancy: str = "N"
    mode: str = "double-conversion"
    efficiency: tuple[tuple[float, float], ...] | None = None
    battery: Battery | None = None

    def __post_init__(self):
        if self.redundancy not in REDUNDANCY:
            raise UpsError(f"{self.name}: “{self.redundancy}” is not a redundancy (use "
                           f"{', '.join(REDUNDANCY)}).")  # fmt: skip
        if self.module_kw <= 0 or self.module_kva < self.module_kw:
            raise UpsError(f"{self.name}: a module's kW is above 0 and its kVA at least that.")
        if self.modules < 1 or self.usable_modules < 1:
            raise UpsError(f"{self.name}: {self.modules} module(s) leave none usable under "
                           f"{self.redundancy}.")  # fmt: skip
        mode(self.mode)
        if self.efficiency is not None:
            pts = list(self.efficiency)
            fractions = [f for f, _ in pts]
            if not pts or fractions != sorted(fractions) or any(
                    not 0 < f <= 1.5 or not 0 < e <= 1 for f, e in pts):  # fmt: skip
                raise UpsError(f"{self.name}: give the efficiency curve as (load fraction, "
                               "efficiency) points, load rising.")  # fmt: skip

    @property
    def usable_modules(self) -> int:
        return _usable(self.modules, self.redundancy)

    @property
    def capacity_kw(self) -> float:
        """The usable capacity with the spares out."""
        return self.usable_modules * self.module_kw

    @property
    def capacity_kva(self) -> float:
        return self.usable_modules * self.module_kva

    @property
    def iec_class(self) -> str:
        return mode(self.mode).iec_class

    def efficiency_at(self, fraction: float) -> float | None:
        """The maker's efficiency at ``fraction`` of the installed modules' rating, read
        straight between points; the end points hold beyond them."""
        if self.efficiency is None:
            return None
        pts = list(self.efficiency)
        if fraction <= pts[0][0]:
            return pts[0][1]
        for (f0, e0), (f1, e1) in pairwise(pts):
            if f0 <= fraction <= f1:
                return e0 + (e1 - e0) * (fraction - f0) / (f1 - f0)
        return pts[-1][1]


def load_w(item: "float | Rack | BudgetResult | CircuitResult") -> float:
    """The watts a load stands for: a number, or a rack's planned draw, a PoE budget's AC
    input, or a circuit's load.

    Parameters
    ----------
    item
        A number, a rack report, a PoE budget or a circuit load.

    Returns
    -------
    float
        The watts.
    """
    from ..spaces.racks import Rack, rack_report
    from .circuits import CircuitResult
    from .poe import BudgetResult

    if isinstance(item, bool):
        raise UpsError("A load is watts or a result that has them.")
    if isinstance(item, int | float):
        if item < 0:
            raise UpsError("A load cannot be negative.")
        return float(item)
    if isinstance(item, Rack):
        return rack_report(item).allocated_w
    if isinstance(item, BudgetResult):
        return item.ac_input_w
    if isinstance(item, CircuitResult):
        return item.load_w
    raise UpsError(f"{type(item).__name__} is not a load (give watts, a Rack, a PoE "
                   "BudgetResult or a CircuitResult).")  # fmt: skip


@dataclass(frozen=True, slots=True)
class UpsResult:
    """A UPS against its loads."""

    ups: Ups
    load_w: float
    load_va: float
    utilization_pct: float  # of the usable capacity
    module_pct: float  # each module, all running
    failed_module_pct: float | None  # each module, one failed (None without spares)
    efficiency: float | None
    input_w: float | None
    heat_w: float | None
    runtime_min: float | None
    runtime_aged_min: float | None
    problems: tuple[str, ...]

    @property
    def heat_btu_per_h(self) -> float | None:
        return None if self.heat_w is None else round(self.heat_w * W_TO_BTU_PER_H, 1)

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def calculate(
    u: Ups,
    loads: "Iterable[float | Rack | BudgetResult | CircuitResult]",
    *,
    power_factor: float = DEFAULT_POWER_FACTOR,
    runtime_target_min: float | None = None,
    temperature_c: float = 25.0,
) -> UpsResult:
    """``u`` against ``loads`` at the loads' ``power_factor`` (a planning value: take the
    equipment's own): capacity in kW and kVA with the spares out, each module's share, the
    power drawn and heat left, and the battery's runtime new and at end of life against
    ``runtime_target_min``.

    Parameters
    ----------
    u
        The UPS.
    loads
        The loads.
    power_factor
        The loads' power factor.
    runtime_target_min
        The runtime needed.
    temperature_c
        The battery's temperature.

    Returns
    -------
    UpsResult
        The UPS's result.
    """
    if not 0 < power_factor <= 1:
        raise UpsError("A power factor is between 0 and 1.")
    total = round(sum(load_w(x) for x in loads), 2)
    va = total / power_factor
    kw = fmt(total / 1000, "load_kw")
    problems = []
    spares = f"{u.usable_modules} of {u.modules} modules of {u.module_kw:g} kW"
    if not within(total, u.capacity_kw * 1000, COINCIDENT_MM):
        problems.append(f"{u.name} carries {kw}; with {u.redundancy} its usable capacity is "
                        f"{u.capacity_kw:g} kW ({spares}).")  # fmt: skip
    if not within(va, u.capacity_kva * 1000, COINCIDENT_MM):
        problems.append(
            f"{u.name} carries {va / 1000:.2f} kVA at power factor {power_factor:g}; its "
            f"usable capacity is {u.capacity_kva:g} kVA."
        )
    installed_w = u.modules * u.module_kw * 1000
    module_pct = round(100 * total / installed_w, 1)
    failed = None
    if u.modules > 1:
        failed = round(100 * total / ((u.modules - 1) * u.module_kw * 1000), 1)
    eff = u.efficiency_at(total / installed_w)
    input_w = heat = None
    if eff is not None and total > 0:
        input_w = round(total / eff, 2)
        heat = round(input_w - total, 2)
    rt = rt_aged = None
    if u.battery is not None and total > 0:
        e = eff or 1.0
        rt = runtime_min(u.battery, total, efficiency=e, temperature_c=temperature_c)
        rt_aged = runtime_min(
            u.battery, total, efficiency=e, temperature_c=temperature_c, aged=True
        )
        if runtime_target_min is not None and not at_least(rt_aged, runtime_target_min):
            problems.append(f"{u.battery.name} holds {rt_aged:.1f} min at end of life; the "
                            f"design needs {runtime_target_min:g} min.")  # fmt: skip
    elif runtime_target_min is not None:
        problems.append(f"{u.name} has no battery to hold {runtime_target_min:g} min.")
    util = round(100 * total / (u.capacity_kw * 1000), 1)
    return UpsResult(u, total, round(va, 2), util, module_pct, failed,
                     None if eff is None else round(eff, 4), input_w, heat, rt, rt_aged,
                     tuple(problems))  # fmt: skip


check = renamed_function("check", calculate)  # the old name, until 0.8
