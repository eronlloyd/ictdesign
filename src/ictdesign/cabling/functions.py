"""Jacket colors by cable function, from OCP's data center cable infrastructure color schema:
red for the A-side diverse path, blue for the B side, black for management and so on, so a
technician can tell a cable's job at a glance. Connectors keep their TIA-568 colors
(``parts.plugs``); only the jacket follows the function. The rows are in
``data/cable_functions.toml``.

>>> a = function_color("a-side")
>>> a.name, a.color, a.hex, a.ral
('A-side diverse path', 'Red', '#771100', '3018')
>>> [f.slug for f in function_colors().values()][:3]
['a-side', 'b-side', 'management']
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError


@dataclass(frozen=True, slots=True)
class FunctionColor:
    """A cable function and the jacket color the schema gives it: the color's name, its RGB
    value as hex ("" where the schema gives none), its Pantone and RAL references."""

    slug: str
    name: str
    color: str
    hex: str
    pantone: str
    ral: str
    source: str


@cache
@read_only
def function_colors() -> dict[str, FunctionColor]:
    """Every cable function in ``data/cable_functions.toml``, by slug, in the schema's order."""
    return {r["slug"]: FunctionColor(**r) for r in rows("cable_functions", "function")}


def function_color(slug: str) -> FunctionColor:
    """The jacket color for a cable function.

    Parameters
    ----------
    slug
        The function, such as ``a-side`` or ``management``.

    Returns
    -------
    FunctionColor

    Raises
    ------
    ICTDesignError
        For a function the schema doesn't name.
    """
    try:
        return function_colors()[slug]
    except KeyError:
        raise ICTDesignError(
            f"No cable function {slug!r}; use one of {', '.join(function_colors())}."
        ) from None


__all__ = ["FunctionColor", "function_color", "function_colors"]
