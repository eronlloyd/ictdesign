"""The last stretch of a routed cable: down a cabinet's vertical cable manager, through the
horizontal one beside its port, and how full each manager gets.

``pathways.routing`` brings every cable to the top or the bottom of its two racks. Give each
end a ``Landing``, the rack unit it plugs in at, and ``rack_paths`` carries it on:

* **Vertical managers** are the rack type's own (``spaces.racks.VerticalManager``;
  ``spaces.racks.with_managers`` adds a pair). A landing may name one. The rest are shared out
  between those on its face, the thickest first, each to the one with the least in it so far.
* **Horizontal managers** are the rack's devices whose role is ``cable-management``, such as
  ``cable-manager-1u``. A cable passes through the nearest one on its face no more than
  ``HORIZONTAL_REACH_U`` units from its own, the upper of two as near.

A manager's **fill** is its cables' area over its inside width times depth, at the section where
the most pass. Cables from overhead run from the top down to their unit, and those from under the
floor up to it. In a horizontal manager, its height times its depth is what counts, and the cables
that come in at its left and its right are judged apart, for they meet only in the middle. The
limit is a maker's published fill (``pathways.managers``), since no standard sets one. A manager
over it is a ``manager-fill`` warning.

The sizes are the managers' outer ones, with nothing taken off for fingers, spools or a door,
unless a manager has its maker's usable area (``VerticalManager.usable_mm2``), as some of the
products in ``spaces.cable_managers`` do.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type, with_managers
>>> kind = with_managers(rack_type("generic-cabinet-45u-800x1200"), 100, 150)
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
>>> for name, x in (("A1", 1000), ("A2", 5000)):
...     hcm = Device(device_type("cable-manager-1u"), 39, name=f"{name} HCM")
...     p = lay.place(Rack(kind, [hcm], name=name), x, 1000)
>>> lay.pathways.append(Pathway("Row", ((500, 2300), (7000, 2300)), 304.8, 2700))
>>> plan = route_cables(lay, [Cable(f"C{n}", "A1", "A2", CableLine.of("cat6a", 24))
...                           for n in (1, 2, 3)])
>>> ends = [Landing(c, end, u=40) for c in ("C1", "C2", "C3") for end in ("a", "b")]
>>> inside = rack_paths(lay, plan, ends)
>>> [(m.rack, m.manager, m.count, round(m.fill_pct, 1), m.status) for m in inside.managers[:3]]
[('A1', 'front left manager', 48, 14.6, 'ok'), ('A1', 'front right manager', 24, 7.3, 'ok'), \
('A1', 'A1 HCM', 48, 49.2, 'over')]
>>> inside.end("C1", "a").vertical, inside.end("C1", "a").horizontal
('front left manager', 'A1 HCM')
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from ..precision import fmt, within
from .managers import DEFAULT_BASIS
from .managers import fill_fraction as basis_fraction
from .routing import CablePlan, Problem, RoutingError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout, PlacedRack
    from ..spaces.racks import Device, VerticalManager

__all__ = ["HORIZONTAL_REACH_U", "Landing", "ManagerFill", "RackEnd", "RackPaths",
           "horizontal_managers", "rack_paths", "unit_height_mm", "vertical_managers"]  # fmt: skip

HORIZONTAL_REACH_U = 2
"""How many units a cable's port may be from a horizontal manager and still use it."""


@dataclass(frozen=True, slots=True)
class Landing:
    """Where one end (``a`` or ``b``) of a routed ``cable`` plugs in: the rack unit ``u``, counted
    as its rack's devices are, on the rack's ``face``; and the vertical ``manager`` it comes down,
    by name (left empty, ``rack_paths`` picks one)."""

    cable: str
    end: Literal["a", "b"]
    u: float
    face: Literal["front", "rear"] = "front"
    manager: str = ""


@dataclass(frozen=True, slots=True)
class RackEnd:
    """One end of a cable inside its rack: the ``rack`` by name and its index in the layout, the
    ``u`` it plugs in at and how high that is over the floor (``height_mm``), the ``vertical`` and
    ``horizontal`` managers it passes (empty for none), whether it comes from ``above``, and
    ``inside_m``, its length down the vertical manager and across to the middle of the rack."""

    cable: str
    end: str
    rack: str
    index: int
    u: float
    height_mm: float
    face: str
    vertical: str
    horizontal: str
    above: bool
    inside_m: float


@dataclass(frozen=True, slots=True)
class ManagerFill:
    """One manager at its fullest section: its ``rack`` and name, its ``kind`` (``vertical`` or
    ``horizontal``), the ``cables`` there and their ``count`` (bundles counted in full), their
    area and the manager's, its fill and limit in percent, and its ``status`` (``ok``, or
    ``over``)."""

    rack: str
    manager: str
    kind: str
    cables: tuple[str, ...]
    count: int
    area_mm2: float
    inside_mm2: float
    limit_pct: float

    @property
    def fill_pct(self) -> float:
        """The cables' area as a share of the manager's."""
        return 100 * self.area_mm2 / self.inside_mm2

    @property
    def status(self) -> str:
        """``over`` when the fill is past the limit, else ``ok``."""
        return "ok" if within(self.fill_pct, self.limit_pct) else "over"


