"""Cable tray capacity for AI fabrics, planned per MW of IT load like power and cooling.

A rail-optimized fabric takes one scale-out cable per GPU per plane on each tier, and NVIDIA
has kept that while GPU power climbed, so its cables track watts: about 600 per MW of IT load
per tier across six DGX SuperPOD generations (480 to 781). ``tray_capacity`` turns a
generation of ``data/superpods.toml`` and a size, in MW or SUs, into the cables each route
class carries and the tray they need:

* ``row``: one SU's node cables (compute fabric, the nodes' Ethernet ports and, with
  ``oob="row"``, their management cords) where they reach the SU's network rack, the
  equipment distribution area to the horizontal distribution area;
* ``mda``: every leaf's spine links, network racks to the spine racks, for the whole fabric;
* ``core``: every spine's core links, in a three-tier fabric (DGX GB200);
* ``oob``: one rack's management cords, when its OOB switch is in the row rather than in the
  rack.

``fiber_scaling(ra)`` gives the same counts as one factor per MW of IT load, the fabric's
fiber scaling factor, so fiber and tray rise with the IT load in proportion, as power and
cooling do. A ``Derating`` takes off what poor cable management costs: abandoned cable left in
the tray and slack coiled in it.

``route_loads(topology, layout)`` is the exact version once a layout exists: it routes the
fabric's cables through the layout's pathways with ``routing.demand`` and reports, per route
class, the longest routed cable against 90 % of its optic's reach, the fullest run it passes
through and the cables the pathways had no room for.

Counts come from ``network.rail`` and ``network.frontend``, the cords from
``data/fabric_cords.toml``, trunks from ``data/fiber_constructions.toml``, rack power from
``data/planning.toml`` and the fill check from ``pathways.tray``. No coefficient is stored:
each is computed from those counts, so it follows the data.

>>> plan = tray_capacity("dgx-gb300", sus=4)
>>> plan.mw, plan.racks, plan.gpus
(4.8, 32, 2304)
>>> row = plan.route("row")
>>> row.cables, round(row.area_mm2), row.width_in, row.tray_tiers
(864, 6107, 12, 1)
>>> mda = plan.route("mda")
>>> [n for _, n, _ in mda.kinds], mda.width_in, mda.tray_tiers
([2304, 560], 36, 1)
>>> plan.cables_per_mw_per_tier, plan.mw_per_tray("row")
(480.0, 1.52)
>>> f = fiber_scaling("dgx-gb300")
>>> f.cables_per_mw, f.fibers_per_mw, round(f.tray_mm2_per_mw)
(960.0, 7680.0, 27143)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..cabling.cables import CableLine
from ..cabling.constructions import cable as fiber_cable
from ..cabling.interconnects import Cord, cords
from ..errors import UnknownNameError, pick
from ..network.frontend import ethernet_counts, superpod_ethernet
from ..network.rail import RailError, fabric_counts, superpod, superpods
from ..network.topology import optic as optic_row
from ..optical.components import PLANNING_CONNECTION_DB
from ..pathways import grips
from ..pathways import tray as trays
from ..precision import EPS
from ..units import in_to_mm
from .reference import PlanningError, system

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..network.topology import Topology
    from ..spaces.floor import Layout


__all__ = ["ROUTES", "Cord", "Derating", "FiberScaling", "PatchField", "RouteCheck", "RouteLoad",
           "SwitchRacks", "TrayPlan", "cord", "cords", "fiber_scaling", "paths_needed",
           "route_loads", "switch_racks", "tier_limit", "tray_capacity"]  # fmt: skip

ROUTES = ("row", "mda", "core", "oob")
_REACH_SHARE = 0.9  # NVIDIA: keep every run under 90 % of the media's maximum


def cord(slug: str) -> Cord:
    """A cord of ``data/fabric_cords.toml`` by its slug.

    Parameters
    ----------
    slug
        The cord's slug.

    Returns
    -------
    Cord
        The cord.
    """
    found = cords().get(slug)
    if found is None:
        raise PlanningError(f"No cord “{slug}” in data/fabric_cords.toml; use one of "
                            f"{', '.join(sorted(cords()))}.")  # fmt: skip
    return found


@dataclass(frozen=True, slots=True)
class Derating:
    """What poor cable management takes from a tray's capacity.

    ``abandoned_fraction`` is the share of the tray's cross-section already taken by abandoned
    cable; ``Derating.left_in_place(share)`` gives it as a share of the cables the tray was
    designed for, so a whole generation left in place is ``left_in_place(1.0)``. Dead cable
    counts toward fill as live cable does, so it comes off the fill the plan sizes to. NEC
    770.25 and 800.25 require accessible abandoned cable to be removed.

    ``coil_slack_m`` is the slack stored on each cord as a coil laid in the tray, ``coil_mm``
    the coil's diameter and ``coiled_fraction`` the share of the route's cords coiled at the
    same stretch. A coil crosses the tray's cross-section twice a loop, so where it lies the
    cord takes ``passes`` cords' area, and its weight. That is a local check: the tray is sized
    for the stretch where the coils lie, its fullest, and the rest of the route carries the
    clean load. Slack belongs in the cabinets' vertical managers or a slack tray, not the
    tray; ``tray_capacity`` refuses a coil tighter than the cord's bend radius allows.

    >>> d = Derating(abandoned_fraction=0.1, coil_slack_m=1.0, coil_mm=300.0)
    >>> round(d.passes, 2), round(d.factor(0.25), 2)
    (3.12, 0.19)
    """

    abandoned_fraction: float = 0.0
    coil_slack_m: float = 0.0
    coil_mm: float = 300.0
    coiled_fraction: float = 1.0

    @classmethod
    def left_in_place(cls, share: float, fill_fraction: float = 0.25, **kw: Any) -> Derating:
        """Abandoned cable as a share of the cables a tray sized at ``fill_fraction`` was
        designed for: 0.4 is two cables left for every five live ones.

        >>> Derating.left_in_place(0.4).abandoned_fraction
        0.1

        Parameters
        ----------
        share
            The abandoned cable, as a share of the design cable population.
        fill_fraction
            The fill the tray was designed to.
        **kw
            The coil settings, as ``Derating`` takes them.

        Returns
        -------
        Derating
            The derating.
        """
        if share < 0:
            raise PlanningError("The share of abandoned cable can't be negative.")
        return cls(abandoned_fraction=round(share * fill_fraction, 6), **kw)

    def __post_init__(self):
        if not 0 <= self.abandoned_fraction < 0.5:
            raise PlanningError("abandoned_fraction must be at least 0 and under 0.5, the most "
                                "a tray may be filled (TIA-569, NEC 392.22(A)).")  # fmt: skip
        if self.coil_slack_m < 0:
            raise PlanningError("coil_slack_m can't be negative.")
        if self.coil_mm <= 0:
            raise PlanningError("coil_mm must be above 0.")
        if not 0 <= self.coiled_fraction <= 1:
            raise PlanningError("coiled_fraction must be from 0 to 1.")

    @property
    def passes(self) -> float:
        """The cords' worth of cross-section one coiled cord takes where its coil lies."""
        return 1 + 2 * self.coil_slack_m * 1000 / (math.pi * self.coil_mm)

    @property
    def slack_multiplier(self) -> float:
        """How much the route's cord area grows where the coils lie."""
        return 1 + self.coiled_fraction * (self.passes - 1)

    def live_fill(self, fill_fraction: float) -> float:
        """The fill left for live cable once the abandoned cable is counted.

        Parameters
        ----------
        fill_fraction
            The fill the tray is sized to.

        Returns
        -------
        float
            The fill left for live cable.

        Raises
        ------
        PlanningError
            The abandoned cable already takes all of it.
        """
        live = fill_fraction - self.abandoned_fraction
        if live <= EPS:
            raise PlanningError(f"Abandoned cable at {self.abandoned_fraction:.0%} of the tray "
                                f"takes all of a {fill_fraction:.0%} fill: remove it (NEC "
                                "770.25, 800.25) or size to a higher fill.")  # fmt: skip
        return live

    def factor(self, fill_fraction: float) -> float:
        """The share of a clean tray's capacity left at ``fill_fraction``.

        Parameters
        ----------
        fill_fraction
            The fill the tray is sized to.

        Returns
        -------
        float
            The share, 1 for a clean tray.
        """
        return self.live_fill(fill_fraction) / fill_fraction / self.slack_multiplier


