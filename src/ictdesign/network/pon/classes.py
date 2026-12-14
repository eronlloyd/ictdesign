"""PON systems and their optical path loss classes, from ``data/pon.toml``.

A ``System`` is one PON generation (GPON, XGS-PON) with its line rates and the wavelength range
of each direction. A ``PathClass`` is one of its optical path loss classes: the attenuation
range the ODN must fall in, and the launch power, sensitivity, overload and path penalty of the
OLT and the ONU in each direction, so a budget can give the power each receiver sees.
``DifferentialDistance`` is a category for the spread of fiber distance on one OLT port.

>>> c = path_class("xgs-pon-n1")
>>> c.range_db, c.system.name, c.downstream_nm, c.upstream_nm
((14.0, 29.0), 'XGS-PON', (1575.0, 1580.0), (1260.0, 1280.0))
>>> c.downstream.receiver_power_dbm(20.0)
(-18.0, -15.0)
>>> c.balanced
True
>>> [d.slug for d in differential_distances("xgs-pon")]
['dd20', 'dd40']
"""

from dataclasses import dataclass
from functools import cache
from typing import Literal

from ...data import rows
from ...optical.budget import OpticalError
from ...precision import close

Direction = Literal["downstream", "upstream"]


class PonError(OpticalError):
    """Anything ``network.pon`` refuses: a system, class or category the data does not define,
    a split plan it cannot build, or a value out of range. It is an ``OpticalError``, so code
    that caught that still catches it."""


@dataclass(frozen=True, slots=True)
class System:
    """A PON generation: its nominal line rates (Gbit/s) and each direction's wavelength
    range (nm), with the Recommendation that defines its physical layer."""

    slug: str
    name: str
    downstream_gbit_s: float
    upstream_gbit_s: float
    downstream_nm: tuple[float, float]
    upstream_nm: tuple[float, float]
    recommendation: str
    source: str
    max_logical_reach_km: float | None = None  # what the higher layers manage, if set


@dataclass(frozen=True, slots=True)
class Link:
    """One direction of a class: the transmitter's mean launched power range, the receiver's
    sensitivity and overload, and the maximum optical path penalty."""

    direction: Direction
    transmitter: Literal["olt", "onu"]
    launch_min_dbm: float
    launch_max_dbm: float
    sensitivity_dbm: float
    overload_dbm: float
    penalty_db: float

    @property
    def max_loss_db(self) -> float:
        """The most attenuation the link closes over: launch minimum, less sensitivity and
        penalty."""
        return self.launch_min_dbm - self.sensitivity_dbm - self.penalty_db

    @property
    def min_loss_db(self) -> float:
        """The least attenuation that keeps the receiver out of overload."""
        return self.launch_max_dbm - self.overload_dbm

    def receiver_power_dbm(self, loss_db: float) -> tuple[float, float]:
        """The (lowest, highest) mean power at the receiver over a path of ``loss_db``."""
        return self.launch_min_dbm - loss_db, self.launch_max_dbm - loss_db


@dataclass(frozen=True, slots=True)
class PathClass:
    """An optical path loss class: the attenuation range of the ODN between the OLT and the
    ONU, and the OLT-to-ONU (``downstream``) and ONU-to-OLT (``upstream``) links that close
    over it."""

    slug: str
    system: System
    name: str
    min_loss_db: float
    max_loss_db: float
    downstream: Link
    upstream: Link
    max_fiber_km: float
    min_orl_db: float
    upstream_band_nm: tuple[float, float] | None
    source: str

    @property
    def range_db(self) -> tuple[float, float]:
        return self.min_loss_db, self.max_loss_db

    @property
    def downstream_nm(self) -> tuple[float, float]:
        return self.system.downstream_nm

    @property
    def upstream_nm(self) -> tuple[float, float]:
        return self.upstream_band_nm or self.system.upstream_nm

    def link(self, direction: Direction) -> Link:
        if direction not in ("downstream", "upstream"):
            raise PonError(f"“{direction}” is not a direction (use downstream or upstream).")
        return self.downstream if direction == "downstream" else self.upstream

    @property
    def balanced(self) -> bool:
        """True when each direction's power budget closes over exactly the class's maximum
        loss, as the Recommendations set them."""
        return all(close(k.max_loss_db, self.max_loss_db)
                   for k in (self.downstream, self.upstream))  # fmt: skip


