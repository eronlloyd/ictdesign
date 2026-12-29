"""Standby generator sizing: what a generator set carries, its hardest starting step, and how
long its fuel lasts (#946).

Every rating is the maker's, given by the caller: nothing here is a standard value. A
``Generator`` has its standby rating in kW and kVA, the largest step of load it can start
within the voltage dip the design allows (``step_kva``), its fuel curve and its tank. A
``GeneratorLoad`` has its running watts and power factor, what it draws while starting, and the
``step`` it starts in: loads of one step start together, and a later step starts when the
earlier ones run.

>>> g = Generator("G-1", kw=20, kva=25, step_kva=40, fuel_l_per_h=((0.5, 3.4), (1.0, 5.8)),
...               tank_l=200)
>>> loads = [GeneratorLoad("Lights", 200),
...          GeneratorLoad("UPS-A", 1500, power_factor=0.95),
...          GeneratorLoad("AC-1", 3500, power_factor=0.85, starting_va=16000, step=2)]
>>> r = calculate(g, loads, runtime_target_h=24)
>>> r.running_w, r.running_va, r.load_pct, r.hardest_step, r.step_va, r.passes
(5200, 5841.8, 26.0, 2, 16000, True)
>>> r.fuel_l_per_h, r.runtime_h
(3.4, 58.8)

A UPS takes back what its battery gave while the generator started or the site ran without it.
``recharge_w`` is that extra load:

>>> recharge_w(5000, hours=8, efficiency=0.85)
735.3
"""

import math
from dataclasses import dataclass
from itertools import groupby, pairwise

from .._compat import renamed_function
from ..errors import ICTDesignError
from ..precision import at_least, within
from ..problems import Problem

__all__ = ["GeneratorError", "Generator", "GeneratorLoad", "GeneratorResult", "calculate", "check",
           "recharge_w"]  # fmt: skip


class GeneratorError(ICTDesignError):
    """A generator or load the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class Generator:
    """A generator set, by its maker's figures: its standby rating (``kw`` and ``kva``), the
    largest step it starts within the allowed voltage dip (``step_kva``), its fuel curve as
    (load fraction, liters per hour) points, its usable fuel (``tank_l``) and the least load it
    should run at (``min_load_pct``).

    ``derating`` is the share of the rating left at the site's altitude and temperature, from the
    maker's tables."""

    name: str
    kw: float
    kva: float
    step_kva: float | None = None
    fuel_l_per_h: tuple[tuple[float, float], ...] = ()
    tank_l: float = 0.0
    derating: float = 1.0
    min_load_pct: float = 0.0

    def __post_init__(self):
        if self.kw <= 0 or self.kva < self.kw:
            raise GeneratorError(f"{self.name}: its kW is above 0 and its kVA at least that.")
        if not 0 < self.derating <= 1:
            raise GeneratorError(f"{self.name}: derating is the share of the rating left, "
                                 "above 0 and at most 1.")  # fmt: skip
        if self.step_kva is not None and self.step_kva <= 0:
            raise GeneratorError(f"{self.name}: its starting step is above 0 kVA.")
        if self.tank_l < 0 or not 0 <= self.min_load_pct < 100:
            raise GeneratorError(f"{self.name}: its tank is not negative and its least load is "
                                 "from 0 to under 100 %.")  # fmt: skip
        fractions = [f for f, _ in self.fuel_l_per_h]
        if fractions != sorted(set(fractions)) or any(
            f <= 0 or rate <= 0 for f, rate in self.fuel_l_per_h
        ):
            raise GeneratorError(f"{self.name}: give the fuel curve as (load fraction, L/h) "
                                 "points above 0, load rising.")  # fmt: skip

    @property
    def site_kw(self) -> float:
        """The rating left at the site, in kW."""
        return self.kw * self.derating

    @property
    def site_kva(self) -> float:
        """The rating left at the site, in kVA."""
        return self.kva * self.derating

    def fuel_at(self, fraction: float) -> float | None:
        """The fuel it burns at ``fraction`` of its rating, in L/h, read straight between the
        curve's points. Under the first point the first rate holds, which overstates the fuel;
        past the last, or with no curve, None.

        Parameters
        ----------
        fraction
            The load over the rated kW.

        Returns
        -------
        float or None
            Liters per hour.
        """
        curve = self.fuel_l_per_h
        if not curve or not within(fraction, curve[-1][0]):
            return None
        if fraction <= curve[0][0]:
            return curve[0][1]
        for (f0, r0), (f1, r1) in pairwise(curve):
            if fraction <= f1:
                return r0 + (r1 - r0) * (fraction - f0) / (f1 - f0)
        return curve[-1][1]


@dataclass(frozen=True, slots=True)
class GeneratorLoad:
    """A load on the generator: its ``running_w`` and power factor, the apparent power it draws
    while starting (``starting_va``, its running VA when None) and the step it starts in."""

    name: str
    running_w: float
    power_factor: float = 1.0
    starting_va: float | None = None
    step: int = 1

    def __post_init__(self):
        if self.running_w < 0 or not 0 < self.power_factor <= 1:
            raise GeneratorError(f"{self.name}: its watts are not negative and its power "
                                 "factor is above 0 and at most 1.")  # fmt: skip
        if self.starting_va is not None and not at_least(self.starting_va, self.running_va):
            raise GeneratorError(f"{self.name}: it starts at {self.starting_va:g} VA, under the "
                                 f"{self.running_va:g} VA it runs at.")  # fmt: skip

    @property
    def running_va(self) -> float:
        """What it draws running, in VA."""
        return self.running_w / self.power_factor

    @property
    def start_va(self) -> float:
        """What it draws starting, in VA."""
        return self.running_va if self.starting_va is None else self.starting_va


