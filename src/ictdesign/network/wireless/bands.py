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

A band with gaps, or with parts under different rules, has segments. 5 GHz Wi-Fi has no channels
from 5350 to 5470 MHz, and two of its sub-bands need radar detection (DFS):

>>> w = band("5 GHz")
>>> [seg.name for seg in w.segments if seg.dfs]
['U-NII-2A', 'U-NII-2C']
>>> w.contains(5400), w.segment_at(5500).name
(False, 'U-NII-2C')
>>> band("800 MHz").segment_at(865).name
'ESMR (commercial)'

Rows taken from a public summary of a rule, still to be checked against its text, say so:

>>> band("ps-800").needs_validation, band("band-14").needs_validation
(True, False)
"""

import re
from dataclasses import dataclass
from functools import cache

from ...data import DataError, rows
from ...errors import ICTDesignError

__all__ = ["SERVICES", "DUPLEX", "Segment", "Band", "BandError", "band", "bands", "bands_at"]

SERVICES = ("public-safety", "cellular", "cbrs", "wifi")
DUPLEX = ("fdd", "tdd", "assigned")


class BandError(ICTDesignError):
    """A band the library doesn't have, or a band row that doesn't make sense."""


def _check_range(owner: str, r: tuple[float, float]) -> None:
    lo, hi = r
    if not 0 < lo < hi:
        raise BandError(f"{owner}: a range must run from low to high, above 0 MHz.")


@dataclass(frozen=True, slots=True)
class Segment:
    """A part of a band with rules of its own (a U-NII sub-band, the NPSPAC channels), or one
    side of a gap. ``dfs`` where radar detection is required; ``standard_power`` where
    AFC-controlled standard power is allowed."""

    name: str
    mhz: tuple[float, float] | None = None
    downlink_mhz: tuple[float, float] | None = None
    uplink_mhz: tuple[float, float] | None = None
    dfs: bool = False
    standard_power: bool = False

    @property
    def ranges_mhz(self) -> tuple[tuple[float, float], ...]:
        if self.mhz is not None:
            return (self.mhz,)
        return tuple(r for r in (self.downlink_mhz, self.uplink_mhz) if r is not None)

    def contains(self, mhz: float) -> bool:
        return any(lo <= mhz <= hi for lo, hi in self.ranges_mhz)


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
    segments: tuple[Segment, ...] = ()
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
        for r in self.ranges_mhz:
            _check_range(self.slug, r)
        for seg in self.segments:
            if (seg.mhz is None) != self.paired or not seg.ranges_mhz:
                raise BandError(
                    f"{self.slug}: segment {seg.name!r} must give its ranges the way the band "
                    "does (mhz alone, or downlink_mhz and uplink_mhz)."
                )
            for r, edge in zip(seg.ranges_mhz, self.ranges_mhz, strict=True):
                _check_range(f"{self.slug} {seg.name}", r)
                if not edge[0] <= r[0] < r[1] <= edge[1]:
                    raise BandError(f"{self.slug}: segment {seg.name!r} falls outside the band.")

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
        """Whether ``mhz`` falls in the band, either direction; in a band with segments, in
        one of them (so not in a gap)."""
        if self.segments:
            return self.segment_at(mhz) is not None
        return any(lo <= mhz <= hi for lo, hi in self.ranges_mhz)

    def segment_at(self, mhz: float) -> Segment | None:
        """The segment ``mhz`` falls in, or None (in a gap, or a band without segments)."""
        return next((seg for seg in self.segments if seg.contains(mhz)), None)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", name.lower())


def _range(row: dict, key: str) -> tuple[float, float] | None:
    raw = row.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) != 2:
        raise DataError(f"rf_bands.toml: {row.get('slug')}: {key} must be [low, high].")
    return float(raw[0]), float(raw[1])


def _segment(row: dict, slug: str) -> Segment:
    known = {"name", "mhz", "downlink_mhz", "uplink_mhz", "dfs", "standard_power"}
    extra = set(row) - known
    if extra or "name" not in row:
        raise DataError(f"rf_bands.toml: {slug}: a segment gives a name and {', '.join(known)}.")
    return Segment(
        name=row["name"], mhz=_range(row, "mhz"), downlink_mhz=_range(row, "downlink_mhz"),
        uplink_mhz=_range(row, "uplink_mhz"), dfs=bool(row.get("dfs", False)),
        standard_power=bool(row.get("standard_power", False)),
    )  # fmt: skip


@cache
def _bands() -> dict[str, Band]:
    out: dict[str, Band] = {}
    for row in rows("rf_bands", "band"):
        r = dict(row)
        b = Band(
            slug=r["slug"], name=r["name"], service=r["service"], duplex=r["duplex"],
            source=r["source"], mhz=_range(r, "mhz"), downlink_mhz=_range(r, "downlink_mhz"),
            uplink_mhz=_range(r, "uplink_mhz"), aliases=tuple(r.get("aliases", ())),
            segments=tuple(_segment(seg, r["slug"]) for seg in r.get("segments", ())),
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
    """A band by slug, name or alias: ``band-14``, ``Band 14``, ``FirstNet``, ``800 MHz``.

    Parameters
    ----------
    name
        The band's slug, name or alias.

    Returns
    -------
    Band
        The band.
    """
    found = _index().get(_key(name))
    if found is None:
        known = ", ".join(_bands())
        raise BandError(f"No band {name!r}. Known bands: {known}.")
    return _bands()[found]


def bands(service: str | None = None) -> tuple[Band, ...]:
    """Every band, in the data file's order, or those of one ``service``.

    Parameters
    ----------
    service
        A service; every band by default.

    Returns
    -------
    tuple[Band, ...]
        The bands.
    """
    if service is not None and service not in SERVICES:
        raise BandError(f"No service {service!r}; use one of {', '.join(SERVICES)}.")
    return tuple(b for b in _bands().values() if service in (None, b.service))


def bands_at(mhz: float) -> tuple[Band, ...]:
    """Every band that ``mhz`` falls in.

    Parameters
    ----------
    mhz
        The frequency, in MHz.

    Returns
    -------
    tuple[Band, ...]
        The bands.
    """
    return tuple(b for b in _bands().values() if b.contains(mhz))
