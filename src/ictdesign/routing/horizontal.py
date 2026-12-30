"""Horizontal routing: cables from a telecommunications room to the outlets of the work areas,
through the tray the design has, J-hook runs given only by where they start and end, and the
ceiling between them, under stated assumptions (#534, phase 3h).

A **ceiling zone** (``CeilingZone``) is a plan polygon with the assumptions the engine makes
about the space above it: ceiling and structure heights, the cable's clearance above the
ceiling, whether the ceiling can be reached (``access``: ``lay-in``, ``open`` or
``hard-lid``), whether it is a plenum, and the costs that steer a route. Each assumption is a
row of ``data/ceiling_assumptions.toml`` with its source; a zone may give its own value for
any of them. ``Horizontal.assumptions`` lists every value a result relied on, with its
status: ``given`` when the zone gave it, ``assumed`` when it is the default. A route through
a zone is an **assumed pathway** until the values it relies on are confirmed.

The engine works in 2.5D: in plan, on a grid of lines parallel to the building's axes (the
``grid-pitch`` assumption, plus a line through every point that matters), at each zone's
cable height (ceiling plus clearance). Lines inside another trade's keep-out (a duct, beam or
column: the ``keepout`` rule of ``data/routing_rules.toml``) are taken out, and so is open
ceiling in a hard-lid zone. A run closer to a light fixture than the ``lighting-clearance``
rule costs more (``light-penalty``), so routes keep clear where they can and report it where
they can't.

A **J-hook run** (``HookRun``) is given by its two ends. The engine lays it on the grid by
the cheapest way between them (length, plus ``turn-cost`` for each turn, so it turns as
little as it can), then hangs hooks: one at each end, one at each turn and as many between
as keep every span within the hook's spacing and the ``tia-569`` support limit of
``data/drops.toml``. No cable turns a square corner: at each turn, and where a link leaves
one support for another, its cables sweep round their least bend radius (``radius_mm``, the
largest among the cables there), which the drawing shows; lengths are measured to the corner,
a little longer than the sweep. Each outlet's cables then take the cheapest way from the room: along
tray and J-hook runs at their length, across ceiling with no support yet at
``open-ceiling-factor`` times its length, which becomes a generated branch run (hooks and
all) from the supports to the outlet's drop. An outlet with no ``served_from`` is served by
the room with the shortest link, ties by name; the link's length is the run, the rises and
drops, sag on open supports and the slack of ``cabling.horizontal.link_rules``, held to the
longest permanent link.

A route takes no account of fire-rated walls when it picks its way. Where cables would go through
one of the layout's ``barriers`` with no sleeve or slot there (``pathways.firestop``), the result
has a ``rated-wall`` problem that names the wall, the place and the outlets.

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
>>> lay = Layout(Floor("Level 2", rect(0, 0, 30000, 12000)),
...              spaces=[Space("telecommunications-room", "TR-2", rect(0, 0, 3000, 3000))])
>>> lay.pathways.append(Pathway("Tray", ((1500, 1500), (1500, 6000)), elevation_mm=2900))
>>> lay.outlets.append(Outlet("201-A", 20000, 11900, served_from="TR-2",
...                           jacks=(Jack(link="2TR.A01-35:01"), Jack(link="2TR.A01-35:02"))))
>>> zone = CeilingZone("Office ceiling", rect(0, 0, 30000, 12000))
>>> h = route(lay, [zone], [HookRun("JH-1", (1500, 6000), (20000, 6000))])
>>> [(r.name, r.length_mm, len(r.hooks)) for r in h.runs]
[('JH-1', 18500, 17), ('branch:201-A', 5900, 6)]
>>> lk = h.links[0]
>>> lk.served_from, lk.horizontal_mm, lk.length_m, lk.assumed
('TR-2', 28900, 34.987, True)
"""

import dataclasses
import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .. import data
from ..geometry.plan import inside
from ..pathways.components import carrier_of
from ..pathways.jhooks import check_hook, check_open, holds, holds_open, open_supports, sizes_in
from ..problems import Problem as BaseProblem
from ..spaces.floor import Keepout, Layout, Point, Space
from ..units import in_to_mm
from . import core
from .graph import RoutingError, digest
from .rules import _length, rule_rows

__all__ = ["Assumption", "CeilingZone", "Hook", "HookRun", "Horizontal", "HorizontalLink",
           "PlacedRun", "Problem", "assumption_rows", "route"]  # fmt: skip

ACCESS = ("lay-in", "open", "hard-lid")
# The hooks a generated branch takes, smallest first: the first that holds its cables.
_BRANCH_HOOKS = ("generic:jhook-2", "generic:jhook-4")
_VALUE_KEYS = ("value_mm", "value_pct", "value_factor", "choice")

