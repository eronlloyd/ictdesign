"""NEC cable listings for communications, coaxial, optical fiber and power-limited cables: the
mark a cable carries (CMP, OFNR, CL2...), the space it is listed for and the listings it may
be installed in place of, from ``data/cable_listings.toml``. Articles are cited by section,
and every row is marked needs validation until checked against the code's text.

>>> listing("CMR").space
'riser'
>>> may_replace("CMP", "CMR"), may_replace("CMR", "CMP")
(True, False)
>>> may_replace("OFNP", "OFCR"), may_replace("OFCP", "OFNR")
(True, False)
>>> [x.code for x in substitutes("CL2R")][:4]
['CMP', 'CMR', 'CL3P', 'CL3R']
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError

__all__ = ["SPACES", "FAMILIES", "Listing", "ListingError", "listing", "listings",
           "may_replace", "substitutes"]  # fmt: skip

#: Spaces, most demanding first.
SPACES = ("plenum", "riser", "general", "limited")
#: The families, in the order a sheet shows them, with their names.
FAMILIES = {
    "communications": "Communications",
    "coaxial": "Coaxial (CATV)",
    "optical-nonconductive": "Optical fiber, nonconductive",
    "optical-conductive": "Optical fiber, conductive",
    "class-3": "Class 3 power-limited",
    "class-2": "Class 2 power-limited",
}


class ListingError(ICTDesignError):
    """A listing the library does not know."""


@dataclass(frozen=True, slots=True)
class Listing:
    """A cable listing: its mark, family, the space it is listed for and the listings it may
    replace."""

    code: str
    family: str
    space: str
    replaces: tuple[str, ...]
    source: str
    needs_validation: bool = True

    @property
    def family_name(self) -> str:
        return FAMILIES[self.family]


@cache
def listings() -> tuple[Listing, ...]:
    """Every listing, family by family, most demanding space first.

    >>> len(listings()), listings()[0].code
    (25, 'CMP')
    """
    out = []
    for r in rows("cable_listings", "listing"):
        if r["family"] not in FAMILIES or r["space"] not in SPACES:
            raise ListingError(f"{r['code']}: unknown family or space.")
        out.append(Listing(r["code"], r["family"], r["space"], tuple(r["replaces"]),
                           r["source"], bool(r.get("needs_validation", True))))  # fmt: skip
    return tuple(out)


def listing(code: str) -> Listing:
    """The listing with mark ``code`` (any case).

    Parameters
    ----------
    code
        The mark, such as ``CMR``.

    Returns
    -------
    Listing
        The listing.
    """
    key = code.strip().upper()
    for x in listings():
        if x.code == key:
            return x
    raise ListingError(
        f"No cable listing {code!r}; known: {', '.join(x.code for x in listings())}."
    )


def may_replace(cable: str, required: str) -> bool:
    """Whether a cable listed ``cable`` may be installed where ``required`` is called for.

    Parameters
    ----------
    cable
        The cable's listing.
    required
        The listing the space or the design calls for.

    Returns
    -------
    bool
        True where the cable is the same listing or may replace it.
    """
    a, b = listing(cable), listing(required)
    return a.code == b.code or b.code in a.replaces


def substitutes(required: str) -> tuple[Listing, ...]:
    """The listings that may be installed where ``required`` is called for, most demanding
    first.

    Parameters
    ----------
    required
        The listing called for.

    Returns
    -------
    tuple[Listing, ...]
        The listings that may replace it, itself left out.
    """
    b = listing(required)
    return tuple(x for x in listings() if b.code in x.replaces)
