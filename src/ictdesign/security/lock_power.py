"""Lock power: the supplies that feed electrified locks and access control devices, the circuits
from their fused outputs to the doors, and whether each holds its load, its inrush, the voltage
at the farthest lock and its standby time.

A ``Supply`` is a listed access control power supply: its nominal voltage, its rating, its fused
outputs and its battery. A ``Circuit`` is one output's run to its doors, a conductor and a
length, carrying the ``security.locks`` loads of the doors on it. ``door_loads`` gives a door's
loads, its readers included:

>>> from ictdesign.security.access import Door, Reader
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> hs = HardwareSet("10", (
...     Hardware("hinge", quantity=3),
...     Hardware("power-transfer"),
...     Hardware("electrified-lock", function="electrified", fail="secure"),
...     Hardware("door-position-switch"),
...     Hardware("request-to-exit"),
...     Hardware("power-supply"),
... ))
>>> doors = [Door(Opening(f"12{i}", width_mm=915, height_mm=2134, hardware_set="10"), hs)
...          for i in range(4)]
>>> loads = [x for d in doors for x in door_loads(d, voltage_v=24)]
>>> round(sum(x.total_a for x in loads), 2), round(sum(x.total_inrush_a for x in loads), 2)
(1.42, 4.42)

``check`` adds the circuits up against the supply: the held load within 80 % of its rating and
of each output's, every lock moving at once within the rating (the moment the fire alarm resets
and the locks throw together), the voltage at the far end, while locks move and at the end of
standby on the battery, at least 85 % of nominal, and a battery that carries the held load for
the UL 294 standby level the project asks for, at end of life:

>>> psu = Supply("LPS-1", voltage_v=24, rated_a=6, outputs=2, output_a=2.5, battery_ah=7)
>>> circuits = [Circuit(1, "16 AWG Cu", 25, loads[:6]), Circuit(2, "14 AWG Cu", 40, loads[6:])]
>>> check(psu, circuits, standby="III")
[]
>>> problems = check(psu, [Circuit(1, "18 AWG Cu", 40, loads)], standby="IV")
>>> [p.kind for p in problems]
['output', 'voltage', 'voltage', 'standby']
>>> for p in problems:  # doctest: +NORMALIZE_WHITESPACE
...     print(p.message)
LPS-1 output 1: its locks moving at once draw 4.42 A, past its 2.5 A fuse.
LPS-1 output 1: the far end of 40 m of 18 AWG Cu gets 16.59 V while the locks move;
electrified locks need at least 20.4 V (85 % of 24 V).
LPS-1 output 1: the far end of 40 m of 18 AWG Cu gets 18.62 V on the battery at the end
of standby; electrified locks need at least 20.4 V (85 % of 24 V).
LPS-1: UL 294 level IV standby (4 h) needs 7.1 Ah at end of life; its battery is 7 Ah.

``battery_ah_for`` gives the battery a standby level needs: the held load for its hours, times
the aging factor of ``power.batteries`` (a battery is replaced at 80 % of its capacity):

>>> battery_ah_for(circuits, "IV")
7.1

Every limit is a planning value marked ``needs_validation`` in ``data/security_access.toml``:
take the supply's listing and the lock maker's voltage range.
"""

from dataclasses import KW_ONLY, dataclass, field
from functools import cache

from ..data import rows
from ..power.batteries import aging_factor
from ..power.conductors import Conductor, conductor, voltage_drop_v
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .access import Door
from .doors import DoorError
from .locks import Load, loads
from .products import Product

__all__ = [
    "Supply",
    "Circuit",
    "Problem",
    "standby_hours",
    "rule",
    "door_loads",
    "battery_ah_for",
    "check",
]


@cache
def _rules() -> dict[str, dict]:
    return {r["slug"]: r for r in rows("security_access", "power_rule")}


def rule(slug: str) -> float:
    """A lock power planning limit: ``continuous_pct``, ``lock_min_pct`` or
    ``battery_end_v_per_12v``."""
    try:
        return float(_rules()[slug]["value"])
    except KeyError:
        raise DoorError(
            f"No lock power rule {slug!r}; choose from {', '.join(_rules())}."
        ) from None


@cache
def _standby() -> dict[str, dict]:
    return {r["slug"]: r for r in rows("security_access", "standby")}


def standby_hours(level: str) -> float:
    """The hours on standby power a UL 294 standby level (``I`` to ``IV``) asks for."""
    try:
        return float(_standby()[level]["hours"])
    except KeyError:
        raise DoorError(f"No UL 294 standby level {level!r}; choose from "
                        f"{', '.join(_standby())}.") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Supply:
    """An access control power supply: ``voltage_v`` nominal, ``rated_a`` in all, ``outputs``
    fused outputs of ``output_a`` each (the rating, if not given), and a ``battery_ah`` battery
    for standby."""

    name: str
    _: KW_ONLY
    voltage_v: float = 24.0
    rated_a: float
    outputs: int = 1
    output_a: float = 0.0
    battery_ah: float = 0.0

    def __post_init__(self):
        if not self.voltage_v > 0 or not self.rated_a > 0:
            raise DoorError(f"{self.name}: voltage_v and rated_a must be above 0.")
        if self.outputs < 1:
            raise DoorError(f"{self.name}: a supply has at least one output.")
        if self.output_a < 0 or self.battery_ah < 0:
            raise DoorError(f"{self.name}: output_a and battery_ah can't be negative.")
        if not self.output_a:
            object.__setattr__(self, "output_a", self.rated_a)


