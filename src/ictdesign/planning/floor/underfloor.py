"""What runs under a hall's raised floor: cable trays, cooling air and the bonding grid (#1140).

``HallUnderfloor`` is ``[underfloor]`` in a hall's file. Its ``cables`` says which cables run under
the floor: ``["*"]`` for all of them, some by their assembly or fabric for a hall with trays both
overhead and below, or none. ``HallUnderfloor.trays`` gives the search the trays to lay
(``planning.floor.pods.FloorTrays``), so its fills and lengths are found by the code that finds
them overhead, and each tray lies between two lines of pedestals from the start.

``check_under`` takes the layout the search found and adds what else is down there: every tray
tier, an opening in a panel at each cabinet with cables below, airflow panels for the ``heat_kw``
of the cabinets, and a bonding grid. It checks the floor under the cabinets and the way in again
with those openings and panels in it, then the trays against the pedestals, the slab, the columns
and the racking's posts, the brackets that hold them, the room that is left for the air, and the
grid.

>>> from ictdesign.planning.floor.hall_file import example
>>> want = HallUnderfloor(cables=("MPO trunk",))
>>> cables = want.split(example().cables())
>>> [(c.assembly.name, c.under, c.tray_tier) for c in cables[1:3]]
[('MPO cord', False, 1), ('MPO trunk', True, 1)]
>>> trays = want.trays(PodTrays(), cables, height_mm=600, tile_mm=600)
>>> trays.overhead.row_in, trays.under_floor.row_in, trays.under_floor.elevation_mm
((24, 6), (18, 6), -277.4)
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase

from ...data import by_slug
from ...draw import Drawing, Layer, Line, Rect, Text, text_width
from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box
from ...pathways.components import components
from ...pathways.connections import CLEAR_MM
from ...pathways.services import as_pathways
from ...pathways.underfloor import (
    BracketLoad,
    bracket_loads,
    brackets,
    check_brackets,
    check_cutouts,
    check_fittings,
    check_underfloor,
)
from ...precision import fmt
from ...problems import Problem
from ...spaces.bonding import Bond, Busbar
from ...spaces.floor import TIER_MM, Layout, Pathway
from ...spaces.keys import rack_name
from ...spaces.raised_floor import RaisedFloor, RaisedFloorError, Tile, floor_rule, load_text, panel
from ...spaces.raised_floor_airflow import (
    Airflow,
    PlenumCut,
    check_airflow,
    check_plenum,
    lay_airflow,
    plenum_cuts,
)
from ...spaces.raised_floor_bonding import BondingGrid, bonding_grid, check_grid
from .areas import FloorGrid, ReservedArea
from .equipment import EquipmentRoutes
from .pod_cables import PodCable, PodCabling
from .pods import IN, FloorTrays, PodTrays
from .raised import HallRaisedFloor, RaisedHall, _floor, _holes, _posts, check_raised
from .rules import RuleError

__all__ = [
    "HallUnderfloor",
    "UnderfloorHall",
    "add_underfloor",
    "cable_openings",
    "check_under",
    "notes",
    "said",
]

FRONT_MM = 1200.0  # in front of a row that faces no other: two tiles for airflow panels
_GRID_COLOR, _AIR_COLOR, _OPEN_COLOR = "#0f766e", "#2a78d6", "#1a202c"  # the marks on a plan


@dataclass(frozen=True, slots=True)
class HallUnderfloor:
    """What runs under the raised floor. ``cables`` are those that do, by assembly or fabric, ``*``
    for any letters; the others stay overhead. ``row_in``, ``backbone_in`` and ``cross_in`` are the
    trays' widths and depths in inches, and ``carrier`` what they are made of.

    ``heat_kw`` is what each cabinet gives to the air, by kind or by name, the first that fits;
    airflow panels are laid for it (``spaces.raised_floor_airflow``), and none when it is left
    out. ``airflow_panel`` is the panel, the one with the least airflow that is enough when left
    out, ``pressure_pa`` the pressure under the floor and ``rise_c`` how much warmer the air
    leaves.

    ``bond_every`` is how many tiles apart the bonding grid's conductors are at most; 0 lays none.
    ``busbar_mm`` is where the room's bonding busbar is, and the grid is tied to it."""

    cables: tuple[str, ...] = ("*",)
    row_in: tuple[float, float] = (18, 6)
    backbone_in: tuple[float, float] = (18, 6)
    cross_in: tuple[float, float] = (18, 6)
    carrier: str = "basket"
    heat_kw: dict[str, float] = field(default_factory=dict)
    airflow_panel: str = ""
    pressure_pa: float | None = None
    rise_c: float = 12.0
    bond_every: int = 4
    busbar_mm: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        for who, kw in self.heat_kw.items():
            if not 0 <= kw < math.inf:
                raise RuleError(f"heat_kw: {who}: {kw} is not a cabinet's heat.")
        if self.bond_every < 0:
            raise RuleError("bond_every: give the tiles between two conductors, or 0 for no grid.")
        if not 0 < self.rise_c < math.inf:
            raise RuleError(f"rise_c: air can't leave {self.rise_c:g} °C warmer.")
        if self.airflow_panel:
            try:
                rated = panel(self.airflow_panel).airflow_m3_per_h
            except RaisedFloorError as e:
                raise RuleError(f"airflow_panel: {e}") from None
            if not rated:
                raise RuleError(f"airflow_panel: {self.airflow_panel} lets no air through, or its "
                                "maker doesn't say how much.")  # fmt: skip

    def split(self, cables: Iterable[PodCable]) -> list[PodCable]:
        """The cables, each marked as under the floor or not. The tray tiers left on each level
        are numbered from 1 again.

        Parameters
        ----------
        cables
            The hall's cables.

        Returns
        -------
        list[PodCable]
            Them, in the order given.

        Raises
        ------
        RuleError
            A name in ``cables`` fits none of them.
        """
        every = list(cables)
        for who in self.cables if every else ():
            if not any(_is(c, who) for c in every):
                there = ", ".join(dict.fromkeys(c.assembly.name for c in every)) or "none"
                raise RuleError(f"underfloor.cables: no assembly or fabric is called {who}; the "
                                f"assemblies are: {there}.")  # fmt: skip
        below = [any(_is(c, who) for who in self.cables) for c in every]
        tiers = {u: sorted({c.tray_tier for c, b in zip(every, below, strict=True) if b == u})
                 for u in (False, True)}  # fmt: skip
        return [replace(c, under=b, tray_tier=tiers[b].index(c.tray_tier) + 1)
                for c, b in zip(every, below, strict=True)]  # fmt: skip

    def trays(self, over: PodTrays, cables: Iterable[PodCable], *, height_mm: float,
              tile_mm: float, start_mm: Point = (0.0, 0.0)) -> PodTrays:  # fmt: skip
        """The trays a search lays for cables from ``split``.

        Parameters
        ----------
        over
            The hall's trays overhead.
        cables
            The cables.
        height_mm
            The floor's height.
        tile_mm
            The side of its tiles.
        start_mm
            A corner of any tile, in the building's coordinates.

        Returns
        -------
        PodTrays
            Those overhead alone when no cable runs below; otherwise ``FloorTrays`` as near the
            stringers as the ``tray-clear-mm`` rule lets them, with ``over`` if some cables stay
            there. Tier 1 is the lowest, and the tiers are 300 mm apart as they are overhead.

        Raises
        ------
        RuleError
            The trays are deeper than the space under the floor, or wider than the space between
            two pedestals.
        """
        every = list(cables)
        tiers = max((c.tray_tier for c in every if c.under), default=0)
        if not tiers:
            return over
        sizes = (self.row_in, self.backbone_in, self.cross_in)
        top = -floor_rule("framing-depth-mm") - floor_rule("tray-clear-mm")
        deepest = max(d for _, d in sizes) * IN
        lowest = round(top - deepest - (tiers - 1) * TIER_MM, 1)
        if lowest < -height_mm:
            many = "" if tiers == 1 else f", {tiers} tray tiers of it {TIER_MM:g} mm apart,"
            raise RuleError(f"underfloor: tray {deepest / IN:g} in deep{many} needs a floor at "
                            f"least {fmt(math.ceil(-lowest), 'height_mm', places=0)} high: use "
                            "shallower tray, or put the cables in one tray_tier.")  # fmt: skip
        pitch = by_slug("raised_floors", "understructure")["bolted-stringer"]["post_in"] * IN
        clear = tile_mm - pitch - 2 * floor_rule("post-clear-mm")
        widest = max(w for w, _ in sizes) * IN
        if widest > clear:
            raise RuleError(f"underfloor: tray {widest / IN:g} in wide doesn't fit between two "
                            f"pedestals: {fmt(clear / IN, 'clear_in', places=1)} in is "
                            "clear.")  # fmt: skip
        return FloorTrays(self.row_in, self.backbone_in, self.cross_in, self.carrier, lowest,
                          over.cross_trays, tile_mm=tile_mm, start_mm=start_mm,
                          over=None if all(c.under for c in every) else over)  # fmt: skip


