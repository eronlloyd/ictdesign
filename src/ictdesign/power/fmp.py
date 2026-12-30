"""Fault managed power: NEC Class 4 systems (Article 726, UL 1400-1 and -2), a transmitter
sending power in pulses down a pair to a receiver that turns it back into ordinary DC near the
load (#324). Data from ``data/fmp.toml``; VoltServer's Digital Electricity is the first source.

**The equipment.** A transmitter's channels each feed one pair, and a receiver takes one or
more of them. The two are listed together as one system (NEC 726.170), so a design pairs only
one maker's:

>>> tx = transmitter("voltserver-pcx500e-ac")
>>> tx.model, tx.nominal_v, tx.channel_max_a, tx.channels
('PCX500E-AC', 336, 3.0, 24)
>>> rx = receiver("voltserver-rx54-300")
>>> rx.model, rx.min_v, rx.output_v, rx.output_w
('RX54-300', 310, 55, 300)

**A link.** ``link()`` checks one run from a transmitter to a receiver. The transmitter holds
its channels at its nominal voltage; the run drops it, and the receiver needs at least its
lowest input voltage. The current a pair can carry is the smallest of the transmitter's and
the receiver's channel limits, the cable's FMP-XXA marking (for 18 to 24 AWG), and what keeps
the receiver above its lowest voltage; the power it delivers is that current times the
voltage left at the receiver:

>>> from ictdesign.power.conductors import conductor
>>> r = link("AP-ROOF", tx, rx, "CL4R", conductor("16 AWG Cu"), 500, load_w=250,
...          space="riser", rated_a=3.0)
>>> r.loop_ohm, r.current_a, r.receiver_v, r.max_w, r.passes
(13.17, 0.81, 325.35, 612.0, True)

The checks follow the code: 450 V peak at most, a cable type listed for the space it runs
through (a plenum cable may stand in for a riser or general one), conductors from 24 to 6 AWG,
a current rating on 18 to 24 AWG cable, nothing else powered in the same cable or raceway, and
one maker. NEC 2023 keeps Class 4 out of dwelling units; the 2026 drafts permit it:

>>> from textwrap import fill
>>> far = link("CAM-9", tx, rx, "CL4", conductor("22 AWG Cu"), 900, load_w=280,
...            space="plenum", shares_with=["L1-12"])
>>> for problem in far.failures:
...     print(fill(problem, 90))
CAM-9: CL4 cable is not listed for a plenum space (use CL4P).
CAM-9: give the cable's FMP-XXA current rating: 22 AWG Class 4 cable is marked with one.
CAM-9: shares a cable or raceway with L1-12; NEC 726.136 keeps Class 4 circuits apart from
other power circuits.
CAM-9: 280 W needs 1.64 A; 900 m of 22 AWG Cu carries 0.27 A at most (more leaves the
receiver below 310 V).

**A transmitter's load.** ``transmitter_check()`` adds its links up against its channels and
its power with the spare power module out:

>>> transmitter_check(tx, [r]).load_w, transmitter_check(tx, [r]).passes
(271.77, True)

The code values are from published summaries of NFPA 70 and UL 1400 (both paid), and the
equipment values from the makers' datasheets. A maker's own distance tables govern a design.
"""

from dataclasses import dataclass
from functools import cache
from math import sqrt

from .._compat import keywords
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt, within
from .conductors import Conductor, loop_ohm

__all__ = [
    "FMPError",
    "Transmitter",
    "Receiver",
    "CableType",
    "Edition",
    "transmitters",
    "transmitter",
    "receivers",
    "receiver",
    "cable_types",
    "cable_type",
    "edition",
    "rule",
    "LinkResult",
    "link",
    "TransmitterResult",
    "transmitter_check",
]

SPACES = ("plenum", "riser", "general")
_DEFAULT_EFFICIENCY = 0.95  # a planning value for a receiver's conversion: take the maker's


class FMPError(ICTDesignError):
    """A Class 4 system that cannot be worked out as given."""


@dataclass(frozen=True, slots=True)
class Transmitter:
    """A Class 4 transmitter: its output voltage, the most current per channel, its channels,
    and its power with and without its spare power module."""

    slug: str
    maker: str
    model: str
    nominal_v: float
    min_v: float
    max_v: float
    channel_max_a: float
    channels: int
    total_kw: float
    redundant_kw: float
    source: str


