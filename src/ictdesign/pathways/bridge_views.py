"""A cable bridge drawn to scale: its plan and a section along each tray (#994).

``drawing`` takes a ``bridges.Bridge``. The plan shows the plate in its cross fitting, the
routing spools and every flow, dashed where it runs under the plate. Section A-A is cut along the
tray that runs west to east and B-B along the other, through the middle of the fitting, so cables
that turn at a corner show in the plan alone. The cables on top climb in an S-curve: they bend up
off the tray's floor as gently as they bend down from the plate. A bridge with a kit is drawn with
the kit's rolled edge and posts. A table gives each side's fill
against its limit.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.bridges import Cross, Flow, propose
>>> cords = CableLine.custom(3.0, 2400, label="MPO cord", min_bend_radius_mm=30)
>>> got = propose(Cross("Row 3", 762, 762, 152.4, 304.8),
...               [Flow("Row cords", cords, "west", "east"),
...                Flow("Backbone cords", cords, "north", "south")])
>>> d = drawing(got.bridge)
>>> d.title
'Cable bridge in Row 3'
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..draw import Circle, Dim, Drawing, Line, Polygon, Polyline, Rect, Text, text_width
from ..draw.chart import PALETTE
from ..draw.drawing import INK, MUTED
from .bridge_kits import BridgeKit
from .bridges import ARMS, Bridge, Flow, Spool

__all__ = ["drawing"]

PLATE, TRAY, POST = "#8d99a6", "#f1f3f5", "#1b1b1b"
_MOST_LINES = 5  # a flow in plan is this many lines at most: the key says how many cables it is
_CLIMB = math.radians(45)  # the steepest that cables run up to the plate
_MOST_CIRCLES = 300  # past this, cables cut in section are drawn as the room they take
Way = tuple[str, str]
Points = list[tuple[float, float]]


def drawing(bridge: Bridge, *, title: str = "", text_mm: float = 42.0) -> Drawing:
    """A bridge in plan and in two sections, all at the same scale.

    Parameters
    ----------
    bridge
        The bridge.
    title
        The drawing's title; the cross's name when left out.
    text_mm
        The text size, at full size.

    Returns
    -------
    Drawing
        The drawing, the middle of the fitting in plan at (0, 0).
    """
    title = title or f"Cable bridge in {bridge.cross.name}"
    d = Drawing(title=title, units="mm", stroke=text_mm * 0.05, font=text_mm * 0.8)
    colors = {f: PALETTE[i % len(PALETTE)] for i, f in enumerate(bridge.flows)}
    past = max(
        text_mm * 7, _landing(bridge) + text_mm * 3 + bridge.past_tray_mm - bridge.cross.radius_mm
    )  # a length of each tray
    far_x, far_y = (r + past for r in bridge.cross.reach_mm)
    _plan(d, bridge, colors, far_x, far_y, text_mm)
    d.add(Text(-far_x, -far_y - text_mm * 6.8, title, text_mm * 1.4, anchor="start"))
    high = bridge.under_mm + bridge.thickness_mm + bridge.over_mm
    foot = far_y + text_mm * 8 + max(high, bridge.cross.depth_mm)
    right = far_x + text_mm * 11 + far_y
    _section(d, bridge, colors, ("west", "east"), "A", 0, foot, far_x, text_mm)
    _section(d, bridge, colors, ("north", "south"), "B", right, foot, far_y, text_mm)
    _key(d, bridge, colors, far_x + text_mm * 11, -far_y, text_mm)
    d.fit(text_mm * 1.5)
    return d


def _round(corner: tuple[int, int], x: float, y: float, r: float, far_x: float,
           far_y: float) -> Points:  # fmt: skip
    """A line along one arm, round a corner's center ``(x, y)`` at radius ``r``, on the side toward
    the middle, and out along the other arm."""
    sx, sy = corner
    arc = [(x - sx * r * math.sin(t), y - sy * r * math.cos(t))
           for t in (math.radians(a) for a in range(0, 91, 6))]  # fmt: skip
    return [(sx * far_x, arc[0][1]), *arc, (arc[-1][0], sy * far_y)]


def _corners(bridge: Bridge, far_x: float, far_y: float, r: float) -> list[Points]:
    """Lines between the arms, each round its corner at radius ``r``: the rails, or the plate."""
    x, y = _reach(bridge, r)
    return [_round((sx, sy), sx * x, sy * y, r, far_x, far_y)
            for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]  # fmt: skip


def _reach(bridge: Bridge, past_mm: float) -> tuple[float, float]:
    """How far from the center a line past the trays' sides is, along each tray."""
    return bridge.cross.backbone_width_mm / 2 + past_mm, bridge.cross.row_width_mm / 2 + past_mm


