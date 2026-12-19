"""Telco and console wiring, from ``data/telco.toml``: the 25-pair color code and where each
pair lands on an RJ21, the 6-position jacks (RJ11, RJ14, RJ25), and the RJ45 rollover console
cable with its DE-9 adapter.

>>> pair_colors(1), pair_colors(25)
(('white', 'blue'), ('violet', 'slate'))
>>> rj21_pins(1), rj21_pins(25)
((26, 1), (50, 25))
>>> six("rj14").pairs
((3, 4), (2, 5))
>>> rollover(1), console()[0]
(8, ('RTS', 8))
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError

PAIRS = 25


class TelcoError(ICTDesignError, ValueError):
    """A pair, pin or jack that isn't in the data."""


@cache
def _groups() -> dict[str, dict]:
    return {r["role"]: dict(r) for r in rows("telco", "group")}


def source(table: str = "group") -> str:
    """The source of a table of ``data/telco.toml`` (its first row's)."""
    return rows("telco", table)[0]["source"]


def pair_colors(n: int) -> tuple[str, str]:
    """Pair ``n``'s (tip, ring) colors, 1 to 25; a larger cable repeats them by binder.

    Parameters
    ----------
    n
        The pair, from 1.

    Returns
    -------
    tuple[str, str]
        The tip and ring colors.
    """
    if n < 1:
        raise TelcoError("Pairs are numbered from 1.")
    k = (n - 1) % PAIRS
    tip, ring = _groups()["tip"]["colors"], _groups()["ring"]["colors"]
    return tip[k // 5], ring[k % 5]


def hex_of(color: str) -> str:
    """A code color's hex, for drawing."""
    for g in _groups().values():
        if color in g["colors"]:
            return g["hex"][g["colors"].index(color)]
    raise TelcoError(f"No color {color!r} in the 25-pair code.")


def rj21_pins(n: int) -> tuple[int, int]:
    """Pair ``n``'s (tip, ring) pins on a 50-position RJ21, 1 to 25."""
    if not 1 <= n <= PAIRS:
        raise TelcoError("An RJ21 carries pairs 1 to 25.")
    r = rows("telco", "rj21")[0]
    return n - 1 + r["tip_pin_first"], n - 1 + r["ring_pin_first"]


@dataclass(frozen=True, slots=True)
class Six:
    """A 6-position jack's wiring: its name, the pins of each pair (line 1 first), source."""

    slug: str
    name: str
    pairs: tuple[tuple[int, int], ...]
    source: str


def sixes() -> tuple[Six, ...]:
    """Every 6-position jack in the data."""
    return tuple(Six(r["slug"], r["name"], tuple(tuple(p) for p in r["pairs"]), r["source"])
                 for r in rows("telco", "six"))  # fmt: skip


def six(slug: str) -> Six:
    """A 6-position jack by slug (``rj11``, ``rj14``, ``rj25``)."""
    for s in sixes():
        if s.slug == slug:
            return s
    raise TelcoError(f"No jack {slug!r}; use one of {', '.join(s.slug for s in sixes())}.")


def rollover(pin: int) -> int:
    """The pin at the far end of a rollover console cable for ``pin`` (1 to 8)."""
    if not 1 <= pin <= 8:
        raise TelcoError("An RJ45 has pins 1 to 8.")
    return rows("telco", "console")[0]["rollover"][pin - 1]


def console() -> list[tuple[str, int]]:
    """Each RJ45 pin's signal at a DE-9 terminal adapter, and the DE-9 pin it goes to."""
    r = rows("telco", "console")[0]
    return list(zip(r["de9_signal"], r["de9_pin"], strict=True))
