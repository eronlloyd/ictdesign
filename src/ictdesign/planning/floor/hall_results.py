"""What a hall plan's search found, as plain data and as a drawing (#994).

``results`` gives each layout with what its rules measure, the most pods the room could hold, and
notes on the best layout: cables too short for their run or with no stock lengths, what the trunks
of its MDAs share, what closing its aisles takes, where its reserved areas are, how far each load of
equipment goes, what its cabinets draw, and what it puts on the structure. ``plan`` draws a
layout with how full its trays are.
``ictutils hall-plan`` and the MCP server's ``hall_plan`` tool say the same, from here.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> request = hall.request()
>>> found = search(**request, target_value=8)
>>> said = results(hall, request["rules"], found)
>>> said["layouts"][0]["goals"]["pods"], said["most_pods_possible"], len(said["notes"])
(8, 9, 4)
"""

from __future__ import annotations

from collections import Counter
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from itertools import groupby
from typing import TYPE_CHECKING, Any

from ...data import by_slug
from ...draw import Group, Layer, Meta, Rect, Text, text_width
from ...geometry.plan import bounding_box
from ...pathways.raceways import check as check_raceways
from ...pathways.tray_supports import check as check_tray_supports
from ...precision import fmt
from ...spaces.building_joints import sure_joints
from ...spaces.containment import closures, open_rows
from ...spaces.floor import floor_plan
from ...spaces.raised_floor import load_text
from ...spaces.structural import StructuralError
from ...supports.racking import tube
from ..power_cooling import GEAR_COLORS, TAGS
from ..structural_loads import add_loads
from .areas import RESERVED, add_grid
from .assumptions import Register, assumptions
from .block_totals import block_totals
from .block_totals import said as blocks_said
from .cable_bom import CableBill, cable_bill
from .cameras import add_cameras
from .columns import assumed_note, column_sizes, sizes_note
from .corridors import add_corridors, check_fronts
from .device_power import device_power, power_problems
from .diverse_paths import diverse_paths, second_tray
from .door_sheet import add_doors
from .door_sheet import boxes as door_boxes
from .door_sheet import notes as security_notes
from .door_sheet import said as security_said
from .doors import door_ways, pod_walks
from .equipment import add_route
from .fabrics import add_fabrics, compare
from .hall_joints import Crossing, check_building_joints, crossings, joints_said
from .hall_parts import hung
from .hall_services import KEPT
from .hall_wifi import add_access_points
from .handoff import advice
from .hang import drop_loads
from .lights import add_lights
from .mixed import MixedRacks, check_blocks
from .mv_sources import add_sources
from .open_floor import floor_left_m2
from .overhead import check_overhead, clear_heights, over_floor
from .phases import buildout
from .pod_cables import add_fills, cabling, through_openings, with_ways_in
from .power_sheet import notes as power_notes
from .power_sheet import said as power_said
from .raised import add_raised
from .rows import Spacing
from .rules import CODE_WINS, RuleError
from .structure import notes as load_notes
from .structure import said as loads_said
from .underfloor import add_underfloor
from .underfloor import notes as under_notes
from .underfloor import said as under_said
from .walks import Walk, add_walk, walks
from .way_sheet import notes as way_notes
from .way_sheet import said as way_said

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from ...draw import Drawing
    from ...problems import Problem
    from ...spaces.floor import Layout
    from ...supports.makers_grids import GridCheck
    from ...supports.makers_grids import Hung as HungLoad
    from ..power_cooling import Gear
    from ..structural_loads import HallLoads
    from .cameras import CameraPlan
    from .device_power import PoweredRack
    from .diverse_paths import SharedPaths
    from .door_security import SecuredHall
    from .equipment import EquipmentRoutes
    from .hall_file import HallFile
    from .hall_services import Served
    from .hall_wifi import WirelessPlan
    from .lights import LightPlan
    from .phases import Buildout, PhaseEnd
    from .pod_cables import PodCabling
    from .pods import PodPlan
    from .racking import RackingFit
    from .raised import RaisedHall
    from .rules import RuleSet
    from .search import Design, Found
    from .underfloor import UnderfloorHall
    from .way_in import HallWays

__all__ = [
    "Finished",
    "bill",
    "crossed",
    "device_loads",
    "device_plans",
    "every_cable",
    "finish",
    "loads_of",
    "loads_plan",
    "plan",
    "problems",
    "results",
]

ROUTE_COLORS = ("#7c3aed", "#0f766e", "#be185d", "#4d7c0f")


@dataclass(frozen=True, slots=True)
class Finished:
    """A ``design`` as it is to be built: its ``layout`` with the aisles closed and the racking up,
    and the areas near a door in place, as the hall's file asks. ``racking`` is None when it asks
    for none or, with the reason in ``why``, when none works. ``problems`` are what is wrong with
    its reserved areas. ``cameras``, ``wireless`` and ``lights`` are None when it asks
    for none, and on every layout but the best, the only one they are worked out for. So are
    ``raised``, the raised floor to lay, ``under``, what runs under it, and ``buildout``, the phases
    it opens in. ``served`` has the power, cooling and services over the rows, None when it asks for
    none; only on the best are they ``joined`` to its cabinets. ``secured`` says of the best how its
    doors are secured, None when the file doesn't, and ``ways`` how equipment gets to the hall from
    the dock, None when the file has no ``[way_in]``."""

    design: Design
    layout: Layout
    racking: RackingFit | None = None
    why: str = ""
    problems: tuple[Problem, ...] = ()
    cameras: CameraPlan | None = None
    wireless: WirelessPlan | None = None
    lights: LightPlan | None = None
    raised: RaisedHall | None = None
    under: UnderfloorHall | None = None
    buildout: Buildout | None = None
    served: Served | None = None
    joined: bool = False
    secured: SecuredHall | None = None
    ways: HallWays | None = None


def finish(hall: HallFile, designs: Iterable[Design], rules: RuleSet | None = None, *,
           joins: bool = True) -> list[Finished]:  # fmt: skip
    """Each layout with its aisles closed, its racking up and every reserved area in its place.
    ``results`` and ``plan`` take them, so that the steel is sized once. Layouts that the rules
    can't tell apart are put in the order of their racking (``RackingFit.order``): the fewest posts
    first, then the least steel.

    Parameters
    ----------
    hall
        The hall they were found for.
    designs
        The search's ``designs``.
    rules
        The rules, when they were read already.
    joins
        Join the services over the rows to each cabinet of the best layout, with a hose, a whip or
        a bundle of cables. That takes a second for every ten cabinets.

    Returns
    -------
    list[Finished]
        One for each design, best first.
    """

    def by_racking(m: Finished) -> tuple[float, ...]:
        return (0, *m.racking.order()) if m.racking else (1,)

    if hall.area and rules is None:
        rules = hall.ruleset()
    out = []
    for d in designs:
        served = hall.serve(d.plan, d.layout, d.cabling, rules=rules)
        layout, fit, why = hall.close(served.layout if served else d.layout), None, ""
        try:
            fit = hall.rack_up(d.plan, layout)
        except RuleError as e:
            why = str(e)
        # The areas go in last, so that none takes the place of a post.
        layout, wrong = hall.place_areas(fit.layout if fit else layout, rules)
        out.append(Finished(d, layout, fit, why, tuple(wrong), served=served))
    if hall.racking:
        alike = groupby(out, key=lambda m: (tuple(m.design.goals.values()), m.design.left_out))
        out = [m for _, tied in alike for m in sorted(tied, key=by_racking)]
    best = [_with_devices(hall, _hung_closer(m)) for m in out[:1]]
    if joins:
        best = [_joined(m, m.served) if m.served else m for m in best]
    best = [_with_floor(hall, m) for m in best]
    if hall.security:
        best = [replace(m, secured=hall.secure(m.layout, m.cameras)) for m in best]
    if hall.buildout:
        best = [replace(m, buildout=buildout(hall, m, rules)) for m in best]
    if hall.way_in:
        best = [replace(m, ways=hall.ways_in(m.layout, m.buildout.of_door if m.buildout else None))
                for m in best]  # fmt: skip
    return best + out[1:]


