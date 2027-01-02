"""The vertical cable managers of a hall template's racks, sized by the cords they take (#761).

A dense network rack fills its cable managers before its tray, and a compute rack hardly uses
them, so a ``HallTemplate`` has a ``RackManagers`` for each role a rack has (``ROLES``):

* ``compute``: an SU's compute racks;
* ``network``: an SU's racks of leaf switches, or of any switches that stand in the SU;
* ``spine``: the racks of the network row.

Give a role its managers' ``width_mm``, ``depth_mm`` and how many ``sides`` of the rack have one,
or leave a size out and ``planning.floor.deal`` works it out (``pathways.managers``): the width is
what the cabinet leaves beside its 19 in rails, and the depth holds the cords of the role's fullest
rack at the template's ``manager_basis``, in steps of 10 mm, from ``LEAST_DEPTH_MM`` to half the
cabinet's depth. A role that the template doesn't list has no managers, and a rack type that
comes with its own, such as the Open Rack V3, keeps those unless a size is given.

They stand inside the cabinet, at its front, as near under the lip of the row tray's waterfalls as
the cabinet lets them, so the waterfalls come down over the managers (``pathways.components``).

``manager_fills`` gives each manager of a dealt hall with its cords, and ``check_managers`` warns
of those past the basis. Both count the cords that leave the rack, shared evenly between its
managers, by the outside diameter of their part. Cords between two devices in one rack are left
out, and so are the front-end and out-of-band cables, which a dealt hall doesn't have.

>>> from ictdesign.planning.floor import HallTemplate, deal
>>> hall = deal(HallTemplate(), "dgx-gb300", 16)
>>> leaf = next(f for f in manager_fills(hall) if "NET" in f.rack)
>>> leaf.count, round(leaf.inside_mm2), round(leaf.fill_pct, 1), leaf.status
(576, 14088, 28.9, 'ok')
>>> shallow = (RackManagers("network", depth_mm=150), RackManagers("spine"))
>>> [p.message for p in check_managers(deal(HallTemplate(managers=shallow), "dgx-gb300", 16))]
['The vertical managers of 16 network racks are past the 30 % they are held to: 46 % in \
SU1-NET, with 576 cords in each. Make them deeper, or use a wider cabinet.']
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal, get_args

from ...pathways.components import WATERFALL_LIP_MM
from ...pathways.managers import fill_fraction, side_width_mm
from ...pathways.rack_paths import ManagerFill
from ...precision import fmt, round_up, within
from ...problems import Problem
from ..reference import PlanningError

if TYPE_CHECKING:
    from ...network.topology import Topology
    from ...spaces.racks import RackType
    from . import DealtHall, HallTemplate

__all__ = ["LEAST_DEPTH_MM", "ROLES", "RackManagers", "check_managers", "manager_fills",
           "rack_role"]  # fmt: skip

Role = Literal["compute", "network", "spine"]
ROLES: tuple[Role, ...] = get_args(Role)
LEAST_DEPTH_MM = 100.0
"""The shallowest manager ``deal`` works out, however few the cords (needs validation, pending)."""
_STEP_MM = 10.0
_SLUG = "-{}-managers"  # ends the slug of a cabinet type with its role's managers in it


@dataclass(frozen=True, slots=True)
class RackManagers:
    """The vertical managers of the racks of one ``role`` (``ROLES``): one on the left of each, or
    one on each side (``sides``), ``width_mm`` by ``depth_mm`` inside. None is a size to work out
    from the cords."""

    role: Role
    width_mm: float | None = None
    depth_mm: float | None = None
    sides: int = 2

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise PlanningError(f"A rack's role is {', '.join(ROLES)}, not {self.role!r}.")
        if self.sides not in (1, 2):
            raise PlanningError(f"A {self.role} rack has a manager on 1 or 2 sides, not "
                                f"{self.sides}.")  # fmt: skip
        for size in (self.width_mm, self.depth_mm):
            if size is not None and size <= 0:
                raise PlanningError(f"The {self.role} racks' managers need a size above 0.")


def rack_role(location: str) -> Role:
    """The role of the rack at a topology's ``location``, by its name.

    Parameters
    ----------
    location
        The location, as ``network.rail.superpod`` names it.

    Returns
    -------
    Role
        ``compute``, ``network`` or ``spine``.

    Examples
    --------
    >>> [rack_role(x) for x in ("SU1-R01", "SU1-NET-P1", "SPINE-P1-1")]
    ['compute', 'network', 'spine']
    """
    if not location.startswith("SU"):
        return "spine"
    return "network" if "NET" in location or "SPINE" in location else "compute"


@dataclass(frozen=True, slots=True)
class _Cords:
    bundles: tuple[str, ...]
    count: int
    area_mm2: float


def _cords(topology: Topology) -> dict[str, _Cords]:
    """The cords that leave each rack, by its location."""
    from ...routing.demand import demand, parts

    found: dict[str, list[tuple[str, int, float]]] = defaultdict(list)
    for b in demand(topology).bundles:
        area = b.count * math.pi / 4 * parts()[b.part]["od_mm"] ** 2
        for rack in (b.a, b.b):
            found[rack.removeprefix("rack:")].append((b.name, b.count, area))
    return {k: _Cords(tuple(n for n, _, _ in v), sum(c for _, c, _ in v), sum(a for *_, a in v))
            for k, v in found.items()}  # fmt: skip


def with_role_managers(template: HallTemplate, topology: Topology,
                       kind: RackType) -> dict[str, RackType]:  # fmt: skip
    """The rack type of each role with its managers in it, for ``deal``.

    Raises
    ------
    PlanningError
        A role's managers are too wide or too deep for the cabinet.
    """
    from ...spaces.racks import with_managers

    t = template
    fullest: dict[str, float] = {}
    for location, cords in (_cords(topology) if t.managers else {}).items():
        role = rack_role(location)
        fullest[role] = max(fullest.get(role, 0.0), cords.area_mm2)
    room, half = side_width_mm(t.rack_width_mm), t.rack_depth_mm / 2
    lip = half - t.row_tray_in[0] * 25.4 / 2 - WATERFALL_LIP_MM  # back from the cabinet's front
    out: dict[str, RackType] = dict.fromkeys(ROLES, kind)
    for m in t.managers:
        if kind.managers and m.width_mm is None and m.depth_mm is None:
            continue  # a frame with managers of its own
        wide = room if m.width_mm is None else m.width_mm
        if not within(wide, room):
            raise PlanningError(f"The {m.role} racks' managers are {fmt(wide, 'mm')} wide, and a "
                                f"{fmt(t.rack_width_mm, 'mm')} cabinet leaves {fmt(room, 'mm')} on "
                                "each side of its rails: use a wider cabinet.")  # fmt: skip
        deep = m.depth_mm
        if deep is None:
            need = fullest.get(m.role, 0.0) / m.sides / fill_fraction(t.manager_basis) / wide
            deep = min(max(round_up(need / _STEP_MM) * _STEP_MM, LEAST_DEPTH_MM), half)
        if not within(deep, half):
            raise PlanningError(f"The {m.role} racks' managers are {fmt(deep, 'mm')} deep, and "
                                f"the front half of the cabinet is {fmt(half, 'mm')}.")  # fmt: skip
        inset = min(max(lip - deep / 2, 0.0), half - deep)
        made = with_managers(kind, wide, deep, inset_mm=inset)
        ours = made.managers[len(kind.managers) :][: m.sides]
        out[m.role] = replace(kind, managers=(*kind.managers, *ours),
                              slug=f"{kind.slug}{_SLUG.format(m.role)}",
                              model=f"{kind.model}, {m.role} rack")  # fmt: skip
    return out


def bare_slug(kind: RackType) -> str:
    """The slug of the template's own rack type, from one that ``with_role_managers`` made."""
    found = (kind.slug.removesuffix(_SLUG.format(role)) for role in ROLES)
    return min(found, key=len)


