"""Cable tray capacity for AI fabrics, planned per MW of IT load like power and cooling.

A rail-optimized fabric takes one scale-out cable per GPU per plane on each tier, and NVIDIA
has kept that while GPU power climbed, so its cables track watts: about 600 per MW of IT load
per tier across the DGX SuperPOD generations (480 to 784). ``tray_capacity`` turns a
generation of ``data/superpods.toml`` and a size, in MW or SUs, into the cables each route
class carries and the tray they need:

* ``row``: one SU's node cables (compute fabric, the nodes' Ethernet ports and, with
  ``oob="row"``, their management cords) where they reach the SU's network rack, the
  equipment distribution area to the horizontal distribution area;
* ``mda``: every leaf's spine links, network racks to the spine racks, for the whole fabric;
* ``core``: every spine's core links, in a three-tier fabric (DGX GB200);
* ``oob``: one rack's management cords, when its OOB switch is in the row rather than in the
  rack.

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
>>> row.cables, round(row.area_mm2), row.width_in, row.levels
(864, 6107, 12, 1)
>>> mda = plan.route("mda")
>>> [n for _, n, _ in mda.kinds], mda.width_in, mda.levels
([2304, 560], 36, 1)
>>> plan.cables_per_mw_per_tier, plan.mw_per_tray("row")
(480.0, 1.52)
"""

import math
from dataclasses import dataclass

from .. import data
from ..cabling.cables import CableLine
from ..cabling.constructions import cable as fiber_cable
from ..network.frontend import ethernet_counts, superpod_ethernet
from ..network.rail import RailError, fabric_counts, superpod, superpods
from ..network.topology import optic as optic_row
from ..pathways import tray as trays
from ..precision import EPS
from ..units import in_to_mm
from .reference import PlanningError, system

__all__ = ["ROUTES", "Cord", "RouteCheck", "RouteLoad", "TrayPlan", "cord", "cords", "route_loads",
           "tray_capacity"]  # fmt: skip

ROUTES = ("row", "mda", "core", "oob")
REACH_SHARE = 0.9  # NVIDIA: keep every run under 90 % of the media's maximum


@dataclass(frozen=True, slots=True)
class Cord:
    """A cord of ``data/fabric_cords.toml``."""

    slug: str
    name: str
    media: str
    od_mm: float
    source: str
    weight_kg_per_m: float | None = None
    min_bend_radius_mm: float | None = None
    reach_m: float | None = None

    @property
    def area_mm2(self) -> float:
        """The cord's cross-section."""
        return math.pi / 4 * self.od_mm**2


def cords() -> dict[str, Cord]:
    """Every cord of ``data/fabric_cords.toml``, by slug."""
    keys = set(Cord.__dataclass_fields__)
    return {r["slug"]: Cord(**{k: v for k, v in r.items() if k in keys})
            for r in data.rows("fabric_cords", "cord")}  # fmt: skip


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
class RouteLoad:
    """What one route class carries at its busiest point, and the tray it needs: the cables
    (``cables``, of ``kinds``: label, count, outside diameter), their cross-section
    (``area_mm2``), the tray area at the plan's fill (``tray_area_mm2``), the narrowest
    standard tray that holds it in ``levels`` stacked trays (``width_in``, ``width_mm``), and
    the media's reach: the shortest maximum among its cables (``reach_m``), 90 % of it
    (``usable_m``) and what is left for the horizontal route after the rise and drop at both
    ends and slack (``horizontal_m``). ``per`` says what the load is for: one SU, one rack or
    the whole fabric."""

    name: str
    per: str
    kinds: tuple[tuple[str, int, float], ...]
    area_mm2: float
    tray_area_mm2: float
    width_in: int
    width_mm: float
    levels: int
    fill_pct: float
    weight_kg_per_m: float
    reach_m: float | None
    usable_m: float | None
    horizontal_m: float | None

    @property
    def cables(self) -> int:
        """Every cable on the route (a trunk counts once)."""
        return sum(n for _, n, _ in self.kinds)


@dataclass(frozen=True, slots=True)
class TrayPlan:
    """A fabric's tray capacity: the generation (``ra``), its size (``sus``, ``racks``,
    ``gpus``, IT load ``mw``), the load per route class (``routes``), the fabric links per
    tier (``node_links``, ``spine_links``, ``core_links``) and the assumptions it made
    (``notes``)."""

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

    def route(self, name: str) -> RouteLoad:
        """A route class by name (``row``, ``mda``, ``core``, ``oob``)."""
        for r in self.routes:
            if r.name == name:
                return r
        raise KeyError(f"No {name!r} route in this plan; it has "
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
        repeat = {"SU": self.sus, "rack": self.racks}.get(r.per, 1)
        return round(r.tray_area_mm2 * repeat / self.mw)

    def mw_per_tray(self, name: str, width_in: int = 12, depth_mm: float = 101.6) -> float:
        """The IT load one tray of ``width_in`` carries on a route class at the plan's fill."""
        return round(_tray_mm2(in_to_mm(width_in), depth_mm) / self.mm2_per_mw(name), 2)


def _tray_mm2(width_mm: float, depth_mm: float) -> float:
    return width_mm * min(depth_mm, trays.DEPTH_CAP_MM)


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
         lines: list[CableLine]) -> tuple[int, int, float]:  # fmt: skip
    """The narrowest standard width (in) and the levels that hold ``area_mm2`` at ``fill_fraction``,
    checked against ``pathways.tray``'s TIA limit, and the fill of each level."""
    for levels in range(1, 33):
        for w_in, w_mm in zip(trays.TRAY_WIDTHS_IN, trays.TRAY_WIDTHS_MM, strict=True):
            if area_mm2 / levels <= _tray_mm2(w_mm, depth_mm) * fill_fraction:
                share = [CableLine.custom(c.od_mm, max(1, math.ceil(c.count / levels)),
                                          weight_kg_per_m=c.weight_kg_per_m, label=c.label)
                         for c in lines]  # fmt: skip
                r = trays.calculate("tia", tray, w_mm, depth_mm, share)
                if r.passes:
                    return w_in, levels, round(area_mm2 / levels / r.tray_area_mm2 * 100, 1)
    raise PlanningError(f"{area_mm2:,.0f} mm² does not fit 32 levels of tray.")


