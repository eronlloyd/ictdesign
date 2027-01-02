"""Drawings of tray branches (``routing.branches``): how the cables of one start point spread
out across the trays, each cable type its own flow, with the tray's cross-section where each
branch begins.

* ``branch_plan`` draws the flows over the floor plan, along the trays they take. A tray's
  width stands for its fill limit, so a ribbon that covers half of it is at half the limit and
  the bare tray beside it is the room left. Where trays meet, the fitting is drawn as the one
  piece it is: a cross, tee or bend with each opening as wide as the tray that joins it. Each
  branch point is cut and numbered, and its
  cross-section is laid over the plan in the nearest clear place.
* ``branch_diagram`` unrolls the same flows by distance from the start, as a Sankey diagram:
  each branch a channel as tall as its tray's fill limit with the cables lying in it, the
  drops to racks leaving from the top and the branches from the bottom, and the
  cross-sections in a row below.
* ``branch_section`` is one cross-section on its own.
* ``tray_node_plan`` numbers the tray nodes that ``routing.tray_study`` gives routes by.

Where trays are stacked, a cross-section shows every tray tier, one over another.

The cross-sections are to scale, one scale to a drawing. They show how many cables of each
flow there are and how deep they stack, packed flow by flow from the left; which side each
cable lies on is ``routing.dressing``'s work. A conduit is drawn as a closed box as wide.
"""

import dataclasses
import itertools
import math
from collections.abc import Iterable, Mapping

from ..draw import Circle, Drawing, Line, Polygon, Rect, Style, Text
from ..draw._clear import Box, Texts, hits, leader, obstacles, spot
from ..draw.chart import nice_ticks
from ..draw.text import text_width, truncate
from ..pathways.components import Component, components, fitting_outline, runs
from ..precision import EPS, at_least, close, fmt
from ..spaces.floor import Layout
from ..spaces.floor_plan import floor_plan
from ..spaces.keys import rack_name
from .branches import Branch, Branches, Step, TrayTier, _key
from .graph import Node, RoutingError

FLOW_COLORS = ("#257de0", "#ee7fac", "#00b894", "#6a4ce2", "#8d6e63", "#0b7285", "#94b447")
"""The flows' colors, the largest first; past seven, the rest share one gray. They keep clear
of the greens, ambers and reds of ``STATUS_COLORS``."""
STATUS_COLORS = {"ok": "#2b8a3e", "dense": "#b35900", "over": "#c92a2a"}
_FALL = "#1864ab"
_REST, _OTHERS = "#6c757d", "#c3c9cf"
_INK, _MUTED, _TRAY = "#212529", "#5c636a", "#868e96"
_WORDS = {"ok": "Fill under the target", "dense": "Fill over the target, under the limit",
          "over": "Fill OVER the limit"}  # fmt: skip
MAX_CIRCLES = 600
"""The most cables a cross-section draws one by one; past it each flow is a solid block of
the same width and depth."""


def _colors(tree: Branches, only) -> dict[str, str]:
    if only is not None:
        only = (only,) if isinstance(only, str) else tuple(only)
        for f in only:
            if f not in tree.flows:
                raise RoutingError(f"There is no flow “{f}”; there are {', '.join(tree.flows)}.")
    out = {}
    for n, f in enumerate(tree.flows):
        color = FLOW_COLORS[n] if n < len(FLOW_COLORS) else _REST
        out[f] = color if only is None or f in only else _OTHERS
    return out


def _slug(flow: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in flow.lower()).strip("-")


def _gripped(tree: Branches) -> bool:
    """Whether a pulling grip lowers the limit of any gauge drawn."""
    return any(s.fullest.limit_pct < round(s.limit_pct, 2)
               for s in (b.steps[0] for b in tree.branches))  # fmt: skip


def _name(b: Branch) -> str:
    return f"{b.pathway}, {b.heading}" if b.heading else b.pathway


def _tier_layer(tree: Branches, parent: str, tier: int) -> str:
    """The layer of what belongs to one tray tier: a sublayer of ``parent`` of its own where
    trays are stacked, so a tier's flows and sections can be shown without the others."""
    stacked = any(b.tiers > 1 for b in tree.branches)
    return f"branches/{parent}/tray tier {tier}" if stacked else f"branches/{parent}"


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def _styles(d: Drawing, u: float) -> None:
    d.styles.update({
        "branch-tray": Style(fill="#f8f9fa", stroke=_TRAY, width=u * 0.08, layer="branches/trays"),
        "branch-cut": Style(stroke=_INK, width=u * 0.14, layer="branches/cuts"),
        "branch-leader": Style(stroke=_INK, width=u * 0.07, layer="branches/cuts"),
        "branch-bubble": Style(fill=_INK, layer="branches/cuts"),
        "branch-number": Style(color="#ffffff", layer="branches/cuts"),
        "branch-card": Style(fill="#ffffff", stroke=_INK, width=u * 0.07,
                             layer="branches/sections"),
        "branch-section": Style(stroke=_INK, width=u * 0.14, layer="branches/sections"),
        "branch-text": Style(color=_INK, layer="branches/sections"),
        "branch-note": Style(color=_MUTED, layer="branches/sections"),
        "branch-label": Style(color=_INK, halo="#ffffff", layer="branches/labels"),
        "branch-fall": Style(color=_FALL, halo="#ffffff", layer="branches/labels"),
        "branch-key": Style(color=_INK, layer="branches/key"),
    })  # fmt: skip


# --- cross-sections ------------------------------------------------------------------------------


