"""A planned hall that opens in phases: which pods go in when, and how the hall stands at the end of
each phase (#980, #994).

``[buildout]`` in a hall's file lists the phases, each with its pods. The layout is the finished
hall's: the search doesn't know of the phases, and every cable is laid from the start in the way
and the tray tier it keeps. ``buildout`` then says of each phase:

* how full the trays are with the cables that are in by then. Only what the phase itself pulls in
  needs room for its pulling heads, over the cables that lie there already, as in
  ``routing.tray_study``;
* what to buy: its cables by stock length, its trays with their supports;
* the cabinets' power, their heat and what they put on the structure;
* the way in for its cabinets and which live pods it passes. The way is found with every cabinet of
  the finished hall in place, so it keeps to the corridors and aisles;
* the order of work on its raised floor while the earlier pods run (``Buildout.floor_work``);
* what is wrong: an MDA or a door it needs that opens later, or a way in that something closes off.

A cable goes in with the later of the two pods it joins; one to an MDA goes in with its pod. A tray
goes in, whole, with the first phase that uses it. A cooling unit or a power rack goes in with its
pod, and the busways, pipes and other services over a row with the first cabinets of that row. The
racking, the raised floor and the devices on
the ceiling go in with phase 1.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> hall = replace(example(), buildout=HallBuildout((HallPhase((1, 2, 3)), HallPhase(rest=True))))
>>> best = finish(hall, search(**hall.request(), target_value=8).designs)[0]
>>> for end in best.buildout.ends:
...     print(end.number, end.pods, end.cabinets, f"{end.cables:,}", f"{end.fullest.fill_pct:.1f}")
1 (1, 2, 3) 148 21,024 19.7
2 (1, 2, 3, 4, 5, 6, 7, 8) 368 56,064 22.3
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap
from ...precision import fmt
from ...problems import Problem
from ...spaces.floor import Keepout, rect
from ..power_cooling import RackLoad
from ..reference import PlanningError
from .cable_bom import CableBill, cable_bill
from .equipment import EquipmentRoutes, Route, equipment_routes
from .hall_services import KEPT
from .rows import Spacing
from .rules import RuleError, RuleSet, _take

if TYPE_CHECKING:
    from ...routing.tray_study import TierFill
    from ...spaces.floor import Layout, PlacedRack
    from ...spaces.raised_floor import RaisedFloor
    from ...spaces.raised_floor_work import FloorWork
    from ..structural_loads import HallLoads
    from .hall_file import HallFile
    from .hall_results import Finished
    from .pod_cables import PodCabling, PodRoute
    from .pods import PodCabinet

__all__ = ["Buildout", "HallBuildout", "HallPhase", "Partition", "PhaseEnd", "PhasePower", "WayIn",
           "buildout"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Partition:
    """Something that stands on the floor only while a phase is built, such as a dust wall: its
    ``name`` and its box, from the room's north-west corner."""

    name: str
    x_mm: float
    y_mm: float
    width_mm: float
    depth_mm: float

    def __post_init__(self) -> None:
        if not self.name.strip() or self.width_mm <= 0 or self.depth_mm <= 0:
            raise RuleError("A partition has a name, a width and a depth.")


