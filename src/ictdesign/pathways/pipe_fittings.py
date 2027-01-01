"""Risers and shutoff valves on the coolant pipes over a row (#994, #1139).

Where the pipe over a row turns up into a main there is a short ``riser``, and on the row's side of
it a ``valve``, so that one row can be shut off while the others run.
``planning.floor.main_joins`` puts them in a planned hall. The layout holds them in
``service_fittings``, for the plan, the IFC model, the weights and the quantities.

>>> valve_for("dn150")
Valve(size='dn150', name='Shutoff valve, butterfly, for 6 in / DN150 pipe', length_mm=80, across_mm=216, weight_kg=11)

Sizes are in ``data/row_services.toml``: stand-ins of our own until the valve is chosen.
"""  # noqa: E501 (one line of output)

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..data import by_slug
from ..errors import pick
from ..geometry.plan import Box, Point

if TYPE_CHECKING:
    from .services import ServiceRun

__all__ = ["PipeFitting", "Valve", "riser", "valve_for"]


@dataclass(frozen=True, slots=True)
class Valve:
    """A shutoff valve for a ``size`` of pipe: its length along the pipe, its body's width and
    height across it, and its weight with its lever."""

    size: str
    name: str
    length_mm: float
    across_mm: float
    weight_kg: float


@dataclass(frozen=True, slots=True)
class PipeFitting:
    """A ``riser`` or a ``valve`` (its ``kind``) on a ``run`` of the layout's ``service_runs``,
    for a ``size`` of ``data/row_services.toml``. ``main`` is the run that a riser turns up or
    down into, or that a valve shuts its own run off from, and ``service`` what its pipe is:
    ``coolant-supply`` or ``coolant-return``. It fills ``box_mm`` in plan from ``elevation_mm`` up
    by ``height_mm``."""

    name: str
    kind: str
    run: str
    main: str
    service: str
    size: str
    box_mm: Box
    elevation_mm: float
    height_mm: float
    weight_kg: float


def riser(pipe: ServiceRun, main: ServiceRun, at: Point) -> PipeFitting:
    """The short pipe between a run and the one that lies over it, or under it.

    Parameters
    ----------
    pipe
        The run it turns out of. The riser is as wide as this one.
    main
        The run it joins.
    at
        The place.

    Returns
    -------
    PipeFitting
        The riser, with the weight of its pipe.
    """
    half, (x, y) = pipe.width_mm / 2, at
    lower, upper = (pipe, main) if main.elevation_mm > pipe.elevation_mm else (main, pipe)
    low = lower.elevation_mm + lower.height_mm
    high = upper.elevation_mm - low
    box = (round(x - half, 1), round(y - half, 1), round(x + half, 1), round(y + half, 1))
    return PipeFitting(f"{pipe.name} riser to {main.name}", "riser", pipe.name, main.name,
                       pipe.kind, pipe.size, box, round(low, 1), round(high, 1),
                       round(pipe.kg_per_m * (high + pipe.height_mm) / 1000, 1))  # fmt: skip


def valve_for(size: str) -> Valve:
    """The shutoff valve of a size of pipe, from ``data/row_services.toml``.

    Parameters
    ----------
    size
        The pipe's slug, such as ``dn150``.

    Returns
    -------
    Valve
        Its size and weight.

    Raises
    ------
    UnknownNameError
        There is no valve of that size.
    """
    valves = by_slug("row_services", "valve")
    row = pick(valves, size, "valve size")
    return Valve(size, row["name"], row["length_mm"], row["across_mm"], row["weight_kg"])
