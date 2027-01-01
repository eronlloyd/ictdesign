"""Hangers closer together, where what a planned hall's rows carry is too much for the usual ones.

``pathways.trapezes.fit_trapezes`` hangs each trapeze from the largest rods and clamps there are. A
row with a tray, four busways and two pipes can still be over what one clamp takes, mostly where
the pipes' hangers, which stand far apart, fall in with the busways'. ``closer_hangers`` then sets
the hangers of those runs closer together: the widest spacing at which every one of them holds its
load and runs into nothing more than before. The layout keeps it on each run (``support_mm``), so
the parts list, the structural loads and the IFC model all count the same hangers.

``planning.floor.hall_results.finish`` calls it for the best layout of a hall with power, and the
guide [Power and cool a planned hall](https://www.ictdesign.dev/howto/power-and-cool-a-planned-hall/)
shows the result.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ...geometry.plan import bounding_box, grow_box
from ...pathways.trapezes import Trapeze, fit_hung, fit_trapezes, is_over, with_services
from ...precision import at_least
from ..reference import default
from .mains import _near
from .overhead import check_overhead

if TYPE_CHECKING:
    from ...spaces.floor import Layout
    from ...supports.checks import FrameResult

__all__ = ["Closer", "closer_hangers"]

_STEP_MM = 100.0  # how much closer each try is
_BESIDE_MM = 1000.0  # how far round a row what its hangers could run into is looked for


@dataclass(frozen=True, slots=True)
class Closer:
    """Some ``runs`` that hang together, whose hangers stand at most ``support_mm`` apart instead of
    ``usual_mm``, the longest usual spacing among them. ``before`` and ``after`` are how many
    trapezes hold them."""

    runs: tuple[str, ...]
    support_mm: float
    usual_mm: float
    before: int
    after: int


Refit = Callable[["Layout", set[str]], "Layout"]


def closer_hangers(layout: Layout, *, refit: Refit | None = None, least_mm: float | None = None
                   ) -> tuple[Layout, list[Closer]]:  # fmt: skip
    """A layout in which the runs over their hangers' ratings hang from more of them.

    Parameters
    ----------
    layout
        The layout, with its trays, services and tap boxes. It is left as it is.
    refit
        What puts the tap boxes, risers and valves of some runs, by name, back in a layout whose
        hangers moved. A spacing that leaves no room for all of them isn't used.
    least_mm
        The closest that hangers may stand. By default ``hanger-least-mm`` of
        ``data/planning.toml``, an assumption of ours.

    Returns
    -------
    tuple[Layout, list[Closer]]
        A copy, and which runs changed. Runs that nothing holds at ``least_mm`` stay as they were:
        ``fit_trapezes`` still says what is over.
    """
    least = float(default("hanger-least-mm").value) if least_mm is None else least_mm
    out = []
    for runs in _groups(fit_trapezes(layout, share=True)):
        found = _closer(layout, runs, refit, least)
        if found:
            layout, closer = found
            out.append(closer)
    return layout, out


def _groups(fitted: Sequence[tuple[Trapeze, FrameResult]]) -> list[set[str]]:
    """The runs of the trapezes that are over a rating, those that share one together."""
    groups: list[set[str]] = []
    for t, r in fitted:
        if is_over(r):
            mine = {h.pathway for h in t.holds}
            for g in [g for g in groups if g & mine]:
                mine |= g
                groups.remove(g)
            groups.append(mine)
    return groups


def _spaced(layout: Layout, runs: set[str], support_mm: float) -> Layout:
    return replace(
        layout,
        pathways=[replace(w, support_mm=support_mm) if w.name in runs else w
                  for w in layout.pathways],
        service_runs=[replace(r, support_mm=support_mm) if r.name in runs else r
                      for r in layout.service_runs])  # fmt: skip


def _in_the_way(layout: Layout, runs: set[str]) -> int:
    """How many things run into what holds these runs, or leave no room for hands over them."""
    return sum(p.kind in ("overhead-clash", "tray-access") and any(n in p.message for n in runs)
               for p in check_overhead(layout))  # fmt: skip


def _closer(layout: Layout, runs: set[str], refit: Refit | None, least: float
            ) -> tuple[Layout, Closer] | None:  # fmt: skip
    """The layout with these runs' hangers at the widest spacing that holds, or None."""
    lines = [w.points for w in layout.pathways if w.name in runs]
    lines += [r.points for r in layout.service_runs if r.name in runs]
    near = _near(layout, grow_box(bounding_box([q for p in lines for q in p]), _BESIDE_MM))

    def held(at: Layout) -> list[tuple[Trapeze, FrameResult]]:
        return fit_hung(at, holding=runs, share=True)

    def places(found: Sequence[tuple[Trapeze, FrameResult]]) -> list[tuple[float, float]]:
        return [(t.at.x_mm, t.at.y_mm) for t, _ in found]

    now = held(near)
    usual = _usual_mm(near, runs)
    was, clashes, boxes = places(now), _in_the_way(near, runs), len(near.tap_boxes)
    before, support = len(now), (usual // _STEP_MM) * _STEP_MM
    while at_least(support, least):
        tried = _spaced(near, runs, support)
        found = held(tried)
        if (there := places(found)) != was and not any(is_over(r) for _, r in found):
            tried = refit(tried, runs) if refit else tried
            if (len(tried.tap_boxes) >= boxes and _in_the_way(tried, runs) <= clashes
                    and not any(is_over(r) for _, r in held(tried))):  # fmt: skip
                whole = replace(_spaced(layout, runs, support), tap_boxes=tried.tap_boxes,
                                service_fittings=tried.service_fittings)  # fmt: skip
                names = [w.name for w in layout.pathways] + [r.name for r in layout.service_runs]
                mine = tuple(n for n in names if n in runs)
                return whole, Closer(mine, support, usual, before, len(there))
        was, support = there, support - _STEP_MM
    return None


def _usual_mm(layout: Layout, runs: set[str]) -> float:
    """The widest spacing that one of these runs hangs at as it is."""
    whole, parts = with_services(layout)
    most = {w.name: w.support_mm or math.inf for w in whole.pathways}
    return max((min(c.product.span_m * 1000, most[c.pathway])
                for c in parts if c.pathway in runs), default=0.0)  # fmt: skip