@dataclass(frozen=True, slots=True)
class HallPhase:
    """The ``pods`` that open in a phase, by number; every pod of the ``blocks`` it names, in a hall
    that mixes several; or, with ``rest``, every pod no other phase lists. ``mdas`` are the MDAs
    that open with it, by letter, and ``doors`` the doors, by name; those no phase lists are open
    from the start. ``partition`` is what stands on the floor while it is built. ``name`` and
    ``date`` are only said on the sheet."""

    pods: tuple[int, ...] = ()
    rest: bool = False
    name: str = ""
    date: str = ""
    mdas: tuple[str, ...] = ()
    doors: tuple[str, ...] = ()
    partition: tuple[Partition, ...] = ()
    blocks: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HallBuildout:
    """The phases a hall opens in, in order. ``trays`` says when they are laid: each with the
    first phase that uses it (``first-use``), or all of them in the first phase (``phase-1``).

    What the cabinets draw, by kind or by name with ``*`` for any letters: ``rack_systems`` names
    the rack-scale system some are, and ``it_kw`` gives the load of others, of which the coolant
    takes ``liquid_pct``. The first that fits counts, systems first. The loads of ``[power]`` count
    after them or, without it, ``[structure]``'s ``rack_systems``."""

    phase: tuple[HallPhase, ...]
    trays: Literal["first-use", "phase-1"] = "first-use"
    rack_systems: dict[str, str] = field(default_factory=dict)
    it_kw: dict[str, float] = field(default_factory=dict)
    liquid_pct: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.phase:
            raise RuleError("buildout: give each phase with its pods.")
        pods: dict[int, int] = {}
        for n, p in enumerate(self.phase, 1):
            if bool(p.pods or p.blocks) == p.rest:
                raise RuleError(f"buildout: phase {n} lists its pods, or has rest = true.")
            for pod in p.pods:
                if pod in pods:
                    raise RuleError(f"buildout: pod {pod} is in phase {pods[pod]} and in phase "
                                    f"{n}.")  # fmt: skip
                pods[pod] = n
        if sum(p.rest for p in self.phase) > 1:
            raise RuleError("buildout: only one phase can have the rest of the pods.")
        for what in ("mdas", "doors", "blocks"):
            said: dict[str, int] = {}
            for n, p in enumerate(self.phase, 1):
                for name in getattr(p, what):
                    if name in said:
                        raise RuleError(f"buildout: {name} opens in phase {said[name]} and in "
                                        f"phase {n}.")  # fmt: skip
                    said[name] = n
        if extra := set(self.liquid_pct) - set(self.it_kw):
            raise RuleError(f"buildout.liquid_pct: {min(extra)} has no it_kw.")
        self.loads()

    def loads(self, systems: Mapping[str, str] | None = None) -> tuple[RackLoad, ...]:
        """What the cabinets draw, the first that fits first.

        Parameters
        ----------
        systems
            Systems named elsewhere, such as in ``[structure]``, after those named here.

        Returns
        -------
        tuple[RackLoad, ...]
            The loads.

        Raises
        ------
        RuleError
            A load can't be, or there is no such system.
        """
        named = {**self.rack_systems, **{k: v for k, v in (systems or {}).items()
                                         if k not in self.rack_systems}}  # fmt: skip
        try:
            own = [RackLoad.of_system(racks, slug) for racks, slug in named.items()]
            return (*own, *(RackLoad(racks, kw, self.liquid_pct.get(racks, 0) / 100,
                                     source="The hall's file", assumed=False)
                            for racks, kw in self.it_kw.items()))  # fmt: skip
        except PlanningError as e:
            raise RuleError(f"buildout: {e}") from None


@dataclass(frozen=True, slots=True)
class PhasePower:
    """What the cabinets in by the end of a phase draw, ``it_kw``, all of it heat: ``liquid_kw``
    to the coolant, ``door_kw`` to the rear doors and the rest, ``air_kw``, to the room. ``unknown``
    names the cabinets with no load given, which count as 0. CDUs, power racks and their losses
    aren't in it."""

    it_kw: float
    liquid_kw: float
    unknown: tuple[str, ...] = ()
    door_kw: float = 0.0

    @property
    def air_kw(self) -> float:
        return round(self.it_kw - self.liquid_kw - self.door_kw, 1)


@dataclass(frozen=True, slots=True)
class WayIn:
    """How the equipment named ``load`` gets to a phase's cabinets: the longest way (``route``),
    None when it gets to none, and the live ``pods`` the ways to its rows go past."""

    load: str
    route: Route | None
    pods: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PhaseEnd:
    """How a hall stands at the end of a phase. ``pods``, ``cabinets`` and ``cables`` are all that
    are in by then, and ``new_pods``, ``new_cabinets`` and ``new_cables`` what the phase adds; the
    cables are those of every fabric. ``fullest`` is the tray tier nearest its limit, with the
    cables of the scenario the hall is planned for. ``power`` and ``loads`` are None when the
    hall's file gives nothing to work them out from. ``problems`` are what stands in its way.
    ``services`` are the busways, pipes and other services over the rows that go in with it, and
    ``gear`` its cooling units and power racks."""

    number: int
    name: str
    date: str
    pods: tuple[int, ...]
    new_pods: tuple[int, ...]
    cabinets: int
    new_cabinets: int
    cables: int
    new_cables: int
    fullest: TierFill | None
    trays: tuple[str, ...]
    power: PhasePower | None
    loads: HallLoads | None
    ways: tuple[WayIn, ...]
    problems: tuple[Problem, ...]
    services: tuple[str, ...] = ()
    gear: tuple[str, ...] = ()