def managers_of(types: dict[str, RackType]) -> tuple[RackManagers, ...]:
    """The managers a template had, from a rack type of each role it dealt: which roles have them,
    and on how many sides. Their sizes are left to work out again."""
    return tuple(RackManagers(role, sides=min(len(types[role].managers), 2))
                 for role in ROLES if role in types and types[role].managers)  # fmt: skip


def manager_fills(hall: DealtHall) -> list[ManagerFill]:
    """How full each vertical manager of a dealt hall is with the cords of its fabric.

    Parameters
    ----------
    hall
        The hall, as ``planning.floor.deal`` fills it.

    Returns
    -------
    list[ManagerFill]
        One for each manager of each rack that cords leave, in the order of the layout's racks. Its
        ``cables`` are the bundles the rack's managers share, and its ``count`` its own share of
        their cords.
    """
    limit = 100 * fill_fraction(hall.template.manager_basis)
    cords = _cords(hall.topology)
    out = []
    for p in hall.layout.racks:
        mine, managers = cords.get(p.rack.name), p.rack.rack_type.managers
        if mine is None:
            continue
        n = len(managers)
        out += [ManagerFill(p.rack.name, m.name, "vertical", mine.bundles,
                            math.ceil(mine.count / n), mine.area_mm2 / n, m.inside_mm2, limit)
                for m in managers]  # fmt: skip
    return out


def check_managers(hall: DealtHall) -> list[Problem]:
    """The vertical managers of a dealt hall that hold more cords than their basis lets them.

    Parameters
    ----------
    hall
        The hall, as ``planning.floor.deal`` fills it.

    Returns
    -------
    list[Problem]
        A ``manager-fill`` warning for each role with managers past it, naming the fullest.
    """
    over: dict[str, list[ManagerFill]] = defaultdict(list)
    for f in manager_fills(hall):
        if f.status == "over":
            over[rack_role(f.rack)].append(f)
    out = []
    for role in ROLES:
        if not (found := over[role]):
            continue
        racks = tuple(dict.fromkeys(f.rack for f in found))
        top = max(found, key=lambda f: f.fill_pct)
        out.append(Problem(
            "manager-fill", f"The vertical managers of {len(racks)} {role} "
            f"rack{'s are' if len(racks) > 1 else ' are'} past the {fmt(top.limit_pct, 'pct')} "
            f"they are held to: {fmt(top.fill_pct, 'pct', places=0)} in {top.rack}, with "
            f"{top.count:,} cords in each. Make them deeper, or use a wider cabinet.", racks,
            "warning"))  # fmt: skip
    return out
