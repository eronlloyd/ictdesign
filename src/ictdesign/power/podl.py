"""Power over Data Lines (PoDL): power on the one pair of a single-pair Ethernet (SPE) link,
IEEE 802.3 Clause 104 (#324). Classes 0 to 9 come from IEEE 802.3bu for 100BASE-T1 and
1000BASE-T1, and classes 10 to 15 from IEEE 802.3cg for 10BASE-T1L, where they are also
called SPoE. Data from ``data/podl.toml``.

**Classes.** Each class sets the PSE's voltage range, the most current it sources, and the
power the powered device (PD) may draw:

>>> c = podl_class(12)
>>> c.standard, c.pse_min_v, c.max_a, c.pd_w
('IEEE 802.3cg', 20, 0.632, 8.4)

**A port.** ``port()`` checks a PD on a run of one pair, worst case: the PSE at the bottom of
its range, and the run's loop resistance. The PD's power sets the current, which must stay
within the class's limit. A class's power and current fix how much loop resistance it can
work over (``max_loop_ohm``):

>>> from ictdesign.power.conductors import conductor
>>> r = port(12, conductor("18 AWG Cu"), 150)
>>> r.loop_ohm, r.max_loop_ohm, r.current_a, r.pd_v, r.passes
(6.28, 10.62, 0.5, 16.87, True)
>>> for problem in port(12, conductor("18 AWG Cu"), 400).failures:
...     print(problem)
Class 12 over 400 m of 18 AWG Cu: 16.76 Ω of loop, over the 10.62 Ω the class works to.

``smallest_class()`` picks the lowest class of a standard that powers a PD over a run. A
5 W PD at 1 km needs one of the 55 V classes, because 24 V ones lose too much on the way:

>>> smallest_class(5, conductor("18 AWG Cu"), 1000).number
13

The values are from TI's tabulation of IEEE 802.3 Table 104-1, to be checked against the
standard. A PD's own class (what it requests in classification) governs.
"""

from dataclasses import dataclass
from functools import cache
from math import sqrt

from .._compat import keywords
from ..data import rows
from ..errors import ICTDesignError
from ..precision import within
from .conductors import Conductor, loop_ohm

__all__ = ["PodlError", "PodlClass", "podl_classes", "podl_class", "PortResult", "port",
           "smallest_class"]  # fmt: skip

STANDARDS = ("IEEE 802.3bu", "IEEE 802.3cg")


class PodlError(ICTDesignError):
    """A PoDL port that cannot be worked out as given."""


@dataclass(frozen=True, slots=True)
class PodlClass:
    """A PoDL power class: the PSE's voltage range, the most current it sources, the least
    power it provides and the power the PD may draw."""

    slug: str  # class-0 to class-15
    standard: str
    pse_min_v: float
    pse_max_v: float
    max_a: float
    pse_w: float
    pd_w: float
    source: str

    @property
    def number(self) -> int:
        return int(self.slug.removeprefix("class-"))

    @property
    def max_loop_ohm(self) -> float:
        """The most loop resistance over which the class's current still delivers its PD
        power from the PSE's lowest voltage: (V·I − P) / I²."""
        return round((self.pse_min_v * self.max_a - self.pd_w) / self.max_a**2, 2)


@cache
def _classes() -> dict[int, PodlClass]:
    found = (PodlClass(**r) for r in rows("podl", "class"))
    return {c.number: c for c in found}


def podl_classes(standard: str | None = None) -> list[PodlClass]:
    """The PoDL classes, of one standard (``"IEEE 802.3bu"`` or ``"IEEE 802.3cg"``) if
    given.

    Parameters
    ----------
    standard
        ``IEEE 802.3bu`` or ``IEEE 802.3cg``; both by default.

    Returns
    -------
    list[PodlClass]
        The classes.

    Raises
    ------
    PodlError
        The standard is not one of those.
    """
    if standard is not None and standard not in STANDARDS:
        raise PodlError(f"“{standard}” is not a PoDL standard (use {', '.join(STANDARDS)}).")
    return [c for c in _classes().values() if standard in (None, c.standard)]


