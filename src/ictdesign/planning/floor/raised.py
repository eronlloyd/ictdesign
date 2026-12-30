"""A hall's raised floor, checked under everything a hall plan puts on it (#1140, #994).

``HallRaisedFloor`` is ``[raised_floor]`` in a hall's file: the floor's height, its panel and what
each kind of cabinet weighs when full. ``check_raised`` lays that floor (``spaces.raised_floor``)
on the tiles of the hall's ``FloorGrid``, so a tile has one name everywhere, and checks it under the
cabinets, the reserved areas, the racking's posts and the way of each load of equipment. It says
which tiles need a stronger panel, and lays it there, and which need support from the floor's maker.

Racking stands on the slab: its posts go through the panels. The posts and beams are sized for that
longer post (``pathways.racking.from_slab``). On a site where that can't be done, a racking whose
``footing`` is ``"panels"`` stands on them, and what each of its posts carries is a load like a
cabinet's. Closed aisles stand on the cabinets or hang from the
racking, so they put nothing on the floor of their own.

>>> from ictdesign.planning.floor.areas import FloorGrid
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> gpu = Rack(rack_type("generic-cabinet-42u-600x1070"), name="GPU1")
>>> hall = Layout(Floor("Hall", rect(0, 0, 6000, 4800)), racks=[PlacedRack(gpu, 1200, 1200)])
>>> want = HallRaisedFloor(weight_kg={"GPU*": 2000})
>>> found = check_raised(hall, FloorGrid.of(hall), want)
>>> dict(found.stronger)
{'C3': 'concrete-2500', 'D3': 'concrete-2500'}
>>> found.problems
()
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Any

from ...draw import Drawing, Group, Meta, Rect, Text
from ...geometry.plan import Box, bounding_box, boxes_overlap
from ...pathways.racking import check_racking
from ...precision import within
from ...problems import Problem
from ...spaces.floor import Layout
from ...spaces.keys import rack_name
from ...spaces.raised_floor import (
    FloorLoad,
    FloorResult,
    RaisedFloor,
    RaisedFloorError,
    RowTiles,
    check_loads,
    floor_rule,
    panel,
    panels_for,
    rack_load,
    understructure,
)
from ...spaces.raised_floor_access import Way, WayIn, check_way_in
from ...supports.racking import tube
from .areas import RESERVED, FloorGrid, Length, ReservedArea, _mm
from .rules import RuleError

if TYPE_CHECKING:
    from .equipment import EquipmentRoutes

__all__ = ["HallRaisedFloor", "RaisedHall", "add_raised", "check_raised"]

PANEL_MM = 599.0, 610.0  # the sides a panel can have: every rating is for 600 mm or 24 in
STRONGER, SUPPORT = "#c6f0dd", "#b7791f"  # the marks on a plan


@dataclass(frozen=True, slots=True)
class HallRaisedFloor:
    """The raised floor to lay: its ``height`` from the slab to the top of the panels (a number of
    millimeters, or text such as ``"24 in"``), its ``panel`` and ``understructure``
    (``spaces.raised_floor.panels``), and what cabinets weigh with everything in them
    (``weight_kg``): by kind or by name, ``*`` for any letters, the first that fits. ``stronger``
    is the panel for the tiles that need more than ``panel``; the lightest that will do when left
    out."""

    height: Length = 600
    panel: str = "concrete-1250"
    understructure: str = "bolted-stringer"
    stronger: str = ""
    weight_kg: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        try:
            for slug in (self.panel, self.stronger):
                if slug:
                    panel(slug)
            least = understructure(self.understructure).least_height_mm
        except RaisedFloorError as e:
            raise RuleError(str(e)) from None
        if self.height_mm < max(least, 1):
            raise RuleError(f"height: {self.height_mm:g} mm is too low for its pedestals, which "
                            f"start at {least:g} mm.")  # fmt: skip
        for who, kg in self.weight_kg.items():
            if not 0 < kg < math.inf:
                raise RuleError(f"weight_kg: {who}: {kg} is not a cabinet's weight.")

    @property
    def height_mm(self) -> float:
        """Its height in millimeters."""
        return _mm(self.height, "height")

    def weighs(self, *names: str) -> float | None:
        """What a cabinet weighs when full.

        Parameters
        ----------
        names
            What it is called: its name, its kind.

        Returns
        -------
        float | None
            The first weight whose pattern fits one of them, or None.
        """
        return next((kg for who, kg in self.weight_kg.items()
                     if any(fnmatchcase(n, who) for n in names)), None)  # fmt: skip


@dataclass(frozen=True)
class RaisedHall:
    """What ``check_raised`` found. ``floor`` is the floor to lay, with the ``stronger`` panel of
    each tile that needs one, by the tile's name. ``support`` names the tiles that need more
    pedestals: a cabinet's foot is on a cut panel, or a corner has no pedestal. ``posts_by_base``
    and ``posts_by_stringer`` name the racking posts that stand where a pedestal's base or a
    stringer is. ``on_panels`` are the posts that stand on the panels instead, each as a load with
    what it puts down. ``unweighed`` are the cabinets counted empty, for want of a weight.
    ``result`` has the load on every tile and pedestal, and ``ways`` the way of each load of
    equipment. ``problems`` are what is still wrong with this floor."""

    floor: RaisedFloor
    result: FloorResult
    ways: tuple[WayIn, ...] = ()
    stronger: Mapping[str, str] = field(default_factory=dict)
    support: tuple[str, ...] = ()
    posts_by_base: tuple[str, ...] = ()
    posts_by_stringer: tuple[str, ...] = ()
    unweighed: tuple[str, ...] = ()
    on_panels: tuple[FloorLoad, ...] = ()
    problems: tuple[Problem, ...] = ()

    @property
    def ok(self) -> bool:
        """Nothing on this floor is over its rating."""
        return not any(p.severity == "error" for p in self.problems)

    def panels(self) -> list[tuple[str, int]]:
        """How many tiles are laid with each panel, by the panel's name, the most first."""
        return Counter(t.panel.label for t in self.floor.tiles).most_common()


