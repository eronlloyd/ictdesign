"""Power, coolant and busways over or under the rows of a planned hall, from ``[power]``
and ``[[service]]`` of its file (#980, #1139).

``HallPower`` says what the cabinets draw and how the hall is fed. The search keeps places in every
pod for its cooling units, and each layout then has them on its floor and its busways over the rows
(``planning.power_cooling``). ``HallService`` runs one more thing over rows of the hall: a busway, a
DC busbar, a power tray or a coolant pipe, as far behind the cabinets' front and as high as the
designer says (``pathways.services``). On a raised floor its height can be below 0, and then it
runs under the row, as near the place asked for as the pedestals and the cable trays leave room.
``serve`` does both, and ``Served`` answers what the planner
asks next (``rows_only`` leaves the first four out):

* ``mains``: the supply and return mains that join a pod's cooling units to its rows
  (``planning.floor.mains``);
* ``layout.tap_boxes``: one for each circuit under the busways (``pathways.tap_boxes``);
* ``air``: the air handlers along the walls for the heat the coolant leaves, when the file gives
  their capacity (``planning.floor.air_handlers``);
* ``sources``: the medium-voltage sources outside the hall, when the file names one
  (``planning.floor.mv_sources``);
* ``doors``: the rear-door coolers behind the cabinets that have one
  (``planning.floor.rear_doors``);
* ``flows`` and ``water_flows``: the coolant and the building's water each row takes against what
  its pipes carry, and ``densities``: the heat of each row for every meter of it;
* ``connect``: a hose, a whip and a bundle to each cabinet that takes one, at its own size
  (``pathways.connections``);
* ``check``: what falls short, by row.

Where each service goes is always the design's to say: nothing here puts power at the rear or
coolant at the front. The guide
[Power and cool a planned hall](https://www.ictdesign.dev/howto/power-and-cool-a-planned-hall/)
uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> power = HallPower(rack_systems={"GPU*": "dgx-gb200"}, it_kw={"*": 10})
>>> pipes = [HallService(f"coolant-{way}", back, 3300, "dn150") for way, back in
...          (("supply", 850), ("return", 1050))]
>>> hall = replace(example(), power=power, service=tuple(pipes))
>>> hall.kept_positions()
12
>>> found = search(**hall.request(), target_value=4)
>>> served = hall.serve(found.best.plan, found.best.layout)
>>> f = served.flows()[0]
>>> f.row, f.liquid_kw, f.flow_lpm, f.runs, f.nominal_lpm
('Row 2', 816.0, 1209.3, ('Row 2 coolant supply',), 3000.0)
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal

from ...data import by_slug
from ...geometry.plan import bounding_box, boxes_overlap
from ...pathways.connections import Link, check_connections, connect, link
from ...pathways.services import (
    SERVICES,
    WATER,
    RowService,
    ServiceError,
    ServiceRun,
    as_made,
    clear_of_columns,
    column_boxes,
    over_row,
    run_of,
)
from ...pathways.tap_boxes import Tap, tap_boxes
from ...pathways.underfloor import services_between_posts
from ...precision import fmt, within
from ...problems import Problem
from ...spaces.capacity import Parameter
from ...spaces.cooling import CoolingError, branch_line_for, flow_lpm, fluid, limit
from ...spaces.floor import Keepout, rect
from ...spaces.hall import top_mm
from ...spaces.rack_equipment import Equipment, equipment
from ...spaces.raised_floor import RaisedFloor, RaisedFloorError
from ..power_cooling import (
    Gear,
    PowerCooling,
    RackLoad,
    RowBusways,
    Services,
    open_places,
    places_needed,
    power_and_cooling,
)
from ..reference import PlanningError, default
from .air_handlers import WEIGHT_SOURCE, AirHandlers, air_handlers, capacity
from .hangers import Closer, closer_hangers
from .main_joins import with_joins
from .mains import Main, MainRow, mains, pipe_for
from .mixed import KEPT
from .mv_sources import WALLS, MvSources, stand_outside
from .raised import _posts
from .rear_doors import KIND as REAR_DOOR
from .rear_doors import WEIGHT_SOURCE as DOOR_WEIGHT
from .rear_doors import behind_mm, stand_doors
from .rules import RuleError

if TYPE_CHECKING:
    from ...geometry.plan import Box
    from ...spaces.floor import Layout, Pathway, PlacedRack
    from ...spaces.racks import Rack
    from .hall_file import HallBlock, HallPods
    from .pod_cables import PodCabling
    from .pods import PodPlan

__all__ = [
    "KEPT",
    "HallPower",
    "HallService",
    "RowDensity",
    "RowFlow",
    "Served",
    "rack_loads",
    "serve",
]

SPARE_POSITIONS = 4  # more than the units need, where other cabinets break up the open runs
_BUNDLE_FILL_RATIO = 0.5  # the cables' own area in a round bundle of them
_ALONG_RATIO = 0.999  # a tray this parallel to a row runs along it


def rack_loads(rack_systems: Mapping[str, str], it_kw: Mapping[str, float],
               liquid_pct: Mapping[str, float], dc: Sequence[str] = (),
               rear_door: Sequence[str] = (), rear_door_kw: float | None = None
               ) -> tuple[RackLoad, ...]:  # fmt: skip
    """What a hall's cabinets draw, as its file says it: known systems first, then those with a
    load of their own.

    Parameters
    ----------
    rack_systems
        The rack-scale system of some cabinets, by kind or by name.
    it_kw
        The load of others.
    liquid_pct
        The share of that load the coolant takes.
    dc
        Those that are fed DC.
    rear_door
        Those with a rear-door cooler.
    rear_door_kw
        The most heat one takes; all that the coolant leaves when it isn't given.

    Returns
    -------
    tuple[RackLoad, ...]
        The loads. A system's is assumed, and one the file gives is not.

    Raises
    ------
    PlanningError
        A load can't be, or there is no such system.
    """
    fed: dict[str, Literal["ac", "dc"]] = dict.fromkeys(dc, "dc")
    own = [RackLoad.of_system(racks, slug, supply=fed.get(racks, "ac"))
           for racks, slug in rack_systems.items()]  # fmt: skip
    own += [RackLoad(racks, kw, liquid_pct.get(racks, 0) / 100, fed.get(racks, "ac"),
                     source="The hall's file", assumed=False)
            for racks, kw in it_kw.items()]  # fmt: skip
    return tuple(
        replace(x, rear_door_kw=x.it_kw - x.liquid_kw if rear_door_kw is None else rear_door_kw)
        if x.racks in rear_door
        else x
        for x in own
    )


@dataclass(frozen=True, slots=True)
class HallPower:
    """What the cabinets draw, by kind or by name with ``*`` for any letters, and how the hall is
    fed and cooled. ``rack_systems`` names the rack-scale system some are, and ``it_kw`` gives the
    load of others in kW, of which the coolant takes ``liquid_pct``; the first that fits counts,
    systems first. ``dc`` lists those of them that are fed ±400 V DC.

    ``positions`` is how many cabinet positions each pod keeps for its cooling units and power
    racks: as many as its load needs, and a few more, when it is left out, or 0 when they stand
    outside the rows. The rest is as ``planning.power_cooling.Services`` has it, and what is left
    out of that is assumed and listed.

    ``tap_box`` is the size of the busways' tap boxes, the smallest that does for each cabinet when
    left out. With ``air_handler_kw``, the heat one takes from the air, air handlers stand along the
    walls for the heat the coolant doesn't take, ``air_handler_spare`` more than it needs.
    ``air_handler_mm`` is the width, depth and height of one and ``air_handler_kg`` its weight, in
    place of the library's. ``air_handler_power_kw`` is what one draws itself, which the hall's
    feed then has to give too, for each one that stands there; left out, it isn't counted.

    ``mv_source`` is a medium-voltage source of ``power.ocp``, such as ``sst-34.5kv``. The cabinets
    that ``dc`` lists then take its 800 V DC, with no power racks between. ``mv_rating_mw`` is the
    rating of one, ``mv_spare`` how many stand by, ``mv_wall`` the wall they stand outside
    (``north``, ``south``, ``east`` or ``west`` of the plan) and ``mv_clear_mm`` the working space
    round each.

    ``rear_door`` lists those of the cabinets that have a rear-door cooler, which takes the heat the
    coolant leaves, up to ``rear_door_kw``. Every row then keeps room for one behind its cabinets
    (``behind_mm``): ``rear_door_mm`` is the depth of a door and the gap in front of it, and
    ``rear_door_kg`` its weight, in place of the library's. Its water comes back
    ``rear_door_rise_c`` warmer. The building's water for the cooling units comes back
    ``building_rise_c`` warmer, as much as the coolant does when that is left out."""

    rack_systems: dict[str, str] = field(default_factory=dict)
    it_kw: dict[str, float] = field(default_factory=dict)
    liquid_pct: dict[str, float] = field(default_factory=dict)
    dc: tuple[str, ...] = ()
    positions: int | None = None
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
    tap_box: str = ""
    air_handler_kw: float | None = None
    air_handler_spare: int | None = None
    air_handler_mm: tuple[float, float, float] | None = None
    air_handler_kg: float | None = None
    air_handler_power_kw: float | None = None
    mv_source: str = ""
    mv_rating_mw: float | None = None
    mv_spare: int | None = None
    mv_wall: str = ""
    mv_clear_mm: float | None = None
    rear_door: tuple[str, ...] = ()
    rear_door_kw: float | None = None
    rear_door_rise_c: float | None = None
    rear_door_mm: tuple[float, float] | None = None
    rear_door_kg: float | None = None
    building_rise_c: float | None = None

    def __post_init__(self) -> None:
        if not self.rack_systems and not self.it_kw:
            raise RuleError("power: say what the cabinets draw: rack_systems or it_kw.")
        for name, given in (("liquid_pct", self.liquid_pct), ("dc", self.dc),
                            ("rear_door", self.rear_door)):  # fmt: skip
            known = self.it_kw if name == "liquid_pct" else {**self.rack_systems, **self.it_kw}
            if extra := sorted(set(given) - set(known)):
                raise RuleError(f"power.{name}: {extra[0]} has no load of its own.")
        if self.positions is not None and self.positions < 0:
            raise RuleError("power.positions: a pod keeps 0 positions or more.")
        if self.tap_box and self.tap_box not in (boxes := by_slug("busway", "tap_box")):
            raise RuleError(f"power.tap_box: {self.tap_box!r} is not one of {', '.join(boxes)}.")
        if (self.air_handler_spare or 0) < 0 or (self.air_handler_kg or 1) <= 0:
            raise RuleError("power: air_handler_spare is 0 or more, and air_handler_kg is over 0.")
        if (draws := self.air_handler_power_kw) is not None and not (
                self.air_handler_kw and 0 < draws < math.inf):  # fmt: skip
            raise RuleError("power.air_handler_power_kw: give what one air handler draws, over 0, "
                            "and the heat it takes, air_handler_kw.")  # fmt: skip
        self._check_sources()
        if not self.rear_door and any(
            v is not None
            for v in (
                self.rear_door_kw,
                self.rear_door_rise_c,
                self.rear_door_mm,
                self.rear_door_kg,
            )
        ):
            raise RuleError("power.rear_door: say which cabinets have a rear door.")
        for name in ("rear_door_kw", "rear_door_rise_c", "rear_door_kg", "building_rise_c"):
            if (v := getattr(self, name)) is not None and v <= 0:
                raise RuleError(f"power.{name}: give more than 0.")
        try:
            behind_mm(self.rear_door_mm)
        except ValueError as e:
            raise RuleError(f"power.rear_door_mm: {e}") from None
        self.air_handler()
        self.loads()
        self.needed(["Pod 1"])  # says what is wrong with the rest

    def _check_sources(self) -> None:
        """Say what is wrong with the medium-voltage sources."""
        more = [n for n, v in (("mv_rating_mw", self.mv_rating_mw), ("mv_spare", self.mv_spare),
                               ("mv_wall", self.mv_wall or None),
                               ("mv_clear_mm", self.mv_clear_mm)) if v is not None]  # fmt: skip
        if more and not self.mv_source:
            raise RuleError(f"power.{more[0]}: name the source as mv_source, such as sst-34.5kv.")
        if self.mv_source and not self.dc:
            raise RuleError("power.mv_source: list the cabinets that take its 800 V DC as dc.")
        if self.mv_wall and self.mv_wall not in WALLS:
            raise RuleError(f"power.mv_wall: {self.mv_wall!r} is not one of {', '.join(WALLS)}.")
        if (self.mv_clear_mm or 0) < 0:
            raise RuleError("power.mv_clear_mm: give 0 or more.")

    def loads(self) -> tuple[RackLoad, ...]:
        """What the cabinets draw, the first that fits first.

        Raises
        ------
        RuleError
            A load can't be, or there is no such system.
        """
        try:
            return rack_loads(self.rack_systems, self.it_kw, self.liquid_pct, self.dc,
                              self.rear_door, self.rear_door_kw)  # fmt: skip
        except PlanningError as e:
            raise RuleError(f"power: {e}") from None

    @property
    def behind_mm(self) -> int:
        """The floor every row keeps behind its cabinets for rear doors: 0 without any."""
        return behind_mm(self.rear_door_mm) if self.rear_door else 0

    def air_handler(self) -> Equipment | None:
        """The air handler that stands along the hall's walls, or None when the file gives no
        capacity for one.

        Raises
        ------
        RuleError
            No unit has that capacity.
        """
        if self.air_handler_kw is None:
            return None
        try:
            return capacity(self.air_handler_kw, self.air_handler_mm, self.air_handler_kg)
        except ValueError as e:
            raise RuleError(f"power.air_handler_kw: {e}") from None

    def services(self) -> Services:
        """How the hall is powered and cooled, with nothing assumed yet."""
        return Services(self.cdu, self.power_rack, self.busway, self.coolant, self.rise_c,
                        self.cdu_spare, self.power_rack_spare, self.voltage_v,
                        self.utilization_pct, self.paths, self.spare_paths, self.busways_per_path,
                        self.pod_feed_kw, self.hall_feed_kw, self.mv_source, self.mv_rating_mw,
                        self.mv_spare)  # fmt: skip

    def unit_positions(self, place_mm: float = 600) -> int:
        """The cabinet positions, ``place_mm`` wide, that one cooling unit takes side by side."""
        return math.ceil(round(equipment(self.cdu).size_mm()[0] / place_mm, 3))

    def needed(self, cabinets: Sequence[str], kinds: Mapping[str, str] | None = None, *,
               place_mm: float = 600) -> int:  # fmt: skip
        """The positions that the cooling units and power racks of some cabinets take, with their
        spares.

        Parameters
        ----------
        cabinets
            The cabinets of one pod, by name.
        kinds
            The kind of each, by its name.
        place_mm
            How wide a position is.

        Returns
        -------
        int
            The positions.

        Raises
        ------
        RuleError
            Something in ``[power]`` can't be used.
        """
        try:
            return places_needed(cabinets, self.loads(), self.services(), kinds=kinds,
                                 place_mm=place_mm)  # fmt: skip
        except PlanningError as e:
            raise RuleError(f"power: {e}") from None


@dataclass(frozen=True, slots=True)
class HallService:
    """One more thing over or under rows of the hall: its ``kind``, how far its middle is behind
    the cabinets' front (``back_mm``) and how high its underside is, below 0 for one ``under`` a
    raised floor, its ``size``, and the ``rows`` it runs over, by number (``"1-4, 9"``). Left out,
    those are the rows with a cabinet that uses it. ``name`` is said after the row's, and
    ``drip_pan`` says that a pipe has one under it."""

    kind: str
    back_mm: float
    elevation_mm: float
    size: str = ""
    rows: str = ""
    name: str = ""
    drip_pan: bool = False

    def __post_init__(self) -> None:
        from .distribution import row_numbers

        kinds = [k for k in SERVICES if k != "telecom-tray"]
        if self.kind not in kinds:
            why = " The rows' telecom trays are those of [trays]." * (self.kind == "telecom-tray")
            raise RuleError(f"service: {self.kind!r} is not one of {', '.join(kinds)}.{why}")
        if self.rows and not row_numbers(self.rows):
            raise RuleError(f"service {self.kind}: rows is a list of numbers such as "
                            f'"1-4, 9", not {self.rows!r}.')  # fmt: skip
        try:
            if self.kind == "power-tray":
                from ...pathways.components import ComponentError, product

                try:
                    product(self.size or "generic:ladder-12x4")
                except ComponentError as e:
                    raise ServiceError(str(e)) from None
            else:
                run_of("", self.of_row(), ((0, 0), (1, 0)))
        except ServiceError as e:
            says = str(e).removeprefix(": ")
            raise RuleError(f"service {self.kind}: {says}") from None

    @property
    def under(self) -> bool:
        """It runs under the raised floor."""
        return self.elevation_mm < 0

    def of_row(self, name: str = "") -> RowService:
        """It over one row, by its name there.

        Parameters
        ----------
        name
            The name.

        Returns
        -------
        RowService
            For ``pathways.services.over_row``.
        """
        return RowService(self.kind, self.back_mm, self.elevation_mm, self.size, name,
                          self.drip_pan)  # fmt: skip


@dataclass(frozen=True, slots=True)
class RowFlow:
    """The coolant a ``row`` takes: ``flow_lpm`` for its ``liquid_kw``, shared by its supply pipes
    (``runs``, of one ``size``), each of which is meant for ``nominal_lpm`` and takes ``max_lpm``
    at most. The whole of it is taken to come in at one end of the row. ``what`` says what flows:
    the coolant, or the building's water for the cooling units and rear doors of the row."""

    row: str
    liquid_kw: float
    flow_lpm: float
    runs: tuple[str, ...]
    size: str
    nominal_lpm: float
    max_lpm: float
    what: str = "coolant"

    @property
    def each_lpm(self) -> float:
        """What one pipe carries."""
        return round(self.flow_lpm / len(self.runs), 1) if self.runs else 0.0

    def problem(self) -> Problem | None:
        """What is wrong with the pipes, naming the smallest size that does: ``pipe-size``, an
        error over the most a size takes and a warning over what it is meant for."""
        if not self.runs:
            who = "cabinets" if self.what == "coolant" else "units or rear doors"
            pipe = "pipe" if self.what == "coolant" else "water pipe"
            return Problem("pipe-none", f"{self.row} has {who} that need "
                           f"{_lpm(self.flow_lpm)} of {self.what}, and no {pipe} over it.",
                           (self.row,))  # fmt: skip
        if within(self.each_lpm, self.nominal_lpm):
            return None
        over = not within(self.each_lpm, self.max_lpm)
        pipes = by_slug("row_services", "pipe")
        n = len(self.runs)
        most = "is meant for" if not over else "takes at most"
        limit = self.max_lpm if over else self.nominal_lpm
        pipes = {k: p for k, p in pipes.items() if not p.get("main") or k == self.size}
        fits = pipe_for(self.each_lpm, rows=True)
        if fits:
            do = f"{fits} is the smallest that does"
        else:
            top, p = max(pipes.items(), key=lambda kv: kv[1]["nominal_lpm"])
            many = math.ceil(self.flow_lpm / p["nominal_lpm"])
            do = f"no size here does: run {many} of {top}, or feed the row from both ends"
        what = f"{n} supply pipes" if n > 1 else "supply pipe"
        return Problem("pipe-size", f"{self.row} needs {_lpm(self.flow_lpm)} of {self.what} for "
                       f"{fmt(self.liquid_kw, 'liquid_kw', commas=True, places=0)}: its {what} of "
                       f"{self.size} would carry {_lpm(self.each_lpm)}{' each' if n > 1 else ''}, "
                       f"and one {most} {_lpm(limit)}; {do}.", (self.row, *self.runs),
                       "error" if over else "warning",
                       pipes[self.size]["source"])  # fmt: skip