def _hung_closer(made: Finished) -> Finished:
    """A layout with more hangers where what its rows carry is too much for the usual ones."""
    if not made.served:
        return made
    served, layout = made.served.hang(made.layout)
    return replace(made, served=served, layout=layout)


def _joined(made: Finished, served: Served) -> Finished:
    """A layout with its services joined to each cabinet, and its cables as long as that takes."""
    layout = served.connect(made.layout, made.design.cabling)
    cabling = through_openings(made.design.cabling, layout)
    return replace(made, design=replace(made.design, cabling=cabling), layout=layout, joined=True)


def _with_floor(hall: HallFile, made: Finished,
                routes: Sequence[EquipmentRoutes] | None = None) -> Finished:  # fmt: skip
    """A layout with its raised floor and what runs under it, if the hall has them and they aren't
    worked out yet."""
    if made.raised or not hall.raised_floor:
        return made
    plan, cabling = made.design.plan, made.design.cabling
    if under := hall.check_under(plan, made.layout, routes, cabling=cabling):
        return replace(made, raised=under.raised, under=under)
    return replace(made, raised=hall.check_floor(plan, made.layout, routes))


def _with_devices(hall: HallFile, made: Finished) -> Finished:
    """A layout with its lights first, since they need even spacing; then its cameras, which need a
    clear view; then its access points."""
    lit = hall.light(made.layout)
    layout = lit.layout if lit else made.layout
    seen = hall.watch(layout, lit)
    layout = seen.layout if seen else layout
    air = hall.cover(layout)
    layout = air.layout if air else layout
    return replace(made, layout=layout, cameras=seen, wireless=air, lights=lit)


