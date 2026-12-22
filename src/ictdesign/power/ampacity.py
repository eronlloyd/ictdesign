"""Ampacity: the current an insulated conductor may carry continuously, as the NEC works it
out, and the overcurrent protection it may have (#324). Data from ``data/ampacity.toml``;
conductors from ``power.conductors``.

**The table.** ``table_a`` is NEC Table 310.16's value for a conductor at its insulation's
temperature rating (60, 75 or 90 °C), with no more than three current-carrying conductors
together at 30 °C. Copper's column serves tinned copper; aluminum's serves copper-clad
aluminum:

>>> from ictdesign.power.conductors import conductor
>>> table_a(conductor("12 AWG Cu"), 90), table_a(conductor("4/0 AWG Al"), 75)
(30, 180)

**Corrections.** In a hotter room the ampacity falls by NEC Equation 310.15(B); with more than
three current-carrying conductors in a raceway or cable it falls by Table 310.15(C)(1):

>>> round(ambient_factor(90, 40), 3), adjustment_factor(6)
(0.913, 0.8)

**What a conductor may carry.** ``ampacity`` starts from the insulation's column, corrects
it, and holds the result to what the terminations allow (NEC 110.14(C)): the 60 °C column for
a circuit of 100 A or less or a conductor of 14 to 1 AWG, unless the equipment is marked for
75 °C, and 75 °C above. It also gives NEC 240.4(D)'s limit on a small conductor's
protection:

>>> a = ampacity(conductor("12 AWG Cu"), insulation_c=90, ambient_c=40, current_carrying=6)
>>> a.corrected_a, a.termination_c, a.termination_a, a.allowable_a, a.protection_max_a
(21.91, 60, 20, 20, 20)

Six THHN conductors at 40 °C still carry 20 A: the derating starts from 90 °C, and the 60 °C
terminations hold it there. With nine the derating governs:

>>> ampacity(conductor("12 AWG Cu"), 90, ambient_c=40, current_carrying=9).allowable_a
19.17

**Sizing.** ``size_for`` is the smallest conductor that carries a load, at 125 % for a
continuous one (NEC 210.19(A)), and takes the protection the circuit has:

>>> size_for(42, continuous=True).text
'6 AWG Cu'
>>> size_for(16, rating_a=20).text
'12 AWG Cu'

Editions: 2026, 2023 and 2020. Table 310.16 and its corrections are the same in all three as
published summaries give them; the 2026 edition adds 14 AWG copper-clad aluminum to 240.4(D).
The values are to be checked against the code (needs validation).
"""

import math
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from ..data import rows
from ..errors import ICTDesignError
from ..precision import at_least
from .conductors import Conductor, conductor, sizes

__all__ = ["AmpacityError", "INSULATIONS_C", "EDITIONS", "table_a", "ambient_factor",
           "adjustment_factor", "termination_c", "protection_max_a", "Ampacity", "ampacity",
           "size_for"]  # fmt: skip

INSULATIONS_C = (60, 75, 90)
EDITIONS = ("2026", "2023", "2020")
GROUPS = {"cu": "cu", "tc": "cu", "al": "al", "cca": "al"}  # material -> Table 310.16 column


class AmpacityError(ICTDesignError):
    """A conductor, rating or condition the NEC's ampacity tables don't cover."""


@cache
def _table() -> dict[tuple[str, str], dict]:
    return {(r["size"], r["material"]): r for r in rows("ampacity", "ampacity")}


@cache
def _rules() -> dict[str, float]:
    return {r["slug"]: r["value"] for r in rows("ampacity", "rule")}


def _edition(edition: str) -> str:
    if edition not in EDITIONS:
        raise AmpacityError(f"No ampacity data for the NEC {edition} edition (use "
                            f"{', '.join(EDITIONS)}).")  # fmt: skip
    return edition


def _insulation(insulation_c: int) -> int:
    if insulation_c not in INSULATIONS_C:
        raise AmpacityError(f"{insulation_c} °C is not a Table 310.16 column (use 60, 75 or "
                            "90).")  # fmt: skip
    return insulation_c


