"""DC plants: rectifiers and a battery string feeding telecom and IT equipment at −48 V or
380 V, and whether each fused feed keeps its equipment inside the voltage window ETSI EN
300 132-2 or -3 sets (#324). Data from ``data/circuits.toml``.

**The plant.** A ``Plant`` is its rectifiers (with N+1 or N spares) and a battery string of
``cells``. Its highest voltage is the float voltage, and its lowest is the battery's end of
discharge, when the rectifiers are down and the battery has carried the load as long as it
was sized for. The default cell voltages are planning values for VRLA cells: take the
battery maker's:

>>> p = Plant("PL-1", rectifiers=4, rectifier_a=50)
>>> p.max_v, p.min_v, p.capacity_a
(54.0, 42.0, 150)
>>> w = window()
>>> w.name, w.min_v, w.max_v
('-48 V DC', 40.5, 57.0)

**Feeds.** ``feed()`` checks one fused feed from the plant, worst case: from the plant's
lowest voltage, through the fuse and the run out and back, to the equipment. The far end must
stay at or above the window's −40.5 V (or the equipment's own lowest voltage, if higher), and
the fuse must be a standard rating that carries the load as a continuous one:

>>> from ictdesign.power.conductors import conductor
>>> r = feed(p, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)])
>>> r.current_a, r.drop_v, r.end_v, r.passes
(28.57, 0.75, 41.25, True)
>>> far = feed(p, "F-14", 40, conductor("6 AWG Cu"), 40, [Load("OLT-2", 1200)])
>>> for problem in far.failures:
...     print(problem)
OLT-2 gets 38.98 V at the far end; it needs at least 40.5 V.

**The plant's load.** ``plant_check()`` adds the feeds up against the rectifiers left after
the spares, at the plant's lowest voltage, and checks the float voltage against the window's
top. It lists the feeds' own problems too:

>>> plant_check(p, [r]).load_a, plant_check(p, [r]).passes
(28.57, True)
>>> plant_check(p, [r, far]).failures
('F-14: OLT-2 gets 38.98 V at the far end; it needs at least 40.5 V.',)

**380 V DC.** The same plant at 380 V (``system="380v"``) takes a string of 168 cells, and
its feeds must leave their equipment above ETSI EN 300 132-3's 260 V:

>>> hv = Plant("HV-1", rectifiers=4, rectifier_a=30, system="380v")
>>> hv.cells, hv.max_v, hv.min_v, window("380v").min_v
(168, 378.0, 294.0, 260.0)
>>> rack = feed(hv, "H-3", 60, conductor("4 AWG Cu"), 60, [Load("Rack-3", 12000)])
>>> rack.current_a, rack.end_v, rack.passes
(40.82, 289.93, True)

A drop limit in percent (NEC 210.19's advice) is not applied to DC feeds: the window is the
test. The cell voltages are planning values, and the window comes from ETSI EN 300 132-2.
"""

from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from ..data import rows
from ..precision import fmt
from .circuits import Circuit, CircuitError, CircuitResult, Feed, Load
from .conductors import Conductor

__all__ = ["DcWindow", "window", "Plant", "feed", "PlantResult", "plant_check", "Load"]

REDUNDANCY = {"N": 0, "N+1": 1, "N+2": 2}
DEFAULT_CELLS = {"-48v": 24, "380v": 168}  # strings of 2 V cells
DEFAULT_FLOAT_V_PER_CELL = 2.25  # a planning value for VRLA float: take the maker's
DEFAULT_EOD_V_PER_CELL = 1.75  # a planning value for end of discharge: take the maker's


@dataclass(frozen=True, slots=True)
class DcWindow:
    """The voltage a DC system's equipment must work over, as magnitudes."""

    slug: str
    name: str
    nominal_v: float
    min_v: float
    max_v: float
    abnormal_max_v: float
    source: str


@cache
def _windows() -> dict[str, DcWindow]:
    return {r["slug"]: DcWindow(**r) for r in rows("circuits", "dc_window")}


def window(system: str = "-48v") -> DcWindow:
    """The voltage window of a DC system: ``"-48v"`` (ETSI EN 300 132-2) or ``"380v"`` (ETSI
    EN 300 132-3).

    Parameters
    ----------
    system
        ``-48v`` or ``380v``.

    Returns
    -------
    DcWindow
        The window.

    Raises
    ------
    CircuitError
        The system is not one of those.
    """
    found = _windows().get(system.strip().lower().replace(" ", ""))
    if found is None:
        raise CircuitError(f"“{system}” is not a DC system (use {', '.join(_windows())}).")
    return found