Node = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Assumption:
    """One value a route relies on: the ``zone`` it holds in, its ``slug`` and ``name`` (a
    row of ``data/ceiling_assumptions.toml``), its ``value`` and ``unit``, its ``status``
    (``given`` by the zone, else ``assumed``) and the ``source`` of the default."""

    zone: str
    slug: str
    name: str
    value: float | str
    unit: str
    status: str
    source: str

    def text(self) -> str:
        """The assumption in one line."""
        v = f"{self.value:g} {self.unit}".strip() if isinstance(self.value, float) else self.value
        return f"{self.zone}: {self.name} {v} ({self.status})"


def assumption_rows() -> dict[str, dict]:
    """The rows of ``data/ceiling_assumptions.toml``, by slug.

    >>> assumption_rows()["ceiling-height"]["value_mm"]
    2743
    """
    return data.by_slug("ceiling_assumptions", "assumption")


def _value_of(row: dict) -> tuple[str, str]:
    key = next(k for k in _VALUE_KEYS if k in row)
    return key, {"value_mm": "mm", "value_pct": "%", "value_factor": "x", "choice": ""}[key]


@dataclass(frozen=True, slots=True)
class CeilingZone:
    """A ceiling area in plan (``outline``) and the values it gives in place of the defaults
    of ``data/ceiling_assumptions.toml`` (``values``: by slug, such as
    ``{"access": "hard-lid", "ceiling-height": 3048}``)."""

    name: str
    outline: tuple[Point, ...]
    values: Mapping[str, float | str] = field(default_factory=dict)

    def __post_init__(self):
        rows = assumption_rows()
        for k, v in self.values.items():
            if k not in rows:
                raise RoutingError(f"Ceiling zone {self.name} gives “{k}”, which is not an "
                                   f"assumption; known: {', '.join(sorted(rows))}.")  # fmt: skip
            if k == "access" and v not in ACCESS:
                raise RoutingError(f"Ceiling zone {self.name}: access must be one of "
                                   f"{', '.join(ACCESS)}, not “{v}”.")  # fmt: skip

    def assumption(self, slug: str) -> Assumption:
        """The value of assumption ``slug`` in this zone, given or assumed."""
        row = assumption_rows()[slug]
        key, unit = _value_of(row)
        given = slug in self.values
        v = self.values[slug] if given else row[key]
        value: float | str = v if key == "choice" else float(v)
        return Assumption(self.name, slug, row["name"], value, unit,
                          "given" if given else "assumed", row["source"])  # fmt: skip

    def number(self, slug: str) -> float:
        v = self.assumption(slug).value
        assert isinstance(v, float)
        return v

    def cable_z_mm(self) -> int:
        """The height the cables run at: the ceiling plus the clearance above it."""
        return round(self.number("ceiling-height") + self.number("cable-above-ceiling"))

    def holds(self, x_mm: float, y_mm: float) -> bool:
        """Whether plan point (``x_mm``, ``y_mm``) is in the zone (its edge counts)."""
        return inside((x_mm, y_mm), self.outline)


@dataclass(frozen=True, slots=True)
class HookRun:
    """A J-hook run the designer gives by its two ends in plan; the engine lays it out.
    ``product`` names its hooks (``pathways.components``, such as ``generic:jhook-4``)."""

    name: str
    start: Point
    end: Point
    product: str = "generic:jhook-4"


@dataclass(frozen=True, slots=True)
class Hook:
    """A hook the engine hangs: its run, its number along the run (from 1), where it is and
    why: ``end``, ``turn`` or ``span``."""

    run: str
    number: int
    x_mm: int
    y_mm: int
    z_mm: int
    why: str


@dataclass(frozen=True, slots=True)
class PlacedRun:
    """A J-hook run as laid out: its ``points`` in plan, its hooks, its length, how much
    longer than the straight-across way it is (``detour_mm``, round keep-outs), the cables on
    it and how many its hooks hold. ``generated`` marks a branch the engine added to reach an
    outlet."""

    name: str
    product: str
    points: tuple[Node, ...]
    z_mm: int
    hooks: tuple[Hook, ...]
    length_mm: int
    detour_mm: int
    generated: bool
    cables: int = 0
    capacity: int = 0
    zones: tuple[str, ...] = ()
    radius_mm: int = 0  # the least radius its cables sweep round at each turn