def _packed(
    step_lines, width_mm: float, least_mm: float = 0.0
) -> tuple[float, list[tuple[int, int, float]]]:
    """The least depth the groups (count, od) lie in side by side across ``width_mm``, and
    for each its columns, its cables to a column and its diameter. A few small cables are
    heaped ``least_mm`` deep, so they show, and not spread one deep."""
    h = max(least_mm, *(od for _, od in step_lines))
    while True:
        out = []
        for n, od in step_lines:
            per = max(1, math.floor(h / od + EPS))
            out.append((-(-n // per), per, od))
        if sum(c * od for c, _, od in out) <= width_mm or h > 40 * width_mm:
            deep = [min(n, per) * od
                    for (n, od), (_, per, _) in zip(step_lines, out, strict=True)]  # fmt: skip
            return max(deep), out
        h += 1.0


def _groups(
    tree: Branches, b: Branch, colors, s: Step | TrayTier
) -> list[tuple[str, str, int, float, float]]:
    """What lies in ``s``, where ``b`` starts or one tray tier of it, left to right: (label,
    color, cables, mean diameter, fill)."""
    out = [(x.flow, colors[x.flow], x.count, math.sqrt(4 * x.area_mm2 / x.count / math.pi),
            x.fill_pct) for x in s.shares]  # fmt: skip
    if s.others:
        x = b.steps[0].shares[0]
        per = x.area_mm2 / x.fill_pct if x.fill_pct else 0.0
        if isinstance(s, TrayTier):
            tiers = b.steps[0].tiers
            per *= (_area_mm2(b, s) / sum(_area_mm2(b, v) for v in tiers)
                    if any(v.size_mm for v in tiers) else 1 / b.tiers)  # fmt: skip
        area = per * s.other_pct or b.width_mm
        od = math.sqrt(4 * area / s.others / math.pi)
        out.append(
            (
                "Other cables" if len(tree.starts) != 1 else "Not from the start",
                _OTHERS,
                s.others,
                od,
                s.other_pct,
            )
        )
    return out


def _size_mm(b: Branch, v: TrayTier) -> tuple[float, float]:
    """The width and depth of one tray tier."""
    return v.size_mm or (b.width_mm, b.depth_mm)


def _area_mm2(b: Branch, v: TrayTier) -> float:
    return math.prod(_size_mm(b, v))


class _Cards:
    """The cross-section cards of one drawing: every size a multiple of the text ``u`` and
    every tray at one scale, so they can be measured before they are placed."""

    def __init__(self, tree: Branches, colors, u: float, max_circles: int):
        self.tree, self.colors, self.u, self.cap = tree, colors, u, max_circles
        self.pad = 0.9 * u
        rows = [f"{f}  {b.count:,} · 00.0%" for b in tree.branches for f in tree.flows]
        subs = [self._where(b) for b in tree.branches]
        self.w = max(19.0 * u, max(text_width(r, u) for r in rows) + 3.6 * u,
                     max(text_width(t, 0.9 * u) for t in subs) + 4.4 * u)  # fmt: skip
        self.scale = (self.w - 2 * self.pad) / max(
            _size_mm(b, v)[0] for b in tree.branches for v in b.steps[0].tiers)  # fmt: skip
        self.groups = {b.number: _groups(tree, b, colors, b.steps[0]) for b in tree.branches}
        self.packs: dict[
            int, list[tuple]
        ] = {}  # each branch's tray tiers, the lowest first: (groups, depth, columns)
        for b in tree.branches:
            self.packs[b.number] = []
            for v in b.steps[0].tiers:
                got = _groups(tree, b, colors, v)
                lying = [(n, od) for _, _, n, od, _ in got]
                wide, deep = _size_mm(b, v)
                pack = _packed(lying, wide, deep / 5) if lying else (0.0, [])
                self.packs[b.number].append((got, *pack))

    def _where(self, b: Branch) -> str:
        stack = f"{b.tiers} × " if b.tiers > 1 else ""
        return (f"{stack}{b.width_mm:.0f} × {b.depth_mm:.0f} mm, {b.start_mm / 1000:.1f} m "
                f"from {self.tree.datum}")  # fmt: skip

    def _tray_h(self, b: Branch, tier: int) -> float:
        deep = _size_mm(b, b.steps[0].tiers[tier - 1])[1]
        return max(deep, self.packs[b.number][tier - 1][1]) * self.scale

    def height(self, b: Branch) -> float:
        lines = len(self.groups[b.number]) + (b.densest is not b.steps[0])
        trays = sum(self._tray_h(b, v) + 5.1 * self.u for v in range(1, b.tiers + 1))
        return self.pad * 2 + self.u * (3.2 + 1.45 * lines) + trays

    def draw(self, d: Drawing, b: Branch, x: float, y: float) -> None:
        """The card of branch ``b``, its top left corner at (x, y): every tray tier, the
        highest first, with how full it is, then the cables by flow."""
        u, s = self.u, b.steps[0]
        groups = self.groups[b.number]
        x0, x1 = x + self.pad, x + self.w - self.pad
        d.add(Rect(x, y, self.w, self.height(b), rx=u * 0.4, style="branch-card"))
        cy = y + self.pad + 0.9 * u
        _bubble(d, x0 + 0.95 * u, cy, u, b.number, "branch-text")
        room = x1 - x0 - 2.4 * u
        d.add(Text(x0 + 2.4 * u, cy - 0.35 * u, truncate(_name(b), 1.15 * u, room), 1.15 * u,
                   anchor="start", style="branch-text"))  # fmt: skip
        d.add(Text(x0 + 2.4 * u, cy + 0.95 * u, truncate(self._where(b), 0.9 * u, room), 0.9 * u,
                   anchor="start", style="branch-note"))  # fmt: skip
        at = y + self.pad + 3.2 * u
        floors = {}
        for v in reversed(s.tiers):  # the top tray tier first
            at += self._tray_h(b, v.number)
            floors[v.number] = at
            at += 5.1 * u
        for v in s.tiers:
            self._tray(d, b, v, (x0 + x1) / 2, floors[v.number])
            self._fill(d, b, v, x0, x1, floors[v.number])
        ty = at + 0.4 * u
        for label, color, n, _, fill in groups:
            d.add(Rect(x0, ty - 0.4 * u, 0.8 * u, 0.8 * u, fill=color, layer="branches/sections"))
            tail = f"{n:,}" if b.tiers > 1 else f"{n:,} · {_pct(fill)}"
            space = x1 - x0 - 1.8 * u - text_width(tail, u)
            d.add(Text(x0 + 1.3 * u, ty, truncate(label, u, space), u, anchor="start",
                       style="branch-text"),
                  Text(x1, ty, tail, u, anchor="end", style="branch-text"))  # fmt: skip
            ty += 1.45 * u
        if b.densest is not s:
            v = b.densest.fullest
            at_m = f"{b.densest.start_mm / 1000:.1f} m"
            word = {"ok": "under limit", "dense": "over target", "over": "OVER limit"}[v.status]
            t = f"Fullest: {_pct(v.fill_pct)} at {at_m}, {word}"
            size = min(u, u * (x1 - x0) / text_width(t, u))
            d.add(Text(x0, ty, t, size, color=STATUS_COLORS[v.status], anchor="start",
                       layer="branches/sections"))  # fmt: skip

    def _tray(self, d: Drawing, b: Branch, v: TrayTier, mid: float, base: float) -> None:
        """One tray tier to scale and what lies in it, its floor at ``base``."""
        groups, _, packs = self.packs[b.number][v.number - 1]
        layer = _tier_layer(self.tree, "sections", v.number)
        k = self.scale
        wide, deep = _size_mm(b, v)
        tw = wide * k
        left = mid - tw / 2
        used = sum(c * od for c, _, od in packs)
        gap = max(wide - used, 0.0) / (len(packs) + 1)
        total = sum(n for _, _, n, _, _ in self.groups[b.number])
        at = left + gap * k
        for (label, color, n, od, _), (cols, per, _) in zip(groups, packs, strict=True):
            tip = f"{label}: {n:,} cables"
            if total > self.cap:
                h = n / cols * od
                d.add(Rect(at, base - h * k, cols * od * k, h * k, fill=color,
                           layer=layer, title=tip))  # fmt: skip
            else:
                r = od * k / 2
                for i in range(n):
                    col, row = divmod(i, per)
                    d.add(Circle(at + r + col * od * k, base - r - row * od * k, r * 0.9,
                                 fill=color, layer=layer, title=tip))  # fmt: skip
            at += (cols * od + gap) * k
        h = deep * k
        lines = [(left, base - h, left, base), (left, base, left + tw, base),
                 (left + tw, base, left + tw, base - h)]  # fmt: skip
        if v.depth_mm is None and v.limit_pct:  # a conduit: closed over the top
            lines.append((left, base - h, left + tw, base - h))
        d.add(*(Line(*at, style="branch-section", layer=layer) for at in lines))

    def _fill(self, d: Drawing, b: Branch, v: TrayTier, x0: float, x1: float, y: float) -> None:
        """How full tray tier ``v`` is, under its floor at ``y``: its cables and fill, a bar up
        to the limit with a tick at the target (and a heavy one where a pulled assembly's grip
        lowers the limit), and in words which of them the fill is over or under."""
        u, w, s = self.u, x1 - x0, b.steps[0]
        layer = _tier_layer(self.tree, "sections", v.number)
        color = STATUS_COLORS[v.status]
        lead = f"Tray tier {v.number}: " if b.tiers > 1 else ""
        if v.size_mm:
            wide, deep = (fmt(x, "size_mm", places=0) for x in v.size_mm)
            lead = f"Tray tier {v.number}, {wide} × {deep}: "
        head = f"{lead}{sum(z.count for z in v.shares) + v.others:,} cables"
        d.add(Text(x0, y + 1.1 * u, head, u, anchor="start", style="branch-text", layer=layer),
              Text(x1, y + 1.1 * u, f"{_pct(v.fill_pct)} fill", u, color=color, anchor="end",
                   layer=layer))  # fmt: skip
        y += 2.35 * u
        d.add(Rect(x0, y - 0.3 * u, w, 0.6 * u, fill="#e9ecef", layer=layer))
        if s.limit_pct:
            share = min(v.fill_pct / s.limit_pct, 1.0)
            d.add(Rect(x0, y - 0.3 * u, w * share, 0.6 * u, fill=color, layer=layer))
            if s.target_pct:
                tx = x0 + w * s.target_pct / s.limit_pct
                d.add(Line(tx, y - 0.5 * u, tx, y + 0.5 * u, style="branch-section", layer=layer))
            if _held_back(s, v):
                gx = x0 + w * v.limit_pct / s.limit_pct
                d.add(Rect(gx - 0.12 * u, y - 0.6 * u, 0.24 * u, 1.2 * u,
                           fill=STATUS_COLORS["over"], layer=layer))  # fmt: skip
        text = verdict(s, v)
        size = min(0.95 * u, 0.95 * u * w / text_width(text, 0.95 * u))
        d.add(Text(x0, y + 1.25 * u, text, size, color=color, anchor="start", layer=layer))


def _held_back(s: Step, v: TrayTier) -> bool:
    """Whether a pulled assembly's grip lowers the limit of tray tier ``v``."""
    return bool(s.limit_pct and v.limit_pct and v.limit_pct < round(s.limit_pct, 2))


def verdict(s: Step, v: TrayTier) -> str:
    """Which limits the fill of tray tier ``v`` is over or under, in words, the same on every
    drawing: "Under the 50% limit, over the 25% target"."""
    if not s.limit_pct:
        return "No fill rule applies"
    if _held_back(s, v):
        way = "OVER" if v.fill_pct > v.limit_pct else "Under"
        return f"{way} the {v.limit_pct:.1f}% limit for a pulling grip"
    limit = f"the {s.limit_pct:g}% limit"
    if v.fill_pct > s.limit_pct:
        return f"OVER {limit}"
    if v.status == "over":
        return f"Under {limit}, but stacked TOO DEEP"
    if not s.target_pct:
        return f"Under {limit}"
    if v.status == "dense":
        return f"Under {limit}, over the {s.target_pct:g}% target"
    return f"Under {limit} and the {s.target_pct:g}% target"


def _bubble(d: Drawing, x: float, y: float, u: float, n: int, style: str = "") -> None:
    layer = "branches/sections" if style else "branches/cuts"
    d.add(Circle(x, y, 0.95 * u, fill=_INK, layer=layer),
          Text(x, y, str(n), 1.1 * u, color="#ffffff", layer=layer))  # fmt: skip


def branch_section(tree: Branches, number: int, *, max_circles: int = MAX_CIRCLES) -> Drawing:
    """The tray's cross-section where branch ``number`` starts, on its own card: each flow's
    cables to scale in the tray, their count and share of the fill, and the whole fill
    against the target and the limit.

    Parameters
    ----------
    tree
        The branches (``routing.branches.branches``).
    number
        The branch's number.
    max_circles
        The most cables drawn one by one; past it each flow is a solid block.

    Returns
    -------
    Drawing
        The drawing, in mm on the page.
    """
    b = tree.branch(number)
    d = Drawing(title=f"Branch {number}: {_name(b)}")
    u = 3.0
    _styles(d, u)
    cards = _Cards(tree, _colors(tree, None), u, max_circles)
    cards.draw(d, b, 0.0, 0.0)
    return d.fit(margin=1.0)


# --- the plan ------------------------------------------------------------------------------------

Span = tuple[float, float]


def _plan_line(edges) -> list[tuple[float, float]]:
    """The plan points of edges given as (edge, the node it is entered by), in order."""
    out: list[tuple[float, float]] = []
    for e, here in edges:
        for p in e.points if e.a == here else e.points[::-1]:
            q = (float(p[0]), float(p[1]))
            if not out or math.dist(out[-1], q) > 0.5:
                out.append(q)
    return out


def _smooth(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def _ribbon(points, a: Span, b: Span, blend: float | None = None) -> list[tuple[float, float]]:
    """The outline of a band along ``points`` between two offsets from it (right of the way
    it goes, looking at the plan), easing from ``a`` to ``b`` over ``blend`` (all of it when
    None)."""
    acc = [0.0]
    for p, q in itertools.pairwise(points):
        acc.append(acc[-1] + math.dist(p, q))
    total = acc[-1]
    if not total:
        return []
    over = min(blend, total) if blend is not None else total
    stops = set(acc)
    if a != b:
        stops |= {over * k / 8 for k in range(9)}
    left, right = [], []
    for s in sorted(stops):
        i = min(next(n for n, v in enumerate(acc) if at_least(v, s)), len(acc) - 1)
        i = max(i, 1)
        p, q = points[i - 1], points[i]
        f = (s - acc[i - 1]) / (acc[i] - acc[i - 1])
        x, y = p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])
        near = [k for k in (i, i + 1) if k < len(points)] if at_least(f, 1) else [i]
        dx = sum((points[k][0] - points[k - 1][0]) / (acc[k] - acc[k - 1]) for k in near)
        dy = sum((points[k][1] - points[k - 1][1]) / (acc[k] - acc[k - 1]) for k in near)
        n = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / n, dx / n
        t = _smooth(s / over)
        lo, hi = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        left.append((x + nx * lo, y + ny * lo))
        right.append((x + nx * hi, y + ny * hi))
    return left + right[::-1]


class _Plan:
    """Where each cable lies across the trays of a tree, for the plan: in every run, the flows
    side by side in one order (tray tier by tray tier, where trays are stacked), and in each flow
    the cables that leave first outermost on the side they leave by, so a flow narrows as it
    drops and never crosses itself."""

    def __init__(self, tree: Branches, width_factor: float, hair_mm: float):
        self.tree, self.width_factor = tree, width_factor
        self.hair_mm, self.thin = hair_mm, False  # the least width drawn, and whether it was used
        self.rank = {f: n for n, f in enumerate(tree.flows)}
        self.spans: dict[tuple[int, int], tuple[dict, dict[int, Span]]] = {}
        self.on: dict[tuple, list] = {}  # the cables on each run, by the node they enter it by
        for b in tree.branches:
            for c in b._cables:
                on, last, _ = c.at[b.number]
                for e, here, _ in b._edges[on : last + 1]:
                    self.on.setdefault((_key(e), here), []).append((b.number, c))
        for b in tree.branches:
            self._lay(b)

    def side(self, c, j: int) -> int:
        """The side cable ``c`` leaves by after its edge ``j``: -1 left, 1 right, 0 straight
        on, looking the way it goes (y runs south)."""
        nxt = next((r[0] for r in c.runs if r[0] > j), len(c.edges))
        on = _plan_line(c.edges[j : j + 1])
        off = _plan_line(c.edges[j + 1 : nxt])
        if len(on) < 2 or len(off) < 2:
            return 0
        ux, uy = on[-1][0] - on[-2][0], on[-1][1] - on[-2][1]
        vx, vy = off[-1][0] - on[-1][0], off[-1][1] - on[-1][1]
        turn = (ux * vy - uy * vx) / (math.hypot(ux, uy) or 1.0)
        return 0 if abs(turn) < 50 else 1 if turn > 0 else -1

    def _lay(self, b: Branch) -> None:
        keyed = []
        for c in b._cables:
            on, last, j = c.at[b.number]
            side = self.side(c, j)
            keyed.append(
                (
                    (c.tier, self.rank[c.flow], side, last * -side, c.far, c.request.name),
                    c,
                    on,
                    last,
                )
            )
        keyed.sort(key=lambda x: x[0])
        for k, (e, node, at) in enumerate(b._edges):
            if e.kind != "run":
                continue
            step = next(s for s in reversed(b.steps) if s.start_mm <= at)
            here = [c for _, c, on, last in keyed if on <= k <= last]
            own = sum(c.request.cable.area_total_mm2 for c in here)
            limit = step.limit_pct or 2 * step.fill_pct or 100.0
            width = b.width_mm * self.width_factor
            whole = width * step.fill_pct / limit
            other = whole * step.other_pct / step.fill_pct if step.fill_pct else 0.0
            per = (whole - other) / own
            x = -whole / 2
            # other branches on this run are drawn in color too: those that go the same way lie
            # beside this one, in their order, and those that come the other way at the far side
            beside = [0.0, 0.0, 0.0]
            for m, c in self.on[_key(e), node]:
                beside[(m > b.number) + 1 if m != b.number else 0] += (
                    c.request.cable.area_total_mm2 * per)  # fmt: skip
            _, lower, higher = beside
            facing = sum(c.request.cable.area_total_mm2 * per
                         for _, c in self.on.get((_key(e), e.other(node)), ()))  # fmt: skip
            if b.tiers > 1:  # a stack keeps each tray tier's room
                lower = higher = facing = 0.0
            x += lower
            out: dict[str, Span] = {}
            gray: dict[int, Span] = {}  # each tray tier's cables from elsewhere, beside its own
            for v in step.tiers:
                for c in here:
                    if c.tier == v.number:
                        w = c.request.cable.area_total_mm2 * per
                        out[c.request.name] = (x, x + w)
                        x += w
                if v.others:
                    w = width * v.other_pct / b.tiers / limit - lower - higher - facing
                    x, w = x + higher, max(w, 0.0)
                    gray[v.number] = (x, x + w)
                    x += w
            self.spans[b.number, k] = (out, gray)

    def span(self, number: int, k: int, cables) -> Span:
        """The band ``cables`` take together in run ``k`` of a branch."""
        got = [self.spans[number, k][0][c.request.name] for c in cables]
        return min(g[0] for g in got), max(g[1] for g in got)


def _narrow(a: Span) -> Span:
    """Where a flow reaches a rack: gathered to a third of its band, on the drop's own line."""
    return (a[0] - a[1]) / 6, (a[1] - a[0]) / 6


def _by_flow(cables, flows):
    for f in flows:
        got = [c for c in cables if c.flow == f]
        if got:
            yield f, got


def _by_tier(cables, flows):
    """The cables gathered by tray tier, the lowest first, then by flow."""
    for tier in sorted({c.tier for c in cables}):
        for f, got in _by_flow([c for c in cables if c.tier == tier], flows):
            yield f, tier, got


_FLAT = ("bend", "tee", "cross", "reducer", "connector")  # the fittings a plan shows whole


def _fitting(c: Component, factor: float) -> tuple[tuple[float, float], ...]:
    """A flat fitting's outline with every opening ``factor`` times its tray's width. Its
    openings stay where the trays end, so its inside corners tighten to make the room."""
    radius = c.radius_mm
    if radius:
        half = c.width_mm / 2
        radius = max(radius + half - half * factor, 1.0)
    c = dataclasses.replace(c, width_mm=c.width_mm * factor, radius_mm=radius,
                            arm_widths_mm=tuple(w * factor for w in c.arm_widths_mm))  # fmt: skip
    return fitting_outline(c)[0]


def _straight(c: Component, factor: float) -> tuple[tuple[float, float], ...]:
    """A straight section's outline in plan, ``factor`` times its width; empty for one that
    runs up or down."""
    line = [(float(x), float(y)) for x, y, *_ in c.points]
    half = c.width_mm * factor / 2
    if math.dist(line[0], line[-1]) < 1:
        return ()
    return tuple(_ribbon(line, (-half, half), (-half, half)))


def _draw_flows(
    d: Drawing, lay: _Plan, colors, pieces: list[Component]
) -> list[tuple[float, float, float, float]]:
    """Every overhead tray of the floor from end to end (its ``pieces``), with cables from the
    start or without, and the flows in them; returns the boxes they cover."""
    fittings = {c.key: c for c in pieces if c.kind in _FLAT}
    tree, boxes, trays, bands = lay.tree, [], [], []

    def band(
        flow: str, v: int, pts, a: Span, b: Span, tip: str, blend: float | None = None
    ) -> None:
        shape = _ribbon(pts, a, b, blend) if len(pts) > 1 else []
        if shape:
            color = colors.get(flow, _OTHERS)
            layer = f"{_tier_layer(tree, 'flows', v)}/{_slug(flow)}"
            thin = max(a[1] - a[0], b[1] - b[0]) < lay.hair_mm
            line = {"stroke": color, "width": lay.hair_mm} if thin else {}
            lay.thin = lay.thin or thin
            bands.append(Polygon(tuple(shape), fill=color, layer=layer, title=tip, **line))

    def cover(shape) -> None:
        xs, ys = [p[0] for p in shape], [p[1] for p in shape]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))

    def tray(way, wa: float, wb: float) -> None:
        """What a plan can't show whole along the edges ``way`` (a riser, a vertical bend), as
        a band. The straight runs and flat fittings are drawn already."""
        if all(e.kind == "run" or e.key in fittings for e, _ in way):
            return
        pts = _plan_line(way)
        shape = _ribbon(pts, (-wa / 2, wa / 2), (-wb / 2, wb / 2)) if len(pts) > 1 else []
        if shape:
            trays.append(Polygon(tuple(shape), style="branch-tray"))
            cover(shape)

    whole: dict[tuple, tuple[tuple, list[str]]] = {}  # stacked trays are one outline
    for piece in pieces:
        flat = piece.kind in _FLAT
        shape = _straight(piece, lay.width_factor) if piece.kind == "segment" else ()
        if flat:
            shape = _fitting(piece, lay.width_factor)
        if shape:
            tip = (
                f"{piece.kind.capitalize()}: {', '.join(piece.pathways)}" if flat else piece.pathway
            )
            key = (flat, tuple((round(x), round(y)) for x, y in shape))
            whole.setdefault(key, (shape, []))[1].append(tip)
    for _, (shape, tips) in sorted(whole.items(), key=lambda x: x[0][0]):  # fittings on top
        trays.append(Polygon(shape, style="branch-tray", title="; ".join(dict.fromkeys(tips))))
        cover(shape)

    for b in tree.branches:
        width = b.width_mm * lay.width_factor
        for _, part in itertools.groupby(
            b._edges, key=lambda x: x[0].kind == "run" or x[0].key in fittings
        ):
            tray([(x, n) for x, n, _ in part], width, width)
        last = None  # the run before, on this branch
        for k, (e, here, at) in enumerate(b._edges):
            if e.kind != "run":
                continue
            step = next(s for s in reversed(b.steps) if s.start_mm <= at)
            spans, others = lay.spans[b.number, k]
            on = [c for c in b._cables if c.request.name in spans]
            joined = last is not None and last == k - 1
            if last is not None and not joined:  # through a fitting of the same tray
                pts = _plan_line([(x, n) for x, n, _ in b._edges[last + 1 : k]])
                through = [c for c in on if c.at[b.number][0] < k]
                for f, v, cs in _by_tier(through, tree.flows):
                    band(f, v, pts, lay.span(b.number, last, cs), lay.span(b.number, k, cs), f)
            pts = _plan_line([(e, here)])
            for v, gray in others.items():
                if gray[1] - gray[0] < EPS:
                    continue
                n = step.tiers[v - 1].others
                band("others", v, pts, gray, gray, f"{n} cables not from the start")
            for f, v, cs in _by_tier(on, tree.flows):
                now = lay.span(b.number, k, cs)
                before = [c for c in cs if c.at[b.number][0] < k]  # the rest join here
                was = (
                    lay.span(b.number, last, before)
                    if joined and before and last is not None
                    else now
                )
                n = sum(c.request.cable.count for c in cs)
                band(f, v, pts, was, now, f"{_name(b)}: {n:,} {f}", blend=300.0)
            last = k
        # where they leave: to the next branch, or down to a rack
        gone: dict[tuple, list] = {}
        for c in b._cables:
            _, stop, j = c.at[b.number]
            nxt = next((r[0] for r in c.runs if r[0] > j), None)
            to = c.edges[nxt][0].pathway if nxt is not None else c.far
            way = c.edges[nxt][1] if nxt is not None else ""
            gone.setdefault((stop, to, way), []).append((c, j, nxt))
        for (stop, to, way), group in gone.items():
            c, j, nxt = group[0]
            pts = _plan_line(c.edges[j + 1 : nxt])
            cs = [g[0] for g in group]
            child = None
            if way:
                child = next(x for x in tree.branches if x.parent == b.number
                             and x._cables and any(y is c for y in x._cables))  # fmt: skip
                tray(c.edges[j + 1 : nxt], width, child.width_mm * lay.width_factor)
            for f, v, mine in _by_tier(cs, tree.flows):
                a = lay.span(b.number, stop, mine)
                z = (lay.span(child.number, 0, mine) if child
                     else _narrow(a))  # fmt: skip
                n = sum(x.request.cable.count for x in mine)
                band(f, v, pts, a, z, f"{n:,} {f} to {tree.name(to)}")
    for b in tree.branches:  # up from each start rack
        if b.parent is not None:
            continue
        up: dict[tuple[int, str], list] = {}
        for c in b._cables:
            if c.runs[0][0]:  # from a point on a tray there is nothing to go up
                up.setdefault((c.at[b.number][0], c.near), []).append(c)
        for (on_run, _), group in up.items():
            c = group[0]
            first = c.runs[0][0]
            pts = _plan_line(c.edges[:first])
            (px, py), (qx, qy) = _plan_line(c.edges[first : first + 1])[:2]
            far = math.dist((px, py), (qx, qy))  # on into the tray a little, so the ends meet
            pts.append((px + (qx - px) / far, py + (qy - py) / far))
            for f, v, cs in _by_tier(group, tree.flows):
                z = lay.span(b.number, on_run, cs)
                band(f, v, pts, z, z, f)  # as wide as in the tray from the first
    d.add(*trays)
    d.add(*bands)
    return boxes


