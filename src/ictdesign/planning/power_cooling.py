"""Power and cooling on a hall plan: coolant distribution units (CDUs) and power racks on the floor,
busways over the rows, and what each row and pod draws and gives off (#980).

A hall full of racks at 120 kW or more is short of power and cooling before it is short of floor.
``power_and_cooling`` takes a layout with its racks in place, what each kind of rack draws
(``RackLoad``) and the positions still open (``OpenPlace``), and works out:

* **CDUs**: as many for each pod as its coolant's heat *and* flow need, and a spare. A pod's stand
  in its own rows first, then in the nearest row of no pod, never in another pod's.
* **Power racks**, for racks fed ±400 V DC: enough for the pod and a spare, nearest those racks.
  With a medium-voltage source (``Services.mv_source``) the racks take its 800 V DC instead: there
  are no power racks, and ``PowerCooling.mv`` shares the pods among the sources.
* **Busways**: a row's load is shared by the power paths left when the spare ones are lost. Each
  path gets as many busways as its share needs, hung over the row above its trays.
* **Heat**: each pod's IT load, what the coolant takes, what is left to the room's air, and its
  heat density over the pod's rows with half of each aisle beside them.

``PowerCooling.check`` compares all of it with what feeds it and says what is missing, and
``PowerCooling.layout`` is a layout like any other to draw, check and export. Whatever you leave out
of ``Services`` comes from ``data/planning.toml``, and ``assumptions`` lists every such value with
its source and who settles it. The pipes, tap boxes and air handlers of a planned hall come from
``planning.floor.hall_services``; the rooms upstream are not placed. A how-to guide,
[Put power and cooling on a hall plan](https://www.ictdesign.dev/howto/power-and-cooling/), goes
with it.

>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> pod = Space("eda", "Pod 1", rect(1200, 1200, 6000, 1070))
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 4000), ceiling_mm=4000), spaces=[pod])
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [Rack(kind, name=f"GPU{i}") for i in range(1, 5)]
>>> _ = hall.row(racks, (1200, 1200), group=RackGroup("row-1", "Row 1"), space=pod)
>>> free = [OpenPlace("Row 1", "Pod 1", (x, 1200, x + 600, 2270)) for x in range(3600, 7200, 600)]
>>> plan = power_and_cooling(hall, [RackLoad.of_system("GPU*", "dgx-gb200")], free)
>>> [(g.name, g.row) for g in plan.gear]
[('Pod 1 CDU 1', 'Row 1'), ('Pod 1 CDU 2', 'Row 1')]
>>> row = plan.rows[0]
>>> row.load_kw, row.paths, row.busways_per_path, row.used_pct
(628.0, 4, 1, 36.4)
>>> plan.pods[0].heat_kw_per_m2
78.7
>>> for problem in plan.check():
...     print(problem)
warning (air): 4 racks leave more than 15 kW each to the room's air, up to 18 kW: give them rear doors or in-row coolers.
"""  # noqa: E501 (one line of output)

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from ..data import LENGTH_MM, WEIGHT_KG_PER_M, by_slug, required
from ..draw import Drawing, Layer, Rect, Style, Text, text_width
from ..geometry.plan import Box, bounding_box, box_inside, boxes_overlap
from ..pathways.services import column_boxes, service_rule
from ..pathways.trapezes import Trapeze, fit_trapezes, is_over
from ..power.circuits import Feed
from ..power.ocp import MvFeed, OcpError, mv_feed, mv_source
from ..precision import EPS, fmt, within
from ..problems import Problem
from ..spaces.capacity import Parameter
from ..spaces.cooling import Fluid, flow_lpm, fluid, limit
from ..spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, RackGroup, rect
from ..spaces.hall import rack_kw
from ..spaces.rack_equipment import Equipment, equipment
from ..spaces.racks import Rack, rack_type
from ..supports.checks import FrameResult
from .reference import PlanningError, default, system

if TYPE_CHECKING:
    from .floor.pods import PodPlan

__all__ = ["Gear", "OpenPlace", "PodService", "PowerCooling", "RackLoad", "RowBusways", "RowPower",
           "Services", "add_heat", "open_places", "places_needed", "power_and_cooling"]  # fmt: skip


TOUCH_MM = 1.0  # two positions this close stand side by side

# --- what goes in --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RackLoad:
    """What each rack named ``racks`` draws (``*`` stands for any letters): its ``it_kw``, the
    share of its heat the coolant takes, and its ``supply``: ``ac`` from the busway, or ``dc`` from
    a power rack at ±400 V or a medium-voltage source at 800 V. ``source`` says where the numbers
    come from; ``assumed`` marks them as still to be confirmed. ``rear_door_kw`` is the most
    heat that a rear-door cooler behind each takes of what the coolant leaves, 0 for a rack
    without one."""

    racks: str
    it_kw: float
    liquid_fraction: float = 0.0
    supply: Literal["ac", "dc"] = "ac"
    source: str = ""
    assumed: bool = True
    rear_door_kw: float = 0.0

    def __post_init__(self):
        if self.rear_door_kw < 0:
            raise PlanningError(f"{self.racks}: a rear door takes 0 kW or more.")
        if self.it_kw < 0 or not 0 <= self.liquid_fraction <= 1:
            raise PlanningError(f"{self.racks}: a load is not below 0 kW, and the share the "
                                "coolant takes is from 0 to 1.")  # fmt: skip
        if self.supply not in ("ac", "dc"):
            raise PlanningError(f"{self.racks}: a rack's supply is ac or dc, not {self.supply}.")

    @property
    def liquid_kw(self) -> float:
        """The heat the coolant takes."""
        return self.it_kw * self.liquid_fraction

    @property
    def door_kw(self) -> float:
        """The heat its rear door takes: all that the coolant leaves, or as much as it can."""
        return min(self.it_kw - self.liquid_kw, self.rear_door_kw)

    @classmethod
    def of_system(cls, racks: str, slug: str, *, supply: Literal["ac", "dc"] = "ac") -> RackLoad:
        """The load of a rack-scale system of ``data/planning.toml``.

        Parameters
        ----------
        racks
            The racks' names, with ``*`` for any letters.
        slug
            The system, such as ``dgx-gb200``.
        supply
            How it is fed.

        Returns
        -------
        RackLoad
            Its load and the coolant's share.

        Raises
        ------
        PlanningError
            There is no such system, or its power is given by node and not by rack.
        """
        s = system(slug)
        if not s.rack_kw:
            raise PlanningError(f"{s.name} gives a node's power, not a rack's: give it_kw.")
        return cls(racks, s.rack_kw, s.liquid_fraction, supply, s.source)

    @classmethod
    def network(cls, racks: str) -> RackLoad:
        """The planning default for a rack of fabric switches, cooled by air.

        Parameters
        ----------
        racks
            The racks' names, with ``*`` for any letters.

        Returns
        -------
        RackLoad
            Switches in a rack times what each draws.
        """
        many, each = default("switches-per-rack"), default("switch-kw")
        return cls(racks, many.value * each.value, source=f"{many.source}. {each.source}")