def _row(c: Conductor) -> dict:
    group = GROUPS.get(c.material.slug)
    found = _table().get((c.size.slug, group)) if group else None
    if found is None:
        raise AmpacityError(f"NEC Table 310.16 has no {c.text} (it covers copper and aluminum "
                            "from 18 AWG to 1000 kcmil here).")  # fmt: skip
    return found


def table_a(c: Conductor, insulation_c: int = 75) -> int:
    """NEC Table 310.16's ampacity of ``c`` in the ``insulation_c`` column.

    Parameters
    ----------
    c
        The conductor.
    insulation_c
        The column: 60, 75 or 90 °C.

    Returns
    -------
    int
        The ampacity, in amperes.

    Raises
    ------
    AmpacityError
        The table has no such column or conductor.
    """
    found = _row(c).get(f"c{_insulation(insulation_c)}_a")
    if found is None:
        raise AmpacityError(f"NEC Table 310.16 gives {c.text} no {insulation_c} °C ampacity.")
    return int(found)


def ambient_factor(insulation_c: int, ambient_c: float) -> float:
    """NEC Equation 310.15(B): the share of the 30 °C ampacity left at ``ambient_c``.

    Parameters
    ----------
    insulation_c
        The insulation's rating, in °C.
    ambient_c
        The ambient temperature.

    Returns
    -------
    float
        The factor.

    Raises
    ------
    AmpacityError
        The conductor carries nothing at that ambient.
    """
    base = _rules()["ambient-c"]
    if ambient_c >= _insulation(insulation_c):
        raise AmpacityError(f"A {insulation_c} °C conductor carries nothing at {ambient_c:g} °C.")
    return math.sqrt((insulation_c - ambient_c) / (insulation_c - base))


def adjustment_factor(current_carrying: int) -> float:
    """NEC Table 310.15(C)(1): the share of the ampacity left with ``current_carrying``
    conductors in one raceway or cable (1 up to three).

    Parameters
    ----------
    current_carrying
        The current-carrying conductors together.

    Returns
    -------
    float
        The factor.

    Raises
    ------
    AmpacityError
        The count is under one.
    """
    if current_carrying < 1:
        raise AmpacityError("Give at least one current-carrying conductor.")
    for r in rows("ampacity", "adjustment"):
        if r["min_count"] <= current_carrying <= r.get("max_count", current_carrying):
            return r["percent"] / 100
    return 1.0


@keywords("marked_75")
def termination_c(c: Conductor, rating_a: float | None = None, *, marked_75: bool = False) -> int:
    """The column a circuit's terminations hold its conductor to (NEC 110.14(C)(1)): 60 °C
    for a circuit of 100 A or less or a conductor of 14 to 1 AWG, unless ``marked_75``; 75 °C
    above.

    Parameters
    ----------
    c
        The conductor.
    rating_a
        The circuit's rating; None to go by the conductor alone.
    marked_75
        Whether the terminations are marked for 75 °C.

    Returns
    -------
    int
        The column, in °C.
    """
    small = c.size.system == "awg" and c.size.area_kcmil < 100  # 1 AWG and smaller (1/0 is 105.5)
    if rating_a is not None:
        small = rating_a <= _rules()["termination-small-a"]
    return 75 if marked_75 or not small else 60


def protection_max_a(c: Conductor, edition: str = "2023") -> int | None:
    """NEC 240.4(D)'s most protection for a small conductor in ``edition``, or None where it
    sets no limit.

    Parameters
    ----------
    c
        The conductor.
    edition
        The NEC edition.

    Returns
    -------
    int | None
        The most protection, in amperes, or None.
    """
    _edition(edition)
    material = "cu" if c.material.slug == "tc" else c.material.slug
    for r in rows("ampacity", "small_conductor"):
        if (r["edition"], r["size"], r["material"]) == (edition, c.size.slug, material):
            return int(r["max_a"])
    return None


