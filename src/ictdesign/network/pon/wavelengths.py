"""Wavelength plans for a fiber that carries more than one service: the bands each uses, any
that overlap, the coexistence element that combines them, and what the ONUs need.

A shared fiber can carry G-PON beside XGS-PON or NG-PON2, an RF video overlay and an OTDR's
monitoring wavelength, each in its own band (``data/pon.toml`` ``[[band]]``, from ITU-T
G.984.5, G.9807.1 and G.9805). ``wavelength_plan`` collects the bands of the services named,
flags any two that overlap or sit closer than ``guard_nm``, and finds the coexistence elements
(``[[coexistence_element]]``, the examples of G.9805 Appendix I: WDM1r and CEx) with a port
for every service, with the loss each port adds to that service's budget. G-PON's upstream
has three options: the regular 1260 to 1360 nm band overlaps XGS-PON's upstream, so G-PON
must use the reduced or narrow band to share a fiber with it (G.984.5 Table 1). Where G-PON
shares the fiber with anything else, its ONUs need a wavelength blocking filter (G.984.5
clause 8 sets the tolerance to the other services, not the filter).

The coexistence elements are examples, which G.9805 Appendix I says do not form part of the
Recommendation: their losses need validation against the data sheet of the part used.

>>> from ictdesign.network.pon import wavelength_plan
>>> p = wavelength_plan(["gpon", "xgs-pon"])
>>> p.passes, p.problems[0]
(False, 'gpon-up-regular (1260 to 1360 nm) overlaps xgs-pon-up (1260 to 1280 nm).')
>>> p = wavelength_plan(["gpon", "xgs-pon", "video"], gpon_upstream="reduced")
>>> p.passes, [c.slug for c in p.elements]
(True, ['wdm1r-video-otdr'])
>>> p.loss_db("wdm1r-video-otdr")
{'gpon': 1.0, 'xgs-pon': 1.5, 'video': 1.7}
>>> p.notes[0]
'G-PON ONUs need a wavelength blocking filter against the other services (G.984.5 clause 8).'
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import Literal

from ...data import rows
from .classes import PonError

GPON_UPSTREAM = ("regular", "reduced", "narrow")
Direction = Literal["downstream", "upstream", "both"]


@dataclass(frozen=True, slots=True)
class Band:
    """The wavelength range (nm) one service uses in one direction."""

    slug: str
    service: str
    direction: Direction
    low_nm: float
    high_nm: float
    option: str
    source: str

    def overlaps(self, other: Band, guard_nm: float = 0.0) -> bool:
        """Whether the two bands overlap, or come closer than ``guard_nm``."""
        return self.low_nm < other.high_nm + guard_nm and other.low_nm < self.high_nm + guard_nm

    def within(self, low_nm: float, high_nm: float) -> bool:
        return low_nm <= self.low_nm and self.high_nm <= high_nm


@dataclass(frozen=True, slots=True)
class Port:
    """One port of a coexistence element: the bands it passes and the most it loses."""

    name: str
    loss_db: float
    bands: tuple[tuple[float, float], ...]

    def carries(self, band: Band) -> bool:
        return any(band.within(lo, hi) for lo, hi in self.bands)


@dataclass(frozen=True, slots=True)
class CoexistenceElement:
    """A wavelength multiplexer that puts several services on one fiber (WDM1r, CEx)."""

    slug: str
    name: str
    ports: tuple[Port, ...]
    source: str

    def port_for(self, bands: Sequence[Band]) -> Port | None:
        """The port that carries every one of ``bands``, if one does."""
        return next((p for p in self.ports if all(p.carries(b) for b in bands)), None)


@cache
def _bands() -> dict[str, Band]:
    return {r["slug"]: Band(r["slug"], r["service"], r["direction"], float(r["low_nm"]),
                            float(r["high_nm"]), r.get("option", ""), r["source"])
            for r in rows("pon", "band")}  # fmt: skip


@cache
def _elements() -> dict[str, CoexistenceElement]:
    out = {}
    for r in rows("pon", "coexistence_element"):
        ports = tuple(Port(p["name"], float(p["loss_db"]),
                           tuple((float(lo), float(hi)) for lo, hi in p["bands"]))
                      for p in r["ports"])  # fmt: skip
        out[r["slug"]] = CoexistenceElement(r["slug"], r["name"], ports, r["source"])
    return out


def services() -> tuple[str, ...]:
    """Every service with bands in the data, in order."""
    return tuple(dict.fromkeys(b.service for b in _bands().values()))


def bands(service: str = "") -> tuple[Band, ...]:
    """Every band, or those of one service."""
    if service and service not in services():
        raise PonError(f"“{service}” is not a service (use {', '.join(services())}).")
    return tuple(b for b in _bands().values() if not service or b.service == service)


def coexistence_elements() -> tuple[CoexistenceElement, ...]:
    """Every example coexistence element in the data."""
    return tuple(_elements().values())


def coexistence_element(slug: str) -> CoexistenceElement:
    """One example coexistence element by its slug, such as ``"wdm1r"``."""
    found = _elements().get(slug)
    if found is None:
        raise PonError(f"“{slug}” is not a coexistence element (use "
                       f"{', '.join(_elements())}).")  # fmt: skip
    return found


@dataclass(frozen=True, slots=True)
class WavelengthPlan:
    """The services on one fiber, their bands, the clashes, and the elements that fit."""

    services: tuple[str, ...]
    bands: tuple[Band, ...]
    clashes: tuple[tuple[Band, Band], ...]
    elements: tuple[CoexistenceElement, ...]  # those with a port for every service

    def service_bands(self, service: str) -> tuple[Band, ...]:
        return tuple(b for b in self.bands if b.service == service)

    def loss_db(self, element: str) -> dict[str, float]:
        """The loss the element adds to each service's budget, by service."""
        e = coexistence_element(element)
        out = {}
        for s in self.services:
            port = e.port_for(self.service_bands(s))
            if port is None:
                raise PonError(f"{e.name} has no port for {s}.")
            out[s] = port.loss_db
        return out

    @property
    def problems(self) -> tuple[str, ...]:
        out = [f"{a.slug} ({a.low_nm:g} to {a.high_nm:g} nm) overlaps {b.slug} "
               f"({b.low_nm:g} to {b.high_nm:g} nm)." for a, b in self.clashes]  # fmt: skip
        if len(self.services) > 1 and not self.elements:
            out.append("No example coexistence element has a port for every service; give "
                       "the multiplexer's data sheet.")  # fmt: skip
        return tuple(out)

    @property
    def notes(self) -> tuple[str, ...]:
        out = []
        if "gpon" in self.services and len(self.services) > 1:
            out.append("G-PON ONUs need a wavelength blocking filter against the other services "
                       "(G.984.5 clause 8).")  # fmt: skip
        if "video" in self.services:
            out.append("The RF video overlay is downstream only and needs its own receiver at "
                       "each ONU.")  # fmt: skip
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.problems