def results(hall: HallFile, rules: RuleSet, found: Found,
            finished: Sequence[Finished] | None = None) -> dict[str, Any]:  # fmt: skip
    """What a search found, as plain data.

    Parameters
    ----------
    hall
        The hall it was asked for.
    rules
        The rules it was judged by.
    found
        What ``planning.floor.search`` returned.
    finished
        What ``finish`` made of its designs, when it was called already.

    Returns
    -------
    dict
        ``hall``, the fingerprints of its ``rules`` and ``search``, ``most_pods_possible``, the
        ``layouts`` best first (what each goal and limit measures, by its id), ``plans_broken`` (how
        many plans broke each limit) and ``notes`` on the best layout. When the hall's file asks for
        racking, each layout has its ``racking``: the ``frame``, the ``post`` and ``beam`` tubes,
        the number of ``posts``, the ``steel_kg``, the ``heaviest_post_kg`` and the supports still
        ``hung``. When it asks for cameras, the best has its ``cameras``: how many are at
        ``doors`` and over the ``floor``, the share of the open floor they cover
        (``covered_pct``), and where each one hangs and looks (``places``), with the least light
        on a face it has to see (``face_lux``) when the file gives the camera's ``color_lux``.
        ``wireless`` says the same of its access points, with each one's ``channel``, and ``lights``
        how many there are, what they draw and how bright each aisle and corridor is (``lanes``).
        When their cables have racks to go to, ``device_power`` says what each ``rack`` gives the
        ``devices`` on it over them, by the type of its ports (``pse``): what a switch keeps for
        them (``reserved_w``) and what it sends (``sent_w``).
        When the hall has fabrics, ``scenarios`` compares them on the best layout: each
        ``scenario`` with its ``fabrics``, how many ``cables``, the ``tray`` nearest its limit with
        its ``tray_tier``, ``fill_pct`` and ``limit_pct``, whether every tray ``keeps`` its limit,
        and the fabric that ``adds_most`` to that tray. When it has cables, ``bill`` is the best
        layout's bill of materials for every fabric (``bill``), with one line for all the cables of
        an assembly that have no stock length. When the file says what its doors are for, ``doors``
        has each ``door`` of the best layout with its ``use``, its ``access``, what it
        ``opens_onto`` and how far it stands off the corridor's middle (``off_mm``), and ``walks``
        the longest walk to a way out, with every door (``out_m``) and with each one ``blocked``,
        and the walk from the check-in door ``to_pods``, the ``longest_m`` and the ``mean_m``.
        ``check_in`` lists the doors that were tried for it, best first, when that was left open.
        When the file says how the doors are secured, ``security`` has what is at each, what a
        controller needs and what is wrong (``door_sheet.said``).
        When it has a raised floor, ``raised_floor`` says of the best layout: how many tiles take
        each of its ``panels``, the ``stronger`` panel of each tile that needs one, the tiles that
        need ``support``, the ``pedestals`` and what the heaviest puts on the slab, and whether it
        is ``ok``. When it has something under that floor, ``underfloor`` says what
        (``underfloor.said``). When it says what carries it, ``structure`` has the structural loads
        of the best layout and their checks (``structure.said``). When it asks for a ceiling,
        ``ceilings`` are the makers' grids that hold the best layout's trays: each ``system``, its
        hangers ``along_ft`` and ``across_ft`` apart, how many ``hangers``, and the ``used_pct`` of
        its rating. When its columns are assumed, ``columns`` is where each one stands in the best
        layout, by its center.
        When their file names the ``framing`` too, ``column_sizes`` has the first sizes: the load
        on the busiest column and the column that carries it, and the depths of the girders and of
        the members between them.
        When it has two MDAs or more, ``paths`` says what the trunks of each two share in the best
        layout: the MDAs ``a`` and ``b``, the ``gap_m`` between them, whether they are ``diverse``,
        the ``corridors`` and the ``shared_tray_m``, and the pods that losing one tray or fitting
        ``cut_off`` from both. When it opens in phases, ``phases`` says how the best layout stands
        at the end of each: ``pods``, ``cabinets`` and ``cables`` with the ``new_`` ones among them,
        the ``tray`` nearest its limit, the ``cables_to_buy``, the power and the heat when the file
        gives loads, the ``average_kn_m2`` on the floor when it has a structure, the ``ways`` in
        and the ``problems``. ``overhead`` is the ``row`` of the best layout with the least room
        over its cabinets, ``clear_mm``, and what is ``lowest`` there (``planning.floor.overhead``).
        When the file has a ``[power]`` or a ``[[service]]``, ``power`` says what the best layout
        draws, how it is cooled and what runs over its rows (``power_sheet.said``).
        When the hall mixes kinds of block, ``blocks`` adds up each kind in the best layout: its
        ``pods`` and ``cabinets`` and, as far as the file gives them, its power, heat, coolant and
        weight (``block_totals.BlockTotals``), and each layout's ``pods`` has how many it has of
        each.
        When the building has an expansion joint in the hall, or may have, ``joints`` has each one
        and what crosses it (``hall_joints.joints_said``).
        When the file has a ``[way_in]``, ``way_in`` says how each load gets to the best layout's
        hall from the dock (``way_sheet.said``), with how far it then goes to the last cabinet
        (``to_the_last_cabinet_m``) when the hall's own route starts at that door.
        When the file says who confirmed a value, ``assumptions`` counts the values the best layout
        uses that are still ``assumed`` and those ``confirmed``, and lists what ``changed`` since:
        each ``what`` with its ``value``, what it ``was``, and ``by`` whom and ``on`` which day.
        ``planning.floor.assumptions`` lists them all. When the hall's file extends another,
        ``hall_files`` names both.

    Raises
    ------
    RuleError
        The file says that somebody confirmed something the plan doesn't use.
    """
    made = finish(hall, found.designs, rules) if finished is None else finished
    notes: list[str] = []
    ceilings: list[GridCheck] = []
    billed = None
    doors: dict[str, Any] = {}
    floor: dict[str, Any] = {}
    overhead: dict[str, Any] = {}
    paths: tuple[SharedPaths, ...] = ()
    if hall.room.assumed:
        notes.append("the room is made up: give a building model (ifc) before relying on it.")
    columns: dict[str, Any] = {}
    if hall.room.column_grid:
        room = made[0].layout if made else hall.layout()
        notes.append(assumed_note(room))
        columns = {"columns": [
            {"name": k.name, "x_mm": (a + c) / 2, "y_mm": (b + e) / 2, "size_mm": c - a}
            for k in room.floor.keepouts if k.kind == "column"
            for a, b, c, e in [bounding_box(k.outline)]]}  # fmt: skip
        framed, said = _framed(hall, room)
        columns |= framed
        notes += said
    if found.crowded and found.designs:
        notes.append(found.crowded + " The layouts listed keep the limit.")
    if found.designs:
        best = made[0].design
        closed = made[0].layout
        billed = bill(hall, best) if hall.cables() else None
        notes += _too_short(best.cabling, hall.stock_lengths())
        notes += billed.notes() if billed else []
        paths = diverse_paths(best.cabling)
        limited = any(r.measure == "shared_tray_m" for r in rules.limits)
        notes += [_apart(x, limited=limited) for x in paths]
        notes += _second(best.cabling)
        notes += _closed(hall, rules, closed)
        notes += _racked(made)
        notes += _distribution(best.plan)
        notes += _areas(hall, closed, made[0].problems)
        notes += _first(check_raceways(closed)) + _first(check_tray_supports(closed))
        notes += _first(check_fronts(closed))
        overhead, said = _overhead(closed)
        notes += said
        if hall.ceiling:
            devices = device_loads(made[0])
            ceilings = hall.ceilings(closed, devices)
            notes += _ceiling(ceilings, "the trays and devices" if devices else "the trays")
        notes += advice(rules, made[0])
        built = made[0].buildout
        routes = built.routes if built else hall.equipment_routes(closed)
        notes += _moved(hall, routes)
        if closed.floor.joints:
            floor["joints"], said = _joints(hall, made[0], routes)
            notes += said
        if ways := made[0].ways:
            notes += way_notes(ways) + _onto_the_floor(hall)
            floor["way_in"] = _with_hall(way_said(ways), routes)
        floored = _with_floor(hall, made[0], routes)
        if up := floored.raised:
            notes += _raised(up)
            floor["raised_floor"] = _floor(up)
        if under := floored.under:
            notes += under_notes(under) + _first(under.problems)
            floor["underfloor"] = under_said(under)
        loads = loads_of(hall, made[0], routes, up)
        if hall.structure and loads:
            notes += load_notes(loads)
            floor["structure"] = loads_said(hall.structure, loads)
        if served := made[0].served:
            floor["power"] = power_said(served, closed)
            notes += power_notes(served) + _kept(hall, rules)
            notes += _first(served.check(closed, best.cabling, joins=made[0].joined))
        if totals := block_totals(best.plan, made[0].served, loads):
            floor["blocks"] = blocks_said(totals)
            notes += [p.message for p in check_blocks(best.plan)]
        doors, said = _doors(hall, rules, closed, best.layout)
        notes += said
        if found_doors := made[0].secured:
            doors["security"] = security_said(found_doors)
            notes += security_notes(found_doors)
        notes += _hung(made[0])
        powered = device_power(made[0].cameras, made[0].wireless)
        notes += _powered(powered)
        if powered:
            floor["device_power"] = [
                {"rack": r.rack, "pse": r.pse, "devices": [p.port.name for p in r.ports],
                 "reserved_w": r.reserved_w, "sent_w": r.sent_w} for r in powered]  # fmt: skip
        if hall.confirmed:
            listed = assumptions(hall, made[0], rules)
            floor["assumptions"] = _agreed(listed)
            notes += [f"{v.name} is {v.said} now: it was {v.was_said} when {v.by} confirmed it on "
                      f"{v.on}, so it counts as assumed again." for v in listed.assumed
                      if v.by]  # fmt: skip
        if built:
            floor["phases"] = [_phase(built, end) for end in built.ends]
            notes += [p.message for p in built.problems]
            notes += _floor_work(built) if made[0].under else []
    notes.append(CODE_WINS)
    return {"hall": hall.name,
            **({"hall_files": list(hall.files)} if len(hall.files) > 1 else {}),
            "rules": rules.digest, "search": found.digest,
            "most_pods_possible": None if hall.template else found.at_most,
            "layouts": [{"layout": n, "goals": dict(d.goals), "limits": dict(d.limits),
                         "left_out": d.left_out, "start": d.start,
                         **({"pods": _of_each(d.plan)} if hall.block else {}),
                         **({"racking": _racking(m)} if hall.racking else {}),
                         **({"cameras": _cameras(m.cameras)} if m.cameras else {}),
                         **({"wireless": _wireless(m.wireless)} if m.wireless else {}),
                         **({"lights": _lights(m.lights)} if m.lights else {})}
                        for n, m in enumerate(made, 1) for d in [m.design]],
            **({"ceilings": [_grid(c) for c in ceilings]} if hall.ceiling else {}),
            **_scenarios(hall, rules, made), **floor,
            **({"overhead": overhead} if overhead else {}),
            **({"paths": [_shared(x) for x in paths]} if paths else {}),
            **({"bill": [asdict(x) for x in billed.summary()]} if billed else {}),
            **doors, **columns,
            "plans_broken": dict(found.broken), "notes": notes}  # fmt: skip


def _framed(hall: HallFile, room: Layout) -> tuple[dict[str, Any], list[str]]:
    """First sizes for the assumed columns and the members over them, and what to say of them."""
    want = hall.room.column_grid
    if want is None:
        return {}, []
    try:
        found = column_sizes(room, want, ceiling_mm=hall.room.ceiling_mm,
                             hung_kn_m2=hung_from(hall)[0])  # fmt: skip
    except StructuralError as e:
        return {}, [f"the assumed columns have no first size: {e}"]
    if found is None:
        return {}, []
    said = {"framing": want.framing, "girder_depth_mm": found.girder_depth_mm,
            "beam_depth_mm": found.beam_depth_mm}  # fmt: skip
    if found.columns:
        said |= {"tributary_m2": found.tributary_m2, "factored_kn_m2": found.factored_kn_m2,
                 "combination": found.combination, "load_kn": found.load_kn,
                 "column": found.column.label, "capacity_kn": found.column.capacity_kn,
                 "finished_mm": found.finished_mm}  # fmt: skip
    return {"column_sizes": said}, [sizes_note(found, want),
                                    *(n[0].lower() + n[1:] for n in found.notes)]  # fmt: skip


def hung_from(hall: HallFile) -> tuple[float, str]:
    """What may hang from the structure over a hall, in kN/m², and where the value is from: its
    file's ``[structure]``, or the value assumed for every hall.

    Parameters
    ----------
    hall
        The hall.

    Returns
    -------
    tuple[float, str]
        The load and its source, empty when the file gives it.
    """
    if hall.structure and hall.structure.hanging_kn_m2 is not None:
        return hall.structure.hanging_kn_m2, ""
    row = by_slug("structural_loads", "rating")["hanging"]
    return float(row["hanging_kn_m2"]), row["source"]


