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

``decode`` reads any Ethernet PHY name by the IEEE 802.3 notation, and ``breakouts`` lists the
PMDs a parallel one splits into on a breakout cable:

>>> n = decode("400GBASE-DR4")
>>> n.gbps, n.code, n.lanes, n.meaning, n.lane_gbps
(400.0, 'DR', 4, 'data center reach, single-mode', 100.0)
>>> [(k, p.name) for k, p in breakouts("400GBASE-DR4")]
[(4, '100GBASE-DR')]
"""

import re
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

from .._frozen import read_only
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


# --- names -----------------------------------------------------------------------------------

_NAME = re.compile(r"^(\d+(?:\.\d+)?)(G|M)BASE-([A-Z]+?)(\d+)?(?:\.(\d+))?(?:-(\d+))?$")


@dataclass(frozen=True, slots=True)
class Code:
    """What the letters after BASE- stand for: the medium and the nominal reach."""

    code: str
    meaning: str
    medium: str
    reach_m: int
    source: str


@dataclass(frozen=True, slots=True)
class Name:
    """An Ethernet PHY name read part by part: its rate, the code after BASE-, its lanes (the
    digit after the code; 1 when there is none), any wavelengths per fiber (``SR4.2``: 2) and
    any reach in km after a hyphen (``LR4-6``: 6)."""

    name: str
    gbps: float
    code: str
    lanes: int
    wavelengths: int
    reach_km: int | None
    meaning: str
    medium: str
    nominal_reach_m: int
    source: str

    @property
    def lane_gbps(self) -> float:
        """The rate each lane carries."""
        return self.gbps / self.lanes


@cache
@read_only
def codes() -> dict[str, Code]:
    """Every code in the data, by its letters."""
    return {r["code"]: Code(r["code"], r["meaning"], r["medium"], r["reach_m"], r["source"])
            for r in rows("ethernet_pmds", "code")}  # fmt: skip


def decode(name: str) -> Name:
    """An Ethernet PHY name read part by part, by the IEEE 802.3 notation.

    Parameters
    ----------
    name
        A name such as ``100GBASE-SR4``, ``10GBASE-T`` or ``400GBASE-LR4-6``.

    Returns
    -------
    Name
        The parts.

    Raises
    ------
    PmdError
        The name doesn't follow the notation, or its code isn't in the data.

    Examples
    --------
    >>> decode("10GBASE-T").medium, decode("400GBASE-SR4.2").wavelengths
    ('copper', 2)
    >>> decode("400GBASE-LR4-6").reach_km
    6
    """
    m = _NAME.match(name.strip().upper())
    if not m:
        raise PmdError(f"{name!r} is not an Ethernet PHY name such as 100GBASE-SR4.")
    rate, unit, code, lanes, waves, km = m.groups()
    found = codes().get(code)
    if found is None:
        raise PmdError(f"{name!r}: no code {code!r}; known codes are {', '.join(codes())}.")
    gbps = float(rate) / (1000 if unit == "M" else 1)
    return Name(m.group(0), gbps, code, int(lanes or 1), int(waves or 1),
                int(km) if km else None, found.meaning, found.medium, found.reach_m,
                found.source)  # fmt: skip


def breakouts(name: str) -> list[tuple[int, Pmd]]:
    """The PMDs a parallel PMD splits into on a breakout cable, as (how many, PMD): those of
    the same code and wavelength whose lanes divide its lanes evenly, each on its share of the
    fibers. A PMD that sends more than one wavelength on a fiber (``SR4.2``) doesn't break out,
    and neither does an MSA PMD (``100G-PSM4``), whose name isn't in the IEEE 802.3 notation.

    Parameters
    ----------
    name
        The parallel PMD's name.

    Returns
    -------
    list[tuple[int, Pmd]]
        Each split, most pieces first; empty when there is none in the data.

    Examples
    --------
    >>> [(k, p.name) for k, p in breakouts("800GBASE-DR8")]
    [(8, '100GBASE-DR'), (2, '400GBASE-DR4')]
    >>> breakouts("10GBASE-LR")
    []
    """
    parent = pmd(name)
    if "BASE-" not in parent.name:
        return []
    a = decode(parent.name)
    if a.lanes == 1 or a.wavelengths > 1:
        return []
    out: list[tuple[int, Pmd]] = []
    for p in pmds(parent.mode):
        if "BASE-" not in p.name:
            continue
        b = decode(p.name)
        if p is parent or b.code != a.code or p.nm != parent.nm or b.wavelengths > 1:
            continue
        if a.lanes % b.lanes or b.lane_gbps != a.lane_gbps:
            continue
        k = a.lanes // b.lanes
        if k > 1 and p.fibers * k == parent.fibers:
            out.append((k, p))
    return sorted(out, key=lambda kp: -kp[0])