def _lpm(v: float) -> str:
    return f"{fmt(v, 'flow_lpm', unit=False, commas=True, places=0)} L/min"


@dataclass(frozen=True, slots=True)
class RowDensity:
    """The heat of a ``row`` for every meter of its cabinets, which are ``length_m`` long side by
    side: what its coolant takes, what its rear doors take, and what is left to the air."""

    row: str
    length_m: float
    liquid_kw_per_m: float
    door_kw_per_m: float
    air_kw_per_m: float


@dataclass(frozen=True)
class Served:
    """A hall's ``layout`` with its cooling units, power racks and services in place. ``power`` is
    what ``planning.power_cooling`` made of ``[power]``, None without one. ``row_of`` has the row
    of each busway, pipe, busbar and power tray, by its name, and ``kinds`` the kind of each
    cabinet. ``missing`` are the services that could not be placed. ``floor`` is the raised floor,
    when some of them run under it. ``mains`` join the rows' pipes to the cooling units, and ``air``
    is the air handlers, None when the file gives no capacity for one. ``tap_box`` is the size of
    tap box when the file chose it. ``closer`` are the runs whose hangers ``hang`` set closer
    together, and ``trays`` the trays under the floor, every tray tier. ``low`` are the
    pipes under the rows before the mains. ``doors`` are the rear doors behind the cabinets, whose
    water comes back ``door_rise_c`` warmer, and ``building_rise_c`` is the same for the cooling
    units' water. ``sources`` are the medium-voltage sources outside the hall, None without any.
    Made by ``serve``."""

    layout: Layout
    power: PowerCooling | None
    row_of: Mapping[str, str]
    kinds: Mapping[str, str]
    missing: tuple[Problem, ...] = ()
    loads: tuple[RackLoad, ...] = ()
    floor: RaisedFloor | None = None
    mains: tuple[Main, ...] = ()
    air: AirHandlers | None = None
    tap_box: str = ""
    closer: tuple[Closer, ...] = ()
    trays: tuple[Pathway, ...] = ()
    low: tuple[ServiceRun, ...] = ()
    doors: tuple[Gear, ...] = ()
    door_rise_c: float = 0.0
    building_rise_c: float = 0.0
    sources: MvSources | None = None

    def load(self, cabinet: str) -> RackLoad | None:
        """What a cabinet draws, by its name; None when the file doesn't say."""
        return _load(self.loads, cabinet, self.kinds.get(cabinet, ""))

    @cached_property
    def _runs(self) -> dict[str, dict[str, list[str]]]:
        """The names of the runs over each row, by kind."""
        out: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for r in self.layout.service_runs:
            if r.name in self.row_of:
                out[self.row_of[r.name]][r.kind].append(r.name)
        for w in self.layout.pathways:
            if w.name in self.row_of:
                kind = "ac-busway" if w.product.startswith("busway:") else "power-tray"
                out[self.row_of[w.name]][kind].append(w.name)
        return out

    @property
    def gear(self) -> tuple[Gear, ...]:
        """The cooling units, power racks, air handlers and rear doors on the floor."""
        return (*(self.power.gear if self.power else ()), *(self.air.units if self.air else ()),
                *self.doors)  # fmt: skip

    @property
    def stands(self) -> list[tuple[str, Box]]:
        """The name and the footprint of each that stands on the floor: a rear door hangs on its
        cabinet and swings out of the way."""
        return [(g.name, g.box_mm) for g in self.gear if g.item.kind != REAR_DOOR]

    @property
    def rows(self) -> dict[str, list[PlacedRack]]:
        """The cabinets of each row, by its name."""
        return _rows(self.layout)

    @property
    def in_columns(self) -> list[str]:
        """The busways, pipes and power trays that a column leaves no way past, by name."""
        columns = column_boxes(self.layout)
        boxes = [(r.name, r.box_mm) for r in self.layout.service_runs if r.name in self.row_of]
        boxes += [(w.name, b) for w in self.layout.pathways if w.name in self.row_of
                  for b in as_made(w).boxes()]  # fmt: skip
        return list(dict.fromkeys(n for n, b in boxes if any(boxes_overlap(b, c)
                                                             for c in columns)))  # fmt: skip

    def flows(self) -> list[RowFlow]:
        """The coolant of each row that takes some, when the hall has pipes over any row.

        Returns
        -------
        list[RowFlow]
            In the order of the rows; none without a ``[power]`` to say what the cabinets draw.
        """
        if not self.power or not _piped(self.layout):
            return []
        s = self.power.services
        assert s.rise_c is not None
        out = []
        for row, racks in self.rows.items():
            found = [self.load(p.rack.name) for p in racks]
            if liquid := sum(x.liquid_kw for x in found if x):
                flow = flow_lpm(liquid, s.rise_c, fluid(s.coolant))
                out.append(self._flow(row, liquid, flow, "coolant"))
        return out

    def _flow(self, row: str, kw: float, lpm: float, what: str) -> RowFlow:
        """What a row takes, beside what its supply pipes carry."""
        pipes = by_slug("row_services", "pipe")
        sizes = {r.name: r.size for r in self.layout.service_runs}
        runs = tuple(self._runs[row][f"{what}-supply"])
        size = min((sizes[r] for r in runs), key=lambda k: pipes[k]["max_lpm"], default="")
        p = pipes.get(size, {"nominal_lpm": 0, "max_lpm": 0})
        return RowFlow(row, round(kw, 1), round(lpm, 1), runs, size, float(p["nominal_lpm"]),
                       float(p["max_lpm"]), what)  # fmt: skip

    def water_flows(self) -> list[RowFlow]:
        """The building's water that each row takes for its rear doors and the cooling units in it.
        The units of a pod share its coolant's heat.

        Returns
        -------
        list[RowFlow]
            In the order of the rows; none without a ``[power]``, or when no water pipe runs over or
            under any row.
        """
        if not self.power or not _piped(self.layout, WATER):
            return []
        need: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for row, racks in self.rows.items():
            if door := sum(x.door_kw for p in racks if (x := self.load(p.rack.name))):
                need[row] = [door, flow_lpm(door, self.door_rise_c)]
        liquid = {p.name: p.liquid_kw / p.cdus for p in self.power.pods if p.cdus}
        for g in self.power.gear:
            if g.item.kind == "cdu" and (kw := liquid.get(g.pod)):
                need[g.row][0] += kw
                need[g.row][1] += flow_lpm(kw, self.building_rise_c)
        order = [*self.rows, *(r for r in need if r not in self.rows)]
        return [self._flow(r, need[r][0], need[r][1], "water") for r in order if r in need]

    def _ways(self, row: str, n: int) -> list[str]:
        """The busways that feed the row's ``n``-th cabinet: one of each path's, by turns."""
        ways = self._runs[row]["ac-busway"]
        paths = (self.power.services.paths if self.power else None) or 1
        return [mine[n % len(mine)] for path in range(min(paths, len(ways)))
                if (mine := ways[path::paths])]  # fmt: skip

    def taps(self) -> list[Tap]:
        """What each cabinet fed AC takes from each busway over it: its share of the load with the
        spare paths lost, at the hall's voltage and the most that a circuit is loaded to.

        Returns
        -------
        list[Tap]
            One for each cabinet and busway; none without a ``[power]``.
        """
        if not self.power:
            return []
        s = self.power.services
        assert s.voltage_v is not None
        assert s.utilization_pct is not None
        out = []
        for row, racks in self.rows.items():
            for n, p in enumerate(sorted(racks, key=lambda p: p.box_mm)):
                load = self.load(p.rack.name)
                if load is None or not load.it_kw or load.supply == "dc":
                    continue
                ways = self._ways(row, n)
                share = max(1, min(len(ways), (s.paths or 1) - (s.spare_paths or 0)))
                va = load.it_kw * 1000 / share / (s.utilization_pct / 100)
                out += [Tap(p.rack.name, w, va / (math.sqrt(3) * s.voltage_v)) for w in ways]
        return out

    # --- to each cabinet ------------------------------------------------------------------------

    def _bundles(self, cabling: PodCabling | None) -> dict[str, Link]:
        """All the overhead cables of each cabinet, as one bundle."""
        if cabling is None:
            return {}
        area: dict[str, float] = defaultdict(float)
        bend: dict[str, float] = defaultdict(float)
        for x in cabling.loads:
            r, a = cabling.routes[x.route], cabling.assemblies[x.assembly]
            if r.under:
                continue
            for end in (r.a, r.b):
                area[end] += x.quantity * a.cable.od_mm**2
                bend[end] = max(bend[end], a.cable.min_bend_radius_mm or 0.0)
        least = link("telecom").bend_radius_mm
        return {k: Link(round(math.sqrt(v / _BUNDLE_FILL_RATIO), 1), max(least, bend[k]))
                for k, v in area.items()}  # fmt: skip

    def _feeds(self, layout: Layout, cabling: PodCabling | None) -> Any:
        """What joins each cabinet to each run, as ``pathways.connections.connect`` asks it."""
        bundles, whip = self._bundles(cabling), link("power")
        trays = _row_trays(layout)
        hoses: dict[str, Link | None] = {}
        takes: dict[tuple[str, str], Link | None] = {}
        for row, racks in _rows(layout).items():
            runs = self._runs[row]
            for n, p in enumerate(sorted(racks, key=lambda p: p.box_mm)):
                name = p.rack.name
                load = self.load(name)
                if tray := trays.get(row):
                    takes[name, tray] = bundles.get(name)
                if load is None and self.loads:
                    continue  # nobody says what it needs
                kw = load.it_kw * load.liquid_fraction if load else 0.0
                if kw:
                    if name not in hoses:
                        hoses[name] = _hose(kw)
                    for kind in ("coolant-supply", "coolant-return"):
                        if pipes := runs[kind]:
                            takes[name, pipes[n % len(pipes)]] = hoses[name]
                if load and load.supply == "dc":
                    for bar in runs["dc-busbar"]:
                        takes[name, bar] = whip
                elif load is None or load.it_kw:
                    for tray in runs["power-tray"]:
                        takes[name, tray] = whip
                    for way in self._ways(row, n):
                        takes[name, way] = whip
        return lambda rack, run: takes.get((rack, run))

    def connect(self, layout: Layout, cabling: PodCabling | None = None) -> Layout:
        """A layout with every service joined to each cabinet that takes it: a hose from the
        supply and the return to those the coolant cools, a whip from each power path, and all of
        a cabinet's overhead cables in one bundle, or as many as fit, from its row's tray.

        Parameters
        ----------
        layout
            The layout, with its racking up.
        cabling
            Its cables.

        Returns
        -------
        Layout
            A copy with its ``connections``.
        """
        return connect(layout, feeds=self._feeds(layout, cabling), floor=self.floor,
                       taken=self._taken(layout, cabling))  # fmt: skip

    def hang(self, layout: Layout) -> tuple[Served, Layout]:
        """A layout with its hangers closer together where the usual ones are over their ratings
        (``hangers.closer_hangers``).

        Parameters
        ----------
        layout
            The layout, with its racking up.

        Returns
        -------
        tuple[Served, Layout]
            This with its ``closer``, and a copy of the layout.
        """
        if not self.power:
            return self, layout
        if self.low and (posts := _posts(layout)):
            clear, layout = self._past(layout, list(posts.values()))
            return clear.hang(layout)
        layout, closer = closer_hangers(layout, refit=self._refit)
        layout, wrong = with_joins(layout, self.mains, floor=self.floor, trays=self.trays,
                                   on=self.stands)  # fmt: skip
        missing = [p for p in self.missing if p.kind not in ("valve-reach", "valve-tile")]
        made = self.power
        if closer:
            least = default("hanger-least-mm")
            new = Parameter(least.value, "structural", "assumed", least.source,
                            "hangers no closer together than "
                            f"{fmt(float(least.value), 'length_mm', places=0)}")  # fmt: skip
            made = replace(made, assumptions={**made.assumptions, "hanger_least_mm": new})
        return replace(self, closer=tuple(closer), power=made,
                       missing=(*missing, *wrong)), layout  # fmt: skip

    def _past(self, layout: Layout, posts: Sequence[Box]) -> tuple[Served, Layout]:
        """What runs under the floor moved clear of the racking posts that go down to the slab,
        with its mains laid again."""
        floor = self.floor
        assert floor is not None
        names = {r.name for r in self.low}
        mine = {r.name for r in layout.service_runs if r.elevation_mm < 0} - names
        gone = [f for f in layout.service_fittings if f.elevation_mm >= 0]
        layout = replace(layout, service_fittings=gone, service_runs=[
            r for r in layout.service_runs if r.name not in mine])  # fmt: skip
        try:  # as long as they are with their mains, then as long as their rows again
            layout = services_between_posts(floor, layout, [r.name for r in self.low], self.trays,
                                            posts)  # fmt: skip
        except RaisedFloorError as e:
            raise RuleError(f"service: {e}") from None
        at = {r.name: r.points for r in layout.service_runs}

        def back(r: ServiceRun) -> ServiceRun:
            k = 1 if r.points[0][1] == r.points[1][1] else 0  # the axis it moved along
            v = at[r.name][0][k]
            a, b = ((p[0], v) if k else (v, p[1]) for p in r.points)
            return replace(r, points=(a, b))

        short = {r.name: back(r) for r in self.low}
        layout = replace(layout, service_runs=[short.get(r.name, r)
                                               for r in layout.service_runs])  # fmt: skip
        layout, laid, wrong = mains(layout, _main_rows(replace(self, layout=layout), under=True),
                                    floor=floor, trays=self.trays, on=self.stands)  # fmt: skip
        every = {p.message: p for p in (*self.missing, *wrong)
                 if p in wrong or "under the floor" not in p.message}  # fmt: skip
        return replace(self, mains=(*(m for m in self.mains if m.name not in mine), *laid),
                       missing=tuple(every.values()), low=()), layout  # fmt: skip

    def _refit(self, layout: Layout, runs: set[str]) -> Layout:
        """A layout whose hangers moved, with the tap boxes, risers and valves of some runs clear of
        them."""
        mine = [t for t in self.taps() if t.run in runs]
        if mine:
            boxes = {(b.rack, b.run, b.circuit): b
                     for b in tap_boxes(layout, mine, size=self.tap_box)[0]}  # fmt: skip
            kept = [boxes.get((b.rack, b.run, b.circuit)) if b.run in runs else b
                    for b in layout.tap_boxes]  # fmt: skip
            layout = replace(layout, tap_boxes=[b for b in kept if b])
        return with_joins(layout, self.mains, runs)[0]

    def _taken(self, layout: Layout, cabling: PodCabling | None) -> list[Box]:
        """The openings in the floor's panels for cables, which no hose or whip goes through."""
        from .underfloor import cable_openings

        return cable_openings(self.floor, layout, cabling) if self.floor else []

    # --- the check ------------------------------------------------------------------------------

    def check(self, layout: Layout, cabling: PodCabling | None = None, *,
              joins: bool = True) -> list[Problem]:  # fmt: skip
        """What falls short in a finished layout, but for what runs into what
        (``overhead.check_overhead`` says that).

        Parameters
        ----------
        layout
            The layout, from ``connect``.
        cabling
            Its cables.
        joins
            Check what joins the services to each cabinet too, once ``connect`` made it.

        Returns
        -------
        list[Problem]
            What ``PowerCooling.check`` says; ``no-row``, a row that isn't there; ``service-low``
            and ``service-high``, a service lower than its row's cabinets or over the ceiling;
            ``power-paths``, busways that don't share out over the paths; ``pipe-none`` and
            ``pipe-size``, for the coolant and for the building's water; ``row-density``, a row that
            gives the coolant more heat than a cabinet of its length ever does; ``no-busbar``,
            DC-fed cabinets with no busbar over them where others have one, or where medium-voltage
            sources feed them; ``mv-place``, a wall with no room outside it for those sources;
            ``tap-box``, cabinets with no room for a tap box on their
            busway; ``main-none`` and ``main-size``, a pod whose coolant mains have no clear
            way or need more than one pipe; ``valve-reach``, shutoff valves that no hand reaches,
            and ``valve-tile``, those under a tile that can't be lifted;
            ``air-handler``, fewer places along the walls than the heat left to the air takes;
            ``branch-line``, a cabinet that needs more than one hose; and what
            ``pathways.connections.check_connections`` says.
        """
        out = list(self.missing)
        if self.power:
            out += replace(self.power, layout=layout).check()
        ceiling, rows = layout.floor.ceiling_mm, _rows(layout)
        things = [(r.name, r.elevation_mm, r.height_mm) for r in layout.service_runs]
        things += [(w.name, w.elevation_mm, w.depth_mm) for w in layout.pathways
                   if w.name in self.row_of and not w.product.startswith("busway:")]  # fmt: skip
        for name, low, high in things:
            row = self.row_of.get(name, "")
            if not (racks := rows.get(row)):
                continue
            top = max(top_mm(p) for p in racks)
            at = fmt(low, "elevation_mm", commas=True, places=0)
            if low < 0:
                continue  # ``underfloor.check_under`` has those under the floor
            if low < top:
                out.append(Problem("service-low", f"{name} is {at} high, lower than the "
                                   f"{fmt(top, 'height_mm', commas=True, places=0)} cabinets of "
                                   f"{row}.", (name, row)))  # fmt: skip
            if low + high > ceiling:
                reach = fmt(low + high, "height_mm", commas=True, places=0)
                out.append(Problem("service-high", f"{name} reaches {reach} over {row}, over the "
                                   f"{fmt(ceiling, 'ceiling_mm', commas=True, places=0)} "
                                   "ceiling.", (name, row)))  # fmt: skip
        out += [p for f in (*self.flows(), *self.water_flows()) if (p := f.problem())]
        out += self._dense(rows)
        out += self._paths(rows) + self._hoses(layout)
        if joins:
            out += check_connections(layout, feeds=self._feeds(layout, cabling), floor=self.floor,
                                     taken=self._taken(layout, cabling))  # fmt: skip
        return out

    def _dense(self, rows: Mapping[str, list[PlacedRack]]) -> list[Problem]:
        """The rows that give the coolant more heat for their length than a cabinet of their size
        is ever planned for."""
        most, out = limit("liquid-rack-kw-per-m"), []
        for d in self.densities():
            if not within(d.liquid_kw_per_m, most):
                per = fmt(d.liquid_kw_per_m, "liquid_kw_per_m", commas=True, places=0)
                out.append(Problem("row-density", f"{d.row} gives the coolant {per}, over the "
                                   f"{most:,g} kW/m that one cabinet reaches at most: check the "
                                   "load of its cabinets.", (d.row,)))  # fmt: skip
        return out

    def densities(self) -> list[RowDensity]:
        """The heat of each row for every meter of its cabinets.

        Returns
        -------
        list[RowDensity]
            One for each row with a load, in their order; none without a ``[power]``.
        """
        out = []
        for row, racks in self.rows.items() if self.power else ():
            found = [x for p in racks if (x := self.load(p.rack.name))]
            long = sum(p.size_mm[0] for p in racks) / 1000
            heat, liquid, door = (sum(v) for v in ([x.it_kw for x in found],
                                                   [x.liquid_kw for x in found],
                                                   [x.door_kw for x in found]))  # fmt: skip
            if heat:
                out.append(RowDensity(row, round(long, 2), round(liquid / long, 1),
                                      round(door / long, 1),
                                      round((heat - liquid - door) / long, 1)))  # fmt: skip
        return out

    def _paths(self, rows: Mapping[str, list[PlacedRack]]) -> list[Problem]:
        out = []
        paths = self.power.services.paths if self.power else None
        # power racks can feed the cabinets beside them by cable, and sources outside can't
        busbars = bool(self.sources) or any(k["dc-busbar"] for k in self._runs.values())
        for row, racks in rows.items():
            n = len(self._runs[row]["ac-busway"])
            if paths and n % paths:
                out.append(Problem("power-paths", f"{row} has {n} busway{'s' * (n > 1)} for "
                                   f"{paths} power paths: give each path as many.",
                                   (row,)))  # fmt: skip
            fed = [p.rack.name for p in racks
                   if (x := self.load(p.rack.name)) and x.supply == "dc"]  # fmt: skip
            if busbars and fed and not self._runs[row]["dc-busbar"]:
                out.append(Problem("no-busbar", f"{row} has {len(fed)} cabinets fed DC, and no "
                                   "busbar over it.", (row, *fed)))  # fmt: skip
        return out

    def _hoses(self, layout: Layout) -> list[Problem]:
        """The cabinets that no one hose does for, when the hall has pipes over its rows."""
        if not _piped(layout):
            return []
        out = []
        for p in layout.racks:
            x = self.load(p.rack.name)
            if x and (kw := x.liquid_kw):
                try:
                    branch_line_for(kw)
                except CoolingError as e:
                    out.append(Problem("branch-line", f"{p.rack.name}: {e}", (p.rack.name,)))
        return out


