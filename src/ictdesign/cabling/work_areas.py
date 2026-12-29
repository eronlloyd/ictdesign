"""Work areas placed in a room, from its furniture or by hand, and the outlets each needs.

A room is not one work area: an office with six desks has six. ``work_areas`` makes one from each
desk and meeting table (``data/furniture.toml`` says which kinds of furniture make one, and how
many outlet ports it needs), with the chairs and returns that belong to it. ``propose`` places an
outlet for each, on the wall it stands at or else in the furniture or the floor, and ``check``
finds the work areas with too few ports.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> room = Space("work-area", "201", rect(0, 0, 6000, 4000))
>>> layout = Layout(Floor("Level 2", rect(0, 0, 9000, 6000)), [room])
>>> pieces = [Furniture("desk", rect(500, 50, 1500, 750)),
...           Furniture("chair", rect(1000, 900, 500, 500)),
...           Furniture("table", rect(3000, 1500, 2000, 1000))]
>>> areas = work_areas(layout, pieces)
>>> [(a.name, a.kind, a.ports, a.seats) for a in areas]
[('201-1', 'desk', 2, 1), ('201-2', 'table', 2, 0)]
>>> [str(p) for p in check(layout, areas)]  # doctest: +NORMALIZE_WHITESPACE
['error (work-area): Work area 201-1 has 0 outlet ports; it needs 2.',
 'error (work-area): Work area 201-2 has 0 outlet ports; it needs 2.']
>>> layout.outlets += propose(layout, areas)
>>> [(o.tag, o.faceplate, o.x_mm, o.y_mm) for o in layout.outlets]
[('201-1', '2-port-wall', 1250, 0), ('201-2', '4-port-floor', 4000, 2000)]
>>> check(layout, areas)
[]

One that the furniture doesn't show is written by hand, and one that is there can be changed with
``dataclasses.replace``, such as a desk that needs four ports:

>>> areas = (*areas, PlacedWorkArea("201-3", rect(5000, 3200, 900, 700), "desk", 4, room="201"))
>>> [str(p) for p in check(layout, areas)]
['error (work-area): Work area 201-3 has 0 outlet ports; it needs 4.']

A ``Space`` of kind ``work-area`` is a whole room, and ``cabling.horizontal.check`` asks for the
least ports a room may have. A ``PlacedWorkArea`` is one place in it where somebody works.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from functools import cache
from typing import Any

from ..data import rows
from ..draw import Drawing, Polygon, Style, Text, text_width
from ..draw.sheets import Column, Table
from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    box_inside,
    boxes_overlap,
    grow_box,
    inside,
)
from ..spaces.floor import Layout, Space
from .horizontal import HorizontalError, Jack, Outlet, Problem, faceplates, jack_summary

__all__ = ["Furniture", "FurnitureKind", "PlacedWorkArea", "check", "furniture_kind",
           "furniture_kinds", "kind_of", "plan", "propose", "schedule_table", "served",
           "work_areas"]  # fmt: skip

_AT_WALL_MM = 600.0  # a desk this near a wall is served from it
SEAT_MM = 900.0  # a chair this near a desk or a table is at it
JOIN_MM = 50.0  # a return this near a desk is part of it
REACH_MM = 1500.0  # an outlet this near a work area can serve it
_LONG_DESK_MM = 2400.0  # a longer desk may be for more than one person
_DOOR_MM = 100.0  # to keep clear beside a door's opening
_WALL_MM = 400.0  # a door's shape may stand this far outside the room's face
_NOT_THERE = ("ceiling", "rack")  # mountings no work area is served from


@dataclass(frozen=True, slots=True)
class FurnitureKind:
    """A kind of furniture (``data/furniture.toml``): its predefined types in ``ifc``, the
    ``words`` that name it, and the ``ports`` a work area at it needs, 0 when it makes none. A
    ``seat`` belongs to the nearest desk or table, and one that ``joins`` to the desk it touches.
    ``of`` is the kind it would be taken for by its predefined type alone."""

    slug: str
    name: str
    ifc: tuple[str, ...]
    words: tuple[str, ...]
    source: str
    ports: int = 0
    seat: bool = False
    joins: bool = False
    of: str = ""


@dataclass(frozen=True, slots=True)
class Furniture:
    """A piece of furniture on the plan: its ``kind`` (a ``FurnitureKind`` slug, or empty when it
    isn't known), its ``outline`` in the layout's coordinates, its ``name`` and its id in the
    model it came from."""

    kind: str
    outline: tuple[Point, ...]
    name: str = ""
    source_id: str = ""

    def __post_init__(self):
        if self.kind:
            furniture_kind(self.kind)


@dataclass(frozen=True, slots=True)
class PlacedWorkArea:
    """One place where somebody works: its ``name``, its ``outline`` in the layout's coordinates,
    the ``kind`` of furniture there, the outlet ``ports`` it needs, the ``room`` it is in (a
    ``Space`` name), its ``seats``, the ids of its furniture in the model it came from, what a
    person should ``verify``, and the ``desk`` or table itself, without its chairs, which says
    whether an outlet can be on a wall (the whole ``outline`` when empty)."""

    name: str
    outline: tuple[Point, ...]
    kind: str = "desk"
    ports: int = 2
    room: str = ""
    seats: int = 0
    source_ids: tuple[str, ...] = ()
    verify: str = ""
    desk: tuple[Point, ...] = ()

    def __post_init__(self):
        if not self.name:
            raise HorizontalError("A work area needs a name.")
        if self.ports < 0:
            raise HorizontalError(f"Work area {self.name} can't need {self.ports} ports.")
        furniture_kind(self.kind)


@cache
def _kinds() -> dict[str, FurnitureKind]:
    return {
        r["slug"]: FurnitureKind(**{**r, "ifc": tuple(r["ifc"]), "words": tuple(r["words"])})
        for r in rows("furniture", "furniture")
    }


def furniture_kinds() -> tuple[FurnitureKind, ...]:
    """Every kind of ``data/furniture.toml``.

    Returns
    -------
    tuple[FurnitureKind, ...]
        The kinds, in the file's order.
    """
    return tuple(_kinds().values())


def furniture_kind(slug: str) -> FurnitureKind:
    """A kind of furniture by its slug.

    Parameters
    ----------
    slug
        The slug.

    Returns
    -------
    FurnitureKind
        The kind.

    Raises
    ------
    HorizontalError
        There is no such kind.

    >>> furniture_kind("desk").ports
    2
    """
    try:
        return _kinds()[slug]
    except KeyError:
        raise HorizontalError(
            f"Unknown furniture {slug!r}; one of {', '.join(_kinds())}."
        ) from None


def kind_of(said: str, predefined: str = "") -> str:
    """The kind a piece of furniture is, from its IFC predefined type or else from the words of
    its name; empty when neither says. A name can say more than a type does: a coffee table is
    also a ``TABLE``.

    >>> kind_of("M_Desk Chair:Standard"), kind_of("Table w Chairs"), kind_of("x", "FILECABINET")
    ('chair', 'table', 'storage')
    >>> kind_of("Coffee table", "TABLE")
    'low-table'
    """
    typed = next((k.slug for k in furniture_kinds() if predefined in k.ifc), "")
    text = " ".join(re.findall(r"[a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", said).lower()))
    for k in furniture_kinds():
        if typed in ("", k.of) and any(re.search(rf"\b{w}\b", text) for w in k.words):
            return k.slug
    return typed


def _gap(a: Box, b: Box) -> float:
    """The distance between two boxes, 0 when they touch."""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _middle(outline: Sequence[Point]) -> Point:
    x0, y0, x1, y1 = bounding_box(outline)
    return (x0 + x1) / 2, (y0 + y1) / 2


def _box(pieces: Iterable[Furniture]) -> tuple[Point, ...]:
    """The box around some furniture, as an outline."""
    x0, y0, x1, y1 = bounding_box(p for f in pieces for p in f.outline)
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


def _room(layout: Layout, p: Point) -> Space | None:
    """The smallest space the point is in."""
    return min((s for s in layout.spaces if inside(p, s.outline)), key=lambda s: s.area_m2,
               default=None)  # fmt: skip


def work_areas(layout: Layout, furniture: Iterable[Furniture]) -> tuple[PlacedWorkArea, ...]:
    """A work area for each desk and meeting table, with the chairs and returns that are its own.

    Parameters
    ----------
    layout
        The floor layout, whose spaces are the rooms.
    furniture
        The furniture, such as ``ifc.furniture`` reads.

    Returns
    -------
    tuple[PlacedWorkArea, ...]
        The work areas, named after their room and numbered from its northwest corner. Each
        outline is the box around its furniture.
    """
    pieces = [(f, bounding_box(f.outline), _room(layout, _middle(f.outline)))
              for f in furniture if f.kind]  # fmt: skip
    mains = [p for p in pieces if furniture_kind(p[0].kind).ports]
    own: list[list[Furniture]] = [[m[0]] for m in mains]
    for f, box, room in pieces:
        k = furniture_kind(f.kind)
        if not (k.seat or k.joins):
            continue
        near = [(_gap(box, b), n) for n, (m, b, r) in enumerate(mains)
                if r is room and (k.seat or m.kind == "desk")]  # fmt: skip
        if near and min(near)[0] <= (SEAT_MM if k.seat else JOIN_MM):
            own[min(near)[1]].append(f)
    count: dict[str, int] = {}
    out = []
    order = sorted(range(len(mains)), key=lambda n: (mains[n][1][1], mains[n][1][0]))
    for n in order:
        main, box, room = mains[n]
        base = room.name if room is not None else "WA"
        count[base] = count.get(base, 0) + 1
        why = []
        if room is None:
            why.append("it is in no room")
        if main.kind == "desk" and max(box[2] - box[0], box[3] - box[1]) > _LONG_DESK_MM:
            why.append("a desk this long may be for more than one person")
        out.append(PlacedWorkArea(
            f"{base}-{count[base]}", _box(own[n]), main.kind,
            furniture_kind(main.kind).ports, room.name if room is not None else "",
            sum(furniture_kind(f.kind).seat for f in own[n]),
            tuple(f.source_id for f in own[n] if f.source_id), "; ".join(why),
            _box(f for f in own[n] if not furniture_kind(f.kind).seat)))  # fmt: skip
    return tuple(out)


def served(layout: Layout, areas: Sequence[PlacedWorkArea]) -> dict[str, tuple[Outlet, ...]]:
    """The outlets that serve each work area: those for data or voice in its room that are
    nearer to it than to any other, up to ``REACH_MM`` away, or are tagged with its name.

    Parameters
    ----------
    layout
        The floor layout, its outlets in ``layout.outlets``.
    areas
        The work areas.

    Returns
    -------
    dict[str, tuple[Outlet, ...]]
        Each work area's outlets, by its name.
    """
    out: dict[str, list[Outlet]] = {a.name: [] for a in areas}
    for o in layout.outlets:
        if o.use not in ("data", "voice") or o.mounting in _NOT_THERE:
            continue
        at = (o.x_mm, o.y_mm, o.x_mm, o.y_mm)
        near = []
        for a in areas:
            gap = _gap(at, bounding_box(a.outline))
            if gap <= REACH_MM and not (o.space and a.room and o.space != a.room):
                # An outlet tagged with a work area's name is for it, however near the next one is.
                near.append((o.tag != a.name, gap, a.name))
        if near:
            out[min(near)[2]].append(o)
    return {k: tuple(v) for k, v in out.items()}


def check(layout: Layout, areas: Sequence[PlacedWorkArea]) -> list[Problem]:
    """The work areas with too few outlet ports, and names used twice.

    Parameters
    ----------
    layout
        The floor layout, its outlets in ``layout.outlets``.
    areas
        The work areas.

    Returns
    -------
    list[Problem]
        A ``duplicate`` for each name used twice, and a ``work-area`` for each area whose
        outlets (``served``) have fewer ports than it needs.
    """
    names = [a.name for a in areas]
    out = [Problem("duplicate", f"Two work areas are named {n}.", (n,))
           for n in dict.fromkeys(names) if names.count(n) > 1]  # fmt: skip
    has = served(layout, areas)
    for a in areas:
        n = sum(len(o.jacks) for o in has[a.name])
        if n < a.ports:
            out.append(Problem("work-area", f"Work area {a.name} has {n} outlet "
                               f"port{'' if n == 1 else 's'}; it needs {a.ports}.",
                               (a.name,)))  # fmt: skip
    return out


def _on_wall(layout: Layout, a: PlacedWorkArea) -> Point | None:
    """A point on the nearest wall of the room beside the work area, clear of the doors."""
    room = next((s for s in layout.spaces if s.name == a.room), None)
    if room is None:
        return None
    x0, y0, x1, y1 = bounding_box(a.desk or a.outline)
    doors = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "door"]
    best: tuple[float, Point] | None = None
    ring = room.outline
    for p, q in zip(ring, (*ring[1:], ring[0]), strict=True):
        flat = abs(p[1] - q[1]) < 1.0
        if not flat and abs(p[0] - q[0]) >= 1.0:
            continue  # at an angle: the furniture is served from the floor
        run = 0 if flat else 1
        at = p[1 - run]
        far = max((y0, x0)[run] - at, at - (y1, x1)[run], 0.0)
        lo = max(min(p[run], q[run]), (x0, y0)[run])
        hi = min(max(p[run], q[run]), (x1, y1)[run])
        if far > _AT_WALL_MM or hi <= lo or (best is not None and far >= best[0]):
            continue
        dx, dy = (_DOOR_MM, _WALL_MM) if flat else (_WALL_MM, _DOOR_MM)
        shut = [(d[0] - dx, d[1] - dy, d[2] + dx, d[3] + dy) for d in doors]
        for part in (0.5, 0.25, 0.75, 0.05, 0.95):
            v = round(lo + (hi - lo) * part)
            x, y = (v, at) if flat else (at, v)
            if not any(d[0] < x < d[2] and d[1] < y < d[3] for d in shut):
                best = far, (x, y)
                break
    return best[1] if best is not None else None


def propose(layout: Layout, areas: Sequence[PlacedWorkArea], *, media: str = "cat6a",
            served_from: str = "") -> list[Outlet]:  # fmt: skip
    """An outlet for each work area that has too few ports, for a person to accept or move.

    Parameters
    ----------
    layout
        The floor layout. It isn't changed: add what you accept to ``layout.outlets``.
    areas
        The work areas.
    media
        The media of every jack.
    served_from
        The telecommunications space the cables come from, when it is known.

    Returns
    -------
    list[Outlet]
        The outlets, each tagged with its work area's name: on a wall within ``_AT_WALL_MM``
        of the area and clear of the doors, else in the furniture for a desk, or in a floor box
        for a table. Each has the ports that are missing, and the smallest faceplate for them.

    Raises
    ------
    HorizontalError
        A work area needs more ports than any faceplate there has.
    """
    has = served(layout, areas)
    taken = {o.tag for o in layout.outlets}
    out = []
    for a in areas:
        need = a.ports - sum(len(o.jacks) for o in has[a.name])
        if need <= 0:
            continue
        at = _on_wall(layout, a)
        where = "wall" if at is not None else "furniture" if a.kind == "desk" else "floor"
        x, y = at or _middle(a.desk or a.outline)
        plate = min((f for f in faceplates(where) if f.ports >= need and not f.mutoa),
                    key=lambda f: f.ports, default=None)  # fmt: skip
        if plate is None:
            raise HorizontalError(f"Work area {a.name} needs {need} more ports, and no {where} "
                                  "faceplate has that many.")  # fmt: skip
        tag, n = a.name, 1
        while tag in taken:
            n += 1
            tag = f"{a.name}.{n}"
        taken.add(tag)
        out.append(Outlet(tag, round(x), round(y), plate.slug, (Jack(media),) * need,
                          space=a.room, served_from=served_from))  # fmt: skip
    return out


def schedule_table(layout: Layout, areas: Sequence[PlacedWorkArea], *, text_mm: float = 2.0,
                   title: str = "Work areas") -> Table:  # fmt: skip
    """The work areas and what serves each, as a table to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout, its outlets in ``layout.outlets``.
    areas
        The work areas.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        A row for each work area.
    """
    cols = [Column("Work area", 26), Column("Room", 32), Column("At", 28),
            Column("Seats", 12, "end"), Column("Ports needed", 22, "end"),
            Column("Ports", 12, "end"), Column("Outlets", 34), Column("Jacks", 30)]  # fmt: skip
    has = served(layout, areas)
    body = [(a.name, a.room, furniture_kind(a.kind).name, str(a.seats), str(a.ports),
             str(sum(len(o.jacks) for o in has[a.name])), " ".join(o.tag for o in has[a.name]),
             "; ".join(jack_summary(o) for o in has[a.name])) for a in areas]  # fmt: skip
    return Table(title, cols, body, text_mm, notes=["Ports needed are planning values, to agree "
                                                    "with the owner."])  # fmt: skip


def plan(layout: Layout, areas: Sequence[PlacedWorkArea], furniture: Iterable[Furniture] = (),
         *, proposed: Sequence[Outlet] = (), **options: Any) -> Drawing:  # fmt: skip
    """The floor plan with the furniture and the work areas on it, each with the ports it has of
    those it needs, in red where they are too few.

    Parameters
    ----------
    layout
        The floor layout.
    areas
        The work areas.
    furniture
        The furniture to draw.
    proposed
        Outlets nobody has accepted yet, such as ``propose`` gives, drawn gray. They
        count as ports to come and not as ports a work area has.
    options
        What ``spaces.floor_plan.floor_plan`` takes.

    Returns
    -------
    Drawing
        The plan at full size, in millimeters.
    """
    from ..spaces.floor_plan import draw_outlets, floor_plan

    furniture = tuple(furniture)
    around = [bounding_box(a.outline) for a in areas]
    busy = [bounding_box(f.outline) for f in furniture] + around
    busy += [(b[0], b[3], b[2], b[3] + 200.0) for b in around]  # the work areas' labels
    d = floor_plan(layout, **{"avoid": busy, "grouped": False, **options})
    if proposed:
        draw_outlets(
            d, replace(layout, outlets=list(proposed), consolidation_points=[]), "proposed-"
        )
    d.styles |= {
        "furniture": Style(layer="spaces/furniture", stroke="#898781", width=10.0),
        "work-area": Style(layer="cabling/work-areas", stroke="#127a55", width=16.0, dash=True),
        "work-area-short": Style(layer="cabling/work-areas", stroke="#b42318", width=16.0,
                                 dash=True),
        "work-area-label": Style(layer="cabling/work-areas/labels", color="#127a55"),
        "work-area-short-label": Style(layer="cabling/work-areas/labels", color="#b42318"),
        "proposed-outlet": Style(layer="cabling/outlets/proposed", fill="#ffffff",
                                 stroke="#8a8984", width=10.0),
        "proposed-outlet-box": Style(layer="cabling/outlets/proposed", stroke="#6b6a66",
                                     width=8.0, dash=True),
        "proposed-outlet-label": Style(layer="cabling/outlets/proposed", color="#6b6a66"),
    }  # fmt: skip
    for name in ("space-label", "outlet-label", "proposed-outlet-label"):
        d.styles[name] = replace(d.styles[name], halo="#ffffff")
    # The rooms' and the outlets' labels go over the furniture, the rooms' where there is space.
    over = [i for i in d.items if isinstance(i, Text) and i.style in d.styles
            and i.style.endswith(("space-label", "outlet-label"))]  # fmt: skip
    d.items = [i for i in d.items if not any(i is o for o in over)]
    for f in furniture:
        d.add(Polygon(f.outline, style="furniture", title=f.name or f.kind))
    has, coming = served(layout, areas), served(replace(layout, outlets=list(proposed)), areas)
    for a in areas:
        n, more = (sum(len(o.jacks) for o in s[a.name]) for s in (has, coming))
        style = "work-area" if n + more >= a.ports else "work-area-short"
        x0, y0, x1, y1 = grow_box(bounding_box(a.outline), 60.0)
        d.add(Polygon(((x0, y0), (x1, y0), (x1, y1), (x0, y1)), style=style,
                      title=f"Work area {a.name}"))  # fmt: skip
        said = f"{a.name}: {n} of {a.ports} ports"
        if more:
            said = f"{a.name}: {n} ports, {more} proposed" if n else f"{a.name}: {more} proposed"
        size = min(110.0, 110.0 * (x1 - x0) / text_width(said, 110.0))
        d.add(Text((x0 + x1) / 2, y1 + size * 1.1, said, size, style=f"{style}-label",
                   halo="#ffffff"))  # fmt: skip
    for s in layout.spaces:
        _clear_label(d, over, s, busy)
    d.items += over
    return d


def _clear_label(d: Drawing, over: list, s: Space, busy: Sequence[Box]) -> None:
    """Move a room's name, and its area under it, to the first place in the room that has no
    furniture; leave them where they are when there is none."""
    x0, y0, x1, y1 = bounding_box(s.outline)
    name = next((n for n, i in enumerate(over) if i.style == "space-label"
                 and (i.x, i.y) == (x0 + 150, y0 + 220)), None)  # fmt: skip
    area = next((n for n, i in enumerate(d.items) if isinstance(i, Text) and i.style == "note"
                 and (i.x, i.y) == (x0 + 150, y0 + 470)), None)  # fmt: skip
    if name is None or area is None:
        return
    wide, deep, step = text_width(over[name].text, 200) + 200, 620.0, 250.0
    for row in range(int((y1 - y0 - deep) // step) + 1):
        for col in range(int((x1 - x0 - wide) // step) + 1):
            x, y = x0 + 50 + col * step, y0 + row * step
            box = (x, y, x + wide, y + deep)
            if any(boxes_overlap(box, b) for b in busy) or not box_inside(box, s.outline):
                continue
            over[name] = replace(over[name], x=x + 100, y=y + 220)
            d.items[area] = replace(d.items[area], x=x + 100, y=y + 470)
            return
