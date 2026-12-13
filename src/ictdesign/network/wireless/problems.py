"""The problems wireless checks report, in the one shape issue #128 proposes for the library:
a ``kind``, a ``message`` that says what is wrong and what would fix it, ``refs`` to what was
checked (part slugs, node names), and a ``severity``.

>>> p = Problem("power", "The 2-way splitter takes 300 W; 400 W is fed to it.", ("das-splitter-2",))
>>> p.is_error, p.refs
(True, ('das-splitter-2',))
"""

from dataclasses import dataclass
from typing import Literal

__all__ = ["Problem", "errors", "warnings"]


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing a check found wrong (``severity="error"``) or worth a look (``"warning"``)."""

    kind: str
    message: str
    refs: tuple[str, ...] = ()
    severity: Literal["error", "warning"] = "error"

    @property
    def is_error(self) -> bool:
        return self.severity == "error"


def errors(problems) -> list[Problem]:
    """The problems that are errors."""
    return [p for p in problems if p.is_error]


def warnings(problems) -> list[Problem]:
    """The problems that are warnings."""
    return [p for p in problems if not p.is_error]
