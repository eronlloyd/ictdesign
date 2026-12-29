"""Power over Ethernet endpoints: the PSE types a switch port can be, the power classes a
powered device (PD) asks for, and the ``Port`` and ``Switch`` a design is made of. Data from
``data/poe.toml``; the first part of #135.

The calculations on them, each port's power after cable loss, a switch's budget and supply,
and bundle heating, are in ``power.poe`` (#324). Their names still import from here, so code
written before the move keeps working.

**Types and classes.** A PSE (the switch port) is Type 1 to 4 (IEEE 802.3af, 802.3at and
802.3bt) and powers two or four pairs; a PD asks for a power class, 0 to 8. Each class has the
most a PD may draw (``pd_w``) and what a PSE allocates for it over a worst-case channel
(``pse_w``):

>>> power_class(8).pd_w, power_class(8).pse_w, pse_type("802.3bt Type 4").min_v
(71.3, 90.0, 52)
>>> class_for(40).number
5

**Ports and switches.** A ``Port`` is one powered device on its cable: its class or draw,
the cable's gauge, length and temperature, its cords and its priority. A ``Switch`` is a PoE
budget with its PSE type, its own draw and its supply's efficiency:

>>> p = Port("AP-1", draw_w=40, length_m=90, cord_m=5)
>>> p.power_class.number, p.pd_w, round(p.conductor_ohm(), 2)
(5, 40, 8.0)
>>> Switch("IDF-2 SW1", budget_w=400, pse="Type 4", base_w=60).psu_efficiency
0.9

The voltage, current and class values come from the Ethernet Alliance's free 802.3bt overview
and are tracked for checking against IEEE 802.3 in a needs-validation issue (#82).
"""

import re
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError

__all__ = ["PoEError", "PseType", "PowerClass", "pse_type", "power_class", "class_for",
           "Port", "Switch"]  # fmt: skip

_DEFAULT_PSU_EFFICIENCY = 0.9  # a planning value: take the switch's own figure where given
DEFAULT_POWER_FACTOR = 0.95

# The calculations moved to power.poe (#324); these names still import from here.
MOVED = ("METHODS", "W_TO_BTU_PER_H", "conductor_resistance_ohm", "pse_power_w", "PortResult",
         "port", "BudgetResult", "budget", "TEMPERATURE_RISE_LIMIT_C", "NEC_EXEMPT_A",
         "NEC_HALF_CONDUCTORS", "NEC_RATINGS_C", "NEC_AMBIENT_C", "MAX_BUNDLE", "Installation",
         "installation", "BundleResult", "nec_ampacity_a", "nec_applies", "bundle",
         "max_bundle", "derated_horizontal_m")  # fmt: skip


