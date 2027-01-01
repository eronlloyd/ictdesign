"""Fitted racks in the hall planner: search a hall's layouts for them, then count what each layout
takes (#1041).

The hall planner (``planning.floor.hall_brief``) places any cabinets whose size, load and cables
it knows (``planning.floor.hall_cabinets``). ``compute_cabinet`` and ``network_cabinet`` read
those from a fitted rack (``spaces.fitted_racks``), so nobody types them again:

>>> from ictdesign.planning.floor.hall_cabinets import HallCabinets, NetworkCabinet
>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> mgx = fitted_rack("mgx-1.2-cabled")
>>> gpu = compute_cabinet(mgx, "GPU", {"leaf switches": "LEAF"})
>>> gpu.it_kw, gpu.liquid_pct, gpu.size_mm, gpu.cables
(490.72, 85.0, (600.0, 1200.0, 2286.0), {'LEAF': 72})
>>> own = HallCabinets(gpu, (NetworkCabinet("LEAF", count=1, serves=8),))

``HallBrief(cabinets=own).search()`` finds the layouts, by the limits and the goals of its rules.
``deployments`` then puts the fitted racks in each one and sorts them: first those within the power
and the coolant there is, then the most racks, then the least cable. ``with_fitted`` does one
layout, for ``planning.fitted_hall`` or a building model.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..precision import EPS
from ..problems import Problem
from ..spaces.fitted_racks import FittedRack
from ..spaces.rack_cabling import uplinks
from ..spaces.rack_cooling import rack_loop
from .fitted_hall import FittedHall, fitted_hall
from .floor.hall_cabinets import ComputeCabinet, NetworkCabinet
from .reference import PlanningError

if TYPE_CHECKING:
    from ..spaces.floor import Layout
    from .floor.search import Design

__all__ = ["Deployment", "compute_cabinet", "deployments", "network_cabinet", "with_fitted"]


def _liquid_pct(rack: FittedRack, fraction: float | None) -> float:
    """The share of its heat the coolant takes, by its frame's specification when no ``fraction``
    is given; 0 for a rack with no coolant connection."""
    if not any(c.kind == "liquid" for p in rack.placed for c in p.item.connections):
        return 0.0
    loop = rack_loop(rack, liquid_fraction=fraction)
    return round(100 * loop.liquid_kw / loop.heat_kw, 1)


def _weight_kg(rack: FittedRack) -> float | None:
    """What it weighs, or None when a part's weight isn't known."""
    if any(p.kind == "weight" for p in rack.check()):
        return None
    return rack.gear_kg() or None


def _cables(rack: FittedRack, to: Mapping[str, str]) -> dict[str, int]:
    """How many of its cables go to each kind of network cabinet."""
    out: dict[str, int] = {}
    places = {k.to for k in uplinks(rack)}
    if lost := sorted(set(to) - places):
        raise PlanningError(f"{rack.name} has no cable to {', '.join(lost)}: its cables go to "
                            f"{', '.join(sorted(places)) or 'nowhere outside it'}.")  # fmt: skip
    for k in uplinks(rack):
        if k.to in to:
            out[to[k.to]] = out.get(to[k.to], 0) + 1
    return out


def _it_kw(rack: FittedRack) -> float:
    if not (kw := rack.load_w() / 1000):
        raise PlanningError(f"{rack.name} has no load: give its parts one.")
    return kw


def compute_cabinet(rack: FittedRack, name: str, to: Mapping[str, str] | None = None, *,
                    cables: Mapping[str, int] | None = None, gpus: int = 0,
                    liquid_fraction: float | None = None) -> ComputeCabinet:  # fmt: skip
    """A fitted rack as the cabinet a hall is built for.

    Parameters
    ----------
    rack
        The rack.
    name
        What the plan calls it: 2 to 12 capital letters.
    to
        Which kind of network cabinet stands at the far end of its own cables, by what the rack
        says they go to. Cables to anywhere else are left out.
    cables
        More cables, or those of a rack that has none of its own: how many to each kind.
    gpus
        How many GPUs it holds.
    liquid_fraction
        The share of its heat the coolant takes, 0 to 1: its frame's specification by default.

    Returns
    -------
    ComputeCabinet
        Its size, load, share of liquid cooling and cables. Its weight is left out when a part's
        weight isn't known.

    Raises
    ------
    PlanningError
        The rack has no load, or ``to`` names a place none of its cables go to.
    CoolingError
        The rack has coolant connections, and its frame's specification gives no share.
    """
    frame = rack.product.frame
    count = _cables(rack, to or {})
    for kind, n in (cables or {}).items():
        count[kind] = count.get(kind, 0) + n
    return ComputeCabinet(name, it_kw=_it_kw(rack), cables=count,
                          liquid_pct=_liquid_pct(rack, liquid_fraction),
                          weight_kg=_weight_kg(rack), gpus=gpus,
                          size_mm=(frame.outer_width_mm, frame.outer_depth_mm,
                                   frame.outer_height_mm))  # fmt: skip


def network_cabinet(rack: FittedRack, name: str, *, count: int, serves: int,
                    cables: Mapping[str, int] | None = None,
                    liquid_fraction: float | None = None) -> NetworkCabinet:  # fmt: skip
    """A fitted rack of switches as a network cabinet of a hall.

    Parameters
    ----------
    rack
        The rack.
    name
        What the plan calls it: 2 to 12 capital letters.
    count
        How many there are for every ``serves`` compute cabinets.
    serves
        The compute cabinets they serve.
    cables
        How many go from one of them on to each other kind of network cabinet.
    liquid_fraction
        As ``compute_cabinet`` has it.

    Returns
    -------
    NetworkCabinet
        Its load, share of liquid cooling and cables. It takes a place of the compute cabinet's
        size.

    Raises
    ------
    PlanningError
        The rack has no load.
    CoolingError
        As ``compute_cabinet``.
    """
    return NetworkCabinet(name, count, serves, dict(cables or {}), it_kw=_it_kw(rack),
                          liquid_pct=_liquid_pct(rack, liquid_fraction),
                          weight_kg=_weight_kg(rack))  # fmt: skip


def _kind(name: str) -> str:
    """What a cabinet of a planned hall is: ``P01-SU01-GPU3`` is a ``GPU``."""
    return re.sub(r"\d+$", "", name.rpartition("-")[2])


def with_fitted(layout: Layout, racks: Mapping[str, FittedRack]) -> Layout:
    """A planned hall with fitted racks in the places of its cabinets.

    Parameters
    ----------
    layout
        The planned hall, such as ``Found.best.layout``.
    racks
        The fitted rack for each kind of cabinet, by the name the plan gives the kind.

    Returns
    -------
    Layout
        A copy, with each rack under the name of its place. Every other cabinet stays as it is.

    Raises
    ------
    PlanningError
        The hall has no cabinet of a kind, or a rack is larger than its place.
    """
    kinds = {_kind(p.rack.name) for p in layout.racks}
    if lost := sorted(set(racks) - kinds):
        raise PlanningError(f"The hall has no {', '.join(lost)} cabinet.")
    out = []
    for p in layout.racks:
        f = racks.get(_kind(p.rack.name))
        if f is None:
            out.append(p)
            continue
        rack, place = f.as_rack(p.rack.name), p.rack.rack_type
        for side in ("outer_width_mm", "outer_depth_mm"):
            has, needs = getattr(place, side) or 0, getattr(rack.rack_type, side) or 0
            if needs > has + EPS:
                raise PlanningError(f"{f.name} takes {needs:g} mm of {side.split('_')[1]} and the "
                                    f"place {p.rack.name} has {has:g} mm: plan the hall with its "
                                    "size.")  # fmt: skip
        out.append(replace(p, rack=rack))
    return replace(layout, racks=out)


@dataclass(frozen=True, slots=True)
class Deployment:
    """A layout with its fitted racks: the ``design`` the search found, the ``hall`` of fitted racks
    in it, the length of all its cables between cabinets (``cable_m``), and the ``problems`` with
    what the building has."""

    design: Design
    hall: FittedHall
    cable_m: float
    problems: tuple[Problem, ...]

    @property
    def racks(self) -> int:
        """How many fitted racks it has."""
        return len(self.hall.placed)

    @property
    def fits(self) -> bool:
        """Whether the building has the power and the coolant for it."""
        return not self.problems


def _over(
    hall: FittedHall, most: Mapping[str, tuple[float | None, float, str, str]]
) -> tuple[Problem, ...]:
    out = []
    n = len(hall.placed)
    for kind, (limit, takes, unit, what) in most.items():
        if limit is not None and takes > limit + EPS:
            fit = math.floor(n * limit / takes + EPS)
            out.append(Problem(kind, f"The racks take {takes:,.0f} {unit} of {what} and there is "
                               f"{limit:,.0f}: enough for {fit} of the {n}."))  # fmt: skip
    return tuple(out)


def deployments(designs: Iterable[Design], racks: Mapping[str, FittedRack], *,
                power_kw: float | None = None, air_kw: float | None = None,
                flow_lpm: float | None = None, rise_c: float = 10.0,
                liquid_fraction: Mapping[str, float] | None = None
                ) -> list[Deployment]:  # fmt: skip
    """The layouts of a search with fitted racks in them, held against what the building has.

    Parameters
    ----------
    designs
        The layouts, such as ``Found.designs``. Each already keeps the limits of its rules: the
        aisles, the corridors, the fill of the trays and the walks to a door.
    racks
        The fitted rack for each kind of cabinet, by the name the plan gives the kind.
    power_kw
        The most the fitted racks may draw together. Not checked when left out, as the next two.
    air_kw
        The most heat they may leave to the room's air.
    flow_lpm
        The most coolant there is for them, at ``rise_c``.
    rise_c
        How much warmer the coolant returns than it is supplied.
    liquid_fraction
        The share of a rack's heat the coolant takes, by its slug, as ``fitted_hall`` has it.

    Returns
    -------
    list[Deployment]
        One for each layout: those that fit first, then the most racks, then the least cable. The
        load of a cabinet that is no fitted rack is left out.

    Raises
    ------
    PlanningError
        As ``with_fitted``.
    """
    catalog = {f.slug: f for f in racks.values()}
    out = []
    for design in designs:
        hall = fitted_hall(with_fitted(design.layout, racks), catalog, rise_c=rise_c,
                           liquid_fraction=liquid_fraction)  # fmt: skip
        total = hall.total()
        problems = _over(hall, {
            "power": (power_kw, total.it_kw, "kW", "power"),
            "air": (air_kw, total.air_kw, "kW", "cooling by air"),
            "coolant": (flow_lpm, total.flow_lpm, "l/min", "coolant"),
        })  # fmt: skip
        out.append(Deployment(design, hall, _cable_m(design), problems))
    return sorted(out, key=lambda d: (not d.fits, -d.racks, d.cable_m))


def _cable_m(design: Design) -> float:
    c = design.cabling
    return round(sum(r.quantity * c.routes[r.route].length_mm for r in c.runs) / 1000, 1)
