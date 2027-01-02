"""The cables between the racks of a room plan: where they run on the floor, and whether each can
be that short.

``spaces.placing`` has the racks and ``ictdesign.design`` has what is in them. A cable names its
devices, not a place, so when a rack moves its cables go with it. ``links`` finds them again:

>>> from ictdesign.design import from_text
>>> from ictdesign.spaces import placing
>>> plan = placing.from_text('''
... room TR-1, 12 ft x 10 ft
... rack R1, generic-2-post-45u, facing south
...   left 2 ft from west wall
...   rear 3 ft from north wall
... rack R2, generic-2-post-45u, facing south
...   left 4 ft from R1 right
...   front aligned with R1 front
... ''')
>>> racks = from_text('''
... rack R1, generic-2-post-45u
... U42 PP-1, patch-panel-24-1u
... rack R2, generic-2-post-45u
... U40 SW-1, switch-48-1u
... PP-1 1 to SW-1 interface 1, cat6a, 1 m
... PP-1 2 to SW-1 interface 2, cat6a, 5 m
... ''')
>>> [(link.a, link.b, len(link.cables)) for link in links(plan, racks)]
[('R1', 'R2', 2)]
>>> print(check_links(plan, racks)[0].message)
The cable “PP-1 1 to SW-1 interface 1, cat6a, 1 m” is too short: R1 and R2 stand 48 in apart.

``link_shapes`` draws them over the plan's drawing, around what stands between the racks.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from math import hypot

from ..cabling.assemblies import LENGTH_UNITS
from ..cabling.patching import CrossConnect, describe_cable
from ..design import Design, cross_connect
from ..draw import Circle, Meta, Polyline, Text
from ..draw.route import nudge, orthogonal, simplify
from ..problems import Problem
from .placing import RoomPlan, fmt, positions

Point = tuple[float, float]
Box = tuple[float, float, float, float]

__all__ = ["Link", "check_links", "link_shapes", "links"]

COLOR = "#0b7285"
WIDTH_MM = 18.0
SPACING_MM = 45.0  # between links that run side by side
MARGIN_MM = 75.0  # from what they go around


@dataclass(frozen=True, slots=True)
class Link:
    """The cables between two racks: the racks in the plan's order, the cables' places in the
    design's ``cables``, and how far apart the racks stand, side to side on the floor."""

    a: str
    b: str
    cables: tuple[int, ...]
    gap_mm: float


def links(plan: RoomPlan, design: Design | CrossConnect) -> list[Link]:
    """The cables between each two racks of a room, in the order of the plan.

    Parameters
    ----------
    plan
        The room.
    design
        What is in its racks, which go by the same names, and the cables: a ``Design``, or its
        ``cross_connect`` when you have read it already.

    Returns
    -------
    list[Link]
        One for each two racks with a cable between them. Cables inside a rack, or to one that isn't
        in the room, are left out.
    """
    if isinstance(design, Design) and not design.cables:
        return []
    boxes = positions(plan)
    order = [i.name for i in plan.items if i.kind == "rack"]
    xc = _read(design)
    rack_of = {d.label: r.name for r in xc.racks for d in r.devices}
    found: dict[tuple[str, str], list[int]] = {}
    for i, cable in enumerate(xc.plant.cables):
        on = {rack_of.get(t.device, "") for t in (*cable.a_terminations, *cable.b_terminations)}
        if len(on) == 2 and on <= set(order):
            a, b = sorted(on, key=order.index)
            found.setdefault((a, b), []).append(i)
    out = []
    for a, b in sorted(found, key=lambda pair: (order.index(pair[0]), order.index(pair[1]))):
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = boxes[a], boxes[b]
        gap = hypot(max(bx0 - ax1, ax0 - bx1, 0.0), max(by0 - ay1, ay0 - by1, 0.0))
        out.append(Link(a, b, tuple(found[a, b]), gap))
    return out


def _read(design: Design | CrossConnect) -> CrossConnect:
    return cross_connect(design) if isinstance(design, Design) else design


