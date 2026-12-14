"""Ethernet optical PMDs and their reach on each fiber category, from
``data/ethernet_pmds.toml``.

A PMD (physical medium dependent sublayer) is what an optical module's name says: 10GBASE-SR
is 10 Gb/s over multimode at 850 nm. Each row gives the reach IEEE 802.3 specifies on each
fiber category, the fibers the PMD lights and the connector a module for it usually takes,
so a design can ask how far an application goes on the fiber it has.

>>> p = pmd("10GBASE-SR")
>>> p.reach_m("OM3"), p.reach_m("OM4"), p.fibers, p.connector
(300, 400, 2, 'LC duplex')
>>> pmd("400gbase-dr4").reach_m("smf")
500
>>> [p.name for p in pmds("multi")][:3]
['10GBASE-SR', '25GBASE-SR', '40GBASE-SR4']
>>> pmd("100GBASE-SR4").reach_m("OM5") is None
True
"""

from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

from ..data import rows
from ..errors import ICTDesignError

MODES = ("multi", "single")
CATEGORIES = ("om3", "om4", "om5", "smf")


class PmdError(ICTDesignError, ValueError):
    """An unknown PMD or fiber category."""


@dataclass(frozen=True, slots=True)
class Pmd:
    """An Ethernet optical PMD: its name, rate, fiber mode, nominal wavelength, the fibers it
    lights and its usual connector, its reach on each fiber category it is specified for,
    and the source of those values."""

    slug: str
    name: str
    gbps: float
    mode: str
    nm: int
    fibers: int
    connector: str
    reaches_m: MappingProxyType
    source: str

    def reach_m(self, category: str) -> int | None:
        """The longest channel on ``category`` (OM3, OM4, OM5, or smf for single-mode), or
        None when the PMD is not specified for it."""
        key = category.lower().replace("os2", "smf").replace("os1", "smf")
        if key not in CATEGORIES:
            raise PmdError(f"No fiber category {category!r}; use one of OM3, OM4, OM5 or smf.")
        return self.reaches_m.get(key)


@cache
def _all() -> dict[str, Pmd]:
    out: dict[str, Pmd] = {}
    for r in rows("ethernet_pmds", "pmd"):
        reach = dict(r["reach_m"])
        if r["mode"] not in MODES or not set(reach) <= set(CATEGORIES) or not reach:
            raise PmdError(f"ethernet_pmds.toml: {r['slug']} has an unknown mode or category.")
        out[r["slug"]] = Pmd(r["slug"], r["name"], r["gbps"], r["mode"], r["nm"], r["fibers"],
                             r["connector"], MappingProxyType(reach), r["source"])  # fmt: skip
    return out


def pmds(mode: str = "") -> tuple[Pmd, ...]:
    """Every PMD in the data, or those of one fiber ``mode`` ("multi" or "single").

    Parameters
    ----------
    mode
        ``multi`` or ``single``; both by default.

    Returns
    -------
    tuple[Pmd, ...]
        The PMDs.

    Raises
    ------
    PmdError
        The mode is not one of those.
    """
    if mode and mode not in MODES:
        raise PmdError(f"No fiber mode {mode!r}; use multi or single.")
    return tuple(p for p in _all().values() if not mode or p.mode == mode)


def pmd(name: str) -> Pmd:
    """A PMD by its slug or its IEEE name, in any case (``10GBASE-SR``).

    Parameters
    ----------
    name
        The PMD's slug or IEEE name.

    Returns
    -------
    Pmd
        The PMD.

    Raises
    ------
    PmdError
        No PMD has that name.
    """
    key = name.lower().replace(".", "-")
    found = _all().get(key) or next((p for p in _all().values() if p.name.lower() == name.lower()),
                                    None)  # fmt: skip
    if found is None:
        raise PmdError(f"No PMD {name!r}; use one of {', '.join(p.name for p in pmds())}.")
    return found
