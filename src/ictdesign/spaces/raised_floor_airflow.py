"""Cooling air through a raised floor (#1140): what a panel lets through, how many panels each cold
aisle needs for the heat of its racks, and how much of the space under the floor pathways take up.

* ``panel_airflow_m3_per_h`` is the air through one panel at a pressure under the floor. Air through
  an opening goes with the square root of the pressure, so one rating of the maker is enough.
* ``lay_airflow`` puts airflow panels in the cold aisles, more of them where there is more heat.
* ``check_airflow`` compares each cold aisle's air with what its racks need, and says how much the
  cooling units have to supply with what leaks through the floor's joints and cable cutouts.
* ``plenum_cuts`` finds where pathways leave the least room for the air, and ``check_plenum``
  compares it with the least clear height.
* ``airflow_plan`` draws the panels, and each aisle with its air.

>>> panel_airflow_m3_per_h("perforated-1250", 25), panel_airflow_m3_per_h("perforated-1250", 5)
(1302, 582)

This is one pressure for the whole floor, not a simulation. Near a cooling unit the air is fast and
its pressure low, so panels there give less, or even draw air in: only a flow model or a
measurement shows that. Leave them out of the count, or design with a margin.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, clip_to_box, polygon_area
from ..precision import COINCIDENT_MM, fmt, within
from ..problems import Problem
from .cooling import airflow_m3_per_h, fluid
from .keys import rack_name
from .raised_floor import (
    FloorLoad,
    Panel,
    RaisedFloor,
    RaisedFloorError,
    Tile,
    floor_rule,
    framing_plan,
    panel,
    panels,
)

if TYPE_CHECKING:
    from ..draw import Drawing
    from .floor import Layout, Pathway, PlacedRack

__all__ = ["AisleAir", "Airflow", "PlenumCut", "panel_airflow_m3_per_h", "lay_airflow",
           "check_airflow", "leakage_m3_per_h", "opening_m3_per_h", "floor_air_m3_per_h",
           "plenum_cuts", "check_plenum", "airflow_plan"]  # fmt: skip

RATED_PA = 24.91  # 0.1 in of water, which the panels are rated at
_SOURCE = "data/raised_floors.toml: the makers' airflow ratings (needs validation, #1140)"


# --- a panel -------------------------------------------------------------------------------


def _pressure(pa: float | None) -> float:
    pa = floor_rule("plenum-pressure-pa") if pa is None else pa
    if not 0 < pa < math.inf:
        raise RaisedFloorError(f"{pa:g} Pa is no pressure under a floor: give one over 0.")
    return pa


def panel_airflow_m3_per_h(slug: str, pressure_pa: float | None = None, *,
                           damper: bool = False) -> int:  # fmt: skip
    """The air through one airflow panel.

    Parameters
    ----------
    slug
        The panel.
    pressure_pa
        The pressure under the floor over that in the room; the ``plenum-pressure-pa`` rule when
        left out.
    damper
        Whether it has a damper, wide open.

    Returns
    -------
    int
        The air in m³/h.

    Raises
    ------
    RaisedFloorError
        There is no such panel, its maker gives no airflow for it, or the pressure isn't over 0.
    """
    p = panel(slug)
    rated = p.damper_m3_per_h if damper else p.airflow_m3_per_h
    if rated is None:
        what = "airflow with a damper" if damper and p.airflow_m3_per_h else "airflow"
        raise RaisedFloorError(f"{p.label}: its maker gives no {what}.")
    return round(rated * math.sqrt(_pressure(pressure_pa) / RATED_PA))


# --- the cold aisles -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AisleAir:
    """One cold aisle: its ``racks``, their ``heat_kw`` to the air and the air they need, the
    airflow ``panels`` in it by their tiles' names, and the air of those that the racks take in:
    all of it in a ``closed`` aisle, the panel's ``capture_percent`` in an open one. ``places`` is
    how many of its tiles can take an airflow panel, those that have one included."""

    name: str
    box: Box
    racks: tuple[str, ...]
    heat_kw: float
    need_m3_per_h: int
    panels: tuple[str, ...]
    air_m3_per_h: int
    closed: bool
    places: int

    @property
    def ok(self) -> bool:
        """Its racks get the air they need."""
        return self.air_m3_per_h >= self.need_m3_per_h


@dataclass(frozen=True, slots=True)
class Airflow:
    """What ``check_airflow`` found: the ``aisles``, the air through every airflow panel, what
    leaks through the rest of the floor, and the problems."""

    pressure_pa: float
    aisles: tuple[AisleAir, ...]
    panels_m3_per_h: int
    leaks_m3_per_h: int
    problems: tuple[Problem, ...] = ()

    @property
    def supply_m3_per_h(self) -> int:
        """What the cooling units have to blow under the floor to hold its pressure."""
        return self.panels_m3_per_h + self.leaks_m3_per_h

    @property
    def ok(self) -> bool:
        """Every rack in a cold aisle gets the air it needs."""
        return not any(p.severity == "error" for p in self.problems)


@dataclass(frozen=True, slots=True)
class _Aisle:
    """A cold aisle on the floor: the racks that face it, each with the middle of its front and its
    heat, and the tiles in it with the share of each that is not under a cabinet."""

    name: str
    box: Box
    racks: tuple[tuple[str, Point, float], ...]
    tiles: tuple[tuple[Tile, float], ...]
    closed: bool

    @property
    def heat_kw(self) -> float:
        return sum(kw for *_, kw in self.racks)

    def gives(self, share: float, p: Panel, pressure_pa: float) -> float:
        """What its racks take in of the air through one tile laid with a panel."""
        caught = 1.0 if self.closed or p.capture_percent is None else p.capture_percent / 100
        return panel_airflow_m3_per_h(p.slug, pressure_pa) * share * caught


def _middle(b: Box) -> Point:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _front(p: PlacedRack) -> Point:
    """The middle of a cabinet's front edge."""
    a, b, c, d = p.box_mm
    x, y = _middle(p.box_mm)
    return {"north": (x, b), "south": (x, d), "west": (a, y), "east": (c, y)}[p.facing]


