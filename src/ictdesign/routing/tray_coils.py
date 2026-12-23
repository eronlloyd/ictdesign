"""Slack coils left in a tray: the fill and the height they add where they lie.

A pre-connectorized assembly comes in a fixed length, so what its route does not use has to be
stored, and is often coiled in the tray. Every turn of a coil crosses a cut through its middle
twice, so one cord coiled can count for as much there as dozens passing by. Coils left at the
same point lie on each other and use up the height of the tray well before its fill limit.

* ``SlackCoil`` is the shape of one coil: its turns, how thick they bundle, the bend they hold.
* ``CoilPile`` is one point of a tray: the cables that pass under, the coils left there one on
  another, and what they come to against the fill limit, the height of the tray and the grip of
  a trunk still to be pulled past them.
* ``coil_piles`` works out every pile of a ``routing.tray_study`` from ``CoilSpot`` rows: which
  assembly, on which route, how far along it, how many, in which tray tier and phase.
* ``coil_views`` draws piles to scale: the first in plan, then a section through each.

A coil is taken as a round bundle laid flat, its turns filling ``packing_fraction`` of the
bundle's cross-section. Tied flat it is wider and lower. Coils closer together than their
diameter count as one pile, each lying fully on the one below.

>>> from ictdesign.cabling.cables import CableLine
>>> c = SlackCoil(CableLine.custom(3.0, 1, label="OS2 cord"), 40.0, outside_mm=400)
>>> round(c.turns, 1), round(c.bundle_mm, 1), c.crossings, round(c.area_mm2)
(33.7, 22.6, 68, 481)
"""

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ..cabling.cables import CableLine
from ..draw import Circle, Dim, Drawing, Line, Polyline, Rect, Style, Text
from ..draw.text import text_width
from ..pathways.routing import bend_radius
from .assign import _State
from .branch_views import FLOW_COLORS, STATUS_COLORS, _packed
from .branches import _judge, _key
from .graph import RoutingError
from .tray_study import TrayStudy

_INK, _MUTED, _TRAY = "#212529", "#5c636a", "#868e96"


@dataclass(frozen=True, slots=True)
class SlackCoil:
    """``length_m`` of slack of ``cable`` in one flat coil ``outside_mm`` across. A ``count``
    above 1 is that many cables coiled together. The turns fill ``packing_fraction`` of the bundle
    they make (0.6 is the design default for cable laid in random, as for tray stacking)."""

    cable: CableLine
    length_m: float
    outside_mm: float = 400.0
    packing_fraction: float = 0.6

    def __post_init__(self):
        if self.length_m <= 0 or self.outside_mm <= 0 or not 0 < self.packing_fraction <= 1:
            raise RoutingError("A coil needs a length_m and an outside_mm above 0, and a "
                               "packing_fraction above 0 and at most 1.")  # fmt: skip
        self._solve()

    def _solve(self) -> tuple[float, float]:
        """(turns, bundle thickness): the turns grow as the bundle thickens and its middle
        shrinks, so the least thickness that holds its own turns."""
        thick = 0.0
        for _ in range(200):
            mean = self.outside_mm - thick
            if mean <= thick:  # no hole left
                break
            turns = self.length_m * 1000 / (math.pi * mean)
            strands = math.ceil(turns) * self.cable.count
            now = self.cable.od_mm * math.sqrt(strands / self.packing_fraction)
            if now <= thick:
                return turns, thick
            thick = now
        raise RoutingError(f"{self.length_m:g} m of {self.cable.label} does not fit a coil "
                           f"{self.outside_mm:g} mm across: coil it wider.")  # fmt: skip

    @property
    def turns(self) -> float:
        """How many times round it goes."""
        return self._solve()[0]

    @property
    def bundle_mm(self) -> float:
        """How thick its turns bundle, which is the height it adds to a pile."""
        return self._solve()[1]

    @property
    def mean_mm(self) -> float:
        """Its diameter to the middle of the bundle."""
        return self.outside_mm - self.bundle_mm

    @property
    def inside_radius_mm(self) -> float:
        """The tightest radius a cable in it is bent round."""
        return self.outside_mm / 2 - self.bundle_mm

    @property
    def strands(self) -> int:
        """The cables in one cut through the bundle."""
        return math.ceil(self.turns) * self.cable.count

    @property
    def crossings(self) -> int:
        """The cables in a cut across the tray through the middle of the coil: both sides."""
        return 2 * self.strands

    @property
    def area_mm2(self) -> float:
        """The cross-section those crossings take."""
        return self.crossings * math.pi / 4 * self.cable.od_mm**2

    @property
    def least_radius_mm(self) -> float | None:
        """The least radius its cable may be bent to, or None when nothing says."""
        return bend_radius(self.cable)[0]


