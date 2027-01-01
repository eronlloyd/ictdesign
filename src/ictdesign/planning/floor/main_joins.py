"""A riser and a shutoff valve where the pipe over each row joins a coolant main (#994, #1139).

``mains`` carries each row's pipe on to its main and says where they join. ``with_joins`` puts the
short riser in between, and the valve on the row's side of it, in the nearest place along the row's
pipe where nothing is in its way and a hand can reach it from below, from above or from one side.
A link between two mains stands on a riser at each end too; it needs no valve, as the rows have
theirs.

``planning.floor.hall_services.serve`` calls it, and again once the hall's racking is up and its
hangers are where they stay.
"""

from __future__ import annotations

from collections.abc import Container, Iterable, Iterator, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from ...geometry.plan import Box, Point, boxes_overlap, grow_box
from ...pathways.pipe_fittings import PipeFitting, riser, valve_for
from ...pathways.services import ServiceRun, service_rule
from ...precision import COINCIDENT_MM, fmt
from ...problems import Problem
from ...spaces.hall import top_mm
from ...spaces.keys import rack_name
from .mains import Main
from .overhead import over_floor
from .under_mains import on_panels, solids_under, valve_under

if TYPE_CHECKING:
    from ...spaces.floor import Layout, Pathway
    from ...spaces.raised_floor import RaisedFloor

__all__ = ["with_joins"]

_Thing = tuple[str, Box, float, float]  # its name, its box in plan, its underside and its top
_STEP_MM = 25.0  # how far apart the places tried are
_FAR_MM = 1500.0  # the farthest a valve stands from its main
_GAP_MM = 25.0  # between a valve and the riser


def with_joins(layout: Layout, mains: Iterable[Main], only: Container[str] | None = None, *,
               floor: RaisedFloor | None = None, trays: Iterable[Pathway] = (),
               on: Iterable[tuple[str, Box]] = ()
               ) -> tuple[Layout, list[Problem]]:  # fmt: skip
    """The layout with a riser and a shutoff valve at each join of a row's pipe and a main.

    Parameters
    ----------
    layout
        The layout, with the mains among its ``service_runs``. It is left as it is.
    mains
        What ``mains.mains`` made.
    only
        Put them on these rows' pipes, by name, and leave the others where they are.
    floor, trays, on
        The raised floor that some mains lie under, more trays down there, and what stands on its
        panels beside the cabinets.

    Returns
    -------
    tuple[Layout, list[Problem]]
        A copy with its ``service_fittings``, and a ``valve-reach`` warning that names the valves
        with no place where a hand reaches them, and a ``valve-tile`` warning for those under a
        raised floor with no panel over them that can be lifted. Those stand next to their main.
    """
    runs = {r.name: r for r in layout.service_runs}
    joins = [(m, j) for m in mains for j in m.joins if j.pipe in runs and m.name in runs
             and (only is None or j.pipe in only)]  # fmt: skip
    kept = [f for f in layout.service_fittings if only is not None and f.run not in only]
    out = list(kept)
    bare = replace(layout, service_fittings=[])
    one = {(m.name, j.at_mm): j for m, j in reversed(joins)}  # two rows in one line share theirs
    out += [riser(runs[j.pipe], runs[m.name], j.at_mm) for m, j in joins
            if one[m.name, j.at_mm] is j]  # fmt: skip
    if only is None:
        out += _under_links(runs, [m for m in mains if m.name in runs])
    there = [(o.name, o.box_mm, o.low_mm, o.high_mm) for o in over_floor(bare)] if joins else []
    there += [(rack_name(layout, p), p.box_mm, 0.0, top_mm(p)) for p in layout.racks]
    there += [(f.name, f.box_mm, f.elevation_mm, f.elevation_mm + f.height_mm) for f in out]
    low = solids_under(replace(layout, service_fittings=out), floor, trays) if floor else []
    panels = on_panels(layout, on) if floor else []
    stuck: list[str] = []
    shut: list[tuple[str, str]] = []
    for m, j in joins:
        if floor and runs[j.pipe].elevation_mm < 0:
            own = [t for t in low if t[0] != f"{j.pipe} riser to {m.name}"]
            valve, over = valve_under(runs[j.pipe], runs[m.name], j.at_mm, own, floor, panels)
            out.append(valve)
            low.append((valve.name, valve.box_mm, valve.elevation_mm,
                        valve.elevation_mm + valve.height_mm))  # fmt: skip
            if over:
                shut.append((valve.name, over))
            continue
        valve, clear = _valve(runs[j.pipe], runs[m.name], j.at_mm, there,
                              float(layout.floor.ceiling_mm))  # fmt: skip
        out.append(valve)
        there.append((valve.name, valve.box_mm, valve.elevation_mm,
                      valve.elevation_mm + valve.height_mm))  # fmt: skip
        if not clear:
            stuck.append(valve.name)
    problems = []
    if stuck:
        n, room = len(stuck), fmt(service_rule("valve-reach-mm"), "length_mm", places=0)
        problems.append(Problem(
            "valve-reach", f"{n} shutoff valve{'' if n == 1 else 's'} on the coolant mains, such "
            f"as {stuck[0]}, {'has' if n == 1 else 'have'} no place with {room} free on any side "
            "for a hand.", tuple(stuck), "warning"))  # fmt: skip
    problems += [Problem("valve-tile", f"The {name} is under a floor tile that can't be lifted: "
                         f"{over}. Move it, or keep that tile free.", (name,), "warning")
                 for name, over in shut]  # fmt: skip
    return replace(layout, service_fittings=out), problems