def _fronts(left: Mapping[str, tuple[PlacedRack, float]], deep_mm: float) -> dict[str, Box]:
    """A strip of floor in front of each unbroken stretch of racks that face no other row, by the
    stretch's name."""
    rows: dict[tuple[str, str, float], list[tuple[float, float]]] = {}
    for r, _ in left.values():
        if r.group:
            k = 0 if r.facing in ("north", "south") else 1  # the axis the row runs along
            box, line = r.box_mm, _front(r)[1 - k]
            row = r.facing, r.group.name or r.group.slug, line
            rows.setdefault(row, []).append((box[k], box[k + 2]))
    out: dict[str, Box] = {}
    for (facing, name, line), spans in rows.items():
        spans.sort()
        runs = [list(spans[0])]
        for a, b in spans[1:]:
            if a - runs[-1][1] < b - a:  # a gap for a post isn't the end of a stretch
                runs[-1][1] = b
            else:
                runs.append([a, b])
        lo, hi = (line - deep_mm, line) if facing in ("north", "west") else (line, line + deep_mm)
        for n, (a, b) in enumerate(runs, 1):
            said = name if len(runs) == 1 else f"{name}, part {n}"
            out[said] = (a, lo, b, hi) if facing in ("north", "south") else (lo, a, hi, b)
    return out