@dataclass(frozen=True, slots=True)
class Ampacity:
    """What a conductor may carry: its table value, the corrections, the limit of its
    terminations, and the protection NEC 240.4(D) allows it."""

    conductor: Conductor
    insulation_c: int
    ambient_c: float
    current_carrying: int
    table_a: int  # Table 310.16, insulation column
    corrected_a: float  # after ambient and adjustment
    termination_c: int
    termination_a: int  # Table 310.16, termination column
    protection_max_a: int | None  # NEC 240.4(D)
    edition: str

    @property
    def allowable_a(self) -> float:
        """The corrected ampacity, held to the terminations' column."""
        return min(self.corrected_a, self.termination_a)


@keywords("ambient_c", "current_carrying", "rating_a", "marked_75", "edition")
def ampacity(c: Conductor | str, insulation_c: int = 90, *, ambient_c: float = 30.0,
             current_carrying: int = 3, rating_a: float | None = None,
             marked_75: bool = False, edition: str = "2023") -> Ampacity:  # fmt: skip
    """What ``c`` may carry with ``insulation_c`` insulation (90 °C, THHN, by default) at
    ``ambient_c``, with ``current_carrying`` conductors together, on a circuit of
    ``rating_a``.

    Parameters
    ----------
    c
        The conductor, or its text.
    insulation_c
        The insulation's rating, in °C.
    ambient_c
        The ambient temperature.
    current_carrying
        The current-carrying conductors together.
    rating_a
        The circuit's rating, for the termination column and 240.4(D).
    marked_75
        Whether the terminations are marked for 75 °C.
    edition
        The NEC edition.

    Returns
    -------
    Ampacity
        The ampacity and how it was reached.
    """
    if isinstance(c, str):
        c = conductor(c)
    _edition(edition)
    base = table_a(c, insulation_c)
    corrected = base * ambient_factor(insulation_c, ambient_c) * adjustment_factor(current_carrying)
    term = min(termination_c(c, rating_a, marked_75=marked_75), insulation_c)
    row = _row(c)
    term_a = row.get(f"c{term}_a") or row[f"c{insulation_c}_a"]  # 18 and 16 AWG: 90 °C only
    return Ampacity(c, insulation_c, ambient_c, current_carrying, base, round(corrected, 2),
                    term, int(term_a), protection_max_a(c, edition), edition)  # fmt: skip


@keywords(
    "material", "insulation_c", "ambient_c", "current_carrying", "rating_a", "marked_75", "edition"
)
def size_for(load_a: float, continuous: bool = False, *, material: str = "cu",
             insulation_c: int = 90, ambient_c: float = 30.0, current_carrying: int = 3,
             rating_a: float | None = None, marked_75: bool = False,
             edition: str = "2023") -> Conductor:  # fmt: skip
    """The smallest AWG or kcmil conductor of ``material`` that carries ``load_a`` (125 % of it
    when ``continuous``) and, when ``rating_a`` is given, may be protected at that rating.

    Parameters
    ----------
    load_a
        The load.
    continuous
        Whether the load is continuous.
    material
        The conductor material.
    insulation_c
        The insulation's rating, in °C.
    ambient_c
        The ambient temperature.
    current_carrying
        The current-carrying conductors together.
    rating_a
        The circuit's rating, which the conductor must be protected at.
    marked_75
        Whether the terminations are marked for 75 °C.
    edition
        The NEC edition.

    Returns
    -------
    Conductor
        The conductor.

    Raises
    ------
    AmpacityError
        No conductor carries the load.
    """
    from .circuits import _rules as circuit_rules

    need = load_a * (circuit_rules()["continuous-load-factor"] if continuous else 1)
    for s in sorted(sizes("awg") + sizes("kcmil"), key=lambda s: s.area_mm2):
        c = conductor(s, material)
        try:
            a = ampacity(
                c,
                insulation_c,
                ambient_c=ambient_c,
                current_carrying=current_carrying,
                rating_a=rating_a,
                marked_75=marked_75,
                edition=edition,
            )
        except AmpacityError:
            continue
        if not at_least(a.allowable_a, need):
            continue
        if rating_a is not None and (not at_least(a.allowable_a, rating_a) or (
                a.protection_max_a is not None and rating_a > a.protection_max_a)):  # fmt: skip
            continue
        return c
    raise AmpacityError(f"No conductor here carries {need:g} A.")
