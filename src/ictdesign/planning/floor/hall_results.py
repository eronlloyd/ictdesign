"""What a hall plan's search found, as plain data and as a drawing (#994).

``results`` gives each layout with what its rules measure, the most pods the room could hold, and
notes on the best layout: cables too short for their run, what closing its aisles takes, where its
reserved areas are, and how far each load of equipment goes. ``plan`` draws a layout with how full
its trays are.
``ictutils hall-plan`` and the MCP server's ``hall_plan`` tool say the same, from here.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> request = hall.request()
>>> found = search(**request, target_value=8)
>>> said = results(hall, request["rules"], found)
>>> said["layouts"][0]["goals"]["pods"], said["most_pods_possible"], len(said["notes"])
(8, 9, 1)
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING, Any

from ...geometry.plan import bounding_box
from ...spaces.containment import closures, open_rows
from ...spaces.floor import floor_plan
from ...spaces.raised_floor import load_text
from ...supports.racking import tube
from .areas import RESERVED, add_grid
from .equipment import add_route
from .fabrics import add_fabrics, compare
from .open_floor import floor_left_m2
from .pod_cables import add_fills, cabling
from .raised import add_raised
from .rules import RuleError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from ...draw import Drawing
    from ...problems import Problem
    from ...spaces.floor import Layout
    from .equipment import EquipmentRoutes
    from .hall_file import HallFile
    from .pod_cables import PodCabling
    from .pods import PodPlan
    from .racking import RackingFit
    from .raised import RaisedHall
    from .rules import RuleSet
    from .search import Design, Found

__all__ = ["Finished", "every_cable", "finish", "plan", "results"]

ROUTE_COLORS = ("#7c3aed", "#0f766e", "#be185d", "#4d7c0f")


@dataclass(frozen=True, slots=True)
class Finished:
    """A ``design`` as it is to be built: its ``layout`` with the aisles closed and the racking up,
    and the areas near a door in place, as the hall's file asks. ``racking`` is None when it asks
    for none or, with the reason in ``why``, when none works. ``problems`` are what is wrong with
    its reserved areas."""

    design: Design
    layout: Layout
    racking: RackingFit | None = None
    why: str = ""
    problems: tuple[Problem, ...] = ()


def finish(hall: HallFile, designs: Iterable[Design],
           rules: RuleSet | None = None) -> list[Finished]:  # fmt: skip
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
        layout, fit, why = hall.close(d.layout), None, ""
        try:
            fit = hall.rack_up(d.plan, layout)
        except RuleError as e:
            why = str(e)
        # The areas go in last, so that none takes the place of a post.
        layout, wrong = hall.place_areas(fit.layout if fit else layout, rules)
        out.append(Finished(d, layout, fit, why, tuple(wrong)))
    if not hall.racking:
        return out
    alike = groupby(out, key=lambda m: (tuple(m.design.goals.values()), m.design.left_out))
    return [m for _, tied in alike for m in sorted(tied, key=by_racking)]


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
        ``hung``. When it has fabrics, ``scenarios`` compares them on the best layout: each
        ``scenario`` with its ``fabrics``, how many ``cables``, the ``tray`` nearest its limit with
        its ``tray_tier``, ``fill_pct`` and ``limit_pct``, whether every tray ``keeps`` its limit,
        and the fabric that ``adds_most`` to that tray. When it has a raised
        floor, ``raised_floor`` says of the best layout: how many tiles take each of its ``panels``,
        the ``stronger`` panel of each tile that needs one, the tiles that need ``support``, the
        ``pedestals`` and what the heaviest puts on the slab, and whether it is ``ok``.
    """
    made = finish(hall, found.designs, rules) if finished is None else finished
    notes = []
    floor: dict[str, Any] = {}
    if hall.room.assumed:
        notes.append("the room is made up: give a building model (ifc) before relying on it.")
    if found.crowded and found.designs:
        notes.append(found.crowded + " The layouts listed keep the limit.")
    if found.designs:
        best = made[0].design
        closed = made[0].layout
        notes += _too_short(best.cabling)
        notes += _closed(hall, rules, closed)
        notes += _racked(made)
        notes += _distribution(best.plan)
        notes += _areas(hall, closed, made[0].problems)
        routes = hall.equipment_routes(closed)
        notes += _moved(hall, routes)
        if up := hall.check_floor(best.plan, closed, routes):
            notes += _raised(up)
            floor = {"raised_floor": _floor(up)}
    return {"hall": hall.name, "rules": rules.digest, "search": found.digest,
            "most_pods_possible": found.at_most,
            "layouts": [{"layout": n, "goals": dict(d.goals), "limits": dict(d.limits),
                         "left_out": d.left_out, "start": d.start,
                         **({"racking": _racking(m)} if hall.racking else {})}
                        for n, m in enumerate(made, 1) for d in [m.design]],
            **_scenarios(hall, rules, made), **floor,
            "plans_broken": dict(found.broken), "notes": notes}  # fmt: skip


