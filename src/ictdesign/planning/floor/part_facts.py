"""What one cabinet or one tray of a planned hall is, to show when somebody points at it (#980).

A plan of a hall has hundreds of cabinets and dozens of trays, and no room to write beside each
what it is. ``part_facts`` says it of one: a cabinet's pod, place and size, what it draws, and its
cables with their lengths; a tray's size and height, and how full it gets. ``joined`` are the other
parts that it has to do with, so that a page can mark the trays that a cabinet's cables lie in.

Parts go by the ids that ``hall_results.plan`` gives them (``spaces.keys``), which a drawing keeps
in SVG as ``data-id``.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> found = search(**hall.request())
>>> made = finish(hall, found.designs[:1], joins=False)[0]
>>> cabinet = part_facts(made, "rack:P01-SU03-GPU2")
>>> print(cabinet.title, *(f"{k}: {v}" for k, v in cabinet.facts[:3]), sep="\\n")
P01-SU03-GPU2
What it is: GPU2, scalable unit 3 of pod 1
Place: Row 2, position 5
Size: 600 × 1,070 mm, 2,000 mm high, 42U
>>> print(*cabinet.cables, sep="\\n")
72 MPO cord to NET, 3.06 m
>>> tray = part_facts(made, "pathway:Row 5 tray")
>>> print(*(f"{k}: {v}" for k, v in tray.facts), sep="\\n")
What it is: Wire basket tray, overhead
Size: 609.6 mm wide, 152.4 mm deep
Underside: 2,700 mm over the floor
Length: 6.92 m
Fullest place: 8.8 % full, 50 % at most: 1,152 MPO cord
Cabinets with cables in it: 12
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
from math import dist
from typing import TYPE_CHECKING

from ...precision import fmt
from ...spaces.keys import pathway_key, rack_key
from .rules import RuleError

if TYPE_CHECKING:
    from ...routing.tray_study import TierFill
    from ...spaces.floor import Pathway, PlacedRack
    from .hall_results import Finished
    from .pod_cables import PodCabling
    from .pods import PodCabinet

_CARRIERS = {
    "ladder": "Ladder tray",
    "ventilated": "Ventilated tray",
    "solid": "Solid-bottom tray",
    "channel": "Channel tray",
    "basket": "Wire basket tray",
    "runway": "Cable runway",
    "raceway": "Fiber raceway",
}

__all__ = ["CableFact", "PartFacts", "part_facts"]


@dataclass(frozen=True, slots=True)
class CableFact:
    """Cables of one ``assembly`` and ``fabric`` between a cabinet and the cabinets of one kind,
    ``to``: how many (``quantity``), to how many of them (``cabinets``), and the shortest and the
    longest, with both drops and the slack."""

    assembly: str
    fabric: str
    to: str
    quantity: int
    cabinets: int
    shortest_m: float
    longest_m: float

    def __str__(self) -> str:
        short, long = (fmt(x, "length_m") for x in (self.shortest_m, self.longest_m))
        length = long if short == long else f"{short} to {long}"
        each = f"{self.cabinets} {self.to}" if self.cabinets > 1 else self.to
        fabric = f" ({self.fabric})" if self.fabric else ""
        return f"{self.quantity:,} {self.assembly}{fabric} to {each}, {length}"


@dataclass(frozen=True, slots=True)
class PartFacts:
    """A part of a plan: its ``id``, its ``kind`` (``"cabinet"`` or ``"tray"``), its name
    (``title``), and what is known of it, each fact with what it is about. ``cables`` are a
    cabinet's. ``joined`` are the ids of the trays that its cables lie in and the cabinets at their
    other ends or, for a tray, of the cabinets whose cables lie in it."""

    id: str
    kind: str
    title: str
    facts: tuple[tuple[str, str], ...]
    cables: tuple[CableFact, ...] = ()
    joined: tuple[str, ...] = ()


def part_facts(made: Finished, part: str) -> PartFacts:
    """What a cabinet or a tray of a hall's layout is.

    Parameters
    ----------
    made
        The layout, as ``hall_results.finish`` gives it.
    part
        The part's id on its plan, such as ``"rack:P01-SU03-GPU2"`` or ``"pathway:Row 5 tray"``.

    Returns
    -------
    PartFacts
        What is known of it. What the hall's file doesn't say, such as the power, is left out.

    Raises
    ------
    RuleError
        The layout has no cabinet or tray with that id.
    """
    for p in made.layout.racks:
        if rack_key(made.layout, p) == part:
            return _cabinet(made, part, p)
    for w in made.layout.pathways:
        if pathway_key(w) == part:
            return _tray(made, part, w)
    raise RuleError(f"The layout has no cabinet or tray {part}.")


def _cabinet(made: Finished, part: str, placed: PlacedRack) -> PartFacts:
    name, cabinets = placed.rack.name, {c.name: c for c in made.design.plan.cabinets()}
    facts = [("What it is", _what(made, name, cabinets.get(name)))]
    if placed.group:
        row = [p for p in made.layout.racks if p.group and p.group.name == placed.group.name]
        row.sort(key=lambda p: (p.x_mm, p.y_mm))
        facts.append(("Place", f"{placed.group.name}, position {row.index(placed) + 1}"))
    t = placed.rack.rack_type
    if t.outer_width_mm and t.outer_depth_mm and t.outer_height_mm:
        wide = fmt(t.outer_width_mm, "width_mm", unit=False, commas=True)
        size = f"{wide} × {_mm(t.outer_depth_mm)}, {_mm(t.outer_height_mm)} high"
        facts.append(("Size", f"{size}, {t.u_height}U"))
    if made.served and (load := made.served.load(name)):
        cooled = f", {load.liquid_fraction:.0%} of it to coolant" if load.liquid_fraction else ""
        assumed = ", to be confirmed" if load.assumed else ""
        facts.append(("Power", f"{fmt(load.it_kw, 'load_kw')}{cooled}{assumed}"))
    cables = tuple(_cables(made.design.cabling, name, cabinets))
    if cables:
        facts.append(("Cables", f"{sum(c.quantity for c in cables):,}"))
    return PartFacts(part, "cabinet", name, tuple(facts), cables, _ends(made, name))


def _what(made: Finished, name: str, cabinet: PodCabinet | None) -> str:
    """What a cabinet is in its pod."""
    if cabinet is None:
        return "A cabinet outside the pods"
    if cabinet.kind == "MDA":
        return f"Main distribution area {name.split('-')[1]}"
    block = next((p.block for p in made.design.plan.pods if p.number == cabinet.pod), "")
    pod = f"pod {cabinet.pod}{f' ({block})' if block else ''}"
    return f"{cabinet.kind}, " + (f"scalable unit {cabinet.su} of {pod}" if cabinet.su else pod)


def _cables(cabling: PodCabling, name: str, cabinets: dict[str, PodCabinet]) -> Iterable[CableFact]:
    """A cabinet's cables, by assembly, fabric and the kind of cabinet at the other end."""
    found: dict[tuple[str, str, str], list[tuple[str, int, float]]] = defaultdict(list)
    for run in cabling.runs:
        route = cabling.routes[run.route]
        if name not in (route.a, route.b):
            continue
        end = route.b if route.a == name else route.a
        other = cabinets[end]
        kind = f"MDA {end.split('-')[1]}" if other.kind == "MDA" else other.kind
        found[run.assembly, run.fabric, kind].append((end, run.quantity, route.length_mm / 1000))
    for (assembly, fabric, kind), every in found.items():
        ends, counts, lengths = zip(*every, strict=True)
        yield CableFact(assembly, fabric, kind, sum(counts), len(set(ends)), min(lengths),
                        max(lengths))  # fmt: skip