@dataclass(frozen=True, slots=True)
class RackPaths:
    """Cables carried into their racks: each of the ``ends`` in the order given, the
    ``managers`` they fill, by rack, and the ``problems`` found."""

    ends: tuple[RackEnd, ...]
    managers: tuple[ManagerFill, ...]
    problems: tuple[Problem, ...] = ()

    def end(self, cable: str, end: str) -> RackEnd | None:
        """Where that end of ``cable`` goes in its rack, or None when no landing was given."""
        return next((e for e in self.ends if (e.cable, e.end) == (cable, end)), None)

    def manager(self, rack: str, name: str) -> ManagerFill | None:
        """A manager's fill, or None when no cable passes through it."""
        return next((m for m in self.managers if (m.rack, m.manager) == (rack, name)), None)


def unit_height_mm(placed: PlacedRack, u: float) -> float:
    """How high the middle of rack unit ``u`` is over the floor, as the rack numbers its units.

    Parameters
    ----------
    placed
        The rack.
    u
        The unit.

    Returns
    -------
    float
        The height.

    Examples
    --------
    >>> from ictdesign.spaces.floor import PlacedRack
    >>> from ictdesign.spaces.racks import Rack, rack_type
    >>> p = PlacedRack(Rack(rack_type("generic-cabinet-42u-600x1070")), 0, 0)
    >>> round(unit_height_mm(p, 2) - unit_height_mm(p, 1), 2)
    44.45
    """
    from ..spaces.rack_views import frame

    kind = placed.rack.rack_type
    n = u - kind.starting_unit
    if kind.desc_units:
        n = kind.u_height - 1 - n
    return frame(kind).base_mm + (n + 0.5) * kind.unit_mm


def rack_paths(
    layout: Layout,
    plan: CablePlan,
    landings: Sequence[Landing],
    *,
    basis: str = DEFAULT_BASIS,
    fill_fraction: float | None = None,
) -> RackPaths:
    """Carry each landing's cable into its rack and work out how full the managers get.

    Parameters
    ----------
    layout
        The layout, its rack types with their vertical managers and its racks with their devices.
    plan
        The cables routed through it (``pathways.routing.route_cables``).
    landings
        Where the cables' ends plug in, at most one for each end. An end without one is left out,
        and takes no room in a manager.
    basis
        The maker's fill to hold managers to (``pathways.managers.fill_bases``).
    fill_fraction
        A project's own limit, in place of ``basis``.

    Returns
    -------
    RackPaths
        The ends, the managers they fill and the problems.

    Raises
    ------
    RoutingError
        A landing names no cable of the plan, repeats an end, is not in the rack's units, or
        names a manager the rack does not have on that face.
    FillError
        ``basis`` is not known, or ``fill_fraction`` is not a fraction above 0.
    """
    from ..spaces.keys import rack_name
    from ..spaces.rack_views import frame

    limit = basis_fraction(basis) if fill_fraction is None else fill_fraction
    if not 0 < limit <= 1:
        raise RoutingError("fill_fraction must be above 0 and at most 1.")
    seen: set[tuple[str, str]] = set()
    lines = {}
    high = {w.name: w.elevation_mm >= 0 for w in layout.pathways}
    made: dict[tuple[str, str], RackEnd] = {}
    load: dict[tuple[int, str], float] = {}  # what each vertical manager has been given so far
    for x in landings:
        if (x.cable, x.end) in seen:
            raise RoutingError(f"{x.cable}: end {x.end} lands twice.")
        seen.add((x.cable, x.end))
        lines[x.cable] = plan.cable(x.cable).cable.line
    thickest = sorted(landings, key=lambda x: (-lines[x.cable].area_total_mm2, x.cable, x.end))
    for x in sorted(thickest, key=lambda x: not x.manager):  # those told where to go come first
        rc = plan.cable(x.cable)
        index = rc.route.a if x.end == "a" else rc.route.b
        p = layout.racks[index]
        kind, name = p.rack.rack_type, rack_name(layout, p)
        if not 0 <= x.u - kind.starting_unit <= kind.u_height - 1:
            raise RoutingError(f"{x.cable}: {name} has no unit {x.u:g}.")
        here = vertical_managers(p, x.face)
        if x.manager and x.manager not in {m.name for m in here}:
            raise RoutingError(f"{x.cable}: {name} has no vertical manager {x.manager!r} at its "
                               f"{x.face}; it has "
                               f"{', '.join(m.name for m in here) or 'none'}.")  # fmt: skip
        picked = next((m for m in here if m.name == x.manager), None) or min(
            here, key=lambda m: (load.get((index, m.name), 0.0) / m.inside_mm2,
                                 m.left_mm, m.name), default=None)  # fmt: skip
        if picked:
            k = (index, picked.name)
            load[k] = load.get(k, 0.0) + lines[x.cable].area_total_mm2
        level = unit_height_mm(p, x.u)
        across = _horizontal(p, x)
        above = high.get(_last(rc.route.pathways, x.end), True)
        turn = _middle(p, across) if across else level
        down = abs((frame(kind).height_mm if above else 0.0) - turn) + abs(turn - level)
        side = abs(frame(kind).width_mm / 2 - picked.left_mm) if picked else 0.0
        made[x.cable, x.end] = RackEnd(
            x.cable, x.end, name, index, x.u, level, x.face, picked.name if picked else "",
            across.label if across else "", above, round((down + side) / 1000, 2))  # fmt: skip
    ends = tuple(made[x.cable, x.end] for x in landings)
    fills: list[ManagerFill] = []
    for index, p in enumerate(layout.racks):
        mine = [e for e in ends if e.index == index]
        if not mine:
            continue
        name = rack_name(layout, p)
        for m in p.rack.rack_type.managers:
            into = [e for e in mine if e.vertical == m.name]
            fills += _fullest(name, m.name, "vertical", m.inside_mm2, limit, [
                [e for e in into if (e.height_mm <= z if e.above else e.height_mm >= z)]
                for z in sorted({e.height_mm for e in into})], lines)  # fmt: skip
        left = {m.name: m.left_mm < frame(p.rack.rack_type).width_mm / 2
                for m in p.rack.rack_type.managers}  # fmt: skip
        for d in horizontal_managers(p):
            into = [e for e in mine if e.horizontal == d.label and e.face == d.face]
            if not into:
                continue
            inside = d.device_type.u_height * p.rack.rack_type.unit_mm * _depth(d)
            fills += _fullest(name, d.label, "horizontal", inside, limit, [
                [e for e in into if left.get(e.vertical, True) is side] for side in (True, False)
            ], lines)  # fmt: skip
    problems = tuple(Problem(
        "manager-fill", f"{f.manager} of {f.rack} is {fmt(f.fill_pct, 'pct', places=0)} full "
        f"with {f.count} cables, over the {fmt(f.limit_pct, 'pct')} it is held to: use a larger "
        "one, or bring some of them in another way.", (f.rack, f.manager), "warning") for f in fills
        if f.status == "over")  # fmt: skip
    return RackPaths(ends, tuple(fills), problems)