def _aisles(floor: RaisedFloor, layout: Layout, heat_kw: Mapping[str, float],
            front_mm: float = 0) -> tuple[list[_Aisle], list[str], list[str]]:  # fmt: skip
    """The cold aisles, the racks with heat that face none, and those with no heat given."""
    for who, kw in heat_kw.items():
        if not 0 <= kw < math.inf:
            raise RaisedFloorError(f"{who}: {kw} kW is no heat: give 0 or more.")
    left: dict[str, tuple[PlacedRack, float]] = {}
    unknown: list[str] = []
    for r in layout.racks:
        name = rack_name(layout, r)
        heat = next((v for who, v in heat_kw.items() if fnmatchcase(name, who)), None)
        if heat is None:
            unknown.append(name)
        elif heat:
            left[name] = r, heat
    shut = {(c.a, c.b) for c in layout.containment if c.kind == "cold"}
    rows = {r.group.slug: r.group.name or r.group.slug for r in layout.racks if r.group}
    out = []

    def lay(called: str, box: Box, groups: Sequence[str], closed: bool) -> None:
        x0, y0, x1, y1 = box
        mine = []
        for name, (r, kw) in list(left.items()):
            x, y = _front(r)
            if (r.group and r.group.slug in groups and x0 - 1 <= x <= x1 + 1
                    and y0 - 1 <= y <= y1 + 1):  # fmt: skip
                mine.append((name, (x, y), kw))
                del left[name]
        tiles = []
        for t in floor.tiles:
            if t.cut or not boxes_overlap(t.box, box):
                continue
            wide, deep = (min(t.box[k + 2], box[k + 2]) - max(t.box[k], box[k]) for k in (0, 1))
            share = wide * deep / ((t.box[2] - t.box[0]) * (t.box[3] - t.box[1]))
            if share >= 0.5:
                tiles.append((t, 1.0 if share > 0.999 else share))
        out.append(_Aisle(called, box, tuple(sorted(mine, key=lambda m: m[1])), tuple(tiles),
                          closed))  # fmt: skip

    for a, b, kind, _, box in layout.aisles():
        if kind == "cold":
            lay(f"{rows[a]} and {rows[b]}", box, (a, b), (a, b) in shut)
    if front_mm:
        for called, box in _fronts(left, front_mm).items():
            lay(called, box, list(rows), closed=False)
    return out, list(left), unknown


def _place(aisle: _Aisle, p: Panel, pressure_pa: float, rise_c: float) -> tuple[list[str], bool]:
    """The tiles to lay a panel on, one at a time in front of the rack that is shortest of air, and
    whether they are enough. A panel's air goes to the racks nearest to it first."""
    short = [float(airflow_m3_per_h(kw, rise_c)) for *_, kw in aisle.racks]
    fronts = [at for _, at, _ in aisle.racks]
    free = {t.name: (t, share) for t, share in aisle.tiles}
    chosen: list[Point] = []
    names: list[str] = []
    while any(short) and free:
        # among racks as short as each other, the one farthest from the panels laid so far
        apart = [min((math.dist(at, c) for c in chosen), default=0.0) for at in fronts]
        worst = max(range(len(short)), key=lambda n: (short[n], round(apart[n]), -n))
        near = fronts[worst]
        name = min((-share, round(math.dist(_middle(t.box), near)), n)
                   for n, (t, share) in free.items())[-1]  # fmt: skip
        t, share = free.pop(name)
        at = _middle(t.box)
        left = aisle.gives(share, p, pressure_pa)
        for n in sorted(range(len(short)), key=lambda n: math.dist(at, fronts[n])):
            took = min(left, short[n])
            short[n] -= took
            left -= took
        chosen.append(at)
        names.append(name)
    return names, not any(short)


