"""What the A/V checks find: the library's ``ictdesign.problems.Problem``, with the kinds the
A/V checks report.

A problem has the fields every check in the library reports: its ``kind``, a ``message``
saying what to change, what it concerns (``refs``: names of rooms, walls, partitions), a
``severity`` (``"error"`` for a mistake, ``"warning"`` for advice) and the ``source`` behind
the rule.

>>> from ictdesign import problems
>>> p = Problem("occupancy", "Too many seats.", refs=("Room 2.104",), source="IBC 2021")
>>> isinstance(p, problems.Problem), p.is_error, str(p)
(True, True, 'error (occupancy): Too many seats.')
>>> [q.kind for q in warnings([p, Problem("room-type", "Small.", severity="warning")])]
['room-type']
"""

from dataclasses import dataclass

from ..problems import Problem as BaseProblem
from ..problems import Severity, as_dict, errors, warnings

__all__ = ["Problem", "Severity", "as_dict", "errors", "warnings"]


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """One thing an A/V check found wrong (``severity="error"``) or worth a look
    (``"warning"``): its ``kind``, a ``message``, what it concerns (``refs``) and the standard
    or data row behind the rule (``source``)."""

    kind: str  # occupancy, room-type, opening, partition