def _floor(layout: Layout, grid: FloorGrid, want: HallRaisedFloor,
           holes: Sequence[Box]) -> RaisedFloor:  # fmt: skip
    """The floor on the hall's tiles, laid with its usual panel."""
    if not PANEL_MM[0] <= grid.tile_mm <= PANEL_MM[1]:
        raise RuleError(f"raised_floor: its panels are rated at 600 mm or 24 in square, and the "
                        f"grid's tile is {grid.tile_mm:g} mm.")  # fmt: skip
    first = grid.origin_mm
    columns = tuple(bounding_box(k.outline) for k in layout.floor.keepouts
                    if k.on_floor and k.kind in ("column", "shaft"))  # fmt: skip
    try:
        tiles = RowTiles("Floor tiles", first, grid.tile_mm)
        return RaisedFloor(tuple(layout.floor.outline), tiles, want.height_mm, want.panel, {},
                           columns, want.understructure, tuple(holes))  # fmt: skip
    except RaisedFloorError as e:
        raise RuleError(f"raised_floor: {e}") from None


def _posts(layout: Layout) -> dict[str, Box]:
    """The footprint of each racking post that goes through the floor, by its name."""
    out: dict[str, Box] = {}
    for r in layout.racking:
        if r.footing == "panels":
            continue
        half = tube(r.post).side_mm / 2
        out |= {r.label((x, y)): (x - half, y - half, x + half, y + half) for x, y in r.posts}
    return out


def _plates(layout: Layout) -> dict[str, Box]:
    """The base plate on the slab under each racking post that goes through the floor."""
    out: dict[str, Box] = {}
    for r in layout.racking:
        if r.footing != "panels":
            a, b = (v / 2 for v in r.plate)
            out |= {r.label((x, y)): (x - a, y - b, x + a, y + b) for x, y in r.posts}
    return out


def _holes(posts: Mapping[str, Box]) -> list[Box]:
    """The hole each post needs in the panels."""
    clear = floor_rule("post-clear-mm")
    return [(a - clear, b - clear, c + clear, d + clear) for a, b, c, d in posts.values()]


def _on_panels(layout: Layout) -> list[FloorLoad]:
    """The posts that stand on the panels, each with all it puts down on one spot."""
    if not any(r.footing == "panels" for r in layout.racking):
        return []
    out = []
    for r, result in check_racking(layout):
        half = tube(r.post).side_mm / 2
        for p in result.posts if r.footing == "panels" else ():
            x, y = p.x_mm, p.y_mm
            out.append(FloorLoad(r.label((x, y)), (x - half, y - half, x + half, y + half),
                                 p.down_kg, ((x, y),), sideways_kg=p.sideways_kg))  # fmt: skip
    return out