@dataclass(frozen=True, slots=True)
class CoilSpot:
    """``quantity`` coils of an ``assembly`` left ``at_m`` along its ``route`` from the route's
    first rack, in one tray ``tier``, from ``phase`` on. Each holds ``length_m`` of slack
    (what the assembly has to spare on the route when it is None) of ``together`` cables coiled
    as one, ``outside_mm`` across."""

    assembly: str
    route: str
    at_m: float
    quantity: int = 1
    length_m: float | None = None
    tier: int = 1
    phase: int = 1
    together: int = 1
    outside_mm: float = 400.0


@dataclass(frozen=True, slots=True)
class CoilPile:
    """The coils at one point of a tray ``width_mm`` by ``depth_mm``: ``coils`` as (how many,
    ``SlackCoil``), from the bottom up, over the cables that pass ``through`` (each a
    ``CableLine`` with its count).

    ``before_pct`` and ``before_mm`` are the fill and height of the cables passing through,
    ``fill_pct`` and ``height_mm`` those with the coils on them. ``limit_pct`` is the fill
    limit, ``max_mm`` the most that may be stacked, no more than the tray's own depth, and
    ``grip_mm`` the widest pulling grip that still has to pass over (0 when none does)."""

    coils: tuple[tuple[int, SlackCoil], ...]
    width_mm: float
    depth_mm: float
    through: tuple[CableLine, ...] = ()
    before_pct: float = 0.0
    before_mm: float = 0.0
    limit_pct: float = 50.0
    max_mm: float = 0.0
    grip_mm: float = 0.0
    pathway: str = ""
    tier: int = 1
    at: tuple[float, float] = field(default=(0.0, 0.0))

    @property
    def count(self) -> int:
        """The coils in the pile."""
        return sum(n for n, _ in self.coils)

    @property
    def coils_pct(self) -> float:
        """The fill the coils add at their middle."""
        area = sum(n * c.area_mm2 for n, c in self.coils)
        return area / (self.width_mm * self.depth_mm) * 100

    @property
    def fill_pct(self) -> float:
        """The fill at the middle of the pile."""
        return self.before_pct + self.coils_pct

    @property
    def height_mm(self) -> float:
        """How high the cables and the coils on them reach over the tray's floor."""
        return self.before_mm + sum(n * c.bundle_mm for n, c in self.coils)

    @property
    def room_mm(self) -> float:
        """What is left up to the top of the tray, below zero where the pile stands out."""
        return self.depth_mm - self.height_mm

    @property
    def problems(self) -> list[str]:
        """What is wrong with it, in words."""
        out = []
        if self.fill_pct > self.limit_pct:
            out.append(f"The fill is {self.fill_pct:.1f}%, OVER the {self.limit_pct:g}% limit.")
        top = min(self.max_mm or self.depth_mm, self.depth_mm)
        if self.height_mm > top:
            what = "tray's sides" if top == self.depth_mm else "most that may be stacked"
            out.append(f"The pile is {self.height_mm:.0f} mm high, OVER the {top:.0f} mm "
                       f"{what}.")  # fmt: skip
        elif self.grip_mm and self.room_mm < self.grip_mm:
            out.append(f"It leaves {self.room_mm:.0f} mm, too little for a {self.grip_mm:g} mm "
                       "pulling grip to pass.")  # fmt: skip
        for c in dict.fromkeys(c for _, c in self.coils):
            need = c.least_radius_mm
            if need is not None and c.inside_radius_mm < need:
                out.append(f"{c.cable.label} is bent to {c.inside_radius_mm:.0f} mm; it needs "
                           f"{need:.0f} mm.")  # fmt: skip
            if c.outside_mm > self.width_mm:
                out.append(f"A {c.outside_mm:.0f} mm coil is wider than the {self.width_mm:.0f} mm "
                           "tray.")  # fmt: skip
        return out


