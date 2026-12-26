"""Specification section references on sheets: the section of the project manual a note, a
keynote or a schedule row points to, by its CSI MasterFormat number (``27 13 00``), cited and
never quoted.

A section number is three pairs of digits, as MasterFormat writes them, with an optional
fourth pair after a point for a subsection (``27 13 00.13``). ``spec_number`` reads the ways
people type one and writes it the MasterFormat way; ``find_specs`` finds every number cited in
a text:

>>> spec_number("271300"), spec_number("27-13-00"), spec_number("27 13 00.13")
('27 13 00', '27 13 00', '27 13 00.13')
>>> find_specs("Label each cable to Section 27 05 53 and fire stop it (07 84 00).")
['27 05 53', '07 84 00']

``spec_column`` is the column a schedule cites them in, reading each record's ``spec`` field,
and ``SheetSet.specs_used`` lists every section a set cites, on the general sheet with the
title the project's ``specs`` give it. The library holds no section titles: MasterFormat's are
CSI's, so the project's own specification gives them.
"""

import re
from typing import TYPE_CHECKING

from ..errors import ICTDesignError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .sheets import Column


__all__ = ["SPEC_PATTERN", "SpecError", "find_specs", "spec_column", "spec_number"]


class SpecError(ICTDesignError, ValueError):
    """A specification section number that is not a MasterFormat number."""


# Three pairs of digits, separated by a space, a hyphen or nothing, and an optional
# subsection pair after a point. A number cited in text needs the spaces, so "271300" in a
# part number is not taken for a section.
_LOOSE = re.compile(r"^\s*(\d{2})[ -]?(\d{2})[ -]?(\d{2})(?:\.(\d{2}))?\s*$")
SPEC_PATTERN = re.compile(r"(?<![\d.])(\d{2}) (\d{2}) (\d{2})(?:\.(\d{2}))?(?![\d])")


def _write(m: re.Match) -> str:
    a, b, c, sub = m.groups()
    return f"{a} {b} {c}" + (f".{sub}" if sub else "")


def spec_number(text: str) -> str:
    """``text`` as a MasterFormat section number, ``27 13 00`` or ``27 13 00.13``.

    Parameters
    ----------
    text
        A number as typed: with spaces, hyphens or none between its pairs.

    Returns
    -------
    str
        The number with a space between its pairs.

    Raises
    ------
    SpecError
        If ``text`` isn't three pairs of digits, with an optional subsection pair, or names
        division 00 to 49 out of range (MasterFormat divisions run 00 to 49).
    """
    m = _LOOSE.match(text)
    if not m:
        raise SpecError(f"{text!r} is no MasterFormat section number; write it as 27 13 00.")
    if int(m.group(1)) > 49:
        raise SpecError(f"{text!r} names division {m.group(1)}; MasterFormat divisions run "
                        "00 to 49.")  # fmt: skip
    return _write(m)


def find_specs(text: str) -> list[str]:
    """Every MasterFormat section number cited in ``text``, in the order cited, each once.

    Parameters
    ----------
    text
        A note, a keynote or a cell.

    Returns
    -------
    list[str]
        The section numbers.
    """
    out: list[str] = []
    for m in SPEC_PATTERN.finditer(text):
        n = _write(m)
        if int(m.group(1)) <= 49 and n not in out:
            out.append(n)
    return out


def spec_column(width_mm: float = 24.0, *, key: str = "spec") -> "Column":
    """A schedule column for the specification section each row cites, reading ``key``.

    Parameters
    ----------
    width_mm
        The column's width on paper.
    key
        The record field it reads (``Table.from_records``).

    Returns
    -------
    draw.sheets.Column
        The column, headed "Spec section".

    Examples
    --------
    >>> spec_column().heading, spec_column().key
    ('Spec section', 'spec')
    """
    from .sheets import Column

    return Column("Spec section", width_mm, key=key)
