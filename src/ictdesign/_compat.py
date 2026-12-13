"""Keeping old names working for one minor release while they are deprecated.

A rename keeps the old name for one minor version, warning with ``DeprecationWarning``, and
removes it in the next (the coding standard's deprecation rule). ``renamed`` does that for the
fields of a dataclass, ``alias`` for one attribute.
"""

import functools
import warnings
from collections.abc import Callable

__all__ = ["alias", "renamed"]


def renamed(**old_to_new: str):
    """A class decorator that keeps old field names working: ``Cls(old=…)`` and ``obj.old``
    still work, and warn with ``DeprecationWarning``. The field itself has the new name, at the
    same position, so positional calls are unaffected. The old names go one minor version after
    the one that deprecates them."""

    def wrap(cls):
        init = cls.__init__

        @functools.wraps(init)
        def renamed_init(self, *args, **kw):
            for old, new in old_to_new.items():
                if old in kw:
                    if new in kw:
                        raise TypeError(f"{cls.__name__}() got both {old!r} and {new!r}; "
                                        f"{old!r} is the old name of {new!r}.")  # fmt: skip
                    warnings.warn(f"{cls.__name__}({old}=...) is now {cls.__name__}({new}=...); "
                                  f"{old!r} goes in the next minor version.",
                                  DeprecationWarning, stacklevel=2)  # fmt: skip
                    kw[new] = kw.pop(old)
            init(self, *args, **kw)

        cls.__init__ = renamed_init
        for old, new in old_to_new.items():
            cls.__renamed__ = {**getattr(cls, "__renamed__", {}), old: new}
            setattr(cls, old, alias(cls.__name__, old, new))
        return cls

    return wrap


def alias(owner: str, old: str, new: str, get: Callable | None = None) -> property:
    """A read-only property ``old`` that warns and returns ``new`` (or ``get(self)``, for an
    old attribute that is now part of another one)."""

    def getter(self):
        warnings.warn(f"{owner}.{old} is now {owner}.{new}; {old!r} goes in the next minor "
                      "version.", DeprecationWarning, stacklevel=2)  # fmt: skip
        return get(self) if get else getattr(self, new)

    return property(getter, doc=f"Deprecated: the old name of ``{new}``.")