def _place(study: TrayStudy, s: CoilSpot):
    """The run ``s`` lies in and where in plan, that far along its route."""
    r = study.routes[s.route]
    if s.at_m < 0:
        raise RoutingError(f"at_m is 0 or more, not {s.at_m:g}.")
    left = s.at_m * 1000
    for node, e in zip(r.nodes, r.edges, strict=False):
        if e.kind == "run" and 0 <= left <= e.length_mm:
            forward = e.a == node
            pts = e.points if forward else e.points[::-1]
            whole = sum(math.dist(p, q) for p, q in itertools.pairwise(pts))
            go = left / e.length_mm * whole if e.length_mm else 0.0
            for p, q in itertools.pairwise(pts):
                d = math.dist(p, q)
                if go <= d:
                    k = go / d if d else 0.0
                    return e, (p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k)
                go -= d
            return e, pts[-1][:2]
        left -= e.length_mm
    raise RoutingError(f"Route {s.route} is not on a straight tray {s.at_m:g} m along, so no coil "
                       "can lie there.")  # fmt: skip


def coil_piles(study: TrayStudy, spots: Sequence[CoilSpot], *,
               phase: int | None = None) -> tuple[CoilPile, ...]:  # fmt: skip
    """Every pile of coils the ``spots`` make in a study's trays, with the cables under each.

    Parameters
    ----------
    study
        The study whose trays the coils lie in.
    spots
        The coils left, a row for each assembly, route and point.
    phase
        The phase of the build to show, everything in when it is None.

    Returns
    -------
    tuple of CoilPile
        One for each point, those closer than their diameter as one, in the order of ``spots``.
        A ``fill_pct`` counts both the cables that pass and the coils.

    Raises
    ------
    RoutingError
        A spot names an assembly, route or tray tier there is not, is not on a straight tray,
        or gives no ``length_m`` where the assembly has none to spare.
    """
    state = _State(study.layout, study.standard, study.fill_limit_pct, study.conduits, 0.0)
    spare = {(x["assembly"], x["route"]): x["spare_m"] for x in study.lengths()}
    groups: list[dict] = []
    for s in spots:
        if phase is not None and s.phase > phase:
            continue
        if s.assembly not in study.assemblies or s.route not in study.routes:
            raise RoutingError(f"There is no assembly {s.assembly} or no route {s.route}.")
        if not 1 <= s.tier <= study.tiers[s.route]:
            raise RoutingError(f"Route {s.route} has no tray tier {s.tier}.")
        if s.quantity < 1 or s.together < 1:
            raise RoutingError("A spot needs a quantity and a together of 1 or more.")
        length = s.length_m
        if length is None:
            length = spare.get((s.assembly, s.route), 0.0)
            if length <= 0:
                raise RoutingError(f"{s.assembly} has nothing to spare on route {s.route}: give "
                                   "the coil's length_m.")  # fmt: skip
        line = study.assemblies[s.assembly].cable
        coil = SlackCoil(CableLine.custom(line.od_mm, s.together, label=s.assembly,
                                          min_bend_radius_mm=bend_radius(line)[0]),
                         length, s.outside_mm)  # fmt: skip
        e, at = _place(study, s)
        for g in groups:
            near = (s.outside_mm + g["outside"]) / 2
            if g["where"] == (e.pathway, s.tier) and math.dist(at, g["at"]) < near:
                g["coils"].append((s.quantity, coil))
                break
        else:
            groups.append({"where": (e.pathway, s.tier), "at": at, "edge": e,
                           "outside": s.outside_mm, "coils": [(s.quantity, coil)]})  # fmt: skip
    out = []
    for g in groups:
        pathway, tier = g["where"]
        way = state._way(pathway)
        if way.carrier == "conduit":
            raise RoutingError(f"{pathway} is a conduit: no coil fits in it.")
        under: dict[str, int] = {}
        grip = 0.0
        for x in study._by(phase):
            on = any(e.kind == "run" and _key(e) == _key(g["edge"])
                     for e in study.routes[x.route].edges)  # fmt: skip
            if on and x.tier == tier:
                under[x.assembly] = under.get(x.assembly, 0) + x.quantity
                if phase in (None, x.phase):
                    grip = max(grip, study.assemblies[x.assembly].grip_od_mm or 0.0)
        lines = sorted((CableLine.custom(study.assemblies[c].cable.od_mm, n, label=c)
                        for c, n in under.items()),
                       key=lambda x: (-x.count * x.od_mm**2, x.label))  # fmt: skip
        fill, limit, _, depth, _ = _judge(state, pathway, lines, None)
        if not lines:
            probe = [c.cable for _, c in g["coils"]]
            limit = _judge(state, pathway, probe, None)[1]
        out.append(CoilPile(tuple(g["coils"]), way.width_mm, way.depth_mm, tuple(lines), fill,
                            depth or 0.0, limit, state.max_depth_mm, grip, pathway, tier,
                            g["at"]))  # fmt: skip
    return tuple(out)