def __getattr__(name: str):
    if name in MOVED:
        from ..power import poe

        return getattr(poe, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class PoEError(ICTDesignError):
    """An unknown type or class, or a port the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class PseType:
    """A PSE type (1 to 4): its voltage range, pairs, highest class, the channel it is
    designed for and its current per pair set."""

    slug: str
    name: str
    standard: str
    min_v: float
    max_v: float
    pairs: int
    max_class: int
    channel_ohm: float  # the worst-case loop resistance of one pair set
    max_current_a: float  # per pair set
    source: str


@dataclass(frozen=True, slots=True)
class PowerClass:
    """A PD power class: what the device may draw and what the PSE allocates for it."""

    number: int
    pd_w: float
    pse_w: float
    four_pair: bool
    source: str


@cache
def _types() -> dict[str, PseType]:
    return {r["slug"]: PseType(**r) for r in rows("poe", "pse_type")}


@cache
def _classes() -> dict[int, PowerClass]:
    out = {}
    for r in rows("poe", "power_class"):
        r = dict(r)
        n = int(r.pop("slug"))
        out[n] = PowerClass(number=n, **r)
    return out


def pse_type(name: str | int) -> PseType:
    """A PSE type by number or name: ``4``, ``"Type 4"``, ``"type4"``, ``"802.3bt Type 4"``.

    Parameters
    ----------
    name
        The type's number or name.

    Returns
    -------
    PseType
        The PSE type.
    """
    m = re.search(r"([1-4])\s*$", str(name).strip())
    found = _types().get(f"type{m[1]}") if m else None
    if found is None:
        raise PoEError(f"“{name}” is not a PSE type (use Type 1, 2, 3 or 4).")
    return found


def power_class(number: int) -> PowerClass:
    """A PD power class, 0 to 8.

    Parameters
    ----------
    number
        The class, 0 to 8.

    Returns
    -------
    PowerClass
        The class.
    """
    found = _classes().get(number)
    if found is None:
        raise PoEError(f"“{number}” is not a power class (use 0 to 8).")
    return found


def class_for(draw_w: float) -> PowerClass:
    """The lowest class (1 to 8) whose PD power covers ``draw_w``.

    Parameters
    ----------
    draw_w
        The PD's draw.

    Returns
    -------
    PowerClass
        The class.
    """
    for n in range(1, 9):
        if power_class(n).pd_w >= draw_w:
            return power_class(n)
    raise PoEError(f"{draw_w:g} W is more than Class 8 gives ({power_class(8).pd_w:g} W).")


@dataclass(frozen=True, slots=True)
class Port:
    """A powered device on one switch port. Give its ``pd_class``, or the power it
    ``draw_w``s (which picks the lowest class that covers it), or both. The cable is
    ``length_m`` of ``awg`` horizontal cable at ``temperature_c`` plus ``cord_m`` of
    ``cord_awg`` cords. ``four_pair`` defaults to what the class and PSE need; ``priority``
    is higher for ports to keep when the budget is short."""

    name: str
    pd_class: int | None = None
    draw_w: float | None = None
    length_m: float = 90.0
    awg: int = 24
    cord_m: float = 10.0
    cord_awg: int = 24
    temperature_c: float = 20.0
    four_pair: bool | None = None
    priority: int = 0

    def __post_init__(self):
        if self.pd_class is None and self.draw_w is None:
            raise PoEError(f"{self.name}: give a power class or a draw.")
        if self.pd_class is not None:
            power_class(self.pd_class)
        if self.draw_w is not None and self.draw_w <= 0:
            raise PoEError(f"{self.name}: a draw must be more than 0 W.")

    @property
    def power_class(self) -> PowerClass:
        if self.pd_class is not None:
            return power_class(self.pd_class)
        if self.draw_w is None:
            raise PoEError(f"{self.name}: give a power class or a draw.")
        return class_for(self.draw_w)

    @property
    def pd_w(self) -> float:
        """What the device draws: its ``draw_w``, else its class's most."""
        return self.draw_w if self.draw_w is not None else self.power_class.pd_w

    def conductor_ohm(self) -> float:
        """One conductor's resistance end to end, horizontal cable and cords."""
        from ..power.poe import conductor_resistance_ohm

        return conductor_resistance_ohm(
            self.awg, self.length_m, temperature_c=self.temperature_c
        ) + conductor_resistance_ohm(self.cord_awg, self.cord_m, temperature_c=self.temperature_c)


@dataclass(frozen=True, slots=True)
class Switch:
    """A switch's PoE budget, its PSE type, its own draw without PoE (``base_w``) and its
    supply's efficiency and power factor."""

    name: str
    budget_w: float
    pse: str | int = "Type 4"
    base_w: float = 0.0
    psu_efficiency: float = _DEFAULT_PSU_EFFICIENCY
    power_factor: float = DEFAULT_POWER_FACTOR

    def __post_init__(self):
        pse_type(self.pse)
        if self.budget_w < 0 or self.base_w < 0:
            raise PoEError("A budget or base draw cannot be negative.")
        if not 0 < self.psu_efficiency <= 1 or not 0 < self.power_factor <= 1:
            raise PoEError("Efficiency and power factor are between 0 and 1.")
