"""A connection for each tenant of a floor: where its demarcation point goes, which
telecommunications room feeds it, and the fiber between them.

A building's own cabling ends where a tenant's begins. ``connect`` finds the tenants of a floor
(``Space.tenant``, read from the architect's model or given by the designer), tells shops and office
suites from apartments by what their rooms are for, and gives each one a demarcation point on a wall
and a drop from the nearest telecommunications room. ``feeds`` adds the drops up for each of those
rooms: the strands that land there, the splitters it needs and the strands that must go on to the
main equipment, which is what a riser is sized from.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> tr = Space("telecommunications-room", "3T1", rect(0, 8000, 3000, 3000))
>>> hall = Space("other", "300", rect(0, 6000, 24000, 2000), use="corridor")
>>> def home(n, x):
...     return [Space("other", f"{n}A", rect(x, 0, 5000, 6000), use="dwelling-room", tenant=n),
...             Space("other", f"{n}B", rect(x + 5000, 0, 3000, 6000), use="restroom", tenant=n)]
>>> shop = Space("work-area", "310", rect(3000, 8000, 9000, 6000), use="retail", tenant="Books")
>>> level = Layout(Floor("Level 3", rect(0, 0, 24000, 14000)),
...                [tr, hall, *home("301", 0), *home("302", 8000), *home("303", 16000), shop])
>>> for c in connect(level):
...     print(c.tenant, c.drop.slug, c.room, c.source, c.length_m, c.drop.strands)
Books suite-fiber 310 3T1 12.8 4
301 dwelling-pon 301A 3T1 14.8 2
302 dwelling-pon 302A 3T1 19.8 2
303 dwelling-pon 303A 3T1 27.8 2
>>> [(f.source, f.tenants, f.strands, f.splitters, f.onward) for f in feeds(connect(level))]
[('3T1', 4, 10, 1, 3)]

Three apartments share one splitter, so three strands go on from the room: one for the splitter and
two for the shop. With a home run from each apartment there would be eight:

>>> [f.onward for f in feeds(connect(level, dwelling="dwelling-home-run"))]
[8]

**Where the point goes.** In the tenant's own telecommunications or electrical room when it has one,
then a storage or back room, then the room with the shortest way to the telecommunications room,
never a restroom or a stair. It stands on the wall there, clear of the doors. Name another room in
``rooms``. A tenant with rooms on several floors gets a point on each.

**What a length is.** An estimate as in ``cabling.serving``: square to the building, with the height
to the ceiling at both ends and slack. It crosses walls, but goes around the rooms of the tenants
where there is a way.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from math import ceil, dist
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..draw import Drawing, Polyline, Rect, Style, Text
from ..draw.shapes import Meta
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..geometry.plan import Point, bounding_box, grow_box, line_length, point_along
from ..problems import Problem as BaseProblem
from ..schedules import csv_text
from ..spaces.uses import use_of
from .horizontal import link_rules
from .serving import _SOURCES, _middle, _Plan, _Ways

if TYPE_CHECKING:
    from ..spaces.floor import Layout, Space

__all__ = ["Connection", "Drop", "Feed", "Problem", "SCHEDULE_HEADER", "TenantError", "check",
           "connect", "drop", "drops", "feeds", "plan", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip

_FIRST = (("telecom-room", "equipment-room"), ("electrical",), ("storage", "back-of-house"))
_NEVER = ("restroom", "stair", "corridor", "parking")
_OFF_CORNER_MM = 500  # from the room's corner to the middle of the demarcation point
_DOOR_MM = 350.0  # to keep clear beside a door's opening, for half an enclosure and its cover


class TenantError(ICTDesignError):
    """A drop, a tenant or a room that isn't there, or a drop for something else."""