@dataclass(frozen=True, slots=True)
class Services:
    """How the hall is powered and cooled. Every field left as None takes its planning default and
    is listed as assumed.

    ``cdu``, ``power_rack`` and ``busway`` are slugs of ``rack_equipment.toml`` and
    ``busway.toml``. ``rise_c`` is how much warmer the ``coolant`` returns. There are ``paths``
    power paths, of which ``spare_paths`` can be lost. ``busways_per_path``, ``pod_feed_kw`` and
    ``hall_feed_kw`` are what the building gives: a row, a pod or a hall that needs more is an
    error. Left out, the busways are counted from the load, and the feeds are not checked.

    ``mv_source`` is a slug of ``power.ocp.mv_source``, such as ``sst-34.5kv``: every DC-fed rack
    then takes its 800 V DC, and there are no power racks. ``mv_rating_mw`` is one of its ratings
    and ``mv_spare`` how many sources stand by."""

    cdu: str = "cdu-2mw"
    power_rack: str = "power-rack"
    busway: str = "track-1000a"
    coolant: str = "pg25"
    rise_c: float | None = None
    cdu_spare: int | None = None
    power_rack_spare: int | None = None
    voltage_v: float | None = None
    utilization_pct: float | None = None
    paths: int | None = None
    spare_paths: int | None = None
    busways_per_path: int | None = None
    pod_feed_kw: float | None = None
    hall_feed_kw: float | None = None
    mv_source: str = ""
    mv_rating_mw: float | None = None
    mv_spare: int | None = None


# field, the planning default it takes, who settles it, and how a drawing says it
_DEFAULTS = (
    ("rise_c", "liquid-delta-t-k", "mechanical", "coolant {:g} °C warmer on its return"),
    ("cdu_spare", "cdu-spare", "mechanical", "{:g} spare CDU a pod"),
    ("power_rack_spare", "power-rack-spare", "electrical", "{:g} spare power rack a pod"),
    ("mv_spare", "mv-source-spare", "electrical", "{:g} spare medium-voltage source"),
    ("voltage_v", "busway-voltage-v", "electrical", "{:g} V busways"),
    ("utilization_pct", "busway-utilization-pct", "electrical", "loaded to {:g} %"),
    ("paths", "power-paths", "electrical", "{:g} power paths"),
    ("spare_paths", "power-spare-paths", "electrical", "{:g} of them spare"),
)


@dataclass(frozen=True, slots=True)
class OpenPlace:
    """A cabinet position nothing stands in: its ``row`` by name, the ``pod`` whose row it is
    (empty for a row of no pod) and its footprint in the building. ``kept_by`` names a cabinet that
    only keeps the position open, which ``power_and_cooling`` takes away."""

    row: str
    pod: str
    box_mm: Box
    kept_by: str = ""


@dataclass(frozen=True, slots=True)
class RowBusways:
    """The busways a row has already: how many (``count``) of one ``size``, a slug of
    ``busway.toml``, and the top of the highest. With none, something else feeds the row, such as a
    power tray: it gets no busways, and what feeds it isn't checked."""

    size: str
    count: int
    top_mm: float


