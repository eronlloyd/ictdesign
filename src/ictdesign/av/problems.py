"""What the A/V checks find: one ``Problem`` for every check in ``ictdesign.av``.

A problem has the fields every check in the library reports: its ``kind``, a ``message``
saying what to change, what it concerns (``refs``: names of rooms, walls, partitions), a
``severity`` (``"error"`` for a mistake, ``"warning"`` for advice) and the ``source`` behind
the rule.

>>> p = Problem("occupancy", "Too many seats.", refs=("Room 2.104",), source="IBC 2021")
>>> p.is_error, str(p)
(True, 'error (occupancy): Too many seats.')
>>> [q.kind for q in warnings([p, Problem("room-type", "Small.", severity="warning")])]
['room-type']
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

__all__ = ["Problem", "Severity", "errors", "warnings"]

Severity = Literal["error", "warning"]


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing an A/V check found wrong (``severity="error"``) or worth a look
    (``"warning"``): its ``kind``, a ``message``, what it concerns (``refs``) and the standard
    or data row behind the rule (``source``)."""

    kind: str  # occupancy, room-type, opening, partition
    message: str
    refs: tuple[int | str, ...] = ()
    severity: Severity = "error"
    source: str = ""

    @property
    def is_error(self) -> bool:
        """True for a mistake, False for advice."""
        return self.severity == "error"

    @property
    def warning(self) -> bool:
        """True for advice rather than a mistake."""
        return self.severity == "warning"

    def __str__(self) -> str:
        return f"{self.severity} ({self.kind}): {self.message}"


def errors(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are errors."""
    return [p for p in problems if p.is_error]


def warnings(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are warnings."""
    return [p for p in problems if not p.is_error]
