"""Ceiling grids and other strut frames in a layout: laid out around its columns and beams, and
checked against what is overhead already (#1099).

``grid_in`` is ``supports.grids.ceiling_grid`` with the columns and beams of the room model, such as
those an IFC file gives (``ifc.site``). Without beams, the rods hang from the slab:

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> room = Layout(Floor("ER", rect(0, 0, 6000, 5000), ceiling_mm=4200))
>>> room.floor.keepouts += [
...     Keepout("C1", rect(2300, 1500, 400, 400), "column"),
...     Keepout("Duct 1", rect(0, 2600, 6000, 500), "duct", z_min_mm=3300, z_max_mm=3700)]
>>> grid = grid_in(room, "Grid", (600, 600, 5400, 4200), z_mm=3000, anchor="spot-insert")
>>> for p in in_the_way(room, grid):
...     print(p)
error (frame-clash): rod-3-1 of Grid runs into Duct 1 (duct).

``hung_from`` is what the layout's own trapezes would put on a grid, a point for each rod, for a
maker's ceiling in ``supports.makers_grids``:

>>> from ictdesign.spaces.floor import Pathway
>>> room.pathways.append(Pathway("T1", ((1000, 4000), (5000, 4000)), elevation_mm=2600,
...                              product="generic:ladder-12x4"))
>>> loads = hung_from(room)
>>> len(loads), loads[0].name
(4, 'trapeze:pathway:T1:1:support:1 rod-1')
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..geometry.plan import bounding_box, boxes_overlap
from ..parts.assembly import Placement
from ..problems import Problem
from ..supports.frames import Frame
from ..supports.grids import ceiling_grid
from ..supports.makers_grids import Hung
from ..supports.strut import SupportError, anchor, anchor_for, rod
from .clashes import Solid, solids, touching

if TYPE_CHECKING:
    from ..geometry.plan import Box
    from ..spaces.floor import Keepout, Layout
    from .routing import CablePlan

__all__ = ["grid_in", "hung_from", "in_the_way"]


def _over(layout: Layout, box: Box, kind: str) -> list[Keepout]:
    return [k for k in layout.floor.keepouts
            if k.kind == kind and boxes_overlap(bounding_box(k.outline), box)]  # fmt: skip


def grid_in(layout: Layout, name: str, box: Box, *, z_mm: float, top_mm: float | None = None,
            hang_from: str = "slab", **how: Any) -> Frame:  # fmt: skip
    """A ceiling grid over a part of a layout, clear of its columns.

    Parameters
    ----------
    layout
        The layout. Its columns are the keepouts of kind ``column``, and its beams of ``beam``.
    name
        The frame's name.
    box
        The rectangle to cover in plan.
    z_mm
        The height that things hang from.
    top_mm
        The height the rods hang from; the lowest beam's underside or, for the slab, the floor's
        ``ceiling_mm`` when left out.
    hang_from
        ``slab``, or ``beams``: then the rods go only under the beams.
    how
        The rest of ``supports.grids.ceiling_grid``: spacings, channel, rods and anchor. The anchor
        is the usual one for ``layout.floor.structure.above`` when left out, or where that isn't
        given, for concrete under a slab and for steel under beams.

    Returns
    -------
    Frame
        The grid, in the layout's coordinates.

    Raises
    ------
    SupportError
        The grid can't be laid out there, there are no beams to hang it from, or the anchor
        doesn't hold to what is there: a beam clamp needs a steel flange.
    """
    if hang_from not in ("slab", "beams"):
        raise SupportError(f"{name}: hang it from the slab or from the beams.")
    beams = _over(layout, box, "beam") if hang_from == "beams" else []
    if hang_from == "beams" and not beams:
        raise SupportError(f"{name}: there are no beams over it to hang from.")
    top = top_mm
    if top is None:
        top = min((k.z_min_mm for k in beams), default=layout.floor.ceiling_mm)
    above = layout.floor.structure.above or ("steel" if beams else "concrete")
    how = {"anchor": anchor_for(above), **how}
    holds = anchor(how["anchor"]).structure
    known = bool(layout.floor.structure.above)
    if holds != above if known else holds == "steel" and not beams:
        raise SupportError(f"{name}: a {anchor(how['anchor']).name.lower()} holds to {holds}, and "
                           f"it hangs from {above}: use a {anchor_for(above)}.")  # fmt: skip
    columns = [bounding_box(k.outline) for k in _over(layout, box, "column")]
    return ceiling_grid(name, box, z_mm=z_mm, top_mm=top, columns=columns,
                        beams=[bounding_box(k.outline) for k in beams], **how)  # fmt: skip


def hung_from(layout: Layout, plan: CablePlan | None = None, **how: Any) -> list[Hung]:
    """What the trapezes of a layout put on a ceiling grid over it, a point for each rod.

    Parameters
    ----------
    layout
        The layout.
    plan
        A ``pathways.routing.CablePlan``: load each pathway with the cables it routes there, in
        place of each tray's full rated load.
    how
        The other arguments of ``pathways.trapezes.check_trapezes``, such as ``share`` and
        ``kg_per_m``.

    Returns
    -------
    list[Hung]
        The loads, for ``supports.makers_grids.check_grid`` and ``choose``. A rod that a trapeze
        leaves slack is not in it.
    """
    from .trapezes import check_trapezes

    out = []
    for t, result in check_trapezes(layout, plan=plan, **how):
        for a in result.anchors:
            if a.load_kg > 0:
                name = f"{t.frame.name} {a.name}"
                out.append(Hung(name, t.at.point(a.x_mm, a.y_mm), a.load_kg))
    return out


def in_the_way(layout: Layout, frame: Frame, at: Placement | None = None) -> list[Problem]:
    """What a frame's channels and rods run into: the building, ducts, sprinklers, lights, racks'
    tops, and pathways that pass through it.

    Parameters
    ----------
    layout
        The layout.
    frame
        The frame.
    at
        Where it is, when not in the layout's own coordinates.

    Returns
    -------
    list[Problem]
        One problem for each thing, with the first part of the frame that touches it. The frame's
        name is first in its ``refs``.
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name

    at = at or Placement(0, 0)
    steel: list[Solid] = []
    for m in frame.members:
        half = m.section.width_mm / 2
        steel.append(Solid(m.name, _strip(at.point(*m.start), at.point(*m.end), half),
                           at.z_mm + m.underside_mm, at.z_mm + m.z_mm))  # fmt: skip
    for h in frame.hangers:
        p = at.point(h.x_mm, h.y_mm)
        half = rod(h.size).diameter_mm / 2
        steel.append(Solid(h.name, _strip(p, p, half), at.z_mm + h.bottom_mm, at.z_mm + h.top_mm))
    out: list[Problem] = []

    def hit(thing: Sequence[Solid], what: str = "") -> None:
        for part in touching(steel, thing, slack_mm=1)[:1]:
            name = thing[0].name
            out.append(Problem("frame-clash", f"{part} of {frame.name} runs into {name}{what}.",
                               (frame.name, part, name)))  # fmt: skip

    for k in layout.floor.keepouts:
        high = math.inf if k.z_max_mm is None else k.z_max_mm
        hit([Solid(k.name, bounding_box(k.outline), k.z_min_mm, high)], f" ({k.kind})")
    for w in layout.pathways:
        hit(solids(w))
    for r in layout.racks:
        hit([Solid(rack_name(layout, r), r.box_mm, 0.0, top_mm(r))])
    return out


def _strip(a: tuple[float, float], b: tuple[float, float], half: float) -> Box:
    return (min(a[0], b[0]) - half, min(a[1], b[1]) - half,
            max(a[0], b[0]) + half, max(a[1], b[1]) + half)  # fmt: skip