def _densities(d: Drawing, lay: _Plan, b: Branch, u: float) -> list[Box]:
    """The fill of branch ``b`` from each drop to the next, as bands beside its tray on the side
    away from the drops, one for each tray tier, the lowest nearest the tray; returns their
    boxes. A band is colored by its status and labeled where there is room."""
    turns = sum(lay.side(c, c.at[b.number][2]) for c in b._cables)
    way = -1 if turns >= 0 else 1  # right of the way it goes is positive
    edge = b.width_mm * lay.width_factor / 2 + 0.25 * u
    boxes: list[Box] = []
    for s in b.steps:
        line = _plan_line([(e, n) for e, n, at in b._edges if s.start_mm <= at < s.end_mm])
        if len(line) < 2:
            continue
        for v in s.tiers:
            near = edge + (v.number - 1) * 1.15 * u
            span = (min(way * near, way * (near + 1.05 * u)),
                    max(way * near, way * (near + 1.05 * u)))  # fmt: skip
            layer = _tier_layer(lay.tree, "densities", v.number)
            color = STATUS_COLORS[v.status]
            shape = _ribbon(line, span, span)
            way_there = f"{s.start_mm / 1000:.1f} to {s.end_mm / 1000:.1f} m"
            tip = (f"{b.pathway}, tray tier {v.number}, {way_there}: {_pct(v.fill_pct)} fill. "
                   f"{verdict(s, v)}.")  # fmt: skip
            d.add(Polygon(tuple(shape), fill=color, stroke="#ffffff", width=0.1 * u, layer=layer,
                          title=tip))  # fmt: skip
            (ax, ay), (bx, by) = max(itertools.pairwise(line), key=lambda p: math.dist(*p))
            whole = sum(math.dist(p, q) for p, q in itertools.pairwise(line))
            if math.dist(line[0], line[-1]) > whole - 1:  # straight: in the middle of it all
                (ax, ay), (bx, by) = line[0], line[-1]
            n = math.dist((ax, ay), (bx, by))
            mid, off = _pct(v.fill_pct), sum(span) / 2
            if text_width(mid, 0.85 * u) + 0.3 * u < n:
                x, y = (ax + bx) / 2 - (by - ay) / n * off, (ay + by) / 2 + (bx - ax) / n * off
                d.add(Text(x, y, mid, 0.85 * u, color="#ffffff", layer=layer,
                           rotate=0 if abs(bx - ax) >= abs(by - ay) else 90))  # fmt: skip
            xs, ys = [p[0] for p in shape], [p[1] for p in shape]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return boxes


