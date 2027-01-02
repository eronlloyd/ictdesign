"""Cross-connect drawings: rack elevations in a row with the cables between their ports routed
around the racks, computed from a ``Plant``'s cables.

Each cable leaves its port sideways to the channel beside the rack (towards the far end), then
takes an orthogonal route (``draw.route``) through the channels between racks and over their
tops to the far port; parallel runs in a channel are spread apart so no two lie on one another.
Cables carry a ``Meta`` (kind ``cable``) for ``to_svg(interactive=True)``, are colored by
their NetBox ``color`` (else by cable type), and say what they are in their title.
"""

import math
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import cast

from ..draw import (
    INK,
    RACK_UNIT_MM,
    Drawing,
    Group,
    Meta,
    Polyline,
    Style,
    Text,
    Use,
    standard_layers,
    translate,
)
from ..draw.route import nudge, orthogonal, simplify
from ..spaces.keys import cable_key, device_keys, unique_key
from ..spaces.racks import RACK_WIDTH_MM, Rack, elevation
from .connections import Cable, Plant, Side, Termination

GAP_MM = 160.0  # between racks: the channel cables run in
TITLE_MM = 40.0  # above each elevation: the rack's name and the run over the top
CORD_LENGTHS_M = (0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0, 30.0)  # as cords are often sold
SPACING_MM = 3.0  # between parallel cables in a channel
CABLE_COLORS = {"smf": "#d4a017", "mmf": "#2aa3a3", "cat": "#2f6db5", "": "#5f5e58"}


@dataclass(frozen=True, slots=True)
class PortSpot:
    """Where a port is drawn: its center and the rack it is in."""

    x: float
    y: float
    rack: int


def _color(plant: Plant, i: int) -> str:
    cable = plant.cables[i]
    if cable.color:
        return f"#{cable.color.lstrip('#')}"
    kind = cable.cable_type
    for prefix, color in CABLE_COLORS.items():
        if prefix and kind.startswith(prefix):
            return color
    return CABLE_COLORS[""]


def _pairs(plant: Plant, i: int) -> list[tuple[Termination, Termination]]:
    """The port pairs a cable joins: one route for each pair of connectors a lane joins."""
    seen: list[tuple[Termination, Termination]] = []
    for (a, _), (b, _) in plant.lanes(i).items():
        if a in plant.cables[i].a_terminations and (a, b) not in seen:
            seen.append((a, b))
    return seen


def _below(y: float) -> float:
    """The unit line just below a port."""
    return math.ceil(y / RACK_UNIT_MM + 1e-6) * RACK_UNIT_MM


def _channel(here: PortSpot, there: PortSpot, pitch: float) -> int:
    """The channel a cable leaves a port by: towards the far rack, or within one rack, the
    side nearer the two ports (channel n is left of rack n)."""
    if here.rack != there.rack:
        return here.rack + (1 if there.rack > here.rack else 0)
    middle = GAP_MM + here.rack * pitch + RACK_WIDTH_MM / 2
    return here.rack + (1 if (here.x + there.x) / 2 > middle else 0)