@dataclass(frozen=True)
class UnderfloorHall:
    """What ``check_under`` found. ``raised`` is the floor to lay, with its openings and airflow
    panels, checked under all that stands on it. ``trays`` are the trays under it, one for each tray
    tier, and ``bracket`` the heaviest load on a bracket if they are held by the pedestals.
    ``services`` are the pipes, busways and busbars under it. ``cutouts`` are the openings for
    cables, hoses and whips. ``airflow`` is the air each aisle gets, ``plenum`` where trays and
    services leave the air the least room, each way it can flow, and ``grid`` the bonding grid;
    each is None when the hall asks for none. ``layout`` is the layout with the grid's bonds.
    ``problems`` are what is wrong down there; those of the floor itself are ``raised.problems``."""

    raised: RaisedHall
    layout: Layout
    trays: tuple[Pathway, ...] = ()
    cutouts: tuple[Box, ...] = ()
    bracket: BracketLoad | None = None
    airflow: Airflow | None = None
    plenum: tuple[PlenumCut, PlenumCut] | None = None
    grid: BondingGrid | None = None
    problems: tuple[Problem, ...] = ()
    services: tuple[Pathway, ...] = ()

    @property
    def floor(self) -> RaisedFloor:
        """The floor to lay."""
        return self.raised.floor

    @property
    def ok(self) -> bool:
        """Nothing under this floor is in the way of anything else, or too weak or too little."""
        return not any(p.severity == "error" for p in self.problems)

    @property
    def tray_m(self) -> float:
        """The length of all the trays, every tray tier counted."""
        return _long_m(self.trays)