_CLEAN = Derating()


@dataclass(frozen=True, slots=True)
class SwitchRacks:
    """The racks a fabric's switches take, by rack units: ``switch_u`` a switch, ``usable_u``
    a rack after the ``reserve_u`` kept for its patch fields and managers; ``leaves_per_su``
    and ``spines`` the compute fabric's switches, ``leaf_racks_per_su`` and ``spine_racks`` the
    racks they need. ``lost_per_spine_rack`` is the share of leaf-to-spine capacity one spine
    rack takes with it, the spines spread evenly over the racks. Ethernet, storage and
    management switches are not counted."""

    ra: str
    sus: int
    switch: str
    switch_u: float
    usable_u: int
    leaves_per_su: int
    spines: int
    cores: int
    leaf_racks_per_su: int
    spine_racks: int
    reserve_u: int = 4

    @property
    def spines_per_rack(self) -> int:
        """The most spines in one spine rack."""
        return math.ceil(self.spines / self.spine_racks) if self.spine_racks else 0

    @property
    def lost_per_spine_rack(self) -> float:
        """The share of leaf-to-spine capacity lost with one spine rack."""
        return round(self.spines_per_rack / self.spines, 3) if self.spines else 0.0


def switch_racks(ra: str, sus: int, *, rack_u: int = 42, reserve_u: int = 4,
                 spine_racks: int | None = None) -> SwitchRacks:  # fmt: skip
    """The racks a fabric's compute switches take, by the switch's rack units.

    >>> r = switch_racks("dgx-gb300", 8)
    >>> r.switch_u, r.spines, r.spine_racks, r.spines_per_rack, r.lost_per_spine_rack
    (4.0, 36, 4, 9, 0.25)

    Parameters
    ----------
    ra
        The generation, a row of ``data/superpods.toml``.
    sus
        The scalable units.
    rack_u
        A rack's height.
    reserve_u
        The units of each rack kept for patch fields, managers and PDUs.
    spine_racks
        The racks to spread the spines over; the fewest that hold them by default.

    Returns
    -------
    SwitchRacks
        The racks.

    Raises
    ------
    PlanningError
        ``spine_racks`` too few to hold the spines, or the fabric doesn't build.
    """
    from ..spaces.racks import device_type

    row = superpods()[ra]
    try:
        c = fabric_counts(superpod(ra, sus))
    except RailError as e:
        raise PlanningError(f"{sus} SUs of {row['name']} don't build as one fabric ({e}): "
                            "plan it as several.") from None  # fmt: skip
    u = float(device_type(row["switch_type"]).u_height)
    usable = rack_u - reserve_u
    per_rack = int(usable // u)
    if per_rack < 1:
        raise PlanningError(f"A {u:g}U switch doesn't fit {usable}U of rack.")
    need = math.ceil(c.spines / per_rack)
    if spine_racks is not None and spine_racks < need:
        raise PlanningError(f"{c.spines} spines of {u:g}U need {need} racks of {usable}U, not "
                            f"{spine_racks}.")  # fmt: skip
    leaves = c.leaves // sus
    return SwitchRacks(ra, sus, row["switch_type"], u, usable, leaves, c.spines, c.cores,
                       math.ceil(leaves / per_rack), spine_racks or need, reserve_u)  # fmt: skip


@dataclass(frozen=True, slots=True)
class RouteLoad:
    """What one route class carries at its busiest point, and the tray it needs: the cables
    (``cables``, of ``kinds``: label, count, outside diameter), their cross-section
    (``area_mm2``), the tray area at the plan's fill (``tray_area_mm2``), the narrowest
    standard tray that holds it in ``tray_tiers`` stacked trays (``width_in``, ``width_mm``), and
    the media's reach: the shortest maximum among its cables (``reach_m``), 90 % of it
    (``usable_m``) and what is left for the horizontal route after the rise and drop at both
    ends and slack (``horizontal_m``). ``per`` says what the load is for: one SU, one rack or
    the whole fabric. A route split over ``paths`` parallel paths (each its own run of tray,
    by its own way) gives the load and tray of one path: ``tray_tiers`` trays stacked on each."""

    name: str
    per: str
    kinds: tuple[tuple[str, int, float], ...]
    area_mm2: float
    tray_area_mm2: float
    width_in: int
    width_mm: float
    tray_tiers: int
    fill_pct: float
    weight_kg_per_m: float
    reach_m: float | None
    usable_m: float | None
    horizontal_m: float | None
    paths: int = 1

    @property
    def cables(self) -> int:
        """Every cable on one path of the route (a trunk counts once)."""
        return sum(n for _, n, _ in self.kinds)


@dataclass(frozen=True, slots=True)
class PatchField:
    """The patch fields at one end of a route's trunks. ``route`` is the route class and
    ``end`` where they stand: ``"network racks"`` and ``"spine racks"`` (or ``"core racks"``),
    or ``"rows"`` and ``"spines"`` for pooled trunks between shared fields. There are
    ``fields`` of them, and the figures are the fullest one's: ``links`` patched in front, a
    cord each; ``trunks`` landed behind; the ``ports`` those trunks bring, one for each of
    their connectors, lit or not; and the ``rack_units`` of ``panel`` housings that holds."""

    route: str
    label: str
    end: str
    fields: int
    links: int
    trunks: int
    ports: int
    rack_units: int
    panel: str

    @property
    def spare(self) -> int:
        """The ports with a trunk behind and no cord in front."""
        return self.ports - self.links


@dataclass(frozen=True, slots=True)
class TrayPlan:
    """A fabric's tray capacity: the generation (``ra``), its size (``sus``, ``racks``,
    ``gpus``, IT load ``mw``), the load per route class (``routes``), the fabric links per
    tier (``node_links``, ``spine_links``, ``core_links``), the assumptions it made
    (``notes``), the ``derating`` it sized the tray with and, where the MDA route is trunked,
    the ``patch_fields`` at both ends of its trunks."""

    ra: str
    sus: int
    racks: int
    gpus: int
    mw: float
    rack_kw: float
    fill_fraction: float
    node_links: int
    spine_links: int
    core_links: int
    routes: tuple[RouteLoad, ...]
    notes: tuple[str, ...]
    derating: Derating = _CLEAN
    patch_fields: tuple[PatchField, ...] = ()

    def route(self, name: str) -> RouteLoad:
        """A route class by name (``row``, ``mda``, ``core``, ``oob``)."""
        for r in self.routes:
            if r.name == name:
                return r
        raise UnknownNameError(f"No {name!r} route in this plan; it has "
                       f"{', '.join(r.name for r in self.routes)}.")  # fmt: skip

    @property
    def cables_per_mw_per_tier(self) -> float:
        """Compute fabric node-to-leaf cables per MW of IT load: the coefficient that holds
        across generations."""
        return round(self.node_links / self.mw, 1)

    @property
    def cables_per_gpu_per_tier(self) -> float:
        """Node-to-leaf cables per GPU: the planes."""
        return round(self.node_links / self.gpus, 3)

    def mm2_per_mw(self, name: str) -> float:
        """Tray area per MW of IT load on a route class, at the plan's fill, counting the row
        and OOB routes once for every SU or rack they repeat in."""
        r = self.route(name)
        repeat = {"SU": self.sus, "rack": self.racks}.get(r.per, 1) * r.paths
        return round(r.tray_area_mm2 * repeat / self.mw)

    def mw_per_tray(self, name: str, width_in: int = 12, depth_mm: float = 101.6) -> float:
        """The IT load one tray of ``width_in`` carries on a route class at the plan's fill."""
        return round(_tray_mm2(in_to_mm(width_in), depth_mm) / self.mm2_per_mw(name), 2)


_MAX_PATHS = 16
_MAX_TRAY_TIERS = 3  # stacked trays on one path before the route should be split (the panel's cap)
_BASKET_RATED_DEPTH_MM = 105.0  # data/basket_loads.toml's ratings are for this depth


def _tray_mm2(width_mm: float, depth_mm: float) -> float:
    return width_mm * min(depth_mm, trays.DEPTH_CAP_MM)


@dataclass(frozen=True, slots=True)
class _Trunk:
    slug: str
    fibers: int
    od_mm: float
    weight_kg_per_m: float | None
    listing: str | None
    min_bend_radius_mm: float | None


def _panel(slug: str) -> dict:
    """A patch housing, a panel of ``data/fabric_cords.toml``."""
    from ..data import by_slug

    return pick(by_slug("fabric_cords", "panel"), slug, "patch panel")


def _trunk(slug: str) -> _Trunk:
    """A trunk assembly of ``data/fabric_cords.toml`` or a cable of
    ``data/fiber_constructions.toml``."""
    found = cords().get(slug)
    if found is not None:
        if not found.fibers:
            raise PlanningError(f"“{slug}” is a cord, not a trunk: give mda='cord'.")
        return _Trunk(slug, found.fibers, found.od_mm, found.weight_kg_per_m, found.listing,
                      found.min_bend_radius_mm)  # fmt: skip
    c = fiber_cable(slug)
    return _Trunk(slug, c.fibers, c.od_mm, c.weight_kg_per_km / 1000 or None, c.listing or None,
                  c.min_bend_radius_mm or None)  # fmt: skip


def _rack_kw(ra: str, row: dict, rack_kw: float | None) -> tuple[float, str]:
    if rack_kw is not None:
        return rack_kw, "rack power given"
    try:
        s = system(ra)
    except PlanningError:
        raise PlanningError(f"No rack power for {row['name']} in data/planning.toml: give "
                            "rack_kw.") from None  # fmt: skip
    kw = s.rack_kw if s.rack_kw is not None else s.node_kw * row["nodes_per_rack"]
    return kw, f"rack power {kw:g} kW from data/planning.toml ({s.name})"


def _fit(area_mm2: float, fill_fraction: float, depth_mm: float, tray: str,
         lines: list[CableLine],
         max_width_in: int | None = None) -> tuple[int, int, float]:  # fmt: skip
    """The narrowest standard width (in) and the tray tiers that hold ``area_mm2`` at
    ``fill_fraction``, checked against ``pathways.tray``'s TIA limit and, for basket, the
    maker's working load at the tray's width, and the fill of each tray tier."""
    for tray_tiers in range(1, 33):
        for w_in, w_mm in zip(trays.TRAY_WIDTHS_IN, trays.TRAY_WIDTHS_MM, strict=True):
            if max_width_in is not None and w_in > max_width_in:
                break
            if area_mm2 / tray_tiers <= _tray_mm2(w_mm, depth_mm) * fill_fraction:
                share = [CableLine.custom(c.od_mm, max(1, math.ceil(c.count / tray_tiers)),
                                          weight_kg_per_m=c.weight_kg_per_m, label=c.label)
                         for c in lines]  # fmt: skip
                rating = trays.basket_rating(w_mm) if tray == "basket" else None
                r = trays.calculate("tia", tray, w_mm, depth_mm, share, load=rating)
                if r.passes:
                    return w_in, tray_tiers, round(area_mm2 / tray_tiers / r.tray_area_mm2 * 100, 1)
    raise PlanningError(f"{area_mm2:,.0f} mm² does not fit 32 tray tiers.")


def tray_capacity(ra: str, *, mw: float | None = None, sus: int | None = None,
                  fill_fraction: float = 0.25, depth_mm: float = 101.6, tray: str = "ladder",
                  oob: str = "in-rack", mda: str = "mpo12-cord",
                  ethernet_ports: int | None = None, rack_kw: float | None = None,
                  load_factor: float = 1.0, ends_m: float = 3.0,
                  slack_m: float = 2.0, derating: Derating | None = None,
                  fabric_cord: str = "mpo12-cord", pulled: bool = False,
                  grip_od_mm: float | None = None, headroom_mm: float = 0.0,
                  trunk_pairs: int | None = None, backbone_paths: int = 1,
                  row_paths: int = 1, max_width_in: int | None = None,
                  trunk_base: int = 8, patch_panel: str = "mpo-housing-4u",
                  connection_db: float = PLANNING_CONNECTION_DB) -> TrayPlan:  # fmt: skip
    """The tray a fabric of ``data/superpods.toml`` takes, per route class.

    Parameters
    ----------
    ra
        The generation, a row of ``data/superpods.toml`` (``"dgx-gb300"``).
    mw
        The IT load to plan for, rounded up to whole SUs; or give ``sus``.
    sus
        The scalable units.
    fill_fraction
        The fill to size the tray at: 0.25, the TIA-569 initial target, by default; 0.5 is
        the most TIA-569, NEC 392.22(A) and NVIDIA allow.
    depth_mm
        The tray's usable depth (4 in by default; counted to 6 in at most).
    tray
        The tray type, a ``pathways.tray`` slug (``ladder``, ``basket``, ``solid``).
    oob
        ``"in-rack"``: an OOB switch in every rack, so management cords stay out of the
        tray (NVIDIA's NVL72 SuperPODs); ``"row"``: the cords run to a switch in the SU's
        network rack, on the row route, and the ``oob`` route shows one rack's.
    mda
        How the MDA route is cabled: ``"cord"`` (a ``fabric_cord`` per link), or a trunk
        between patch fields, a trunk assembly of ``data/fabric_cords.toml`` or a cable of
        ``data/fiber_constructions.toml``. Each link takes its optic's lit fibers (8 for DR4),
        and trunks run between each pair of network rack and spine rack
        (``switch_racks``).
    ethernet_ports
        The Ethernet (in-band and storage) ports each node takes to the row; from
        ``eth_node_ports`` when the generation gives it, else none.
    rack_kw
        A compute rack's IT load, in place of ``data/planning.toml``'s.
    load_factor
        The share of the rack's design maximum to plan on (1 by default).
    ends_m
        The cord's rise or drop between port and tray at each end, for the reach budget.
    slack_m
        The slack left on each cable, in all, for the reach budget.
    derating
        Abandoned cable and slack coils in the tray, which the tray is sized around; none by
        default.
    fabric_cord
        The cord of ``data/fabric_cords.toml`` each fiber link and node Ethernet port takes
        (NVIDIA's 3.0 mm MPO-12 by default; ``"mpo8-cord-2mm"`` for a 2.0 mm 8-fiber cord).
    pulled
        The MDA trunks are pulled through the tray, not laid in: the last trunk's pulling
        grip must pass over the cables already there, which holds the route's fill to
        ``pathways.grips.pulled_fill`` where that is below the design fill.
    grip_od_mm
        The trunk's pulling grip, from its maker; estimated from its connectors
        (``pathways.grips.grip_od_mm``, conservative) when not given.
    headroom_mm
        Clear height above the tray's rail the grip may ride in (0: inside the rails).
    trunk_pairs
        The pairs of patch fields the MDA trunks run between: by default one for each network
        rack and spine rack; 1 pools every link into trunks between one patch field by the rows
        and one by the spines, cross-connected to the racks at both ends.
    backbone_paths
        The parallel paths the MDA (and core) route is split over where it meets the spines:
        2 for a backbone reaching the spines from both ends, more for several corridors. Each
        path carries an even share and is sized on its own.
    row_paths
        The parallel paths an SU's row cords are split over at its network rack (2 for tray
        over both aisles beside it).
    max_width_in
        The widest tray to use (36 in by default): a route that a narrower tray can't hold
        on one tray tier takes more tray tiers.
    trunk_base
        The fibers on each of a trunk's connectors: 8 (Base-8) carries a DR4 link on every
        connector; 12 (Base-12) carries one on each 12-fiber MPO, leaving 4 fibers dark.
    patch_panel
        The housing the trunks land in, a panel of ``data/fabric_cords.toml``, whose ports and
        height give each patch field's rack units (``TrayPlan.patch_fields``).
    connection_db
        The loss of each mated pair the trunks add, against the optic's channel budget (0.5 dB
        by default; low-loss MPO connectors are specified lower).

    Returns
    -------
    TrayPlan
        The plan.

    Raises
    ------
    PlanningError
        Neither or both of ``mw`` and ``sus``, an unknown setting, no rack power, slack coils
        tighter than the cord's bend radius, ``pulled`` without a trunk, paths out of range,
        or a grip that can't pass the empty tray.
    """
    if mda == "mpo12-cord":
        mda = "cord"
    rows = superpods()
    if ra not in rows:
        raise PlanningError(f"No generation “{ra}”; use one of {', '.join(sorted(rows))}.")
    if (mw is None) == (sus is None):
        raise PlanningError("Give mw or sus, not both.")
    if not 0 < fill_fraction <= 0.5:
        raise PlanningError(
            "fill_fraction must be above 0 and at most 0.5 (TIA-569, NEC 392.22(A))."
        )
    if oob not in ("in-rack", "row"):
        raise PlanningError(f"oob must be 'in-rack' or 'row', not {oob!r}.")
    if not 0 < load_factor <= 1:
        raise PlanningError("load_factor must be above 0 and at most 1.")
    if not (1 <= backbone_paths <= _MAX_PATHS and 1 <= row_paths <= _MAX_PATHS):
        raise PlanningError(f"backbone_paths and row_paths must be 1 to {_MAX_PATHS}.")
    derating = derating or _CLEAN
    live_fill = derating.live_fill(fill_fraction)
    row = rows[ra]
    kw, kw_note = _rack_kw(ra, row, rack_kw)
    kw *= load_factor
    racks_per_su = math.ceil(row["nodes_per_su"] / row["nodes_per_rack"])
    su_mw = racks_per_su * kw / 1000
    notes = [kw_note + (f", at {load_factor:g} of it" if load_factor != 1 else "")]
    if derating != _CLEAN:
        notes.append(f"derated to {derating.factor(fill_fraction):.0%} of a clean tray: "
                     f"{derating.abandoned_fraction:.0%} abandoned, {derating.coil_slack_m:g} m "
                     f"coils of {derating.coil_mm:g} mm on {derating.coiled_fraction:.0%} of "
                     "the cords")  # fmt: skip
    if sus is None:
        sus = max(1, math.ceil(mw / su_mw - EPS))
        notes.append(f"{mw:g} MW rounds up to {sus} SUs of {su_mw:g} MW")
    gpus = sus * row["nodes_per_su"] * row["gpus_per_node"]
    racks = sus * racks_per_su
    try:
        c = fabric_counts(superpod(ra, sus))
    except RailError as e:
        raise PlanningError(f"{sus} SUs of {row['name']} don't build as one fabric ({e}): "
                            "plan it as several.") from None  # fmt: skip
    fiber = cord(fabric_cord)
    if fiber.media != "fiber" or fiber.fibers:
        raise PlanningError(f"fabric_cord must be a fiber cord, not “{fabric_cord}”.")
    bend = fiber.min_bend_radius_mm
    if derating.coil_slack_m and bend and derating.coil_mm < 2 * bend:
        raise PlanningError(f"A {derating.coil_mm:g} mm coil is tighter than {fiber.name}'s "
                            f"{bend:g} mm bend radius allows ({2 * bend:g} mm).")  # fmt: skip
    copper = cord("cat6-oob")
    fabric_optic = optic_row(row["optic"])
    fabric_reach = float(fabric_optic["reach_m"])
    routes = []

    def load(name, per, parts, reach, fill=None, paths=1):
        m = derating.slack_multiplier
        parts = [(label, math.ceil(n / paths), od, wt) for label, n, od, wt in parts]
        lines = [CableLine.custom(od, math.ceil(n * m), weight_kg_per_m=wt, label=label)
                 for label, n, od, wt in parts if n]  # fmt: skip
        area = sum(math.pi / 4 * od**2 * n for _, n, od, _ in parts)
        at = live_fill if fill is None else min(live_fill, fill)
        w_in, tray_tiers, pct = _fit(area * m, at, depth_mm, tray, lines, max_width_in)
        pct = round(pct + derating.abandoned_fraction * 100, 1)
        weight = sum(n * wt for _, n, _, wt in parts if wt) * m / tray_tiers
        usable = horizontal = None
        if reach is not None:
            usable = round(reach * _REACH_SHARE, 1)
            horizontal = round(usable - 2 * ends_m - slack_m, 1)
        routes.append(RouteLoad(
            name, per, tuple((label, n, od) for label, n, od, _ in parts if n), round(area, 1),
            round(area * m / at, 1), w_in, in_to_mm(w_in), tray_tiers, pct, round(weight, 2),
            reach, usable, horizontal, paths))  # fmt: skip

    # Row: one SU's node cables at its network rack.
    eth = row.get("eth_node_ports", 0) if ethernet_ports is None else ethernet_ports
    if not eth:
        notes.append(f"{row['name']} gives no node Ethernet ports: none counted (set "
                     "ethernet_ports)")  # fmt: skip
    per_su_nodes = c.node_links // sus
    parts = [
        (f"compute fabric ({row['optic']})", per_su_nodes, fiber.od_mm, fiber.weight_kg_per_m),
        ("node Ethernet", row["nodes_per_su"] * eth, fiber.od_mm, fiber.weight_kg_per_m),
    ]
    oob_rack = row.get("oob_node_ports", 1) * row["nodes_per_rack"] + row.get("oob_rack_ports", 0)
    if "oob_node_ports" not in row:
        notes.append("OOB: one management port per node assumed")
    reach = fabric_reach
    if oob == "row":
        parts.append(("OOB (Cat6)", oob_rack * racks_per_su, copper.od_mm, copper.weight_kg_per_m))
        reach = min(fabric_reach, copper.reach_m or fabric_reach)
    load("row", "SU", parts, reach, paths=row_paths)
    if oob == "row":
        load(
            "oob",
            "rack",
            [("OOB (Cat6)", oob_rack, copper.od_mm, copper.weight_kg_per_m)],
            copper.reach_m,
        )

    # MDA: every leaf's spine links, and the Ethernet leaves' uplinks where tabulated.
    up = 0
    if "eth_sus" in row:
        try:
            up = ethernet_counts(superpod_ethernet(ra, sus)).uplinks
        except Exception as e:
            notes.append(f"Ethernet uplinks not counted: {e}")
    fibers_per_link = fabric_optic["lit_fibers"]
    mda_fill = None
    patching: list[PatchField] = []
    if pulled and mda == "cord":
        raise PlanningError("pulled applies to trunk assemblies; cords are laid in: give a "
                            "trunk for mda.")  # fmt: skip
    if mda == "cord":
        parts = [(f"spine links ({row['optic']})", c.spine_links, fiber.od_mm,
                  fiber.weight_kg_per_m), ("Ethernet uplinks", up, fiber.od_mm,
                                           fiber.weight_kg_per_m)]  # fmt: skip
        core = [(f"core links ({row['optic']})", c.core_links, fiber.od_mm,
                 fiber.weight_kg_per_m)]  # fmt: skip
    else:
        trunk = _trunk(mda)
        if trunk_base < 1:
            raise PlanningError("trunk_base must be 1 or more.")
        per_trunk = trunk.fibers // max(fibers_per_link, trunk_base)
        if per_trunk < 1:
            raise PlanningError(f"A {trunk.fibers}-fiber trunk can't carry a "
                                f"{fibers_per_link}-fiber link.")  # fmt: skip
        sw = switch_racks(ra, sus)
        pairs = sw.leaf_racks_per_su * sus * sw.spine_racks
        if trunk_pairs is not None:
            if trunk_pairs < 1:
                raise PlanningError("trunk_pairs must be 1 or more.")
            pairs = trunk_pairs

        def trunked(label, links, pairs=pairs):
            n = pairs * math.ceil(links / pairs / per_trunk) if links else 0
            return (f"{label} in {trunk.fibers}-fiber trunks ({trunk.slug})", n, trunk.od_mm,
                    trunk.weight_kg_per_m)  # fmt: skip

        parts = [trunked("spine links", c.spine_links), trunked("Ethernet uplinks", up, 1)]
        core_pairs = min(pairs, sw.spine_racks)
        core = [trunked("core links", c.core_links, core_pairs)]
        housing = _panel(patch_panel)

        def field(route, label, links, pairs, a, b):
            """The fields at both ends of ``links`` over ``pairs`` of them: ``a`` and ``b``
            name the end and count its fields."""
            if not links:
                return
            each = math.ceil(links / pairs)
            for end, n in (a, b):
                over = math.ceil(pairs / n)  # the pairs that end in the fullest field
                trunks = over * math.ceil(each / per_trunk)
                ports = trunks * per_trunk
                units = math.ceil(ports / housing["ports"]) * housing["rack_units"]
                patching.append(PatchField(route, label, end, n, min(over * each, links), trunks,
                                           ports, units, patch_panel))  # fmt: skip

        if trunk_pairs is None:
            ends = (("network racks", sw.leaf_racks_per_su * sus), ("spine racks", sw.spine_racks))
        else:
            ends = (("rows", pairs), ("spines", pairs))
        field("mda", "spine links", c.spine_links, pairs, *ends)
        field("mda", "Ethernet uplinks", up, 1, ("rows", 1), ("spines", 1))
        field("core", "core links", c.core_links, core_pairs,
              ("spine racks", core_pairs), ("core racks", core_pairs))  # fmt: skip
        if trunk_pairs is None:
            rack_u = sw.usable_u + sw.reserve_u
            for f in patching:
                switches = {"network racks": math.ceil(sw.leaves_per_su / sw.leaf_racks_per_su),
                            "spine racks": sw.spines_per_rack}.get(f.end)  # fmt: skip
                if f.route == "mda" and switches and (
                        used := switches * sw.switch_u + f.rack_units) > rack_u:  # fmt: skip
                    notes.append(f"the patch field at each of the {f.end} takes {f.rack_units}U: "
                                 f"with {switches} switches of {sw.switch_u:g}U that is {used:g}U, "
                                 f"more than a {rack_u}U rack: give the field racks of its own "
                                 "(trunk_pairs)")  # fmt: skip
        loss = 2 * connection_db
        where = ("network-rack and spine-rack pairs" if trunk_pairs is None
                 else "pairs of patch fields, cross-connected to the racks")  # fmt: skip
        sets = f"one set for each of {pairs}"
        if pairs == 1:
            sets, where = "all in one set", "between two patch fields cross-connected to the racks"
        notes.append(f"MDA trunked: up to {per_trunk} links of {fibers_per_link} lit fibers a "
                     f"trunk, {sets} {where}, patched at both ends: 2 more "
                     f"mated pairs, {loss:g} dB at {connection_db:g} dB a connection, "
                     "against the optic's channel budget")  # fmt: skip
        if trunk.listing in (None, "", "outdoor"):
            notes.append(f"{trunk.slug} is not listed for indoor use: a hall tray needs an "
                         "OFNR or OFNP cable (NEC 770.113)")  # fmt: skip
        if pulled:
            grip = grip_od_mm or grips.grip_od_mm(trunk.fibers, trunk.od_mm)
            mda_fill = grips.pulled_fill(depth_mm, grip, headroom_mm=headroom_mm)
            if mda_fill <= 0:
                raise PlanningError(f"A {grip:g} mm pulling grip can't pass a {depth_mm:g} "
                                    "mm deep tray: lay the trunks in, or give "
                                    "headroom_mm.")  # fmt: skip
            how = "given" if grip_od_mm else "estimated from its connectors"
            held = (f"holds the MDA route to {mda_fill:.1%} fill" if mda_fill < live_fill
                    else "leaves the design fill")  # fmt: skip
            notes.append(f"MDA trunks pulled: a {grip:g} mm grip ({how}) must pass over the "
                         f"laid cables, which {held}")  # fmt: skip
        if trunk.min_bend_radius_mm:
            notes.append(f"{trunk.slug} bends no tighter than {trunk.min_bend_radius_mm:g} mm "
                         "installed: check the tray's fittings")  # fmt: skip
    load("mda", "fabric", parts, fabric_reach, mda_fill, backbone_paths)
    if c.core_links:
        load("core", "fabric", core, fabric_reach, mda_fill, backbone_paths)
    for route in routes:
        if route.tray_tiers > _MAX_TRAY_TIERS:
            notes.append(f"the {route.name} route takes {route.tray_tiers} tray tiers on a path: "
                         f"more than {_MAX_TRAY_TIERS} is not built as one path; split it "
                         "(paths_needed)")  # fmt: skip
    if tray == "basket" and depth_mm > _BASKET_RATED_DEPTH_MM:
        notes.append(f"basket load is checked against a {_BASKET_RATED_DEPTH_MM:g} mm deep "
                     "basket's rating, conservative for a deeper one")  # fmt: skip
    return TrayPlan(ra, sus, racks, gpus, round(racks * kw / 1000, 3), kw, fill_fraction,
                    c.node_links, c.spine_links, c.core_links, tuple(routes),
                    tuple(notes), derating, tuple(patching))  # fmt: skip


def paths_needed(ra: str, sus: int, *, width_in: int = 24, tray_tiers: int = 2,
                 route: str = "mda", **plan: object) -> int:  # fmt: skip
    """The fewest parallel paths a route of a pod of ``sus`` SUs needs so that each path
    takes no more than ``tray_tiers`` tray tiers no wider than ``width_in``.

    A pod here is the SUs whose leaf-to-spine cords run to one spine zone (one fabric). The
    other settings (``tray``, ``depth_mm``, ``fabric_cord``, ``fill_fraction``, ``mda``,
    ``derating``...) are ``tray_capacity``'s.

    >>> paths_needed("dgx-vera-rubin-nvl72", 18, tray="basket", depth_mm=152.4)
    4
    >>> paths_needed("dgx-vera-rubin-nvl72", 18, tray_tiers=1, tray="basket", depth_mm=152.4)
    8

    Parameters
    ----------
    ra
        The generation, a row of ``data/superpods.toml``.
    sus
        The pod's SUs.
    width_in
        The widest tray to use.
    tray_tiers
        The most tray tiers on each path.
    route
        ``"mda"`` (the backbone into the spines) or ``"row"`` (an SU's cords at its network
        rack).
    plan
        Other ``tray_capacity`` settings.

    Returns
    -------
    int
        The paths.

    Raises
    ------
    PlanningError
        An unknown route, or no number of paths up to ``_MAX_PATHS`` that fits.
    """
    if route not in ("mda", "row"):
        raise PlanningError(f"route must be 'mda' or 'row', not {route!r}.")
    if width_in < 1 or tray_tiers < 1:
        raise PlanningError("width_in and tray_tiers must be 1 or more.")
    key = "backbone_paths" if route == "mda" else "row_paths"
    for n in range(1, _MAX_PATHS + 1):
        plan_n = tray_capacity(ra, sus=sus, max_width_in=width_in, **{key: n}, **plan)  # type: ignore[arg-type]
        if plan_n.route(route).tray_tiers <= tray_tiers:
            return n
    raise PlanningError(f"{_MAX_PATHS} paths of {tray_tiers} tray tiers of {width_in} in tray "
                        f"don't hold the {route} route: use thinner cords or trunks.")  # fmt: skip


_MAX_TIERS = 4


def tier_limit(switch_ports: int, tiers: int) -> int:
    """The most endpoint ports a non-blocking fat tree of ``switch_ports``-port switches
    serves in ``tiers`` tiers: 2 x (k / 2) ** tiers, each switch below the top giving half its
    ports down.

    >>> tier_limit(144, 2), tier_limit(64, 2), tier_limit(64, 3)
    (10368, 2048, 65536)

    Parameters
    ----------
    switch_ports
        The switch's ports (its radix).
    tiers
        The tiers.

    Returns
    -------
    int
        The endpoint ports.
    """
    if switch_ports < 2 or tiers < 1:
        raise PlanningError("A fat tree needs switches of 2 ports or more and 1 tier or more.")
    return 2 * (switch_ports // 2) ** tiers


@dataclass(frozen=True, slots=True)
class FiberScaling:
    """A fabric generation's fiber scaling factor: what its compute fabric takes per MW of IT
    load, so fiber and tray are planned in proportion to the IT load, as power and cooling
    are.

    ``cables_per_tier_per_mw`` is the node-to-leaf cables per MW, which ports per GPU over kW
    per GPU set; ``tiers`` the fabric's tiers at the size it was read at (``mw``), and
    ``cables_per_mw`` every tier's cables. ``fibers_per_mw`` counts lit fibers
    (``fibers_per_link`` a link, 8 for DR4) and ``strands_per_mw`` every strand of the cords
    (``strands_per_link``). ``cord`` is the fiber cord counted, ``cord_mm2_per_mw`` the cords'
    cross-section and ``tray_mm2_per_mw`` the tray they take at ``fill_fraction`` with
    ``derating`` (``derating_factor`` of a clean tray's capacity).

    The tier count is a step, not a constant: ``switch_ports`` and ``planes`` set the most IT
    load the fabric's tiers can serve (``max_mw``), and ``demand(mw)`` adds a tier past it.
    ``tbps_per_mw_per_tier`` is the scale-out bandwidth a tier carries per MW, and
    ``rack_cables`` the node cables leaving each compute rack, which rises even where the
    factor per MW holds.

    The factor is the ML (compute) fabric's. ``frontend_cables_per_mw`` counts the front-end
    Ethernet fabric's (in-band and storage: the nodes' ports and the leaves' uplinks) and
    ``oob_cables_per_mw`` the out-of-band management cords; ``by_fabric()`` gives each
    fabric's cables and tray per MW, the factor of the whole hall being their sum.
    """

    ra: str
    name: str
    mw: float
    tiers: int
    planes: int
    switch_ports: int
    gbps: int
    cord: str
    fibers_per_link: int
    strands_per_link: int
    cables_per_tier_per_mw: float
    rack_cables: int
    cables_per_mw: float
    fibers_per_mw: float
    strands_per_mw: float
    cord_mm2_per_mw: float
    tray_mm2_per_mw: float
    fill_fraction: float
    derating: Derating
    derating_factor: float
    frontend_cables_per_mw: float = 0.0
    oob_cables_per_mw: float = 0.0
    gpu_port_count: float = 0.0
    gpu_kw: float = 0.0

    @property
    def formula_cables_per_tier_per_mw(self) -> float:
        """The factor from its two inputs alone: 1000 x ``gpu_port_count`` (scale-out ports a GPU
        takes, one per plane) / ``gpu_kw`` (IT load per GPU, the rack's over its GPUs)."""
        return round(1000 * self.gpu_port_count / self.gpu_kw, 1) if self.gpu_kw else 0.0

    def by_fabric(self, *, oob_in_row: bool = False) -> tuple[tuple[str, float, float], ...]:
        """Each fabric's cables and tray area (mm²) per MW of IT load, at the factor's fill and
        derating: ``ml`` (the factor), ``frontend`` (Ethernet, on the same fiber cords) and,
        with ``oob_in_row``, ``oob`` (Cat6 cords run to a switch in the row rather than one in
        every rack).

        Parameters
        ----------
        oob_in_row
            Count the out-of-band cords, which stay in the rack by default.

        Returns
        -------
        tuple[tuple[str, float, float], ...]
            Name, cables per MW and tray mm² per MW of each fabric.
        """
        grow = self.derating.slack_multiplier / self.derating.live_fill(self.fill_fraction)
        fiber, copper = cord(self.cord).area_mm2 * grow, cord("cat6-oob").area_mm2 * grow
        out = [("ml", self.cables_per_mw, self.tray_mm2_per_mw),
               ("frontend", self.frontend_cables_per_mw,
                round(self.frontend_cables_per_mw * fiber, 1))]  # fmt: skip
        if oob_in_row:
            out.append(("oob", self.oob_cables_per_mw, round(self.oob_cables_per_mw * copper, 1)))
        return tuple(out)

    @property
    def tbps_per_mw_per_tier(self) -> float:
        """The scale-out bandwidth one tier carries per MW of IT load, in Tb/s."""
        return round(self.cables_per_tier_per_mw * self.gbps / 1000, 1)

    def max_mw_at(self, tiers: int) -> float:
        """The most IT load a fabric of ``tiers`` tiers serves, every plane non-blocking."""
        per_plane = self.cables_per_tier_per_mw / self.planes
        return round(tier_limit(self.switch_ports, tiers) / per_plane, 1)

    @property
    def max_mw(self) -> float:
        """The most IT load the fabric's own tiers serve."""
        return self.max_mw_at(self.tiers)

    def tiers_at(self, mw: float) -> int:
        """The tiers a fabric of ``mw`` of IT load takes: the factor's own, or more past
        ``max_mw``.

        Parameters
        ----------
        mw
            The IT load.

        Returns
        -------
        int
            The tiers.

        Raises
        ------
        PlanningError
            More than four tiers.
        """
        for t in range(self.tiers, _MAX_TIERS + 1):
            if mw <= self.max_mw_at(t) + EPS:
                return t
        raise PlanningError(f"{mw:g} MW of {self.name} needs more than {_MAX_TIERS} tiers of "
                            f"{self.switch_ports}-port switches: plan it as several "
                            "fabrics.")  # fmt: skip

    def demand(self, mw: float) -> tuple[int, int, float]:
        """The compute fabric's cables, lit fibers and tray area (mm²) at ``mw`` of IT load,
        with a tier added wherever ``mw`` is past ``max_mw``.

        Parameters
        ----------
        mw
            The IT load.

        Returns
        -------
        tuple[int, int, float]
            Cables, lit fibers and tray area in mm².
        """
        scale = mw * self.tiers_at(mw) / self.tiers
        return (math.ceil(self.cables_per_mw * scale - EPS),
                math.ceil(self.fibers_per_mw * scale - EPS),
                round(self.tray_mm2_per_mw * scale))  # fmt: skip

    def mw_per_tray(self, width_in: float = 12, depth_in: float = 4, tiers: int = 1,
                    *, pile_in: float | None = None) -> float:  # fmt: skip
        """The IT load whose cords ``tiers`` of the fabric fit in one tray.

        Parameters
        ----------
        width_in
            The tray's width.
        depth_in
            The tray's usable depth (counted to 6 in at most).
        tiers
            The fabric tiers sharing the tray: 1 for a route that carries one, such as the row
            route.
        pile_in
            The deepest cord pile to count, where it is less than the tray's depth: a pile of
            thin cords deeper than about 2 to 4 in can't be traced or removed.

        Returns
        -------
        float
            The IT load, in MW.
        """
        depth = depth_in if pile_in is None else min(depth_in, pile_in)
        per_tier = self.tray_mm2_per_mw * self.tiers_share(tiers)
        return round(_tray_mm2(in_to_mm(width_in), in_to_mm(depth)) / per_tier, 2)

    def tiers_share(self, tiers: int) -> float:
        """The share of the factor that ``tiers`` of the fabric's tiers take."""
        if not 1 <= tiers <= self.tiers:
            raise PlanningError(f"tiers must be from 1 to {self.tiers}, not {tiers}.")
        return tiers / self.tiers


def fiber_scaling(ra: str, *, sus: int = 4, fill_fraction: float = 0.25,
                  derating: Derating | None = None, rack_kw: float | None = None,
                  load_factor: float = 1.0,
                  fabric_cord: str = "mpo12-cord") -> FiberScaling:  # fmt: skip
    """A generation's fiber scaling factor: its compute fabric's cables, fibers and tray per MW
    of IT load, read at ``sus`` scalable units.

    The factor counts the compute fabric's links, every tier, each a ``fabric_cord`` of
    ``data/fabric_cords.toml``. Node Ethernet, storage and management add to it, as
    ``tray_capacity`` counts them per route.

    >>> f = fiber_scaling("dgx-vera-rubin-nvl72")
    >>> f.cables_per_tier_per_mw, f.tiers, f.fibers_per_mw, f.max_mw
    (576.0, 2, 9216.0, 36.0)
    >>> f.demand(10), f.tiers_at(40), f.demand(40)[0]
    ((11520, 92160, 325720), 3, 69120)
    >>> f.mw_per_tray(24, 6), fiber_scaling("dgx-vera-rubin-nvl72",
    ...     fabric_cord="mpo8-cord-2mm").mw_per_tray(24, 6)
    (5.7, 12.84)

    Parameters
    ----------
    ra
        The generation, a row of ``data/superpods.toml``.
    sus
        The size to read the factor at (four SUs by default).
    fill_fraction
        The fill to size the tray at.
    derating
        Abandoned cable and slack coils in the tray.
    rack_kw
        A compute rack's IT load, in place of ``data/planning.toml``'s.
    load_factor
        The share of the rack's design maximum to plan on.
    fabric_cord
        The cord each link takes (NVIDIA's 3.0 mm MPO-12 by default).

    Returns
    -------
    FiberScaling
        The factor.
    """
    derating = derating or _CLEAN
    p = tray_capacity(ra, sus=sus, fill_fraction=fill_fraction, rack_kw=rack_kw,
                      load_factor=load_factor, derating=derating,
                      fabric_cord=fabric_cord)  # fmt: skip
    row = superpods()[ra]
    o = optic_row(row["optic"])
    lit = o["lit_fibers"]
    strands = o["fibers_per_connector"] * o["connectors"]
    links = p.node_links + p.spine_links + p.core_links
    tiers = 2 + bool(p.core_links)
    cord_mm2 = cord(fabric_cord).area_mm2 * links / p.mw
    row_kinds = {k: n for k, n, _ in p.route("row").kinds}
    frontend = row_kinds.get("node Ethernet", 0) * p.sus + sum(
        n for k, n, _ in p.route("mda").kinds if k.startswith("Ethernet"))  # fmt: skip
    oob = (
        row.get("oob_node_ports", 1) * row["nodes_per_rack"] + row.get("oob_rack_ports", 0)
    ) * p.racks
    tray_mm2 = cord_mm2 * derating.slack_multiplier / derating.live_fill(fill_fraction)
    return FiberScaling(ra, row["name"], p.mw, tiers, row.get("planes", 1),
                        row["switch_ports"], row["gbps"], fabric_cord, lit, strands,
                        p.cables_per_mw_per_tier, p.node_links // p.racks,
                        round(links / p.mw, 1), round(links * lit / p.mw, 1),
                        round(links * strands / p.mw, 1), round(cord_mm2, 1),
                        round(tray_mm2, 1), fill_fraction, derating,
                        round(derating.factor(fill_fraction), 3), round(frontend / p.mw, 1),
                        round(oob / p.mw, 1), round(p.node_links / p.gpus, 3),
                        round(p.rack_kw / (p.gpus / p.racks), 3))  # fmt: skip


_TIER_ROUTE = {frozenset({"server", "leaf"}): "row", frozenset({"leaf", "spine"}): "mda",
               frozenset({"spine", "super-spine"}): "core"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class RouteCheck:
    """One route class as ``route_loads`` routed it: the cables placed (``cables``) and
    left out (``unplaced``), the longest routed cable with its slack (``longest_mm``), the
    shortest reach among them (``reach_mm``, None for cables with no optic) and 90 % of it
    (``usable_mm``), whether every cable was placed within it (``within_reach``), and the
    fullest run its cables pass through (``fullest``, its pathway, and ``fill_pct`` of
    ``limit_pct``).
    ``why`` gives the first reason a bundle was left out, such as a route longer than its
    reach."""

    name: str
    cables: int
    unplaced: int
    longest_mm: int
    reach_mm: int | None
    usable_mm: int | None
    within_reach: bool
    fullest: str
    fill_pct: float
    limit_pct: float
    why: str = ""


def route_loads(topology: Topology, layout: Layout, *, racks: dict[str, str] | None = None,
                slack_mm: int = 2000, **kw: Any) -> tuple[RouteCheck, ...]:  # fmt: skip
    """Route a fabric's cables through a layout and check each route class: lengths against
    reach, and fill.

    Parameters
    ----------
    topology
        The fabric (``network.rail.superpod`` or any topology of ``server``, ``leaf``,
        ``spine`` and ``super-spine`` devices), each device's ``location`` its rack.
    layout
        The layout (``spaces.floor.Layout``) with the racks and pathways.
    racks
        A rack key for each location (``{"SU1-R01": "rack:A01"}``), as ``routing.demand``
        takes it; ``rack:<location>`` for any not given.
    slack_mm
        The slack left at each end of every cable.
    **kw
        Passed on to ``routing.demand.plan`` (``splits``, ``rules``, ``fill_limit_pct``...).

    Returns
    -------
    tuple[RouteCheck, ...]
        One check per route class the fabric has, in the order of ``ROUTES``; links that
        join other tiers are checked as ``other``.
    """
    from ..routing import build
    from ..routing.demand import demand, plan

    racks = racks or {}
    tier = {d.name: d.tier for d in topology.devices}
    where = {d.name: racks.get(d.location, f"rack:{d.location}") for d in topology.devices}
    kind: dict[tuple[str, str], dict[str, int]] = {}
    for k in topology.links:
        pair = tuple(sorted((where[k.a], where[k.b])))
        route = _TIER_ROUTE.get(frozenset({tier[k.a], tier[k.b]}), "other")
        got = kind.setdefault(pair, {})  # type: ignore[arg-type]
        got[route] = got.get(route, 0) + k.count
    need = demand(topology, racks=racks)
    route_of = {}
    for b in need.bundles:
        counts = kind.get((b.a, b.b), {"other": 1})
        route_of[b.name] = max(sorted(counts), key=lambda r: counts[r])
    done = plan(build(layout), layout, need, slack_mm=slack_mm, **kw)
    reach = {b.name: b.reach_mm for b in need.bundles}

    def base(name: str) -> str:
        return name.split("/")[0]

    out = []
    for name in (*ROUTES, "other"):
        cuts = [c for c in done.cuts if route_of[base(c.name)] == name]
        missed = [(n, why) for b, n, why in done.unplaced if route_of[b] == name]
        left = sum(n for n, _ in missed)
        if not cuts and not left:
            continue
        reaches = [v for b, v in reach.items() if route_of[b] == name and v is not None]
        r = min(reaches) if reaches else None
        usable = None if r is None else math.floor(r * _REACH_SHARE)
        longest = max((c.routed_mm for c in cuts), default=0)
        names = {c.name for c in cuts}
        fills = [f for f in done.assignment.fills if names & set(f.cables)]
        top = max(fills, key=lambda f: (f.fill_pct / f.limit_pct, f.key), default=None)
        out.append(RouteCheck(
            name, sum(c.count for c in cuts), left, longest, r, usable,
            not left and (usable is None or longest <= usable), top.pathway if top else "",
            round(top.fill_pct, 1) if top else 0.0, top.limit_pct if top else 0.0,
            missed[0][1] if missed else ""))  # fmt: skip
    return tuple(out)