def lay_airflow(floor: RaisedFloor, layout: Layout, heat_kw: Mapping[str, float], *,
                slug: str = "", pressure_pa: float | None = None,
                rise_c: float = 12.0, front_mm: float = 0,
                skip: Iterable[str] = ()) -> RaisedFloor:  # fmt: skip
    """The floor with as many airflow panels in each cold aisle as its racks need, laid one at a
    time in front of the rack that is shortest of air. Panels go on whole tiles in the aisle, in
    place of the airflow panels the floor has. An aisle without the room for enough of them gets
    all it has room for: ``check_airflow`` says so.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout, with its racks in rows and its containment.
    heat_kw
        The heat each rack gives to the air, in kW, by the rack's name, ``*`` for any letters; the
        first that fits counts. Leave out what a liquid loop takes (``spaces.cooling.split``).
    slug
        The airflow panel. When left out: of those whose air the racks take in best
        (``capture_percent``, which doesn't matter where every aisle is closed), the one with the
        least airflow that is enough in every aisle. When none is, the one that gives them the
        most.
    pressure_pa
        The pressure under the floor; the ``plenum-pressure-pa`` rule when left out.
    rise_c
        How much warmer the air leaves a rack than it goes in.
    front_mm
        For racks that face no other row, such as those along a wall: how deep a strip of floor in
        front of them takes panels. 0 leaves them out.
    skip
        The names of tiles to lay none on, such as those over a tray.

    Returns
    -------
    RaisedFloor
        The floor.

    Raises
    ------
    RaisedFloorError
        The panel is not an airflow panel with a rating, or a heat or the pressure can't be used.
    """
    pa = _pressure(pressure_pa)
    kept = {t: s for t, s in floor.changed.items() if panel(s).kind != "airflow"}
    bare = replace(floor, changed=kept)
    aisles, _, _ = _aisles(bare, layout, heat_kw, front_mm)
    if shut := set(skip):
        aisles = [replace(a, tiles=tuple(x for x in a.tiles if x[0].name not in shut))
                  for a in aisles]  # fmt: skip
    is_open = any(a.racks and not a.closed for a in aisles)

    def caught(p: Panel) -> float:
        return (p.capture_percent or 100.0) / 100 if is_open else 1.0

    def air(p: Panel) -> float:
        return p.airflow_m3_per_h or 0.0

    if slug:
        panel_airflow_m3_per_h(slug, pa)
        rated = [panel(slug)]
    else:
        rated = sorted((p for p in panels() if air(p)), key=lambda p: (-caught(p), air(p)))
        rated.append(max(rated, key=lambda p: caught(p) * air(p)))
    laid: dict[str, str] = {}
    for p in rated:
        laid, enough = {}, True
        for a in aisles:
            if not a.racks:
                continue
            names, fed = _place(a, p, pa, rise_c)
            enough &= fed
            laid |= dict.fromkeys(names, p.slug)
        if enough:
            break
    return replace(floor, changed={**kept, **laid})


def opening_m3_per_h(area_m2: float, pressure_pa: float | None = None) -> int:
    """The air through an opening in a floor, such as where a panel is lifted.

    Parameters
    ----------
    area_m2
        The size of the opening.
    pressure_pa
        The pressure under the floor; the ``plenum-pressure-pa`` rule when left out.

    Returns
    -------
    int
        The air in m³/h.

    >>> opening_m3_per_h(0.36), panel_airflow_m3_per_h("perforated-1250")
    (3465, 921)
    """
    # A small sharp-edged opening, by the formula of the source of ``joint-open-share`` for a share
    # near 0: the pressure is 1 + 0.5 + 1.414 times that of the moving air.
    speed_m_per_s = math.sqrt(2 * _pressure(pressure_pa) / (fluid("air").density_kg_per_m3 * 2.914))
    return round(area_m2 * speed_m_per_s * 3600)


def leakage_m3_per_h(floor: RaisedFloor, pressure_pa: float | None = None, *,
                     joints_share: float | None = None, sealed: bool = True) -> int:  # fmt: skip
    """The air that comes up where it isn't wanted: through the joints between panels, and through
    the cable cutouts.

    Parameters
    ----------
    floor
        The floor.
    pressure_pa
        The pressure under it; the ``plenum-pressure-pa`` rule when left out.
    joints_share
        The share of the floor that is open at its joints; the ``joint-open-share`` rule, for a
        typical floor, when left out.
    sealed
        Whether the cutouts have brushes or seals; one that has leaks as a tenth of its size.

    Returns
    -------
    int
        The air in m³/h.
    """
    share = floor_rule("joint-open-share") if joints_share is None else joints_share
    if not 0 <= share < 1:
        raise RaisedFloorError(f"{share:g} is no share of a floor: give 0 to 1.")
    joints = share * sum((t.box[2] - t.box[0]) * (t.box[3] - t.box[1]) for t in floor.tiles
                         if t.panel.kind != "airflow")  # fmt: skip
    cut = sum((c[2] - c[0]) * (c[3] - c[1]) for c in floor.cutouts)
    if sealed:
        cut *= floor_rule("sealed-open-share")
    return opening_m3_per_h((joints + cut) / 1e6, pressure_pa)