def _long_m(ways: Iterable[Pathway]) -> float:
    return round(sum(math.dist(*w.points) for w in ways) / 1000, 1)


def _is(cable: PodCable, who: str) -> bool:
    """Whether a name is a cable's assembly or fabric."""
    return any(fnmatchcase(n, who) for n in (cable.assembly.name, cable.fabric))


def _tiers(layout: Layout, cabling: PodCabling | None) -> list[Pathway]:
    """Each tray under the floor, once for every tray tier that has cables in it."""
    used: dict[str, int] = {}
    for name, tier in cabling._runs if cabling else ():
        used[name] = max(used.get(name, 1), tier)
    out = []
    for w in layout.pathways:
        if w.kind == "underfloor":
            out.append(w)
            out += [replace(w, name=f"{w.name}, tray tier {n}",
                            elevation_mm=w.elevation_mm + (n - 1) * TIER_MM)
                    for n in range(2, used.get(w.name, 1) + 1)]  # fmt: skip
    return out


def cable_openings(floor: RaisedFloor, layout: Layout, cabling: PodCabling | None) -> list[Box]:
    """An opening at each cabinet with cables below, in the panel over its row's tray and as near
    the cabinet's middle as the panel's edge lets it be.

    Parameters
    ----------
    floor
        The raised floor.
    layout
        The hall.
    cabling
        Its cables.

    Returns
    -------
    list[Box]
        The openings, in the order of the cabinets.
    """
    if cabling is None:
        return []
    ends = {e for r in cabling.routes.values() if r.under for e in (r.a, r.b)}
    size = by_slug("raised_floors", "cutout")["grommet-middle"]
    wide, deep = size["long_mm"], size["short_mm"]
    edge = floor_rule("cutout-edge-mm")
    trays = {w.name: w for w in layout.pathways if w.kind == "underfloor"}
    out = []
    for r in layout.racks:
        if rack_name(layout, r) not in ends or r.group is None:
            continue
        w = trays.get(f"{r.group.name} underfloor tray")
        if w is None:
            continue
        a, b, c, d = r.box_mm
        (x0, y0), (x1, y1) = w.points
        level = abs(x1 - x0) >= abs(y1 - y0)
        at = ((a + c) / 2, y0) if level else (x0, (b + d) / 2)
        t = floor.tile_at(at)
        if t is None:
            continue
        half = (wide / 2, deep / 2) if level else (deep / 2, wide / 2)
        x, y = (min(max(at[k], t.box[k] + edge + half[k]), t.box[k + 2] - edge - half[k])
                for k in (0, 1))  # fmt: skip
        out.append((x - half[0], y - half[1], x + half[0], y + half[1]))
    return out