def _piped(layout: Layout, kinds: Sequence[str] = ("coolant-supply", "coolant-return")) -> bool:
    """Whether a layout has pipes of these kinds."""
    return any(r.kind in kinds for r in layout.service_runs)


def _hose(kw: float) -> Link | None:
    """The hose of the smallest branch line that carries a cabinet's heat."""
    try:
        return link(branch_line_for(kw).slug)
    except CoolingError:  # ``check`` names the cabinet
        return None


def _load(loads: Sequence[RackLoad], *called: str) -> RackLoad | None:
    return next((x for x in loads if any(fnmatchcase(c, x.racks) for c in called)), None)


def _rows(layout: Layout) -> dict[str, list[PlacedRack]]:
    out: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group:
            out.setdefault(p.group.name, []).append(p)
    return out


def _row_trays(layout: Layout) -> dict[str, str]:
    """The telecom tray that runs along each row, by the row's name."""
    out = {}
    trays = [w for w in layout.pathways if w.kind == "overhead" and w.service == "telecom"]
    for row, racks in _rows(layout).items():
        box = bounding_box([(b[i], b[i + 1]) for p in racks for b in [p.box_mm] for i in (0, 2)])
        k = 0 if racks[0].facing in ("north", "south") else 1
        best = 0.0
        for w in trays:
            for a, b in zip(w.points, w.points[1:], strict=False):
                lo, hi = sorted((a[k], b[k]))
                if abs(a[1 - k] - b[1 - k]) > (1 - _ALONG_RATIO) * max(hi - lo, 1) or not (
                        box[1 - k] <= a[1 - k] <= box[3 - k]):  # fmt: skip
                    continue
                over = min(hi, box[k + 2]) - max(lo, box[k])
                if over > best:
                    best, out[row] = over, w.name
    return out