@dataclass(frozen=True, slots=True)
class Drop:
    """The fiber to one tenant (``data/tenant_drops.toml``): what it goes ``to`` (``suite`` or
    ``dwelling``), its ``strands``, how many of them are ``working``, and how many dwellings share a
    splitter (``split``, 0 for a strand of its own)."""

    slug: str
    name: str
    to: str
    strands: int
    working: int
    split: int = 0
    source: str = ""

    def __post_init__(self):
        if self.to not in ("suite", "dwelling"):
            raise TenantError(f"A drop goes to a suite or a dwelling, not “{self.to}”.")
        if not 0 < self.working <= self.strands or self.split < 0:
            raise TenantError(f"{self.name} needs working strands, no more than it has.")


@dataclass(frozen=True, slots=True)
class Connection:
    """How a ``tenant`` of a ``floor`` is connected: the ``drop``, the ``room`` its demarcation
    point is in and where (``point``), the ``source`` that feeds it, the ``points`` of the way on
    the plan and its estimated ``length_m``. With no source, or no way from it, there is no
    length. It goes ``through`` another tenant's rooms only where there is no other way."""

    tenant: str
    floor: str
    drop: Drop
    room: str
    point: Point | None
    source: str = ""
    points: tuple[Point, ...] = ()
    length_m: float | None = None
    through: bool = False


@dataclass(frozen=True, slots=True)
class Feed:
    """What lands in a telecommunications room (``source``) of a ``floor``: how many ``tenants`` it
    feeds, the ``strands`` of their drops, the ``splitters`` for those that share, the working
    strands that go ``onward`` to the main equipment, and the meters of drop cable (``cable_m``)."""

    source: str
    floor: str
    tenants: int
    strands: int
    splitters: int
    onward: int
    cable_m: float


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A tenant that can't be connected: its ``kind`` (``none``, ``way``, ``place``,
    ``through``, ``whose``), a ``message`` and the names of the tenant and rooms (``refs``)."""


def drops() -> dict[str, Drop]:
    """The library's drops.

    Returns
    -------
    dict[str, Drop]
        The rows of ``data/tenant_drops.toml``, by slug.
    """
    return {k: Drop(**r) for k, r in by_slug("tenant_drops", "drop").items()}


def drop(slug: str) -> Drop:
    """The drop with this slug.

    Parameters
    ----------
    slug
        A slug of ``data/tenant_drops.toml``.

    Returns
    -------
    Drop
        The drop.

    Raises
    ------
    TenantError
        There is none.
    """
    found = drops()
    if slug not in found:
        raise TenantError(f"Unknown drop “{slug}”; one of {', '.join(found)}.")
    return found[slug]


def _use(space: Space) -> str:
    found = use_of(space)
    return found.slug if found else ""


def _group(space: Space) -> str:
    found = use_of(space)
    return found.group if found else ""


def _tenants(layout: Layout) -> dict[str, list[Space]]:
    """The rooms of each tenant. An apartment that is one room and nobody's is its own tenant."""
    out: dict[str, list[Space]] = {}
    for s in layout.spaces:
        name = s.tenant or (s.name if _use(s) == "dwelling" else "")
        if name:
            out.setdefault(name, []).append(s)
    return out


def _is_home(rooms: Iterable[Space]) -> bool:
    """Whether they are an apartment: every room that says what the tenant does is one of a home."""
    says = {g for r in rooms if (g := _group(r)) not in ("", "support", "circulation", "services")}
    return says == {"residential"}


def _picked(slug_or_drop: str | Drop, to: str) -> Drop:
    found = slug_or_drop if isinstance(slug_or_drop, Drop) else drop(slug_or_drop)
    if found.to != to:
        raise TenantError(f"{found.name} goes to a {found.to}, not a {to}.")
    return found