@dataclass(frozen=True, slots=True)
class Receiver:
    """A Class 4 receiver: its input voltage window, its channels and the most current each
    takes (and all of them together), and its output voltage and power."""

    slug: str
    maker: str
    model: str
    min_v: float
    max_v: float
    channels: int
    output_v: float
    output_w: float
    source: str
    channel_max_a: float | None = None
    total_max_a: float | None = None


@dataclass(frozen=True, slots=True)
class CableType:
    """A Class 4 cable type (UL 1400-2), the space it is listed for and the types it may stand
    in for."""

    slug: str
    space: str
    substitutes: tuple[str, ...]
    source: str

    def allowed_in(self, space: str) -> bool:
        """Whether the type may run through ``space``: plenum, riser or general."""
        return space == self.space or any(cable_type(s).space == space for s in self.substitutes)


@dataclass(frozen=True, slots=True)
class Edition:
    """What an NEC edition says that differs for Class 4: dwelling units, and the sections
    that keep Class 4 apart from other power circuits."""

    slug: str
    dwelling_units: bool
    separation: str
    source: str


@cache
def _table(name: str) -> dict[str, dict]:
    return by_slug("fmp", name)


def transmitters() -> list[Transmitter]:
    """Every transmitter in the data."""
    return [Transmitter(**r) for r in _table("transmitter").values()]


def transmitter(slug: str) -> Transmitter:
    """A transmitter by its slug, such as ``"voltserver-pcx500e-ac"``.

    Parameters
    ----------
    slug
        The transmitter's slug.

    Returns
    -------
    Transmitter
        The transmitter.

    Raises
    ------
    FMPError
        No transmitter has that slug.
    """
    found = _table("transmitter").get(slug.strip().lower())
    if found is None:
        raise FMPError(f"“{slug}” is not a transmitter (use {', '.join(_table('transmitter'))}).")
    return Transmitter(**found)


def receivers() -> list[Receiver]:
    """Every receiver in the data."""
    return [Receiver(**r) for r in _table("receiver").values()]


def receiver(slug: str) -> Receiver:
    """A receiver by its slug, such as ``"voltserver-rx54-300"``.

    Parameters
    ----------
    slug
        The receiver's slug.

    Returns
    -------
    Receiver
        The receiver.

    Raises
    ------
    FMPError
        No receiver has that slug.
    """
    found = _table("receiver").get(slug.strip().lower())
    if found is None:
        raise FMPError(f"“{slug}” is not a receiver (use {', '.join(_table('receiver'))}).")
    return Receiver(**found)


def cable_types() -> list[CableType]:
    """The Class 4 cable types: CL4P, CL4R and CL4."""
    return [cable_type(s) for s in _table("cable_type")]


def cable_type(slug: str) -> CableType:
    """A Class 4 cable type: ``"CL4P"``, ``"CL4R"`` or ``"CL4"``.

    Parameters
    ----------
    slug
        ``CL4P``, ``CL4R`` or ``CL4``.

    Returns
    -------
    CableType
        The cable type.

    Raises
    ------
    FMPError
        The slug is not one of those.
    """
    found = _table("cable_type").get(slug.strip().upper())
    if found is None:
        raise FMPError(f"“{slug}” is not a Class 4 cable type (use "
                       f"{', '.join(_table('cable_type'))}).")  # fmt: skip
    return CableType(found["slug"], found["space"], tuple(found["substitutes"]), found["source"])


def edition(slug: str = "2023") -> Edition:
    """What NEC ``slug`` (``"2023"`` or ``"2026"``) says that differs for Class 4.

    Parameters
    ----------
    slug
        ``2023`` or ``2026``.

    Returns
    -------
    Edition
        The edition's Class 4 rules.

    Raises
    ------
    FMPError
        The slug is not one of those.
    """
    found = _table("edition").get(str(slug))
    if found is None:
        raise FMPError(f"“{slug}” is not an NEC edition with Class 4 (use "
                       f"{', '.join(_table('edition'))}).")  # fmt: skip
    return Edition(**found)


def rule(slug: str) -> float:
    """A Class 4 limit: ``"max-voltage-peak-v"``, ``"min-conductor-awg"``,
    ``"max-conductor-awg"`` or ``"rated-current-max-awg"``.

    Parameters
    ----------
    slug
        The limit's slug.

    Returns
    -------
    float
        The limit.

    Raises
    ------
    FMPError
        No limit has that slug.
    """
    found = _table("rule").get(slug)
    if found is None:
        raise FMPError(f"“{slug}” is not a Class 4 rule (use {', '.join(_table('rule'))}).")
    return found["value"]