def pod_cabinets(pods: HallPods | HallBlock) -> dict[str, str]:
    """The cabinets of one pod with their kinds, by the names they have in pod 1."""
    out = {f"P01-SU{s:02d}-{k}": k for s in range(1, pods.sus + 1) for k in pods.su}
    out |= {f"P01-{k}{i}": k for k, n in pods.network.items() for i in range(1, n + 1)
            if k != KEPT}  # fmt: skip
    return out


def serve(plan: PodPlan, layout: Layout, power: HallPower | None = None,
          services: Sequence[HallService] = (), *, floor: RaisedFloor | None = None,
          trays: Sequence[Pathway] = (), rows_only: bool = False,
          way_mm: float = 1200.0) -> Served:  # fmt: skip
    """Put a hall's cooling units, power racks and services in place.

    A row with a busway or a power tray of ``services`` gets no other busway: its load is checked
    against what it has. The other rows get as many as their load needs.

    Parameters
    ----------
    plan
        The pods on their rows.
    layout
        The plan in the room, with a ``SERVICE`` cabinet at every place kept.
    power
        What the cabinets draw and how the hall is fed.
    services
        What else runs over the rows, in order. Two of a kind over one row belong to one power path
        after another.
    floor
        The raised floor that some of ``services`` run under. Those move sideways, to the nearest
        place between the pedestals that is clear of the trays.
    trays
        The trays under that floor, every tray tier.
    rows_only
        Leave out the tap boxes, the coolant mains, the air handlers and the rear doors.
    way_mm
        The clear way kept along the walls, in front of the air handlers.

    Returns
    -------
    Served
        The layout with all of it.

    Raises
    ------
    RuleError
        Something in ``power`` or ``services`` can't be used.
    """
    if floor is None and (s := next((s for s in services if s.under), None)):
        raise RuleError(f"service {s.kind}: its elevation_mm is below 0, and there is no raised "
                        "floor to run it under.")  # fmt: skip
    kinds = {c.name: c.kind for c in plan.cabinets()}
    loads = power.loads() if power else ()
    rows = _rows(layout)
    units: list[Gear] = []
    piped = {r for s in services if s.kind.startswith("coolant")
             for r in _over(s, rows, loads, kinds)[0]}  # fmt: skip
    wet = any(s.kind in WATER and not s.rows for s in services)
    if (piped or wet) and power:  # a row where only cooling units stand has their pipes over it too
        try:
            units = [g for g in power_and_cooling(
                layout, loads, open_places(plan, kept=KEPT), power.services(),
                kinds=kinds).gear if g.item.kind == "cdu"]  # fmt: skip
        except PlanningError as e:
            raise RuleError(f"power: {e}") from None
        piped |= {g.row for g in units} if piped else set()
    wanted: dict[str, list[RowService]] = defaultdict(list)
    names: Counter[str] = Counter()
    row_of: dict[str, str] = {}
    missing = []
    for s in services:
        over, gone = _over(s, rows, loads, kinds)
        if s.kind.startswith("coolant") and not s.rows:
            over = [r for r in rows if r in piped]
        if s.kind in WATER and not s.rows:  # the units' rows too, and nobody knew those before
            over = [r for r in rows if r in over or any(g.row == r for g in units)]
        if gone:
            missing.append(Problem(
                "no-row", f"The {s.kind.replace('-', ' ')} runs over {' and '.join(gone)}, and "
                f"the layout has {len(rows)} rows.", tuple(gone)))  # fmt: skip
        for row in over:
            name = f"{row} {s.name or s.kind.replace('-', ' ').replace('dc ', 'DC ')}"
            names[name] += 1
            name += f" {names[name]}" if names[name] > 1 else ""
            row_of[name] = row
            wanted[row].append(s.of_row(name))
    own: dict[str, RowBusways] = {}
    try:
        for row, every in wanted.items():
            layout = over_row(layout, row, every)
            ways = [s for s in every if s.kind == "ac-busway"]
            if ways:
                size = min((s.size or "track-400a" for s in ways), key=_amps)
                high = {r.name: r.height_mm for r in layout.service_runs}
                own[row] = RowBusways(size, len(ways),
                                      max(s.elevation_mm + high[s.name] for s in ways))  # fmt: skip
            elif any(s.kind == "power-tray" for s in every):
                own[row] = RowBusways("", 0, 0.0)
        layout = _to_units(layout, row_of, units)
        if row_of:
            layout = clear_of_columns(layout, _across_rows(layout, row_of))
        if floor:
            low = [s.name for every in wanted.values() for s in every if s.elevation_mm < 0]
            layout = services_between_posts(floor, layout, low, trays)
    except (ServiceError, RaisedFloorError) as e:
        raise RuleError(f"service: {e}") from None
    made = None
    if power:
        try:
            made = power_and_cooling(layout, loads, open_places(plan, kept=KEPT),
                                     power.services(), kinds=kinds, own=own,
                                     under_mm=_tap_high(power.tap_box))  # fmt: skip
        except PlanningError as e:
            raise RuleError(f"power: {e}") from None
        layout = made.layout
        row_of |= {w.name: w.name.partition(" busway ")[0] for w in layout.pathways
                   if w.product.startswith("busway:")}  # fmt: skip
    done = Served(layout, made, row_of, kinds, tuple(missing), loads, floor,
                  trays=tuple(trays))  # fmt: skip
    if rows_only or not power:
        return done
    return _with_the_rest(_doors(done, power, made) if made else done, power, way_mm)


