"""The rules a route keeps, from ``data/routing_rules.toml``, as filters, costs and checks.

A ``Rules`` is built for one layout and one cable. It judges each edge of the routing graph:

* a **hard** rule takes the edge out of the search (``allows``): a pathway that runs through a
  duct, beam or other keep-out of another trade, a pathway shared with power and no divider
  between them, a plenum for a cable not listed for one;
* a **soft** rule adds to its cost (``extra``): a run closer to a power pathway than the
  separation the layout (or the data) asks for costs its length again, times the rule's
  penalty, so a route takes it only when nothing else is close; a run through a rated barrier
  adds one penetration, the fifth part of the tie order;
* a **check** reports a problem on the route chosen (``check``): too close under a sprinkler or
  a light, a rated barrier crossed with no sleeve, an outside plant cable run too far inside.
  Each problem on an edge also counts as a violation, the first part of the tie order, so a
  route with fewer problems always wins.

Each judgment is a ``Finding`` that names its rule, the element and why, and the rule's
``source``: the narrative (``routing.explain``) lists them. Rated barriers (with the sleeves
set in them), plenums and keep-outs are facts of the ``Layout`` (``layout.barriers``,
``layout.plenums``, ``layout.pathway_items``), read from it unless given here. A cable's
listing belongs to the cable: ``routing.assign`` judges each ``Request`` by its own
(``for_listing``), and ``cable_listing`` here is only the default.

Every rule row names the ``edition`` of what it cites and who checked it (``validated_by``):
``unvalidated()`` lists the rows nobody has checked yet, a count each release reports.

>>> from ictdesign.routing import build, shortest
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("S3")
>>> g = build(f.layout)
>>> rules = f.make_rules()
>>> r = shortest(g, f.a, f.b, rules=rules)
>>> [x.rule for x in rules.pruned(g)]
['keepout']
>>> sorted({e.pathway for e in r.edges})
['East', 'South', 'West']
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import inside
from ..precision import fmt
from ..spaces.floor import Layout
from .graph import Edge, Graph

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .search import Cost, Route


_LENGTH = {"mm": 1.0, "in": 25.4, "ft": 304.8}


def rule_rows() -> dict[str, dict]:
    """The rows of ``data/routing_rules.toml``, by slug.

    >>> rule_rows()["power-separation"]["kind"]
    'soft'
    """
    return data.by_slug("routing_rules", "rule")


def unvalidated() -> list[str]:
    """The slugs of the rule rows no one has validated yet (``validated_by`` empty), in file
    order: the count each release reports.

    >>> "keepout" in unvalidated()
    True
    """
    return [slug for slug, r in rule_rows().items() if not r.get("validated_by")]


def _length(row: dict, quantity: str) -> float:
    return data.required(row, quantity, _LENGTH)


@dataclass(frozen=True, slots=True)
class Barrier:
    """A fire-rated wall or floor in plan: its ``points`` (a line), its ``rating_h`` and the
    ``sleeves`` set in it (points on it), where pathways may pass."""

    name: str
    points: tuple[tuple[float, float], ...]
    rating_h: float = 1.0
    sleeves: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True, slots=True)
class Plenum:
    """A space used for environmental air: its plan ``outline`` and heights."""

    name: str
    outline: tuple[tuple[float, float], ...]
    z_min_mm: float
    z_max_mm: float


@dataclass(frozen=True, slots=True)
class Finding:
    """What a rule did: ``rule`` (its slug), ``action`` (``pruned``, ``penalty``,
    ``penetration`` or ``problem``), the element's ``key``, a ``message`` and the rule's
    ``source``; ``cost_mm`` for a penalty, and for a problem its ``severity`` (``major``:
    counted as a violation, which outranks any length; ``minor``: ``cost_mm`` more cost)."""

    rule: str
    action: str
    key: str
    message: str
    source: str
    cost_mm: int = 0
    severity: str = ""


def _segments(e: Edge):
    pts = e.points
    return list(itertools.pairwise(pts))


def _cross(a, b, c, d) -> tuple[float, float] | None:
    """Where plan segments a-b and c-d cross, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if den == 0:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return a[0] + t * r[0], a[1] + t * r[1]
    return None


