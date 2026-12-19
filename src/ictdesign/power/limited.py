"""NEC power-limited circuit classes (Class 2 and Class 3): the most voltage and power a DC
source of each may supply, from ``data/power_limited.toml``, and the power one circuit
brings to its load over a run of a given conductor.

>>> limited("class-2").max_va
100.0
>>> from ictdesign.power.conductors import conductor
>>> delivered_w("class-2", 24.0, conductor("18 AWG Cu"), 30.0)
41.2
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from .conductors import Conductor, loop_ohm

__all__ = ["DROP_PCT", "LimitedClass", "LimitedError", "delivered_w", "limited", "limited_classes"]

#: The most drop a power-limited run is planned for, of its source voltage, unless given.
DROP_PCT = 10.0


class LimitedError(ICTDesignError):
    """A class the library does not know, or a voltage outside the class."""


@dataclass(frozen=True, slots=True)
class LimitedClass:
    """A power-limited class: its highest DC voltage and most power."""

    slug: str
    name: str
    max_v: float
    max_va: float
    source: str
    needs_validation: bool = True


@cache
def limited_classes() -> tuple[LimitedClass, ...]:
    """Class 2 and Class 3, as the data file gives them.

    >>> [c.name for c in limited_classes()]
    ['Class 2', 'Class 3']
    """
    return tuple(LimitedClass(**r) for r in rows("power_limited", "class"))


def limited(slug: str) -> LimitedClass:
    """The class ``slug`` (``class-2`` or ``class-3``).

    Parameters
    ----------
    slug
        The class.

    Returns
    -------
    LimitedClass
        The class.
    """
    for c in limited_classes():
        if c.slug == slug.strip().lower():
            return c
    raise LimitedError(f"No power-limited class {slug!r} (use class-2 or class-3).")


def delivered_w(slug: str, source_v: float, conductor: Conductor, length_m: float, *,
                drop_pct: float = DROP_PCT) -> float:  # fmt: skip
    """The power one circuit of class ``slug`` brings its load: the source's most power, or
    less where the run would drop more than ``drop_pct`` of the source voltage.

    Parameters
    ----------
    slug
        The class.
    source_v
        The source's voltage.
    conductor
        The conductor, one each way.
    length_m
        The run, one way.
    drop_pct
        The most drop planned for.

    Returns
    -------
    float
        The power at the load, in watts.
    """
    c = limited(slug)
    if not 0 < source_v <= c.max_v:
        raise LimitedError(f"{c.name} sources run up to {c.max_v:g} V, not {source_v:g} V.")
    r = loop_ohm(conductor, length_m)
    current = min(c.max_va / source_v, drop_pct / 100 * source_v / r if r > 0 else c.max_va)
    return round(current * (source_v - current * r), 1)