def tray_capacity(ra: str, *, mw: float | None = None, sus: int | None = None,
                  fill_fraction: float = 0.25, depth_mm: float = 101.6, tray: str = "ladder",
                  oob: str = "in-rack", mda: str = "mpo12-cord",
                  ethernet_ports: int | None = None, rack_kw: float | None = None,
                  load_factor: float = 1.0, ends_m: float = 3.0,
                  slack_m: float = 2.0) -> TrayPlan:  # fmt: skip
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
        How the MDA route is cabled: ``"mpo12-cord"`` (a cord per link), or a cable of
        ``data/fiber_constructions.toml`` trunked between patch fields, each link taking the
        fibers of its optic's connector.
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
        The slack left on each cable, for the reach budget.

    Returns
    -------
    TrayPlan
        The plan.

    Raises
    ------
    PlanningError
        Neither or both of ``mw`` and ``sus``, an unknown setting, or no rack power.
    """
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
    row = rows[ra]
    kw, kw_note = _rack_kw(ra, row, rack_kw)
    kw *= load_factor
    racks_per_su = math.ceil(row["nodes_per_su"] / row["nodes_per_rack"])
    su_mw = racks_per_su * kw / 1000
    notes = [kw_note + (f", at {load_factor:g} of it" if load_factor != 1 else "")]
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
    fiber = cord("mpo12-cord")
    copper = cord("cat6-oob")
    fabric_optic = optic_row(row["optic"])
    fabric_reach = float(fabric_optic["reach_m"])
    routes = []

    def load(name, per, parts, reach):
        lines = [CableLine.custom(od, n, weight_kg_per_m=wt, label=label)
                 for label, n, od, wt in parts if n]  # fmt: skip
        area = sum(math.pi / 4 * od**2 * n for _, n, od, _ in parts)
        w_in, levels, pct = _fit(area, fill_fraction, depth_mm, tray, lines)
        weight = sum(n * wt for _, n, _, wt in parts if wt) / levels
        usable = horizontal = None
        if reach is not None:
            usable = round(reach * REACH_SHARE, 1)
            horizontal = round(usable - 2 * ends_m - slack_m, 1)
        routes.append(RouteLoad(
            name, per, tuple((label, n, od) for label, n, od, _ in parts if n), round(area, 1),
            round(area / fill_fraction, 1), w_in, in_to_mm(w_in), levels, pct, round(weight, 2),
            reach, usable, horizontal))  # fmt: skip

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
        parts.append(("OOB (Cat6)", oob_rack * racks_per_su, copper.od_mm, None))
        reach = min(fabric_reach, copper.reach_m or fabric_reach)
    load("row", "SU", parts, reach)
    if oob == "row":
        load("oob", "rack", [("OOB (Cat6)", oob_rack, copper.od_mm, None)], copper.reach_m)

    # MDA: every leaf's spine links, and the Ethernet leaves' uplinks where tabulated.
    up = 0
    if "eth_sus" in row:
        try:
            up = ethernet_counts(superpod_ethernet(ra, sus)).uplinks
        except Exception as e:
            notes.append(f"Ethernet uplinks not counted: {e}")
    fibers_per_link = fabric_optic["fibers_per_connector"] * fabric_optic["connectors"]
    if mda == "mpo12-cord":
        parts = [(f"spine links ({row['optic']})", c.spine_links, fiber.od_mm,
                  fiber.weight_kg_per_m), ("Ethernet uplinks", up, fiber.od_mm,
                                           fiber.weight_kg_per_m)]  # fmt: skip
        core = [(f"core links ({row['optic']})", c.core_links, fiber.od_mm,
                 fiber.weight_kg_per_m)]  # fmt: skip
    else:
        trunk = fiber_cable(mda)
        per_trunk = trunk.fibers // fibers_per_link
        if per_trunk < 1:
            raise PlanningError(f"A {trunk.fibers}-fiber trunk can't carry a "
                                f"{fibers_per_link}-fiber link.")  # fmt: skip
        wt = trunk.weight_kg_per_km / 1000 or None

        def trunked(label, links):
            return (
                f"{label} in {trunk.fibers}-fiber trunks ({trunk.slug})",
                math.ceil(links / per_trunk),
                trunk.od_mm,
                wt,
            )

        parts = [trunked("spine links", c.spine_links), trunked("Ethernet uplinks", up)]
        core = [trunked("core links", c.core_links)]
        notes.append(f"MDA trunked: {per_trunk} links of {fibers_per_link} fibers a trunk, "
                     "patched at both ends")  # fmt: skip
    load("mda", "fabric", parts, fabric_reach)
    if c.core_links:
        load("core", "fabric", core, fabric_reach)
    return TrayPlan(ra, sus, racks, gpus, round(racks * kw / 1000, 3), kw, fill_fraction,
                    c.node_links, c.spine_links, c.core_links, tuple(routes),
                    tuple(notes))  # fmt: skip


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


def route_loads(topology, layout, *, racks: dict[str, str] | None = None,
                slack_mm: int = 2000, **kw) -> tuple[RouteCheck, ...]:  # fmt: skip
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
        usable = None if r is None else math.floor(r * REACH_SHARE)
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