# --- drawing -------------------------------------------------------------------------------------


def _hexagon(n: int, room: float) -> list[tuple[float, float]]:
    """``n`` places of a hexagonal grid nearest its middle, spread to centers ``room`` away."""
    k = math.ceil(math.sqrt(n)) + 1
    grid = [(i + j / 2, j * math.sqrt(3) / 2) for i in range(-2 * k, 2 * k + 1)
            for j in range(-k, k + 1)]  # fmt: skip
    near = sorted(grid, key=lambda p: (round(math.hypot(*p), 6), p))[:n]
    far = max(math.hypot(*p) for p in near) or 1.0
    return [(x * room / far, y * room / far) for x, y in near]


def _bundle(d: Drawing, x: float, y: float, c: SlackCoil, color: str, k: float) -> None:
    """One cut through a coil's bundle at ``k`` to 1, every strand drawn."""
    r = c.cable.od_mm * k / 2
    tip = f"{c.cable.label}: {c.strands} strands"
    d.add(Circle(x, y, c.bundle_mm * k / 2, fill="#ffffff", stroke=color, width=0.6, layer="coils",
                 title=tip))  # fmt: skip
    for dx, dy in _hexagon(c.strands, c.bundle_mm * k / 2 - r):
        d.add(Circle(x + dx, y + dy, r * 0.94, fill=color, layer="coils", title=tip))


def _colored(piles: Sequence[CoilPile], colors: Mapping[str, str] | None) -> dict[str, str]:
    names = dict.fromkeys(
        [x.label for p in piles for x in p.through]
        + [c.cable.label for p in piles for _, c in p.coils]
    )
    out = {n: FLOW_COLORS[k % len(FLOW_COLORS)] for k, n in enumerate(names)}
    return {**out, **(colors or {})}


def _lying(p: CoilPile) -> list[tuple[CableLine, float, int, int]]:
    """The cables passing through, heaped as high as the rules say: (cable, where its group
    starts across the tray, columns, cables to a column)."""
    if not p.through:
        return []
    _, packs = _packed([(x.count, x.od_mm) for x in p.through], p.width_mm, p.before_mm)
    gap = max(p.width_mm - sum(c * od for c, _, od in packs), 0.0) / (len(packs) + 1)
    out, at = [], gap
    for x, (cols, per, od) in zip(p.through, packs, strict=True):
        out.append((x, at, cols, per))
        at += cols * od + gap
    return out


