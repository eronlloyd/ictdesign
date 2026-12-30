"""Keeping old names working for one minor release while they are deprecated.

A rename keeps the old name for one minor version, warning with ``DeprecationWarning``, and
removes it in the next (the coding standard's deprecation rule). ``renamed`` does that for the
fields of a dataclass, ``alias`` for one attribute.
"""

import functools
import warnings
from collections.abc import Callable
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

__all__ = ["alias", "keywords", "renamed", "renamed_args", "renamed_function"]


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


def keywords(*names: str) -> Callable[[F], F]:
    """A decorator for a function whose quantities and options became keyword-only: the
    signature has ``*`` before them, and ``names`` are those parameters in their old positional
    order. A call that still passes them by position works, with a ``DeprecationWarning``,
    until the next minor version."""

    def wrap(fn: F) -> F:
        n = fn.__code__.co_argcount  # the parameters still taken by position

        @functools.wraps(fn)
        def call(*args, **kw):
            if len(args) > n:
                extra = args[n:]
                if len(extra) > len(names):
                    raise TypeError(f"{fn.__qualname__}() takes at most {n + len(names)} "
                                    f"arguments by position ({len(args)} given).")  # fmt: skip
                moved = names[: len(extra)]
                for name, value in zip(moved, extra, strict=True):
                    if name in kw:
                        raise TypeError(f"{fn.__qualname__}() got {name!r} twice.")
                    kw[name] = value
                warnings.warn(f"Pass {', '.join(moved)} to {fn.__qualname__}() by keyword "
                              f"({moved[0]}=...); passing them by position goes in the next "
                              "minor version.", DeprecationWarning, stacklevel=2)  # fmt: skip
                args = args[:n]
            return fn(*args, **kw)

        return call  # type: ignore[return-value]  # it takes what fn takes

    return wrap


def renamed_function[Fn: Callable[..., Any]](old: str, fn: Fn) -> Fn:
    """The function or method ``old``, which warns and calls ``fn``, its new name: ``check =
    renamed_function("check", rack_report)``."""

    @functools.wraps(fn)
    def call(*args, **kw):
        path = f"{fn.__module__.removeprefix('ictdesign.')}.{fn.__qualname__}"
        warnings.warn(f"{path.removesuffix(fn.__name__)}{old}() is now {path}(); {old!r} goes in "
                      "the next minor version.", DeprecationWarning, stacklevel=2)  # fmt: skip
        return fn(*args, **kw)

    call.__doc__ = f"Deprecated: the old name of ``{fn.__name__}``."
    return call  # type: ignore[return-value]  # it takes what fn takes


def renamed_args(**old_to_new: str) -> Callable[[F], F]:
    """A decorator that keeps old keyword argument names working: ``fn(old=…)`` is
    ``fn(new=…)``, with a ``DeprecationWarning``, until the next minor version."""

    def wrap(fn: F) -> F:
        @functools.wraps(fn)
        def call(*args, **kw):
            for old, new in old_to_new.items():
                if old in kw:
                    if new in kw:
                        raise TypeError(f"{fn.__qualname__}() got both {old!r} and {new!r}; "
                                        f"{old!r} is the old name of {new!r}.")  # fmt: skip
                    warnings.warn(f"{fn.__qualname__}({old}=...) is now "
                                  f"{fn.__qualname__}({new}=...); {old!r} goes in the next "
                                  "minor version.", DeprecationWarning, stacklevel=2)  # fmt: skip
                    kw[new] = kw.pop(old)
            return fn(*args, **kw)

        return call  # type: ignore[return-value]  # it takes what fn takes

    return wrap