def _ring(corners: list[Points]) -> Points:
    """The corners joined into one outline."""
    a, b, c, e = corners
    return [*a, *b[::-1], *c, *e[::-1]]


def _spread(n: int, lo: float, hi: float, od: float) -> list[float]:
    """Where up to ``_MOST_LINES`` of ``n`` cables run between two edges."""
    n = min(n, _MOST_LINES)
    step = min(max(od * 1.6, (hi - lo) / 12), (hi - lo) / (n + 1))
    return [(lo + hi) / 2 + step * (i - (n - 1) / 2) for i in range(n)]


def _lines(bridge: Bridge, f: Flow, far_x: float, far_y: float) -> list[Points]:
    """A flow's cables in plan."""
    od = f.cable.od_mm
    if f.corner is None:
        lo, hi = bridge.clear_mm(f.a) if f.side == "over" else (
            -bridge.cross.width_mm(f.a) / 2, bridge.cross.width_mm(f.a) / 2)  # fmt: skip
        flat = ARMS[f.a][1] == 0
        # two flows that go the same way on the same side run side by side
        same = [g for g in bridge.on(f.side) if g.straight and (ARMS[g.a][1] == 0) == flat]
        i, wide = next(i for i, g in enumerate(same) if g is f), (hi - lo) / len(same)
        at = _spread(f.cable.count, lo + i * wide, lo + (i + 1) * wide, od)
        return [[(-far_x, v), (far_x, v)] if flat else [(v, -far_y), (v, far_y)] for v in at]
    sx, sy = f.corner
    x, y = bridge.cross.reach_mm
    posts = [s for s in bridge.spools if s.corner == f.corner] if f.side == "over" else []
    post = posts[0] if posts else Spool(sx * x, sy * y, bridge.cross.radius_mm)
    step = max(od * 1.6, 12.0)
    return [_round(f.corner, post.x_mm, post.y_mm, post.radius_mm + od / 2 + i * step, far_x, far_y)
            for i in range(min(f.cable.count, _MOST_LINES))]  # fmt: skip