def wavelength_plan(names: Sequence[str], *, gpon_upstream: str = "regular",
                    monitoring_nm: float | None = 1650.0,
                    guard_nm: float = 0.0) -> WavelengthPlan:  # fmt: skip
    """The wavelength plan of a fiber carrying the services ``names`` (``gpon``, ``xgs-pon``,
    ``ng-pon2``, ``video``, ``otdr``). G-PON's upstream takes its ``gpon_upstream`` option; an
    OTDR's band narrows to its ``monitoring_nm`` (``None`` for the whole 1625 to 1675 nm
    band). Bands closer than ``guard_nm`` count as overlapping."""
    if not names:
        raise PonError("Name at least one service.")
    if gpon_upstream not in GPON_UPSTREAM:
        raise PonError(f"“{gpon_upstream}” is not a G-PON upstream option (use "
                       f"{', '.join(GPON_UPSTREAM)}).")  # fmt: skip
    if guard_nm < 0:
        raise PonError("A guard band is not negative.")
    chosen = tuple(dict.fromkeys(names))
    picked: list[Band] = []
    for s in chosen:
        for b in bands(s):
            if b.option and b.option != gpon_upstream:
                continue
            if s == "otdr" and monitoring_nm is not None:
                if not b.low_nm <= monitoring_nm <= b.high_nm:
                    raise PonError(f"An OTDR at {monitoring_nm:g} nm is outside the monitoring "
                                   f"band ({b.low_nm:g} to {b.high_nm:g} nm).")  # fmt: skip
                b = Band(b.slug, s, b.direction, monitoring_nm, monitoring_nm, "", b.source)
            picked.append(b)
    clashes = tuple((a, b) for i, a in enumerate(picked) for b in picked[i + 1:]
                    if a.service != b.service and a.overlaps(b, guard_nm))  # fmt: skip

    def fits(e: CoexistenceElement) -> bool:
        # A port for every service, and no two services on the same port.
        ports = [e.port_for([b for b in picked if b.service == s]) for s in chosen]
        return all(ports) and len({p.name for p in ports if p}) == len(ports)

    found = tuple(e for e in coexistence_elements() if fits(e)) if len(chosen) > 1 else ()
    return WavelengthPlan(chosen, tuple(picked), clashes, found)


__all__ = [
    "GPON_UPSTREAM",
    "Band",
    "CoexistenceElement",
    "Port",
    "WavelengthPlan",
    "bands",
    "coexistence_element",
    "coexistence_elements",
    "services",
    "wavelength_plan",
]