def floor_air_m3_per_h(floor: RaisedFloor, pressure_pa: float | None = None, *,
                       joints_share: float | None = None, sealed: bool = True) -> int:  # fmt: skip
    """All the air that comes up through a floor: through its airflow panels, its joints and its
    cable cutouts.

    Parameters
    ----------
    floor
        The floor.
    pressure_pa, joints_share, sealed
        As in ``leakage_m3_per_h``.

    Returns
    -------
    int
        The air in m³/h. An airflow panel whose maker gives no airflow counts as none.
    """
    return _through(floor, pressure_pa) + leakage_m3_per_h(
        floor, pressure_pa, joints_share=joints_share, sealed=sealed)  # fmt: skip


def _through(floor: RaisedFloor, pressure_pa: float | None) -> int:
    """The air through its airflow panels."""
    return sum(panel_airflow_m3_per_h(t.panel.slug, pressure_pa) for t in floor.tiles
               if t.panel.kind == "airflow" and t.panel.airflow_m3_per_h)  # fmt: skip


def check_airflow(floor: RaisedFloor, layout: Layout, heat_kw: Mapping[str, float], *,
                  pressure_pa: float | None = None, rise_c: float = 12.0,
                  joints_share: float | None = None, sealed: bool = True,
                  front_mm: float = 0) -> Airflow:  # fmt: skip
    """Whether each cold aisle gets the air its racks need, all under one pressure.

    The kinds of problem are ``aisle-air`` (an aisle's panels give its racks too little), and as
    warnings ``no-cold-aisle`` (a rack with heat faces no cold aisle, so nothing here cools it),
    ``stray-panel`` (an airflow panel in no cold aisle wastes its air) and ``no-heat`` (a rack no
    heat is given for).

    Parameters
    ----------
    floor
        The floor, with its airflow panels: those of ``Layout.perforated``, by
        ``RaisedFloor.of``, or of ``lay_airflow``.
    layout
        The layout, with its racks in rows and its containment.
    heat_kw, pressure_pa, rise_c, front_mm
        As in ``lay_airflow``.
    joints_share, sealed
        As in ``leakage_m3_per_h``.

    Returns
    -------
    Airflow
        Each aisle's air, what the cooling units have to supply, and the problems.
    """
    pa = _pressure(pressure_pa)
    aisles, lost, unknown = _aisles(floor, layout, heat_kw, front_mm)
    problems: list[Problem] = []
    out, inside = [], set()
    for a in aisles:
        need = airflow_m3_per_h(a.heat_kw, rise_c)
        here = [(t, share) for t, share in a.tiles if t.panel.airflow_m3_per_h]
        air = round(sum(a.gives(share, t.panel, pa) for t, share in here))
        inside |= {t.name for t in floor.tiles if boxes_overlap(t.box, a.box)}
        out.append(AisleAir(a.name, a.box, tuple(n for n, *_ in a.racks), round(a.heat_kw, 2), need,
                            tuple(t.name for t, _ in here), air, a.closed,
                            len(a.tiles)))  # fmt: skip
        if air < need:
            problems.append(Problem("aisle-air", f"The cold aisle of {a.name} gets {air:,} m³/h of "
                                    f"the {need:,} its racks need for {fmt(a.heat_kw, "heat_kw")}.",
                                    (a.name,), "error", _SOURCE))  # fmt: skip
    if lost:
        faces, them = ("faces", "it") if len(lost) == 1 else ("face", "them")
        problems.append(Problem("no-cold-aisle", f"{_first(lost)} {faces} no cold aisle between "
                                f"two rows, so no panel is counted for {them}.", tuple(lost),
                                "warning"))  # fmt: skip
    blowing = [t for t in floor.tiles if t.panel.kind == "airflow"]
    stray = [t.name for t in blowing if t.name not in inside]
    if stray:
        what = "An airflow panel is" if len(stray) == 1 else f"{len(stray)} airflow panels are"
        problems.append(Problem("stray-panel", f"{what} in no cold aisle ({_first(stray)}): its "
                                "air cools no rack.", tuple(stray), "warning"))  # fmt: skip
    if unknown:
        problems.append(Problem("no-heat", f"No heat is given for {_first(unknown)}.",
                                tuple(unknown), "warning"))  # fmt: skip
    through = _through(floor, pa)
    leaks = leakage_m3_per_h(floor, pa, joints_share=joints_share, sealed=sealed)
    return Airflow(pa, tuple(out), through, leaks, tuple(problems))


