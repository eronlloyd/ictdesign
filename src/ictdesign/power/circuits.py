"""Branch circuits: a feed from a panel through its conductor to its loads, checked the way an
electrical engineer checks one. The feed is shaped as NetBox keeps a power feed, so a design
and its NetBox site agree (#324). Data from ``data/circuits.toml``.

**Feeds.** A ``Feed`` is a circuit at a panel: its voltage, its breaker or fuse rating, AC or
DC, single- or three-phase, and the share of its rating it may carry (``max_utilization_pct``,
80 % by default, as NetBox and the NEC's 125 % continuous load rule both have it). Its
available power is worked out as NetBox works it out:

>>> a = Feed("PP-1A-12", voltage_v=208, amperage_a=30, power_panel="PP-1A")
>>> a.rated_w, a.available_w
(6240, 4992)
>>> Feed("UPS-A-3", voltage_v=415, amperage_a=32, phase="three-phase").available_w
18401
>>> a.to_netbox()["max_utilization"], a.to_netbox()["available_power"]
(80, 4992)

**Circuits.** A ``Circuit`` is the feed, its conductor (from ``power.conductors``) and length,
and its loads. ``check()`` works out the current, the share of the rating used and the
voltage the run drops, and names what fails: a rating that isn't standard in the NEC
edition, a load over the feed's available power, a conductor whose ampacity
(``power.ampacity``) is under its protection or its load, more drop than the NEC's advice of
3 %, or a DC load left below its lowest voltage:

>>> from ictdesign.power.conductors import conductor
>>> c = Circuit(a, conductor("10 AWG Cu"), length_m=30, loads=[Load("A01", 4200)])
>>> r = c.calculate()
>>> r.current_a, r.utilization_pct, r.drop_v, r.drop_pct, r.passes
(20.19, 67.3, 3.97, 1.91, True)
>>> r.ampacity.termination_c, r.ampacity.allowable_a
(60, 30)
>>> big = Circuit(a, conductor("12 AWG Cu"), 45, loads=[Load("A02", 5200)]).calculate()
>>> for problem in big.failures:
...     print(problem)
PP-1A-12 carries 5200 W, over its 4992 W available (80 % of 30 A at 208 V).
PP-1A-12 drops 5.6 % over 45 m of 12 AWG Cu; NEC 210.19 advises at most 3 %.
PP-1A-12: 12 AWG Cu may have at most 20 A protection (NEC 240.4(D)), not 30 A.
PP-1A-12 needs 31.25 A (125 % of continuous); 12 AWG Cu carries 20 A (NEC 210.19(A)).

**Racks.** ``rack_feeds()`` puts a rack's planned draw (``spaces.racks.rack_report``) on its feeds:
with redundant A and B feeds each must carry the whole rack when the other fails, as rack
PDUs are fed; without redundancy the feeds share it.

>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01")
>>> rack.devices += [Device(device_type("server-1u"), u, name=f"srv-{u}") for u in (10, 11)]
>>> b = Feed("PP-1B-12", voltage_v=208, amperage_a=30, power_panel="PP-1B", kind="redundant")
>>> [(f.feed.name, f.load_w, f.utilization_pct) for f in rack_feeds(rack, [a, b])]
[('PP-1A-12', 800, 12.8), ('PP-1B-12', 800, 12.8)]

Voltage drop uses the conductor's DC resistance, which is close for branch circuits of 10 AWG
and smaller; a larger AC run's reactance adds to it. A conductor NEC 310.16 doesn't cover (a
metric size, or copper-clad steel) has no ampacity check; ``CircuitResult.ampacity`` is then
None. NEC 240.4(B)'s next size up is not applied. The ratings, rules and the 2023 edition's
values are from published summaries and are to be checked against the code (needs
validation).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from .._compat import renamed_function
from ..data import by_slug, rows
from ..errors import ICTDesignError
from ..precision import at_least, fmt, within
from .ampacity import Ampacity, AmpacityError, ampacity
from .conductors import Conductor, loop_ohm

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.racks import Rack


__all__ = ["CircuitError", "PHASES", "SUPPLIES", "EDITIONS", "standard_ratings",
           "protection_for", "Feed", "Load", "Circuit", "CircuitResult", "FeedLoad",
           "rack_feeds"]  # fmt: skip

PHASES = ("single-phase", "three-phase")
SUPPLIES = ("ac", "dc")
KINDS = ("primary", "redundant")
STATUSES = ("offline", "active", "planned", "failed")
EDITIONS = ("2026", "2023", "2020")
_SQRT3_NETBOX = 1.732  # NetBox's factor for three-phase available power (dcim/models/power.py)


class CircuitError(ICTDesignError):
    """A feed, load or circuit the inputs cannot describe."""


@cache
def _rules() -> dict[str, float]:
    return {r["slug"]: r["value"] for r in rows("circuits", "rule")}


@cache
def _ratings() -> dict[str, dict]:
    return by_slug("circuits", "rating_set")


def standard_ratings(edition: str = "2023", fuse: bool = False) -> tuple[int, ...]:
    """The standard ampere ratings of NEC 240.6(A) in ``edition``: for breakers, or with
    ``fuse`` also those standard for fuses only.

    Parameters
    ----------
    edition
        The NEC edition.
    fuse
        Whether to add the ratings standard for fuses only.

    Returns
    -------
    tuple[int, ...]
        The ratings, in amperes.

    Raises
    ------
    CircuitError
        The library has no ratings for that edition.
    """
    found = _ratings().get(f"nec-{edition}")
    if found is None:
        raise CircuitError(f"No ratings for the NEC {edition} edition (use "
                           f"{', '.join(EDITIONS)}).")  # fmt: skip
    out = set(found["breaker_a"]) | (set(found["fuse_only_a"]) if fuse else set())
    return tuple(sorted(out))


def protection_for(load_a: float, continuous: bool = True, *, edition: str = "2023",
                   fuse: bool = False) -> int:  # fmt: skip
    """The smallest standard rating for ``load_a``, at 125 % of it for a continuous load.

    Parameters
    ----------
    load_a
        The load.
    continuous
        Whether the load is continuous.
    edition
        The NEC edition.
    fuse
        Whether fuse-only ratings count.

    Returns
    -------
    int
        The rating, in amperes.

    Raises
    ------
    CircuitError
        The load is negative or over the largest rating.
    """
    if load_a < 0:
        raise CircuitError("A current cannot be negative.")
    need = load_a * (_rules()["continuous-load-factor"] if continuous else 1)
    for a in standard_ratings(edition, fuse):
        if at_least(a, need):
            return a
    raise CircuitError(f"{need:g} A is over the largest standard rating.")


@dataclass(frozen=True, slots=True)
class Feed:
    """A circuit at a panel, as NetBox keeps a power feed. ``voltage_v`` is line to line for
    three-phase; a -48 V DC feed may give its voltage as -48. ``amperage_a`` is the
    breaker's or fuse's rating."""

    name: str
    voltage_v: float
    amperage_a: float
    phase: str = "single-phase"
    supply: str = "ac"
    max_utilization_pct: float = 80
    power_panel: str = ""
    kind: str = "primary"  # NetBox's type: primary or redundant
    status: str = "planned"
    power_factor: float = 1.0  # of the loads, for AC current

    def __post_init__(self):
        for value, allowed, what in ((self.phase, PHASES, "phase"),
                                     (self.supply, SUPPLIES, "supply"),
                                     (self.kind, KINDS, "type"),
                                     (self.status, STATUSES, "status")):  # fmt: skip
            if value not in allowed:
                raise CircuitError(f"{self.name}: “{value}” is not a {what} "
                                   f"(use {', '.join(allowed)}).")  # fmt: skip
        if self.voltage_v == 0 or self.amperage_a <= 0:
            raise CircuitError(f"{self.name}: give a voltage and a rating above 0.")
        if self.voltage_v < 0 and self.supply == "ac":
            raise CircuitError(f"{self.name}: an AC voltage cannot be negative.")
        if not 0 < self.max_utilization_pct <= 100 or not 0 < self.power_factor <= 1:
            raise CircuitError(f"{self.name}: utilization is 1 to 100 % and power factor "
                               "0 to 1.")  # fmt: skip
        if self.supply == "dc" and self.phase != "single-phase":
            raise CircuitError(f"{self.name}: a DC feed has no phases.")

    @property
    def three_phase(self) -> bool:
        return self.phase == "three-phase"

    @property
    def rated_w(self) -> int:
        """Voltage times rating (times 1.732 for three-phase), as NetBox works it out."""
        va = abs(self.voltage_v) * self.amperage_a
        return round(va * _SQRT3_NETBOX) if self.three_phase else round(va)

    @property
    def available_w(self) -> int:
        """What the feed may carry: NetBox's ``available_power``."""
        va = abs(self.voltage_v) * self.amperage_a * self.max_utilization_pct / 100
        return round(va * _SQRT3_NETBOX) if self.three_phase else round(va)

    def current_a(self, load_w: float, voltage_v: float | None = None) -> float:
        """The line current for ``load_w``, at ``voltage_v`` (the feed's, by default)."""
        v = abs(voltage_v if voltage_v is not None else self.voltage_v)
        if self.supply == "dc":
            return load_w / v
        return load_w / ((math.sqrt(3) if self.three_phase else 1) * v * self.power_factor)

    def to_netbox(self) -> dict:
        """The feed as a NetBox ``dcim.power-feed`` payload, with the panel by name."""
        return {
            "name": self.name, "power_panel": {"name": self.power_panel}, "status": self.status,
            "type": self.kind, "supply": self.supply, "phase": self.phase,
            "voltage": round(self.voltage_v), "amperage": round(self.amperage_a),
            "max_utilization": round(self.max_utilization_pct),
            "available_power": self.available_w,
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class Load:
    """A load on a circuit: its planned draw, and for DC the lowest voltage it works at."""

    name: str
    draw_w: float
    min_v: float | None = None

    def __post_init__(self):
        if self.draw_w < 0:
            raise CircuitError(f"{self.name}: a draw cannot be negative.")


@dataclass(frozen=True, slots=True)
class CircuitResult:
    """A circuit worked out: current, utilization, drop, the voltage at the far end, and any
    problems."""

    circuit: Circuit
    load_w: float
    current_a: float
    utilization_pct: float  # of the rating
    drop_v: float
    drop_pct: float
    end_v: float  # at the far end, from the feed's voltage (the source's lowest, for DC)
    problems: tuple[str, ...]
    ampacity: Ampacity | None = None  # None where NEC 310.16 doesn't cover the conductor

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


@dataclass(frozen=True, slots=True)
class Circuit:
    """A feed, the conductor its run uses (``sets`` in parallel each way) and its loads.
    ``source_v`` is the voltage the run starts at when it isn't the feed's: a DC plant's
    lowest, for the worst case.

    The conductor's ampacity is checked as ``power.ampacity`` works it out, from its
    insulation (``insulation_c``, 90 °C as THHN by default), the room (``ambient_c``) and the
    current-carrying conductors with it (``current_carrying``), held to 60 °C terminations
    unless the equipment is ``marked_75``. Its loads are ``continuous`` (three hours or more,
    as ICT loads are) by default."""

    feed: Feed
    conductor: Conductor
    length_m: float
    loads: list[Load] = field(default_factory=list)
    sets: int = 1
    temperature_c: float = 20.0
    source_v: float | None = None
    max_drop_pct: float | None = None  # NEC 210.19's advice of 3 % by default
    edition: str = "2023"
    insulation_c: int = 90
    ambient_c: float = 30.0
    current_carrying: int = 2
    marked_75: bool = False
    continuous: bool = True

    def _ampacity(self, current: float) -> tuple[Ampacity | None, list[str]]:
        """The conductor's ampacity, and what fails against it: NEC 240.4 (the protection
        within the ampacity, and 240.4(D)'s small-conductor limits) and 210.19(A)(1) (the
        load, at 125 % when continuous, within the ampacity)."""
        f, c = self.feed, self.conductor
        try:
            a = ampacity(
                c,
                self.insulation_c,
                ambient_c=self.ambient_c,
                current_carrying=self.current_carrying,
                rating_a=f.amperage_a,
                marked_75=self.marked_75,
                edition=self.edition,
            )
        except AmpacityError:
            return None, []
        out = []
        if a.protection_max_a is not None and f.amperage_a > a.protection_max_a:
            out.append(f"{f.name}: {c.text} may have at most {a.protection_max_a} A "
                       f"protection (NEC 240.4(D)), not {f.amperage_a:g} A.")  # fmt: skip
        elif not within(f.amperage_a, a.allowable_a):
            out.append(f"{f.name}: {c.text} carries {a.allowable_a:g} A here, under its "
                       f"{f.amperage_a:g} A protection (NEC 240.4).")  # fmt: skip
        need = current * (_rules()["continuous-load-factor"] if self.continuous else 1)
        if not within(need, a.allowable_a):
            share = " (125 % of continuous)" if self.continuous else ""
            out.append(f"{f.name} needs {fmt(need, 'need_a')}{share}; {c.text} carries "
                       f"{a.allowable_a:g} A (NEC 210.19(A)).")  # fmt: skip
        return a, out

    def calculate(self) -> CircuitResult:
        """What the circuit carries, its voltage drop and its breaker, with what is wrong."""
        f = self.feed
        load = round(sum(ld.draw_w for ld in self.loads), 2)
        v = abs(self.source_v) if self.source_v is not None else abs(f.voltage_v)
        current = f.current_a(load, v)
        loop = loop_ohm(
            self.conductor, self.length_m, temperature_c=self.temperature_c, sets=self.sets
        )
        drop = current * loop * (math.sqrt(3) / 2 if f.three_phase else 1)
        limit = self.max_drop_pct if self.max_drop_pct is not None else _rules()["branch-drop-pct"]
        problems = []
        if round(f.amperage_a) not in standard_ratings(self.edition, fuse=f.supply == "dc"):
            problems.append(f"{f.name}: {f.amperage_a:g} A is not a standard rating in the "
                            f"NEC {self.edition} (240.6(A)).")  # fmt: skip
        if load > f.available_w:
            phase = " three-phase" if f.three_phase else ""
            problems.append(
                f"{f.name} carries {fmt(load, 'load_w')}, over its {f.available_w} W available "
                f"({f.max_utilization_pct:g} % of {f.amperage_a:g} A at {abs(f.voltage_v):g} V"
                f"{phase})."
            )
        drop_pct = 100 * drop / v
        if not within(drop_pct, limit):
            advice = "NEC 210.19 advises" if self.max_drop_pct is None else "the design allows"
            problems.append(f"{f.name} drops {fmt(drop_pct, 'drop_pct')} over {self.length_m:g} m "
                            f"of "
                            f"{self.conductor.text}; {advice} at most {limit:g} %.")  # fmt: skip
        found, failing = self._ampacity(current)
        problems += failing
        end = v - drop
        for ld in self.loads:
            if ld.min_v is not None and not at_least(end, abs(ld.min_v)):
                problems.append(f"{ld.name} gets {fmt(end, 'end_v')} at the far end; it needs "
                                f"at least "
                                f"{abs(ld.min_v):g} V.")  # fmt: skip
        used_pct = round(100 * current / f.amperage_a, 1)
        return CircuitResult(self, load, round(current, 2), used_pct, round(drop, 2),
                             round(drop_pct, 2), round(end, 2), tuple(problems),
                             found)  # fmt: skip

    check = renamed_function("check", calculate)  # the old name, until 0.8


@dataclass(frozen=True, slots=True)
class FeedLoad:
    """A feed with the share of a rack's load it carries."""

    feed: Feed
    load_w: float
    current_a: float
    utilization_pct: float  # of the rating
    problems: tuple[str, ...]

    @property
    def passes(self) -> bool:
        return not self.problems


def rack_feeds(rack: Rack, feeds: list[Feed], *, redundant: bool | None = None) -> list[FeedLoad]:
    """A rack's planned draw (``spaces.racks.rack_report``) on its ``feeds``. ``redundant`` (by
    default, when any feed is NetBox's *redundant* type) has each feed carry the whole rack, as
    A and B feeds do when one fails; otherwise the feeds share it evenly.

    Parameters
    ----------
    rack
        The rack.
    feeds
        Its feeds.
    redundant
        Whether each feed carries the whole rack; by the feeds' type by default.

    Returns
    -------
    list[FeedLoad]
        Each feed's load.

    Raises
    ------
    CircuitError
        The rack has no feed.
    """
    from ..spaces.racks import rack_report

    if not feeds:
        raise CircuitError("A rack needs at least one feed.")
    if redundant is None:
        redundant = any(f.kind == "redundant" for f in feeds)
    total = rack_report(rack).allocated_w
    share = total if redundant else total / len(feeds)
    out = []
    for f in feeds:
        current = f.current_a(share)
        problems: tuple[str, ...] = ()
        if share > f.available_w:
            problems = (f"{f.name} would carry {fmt(share, 'share_w')} of {rack.label}, over its "
                        f"{f.available_w} W available.",)  # fmt: skip
        out.append(FeedLoad(f, round(share, 2), round(current, 2),
                            round(100 * current / f.amperage_a, 1), problems))  # fmt: skip
    return out