def _overlaid(tree: Branches) -> bool:
    """Whether two trays of the tree, each a pathway of its own, run one over the other."""
    at: dict[tuple, set[str]] = {}
    for b in tree.branches:
        for e, here, _ in b._edges:
            if e.kind == "run":
                line = tuple((round(x), round(y)) for x, y in _plan_line([(e, here)]))
                at.setdefault(line, set()).add(b.pathway)
    return any(len(names) > 1 for names in at.values())


def _tray_key(it):
    """An item of the floor plan's key, with the dashed overhead pathway made a tray as the
    branch plan draws it; anything else as it is."""
    if isinstance(it, Rect) and it.style == "overhead":
        return dataclasses.replace(it, style="branch-tray")
    if isinstance(it, Text) and it.text == "Overhead pathway":
        return dataclasses.replace(it, text="Overhead cable tray")
    return it


def _rack_labels(d: Drawing, layout: Layout, size: float) -> None:
    """Each rack's name inside its rear edge, over whatever is drawn there."""
    d.styles["branch-rack"] = Style(color="#ffffff", halo="#495057", layer="branches/labels")
    for p in layout.racks:
        x0, y0, x1, y1 = p.box_mm
        name = rack_name(layout, p)
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        if p.facing in ("north", "south"):
            y = y0 + 0.9 * size if p.facing == "south" else y1 - 0.9 * size
        else:
            x = x0 + 0.9 * size if p.facing == "east" else x1 - 0.9 * size
        turn = 0 if p.facing in ("north", "south") else 90
        d.add(Text(x, y, truncate(name, size, 1.4 * min(x1 - x0, y1 - y0)), size, rotate=turn,
                   style="branch-rack"))  # fmt: skip