def _through(e: Edge, outline, lo: float, hi: float, depth: float) -> bool:
    """Whether edge ``e`` (a carrier ``depth`` deep from its points up) passes through the
    plan ``outline`` between heights ``lo`` and ``hi``."""
    ring = list(zip(outline, (*outline[1:], outline[0]), strict=True))
    for p, q in _segments(e):
        z0, z1 = min(p[2], q[2]), max(p[2], q[2]) + depth
        if z1 <= lo or z0 >= hi:
            continue
        mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        if inside(p[:2], outline) or inside(q[:2], outline) or inside(mid, outline):
            return True
        if any(_cross(p, q, c, d) for c, d in ring):
            return True
    return False


def _box(e: Edge, half: float):
    xs = [p[0] for p in e.points]
    ys = [p[1] for p in e.points]
    return min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half


def _gap(a, b) -> float:
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return math.hypot(dx, dy)


def _strips(points, half: float) -> list[tuple[tuple[float, float], ...]]:
    """The ground each straight of a way covers, ``half`` wide to each side and past its ends."""
    out: list[tuple[tuple[float, float], ...]] = []
    for p, q in itertools.pairwise(points):
        n = math.dist(p[:2], q[:2])
        ux, uy = ((q[0] - p[0]) / n, (q[1] - p[1]) / n) if n else (1.0, 0.0)
        ax, ay, bx, by = ux * half, uy * half, -uy * half, ux * half  # along it, and across
        out.append((
            (p[0] - ax - bx, p[1] - ay - by), (q[0] + ax - bx, q[1] + ay - by),
            (q[0] + ax + bx, q[1] + ay + by), (p[0] - ax + bx, p[1] - ay + by)))  # fmt: skip
    return out


def _apart(a, b) -> float:
    """How far apart two convex outlines are in plan; 0 where they touch or overlap."""
    sides = [[*zip(x, (*x[1:], x[0]), strict=True)] for x in (a, b)]
    if (inside(a[0], b) or inside(b[0], a)
            or any(_cross(*s, *t) for s in sides[0] for t in sides[1])):  # fmt: skip
        return 0.0
    return min(_to_side(p, *t) for x, other in ((a, sides[1]), (b, sides[0]))
               for p in x for t in other)  # fmt: skip


