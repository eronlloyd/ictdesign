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
* A coil laid first has the other cables over it. ``CoilPile.lifted`` counts those in the way of
  taking it out, and ``CoilPile.obstacles`` says the rest.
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
from dataclasses import dataclass, field, replace

from ..cabling.cables import CableLine
from ..draw import Circle, Dim, Drawing, Layer, Line, Polyline, Rect, Style, Text
from ..draw.text import text_width
from ..pathways.routing import bend_radius
from .assign import _carrier, _State
from .branch_views import FLOW_COLORS, STATUS_COLORS, _packed
from .branches import _judge, _key
from .graph import RoutingError
from .tray_study import TrayStudy

_INK, _MUTED, _WARN = "#212529", "#5c636a", STATUS_COLORS["dense"]


@dataclass(frozen=True, slots=True)
class SlackCoil:
    """``length_m`` of slack of ``cable`` in one flat coil ``outside_mm`` across. A ``count``
    above 1 is that many cables coiled together. The turns fill ``packing_fraction`` of the bundle
    they make (0.6 is the design default for cable laid in random, as for tray stacking)."""

    cable: CableLine
    length_m: float
    outside_mm: float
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
    as one, ``outside_mm`` across: the tray's own width when it is None, the widest coil with the
    fewest turns that lies flat in it. ``under`` says that the other cables were laid over it."""

    assembly: str
    route: str
    at_m: float
    quantity: int = 1
    length_m: float | None = None
    tier: int = 1
    phase: int = 1
    together: int = 1
    outside_mm: float | None = None
    under: bool = False


@dataclass(frozen=True, slots=True)
class CoilPile:
    """The coils at one point of a tray ``width_mm`` by ``depth_mm``: ``coils`` as (how many,
    ``SlackCoil``), from the bottom up, over the cables that pass ``through`` (each a
    ``CableLine`` with its count). Those ``under`` lie on the tray's floor with the cables over
    them.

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
    under: tuple[tuple[int, SlackCoil], ...] = ()

    @property
    def every(self) -> tuple[tuple[int, SlackCoil], ...]:
        """All its coils, from the bottom up: those under the cables, then those on them."""
        return self.under + self.coils

    @property
    def count(self) -> int:
        """The coils in the pile."""
        return sum(n for n, _ in self.every)

    @property
    def passing(self) -> int:
        """The cables passing through, but for those whose own slack is coiled here."""
        own = {c.cable.label for _, c in self.every}
        return sum(x.count for x in self.through if x.label not in own)

    @property
    def lifted(self) -> int:
        """The cables that lie over the coils under them, and have to be lifted to take those
        out: the ones within the coil's width, with the cables lying side by side by type as
        ``coil_views`` draws them."""
        if not self.under:
            return 0
        own = {c.cable.label for _, c in self.every}
        half = max(c.outside_mm for _, c in self.under) / 2
        return sum(1 for x, at, _, per in _lying(self) if x.label not in own
                   for i in range(x.count)
                   if abs(at + (i // per + 0.5) * x.od_mm - self.width_mm / 2) <= half)  # fmt: skip

    @property
    def obstacles(self) -> list[str]:
        """What stands in the way of taking out the coils that lie under the cables, in words."""
        if not self.under:
            return []
        n = sum(k for k, _ in self.under)
        it, its, what = ("it", "Its", "the coil") if n == 1 else ("them", "Their", "the coils")
        c = self.under[0][1]
        strands = sum(k * x.strands for k, x in self.under)
        area = sum(k * x.area_mm2 for k, x in self.under) / (self.width_mm * self.depth_mm) * 100
        tall = sum(k * x.bundle_mm for k, x in self.under)
        every = self.lifted == self.passing
        over = f"All {self.passing:,}" if every else f"{self.lifted:,} of the {self.passing:,}"
        piece = math.pi * c.mean_mm / 1000
        return [
            f"{over} cables passing lie over {it}: lift them, in service, or leave {what}.",
            f"{its} ends run on both ways in the same tray, so freeing {what} does not free "
            "the cable.",
            f"Cut through once, {what} would come out as {strands} pieces of about {piece:.1f} m, "
            "but the cut is made beside live cables.",
            f"The cables hide {it} from above: trace and prove the cable dead before cutting it.",
            f"Until {what} can come out, {area:.1f}% of fill and {tall:.0f} mm of height stay "
            "taken.",
        ]

    @property
    def coils_pct(self) -> float:
        """The fill the coils add at their middle."""
        area = sum(n * c.area_mm2 for n, c in self.every)
        return area / (self.width_mm * self.depth_mm) * 100

    @property
    def fill_pct(self) -> float:
        """The fill at the middle of the pile."""
        return self.before_pct + self.coils_pct

    @property
    def height_mm(self) -> float:
        """How high the cables and the coils on them reach over the tray's floor."""
        return self.before_mm + sum(n * c.bundle_mm for n, c in self.every)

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
        for c in dict.fromkeys(c for _, c in self.every):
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
        e, at = _place(study, s)
        outside = s.outside_mm
        if outside is None:
            outside = state._way(state.tray(e.pathway, s.tier)).width_mm
        coil = SlackCoil(CableLine.custom(line.od_mm, s.together, label=s.assembly,
                                          min_bend_radius_mm=bend_radius(line)[0]),
                         length, outside)  # fmt: skip
        for g in groups:
            near = (outside + g["outside"]) / 2
            if g["where"] == (e.pathway, s.tier) and math.dist(at, g["at"]) < near:
                g["under" if s.under else "coils"].append((s.quantity, coil))
                break
        else:
            new = {"where": (e.pathway, s.tier), "at": at, "edge": e, "outside": outside,
                   "coils": [], "under": []}  # fmt: skip
            new["under" if s.under else "coils"].append((s.quantity, coil))
            groups.append(new)
    out = []
    for g in groups:
        pathway, tier = g["where"]
        tray = state.tray(pathway, tier)
        way = state._way(tray)
        if _carrier(way) == "conduit":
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
        fill, limit, _, depth, _ = _judge(state, tray, lines, None)
        if not lines:
            probe = [c.cable for _, c in g["coils"] + g["under"]]
            limit = _judge(state, tray, probe, None)[1]
        out.append(CoilPile(tuple(g["coils"]), way.width_mm, way.depth_mm, tuple(lines), fill,
                            depth or 0.0, limit, state.max_depth_mm, grip, pathway, tier,
                            g["at"], tuple(g["under"])))  # fmt: skip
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
        + [c.cable.label for p in piles for _, c in p.every]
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


def _ring(d: Drawing, c: SlackCoil, color: str, across: tuple[float, float, float],
          my: float, layer: str = "coils") -> None:  # fmt: skip
    """A coil from above, its middle at the second of ``across`` and ``my``, its ends running on
    to the first and the last."""
    x0, mx, x1 = across
    od, r, t = c.cable.od_mm, c.mean_mm / 2, c.bundle_mm
    tip = f"{c.cable.label}: {c.length_m:g} m in {c.turns:.1f} turns"
    d.add(Circle(mx, my, r, stroke="#ffffff", width=t + 2 * od, layer=layer),
          Circle(mx, my, r, stroke=color, width=t, layer=layer, title=tip))  # fmt: skip
    for k in range(1, max(2, math.floor(t / od))):  # the gaps between the turns seen
        d.add(Circle(mx, my, r - t / 2 + k * od, stroke="#ffffff", width=od * 0.18,
                     layer=layer))  # fmt: skip
    tail = ((x0, my - r), (mx, my - r), (x1, my - r))
    d.add(Polyline(tail, stroke="#ffffff", width=od * 2.4, layer=layer),
          Polyline(tail, stroke=color, width=od, layer=layer, title=tip))  # fmt: skip


def _flag(d: Drawing, x: float, y: float, u: float, n: int) -> None:
    """The number of an obstacle, where it is and beside its words."""
    d.add(Circle(x, y, 0.8 * u, fill=_WARN, stroke="#ffffff", width=0.12 * u, layer="notes"),
          Text(x, y, str(n), 0.95 * u, color="#ffffff", layer="notes"))  # fmt: skip


def _plan(d: Drawing, p: CoilPile, colors, x0: float, y0: float, long: float, u: float) -> None:
    """The first pile from above, its tray running across from ``x0`` with its far side at
    ``y0``."""
    w = p.width_mm
    mx, my = x0 + long / 2, y0 + w / 2
    where = "under the cables" if p.under and not p.coils else "on the cables"
    d.add(Text(x0, y0 - 4 * u, f"Plan: {p.pathway or 'tray'} from above, slack coiled {where}",
               1.25 * u, anchor="start", style="coil-text"))  # fmt: skip
    d.add(Rect(x0, y0, long, w, fill="#f8f9fa", layer="tray"))
    for k in range(1, math.ceil(long / 230)):
        d.add(Line(x0 + k * 230, y0, x0 + k * 230, y0 + w, stroke="#dee2e6", width=6,
                   layer="tray"))  # fmt: skip
    coiled = {c.cable.label for _, c in p.every}
    for _, c in p.under:
        _ring(d, c, colors[c.cable.label], (x0, mx, x0 + long), my, "coils-under")
    for x, at, cols, _ in _lying(p):
        if x.label in coiled:  # drawn as the coil's own ends
            continue
        for i in range(cols):
            y = y0 + at + (i + 0.5) * x.od_mm
            d.add(Line(x0, y, x0 + long, y, stroke=colors[x.label], width=x.od_mm * 0.8,
                       layer="cables", title=f"{x.label}: {x.count:,} cables"))  # fmt: skip
    for y in (y0, y0 + w):
        d.add(Line(x0, y, x0 + long, y, style="coil-rail"))
    for _, c in p.under:  # seen through the cables over it: dashed, as hidden lines are
        r, t = c.mean_mm / 2, c.bundle_mm
        for look in (Style(stroke="#ffffff", width=9),
                     Style(stroke=colors[c.cable.label], width=5, pattern=(18, 10))):  # fmt: skip
            name = f"coil-hidden-{look.stroke}"
            d.styles[name] = replace(look, layer="coils")
            d.add(Circle(mx, my, r - t / 2, style=name), Circle(mx, my, r + t / 2, style=name),
                  Line(x0, my - r, x0 + long, my - r, style=name))  # fmt: skip
    for _, c in p.coils:
        _ring(d, c, colors[c.cable.label], (x0, mx, x0 + long), my)
    c = p.every[-1][1]
    out = c.outside_mm / 2
    d.add(Dim(mx - out, my + w / 2, mx + out, my + w / 2, f"{c.outside_mm:.0f} mm outside",
              -3.6 * u, size=u, style="coil-dim"),
          Dim(x0, y0, x0, y0 + w, f"{w:.0f} mm tray", -2.2 * u, vertical=True, size=u,
              style="coil-dim"))  # fmt: skip
    many = f"{p.count} coils, one on another" if p.count > 1 else "1 coil"
    d.add(Text(mx, my - 0.9 * u, many, u, style="coil-text", halo="#ffffff"),
          Text(mx, my + 0.6 * u, f"inside radius {c.inside_radius_mm:.0f} mm", u,
               style="coil-text", halo="#ffffff"))  # fmt: skip
    if p.under:
        b = p.under[0][1]
        r, half = b.mean_mm / 2, b.outside_mm / 2
        d.add(Dim(x0 + long, my + half, x0 + long, my - half,
                  f"{p.lifted:,} of {p.passing:,} cables lie over it", 1.4 * u, vertical=True,
                  size=u, style="coil-warn"))  # fmt: skip
        spots = (
            (mx + 0.72 * r, my + 0.72 * r),
            (x0 + long - 3 * u, my - r),
            (mx - r, my),
            (mx - 0.72 * r, my + 0.72 * r),
        )
        for n, (fx, fy) in enumerate(spots, 1):
            _flag(d, fx, fy, u, n)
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
    if p.under and not p.coils:
        many += " under the cables"
    elif p.under:
        many += f", {sum(n for n, _ in p.under)} of them under the cables"
    elif p.coils and p.through:
        many += " on the cables"
    bad = p.problems
    d.add(Text(x0, top, f"Section A-A: {many}", 1.25 * u, anchor="start", style="coil-text"))
    said = f"{p.fill_pct:.1f}% fill, {p.height_mm:.0f} mm high"
    d.add(Text(x0 + w, top, said, 1.25 * u, anchor="end",
               color=STATUS_COLORS["over" if bad else "ok"]))  # fmt: skip
    low = sum(n * c.bundle_mm for n, c in p.under) * k
    span = max((c.outside_mm for _, c in p.under), default=0.0) * k / 2
    for x, at, cols, per in _lying(p):
        r = x.od_mm * k / 2
        for i in range(x.count):
            col, row = divmod(i, per)
            cx = x0 + at * k + r + col * x.od_mm * k
            up = low if abs(cx - mx) <= span else 0.0  # lying over the coils under them
            tip = f"{x.label}: {x.count:,} cables ({cols} wide)"
            d.add(Circle(cx, base - up - r - row * x.od_mm * k, r * 0.92, fill=colors[x.label],
                         layer="cables", title=tip))  # fmt: skip
    for at, pile in ((base, p.under), (base - low - p.before_mm * k, p.coils)):
        for n, c in pile:
            t, color = c.bundle_mm * k, colors[c.cable.label]
            for _ in range(n):
                half = c.mean_mm * k / 2
                for turn in range(1, 5):  # the far half of the coil, beyond the cut
                    h = at - t * turn / 5
                    d.add(Line(mx - half, h, mx + half, h, stroke=color, width=0.35 * k,
                               layer="coils"))  # fmt: skip
                _bundle(d, mx - half, at - t / 2, c, color, k)
                _bundle(d, mx + half, at - t / 2, c, color, k)
                at -= t
    if p.under:
        y = base - low - p.before_mm * k - 0.9 * u
        d.add(Polyline(((mx - span, y + 0.5 * u), (mx - span, y), (mx + span, y),
                        (mx + span, y + 0.5 * u)), stroke=_WARN, width=2, layer="notes"),
              Text(mx, y - 0.9 * u, f"{p.lifted:,} cables to lift", u, color=_WARN,
                   layer="notes"))  # fmt: skip
    h = p.depth_mm * k
    for line in (
        (x0, base - h, x0, base),
        (x0, base, x0 + w, base),
        (x0 + w, base, x0 + w, base - h),
    ):
        d.add(Line(*line, style="coil-rail"))
    what = "cables over it" if p.under and not p.coils else "with coils"
    marks = [(p.height_mm, f"{p.height_mm:.0f} mm {what}")]
    if p.under:
        marks.append((low / k, f"{low / k:.0f} mm coil"))
        _flag(d, x0 + w + 10.5 * u, base - low, u, 5)
    elif p.before_mm:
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
    if p.under:
        y += 2.2 * u
        d.add(Text(x0, y, "What stands in the way of taking it out", 1.1 * u, anchor="start",
                   color=_WARN, layer="notes"))  # fmt: skip
        for n, words in enumerate(p.obstacles, 1):
            y += 1.9 * u
            _flag(d, x0 + 0.8 * u, y, u, n)
            d.add(Text(x0 + 2.2 * u, y, words, u, anchor="start", style="coil-text"))
    return y + 3.2 * u


def coil_views(*piles: CoilPile, title: str = "", colors: Mapping[str, str] | None = None,
               ) -> Drawing:  # fmt: skip
    """Coils lying in a tray, to scale: the first pile from above, a cut through its bundle
    enlarged with its figures beside it, and a section across the tray through each pile. Coils
    ``under`` the cables are dashed in a plan of their own, with what stands in the way of taking
    them out listed under the section, numbered where each is on the drawing.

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
    if not piles or not piles[0].every:
        raise RoutingError("Give at least one pile with a coil in it.")
    first = piles[0]
    c = first.every[0][1]
    u, k = 20.0, 2.0
    many = f"{c.cable.count} × " if c.cable.count > 1 else ""
    d = Drawing(title=title or f"Slack coil: {many}{c.length_m:g} m of {c.cable.label}")
    for name in ("tray", "coils-under", "cables", "coils", "dimensions", "notes"):  # bottom up
        d.layers[name] = Layer(label=name.replace("-", " ").capitalize())
    d.styles.update({
        "coil-rail": Style(stroke=_INK, width=4, layer="tray"),
        "coil-cut": Style(stroke=_INK, width=3, layer="notes"),
        "coil-text": Style(color=_INK, layer="notes"),
        "coil-note": Style(color=_MUTED, layer="notes"),
        "coil-dim": Style(stroke=_MUTED, color=_INK, width=1.2),
        "coil-warn": Style(stroke=_WARN, color=_WARN, width=2),
    })  # fmt: skip
    shown = _colored(piles, colors)
    wide = max(p.width_mm for p in piles) * k
    long = max(wide, c.outside_mm * 2.2)
    d.add(Text(0, 0, d.title, 1.9 * u, anchor="start", style="coil-text"))
    y0 = 6.4 * u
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
    under = bool(first.under)
    for p in piles:
        if bool(p.under) != under:  # the other way round: seen from above again
            under = not under
            _plan(d, p, shown, 0.0, y + 5 * u, long, u)
            y += p.width_mm + 14 * u
        y = _section(d, p, shown, 0.0, y, k, u)
    ky = y0 + first.width_mm + 9 * u
    x = long + 13 * u  # clear of the heights beside the sections
    counts = {x.label: x.count for q in reversed(piles) for x in q.through}
    coiled = {c.cable.label for q in piles for _, c in q.every}
    for name, color in shown.items():
        tail = ": coiled" if name in coiled else f": {counts[name]:,} passing"
        d.add(Rect(x, ky - 0.4 * u, 0.8 * u, 0.8 * u, fill=color, layer="notes"),
              Text(x + 1.4 * u, ky, name + tail, u, anchor="start", style="coil-text"))  # fmt: skip
        ky += 1.6 * u
    for t in (f"Plan at full size, sections {k:g} to 1, in mm.",
              f"Turns fill {c.packing_fraction:.0%} of the bundle (design default).",
              "Coils lie one on another." if not any(p.under for p in piles)
              else "Dashed: a coil under the cables passing."):  # fmt: skip
        d.add(Text(x, ky, t, 0.9 * u, anchor="start", style="coil-note"))
        ky += 1.45 * u
    return d.fit(margin=u)


__all__ = ["CoilPile", "CoilSpot", "SlackCoil", "coil_piles", "coil_views"]
