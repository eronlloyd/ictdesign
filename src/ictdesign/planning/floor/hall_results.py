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
from ...supports.racking import tube
from .areas import RESERVED, add_grid
from .cameras import add_cameras
from .equipment import add_route
from .open_floor import floor_left_m2
from .pod_cables import add_fills
from .rules import RuleError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from ...draw import Drawing
    from ...problems import Problem
    from ...spaces.floor import Layout
    from .cameras import CameraPlan
    from .hall_file import HallFile
    from .pod_cables import PodCabling
    from .pods import PodPlan
    from .racking import RackingFit
    from .rules import RuleSet
    from .search import Design, Found

__all__ = ["Finished", "finish", "plan", "results"]

ROUTE_COLORS = ("#7c3aed", "#0f766e", "#be185d", "#4d7c0f")


@dataclass(frozen=True, slots=True)
class Finished:
    """A ``design`` as it is to be built: its ``layout`` with the aisles closed and the racking up,
    and the areas near a door in place, as the hall's file asks. ``racking`` is None when it asks
    for none or, with the reason in ``why``, when none works. ``problems`` are what is wrong with
    its reserved areas. ``cameras`` are None when it asks for none."""

    design: Design
    layout: Layout
    racking: RackingFit | None = None
    why: str = ""
    problems: tuple[Problem, ...] = ()
    cameras: CameraPlan | None = None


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
        seen = hall.watch(layout)
        out.append(Finished(d, seen.layout if seen else layout, fit, why, tuple(wrong), seen))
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
        ``hung``. When it asks for cameras, each has its ``cameras``: how many are at ``doors`` and
        over the ``floor``, the share of the open floor they cover (``covered_pct``), and where each
        one hangs and looks (``places``).
    """
    made = finish(hall, found.designs, rules) if finished is None else finished
    notes = []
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
        notes += _moved(hall, closed)
        notes += _watched(made[0].cameras)
    return {"hall": hall.name, "rules": rules.digest, "search": found.digest,
            "most_pods_possible": found.at_most,
            "layouts": [{"layout": n, "goals": dict(d.goals), "limits": dict(d.limits),
                         "left_out": d.left_out, "start": d.start,
                         **({"racking": _racking(m)} if hall.racking else {}),
                         **({"cameras": _cameras(m.cameras)} if m.cameras else {})}
                        for n, m in enumerate(made, 1) for d in [m.design]],
            "plans_broken": dict(found.broken), "notes": notes}  # fmt: skip


def plan(hall: HallFile, design: Design, finished: Finished | None = None) -> Drawing:
    """A layout as a floor plan, with how full its trays are, its closed aisles, its racking, its
    reserved areas and floor grid, and the longest route of each load of equipment.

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
    d = add_fills(floor_plan(closed, clearances=False, problems=False), design.cabling)
    if hall.grid or hall.area:
        add_grid(d, closed, hall.floor_grid(closed) if hall.grid else None)
    for n, routes in enumerate(hall.equipment_routes(closed)):
        if routes.longest:
            add_route(d, routes.longest, color=ROUTE_COLORS[n % len(ROUTE_COLORS)])
    return add_cameras(d, made.cameras) if made.cameras else d


def _cameras(plan: CameraPlan) -> dict[str, Any]:
    at_doors = sum(c.job != "floor" for c in plan.cameras)
    return {"doors": at_doors, "floor": len(plan.cameras) - at_doors,
            "covered_pct": plan.covered_pct,
            "places": [{"name": c.name, "for": c.job, "x_mm": c.spot.at[0], "y_mm": c.spot.at[1],
                        "height_mm": c.spot.z_mm, "facing_deg": c.placement.facing_deg,
                        "tilt_deg": c.placement.mount.tilt_deg,
                        **({"rack": c.rack, "cable_m": c.cable_m} if c.rack else {})}
                       for c in plan.cameras]}  # fmt: skip


def _watched(plan: CameraPlan | None) -> list[str]:
    """The cameras, and what they can't do."""
    if plan is None:
        return []
    said = _cameras(plan)
    return [
        f"{len(plan.cameras)} cameras: {said['doors']} at doors and {said['floor']} over the "
        f"floor, which cover {plan.covered_pct:g} % of it.",
        *(str(p.message) for p in plan.problems),
    ]


def _count(n: int, one: str) -> str:
    return f"{n} {one if n == 1 else one + 's'}"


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


def _moved(hall: HallFile, closed: Layout) -> list[str]:
    """How far each load of equipment goes in the best layout, and what is in its way."""
    notes = []
    for routes in hall.equipment_routes(closed):
        if far := routes.longest:
            notes.append(f"{routes.load.name}: the longest route is {far.length_m:.1f} m, from "
                         f"{far.door} to {far.rack}; its tightest place is "
                         f"{far.pinch.width_mm:g} mm wide.")  # fmt: skip
        notes += _first(routes.problems)
    return notes