def _to_side(p, a, b) -> float:
    """From point ``p`` to the nearest point of the line from ``a`` to ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    t = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2, 0.0), 1.0) if n2 else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


@dataclass
class Rules:
    """The rules for routing ``cable_listing`` (its NEC listing: ``cmp``, ``cmr``, ``cm``,
    ``ofnp``, ``osp``…, "" when unknown) through ``layout``, with its rated ``barriers`` and
    ``plenums``. ``rows`` are the rule rows, ``data/routing_rules.toml`` by default."""

    layout: Layout
    barriers: tuple[Barrier, ...] = ()
    plenums: tuple[Plenum, ...] = ()
    cable_listing: str = ""
    rows: dict = field(default_factory=rule_rows)
    _seen: dict = field(default_factory=dict, repr=False)
    _ways: dict = field(default_factory=dict, repr=False)  # pathways by name, filled on first use
    _siblings: dict = field(default_factory=dict, repr=False)  # by listing (for_listing)

    def __post_init__(self):
        if not self.barriers:
            self.barriers = _barriers_of(self.layout)
        if not self.plenums:
            self.plenums = tuple(self.layout.plenums)

    def for_listing(self, listing: str) -> Rules:
        """These rules for a cable of ``listing`` (``cmp``, ``osp``…): the same layout,
        barriers, plenums and rows, judged for that cable; made once per listing."""
        if listing == self.cable_listing:
            return self
        if listing not in self._siblings:
            self._siblings[listing] = Rules(self.layout, self.barriers, self.plenums, listing,
                                            self.rows)  # fmt: skip
        return self._siblings[listing]

    def _pathway(self, name: str):
        """The layout's pathway named ``name`` (the first, as a search in order finds it)."""
        if not self._ways:
            for w in reversed(self.layout.pathways):  # so the first of a name wins
                self._ways[w.name] = w
        return self._ways.get(name)

    def judge(self, e: Edge) -> tuple[Finding, ...]:
        """What every rule makes of edge ``e``, in rule order."""
        k = (e.key, e.a, e.b)
        if k not in self._seen:
            self._seen[k] = tuple(self._judge(e))
        return self._seen[k]

    def allows(self, e: Edge) -> bool:
        """Whether a route may take edge ``e``: no hard rule takes it out."""
        return not any(f.action == "pruned" for f in self.judge(e))

    def extra(self, e: Edge) -> Cost:
        """What the soft rules add to edge ``e``'s cost."""
        from .search import Cost

        found = self.judge(e)
        pen = sum(f.cost_mm for f in found if f.action == "penalty")
        pen += sum(f.cost_mm for f in found if f.action == "problem" and f.severity == "minor")
        cuts = sum(1 for f in found if f.action == "penetration")
        bad = sum(1 for f in found if f.action == "problem" and f.severity != "minor")
        return Cost(violations=bad, cost_mm=pen, penetrations=cuts)

    def pruned(self, graph: Graph) -> list[Finding]:
        """Every edge of ``graph`` a hard rule takes out, in edge order."""
        return [f for e in graph.edges for f in self.judge(e) if f.action == "pruned"]

    def check(self, route: Route) -> list[Finding]:
        """The problems on ``route``: its edges' checks, then the route's own."""
        out = [f for e in route.edges for f in self.judge(e) if f.action == "problem"]
        row = self.rows["entrance-length"]
        if self.cable_listing in row["listings"]:
            limit = _length(row, "length")
            lead_mm, tag = self._from_entrance(route)
            length_mm = route.length_mm + lead_mm
            if length_mm > limit:
                far = fmt(lead_mm / 1000, "length_m", places=1)
                lead = f" ({far} of it from {tag}'s point of entrance to the cabinet)"
                lead = lead if tag else ""
                out.append(Finding("entrance-length", "problem", route.a,
                                   "An unlisted outside plant cable runs "
                                   f"{fmt(length_mm / 1000, 'length_m', places=1)} inside{lead}; "
                                   f"it may run {fmt(limit / 1000, 'length_m')} from its "
                                   "entrance, so it needs a listed cable or a transition there.",
                                   row["source"], severity=_severity(row)))  # fmt: skip
        return out

    def _from_entrance(self, route: Route) -> tuple[float, str]:
        """The shortest way from a point of entrance to the nearer end of ``route``: along an
        entrance conduit (``spaces.entrance``) and straight on to the cabinet, in mm, and the
        conduit's tag. 0 and "" in a layout with no entrance conduit."""
        from ..spaces.entrance import EntranceConduit

        points = route.points()
        ways = [
            (sum(math.dist(a, b) for a, b in itertools.pairwise(c.points))
             + math.dist(c.points[-1], end[:2]), c.tag)
            for c in self.layout.entrance
            if isinstance(c, EntranceConduit) and not c.spare
            for end in (points[0], points[-1])
        ]  # fmt: skip
        return min(ways, default=(0.0, ""))

    def _judge(self, e: Edge):
        w = self._pathway(e.pathway)
        depth = w.depth_mm if w is not None else 0.0
        half = w.width_mm / 2 if w is not None else 0.0
        keepouts = self.layout.floor.keepouts
        hard = self.rows["keepout"]
        for k in keepouts:
            if k.kind not in hard["keepout_kinds"] or e.kind not in ("run", "fitting"):
                continue
            top = k.z_max_mm if k.z_max_mm is not None else self.layout.floor.ceiling_mm
            if _through(e, k.outline, k.z_min_mm, top, depth):
                yield Finding("keepout", "pruned", e.key,
                              f"{e.key} runs through the {k.kind} {k.name}.",
                              hard["source"])  # fmt: skip
        for slug in ("sprinkler-clearance", "lighting-clearance"):
            row = self.rows[slug]
            clear = _length(row, "clearance")
            for k in keepouts:
                if k.kind not in row["keepout_kinds"] or e.kind not in ("run", "fitting"):
                    continue
                if _through(e, k.outline, k.z_min_mm - clear, k.z_min_mm + 1, depth):
                    yield Finding(slug, "problem", e.key,
                                  f"{e.key} is within {clear:g} mm below the {k.kind} {k.name}; "
                                  f"keep {clear:g} mm clear.", row["source"],
                                  *_weight(row))  # fmt: skip
        if w is not None and w.service == "shared" and not w.divider:
            row = self.rows["shared-with-power"]
            yield Finding("shared-with-power", "pruned", e.key,
                          f"{w.name} carries power with no divider.", row["source"])  # fmt: skip
        row = self.rows["power-separation"]
        sep = self.layout.power_separation_mm or _length(row, "separation")
        if e.kind == "run" and w is not None and w.service != "power":
            for p in self.layout.pathways:
                if p.service != "power":
                    continue
                plan = min(_gap(_box(e, half), b) for b in p.boxes())
                if plan < sep:  # the boxes may be closer than the trays, which may run at an angle
                    plan = min(_apart(a, b) for a in _strips(e.points, half)
                               for b in _strips(p.points, p.width_mm / 2))  # fmt: skip
                z = e.points[0][2]
                lo, hi = sorted(((z, depth), (p.elevation_mm, p.depth_mm)))
                vertical = max(hi[0] - (lo[0] + lo[1]), 0.0)
                gap = max(plan, vertical)
                if gap < sep:
                    pen = round(e.length_mm * row["penalty"])
                    yield Finding("power-separation", "penalty", e.key,
                                  f"{e.key} runs {fmt(gap, 'length_mm', places=0)} from "
                                  f"{p.name}, closer than "
                                  f"{sep:g} mm: its {e.length_mm} mm costs {pen} mm more.",
                                  row["source"], pen)  # fmt: skip
                    break
        row = self.rows["firestop"]
        for b in self.barriers:
            for p, q in _segments(e):
                for c, d in zip(b.points, b.points[1:], strict=False):
                    at = _cross(p, q, c, d)
                    if at is None:
                        continue
                    yield Finding("firestop", "penetration", e.key,
                                  f"{e.key} passes through {b.name} ({b.rating_h:g} h).",
                                  row["source"])  # fmt: skip
                    if not any(math.dist(at, s) <= half + 1 for s in b.sleeves):
                        yield Finding("firestop", "problem", e.key,
                                      f"{e.key} passes through {b.name} ({b.rating_h:g} h) "
                                      f"at ({at[0]:.0f}, {at[1]:.0f}) with no sleeve: add a "
                                      "sleeve or a listed firestop system there.",
                                      row["source"], *_weight(row))  # fmt: skip
        row = self.rows["plenum-listing"]
        if self.cable_listing not in row["listings"]:
            for pl in self.plenums:
                if _through(e, pl.outline, pl.z_min_mm, pl.z_max_mm, depth):
                    what = self.cable_listing.upper() or "a cable with no listing given"
                    yield Finding("plenum-listing", "pruned", e.key,
                                  f"{e.key} is in the plenum {pl.name}, and {what} is not "
                                  "listed for plenum use.", row["source"])  # fmt: skip