def podl_class(number: int | PodlClass) -> PodlClass:
    """A PoDL class by its number, 0 to 15.

    Parameters
    ----------
    number
        The class's number, or a class.

    Returns
    -------
    PodlClass
        The class.

    Raises
    ------
    PodlError
        The number is not 0 to 15.
    """
    if isinstance(number, PodlClass):
        return number
    found = _classes().get(number)
    if found is None:
        raise PodlError(f"“{number}” is not a PoDL class (use 0 to 15).")
    return found


@dataclass(frozen=True, slots=True)
class PortResult:
    """A PoDL port checked: the run, the current the PD draws, the voltage it gets, and what
    fails."""

    cls: PodlClass
    conductor: Conductor
    length_m: float
    pd_w: float
    loop_ohm: float
    max_loop_ohm: float
    current_a: float
    pd_v: float
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


@keywords("pd_w", "temperature_c")
def port(cls: int | PodlClass, conductor: Conductor, length_m: float,
         *, pd_w: float | None = None, temperature_c: float = 20.0) -> PortResult:  # fmt: skip
    """A PD of class ``cls`` drawing ``pd_w`` (the class's PD power by default) at the end of
    one pair of ``conductor``, ``length_m`` long, from the PSE's lowest voltage.

    Parameters
    ----------
    cls
        The class, or its number.
    conductor
        The pair's conductor.
    length_m
        The run's length.
    pd_w
        The PD's draw; the class's PD power by default.
    temperature_c
        The conductors' temperature.

    Returns
    -------
    PortResult
        The port's result.

    Raises
    ------
    PodlError
        The length is not above 0, or the draw is negative.
    """
    c = podl_class(cls)
    if length_m <= 0:
        raise PodlError("A run is longer than 0 m.")
    pd_w = c.pd_w if pd_w is None else pd_w
    if pd_w < 0:
        raise PodlError("A PD's power cannot be negative.")
    r = round(loop_ohm(conductor, length_m, temperature_c=temperature_c), 2)
    v = c.pse_min_v
    problems: list[str] = []
    where = f"Class {c.number} over {length_m:g} m of {conductor.text}"
    if pd_w > c.pd_w:
        problems.append(f"{where}: {pd_w:g} W is more than the class's {c.pd_w:g} W.")
    disc = v * v - 4 * r * pd_w
    current = (v - sqrt(disc)) / (2 * r) if disc >= 0 else v / (2 * r)
    if disc < 0 or not within(current, c.max_a):
        problems.append(f"{where}: {r:g} Ω of loop, over the {c.max_loop_ohm:g} Ω the class "
                        "works to.")  # fmt: skip
    return PortResult(c, conductor, length_m, pd_w, r, c.max_loop_ohm, round(current, 2),
                      round(v - current * r, 2), tuple(problems))  # fmt: skip


@keywords("standard")
def smallest_class(pd_w: float, conductor: Conductor, length_m: float,
                   *, standard: str = "IEEE 802.3cg") -> PodlClass:  # fmt: skip
    """The lowest class of ``standard`` whose PD power covers ``pd_w`` and that powers it
    over the run.

    Parameters
    ----------
    pd_w
        The PD's draw.
    conductor
        The pair's conductor.
    length_m
        The run's length.
    standard
        ``IEEE 802.3bu`` or ``IEEE 802.3cg``.

    Returns
    -------
    PodlClass
        The class.

    Raises
    ------
    PodlError
        No class of the standard powers the PD over the run.
    """
    for c in podl_classes(standard):
        if c.pd_w >= pd_w and port(c, conductor, length_m, pd_w=pd_w).passes:
            return c
    raise PodlError(f"No {standard} class powers {pd_w:g} W over {length_m:g} m of "
                    f"{conductor.text}.")  # fmt: skip