def _plan(d: Drawing, p: CoilPile, colors, x0: float, y0: float, long: float, u: float) -> None:
    """The first pile from above, its tray running across from ``x0`` with its far side at
    ``y0``."""
    w = p.width_mm
    mx, my = x0 + long / 2, y0 + w / 2
    d.add(Rect(x0, y0, long, w, fill="#f8f9fa", layer="tray"))
    for k in range(1, math.ceil(long / 230)):
        d.add(Line(x0 + k * 230, y0, x0 + k * 230, y0 + w, stroke="#dee2e6", width=6,
                   layer="tray"))  # fmt: skip
    coiled = {c.cable.label for _, c in p.coils}
    for x, at, cols, _ in _lying(p):
        if x.label in coiled:  # drawn as the coil's own ends
            continue
        for i in range(cols):
            y = y0 + at + (i + 0.5) * x.od_mm
            d.add(Line(x0, y, x0 + long, y, stroke=colors[x.label], width=x.od_mm * 0.8,
                       layer="cables", title=f"{x.label}: {x.count:,} cables"))  # fmt: skip
    for y in (y0, y0 + w):
        d.add(Line(x0, y, x0 + long, y, style="coil-rail"))
    for _, c in p.coils:
        od, color = c.cable.od_mm, colors[c.cable.label]
        r, t = c.mean_mm / 2, c.bundle_mm
        tip = f"{c.cable.label}: {c.length_m:g} m in {c.turns:.1f} turns"
        d.add(Circle(mx, my, r, stroke="#ffffff", width=t + 2 * od, layer="coils"),
              Circle(mx, my, r, stroke=color, width=t, layer="coils", title=tip))  # fmt: skip
        for k in range(1, max(2, math.floor(t / od))):  # the gaps between the turns seen
            d.add(Circle(mx, my, r - t / 2 + k * od, stroke="#ffffff", width=od * 0.18,
                         layer="coils"))  # fmt: skip
        tail = ((x0, my - r), (mx, my - r), (x0 + long, my - r))
        d.add(Polyline(tail, stroke="#ffffff", width=od * 2.4, layer="coils"),
              Polyline(tail, stroke=color, width=od, layer="coils", title=tip))  # fmt: skip
    c = p.coils[-1][1]
    out = c.outside_mm / 2
    d.add(Dim(mx - out, my + w / 2, mx + out, my + w / 2, f"{c.outside_mm:.0f} mm outside",
              -3.6 * u, size=u, style="coil-dim"),
          Dim(x0, y0, x0, y0 + w, f"{w:.0f} mm tray", -2.2 * u, vertical=True, size=u,
              style="coil-dim"))  # fmt: skip
    many = f"{p.count} coils, one on another" if p.count > 1 else "1 coil"
    d.add(Text(mx, my - 0.9 * u, many, u, style="coil-text", halo="#ffffff"),
          Text(mx, my + 0.6 * u, f"inside radius {c.inside_radius_mm:.0f} mm", u,
               style="coil-text", halo="#ffffff"))  # fmt: skip
    for y, way in ((y0 - 0.9 * u, -1), (y0 + w + 0.9 * u, 1)):
        d.add(Line(mx, y, mx, y + way * 1.4 * u, style="coil-cut"),
              Text(mx + 0.8 * u, y + way * 0.8 * u, "A", 1.2 * u, style="coil-text"))  # fmt: skip


