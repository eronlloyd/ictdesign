"""What a check found: one ``Problem`` type for every check in the library.

Every check reports what it finds as ``Problem``s with the same fields, so one renderer, one
JSON shape and one severity filter serve them all, in a script, a NetBox plugin, a web form or
an agent:

- ``kind``, a short word for what is wrong (``"overlap"``, ``"fill"``, ``"polarity"``);
- ``message``, a sentence saying what is wrong and, where it can, what to change;
- ``refs``, what it concerns: indexes or names into whatever was checked;
- ``severity``, ``"error"`` for a mistake or ``"warning"`` for advice;
- ``source``, the standard or data row behind the rule, where there is one.

A check raises an ``errors.ICTDesignError`` only for input it can't read, such as a device type
that doesn't exist. What it finds in a design it can read, however wrong the design is, comes
back as problems, and an empty list means it found none.

A module's checks may return a subclass of ``Problem`` that names its kinds and keeps the
module's own extras (``position_m`` on an OTDR acceptance), but every problem is a
``Problem``:

>>> from ictdesign.problems import Problem, as_dict, errors
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_report, rack_type
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [
...     Device(device_type("server-2u"), 10), Device(device_type("switch-48-1u"), 11)])
>>> [p] = errors(rack_report(rack).problems)
>>> isinstance(p, Problem), p.kind, p.refs, p.severity
(True, 'overlap', (0, 1), 'error')
>>> as_dict(p)["refs"]
[0, 1]
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

__all__ = ["Problem", "Severity", "as_dict", "errors", "warnings"]

Severity = Literal["error", "warning"]


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing a check found wrong (``severity="error"``) or worth a look (``"warning"``):
    its ``kind``, a ``message`` saying what to change, what it concerns (``refs``, indexes or
    names into what was checked) and the standard or data behind the rule (``source``)."""

    kind: str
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


@dataclass(frozen=True, slots=True)
class Placed(Problem):
    """A problem that knows its own place in a layout, in mm: a point (``at_mm``) or an area
    (``area_mm``)."""

    at_mm: tuple[float, float, float] | None = None
    area_mm: tuple[tuple[float, float, float], ...] = ()


def errors(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are errors.

    Parameters
    ----------
    problems
        The problems.

    Returns
    -------
    list[Problem]
        The errors.
    """
    return [p for p in problems if p.is_error]


def warnings(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are warnings.

    Parameters
    ----------
    problems
        The problems.

    Returns
    -------
    list[Problem]
        The warnings.
    """
    return [p for p in problems if not p.is_error]


def as_dict(problem: Problem) -> dict:
    """A problem as plain JSON data, the same keys for every check: ``kind``, ``message``,
    ``refs`` (a list), ``severity`` and ``source``, plus a subclass's own fields.

    Parameters
    ----------
    problem
        The problem.

    Returns
    -------
    dict
        The problem's data.
    """
    from dataclasses import fields

    out: dict = {}
    for f in fields(problem):
        value = getattr(problem, f.name)
        out[f.name] = list(value) if isinstance(value, tuple) else value
    return out