@dataclass(frozen=True, slots=True)
class Plant:
    """A DC plant: ``rectifiers`` of ``rectifier_a`` each, ``redundancy`` spares (N, N+1,
    N+2), and a battery string of ``cells`` with its float and end-of-discharge voltages."""

    name: str
    rectifiers: int
    rectifier_a: float
    redundancy: str = "N+1"
    cells: int = 0  # 0 for the system's usual string: 24 cells at -48 V, 168 at 380 V
    float_v_per_cell: float = DEFAULT_FLOAT_V_PER_CELL
    eod_v_per_cell: float = DEFAULT_EOD_V_PER_CELL
    system: str = "-48v"

    def __post_init__(self):
        if self.cells == 0:
            object.__setattr__(self, "cells", DEFAULT_CELLS.get(window(self.system).slug, 24))
        if self.redundancy not in REDUNDANCY:
            raise CircuitError(f"{self.name}: “{self.redundancy}” is not a redundancy "
                               f"(use {', '.join(REDUNDANCY)}).")  # fmt: skip
        if self.rectifiers <= REDUNDANCY[self.redundancy] or self.rectifier_a <= 0:
            raise CircuitError(f"{self.name}: give more rectifiers than spares, each above 0 A.")
        if (
            self.cells is None
            or self.cells < 1
            or not 0 < self.eod_v_per_cell < self.float_v_per_cell
        ):
            raise CircuitError(f"{self.name}: give cells, and an end-of-discharge voltage "
                               "below the float voltage.")  # fmt: skip
        window(self.system)

    @property
    def max_v(self) -> float:
        return round(self.cells * self.float_v_per_cell, 2)

    @property
    def min_v(self) -> float:
        return round(self.cells * self.eod_v_per_cell, 2)

    @property
    def capacity_a(self) -> float:
        """What the rectifiers carry with the spares out."""
        return (self.rectifiers - REDUNDANCY[self.redundancy]) * self.rectifier_a


@keywords("sets", "edition")
def feed(plant: Plant, name: str, fuse_a: float, conductor: Conductor, length_m: float,
         loads: list[Load], *, sets: int = 1, edition: str = "2023") -> CircuitResult:  # fmt: skip
    """One fused feed from ``plant``, checked from the plant's lowest voltage: the fuse a
    standard rating that carries the loads as continuous ones, and each load left inside the
    window (or above its own ``min_v``) at the far end.

    Parameters
    ----------
    plant
        The DC plant.
    name
        The feed's name.
    fuse_a
        The fuse's rating.
    conductor
        The feed's conductor.
    length_m
        The run's length, one way.
    loads
        The loads at its far end.
    sets
        The conductors in parallel each way.
    edition
        The NEC edition.

    Returns
    -------
    CircuitResult
        The feed's result.
    """
    w = window(plant.system)
    v = -w.nominal_v if w.slug.startswith("-") else w.nominal_v
    f = Feed(name, voltage_v=v, amperage_a=fuse_a, supply="dc",
             power_panel=plant.name)  # fmt: skip
    floor = [Load(ld.name, ld.draw_w, max(w.min_v, abs(ld.min_v or 0))) for ld in loads]
    c = Circuit(f, conductor, length_m, floor, sets=sets, source_v=plant.min_v,
                max_drop_pct=100.0, edition=edition)  # fmt: skip
    return c.check()


@dataclass(frozen=True, slots=True)
class PlantResult:
    """A plant against the feeds it carries."""

    plant: Plant
    load_a: float  # at the plant's lowest voltage
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def plant_check(plant: Plant, feeds: list[CircuitResult]) -> PlantResult:
    """The plant's rectifiers, with the spares out, against every feed's current, and its
    float voltage against the window's top.

    Parameters
    ----------
    plant
        The DC plant.
    feeds
        Its feeds' results.

    Returns
    -------
    PlantResult
        The plant's result.
    """
    w = window(plant.system)
    load = round(sum(r.current_a for r in feeds), 2)
    problems = [p if p.startswith(f"{r.circuit.feed.name}: ") else f"{r.circuit.feed.name}: {p}"
                for r in feeds for p in r.problems]  # fmt: skip
    if load > plant.capacity_a:
        problems.append(f"{plant.name} carries {fmt(load, 'load_a')}; its rectifiers give "
                        f"{plant.capacity_a:g} A with {plant.redundancy} spares out.")  # fmt: skip
    if plant.max_v > w.max_v:
        problems.append(f"{plant.name} floats at {plant.max_v:g} V, over the {w.name} window's "
                        f"{w.max_v:g} V.")  # fmt: skip
    return PlantResult(plant, load, tuple(problems))