def _section(d: Drawing, p: CoilPile, colors, x0: float, top: float, k: float, u: float) -> float:
    """Section A-A through pile ``p`` at ``k`` to 1; returns how far down the page it goes."""
    w = p.width_mm * k
    tall = max(p.depth_mm, p.height_mm) * k
    base = top + 2.6 * u + tall
    mx = x0 + w / 2
    many = "with no coil" if not p.count else "1 coil" if p.count == 1 else f"{p.count} coils"
    bad = p.problems
    d.add(Text(x0, top, f"Section A-A: {many}", 1.25 * u, anchor="start", style="coil-text"))
    said = f"{p.fill_pct:.1f}% fill, {p.height_mm:.0f} mm high"
    d.add(Text(x0 + w, top, said, 1.25 * u, anchor="end",
               color=STATUS_COLORS["over" if bad else "ok"]))  # fmt: skip
    for x, at, cols, per in _lying(p):
        r = x.od_mm * k / 2
        for i in range(x.count):
            col, row = divmod(i, per)
            d.add(Circle(x0 + at * k + r + col * x.od_mm * k, base - r - row * x.od_mm * k,
                         r * 0.92, fill=colors[x.label], layer="cables",
                         title=f"{x.label}: {x.count:,} cables ({cols} wide)"))  # fmt: skip
    at = base - p.before_mm * k
    for n, c in p.coils:
        t, color = c.bundle_mm * k, colors[c.cable.label]
        for _ in range(n):
            y = at - t / 2
            half = c.mean_mm * k / 2
            for turn in range(1, 5):  # the far half of the coil, beyond the cut
                h = at - t * turn / 5
                d.add(Line(mx - half, h, mx + half, h, stroke=color, width=0.35 * k,
                           layer="coils"))  # fmt: skip
            _bundle(d, mx - half, y, c, color, k)
            _bundle(d, mx + half, y, c, color, k)
            at -= t
    h = p.depth_mm * k
    for line in (
        (x0, base - h, x0, base),
        (x0, base, x0 + w, base),
        (x0 + w, base, x0 + w, base - h),
    ):
        d.add(Line(*line, style="coil-rail"))
    marks = [(p.height_mm, f"{p.height_mm:.0f} mm with coils")]
    if p.before_mm:
        marks.append((p.before_mm, f"{p.before_mm:.0f} mm cables"))
    for up, note in marks:
        level = base - up * k
        d.add(Line(x0 + w + 0.4 * u, level, x0 + w + 1.6 * u, level, stroke=_MUTED, width=1.2,
                   layer="dimensions"),
              Text(x0 + w + 2 * u, level, note, 0.9 * u, anchor="start", color=_INK,
                   layer="dimensions"))  # fmt: skip
    d.add(Dim(x0, base, x0, base - h, f"{p.depth_mm:.0f} mm tray", -1.5 * u, vertical=True,
              size=0.85 * u, style="coil-dim"))  # fmt: skip
    y = base + 1.6 * u
    each = f"Cables passing {p.before_pct:.1f}% + coils {p.coils_pct:.1f}% = {p.fill_pct:.1f}% fill"
    ok = f"Under the {p.limit_pct:g}% limit, {p.room_mm:.0f} mm left under the tray's top"
    ok += f": a {p.grip_mm:g} mm pulling grip can pass." if p.grip_mm else "."
    d.add(Text(x0, y, each + ".", u, anchor="start", style="coil-text"))
    for said in bad or [ok]:
        y += 1.45 * u
        d.add(Text(x0, y, said, u, anchor="start", color=STATUS_COLORS["over" if bad else "ok"]))
    return y + 3.2 * u