def _ends(made: Finished, name: str) -> tuple[str, ...]:
    """The ids of the trays that a cabinet's cables lie in, and of the cabinets they go to."""
    cabling = made.design.cabling
    routes = {k: r for k, r in cabling.routes.items() if name in (r.a, r.b)}
    trays = {tray for tray, route in cabling.lies_in() if route in routes}
    return _ids(made, trays, {x for r in routes.values() for x in (r.a, r.b)} - {name})


def _ids(made: Finished, trays: set[str], cabinets: set[str]) -> tuple[str, ...]:
    return (
        *(pathway_key(w) for w in made.layout.pathways if w.name in trays),
        *(rack_key(made.layout, p) for p in made.layout.racks if p.rack.name in cabinets),
    )


def _tray(made: Finished, part: str, way: Pathway) -> PartFacts:
    cabling = made.design.cabling
    long_mm = sum(dist(a, b) for a, b in pairwise(way.points))
    under = way.elevation_mm < 0
    facts = [
        ("What it is", f"{_carrier(way)}, {'under the floor' if under else 'overhead'}"),
        ("Size", f"{_mm(way.width_mm)} wide, {_mm(way.depth_mm)} deep"),
        ("Underside", f"{_mm(abs(way.elevation_mm))} {'under' if under else 'over'} the floor"),
        ("Length", fmt(long_mm / 1000, "length_m")),
    ]
    worst: dict[int, TierFill] = {}
    for s in cabling.stretches():
        fill = s.fill
        if fill.pathway != way.name:
            continue
        if fill.tier not in worst or fill.fill_pct > worst[fill.tier].fill_pct:
            worst[fill.tier] = fill
    for tier, fill in sorted(worst.items()):
        limit = f", {fmt(fill.limit_pct, 'fill_pct')} at most" if fill.limit_pct else ""
        mix = " and ".join(f"{n:,} {assembly}" for assembly, n in fill.loads)
        where = f"Fullest place, tray tier {tier}" if len(worst) > 1 else "Fullest place"
        facts.append((where, f"{fmt(fill.fill_pct, 'fill_pct')} full{limit}: {mix}"))
    if not worst and way.service != "power":
        facts.append(("Cables", "None lie in it"))
    routes = {route for tray, route in cabling.lies_in() if tray == way.name}
    ends = {x for k in routes for x in (cabling.routes[k].a, cabling.routes[k].b)}
    if ends:
        facts.append(("Cabinets with cables in it", f"{len(ends):,}"))
    return PartFacts(part, "tray", way.name, tuple(facts), joined=_ids(made, set(), ends))


def _carrier(way: Pathway) -> str:
    """What a pathway is called: a power busway by its make, a tray by its kind."""
    if way.product.startswith("busway:"):
        return "Power busway"
    kind = _CARRIERS.get(way.carrier or "ladder", way.carrier)
    return f"{kind} for power" if way.service == "power" else kind


def _mm(value: float) -> str:
    return fmt(value, "size_mm", commas=True)
