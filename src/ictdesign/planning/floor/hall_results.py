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

from typing import TYPE_CHECKING, Any

from ...geometry.plan import bounding_box
from ...spaces.containment import closures, open_rows
from ...spaces.floor import floor_plan
from .areas import RESERVED, add_grid
from .equipment import add_route
from .open_floor import floor_left_m2
from .pod_cables import add_fills

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ...draw import Drawing
    from ...problems import Problem
    from ...spaces.floor import Layout
    from .hall_file import HallFile
    from .pod_cables import PodCabling
    from .rules import RuleSet
    from .search import Design, Found

__all__ = ["plan", "results"]

ROUTE_COLORS = ("#7c3aed", "#0f766e", "#be185d", "#4d7c0f")


def results(hall: HallFile, rules: RuleSet, found: Found) -> dict[str, Any]:
    """What a search found, as plain data.

    Parameters
    ----------
    hall
        The hall it was asked for.
    rules
        The rules it was judged by.
    found
        What ``planning.floor.search`` returned.

    Returns
    -------
    dict
        ``hall``, the fingerprints of its ``rules`` and ``search``, ``most_pods_possible``, the
        ``layouts`` best first (what each goal and limit measures, by its id), ``plans_broken`` (how
        many plans broke each limit) and ``notes`` on the best layout.
    """
    notes = []
    if hall.room.assumed:
        notes.append("the room is made up: give a building model (ifc) before relying on it.")
    if found.designs:
        best = found.designs[0]
        closed, wrong = hall.finish(best.layout, rules)
        notes += _too_short(best.cabling)
        notes += _closed(hall, rules, closed)
        notes += _areas(hall, closed, wrong)
        notes += _moved(hall, closed)
    return {"hall": hall.name, "rules": rules.digest, "search": found.digest,
            "most_pods_possible": found.at_most,
            "layouts": [{"layout": n, "goals": dict(d.goals), "limits": dict(d.limits),
                         "left_out": d.left_out, "start": d.start}
                        for n, d in enumerate(found.designs, 1)],
            "plans_broken": dict(found.broken), "notes": notes}  # fmt: skip


def plan(hall: HallFile, design: Design, rules: RuleSet | None = None) -> Drawing:
    """A layout as a floor plan, with how full its trays are, its closed aisles, its reserved areas
    and floor grid, and the longest route of each load of equipment.

    Parameters
    ----------
    hall
        The hall it was found for.
    design
        One of the search's ``designs``.
    rules
        The rules, when they were read already.

    Returns
    -------
    Drawing
        The plan.
    """
    closed, _ = hall.finish(design.layout, rules)
    d = add_fills(floor_plan(closed, clearances=False, problems=False), design.cabling)
    if hall.grid or hall.area:
        add_grid(d, closed, hall.floor_grid(closed) if hall.grid else None)
    for n, routes in enumerate(hall.equipment_routes(closed)):
        if routes.longest:
            add_route(d, routes.longest, color=ROUTE_COLORS[n % len(ROUTE_COLORS)])
    return d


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


def _areas(hall: HallFile, closed: Layout, wrong: list[Problem]) -> list[str]:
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