def coil_views(*piles: CoilPile, title: str = "", colors: Mapping[str, str] | None = None,
               ) -> Drawing:  # fmt: skip
    """Coils lying in a tray, to scale: the first pile from above, a cut through its bundle
    enlarged with its figures beside it, and a section across the tray through each pile.

    Parameters
    ----------
    piles
        The piles to draw, in trays of any size. Give the same point with more and more coils
        to show how they add up.
    title
        The drawing's title; one that names the first coil when it is empty.
    colors
        A color for a cable's label, in place of the default.

    Returns
    -------
    Drawing
        In millimeters, the plan at full size and the sections at twice that. The tray, the
        cables passing through and the coils are layers of their own.

    Raises
    ------
    RoutingError
        No pile is given, or the first has no coil.
    """
    if not piles or not piles[0].coils:
        raise RoutingError("Give at least one pile with a coil in it.")
    first = piles[0]
    c = first.coils[0][1]
    u, k = 20.0, 2.0
    many = f"{c.cable.count} × " if c.cable.count > 1 else ""
    d = Drawing(title=title or f"Slack coil: {many}{c.length_m:g} m of {c.cable.label}")
    d.styles.update({
        "coil-rail": Style(stroke=_INK, width=4, layer="tray"),
        "coil-cut": Style(stroke=_INK, width=3, layer="notes"),
        "coil-text": Style(color=_INK, layer="notes"),
        "coil-note": Style(color=_MUTED, layer="notes"),
        "coil-dim": Style(stroke=_MUTED, color=_INK, width=1.2),
    })  # fmt: skip
    shown = _colored(piles, colors)
    wide = max(p.width_mm for p in piles) * k
    long = max(wide, c.outside_mm * 2.2)
    d.add(Text(0, 0, d.title, 1.9 * u, anchor="start", style="coil-text"))
    y0 = 5.4 * u
    d.add(Text(0, 2.4 * u, f"Plan: {first.pathway or 'tray'}, seen from above", 1.25 * u,
               anchor="start", style="coil-text"))  # fmt: skip
    _plan(d, first, shown, 0.0, y0, long, u)

    x = long + 3.5 * u
    need = c.least_radius_mm
    facts = [
        ("Slack in one coil", f"{c.length_m:g} m"),
        ("Cable", f"{many}{c.cable.od_mm:g} mm"),
        ("Coil", f"{c.outside_mm:.0f} mm across, {c.turns:.1f} turns"),
        ("Bundle", f"{c.bundle_mm:.0f} mm thick, {c.strands} strands"),
        ("Bend", f"{c.inside_radius_mm:.0f} mm radius"
         + (f", {need:.0f} mm needed" if need is not None else "")),
        ("In section A-A", f"{c.crossings} cable cuts, {c.area_mm2:.0f} mm²"),
        ("Fill it adds", f"{c.area_mm2 / first.width_mm / first.depth_mm * 100:.1f}%"),
    ]  # fmt: skip
    col = max(text_width(a, u) for a, _ in facts) + 1.5 * u
    y = y0 + 0.6 * u
    for a, b in facts:
        d.add(Text(x, y, a, u, anchor="start", style="coil-note"),
              Text(x + col, y, b, u, anchor="start", style="coil-text"))  # fmt: skip
        y += 1.6 * u
    big = 11 * u / c.bundle_mm
    _bundle(d, x + 6 * u, y + 7 * u, c, shown[c.cable.label], big)
    d.add(Dim(x + 0.5 * u, y + 12.5 * u, x + 11.5 * u, y + 12.5 * u, f"{c.bundle_mm:.0f} mm",
              -1.6 * u, size=u, style="coil-dim"))  # fmt: skip
    d.add(Text(x + 13 * u, y + 6 * u, "One side of the coil,", u, anchor="start",
               style="coil-text"),
          Text(x + 13 * u, y + 7.4 * u, f"cut and enlarged {big:.0f} to 1", u, anchor="start",
               style="coil-text"))  # fmt: skip

    y = y0 + first.width_mm + 9 * u
    for p in piles:
        y = _section(d, p, shown, 0.0, y, k, u)
    ky = y0 + first.width_mm + 9 * u
    x = long + 13 * u  # clear of the heights beside the sections
    counts = {x.label: x.count for q in reversed(piles) for x in q.through}
    coiled = {c.cable.label for q in piles for _, c in q.coils}
    for name, color in shown.items():
        tail = ": coiled" if name in coiled else f": {counts[name]:,} passing"
        d.add(Rect(x, ky - 0.4 * u, 0.8 * u, 0.8 * u, fill=color, layer="notes"),
              Text(x + 1.4 * u, ky, name + tail, u, anchor="start", style="coil-text"))  # fmt: skip
        ky += 1.6 * u
    for t in (f"Plan at full size, sections {k:g} to 1, in mm.",
              f"Turns fill {c.packing_fraction:.0%} of the bundle (design default).",
              "Coils lie one on another, on the cables passing."):  # fmt: skip
        d.add(Text(x, ky, t, 0.9 * u, anchor="start", style="coil-note"))
        ky += 1.45 * u
    return d.fit(margin=u)


__all__ = ["CoilPile", "CoilSpot", "SlackCoil", "coil_piles", "coil_views"]