def cross_connect(plant: Plant, racks: list[Rack], *, face: str = "front",
                  title: str = "") -> Drawing:  # fmt: skip
    """The racks' ``face`` elevations side by side with every cable whose two ends are both
    drawn on that face routed between them. Cables with an end not shown (a rear port, a rack
    not in the row) are listed in the drawing's description instead.

    Racks, devices, ports and cables carry a ``Meta`` whose id is their key in ``spaces.keys``
    (``rack:B``, ``device:FP-B1``, ``port:FP-B1:front:12``, ``cable:C-01``), each its own.

    Parameters
    ----------
    plant
        The cables.
    racks
        The racks, in row order.
    face
        ``front`` or ``rear``.
    title
        The title.

    Returns
    -------
    Drawing
        The elevations with the cables routed.
    """
    pitch = RACK_WIDTH_MM + GAP_MM
    elevations = [elevation(r, faces=(face,), ports=True, ids=ids)
                  for r, ids in zip(racks, device_keys(racks), strict=True)]  # fmt: skip
    styles: dict[str, Style] = {}
    for e in elevations:
        styles.update(e.styles)
    styles["rack-name"] = Style(color=INK, layer="equipment/labels")
    heights = [e.view[3] + e.view[1] - 6 for e in elevations]  # the rack's own height
    top = max(heights)

    # The rows, and where each port is.
    items: list = []
    spots: dict[Termination, PortSpot] = {}
    port_ids: dict[Termination, str] = {}
    taken: set[str] = set()
    for n, (rack, e) in enumerate(zip(racks, elevations, strict=True)):
        dx = GAP_MM + n * pitch
        # The group is the rack, so the empty rack in it needs no id too.
        inside = (replace(it, meta=Meta())
                 if isinstance(it, Group) and it.meta.kind == "rack" else it
                 for it in e.items)  # fmt: skip
        items.append(Group(tuple(inside), translate(dx, 0), title=rack.label,
                           meta=Meta.of(id=unique_key(f"rack:{rack.name or f'#{n + 1}'}", taken),
                                        kind="rack", name=rack.label)))  # fmt: skip
        items.append(Text(dx + RACK_WIDTH_MM / 2, -TITLE_MM + 4, rack.label, 14,
                          style="rack-name", meta=Meta(part_of=items[-1].meta.id)))  # fmt: skip
        for it in e.items:
            if isinstance(it, Use) and it.meta.kind == "port":
                data = dict(it.meta.data)
                t = Termination(data["device"], cast(Side, data["side"]), data["port"])
                spots[t] = PortSpot(it.transform.e + dx, it.transform.f, n)
                port_ids[t] = it.meta.id

    # Racks are obstacles from their name down; the channels and the run over the top are free.
    boxes = [(GAP_MM + n * pitch, -TITLE_MM + 10, RACK_WIDTH_MM, h + TITLE_MM - 10)
             for n, h in enumerate(heights)]  # fmt: skip
    channels = [GAP_MM / 2 + n * pitch for n in range(len(racks) + 1)]
    routes, drawn, missing = [], [], []
    for i in range(len(plant.cables)):
        for a, b in _pairs(plant, i):
            sa, sb = spots.get(a), spots.get(b)
            if sa is None or sb is None:
                missing.append(f"cable {i + 1} ({a} to {b})")
                continue
            ca, cb = channels[_channel(sa, sb, pitch)], channels[_channel(sb, sa, pitch)]
            # Drop from the port to the unit line below it, run along it to the channel, and
            # route from there; the runs along unit lines are spread apart like the rest.
            ya, yb = _below(sa.y), _below(sb.y)
            middle = orthogonal((ca, ya), (cb, yb), boxes, margin=GAP_MM / 4,
                                lines=(channels, [-TITLE_MM + 2]))  # fmt: skip
            routes.append(simplify([(sa.x, sa.y), (sa.x, ya), *middle, (sb.x, yb),
                                    (sb.x, sb.y)]))  # fmt: skip
            drawn.append((i, a, b))
    # A cable's key; one with several runs on this face has them all under it.
    cable_ids = {i: unique_key(cable_key(plant.cables[i]), taken)
                 for i in sorted({i for i, *_ in drawn})}  # fmt: skip
    for points, (i, a, b) in zip(nudge(routes, SPACING_MM), drawn, strict=True):
        cable = plant.cables[i]
        length = cable.cable_length
        what = cable.label or (cable.assembly.name if cable.assembly else cable.cable_type)
        bits = [f"Cable {i + 1}", what, f"{a} to {b}"]
        if length:
            bits.append(f"{length[0]:g} {length[1]}")
        items.append(Polyline(tuple(points), stroke=_color(plant, i), width=1.2, layer="cabling",
                              title=" · ".join(b for b in bits if b),
                              meta=Meta(cable_ids[i], "cable",
                                        (("a", str(a)), ("b", str(b)), ("status", cable.status)),
                                        joins=(port_ids[a], port_ids[b]))))  # fmt: skip

    width = GAP_MM + len(racks) * pitch
    high = min([-TITLE_MM, *(y for r in routes for _, y in r)]) - 6
    desc = f"{len(drawn)} cable runs between {len(racks)} racks, {face} face."
    if missing:
        more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
        desc += f" Not drawn (an end is not on this face): {', '.join(missing[:5])}{more}."
    d = Drawing(view=(0, high, width, top - high + 10), units="mm", stroke=0.35,
                font=9.0, title=title or f"Cross-connects, {face}", desc=desc,
                styles=styles, layers=standard_layers())  # fmt: skip
    d.add(*items)
    return d


def drawn_length_m(plant: Plant, racks: list[Rack], cable: Cable, *,
                   face: str = "front") -> float | None:  # fmt: skip
    """How long a cable is along the way ``cross_connect`` draws it: sideways to the channel
    beside the rack, along it and over the tops. It has no slack and no depth, so a cord is ordered
    longer.

    Parameters
    ----------
    plant
        The devices.
    racks
        The racks, in row order.
    cable
        The cable; the plant doesn't need to have it.
    face
        ``front`` or ``rear``.

    Returns
    -------
    float or None
        The length in meters; the longest run of a cable with several. None when an end is not on
        that face.
    """
    d = cross_connect(Plant(plant.devices, [cable]), racks, face=face)
    runs = [i.points for i in d.items if isinstance(i, Polyline) and i.meta.kind == "cable"]
    return max((sum(math.dist(a, b) for a, b in pairwise(r)) / 1000 for r in runs), default=None)


def cord_length_m(way_m: float, *, slack_m: float = 0.5) -> float:
    """The usual cord length to order for a way: the shortest of ``CORD_LENGTHS_M`` that leaves
    ``slack_m`` over, or whole meters past the longest.

    Parameters
    ----------
    way_m
        The way the cord goes, such as ``drawn_length_m``.
    slack_m
        What it should have over, for the depth of the rack and a bend at each end.

    Returns
    -------
    float
        The length in meters.

    Examples
    --------
    >>> cord_length_m(0.3), cord_length_m(1.6), cord_length_m(40)
    (1.0, 3.0, 41.0)
    """
    least = way_m + slack_m
    return next((m for m in CORD_LENGTHS_M if m >= least), float(math.ceil(least)))


__all__ = ["CORD_LENGTHS_M", "cord_length_m", "cross_connect", "drawn_length_m"]
