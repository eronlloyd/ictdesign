"""Radio bands, from ``data/rf_bands.toml``: public safety land mobile radio, FirstNet, common
LTE and NR bands, CBRS and Wi-Fi, each with its edges and the rule that defines it.

>>> b = band("Band 14")
>>> b.name, b.duplex, b.downlink_mhz, b.uplink_mhz
('LTE band 14 (FirstNet)', 'fdd', (758.0, 768.0), (788.0, 798.0))

A passive part loses most at the top of what it carries, so a design checks its losses at a
band's highest frequency, and a DAS carries both directions of a paired band:

>>> b.low_mhz, b.high_mhz
(758.0, 798.0)
>>> band("800 MHz").high_mhz, band("UHF").high_mhz
(869.0, 470.0)

Bands are found by slug, name or alias, and listed by service:

>>> [b.slug for b in bands("public-safety")]
['vhf-high', 'uhf', 'uhf-t-band', 'ps-700', 'ps-800', 'band-14']
>>> [b.slug for b in bands_at(770)]
['ps-700']

Rows taken from a public summary of a rule, still to be checked against its text, say so:

>>> band("ps-800").needs_validation, band("band-14").needs_validation
(True, False)
"""

import re
from dataclasses import dataclass
from functools import cache

from ..data import DataError, rows
from ..errors import ICTDesignError

__all__ = ["SERVICES", "DUPLEX", "Band", "BandError", "band", "bands", "bands_at"]

SERVICES = ("public-safety", "cellular", "cbrs", "wifi")
DUPLEX = ("fdd", "tdd", "assigned")


class BandError(ICTDesignError):
    """A band the library doesn't have, or a band row that doesn't make sense."""


@dataclass(frozen=True, slots=True)
class Band:
    """A radio band. A paired band has a downlink (base or donor to the mobile, what a DAS
    carries to its antennas) and an uplink; an unpaired one has ``mhz`` alone."""

    slug: str
    name: str
    service: str
    duplex: str
    source: str
    mhz: tuple[float, float] | None = None
    downlink_mhz: tuple[float, float] | None = None
    uplink_mhz: tuple[float, float] | None = None
    aliases: tuple[str, ...] = ()
    needs_validation: bool = False

    def __post_init__(self):
        if self.service not in SERVICES:
            raise BandError(f"{self.slug}: service must be one of {', '.join(SERVICES)}.")
        if self.duplex not in DUPLEX:
            raise BandError(f"{self.slug}: duplex must be one of {', '.join(DUPLEX)}.")
        paired = self.downlink_mhz is not None or self.uplink_mhz is not None
        if self.duplex == "fdd":
            if self.downlink_mhz is None or self.uplink_mhz is None or self.mhz is not None:
                raise BandError(f"{self.slug}: a paired band gives downlink_mhz and uplink_mhz.")
        elif paired or self.mhz is None:
            raise BandError(f"{self.slug}: an unpaired band gives mhz alone.")
        for lo, hi in self.ranges_mhz:
            if not 0 < lo < hi:
                raise BandError(f"{self.slug}: a range must run from low to high, above 0 MHz.")

    @property
    def ranges_mhz(self) -> tuple[tuple[float, float], ...]:
        """Every range the band covers: downlink then uplink, or its one range."""
        if self.mhz is not None:
            return (self.mhz,)
        return tuple(r for r in (self.downlink_mhz, self.uplink_mhz) if r is not None)

    @property
    def low_mhz(self) -> float:
        """The lowest frequency of the band, either direction."""
        return min(lo for lo, _ in self.ranges_mhz)

    @property
    def high_mhz(self) -> float:
        """The highest frequency of the band, either direction: where passives lose most."""
        return max(hi for _, hi in self.ranges_mhz)

    @property
    def paired(self) -> bool:
        return self.duplex == "fdd"

    @property
    def bandwidth_mhz(self) -> float:
        """The width of one direction (or of the one range)."""
        lo, hi = self.ranges_mhz[0]
        return round(hi - lo, 3)

    def contains(self, mhz: float) -> bool:
        """Whether ``mhz`` falls in the band, either direction."""
        return any(lo <= mhz <= hi for lo, hi in self.ranges_mhz)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", name.lower())


def _range(row: dict, key: str) -> tuple[float, float] | None:
    raw = row.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) != 2:
        raise DataError(f"rf_bands.toml: {row.get('slug')}: {key} must be [low, high].")
    return float(raw[0]), float(raw[1])


@cache
def _bands() -> dict[str, Band]:
    out: dict[str, Band] = {}
    for row in rows("rf_bands", "band"):
        r = dict(row)
        b = Band(
            slug=r["slug"], name=r["name"], service=r["service"], duplex=r["duplex"],
            source=r["source"], mhz=_range(r, "mhz"), downlink_mhz=_range(r, "downlink_mhz"),
            uplink_mhz=_range(r, "uplink_mhz"), aliases=tuple(r.get("aliases", ())),
            needs_validation=bool(r.get("needs_validation", False)),
        )  # fmt: skip
        out[b.slug] = b
    return out


@cache
def _index() -> dict[str, str]:
    index: dict[str, str] = {}
    for b in _bands().values():
        for name in (b.slug, b.name, *b.aliases):
            index.setdefault(_key(name), b.slug)
    return index


def band(name: str) -> Band:
    """A band by slug, name or alias: ``band-14``, ``Band 14``, ``FirstNet``, ``800 MHz``."""
    found = _index().get(_key(name))
    if found is None:
        known = ", ".join(_bands())
        raise BandError(f"No band {name!r}. Known bands: {known}.")
    return _bands()[found]


def bands(service: str | None = None) -> tuple[Band, ...]:
    """Every band, in the data file's order, or those of one ``service``."""
    if service is not None and service not in SERVICES:
        raise BandError(f"No service {service!r}; use one of {', '.join(SERVICES)}.")
    return tuple(b for b in _bands().values() if service in (None, b.service))


def bands_at(mhz: float) -> tuple[Band, ...]:
    """Every band that ``mhz`` falls in."""
    return tuple(b for b in _bands().values() if b.contains(mhz))