@dataclass(frozen=True, slots=True)
class DifferentialDistance:
    """A category for the largest difference in fiber distance between two ONUs on one OLT
    port, with the downstream path penalty it allows."""

    slug: str
    system: str
    max_km: float
    downstream_penalty_db: float
    source: str


@cache
def _systems() -> dict[str, System]:
    out = {}
    for r in rows("pon", "system"):
        out[r["slug"]] = System(
            r["slug"], r["name"], float(r["downstream_gbit_s"]), float(r["upstream_gbit_s"]),
            _band(r["downstream_nm"]), _band(r["upstream_nm"]), r["recommendation"], r["source"],
            float(r["max_logical_reach_km"]) if "max_logical_reach_km" in r else None,
        )  # fmt: skip
    return out


@cache
def _classes() -> dict[str, PathClass]:
    out = {}
    for r in rows("pon", "class"):
        down = Link("downstream", "olt", float(r["olt_launch_min_dbm"]),
                    float(r["olt_launch_max_dbm"]), float(r["onu_sensitivity_dbm"]),
                    float(r["onu_overload_dbm"]), float(r["downstream_penalty_db"]))  # fmt: skip
        up = Link("upstream", "onu", float(r["onu_launch_min_dbm"]),
                  float(r["onu_launch_max_dbm"]), float(r["olt_sensitivity_dbm"]),
                  float(r["olt_overload_dbm"]), float(r["upstream_penalty_db"]))  # fmt: skip
        out[r["slug"]] = PathClass(
            r["slug"], system(r["system"]), r["name"], float(r["min_loss_db"]),
            float(r["max_loss_db"]), down, up, float(r["max_fiber_km"]), float(r["min_orl_db"]),
            _band(r["upstream_nm"]) if "upstream_nm" in r else None, r["source"],
        )  # fmt: skip
    return out


def _band(raw) -> tuple[float, float]:
    low, high = raw
    return float(low), float(high)


def system(slug: str) -> System:
    """A PON system by its slug (``gpon``, ``xgs-pon``).

    Parameters
    ----------
    slug
        The system's slug.

    Returns
    -------
    System
        The system.
    """
    found = _systems().get(slug)
    if found is None:
        raise PonError(f"“{slug}” is not a PON system (use {', '.join(_systems())}).")
    return found


def systems() -> tuple[System, ...]:
    """Every PON system in ``data/pon.toml``."""
    return tuple(_systems().values())


def path_class(slug: str) -> PathClass:
    """An optical path loss class by its slug (``gpon-b-plus``, ``xgs-pon-n1`` …).

    Parameters
    ----------
    slug
        The class's slug.

    Returns
    -------
    PathClass
        The class.
    """
    found = _classes().get(slug)
    if found is None:
        raise PonError(f"“{slug}” is not a PON class (use {', '.join(_classes())}).")
    return found


def path_classes(system_slug: str = "") -> tuple[PathClass, ...]:
    """Every class, or those of one system.

    Parameters
    ----------
    system_slug
        A system's slug; every system by default.

    Returns
    -------
    tuple[PathClass, ...]
        The classes.
    """
    if system_slug:
        system(system_slug)
    return tuple(c for c in _classes().values()
                 if not system_slug or c.system.slug == system_slug)  # fmt: skip


def differential_distances(system_slug: str) -> tuple[DifferentialDistance, ...]:
    """The differential distance categories of a system, smallest first.

    Parameters
    ----------
    system_slug
        The system's slug.

    Returns
    -------
    tuple[DifferentialDistance, ...]
        The categories, smallest first.
    """
    system(system_slug)
    found = [
        DifferentialDistance(r["slug"], r["system"], float(r["max_km"]),
                             float(r["downstream_penalty_db"]), r["source"])
        for r in rows("pon", "differential_distance")
        if r["system"] == system_slug
    ]  # fmt: skip
    return tuple(sorted(found, key=lambda d: d.max_km))


__all__ = [
    "DifferentialDistance",
    "Direction",
    "Link",
    "PathClass",
    "PonError",
    "System",
    "differential_distances",
    "path_class",
    "path_classes",
    "system",
    "systems",
]