def _by_posts(floor: RaisedFloor, posts: Mapping[str, Box],
              plates: Mapping[str, Box]) -> tuple[list[str], list[str]]:  # fmt: skip
    """The posts whose base plate lies on a pedestal's base, and the others that cut a stringer."""
    half = floor_rule("base-mm") / 2
    on_base, on_line = [], []
    pitch, (ox, oy) = floor.grid.pitch_mm, floor.grid.origin_mm
    stands = {(p.x_mm, p.y_mm) for p in floor.pedestals}
    for name, box in posts.items():
        # the nearest line of pedestals each way: a post is far smaller than a tile
        x, y = (o + round(((a + b) / 2 - o) / pitch) * pitch
                for o, a, b in ((ox, box[0], box[2]), (oy, box[1], box[3])))  # fmt: skip
        crosses = box[0] < x < box[2], box[1] < y < box[3]
        base = (x - half, y - half, x + half, y + half)
        if any(math.dist((x, y), p) < 1 for p in stands) and boxes_overlap(base, plates[name]):
            on_base.append(name)
        elif any(crosses):
            on_line.append(name)
    return on_base, on_line


def _loads(layout: Layout, want: HallRaisedFloor, kinds: Mapping[str, str],
           areas: Iterable[ReservedArea]) -> tuple[list[FloorLoad], list[str]]:  # fmt: skip
    """The cabinets and the reserved areas as loads, and the cabinets with no weight given."""
    out, unknown = [], []
    for r in layout.racks:
        name = rack_name(layout, r)
        kg = want.weighs(name, kinds.get(name, name))
        if kg is None:
            unknown.append(name)
        out.append(rack_load(r, name, kg))
    where = {k.name: bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == RESERVED}
    out += [FloorLoad(a.name, where[a.name], a.weight_kg) for a in areas
            if a.weight_kg and a.name in where]  # fmt: skip
    return out, unknown


def _stronger(floor: RaisedFloor, result: FloorResult, ways: Iterable[WayIn],
              slug: str) -> dict[str, str]:  # fmt: skip
    """A panel for each tile whose own is too weak: one kind for all of them where one will do.
    Airflow panels stay as they are."""
    point = {t.tile: t.load_kn for t in result.tiles}
    weak = {t.tile: None for t in result.tiles if not within(t.load_kn, t.limit_kn)}
    weak |= {str(p.refs[0]): None for p in result.problems if p.kind == "uniform"}
    wheel: dict[str, float] = {}
    passes: Counter[str] = Counter()
    for w in ways:
        weak |= dict.fromkeys(w.weak)
        for tile, n in w.passes.items():
            passes[tile] += n
            wheel[tile] = max(wheel.get(tile, 0.0), w.wheel_kn)
    for t in floor.changed:  # only airflow panels are changed so far
        weak.pop(t, None)
    if slug:
        return dict.fromkeys(weak, slug)

    def lightest(tiles: Iterable[str]) -> str:
        tiles = list(tiles)
        fits = panels_for(point_kn=max(point.get(t, 0.0) for t in tiles),
                          rolling_kn=max(wheel.get(t, 0.0) for t in tiles),
                          passes=max(1, *(passes[t] for t in tiles)))  # fmt: skip
        return next((p.slug for p in fits if p.design_kn > floor.panel.design_kn), "")

    each = {t: p for t in weak if (p := lightest([t]))}  # no panel will do for the others
    one = lightest(each) if each else ""
    return dict.fromkeys(each, one) if one else each


def check_raised(layout: Layout, grid: FloorGrid, want: HallRaisedFloor, *,
                 kinds: Mapping[str, str] | None = None, areas: Iterable[ReservedArea] = (),
                 routes: Iterable[EquipmentRoutes] = (), cutouts: Iterable[Box] = (),
                 airflow: Mapping[str, str] | None = None) -> RaisedHall:  # fmt: skip
    """Lay a hall's raised floor and check it under what stands on it and what rolls over it.

    Parameters
    ----------
    layout
        The hall, with its cabinets, its racking up and its areas reserved.
    grid
        The hall's tiles.
    want
        The floor to lay.
    kinds
        The kind of each cabinet, by the cabinet's name, to find its weight by.
    areas
        The reserved areas; those with a weight are loads.
    routes
        The routes of each load of equipment (``planning.floor.equipment``). Each load is taken to
        go to every cabinet its routes reach, once.
    cutouts
        Openings for cables, on top of the holes for the racking's posts
        (``pathways.underfloor.cutout``).
    airflow
        The tiles with an airflow panel, each with the panel's slug. They keep it whatever stands
        on them or rolls over them, and ``problems`` says where it is too weak.

    Returns
    -------
    RaisedHall
        The floor with stronger panels where they are needed, and what is still wrong with it.

    Raises
    ------
    RuleError
        The floor can't be laid, such as on tiles of a size no panel has.
    """
    posts = _posts(layout)
    floor = _floor(layout, grid, want, [*_holes(posts), *cutouts])
    if airflow:
        floor = replace(floor, changed=dict(airflow))
    loads, unknown = _loads(layout, want, kinds or {}, areas)
    standing = _on_panels(layout)
    loads += standing
    moves: list[tuple[EquipmentRoutes, list[Way]]] = []
    for r in routes:
        stopped = {s.rack for s in r.cut_off}
        moves.append((r, [Way(r.to_rack(p).points, p.box_mm) for p in layout.racks
                          if rack_name(layout, p) not in stopped]))  # fmt: skip

    def check(on: RaisedFloor) -> tuple[FloorResult, tuple[WayIn, ...]]:
        return check_loads(on, loads), tuple(check_way_in(on, r.load, w) for r, w in moves if w)

    result, ways = check(floor)
    changed = _stronger(floor, result, ways, want.stronger)
    if changed:
        floor = replace(floor, changed={**floor.changed, **changed})
        result, ways = check(floor)
    support = dict.fromkeys(str(p.refs[0]) for p in result.problems
                            if p.kind in ("cut-panel", "corner"))  # fmt: skip
    on_base, on_line = _by_posts(floor, posts, _plates(layout))
    wrong = [p for p in result.problems if p.kind not in ("cut-panel", "corner")]
    wrong += [p for w in ways for p in w.problems]
    wrong.sort(key=lambda p: p.severity != "error")
    return RaisedHall(floor, result, ways, changed, tuple(support), tuple(on_base),
                      tuple(on_line), tuple(unknown), tuple(standing), tuple(wrong))  # fmt: skip