def _rule(tree: Branches) -> str:
    """The rule the fill is judged by, with its figures where every tray has the same."""
    said = {(s.limit_pct, s.target_pct) for b in tree.branches for s in b.steps if s.limit_pct}
    if len(said) != 1:
        return f"Fill rule: {tree.rule}"
    limit, target = said.pop()
    goal = f", {target:g}% target for the first installation" if target else ""
    return f"Fill rule: {tree.rule}, {limit:g}% limit{goal}"


def _key_box(d: Drawing, tree: Branches, colors, u: float, notes, place) -> None:
    """The key: each flow with its cables in all, then what the drawing's sizes mean, in a box
    whose corner ``place(w, h)`` gives."""
    totals = dict.fromkeys(tree.flows, 0)
    every = {c.request.name: c for b in tree.branches if b.parent is None for c in b._cables}
    for c in every.values():
        totals[c.flow] += c.request.cable.count
    way = "from" if tree.starts else "through"
    rows = [(colors[f], f"{f}: {n:,} {way} {tree.name(tree.start)}")
            for f, n in totals.items()]  # fmt: skip
    if any(s.others for b in tree.branches for s in b.steps):
        rows.append((_OTHERS, "Cables not from the start, in the same trays"
                     if len(tree.starts) == 1 else "Other cables in the same trays"))  # fmt: skip
    rows += [(STATUS_COLORS[k], _WORDS[k]) for k in STATUS_COLORS]
    notes = [_rule(tree), *notes]
    texts = [t for _, t in rows] + list(notes)
    w = max(text_width(t, u) for t in texts) + 4.2 * u
    h = (1.6 * len(texts) + 1.4) * u
    x, y = place(w, h)
    d.add(Rect(x, y, w, h, fill="#ffffff", stroke=_MUTED, width=u * 0.05, layer="branches/key"))
    ty = y + 1.5 * u
    for color, text in rows:
        d.add(Rect(x + u, ty - 0.45 * u, 1.5 * u, 0.9 * u, fill=color, layer="branches/key"),
              Text(x + 3.2 * u, ty, text, u, anchor="start", style="branch-key"))  # fmt: skip
        ty += 1.6 * u
    for text in notes:
        d.add(Text(x + u, ty, text, u, color=_MUTED, anchor="start", layer="branches/key"))
        ty += 1.6 * u


def branch_plan(
    layout: Layout,
    tree: Branches,
    *,
    flows: str | Iterable[str] | None = None,
    sections: bool = True,
    densities: bool = False,
    width_factor: float | None = None,
    max_circles: int = MAX_CIRCLES,
    title: str | None = None,
) -> Drawing:
    """The floor plan with every flow drawn along the trays it takes from the start rack, and
    the tray's cross-section laid over it where each branch begins.

    A tray's width stands for its fill limit, so the ribbons in it show its fill to scale and
    the bare tray is the room left. Every overhead tray of the floor is drawn from end to end,
    those with no cables from the start rack too. A cross, tee, bend or reducer is drawn whole,
    each opening as wide as the tray that joins it. Each flow is on a layer of its own
    (``branches/flows/<flow>``), as are the sections, the cut marks and the key. Where trays are
    stacked, each tray tier's flows and sections are on layers of their own
    (``branches/flows/tray tier 1/<flow>``, ``branches/sections/tray tier 1``).

    Parameters
    ----------
    layout
        The floor layout.
    tree
        The branches (``routing.branches.branches``).
    flows
        The flows to color, by name (one, or several); the rest are drawn gray. All by default.
    sections
        Whether to lay the cross-sections over the plan.
    densities
        Whether to show the fill from each rack to the next along every tray, as a band beside
        it: where the cabling between racks of a row piles up, it can block the way to the last.
    width_factor
        How many times wider than life to draw the trays, so the flows read; by default enough
        for the widest to be about 1/22 of the plan, from life size to twice it.
    max_circles
        The most cables a cross-section draws one by one; past it each flow is a solid block.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The drawing, in mm, at full size.

    Raises
    ------
    RoutingError
        A flow named is not in the tree.
    """
    colors = _colors(tree, flows)
    start = tree.name(tree.start)
    d = floor_plan(layout, grouped=False, clearances=False, problems=False,
                   title=title or f"{layout.floor.name}: tray branches from {start}")  # fmt: skip
    x0, y0, x1, y1 = layout.floor.bounds
    size = max(x1 - x0, y1 - y0)
    if width_factor is None:
        width_factor = min(max(1.0, size / 22 / max(b.width_mm for b in tree.branches)), 2.0)
    u = max(size / 105, 60.0)
    _styles(d, u)
    # the trays cover the plan's own rack and pathway labels: the racks get theirs again, clear.
    # The trays themselves are drawn again too, whole, in place of the plan's dashed outlines
    d.items = [
        _tray_key(it)
        for it in d.items
        if getattr(it, "style", "")
        not in ("rack-label", "pathway-label", "pathway-tag", "overhead")
        or getattr(it, "layer", "") == "notes"  # the key's own swatch
    ]
    taken = obstacles(d, (x1 - x0) * (y1 - y0))
    lay = _Plan(tree, width_factor, 0.12 * u)
    over = {w.name for w in layout.pathways if w.kind == "overhead" and w.service != "power"}
    pieces = [c for c in runs(components(layout)) if c.pathway in over or over & set(c.pathways)]
    taken += _draw_flows(d, lay, colors, pieces)
    drawn = len(d.items)
    bands = [x for b in tree.branches for x in _densities(d, lay, b, u)] if densities else []
    figures, d.items[drawn:] = d.items[drawn:], []  # drawn after the cuts that cross them
    taken += bands
    _rack_labels(d, layout, 0.95 * u)
    cuts: list[tuple[Branch, float, float]] = []
    for b in tree.branches:
        e, here, _ = b._edges[0]
        (px, py), (qx, qy) = _plan_line([(e, here)])[:2]
        n = math.dist((px, py), (qx, qy))
        ux, uy = (qx - px) / n, (qy - py) / n
        s = min(1.2 * u, n / 2)
        half = b.width_mm * width_factor / 2 + 0.6 * u
        cx, cy = px + ux * s, py + uy * s
        # the bubble above a tray that runs across the plan and east of one that runs up it,
        # or at the cut's other end when another branch's bubble is there
        out = half + 0.95 * u
        ends = sorted([(cx - uy * out, cy + ux * out), (cx + uy * out, cy - ux * out)],
                      key=lambda p: (round(p[1]), -p[0]))  # fmt: skip
        beside = [(x - u, y - u, x + u, y + u) for x, y in ends]
        clear = [p for p, box in zip(ends, beside, strict=True) if not hits(box, bands)]
        bx, by = next((p for p in clear or ends
                       if all(math.dist(p, c[1:]) > 2 * u for c in cuts)), ends[0])  # fmt: skip
        d.add(Line(cx + uy * half, cy - ux * half, cx - uy * half, cy + ux * half,
                   style="branch-cut"))  # fmt: skip
        _bubble(d, bx, by, u, b.number)
        taken.append((bx - u, by - u, bx + u, by + u))
        cuts.append((b, bx, by))
    d.items += figures
    if sections:
        cards = _Cards(tree, colors, u, max_circles)
        pad = 0.7 * u
        spots = []
        placed: list[tuple[Box, tuple]] = []
        for b, bx, by in cuts:
            w, h = cards.w + 2 * pad, cards.height(b) + 2 * pad
            box = spot(w, h, (bx, by), taken, (x0, y0, x1, y1), 0.75 * u, placed)
            taken.append(box)
            placed.append((box, leader((bx, by), box)))
            spots.append((b, bx, by, box[0] + pad, box[1] + pad))
        for b, bx, by, cx, cy in spots:
            ex = min(max(bx, cx), cx + cards.w)
            ey = min(max(by, cy), cy + cards.height(b))
            n = math.dist((bx, by), (ex, ey))
            if n > 0.95 * u:
                f = 0.95 * u / n
                d.add(Line(bx + (ex - bx) * f, by + (ey - by) * f, ex, ey,
                           style="branch-leader"))  # fmt: skip
        for b, _, _, cx, cy in spots:
            cards.draw(d, b, cx, cy)
    notes = ["A tray’s full width is its fill limit: bare tray is room left."]
    if any(b.tiers > 1 for b in tree.branches):
        notes.append("Stacked trays are drawn as one: the width is the limit of all tray tiers.")
    if _overlaid(tree):
        notes.append("Trays stacked one over another: each section is one tray of the stack,")
        notes.append("and the upper tray’s cables are drawn over the lower tray’s.")
    if densities:
        stacked = any(b.tiers > 1 for b in tree.branches)
        notes.append("Band beside a tray: its fill from one rack to the next"
                     + (", tray tier 1 nearest the tray." if stacked else "."))  # fmt: skip
    if lay.thin:
        notes.append("A flow too small to see at that scale is drawn as a thin line.")
    if _gripped(tree):
        notes.append("Red mark in a section: the limit that lets a pulling grip pass.")
    if width_factor >= 1.05:
        notes.append(f"Trays drawn {width_factor:.1f} times their width.")

    def place(w: float, h: float):
        box = spot(w + u, h + u, (x1, y1), taken, (x0, y0, x1, y1), 1.5 * u)
        if box[0] < x0 or box[1] < y0 or box[2] > x1 or box[3] > y1:  # no room: clear of the walls
            floor = (x0 - u, y0 - u, x1 + u, y1 + u)
            box = spot(w + u, h + u, (x1, y1), [*taken, floor], (x0, y0, x1, y1), 1.5 * u)
        return box[0] + u / 2, box[1] + u / 2

    _key_box(d, tree, colors, u, notes, place)
    return d.fit(margin=2 * u)