def _to_units(layout: Layout, row_of: Mapping[str, str], units: Sequence[Gear]) -> Layout:
    """A layout whose coolant pipes over a row reach the cooling units that stand in it."""
    at: dict[str, list[Box]] = defaultdict(list)
    for g in units:
        at[g.row].append(g.box_mm)

    def longer(r: ServiceRun) -> ServiceRun:
        boxes = at.get(row_of.get(r.name, ""))
        if not boxes or r.service != "coolant":
            return r
        (ax, ay), (bx, by) = r.points
        x0, y0, x1, y1 = bounding_box([p for b in boxes for p in (b[:2], b[2:])])
        if ay == by:
            return replace(r, points=((min(ax, bx, x0), ay), (max(ax, bx, x1), by)))
        return replace(r, points=((ax, min(ay, by, y0)), (bx, max(ay, by, y1))))

    return replace(layout, service_runs=[longer(r) for r in layout.service_runs])


def _doors(done: Served, power: HallPower, made: PowerCooling) -> Served:
    """A hall with its rear doors, and how much warmer the building's water comes back."""
    building = power.building_rise_c or made.services.rise_c or 0.0
    done = replace(done, building_rise_c=building)
    doors = stand_doors(done.layout, lambda p: done.load(p.rack.name), power.rear_door_mm,
                        power.rear_door_kg) if power.rear_door else ()  # fmt: skip
    if not doors:
        return done
    rise = default("rear-door-delta-t-k")
    item = doors[0].item
    deep = item.size_mm()[2]
    new: dict[str, Parameter] = {}
    if power.rear_door_kw is None:
        most = max(x.door_kw for x in done.loads)
        new["rear_door_kw"] = Parameter(
            round(most, 1),
            "mechanical",
            "assumed",
            "ictdesign.dev: a door chosen for the heat",
            f"rear doors that take all the heat the coolant leaves, up to {fmt(most, 'heat_kw')}",
        )
    if power.rear_door_rise_c is None:
        new["rear_door_rise_c"] = Parameter(rise.value, "mechanical", "assumed", rise.source,
                                            f"water {rise.value:g} °C warmer on its return from "
                                            "the rear doors")  # fmt: skip
    if power.rear_door_mm is None:
        new["rear_door_mm"] = Parameter(
            f"{deep:.0f} + {power.behind_mm - deep:.0f}",
            "mechanical",
            "assumed",
            item.source,
            f"rear doors {fmt(deep, 'size_mm', places=0)} deep, "
            f"{fmt(power.behind_mm - deep, 'size_mm', places=0)} behind the cabinets",
        )
    if item.weight_kg is None:
        new["rear_door_kg"] = Parameter(item.max_weight_kg or 0.0, "mechanical", "assumed",
                                        DOOR_WEIGHT, f"a rear door of {item.max_weight_kg:,g} kg"
                                        )  # fmt: skip
    stand = [Keepout(g.name, tuple(rect(b[0], b[1], b[2] - b[0], b[3] - b[1])), REAR_DOOR, 0.0,
                     g.item.size_mm()[1]) for g in doors for b in [g.box_mm]]  # fmt: skip
    floor = replace(done.layout.floor, keepouts=[*done.layout.floor.keepouts, *stand])
    layout = replace(done.layout, floor=floor)
    made = replace(made, layout=layout, assumptions={**made.assumptions, **new})
    return replace(done, layout=layout, power=made, doors=doors,
                   door_rise_c=power.rear_door_rise_c or float(rise.value))  # fmt: skip