@dataclass(frozen=True, slots=True)
class HorizontalLink:
    """One outlet's cables routed from its room: the space that serves it, the way taken in
    plan (``points``, at the heights in ``z_mm``), the parts of its length, and the supports
    it uses (``via``: tray and J-hook run names). ``radius_mm`` is the least radius its
    cables sweep round at every corner (the largest least bend radius among them).
    ``alternatives`` gives the link's length from every serving space that reaches it, by
    name. ``assumed`` is true when the route relies on
    a ceiling assumption no one has confirmed."""

    outlet: str
    served_from: str
    cables: int
    points: tuple[tuple[int, int, int], ...]
    via: tuple[str, ...]
    horizontal_mm: int
    vertical_mm: int
    sag_mm: int
    slack_mm: int
    alternatives: Mapping[str, int]
    assumed: bool
    radius_mm: int = 0

    @property
    def length_mm(self) -> int:
        return self.horizontal_mm + self.vertical_mm + self.sag_mm + self.slack_mm

    @property
    def length_m(self) -> float:
        return round(self.length_mm / 1000, 3)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the horizontal routes: its ``kind`` (``no-route``,
    ``link-length``, ``hook-capacity``, ``hook-load``, ``lighting-clearance``, ``rated-wall``), a
    ``message`` and what it concerns (``refs``: outlets, runs, zones, walls)."""


@dataclass(frozen=True, slots=True)
class Horizontal:
    """The result of ``route``: the J-hook runs laid out (the designer's, then the branches
    the engine added), each outlet's link, the problems found, every assumption relied on and
    a stamp of all of it."""

    runs: tuple[PlacedRun, ...]
    links: tuple[HorizontalLink, ...]
    problems: tuple[Problem, ...]
    assumptions: tuple[Assumption, ...]
    stamp: str
    zones: tuple[CeilingZone, ...] = ()

    def link(self, outlet: str) -> HorizontalLink:
        """The link of outlet ``outlet``."""
        return next(lk for lk in self.links if lk.outlet == outlet)

    def run(self, name: str) -> PlacedRun:
        """The J-hook run ``name``."""
        return next(r for r in self.runs if r.name == name)

    def text(self) -> str:
        """The result as prose: each link, each run, the problems and the assumptions."""
        out = []
        for lk in self.links:
            out.append(f"{lk.outlet}: {lk.cables} cable(s) from {lk.served_from}, "
                       f"{lk.length_m:g} m ({lk.horizontal_mm / 1000:g} m across, "
                       f"{lk.vertical_mm / 1000:g} m up and down, {lk.sag_mm / 1000:g} m sag, "
                       f"{lk.slack_mm / 1000:g} m slack) via {', '.join(lk.via) or 'ceiling'}"
                       + ("; assumed pathway." if lk.assumed else "."))  # fmt: skip
        for r in self.runs:
            out.append(f"{r.name}: {r.length_mm / 1000:g} m, {len(r.hooks)} hooks, "
                       f"{r.cables} of {r.capacity} cables"
                       + (f", {r.detour_mm / 1000:g} m round obstructions" if r.detour_mm
                          else "") + ".")  # fmt: skip
        out += [str(p) for p in self.problems]
        out += ["Assumes " + a.text() + "." for a in self.assumptions]
        return "\n".join(out)


# --- the grid ----------------------------------------------------------------------------------


def _box(k: Keepout) -> tuple[float, float, float, float]:
    xs = [p[0] for p in k.outline]
    ys = [p[1] for p in k.outline]
    return min(xs), min(ys), max(xs), max(ys)


def _near_box(a: Node, b: Node, box, d: float) -> bool:
    """Whether segment ``a``-``b`` (axis-aligned or not) passes within ``d`` of ``box``."""
    x0, y0, x1, y1 = box[0] - d, box[1] - d, box[2] + d, box[3] + d
    n = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / 50))
    for k in range(n + 1):
        x = a[0] + (b[0] - a[0]) * k / n
        y = a[1] + (b[1] - a[1]) * k / n
        if x0 < x < x1 and y0 < y < y1:
            return True
    return False


@dataclass
class _Edge:
    a: Node
    b: Node
    length: int
    kind: str  # "open", "tray", "jhook"
    name: str = ""
    z: int = 0
    lights: int = 0


class _Grid:
    def __init__(self, layout: Layout, zones: Sequence[CeilingZone], spaces: Sequence[Space],
                 points: Iterable[Point]):  # fmt: skip
        self.layout = layout
        self.zones = sorted(zones, key=lambda z: z.name)
        self.spaces = spaces
        rules = rule_rows()
        hard = set(rules["keepout"]["keepout_kinds"])
        self.clear_mm = _length(rules["lighting-clearance"], "clearance")
        self.hard = sorted((_box(k), k.name) for k in layout.floor.keepouts if k.kind in hard
                           and self._blocks(k))  # fmt: skip
        self.lights = sorted((_box(k), k.name) for k in layout.floor.keepouts
                             if k.kind in rules["lighting-clearance"]["keepout_kinds"])  # fmt: skip
        xs: set[int] = set()
        ys: set[int] = set()
        for z in self.zones:
            pitch = round(z.number("grid-pitch"))
            zx = [p[0] for p in z.outline]
            zy = [p[1] for p in z.outline]
            x0, y0 = round(min(zx)), round(min(zy))
            xs.update(range(x0, round(max(zx)) + 1, pitch))
            ys.update(range(y0, round(max(zy)) + 1, pitch))
        for box, _ in self.hard + self.lights:
            c = round(self.clear_mm) + 1
            xs.update((round(box[0]) - c, round(box[2]) + c))
            ys.update((round(box[1]) - c, round(box[3]) + c))
        for x, y in points:
            xs.add(round(x))
            ys.add(round(y))
        self.xs = sorted(xs)
        self.ys = sorted(ys)
        self.adj: dict[Node, list[_Edge]] = {}
        self.supports: dict[tuple[Node, Node], _Edge] = {}
        self._open: dict[tuple[Node, bool], list[_Edge]] = {}

    def _blocks(self, k: Keepout) -> bool:
        """Whether keep-out ``k`` reaches the height the cables run at in some zone."""
        if k.kind in ("column", "shaft"):
            return True
        if k.z_max_mm is None:
            return False  # up to the ceiling: below the cables
        return any(k.z_min_mm <= z.cable_z_mm() <= k.z_max_mm for z in self.zones) or not self.zones

    def zone_at(self, x: float, y: float) -> CeilingZone | None:
        return next((z for z in self.zones if z.holds(x, y)), None)

    def _open_ok(self, a: Node, b: Node, hard_lid: bool) -> bool:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        z = self.zone_at(mx, my)
        if z is None:
            if not any(s.holds((mx, my, mx, my)) for s in self.spaces):
                return False
        elif z.assumption("access").value == "hard-lid" and not hard_lid:
            return False
        return not any(_near_box(a, b, box, 0.5) for box, _ in self.hard)

    def lights_near(self, a: Node, b: Node) -> list[str]:
        return [name for box, name in self.lights if _near_box(a, b, box, self.clear_mm)]

    def open_edges(self, node: Node, hard_lid: bool = False) -> list[_Edge]:
        """The open-ceiling edges from ``node`` to its grid neighbors (cached: they don't
        change as supports are added)."""
        key = (node, hard_lid)
        if key not in self._open:
            self._open[key] = list(self._open_edges(node, hard_lid))
        return self._open[key]

    def _open_edges(self, node: Node, hard_lid: bool) -> Iterable[_Edge]:
        x, y = node
        i = _index(self.xs, x)
        j = _index(self.ys, y)
        if i is None or j is None:
            return
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ii, jj = i + di, j + dj
            if 0 <= ii < len(self.xs) and 0 <= jj < len(self.ys):
                other = (self.xs[ii], self.ys[jj])
                if self._open_ok(node, other, hard_lid):
                    length = abs(other[0] - x) + abs(other[1] - y)
                    z = self.zone_at((x + other[0]) / 2, (y + other[1]) / 2)
                    yield _Edge(node, other, length, "open", z.name if z else "",
                                lights=len(self.lights_near(node, other)))  # fmt: skip

    def add_support(self, pts: Sequence[Node], kind: str, name: str, z: int) -> None:
        """A tray or J-hook run along ``pts``, split at every grid line it crosses."""
        for a, b in itertools.pairwise(pts):
            cuts = [a, b]
            if a[0] == b[0]:
                cuts += [(a[0], y) for y in self.ys if min(a[1], b[1]) < y < max(a[1], b[1])]
            elif a[1] == b[1]:
                cuts += [(x, a[1]) for x in self.xs if min(a[0], b[0]) < x < max(a[0], b[0])]
            cuts.sort(key=lambda p: math.hypot(p[0] - a[0], p[1] - a[1]))
            for p, q in itertools.pairwise(cuts):
                key = (min(p, q), max(p, q))
                if key in self.supports:
                    continue
                e = _Edge(key[0], key[1], round(math.hypot(q[0] - p[0], q[1] - p[1])), kind,
                          name, z)  # fmt: skip
                self.supports[key] = e
                self.adj.setdefault(key[0], []).append(e)
                self.adj.setdefault(key[1], []).append(e)


def _index(values: list[int], v: int) -> int | None:
    import bisect

    i = bisect.bisect_left(values, v)
    return i if i < len(values) and values[i] == v else None


def _other(e: _Edge, n: Node) -> Node:
    return e.b if e.a == n else e.a


# --- laying out a J-hook run -------------------------------------------------------------------


def _lay(grid: _Grid, run: HookRun) -> tuple[list[Node], list[str]]:
    """The cheapest way on the open grid from ``run.start`` to ``run.end``: length, plus the
    zone's turn cost for each turn, plus its light penalty for each stretch too near a light;
    ties by length, then turns, then the nodes. Returns the corner points and the lights it
    could not keep clear of."""
    a = (round(run.start[0]), round(run.start[1]))
    b = (round(run.end[0]), round(run.end[1]))
    z = grid.zone_at(*a) or grid.zone_at(*b)
    turn = round(z.number("turn-cost")) if z else 0
    light = round(z.number("light-penalty")) if z else 0

    def expand(state, label):
        node, way = state
        cost, length, turns = label
        for e in sorted(grid.open_edges(node), key=lambda e: _other(e, node)):
            o = _other(e, node)
            step = (_sign(o[0] - node[0]), _sign(o[1] - node[1]))
            if step == (-way[0], -way[1]) and way != (0, 0):
                continue
            t = turns + (way not in ((0, 0), step))
            c = cost + e.length + (turn if way not in ((0, 0), step) else 0) + light * e.lights
            yield (o, step), (c, length + e.length, t), None

    # ties by length, then turns, then the node and the way it came in
    found = core.search([((a, (0, 0)), (0, 0, 0))], expand, goal=lambda s: s[0] == b,
                        key=lambda s, label: (label, s))  # fmt: skip
    if found.state is None:
        raise RoutingError(f"J-hook run {run.name} finds no way from {a} to {b} through the "
                           "ceiling zones clear of keep-outs.")  # fmt: skip
    path = [s[0] for s in found.path()]
    lights = sorted({n for p, q in itertools.pairwise(path) for n in grid.lights_near(p, q)})
    return _corners(path), lights


def _sign(v: int) -> int:
    return (v > 0) - (v < 0)


def _corners(path: Sequence[Node]) -> list[Node]:
    out = [path[0]]
    for p, q, r in zip(path, path[1:], path[2:], strict=False):
        if (_sign(q[0] - p[0]), _sign(q[1] - p[1])) != (_sign(r[0] - q[0]), _sign(r[1] - q[1])):
            out.append(q)
    if len(path) > 1:
        out.append(path[-1])
    return out


def _spacing_mm(product: str) -> int:
    from ..pathways.drops import rules as drop_rules

    limit = drop_rules("tia-569").max_support_m * 1000
    p = _product(product)
    spacing = (p.spacing_m or p.span_m) * 1000
    return math.floor(min(limit, spacing))


def _product(name: str):
    from ..pathways.components import product

    return product(name)


def _hooks(name: str, pts: Sequence[Node], z: int, spacing: int) -> tuple[Hook, ...]:
    """A hook at each end and each turn, and enough between to keep each span within
    ``spacing``, evenly spread."""
    spots: list[tuple[int, int, str]] = []
    for k, (p, q) in enumerate(itertools.pairwise(pts)):
        if k == 0:
            spots.append((p[0], p[1], "end"))
        length = math.hypot(q[0] - p[0], q[1] - p[1])
        n = max(1, math.ceil(length / spacing))
        for s in range(1, n):
            spots.append((round(p[0] + (q[0] - p[0]) * s / n),
                          round(p[1] + (q[1] - p[1]) * s / n), "span"))  # fmt: skip
        last = k == len(pts) - 2
        spots.append((q[0], q[1], "end" if last else "turn"))
    return tuple(Hook(name, n, x, y, z, why) for n, (x, y, why) in enumerate(spots, 1))


def _length_of(pts: Sequence[Node]) -> int:
    return round(sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in itertools.pairwise(pts)))


# --- routing the links -------------------------------------------------------------------------


def _serving(layout: Layout) -> list[Space]:
    from ..cabling.horizontal import SERVING_KINDS

    return sorted((s for s in layout.spaces if s.kind in SERVING_KINDS), key=lambda s: s.name)


def _room_end(layout: Layout, space: Space, outlet) -> tuple[int, int, int]:
    """Where a link ends in its room: the top of the rack its first jack's panel is in, else
    the middle of the room at its ceiling."""
    from ..identifiers import IdentifierError
    from ..identifiers import Port as PortId
    from ..spaces.rack_views import frame

    link = next((j.link for j in outlet.jacks if j.link), "")
    try:
        tile = PortId.parse(link).panel.rack.tile if link else ""
    except IdentifierError:
        tile = ""
    for p in layout.racks if tile else ():
        x0, y0, x1, y1 = p.box_mm
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        if tile in (layout.location(p), p.rack.name) and space.holds((x, y, x, y)):
            return round(x), round(y), round(frame(p.rack.rack_type).height_mm)
    xs = [p[0] for p in space.outline]
    ys = [p[1] for p in space.outline]
    ceiling = space.ceiling_mm if space.ceiling_mm is not None else layout.floor.ceiling_mm
    return round((min(xs) + max(xs)) / 2), round((min(ys) + max(ys)) / 2), round(ceiling)


def _dijkstra(grid: _Grid, source: Node, open_factor: dict, light: dict, hard_lid: bool):
    """Cheapest ways from ``source`` over supports (at their length) and open ceiling (at its
    zone's factor times length, plus its light penalty); ties by length, then node."""

    def expand(node, label):
        cost, length = label
        edges = list(grid.adj.get(node, ())) + list(grid.open_edges(node, hard_lid))
        for e in sorted(edges, key=lambda e: (_other(e, node), e.kind, e.name)):
            o = _other(e, node)
            if e.kind == "open":  # an open edge's name is its zone's
                f = open_factor.get(e.name, 1.0)
                c = cost + round(e.length * f) + light.get(e.name, 0) * e.lights
            else:
                c = cost + e.length
            yield o, (c, length + e.length), e

    # every node reachable, cheapest first; ties by length, then the node
    found = core.search([(source, (0, 0))], expand, key=lambda n, label: (label, n))
    best = found.labels
    prev: dict[Node, tuple[Node, _Edge]] = dict(found.came)
    return best, prev


def _path(prev, source: Node, target: Node) -> list[tuple[Node, _Edge]]:
    out = []
    n = target
    while n != source:
        p, e = prev[n]
        out.append((p, e))
        n = p
    out.reverse()
    return out


def route(layout: Layout, zones: Sequence[CeilingZone], runs: Sequence[HookRun] = (), *,
          rules: str = "commercial") -> Horizontal:  # fmt: skip
    """Lay out the J-hook runs and route every outlet's cables from its room.

    Parameters
    ----------
    layout
        The floor: its spaces, tray pathways, keep-outs and ``outlets``.
    zones
        The ceiling zones and what each assumes.
    runs
        The J-hook runs the designer gives by their ends.
    rules
        The ``cabling.horizontal.link_rules`` row for slack and the longest link.

    Returns
    -------
    Horizontal
        The runs, links, problems and assumptions, with a stamp.
    """
    from ..cabling.horizontal import link_rules
    from ..pathways.drops import cables_of

    lr = link_rules(rules)
    serving = _serving(layout)
    outlets = sorted(layout.outlets, key=lambda o: o.tag)
    trays = sorted((w for w in layout.pathways if carrier_of(w)[0] != "jhook"
                    and w.kind == "overhead"), key=lambda w: w.name)  # fmt: skip
    points: list[Point] = [(o.x_mm, o.y_mm) for o in outlets]
    for r in runs:
        points += [r.start, r.end]
    for w in trays:
        points += list(w.points)
    ends: dict[tuple[str, str], tuple[int, int, int]] = {}
    for o in outlets:
        for s in serving:
            ends[o.tag, s.name] = _room_end(layout, s, o)
            points.append(ends[o.tag, s.name][:2])
    grid = _Grid(layout, zones, serving, points)
    problems: list[Problem] = []
    for w in trays:
        pts = [(round(x), round(y)) for x, y in w.points]
        grid.add_support(pts, "tray", w.name, round(w.elevation_mm))
    placed: list[PlacedRun] = []
    for r in sorted(runs, key=lambda r: r.name):
        corners, lights = _lay(grid, r)
        z = grid.zone_at(*corners[0])
        zh = z.cable_z_mm() if z else round(layout.floor.ceiling_mm)
        grid.add_support(corners, "jhook", r.name, zh)
        length = _length_of(corners)
        straight = abs(corners[-1][0] - corners[0][0]) + abs(corners[-1][1] - corners[0][1])
        placed.append(PlacedRun(r.name, r.product, tuple(corners), zh,
                                _hooks(r.name, corners, zh, _spacing_mm(r.product)), length,
                                length - straight, False))  # fmt: skip
        if lights:
            problems.append(Problem("lighting-clearance",
                                    f"J-hook run {r.name} passes within the lighting clearance "
                                    f"of {', '.join(lights)}: no clear way.", (r.name, *lights),
                                    severity="warning"))  # fmt: skip
    factor = {z.name: z.number("open-ceiling-factor") for z in grid.zones}
    light = {z.name: round(z.number("light-penalty")) for z in grid.zones}
    searched = {}
    for s in serving:
        sources = {ends[o.tag, s.name][:2] for o in outlets}
        for node in sorted(sources):
            if node not in searched:
                searched[node] = _dijkstra(grid, node, factor, light, False)
    used_zones: set[str] = set()
    links: list[HorizontalLink] = []
    branches: list[PlacedRun] = []
    load: dict[str, list[str]] = {}
    for o in outlets:
        t = (round(o.x_mm), round(o.y_mm))
        lengths = {}
        for s in serving:
            best = searched[ends[o.tag, s.name][:2]][0]
            if t in best:
                lengths[s.name] = best[t]
        if o.served_from:
            choice = o.served_from if o.served_from in lengths else None
        else:
            choice = min(lengths, key=lambda n: (lengths[n], n)) if lengths else None
        if choice is None:
            problems.append(_no_route(grid, layout, o, serving, ends, factor, light))
            continue
        src = ends[o.tag, choice]
        if branches:  # earlier outlets' branches are supports now: search again
            _, prev = _dijkstra(grid, src[:2], factor, light, False)
        else:
            prev = searched[src[:2]][1]
        steps = _path(prev, src[:2], t)
        link, branch, zs = _link(grid, layout, o, choice, src, steps, lr, lengths)
        link = dataclasses.replace(link, radius_mm=_radius_mm(cables_of(layout, [o.tag])))
        used_zones |= zs
        links.append(link)
        for name in link.via:
            load.setdefault(name, []).append(o.tag)
        if branch is not None:
            branches.append(branch)
            load.setdefault(branch.name, []).append(o.tag)
            grid.add_support(branch.points, "jhook", branch.name, branch.z_mm)
        if link.length_m > lr.max_permanent_link_m:
            over = link.length_m - lr.max_permanent_link_m
            near = min(link.alternatives, key=lambda n: (link.alternatives[n], n))
            problems.append(Problem("link-length",
                                    f"Outlet {o.tag}'s link from {choice} is {link.length_m:g} m "
                                    f"by route, {over:.3g} m over the {lr.max_permanent_link_m:g} "
                                    f"m permanent link; the nearest room by route is {near}.",
                                    (o.tag, choice)))  # fmt: skip
    runs_out = []
    for pr in [*placed, *sorted(branches, key=lambda b: b.name)]:
        tags = load.get(pr.name, [])
        lines = cables_of(layout, tags)
        n = sum(ln.count for ln in lines)
        if pr.generated:  # the smallest hook that holds its cables, else the largest
            for size in _BRANCH_HOOKS:
                sized = PlacedRun(pr.name, size, pr.points, pr.z_mm,
                                  _hooks(pr.name, pr.points, pr.z_mm, _spacing_mm(size)),
                                  pr.length_mm, 0, True)  # fmt: skip
                if _capacity(sized, lines, grid) >= n:
                    break
            pr = sized
        cap = _capacity(pr, lines, grid)
        zs = tuple(sorted({z.name for p in pr.points if (z := grid.zone_at(*p))}))
        used_zones |= set(zs)
        runs_out.append(PlacedRun(pr.name, pr.product, pr.points, pr.z_mm, pr.hooks,
                                  pr.length_mm, pr.detour_mm, pr.generated, n, cap, zs,
                                  _radius_mm(lines)))  # fmt: skip
        if cap and n > cap:
            problems.append(Problem("hook-capacity",
                                    f"J-hook run {pr.name} carries {n} cables; its hooks hold "
                                    f"about {cap}: add a parallel run.",
                                    (pr.name,)))  # fmt: skip
        gaps = [math.dist((a.x_mm, a.y_mm), (b.x_mm, b.y_mm)) for a, b
                in itertools.pairwise(pr.hooks)]  # fmt: skip
        slug, gap_m = _product(pr.product).slug, max(gaps, default=0) / 1000
        found = (check_open(slug, lines, gap_m, name=pr.name) if slug in open_supports()
                 else check_hook(_size_in(pr.product), lines, gap_m, name=pr.name))  # fmt: skip
        problems += [Problem(p.kind, p.message, p.refs, p.severity, p.source)
                     for p in found.problems
                     if p.kind in ("hook-load", "load-unknown")]  # fmt: skip
    problems += _rated_walls(layout, links)
    assumed = tuple(z.assumption(slug) for z in grid.zones if z.name in used_zones
                    for slug in sorted(assumption_rows()))  # fmt: skip
    stamp = digest({
        "zones": [[z.name, [list(p) for p in z.outline], sorted(z.values.items())]
                  for z in grid.zones],
        "rows": sorted([k, str(v)] for k, v in _rows_data().items()),
        "runs": [[r.name, list(r.points), [[h.x_mm, h.y_mm] for h in r.hooks], r.cables,
                  r.radius_mm]
                 for r in runs_out],
        "links": [[lk.outlet, lk.served_from, lk.length_mm, list(lk.via)] for lk in links],
        "problems": [[p.kind, p.message] for p in problems],
    })  # fmt: skip
    return Horizontal(tuple(runs_out), tuple(links), tuple(problems), assumed, stamp,
                      tuple(grid.zones))  # fmt: skip


def _rated_walls(layout: Layout, links: Sequence[HorizontalLink]) -> list[Problem]:
    """A problem for each place where cables go through a rated wall with no opening there."""
    from ..pathways.firestop import unsleeved
    from .density_report import _listed

    found: dict[tuple[str, float, tuple[float, float]], list[str]] = {}
    for lk in links:
        for wall, at in unsleeved(layout, [(x, y) for x, y, _ in lk.points]):
            found.setdefault((wall.name, wall.rating_h, at), []).append(lk.outlet)
    return [Problem("rated-wall",
                    f"The cables of outlet{'s' if len(tags) > 1 else ''} {_listed(tags)} go "
                    f"through the {rating:g} h {name} at ({x:g}, {y:g}) with no sleeve or opening "
                    "there.",
                    (name, *tags))
            for (name, rating, (x, y)), tags in found.items()]  # fmt: skip


def _radius_mm(lines) -> int:
    """The least radius a bundle of ``lines`` may sweep round: the largest least bend radius
    among them (``pathways.routing.bend_radius``), a Category 6A cable's when none is known,
    rounded up to the whole millimeter so a drawn sweep is never tighter."""
    from ..cabling.cables import CableLine
    from ..pathways.routing import bend_radius

    found = [r for ln in lines if (r := bend_radius(ln)[0]) is not None]
    return math.ceil(max(found or [bend_radius(CableLine.of("cat6a", 1))[0] or 0.0]))


def _rows_data() -> dict:
    return {s: r[_value_of(r)[0]] for s, r in assumption_rows().items()}


def _capacity(r: PlacedRun, lines, grid: _Grid) -> int:
    """How many of the run's cables (their mix) its hooks hold: the lowest count of the makers on
    file (``pathways.jhooks``), or by area where the zone gives its own ``hook-fill``."""
    z = grid.zone_at(*r.points[0])
    fill = z.number("hook-fill") if z and "hook-fill" in z.values else None
    slug = _product(r.product).slug
    if slug in open_supports():
        return holds_open(slug, lines, fill_pct=fill)
    return holds(_size_in(r.product), lines, fill_pct=fill)


def _size_in(name: str) -> float:
    width_mm = _product(name).width_mm
    return min(sizes_in(), key=lambda s: abs(in_to_mm(s) - width_mm))


def _link(grid: _Grid, layout: Layout, o, room: str, src, steps, lr, lengths):
    """The link of outlet ``o`` along ``steps`` from its room end ``src``, and the branch run
    the engine adds across open ceiling, if any."""
    zone = grid.zone_at(o.x_mm, o.y_mm)
    hook_z = zone.cable_z_mm() if zone else round(layout.floor.ceiling_mm)
    height = o.center_height_mm
    height = hook_z if height is None else height
    pts3: list[tuple[int, int, int]] = []
    via: list[str] = []
    open_pts: list[Node] = []
    horizontal = 0
    vertical = 0
    sag = 0
    zs: set[str] = set()
    z_prev = None
    for node, e in steps:
        z = e.z if e.kind != "open" else hook_z
        if z_prev is None:
            vertical += abs(z - src[2])
            pts3.append((src[0], src[1], src[2]))
        elif z != z_prev:
            vertical += abs(z - z_prev)
        pts3.append((node[0], node[1], z))
        z_prev = z
        horizontal += e.length
        if e.kind in ("jhook", "open"):
            ez = grid.zone_at((e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2)
            pct = ez.number("sag") if ez else 0.0
            sag += e.length * pct / 100
            if ez:
                zs.add(ez.name)
        if e.kind != "open" and e.name not in via:
            via.append(e.name)
        if e.kind == "open":
            if not open_pts or open_pts[-1] != node:
                open_pts.append(node)
            open_pts.append(_other(e, node))
    end = (round(o.x_mm), round(o.y_mm))
    last = z_prev if z_prev is not None else hook_z
    vertical += abs(last - round(height))
    pts3.append((end[0], end[1], last))
    pts3.append((end[0], end[1], round(height)))
    branch = None
    if open_pts:
        corners = _corners(open_pts)
        name = f"branch:{o.tag}"
        product = "generic:jhook-2"
        branch = PlacedRun(name, product, tuple(corners), hook_z,
                           _hooks(name, corners, hook_z, _spacing_mm(product)),
                           _length_of(corners), 0, True)  # fmt: skip
    slack = round((lr.slack_room_m + lr.slack_outlet_m) * 1000)
    assumed = bool(zs) or zone is not None
    cables = sum(1 for j in o.jacks if j.link)
    return (HorizontalLink(o.tag, room, cables, _dedupe(pts3), tuple(via), horizontal, vertical,
                           round(sag), slack, dict(sorted(lengths_m(lengths).items())), assumed),
            branch, zs)  # fmt: skip


def lengths_m(lengths: Mapping[str, tuple[int, int]]) -> dict[str, int]:
    """Each room's routed length across, by name, from the search's (cost, length)."""
    return {k: v[1] for k, v in lengths.items()}


def _dedupe(pts):
    out = []
    for p in pts:
        if not out or out[-1] != p:
            out.append(p)
    return tuple(out)


def _no_route(grid: _Grid, layout: Layout, o, serving, ends, factor, light) -> Problem:
    """Why outlet ``o`` has no route: a hard-lid zone in the way (named, with its access
    assumption), or nothing at all."""
    t = (round(o.x_mm), round(o.y_mm))
    for s in serving:
        if o.served_from and s.name != o.served_from:
            continue
        best, prev = _dijkstra(grid, ends[o.tag, s.name][:2], factor, light, True)
        if t in best:
            src = ends[o.tag, s.name][:2]
            hard = sorted({z.name for _, e in _path(prev, src, t) if e.kind == "open"
                           and (z := grid.zone_at((e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2))
                           and z.assumption("access").value == "hard-lid"})  # fmt: skip
            by_name = {z.name: z for z in grid.zones}
            access = "; ".join(by_name[z].assumption("access").text() for z in hard)
            return Problem("no-route",
                           f"Outlet {o.tag} has no route from {s.name}: the only way crosses "
                           f"hard-lid ceiling ({access}). Add access panels or a pathway.",
                           (o.tag, *hard))  # fmt: skip
    return Problem("no-route", f"Outlet {o.tag} has no route from any room that serves it.",
                   (o.tag,))  # fmt: skip