@dataclass(frozen=True, slots=True)
class GeneratorResult:
    """A generator against its loads."""

    generator: Generator
    running_w: float
    running_va: float
    load_pct: float  # of the kW left at the site
    hardest_step: int | None
    step_va: float  # what the hardest step draws while starting
    fuel_l_per_h: float | None
    runtime_h: float | None
    problems: tuple[Problem, ...]

    @property
    def passes(self) -> bool:
        """Whether no problem is an error."""
        return not any(p.is_error for p in self.problems)


def calculate(
    g: Generator, loads: list[GeneratorLoad], *, runtime_target_h: float | None = None
) -> GeneratorResult:
    """``g`` against ``loads``: the running load in kW and kVA, the hardest starting step and
    the time its fuel lasts at that load.

    Starting loads are summed as plain VA, which is never too low. Without the maker's
    ``step_kva``, each step's starting VA and what already runs must stay inside the kVA
    rating, a stricter test than most sets need.

    Parameters
    ----------
    g
        The generator.
    loads
        What it carries.
    runtime_target_h
        How long its own fuel must last.

    Returns
    -------
    GeneratorResult
        The result, with its problems.
    """
    running_w = sum(x.running_w for x in loads)
    # real and reactive power add separately; every load is taken as lagging
    reactive = sum(math.sqrt(max(x.running_va**2 - x.running_w**2, 0.0)) for x in loads)
    running_va = math.hypot(running_w, reactive)
    problems = []
    if not within(running_w, g.site_kw * 1000):
        problems.append(Problem("overload", f"{g.name} carries {running_w / 1000:.1f} kW and is "
                                f"rated {g.site_kw:g} kW at the site: choose a larger set.",
                                (g.name,)))  # fmt: skip
    if not within(running_va, g.site_kva * 1000):
        problems.append(Problem("overload", f"{g.name} carries {running_va / 1000:.1f} kVA and "
                                f"is rated {g.site_kva:g} kVA at the site: choose a larger set.",
                                (g.name,)))  # fmt: skip
    hardest, step_va, before = None, 0.0, 0.0
    for step, group in groupby(sorted(loads, key=lambda x: x.step), key=lambda x: x.step):
        members = list(group)
        va = sum(x.start_va for x in members)
        names = ", ".join(x.name for x in members)
        refs = tuple(x.name for x in members)
        if va > step_va:
            hardest, step_va = step, va
        if g.step_kva is not None and not within(va, g.step_kva * 1000):
            problems.append(Problem("start", f"Step {step} ({names}) starts at {va / 1000:.1f} "
                                    f"kVA; {g.name} takes {g.step_kva:g} kVA in one step: "
                                    "start them apart, or soft-start the largest.",
                                    refs))  # fmt: skip
        elif g.step_kva is None and not within(before + va, g.site_kva * 1000):
            problems.append(Problem("start", f"Step {step} ({names}) reaches "
                                    f"{(before + va) / 1000:.1f} kVA with what already runs, "
                                    f"over {g.name}'s {g.site_kva:g} kVA: give the maker's "
                                    "step_kva, or start them apart.", refs))  # fmt: skip
        before += sum(x.running_va for x in members)
    load_pct = 100 * running_w / (g.site_kw * 1000)
    if loads and not at_least(load_pct, g.min_load_pct):
        problems.append(Problem("low-load", f"{g.name} runs at {load_pct:.0f} % load, under the "
                                f"{g.min_load_pct:g} % its maker asks for: choose a smaller set "
                                "or plan load bank runs.", (g.name,), "warning"))  # fmt: skip
    fuel = g.fuel_at(running_w / (g.kw * 1000)) if loads else None
    runtime = g.tank_l / fuel if fuel and g.tank_l else None
    if runtime_target_h is not None:
        if fuel is None or runtime is None:
            problems.append(Problem("fuel", f"{g.name} needs a tank and a fuel curve that covers "
                                    "its load to show its runtime.", (g.name,)))  # fmt: skip
        elif not at_least(runtime, runtime_target_h):
            problems.append(Problem("fuel", f"{g.name}'s {g.tank_l:g} L last {runtime:.1f} h; "
                                    f"the design needs {runtime_target_h:g} h: a tank of at "
                                    f"least {fuel * runtime_target_h:.0f} L.",
                                    (g.name,)))  # fmt: skip
    return GeneratorResult(g, round(running_w, 1), round(running_va, 1), round(load_pct, 1),
                           hardest, round(step_va, 1), None if fuel is None else round(fuel, 2),
                           None if runtime is None else round(runtime, 1),
                           tuple(problems))  # fmt: skip


check = renamed_function("check", calculate)  # the old name, until 0.8


def recharge_w(battery_wh: float, *, hours: float, efficiency: float) -> float:
    """The load of putting ``battery_wh`` back into a battery in ``hours``.

    Parameters
    ----------
    battery_wh
        The energy the battery gave.
    hours
        The time to give it back in.
    efficiency
        The share of the power taken that the battery keeps and can give again.

    Returns
    -------
    float
        Watts at the charger's input, taken as even over the time.
    """
    if battery_wh < 0 or hours <= 0 or not 0 < efficiency <= 1:
        raise GeneratorError("Give an energy that is not negative, hours above 0 and an "
                             "efficiency above 0 and at most 1.")  # fmt: skip
    return round(battery_wh / hours / efficiency, 1)
