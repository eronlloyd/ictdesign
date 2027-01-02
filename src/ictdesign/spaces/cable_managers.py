"""Vertical cable managers as products: what a maker sells, fitted to a rack.

``racks.with_managers`` gives a rack plain channels of a size you choose. This module fits a
product from ``data/vertical_managers.toml`` in the same place, so that the plan, the elevations
and the fill of ``pathways.rack_paths`` are those of the thing you will buy:

* ``manager_products()`` lists them, and ``manager_product(slug)`` finds one.
* ``fit_managers(rack_type, slug)`` stands one on each side of a rack type, outside it. A
  double-sided product gives a channel at the front and one at the rear, each filled apart.

Where the maker says how much of a channel cable may use, the fill is of that area; else it is of
the whole channel (``racks.VerticalManager.inside_mm2``).

>>> from ictdesign.spaces.racks import rack_type
>>> frame = fit_managers(rack_type("generic-2-post-45u"), "panduit-pr2vd10")
>>> [(m.name, m.width_mm, m.depth_mm) for m in frame.managers][:2]
[('front left manager', 254, 263.0), ('rear left manager', 254, 263.0)]
>>> manager_product("leviton-8980l-vfo").usable_mm2
38710
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache

from .. import data
from .._frozen import read_only
from ..errors import UnknownNameError
from ..precision import fmt, within
from .racks import RackError, RackType, VerticalManager

__all__ = ["ManagerProduct", "fit_managers", "manager_product", "manager_products"]


@dataclass(frozen=True, slots=True)
class ManagerProduct:
    """A vertical cable manager by its maker and ``part`` number: its overall size, how many
    ``sides`` have a channel (1, the front, or 2), whether it has ``fingers`` at every rack unit
    and a hinged ``door``, and the area of one channel that its maker counts as usable
    (``usable_mm2``, None where none is published)."""

    slug: str
    maker: str
    part: str
    width_mm: float
    depth_mm: float
    height_mm: float
    sides: int
    fingers: bool
    door: bool
    usable_mm2: float | None
    source: str

    @property
    def channel_depth_mm(self) -> float:
        """One channel's depth: half the whole of a double-sided one."""
        return self.depth_mm / self.sides


@cache
@read_only
def manager_products() -> dict[str, ManagerProduct]:
    """The vertical cable managers in ``data/vertical_managers.toml``, by slug.

    Returns
    -------
    dict[str, ManagerProduct]
        The products.
    """
    return {r["slug"]: ManagerProduct(**{"usable_mm2": None, **r})
            for r in data.rows("vertical_managers", "manager")}  # fmt: skip


def manager_product(slug: str) -> ManagerProduct:
    """A vertical cable manager by its slug.

    Parameters
    ----------
    slug
        Its slug, such as ``panduit-pr2vd10``.

    Returns
    -------
    ManagerProduct
        The product.

    Raises
    ------
    UnknownNameError
        No product has that slug.
    """
    found = manager_products()
    if slug not in found:
        raise UnknownNameError(f"No vertical cable manager {slug!r}: one of {', '.join(found)}.")
    return found[slug]


def fit_managers(rack_type: RackType, slug: str, *,
                 sides: Sequence[str] = ("left", "right")) -> RackType:  # fmt: skip
    """A rack type with a vertical cable manager product standing on its sides.

    Parameters
    ----------
    rack_type
        The rack type.
    slug
        The product (``manager_products``).
    sides
        The rack's sides to put one on, as seen from the front: ``left``, ``right`` or both. In a
        row with one manager between each two racks, give each rack its own on one side only.

    Returns
    -------
    RackType
        The rack type with the managers added. A single-sided one is flush with the rack's front,
        and a double-sided one is centered from front to rear.

    Raises
    ------
    RackError
        The manager is shorter than the rack's units, or a side is not ``left`` or ``right``.
    """
    from .rack_views import frame

    p, f = manager_product(slug), frame(rack_type)
    units = rack_type.u_height * rack_type.unit_mm
    if not within(units, p.height_mm):
        raise RackError(f"{p.maker} {p.part} is {fmt(p.height_mm, 'mm')} high, and "
                        f"{rack_type.model} has {fmt(units, 'mm')} of rack units: use a taller "
                        "one.")  # fmt: skip
    if set(sides) - {"left", "right"}:
        raise RackError("sides are left and right.")
    deep = p.channel_depth_mm
    first = 0.0 if p.sides == 1 else (f.depth_mm - p.depth_mm) / 2
    made = []
    for side in sides:
        x = -p.width_mm / 2 if side == "left" else f.width_mm + p.width_mm / 2
        made += [VerticalManager(f"{face} {side} manager", x, first + deep * (n + 0.5),
                                 p.width_mm, deep, product=slug, usable_mm2=p.usable_mm2)
                 for n, face in enumerate(("front", "rear")[: p.sides])]  # fmt: skip
    return replace(rack_type, managers=(*rack_type.managers, *made))