def connect(layout: Layout, *, suite: str | Drop = "suite-fiber",
            dwelling: str | Drop = "dwelling-pon", rooms: Mapping[str, str] | None = None,
            rules: str = "commercial") -> tuple[Connection, ...]:  # fmt: skip
    """A demarcation point and a drop for each tenant of a floor.

    Parameters
    ----------
    layout
        The floor, its rooms' tenants and uses set. It isn't changed.
    suite
        The drop to each shop and office suite: a slug of ``data/tenant_drops.toml``, or one of
        your own.
    dwelling
        The drop to each apartment.
    rooms
        The room for the demarcation point, by tenant, where you have chosen one.
    rules
        The ``horizontal.link_rules`` row whose slack applies.

    Returns
    -------
    tuple[Connection, ...]
        One for each tenant, suites first and then apartments, by name.

    Raises
    ------
    TenantError
        A drop isn't known or goes to something else, or ``rooms`` names a tenant or a room that
        isn't there.
    """
    kinds = {True: _picked(dwelling, "dwelling"), False: _picked(suite, "suite")}
    found = _tenants(layout)
    chosen = dict(rooms or {})
    for tenant, room in chosen.items():
        if tenant not in found:
            raise TenantError(f"{layout.floor.name} has no tenant “{tenant}”.")
        if room not in [s.name for s in found[tenant]]:
            raise TenantError(f"{tenant} has no room “{room}” on {layout.floor.name}.")
    lr = link_rules(rules)
    slack = lr.slack_room_m + lr.slack_outlet_m
    from_ = [s for s in layout.spaces if s.kind in _SOURCES]
    # Around every tenant's rooms, along their walls, and through them only where that has no way.
    around = _Plan(layout, [s.outline for rooms in found.values() for s in rooms])
    grounds = [[(s, g.ways(_middle(s))) for s in from_] for g in (around, _Plan(layout))]
    out = []
    for tenant in sorted(found, key=lambda t: (_is_home(found[t]), t)):
        mine = found[tenant]
        rank = _rank([s for s in mine if s.name == chosen[tenant]] if tenant in chosen else mine,
                     tenant in chosen)  # fmt: skip
        made = Connection(tenant, layout.floor.name, kinds[_is_home(mine)], "", None)
        for group in rank:
            tries = [_nearest(layout, group, sources) for sources in grounds]
            best = next((b for b in tries if b and b[3]), tries[0])
            if best is None:
                continue
            place, corner, at, source, ways = best
            made = replace(made, room=place.name, point=at, through=best is not tries[0])
            if source is not None and ways is not None:
                far = (ways.far_mm(corner) or 0) + dist(corner, at)
                up = sum(s.ceiling_mm if s.ceiling_mm is not None else layout.floor.ceiling_mm
                         for s in (source, place))  # fmt: skip
                made = replace(made, source=source.name, points=(*ways.points(corner), at),
                               length_m=round((far + up) / 1000 + slack, 1))  # fmt: skip
            break
        out.append(made)
    return tuple(out)


def _rank(rooms: list[Space], chosen: bool) -> list[list[Space]]:
    """The rooms a demarcation point can be in, the best first, and as good as each other within a
    group."""
    if chosen:
        return [rooms]
    fit = [s for s in rooms if _use(s) not in _NEVER]
    groups = [[s for s in fit if _use(s) in uses] for uses in _FIRST]
    ranked = [s for g in groups for s in g]
    return [g for g in (*groups, [s for s in fit if s not in ranked]) if g]


def _nearest(
    layout: Layout, rooms: list[Space], sources: Sequence[tuple[Space, _Ways]]
) -> tuple[Space, Point, Point, Space | None, _Ways | None] | None:
    """The room, its corner and the place beside that with the shortest way to a source."""
    best = None
    for room in rooms:
        for i, corner in enumerate(room.outline):
            at = _beside(layout, room, i)
            if at is None:
                continue
            reached = [(far, s, w) for s, w in sources if (far := w.far_mm(corner)) is not None]
            near = min(reached, key=lambda r: r[0], default=None)
            cost = (0, near[0] + dist(corner, at)) if near else (1, 0.0)
            if best is None or cost < best[0]:
                source, ways = near[1:] if near else (None, None)
                best = cost, (room, corner, at, source, ways)
    return best[1] if best else None