def tray_node_plan(layout: Layout, nodes: Mapping[int, Node], *,
                   title: str | None = None) -> Drawing:  # fmt: skip
    """The floor plan with every tray node numbered, to write routes by: a dot at the
    centerpoint of each end of a tray section or fitting, a square at each waterfall over a
    rack, where its cables leave the tray, and its number beside it.

    Parameters
    ----------
    layout
        The floor layout.
    nodes
        The nodes by number (``routing.tray_study.tray_nodes``).
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The drawing, in mm, at full size.
    """
    d = floor_plan(layout, grouped=False, clearances=False, problems=False,
                   title=title or f"{layout.floor.name}: tray nodes")  # fmt: skip
    x0, y0, x1, y1 = layout.floor.bounds
    u = max(max(x1 - x0, y1 - y0) / 105, 60.0)
    _styles(d, u)
    d.items = [it for it in d.items
               if getattr(it, "style", "") not in ("pathway-label", "pathway-tag")]  # fmt: skip
    dots = [(n.at[0], n.at[1]) for n in nodes.values()]
    marks = [(x - 0.4 * u, y - 0.4 * u, x + 0.4 * u, y + 0.4 * u) for x, y in dots]
    plan = obstacles(d, (x1 - x0) * (y1 - y0))
    names = Texts(20 * u, d)
    key = [("dot", "Tray node: end of a section or fitting")]
    if any(n.kind == "drop" for n in nodes.values()):
        key.append(("fall", "Waterfall node: over a rack"))
    symbols = {"dot": _node_dot, "fall": _node_fall}
    for node, (x, y) in zip(nodes.values(), dots, strict=True):
        symbols["fall" if node.kind == "drop" else "dot"](d, x, y, u)
    sides = ((1, -1), (-1, -1), (1, 1), (-1, 1), (0, -1.4), (0, 1.4))
    for n, (x, y) in zip(nodes, dots, strict=True):
        fall = nodes[n].kind == "drop"
        w, h = text_width(str(n), 1.2 * u) + 0.3 * u, 1.4 * u
        near = [(x + dx * (w / 2 + 0.6 * u), y + dy * (h / 2 + 0.6 * u)) for dx, dy in sides]
        boxes = [(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2) for cx, cy in near]
        # clear of everything, or else of the other nodes, their numbers and the plan's text, or
        # else at least of the nodes and their numbers
        clear = [i for i, box in enumerate(boxes) if not hits(box, marks)]
        off = [i for i in clear if not names.hits(_corners(boxes[i]))] or clear
        k = next((i for i in off if not hits(boxes[i], plan)), off[0] if off else 0)
        marks.append(boxes[k])
        d.add(Text(*near[k], str(n), 1.2 * u, style="branch-fall" if fall else "branch-label"))
    taken = plan + marks
    for way in layout.pathways:
        (ax, ay), (bx, by) = way.points[0], way.points[1]
        box = spot(text_width(way.name, u) + u, 1.6 * u, ((ax + bx) / 2, (ay + by) / 2), taken,
                    (x0, y0, x1, y1), 0.5 * u)  # fmt: skip
        taken.append(box)
        d.add(Text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, way.name, u,
                   style="branch-label"))  # fmt: skip
    left, top = x1 + 1380, max(b[3] for b in plan if b[0] > x1 + 1000 and b[1] < y0 + 5000) + 300
    for k, (kind, text) in enumerate(key):  # under the plan's own legend
        symbols[kind](d, left + 220, top + 320 * k, u)
        d.add(Text(left + 600, top + 320 * k, text, 150, anchor="start", style="note"))
    return d.fit(margin=2 * u)


def _corners(box: Box) -> list[tuple[float, float]]:
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _node_dot(d: Drawing, x: float, y: float, u: float) -> None:
    d.add(Circle(x, y, 0.4 * u, fill=_INK, layer="branches/nodes"))


def _node_fall(d: Drawing, x: float, y: float, u: float) -> None:
    d.add(Rect(x - 0.4 * u, y - 0.4 * u, 0.8 * u, 0.8 * u, fill=_FALL, stroke="#ffffff",
               width=0.1 * u, layer="branches/waterfalls"))  # fmt: skip


# --- the diagram ---------------------------------------------------------------------------------

_LANE = 20.0  # the tallest tray's height on the page, at its fill limit, mm


class _Strand:
    """Cables of one flow that leave the tree at one place, and came onto it at one place:
    ``joined_mm`` along its first tray. ``exit`` is where they leave the branch being drawn."""

    def __init__(self, flow: str, cables, exit_, own: bool):
        self.flow, self.cables, self.exit, self.own = flow, cables, exit_, own
        self.near, self.joined_mm = cables[0].near, cables[0].joined_mm
        self.area = sum(c.request.cable.area_total_mm2 for c in cables)


class _Unrolled:
    """Where each strand lies in each branch's channel, bottom up: what leaves by a branch
    first (the first to leave lowest), then the cables not from the start, then the drops.
    Within each, the flows keep apart in one order, and in a flow of drops the first to drop
    lies on top."""

    def __init__(self, tree: Branches):
        self.tree = tree
        self.rank = {f: n for n, f in enumerate(tree.flows)}
        self.kids: dict[int | None, list[Branch]] = {}
        for b in tree.branches:
            self.kids.setdefault(b.parent, []).append(b)
        self.strands: dict[int, list[_Strand]] = {}
        for b in reversed(tree.branches):  # a child is always numbered after its parent
            self.strands[b.number] = self._of(b)
        self.lanes: list[Branch] = []
        for b in self._children(None)[::-1]:
            self._lane(b)

    def _leaves(self, b: Branch) -> int:
        parent = self.tree.branch(b.parent) if b.parent else None
        return next(x.at_mm for x in parent.exits if x.branch == b.number) if parent else 0

    def _children(self, number: int | None) -> list[Branch]:
        """The branches off ``number``, the first to leave first."""
        return sorted(self.kids.get(number, []), key=lambda b: (self._leaves(b), -b.number))

    def _lane(self, b: Branch) -> None:
        self.lanes.append(b)
        for c in self._children(b.number)[::-1]:  # the last to leave nearest its parent
            self._lane(c)

    def _of(self, b: Branch) -> list[_Strand]:
        out: list[_Strand] = []
        own: list[_Strand] = []
        for c in self._children(b.number):
            x = next(x for x in b.exits if x.branch == c.number)
            got = sorted(self.strands[c.number], key=lambda s: self.rank[s.flow])
            out += [_Strand(s.flow, s.cables, x, False) for s in got]
        gone = {id(c) for s in out for c in s.cables}
        for x in sorted((x for x in b.exits if x.branch is None), key=lambda x: -x.at_mm):
            here = [c for c in b._cables if id(c) not in gone and c.far == x.to]
            for come in sorted({(c.joined_mm, c.near) for c in here}):
                mine = [c for c in here if (c.joined_mm, c.near) == come]
                own += [_Strand(f, cs, x, True) for f, cs in _by_flow(mine, self.tree.flows)]
        return out + sorted(own, key=lambda s: self.rank[s.flow])


