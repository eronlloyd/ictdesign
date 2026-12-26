"""The liquid cooling of a fitted rack: the coolant each tray and the whole rack need, whether
the couplings and the loop carry it, and how many coolant distribution units a row takes (#1041).
Data from ``data/cooling.toml``.

>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> loop = rack_loop(fitted_rack("mgx-1.2-example"), rise_c=10)
>>> loop.heat_kw, loop.liquid_kw, loop.air_kw, loop.flow_lpm
(490.7, 417.1, 73.6, 618.1)
>>> for problem in loop.check():
...     print(problem)
error (heat): The rack gives 490.7 kW: MGX rack, 48 RU, extended to 1200 mm is specified for 250 kW.
error (flow): The rack needs 618.1 L/min at a rise of 10 °C: its loop is specified for 350 L/min. A rise of 17.7 °C needs no more.
warning (coupling): 18 trays need more than the 17.79 L/min a UQD08 is rated for, up to 31.5 L/min. A rise of 17.8 °C needs no more.
warning (air): 73.6 kW is left for the room's air, over the 15 kW a contained aisle cools in a rack.

The rise from supply to return is the choice that sets everything else: a larger one needs less
flow, and returns hotter coolant. ``cdus_needed`` counts the units for racks that share a loop:

>>> cdus_needed([rack_loop(fitted_rack("mgx-1.2-example"), rise_c=18)] * 4)
1

A drop in pressure is only given where a specification has the values for it: ``coupling_drop_kpa``
for a quick disconnect and ``manifold_drop_kpa`` for the Open Rack V3 blind mate manifold. The
trays' own drop is their maker's.
"""  # noqa: E501 (four lines of output)

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import ceil
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..precision import EPS, fmt, within
from ..problems import Problem
from .cooling import CoolingError, Fluid, flow_lpm, fluid, limit
from .rack_equipment import equipment

if TYPE_CHECKING:
    from .fitted_racks import FittedRack

__all__ = ["Branch", "RackLoop", "cdus_needed", "coupling_drop_kpa", "manifold_drop_kpa",
           "rack_loop"]  # fmt: skip

_LPM_PER_GPM = 3.785411784
_KPA_PER_PSI = 6.894757


@dataclass(frozen=True, slots=True)
class Branch:
    """One tray on the rack's loop: its lowest ``unit``, the heat its coolant takes and the flow
    that needs."""

    unit: int
    name: str
    liquid_kw: float
    flow_lpm: float