def problems(hall: HallFile, made: Finished, rules: RuleSet | None = None) -> list[Problem]:
    """Every problem of the best layout, as the checks found it: those that ``results`` says in its
    notes, with the parts each one is about (``refs``).

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        The best design, as ``finish`` made it.
    rules
        The rules it was judged by; the hall's own by default.

    Returns
    -------
    list[Problem]
        The errors first, then what is only worth a look, each once.
    """
    rules = rules or hall.ruleset()
    layout, cabling = made.layout, made.design.cabling
    built, served = made.buildout, made.served
    routes = built.routes if built else hall.equipment_routes(layout)
    floored = _with_floor(hall, made, routes)
    up, under = floored.raised, floored.under
    loads = loads_of(hall, made, routes, up)
    out = [p for x in diverse_paths(cabling) for p in x.problems()]
    out += hall.check_closed(layout, rules) if hall.containment else []
    out += made.racking.problems if made.racking else ()
    out += made.problems
    out += [*check_raceways(layout), *check_tray_supports(layout), *check_fronts(layout)]
    out += check_overhead(layout)
    for r in routes:  # a raised floor is checked panel by panel, not by one rating for all of it
        out += [p for p in r.problems if not (hall.raised_floor and p.kind == "floor")]
    if layout.floor.joints:
        out += check_building_joints(layout, routes, crossed(hall, made, routes))
    out += made.ways.problems if made.ways else ()
    out += up.problems if up else ()
    out += under.problems if under else ()
    out += [p for p in loads.problems if not p.kind.startswith("raised-floor ")] if loads else []
    out += served.check(layout, cabling, joins=made.joined) if served else []
    out += check_blocks(made.design.plan)
    out += hall.check_doors(layout, rules) if hall.doors else []
    out += made.secured.problems if made.secured else ()
    for hangs in (made.cameras, made.wireless, made.lights):
        out += hangs.problems if hangs else ()
    out += power_problems(tuple(device_power(made.cameras, made.wireless)))
    out += built.problems if built else ()
    once = {p.message: p for p in out}.values()
    return sorted(once, key=lambda p: not p.is_error)


def crossed(hall: HallFile, made: Finished, routes: Sequence[EquipmentRoutes] | None = None
            ) -> tuple[Crossing, ...]:  # fmt: skip
    """What goes over the building's expansion joints in a layout (``hall_joints.crossings``): with
    its services, its equipment and, when the file says what its doors are for, its walks.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        A design, as ``finish`` made it.
    routes
        The hall's ``equipment_routes`` in it, when they were found already.

    Returns
    -------
    tuple[Crossing, ...]
        Them; empty when the building has no joint.
    """
    if not sure_joints(made.layout):
        return ()
    if routes is None:
        built = made.buildout
        routes = built.routes if built else hall.equipment_routes(made.layout)
    ways: list[Walk] = []
    if hall.doors:
        with suppress(RuleError):  # the notes say why
            ways = list(pod_walks(made.layout).walks.values())
    return crossings(made.layout, routes, ways)


def _joints(hall: HallFile, made: Finished, routes: Sequence[EquipmentRoutes]
            ) -> tuple[list[dict[str, Any]], list[str]]:  # fmt: skip
    """The building's expansion joints as data, and what to say of them."""
    layout, built = made.layout, made.buildout
    found = crossed(hall, made, routes)
    laid = {**built.of_tray, **built.of_service} if built else None
    notes = []
    for j in sure_joints(layout):
        many = Counter(c.label.lower() for c in found if c.joint == j.name)
        listed = ", ".join(f"{n} × {what}" for what, n in many.items())
        says = fmt(j.movement_mm, "moves_mm")
        if "moves_mm" in j.assumed:
            says += ", which is assumed: the structural engineer gives it"
        notes.append(f"{j.name}, an expansion joint of the building, goes through the hall and "
                     f"moves {says}.{' No row runs over it.' if j.square() else ''} Over it go: "
                     f"{listed or 'nothing'}."
                     )  # fmt: skip
    notes += [f"the aisle between {a} and {b} stays open, as its roof would go over {joint}."
              for a, b, joint in hall.open_at_joints(layout)]  # fmt: skip
    notes += _first(check_building_joints(layout, routes, found))
    return joints_said(layout, found, laid), notes


def _onto_the_floor(hall: HallFile) -> list[str]:
    """What the way in leaves open when the hall has a raised floor."""
    up, want = hall.raised_floor, hall.way_in
    if up is None or want is None or want.step or want.ramp:
        return []
    high = fmt(up.height_mm, "height_mm", commas=False)
    return [
        f"the raised floor is {high} over the slab, and the building model doesn't say how "
        "equipment gets onto it: give a ramp or a step at the hall's door in [way_in], or a step "
        "of 0 if the slab is lower there."
    ]


def _with_hall(said: list[dict[str, Any]], routes: Sequence[EquipmentRoutes]
               ) -> list[dict[str, Any]]:  # fmt: skip
    """Each way in with the hall's own longest route after it, when that starts at its door."""
    longest = {r.load.name: r.longest for r in routes}
    for x in said:
        far, way = longest.get(x["load"]), x["way"]
        if far and x["ok"] and far.door == way["doors"][-1]:
            x["to_the_last_cabinet_m"] = round(way["length_m"] + far.length_m, 2)
    return said


def _agreed(listed: Register) -> dict[str, Any]:
    """How many values are still assumed, and which changed since somebody confirmed them."""
    return {"assumed": len(listed.assumed), "confirmed": len(listed.confirmed),
            "changed": [{"what": v.what, "value": v.value, "was": v.was, "by": v.by, "on": v.on}
                        for v in listed.assumed if v.by]}  # fmt: skip


def plan(hall: HallFile, design: Design, finished: Finished | None = None) -> Drawing:
    """A layout as a floor plan, with how full its trays are, the fabrics in them, its closed
    aisles, its racking, its reserved areas, floor grid and raised floor with what is under it, and
    the longest route of each load of equipment.

    Parameters
    ----------
    hall
        The hall it was found for.
    design
        One of the search's ``designs``.
    finished
        What ``finish`` made of it, when it was called already.

    Returns
    -------
    Drawing
        The plan.
    """
    made = finished or finish(hall, [design])[0]
    closed = made.layout
    d = add_fills(_bare(made), design.cabling)
    add_corridors(d, closed)
    if made.served:
        _add_gear(d, made.served.gear)
        if made.served.sources:
            add_sources(d, made.served.sources)
    if hall.room.column_grid:
        said = assumed_note(closed)
        _under(d, said[0].upper() + said[1:])
    if planned := hall.planned():
        add_fabrics(d, design.cabling, planned.name, order=hall.fabrics())
    made = _with_floor(hall, made)
    if up := made.raised:
        add_raised(d, up)
    if made.under:
        add_underfloor(d, made.under)
    if hall.grid or hall.area or up:
        add_grid(d, closed, hall.floor_grid(closed) if hall.grid or up else None)
    for n, routes in enumerate(hall.equipment_routes(closed)):
        if routes.longest:
            add_route(d, routes.longest, color=ROUTE_COLORS[n % len(ROUTE_COLORS)])
    if hall.doors:
        _add_walks(d, closed)
        if (new := hall.doors.check_in) and not new.among:
            _under(d, f"{new.name} is where we propose the check-in door: its place and its width "
                      "are assumed.")  # fmt: skip
    if made.secured:
        add_doors(d, made.secured)
    if made.lights:
        add_lights(d, made.lights, levels=False)
    if made.cameras:
        add_cameras(d, made.cameras, fans=False,
                    avoid=door_boxes(made.secured) if made.secured else ())  # fmt: skip
    if made.wireless:
        add_access_points(d, made.wireless, signal=False)
    if made.secured:  # its marks are outside the walls
        d.fit(300)
    return d