def _axis(r: ServiceRun) -> int:
    return 0 if r.points[0][1] == r.points[1][1] else 1


def _under_links(runs: dict[str, ServiceRun], mains: Sequence[Main]) -> Iterator[PipeFitting]:
    """The risers that a link between two mains stands on."""
    for link in (runs[m.name] for m in mains if not m.joins):
        for at in link.points:
            for m in mains:
                on = runs[m.name]
                if (m.joins and on.kind == link.kind and on.elevation_mm < link.elevation_mm
                        and boxes_overlap(grow_box((*at, *at), 1.0), on.box_mm)):  # fmt: skip
                    yield riser(on, link, at)


def _valve(pipe: ServiceRun, main: ServiceRun, at: Point, there: Sequence[_Thing],
           ceiling_mm: float) -> tuple[PipeFitting, bool]:  # fmt: skip
    """The valve of one join in the nearest place that is clear and in reach, and whether there is
    one."""
    v, reach = valve_for(pipe.size), service_rule("valve-reach-mm")
    k, half = _axis(pipe), v.across_mm / 2
    lo, hi = sorted(p[k] for p in pipe.points)
    way = 1 if hi - at[k] > at[k] - lo else -1  # toward the cabinets
    low = pipe.elevation_mm + pipe.height_mm / 2 - half
    first = pipe.width_mm / 2 + _GAP_MM + v.length_mm / 2
    far = min(_FAR_MM, abs((hi if way > 0 else lo) - at[k]))
    round_it = grow_box((at[0], at[1], at[0], at[1]), far + half + reach)
    near = [t for t in there if t[0] != pipe.name and boxes_overlap(t[1], round_it)]

    def body(along: float) -> Box:
        c = at[k] + way * along, at[1 - k]
        a, b = v.length_mm / 2, half
        return ((c[0] - a, c[1] - b, c[0] + a, c[1] + b) if k == 0
                else (c[1] - b, c[0] - a, c[1] + b, c[0] + a))  # fmt: skip

    def free(box: Box, under: float, top: float) -> bool:
        return top <= ceiling_mm and not any(
            s < top - COINCIDENT_MM and under < h - COINCIDENT_MM and boxes_overlap(box, b)
            for _, b, s, h in near)  # fmt: skip

    def reached(b: Box) -> bool:
        x0, y0, x1, y1 = b
        sides = (((x0, y0 - reach, x1, y0), (x0, y1, x1, y1 + reach)) if k == 0
                 else ((x0 - reach, y0, x0, y1), (x1, y0, x1 + reach, y1)))  # fmt: skip
        top = low + v.across_mm
        return (free(b, low - reach, low) or free(b, top, top + reach)
                or any(free(s, low, top) for s in sides))  # fmt: skip

    tries = [first + n * _STEP_MM for n in range(int(max(far - first, 0.0) // _STEP_MM) + 1)]
    found = next((b for b in map(body, tries) if free(b, low, low + v.across_mm) and reached(b)),
                 None)  # fmt: skip
    return PipeFitting(f"{pipe.name} valve", "valve", pipe.name, main.name, pipe.kind, pipe.size,
                       _tidy(found or body(first)), round(low, 1), float(v.across_mm),
                       float(v.weight_kg)), found is not None  # fmt: skip


def _tidy(b: Box) -> Box:
    return round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)