def _beside(layout: Layout, room: Space, i: int) -> Point | None:
    """The place on a room's wall nearest to its corner ``i`` that is clear of the doors."""
    ring = tuple(room.outline)
    doors = [grow_box(bounding_box(k.outline), _DOOR_MM) for k in layout.floor.keepouts
             if k.kind == "door"]  # fmt: skip
    found = []
    for wall in ((ring[i], ring[(i + 1) % len(ring)]), (ring[i], ring[i - 1])):
        for off in range(_OFF_CORNER_MM, int(line_length(wall) / 2) + 1, 100):
            p = point_along(wall, off)[0]
            if not any(d[0] < p[0] < d[2] and d[1] < p[1] < d[3] for d in doors):
                found.append((off, (round(p[0]), round(p[1]))))
                break
    return min(found)[1] if found else None


def feeds(connections: Iterable[Connection]) -> tuple[Feed, ...]:
    """What the drops add up to in each telecommunications room.

    Parameters
    ----------
    connections
        The connections of a floor, or of several.

    Returns
    -------
    tuple[Feed, ...]
        One for each room that feeds a tenant, in the order they come.
    """
    by_room: dict[tuple[str, str], list[Connection]] = {}
    for c in connections:
        if c.source:
            by_room.setdefault((c.floor, c.source), []).append(c)
    out = []
    for (floor, source), found in by_room.items():
        sharing: dict[Drop, int] = {}
        for c in found:
            if c.drop.split:
                sharing[c.drop] = sharing.get(c.drop, 0) + 1
        splitters = {d: ceil(n / d.split) for d, n in sharing.items()}
        alone = sum(c.drop.working for c in found if not c.drop.split)
        out.append(
            Feed(
                source,
                floor,
                len(found),
                sum(c.drop.strands for c in found),
                sum(splitters.values()),
                alone + sum(n * d.working for d, n in splitters.items()),
                round(sum(c.length_m or 0.0 for c in found), 1),
            )  # fmt: skip
        )
    return tuple(out)