def _service_openings(floor: RaisedFloor, layout: Layout) -> list[Box]:
    """An opening round the hoses and whips that come up to each cabinet through one panel."""
    through: dict[tuple[str, str], list[Box]] = {}
    for c in layout.connections:
        if c.points[0][2] >= 0:
            continue
        x, y, _ = c.points[-1]
        if t := floor.tile_at((x, y)):
            box = grow_box((x, y, x, y), c.od_mm / 2 + CLEAR_MM)
            through.setdefault((c.rack, t.name), []).append(box)
    return [bounding_box([p for b in every for p in (b[:2], b[2:])]) for every in through.values()]


def _over(floor: RaisedFloor, trays: Iterable[Pathway]) -> set[str]:
    """The tiles over a tray."""
    boxes = [b for w in trays for b in w.boxes()]
    return {t.name for t in floor.tiles if any(boxes_overlap(t.box, b) for b in boxes)}


def _by_racking(layout: Layout, trays: Sequence[Pathway]) -> list[Problem]:
    """The racking posts that go down to the slab through a tray."""
    boxes = {w.name: w.boxes()[0] for w in trays}
    hit: dict[str, list[str]] = {}
    for post, box in _posts(layout).items():
        for name, b in boxes.items():
            if boxes_overlap(box, b):
                hit.setdefault(name, []).append(post)
    return [Problem("underfloor-racking", f"{name}: {_some(posts)} "
                    f"{'goes' if len(posts) == 1 else 'go'} through it to the slab. Try a "
                    "narrower tray.",
                    (name, *posts)) for name, posts in hit.items()]  # fmt: skip


def _some(names: Sequence[str]) -> str:
    more = len(names) - 2
    return " and ".join(names[:2]) if more <= 0 else f"{', '.join(names[:2])} and {more} more"