def _with_the_rest(done: Served, power: HallPower, way_mm: float) -> Served:
    """A hall with its coolant mains, its tap boxes, its air handlers and its sources."""
    layout, laid, wrong = mains(done.layout, _main_rows(done))
    low: tuple[ServiceRun, ...] = ()
    if done.floor:
        low = tuple(r for r in layout.service_runs if r.elevation_mm < 0)
        layout, under, stuck = mains(layout, _main_rows(done, under=True), floor=done.floor,
                                     trays=done.trays, on=done.stands)  # fmt: skip
        laid, wrong = [*laid, *under], [*wrong, *stuck]
    boxes, no_room = tap_boxes(layout, done.taps(), size=power.tap_box)
    layout, out_of_reach = with_joins(replace(layout, tap_boxes=boxes), laid, floor=done.floor,
                                      trays=done.trays, on=done.stands)  # fmt: skip
    air = None
    made = done.power
    new: dict[str, Parameter] = {}
    if laid:
        pipes = by_slug("row_services", "pipe")
        sizes = sorted({m.size for m in laid}, key=lambda k: pipes[k]["nominal_lpm"])
        most = max(m.flow_lpm for m in laid)
        new["mains"] = Parameter(", ".join(sizes), "mechanical", "assumed",
                                 pipes[sizes[-1]]["source"],
                                 f"coolant mains of {' and '.join(sizes)} for up to "
                                 f"{_lpm(most)}")  # fmt: skip
    if valves := sorted({f.size for f in layout.service_fittings if f.kind == "valve"}):
        row = by_slug("row_services", "valve")[valves[-1]]
        kg = fmt(row["weight_kg"], "weight_kg", places=0)
        new["valves"] = Parameter(", ".join(valves), "mechanical", "assumed", row["source"],
                                  f"{' and '.join(valves)} butterfly valves of "
                                  f"{kg} where the rows join the mains"
                                  )  # fmt: skip
    if boxes and not power.tap_box:
        known = by_slug("busway", "tap_box")
        sizes = sorted({b.size for b in boxes}, key=lambda k: known[k]["amperage_a"])
        new["tap_box"] = Parameter(", ".join(sizes), "electrical", "assumed",
                                   known[sizes[-1]]["source"],
                                   f"{' and '.join(sizes)} tap boxes, one circuit "
                                   "in each")  # fmt: skip
    if (item := power.air_handler()) and made and power.air_handler_kw:
        spare = default("air-handler-spare")
        many = int(spare.value) if power.air_handler_spare is None else power.air_handler_spare
        heat = sum(kw for _, kw in made.air_kw)
        air = air_handlers(layout, heat, item, power.air_handler_kw, many, way_mm=way_mm)
        stand = [Keepout(g.name, tuple(rect(b[0], b[1], b[2] - b[0], b[3] - b[1])), "equipment",
                         0.0, g.item.size_mm()[1])
                 for g in air.units for b in [g.box_mm]]  # fmt: skip
        whole = replace(layout.floor, keepouts=[*layout.floor.keepouts, *stand])
        layout = replace(layout, floor=whole)
        if power.air_handler_spare is None:
            new["air_handler_spare"] = Parameter(many, "mechanical", "assumed", spare.source,
                                                 f"{many:g} spare air handler")  # fmt: skip
        if power.air_handler_mm is None:
            wide, high, deep = item.size_mm()
            says = f"{wide:.0f} x {deep:.0f} x {high:.0f}"
            new["air_handler_mm"] = Parameter(says, "mechanical", "assumed", item.source,
                                              f"air handlers of {says} mm")  # fmt: skip
        if item.weight_kg is None:
            new["air_handler_kg"] = Parameter(
                item.max_weight_kg or 0.0, "mechanical", "assumed", WEIGHT_SOURCE,
                f"an air handler of {item.max_weight_kg:,g} kg")  # fmt: skip
    sources = None
    if made and made.mv:
        clear = default("mv-clear-mm")
        sources = stand_outside(layout, made.mv, wall=power.mv_wall, clear_mm=float(
            clear.value if power.mv_clear_mm is None else power.mv_clear_mm))  # fmt: skip
        src = made.mv.source
        size = f"{src.length_mm:.0f} x {src.depth_mm:.0f} x {src.height_mm:.0f}"
        new["mv_size"] = Parameter(size, "electrical", "assumed", src.source,
                                   f"medium-voltage sources of {size} mm")  # fmt: skip
        if power.mv_clear_mm is None:
            new["mv_clear_mm"] = Parameter(
                clear.value, "electrical", "assumed", clear.source,
                f"{fmt(float(clear.value), 'length_mm', commas=True, places=0)} clear round each "
                "medium-voltage source")  # fmt: skip
        if not power.mv_wall:
            new["mv_wall"] = Parameter(
                sources.wall, "architectural", "assumed", "The wall with the fewest doors, and the "
                "longest of those", f"medium-voltage sources outside the {sources.wall} wall, "
                "where the plan doesn't show what is there")  # fmt: skip
    if made:
        fans = (power.air_handler_power_kw or 0.0) * len(air.units) if air else 0.0
        made = replace(made, layout=layout, air_handlers_kw=fans,
                       assumptions={**made.assumptions, **new})  # fmt: skip
    return replace(done, layout=layout, power=made, mains=tuple(laid), air=air,
                   tap_box=power.tap_box, low=low, sources=sources,
                   missing=(*done.missing, *wrong, *out_of_reach, *no_room,
                            *([p] if air and (p := air.problem()) else []),
                            *([p] if sources and (p := sources.problem()) else [])))  # fmt: skip