def open_places(plan: PodPlan, *, kept: str = "", prefix: str = "") -> list[OpenPlace]:
    """The positions a plan of the hall planner leaves empty.

    Parameters
    ----------
    plan
        The pods on their rows, from ``planning.floor``.
    kept
        A kind of ``PodRacks.network`` cabinet that only keeps positions open for this, such as
        ``SERVICE``, so that every pod has some in its own rows.
    prefix
        The one its ``place`` was given, so that the names of rows and pods agree.

    Returns
    -------
    list[OpenPlace]
        Each open position, in the order of the rows.
    """
    rows = plan.rows
    cabinets = plan.cabinets()
    holds = {(c.line, c.row, c.place): f"{prefix}{c.name}" for c in cabinets if c.kind == kept}
    taken = {(c.line, c.row, c.place) for c in cabinets} - set(holds)
    pods = {(p.corridor, n): f"{prefix}Pod {p.number}" for p in plan.pods for n in p.lines}
    # an MDA's lines hold nothing else
    mda = {(m.corridor, n) for m in plan.mdas for n in m.lines}
    return [OpenPlace(f"{prefix}Row {rows.row_number(n, r)}", pods.get((r // 2, n), ""),
                      _box(rows.room.in_building(box)), holds.get((n, r, i), ""))
            for n, r, i, box in rows.positions()
            if (n, r, i) not in taken and (r // 2, n) not in mda]  # fmt: skip


# --- what comes out ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Gear:
    """A CDU or power rack on the floor: its ``name``, its ``item`` in ``rack_equipment.toml``, the
    ``pod`` it serves, the ``row`` it stands in, how many ``places`` it takes, its footprint, and
    the ``input_kw`` it draws from the row's busways."""

    name: str
    item: Equipment
    pod: str
    row: str
    places: int
    box_mm: Box
    input_kw: float


@dataclass(frozen=True, slots=True)
class RowPower:
    """What a row draws from its busways, ``load_kw``, and what feeds it: the ``paths``, how many
    can be lost, the busways on each and the most one busway may carry. ``hung_kg_per_m`` is all of
    them together, without tap boxes; ``top_mm`` the top of the highest. ``crowded`` says that a
    column leaves room for fewer of them side by side, so that more hang over others, where the
    whips to the cabinets often find no way down."""

    name: str
    load_kw: float
    paths: int
    spare_paths: int
    busways_per_path: int
    busway_kw: float
    hung_kg_per_m: float
    top_mm: float
    crowded: bool = False

    @property
    def feed_kw(self) -> float:
        """What the paths left carry when the spare ones are lost."""
        return round((self.paths - self.spare_paths) * self.busways_per_path * self.busway_kw, 1)

    @property
    def used_pct(self) -> float:
        """The load as a share of ``feed_kw``."""
        return round(100 * self.load_kw / self.feed_kw, 1) if self.feed_kw else 0.0


@dataclass(frozen=True, slots=True)
class PodService:
    """A pod's power and cooling. ``heat_kw`` is its racks' IT load, of which the coolant takes
    ``liquid_kw`` at ``flow_lpm``; ``feed_kw`` is all it draws, with its CDUs' pumps and the losses
    of its power racks or medium-voltage sources. ``cdus`` and ``power_racks`` stand of the
    ``cdus_needed`` and ``power_racks_needed`` that carry it without a spare, and ``places_needed``
    is the cabinet positions all of them take, spares included. ``area_m2`` is its rows' footprint
    with half of the space to the next row, or to the wall, before and behind each. ``dc_run_mm`` is
    the farthest a DC-fed rack stands from the nearest power rack, along the rows and across them.
    ``dc_kw`` is the load of its DC-fed racks, and ``door_kw`` the heat its rear doors take, in the
    building's water and not the coolant."""

    name: str
    racks: int
    heat_kw: float
    liquid_kw: float
    flow_lpm: float
    feed_kw: float
    area_m2: float
    cdus: int
    cdus_needed: int
    power_racks: int
    power_racks_needed: int
    places_needed: int
    dc_run_mm: float | None
    outline_mm: Box
    dc_kw: float = 0.0
    door_kw: float = 0.0

    @property
    def air_kw(self) -> float:
        """The heat left to the room's air."""
        return round(self.heat_kw - self.liquid_kw - self.door_kw, 1)

    @property
    def heat_kw_per_m2(self) -> float:
        """The IT load over ``area_m2``."""
        return round(self.heat_kw / self.area_m2, 1) if self.area_m2 else 0.0


@dataclass(frozen=True)
class PowerCooling:
    """The result: the ``layout`` with everything on it, the ``gear`` on its floor, each row's
    power (``rows``), each pod's (``pods``), and the ``assumptions`` behind them by name. Made by
    ``power_and_cooling``."""

    layout: Layout
    services: Services
    gear: tuple[Gear, ...]
    rows: tuple[RowPower, ...]
    pods: tuple[PodService, ...]
    assumptions: dict[str, Parameter]
    air_kw: tuple[tuple[str, float], ...]  # each rack's heat left to the air, by name
    without_load: tuple[str, ...]
    mv: MvFeed | None = None  # the medium-voltage sources, by the DC load of each pod
    air_handlers_kw: float = 0.0  # what the room's air handlers draw, when it is known

    @property
    def heat_kw(self) -> float:
        """The hall's IT load."""
        return round(sum(p.heat_kw for p in self.pods), 1)

    @property
    def feed_kw(self) -> float:
        """All the hall's racks, CDUs and power racks draw, with its air handlers."""
        return round(sum(p.feed_kw for p in self.pods) + self.air_handlers_kw, 1)

    def supports(self, **how: Any) -> list[tuple[Trapeze, FrameResult]]:
        """The trapezes that hold the hall's trays and busways, each on the lightest rods and
        clamps that carry it (``pathways.trapezes.fit_trapezes``). Trays count at their full rated
        load and busways at their own weight, without tap boxes.

        Parameters
        ----------
        how
            Its other arguments: ``made_of`` for another anchor, or ``plan`` for the cables
            routed there in place of the trays' rating.

        Returns
        -------
        list[tuple[Trapeze, FrameResult]]
            Each trapeze and the load on its strut, rods and anchors.
        """
        return fit_trapezes(self.layout, **{"share": True, **how})

    def check(self) -> list[Problem]:
        """What falls short.

        Returns
        -------
        list[Problem]
            ``cdu`` and ``power-rack``: not enough, or no spare; ``row``, ``pod`` and ``hall``:
            more load than the feed; ``ceiling``: busways higher than the room; ``dc-run``: a
            power rack too far off; ``air``: racks that leave more to the air than an aisle cools;
            ``load``: racks with no load given; ``mv-source``: a pod over the rating
            of its medium-voltage source; ``support``: trapezes that no rod and clamp of
            ``supports`` holds.
        """
        s, out = self.services, []
        for p in self.pods:
            both = (("cdu", "CDUs", p.cdus, p.cdus_needed, s.cdu_spare or 0, s.cdu),
                    ("power-rack", "power racks", p.power_racks, p.power_racks_needed,
                     s.power_rack_spare or 0, s.power_rack))  # fmt: skip
            for kind, words, there, need, spare, slug in both:
                if not need or there >= need + spare:
                    continue
                room = f"the open positions in reach hold {there}"
                source = equipment(slug).source
                if there < need:
                    out.append(Problem(kind, f"{p.name} needs {need} {words} and {spare} spare: "
                                       f"{room}. Keep {p.places_needed} positions open for it.",
                                       (p.name,), source=source))  # fmt: skip
                else:
                    out.append(Problem(kind, f"{p.name} has {there} {words}, which carry it, but "
                                       f"not the {spare} spare asked for: {room}.", (p.name,),
                                       "warning", source))  # fmt: skip
            if s.pod_feed_kw is not None and not within(p.feed_kw, s.pod_feed_kw):
                out.append(Problem("pod", f"{p.name} draws {p.feed_kw:,.0f} kW, over the "
                                   f"{s.pod_feed_kw:,.0f} kW it is fed.", (p.name,)))  # fmt: skip
            most = default("dc-cable-m")
            if p.dc_run_mm is not None and not within(p.dc_run_mm, most.value * 1000):
                out.append(Problem("dc-run", f"{p.name} has a rack {p.dc_run_mm / 1000:.1f} m from "
                                   "its nearest power rack: the drop of its cable is budgeted for "
                                   f"{most.value:g} m.", (p.name,), "warning",
                                   most.source))  # fmt: skip
        for r in self.rows:
            if not within(r.load_kw, r.feed_kw):
                out.append(Problem("row", f"{r.name} draws {r.load_kw:,.0f} kW, over the "
                                   f"{r.feed_kw:,.0f} kW of its busways with {r.spare_paths} of "
                                   f"{r.paths} paths lost.", (r.name,)))  # fmt: skip
        ceiling = self.layout.ceiling()
        if high := [r for r in self.rows if not within(r.top_mm, ceiling)]:
            top = max(r.top_mm for r in high)
            out.append(Problem("ceiling", f"The busways over {len(high)} rows reach {top:,.0f} mm, "
                               f"over the {ceiling:,.0f} mm ceiling.",
                               tuple(r.name for r in high)))  # fmt: skip
        if s.hall_feed_kw is not None and not within(self.feed_kw, s.hall_feed_kw):
            out.append(Problem("hall", f"The hall draws {self.feed_kw:,.0f} kW, over the "
                               f"{s.hall_feed_kw:,.0f} kW it is fed."))  # fmt: skip
        if self.mv:
            out += [Problem("mv-source", x, source=self.mv.source.source) for x in self.mv.failures]
        aisle = limit("air-cooled-rack-kw")
        if hot := [(n, kw) for n, kw in self.air_kw if not within(kw, aisle)]:
            out.append(Problem("air", f"{len(hot):,} racks leave more than {aisle:g} kW each to "
                               f"the room's air, up to {max(kw for _, kw in hot):g} kW: give them "
                               "rear doors or in-row coolers.", tuple(n for n, _ in hot),
                               "warning"))  # fmt: skip
        if self.rows and (over := [x for x in self.supports() if is_over(x[1])]):
            holds = list(dict.fromkeys(h.pathway for t, _ in over for h in t.holds))
            n, (first, load) = len(over), over[0]
            kg = fmt(sum(a.load_kg for a in load.anchors), "load_kg", commas=True, places=0)
            out.append(Problem("support", f"{n:,} trapeze{'s are' if n > 1 else ' is'} over "
                               f"{'their ratings' if n > 1 else 'its rating'} on the largest rods "
                               f"and clamps, such as the one that holds {kg} under "
                               f"{first.holds[0].pathway}: hang them from inserts in the slab, or "
                               "closer together.", tuple(holds)))  # fmt: skip
        if self.without_load:
            out.append(Problem("load", f"{len(self.without_load):,} racks have no load given and "
                               f"count as 0 kW, such as {self.without_load[0]}.",
                               self.without_load, "warning"))  # fmt: skip
        return out


# --- the work ------------------------------------------------------------------------------


@dataclass(slots=True)
class _Draw:
    """What one rack draws."""

    rack: PlacedRack
    it_kw: float = 0.0
    liquid_kw: float = 0.0
    supply: str = "ac"
    door_kw: float = 0.0


Taker = tuple[str, float, float]  # pod, and the point its gear should be near


class _Floor:
    """The open positions, handed out one piece of gear at a time."""

    def __init__(self, places: Iterable[OpenPlace], facings: dict[str, str]):
        self.facings = facings
        rows: dict[str, list[OpenPlace]] = defaultdict(list)
        for p in places:
            rows[p.row].append(p)
        self.blocks: list[list[OpenPlace]] = []  # positions side by side in a row
        for row in rows.values():
            row.sort(key=lambda p: p.box_mm)
            for p in row:
                last = self.blocks[-1][-1] if self.blocks else None
                if last and last.row == p.row and _touch(last.box_mm, p.box_mm):
                    self.blocks[-1].append(p)
                else:
                    self.blocks.append([p])

    def take(self, item: Equipment, to: Taker, *, near: bool) -> tuple[OpenPlace, int, Box] | None:
        """The best positions for an item, taken out: in the pod's own rows first. ``near``
        chooses the closest place; otherwise its own rows fill from their far ends."""
        pod, x, y = to
        best: tuple[Any, ...] | None = None
        for b, block in enumerate(self.blocks):
            if block[0].pod not in (pod, ""):
                continue
            own = block[0].pod == pod
            along = _along(block)
            wide = block[0].box_mm[along + 2] - block[0].box_mm[along]
            k = math.ceil(item.size_mm()[0] / wide - EPS)
            if len(block) < k:
                continue
            ends = range(len(block) - k + 1) if near else (0, len(block) - k)
            for i in ends:
                box = _around(p.box_mm for p in block[i : i + k])
                far = math.dist(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), (x, y))
                key = (not own, 0, round(far), b, i)
                if own and not near:
                    key = (False, -len(block), -round(far), b, i)
                if best is None or key < best[0]:
                    best = (key, b, i, k, box, along)
        if best is None:
            return None
        _, b, i, k, box, along = best
        block = self.blocks.pop(b)
        self.blocks[b:b] = [part for part in (block[:i], block[i + k :]) if part]
        return block[i], k, self._stand(item, block[i], box, along)

    def _stand(self, item: Equipment, place: OpenPlace, box: Box, along: int) -> Box:
        """The item's footprint, its front in line with the cabinets'."""
        wide, _, deep = item.size_mm()
        lo = [box[0], box[1]]
        facing = self.facings.get(place.row, "south")
        if facing in ("south", "east"):
            lo[1 - along] = box[3 - along] - deep
        size = (wide, deep) if along == 0 else (deep, wide)
        return (lo[0], lo[1], lo[0] + size[0], lo[1] + size[1])


def _box(b: Sequence[float]) -> Box:
    return b[0], b[1], b[2], b[3]


def _corners(b: Box) -> tuple[tuple[float, float], ...]:
    return ((b[0], b[1]), (b[2], b[3]))


def _touch(a: Box, b: Box) -> bool:
    return (abs(a[2] - b[0]) < TOUCH_MM and abs(a[1] - b[1]) < TOUCH_MM) or (
        abs(a[3] - b[1]) < TOUCH_MM and abs(a[0] - b[0]) < TOUCH_MM
    )


def _along(block: Sequence[OpenPlace]) -> int:
    """The axis a row runs along: 0 for x. A cabinet is taken to be deeper than it is wide when it
    stands alone."""
    a, b = block[0].box_mm, block[-1].box_mm
    if a != b:
        return 0 if abs(a[1] - b[1]) < TOUCH_MM else 1
    return 0 if a[2] - a[0] < a[3] - a[1] else 1


def _settle(s: Services) -> tuple[Services, dict[str, Parameter]]:
    """The services with every default filled in, and what was filled in."""
    given: dict[str, Any] = {}
    out: dict[str, Parameter] = {}
    for name, slug, owner, says in _DEFAULTS:
        if getattr(s, name) is None:
            d = default(slug)
            given[name] = d.value
            out[name] = Parameter(d.value, owner, "assumed", d.source, says.format(d.value))
    s = replace(s, **given)
    assert s.paths is not None
    assert s.spare_paths is not None
    if not 0 <= s.spare_paths < s.paths:
        raise PlanningError(f"Of {s.paths} power paths, {s.spare_paths} can't be spare.")
    if s.busways_per_path is not None and s.busways_per_path < 1:
        raise PlanningError("Each path has at least one busway.")
    if min(s.cdu_spare or 0, s.power_rack_spare or 0, s.mv_spare or 0) < 0:
        raise PlanningError("A number of spares is not below 0.")
    if s.mv_source:
        try:
            ratings = mv_source(s.mv_source).ratings_mw
        except OcpError as e:
            raise PlanningError(str(e)) from None
        if s.mv_rating_mw is not None and s.mv_rating_mw not in ratings:
            raise PlanningError(f"{s.mv_source} comes rated for "
                                f"{' or '.join(f'{r:g}' for r in ratings)} MW.")  # fmt: skip
    return s, out


def _draws(layout: Layout, loads: Sequence[RackLoad],
           kinds: Mapping[str, str]) -> tuple[list[_Draw], list[str]]:  # fmt: skip
    draws, without = [], []
    for p in layout.racks:
        called = p.rack.name, kinds.get(p.rack.name, p.rack.name)
        load = next((x for x in loads if any(fnmatchcase(c, x.racks) for c in called)), None)
        if load:
            draws.append(_Draw(p, load.it_kw, load.liquid_kw, load.supply, load.door_kw))
            continue
        draws.append(_Draw(p, rack_kw(p)))
        if p.rack.power_budget_w is None and not p.rack.devices:
            without.append(p.rack.name)
    return draws, without


def power_and_cooling(layout: Layout, loads: Sequence[RackLoad],
                      places: Iterable[OpenPlace] = (),
                      services: Services | None = None, *,
                      kinds: Mapping[str, str] | None = None,
                      own: Mapping[str, RowBusways] | None = None,
                      under_mm: float = 0.0) -> PowerCooling:  # fmt: skip
    """Put CDUs, power racks and busways on a hall's plan, and work out each row's and pod's load.

    Parameters
    ----------
    layout
        The hall with its racks, each with its row as its group and its pod as its space, as
        ``planning.floor`` places them. It is left as it is. Racks of no space are one more pod,
        named after the floor.
    loads
        What the racks draw; the first that matches a rack's name counts. A rack none matches
        counts with its power budget, or its devices' planned draw.
    places
        The positions that may be used, from ``open_places``. With none, nothing is placed, and the
        check says how many positions to keep open.
    services
        How the hall is powered and cooled; planning defaults when left out.
    kinds
        The kind of each rack, by its name; ``loads`` may then name kinds.
    own
        The busways some rows have already, by the row's name. Those rows get no others, and their
        load is checked against these.
    under_mm
        The room to leave under each busway for its tap boxes, where the ceiling is high enough.

    Returns
    -------
    PowerCooling
        The layout with everything on it, and the numbers. The same input always gives the same.

    Raises
    ------
    PlanningError
        A slug isn't in the data, the voltage is over the busway's, or a number can't be.
    """
    s, assumed = _settle(services or Services())
    try:
        cdu, power_rack, coolant = equipment(s.cdu), equipment(s.power_rack), fluid(s.coolant)
    except (KeyError, ValueError) as e:
        raise PlanningError(str(e.args[0] if e.args else e)) from None
    track = by_slug("busway", "busway").get(s.busway)
    if track is None:
        raise PlanningError(f"No busway “{s.busway}” in data/busway.toml; there are: "
                            f"{', '.join(by_slug('busway', 'busway'))}.")  # fmt: skip
    if not cdu.cooling_w or not power_rack.supply_w:
        raise PlanningError(f"{cdu.name} has no cooling_w, or {power_rack.name} no supply_w.")
    assert s.voltage_v is not None
    assert s.rise_c is not None
    if s.voltage_v > track["max_v"]:
        raise PlanningError(f"{track['name']} is for up to {track['max_v']} V, not "
                            f"{s.voltage_v:g} V.")  # fmt: skip
    places = list(places)
    kept = {p.kept_by for p in places if p.kept_by}
    layout = replace(layout, racks=[p for p in layout.racks if p.rack.name not in kept])
    draws, without = _draws(layout, loads, kinds or {})
    fed_dc = any(x.supply == "dc" for x in loads)
    if not (s.mv_source and fed_dc):
        assumed.pop("mv_spare", None)
    if fed_dc and not s.mv_source:
        d = default("power-rack-efficiency-pct")
        assumed["power_rack_efficiency_pct"] = Parameter(
            d.value, "electrical", "assumed", d.source, f"power racks {d.value:g} % efficient"
        )
    else:
        assumed.pop("power_rack_spare", None)
    for x in loads:
        if x.assumed:
            cooled = (f"{x.liquid_fraction:.0%} to the coolant" if x.liquid_fraction
                      else "all to the air")  # fmt: skip
            says = f"{x.racks} racks {x.it_kw:g} kW, {cooled}"
            assumed[f"it_kw of {x.racks}"] = Parameter(x.it_kw, "owner", "assumed", x.source, says)
    assumed["power_factor"] = Parameter(1.0, "electrical", "assumed", "Planning default: a busway "
                                        "carries as many kW as kVA", "power factor 1")  # fmt: skip

    facings = {p.group.name: p.facing for p in layout.racks if p.group}
    floor = _Floor(places, facings)
    feed = _mv(draws, layout, s, assumed)
    byname: dict[str, list[_Draw]] = {}
    for d_ in draws:
        byname.setdefault(d_.rack.space.name if d_.rack.space else layout.floor.name, []).append(d_)
    bays = _row_areas(layout)
    needs = [_need(pod, mine, s, cdu, power_rack, coolant) for pod, mine in byname.items()]
    # what every pod can't do without comes before anyone's spare
    for spare in (False, True):
        for n in needs:
            _stand(n, floor, s, cdu, power_rack, spare=spare)
    made = [_service(n, s, cdu, power_rack, bays) for n in needs]
    pods, gear = [p for p, _ in made], [g for _, every in made for g in every]
    trays = [w for w in layout.pathways if w.service != "power" and w.kind == "overhead"]
    rows, busways = _busways(layout, draws, gear, trays, s, track, assumed, own or {},
                             under_mm)  # fmt: skip
    things = [Keepout(g.name, _outline(g.box_mm),
                    "equipment" if g.item is cdu else "electrical", 0.0, g.item.size_mm()[1])
            for g in gear]  # fmt: skip
    racks = [replace(d_.rack, rack=replace(d_.rack.rack, power_budget_w=d_.it_kw * 1000))
             for d_ in draws]  # fmt: skip
    out = replace(
        layout,
        racks=racks,
        pathways=[*layout.pathways, *busways],
        floor=replace(layout.floor, keepouts=[*layout.floor.keepouts, *things]),
    )
    air = tuple((d_.rack.rack.name, round(d_.it_kw - d_.liquid_kw - d_.door_kw, 2)) for d_ in draws)
    return PowerCooling(out, s, tuple(gear), rows, tuple(pods), assumed, air, tuple(without), feed)


def _mv(draws: Sequence[_Draw], layout: Layout, s: Services,
        assumed: dict[str, Parameter]) -> MvFeed | None:  # fmt: skip
    """The medium-voltage sources for the DC load of each pod, and what they assume."""
    if not s.mv_source:
        return None
    pods: dict[str, float] = defaultdict(float)
    for d in draws:
        if d.supply == "dc" and d.it_kw:
            pods[d.rack.space.name if d.rack.space else layout.floor.name] += d.it_kw
    if not pods:
        return None
    source = mv_source(s.mv_source)
    pods = {k: round(kw, 1) for k, kw in pods.items()}
    feed = mv_feed(source, pods, rating_mw=s.mv_rating_mw, spare=s.mv_spare)
    new = {
        "mv_efficiency_pct": (source.min_efficiency_pct, "medium-voltage sources "
                              f"{source.min_efficiency_pct:g} % efficient"),
        "mv_direct": (source.output_v, f"DC-fed racks take {source.output_v:g} V DC as it comes "
                      "from the sources"),
    }  # fmt: skip
    if s.mv_rating_mw is None and len(source.ratings_mw) > 1:
        new["mv_rating_mw"] = (feed.rating_mw, f"medium-voltage sources of {feed.rating_mw:g} MW")
    for k, (v, says) in new.items():
        assumed[k] = Parameter(v, "electrical", "assumed", source.source, says)
    return feed


def places_needed(racks: Sequence[str], loads: Sequence[RackLoad],
                  services: Services | None = None, *,
                  kinds: Mapping[str, str] | None = None,
                  place_mm: float = 600) -> int:  # fmt: skip
    """The cabinet positions, ``place_mm`` wide, that the CDUs and power racks of one pod take,
    spares included, before anything is placed.

    >>> gpus = [f"GPU{i}" for i in range(16)]
    >>> places_needed(gpus, [RackLoad.of_system("GPU*", "dgx-gb200")])
    9

    Parameters
    ----------
    racks
        The pod's racks, by name.
    loads, services, kinds
        As for ``power_and_cooling``.
    place_mm
        How wide a position is.

    Returns
    -------
    int
        The positions; 0 for a pod that air cools and the busways feed.
    """
    kind = replace(rack_type("generic-cabinet-42u-600x1070"), outer_width_mm=place_mm)
    floor = Floor("Pod", rect(0, 0, len(racks) * place_mm, 5000))
    row = RackGroup("row", "Row 1")
    pod = Layout(floor, racks=[PlacedRack(Rack(kind, name=n), i * place_mm, 1200, group=row)
                               for i, n in enumerate(racks)])  # fmt: skip
    return power_and_cooling(pod, loads, (), services, kinds=kinds).pods[0].places_needed


def _outline(b: Box) -> tuple[tuple[float, float], ...]:
    return tuple(rect(b[0], b[1], b[2] - b[0], b[3] - b[1]))


@dataclass(slots=True)
class _Need:
    """A pod, how much of each it needs, and where that stands so far."""

    pod: str
    draws: list[_Draw]
    heat_kw: float
    liquid_kw: float
    flow_lpm: float
    dc_kw: float
    cdus: int
    power_racks: int
    cdu_at: list[tuple[OpenPlace, int, Box]]
    rack_at: list[tuple[OpenPlace, int, Box]]


def _need(pod: str, mine: list[_Draw], s: Services, cdu: Equipment, power_rack: Equipment,
          coolant: Fluid) -> _Need:  # fmt: skip
    assert s.rise_c is not None
    heat, liquid = sum(d.it_kw for d in mine), sum(d.liquid_kw for d in mine)
    flow = flow_lpm(liquid, s.rise_c, coolant) if liquid else 0.0
    cdus = math.ceil(liquid * 1000 / (cdu.cooling_w or 1) - EPS)
    if cdu.flow_lpm:
        cdus = max(cdus, math.ceil(flow / cdu.flow_lpm - EPS))
    dc = sum(d.it_kw for d in mine if d.supply == "dc")
    power_racks = 0 if s.mv_source else math.ceil(dc * 1000 / (power_rack.supply_w or 1) - EPS)
    return _Need(pod, mine, heat, liquid, flow, dc, cdus, power_racks, [], [])


def _stand(n: _Need, floor: _Floor, s: Services, cdu: Equipment, power_rack: Equipment, *,
           spare: bool) -> None:  # fmt: skip
    """Find places for what the pod needs, or for its spares."""
    middle = _center(_around(d.rack.box_mm for d in n.draws))
    if fed := [_center(d.rack.box_mm) for d in n.draws if d.supply == "dc"]:
        mid = (sum(c[0] for c in fed) / len(fed), sum(c[1] for c in fed) / len(fed))
    else:
        mid = middle
    for item, need, more, there, at, near in (
        (cdu, n.cdus, s.cdu_spare or 0, n.cdu_at, middle, False),
        (power_rack, n.power_racks, s.power_rack_spare or 0, n.rack_at, mid, True),
    ):
        want = need + (more if spare and need else 0)
        while len(there) < want and (found := floor.take(item, (n.pod, *at), near=near)):
            there.append(found)


def _service(n: _Need, s: Services, cdu: Equipment, power_rack: Equipment,
             bays: dict[str, float]) -> tuple[PodService, list[Gear]]:  # fmt: skip
    """The pod added up, and its gear by name."""
    pumps = (cdu.load_w or 0) / 1000
    efficiency = (mv_source(s.mv_source).min_efficiency_pct if s.mv_source
                  else default("power-rack-efficiency-pct").value)  # fmt: skip
    takes = n.dc_kw / (efficiency / 100)
    gear = [Gear(f"{n.pod} CDU {i}", cdu, n.pod, a[0].row, a[1], a[2], pumps)
            for i, a in enumerate(n.cdu_at, 1)]  # fmt: skip
    most = (power_rack.supply_w or 0) / 1000 * takes / n.dc_kw if n.dc_kw else 0.0
    gear += [Gear(f"{n.pod} power rack {i}", power_rack, n.pod, a[0].row, a[1], a[2],
                  min(takes / len(n.rack_at), most))
             for i, a in enumerate(n.rack_at, 1)]  # fmt: skip
    run = None
    if ends := [_center(a[2]) for a in n.rack_at]:
        run = max(
            min(abs(x - u) + abs(y - v) for u, v in ends)
            for x, y in (_center(d.rack.box_mm) for d in n.draws if d.supply == "dc")
        )
    wide = min(n.draws[0].rack.size_mm)
    places = 0
    for item, need, more in ((cdu, n.cdus, s.cdu_spare), (power_rack, n.power_racks,
                                                          s.power_rack_spare)):  # fmt: skip
        if need:
            places += (need + (more or 0)) * math.ceil(item.size_mm()[0] / wide - EPS)
    area = round(sum(bays[d.rack.rack.name] for d in n.draws), 1)
    feed = n.heat_kw + takes - n.dc_kw + len(n.cdu_at) * pumps
    box = _around(d.rack.box_mm for d in n.draws)
    door = round(sum(d.door_kw for d in n.draws), 1)
    return PodService(n.pod, len(n.draws), round(n.heat_kw, 1), round(n.liquid_kw, 1), n.flow_lpm,
                      round(feed, 1), area, len(n.cdu_at), n.cdus, len(n.rack_at), n.power_racks,
                      places, run, box, dc_kw=round(n.dc_kw, 1), door_kw=door), gear  # fmt: skip


def _row_areas(layout: Layout, most_mm: float = math.inf, *,
               to_wall: float = 0.5) -> dict[str, float]:  # fmt: skip
    """The floor each rack takes, in m²: its footprint, and in front and behind half of the way to
    the next row, or the share ``to_wall`` of the way to the wall, up to ``most_mm`` on each
    side."""
    rows: dict[str, list[PlacedRack]] = defaultdict(list)
    for i, p in enumerate(layout.racks):
        rows[p.group.name if p.group else f"\0{i}"].append(p)
    boxes = {name: _around(p.box_mm for p in row) for name, row in rows.items()}
    walls, out = layout.floor.bounds, {}
    for name, row in rows.items():
        k = 0 if row[0].facing in ("north", "south") else 1  # the axis it runs along
        lo, hi = boxes[name][1 - k], boxes[name][3 - k]
        side = [
            b
            for other, b in boxes.items()
            if other != name and b[k] < boxes[name][k + 2] and b[k + 2] > boxes[name][k]
        ]
        before = max((b[3 - k] for b in side if b[3 - k] <= lo), default=None)
        after = min((b[1 - k] for b in side if b[1 - k] >= hi), default=None)
        front = (lo - before) / 2 if before is not None else (lo - walls[1 - k]) * to_wall
        back = (after - hi) / 2 if after is not None else (walls[3 - k] - hi) * to_wall
        deep = hi - lo + min(front, most_mm) + min(back, most_mm)
        for p in row:
            out[p.rack.name] = (p.box_mm[k + 2] - p.box_mm[k]) * deep / 1e6
    return out


def _around(boxes: Iterable[Box]) -> Box:
    return bounding_box([q for b in boxes for q in _corners(b)])


def _center(b: Box) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _busways(layout: Layout, draws: list[_Draw], gear: list[Gear], trays: list[Pathway],
             s: Services, track: dict[str, Any], assumed: dict[str, Parameter],
             own: Mapping[str, RowBusways], under_mm: float
             ) -> tuple[tuple[RowPower, ...], list[Pathway]]:  # fmt: skip
    """The busways over each row: side by side across the cabinets and clear of the columns, one
    layer above another, over whatever tray crosses the row."""
    assert s.paths is not None
    assert s.spare_paths is not None
    assert s.voltage_v is not None
    assert s.utilization_pct is not None
    volts, loaded = s.voltage_v, s.utilization_pct

    def carries(row: Mapping[str, Any]) -> float:
        feed = Feed("Busway", voltage_v=volts, amperage_a=row["amperage_a"],
                    phase="three-phase", max_utilization_pct=loaded)  # fmt: skip
        return feed.available_w / 1000

    each = carries(track)
    gap = default("busway-gap-mm")
    above = by_slug("clearances", "overhead")["tray-access"]
    clear = required(above, "distance", LENGTH_MM)
    assumed["busway_gap_mm"] = Parameter(gap.value, "electrical", "assumed", gap.source,
                                          f"{gap.value:g} mm between busways")  # fmt: skip
    assumed["busway_above_tray_mm"] = Parameter(round(clear, 1), "electrical", "assumed",
                                                above["source"],
                                                f"busways {clear:.0f} mm above trays")  # fmt: skip
    wide = required(track, "width", LENGTH_MM)
    high = required(track, "height", LENGTH_MM)
    heavy = required(track, "weight", WEIGHT_KG_PER_M)
    load: dict[str, float] = {}
    boxes: dict[str, list[Box]] = {}
    tall: dict[str, float] = {}
    for d in draws:
        if not d.rack.group:
            continue
        name = d.rack.group.name
        load[name] = load.get(name, 0.0) + (d.it_kw if d.supply == "ac" else 0.0)
        boxes.setdefault(name, []).append(d.rack.box_mm)
        tall[name] = max(tall.get(name, 0.0), d.rack.rack.rack_type.outer_height_mm or 2000.0)
    for g in gear:
        load[g.row] = load.get(g.row, 0.0) + g.input_kw
        boxes.setdefault(g.row, []).append(g.box_mm)
        tall[g.row] = max(tall.get(g.row, 0.0), g.item.size_mm()[1])
    facing = {d.rack.group.name: d.rack.facing for d in draws if d.rack.group}
    columns, aside = column_boxes(layout), service_rule("service-gap-mm")
    rows, out = [], []
    for name, kw in load.items():
        if kw <= 0:
            continue
        if has := own.get(name):
            if has.count:
                there = by_slug("busway", "busway")[has.size]
                rows.append(RowPower(name, round(kw, 1), s.paths, s.spare_paths,
                                     has.count // s.paths, round(carries(there), 1),
                                     round(has.count * required(there, "weight",
                                                                WEIGHT_KG_PER_M), 1),
                                     round(has.top_mm, 1)))  # fmt: skip
            continue
        box = _around(boxes[name])
        way = facing.get(name)
        along = (0 if way in ("north", "south") else 1) if way else (
            0 if box[2] - box[0] >= box[3] - box[1] else 1)  # fmt: skip
        share = kw / (s.paths - s.spare_paths)
        many = s.busways_per_path or max(1, math.ceil(share / each - EPS))
        over = [w.elevation_mm + w.depth_mm for w in trays
                if any(boxes_overlap(b, box) for b in w.boxes())]  # fmt: skip
        over += [r.elevation_mm + r.height_mm for r in layout.service_runs
                 if boxes_overlap(r.box_mm, box)]  # fmt: skip
        base = max([*over, tall[name]]) + clear
        lo, hi = box[1 - along], box[3 - along]
        total = s.paths * many
        step = wide + gap.value
        by = [c for c in columns if c[along] < box[along + 2] + aside
              and c[along + 2] > box[along] - aside]  # fmt: skip
        beside = [(c[1 - along] - aside, c[3 - along] + aside) for c in by]
        abreast = _abreast(lo, hi, wide, gap.value, beside)
        full = _lanes(lo, hi, wide, gap.value, beside, min(abreast, total))
        fewer = len(full) < min(_abreast(lo, hi, wide, gap.value, ()), total)
        layers = math.ceil(total / abreast)
        for under, apart in ((under_mm, max(gap.value, under_mm)), (under_mm, gap.value),
                             (0.0, gap.value)):  # fmt: skip
            top = base + under + layers * high + (layers - 1) * apart
            if top <= layout.ceiling():
                break
        for i in range(total):
            layer, n = divmod(i, abreast)
            across = min(abreast, total - layer * abreast)
            c = _layer(full, across, step)[n]
            ends = ((box[0], c), (box[2], c)) if along == 0 else ((c, box[1]), (c, box[3]))
            path, k = i % s.paths, i // s.paths
            label = f"{name} busway {'ABCDEFGH'[path] if s.paths <= 8 else path + 1}{k + 1}"
            out.append(Pathway(label, ends, round(wide, 1), product=f"busway:{track['slug']}",
                               elevation_mm=round(base + under + layer * (high + apart), 1),
                               service="power", depth_mm=round(high, 1)))  # fmt: skip
        rows.append(RowPower(name, round(kw, 1), s.paths, s.spare_paths, many, round(each, 1),
                             round(total * heavy, 1), round(top, 1), fewer))  # fmt: skip
    return tuple(rows), out


def _stretches(lo: float, hi: float, shut: Sequence[tuple[float, float]]
               ) -> list[tuple[float, float]]:  # fmt: skip
    """What the columns leave of a row's depth."""
    out = []
    for a, b in sorted(shut):
        if a > lo:
            out.append((lo, min(a, hi)))
        lo = max(lo, b)
    return [(a, b) for a, b in [*out, (lo, hi)] if b > a]


def _abreast(lo: float, hi: float, wide: float, gap: float,
             shut: Sequence[tuple[float, float]]) -> int:  # fmt: skip
    """How many busways hang side by side over a row, clear of its columns: at least one."""
    return max(1, sum(math.floor((b - a + gap) / (wide + gap) + EPS)
                      for a, b in _stretches(lo, hi, shut)))  # fmt: skip


def _lanes(lo: float, hi: float, wide: float, gap: float, shut: Sequence[tuple[float, float]],
           many: int) -> list[float]:  # fmt: skip
    """The middles of ``many`` busways side by side: about the middle of the row, or as near to it
    as the columns let them, in one group when a clear stretch holds them all."""
    step, mid = wide + gap, (lo + hi) / 2
    rooms = [(a, b, math.floor((b - a + gap) / step + EPS)) for a, b in _stretches(lo, hi, shut)]
    if not shut or not any(n for *_, n in rooms):
        return [mid + (n - (many - 1) / 2) * step for n in range(many)]

    def group(a: float, b: float, n: int) -> list[float]:
        half = ((n - 1) * step + wide) / 2
        c = min(max(mid, a + half), b - half)
        return [c + (i - (n - 1) / 2) * step for i in range(n)]

    whole = [group(a, b, many) for a, b, n in rooms if n >= many]
    if whole:
        return min(whole, key=lambda g: abs(sum(g) / many - mid))
    out: list[float] = []
    for a, b, n in sorted(rooms, key=lambda r: -r[2]):
        if n := min(n, many - len(out)):
            out += group(a, b, n)
    return sorted(out)


def _layer(full: list[float], many: int, step: float) -> list[float]:
    """The middles of the busways of one layer: about the middle of a full one, or over some of it
    where a column parts that."""
    mid = sum(full) / len(full)
    if full[-1] - full[0] > (len(full) - 1) * step + EPS:
        return sorted(sorted(full, key=lambda v: abs(v - mid))[:many])
    return [mid + (n - (many - 1) / 2) * step for n in range(many)]


# --- drawing -------------------------------------------------------------------------------

GEAR_COLORS = {"cdu": ("#1f6fb5", "CDU"), "power-rack": ("#6b3fa0", "Power rack"),
               "air-handler": ("#0b7285", "Air handler"),
               "rear-door": ("#2b8a3e", "Rear door")}  # fmt: skip
TAGS = "pathways/labels"  # the layer of a floor plan's pathway tags
_HEAT_COLORS = ("#fdeecb", "#f9c97c", "#f0975a", "#d9574a", "#a02a4c")  # light to dark: more heat


def add_heat(d: Drawing, plan: PowerCooling, *, layer: str = "heat") -> Drawing:
    """Shade each pod of a floor plan by its heat density, name its load and its CDUs, and add a
    key and what is assumed below the plan. The pathways' tags are hidden.

    Parameters
    ----------
    d
        The plan of ``plan.layout``, from ``spaces.floor.floor_plan``.
    plan
        The power and cooling.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the heat added.
    """
    d.layers.setdefault(layer, Layer(label="Heat density"))
    # eight busways' tags over one row hide the row; each busway keeps its name as its title
    d.layers[TAGS] = replace(d.layers.get(TAGS, Layer()), visible=False)
    d.styles |= {f"heat-{n}": Style(fill=c, opacity=0.45) for n, c in enumerate(_HEAT_COLORS, 1)}
    d.styles |= {f"heat-{k}": Style(fill=c, stroke="#ffffff", width=20.0)
                 for k, (c, _) in GEAR_COLORS.items()}  # fmt: skip
    bounds, pods = d.bounds(), [p for p in plan.pods if p.heat_kw]
    if bounds is None or not pods:
        return d
    most = max(p.heat_kw_per_m2 for p in pods)
    step = _round_up(most / len(_HEAT_COLORS))
    size = max((bounds[2] - bounds[0]) / 140, 150)
    told: list[tuple[list[str], Box, list[Box]]] = []
    block = {s.name: f", {s.block}" for s in plan.layout.spaces if s.block}
    for p in pods:
        x0, y0, x1, y1 = p.outline_mm
        n = min(max(math.ceil(p.heat_kw_per_m2 / step - EPS), 1), len(_HEAT_COLORS))
        lines = [f"{p.name}{block.get(p.name, '')}: {p.heat_kw_per_m2:g} kW/m²",
                 f"{p.heat_kw / 1000:.2f} MW of heat, "
                 f"{p.air_kw / 1000:.2f} MW to air"]  # fmt: skip
        if p.cdus_needed:
            lines.append(f"{p.cdus} CDUs ({p.cdus_needed} needed)")
        if p.power_racks_needed:
            lines.append(f"{p.power_racks} power racks ({p.power_racks_needed} needed)")
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=f"heat-{n}", layer=layer,
                   title="; ".join(lines)))  # fmt: skip
        told.append((lines, p.outline_mm, _aisles(plan.layout, p)))
    there = {g.item.kind for g in plan.gear}
    for g in plan.gear:
        x0, y0, x1, y1 = g.box_mm
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, style=f"heat-{g.item.kind}", layer=layer,
                   title=f"{g.name}: {g.item.name}"))  # fmt: skip
        if g.item.kind == "rear-door":
            continue  # one behind every cabinet: the key says what they are
        wide, deep = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
        says = g.pod or g.name.rpartition(" ")[2]
        fit = min(0.8 * wide * size / text_width(says, size), 0.5 * deep, size)
        d.add(Text(*_center(g.box_mm), says, fit, rotate=90.0 if y1 - y0 > x1 - x0 else 0.0,
                   color="#ffffff", layer=layer))  # fmt: skip
    for lines, box, aisles in told:
        _tell(d, lines, box, aisles, size, layer)
    x, y = bounds[0], bounds[3] + size * 1.5
    says = "IT load over the pod's rows and half of each aisle beside them:"
    d.add(Text(x, y + size / 2, says, size, anchor="start", layer=layer))
    x += text_width(says, size) + size
    for i, color in enumerate(_HEAT_COLORS):
        says = f"{step * i:g} to {step * (i + 1):g} kW/m²"
        d.add(Rect(x, y, size * 1.5, size, fill=color, layer=layer))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
        x += size * 3.5 + text_width(says, size)
    for kind, (color, says) in GEAR_COLORS.items():
        if kind in there:
            d.add(Rect(x, y, size * 1.5, size, fill=color, layer=layer))
            d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
            x += size * 3.5 + text_width(says, size)
    y += size * 2
    names = "; ".join(a.note for a in plan.assumptions.values() if a.status != "confirmed")
    if not names:
        return d
    says = f"Assumed, to be confirmed: {names}."
    return _wrapped(d, says, bounds[0], y, bounds[2] - bounds[0], size, layer)