def check_under(layout: Layout, grid: FloorGrid, floor: HallRaisedFloor, want: HallUnderfloor, *,
                cabling: PodCabling | None = None, kinds: Mapping[str, str] | None = None,
                areas: Iterable[ReservedArea] = (), routes: Iterable[EquipmentRoutes] = ()
                ) -> UnderfloorHall:  # fmt: skip
    """Lay a hall's raised floor with everything that runs under it, and check it all together.

    Parameters
    ----------
    layout
        The hall, with its trays placed, its racking up and its areas reserved.
    grid
        The hall's tiles.
    floor
        The raised floor to lay.
    want
        What runs under it.
    cabling
        The cables, to know which tray tiers are used and which cabinets have cables below.
    kinds, areas, routes
        As for ``raised.check_raised``.

    Returns
    -------
    UnderfloorHall
        The floor, what is under it, and what is wrong with it.

    Raises
    ------
    RuleError
        The floor can't be laid, or the busbar is where the grid can't be tied to it.
    """
    kinds = kinds or {}
    trays = _tiers(layout, cabling)
    below = replace(layout, pathways=trays)
    bare = _floor(layout, grid, floor, ())
    services = [w for w in as_pathways(layout) if w.kind == "underfloor"]
    cut = [*cable_openings(bare, layout, cabling), *_service_openings(bare, layout)]
    names = [rack_name(layout, r) for r in layout.racks]
    heat = {n: kw for n in names
            if (kw := _first(want.heat_kw, n, kinds.get(n, n))) is not None}  # fmt: skip
    laid: dict[str, str] = {}
    if heat:
        holed = _floor(layout, grid, floor, [*_holes(_posts(layout)), *cut])
        cool = lay_airflow(holed, layout, heat, slug=want.airflow_panel,
                           pressure_pa=want.pressure_pa, rise_c=want.rise_c, front_mm=FRONT_MM,
                           skip=_over(bare, [*trays, *services]))  # fmt: skip
        laid = dict(cool.changed)
    raised = check_raised(layout, grid, floor, kinds=kinds, areas=areas, routes=routes,
                          cutouts=cut, airflow=laid)  # fmt: skip
    on = raised.floor
    parts = components(below)
    held, _ = bracket_loads(on, below, brackets(on, parts)) if trays else ([], [])
    problems = [*check_underfloor(on, [*trays, *services]), *check_fittings(on, parts),
                *_by_racking(layout, [*trays, *services]), *check_brackets(held),
                *(p for p in check_cutouts(replace(on, cutouts=tuple(cut))))]  # fmt: skip
    air, plenum = None, None
    if heat:
        air = check_airflow(on, layout, heat, pressure_pa=want.pressure_pa, rise_c=want.rise_c,
                            front_mm=FRONT_MM)  # fmt: skip
        plenum = plenum_cuts(on, [*trays, *services])
        problems += [*air.problems, *check_plenum(on, [*trays, *services])]
    mesh, bonded = None, below
    if want.bond_every:
        mesh = bonding_grid(on, every=want.bond_every)
        bonded, wrong = _bonded(mesh, layout, want)
        problems += wrong
    problems.sort(key=lambda p: p.severity != "error")
    return UnderfloorHall(raised, bonded if mesh else layout, tuple(trays), tuple(cut),
                          max(held, key=lambda b: b.load_kn, default=None), air, plenum, mesh,
                          tuple(problems), tuple(services))  # fmt: skip


def _bonded(mesh: BondingGrid, layout: Layout, want: HallUnderfloor
            ) -> tuple[Layout, list[Problem]]:  # fmt: skip
    """The layout with the grid's bonds, if it is known where the busbar is, and what is wrong with
    the grid."""
    if want.busbar_mm is None:
        wrong = [p for p in check_grid(mesh, layout) if p.kind != "grid-ties"]
        return layout, wrong
    bar = Busbar("SBB-1", *want.busbar_mm)
    try:
        bonds = mesh.bonds(layout, bar)
    except RaisedFloorError as e:
        raise RuleError(f"underfloor: {e}") from None
    bonded = replace(layout, bonding=[*layout.bonding, bar, *bonds])
    return bonded, check_grid(mesh, bonded)


def _first(by: Mapping[str, float], *names: str) -> float | None:
    """What is given for the first pattern that fits one of some names."""
    return next((v for who, v in by.items() if any(fnmatchcase(n, who) for n in names)), None)


# --- on the plan and in words --------------------------------------------------------------