def _band(knots, x1: float) -> list[tuple[float, float]]:
    """One edge of a strand: ``knots`` are (x, y, ease) steps, each reached over ``ease``."""
    out = [(knots[0][0], knots[0][1])]
    for (_, was, _), (x, y, ease) in itertools.pairwise(knots):
        if not close(y, was):
            out += [(x + ease * k / 6, was + (y - was) * _smooth(k / 6)) for k in range(7)]
    return [*(p for p in out if p[0] < x1), (x1, next(y for x, y in reversed(out) if x <= x1))]


def _link(x0: float, a: Span, x1: float, b: Span, whole: tuple[Span, Span]):
    """A strand's band from its heights ``a`` at ``x0`` to ``b`` at ``x1``, along the middle of
    the ``whole`` bundle it goes with, so the bundle keeps its width however steep it is."""
    (la, ha), (lb, hb) = whole
    ma, mb = (la + ha) / 2, (lb + hb) / 2
    line = [(x0 + (x1 - x0) * k / 24, ma + (mb - ma) * _smooth(k / 24)) for k in range(25)]
    line[1:1] = [(x0 + 0.01, ma)]  # level at both ends, so it meets the channels squarely
    line[-1:-1] = [(x1 - 0.01, mb)]
    return tuple(_ribbon(line, (a[1] - ma, a[0] - ma), (b[1] - mb, b[0] - mb)))


