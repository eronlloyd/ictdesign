"""The library's errors: one base class for every input it can't use.

Every error the library raises for a value it rejects (a negative length, a fiber category it
doesn't know, a record that doesn't parse) is an ``ICTDesignError``. Each module keeps its own
subclass (``pathways`` raises ``FillError``, ``optical.otdr`` raises ``OtdrError``), so a caller
can catch one module's errors, or all of the library's at once:

>>> from ictdesign.errors import ICTDesignError
>>> from ictdesign.optical.media import FiberError, fiber
>>> try:
...     fiber("OM9")
... except ICTDesignError as exc:
...     print(type(exc).__name__, isinstance(exc, FiberError))
FiberError True

``ICTDesignError`` is a ``ValueError``, so ``except ValueError`` keeps working too.

A name that nothing has, such as a slug that isn't in a catalog, may be an ``UnknownNameError``. It
is a ``KeyError`` as well, for code that treats the catalog as a mapping, and says which names there
are.

An error is about the call, never about the design. A design that breaks a rule comes back as an
answer: a check returns ``problems.Problem``s, and a calculation returns a result whose
``passes`` is False. The one case in between is a function asked to pick something, such as a
PoE class for a load, when no choice is big enough: it has nothing to return, so it raises.
"""

from collections.abc import Mapping
from typing import TypeVar

T = TypeVar("T")

__all__ = ["ICTDesignError", "UnknownNameError", "pick"]


class ICTDesignError(ValueError):
    """Input the library can't use. The base of every error it raises for a rejected value;
    the message says what was wrong and, where it can, what is allowed."""


class UnknownNameError(ICTDesignError, KeyError):
    """A name that nothing has: a slug that isn't in a catalog, a device that isn't in a design.
    It is a ``KeyError`` too."""

    def __str__(self) -> str:  # a KeyError would show the message's repr
        return str(self.args[0]) if self.args else ""


def pick[T](table: Mapping[str, T], name: str, what: str) -> T:
    """The row of ``table`` with this name.

    Parameters
    ----------
    table
        The rows, by name.
    name
        The name.
    what
        What a row is, for the message, such as ``"cooling limit"``.

    Returns
    -------
    T
        The row.

    Raises
    ------
    UnknownNameError
        No row has the name: the message gives the closest one and all there are.

    Examples
    --------
    >>> try:
    ...     pick({"water": 1, "air": 2}, "watr", "fluid")
    ... except UnknownNameError as e:
    ...     print(e)
    No fluid 'watr'. Did you mean water? Use one of water, air.
    """
    if isinstance(name, str) and name in table:
        return table[name]
    from .lines import suggest

    near = suggest(name, table) if isinstance(name, str) and name else ""
    raise UnknownNameError(
        f"No {what} {name!r}. {near}{' ' if near else ''}Use one of {', '.join(table)}."
    )