def add_underfloor(d: Drawing, found: UnderfloorHall, *, layer: str = "underfloor") -> Drawing:
    """Mark on a hall's plan the airflow panels, the openings for cables and the bonding grid, each
    on a layer of its own, with a key under it. The trays are on the plan already.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``.
    found
        What ``check_under`` found.
    layer
        What the layers' names start with, so that a reader can hide them.

    Returns
    -------
    Drawing
        The plan, with the marks.
    """
    pitch = found.floor.grid.pitch_mm
    line = pitch / 20
    keys: list[tuple[str, str]] = []
    if found.grid:
        name = f"{layer}/bonding-grid"
        d.layers.setdefault(name, Layer(label="Bonding grid"))
        for (x0, y0), (x1, y1) in _straight(found.grid.conductors):
            d.add(Line(x0, y0, x1, y1, stroke=_GRID_COLOR, width=line, layer=name))
        ties = [b for b in found.layout.bonding if isinstance(b, Bond) and b.kind == "grid"]
        keys.append(
            (
                f"Bonding grid, {found.grid.size}"
                + (f", {len(ties)} ties to the busbar" if ties else ""),
                _GRID_COLOR,
            )
        )
        for bar in found.layout.bonding:
            if isinstance(bar, Busbar):
                d.add(Rect(bar.x_mm - pitch / 2, bar.y_mm - pitch / 6, pitch, pitch / 3,
                           fill=_GRID_COLOR, layer=name, title=bar.tag))  # fmt: skip
    air = [t for t in found.floor.tiles if t.panel.kind == "airflow"]
    if air:
        name = f"{layer}/airflow"
        d.layers.setdefault(name, Layer(label="Airflow panels"))
        for t in air:
            d.add(*_slots(t, name))
        keys.append((f"{len(air):,} airflow panels", _AIR_COLOR))
    if found.cutouts:
        name = f"{layer}/openings"
        d.layers.setdefault(name, Layer(label="Openings for cables"))
        for a, b, c, e in found.cutouts:
            d.add(Rect(a, b, c - a, e - b, fill=_OPEN_COLOR, layer=name,
                       title=f"Opening for {_what(found)}"))  # fmt: skip
        keys.append((f"{len(found.cutouts):,} openings for {_what(found)}", _OPEN_COLOR))
    bounds = d.bounds()
    if bounds is None or not keys:
        return d
    x, _, right, low = bounds
    size = min(max(0.008 * (right - x), 140), 300)
    y = low + 1.8 * size
    for says, color in keys:
        d.add(Rect(x, y - size, size, size, fill=color, layer=layer),
              Text(x + 1.6 * size, y, says, size, anchor="start", layer=layer))  # fmt: skip
        x += 4 * size + text_width(says, size)
    return d.fit(size * 1.5) if d.view else d


def _what(found: UnderfloorHall) -> str:
    """What comes up through the openings."""
    risen = any(c.points[0][2] < 0 for c in found.layout.connections)
    cables = any(w.service != "power" for w in found.trays)
    return ("cables, hoses and whips" if cables else "hoses and whips") if risen else "cables"


def _straight(pieces: Iterable[tuple[Point, Point]]) -> list[tuple[Point, Point]]:
    """Stretches from one pedestal to the next, joined into straight lines."""
    out: list[tuple[Point, Point]] = []
    for along in (0, 1):  # those along x, then those along y
        every = (sorted(q) for q in pieces)
        mine = sorted((p for p in every if p[0][1 - along] == p[1][1 - along]),
                      key=lambda p: (p[0][1 - along], p[0][along]))  # fmt: skip
        for a, b in mine:
            if out and out[-1][1] == a and out[-1][0][1 - along] == a[1 - along]:
                out[-1] = out[-1][0], b
            else:
                out.append((a, b))
    return out


def _slots(t: Tile, layer: str) -> list[Rect]:
    """The slots of an airflow panel, so that it reads without its color."""
    a, b, c, e = t.box
    in_ = (c - a) / 6
    return [Rect(a + in_, b + (e - b) * n / 4 - in_ / 4, c - a - 2 * in_, in_ / 2,
                 fill=_AIR_COLOR, layer=layer, title=f"{t.name}: {t.panel.label}")
            for n in (1, 2, 3)]  # fmt: skip


