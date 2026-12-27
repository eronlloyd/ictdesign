"""The equipment layer (#605, R12): ports, panels and the paths inside a cabinet.

``routing.build`` ends every drop at the cabinet's top (its rack node, ``rack:A01``). ``equip``
carries the graph on into the cabinet, port by port:

* The cabinet's top becomes a passing point (``rack:A01/top``); the rack node stays, so cables
  to the cabinet as a whole still end there, joined to the top by a ``cabinet`` edge of 0 mm.
* Each port of each racked device (its front ports, rear ports and interfaces, as
  ``Device.ports_type`` lists them, modules included) is a node of its own, an end a route can
  start or stop at: ``rack:A01/PP-A/front/1`` (rack, device, face, port).
* A **vertical manager** (``Manager``) beside the cabinet carries cables from the top down to
  each device's height: in at its top round a sweep of half its width, down its length
  (``manager`` edges, one between each pair of device heights) and out through its fingers to
  each port, turning round the finger radius it gives. A cabinet with no manager routes down
  its own side, inside the rails, in free air (no radius claimed).

A port sits on its device's face, spread across the rails in the order NetBox lists the ports,
at the device's middle height: its units from the rack's lowest unit, the rails centered in
the cabinet's height. Routes between ports then take ``routing.shortest`` like any other, with
their lengths, bends and narratives.

>>> from ictdesign.routing import build, shortest
>>> from ictdesign.routing.catalog import _cab, _room, _tray
>>> from ictdesign.spaces.racks import Device, device_type
>>> lay = _room()
>>> for name, x in (("A01", 1000), ("A02", 4000)):
...     _cab(lay, name, x, 1000).rack.devices.append(
...         Device(device_type("patch-panel-24-1u"), 30, name="PP"))
>>> lay.pathways.append(_tray("T", ((800, 2200), (5000, 2200)), 2400))
>>> g = equip(build(lay), lay, [Manager("VCM-A01", "rack:A01")])
>>> r = shortest(g, "rack:A01/PP/front/1", "rack:A02/PP/front/24")
>>> [(e.kind, e.key) for e in r.edges[:2]]
[('cabinet', 'rack:A01/PP'), ('manager', 'VCM-A01')]
>>> r.edges[0].radius_mm, r.edges[1].radius_mm  # round the manager's fingers, half its width
(75, 75)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..draw import RACK_UNIT_MM
from ..spaces.floor import Layout
from ..spaces.keys import rack_key
from ..spaces.racks import rack_height
from .graph import Edge, Graph, Node, RoutingError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.racks import Device


RAIL_SPAN_MM = 450.0  # across the rails, where a 19 in panel's ports are spread (EIA/ECA-310)
SIDES = ("left", "right")


@dataclass(frozen=True, slots=True)
class Manager:
    """A vertical cable manager beside cabinet ``rack`` (its key), on its ``side`` (``left`` or
    ``right``, looking at its front), ``width_mm`` wide, with fingers that turn cables round
    ``finger_radius_mm`` (None: half the width)."""

    name: str
    rack: str
    side: str = "left"
    width_mm: float = 150.0
    finger_radius_mm: float | None = None

    def __post_init__(self):
        if self.side not in SIDES:
            raise RoutingError(f"Manager {self.name}: side is left or right.")
        if self.width_mm <= 0:
            raise RoutingError(f"Manager {self.name}: width_mm must be more than 0.")

    @property
    def radius_mm(self) -> float:
        return self.width_mm / 2 if self.finger_radius_mm is None else self.finger_radius_mm


def ports(device: Device) -> list[tuple[str, str]]:
    """A racked device's ports as (face, name), in NetBox's order: front ports, then rear ports,
    then interfaces (on its face)."""
    t = device.ports_type
    out = [("front", n) for p in t.front_ports for n in p.names()]
    out += [("rear", n) for p in t.rear_ports for n in p.names()]
    out += [(device.face, n) for i in t.interfaces for n in i.names()]
    return out


def _i(p) -> tuple[int, int, int]:
    return round(p[0]), round(p[1]), round(p[2])


def equip(graph: Graph, layout: Layout, managers: Sequence[Manager] = ()) -> Graph:
    """``graph`` carried into each cabinet of ``layout`` with racked devices: a node for every
    port and the paths to it, through the cabinet's vertical manager where it has one; see
    the module.

    Parameters
    ----------
    graph
        The routing graph of ``layout`` (``routing.build``).
    layout
        The layout, with devices in its racks.
    managers
        The vertical managers, at most one for each cabinet.

    Returns
    -------
    Graph
        A new graph: the same nodes and edges, the cabinets' tops made passing points, and the
        equipment layer added. Its stamp covers it all.

    Raises
    ------
    RoutingError
        If a manager names a cabinet that is not in the graph, or two name one cabinet.
    """
    by_rack: dict[str, Manager] = {}
    for mg in managers:
        if mg.rack not in graph.nodes or graph.nodes[mg.rack].kind != "rack":
            raise RoutingError(f"Manager {mg.name} is beside {mg.rack}, which is not a rack here.")
        if mg.rack in by_rack:
            other = by_rack[mg.rack].name
            raise RoutingError(f"Two managers beside {mg.rack}: {other}, {mg.name}.")
        by_rack[mg.rack] = mg
    nodes = dict(graph.nodes)
    edges = list(graph.edges)

    def edge(a: str, b: str, kind: str, key: str, length: float, points, **kw) -> None:
        if b < a:
            a, b, points = b, a, list(reversed(points))
        edges.append(Edge(a, b, kind, key, round(length), points=tuple(_i(p) for p in points),
                          **kw))  # fmt: skip

    for pr in layout.racks:
        key = rack_key(layout, pr)
        devices = [d for d in pr.rack.devices if d.position is not None and ports(d)]
        if key not in graph.nodes or not devices:
            continue
        # each place a drop lands on the cabinet's top becomes a passing point of its own
        lands: dict[tuple, list[Edge]] = {}
        for e in graph.edges_at(key):
            land = e.points[0] if e.a == key else e.points[-1]
            lands.setdefault(tuple(land), []).append(e)
        tops: list[tuple[str, tuple]] = []
        for n, (land, es) in enumerate(sorted(lands.items())):
            top = f"{key}/top" if n == 0 else f"{key}/top#{n + 1}"
            nodes[top] = Node(top, "joint", _i(land))
            moving = {id(e) for e in es}
            edges[:] = [_moved(e, key, top) if id(e) in moving else e for e in edges]
            # 0 mm on: the cabinet's top, ending a drop as it did before the cabinet was equipped
            edge(key, top, "cabinet", key, 0, [(land[0], land[1], land[2] - 1), land])
            tops.append((top, land))
        rt = pr.rack.rack_type
        height = rack_height(rt).mm
        rails = (height - rt.u_height * RACK_UNIT_MM) / 2  # the rails centered in the height
        (fa, fb), (bx0, by0, bx1, by1) = pr.front_edge, pr.box_mm
        span = math.dist(fa, fb)
        ux, uy = (fb[0] - fa[0]) / span, (fb[1] - fa[1]) / span  # across the front, left to right
        cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        nx, ny = (fa[0] + fb[0]) / 2 - cx, (fa[1] + fb[1]) / 2 - cy  # center to the front
        half = math.hypot(nx, ny)
        nx, ny = nx / half, ny / half
        m = by_rack.get(key)
        sign = -1 if (m.side if m else "left") == "left" else 1
        off = span / 2 + (m.width_mm / 2 if m else -60.0)  # beside the cabinet, or inside it
        down_x, down_y = cx + sign * ux * off, cy + sign * uy * off
        name = m.name if m else f"{key} side"
        heights = sorted({rails + ((d.position or 0) - rt.starting_unit
                                   + d.device_type.u_height / 2) * RACK_UNIT_MM
                          for d in devices})  # fmt: skip
        r = m.radius_mm if m else None
        bend = r if r is not None else 50.0  # free air inside the cabinet: drawn round 50 mm
        low = max(heights) + bend  # down far enough that the top device's sweep is whole
        entry = f"{key}/{name}/top"
        for top, land in tops:
            # in at the top: down off the drop, across to the manager, down it, each turn swept
            across = math.dist(land[:2], (down_x, down_y))
            hx, hy = ((down_x - land[0]) / across, (down_y - land[1]) / across) if across \
                else (ux * sign, uy * sign)  # fmt: skip
            b1 = min(bend, across / 2) if across else 0.0
            arc1 = _arc(land, (0, 0, -1), (hx, hy, 0), b1)
            s1 = arc1[-1]
            arc2 = _arc((down_x - hx * b1, down_y - hy * b1, s1[2]), (hx, hy, 0), (0, 0, -1), b1)
            z_in = min(arc2[-1][2], low) if entry not in nodes else nodes[entry].at[2]
            arc2.append((down_x, down_y, z_in))
            nodes.setdefault(entry, Node(entry, "joint", _i(arc2[-1])))
            edge(top, entry, "manager", name, b1 * math.pi + max(across - 2 * b1, 0.0)
                 + max(s1[2] - b1 - z_in, 0.0), [*arc1, *arc2], turn_deg=90,
                 radius_mm=None if r is None else math.floor(b1), plane="vertical",
                 rise_mm=-round(land[2] - z_in))  # fmt: skip
        prev, pz = entry, float(nodes[entry].at[2])
        level: dict[float, str] = {}
        for z in sorted(heights, reverse=True):
            zl = min(z + bend, pz)  # where its cables leave the manager, a sweep above the port
            if pz - zl < 1:  # at the manager's top: they leave where they came in
                level[z] = prev
                continue
            nid = f"{key}/{name}/{round(z)}"
            nodes[nid] = Node(nid, "joint", _i((down_x, down_y, zl)))
            edge(prev, nid, "manager", name, pz - zl, [(down_x, down_y, pz), (down_x, down_y, zl)],
                 plane="vertical", rise_mm=-round(pz - zl))  # fmt: skip
            prev, pz, level[z] = nid, zl, nid
        for d in devices:
            z = rails + ((d.position or 0) - rt.starting_unit
                         + d.device_type.u_height / 2) * RACK_UNIT_MM  # fmt: skip
            start = nodes[level[z]].at
            listed = ports(d)
            for face in ("front", "rear"):
                on = [p for f, p in listed if f == face]
                depth = half if face == "front" else -half
                for k, port in enumerate(on):
                    t = -RAIL_SPAN_MM / 2 + RAIL_SPAN_MM * (k + 0.5) / len(on)
                    px, py = cx + ux * t + nx * depth, cy + uy * t + ny * depth
                    reach = math.dist(start[:2], (px, py))
                    qx, qy = (px - start[0]) / reach, (py - start[1]) / reach
                    b2 = min(bend, start[2] - z, reach)
                    arc = _arc(start, (0, 0, -1), (qx, qy, 0), b2)
                    pid = f"{key}/{d.label}/{face}/{port}"
                    nodes[pid] = Node(pid, "rack", _i((px, py, arc[-1][2])))
                    edge(level[z], pid, "cabinet", f"{key}/{d.label}",
                         b2 * math.pi / 2 + reach - b2, [*arc, (px, py, arc[-1][2])],
                         turn_deg=90, radius_mm=None if r is None else math.floor(b2),
                         plane="vertical", rise_mm=-round(b2))  # fmt: skip
    edges.sort(key=lambda e: (e.a, e.b, e.kind, e.key))
    return Graph(dict(sorted(nodes.items())), tuple(edges), graph.inputs + "+equipment",
                 graph.names)  # fmt: skip


def _arc(s, d1, d2, r: float) -> list[tuple[float, float, float]]:
    """A quarter turn of radius ``r`` from point ``s``, going ``d1``, to going ``d2`` (unit,
    at right angles), every 15 degrees."""
    out = []
    for k in range(7):
        t = math.radians(15 * k)
        a, b = r * math.sin(t), r * (1 - math.cos(t))
        out.append(tuple(s[i] + d1[i] * a + d2[i] * b for i in range(3)))
    return out


def _moved(e: Edge, old: str, new: str) -> Edge:
    """``e`` with its end at node ``old`` moved to ``new``."""
    if old not in (e.a, e.b):
        return e
    from dataclasses import replace

    a, b = (new if e.a == old else e.a), (new if e.b == old else e.b)
    pts = e.points
    if b < a:
        a, b, pts = b, a, tuple(reversed(pts))
    return replace(e, a=a, b=b, points=pts)


__all__ = ["RAIL_SPAN_MM", "SIDES", "Manager", "equip", "ports"]
