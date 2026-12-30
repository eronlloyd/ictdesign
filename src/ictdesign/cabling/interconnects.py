"""The cable for a GPU cluster's link: how far each kind reaches, the power its ends draw and
how tightly it bends (#925, step 3). Data from ``data/interconnects.toml`` and
``data/fabric_cords.toml``.

``options`` lists the kinds that span a distance, the least power first. A link is kept under
90 % of a kind's reach, so 2 m passive copper is planned to 1.8 m:

>>> [i.slug for i in options(1.5, 400)]
['dac-400g', 'acc-400g', 'sr4-400g', 'dr4-400g']
>>> [i.slug for i in options(40, 400)], [i.slug for i in options(48, 400)]
(['sr4-400g', 'dr4-400g'], ['dr4-400g'])

The power is per module, so a fabric's optics add up to real load. A module holds two ports,
and each link has an end in one at both sides:

>>> interconnect("dr4-800g").link_w
33.5
>>> interconnect("dac-400g").link_w
0.1

``cord`` is a cord as it lies in a tray, by diameter and weight, ready for a fill or a load:

>>> cord("mpo12-cord").line(1024).weight_total_kg_per_m
9.216
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import within
from .cables import CableLine

__all__ = ["InterconnectError", "Interconnect", "Cord", "interconnects", "interconnect",
           "options", "cords", "cord"]  # fmt: skip

_PORTS_PER_MODULE = 2


class InterconnectError(ICTDesignError):
    """A kind, distance or speed the library has no interconnect for."""


@dataclass(frozen=True, slots=True)
class Interconnect:
    """One kind of link: its media, port speed, longest length, the most power each end's
    twin-port module draws, its least bend radius at the plug and away from it, and what it
    is for. None where the maker's sheet gives no value."""

    slug: str
    name: str
    media: str
    gbps: int
    reach_m: float
    end_w: float
    use: str
    source: str
    od_mm: float | None = None
    bend_mm: float | None = None
    far_bend_mm: float | None = None

    @property
    def link_w(self) -> float:
        """One link's share of its two modules: half of each."""
        return 2 * self.end_w / _PORTS_PER_MODULE

    @property
    def planned_m(self) -> float:
        """The longest to plan it at: its reach less the margin."""
        share = by_slug("interconnects", "rule")["reach-share-pct"]["value"]
        return round(self.reach_m * share / 100, 3)


@dataclass(frozen=True, slots=True)
class Cord:
    """A cord or trunk assembly as it lies in a pathway: its diameter and, where published, its
    weight. A trunk gives its ``fibers``."""

    slug: str
    name: str
    media: str
    od_mm: float
    source: str
    weight_kg_per_m: float | None = None
    min_bend_radius_mm: float | None = None
    reach_m: float | None = None
    fibers: int | None = None
    listing: str | None = None

    @property
    def area_mm2(self) -> float:
        """The cord's cross-section."""
        return math.pi / 4 * self.od_mm**2

    def line(self, count: int) -> CableLine:
        """``count`` of them, for ``pathways.tray`` or ``pathways.conduit``."""
        return CableLine.custom(self.od_mm, count, weight_kg_per_m=self.weight_kg_per_m,
                                label=self.name,
                                min_bend_radius_mm=self.min_bend_radius_mm)  # fmt: skip


@cache
@read_only
def interconnects() -> dict[str, Interconnect]:
    """Every kind, by slug."""
    return {k: Interconnect(**r) for k, r in by_slug("interconnects", "interconnect").items()}


def interconnect(slug: str) -> Interconnect:
    """The kind ``slug``.

    Raises
    ------
    InterconnectError
        There is no such kind.
    """
    found = interconnects().get(slug)
    if found is None:
        raise InterconnectError(f"No interconnect {slug!r} (use {', '.join(interconnects())}).")
    return found


def options(length_m: float, gbps: int) -> list[Interconnect]:
    """The kinds that run ``length_m`` at ``gbps`` a port with the reach margin kept.

    Parameters
    ----------
    length_m
        The link's length, with its slack.
    gbps
        The port's speed: 400 or 800.

    Returns
    -------
    list[Interconnect]
        The kinds, the least power first; empty when none reaches.

    Raises
    ------
    InterconnectError
        The length isn't above 0, or no kind runs at that speed.
    """
    if length_m <= 0:
        raise InterconnectError("Give a length above 0.")
    speeds = sorted({i.gbps for i in interconnects().values()})
    if gbps not in speeds:
        raise InterconnectError(f"No interconnect at {gbps}G (use {speeds}).")
    found = [i for i in interconnects().values()
             if i.gbps == gbps and within(length_m, i.planned_m)]  # fmt: skip
    return sorted(found, key=lambda i: (i.end_w, i.reach_m))


@cache
@read_only
def cords() -> dict[str, Cord]:
    """The cords NVIDIA's data center guides give, by slug."""
    return {k: Cord(**r) for k, r in by_slug("fabric_cords", "cord").items()}


def cord(slug: str) -> Cord:
    """The cord ``slug``.

    Raises
    ------
    InterconnectError
        There is no such cord.
    """
    found = cords().get(slug)
    if found is None:
        raise InterconnectError(f"No cord {slug!r} (use {', '.join(cords())}).")
    return found