def _awg(c: Conductor) -> int | None:
    """The conductor's AWG number, or None for sizes larger than 1 AWG or not in AWG."""
    g = c.size.gauge
    return int(g) if c.size.system == "awg" and g and g.isdigit() else None


@dataclass(frozen=True, slots=True)
class LinkResult:
    """One Class 4 link checked: the run, the current it carries, the voltage left at the
    receiver, the most it could deliver, and what fails."""

    name: str
    transmitter: Transmitter
    receiver: Receiver
    cable: CableType
    conductor: Conductor
    length_m: float
    load_w: float
    channels: int
    loop_ohm: float  # one pair, out and back
    channel_limit_a: float  # the most one channel may carry, from the equipment and cable
    current_a: float  # per channel, for the load
    receiver_v: float  # at the receiver, carrying the load
    max_w: float  # the most the channels deliver into the receiver
    input_w: float  # what the transmitter sends: the load, conversion loss and the run's loss
    problems: tuple[str, ...]

    @property
    def short(self) -> bool:
        """Whether the load needs more current than the link can carry."""
        return self.current_a > self.channel_limit_a

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


@keywords(
    "channels",
    "space",
    "rated_a",
    "shares_with",
    "dwelling_unit",
    "nec",
    "efficiency",
    "temperature_c",
)
def link(name: str, transmitter: Transmitter, receiver: Receiver, cable: str | CableType,
         conductor: Conductor, length_m: float, load_w: float, *, channels: int = 1,
         space: str = "general", rated_a: float | None = None,
         shares_with: list[str] | tuple[str, ...] = (), dwelling_unit: bool = False,
         nec: str = "2023", efficiency: float = _DEFAULT_EFFICIENCY,
         temperature_c: float = 20.0) -> LinkResult:  # fmt: skip
    """One Class 4 run from ``transmitter`` to ``receiver`` over ``channels`` pairs of
    ``conductor``, ``length_m`` long, of ``cable`` type through a ``space`` (plenum, riser or
    general), feeding ``load_w`` at the receiver's output. ``rated_a`` is the cable's FMP-XXA
    marking; ``shares_with`` names other power circuits in the same cable or raceway.

    Parameters
    ----------
    name
        The link's name.
    transmitter
        The transmitter.
    receiver
        The receiver.
    cable
        The cable type, or its slug.
    conductor
        Each pair's conductor.
    length_m
        The run's length.
    load_w
        The load at the receiver's output.
    channels
        The pairs, one per channel.
    space
        ``plenum``, ``riser`` or ``general``.
    rated_a
        The cable's FMP-XXA current rating.
    shares_with
        Other power circuits in the same cable or raceway.
    dwelling_unit
        Whether the run is in a dwelling unit.
    nec
        The NEC edition.
    efficiency
        The receiver's conversion efficiency.
    temperature_c
        The conductors' temperature.

    Returns
    -------
    LinkResult
        The link's result.

    Raises
    ------
    FMPError
        The space is not one of those, or a value is out of range.
    """
    if space not in SPACES:
        raise FMPError(f"“{space}” is not a space (use {', '.join(SPACES)}).")
    if length_m <= 0 or load_w < 0 or channels < 1 or not 0 < efficiency <= 1:
        raise FMPError(f"{name}: give a length above 0 m, a load of 0 W or more, at least one "
                       "channel and an efficiency from 0 to 1.")  # fmt: skip
    ct = cable if isinstance(cable, CableType) else cable_type(cable)
    ed = edition(nec)
    problems: list[str] = []

    def fail(text: str) -> None:
        problems.append(f"{name}: {text}")

    if transmitter.max_v > rule("max-voltage-peak-v"):
        fail(f"the transmitter's {transmitter.max_v:g} V is over Class 4's "
             f"{rule('max-voltage-peak-v'):g} V peak.")  # fmt: skip
    if transmitter.maker != receiver.maker:
        fail(f"a {transmitter.maker} transmitter and a {receiver.maker} receiver are not listed "
             "together; NEC 726.170 lists Class 4 equipment as one system.")  # fmt: skip
    if not ct.allowed_in(space):
        use = next(t.slug for t in cable_types() if t.space == space)
        fail(f"{ct.slug} cable is not listed for a {space} space (use {use}).")
    awg = _awg(conductor)
    small, large = rule("min-conductor-awg"), rule("max-conductor-awg")
    if awg is None or not large <= awg <= small:
        fail(f"{conductor.text} is outside Class 4 cable's {small:g} to {large:g} AWG.")
    rated = awg is not None and rule("rated-current-max-awg") <= awg <= small
    if rated and rated_a is None:
        fail(f"give the cable's FMP-XXA current rating: {conductor.size.text} Class 4 cable "
             "is marked with one.")  # fmt: skip
    if shares_with:
        fail(f"shares a cable or raceway with {', '.join(shares_with)}; NEC {ed.separation} "
             "keeps Class 4 circuits apart from other power circuits.")  # fmt: skip
    if dwelling_unit and not ed.dwelling_units:
        fail(f"NEC {ed.slug} does not permit Class 4 in a dwelling unit (the 2026 edition does).")
    if channels > receiver.channels:
        fail(f"{channels} channels into the {receiver.model}, which takes {receiver.channels}.")
    if load_w > receiver.output_w:
        fail(f"{load_w:g} W is more than the {receiver.model}'s {receiver.output_w:g} W.")

    r = round(loop_ohm(conductor, length_m, temperature_c=temperature_c), 2)
    v = transmitter.nominal_v
    limits = [transmitter.channel_max_a]
    if receiver.channel_max_a is not None:
        limits.append(receiver.channel_max_a)
    if receiver.total_max_a is not None:
        limits.append(receiver.total_max_a / channels)
    if rated and rated_a is not None:
        limits.append(rated_a)
    gear_a = min(limits)
    drop_a = (v - receiver.min_v) / r  # keeps the receiver above its lowest voltage
    peak_a = v / (2 * r)  # past this, more current delivers less power
    limit_a = min(gear_a, drop_a, peak_a)
    max_w = round(channels * limit_a * (v - limit_a * r), 2)

    need_w = load_w / efficiency / channels  # into the receiver, per channel
    disc = v * v - 4 * r * need_w
    current = (v - sqrt(disc)) / (2 * r) if disc >= 0 else peak_a
    if not within(current, limit_a):
        if limit_a == drop_a:
            why = f"more leaves the receiver below {receiver.min_v:g} V"
        elif limit_a == peak_a:
            why = "more current delivers less power"
        elif rated and limit_a == rated_a:
            why = f"the cable's FMP-{rated_a:g}A rating"
        else:
            why = "the transmitter's and receiver's channel limits"
        per = " per channel" if channels > 1 else ""
        fail(f"{load_w:g} W needs {fmt(current, 'current_a')}{per}; {length_m:g} m of "
             f"{conductor.text} "
             f"carries {fmt(limit_a, 'limit_a')}{per} at most ({why}).")  # fmt: skip
    receiver_v = round(v - current * r, 2)
    input_w = round(channels * current * v, 2)
    return LinkResult(name, transmitter, receiver, ct, conductor, length_m, load_w, channels,
                      r, round(limit_a, 2), round(current, 2), receiver_v, max_w, input_w,
                      tuple(problems))  # fmt: skip