def _add_gear(d: Drawing, gear: Sequence[Gear]) -> None:
    """The cooling units, power racks, air handlers and rear doors over the trays, by name. The tags
    of the pathways are hidden: several busways over a row have no room for theirs, and keep them
    as titles."""
    d.layers[TAGS] = replace(d.layers.get(TAGS, Layer()), visible=False)
    d.layers.setdefault("gear", Layer(label="Units on the floor"))
    for g in gear:
        x0, y0, x1, y1 = g.box_mm
        color, _ = GEAR_COLORS[g.item.kind]
        if g.item.kind == "rear-door":
            d.add(Group((Rect(x0, y0, x1 - x0, y1 - y0, fill=color, stroke="#ffffff", width=10,
                              layer="gear", title=f"{g.name}: {g.item.name}"),),
                        meta=Meta.of(f"keepout:{g.name}", g.item.kind)))  # fmt: skip
            continue
        says = g.name.removeprefix(f"{g.pod} ")
        wide, deep = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
        size = min(0.8 * wide * 100 / text_width(says, 100), 0.35 * deep)
        d.add(Group((Rect(x0, y0, x1 - x0, y1 - y0, fill=color, stroke="#ffffff", width=20,
                          layer="gear", title=f"{g.name}: {g.item.name}"),
                     Text((x0 + x1) / 2, (y0 + y1) / 2, says, size, color="#ffffff", layer="gear",
                          rotate=90.0 if y1 - y0 > x1 - x0 else 0.0)),
                    meta=Meta.of(f"keepout:{g.name}", g.item.kind)))  # fmt: skip


def _phase(built: Buildout, end: PhaseEnd) -> dict[str, Any]:
    """How the hall stands at the end of a phase, as plain data."""
    f, p = end.fullest, end.power
    return {
        "phase": end.number, "name": end.name, "date": end.date, "pods": list(end.pods),
        "new_pods": list(end.new_pods), "cabinets": end.cabinets,
        "new_cabinets": end.new_cabinets, "cables": end.cables, "new_cables": end.new_cables,
        **({"tray": f.pathway, "tray_tier": f.tier, "fill_pct": f.fill_pct,
            "limit_pct": f.limit_pct} if f else {}),
        "trays_laid": list(end.trays),
        **({"services": list(end.services)} if end.services else {}),
        **({"gear": list(end.gear)} if end.gear else {}),
        "cables_to_buy": [asdict(x) for x in built.bill(end.number).summary()],
        **({"it_kw": p.it_kw, "liquid_kw": p.liquid_kw, "air_kw": p.air_kw,
            "without_load": len(p.unknown)} if p else {}),
        **({"average_kn_m2": end.loads.average_kn_m2, "loads_ok": end.loads.ok}
           if end.loads else {}),
        "ways": [{"load": w.load, "door": w.route.door if w.route else None,
                  "length_m": round(w.route.length_m, 2) if w.route else None,
                  "past_live_pods": list(w.pods)} for w in end.ways],
        "problems": [x.message for x in end.problems],
    }  # fmt: skip


def _under(d: Drawing, said: str) -> None:
    """Words under a plan, on its notes layer."""
    if box := d.bounds():
        size = max((box[2] - box[0]) / 140, 150)
        d.layers.setdefault("notes", Layer(label="Notes"))
        d.add(Text(box[0], box[3] + size * 1.5, said, size, anchor="start", layer="notes"))


def _add_walks(d: Drawing, layout: Layout) -> None:
    """The longest walk out, and the walk from the check-in door to the farthest pod, each on a
    layer of its own that is hidden at first."""
    try:
        add_walk(d, walks(layout).longest, layer="walks/out", label="Longest walk out",
                 visible=False)  # fmt: skip
        pod, far = pod_walks(layout).longest
    except RuleError:  # the notes say why
        return
    add_walk(d, far, color="#1c5aa3", layer="walks/check-in", label="Longest walk from check-in",
             said=f"{pod}: {fmt(far.length_m, 'walk_m', places=1)} from {far.door}",
             visible=False)  # fmt: skip


def device_loads(made: Finished) -> list[HungLoad]:
    """What the cameras, access points and lights of a layout hang from the structure above.

    Parameters
    ----------
    made
        A design, as ``finish`` made it.

    Returns
    -------
    list[supports.makers_grids.Hung]
        A point for each rod and pole (``planning.floor.hang.drop_loads``).
    """
    return drop_loads((h.name, h.body, h.spot) for h in hung(made))


def loads_of(hall: HallFile, made: Finished, routes: Sequence[EquipmentRoutes] | None = None,
             up: RaisedHall | None = None) -> HallLoads | None:  # fmt: skip
    """What a layout puts on the structure, with the cables of every fabric in its trays.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        A design, as ``finish`` made it.
    routes
        The hall's ``equipment_routes`` in it, when they were found already.
    up
        Its raised floor, when it was checked already.

    Returns
    -------
    HallLoads | None
        The loads and their checks, or None when the hall's file has no ``[structure]``.
    """
    if hall.structure is None:
        return None
    return hall.check_loads(made.design.plan, made.layout, routes=routes, raised=up,
                            cabling=every_cable(hall, made.design) if hall.cables() else None,
                            racking=made.racking,
                            gear=made.served.gear if made.served else (),
                            hung=device_loads(made))  # fmt: skip


def loads_plan(hall: HallFile, made: Finished) -> Drawing | None:
    """A layout's structural loads on its plan (``planning.structural_loads.add_loads``).

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        A design, as ``finish`` made it.

    Returns
    -------
    Drawing | None
        The plan, or None when the hall's file has no ``[structure]``.
    """
    found = loads_of(hall, made)
    return add_loads(_bare(made), found) if found else None


def _bare(made: Finished) -> Drawing:
    """The plan without the devices and lights placed on it, which have their own symbols."""
    return floor_plan(without_devices(made).layout, clearances=False, problems=False)


def without_devices(made: Finished) -> Finished:
    """The design without its cameras, access points and lights, for a plan of the rest."""
    placed = {c.name for c in made.cameras.cameras} if made.cameras else set()
    placed |= {p.name for p in made.wireless.points} if made.wireless else set()
    placed |= {e.name for e in made.lights.lights} if made.lights else set()
    layout = made.layout
    floor = replace(layout.floor, keepouts=[k for k in layout.floor.keepouts
                                            if k.name not in placed])  # fmt: skip
    devices = [d for d in layout.devices if d.tag not in placed]
    return replace(made, layout=replace(layout, floor=floor, devices=devices), cameras=None,
                   wireless=None, lights=None)  # fmt: skip


def device_plans(made: Finished) -> dict[str, Drawing]:
    """What the cameras see, how strong the signal is and how bright the floor is, a plan of each.

    Parameters
    ----------
    made
        A design, as ``finish`` made it.

    Returns
    -------
    dict[str, Drawing]
        The plans by name, ``cameras``, ``wireless`` and ``lights``: those its hall's file asks for.
    """
    out: dict[str, Drawing] = {}
    if made.cameras:
        out["cameras"] = add_cameras(_bare(made), made.cameras)
    if made.wireless:
        out["wireless"] = add_access_points(_bare(made), made.wireless)
    if made.lights:
        out["lights"] = add_lights(_bare(made), made.lights)
    return out