@dataclass(frozen=True, slots=True)
class Circuit:
    """One fused ``output`` of a supply run ``length_m`` (one way, to the farthest load) in
    ``conductor``, carrying ``loads``."""

    output: int
    conductor: Conductor | str
    length_m: float
    loads: tuple[Load, ...] = field(default_factory=tuple)

    def __post_init__(self):
        if isinstance(self.conductor, str):  # a size given as text, such as "18 AWG Cu"
            object.__setattr__(self, "conductor", conductor(self.conductor))
        object.__setattr__(self, "loads", tuple(self.loads))
        if self.length_m < 0:
            raise DoorError("A circuit's length_m can't be negative.")

    @property
    def wire(self) -> Conductor:
        """The circuit's conductor (given as text, it is read on creation)."""
        c = self.conductor
        return c if isinstance(c, Conductor) else conductor(c)

    @property
    def held_a(self) -> float:
        return round(sum(x.total_a for x in self.loads), 4)

    @property
    def inrush_a(self) -> float:
        return round(sum(x.total_inrush_a for x in self.loads), 4)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A lock power supply, output or circuit that falls short; ``refs`` are the supply and
    output, and ``source`` the planning row it rests on."""


def door_loads(
    door: Door, *, voltage_v: float = 24.0, products: list[Product] | tuple[Product, ...] = ()
) -> list[Load]:
    """A controlled door's loads at ``voltage_v``: its hardware's (``security.locks.loads``)
    and its readers', when they are powered from the same supply."""
    found = loads(door.opening, door.hardware, voltage_v=voltage_v, products=products)
    if door.readers:
        r = next(r for r in rows("security_access", "device_load") if r["slug"] == "reader")
        current = r["holding_w"] / voltage_v
        found.append(Load(door.tag, "reader", len(door.readers), voltage_v, round(current, 4),
                          round(current * r["inrush_factor"], 4)))  # fmt: skip
    return found


def battery_ah_for(circuits: list[Circuit] | tuple[Circuit, ...], standby: str) -> float:
    """The battery, in Ah, that carries the circuits' held load for a UL 294 ``standby`` level
    at end of life."""
    held = sum(c.held_a for c in circuits)
    return round(held * standby_hours(standby) * aging_factor(), 1)


def _source(slug: str) -> str:
    return _rules()[slug]["source"]


def check(
    supply: Supply,
    circuits: list[Circuit] | tuple[Circuit, ...],
    *,
    standby: str = "II",
    temperature_c: float = 20.0,
) -> list[Problem]:
    """What ``supply`` can't carry of ``circuits``, with the battery sized for ``standby``."""
    found: list[Problem] = []
    pct = rule("continuous_pct") / 100
    nominal = supply.voltage_v
    least = nominal * rule("lock_min_pct") / 100
    battery_v = rule("battery_end_v_per_12v") * nominal / 12
    held = round(sum(c.held_a for c in circuits), 2)
    inrush = round(sum(c.inrush_a for c in circuits), 2)
    who = (supply.name,)
    if held > supply.rated_a * pct + EPS:
        found.append(Problem("supply", f"{supply.name}: the locks hold {held:g} A; {pct:.0%} of "
                             f"its {supply.rated_a:g} A is {supply.rated_a * pct:g} A.", who,
                             "error", _source("continuous_pct")))  # fmt: skip
    if inrush > supply.rated_a + EPS:
        found.append(Problem("inrush", f"{supply.name}: every lock moving at once draws "
                             f"{inrush:g} A; it is rated {supply.rated_a:g} A. Stagger the "
                             "relock or add a supply.", who))  # fmt: skip
    seen: set[int] = set()
    for c in circuits:
        here = (supply.name, c.output)
        name = f"{supply.name} output {c.output}"
        if not 1 <= c.output <= supply.outputs:
            found.append(Problem("output", f"{name}: it has outputs 1 to {supply.outputs}.", here))
            continue
        if c.output in seen:
            found.append(Problem("output", f"{name} carries two circuits; give each its own.",
                                 here))  # fmt: skip
        seen.add(c.output)
        if c.held_a > supply.output_a * pct + EPS:
            found.append(Problem("output", f"{name}: its locks hold {c.held_a:g} A; {pct:.0%} of "
                                 f"its {supply.output_a:g} A fuse is {supply.output_a * pct:g} A.",
                                 here, "error", _source("continuous_pct")))  # fmt: skip
        if c.inrush_a > supply.output_a + EPS:
            found.append(Problem("output", f"{name}: its locks moving at once draw "
                                 f"{c.inrush_a:g} A, past its {supply.output_a:g} A fuse.",
                                 here))  # fmt: skip
        run = f"{c.length_m:g} m of {c.wire.size.text} {c.wire.material.symbol}"
        need = (f"electrified locks need at least {least:g} V "
                f"({rule('lock_min_pct'):g} % of {nominal:g} V).")  # fmt: skip
        for current, start, when in (
            (c.inrush_a, nominal, "while the locks move"),
            (c.held_a, battery_v, "on the battery at the end of standby"),
        ):
            drop = voltage_drop_v(c.wire, current, c.length_m, temperature_c=temperature_c)
            end = round(start - drop, 2)
            if end < least - EPS:
                found.append(Problem("voltage", f"{name}: the far end of {run} gets {end:g} V "
                                     f"{when}; {need}", here, "error",
                                     _source("lock_min_pct")))  # fmt: skip
    hours = standby_hours(standby)
    if hours:
        need_ah = battery_ah_for(circuits, standby)
        if supply.battery_ah + EPS < need_ah:
            found.append(Problem("standby", f"{supply.name}: UL 294 level {standby} standby "
                                 f"({hours:g} h) needs {need_ah:g} Ah at end of life; its "
                                 f"battery is {supply.battery_ah:g} Ah.", who, "error",
                                 _standby()[standby]["source"]))  # fmt: skip
    return found
