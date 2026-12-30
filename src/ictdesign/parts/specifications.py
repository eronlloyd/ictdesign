"""Transceiver specifications from ``data/specifications.toml``: the MSA and SFF documents that
define pluggable modules, by layer (form factor, management interface, optical PMD), with
each one's latest revision, where to get it and its status (active, maintenance, dormant or
superseded).

The form factors in ``data/form_factors.toml`` each name a document that defines their module
(``defining``) and a management interface, which is a row here by name (``by_name``).

>>> s = specification("qsfp-dd-hw")
>>> s.revision, s.date, s.status, s.lanes, s.lane_gbps_max
('7.1', '2024-06-25', 'active', 8, 200)
>>> [s.name for s in defining("qsfp28") if s.layer == "management"]
['SFF-8636']
>>> by_name("CMIS").revision
'5.4'
>>> specification("sff-8436").replaced_by
'sff-8665'
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError

LAYERS = ("form-factor", "management", "pmd")
STATUSES = ("active", "maintenance", "dormant", "superseded")


@dataclass(frozen=True, slots=True)
class Specification:
    """One MSA or SFF document: its layer, what it covers, its latest revision and status."""

    slug: str
    name: str
    title: str
    body: str
    layer: str  # form-factor, management or pmd
    covers: tuple[str, ...]
    status: str  # active, maintenance, dormant or superseded
    source: str
    revision: str = ""
    date: str = ""  # YYYY-MM-DD; empty where the cover is unread or unclear
    url: str = ""
    portal: str = ""
    lanes: int = 0
    lane_gbps_max: int = 0
    draft: bool = False
    replaced_by: str = ""
    note: str = ""

    @property
    def max_gbps(self) -> int:
        """The fastest module the document defines: lanes × the fastest lane rate (0 when it
        gives neither)."""
        return self.lanes * self.lane_gbps_max


@cache
@read_only
def specifications() -> dict[str, Specification]:
    """The specifications in ``data/specifications.toml``, by slug."""
    out = {}
    for r in rows("specifications", "specification"):
        r = dict(r)
        r["covers"] = tuple(r.get("covers", ()))
        out[r["slug"]] = Specification(**r)
    return out


def specification(slug: str) -> Specification:
    """A specification by slug; raises ``ValueError`` naming the ones there are.

    Parameters
    ----------
    slug
        The specification's slug.

    Returns
    -------
    Specification
        The specification.

    Raises
    ------
    ICTDesignError
        No specification has that slug.
    """
    try:
        return specifications()[slug]
    except KeyError:
        known = ", ".join(specifications())
        raise ICTDesignError(f"No specification “{slug}”; there are {known}.") from None


def by_name(name: str) -> Specification:
    """A specification by its short name, such as ``SFF-8472`` or ``CMIS``.

    Parameters
    ----------
    name
        The specification's short name.

    Returns
    -------
    Specification
        The specification.

    Raises
    ------
    ICTDesignError
        No specification has that name.
    """
    for s in specifications().values():
        if s.name == name:
            return s
    raise ICTDesignError(f"No specification named “{name}”.")


def defining(covered: str) -> list[Specification]:
    """The specifications that cover a form factor or interface slug, form factor first.

    Parameters
    ----------
    covered
        A form factor or interface slug.

    Returns
    -------
    list[Specification]
        The specifications.
    """
    found = [s for s in specifications().values() if covered in s.covers]
    return sorted(found, key=lambda s: LAYERS.index(s.layer))


def by_status(status: str) -> list[Specification]:
    """The specifications with one status, such as ``dormant``.

    Parameters
    ----------
    status
        The status.

    Returns
    -------
    list[Specification]
        The specifications.

    Raises
    ------
    ICTDesignError
        The status is not one there are.
    """
    if status not in STATUSES:
        raise ICTDesignError(f"Status is one of {', '.join(STATUSES)}, not “{status}”.")
    return [s for s in specifications().values() if s.status == status]


__all__ = ["LAYERS", "STATUSES", "Specification", "by_name", "by_status", "defining",
           "specification", "specifications"]  # fmt: skip