def plan(hall: HallFile, design: Design, finished: Finished | None = None) -> Drawing:
    """A layout as a floor plan, with how full its trays are, the fabrics in them, its closed
    aisles, its racking, its reserved areas, floor grid and raised floor, and the longest route of
    each load of equipment.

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
    closed = (finished or finish(hall, [design])[0]).layout
    d = add_fills(floor_plan(closed, clearances=False, problems=False), design.cabling)
    if planned := hall.planned():
        add_fabrics(d, design.cabling, planned.name, order=hall.fabrics())
    if up := hall.check_floor(design.plan, closed):
        add_raised(d, up)
    if hall.grid or hall.area or up:
        add_grid(d, closed, hall.floor_grid(closed) if hall.grid or up else None)
    for n, routes in enumerate(hall.equipment_routes(closed)):
        if routes.longest:
            add_route(d, routes.longest, color=ROUTE_COLORS[n % len(ROUTE_COLORS)])
    return d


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
    return cabling(got.plan, got.layout, hall.cables(), slack_mm=got.slack_mm,
                   standard=got.standard, fill_limit_pct=got.fill_limit_pct)  # fmt: skip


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


def _too_short(cabling: PodCabling) -> list[str]:
    """The assemblies that don't reach where the best layout runs them."""
    need: dict[str, float] = {}
    for x in cabling.loads:
        need[x.assembly] = max(need.get(x.assembly, 0), cabling.routes[x.route].length_mm / 1000)
    return [f"{name} is {a.length_m:g} m long, and its longest run is {need[name]:.1f} m."
            for name, a in cabling.assemblies.items()
            if a.length_m is not None and need.get(name, 0) > a.length_m]  # fmt: skip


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
    return notes + _first(hall.check_closed(closed, rules))


def _distribution(plan: PodPlan) -> list[str]:
    """Where each area with a rule stands, and which kinds of rack have the usual area."""
    racks, areas = plan.racks, plan.racks.areas
    if areas is None:
        return []
    rows: dict[str, set[int]] = {}
    for c in plan.cabinets():
        rows.setdefault(racks.area(c.kind), set()).add(plan.rows.row_number(c.line, c.row))
    notes = [f"{a} racks stand in rows {', '.join(map(str, sorted(rows[a])))} "
             f"(asked for: {' and '.join(r.name for r in areas.of(a))})."
             for a in dict.fromkeys(r.area for r in areas.rule)]  # fmt: skip
    given = {k for k, _ in areas.racks}
    kinds = [k for k in (*racks.su, *(k for k, _ in racks.network)) if k not in given]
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


def _racked(made: Sequence[Finished]) -> list[str]:
    """What holds the best layout's trays up, and which layouts no racking works for."""
    notes = []
    if fit := made[0].racking:
        steel = fit.layout.racking[0]
        post, beam = (tube(t).name.partition(", ")[2] for t in (steel.post, steel.beam))
        n = len(fit.layout.racking)
        notes.append(f"racking in {_count(n, 'frame')} on {_count(len(fit.posts), 'post')} carries "
                     f"every tray at its full rated load: {post} posts and {beam} "
                     f"beams, square steel tube; {fit.steel_kg:,.0f} kg of steel, "
                     f"{fit.heaviest_kg:,.0f} kg under the heaviest post. "
                     "A structural engineer has to approve it.")  # fmt: skip
        if fit.hung:
            notes.append(f"{_count(fit.hung, 'tray support')} still to hang from the building, "
                         "where no beam reaches.")  # fmt: skip
    return notes + [f"layout {n}: {m.why}" for n, m in enumerate(made, 1) if m.why]


def _first(problems: Iterable[Problem]) -> list[str]:
    """The first problem of each kind, and how many more there are."""
    kinds: dict[str, list[str]] = {}
    for p in problems:
        kinds.setdefault(p.kind, []).append(p.message)
    return [m[0] + (f" So for {len(m) - 1} more." if m[1:] else "") for m in kinds.values()]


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