def _plan(d: Drawing, bridge: Bridge, colors: dict[Flow, str], far_x: float, far_y: float,
          text: float) -> None:  # fmt: skip
    cross = bridge.cross
    x, y = cross.reach_mm
    past = bridge.past_tray_mm
    px, py = _reach(bridge, past)
    rails = _corners(bridge, far_x, far_y, cross.radius_mm)
    d.add(Polygon(tuple(_ring(rails)), fill=TRAY, stroke=None, title="Tray"))

    def draw(f: Flow, dash: bool) -> None:
        for pts in _lines(bridge, f, far_x, far_y):
            d.add(Polyline(tuple(pts), stroke=colors[f], width=max(f.cable.od_mm, text * 0.09),
                           dash=dash or None, title=f"{f.name}, {f.side} the plate"))  # fmt: skip

    for f in bridge.on("under"):
        draw(f, False)
    plate = tuple(_ring(_corners(bridge, px, py, past)))
    d.add(Polygon(plate, fill=PLATE, stroke=INK, title="Plate"))
    curl = _run_out(bridge)
    for sign in (-1, 1):  # where the plate starts to curve down
        a, b = cross.backbone_width_mm / 2, cross.row_width_mm / 2
        for edge in (((sign * (px - curl), -b), (sign * (px - curl), b)),
                    ((-a, sign * (py - curl)), (a, sign * (py - curl)))):  # fmt: skip
            d.add(Polyline(edge, stroke="#ffffff", title="Curved edge"))
    for f in bridge.on("under"):
        draw(f, True)
    for f in bridge.on("over"):
        draw(f, False)
    for i, s in enumerate(bridge.spools, 1):
        at, r, says = (s.x_mm, s.y_mm), s.radius_mm, f"spool {i}, R{s.radius_mm:g}"
        if bridge.kit:
            at, r = bridge.posts[i - 1], bridge.kit.post_head_mm / 2
            says = f"post {i}, cables R{s.radius_mm:g}"
            d.add(Circle(*at, r, fill="#ffffff", stroke=INK, title=f"Head of post {i}"))
            d.add(Circle(*at, bridge.kit.post_width_mm / 2, fill=POST, title=f"Post {i}"))
        else:
            d.add(Circle(*at, r, fill=POST, stroke="#ffffff",
                         title=f"Spool {i}, {r:g} mm radius"))  # fmt: skip
        sx, sy = s.corner
        lx, ly = sx * (x + text), sy * (y + text * 0.6)
        far = math.dist((lx, ly), at)
        ux, uy = (lx - at[0]) / far, (ly - at[1]) / far
        d.add(Line(lx, ly, at[0] + ux * r, at[1] + uy * r, stroke=INK, arrow="end"))
        d.add(Text(lx + sx * text * 0.3, ly + sy * text * 0.6, says, text * 0.85,
                   anchor="start" if sx > 0 else "end"))  # fmt: skip
    for pts in rails:
        d.add(Polyline(tuple(pts), stroke=INK, width=text * 0.12, title="Rail"))
    for arm, (ax, ay) in ARMS.items():
        d.add(Text(ax * (far_x + text * 0.8), ay * (far_y + text * 0.8), arm[0].upper(), text,
                   color=MUTED))  # fmt: skip
    left, half = -far_x + text * 2, cross.row_width_mm / 2
    d.add(Dim(left, -half, left, half, f"{2 * half:,.0f}", -text * 5.8, vertical=True))
    d.add(Dim(-cross.backbone_width_mm / 2, -far_y + text, cross.backbone_width_mm / 2,
              -far_y + text, f"{cross.backbone_width_mm:,.0f}", text * 4.6))  # fmt: skip
    for name, (ax, ay) in (("A", (1, 0)), ("B", (0, 1))):  # where the sections are cut
        for sign in (-1, 1):
            ex, ey = sign * ax * (far_x + text * 2.2), sign * ay * (far_y + text * 2.2)
            d.add(Text(ex, ey, name, text * 1.1))


def _run_out(bridge: Bridge) -> float:
    """How far in from its end the plate starts to curve down."""
    return bridge.edge_radius_mm * math.sin(_roll(bridge))


def _roll(bridge: Bridge) -> float:
    """The angle its edge curves through: as far as a kit's edge drops, or to the tray's floor."""
    r, drop = bridge.edge_radius_mm, bridge.under_mm + bridge.thickness_mm
    if bridge.kit:
        drop = min(drop, bridge.kit.edge_drop_mm)
    return math.acos(max(0.0, 1 - drop / r))


def _plate(bridge: Bridge, reach: float) -> Points:
    """The plate's top, from one end of the section to the other, in heights above the tray's
    floor."""
    r, top = bridge.edge_radius_mm, bridge.under_mm + bridge.thickness_mm
    turn = _roll(bridge)
    start = reach - _run_out(bridge)
    half = [(start + r * math.sin(turn * i / 10), top - r + r * math.cos(turn * i / 10))
            for i in range(11)]  # fmt: skip
    if r < top and not bridge.kit:
        half.append((reach, 0.0))
    return [(-x, z) for x, z in half[::-1]] + half


def _layers(bridge: Bridge, f: Flow) -> int:
    """How many layers a flow lies in, side by side across its tray."""
    per = max(1, int(bridge.cross.width_mm(f.a) / f.cable.od_mm))
    return math.ceil(f.cable.count / per)


def _crest_radius(bridge: Bridge) -> float:
    """How gently the lowest cable bends down from the plate: round its edge, or free of a kit's
    small one, as wide as the climb is high and no tighter than any cable on top allows."""
    if not bridge.kit:
        return bridge.edge_radius_mm
    needs = (f.bend_radius_mm or 0.0 for f in bridge.on("over"))
    return max(bridge.under_mm + bridge.thickness_mm, bridge.edge_radius_mm, *needs, 0.0)


def _foot_radius(bridge: Bridge) -> float:
    """How gently the lowest cable bends up off the tray's floor. The cables stacked on it bend
    tighter, the top one as those over the plate do."""
    deep = sum(_layers(bridge, f) * f.cable.od_mm for f in bridge.on("over") if f.straight)
    return _crest_radius(bridge) + deep