@dataclass(frozen=True)
class Buildout:
    """A finished layout (``made``) of a ``hall`` that opens in ``phases``. ``of_cabinet`` has the
    phase of each cabinet, by its name, ``of_mda`` of each MDA, by its letter, and ``of_door`` of
    each door. Made by ``buildout``."""

    hall: HallFile
    made: Finished
    rules: RuleSet
    phases: tuple[HallPhase, ...]
    of_pod: Mapping[int, int]
    of_mda: Mapping[str, int]
    of_door: Mapping[str, int]
    of_cabinet: Mapping[str, int]
    _cabinets: Mapping[str, PodCabinet] = field(repr=False)

    def of_route(self, route: PodRoute) -> int:
        """The phase a route's cables go in with: the later of its two pods' phases. Between two
        MDAs, the later of theirs.

        Parameters
        ----------
        route
            One of a cabling's ``routes``.

        Returns
        -------
        int
            The phase.
        """
        ends = [self._cabinets[name] for name in (route.a, route.b)]
        pods = [self.of_pod[c.pod] for c in ends if c.pod]
        return max(pods or [self.of_mda[_letter(c)] for c in ends])

    @cached_property
    def _every(self) -> PodCabling | None:
        """The cables of every fabric."""
        from .hall_results import every_cable

        return every_cable(self.hall, self.made.design) if self.hall.cables() else None

    @cached_property
    def of_tray(self) -> dict[str, int]:
        """The phase each tray is laid in, by its name. One no cable uses goes in with the
        cabinets under it, or with the last phase when there are none."""
        ways = [w for w in self.made.layout.pathways if w.service != "power"]
        if self.hall.buildout and self.hall.buildout.trays == "phase-1":
            return dict.fromkeys((w.name for w in ways), 1)
        used: dict[str, int] = {}
        if self._every:
            of = {k: self.of_route(r) for k, r in self._every.routes.items()}
            for tray, route in self._every.lies_in():
                used[tray] = min(used.get(tray, of[route]), of[route])
        racks = [(r.box_mm, self.of_cabinet[r.rack.name]) for r in self.made.layout.racks
                 if r.rack.name in self.of_cabinet]  # fmt: skip
        out = {}
        for w in ways:
            under = (n for box, n in racks if any(boxes_overlap(box, b) for b in w.boxes()))
            out[w.name] = used.get(w.name) or min(under, default=len(self.phases))
        return out

    @cached_property
    def of_service(self) -> dict[str, int]:
        """The phase each busway, pipe, busbar and power tray over a row goes in with, by its name:
        that of the row's first cabinets, and for a coolant main its pod's."""
        if not self.made.served:
            return {}
        rows: dict[str, int] = {}
        for r in self.made.layout.racks:
            if r.group and r.rack.name in self.of_cabinet:
                n = self.of_cabinet[r.rack.name]
                rows[r.group.name] = min(rows.get(r.group.name, n), n)
        return ({k: rows.get(row, 1) for k, row in self.made.served.row_of.items()}
                | {m.name: self._areas.get(m.pod, 1) for m in self.made.served.mains})  # fmt: skip

    @cached_property
    def _areas(self) -> dict[str, int]:
        """The phase of each pod and each MDA, by its name."""
        areas = {f"Pod {p}": n for p, n in self.of_pod.items()}
        return areas | {f"MDA {m}": n for m, n in self.of_mda.items()}

    @cached_property
    def of_gear(self) -> dict[str, int]:
        """The phase each cooling unit, power rack and air handler goes in with, by its name: its
        pod's, or the first for an air handler, which is the whole hall's."""
        gear = self.made.served.gear if self.made.served else ()
        return {g.name: self._areas.get(g.pod, 1) for g in gear}

    def _in(self, cabling: PodCabling, phase: int, *, pulled: bool = True) -> PodCabling:
        return cabling.only(lambda r: self.of_route(r) <= phase,
                            (lambda r: self.of_route(r) == phase) if pulled else None)  # fmt: skip

    def cabling(self, phase: int) -> PodCabling:
        """The cables in the trays at the end of a phase, those of the scenario the hall is planned
        for. Only the pulling heads of the phase's own cables count against the trays' limits.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        PodCabling
            The cables, each the way it has in the finished hall.
        """
        return self._in(self.made.design.cabling, self._checked(phase))

    def _checked(self, phase: int) -> int:
        if not 1 <= phase <= len(self.phases):
            raise RuleError(f"There is no phase {phase}: there are {len(self.phases)}.")
        return phase

    def layout(self, phase: int) -> Layout:
        """The hall at the end of a phase: the cabinets, trays and closed aisles that are in, the
        doors that are open, and the finished hall's room around them.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        Layout
            The layout.
        """
        whole = self.made.layout
        if self._checked(phase) == len(self.phases) and max(self.of_door.values(), default=1) <= (
                phase):  # fmt: skip
            return whole
        racks = [r for r in whole.racks if self.of_cabinet.get(r.rack.name, 1) <= phase]
        rows = {r.group.slug for r in racks if r.group}
        laid = {**self.of_tray, **self.of_service}
        there = {r.rack.name for r in racks}
        room = self._open(whole, phase)
        keepouts = [k for k in room.floor.keepouts if self.of_gear.get(k.name, 1) <= phase]
        return replace(
            room,
            floor=replace(room.floor, keepouts=keepouts),
            racks=racks,
            pathways=[w for w in whole.pathways if laid.get(w.name, 1) <= phase],
            service_runs=[r for r in whole.service_runs if laid.get(r.name, 1) <= phase],
            connections=[
                c for c in whole.connections if laid.get(c.run, 1) <= phase and c.rack in there
            ],
            tap_boxes=[
                b for b in whole.tap_boxes if laid.get(b.run, 1) <= phase and b.rack in there
            ],
            service_fittings=[
                f
                for f in whole.service_fittings
                if max(laid.get(f.run, 1), laid.get(f.main, 1)) <= phase
            ],
            containment=[c for c in whole.containment if c.a in rows and c.b in rows],
        )

    def _open(self, layout: Layout, phase: int) -> Layout:
        """A layout without the doors that open later."""
        kept = [k for k in layout.floor.keepouts if k.kind != "door"
                or self.of_door.get(k.name, 1) <= phase]  # fmt: skip
        return replace(layout, floor=replace(layout.floor, keepouts=kept))

    def partitions(self, phase: int) -> list[Keepout]:
        """What stands on the floor only while a phase is built.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        list[Keepout]
            Its partitions, at their places on the plan.
        """
        x0, y0, *_ = self.made.layout.floor.bounds
        return [Keepout(p.name, rect(x0 + p.x_mm, y0 + p.y_mm, p.width_mm, p.depth_mm), "wall")
                for p in self.phases[self._checked(phase) - 1].partition]  # fmt: skip

    def _while_built(self, layout: Layout, phase: int) -> Layout:
        """A layout with a phase's partitions up."""
        keepouts = [*layout.floor.keepouts, *self.partitions(phase)]
        return replace(layout, floor=replace(layout.floor, keepouts=keepouts))

    def bill(self, phase: int) -> CableBill:
        """The cables to buy for a phase, of every fabric. Those of all phases add up to
        ``hall_results.bill``.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        CableBill
            The bill; no lines when the hall has no cables.
        """
        self._checked(phase)
        if self._every is None:
            return CableBill(())
        return cable_bill(self._every.only(lambda r: self.of_route(r) == phase),
                          self.hall.stock_lengths())  # fmt: skip

    @cached_property
    def materials(self) -> list[list[tuple[Any, ...]]]:
        """The parts of each phase but for its cabinets and cables, as ``hall_parts.materials``
        gives them. They add up to the whole hall's."""
        from .hall_parts import materials_by_phase

        return materials_by_phase(self.made, {**self.of_tray, **self.of_service},
                                  len(self.phases), gear=self.of_gear,
                                  cabinets=self.of_cabinet)  # fmt: skip

    def power(self, phase: int) -> PhasePower | None:
        """What the cabinets in by the end of a phase draw.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        PhasePower | None
            Their power and heat, or None when the hall's file gives no loads.
        """
        self._checked(phase)
        want, frame = self.hall.buildout, self.hall.structure
        power = self.hall.power.loads() if self.hall.power else ()
        more = frame.rack_systems if frame and not power else None
        loads = (*want.loads(more), *power) if want else power
        if not loads:
            return None
        it = liquid = door = 0.0
        unknown = []
        for name, n in self.of_cabinet.items():
            if n > phase:
                continue
            called = name, self._cabinets[name].kind
            found = next((x for x in loads if any(fnmatchcase(c, x.racks) for c in called)), None)
            if found is None:
                unknown.append(name)
                continue
            it += found.it_kw
            liquid += found.liquid_kw
            door += found.door_kw
        return PhasePower(round(it, 1), round(liquid, 1), tuple(unknown), round(door, 1))

    def loads(self, phase: int) -> HallLoads | None:
        """What the hall puts on its structure at the end of a phase, with the cables of every
        fabric that are in, and all its devices, which go in with phase 1. Everything that has to
        get in may still roll over the floor.

        Parameters
        ----------
        phase
            The phase, 1 the first.

        Returns
        -------
        HallLoads | None
            The loads and their checks, or None when the hall's file has no ``[structure]``.
        """
        from .hall_results import device_loads

        hall, made = self.hall, self.made
        if hall.structure is None:
            return None
        layout, plan = self.layout(phase), made.design.plan
        raised = None
        if hall.raised_floor:
            under = hall.check_under(plan, layout, self.routes, cabling=self._in(
                made.design.cabling, phase, pulled=False))  # fmt: skip
            raised = under.raised if under else hall.check_floor(plan, layout, self.routes)
        every = self._in(self._every, phase, pulled=False) if self._every else None
        gear = [g for g in made.served.gear if self.of_gear[g.name] <= phase] if made.served else ()
        return hall.check_loads(plan, layout, cabling=every, routes=self.routes, raised=raised,
                                racking=made.racking, gear=gear,
                                hung=device_loads(made))  # fmt: skip

    @cached_property
    def routes(self) -> list[EquipmentRoutes]:
        """The ways of ``[equipment]`` through the finished hall, with every door open."""
        return self.hall.equipment_routes(self.made.layout)

    def floor_work(self, phase: int, *, spare_m3_per_h: float = 0.0,
                   open_most: int | None = None) -> FloorWork:  # fmt: skip
        """The order of work on the raised floor for a phase, while the pods of the phases before
        it run (``spaces.raised_floor_work``): the panels to lift for its trays and services, the
        openings to cut for its cabinets and when, and its airflow panels. The stronger panels and
        the bonding grid went in with phase 1, with the rest of the floor.

        Parameters
        ----------
        phase
            The phase, 2 the first: before it nothing is live.
        spare_m3_per_h
            What the cooling units can blow on top of what the live pods get now.
        open_most
            How many panels may be open at once by the rules of the site.

        Returns
        -------
        FloorWork
            The steps, and what is in their way.

        Raises
        ------
        RuleError
            There is no such phase, it is the first, or the hall has nothing under a raised floor.
        """
        from ...spaces.raised_floor_access import Way
        from ...spaces.raised_floor_airflow import check_airflow
        from ...spaces.raised_floor_work import LiveAir, floor_work
        from .underfloor import FRONT_MM

        under, want = self.made.under, self.hall.underfloor
        if self._checked(phase) == 1:
            raise RuleError("Phase 1 has no live floor to work on: the whole floor is laid then.")
        if under is None or want is None:
            raise RuleError("The hall's file has no [underfloor], so later phases lift no panels.")
        racks = {r.rack.name: r.box_mm for r in self.made.layout.racks}
        air = under.airflow
        blows = {t: min((self.of_cabinet.get(r, 1) for r in a.racks), default=1)
                 for a in (air.aisles if air else ()) for t in a.panels}  # fmt: skip
        of_hole = {c: self.of_cabinet.get(min(racks, key=lambda r: _apart(racks[r], c)), 1)
                   for c in under.cutouts} if racks else {}  # fmt: skip

        def floor(last: int) -> RaisedFloor:
            """The floor at the end of a phase."""
            whole = under.floor
            return replace(whole, changed={t: s for t, s in whole.changed.items()
                                           if blows.get(t, 1) <= last},
                           cutouts=tuple(c for c in whole.cutouts
                                         if of_hole.get(c, 1) <= last))  # fmt: skip

        live = None
        if air:
            kinds = {n: c.kind for n, c in self._cabinets.items()}
            heat = {n: next((kw for who, kw in want.heat_kw.items()
                             if fnmatchcase(n, who) or fnmatchcase(kinds.get(n, n), who)), 0.0)
                    for n in racks if self.of_cabinet.get(n, 1) < phase}  # fmt: skip
            now = check_airflow(floor(phase - 1), self.layout(phase - 1), heat,
                                pressure_pa=want.pressure_pa, rise_c=want.rise_c,
                                front_mm=FRONT_MM)  # fmt: skip
            if any(a.need_m3_per_h for a in now.aisles):
                live = LiveAir.of(now, spare_m3_per_h=spare_m3_per_h)
        laid = {**self.of_tray, **self.of_service}
        runs = [w for w in (*under.trays, *under.services)
                if laid.get(w.name.partition(", tray tier ")[0], 1) == phase]  # fmt: skip
        widest = max(self.routes, key=lambda r: (r.load.width_mm, r.load.length_mm), default=None)
        ways = {}
        if widest:
            stopped = {x.rack for x in widest.cut_off}
            ways = {n: Way(widest.to_rack(n).points, box) for n, box in racks.items()
                    if self.of_cabinet.get(n, 1) == phase and n not in stopped}  # fmt: skip
        return floor_work(floor(phase - 1), floor(phase), runs=runs, ways=ways,
                          load=widest.load if widest else None, air=live, open_most=open_most,
                          standing={n: box for n, box in racks.items()
                                    if self.of_cabinet.get(n, 1) < phase})  # fmt: skip

    def _ways(self, phase: int) -> tuple[list[WayIn], list[Problem]]:
        """How equipment gets to a phase's cabinets while it is built, and what closes it off."""
        whole, made, wrong = self.made.layout, [], []
        new = {name for name, n in self.of_cabinet.items() if n == phase}
        shut = {name for name, n in self.of_door.items() if n > phase}
        there = self._while_built(self._open(whole, phase), phase)
        standing = [r for r in whole.racks if self.of_cabinet.get(r.rack.name, 1) <= phase]
        ends: dict[str, list[str]] = defaultdict(list)
        for r in whole.racks:
            if r.rack.name in new:
                ends[r.group.name if r.group else r.rack.name].append(r.rack.name)
        reach = Spacing.of(self.rules).corridor_mm[1]
        for before in self.routes:
            load, routes = before.load, before
            doors = [d for d in before.doors if d not in shut]
            if before.doors and not doors:
                later = min(before.doors, key=lambda d: self.of_door.get(d, 1))
                wrong.append(self._wrong(
                    phase, "door", f"{load.name} has no door to come in by: {later} opens in "
                    f"phase {self.of_door[later]}.", later))  # fmt: skip
                made.append(WayIn(load.name, None, ()))
                continue
            if shut or self.phases[phase - 1].partition:
                routes = equipment_routes(there, load, doors) if doors else before
            stopped = {x.rack for x in before.cut_off}
            now = {x.rack for x in routes.cut_off}
            why: dict[tuple[str, Point | None], list[str]] = defaultdict(list)
            for x in routes.cut_off if now - stopped else ():
                if x.rack in new and x.rack not in stopped:
                    why[x.why, x.at].append(x.rack)
            for (says, at), racks in why.items():
                where = f", at {fmt(at[0], 'x_mm', False)}, {fmt(at[1], 'y_mm')}" if at else ""
                more = f" and {len(racks) - 1:,} more cabinets" if len(racks) > 1 else ""
                wrong.append(self._wrong(phase, "way-in", f"{load.name} can't get to {racks[0]}"
                                         f"{more}: {says}{where}.", *racks))  # fmt: skip
            found: list[Route] = []
            for names in ends.values():  # both ends of a row, to go the length of its aisle
                got = [routes.to_rack(n) for n in dict.fromkeys((names[0], names[-1]))
                       if n not in now]  # fmt: skip
                if got:
                    found.append(max(got, key=lambda r: r.length_mm))
            past: set[int] = set()
            for way in found:
                past |= self._beside(way, standing, reach)
            live = tuple(p for p in sorted(past) if self.of_pod[p] < phase)
            made.append(WayIn(load.name, max(found, key=lambda r: r.length_mm, default=None), live))
        return made, wrong

    def _beside(self, route: Route, racks: Sequence[PlacedRack], reach_mm: float) -> set[int]:
        """The pods with a cabinet beside a route, with nothing between them."""
        out = set()
        for p, q in zip(route.points, route.points[1:], strict=False):
            h = 0 if abs(p[0] - q[0]) >= abs(p[1] - q[1]) else 1  # the way it goes
            lo, hi = sorted((p[h], q[h]))
            for side in (-1, 1):
                near = []
                for r in racks:
                    b = r.box_mm
                    off = side * ((b[1 - h] if side > 0 else b[3 - h]) - p[1 - h])
                    a, z = max(b[h], lo), min(b[h + 2], hi)
                    if 0 <= off <= reach_mm and a < z:
                        near.append((off, a, z, r.rack.name))
                hidden: list[tuple[float, float]] = []
                for _, a, z, name in sorted(near):
                    if _open_part(a, z, hidden):
                        hidden.append((a, z))
                        if pod := self._cabinets[name].pod:
                            out.add(pod)
        return out

    def _lacks(self, phase: int) -> list[Problem]:
        """The MDAs and the ways out a phase needs that open later, and a partition where it can't
        stand."""
        out = []
        need: dict[str, int] = defaultdict(int)
        if self._every:
            for x in self._every.runs:
                r = self._every.routes[x.route]
                if self.of_route(r) == phase:
                    for c in (self._cabinets[r.a], self._cabinets[r.b]):
                        if not c.pod and self.of_mda[_letter(c)] > phase:
                            need[_letter(c)] += x.quantity
        for mda, n in sorted(need.items()):
            out.append(self._wrong(phase, "mda", f"{n:,} of its cables run to MDA {mda}, which "
                                   f"opens in phase {self.of_mda[mda]}.", mda))  # fmt: skip
        for k in self.partitions(phase):
            box = bounding_box(k.outline)
            on = [r.rack.name for r in self.made.layout.racks
                  if self.of_cabinet.get(r.rack.name, 1) <= phase
                  and boxes_overlap(box, r.box_mm)]  # fmt: skip
            if on:
                out.append(self._wrong(phase, "partition", f"{k.name} stands where {on[0]} does.",
                                       k.name, on[0]))  # fmt: skip
        shut = [d for d, n in sorted(self.of_door.items(), key=lambda e: e[1]) if n > phase]
        if shut or self.phases[phase - 1].partition:
            out += self._way_out(phase, shut)
        return out

    def _way_out(self, phase: int, shut: Sequence[str]) -> list[Problem]:
        """Whether everyone gets out while a phase is built, within the rules' longest walks."""
        whole = self.made.layout
        now = self._while_built(self.layout(phase), phase)
        out: list[Problem] = []
        limits = [x for x in self.rules.limits if x.measure == "walk_m"]

        def wrong(layout: Layout) -> str:
            from .walks import walks

            for x in limits:
                try:
                    v = _take(x, layout)
                except RuleError as e:
                    return str(e).partition(": ")[2]
                if x.at_most is not None and not x.met(v):
                    return (f"{x.name} is {fmt(v, 'walk_m', places=1)}, over "
                            f"{fmt(x.at_most, 'walk_m')}")  # fmt: skip
            if not limits:
                try:
                    cut = walks(layout).cut_off
                except RuleError as e:
                    return str(e)
                if cut:
                    return f"no walk reaches the front of {cut[0]}"
            return ""

        says = wrong(now)
        if not says:
            return out
        doors = [k for k in whole.floor.keepouts if k.kind == "door"]
        for name in shut:  # the first door that would do by itself
            more = [k for k in doors if k.name == name]
            tried = replace(now, floor=replace(now.floor, keepouts=[*now.floor.keepouts, *more]))
            if not wrong(tried):
                return [self._wrong(phase, "exit", f"{says.rstrip('.')}: it needs {name}, which "
                                    f"opens in phase {self.of_door[name]}.", name)]  # fmt: skip
        later = f", and {' and '.join(shut)} {'opens' if len(shut) == 1 else 'open'} later"
        return [self._wrong(phase, "exit", f"{says.rstrip('.')}{later if shut else ''}.", *shut)]

    def _wrong(self, phase: int, kind: str, says: str, *refs: str) -> Problem:
        return Problem(kind, f"Phase {phase}: {says}", refs)

    @cached_property
    def ends(self) -> tuple[PhaseEnd, ...]:
        """How the hall stands at the end of each phase."""
        from ...routing.density_report import limit_share

        out: list[PhaseEnd] = []
        new = [0] * (len(self.phases) + 1)
        if self._every:
            for x in self._every.runs:
                new[self.of_route(self._every.routes[x.route])] += x.quantity
        for n, p in enumerate(self.phases, 1):
            fills = [f for f in self.cabling(n).fills() if f.cables]
            ways, closed = self._ways(n)
            now = [i for i in self.of_cabinet.values() if i <= n]
            out.append(PhaseEnd(
                n, p.name, p.date,
                tuple(sorted(i for i, at in self.of_pod.items() if at <= n)),
                tuple(sorted(i for i, at in self.of_pod.items() if at == n)),
                len(now), now.count(n), sum(new[: n + 1]), new[n],
                max(fills, key=lambda f: (limit_share(f), f.fill_pct), default=None),
                tuple(t for t, at in self.of_tray.items() if at == n),
                self.power(n), self.loads(n), tuple(ways), (*self._lacks(n), *closed),
                tuple(k for k, at in self.of_service.items() if at == n),
                tuple(k for k, at in self.of_gear.items() if at == n),
            ))  # fmt: skip
        return tuple(out)

    @property
    def problems(self) -> tuple[Problem, ...]:
        """What stands in the way of every phase, in order."""
        return tuple(p for end in self.ends for p in end.problems)