def _cameras(plan: CameraPlan) -> dict[str, Any]:
    at_doors = sum(c.job != "floor" for c in plan.cameras)
    return {"doors": at_doors, "floor": len(plan.cameras) - at_doors,
            "covered_pct": plan.covered_pct,
            "places": [{"name": c.name, "for": c.job, "x_mm": c.spot.at[0], "y_mm": c.spot.at[1],
                        "height_mm": c.spot.z_mm, "facing_deg": c.placement.facing_deg,
                        "tilt_deg": c.placement.mount.tilt_deg,
                        **({} if c.lux is None else {"face_lux": c.lux}),
                        **({"rack": c.rack, "cable_m": c.cable_m} if c.rack else {})}
                       for c in plan.cameras]}  # fmt: skip


def _wireless(plan: WirelessPlan) -> dict[str, Any]:
    return {"band": plan.needs.band, "signal_dbm": plan.needs.signal_dbm,
            "covered_pct": plan.covered_pct,
            "places": [{"name": p.name, "x_mm": p.spot.at[0], "y_mm": p.spot.at[1],
                        "height_mm": p.spot.z_mm, "channel": p.channel,
                        **({"rack": p.rack, "cable_m": p.cable_m} if p.rack else {})}
                       for p in plan.points]}  # fmt: skip


def _lights(plan: LightPlan) -> dict[str, Any]:
    return {"type": plan.needs.type, "count": len(plan.lights), "draw_w": plan.draw_w,
            "height_mm": plan.needs.height_mm,
            "lanes": [{"name": e.name, "lights": e.count, "lux": e.lux, "least_lux": e.least_lux,
                       **({} if e.face_lux is None else {"face_lux": e.face_lux})}
                      for e in plan.lanes]}  # fmt: skip


def _overhead(layout: Layout) -> tuple[dict[str, Any], list[str]]:
    """The room over the row that has the least, as data, and what runs into what."""
    over = over_floor(layout)
    least = min((c for c in clear_heights(layout, over) if c.kind == "row"),
                key=lambda c: c.clear_mm)  # fmt: skip
    return ({"row": least.place, "clear_mm": least.clear_mm, "lowest": least.lowest},
            _first(check_overhead(layout, over)))  # fmt: skip


def _hung(made: Finished) -> list[str]:
    """The cameras, access points and lights, and what they can't do."""
    out = []
    if made.cameras:
        said = _cameras(made.cameras)
        out.append(f"{len(made.cameras.cameras)} cameras: {said['doors']} at doors and "
                   f"{said['floor']} over the floor, which cover {made.cameras.covered_pct:g} % "
                   "of it.")  # fmt: skip
    if made.wireless:
        w = made.wireless
        out.append(f"{_count(len(w.points), 'access point')}: {w.covered_pct:g} % of the floor has "
                   f"{w.needs.signal_dbm:g} dBm or more at {w.needs.band}.")  # fmt: skip
    if made.lights:
        e = made.lights
        dim = sum(p.kind == "dim" for p in e.problems)
        out.append(f"{_count(len(e.lights), 'light')} that draw {e.draw_w:g} W; "
                   + (f"{_count(dim, 'level')} under what is asked for." if dim
                      else "every aisle and corridor has its level."))  # fmt: skip
    return out + [p.message for plan in (made.cameras, made.wireless, made.lights) if plan
                  for p in plan.problems]  # fmt: skip


def _powered(racks: Sequence[PoweredRack]) -> list[str]:
    """What the racks give the cameras and access points over their cables, and who gets none."""
    if not racks:
        return []
    most = max(racks, key=lambda r: r.reserved_w)
    count = sum(len(r.ports) for r in racks)
    return [f"{_count(count, 'device')} powered over the cable from "
            f"{_count(len({r.rack for r in racks}), 'rack')}: the switches keep "
            f"{sum(r.reserved_w for r in racks):g} W for them, the most in {most.rack}, "
            f"{most.reserved_w:g} W.",
            *(p.message for p in power_problems(tuple(racks)))]  # fmt: skip


def every_cable(hall: HallFile, design: Design) -> PodCabling:
    """The cables of every fabric in a layout, also those the search left off.

    Parameters
    ----------
    hall
        The hall it was found for.
    design
        One of the search's ``designs``.

    Returns
    -------
    PodCabling
        The cables, each the way it had in the search.
    """
    got = design.cabling
    every = cabling(got.plan, got.layout, hall.cables(), slack_mm=got.slack_mm,
                    standard=got.standard, fill_limit_pct=got.fill_limit_pct)  # fmt: skip
    return with_ways_in(every, got.ways_in) if got.ways_in else every


def bill(hall: HallFile, design: Design) -> CableBill:
    """A layout's bill of materials, for the cables of every fabric.

    Parameters
    ----------
    hall
        The hall it was found for.
    design
        One of the search's ``designs``.

    Returns
    -------
    CableBill
        The bill, by the stock lengths the hall's file gives.
    """
    return cable_bill(every_cable(hall, design), hall.stock_lengths())


def _scenarios(hall: HallFile, rules: RuleSet, made: Sequence[Finished]) -> dict[str, Any]:
    """The hall's scenarios side by side on the best layout."""
    planned = hall.planned()
    if not made or planned is None:
        return {}
    every = compare(every_cable(hall, made[0].design), hall.scenarios(), rules)
    return {"planned_for": planned.name,
            "scenarios": [{"scenario": x.scenario.name, "fabrics": list(x.scenario.fabrics),
                           "cables": x.cables, "tray": x.tray, "tray_tier": x.at.fill.tier,
                           "fill_pct": x.fill_pct, "limit_pct": x.limit_pct, "keeps": x.keeps,
                           "adds_most": x.adds_most} for x in every]}  # fmt: skip


def _count(n: int, one: str) -> str:
    return f"{n:,} {one if n == 1 else one + 's'}"


def _too_short(cabling: PodCabling, stock: Mapping[str, object]) -> list[str]:
    """The assemblies of one length that don't reach where the best layout runs them."""
    need: dict[str, float] = {}
    for x in cabling.loads:
        need[x.assembly] = max(need.get(x.assembly, 0), cabling.routes[x.route].length_mm / 1000)
    return [f"{name} is {a.length_m:g} m long, and its longest run is {need[name]:.1f} m."
            for name, a in cabling.assemblies.items()
            if name not in stock and a.length_m is not None
            and need.get(name, 0) > a.length_m]  # fmt: skip


def _of_each(plan: PodPlan) -> dict[str, int]:
    """How many pods a plan has of each kind of block."""
    have = Counter(p.block for p in plan.pods)
    racks = plan.racks
    return {b.name: have[b.name] for b in racks.block} if isinstance(racks, MixedRacks) else {}


def _closed(hall: HallFile, rules: RuleSet, closed: Layout) -> list[str]:
    """What closing the best layout's aisles takes, and the first thing of each kind in its way."""
    if hall.containment is None:
        return []
    kind = hall.containment.aisle
    aisles, left = closures(closed), len(open_rows(closed, kind))
    blanks = sum(len(c.blanks) for c in aisles)
    notes = [f"{_count(len(aisles), f'{kind} aisle')} closed, "
             f"with {_count(blanks, 'blanking panel')}; "
             f"{_count(left, 'row')} with no {kind} aisle to close."]  # fmt: skip
    notes += [f"the {kind} aisle between {low} and {tall} stays open: the cabinets of {low} are "
              f"{fmt(gap, 'height_mm')} shorter, and one roof can't rest on both."
              for low, tall, gap in hall.open_between_blocks(closed)]  # fmt: skip
    return notes + _first(hall.check_closed(closed, rules))