def _first(names: Sequence[str]) -> str:
    more = len(names) - 4
    return ", ".join(names[:4]) + (f" and {more} more" if more > 0 else "")


# --- the space under the floor -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlenumCut:
    """The space under a floor where pathways take the most of it, for air that flows along ``x`` or
    ``y`` (``flow``): cut at ``at_mm`` on that axis, from wall to wall and from the slab to the
    stringers. ``blocked_percent`` is what the pathways in it take, and ``clear_mm`` the height the
    rest would have if it were spread evenly."""

    flow: str
    at_mm: float
    blocked_percent: float
    clear_mm: float
    pathways: tuple[str, ...]


def _covered(boxes: Sequence[Box]) -> float:
    """The area of some rectangles together, each place counted once."""
    xs = sorted({v for b in boxes for v in (b[0], b[2])})
    total = 0.0
    for lo, hi in pairwise(xs):
        end = -math.inf
        for a, b in sorted((b[1], b[3]) for b in boxes if b[0] <= lo and b[2] >= hi):
            total += (hi - lo) * max(0.0, b - max(a, end))
            end = max(end, b)
    return total


def plenum_cuts(floor: RaisedFloor, pathways: Iterable[Pathway]) -> tuple[PlenumCut, PlenumCut]:
    """Where pathways leave the least room for air under a floor, along each way it can flow. A
    pathway counts as solid from side to side and as high as it is: a wire basket with few cables
    lets some air through, so this is on the safe side. Each run is also taken half its width past
    its ends. Pedestals are not counted.

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways. Those that are not under the floor are left out.

    Returns
    -------
    tuple[PlenumCut, PlenumCut]
        The tightest cut for air along x, and along y.

    Raises
    ------
    RaisedFloorError
        The floor is too low to leave any space under its stringers.
    """
    slab, top = -float(floor.height_mm), -floor_rule("framing-depth-mm")
    if top - slab <= COINCIDENT_MM:
        raise RaisedFloorError(f"A floor {floor.height_mm:g} mm high leaves no space under it.")
    ways = [w for w in pathways if w.kind == "underfloor"]
    room = bounding_box(floor.outline)
    cuts = []
    for k, flow in ((0, "x"), (1, "y")):
        solid = [(w.name, b, max(w.elevation_mm, slab), min(w.elevation_mm + w.depth_mm, top))
                 for w in ways for b in w.boxes()]  # fmt: skip
        edges = sorted({room[k], room[k + 2],
                        *(min(max(v, room[k]), room[k + 2]) for _, b, *_ in solid
                          for v in (b[k], b[k + 2]))})  # fmt: skip
        worst = PlenumCut(flow, room[k], 0.0, round(top - slab, 1), ())
        for lo, hi in pairwise(edges):
            if hi - lo < COINCIDENT_MM:
                continue
            at = (lo + hi) / 2
            thin = (at - 1, room[1], at + 1, room[3]) if k == 0 else (room[0], at - 1, room[2],
                                                                      at + 1)  # fmt: skip
            part = clip_to_box(floor.outline, thin)
            wide = polygon_area(part) / 2 if len(part) > 2 else 0.0
            here = [(n, (b[1 - k], z0, b[3 - k], z1)) for n, b, z0, z1 in solid
                    if b[k] <= at <= b[k + 2] and z1 > z0]  # fmt: skip
            if not here or not wide:
                continue
            share = min(1.0, _covered([b for _, b in here]) / (wide * (top - slab)))
            if round(100 * share, 1) > worst.blocked_percent:
                worst = PlenumCut(flow, round(at, 1), round(100 * share, 1),
                                  round((1 - share) * (top - slab), 1),
                                  tuple(dict.fromkeys(n for n, _ in here)))  # fmt: skip
        cuts.append(worst)
    return cuts[0], cuts[1]


