"""Where a cable bridge is worth a look in a hall plan's trays (#994).

``bridges`` goes through every place where the row trays or a cross tray meet a backbone tray,
works out which cables go straight on and which turn there, and proposes a
``pathways.bridges.Bridge`` wherever two busy flows cross. ``add_bridges`` marks them on the floor
plan, and ``pathways.bridge_views.drawing`` draws one to scale.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.pod_cables import PodCable, cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> plan = fit_pods(Room(30_000, 20_000), sizes, racks).best
>>> hall = plan.place(Layout(Floor("Hall", rect(0, 0, 30_000, 20_000), ceiling_mm=4000)),
...                   Rack(rack_type("generic-cabinet-42u-600x1070")))
>>> cord = CableLine.custom(3.0, 1, label="MPO cord", min_bend_radius_mm=30)
>>> laid = cabling(plan, hall, [PodCable(TrayAssembly("MPO cord", cord), "NET", "SPINE", 270)])
>>> bridges(laid)  # every cable turns onto the backbone tray, and none crosses another
[]
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace

from ...draw import Circle, Drawing, Layer, Text
from ...pathways.bridge_kits import BridgeKit, kits_for
from ...pathways.bridges import BUSY_PCT, THICKNESS_MM, Cross, Flow, Proposal, propose
from ...pathways.components import carrier_of, sweep_radius
from ...pathways.tray import TRAY_TYPES
from ...spaces.floor import Pathway
from .pod_cables import PodCabling, _Ways

__all__ = ["HallBridge", "add_bridges", "bridges"]

_TRAY = re.compile(r"(.*?)(Row \d+ tray|Corridor \d+ backbone tray(?: [AB])?|Cross tray \d+)")
TOUCH_MM = 1.0


@dataclass(frozen=True, slots=True)
class HallBridge:
    """A bridge proposed in a hall: the ``name`` of the place, the ``tray_tier`` it sits in, its
    center in the building (``at_mm``) and the ``proposal``."""

    name: str
    tray_tier: int
    at_mm: tuple[float, float]
    proposal: Proposal

    @property
    def kits(self) -> list[BridgeKit]:
        """The makers' kits for its two trays; empty when none in the data is that size."""
        cross = self.proposal.bridge.cross
        return kits_for(cross.row_width_mm, cross.backbone_width_mm)


def bridges(cabling: PodCabling, *, busy_pct: float = BUSY_PCT,
            under_mm: float | None = None, thickness_mm: float = THICKNESS_MM,
            over_mm: float | None = None) -> list[HallBridge]:  # fmt: skip
    """The places in a hall where a cable bridge is worth a look. It changes nothing in the plan or
    its fills: a bridge is an optional accessory.

    Parameters
    ----------
    cabling
        The hall's cables in its trays, from ``pod_cables.cabling``.
    busy_pct, under_mm, thickness_mm, over_mm
        As for ``pathways.bridges.propose``.

    Returns
    -------
    list[HallBridge]
        The bridges, the fullest crossing first. One that still doesn't fit says why in its
        proposal's ``problems``.
    """
    out = []
    trays = {w.name: w for w in cabling.layout.pathways}
    turned = cabling.plan.rows.room.turned
    for name, at, along, across in _places(cabling):
        met = [trays[t] for t in (*along, across) if t in trays]
        if len(met) < 2 or across not in trays:
            continue
        cross = _cross(name, met[0], trays[across], turned)
        for tier in sorted({t for n, t in cabling._runs if n in (*along, across)}):
            flows = _flows(cabling, tier, at, along, across, turned)
            got = propose(
                cross,
                flows,
                busy_pct=busy_pct,
                under_mm=under_mm,
                thickness_mm=thickness_mm,
                over_mm=over_mm,
                standard=cabling.standard,
            )
            if got:
                x, y, *_ = cabling.plan.rows.room.in_building((*at, *at))
                out.append(HallBridge(name, tier, (x, y), got))
    return sorted(out, key=lambda b: -b.proposal.before[-1].fill_pct)