def said(found: UnderfloorHall) -> dict[str, object]:
    """What is under a floor, in numbers.

    Parameters
    ----------
    found
        What ``check_under`` found.

    Returns
    -------
    dict[str, object]
        ``trays``, ``tray_m``, ``services`` (its pipes, busways and busbars), ``service_m``,
        ``openings``, the heaviest load on a bracket (``bracket_kn``);
        ``airflow`` with its ``panels``, the air to ``supply_m3_per_h``, and how many aisles are
        ``short``; ``bonding_grid`` with its ``size``, ``length_m`` and ``clamps``; and whether it
        is ``ok``. What the hall doesn't ask for is left out.
    """
    out: dict[str, object] = {}
    if found.trays:
        out |= {"trays": len(found.trays), "tray_m": found.tray_m, "openings": len(found.cutouts)}
    if found.services:
        out |= {"services": len(found.services), "service_m": _long_m(found.services),
                "openings": len(found.cutouts)}  # fmt: skip
    if found.bracket:
        out["bracket_kn"] = found.bracket.load_kn
    if air := found.airflow:
        out["airflow"] = {"pressure_pa": air.pressure_pa,
                          "panels": sum(t.panel.kind == "airflow" for t in found.floor.tiles),
                          "supply_m3_per_h": air.supply_m3_per_h,
                          "short": [a.name for a in air.aisles if not a.ok]}  # fmt: skip
    if g := found.grid:
        out["bonding_grid"] = {"size": g.size, "length_m": g.length_m, "clamps": len(g.clamps)}
    return out | {"ok": found.ok}


def notes(found: UnderfloorHall) -> list[str]:
    """What is under a floor, in words, but for its problems.

    Parameters
    ----------
    found
        What ``check_under`` found.

    Returns
    -------
    list[str]
        A sentence or two for the trays, the air and the bonding grid.
    """
    out = []
    if found.trays:
        tiers = f", {many} tray tiers" if (many := _most_tiers(found)) > 1 else ""
        held = (f" Brackets on the pedestals would carry up to {load_text(found.bracket.load_kn)} "
                "each, with every tray at its rated load." if found.bracket else "")  # fmt: skip
        long = fmt(found.tray_m, "tray_m", commas=True, places=0)
        out.append(f"under the floor, {long} of tray between the pedestals{tiers}, "
                   f"and {len(found.cutouts):,} openings for {_what(found)}.{held}")  # fmt: skip
    if found.services:
        long = fmt(_long_m(found.services), "length_m", commas=True, places=0)
        opened = "" if found.trays else f", and {len(found.cutouts):,} openings for {_what(found)}"
        out.append(f"under the floor, {long} of pipe, busway and busbar{opened}. They stand on the "
                   "slab, on supports that are not placed or counted.")  # fmt: skip
    if air := found.airflow:
        kinds = {t.panel.label: 0 for t in found.floor.tiles if t.panel.kind == "airflow"}
        for t in found.floor.tiles:
            if t.panel.label in kinds:
                kinds[t.panel.label] += 1
        laid = ", ".join(f"{n:,} of “{label}”" for label, n in kinds.items()) or "none"
        out.append(f"airflow panels: {laid}. At {air.pressure_pa:g} Pa the cooling units supply "
                   f"{air.supply_m3_per_h:,} m³/h, {air.leaks_m3_per_h:,} of it through the "
                   "joints and openings.")  # fmt: skip
    if g := found.grid:
        tied = any(isinstance(b, Busbar) for b in found.layout.bonding)
        long = fmt(g.length_m, "length_m", commas=True, places=0)
        out.append(f"bonding grid: {long} of {g.size} copper on {len(g.clamps):,} clamps"
                   + ("." if tied else ". Say where the busbar is (underfloor.busbar_mm) to tie "
                      "it to the room's."))  # fmt: skip
    return out


def _most_tiers(found: UnderfloorHall) -> int:
    return len({w.elevation_mm for w in found.trays})