def check(layout: Layout, connections: Sequence[Connection] | None = None) -> list[Problem]:
    """What keeps a floor's tenants from being connected.

    * ``none``: tenants on a floor with no telecommunications room;
    * ``way``: no way on the plan from one to a tenant;
    * ``place``: a tenant with no wall for a demarcation point;
    * ``through`` (a warning): a drop with no way but through another tenant's rooms;
    * ``whose`` (a warning): rooms of a home that no apartment is named for, so they get nothing.

    Parameters
    ----------
    layout
        The floor.
    connections
        Its connections; those of ``connect`` when none are given.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    found = connect(layout) if connections is None else connections
    out = []
    if found and not any(s.kind in _SOURCES for s in layout.spaces):
        n = len(found)
        out.append(Problem("none", f"{layout.floor.name} has {n} tenant{'s' * (n != 1)} and no "
                           "telecommunications room to feed them.",
                           tuple(c.tenant for c in found)))  # fmt: skip
    for c in found:
        if c.point is None:
            out.append(Problem("place", f"{c.tenant} has no room with a clear wall for its "
                               "demarcation point.", (c.tenant,)))  # fmt: skip
        elif not c.source and not out:
            out.append(Problem("way", f"No way on the plan from a telecommunications room to "
                               f"{c.tenant}.", (c.tenant, c.room)))  # fmt: skip
        elif c.through:
            out.append(Problem("through", f"The drop to {c.tenant} has no way from {c.source} but "
                               "through another tenant's rooms.", (c.tenant, c.source),
                               "warning"))  # fmt: skip
    lost = [s.name for s in layout.spaces if _use(s) == "dwelling-room" and not s.tenant]
    if lost:
        out.append(Problem("whose", f"No apartment is named for {', '.join(lost)}.", tuple(lost),
                           "warning"))  # fmt: skip
    return out


def plan(
    layout: Layout, connections: Sequence[Connection] | None = None, **options: Any
) -> Drawing:
    """The floor plan with each tenant's demarcation point and the way to it.

    Parameters
    ----------
    layout
        The floor.
    connections
        Its connections; those of ``connect`` when none are given.
    options
        What ``spaces.floor_plan.floor_plan`` takes; the rooms are colored by tenant unless
        ``spaces_by`` says otherwise.

    Returns
    -------
    Drawing
        The plan at full size, in millimeters.
    """
    from ..spaces.floor_plan import floor_plan

    found = connect(layout) if connections is None else connections
    d = floor_plan(layout, **{"spaces_by": "tenant", **options})
    x0, _, x1, _ = bounding_box(layout.floor.outline)
    wide = x1 - x0
    size = min(900.0, max(350.0, wide / 100))
    d.styles |= {
        "drop": Style(layer="cabling/drops", stroke="#6941c6", width=wide / 1000),
        "demarc": Style(
            layer="cabling/demarcs", stroke="#6941c6", width=wide / 1600, fill="#ffffff"
        ),
        "demarc-label": Style(layer="cabling/demarcs", color="#6941c6"),
    }
    names = [i for i in d.items if isinstance(i, Text)]  # stay over the drops
    d.items = [i for i in d.items if not isinstance(i, Text)]
    for c in found:
        if c.points:
            d.add(Polyline(c.points, style="drop",
                           title=f"{c.source} to {c.tenant}: {c.length_m:g} m",
                           meta=Meta(drop_key(c), "tenant-drop")))  # fmt: skip
    d.items += [replace(i, halo="#ffffff") for i in names]
    for c in found:
        if c.point is None:
            continue
        x, y = c.point
        for r in (size / 2, size * 0.38):
            d.add(Rect(x - r, y - r, 2 * r, 2 * r, style="demarc", title=c.tenant))
        d.add(Text(x, y, "D", size * 0.5, anchor="middle", style="demarc-label"))
    return d


SCHEDULE_HEADER = ("Floor", "Tenant", "Demarcation in", "Drop", "Strands", "Fed from",
                   "Length (m)")  # fmt: skip


def schedule(connections: Iterable[Connection]) -> list[tuple]:
    """A row for each connection, with the columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    connections
        The connections of a floor, or of several.

    Returns
    -------
    list[tuple]
        The rows.
    """
    return [(c.floor, c.tenant, c.room or "none", c.drop.name, str(c.drop.strands),
             c.source or "none", "" if c.length_m is None else f"{c.length_m:.1f}")
            for c in connections]  # fmt: skip


def drop_key(connection: Connection) -> str:
    """The id of a tenant's fiber drop, the same on the plan as in the schedule's CSV.

    Parameters
    ----------
    connection
        How the tenant is connected.

    Returns
    -------
    str
        The id.

    Examples
    --------
    >>> drop_key(Connection("Café", "Ground floor", drop("suite-fiber"), "Café", None))
    'tenant-drop:Ground floor:Café'
    """
    return f"tenant-drop:{connection.floor}:{connection.tenant}"


def schedule_csv(connections: Iterable[Connection]) -> str:
    """The rows of ``schedule`` as CSV text, under a header row.

    Parameters
    ----------
    connections
        The connections of a floor, or of several.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    found = list(connections)
    return csv_text(SCHEDULE_HEADER, schedule(found), [drop_key(c) for c in found])


def schedule_table(connections: Iterable[Connection], *, text_mm: float = 2.0,
                   title: str = "Tenant connections") -> Table:  # fmt: skip
    """The rows of ``schedule`` as a table to place on a sheet.

    Parameters
    ----------
    connections
        The connections of a floor, or of several.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Floor", 22), Column("Tenant", 36), Column("Demarcation in", 26),
            Column("Drop", 32), Column("Strands", 16, "end"), Column("Fed from", 20),
            Column("Length (m)", 20, "end")]  # fmt: skip
    note = "Estimated square to the building, before any pathway is placed."
    return Table(title, cols, schedule(connections), text_mm, notes=[note])
