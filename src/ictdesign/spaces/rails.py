"""The mounting rails of a 19 in rack (EIA/ECA-310): the rack unit, the hole pattern each unit
repeats, and the panel and hole spacing across the rails, from ``data/rack_rails.toml``.

Each unit holds three holes, 1/4 in, 7/8 in and 1 1/2 in above its bottom edge, so the holes
run 5/8, 5/8, then 1/2 in apart, and the 1/2 in gap marks the boundary between two units.

>>> rail("unit").length_mm
44.45
>>> hole_centers_mm(2)
(6.35, 22.225, 38.1, 50.8, 66.675, 82.55)
>>> unit_of_hole_mm(50.8)
2
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError

__all__ = ["RailDimension", "RailError", "hole_centers_mm", "rail", "rail_dimensions",
           "unit_of_hole_mm"]  # fmt: skip


class RailError(ICTDesignError):
    """A rail dimension the library does not know, or a unit count it can't use."""


@dataclass(frozen=True, slots=True)
class RailDimension:
    """One rail dimension: its length in mm and in the inches the standard states it in."""

    slug: str
    name: str
    length_mm: float
    length_in: float
    source: str
    needs_validation: bool = False


@cache
@read_only
def rail_dimensions() -> dict[str, RailDimension]:
    """Every rail dimension in ``data/rack_rails.toml``, by slug.

    Returns
    -------
    dict[str, RailDimension]
        The dimensions, in file order.
    """
    return {r["slug"]: RailDimension(r["slug"], r["name"], float(r["mm"]), float(r["in"]),
                                     r["source"], bool(r.get("needs_validation", False)))
            for r in rows("rack_rails", "dimension")}  # fmt: skip


def rail(slug: str) -> RailDimension:
    """One rail dimension by slug.

    Parameters
    ----------
    slug
        Its slug, e.g. ``"unit"`` or ``"hole-spacing"``.

    Returns
    -------
    RailDimension
        The dimension.

    Raises
    ------
    RailError
        For a slug the data does not have.
    """
    try:
        return rail_dimensions()[slug]
    except KeyError:
        raise RailError(f"No rail dimension “{slug}”; known: "
                        f"{', '.join(rail_dimensions())}.") from None  # fmt: skip


def hole_centers_mm(units: int) -> tuple[float, ...]:
    """The hole centers on one rail over ``units`` units, measured up from the bottom of the
    lowest, three to a unit.

    Parameters
    ----------
    units
        How many units, at least 1.

    Returns
    -------
    tuple[float, ...]
        The centers in mm, bottom up.

    Raises
    ------
    RailError
        For fewer than one unit.
    """
    if units < 1:
        raise RailError("A rail has at least one unit.")
    u, first, pitch = (
        rail("unit").length_mm,
        rail("first-hole").length_mm,
        rail("long-pitch").length_mm,
    )
    return tuple(round(n * u + first + k * pitch, 4) for n in range(units) for k in range(3))


def unit_of_hole_mm(center_mm: float) -> int:
    """The unit (counted from 1 at the bottom) that a hole ``center_mm`` up the rail is in.

    Parameters
    ----------
    center_mm
        The hole's center, up from the bottom of the lowest unit.

    Returns
    -------
    int
        The unit number.
    """
    return int(center_mm // rail("unit").length_mm) + 1
