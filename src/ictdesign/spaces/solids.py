"""A layout as solids: one plain description of its 3D geometry, with no dependency, for the
IFC export, the TopologicPy cells and any 3D view.

``solids(layout)`` gives, in a fixed order, a ``Solid`` for each space, keepout, rack, straight
pathway run and aisle containment. Each has the stable key of what it stands for
(``spaces.keys``), a ``kind``, a name, its attributes, and one shape, in the 3D frame of
``spaces.frame`` (mm, x east, y north, z up from the project datum):

* ``extrusion``: a plan ``outline`` from ``z0`` to ``z1`` (spaces to their ceiling, keepouts
  over their height range, containment up to its roof);
* ``box``: a rack's footprint from its front-left corner (``origin``), ``size`` along its
  right, its depth and up, turned ``rotation_deg`` counterclockwise from east (its right is
  east for a rack facing south);
* ``sweep``: a pathway run, a ``width`` by ``depth`` rectangle along ``start`` to ``end`` at
  its underside.

Heights come from ``racks.rack_height`` and ``Layout.ceiling``.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("TR", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 1000, 500,
...           facing="east")  # doctest: +ELLIPSIS
PlacedRack(...)
>>> lay.pathways.append(Pathway("Tray", ((500, 2500), (3500, 2500)), elevation_mm=2400))
>>> for s in solids(lay):
...     print(s.kind, s.key, s.shape, s.origin, s.size, s.rotation_deg)
rack rack:A01 box (2070.0, -1100.0, 0.0) (600.0, 1070.0, 2000.0) 90.0
pathway pathway:Tray:1 sweep (500.0, -2500.0, 2400.0) (3000.0, 300.0, 100.0) 0.0
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..precision import snap
from .frame import world

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .floor import Layout, PlacedRack

__all__ = ["Solid", "solids", "corners"]

Point3 = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Solid:
    """One solid of a layout: see the module's description of each ``shape``."""

    key: str
    kind: str  # space, keepout, rack, pathway, containment
    name: str
    shape: str  # extrusion, box, sweep
    origin: Point3 = (0.0, 0.0, 0.0)
    size: Point3 = (0.0, 0.0, 0.0)  # box: along its right, depth, up; sweep: length, w, d
    rotation_deg: float = 0.0
    outline: tuple[tuple[float, float], ...] = ()
    z0: float = 0.0
    z1: float = 0.0
    start: Point3 = (0.0, 0.0, 0.0)
    end: Point3 = (0.0, 0.0, 0.0)
    attributes: tuple[tuple[str, Any], ...] = ()

    @property
    def bounds(self) -> tuple[Point3, Point3]:
        """The lowest and highest corners of the box around it."""
        pts = corners(self)
        return (tuple(min(p[i] for p in pts) for i in range(3)),  # type: ignore[return-value]
                tuple(max(p[i] for p in pts) for i in range(3)))  # fmt: skip


def _r(v: float) -> float:
    return snap(v) + 0.0


def corners(s: Solid) -> list[Point3]:
    """The corners of a solid (its outline at the bottom and top for an extrusion)."""
    if s.shape == "extrusion":
        return [(x, y, z) for z in (s.z0, s.z1) for x, y in s.outline]
    if s.shape == "box":
        a = math.radians(s.rotation_deg)
        ux, uy = math.cos(a), math.sin(a)  # along its right
        bx, by = -uy, ux  # to its rear: its right turned counterclockwise, in the 3D frame
        (ox, oy, oz), (w, d, h) = s.origin, s.size
        return [(_r(ox + u * w * ux + t * d * bx), _r(oy + u * w * uy + t * d * by), _r(oz + z))
                for z in (0.0, h) for u, t in ((0, 0), (1, 0), (1, 1), (0, 1))]  # fmt: skip
    (x0, y0, z0), (x1, y1, _) = s.start, s.end
    length, w, d = s.size
    nx, ny = (-(y1 - y0) / length, (x1 - x0) / length) if length else (0.0, 1.0)
    return [(_r(x + k * w / 2 * nx), _r(y + k * w / 2 * ny), _r(z0 + z))
            for z in (0.0, d) for x, y in ((x0, y0), (x1, y1)) for k in (-1, 1)]  # fmt: skip


def _rack(layout: Layout, p: PlacedRack) -> Solid:
    from .keys import rack_key
    from .rack_views import frame

    f = frame(p.rack.rack_type)
    (fx, fy), right, _ = p._axes()
    ox, oy, oz = world(layout.floor, fx, fy)
    rotation = math.degrees(math.atan2(-right[1], right[0])) % 360.0
    return Solid(rack_key(layout, p), "rack", layout.label(p), "box", (_r(ox), _r(oy), _r(oz)),
                 (f.width_mm, f.depth_mm, f.height_mm), _r(rotation) % 360.0,
                 attributes=(("facility_id", p.facility_id), ("facing", p.facing),
                             ("status", p.status), ("row", p.group.name if p.group else ""),
                             ("phase", p.tags[0] if p.tags else ""),
                             ("space", p.space.name if p.space else "")))  # fmt: skip


def solids(layout: Layout) -> list[Solid]:
    """The layout's spaces, keepouts, racks, pathway runs and containment as solids."""
    from .keys import containment_key, keepout_key, run_key, space_key

    fl = layout.floor

    def outline(points) -> tuple[tuple[float, float], ...]:
        return tuple((_r(x), _r(-y)) for x, y in points)

    out: list[Solid] = []
    for s in layout.spaces:
        out.append(Solid(space_key(s), "space", s.name, "extrusion", outline=outline(s.outline),
                         z0=_r(fl.elevation_mm + s.floor_mm),
                         z1=_r(fl.elevation_mm + layout.ceiling(s)),
                         attributes=(("kind", s.kind),
                                     ("parent", s.parent.name if s.parent else ""))))  # fmt: skip
    for k in fl.keepouts:
        top = fl.ceiling_mm if k.z_max_mm is None else k.z_max_mm
        out.append(Solid(keepout_key(k), "keepout", k.name, "extrusion",
                         outline=outline(k.outline), z0=_r(fl.elevation_mm + k.z_min_mm),
                         z1=_r(fl.elevation_mm + top),
                         attributes=(("kind", k.kind),)))  # fmt: skip
    out += [_rack(layout, p) for p in layout.racks]
    for w in layout.pathways:
        for n, (a, b) in enumerate(pairwise(w.points), 1):
            start = world(fl, a[0], a[1], w.elevation_mm)
            end = world(fl, b[0], b[1], w.elevation_mm)
            length = _r(math.dist(start, end))
            out.append(Solid(run_key(w, n), "pathway", f"{w.name}, run {n}", "sweep",
                             origin=start, size=(length, float(w.width_mm), float(w.depth_mm)),
                             rotation_deg=_r(math.degrees(math.atan2(end[1] - start[1],
                                                                     end[0] - start[0])) % 360),
                             start=start, end=end,
                             attributes=(("service", w.service), ("kind", w.kind),
                                         ("carrier", w.carrier),
                                         ("product", w.product))))  # fmt: skip
    for c in layout.containment:
        box = c.box(layout)
        if box is None:
            continue
        x0, y0, x1, y1 = box
        out.append(Solid(containment_key(c), "containment", c.label, "extrusion",
                         outline=outline(((x0, y0), (x1, y0), (x1, y1), (x0, y1))),
                         z0=_r(fl.elevation_mm), z1=_r(fl.elevation_mm + c.top_mm(layout)),
                         attributes=(("kind", c.kind), ("roof", c.roof),
                                     ("doors", c.doors))))  # fmt: skip
    return out