def _last(pathways: Sequence[str], end: str) -> str:
    """The pathway an end leaves by."""
    return pathways[0 if end == "a" else -1] if pathways else ""


def vertical_managers(placed: PlacedRack, face: str = "front") -> list[VerticalManager]:
    """A rack's vertical managers for telecom cables on one face: its front half or its rear.

    Parameters
    ----------
    placed
        The rack.
    face
        ``front`` or ``rear``.

    Returns
    -------
    list of VerticalManager
        The managers, as the rack type lists them.
    """
    from ..spaces.rack_views import frame

    middle = frame(placed.rack.rack_type).depth_mm / 2
    return [m for m in placed.rack.rack_type.managers
            if "telecom" in m.takes and (m.back_mm <= middle) == (face == "front")]  # fmt: skip


def horizontal_managers(placed: PlacedRack) -> list[Device]:
    """A rack's horizontal managers: its mounted devices whose role is ``cable-management``.

    Parameters
    ----------
    placed
        The rack.

    Returns
    -------
    list of Device
        The managers, on both faces.
    """
    return [d for d in placed.rack.devices
            if d.position is not None and (r := d.device_type.role) is not None
            and r.slug == "cable-management"]  # fmt: skip


def _middle(p: PlacedRack, d: Device) -> float:
    """The height of a device's middle over the floor."""
    return unit_height_mm(p, (d.position or 0) + (d.device_type.u_height - 1) / 2)


def _depth(d: Device) -> float:
    if d.device_type.depth_mm is None:
        raise RoutingError(f"{d.label}: its device type needs a depth_mm to work out its fill.")
    return d.device_type.depth_mm


def _horizontal(p: PlacedRack, x: Landing) -> Device | None:
    """The horizontal manager an end passes through."""
    unit = p.rack.rack_type.unit_mm
    level = unit_height_mm(p, x.u)
    near = []
    for d in horizontal_managers(p):
        if d.face != x.face:
            continue
        at, half = _middle(p, d), d.device_type.u_height * unit / 2
        apart = abs(at - level) - half - unit / 2  # from the edge of one to the edge of the other
        if within(apart, (HORIZONTAL_REACH_U - 1) * unit):
            near.append((round(apart, 3), -at, d))
    return min(near, key=lambda t: t[:2])[2] if near else None


def _fullest(
    rack: str,
    manager: str,
    kind: str,
    inside_mm2: float,
    limit: float,
    sections: Sequence[Sequence[RackEnd]],
    lines: dict[str, CableLine],
) -> list[ManagerFill]:
    """The fill at the fullest of a manager's ``sections``, or nothing when none has a cable."""

    def area(ends: Sequence[RackEnd]) -> float:
        return sum(lines[e.cable].area_total_mm2 for e in ends)

    most = max(sections, key=area, default=())
    if not most:
        return []
    return [ManagerFill(rack, manager, kind, tuple(e.cable for e in most),
                        sum(lines[e.cable].count for e in most), area(most), inside_mm2,
                        100 * limit)]  # fmt: skip