def branch_diagram(
    tree: Branches,
    *,
    flows: str | Iterable[str] | None = None,
    sections: bool = True,
    width_mm: float = 420.0,
    max_circles: int = MAX_CIRCLES,
    title: str | None = None,
) -> Drawing:
    """The branches unrolled by distance from the start rack, as a Sankey diagram: every
    branch a channel as tall as its tray's fill limit, the cables in it to the same scale, so
    the space over them is the room left and the dashed line the target.

    Drops leave from the top, labeled with their rack and cable count, and branches from the
    bottom. Under each channel the fill of every step is written and colored: green within
    the target, amber past it, red over the limit. The cross-sections stand below, numbered
    as the branches are.

    Parameters
    ----------
    tree
        The branches (``routing.branches.branches``).
    flows
        The flows to color, by name (one, or several); the rest are drawn gray. All by default.
    sections
        Whether to add the cross-sections.
    width_mm
        The drawing's width on the page.
    max_circles
        The most cables a cross-section draws one by one; past it each flow is a solid block.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The drawing, in mm on the page.

    Raises
    ------
    RoutingError
        A flow named is not in the tree, or the drawing is too narrow to draw in.
    """
    u = 2.6
    if width_mm < 60 * u:
        raise RoutingError(f"A branch diagram needs a width of at least {60 * u:g} mm.")
    colors = _colors(tree, flows)
    start = tree.name(tree.start)
    d = Drawing(title=title or f"Tray branches from {start}")
    _styles(d, u)
    d.styles["branch-grid"] = Style(stroke="#e9ecef", width=0.15, layer="branches/grid")
    d.styles["branch-target"] = Style(stroke=_MUTED, width=0.2, dash=True, layer="branches/trays")
    plan = _Unrolled(tree)
    d.add(Text(0, 2.2 * u, d.title, 1.9 * u, anchor="start", style="branch-label"))
    top = 5.0 * u

    def place(w: float, h: float):
        nonlocal top
        top += h + 2.5 * u
        return 0.0, 5.0 * u

    note = (
        "A channel’s height is its tray’s fill limit, the dashed line the target for the "
        "first installation."
    )
    notes = [note]
    if any(b.tiers > 1 for b in tree.branches):
        notes.append("Stacked trays are drawn as one channel; below it, each tray tier’s fill, the "
                     "lowest first.")  # fmt: skip
    if _gripped(tree):
        notes.append("Red mark in a section: the limit that lets a pulling grip pass.")
    _key_box(d, tree, colors, u, notes, place)
    begin = start
    if len(tree.starts) > 1:  # the racks the first cables of each tray come from
        nears = {c.near for b in tree.branches if b.parent is None
                 for c in b._cables if c.joined_mm == b.start_mm}  # fmt: skip
        begin = ", ".join(tree.name(x) for x in tree.starts if x in nears)
    begin = truncate(begin, 1.2 * u, 14 * u)
    left = max(text_width(begin, 1.2 * u), 4 * u) + 1.5 * u if tree.starts else 2 * u
    far = max(b.end_mm for b in tree.branches)
    scale = (width_mm - left - 5 * u) / far

    def x_of(at_mm: float) -> float:
        return left + at_mm * scale

    per_pct = {b.number: b.shares[0].area_mm2 / b.shares[0].fill_pct if b.shares[0].fill_pct
               else 0.0 for b in tree.branches}  # fmt: skip
    limits = {b.number: per_pct[b.number] * b.steps[0].limit_pct
              or 1.5 * sum(s.area_mm2 for s in b.shares) for b in tree.branches}  # fmt: skip
    k = _LANE / max(limits.values())
    y = top + 1.5 * u
    grid_top = y
    floors: dict[int, float] = {}
    entry: dict[int, dict[int, Span]] = {}  # each strand's heights where its branch starts
    leave: dict[tuple[int, int], dict[int, Span]] = {}  # and where a child's strands leave it
    trays: list = []
    bands: list = []
    marks: list = []
    for b in plan.lanes:
        strands = plan.strands[b.number]
        drops = [x for x in b.exits if x.branch is None]
        joins = [next((n for n, p in enumerate(b.steps) if p.start_mm == s.joined_mm), 0)
                 if b.joins else 0 for s in strands]  # fmt: skip
        # drops too close to letter apart share a label
        named: list[list] = []
        for x in drops:
            if named and x_of(x.at_mm) - x_of(named[-1][0].at_mm) < 1.3 * u:
                named[-1].append(x)
            else:
                named.append([x])
        labels = [", ".join(tree.name(x.to) for x in g)
                  + f" · {sum(x.count for x in g):,}" for g in named]  # fmt: skip
        labels = [truncate(t, u, 16 * u) for t in labels]
        come = [truncate(f"{tree.name(x.rack)} joins · {x.count:,}", u, 16 * u) for x in b.joins]
        tall = max((text_width(t, u) for t in [*labels, *come]), default=0.0)
        xs, xe = x_of(b.start_mm), x_of(b.end_mm)
        cy = y + u
        marks.append(("bubble", xs + 0.95 * u, cy, b.number))
        size = f"{b.width_mm:.0f} × {b.depth_mm:.0f} mm tray"
        size += f" × {b.tiers} tray tiers" if b.tiers > 1 else ""
        marks.append(("title", xs + 2.4 * u, cy, f"{_name(b)}: {b.count:,} cables, {size}, "
                      f"{b.start_mm / 1000:.1f} m from {tree.datum}"))  # fmt: skip
        depths = [sum(s.area_mm2 for s in p.shares) + p.other_pct * per_pct[b.number]
                  for p in b.steps]  # fmt: skip
        tray = limits[b.number] * k
        rise = max(max(depths) * k, tray)
        base = y + 2.6 * u + (tall + 2.6 * u if drops or come else 0.6 * u) + rise
        floors[b.number] = base
        trays.append(Rect(xs, base - tray, max(xe - xs, 0.5), tray, style="branch-tray"))
        goal = b.steps[0].target_pct
        if goal and b.steps[0].limit_pct:
            ty = base - tray * goal / b.steps[0].limit_pct
            marks.append(("target", xs, xe, ty))
        # every strand's heights in every step it reaches
        spans: list[list[Span]] = [[] for _ in strands]
        gray: list[Span] = []
        for i, p in enumerate(b.steps):
            at = 0.0
            put = False
            for n, s in enumerate(strands):
                if s.own and not put:
                    gray.append((at, at + p.other_pct * per_pct[b.number] * k))
                    at, put = gray[-1][1], True
                if s.exit.at_mm > p.start_mm and i >= joins[n]:
                    spans[n].append((at, at + s.area * k))
                    at += s.area * k
            if not put:
                gray.append((at, at + p.other_pct * per_pct[b.number] * k))
        starts = [x_of(p.start_mm) for p in b.steps]
        ease = [min(3.0, (x_of(p.end_mm) - x_of(p.start_mm)) / 2) for p in b.steps]

        def shape(got, end, on=0, base=base, starts=starts, ease=ease):
            steps = list(zip(starts, ease, strict=True))[on:]
            low = _band([(x, base - g[0], t) for (x, t), g in zip(steps, got)], end)  # noqa: B905 (a strand may leave before the last step)
            up = _band([(x, base - g[1], t) for (x, t), g in zip(steps, got)], end)  # noqa: B905 (as above)
            return tuple(up + low[::-1])

        entry[b.number] = {id(s.cables): (base - g[0][0], base - g[0][1])
                           for s, g in zip(strands, spans, strict=True)}  # fmt: skip
        if any(hi - lo > 0 for lo, hi in gray):
            bands.append(Polygon(shape(gray, xe), fill=_OTHERS, layer="branches/flows/others",
                                 title="Cables not from the start"))  # fmt: skip
        for (_, _, flow, on), block in itertools.groupby(
                zip(strands, spans, joins, strict=True),
                key=lambda m: (m[0].own, m[0].exit.branch, m[0].flow, m[2])):  # fmt: skip
            members = [m[:2] for m in block]
            got = []  # the block's heights in each step, over the strands still in it
            for i in range(max(len(g) for _, g in members)):
                here = [g[i] for _, g in members if len(g) > i]
                got.append((min(h[0] for h in here), max(h[1] for h in here)))
            n = sum(c.request.cable.count for s, _ in members for c in s.cables)
            bands.append(Polygon(shape(got, x_of(max(s.exit.at_mm for s, _ in members)), on),
                                 fill=colors[flow], layer=f"branches/flows/{_slug(flow)}",
                                 title=f"{_name(b)}: {n:,} {flow}"))  # fmt: skip
        for s, got in zip(strands, spans, strict=True):
            if s.exit.branch is not None:
                leave.setdefault((b.number, s.exit.branch), {})[id(s.cables)] = (
                    base - got[-1][0], base - got[-1][1])  # fmt: skip
        tip = base - rise - 1.6 * u
        for join, text in zip(b.joins, come, strict=True):  # down from a further rack
            ex, r = x_of(join.at_mm), 0.8
            for s, got in reversed(list(zip(strands, spans, strict=True))):
                if s.near != join.rack or s.joined_mm != join.at_mm:
                    continue
                a, z = got[0]
                w = max(z - a, 0.25)
                r += w / 2
                mid = base - (a + z) / 2
                turn = [(ex - r * math.sin(math.radians(t)),
                         mid - r + r * math.cos(math.radians(t)))
                        for t in range(0, 91, 15)]  # fmt: skip
                bands.append(Polygon(tuple(_ribbon([*turn, (ex - r, tip)], (-w / 2, w / 2),
                                                   (-w / 2, w / 2))), fill=colors[s.flow],
                                     layer=f"branches/flows/{_slug(s.flow)}",
                                     title=f"{s.flow} from {tree.name(join.rack)}"))  # fmt: skip
                r += w / 2
            marks.append(("drop", ex - (0.8 + r) / 2, tip - 0.4 * u, text))
        for g, text in zip(named, labels, strict=True):
            for x in g:
                mine = [(s, got[-1]) for s, got in zip(strands, spans, strict=True)
                        if s.own and s.exit is x]  # fmt: skip
                ex, far_end = x_of(x.at_mm), tree.name(x.to)
                r = 0.8
                for s, (a, z) in reversed(mine):  # the highest turns up first, innermost
                    w = max(z - a, 0.25)
                    r += w / 2
                    mid = base - (a + z) / 2
                    turn = [(ex + r * math.sin(math.radians(t)),
                             mid - r + r * math.cos(math.radians(t)))
                            for t in range(0, 91, 15)]  # fmt: skip
                    half = (-w / 2, w / 2)
                    bands.append(Polygon(tuple(_ribbon([*turn, (ex + r, tip)], half, half)),
                                         fill=colors[s.flow],
                                         layer=f"branches/flows/{_slug(s.flow)}",
                                         title=f"{s.flow} to {far_end}"))  # fmt: skip
                    r += w / 2
            marks.append(("drop", ex + (0.8 + r) / 2, tip - 0.4 * u, text))
        for p in b.steps:
            a, z = x_of(p.start_mm), min(x_of(p.end_mm), xe)
            marks.append(("strip", a, z, base + 0.5 * u, p, p is b.steps[0]))
        y = base + 4.2 * u
    bottom = y
    # from the start rack and from branch to branch
    first = plan.lanes[0].number
    roots = plan._children(None)
    # a further rack's cables come onto the tray along the way, not from the block at its start
    first_on = {b.number: [s for s in plan.strands[b.number]
                           if not b.joins or s.joined_mm == b.start_mm] for b in roots}  # fmt: skip
    stock = sum(s.area for b in roots for s in first_on[b.number]) * k
    at = floors[first]
    if tree.starts:  # a point on a tray is already on it
        d.add(Rect(left - 1.2 * u, at - stock, 1.2 * u, stock, fill=_INK, layer="branches/labels"),
              Text(left - 1.7 * u, at - stock / 2, begin, 1.2 * u, anchor="end",
                   style="branch-label"))  # fmt: skip
    for b in roots if tree.starts else ():
        heights: dict[int, Span] = {}
        for s in sorted(first_on[b.number], key=lambda s: plan.rank[s.flow]):
            heights[id(s.cables)] = (at, at - s.area * k)
            at -= s.area * k
        leave[0, b.number] = heights
    links = []
    for (parent, child), heights in leave.items():
        b = tree.branch(child)
        xa = x_of(plan._leaves(b)) if parent else left
        joined: list[list] = []  # strands of a flow side by side at both ends go as one
        on = plan.strands[child] if parent else first_on[child]
        for s in sorted(on, key=lambda s: -heights[id(s.cables)][0]):
            lo, hi = heights[id(s.cables)], entry[child][id(s.cables)]
            n = sum(c.request.cable.count for c in s.cables)
            was = joined[-1] if joined else None
            if (was and was[0] == s.flow and close(was[1][1], lo[0])
                    and close(was[2][1], hi[0])):  # fmt: skip
                joined[-1] = [s.flow, (was[1][0], lo[1]), (was[2][0], hi[1]), was[3] + n]
            else:
                joined.append([s.flow, lo, hi, n])
        ends = [entry[child][id(s.cables)] for s in on]
        bundle = ((max(g[0] for g in heights.values()), min(g[1] for g in heights.values())),
                 (max(g[0] for g in ends), min(g[1] for g in ends)))  # fmt: skip
        for flow, lo, hi, n in joined:
            links.append(Polygon(_link(xa, lo, x_of(b.start_mm), hi, bundle), fill=colors[flow],
                                 layer=f"branches/flows/{_slug(flow)}",
                                 title=f"{n:,} {flow} to {_name(b)}"))  # fmt: skip
    for t in nice_ticks(0, far / 1000, count=8):
        if t * 1000 <= far:
            tx = x_of(t * 1000)
            d.add(Line(tx, grid_top, tx, bottom, style="branch-grid"),
                  Text(tx, bottom + 0.9 * u, f"{t:g} m", u, style="branch-note"))  # fmt: skip
    d.add(Text(x_of(0), bottom + 2.4 * u, f"Distance along the cable from {tree.datum}", u,
               anchor="start", style="branch-note"))  # fmt: skip
    d.add(*trays, *links, *bands)
    for kind, *m in marks:
        if kind == "bubble":
            _bubble(d, m[0], m[1], u, m[2])
        elif kind == "title":
            d.add(Text(m[0], m[1], m[2], 1.1 * u, anchor="start", style="branch-label"))
        elif kind == "target":
            d.add(Line(m[0], m[2], m[1], m[2], style="branch-target"))
        elif kind == "drop":
            d.add(Text(m[0], m[1], m[2], u, anchor="start", rotate=90, style="branch-label"))
        else:
            a, z, sy, p, first_step = m
            color = STATUS_COLORS[p.status]
            d.add(Rect(a, sy, max(z - a - 0.2, 0.2), 0.45 * u, fill=color,
                       layer="branches/labels"))  # fmt: skip
            text = " / ".join(_pct(v.fill_pct) for v in p.tiers)
            if text_width(text, u) < z - a:
                d.add(Text((a + z) / 2, sy + 1.3 * u, text, u, color=color, style="branch-label"))
            elif first_step:  # a branch's own fill is always written
                d.add(Text(z, sy + 1.3 * u, text, u, color=color, anchor="end",
                           style="branch-label"))  # fmt: skip
    if sections:
        cards = _Cards(tree, colors, u, max_circles)
        across = max(1, math.floor((width_mm + 1.5 * u) / (cards.w + 1.5 * u)))
        y = bottom + 5 * u
        for row in itertools.batched(tree.branches, across):
            for n, b in enumerate(row):
                cards.draw(d, b, n * (cards.w + 1.5 * u), y)
            y += max(cards.height(b) for b in row) + 1.5 * u
    return d.fit(margin=2 * u)


__all__ = ["FLOW_COLORS", "MAX_CIRCLES", "STATUS_COLORS", "branch_diagram", "branch_plan",
           "branch_section", "tray_node_plan"]  # fmt: skip
