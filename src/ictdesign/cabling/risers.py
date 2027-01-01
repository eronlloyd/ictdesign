"""A building's riser from its floors: the strands each telecommunications room needs, the fiber
cable to it from the main equipment, and the sleeves the cables go up in.

``cabling.tenants`` says what each tenant's drop needs and ``cabling.room_outlets`` what each room
does. ``demands`` adds both up for every telecommunications room. ``propose`` sizes a cable for each
room, measures it from the main equipment and lines the sleeves up through the rooms that stand over
each other. ``place`` puts the sleeves on the floors' plans and gives a
``spaces.backbone.BuildingBackbone``, which ``spaces.backbone.backbone_report`` checks and
``schematic.models.from_backbone`` draws.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> def level(n, *spaces):
...     return Layout(Floor(f"Level {n}", rect(0, 0, 20000, 9000), level=n,
...                         elevation_mm=(n - 1) * 4000), list(spaces))
>>> def shop(name):
...     return Space("work-area", name, rect(6000, 0, 9000, 9000), use="retail", tenant=name)
>>> main = Space("equipment-room", "1E1", rect(15000, 5000, 5000, 4000))
>>> building = [level(1, main, shop("Books")),
...             level(2, Space("telecommunications-room", "2T1", rect(0, 6000, 3000, 3000)),
...                   shop("Tea")),
...             level(3, Space("telecommunications-room", "3T1", rect(0, 6000, 3000, 3000)),
...                   shop("Shoes"))]
>>> riser = propose(building)
>>> for c in riser.cables:
...     print(c.name, c.a, c.b, c.count, c.length_m, c.pathways)
BB-2T1 1E1 2T1 12 33.9 ('R1-1',)
BB-3T1 1E1 3T1 12 37.9 ('R1-1',)
>>> from ictdesign.spaces.backbone import backbone_report
>>> backbone = place("Shops", building, riser)
>>> backbone_report(backbone).problems, [r.tag for r in building[2].risers]
((), ['R1-1', 'R1-2', 'R1-3'])

**Which room is the main one.** The first equipment room, main distribution area or entrance room,
in that order, or the lowest telecommunications room of a building with none. Name another in
``main``. An entrance room beside it gets a cable for everything that goes up, so a provider that
comes in there can reach every tenant.

**What a length is.** An estimate as in ``cabling.serving``: square to the building on the main
floor, around its stairs and shafts, then up by the floors' elevations, with the height to the
ceiling where the cable leaves and arrives, and slack at both ends.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import ceil, dist
from typing import TYPE_CHECKING

from ..data import by_slug, rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    boxes_overlap,
    grow_box,
    inside,
    line_length,
    point_along,
)
from ..pathways import conduit
from ..precision import EPS
from ..schedules import csv_text
from ..spaces.backbone import (
    BACKBONE_SPACES,
    BackboneCable,
    BuildingBackbone,
    Riser,
    building,
)
from ..spaces.keys import space_key
from .cables import CableLine
from .serving import _SOURCES, _middle, _Plan
from .tenants import Connection, connect, feeds

if TYPE_CHECKING:
    from ..spaces.floor import Layout, Space

__all__ = ["Demand", "Proposal", "RiserError", "Rule", "SCHEDULE_HEADER", "demands", "place",
           "propose", "rule", "schedule", "schedule_csv", "schedule_table"]  # fmt: skip

_MAIN = ("equipment-room", "mda", "entrance-room", "telecommunications-room")  # the best first


class RiserError(ICTDesignError):
    """A building a riser can't be made for: no main room, rooms that share a name, or floors with
    no height between them."""


@dataclass(frozen=True, slots=True)
class Rule:
    """How a riser is started (``data/riser_rules.toml``): a switch for each ``ports_per_switch``
    outlet ports with ``strands_per_switch`` strands, at least ``least_strands`` for a room, the
    share of a cable kept spare (``spare_pct``), its ``media`` and the slack at each end
    (``slack_m``), then the sleeves: ``conduit`` type and metric ``size``, the fewest in a stack
    (``sleeves``), how many stay empty (``empty_sleeves``), and how far they stand from a wall
    (``wall_mm``) and each other (``spacing_mm``)."""

    slug: str
    media: str
    ports_per_switch: int
    strands_per_switch: int
    least_strands: int
    spare_pct: float
    slack_m: float
    conduit: str
    size: int
    sleeves: int
    empty_sleeves: int
    wall_mm: float
    spacing_mm: float
    source: str = ""

    def __post_init__(self):
        if min(self.ports_per_switch, self.sleeves, self.wall_mm, self.spacing_mm) <= 0:
            raise RiserError(f"The rule {self.slug} needs ports, sleeves and distances over zero.")
        if not 0 <= self.spare_pct < 100:
            raise RiserError(f"{self.spare_pct:g} % of a cable can't be kept spare.")


@dataclass(frozen=True, slots=True)
class Demand:
    """What a telecommunications ``room`` of a ``floor`` needs from the main equipment: the working
    strands of its tenants (``tenant_strands``), the outlet ``ports`` it serves, the ``switches``
    for them and their strands (``own_strands``)."""

    room: str
    floor: str
    tenant_strands: int
    ports: int
    switches: int
    own_strands: int
    id: str = field(default="", repr=False)  # the room's key (``spaces.keys.space_key``)

    @property
    def working(self) -> int:
        """The strands in service."""
        return self.tenant_strands + self.own_strands


@dataclass(frozen=True, slots=True)
class Proposal:
    """A riser to look at before it is placed: the ``main`` room, what each other room needs
    (``demands``), the backbone ``cables``, and the ``risers`` of each floor, in the floors'
    order."""

    main: str
    demands: tuple[Demand, ...]
    cables: tuple[BackboneCable, ...]
    risers: tuple[tuple[Riser, ...], ...]


def rule(slug: str = "fiber") -> Rule:
    """The rule with this slug.

    Parameters
    ----------
    slug
        A slug of ``data/riser_rules.toml``.

    Returns
    -------
    Rule
        The rule.

    Raises
    ------
    RiserError
        There is none.
    """
    found = by_slug("riser_rules", "rule")
    if slug not in found:
        raise RiserError(f"Unknown riser rule “{slug}”; one of {', '.join(found)}.")
    return Rule(**found[slug])


def _ports(layout: Layout, tenant_ports: bool) -> dict[str, int]:
    """The outlet ports of a floor by the telecommunications room that serves them: the one an
    outlet names, then the one its room is served by, then the nearest."""
    rooms = {s.name: s for s in layout.spaces}
    sources = [s for s in layout.spaces if s.kind in _SOURCES]
    out: dict[str, int] = {}
    for o in layout.outlets:
        at = (o.x_mm, o.y_mm)
        room = rooms.get(o.space) or next(
            (s for s in layout.spaces if inside(at, s.outline)), None)  # fmt: skip
        if room is not None and room.tenant and not tenant_ports and not o.served_from:
            continue
        source = o.served_from
        if not source and room is not None and room.served_by is not None:
            source = room.served_by.name
        if not source and sources:
            source = min(sources, key=lambda s: dist(at, _middle(s))).name
        if source:
            out[source] = out.get(source, 0) + len(o.jacks)
    return out


def demands(
    layouts: Iterable[Layout],
    connections: Iterable[Connection] | None = None,
    *,
    rule: str | Rule = "fiber",
    tenant_ports: bool = False,
) -> tuple[Demand, ...]:
    """What each telecommunications room of a building needs from the main equipment.

    Parameters
    ----------
    layouts
        The floors, their tenants set and their outlets placed.
    connections
        The tenants' connections on all of the floors; those of ``tenants.connect`` when none are
        given.
    rule
        A slug of ``data/riser_rules.toml``, or a rule of your own.
    tenant_ports
        Whether outlets in tenants' rooms count too, where the building's own switches serve them.
        A tenant with a drop has switches of its own, so they are left out by default, unless an
        outlet names the room it is served from.

    Returns
    -------
    tuple[Demand, ...]
        One for each telecommunications room and enclosure, floor by floor.
    """
    ru = _rule(rule)
    floors = list(layouts)
    made = [c for lay in floors for c in connect(lay)] if connections is None else connections
    onward = {(f.floor, f.source): f.onward for f in feeds(made)}
    ports: dict[str, int] = {}
    for lay in floors:
        for source, n in _ports(lay, tenant_ports).items():
            ports[source] = ports.get(source, 0) + n
    out = []
    for lay in floors:
        for s in lay.spaces:
            if s.kind not in _SOURCES:
                continue
            n = ports.get(s.name, 0)
            switches = ceil(n / ru.ports_per_switch)
            own = max(ru.least_strands, switches * ru.strands_per_switch)
            tenants = onward.get((lay.floor.name, s.name), 0)
            out.append(Demand(s.name, lay.floor.name, tenants, n, switches, own, space_key(s)))
    return tuple(out)


def _rule(slug_or_rule: str | Rule) -> Rule:
    return slug_or_rule if isinstance(slug_or_rule, Rule) else rule(slug_or_rule)


@dataclass(slots=True)
class _Room:
    """A room of the backbone: its place in the building, and the stack it is in."""

    space: Space
    n: int  # the floor's index
    stack: int = -1


def _rooms(floors: Sequence[Layout]) -> list[_Room]:
    found = [_Room(s, n) for n, lay in enumerate(floors) for s in lay.spaces
             if s.kind in BACKBONE_SPACES]  # fmt: skip
    seen: set[str] = set()
    for r in found:
        if r.space.name in seen:
            raise RiserError(f"Two telecommunications spaces are named {r.space.name}: a backbone "
                             "cable has to say which one it goes to.")  # fmt: skip
        seen.add(r.space.name)
    return found


def _main(found: list[_Room], name: str) -> _Room:
    if name:
        for r in found:
            if r.space.name == name:
                return r
        raise RiserError(f"The building has no telecommunications space “{name}”.")
    for kind in _MAIN:
        for r in found:
            if r.space.kind == kind:
                return r
    raise RiserError("The building has no equipment room, entrance room or telecommunications "
                     "room to start a riser from.")  # fmt: skip


def _spots(rooms: Sequence[tuple[Layout, Space]], count: int, ru: Rule) -> list[Point]:
    """``count`` places for sleeves in a row along a wall that are inside every one of the rooms
    and clear of what stands in them, as far from the doors as they can be; none when there is no
    such wall."""
    doors: list[Box] = []
    closed: list[Box] = []
    half = ru.size / 2
    for lay, _ in rooms:
        for k in lay.floor.keepouts:
            b = bounding_box(k.outline)
            if k.kind == "door":
                doors.append(b)
                closed.append(grow_box(b, max(b[2] - b[0], b[3] - b[1])))  # room for its swing
            elif k.on_floor:
                closed.append(b)
        closed += [r.box_mm for r in lay.racks]

    def fits(p: Point) -> bool:
        ring = (p[0] - half, p[1] - half, p[0] + half, p[1] + half)
        corners = [(x, y) for x in ring[::2] for y in ring[1::2]]
        return all(inside(c, s.outline) for _, s in rooms for c in corners) and not any(
            boxes_overlap(ring, b) for b in closed)  # fmt: skip

    best: tuple[float, list[Point]] | None = None
    for _, space in rooms:
        ring = list(space.outline)
        for a, c in pairwise([*ring, ring[0]]):
            long = line_length((a, c))
            if long < 2 * ru.wall_mm + (count - 1) * ru.spacing_mm:
                continue
            ux, uy = (c[0] - a[0]) / long, (c[1] - a[1]) / long
            for start, end in ((a, c), (c, a)):  # from either corner of the wall
                row = [point_along((start, end), ru.wall_mm + i * ru.spacing_mm)[0]
                       for i in range(count)]  # fmt: skip
                for side in (1, -1):
                    dx, dy = -uy * side * ru.wall_mm, ux * side * ru.wall_mm
                    row_in: list[Point] = [(round(x + dx), round(y + dy)) for x, y in row]
                    if not all(fits(p) for p in row_in):
                        continue
                    mid = row_in[count // 2]
                    far = min((dist(mid, ((d[0] + d[2]) / 2, (d[1] + d[3]) / 2)) for d in doors),
                              default=0.0)  # fmt: skip
                    if best is None or far > best[0] + EPS:
                        best = far, row_in
    return best[1] if best else []


def _sleeves(rooms: Sequence[tuple[Layout, Space]], count: int, ru: Rule) -> list[Point]:
    """The places ``_spots`` finds or, with none, a row in the middle of the lowest room."""
    x, y = _middle(rooms[0][1])
    return _spots(rooms, count, ru) or [
        (round(x + (k - (count - 1) / 2) * ru.spacing_mm), round(y)) for k in range(count)
    ]


def _stacks(floors: Sequence[Layout], found: list[_Room], count: int,
            ru: Rule) -> list[tuple[list[_Room], list[Point]]]:  # fmt: skip
    """The rooms that stand over each other, from the lowest, and where their sleeves go."""
    stacks: list[tuple[list[_Room], list[Point]]] = []
    for r in found:
        mine = (floors[r.n], r.space)
        for i in sorted(range(len(stacks)), key=lambda i: -stacks[i][0][-1].n):
            rooms, _ = stacks[i]
            if rooms[-1].n < r.n and boxes_overlap(bounding_box(rooms[-1].space.outline),
                                                   bounding_box(r.space.outline)):  # fmt: skip
                spots = _spots([*((floors[x.n], x.space) for x in rooms), mine], count, ru)
                if spots:
                    stacks[i] = [*rooms, r], spots
                    break
        else:
            stacks.append(([r], _sleeves([mine], count, ru)))
    return stacks


def _up_mm(layout: Layout, space: Space) -> float:
    return space.ceiling_mm if space.ceiling_mm is not None else layout.floor.ceiling_mm


def _square_mm(a: Point, b: Point) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _length_m(floors: Sequence[Layout], main: _Room, room: _Room, at: Point | None,
              across_mm: float, ru: Rule) -> float:  # fmt: skip
    """The cable from the main room to another: ``across_mm`` on the main floor, up or down at the
    sleeve ``at``, and from there to the middle of the room."""
    up = _up_mm(floors[main.n], main.space)
    if room.n == main.n:
        rise = up + _up_mm(floors[room.n], room.space)
    else:
        rise = abs(floors[room.n].floor.elevation_mm - floors[main.n].floor.elevation_mm)
        rise += _up_mm(floors[room.n], room.space) if room.n > main.n else up
    there = _square_mm(at, _middle(room.space)) if at is not None else 0.0
    return round((across_mm + rise + there) / 1000 + 2 * ru.slack_m, 1)


def _sizes(working: int, ru: Rule) -> list[tuple[int, float]]:
    """The cables, each its strands and outside diameter, that hold the working strands and the
    spare share: one, or as many of the largest as it takes."""
    table = sorted((int(r["strands"]), float(r["od_mm"])) for r in rows("riser_rules", "cable"))
    need = ceil(working / (1 - ru.spare_pct / 100) - EPS)
    one = next((c for c in table if c[0] >= need), None)
    return [one] if one else [table[-1]] * ceil(need / table[-1][0])


def propose(layouts: Iterable[Layout], connections: Iterable[Connection] | None = None, *,
            main: str = "", rule: str | Rule = "fiber",
            tenant_ports: bool = False) -> Proposal:  # fmt: skip
    """A riser for a building: a fiber cable from the main room to each of its telecommunications
    spaces, and sleeves in line through the ones that stand over each other. The floors aren't
    changed; give the riser to ``place`` for that.

    Parameters
    ----------
    layouts
        The floors, the lowest first, as ``ifc.building_from_ifc`` reads them.
    connections
        The tenants' connections on all of the floors; those of ``tenants.connect`` when none are
        given.
    main
        The room with the main equipment; chosen by its kind when empty.
    rule
        A slug of ``data/riser_rules.toml``, or a rule of your own.
    tenant_ports
        Whether outlets in tenants' rooms count too, as in ``demands``.

    Returns
    -------
    Proposal
        The riser.

    Raises
    ------
    RiserError
        There is no such main room, two spaces share a name, or a floor is not above the one
        before it.
    """
    ru = _rule(rule)
    floors = list(layouts)
    for below, above in pairwise(floors):
        if above.floor.elevation_mm <= below.floor.elevation_mm:
            raise RiserError(f"{above.floor.name} is not above {below.floor.name}: give the floors "
                             "in order, the lowest first, with their elevation_mm.")  # fmt: skip
    found = _rooms(floors)
    hub = _main(found, main)
    needs = {d.room: d for d in demands(floors, connections, rule=ru, tenant_ports=tenant_ports)}
    everything = sum(d.tenant_strands for d in needs.values())
    for r in found:
        if r.space.name not in needs:  # another main room or an entrance, for all that goes up
            needs[r.space.name] = Demand(r.space.name, floors[r.n].floor.name, everything, 0, 0,
                                         ru.least_strands, space_key(r.space))  # fmt: skip
    others = [r for r in found if r is not hub]

    ways = _Plan(floors[hub.n]).ways(_middle(hub.space))

    def across(space: Space) -> float:
        far = ways.far_mm(_middle(space))
        return far if far is not None else _square_mm(_middle(hub.space), _middle(space))

    cables: list[BackboneCable] = []
    risers: list[list[Riser]] = [[] for _ in floors]
    number = 0
    for rooms, spots in _stacks(floors, found, ru.sleeves, ru):
        beside = [r for r in rooms if r.n == hub.n]  # on the main floor, so no sleeve to it
        for r in beside:
            if r is not hub:
                length = _length_m(floors, hub, r, None, across(r.space), ru)
                cables += _cables(needs[r.space.name], hub, r, length, ru)
        if len(beside) == len(rooms):
            continue
        number += 1
        at = spots[0]
        if beside:
            foot = beside[0].space
            there = _square_mm(_middle(foot), at) + (0 if foot is hub.space else across(foot))
        else:
            way = _Plan(floors[hub.n], through=[at]).ways(_middle(hub.space)).far_mm(at)
            there = way if way is not None else _square_mm(_middle(hub.space), at)
        made = [c for r in rooms if r.n != hub.n
                for c in _cables(needs[r.space.name], hub, r,
                                 _length_m(floors, hub, r, at, there, ru), ru)]  # fmt: skip
        made, used = _sleeved(made, f"R{number}", ru)
        cables += made
        total = max(ru.sleeves, used + ru.empty_sleeves)
        if total > len(spots):
            spots = _sleeves([(floors[r.n], r.space) for r in rooms], total, ru)
        for n in range(min(hub.n, rooms[0].n), max(hub.n, rooms[-1].n) + 1):
            risers[n] += [Riser(f"R{number}-{k}", x, y, f"R{number}-{k}", ru.conduit, ru.size)
                          for k, (x, y) in enumerate(spots, 1)]  # fmt: skip
    order = {r.space.name: i for i, r in enumerate(found)}
    cables.sort(key=lambda c: order[c.b])
    return Proposal(hub.space.name, tuple(needs[r.space.name] for r in others), tuple(cables),
                    tuple(tuple(r) for r in risers))  # fmt: skip


def _cables(
    need: Demand, hub: _Room, room: _Room, length_m: float, ru: Rule
) -> list[BackboneCable]:
    sizes = _sizes(need.working, ru)
    name = f"BB-{room.space.name}"
    return [BackboneCable(name if len(sizes) == 1 else f"{name}-{i}", hub.space.name,
                          room.space.name, ru.media, strands, length_m, od_mm=od)
            for i, (strands, od) in enumerate(sizes, 1)]  # fmt: skip


def _sleeved(cables: list[BackboneCable], stack: str,
             ru: Rule) -> tuple[list[BackboneCable], int]:  # fmt: skip
    """Each cable in the first sleeve it fits in with those before it, and the sleeves used."""
    sleeves: list[list[CableLine]] = []
    out = []
    for c in cables:
        line = CableLine.custom(c.od_mm or 0.0, 1, label=c.name)
        fits = (k for k, lines in enumerate(sleeves)
                if conduit.calculate(ru.conduit, ru.size, [*lines, line]).passes)  # fmt: skip
        k = next(fits, len(sleeves))
        if k == len(sleeves):
            sleeves.append([])
        sleeves[k].append(line)
        out.append(replace(c, pathways=(f"{stack}-{k + 1}",)))
    return out, len(sleeves)


def place(name: str, layouts: Iterable[Layout], proposal: Proposal, *,
          diverse: bool = False) -> BuildingBackbone:  # fmt: skip
    """Put a proposed riser's sleeves on the floors' plans, in place of any of the same name, and
    give the building's backbone.

    Parameters
    ----------
    name
        The building's name.
    layouts
        The floors the riser was proposed for; their ``risers`` are changed.
    proposal
        The riser.
    diverse
        Whether every room needs two diverse paths, for
        ``spaces.backbone.backbone_report`` to look for.

    Returns
    -------
    BuildingBackbone
        The backbone, its main room marked.

    Raises
    ------
    RiserError
        The proposal is for another number of floors.
    """
    floors = list(layouts)
    if len(floors) != len(proposal.risers):
        raise RiserError(f"The riser is for {len(proposal.risers)} floors, not {len(floors)}.")
    for lay, new in zip(floors, proposal.risers, strict=True):
        tags = {r.tag for r in new}
        lay.risers[:] = [*(r for r in lay.risers if r.tag not in tags), *new]
    made = building(name, floors, proposal.cables, diverse=diverse)
    for s in made.spaces:
        s.main = s.name == proposal.main
    return made


SCHEDULE_HEADER = ("Floor", "Room", "Tenant strands", "Ports", "Switches", "Own strands",
                   "Working", "Cable strands")  # fmt: skip


def schedule(proposal: Proposal) -> list[tuple]:
    """Why each cable is the size it is: a row for each room, with the columns of
    ``SCHEDULE_HEADER``.

    Parameters
    ----------
    proposal
        The riser.

    Returns
    -------
    list[tuple]
        The rows.
    """
    strands: dict[str, int] = {}
    for c in proposal.cables:
        strands[c.b] = strands.get(c.b, 0) + c.count
    return [(d.floor, d.room, str(d.tenant_strands), str(d.ports), str(d.switches),
             str(d.own_strands), str(d.working), str(strands.get(d.room, 0)))
            for d in proposal.demands]  # fmt: skip


def schedule_csv(proposal: Proposal) -> str:
    """The rows of ``schedule`` as CSV text, under a header row.

    Parameters
    ----------
    proposal
        The riser.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    ids = [d.id or f"space:{d.room}" for d in proposal.demands]
    return csv_text(SCHEDULE_HEADER, schedule(proposal), ids)


def schedule_table(proposal: Proposal, *, text_mm: float = 2.0,
                   title: str = "Riser strands") -> Table:  # fmt: skip
    """The rows of ``schedule`` as a table to place on a sheet.

    Parameters
    ----------
    proposal
        The riser.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Floor", 22), Column("Room", 20), Column("Tenant strands", 24, "end"),
            Column("Ports", 14, "end"), Column("Switches", 17, "end"),
            Column("Own strands", 21, "end"), Column("Working", 16, "end"),
            Column("Cable strands", 22, "end")]  # fmt: skip
    note = "Starting values (data/riser_rules.toml), to agree with the owner and the providers."
    return Table(title, cols, schedule(proposal), text_mm, notes=[note])