def _climb(bridge: Bridge) -> tuple[float, float]:
    """The slope of the climb where it is steepest, and the length that runs straight at that slope
    between the bend at the floor and the bend at the plate."""
    top, both = bridge.under_mm + bridge.thickness_mm, _crest_radius(bridge) + _foot_radius(bridge)
    slope = min(_CLIMB, math.acos(max(0.0, 1 - top / both)))
    return slope, max(0.0, top - both * (1 - math.cos(slope))) / math.sin(slope)


def _landing(bridge: Bridge) -> float:
    """How far past the end of the plate the cables on top reach the tray's floor."""
    slope, run = _climb(bridge)
    both = _crest_radius(bridge) + _foot_radius(bridge)
    return both * math.sin(slope) + run * math.cos(slope) - _run_out(bridge)


def _over(bridge: Bridge, reach: float, far: float, up: float) -> Points:
    """A cable ``up`` above the plate, from one end of the section to the other: an S-curve up from
    the tray's floor, over the plate, and down again."""
    r, foot = _crest_radius(bridge), _foot_radius(bridge)
    top, start = bridge.under_mm + bridge.thickness_mm, reach - _run_out(bridge)
    slope, _ = _climb(bridge)
    down = reach + _landing(bridge)
    turns = [slope * i / 12 for i in range(13)]
    half = [(start + (r + up) * math.sin(t), top - r + (r + up) * math.cos(t)) for t in turns]
    half += [(down - (foot - up) * math.sin(t), foot - (foot - up) * math.cos(t))
             for t in turns[::-1]]  # fmt: skip
    half.append((far, up))
    return [(-x, z) for x, z in half[::-1]] + half