def _main_rows(done: Served, *, under: bool = False) -> dict[str, list[MainRow]]:
    """The rows each pod's mains join, overhead or ``under`` the floor: those that take
    coolant and those its units stand in."""
    if not done.power:
        return {}
    takes, rows = {f.row: f.flow_lpm for f in done.flows()}, done.rows
    over = {r.name for r in done.layout.service_runs if (r.elevation_mm < 0) == under}
    pods: dict[str, dict[str, int]] = defaultdict(dict)
    for row, racks in rows.items():
        if row in takes:
            pod = next((p.space.name for p in racks if p.space and (x := done.load(p.rack.name))
                        and x.liquid_fraction), "")  # fmt: skip
            pods[pod][row] = 0
    for g in done.power.gear:
        if g.item.kind == "cdu":
            pods[g.pod][g.row] = pods[g.pod].get(g.row, 0) + 1
    out: dict[str, list[MainRow]] = {}
    for pod, mine in pods.items():
        every = []
        for row, units in mine.items():
            runs = done._runs[row]
            pipes = [tuple(n for n in runs[k] if n in over)
                     for k in ("coolant-supply", "coolant-return")]  # fmt: skip
            racks = rows.get(row, [])
            k = 0 if not racks or racks[0].facing in ("north", "south") else 1
            ends = [b for p in racks for b in (p.box_mm[k], p.box_mm[k + 2])]
            ends += [b for g in done.power.gear if g.row == row
                     for b in (g.box_mm[k], g.box_mm[k + 2])]  # fmt: skip
            every.append(MainRow(row, (min(ends), max(ends)), takes.get(row, 0.0), units,
                                 pipes[0], pipes[1]))  # fmt: skip
        out[pod] = every
    return out