def _places(cabling: PodCabling) -> Iterator[
        tuple[str, tuple[float, float], tuple[str, ...], str]]:  # fmt: skip
    """Where trays meet a backbone: the place's name, where it is in the rows' frame, the trays
    that run along the rows there, and the backbone."""
    # bridges are for trays overhead: those under a floor have other names
    found = next(filter(None, (_TRAY.fullmatch(name) for name, _ in cabling._runs)), None)
    if not found:
        return
    prefix = found[1]
    ways = _Ways(cabling.plan, prefix, 0)
    for (m, k), backbone in ways.backbone.items():
        x, which = ways.x[m][k], f" tray {'AB'[k]}" if ways.two else ""
        for n, y in enumerate(ways.y):
            rows = tuple(ways.row[n, 2 * m + s] for s in (0, 1) if (n, 2 * m + s) in ways.row)
            if rows:
                numbers = " and ".join(r.removeprefix(prefix)[4:-5] for r in rows)
                name = f"{prefix}Corridor {m + 1}{which} at Rows {numbers}"
                yield name, (x, y), rows, backbone
        for over, y in zip(ways.over, ways.cross, strict=True):
            name = f"{prefix}Corridor {m + 1}{which} at {over.removeprefix(prefix)}"
            yield name, (x, y), (over,), backbone


def _cross(name: str, along: Pathway, backbone: Pathway, turned: bool) -> Cross:
    radius = max(sweep_radius(w)[0] for w in (along, backbone))
    wide = (along.width_mm, backbone.width_mm)
    carrier = carrier_of(backbone)[0]
    kind = carrier if carrier in TRAY_TYPES else "ladder"
    return Cross(name, *(wide[::-1] if turned else wide), min(along.depth_mm, backbone.depth_mm),
                 radius, kind)  # fmt: skip


def _flows(cabling: PodCabling, tier: int, at: tuple[float, float], along: Sequence[str],
           across: str, turned: bool) -> list[Flow]:  # fmt: skip
    """The cables through one place, by assembly and by the arms they join."""
    arms: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    ends = ("west", "east"), ("north", "south")
    if turned:  # the rows run north to south in the building
        ends = ends[::-1]
    for names, p, (low, high) in ((along, at[0], ends[0]), ((across,), at[1], ends[1])):
        for tray in names:
            for a, b, assembly, n, route, _ in cabling._runs.get((tray, tier), ()):
                if a <= p + TOUCH_MM and b >= p - TOUCH_MM:
                    if a < p - TOUCH_MM:
                        arms[route, assembly][low] += n
                    if b > p + TOUCH_MM:
                        arms[route, assembly][high] += n
    held: Counter[tuple[str, str, str]] = Counter()
    for (_, assembly), by in arms.items():
        if len(by) == 2:
            one, two = sorted(by, key=("west", "north", "east", "south").index)
            held[assembly, one, two] += by[one]
    out = []
    for (assembly, one, two), n in sorted(held.items()):
        x = cabling.assemblies[assembly]
        out.append(Flow(assembly, replace(x.cable, count=n), one, two, head_od_mm=x.grip_od_mm))
    return out


def add_bridges(d: Drawing, found: Iterable[HallBridge], *, layer: str = "bridges") -> Drawing:
    """Mark bridges on a floor plan, numbered in order.

    Parameters
    ----------
    d
        The plan of the cabling's layout, from ``spaces.floor.floor_plan``.
    found
        The bridges.
    layer
        The layer to draw on.

    Returns
    -------
    Drawing
        The plan, with the marks added.
    """
    d.layers.setdefault(layer, Layer(label="Cable bridges"))
    for i, b in enumerate(found, 1):
        cross = b.proposal.bridge.cross
        r = max(cross.reach_mm) * 0.6
        color = "#1b1b1b" if b.proposal.works else "#c0392b"
        says = f"Bridge {i}: {b.name}, tray tier {b.tray_tier}"
        d.add(Circle(*b.at_mm, r, fill="#ffffff", stroke=color, width=r / 8, layer=layer,
                     title=says))  # fmt: skip
        d.add(Text(*b.at_mm, str(i), r, color=color, layer=layer))
    return d