def _letter(c: PodCabinet) -> str:
    """The letter of the MDA a cabinet is in."""
    return c.name.split("-")[1]


def _apart(a: Box, b: Box) -> float:
    """How far apart two boxes are, squared; 0 where they meet."""
    return sum(max(0.0, a[k] - b[k + 2], b[k] - a[k + 2]) ** 2 for k in (0, 1))


def _open_part(a: float, z: float, hidden: Iterable[tuple[float, float]]) -> bool:
    """Whether some of a span isn't behind the others."""
    for lo, hi in sorted(hidden):
        if lo - a > 1:
            return True
        a = max(a, hi)
    return z - a > 1


def buildout(hall: HallFile, made: Finished, rules: RuleSet | None = None) -> Buildout:
    """How a layout of a hall fills, phase by phase.

    Parameters
    ----------
    hall
        The hall, with its ``[buildout]``.
    made
        The layout, from ``hall_results.finish``.
    rules
        The rules, when they were read already.

    Returns
    -------
    Buildout
        The phases, with what each takes and how it leaves the hall.

    Raises
    ------
    RuleError
        The hall's file has no phases; a pod of the layout is in none; or a phase lists a pod, an
        MDA or a door that the layout doesn't have. The message names every one.
    """
    if hall.buildout is None:
        raise RuleError("The hall's file has no [buildout], so it opens all at once.")
    phases, plan = hall.buildout.phase, made.design.plan
    pods = [p.number for p in plan.pods]
    mdas = [m.letter for m in plan.mdas]
    doors = [k.name for k in made.layout.floor.keepouts if k.kind == "door"]
    of_pod = {p: n for n, x in enumerate(phases, 1) for p in x.pods}
    wrong = [f"phase {n} lists pod {p}, and the layout has {len(pods)} pods."
             for p, n in of_pod.items() if p not in pods]  # fmt: skip
    blocks = sorted({p.block for p in plan.pods if p.block})
    for n, x in enumerate(phases, 1):
        for name in x.blocks:
            mine = [p.number for p in plan.pods if p.block == name]
            if not mine:
                wrong.append(f"phase {n} opens block {name}, and the layout's are: "
                             f"{', '.join(blocks) or 'none'}.")  # fmt: skip
            for p in mine:  # a pod listed by its number stays in that phase
                of_pod.setdefault(p, n)
    left = [p for p in pods if p not in of_pod]
    if rest := next((n for n, x in enumerate(phases, 1) if x.rest), 0):
        of_pod |= dict.fromkeys(left, rest)
        if not left:
            wrong.append(f"phase {rest} has the rest of the pods, and none are left.")
    else:
        wrong += [f"pod {p} is in no phase." for p in left]
    of_mda = {m: n for n, x in enumerate(phases, 1) for m in x.mdas}
    of_door = {d: n for n, x in enumerate(phases, 1) for d in x.doors}
    for what, listed, there in (("MDA", of_mda, mdas), ("door", of_door, doors)):
        said = ", ".join(there) or "none"
        wrong += [f"phase {n} opens {what} {k}, and the layout's are: {said}."
                  for k, n in listed.items() if k not in there]  # fmt: skip
    if wrong:
        raise RuleError("\n".join(f"buildout: {w}" for w in wrong))
    of_mda = {m: of_mda.get(m, 1) for m in mdas}
    cabinets = {c.name: c for c in plan.cabinets()}
    # a place kept for a cooling unit has no cabinet once the unit stands there
    empty = KEPT if hall.power else ""
    of_cabinet = {k: of_pod[c.pod] if c.pod else of_mda[_letter(c)] for k, c in cabinets.items()
                  if c.kind != empty}  # fmt: skip
    return Buildout(hall, made, rules or hall.ruleset(), phases, of_pod, of_mda,
                    {d: of_door.get(d, 1) for d in doors}, of_cabinet, cabinets)  # fmt: skip