def _shared(x: SharedPaths) -> dict[str, Any]:
    """What two MDAs' trunks share, in numbers."""
    return {"a": x.a, "b": x.b, "gap_m": x.gap_m, "diverse": x.diverse,
            "corridors": list(x.corridors), "shared_tray_m": round(x.shared_m, 3),
            "cut_off": list(x.cut_off)}  # fmt: skip


def _apart(x: SharedPaths, *, limited: bool) -> str:
    """Whether two MDAs' trunks run apart, in one note. Where no rule has ``limited`` the tray they
    share, it says that diverse paths are a preference."""
    if x.diverse:
        return f"the trunks of {x.a} and {x.b} share no tray and no main corridor."
    if not (x.a_trunks and x.b_trunks):
        return x.problems()[0].message
    corridors = f"main corridor{'s' if x.corridors[1:] else ''} {_and(map(str, x.corridors))}"
    what = [corridors] if x.corridors else []
    if x.trays:
        what.append(f"{fmt(x.shared_m, 'length_m', places=1)} of tray")
    if x.cut_off:
        lost = f"Losing one tray or fitting can take a pod off both: {_and(x.cut_off)}."
    else:
        lost = "No pod loses both to one tray or fitting."
    wish = "" if limited else (" Diverse paths are preferred; the hall's availability requirement "
                               "says whether they are required.")  # fmt: skip
    return f"the trunks of {x.a} and {x.b} share {_and(what)}. {lost}{wish}"


def _second(cabling: PodCabling) -> list[str]:
    """What the second backbone tray over each main corridor adds, for a plan that has two."""
    if (more := second_tray(cabling)) is None:
        return []
    return [f"the second backbone tray over each main corridor adds "
            f"{fmt(more.tray_m, 'length_m', places=0)} of tray and "
            f"{_count(more.supports, 'support')}, and needs main corridors {more.corridor_mm:,} mm "
            f"wide or wider, where the rules allow {more.was_mm:,} mm."]  # fmt: skip


def _and(names: Iterable[str]) -> str:
    *some, last = names
    return f"{', '.join(some)} and {last}" if some else last


def _distribution(plan: PodPlan) -> list[str]:
    """Where each area with a rule stands, and which kinds of rack have the usual area."""
    racks, areas = plan.racks, plan.racks.areas
    if areas is None:
        return []
    rows: dict[str, set[int]] = {}
    for c in plan.cabinets():
        if c.kind != KEPT:
            rows.setdefault(racks.area(c.kind), set()).add(plan.rows.row_number(c.line, c.row))
    notes = [f"{a} racks stand in rows {', '.join(map(str, sorted(rows[a])))} "
             f"(asked for: {' and '.join(r.name for r in areas.of(a))})."
             for a in dict.fromkeys(r.area for r in areas.rule)]  # fmt: skip
    for p in areas.place:
        stand = next((m for m in plan.mdas if m.letter == p.name), None)
        its = sorted({plan.rows.row_number(n, 2 * stand.corridor + side)
                      for n in stand.lines for side in (0, 1)}) if stand else []  # fmt: skip
        notes.append(f"{p.says} stands in rows {', '.join(map(str, its))} beside main corridor "
                     f"{stand.corridor + 1 if stand else '-'}, where the hall's file "
                     "puts it.")  # fmt: skip
    given = {k for k, _ in areas.racks}
    kinds = [k for k in racks.kinds() if k not in given | {KEPT, "MDA"}]
    if kinds:
        said = ", ".join(f"{k} {racks.area(k)}" for k in kinds)
        notes.append(f"no area is given for some racks, so they have the usual one: {said}.")
    return notes


def _areas(hall: HallFile, closed: Layout, wrong: Iterable[Problem]) -> list[str]:
    """Where each reserved area is, the open floor left, and what is wrong with the areas."""
    if not hall.area:
        return []
    grid = hall.floor_grid(closed)
    where = {k.name: bounding_box(k.outline) for k in closed.floor.keepouts
             if k.kind == RESERVED}  # fmt: skip
    notes = []
    for a in hall.area:
        if a.name in where:
            x0, y0, x1, y1 = where[a.name]
            near = f", near {a.near}" if a.near else ""
            notes.append(f"{a.name}: {x1 - x0:g} by {y1 - y0:g} mm at "
                         f"{grid.around(where[a.name])}{near}.")  # fmt: skip
    notes.append(f"Open floor left: {floor_left_m2(closed):.1f} m².")
    return notes + [p.message for p in wrong]


def _racking(made: Finished) -> dict[str, Any] | None:
    """A layout's racking in numbers, or None when none works."""
    fit = made.racking
    if fit is None:
        return None
    steel = fit.layout.racking[0]
    return {"frame": fit.frame, "post": steel.post, "beam": steel.beam, "posts": len(fit.posts),
            "steel_kg": fit.steel_kg, "heaviest_post_kg": fit.heaviest_kg,
            "hung": fit.hung}  # fmt: skip


def _rating(fit: RackingFit) -> str:
    """The load each tray counts at, and where that comes from."""
    kg = sorted({r.kg_per_m for x in fit.results for r in x.ratings})
    if not kg:
        return "its full rated load"
    each = " or ".join(f"{v:g}" for v in kg)
    if all(r.given for x in fit.results for r in x.ratings):
        return f"the {each} kg/m given for it"
    return (f"{each} kg/m, typical of its kind (give its maker's as racking.tray_rating_kg_per_m; "
            "closer supports raise it)")  # fmt: skip


def _racked(made: Sequence[Finished]) -> list[str]:
    """What holds the best layout's trays up, and which layouts no racking works for."""
    notes = []
    if fit := made[0].racking:
        steel = fit.layout.racking[0]
        post, beam = (tube(t).name.partition(", ")[2] for t in (steel.post, steel.beam))
        n = len(fit.layout.racking)
        notes += [f"racking in {_count(n, 'frame')} on {_count(len(fit.posts), 'post')} carries "
                     f"every tray at {_rating(fit)}: {post} posts and {beam} "
                     f"beams, square steel tube; {fit.steel_kg:,.0f} kg of steel, "
                     f"{fit.heaviest_kg:,.0f} kg under the heaviest post. "
                     "A structural engineer has to approve it.",
                     f"not checked in the racking: {'; '.join(fit.unchecked)}.",
                     f"for whoever draws the racking's joints: {' '.join(fit.notes)}"]  # fmt: skip
        if fit.hung:
            notes.append(f"{_count(fit.hung, 'tray support')} still to hang from the building, "
                         "where no beam reaches.")  # fmt: skip
        notes += _first(p for p in fit.problems if p.severity == "warning")
    return notes + [f"layout {n}: {m.why}" for n, m in enumerate(made, 1) if m.why]


def _first(problems: Iterable[Problem]) -> list[str]:
    """The first problem of each kind, and how many more there are."""
    kinds: dict[str, list[str]] = {}
    for p in problems:
        kinds.setdefault(p.kind, []).append(p.message)
    return [m[0] + (f" So for {len(m) - 1} more." if m[1:] else "") for m in kinds.values()]


def _kept(hall: HallFile, rules: RuleSet) -> list[str]:
    """What the places kept for cooling units cost, when that is a pod."""
    kept, without = hall.pods_on_floor(rules)
    if kept >= without:
        return []
    n = _count(hall.kept_positions(), "position")
    return [f"the {n} each pod keeps for its cooling units and power racks cost the hall "
            f"{_count(without - kept, 'pod')}: {without} fit on the floor without them, "
            f"and {kept} with them."]  # fmt: skip