@dataclass(frozen=True, slots=True)
class RackLoop:
    """A rack's coolant loop at one rise from supply to return, from ``rack_loop``. The heat is
    in kW: ``heat_kw`` in all, ``liquid_kw`` to the coolant, and ``air_kw`` left for the room
    after any rear door. ``limits`` is the frame's row in ``cooling.toml``, if it has one."""

    frame: str
    coolant: Fluid
    rise_c: float
    supply_c: float | None
    heat_kw: float
    liquid_kw: float
    air_kw: float
    flow_lpm: float
    coupling: str
    branches: tuple[Branch, ...]
    limits: dict[str, Any]
    unknown: tuple[str, ...] = ()

    @property
    def return_c(self) -> float | None:
        """How hot the coolant comes back, or None with no ``supply_c``."""
        return None if self.supply_c is None else self.supply_c + self.rise_c

    def _rise_for(self, flow: float, most: float) -> float:
        """The least rise, up to 0.1 °C more, that brings ``flow`` down to ``most``."""
        return ceil(self.rise_c * flow / most * 10 - EPS) / 10

    @property
    def least_rise_c(self) -> float:
        """The least rise at which the rack's loop and every tray's coupling carry the flow."""
        qd, most = equipment(self.coupling).flow_lpm, self.limits.get("max_flow_lpm")
        needs = [self._rise_for(b.flow_lpm, qd) for b in self.branches if qd]
        return max([*needs, *([self._rise_for(self.flow_lpm, most)] if most else [])], default=0.0)

    def check(self) -> list[Problem]:
        """What the loop can't carry: the rack's ``heat`` and ``flow`` against its frame's
        specification, each tray's flow against its ``coupling``, the return ``temperature``
        against what a coupling works at, and the heat left for the ``air``."""
        out: list[Problem] = []
        source = self.limits.get("source", "")
        most_kw, most_lpm = self.limits.get("max_heat_kw"), self.limits.get("max_flow_lpm")
        if most_kw and not within(self.heat_kw, most_kw):
            out.append(Problem("heat", f"The rack gives {fmt(self.heat_kw, 'heat_kw')}: "
                               f"{self.frame} is specified for {fmt(most_kw, 'heat_kw')}.",
                               source=source))  # fmt: skip
        if most_lpm and not within(self.flow_lpm, most_lpm):
            out.append(Problem("flow", f"The rack needs {self.flow_lpm:g} L/min at a rise of "
                               f"{self.rise_c:g} °C: its loop is specified for {most_lpm:g} "
                               f"L/min. A rise of {self._rise_for(self.flow_lpm, most_lpm):g} "
                               "°C needs no more.",
                               source=source))  # fmt: skip
        qd = equipment(self.coupling)
        over = [b for b in self.branches if qd.flow_lpm and not within(b.flow_lpm, qd.flow_lpm)]
        if over and qd.flow_lpm:
            top = max(b.flow_lpm for b in over)
            trays = f"{len(over)} trays need" if len(over) > 1 else "1 tray needs"
            out.append(Problem("coupling", f"{trays} more than the {qd.flow_lpm:g} L/min a "
                               f"{qd.label} is rated for, up to {top:g} L/min. "
                               f"A rise of {self._rise_for(top, qd.flow_lpm):g} °C needs no "
                               "more.",
                               tuple(b.unit for b in over), "warning", qd.source))  # fmt: skip
        hot = limit("coupling-coolant-c")
        if self.return_c is not None and not within(self.return_c, hot):
            out.append(Problem("temperature", f"The coolant returns at {self.return_c:g} °C: a "
                               f"coupling works up to {hot:g} °C."))  # fmt: skip
        room = limit("air-cooled-rack-kw")
        if not within(self.air_kw, room):
            out.append(Problem("air", f"{fmt(self.air_kw, 'heat_kw')} is left for the room's "
                               f"air, over the {fmt(room, 'heat_kw')} a contained aisle cools "
                               "in a rack.", (), "warning"))  # fmt: skip
        if self.unknown:
            out.append(Problem("load", f"No load given for {'; '.join(self.unknown)}: the heat "
                               "leaves them out.", (), "warning"))  # fmt: skip
        return out


def rack_loop(rack: FittedRack, *, rise_c: float = 10.0, liquid_fraction: float | None = None,
              supply_c: float | None = None, coolant: str | Fluid = "pg25",
              coupling: str = "", rear_door_kw: float = 0.0) -> RackLoop:  # fmt: skip
    """The coolant a fitted rack needs. The liquid's share of the rack's heat is divided between
    the trays with a liquid connection by what each draws.

    Parameters
    ----------
    rack
        The rack, with the load of each tray.
    rise_c
        How much warmer the coolant returns than it is supplied.
    liquid_fraction
        The share of the rack's heat the coolant takes, 0 to 1: the frame's specification by
        default.
    supply_c
        The temperature of the supply, to check the return.
    coolant
        A fluid of ``cooling.toml``, or a ``Fluid`` from its maker's values.
    coupling
        The quick disconnect of each tray, a slug of ``rack_equipment``: the frame's by default.
    rear_door_kw
        What a rear door takes out of the air, from its maker's data.

    Returns
    -------
    RackLoop
        The heat, the flow and each tray's share. ``check`` says what it is too much for.

    Raises
    ------
    CoolingError
        The rack has no liquid cooled tray with a load, the share isn't given or isn't from 0
        to 1, the trays draw less than the liquid would take, or the rise isn't above 0.
    """
    limits = by_slug("cooling", "loop").get(rack.product.frame.slug, {})
    share = limits.get("liquid_fraction") if liquid_fraction is None else liquid_fraction
    if share is None:
        raise CoolingError(f"No liquid share is specified for {rack.product.frame.name}: give "
                           "liquid_fraction, from the maker's data.")  # fmt: skip
    if not 0 <= share <= 1:
        raise CoolingError("The liquid share is from 0 to 1.")
    wet = [p for p in rack.placed if any(c.kind == "liquid" for c in p.item.connections)]
    drawn = sum(p.draws_w or 0 for p in wet) / 1000
    if not drawn:
        raise CoolingError("No liquid cooled tray of this rack has a load: give each its load_w.")
    heat = rack.load_w() / 1000
    liquid = heat * share
    if not within(liquid, drawn):
        raise CoolingError(f"The liquid cooled trays draw {drawn:.1f} kW, less than the "
                           f"{liquid:.1f} kW the coolant would take: lower "
                           "liquid_fraction.")  # fmt: skip
    by = fluid(coolant) if isinstance(coolant, str) else coolant
    shares = [(p, liquid * (p.draws_w or 0) / 1000 / drawn) for p in wet]
    branches = tuple(Branch(p.unit, p.item.name, round(kw, 2), flow_lpm(kw, rise_c, by))
                     for p, kw in shares)  # fmt: skip
    unknown = dict.fromkeys(p.item.name for p in rack.placed if p.draws_w is None
                            and p.item.kind in ("compute", "switch"))  # fmt: skip
    return RackLoop(rack.product.frame.name, by, rise_c, supply_c, round(heat, 1),
                    round(liquid, 1), round(max(heat - liquid - rear_door_kw, 0), 1),
                    flow_lpm(liquid, rise_c, by), coupling or limits.get("coupling", "uqd-08"),
                    branches, limits, tuple(unknown))  # fmt: skip