SEVERITIES: tuple[str, ...] = ("major", "minor")
"""How much a check row's problem weighs (its ``severity``): ``major`` problems count as
violations, which outrank any length; ``minor`` ones cost the row's ``penalty_mm``."""


def _severity(row: dict) -> str:
    sev = row.get("severity", "major")
    if sev not in SEVERITIES:
        raise ICTDesignError(f"Rule {row['slug']} has severity {sev!r}, not one of {SEVERITIES}.")
    return sev


def _weight(row: dict) -> tuple[int, str]:
    """A problem's ``cost_mm`` and ``severity`` under check ``row``."""
    sev = _severity(row)
    return (int(row.get("penalty_mm", 0)) if sev == "minor" else 0), sev


def _barriers_of(layout: Layout) -> tuple[Barrier, ...]:
    """The layout's rated walls (``layout.barriers``, ``pathways.firestop.RatedBarrier``) as
    ``Barrier``s, each with the wall sleeves of ``layout.pathway_items`` that lie on it."""
    out = []
    for b in getattr(layout, "barriers", ()):
        if getattr(b, "kind", "wall") != "wall":
            continue
        sleeves = []
        for s in getattr(layout, "pathway_items", ()):
            if getattr(s, "barrier", None) != "wall" or not hasattr(s, "x_mm"):
                continue
            at = (s.x_mm, s.y_mm)
            reach = max(getattr(s, "diameter_mm", 0.0), getattr(s, "width_mm", 0.0)) / 2 + 1
            if any(_on_segment(at, c, d, reach) for c, d in itertools.pairwise(b.points)):
                sleeves.append(at)
        out.append(Barrier(b.name, tuple(b.points), b.rating_h, tuple(sleeves)))
    return tuple(out)


def _on_segment(p, a, b, reach: float) -> bool:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    t = 0.0 if not n2 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy)) <= reach


__all__ = ["SEVERITIES", "Barrier", "Finding", "Plenum", "Rules", "rule_rows", "unvalidated"]
