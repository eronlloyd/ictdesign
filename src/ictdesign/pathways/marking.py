"""The APWA uniform color code for buried utilities, from ``data/utility_colors.toml``: the
color that marks, flags, warning tape and often conduit carry for each kind of facility.

>>> utility_color("orange").facility.split(",")[0]
'Communication'
>>> color_for("communications").hex
'#ff8200'
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError

__all__ = ["FACILITIES", "MarkingError", "UtilityColor", "color_for", "utility_color",
           "utility_colors"]  # fmt: skip

#: Short names for the facilities a design draws, and the color slug each takes.
FACILITIES = {"power": "red", "communications": "orange", "gas": "yellow", "water": "blue",
              "reclaimed": "purple", "sewer": "green", "survey": "pink",
              "proposed": "white"}  # fmt: skip


class MarkingError(ICTDesignError):
    """A color or facility the library does not know."""


@dataclass(frozen=True, slots=True)
class UtilityColor:
    """One color of the code: its name, the facility it marks and a screen color."""

    slug: str
    name: str
    facility: str
    hex: str
    source: str
    needs_validation: bool = False


@cache
@read_only
def utility_colors() -> dict[str, UtilityColor]:
    """Every color of the code, by slug, in the file's order.

    Returns
    -------
    dict[str, UtilityColor]
        The colors.
    """
    return {r["slug"]: UtilityColor(r["slug"], r["name"], r["facility"], r["hex"], r["source"],
                                    bool(r.get("needs_validation", False)))
            for r in rows("utility_colors", "color")}  # fmt: skip


def utility_color(slug: str) -> UtilityColor:
    """One color by its slug (``"orange"``).

    Parameters
    ----------
    slug
        The color's slug.

    Returns
    -------
    UtilityColor
        The color.

    Raises
    ------
    MarkingError
        For a slug the data does not have.
    """
    try:
        return utility_colors()[slug]
    except KeyError:
        raise MarkingError(f"No utility color “{slug}”; known: "
                           f"{', '.join(utility_colors())}.") from None  # fmt: skip


def color_for(facility: str) -> UtilityColor:
    """The color a facility is marked in, by its short name in ``FACILITIES``.

    Parameters
    ----------
    facility
        ``"power"``, ``"communications"``, ``"gas"``, ``"water"`` and so on.

    Returns
    -------
    UtilityColor
        Its color.

    Raises
    ------
    MarkingError
        For a facility not in ``FACILITIES``.
    """
    if facility not in FACILITIES:
        raise MarkingError(f"No facility “{facility}”; known: {', '.join(FACILITIES)}.")
    return utility_color(FACILITIES[facility])