def coupling_drop_kpa(slug: str, flow_lpm: float, coolant: str | Fluid = "pg25") -> float:
    """The pressure a quick disconnect takes at a flow, at most: from its least flow factor, in
    turbulent flow. A thicker coolant than water takes more than the density alone gives, so
    ask the maker for the last few kPa.

    >>> coupling_drop_kpa("uqd-08", 17.79)
    12.1

    Raises
    ------
    CoolingError
        ``cooling.toml`` has no flow factor for the coupling.
    """
    row = by_slug("cooling", "coupling").get(slug)
    if row is None:
        raise CoolingError(f"No flow factor for {slug!r} "
                           f"(use {', '.join(by_slug('cooling', 'coupling'))}).")  # fmt: skip
    by = fluid(coolant) if isinstance(coolant, str) else coolant
    gravity = by.density_kg_per_m3 / fluid("water").density_kg_per_m3
    psi = gravity * (flow_lpm / _LPM_PER_GPM / row["flow_factor_min"]) ** 2
    return round(psi * _KPA_PER_PSI, 1)


def manifold_drop_kpa(flow_lpm: float, slug: str = "blind-mate-manifold") -> float:
    """The pressure a pair of manifolds, supply and return, takes at a flow of PG25.

    >>> manifold_drop_kpa(60)
    13.6

    Raises
    ------
    CoolingError
        There are no values for the manifold, or the flow is beyond them.
    """
    row = by_slug("cooling", "manifold").get(slug)
    if row is None:
        raise CoolingError(f"No pressure drop is given for {slug!r}.")
    if not 0 <= flow_lpm <= row["max_flow_lpm"]:
        raise CoolingError(f"The drop of {slug} is given up to {row['max_flow_lpm']:g} L/min, "
                           f"not for {flow_lpm:g} L/min: ask its maker.")  # fmt: skip
    return round(row["drop_a"] * flow_lpm**2 + row["drop_b"] * flow_lpm, 1)


def cdus_needed(loops: Iterable[RackLoop], cdu: str = "cdu-2mw", *, spare: int = 0) -> int:
    """How many coolant distribution units carry the heat and the flow of racks that share a
    loop, and ``spare`` more.

    Parameters
    ----------
    loops
        Each rack's loop, from ``rack_loop``.
    cdu
        The unit, a slug of ``rack_equipment``.
    spare
        Units beyond the need, so that one can be serviced: 1 for N + 1.

    Raises
    ------
    CoolingError
        The unit's capacity or flow is not known, or there are no racks.
    """
    unit, each = equipment(cdu), list(loops)
    if not unit.cooling_w or not unit.flow_lpm:
        raise CoolingError(f"The capacity and flow of {unit.name} are not known.")
    if not each:
        raise CoolingError("Give the loop of one rack or more.")
    kw, lpm = sum(r.liquid_kw for r in each), sum(r.flow_lpm for r in each)
    return max(ceil(kw * 1000 / unit.cooling_w - EPS), ceil(lpm / unit.flow_lpm - EPS)) + spare