def _aisles(layout: Layout, pod: PodService) -> list[Box]:
    """The strips between a pod's rows, clear of cabinets."""
    mine = [p for p in layout.racks if box_inside(p.box_mm, _outline(pod.outline_mm))]
    k = 0 if mine[0].facing in ("north", "south") else 1
    spans = sorted({(p.box_mm[1 - k], p.box_mm[3 - k]) for p in mine})
    x0, x1 = pod.outline_mm[k], pod.outline_mm[k + 2]
    strips = [(a[1], b[0]) for a, b in pairwise(spans) if b[0] - a[1] > TOUCH_MM]
    return [(x0, a, x1, b) if k == 0 else (a, x0, b, x1) for a, b in strips]


def _tell(d: Drawing, lines: list[str], box: Box, aisles: list[Box], size: float,
          layer: str) -> None:  # fmt: skip
    """A pod's lines: one in each aisle when there are enough, so that no cabinet is covered, or
    all of them in the widest aisle, or the middle of a pod with none. They read upward in a pod
    taller than it is wide."""
    up = box[3] - box[1] > box[2] - box[0]
    if len(aisles) >= len(lines):
        blocks = [([t], a) for t, a in zip(lines, aisles, strict=False)]
    else:
        widest = max(aisles, key=lambda a: min(a[2] - a[0], a[3] - a[1]), default=box)
        blocks = [(lines, widest)]
    for says, b in blocks:
        long, deep = (b[3] - b[1], b[2] - b[0]) if up else (b[2] - b[0], b[3] - b[1])
        fit = min(size, 0.9 * long * size / max(text_width(t, size) for t in says))
        if aisles:
            fit = min(fit, 0.6 * deep, 0.95 * deep / (1.4 * len(says)))
        wide, tall = max(text_width(t, fit) for t in says) + fit, 1.4 * fit * len(says)
        cx, cy = _center(b)
        w, h = (tall, wide) if up else (wide, tall)
        d.add(Rect(cx - w / 2, cy - h / 2, w, h, fill="#ffffff", layer=layer))
        for i, t in enumerate(says):
            off = (i - (len(says) - 1) / 2) * 1.4 * fit
            x, y = (cx + off, cy) if up else (cx, cy + off)
            d.add(Text(x, y, t, fit, rotate=90.0 if up else 0.0, layer=layer))


def _wrapped(d: Drawing, says: str, x: float, y: float, wide: float, size: float,
             layer: str) -> Drawing:  # fmt: skip
    line = ""
    for word in [*says.split(), ""]:
        if not word or (line and text_width(f"{line} {word}", size) > wide):
            d.add(Text(x, y + size / 2, line, size, anchor="start", layer=layer))
            line, y = word, y + size * 1.4
        else:
            line = f"{line} {word}".strip()
    return d


def _round_up(v: float) -> float:
    """The next round number: 1, 1.5, 2, 2.5, 3, 4 or 5 times a power of ten."""
    ten = 10.0 ** math.floor(math.log10(v))
    return next(m * ten for m in (1, 1.5, 2, 2.5, 3, 4, 5, 10) if m * ten >= v * (1 - EPS))
