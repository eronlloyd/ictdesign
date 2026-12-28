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

An error is about the call, never about the design. A design that breaks a rule comes back as an
answer: a check returns ``problems.Problem``s, and a calculation returns a result whose
``passes`` is False. The one case in between is a function asked to pick something, such as a
PoE class for a load, when no choice is big enough: it has nothing to return, so it raises.
"""

__all__ = ["ICTDesignError"]


class ICTDesignError(ValueError):
    """Input the library can't use. The base of every error it raises for a rejected value;
    the message says what was wrong and, where it can, what is allowed."""
