"""Shared tables that no caller can change.

A catalog is read once and kept for the life of the process, so every caller gets the same table.
``read_only`` makes that safe: the table still reads, compares, merges, pickles and serializes as
the ``dict`` or ``list`` it is, but changing it raises ``TypeError``. ``dict(table)`` or
``table.copy()`` gives a copy to change.
"""

import functools
from collections.abc import Callable
from typing import Any, NoReturn, ParamSpec, TypeVar, cast

P = ParamSpec("P")
T = TypeVar("T")

__all__ = ["ReadOnlyDict", "ReadOnlyList", "freeze", "read_only"]


def _refuse(self: Any, *args: Any, **kw: Any) -> NoReturn:
    raise TypeError("This table is shared by every caller and can't be changed; "
                    "change a copy of it, table.copy().")  # fmt: skip


class ReadOnlyDict(dict[Any, Any]):
    """A ``dict`` that can't be changed after it is made; ``copy`` gives one that can."""

    __slots__ = ()
    __setitem__ = __delitem__ = __ior__ = _refuse
    clear = pop = popitem = setdefault = update = _refuse

    def __reduce__(self) -> tuple[Any, ...]:
        return type(self), (dict(self),)

    def __deepcopy__(self, memo: dict[int, Any]) -> dict[Any, Any]:
        import copy

        return {k: copy.deepcopy(v, memo) for k, v in self.items()}


class ReadOnlyList(list[Any]):
    """A ``list`` that can't be changed after it is made; ``copy`` gives one that can."""

    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse
    append = clear = extend = insert = pop = remove = reverse = sort = _refuse

    def __reduce__(self) -> tuple[Any, ...]:
        return type(self), (list(self),)

    def __deepcopy__(self, memo: dict[int, Any]) -> list[Any]:
        import copy

        return [copy.deepcopy(v, memo) for v in self]


def freeze(value: Any) -> Any:
    """``value`` with every plain ``dict`` and ``list`` in it, at any depth, made read-only."""
    if type(value) is dict:
        return ReadOnlyDict({k: freeze(v) for k, v in value.items()})
    if type(value) is list:
        return ReadOnlyList([freeze(v) for v in value])
    if type(value) is tuple:
        return tuple(freeze(v) for v in value)
    return value


def read_only[**P, T](fn: Callable[P, T]) -> Callable[P, T]:
    """A decorator, under ``cache``, for a function whose result every caller shares."""

    @functools.wraps(fn)
    def call(*args: P.args, **kw: P.kwargs) -> T:
        return cast(T, freeze(fn(*args, **kw)))

    return call
