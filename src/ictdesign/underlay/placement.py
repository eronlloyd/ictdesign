"""Where an owner lets duct bank structures stand: behind the curb only, or in the roadway too
for some kinds with a traffic-rated cover. The choices are rows of ``data/underlay.toml``
(``[[placement]]``): ``behind-curb``, ``vaults-in-roadway`` and ``rated-in-roadway``. An owner
checklist names one in a ``ductbank: placement <slug>`` test (``underlay.review``), and
``underlay.follow`` lays structures out by one.

>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.underlay.placement import placement
>>> mh = Structure("MH-1", 0, 0, "mh-4x6x7-h20")
>>> hh = Structure("HH-1", 0, 0, "handhole-30x48x36-t22")
>>> placement("behind-curb").allows(mh, in_roadway=True)
(False, 'MH-1 is in the roadway; the owner keeps every structure behind the curb.')
>>> placement("vaults-in-roadway").allows(mh, in_roadway=True)[0]
True
>>> placement("vaults-in-roadway").allows(hh, in_roadway=True)[1]
'HH-1 is in the roadway; only maintenance holes may stand there.'
"""

from dataclasses import dataclass
from functools import cache
from typing import Any

from .. import data
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM

__all__ = ["Placement", "PlacementError", "placement", "placements", "rated_type"]


class PlacementError(ICTDesignError):
    """A placement the library doesn't have."""


@dataclass(frozen=True, slots=True)
class Placement:
    """Where structures may stand: its ``slug`` and ``label``, the structure kinds that may
    stand in the roadway (``roadway_kinds``, none for ``behind-curb``) and the least cover
    ``roadway_rating`` they need there."""

    slug: str
    label: str
    roadway_kinds: tuple[str, ...]
    roadway_rating: str
    source: str

    def allows(self, structure: Any, *, in_roadway: bool) -> tuple[bool, str]:
        """Whether a structure may stand where it is, and why.

        Parameters
        ----------
        structure
            A ``pathways.structures.Structure``.
        in_roadway
            Whether it stands in the roadway.

        Returns
        -------
        tuple[bool, str]
            Whether it may, and a sentence saying so.
        """
        from ..pathways.structures import rating

        tag = structure.tag
        if not in_roadway:
            return True, f"{tag} is out of the roadway."
        if not self.roadway_kinds:
            return (
                False,
                f"{tag} is in the roadway; the owner keeps every structure behind the curb.",
            )
        t = structure.structure_type
        if t.kind not in self.roadway_kinds:
            kinds = " and ".join(f"{k.replace('-', ' ')}s" for k in self.roadway_kinds)
            return False, f"{tag} is in the roadway; only {kinds} may stand there."
        need = rating(self.roadway_rating)
        have = rating(t.rating) if t.rating else None
        if have is None or have.rank < need.rank:
            rated = f"its cover rated {have.label}" if have else "its cover unrated"
            return False, (f"{tag} is in the roadway, {rated}; the roadway needs "
                           f"{need.label} or heavier.")  # fmt: skip
        return True, f"{tag} is in the roadway, its cover rated {have.label}, as the owner allows."


@cache
def _placements() -> dict[str, Placement]:
    return {r["slug"]: Placement(r["slug"], r["label"], tuple(r.get("roadway_kinds", ())),
                                 r["roadway_rating"], r["source"])
            for r in data.rows("underlay", "placement")}  # fmt: skip


def placements() -> tuple[Placement, ...]:
    """Every placement of ``data/underlay.toml``.

    Returns
    -------
    tuple[Placement, ...]
        In file order.

    Examples
    --------
    >>> [p.slug for p in placements()]
    ['behind-curb', 'vaults-in-roadway', 'rated-in-roadway']
    """
    return tuple(_placements().values())


def placement(slug: str) -> Placement:
    """A placement by its slug.

    Parameters
    ----------
    slug
        ``behind-curb``, ``vaults-in-roadway`` or ``rated-in-roadway``.

    Returns
    -------
    Placement
        The placement.

    Raises
    ------
    PlacementError
        If there is none of that slug.
    """
    try:
        return _placements()[slug]
    except KeyError:
        raise PlacementError(f"Unknown placement {slug!r}; one of "
                             f"{', '.join(_placements())}.") from None  # fmt: skip


def rated_type(structure: Any, p: Placement) -> Any:
    """The structure type to swap in so a structure may stand in the roadway: of the same
    kind, at least as large inside and rated for the roadway, the smallest such; None when
    nothing may stand there or no type fits. Where no type of its own kind is rated for the
    roadway, or its kind may not stand there (a hand hole where only vaults may), the smallest
    type of a kind that may.

    Parameters
    ----------
    structure
        A ``pathways.structures.Structure``.
    p
        The placement.

    Returns
    -------
    StructureType or None
        The type.

    Examples
    --------
    >>> from ictdesign.pathways.structures import Structure
    >>> hh = Structure("HH-1", 0, 0, "handhole-30x48x36-t22")
    >>> rated_type(hh, placement("vaults-in-roadway")).slug
    'mh-3x5x4-h20'
    >>> rated_type(hh, placement("behind-curb")) is None
    True
    """
    from ..pathways.structures import rating, structure_types

    t = structure.structure_type
    kinds = p.roadway_kinds  # the same kind first (see below), else one that may stand there
    need = rating(p.roadway_rating).rank
    tol = COINCIDENT_MM
    fits = [x for x in structure_types()
            if x.kind in kinds and x.rating and rating(x.rating).rank >= need
            and x.inside_length_mm >= t.inside_length_mm - tol
            and x.inside_width_mm >= t.inside_width_mm - tol
            and x.inside_depth_mm >= t.inside_depth_mm - tol]  # fmt: skip
    if not fits:
        return None
    return min(fits, key=lambda x: (x.kind != t.kind, x.inside_length_mm * x.inside_width_mm))