@dataclass(frozen=True, slots=True)
class TransmitterResult:
    """A transmitter against the links it feeds."""

    transmitter: Transmitter
    channels: int
    load_w: float
    capacity_w: float
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


@keywords("redundant")
def transmitter_check(transmitter: Transmitter, links: list[LinkResult],
                      *, redundant: bool = True) -> TransmitterResult:  # fmt: skip
    """The transmitter's channels and power, with its spare power module out when
    ``redundant``, against every link's channels and input power; with the links' own
    problems.

    Parameters
    ----------
    transmitter
        The transmitter.
    links
        Its links' results.
    redundant
        Whether to take its spare power module out.

    Returns
    -------
    TransmitterResult
        The transmitter's result.
    """
    used = sum(r.channels for r in links)
    load = round(sum(r.input_w for r in links), 2)
    capacity = (transmitter.redundant_kw if redundant else transmitter.total_kw) * 1000
    problems = [p for r in links for p in r.problems]
    if used > transmitter.channels:
        problems.append(f"{transmitter.model} has {transmitter.channels} channels; the links "
                        f"use {used}.")  # fmt: skip
    if load > capacity:
        spare = " with its spare power module out" if redundant else ""
        problems.append(f"{transmitter.model} sends {load:g} W; it gives {capacity:g} W{spare}.")
    return TransmitterResult(transmitter, used, load, capacity, tuple(problems))