def add_raised(d: Drawing, found: RaisedHall, *, layer: str = "grid/raised-floor") -> Drawing:
    """Mark on a hall's plan the tiles that need a stronger panel, in green, and those that need
    more pedestals, outlined in amber.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``.
    found
        What ``check_raised`` found.
    layer
        The layer for the outlines and the key, so that a reader can hide them.

    Returns
    -------
    Drawing
        The plan, with the marks and a key under it.
    """
    line = found.floor.grid.pitch_mm / 20
    support = set(found.support)
    # The panels go right over the room's own floor, under its columns, aisles and names.
    first = next((n for n, i in enumerate(d.items) if getattr(i, "style", "") == "floor"), -1)
    base = d.layer_of(d.items[first]) if first >= 0 else "0"
    runs: list[list[Any]] = []  # neighbors in a line with one panel: first, last, box
    for t in sorted(found.floor.tiles, key=lambda t: (t.box[1], t.box[0])):
        a, b, c, e = t.box
        if t.name in found.stronger:
            if runs and runs[-1][2][1:] == [b, a, e] and runs[-1][1].panel == t.panel:
                runs[-1][1:] = t, [runs[-1][2][0], b, c, e]
            else:
                runs.append([t, t, [a, b, c, e]])
        if t.name in support:
            d.add(Rect(a + line, b + line, c - a - 2 * line, e - b - 2 * line, fill="none",
                       stroke=SUPPORT, width=line, layer=layer,
                       title=f"{t.name}: more pedestals"))  # fmt: skip
    under = [Rect(a, b, c - a, e - b, fill=STRONGER, stroke="none", layer=base,
                  title=f"{' to '.join(dict.fromkeys((t.name, u.name)))}: {t.panel.label}")
             for t, u, (a, b, c, e) in runs]  # fmt: skip
    tints: list[Any] = []
    rest: list[Any] = []
    for i in d.items[first + 1 :]:
        # The tint of a pod or an MDA goes under the panels too, and its name stays over them.
        if isinstance(i, Group) and i.items and getattr(i.items[0], "style", "")[:6] == "space-":
            tints.append(replace(i, items=(i.items[0],)))
            rest.append(replace(i, items=tuple(i.items[1:]), title="", meta=Meta()))
        else:
            rest.append(i)
    if under:
        d.items[first + 1 :] = [*tints, *under, *rest]
    keys: list[tuple[str, str, str]] = []  # what it says, its fill and its outline
    if found.stronger:
        names = " or ".join(panel(s).label for s in dict.fromkeys(found.stronger.values()))
        keys.append((f"{len(found.stronger):,} tiles: {names}", STRONGER, "none"))
    if support:
        keys.append((f"{len(support):,} tiles: more pedestals", "none", SUPPORT))
    x0, _, x1, _ = bounding_box(found.floor.outline)
    size = min(max(0.008 * (x1 - x0), 140), 300)
    drawn = d.bounds()
    low = drawn[3] if drawn else 0.0
    for n, (label, fill, stroke) in enumerate(keys):
        y = low + (n + 1) * 1.8 * size
        d.add(Rect(x0, y - size, size, size, fill=fill, stroke=stroke, width=line,
                   layer=layer),
              Text(x0 + 1.6 * size, y, label, size, anchor="start", layer=layer))  # fmt: skip
    return d.fit(size * 1.5) if d.view and keys else d