def _section(d: Drawing, bridge: Bridge, colors: dict[Flow, str], way: Way, name: str, x0: float,
             foot: float, far: float, text: float) -> None:  # fmt: skip
    cross, flat = bridge.cross, way[0] == "west"
    reach = _reach(bridge, bridge.past_tray_mm)[0 if flat else 1]
    half = (cross.backbone_width_mm if flat else cross.row_width_mm) / 2  # of the tray that is cut

    def at(pts: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        return tuple((x0 + x, foot - z) for x, z in pts)

    d.add(Rect(x0 - far, foot - cross.depth_mm, 2 * far, cross.depth_mm, fill=TRAY, stroke=None))
    top = bridge.under_mm + bridge.thickness_mm
    mid = [(x, max(0.0, z - bridge.thickness_mm / 2)) for x, z in _plate(bridge, reach)]
    d.add(Polyline(at(mid), stroke=INK, width=bridge.thickness_mm, title="Plate"))
    for side in ("under", "over"):
        z = 0.0 if side == "under" else top
        base = z
        here = [f for f in bridge.on(side) if f.straight]
        for f in sorted(here, key=lambda f: f.a in way):  # cut cables lie below those along it
            od, n = f.cable.od_mm, f.cable.count
            per = max(1, int(cross.width_mm(f.a) / od))
            rows = _layers(bridge, f)
            says = f"{f.name}, {side} the plate"
            color = colors[f]
            if f.a in way or f.b in way:
                for i in range(rows):
                    up = z - base + od * (i + 0.5)
                    pts = ([(-far, up), (far, up)] if side == "under"
                           else _over(bridge, reach, far, up))  # fmt: skip
                    d.add(Polyline(at(pts), stroke=color, width=od * 0.9, title=says))
            elif n <= _MOST_CIRCLES:
                pitch = 2 * half / min(n, per)
                for i in range(n):
                    row, k = divmod(i, per)
                    d.add(Circle(x0 - half + pitch * (k + 0.5), foot - z - od * (row + 0.5), od / 2,
                                 fill=color, title=says))  # fmt: skip
            else:
                d.add(Rect(x0 - half, foot - z - rows * od, 2 * half, rows * od, fill=color,
                           title=says))  # fmt: skip
            z += rows * od
        room = base + bridge.height_mm(side) - z
        if here and room > text:
            says = f"{sum(f.cable.count for f in here):,} cables, {z - base:.0f} mm deep"
            up = min(room / 2, text)
            if side == "over" and bridge.kit:  # clear of its posts, which aren't tall
                up = room + text
            d.add(Text(x0, foot - z - up, says, text * 0.8))
    d.add(Line(x0 - far, foot, x0 + far, foot, stroke=INK, width=text * 0.12, title="Tray floor"))
    d.add(Line(x0 - far, foot - cross.depth_mm, x0 + far, foot - cross.depth_mm, stroke=INK,
               title="Top of rail"))  # fmt: skip
    if bridge.kit:
        for px, py in dict.fromkeys(bridge.posts):
            _post(d, bridge.kit, x0 + (px if flat else py), foot - top)
    else:
        for s in bridge.spools:
            c, high = x0 + (s.x_mm if flat else s.y_mm), bridge.over_mm
            d.add(Rect(c - s.radius_mm, foot - top - high, 2 * s.radius_mm, high, fill=None,
                       stroke=INK, dash=True, title="Spool, past the cut"))  # fmt: skip
    x = x0 + far + text
    for lo, hi, what in ((0, bridge.under_mm, "under"), (top, top + bridge.over_mm, "over")):
        d.add(Line(x, foot - lo, x, foot - hi, stroke=MUTED, arrow="both"))
        d.add(Text(x + text * 0.6, foot - (lo + hi) / 2, f"{hi - lo:.1f} {what}", text * 0.8,
                   color=MUTED, anchor="start"))  # fmt: skip
    d.add(Dim(x0 - far, foot, x0 - far, foot - cross.depth_mm, f"{cross.depth_mm:.1f}",
              -text * 1.5, vertical=True))  # fmt: skip
    d.add(Text(x0, foot + text * 1.8, f"{name}-{name}, along the tray from {way[0]} to {way[1]}",
               text * 1.1))  # fmt: skip


def _post(d: Drawing, kit: BridgeKit, x: float, y: float) -> None:
    """A kit's post standing on the plate at ``(x, y)``, past the cut."""
    high, head = kit.post_height_mm, kit.post_width_mm / 4
    for wide, lo, hi in (
        (kit.post_width_mm, 0.0, high - head),
        (kit.post_head_mm, high - head, high),
    ):
        d.add(Rect(x - wide / 2, y - hi, wide, hi - lo, fill=None, stroke=INK, dash=True,
                   title="Post, past the cut"))  # fmt: skip


def _key(d: Drawing, bridge: Bridge, colors: dict[Flow, str], x: float, y: float,
         text: float) -> None:  # fmt: skip
    """The flows, the plate's sizes, and each side's fill."""
    for f in bridge.flows:
        d.add(Line(x, y, x + text * 2, y, stroke=colors[f], width=text * 0.3))
        d.add(Text(x + text * 2.6, y, f"{f.name}: {f.cable.count:,} of {f.cable.od_mm:g} mm, "
                   f"{f.a} to {f.b}, {f.side} the plate", text, anchor="start"))  # fmt: skip
        y += text * 1.7
    y += text * 0.6
    says = (
        f"Plate {bridge.thickness_mm:g} mm thick, {bridge.under_mm:.1f} mm under it, "
        f"{bridge.over_mm:.1f} mm over it; edges round {bridge.edge_radius_mm:.0f} mm"
    )
    d.add(Text(x, y, says, text, anchor="start"))
    if bridge.kit:
        y += text * 1.7
        says = (f"{bridge.kit.maker} {bridge.kit.part}: posts {bridge.kit.post_height_mm:g} mm "
                "tall; sizes estimated from its sheet")  # fmt: skip
        d.add(Text(x, y, says, text, anchor="start"))
    y += text * 2.4
    rows = [("Side", "Place", "Cables", "Fill", "Limit")]
    rows += [(f.side.capitalize(), f.place, f"{f.cables:,}", f"{f.fill_pct:.1f} %",
              f"{f.limit_pct:.0f} %") for f in bridge.fills()]  # fmt: skip
    wide = [max(text_width(r[k], text) for r in rows) + text * 1.6 for k in range(5)]
    for i, row in enumerate(rows):
        across = x
        for k, cell in enumerate(row):
            right = k > 1
            at = across + (wide[k] - text * 1.6 if right else 0)
            color, anchor = MUTED if i == 0 else INK, "end" if right else "start"
            d.add(Text(at, y, cell, text, color=color, anchor=anchor))
            across += wide[k]
        if i == 0:
            d.add(Line(x, y + text * 0.9, across - text * 1.6, y + text * 0.9, stroke=MUTED))
        y += text * (1.9 if i == 0 else 1.6)