@dataclass(frozen=True)
class OverRows:
    """What runs over the rows of a hall, for ``search`` to leave out the layouts where it can't.
    ``put`` places it in one of them, as ``HallFile.serve`` does; ``said`` is all that it depends
    on, and tells one request from another."""

    put: Callable[[PodPlan, Layout, PodCabling | None], Served | None] = field(repr=False)
    said: tuple[Any, ...] = ()

    def stopped(self, plan: PodPlan, layout: Layout, cabling: PodCabling | None = None) -> str:
        """Why a layout can't have it: what a column leaves no way past, or the busways it leaves
        no room for side by side, so that some cabinets couldn't reach theirs. Empty when all of
        it fits.

        Parameters
        ----------
        plan
            The pods on their rows.
        layout
            The plan in the room.
        cabling
            Its cables.

        Returns
        -------
        str
            The reason.
        """
        if not column_boxes(layout):
            return ""
        served = self.put(plan, layout, cabling)
        if not served:
            return ""
        if stuck := served.in_columns:
            more = f" and {len(stuck) - 1} more" * (len(stuck) > 1)
            return f"A column leaves {stuck[0]}{more} no way past it."
        if tight := [r.name for r in served.power.rows if r.crowded] if served.power else []:
            return (f"A column leaves too little room for the busways over {' and '.join(tight)} "
                    "to hang side by side.")  # fmt: skip
        return ""


def _across_rows(layout: Layout, row_of: Mapping[str, str]) -> dict[str, tuple[float, float]]:
    """The stretch across its row that each service may move in: over its cabinets."""
    across = {}
    for row, racks in _rows(layout).items():
        k = 1 if racks[0].facing in ("north", "south") else 0
        across[row] = min(p.box_mm[k] for p in racks), max(p.box_mm[k + 2] for p in racks)
    return {name: across[row] for name, row in row_of.items()}


def _tap_high(size: str) -> float:
    """The height of a tap box, or of the tallest when its size is still open."""
    boxes = by_slug("busway", "tap_box")
    return float(boxes[size]["height_mm"] if size else max(b["height_mm"] for b in boxes.values()))


def _amps(slug: str) -> float:
    return float(by_slug("busway", "busway")[slug]["amperage_a"])


def _over(s: HallService, rows: Mapping[str, list[PlacedRack]], loads: Sequence[RackLoad],
          kinds: Mapping[str, str]) -> tuple[list[str], list[str]]:  # fmt: skip
    """The rows a service runs over, and those it names that aren't there."""
    from .distribution import row_numbers

    if s.rows:
        asked = [f"Row {n}" for n in row_numbers(s.rows)]
        return [r for r in asked if r in rows], [r for r in asked if r not in rows]
    if not loads:
        return list(rows), []

    def uses(rack: Rack) -> bool:
        x = _load(loads, rack.name, kinds.get(rack.name, ""))
        if x is None or not x.it_kw:
            return False
        if s.kind in WATER:
            return x.door_kw > 0
        if SERVICES[s.kind] == "coolant":
            return x.liquid_fraction > 0
        return x.supply == ("dc" if s.kind == "dc-busbar" else "ac")

    return [row for row, racks in rows.items() if any(uses(p.rack) for p in racks)], []