def check_links(plan: RoomPlan, design: Design | CrossConnect) -> list[Problem]:
    """The cables that can't reach: those shorter than the gap between their racks.

    That is the least a cable needs, in a straight line from one rack's side to the other's. One
    that passes may still be short once it goes up, over and down.

    Parameters
    ----------
    plan
        The room.
    design
        What is in its racks, and the cables.

    Returns
    -------
    list[Problem]
        An error for each, its ``refs`` the cable's place in the design's ``cables``.
    """
    if isinstance(design, Design) and not design.cables:
        return []
    xc = _read(design)
    cables, found = xc.plant.cables, []
    for link in links(plan, xc):
        for i in link.cables:
            length = cables[i].cable_length
            if length and length[0] * LENGTH_UNITS[length[1]] * 1000 < link.gap_mm:
                found.append(Problem(
                    "length", f"The cable “{describe_cable(cables[i])}” is too short: {link.a} and "
                    f"{link.b} stand {fmt(link.gap_mm)} apart.", (i,)))  # fmt: skip
    return found


def link_shapes(plan: RoomPlan, design: Design | CrossConnect) -> list[Polyline | Circle | Text]:
    """The links as shapes for the plan's drawing, in millimeters: a line from rack to rack, around
    the other items on the floor, with how many cables it is. It shows what is connected, not the
    way the cables are laid.

    Each has a ``Meta`` of kind ``link``, with its racks as ``a`` and ``b`` and its ``cables``.

    Parameters
    ----------
    plan
        The room.
    design
        What is in its racks, and the cables.

    Returns
    -------
    list[Polyline | Circle | Text]
        The shapes, to add to ``placing.drawing(plan)``.
    """
    found, boxes = links(plan, design), positions(plan)
    floor = {n: b for n, b in boxes.items() if not plan.item(n).is_tray}
    around = [(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in floor.values()]
    w, d, far = plan.width_mm, plan.depth_mm, max(plan.width_mm, plan.depth_mm)
    walls = [(-far, -far, far, d + 2 * far), (w, -far, far, d + 2 * far),
             (-far, -far, w + 2 * far, far), (-far, d, w + 2 * far, far)]  # fmt: skip
    routes = []
    for link in found:
        (a, out_a), (b, out_b) = (_way_out(plan, n, floor) for n in (link.a, link.b))
        try:
            between = orthogonal(out_a, out_b, [*around, *walls], margin=MARGIN_MM)
        except ValueError:  # nothing gets through
            between = [out_a, out_b]
        routes.append(simplify([a, *between, b]))
    out: list[Polyline | Circle | Text] = []
    for link, route in zip(found, nudge(routes, SPACING_MM), strict=True):
        n = len(link.cables)
        said = f"{n} cable{'s' * (n != 1)}"
        meta = Meta.of(id=f"link-{link.a}-{link.b}", kind="link", a=link.a, b=link.b,
                       cables=str(n))  # fmt: skip
        out.append(Polyline(tuple(route), stroke=COLOR, width=WIDTH_MM, layer="cabling",
                            title=f"{said} between {link.a} and {link.b}", meta=meta))  # fmt: skip
        out += [Circle(x, y, 1.5 * WIDTH_MM, fill=COLOR, layer="cabling")
                for x, y in (route[0], route[-1])]  # fmt: skip
        (x0, y0), (x1, y1) = max(pairwise(route),
                                 key=lambda run: abs(run[0][0] - run[1][0])
                                 + abs(run[0][1] - run[1][1]))  # fmt: skip
        out.append(Text((x0 + x1) / 2, (y0 + y1) / 2, str(n), 80, color=COLOR, halo="#ffffff",
                        layer="cabling/labels"))  # fmt: skip
    return out


def _way_out(plan: RoomPlan, name: str, floor: dict[str, Box]) -> tuple[Point, Point]:
    """Where a link starts in a rack, and the first place outside it: behind it, or else beside or
    before it, where nothing stands."""
    it, (x0, y0, x1, y1) = plan.item(name), floor[name]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ways = {"north": ((cx, y0), (0, -1)), "south": ((cx, y1), (0, 1)),
            "west": ((x0, cy), (-1, 0)), "east": ((x1, cy), (1, 0))}  # fmt: skip
    found = []
    for edge in ("rear", "left", "right", "front"):
        (x, y), (dx, dy) = ways[it.side(edge)]
        # A little inside its edge, clear of its name in the middle.
        start = x - dx * (x1 - x0) / 8, y - dy * (y1 - y0) / 8
        out = x + dx * MARGIN_MM, y + dy * MARGIN_MM
        inside = 0 < out[0] < plan.width_mm and 0 < out[1] < plan.depth_mm
        taken = any(b[0] < out[0] < b[2] and b[1] < out[1] < b[3] for b in floor.values())
        if inside and not taken:
            return start, out
        found.append((start, out))
    return found[0]
