"""Electrified locking devices and the power each draws: the loads of an opening's hardware set
at its lock voltage, from your own products where you have chosen them and from the generic
planning loads in ``[[lock_load]]`` of ``data/security_access.toml`` where you haven't.

A ``Load`` is one electrified item at a door: its holding current, and the inrush a solenoid or
motor draws for a moment as it moves. The generic loads are holding power in watts, so the
current follows from the lock voltage:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> door = Opening("120", width_mm=915, height_mm=2134, hardware_set="10")
>>> hs = HardwareSet("10", (
...     Hardware("hinge", quantity=3),
...     Hardware("power-transfer"),
...     Hardware("electrified-lock", function="electrified", fail="secure"),
...     Hardware("door-position-switch"),
...     Hardware("request-to-exit"),
...     Hardware("power-supply"),
... ))
>>> for x in loads(door, hs, voltage_v=24):
...     print(x.category, x.current_a, x.inrush_a, x.generic)
electrified-lock 0.25 1.0 True
door-position-switch 0.0 0.0 True
request-to-exit 0.03 0.03 True
>>> round(sum(x.current_a for x in loads(door, hs, voltage_v=12)), 3)
0.56

An item that names one of your products (``security.products``) takes the maker's voltage and
current instead, and a product made for another voltage is an error:

>>> from ictdesign.security.products import Product
>>> em = Product("em-600", "Example", "EM-600", "electromagnetic-lock", voltage_v=24,
...              current_a=0.5, fail="safe")
>>> mag = HardwareSet("11", (Hardware("hinge", quantity=3), em.hardware()))
>>> [(x.category, x.current_a, x.generic) for x in loads(door, mag, products=[em])]
[('electromagnetic-lock', 0.5, False)]
>>> loads(door, mag, voltage_v=12, products=[em])
Traceback (most recent call last):
...
ictdesign.security.doors.DoorError: Opening 120: Example EM-600 runs at 24 V, not 12 V.

Every generic load is a planning value marked ``needs_validation``: take the maker's.
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..precision import EPS
from .doors import DoorError, HardwareSet, Opening
from .products import Product

__all__ = ["VOLTAGES_V", "Load", "lock_load", "loads"]

VOLTAGES_V = (12.0, 24.0)  # the DC voltages access control locks commonly run at


@dataclass(frozen=True, slots=True)
class Load:
    """One electrified item at a door: ``quantity`` of a ``category`` at ``voltage_v``, each
    drawing ``current_a`` held and ``inrush_a`` as it moves; ``generic`` when the values are
    the library's planning loads rather than a product's."""

    door: str
    category: str
    quantity: int
    voltage_v: float
    current_a: float
    inrush_a: float
    product: str = ""
    generic: bool = True

    @property
    def total_a(self) -> float:
        """Holding current of all ``quantity`` items."""
        return round(self.current_a * self.quantity, 4)

    @property
    def total_inrush_a(self) -> float:
        return round(self.inrush_a * self.quantity, 4)


@cache
def _loads() -> dict[str, dict]:
    return {r["category"]: r for r in rows("security_access", "lock_load")}


def lock_load(category: str) -> tuple[float, float]:
    """The generic planning load of a category: (holding watts, inrush factor)."""
    try:
        r = _loads()[category]
    except KeyError:
        raise DoorError(f"No planning load for {category!r}; it isn't a powered item, or give "
                        "a product with its current.") from None  # fmt: skip
    return r["holding_w"], r["inrush_factor"]


def loads(
    opening: Opening,
    hardware: HardwareSet,
    *,
    voltage_v: float = 24.0,
    products: list[Product] | tuple[Product, ...] = (),
) -> list[Load]:
    """The powered items of ``opening``'s ``hardware`` set at ``voltage_v``, in set order.
    Items that name one of ``products`` take its current; the rest take the generic loads.
    Power supplies and power transfers carry power and draw none of their own."""
    if voltage_v <= 0:
        raise DoorError("voltage_v must be above 0.")
    by_name = {p.name: p for p in products}
    found: list[Load] = []
    for h in hardware.ordered:
        if not h.kind.electrified or h.category in ("power-supply", "power-transfer"):
            continue
        p = by_name.get(h.product) if h.product else None
        if p is not None and p.current_a is not None:
            if p.voltage_v is not None and abs(p.voltage_v - voltage_v) > EPS:
                raise DoorError(f"Opening {opening.tag}: {p.name} runs at {p.voltage_v:g} V, "
                                f"not {voltage_v:g} V.")  # fmt: skip
            factor = lock_load(h.category)[1] if h.category in _loads() else 1.0
            current = p.current_a
            found.append(Load(opening.tag, h.category, h.quantity, voltage_v, round(current, 4),
                              round(current * factor, 4), p.name, generic=False))  # fmt: skip
            continue
        if h.category not in _loads():
            continue
        watts, factor = lock_load(h.category)
        current = watts / voltage_v
        found.append(Load(opening.tag, h.category, h.quantity, voltage_v, round(current, 4),
                          round(current * factor, 4), h.product))  # fmt: skip
    return found