def _tried(hall: HallFile, rules: RuleSet, layout: Layout) -> tuple[dict[str, Any], list[str]]:
    """The doors tried for check-in in a layout, as the search has it, and which is best."""
    choice = hall.check_in_choice()
    if choice is None:
        return {}, []
    every = choice.tried(layout, rules)
    data = {"check_in": [{**asdict(t), "problems": list(t.problems)} for t in every]}
    good = [t for t in every if not t.problems]
    if not good:
        return data, ["no door can be the check-in door: " + (" ".join(
            dict.fromkeys(p for t in every for p in t.problems))
            or "no corridor ends at a clear stretch of wall as wide.")]  # fmt: skip
    best = good[0]
    where = f", in the middle of the {best.where}: its place and its width are assumed until there "
    where = "" if choice.want.among else where + "is a building model"
    of = _count(len(every), "place" if where else "door")
    return data, [f"{best.door} is the check-in door{where}. It is the best of {of} tried: "
                  f"{fmt(best.mean_m, 'walk_m', places=1)} to a pod on average."]  # fmt: skip


def _doors(hall: HallFile, rules: RuleSet, closed: Layout, searched: Layout
           ) -> tuple[dict[str, Any], list[str]]:  # fmt: skip
    """The best layout's doors and walks as data, and what to say of them."""
    if not hall.doors:
        return {}, []
    known = {k.name: k for k in closed.floor.keepouts if k.kind == "door"}
    ways = door_ways(closed, widest_mm=Spacing.of(rules).corridor_mm[1])
    data: dict[str, Any] = {"doors": [
        {"door": w.door, "use": list(known[w.door].uses), "access": known[w.door].access,
         "wall": w.wall, "width_mm": w.width_mm, "opens_onto": w.onto, "name": w.name,
         "off_mm": w.off_mm} for w in ways]}  # fmt: skip
    tried, notes = _tried(hall, rules, searched)
    data |= tried
    notes += [p.message for p in hall.check_doors(closed, rules)]
    said: dict[str, Any] = {}

    def long(w: Walk) -> str:
        return fmt(w.length_m, "walk_m", places=1)

    try:
        out = walks(closed)
        blocked = {}
        for door in out.doors if len(out.doors) > 1 else ():
            blocked[door] = out.without(door).longest
        said |= {"out_m": out.longest.length_m,
                 "blocked": {door: w.length_m for door, w in blocked.items()}}  # fmt: skip
        worst = max(blocked, key=lambda door: blocked[door].length_mm, default=None)
        also = f", and {long(blocked[worst])} with {worst} blocked" if worst else ""
        notes.append(f"the longest walk to a way out is {long(out.longest)}{also}.")
        inside = pod_walks(closed)
        pod, far = inside.longest
        said |= {"to_pods": {p: w.length_m for p, w in inside.walks.items()},
                 "longest_m": far.length_m, "mean_m": inside.mean_m}  # fmt: skip
        notes.append(f"the walk from {far.door} to a pod is {long(far)} at most, to {pod}, and "
                     f"{fmt(inside.mean_m, 'walk_m', places=1)} on average.")  # fmt: skip
    except RuleError as e:
        notes += str(e).splitlines()
    return data | {"walks": said}, notes


def _grid(c: GridCheck) -> dict[str, Any]:
    r = c.rating
    return {"system": r.system.name, "along_ft": r.along_ft, "across_ft": r.across_ft,
            "hangers": c.hangers, "used_pct": c.used_pct}  # fmt: skip


def _ceiling(ceilings: Sequence[GridCheck], what: str = "the trays") -> list[str]:
    if not ceilings:
        return [f"none of the ceiling grids holds {what}, every tray at its full rated load: use "
                "racking, or more supports for each tray."]  # fmt: skip
    c = ceilings[0]
    return [f"{c.rating.name} holds {what}, every tray at its full rated load, on "
            f"{c.hangers:,} hangers, with {fmt(c.used_pct, 'pct', places=0)} of its rating "
            "used. The structural engineer confirms it."]  # fmt: skip


def _tiles(names: Sequence[str]) -> str:
    """How many tiles, and the first few."""
    more = len(names) - 4
    return (f"{_count(len(names), 'tile')} ({', '.join(names[:4])}"
            f"{f' and {more:,} more' if more > 0 else ''})")  # fmt: skip


def _floor(up: RaisedHall) -> dict[str, Any]:
    """A hall's raised floor in numbers."""
    return {"height_mm": up.floor.height_mm, "panels": dict(up.panels()),
            "pedestals": len(up.floor.pedestals), "stronger": dict(up.stronger),
            "support": list(up.support), "heaviest_pedestal_kn": up.result.heaviest.load_kn,
            "ok": up.ok}  # fmt: skip


def _floor_work(built: Buildout) -> list[str]:
    """What the later phases do to a live raised floor."""
    notes = []
    for n in range(2, len(built.phases) + 1):
        work = built.floor_work(n)
        lifts = _count(work.lifts, "panel")
        notes.append(f"Phase {n} lifts {lifts} of the live floor, no more than {work.most_open} at "
                     f"once: {work.limit} sets that.")  # fmt: skip
        notes += [f"Phase {n}: {p.message}" for p in work.problems]
    return notes


def _raised(up: RaisedHall) -> list[str]:
    """What the raised floor under the best layout takes."""
    laid = ", ".join(f"{n:,} of “{label}”" for label, n in up.panels())
    top = up.result.heaviest
    notes = [f"raised floor, {up.floor.height_mm:g} mm: {_count(len(up.floor.tiles), 'tile')}, "
             f"{laid}. The heaviest pedestal puts {load_text(top.load_kn)} on the slab, at "
             f"{up.floor.grid.location(top.x_mm, top.y_mm)}, for the structural engineer "
             "to check."]  # fmt: skip
    if up.stronger:
        notes.append(f"A stronger panel is laid at {_tiles(tuple(up.stronger))}.")
    if up.support:
        notes.append(f"More pedestals are needed under {_tiles(up.support)}: a cabinet stands on a "
                     "cut panel, or a corner has no pedestal.")  # fmt: skip
    for posts, what in (
        (up.posts_by_base, "a pedestal's base"),
        (up.posts_by_stringer, "a stringer"),
    ):
        if posts:
            stand = "stands" if len(posts) == 1 else "stand"
            notes.append(f"{_count(len(posts), 'racking post')} {stand} where {what} is "
                         f"({posts[0]} first): the floor's maker has to frame around "
                         f"{'it' if len(posts) == 1 else 'them'}.")  # fmt: skip
    if up.on_panels:
        most = max(up.on_panels, key=lambda f: f.weight_kg)
        notes.append(f"{_count(len(up.on_panels), 'racking post')} on the panels, each a load on "
                     f"them, {load_text(most.weight_kn)} at most ({most.name}). Ask the floor's "
                     "maker how to fix them, and what the floor takes sideways.")  # fmt: skip
    if up.unweighed:
        notes.append(
            f"No weight is given for {_count(len(up.unweighed), 'cabinet')} "
            f"({up.unweighed[0]} first), so each counts empty: give raised_floor.weight_kg."
        )
    return notes + _first(up.problems)


def _moved(hall: HallFile, every: Iterable[EquipmentRoutes]) -> list[str]:
    """How far each load of equipment goes in the best layout, and what is in its way."""
    notes = []
    for routes in every:
        if far := routes.longest:
            notes.append(f"{routes.load.name}: the longest route is {far.length_m:.1f} m, from "
                         f"{far.door} to {far.rack}; its tightest place is "
                         f"{far.pinch.width_mm:g} mm wide.")  # fmt: skip
        # A raised floor is checked panel by panel, not by one rating for all of it.
        skip = "floor" if hall.raised_floor else ""
        notes += _first(p for p in routes.problems if p.kind != skip)
    return notes