def check_plenum(floor: RaisedFloor, pathways: Iterable[Pathway]) -> list[Problem]:
    """Whether there is enough room for air under a floor with its pathways: its height, less the
    share pathways take where they take the most, against the ``plenum-clear-mm`` rule. The rule is
    advice for a floor that cools a data hall, so what it finds is a warning (``plenum``).

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways.

    Returns
    -------
    list[Problem]
        One for each way air can flow with too little room.
    """
    least = floor_rule("plenum-clear-mm")
    out = []
    for c in plenum_cuts(floor, pathways):
        if within(least, c.clear_mm):
            continue
        why = (f": {_first(c.pathways)} take up {fmt(c.blocked_percent, "blocked_pct")} of it at "
               f"{c.flow} = {fmt(c.at_mm, "at_mm", places=0)}") if c.pathways else ""  # fmt: skip
        room, advised = (fmt(mm, "clear_mm", places=0) for mm in (c.clear_mm, least))
        out.append(Problem("plenum", f"Air along {c.flow} has the room of a clear height of {room} "
                           f"under the floor{why}. The advice is {advised}.", c.pathways,
                           "warning", "data/raised_floors.toml: plenum-clear-mm"))  # fmt: skip
    return out


# --- drawing -------------------------------------------------------------------------------


def airflow_plan(floor: RaisedFloor, found: Airflow, loads: Iterable[FloorLoad] = (), *,
                 title: str = "") -> Drawing:  # fmt: skip
    """The floor's framing with its airflow panels, each with the air through it, and each cold
    aisle with the air its racks get of what they need: green when it is enough, red when it isn't.

    Parameters
    ----------
    floor
        The floor.
    found
        What ``check_airflow`` found on it.
    loads
        What stands on the floor.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Rect, Text

    d = framing_plan(floor, loads, title=title)
    x0, y0, x1, y1 = bounding_box(floor.outline)
    em = min(floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    for t in floor.tiles:
        if t.panel.airflow_m3_per_h:
            a, b, c, e = t.box
            for n in range(1, 4):  # slots, so that the panels read without their color
                y = b + (e - b) * n / 4
                d.add(Rect(a + em, y - em / 12, c - a - 2 * em, em / 6, fill="#2a78d6",
                           stroke="none", layer="grid/perforated"))  # fmt: skip
    for aisle in found.aisles:
        ink = "#276749" if aisle.ok else "#c53030"
        bx0, by0, bx1, by1 = aisle.box
        d.add(Rect(bx0, by0, bx1 - bx0, by1 - by0, fill="none", stroke=ink, width=em / 6,
                   layer="notes", title=f"Cold aisle of {aisle.name}"))  # fmt: skip
        turn = 90 if by1 - by0 > bx1 - bx0 else 0
        said = (f"{fmt(aisle.heat_kw, "heat_kw")}: {aisle.air_m3_per_h:,} of "
                f"{aisle.need_m3_per_h:,} m³/h")  # fmt: skip
        x, y, half = (bx0 + bx1) / 2, (by0 + by1) / 2, (0.29 * len(said) * em, 0.8 * em)
        w, h = half[::-1] if turn else half
        d.add(Rect(x - w, y - h, 2 * w, 2 * h, fill="#ffffff", stroke=ink, width=em / 12,
                   layer="notes"),
              Text(x, y, said, em, color=ink, rotate=turn, layer="notes"))  # fmt: skip
    return d.fit(em)
