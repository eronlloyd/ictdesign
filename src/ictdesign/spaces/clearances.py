"""Clear space around racks, cabinets and electrical equipment.

A ``Clearance`` is the space kept in front of, behind and beside a rack, measured from its outer
faces. Published ones come from ``data/clearances.toml`` (``clearance(slug)``); custom ones are
made directly. ``working_space`` gives the NFPA 70 (NEC) 110.26(A) working space in front of
electrical equipment (a rack-mounted UPS or a PDU panel with live parts) as a ``Clearance``, and
``provision_clearance`` the space any code's provision asks for. Both read their limits from
``ictdesign.provisions``.

``zones(width, depth, clearance)`` turns a clearance into rectangles around a footprint, so the
plan drawings can tint them and the layout checks can test them for overlaps.

>>> c = clearance("tia-569-equipment-room")
>>> c.front_mm, c.rear_mm
(900.0, 600.0)
>>> working_space(277, condition=2).front_mm
1000.0
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache, lru_cache

from .._frozen import read_only
from ..data import LENGTH_MM, rows, value
from ..errors import ICTDesignError


class ClearanceError(ICTDesignError):
    """A clearance the library can't work out."""


SIDES = ("front", "rear", "left", "right")


@dataclass(frozen=True, slots=True)
class Clearance:
    """Clear space in mm on each side of a rack: ``front`` is the side the equipment faces, and
    ``left`` and ``right`` are as seen from the front. ``width_mm`` and ``height_mm`` are the
    least width and height of the front space (NEC working space), when the source sets one."""

    front_mm: float = 0.0
    rear_mm: float = 0.0
    left_mm: float = 0.0
    right_mm: float = 0.0
    name: str = ""
    slug: str = ""
    source: str = ""
    width_mm: float | None = None
    height_mm: float | None = None

    def __post_init__(self):
        if min(self.front_mm, self.rear_mm, self.left_mm, self.right_mm) < 0:
            raise ClearanceError("A clearance cannot be negative.")

    def side(self, name: str) -> float:
        if name not in SIDES:
            raise ClearanceError(f"Side must be one of {', '.join(SIDES)}, not “{name}”.")
        return getattr(self, f"{name}_mm")

    def union(self, other: Clearance) -> Clearance:
        """The larger of the two on every side: what meets both."""
        front, rear, left, right = (max(self.side(s), other.side(s)) for s in SIDES)
        return Clearance(
            front, rear, left, right,
            name=" + ".join(n for n in (self.name, other.name) if n),
            slug="+".join(n for n in (self.slug, other.slug) if n),
            source="; ".join(n for n in (self.source, other.source) if n),
            width_mm=max(self.width_mm or 0, other.width_mm or 0) or None,
            height_mm=max(self.height_mm or 0, other.height_mm or 0) or None,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class Zone:
    """A clearance rectangle beside a footprint, in the footprint's own frame: x across the
    front (0 at the left as seen from the front), y from the front face (0) to the rear
    (positive), so the front zone has negative y."""

    side: str
    x: float
    y: float
    w: float
    h: float


def zones(width: float, depth: float, c: Clearance) -> list[Zone]:
    """The clearance around a ``width`` × ``depth`` footprint as rectangles, front zone first.
    The front zone is at least ``c.width_mm`` wide (centered), as NEC working space is.

    Parameters
    ----------
    width
        The footprint's width.
    depth
        The footprint's depth.
    c
        The clearance.

    Returns
    -------
    list[Zone]
        The zones, front first.
    """
    out = []
    if c.front_mm:
        w = max(width, c.width_mm or 0)
        out.append(Zone("front", (width - w) / 2, -c.front_mm, w, c.front_mm))
    if c.rear_mm:
        out.append(Zone("rear", 0.0, depth, width, c.rear_mm))
    if c.left_mm:
        out.append(Zone("left", -c.left_mm, 0.0, c.left_mm, depth))
    if c.right_mm:
        out.append(Zone("right", width, 0.0, c.right_mm, depth))
    return out


def _mm(row, key) -> float:
    return value(row, key, LENGTH_MM) or 0.0


@cache
@read_only
def clearances() -> dict[str, Clearance]:
    """The published and generic clearances in ``data/clearances.toml``, by slug."""
    return {
        r["slug"]: Clearance(_mm(r, "front"), _mm(r, "rear"), _mm(r, "left"), _mm(r, "right"),
                             name=r["name"], slug=r["slug"], source=r["source"])
        for r in rows("clearances", "clearance")
    }  # fmt: skip


def clearance(slug: str) -> Clearance:
    """The clearance ``slug`` from ``data/clearances.toml``.

    Parameters
    ----------
    slug
        The clearance's slug.

    Returns
    -------
    Clearance
        The clearance.
    """
    try:
        return clearances()[slug]
    except KeyError:
        raise ClearanceError(f"Unknown clearance “{slug}”.") from None


def working_space(volts_to_ground: float, condition: int = 1, *, equipment_width_mm: float = 0.0,
                  equipment_height_mm: float = 0.0) -> Clearance:  # fmt: skip
    """NEC 110.26(A) working space in front of electrical equipment at ``volts_to_ground``
    (nominal; 120 for 208Y/120 V, 277 for 480Y/277 V) under ``condition`` 1, 2 or 3. Its limits
    are the values of the provisions that ``data/clearances.toml`` names.

    Parameters
    ----------
    volts_to_ground
        The nominal voltage to ground.
    condition
        The NEC condition, 1, 2 or 3.
    equipment_width_mm
        The equipment's width, which the space is at least as wide as.
    equipment_height_mm
        The equipment's height, which the space is at least as high as.

    Returns
    -------
    Clearance
        The working space.
    """
    if condition not in (1, 2, 3):
        raise ClearanceError("The NEC condition is 1, 2 or 3.")
    if volts_to_ground <= 0:
        raise ClearanceError("The voltage to ground must be positive.")
    for r in sorted(rows("clearances", "working_space"), key=lambda r: r["volts_max"]):
        if volts_to_ground <= r["volts_max"]:
            space = _from_provisions(tuple(r["provisions"]), (
                ("condition", condition), ("equipment_height_mm", equipment_height_mm),
                ("equipment_width_mm", equipment_width_mm),
                ("voltage_to_ground_v", volts_to_ground)))  # fmt: skip
            return replace(space, name=r["name"], slug=r["slug"], source=r["source"])
    raise ClearanceError(f"No NEC 110.26 working space row covers {volts_to_ground:g} V to ground.")


_LIMITS = {"depth_mm": "front_mm", "rear_depth_mm": "rear_mm", "width_mm": "width_mm",
           "height_mm": "height_mm", "headroom_mm": "height_mm"}  # fmt: skip


def provision_clearance(provision_id: str, given: Mapping[str, object] | None = None) -> Clearance:
    """The clear space that a code's provision asks for, its limits read from the provision's
    values (``provisions.Document.limit``). A check that is held to it, such as
    ``takeoff.clearance.clear``, then reports against the clause it read.

    Parameters
    ----------
    provision_id
        The provision, such as ``osha-1910-303:2007/working-space``. Its own values count, and
        those of every provision under it that applies: ``depth_mm`` is the space in front,
        ``rear_depth_mm`` behind, and ``width_mm`` and ``height_mm`` (or ``headroom_mm``) the least
        width and height.
    given
        What the values depend on, by field, such as ``voltage_to_ground_v`` and ``condition``. A
        limit that grows with the equipment is left out until its field, such as
        ``equipment_width_mm``, is given.

    Returns
    -------
    Clearance
        The clearance, with the provision's id as its ``slug``.

    Raises
    ------
    ClearanceError
        No depth applies to what is given, or more than one does.
    DataError
        The library has no such provision.

    Examples
    --------
    >>> given = {"voltage_to_ground_v": 277, "condition": 2, "equipment_width_mm": 600}
    >>> c = provision_clearance("nfpa-70:2023/working-space", given)
    >>> c.front_mm, c.width_mm, c.source
    (1000.0, 762.0, 'nfpa-70:2023/working-space/depth, 110.26(A)(1)')
    """
    from ..provisions import document, provision

    top = provision(provision_id)
    doc = document(top.document, top.edition)
    under = [p.id for p in doc.walk() if p.id == top.id or p.id.startswith(top.id + "/")]
    space = _from_provisions(tuple(under), tuple(sorted((given or {}).items())))
    return replace(space, name=f"{doc.name}, {top.clause}", slug=top.id)


@lru_cache(maxsize=256)
def _from_provisions(ids: tuple[str, ...], given: tuple[tuple[str, object], ...]) -> Clearance:
    """The clearance that some provisions give, from every limit that applies."""
    from ..provisions import applies, document, provision

    fields = dict(given)
    got: dict[str, float] = {}
    source = ""
    asks: set[str] = set()
    for pid in ids:
        p = provision(pid)
        doc = document(p.document, p.edition)
        names = dict.fromkeys(v.name for v in p.values if v.role == "limit" and v.name in _LIMITS)
        if not applies(p, fields):
            continue
        for name in names:
            found = [v for v in doc.values(p.point, name, fields) if v.role == "limit"]
            limits = {n for v in found if (n := v.limit(fields)) is not None}
            if len(limits) > 1:
                raise ClearanceError(f"{p.id} gives more than one {name} for {_said(fields)}: "
                                     f"{', '.join(f'{x:g}' for x in sorted(limits))}.")  # fmt: skip
            if not limits:
                asks |= {f for v in p.values for f in _fields(v.when)} - set(fields)
                continue
            got[_LIMITS[name]] = limits.pop()
            if not source or name == "depth_mm":
                source = f"{p.id}, {p.clause}"
    if not got.get("front_mm") and not got.get("rear_mm"):
        need = f" It may need {', '.join(sorted(asks))}." if asks else ""
        raise ClearanceError(f"{ids[0]} gives no depth for {_said(fields)}.{need}")
    return Clearance(front_mm=got.get("front_mm", 0.0), rear_mm=got.get("rear_mm", 0.0),
                     source=source, width_mm=got.get("width_mm"),
                     height_mm=got.get("height_mm"))  # fmt: skip


def _fields(when: str) -> set[str]:
    from ..draw.expressions import parse

    return set(parse(when).fields) if when.strip() else set()


def _said(fields: Mapping[str, object]) -> str:
    return ", ".join(f"{k} {v}" for k, v in fields.items()) or "nothing given"


__all__ = [
    "ClearanceError",
    "SIDES",
    "Clearance",
    "Zone",
    "clearance",
    "clearances",
    "provision_clearance",
    "working_space",
    "zones",
]
