"""Drawings of an FTTH design (``network.pon.ftth``): the route plan along the streets, the PON
tree with each splitter's outputs and losses, and the spread of loss over the ONTs.

``route_plan`` draws the neighborhood at ``scale`` (1:5000 by default): parcels, street
centerlines with their names, the drops, each hub's distribution cables in its own color, the
F2 and F1 feeders (cables that share a street drawn side by side), the central office, splice
cases, hubs and FATs, a legend, a graphic scale and a north arrow. ``pon_tree`` draws one row
for each splitter, as its light travels: the OLT port, the F1 to its splice case, the F2 to
its hub, the splitter and its outputs, each output colored by its ONT's downstream margin, or
left gray when spare. ``loss_chart`` counts the ONTs by the most each loses, downstream and
upstream (``draw.chart``). Each carries the notice "© <year> ictdesign.dev · CC BY 4.0".

>>> from ictdesign.spaces.streets import neighborhood
>>> from ictdesign.network.pon.ftth import design
>>> d = design(neighborhood(parcels=120, seed=7))
>>> route_plan(d).title, pon_tree(d).title
('Route plan: 120 parcels', 'PON tree: 5 splitters on 1 OLT')
"""

from __future__ import annotations

import itertools
import math
import re
from typing import TYPE_CHECKING

from ...draw.drawing import INK, MUTED, Drawing, Layer
from ...draw.graph import PALETTE
from ...draw.shapes import Circle, Line, Meta, Polygon, Polyline, Rect, Text

if TYPE_CHECKING:
    from .budget import OntBudget
    from .ftth import FtthDesign

__all__ = ["route_plan", "pon_tree", "loss_chart", "splitter_sheet", "report", "report_pdf",
           "page_anchor", "MARGIN_COLORS", "USE_COLORS", "LAYERS"]  # fmt: skip

_PARCEL, STREET, SPARE = "#ece9e2", "#b9b6ad", "#d9d7d0"
RAIL, _CREEK = "#5d5a55", "#5b9bd5"
# lot fill by use (spaces.streets.USES)
USE_COLORS = {"residential": _PARCEL, "commercial": "#dfe6ef", "industrial": "#e6dfe9",
              "central office": "#cfcbc2"}  # fmt: skip
# the route plan's layers, each cabling level on its own (PDF optional content, DXF layers)
LAYERS = (("parcels", "Parcels", 8), ("streets", "Street centerlines", 9),
          ("streets/labels", "Street names", 9), ("cables", "Cables", 7),
          ("cables/f1", "F1 feeder", 7), ("cables/f2", "F2 feeder", 30),
          ("cables/distribution", "Distribution", 5), ("cables/drops", "Drops", 4),
          ("equipment", "Equipment", 7), ("equipment/co", "Central office", 7),
          ("equipment/splices", "Splice cases", 7), ("equipment/fdhs", "FDHs", 1),
          ("equipment/fats", "FATs", 3), ("equipment/labels", "Equipment labels", 7),
          ("features", "Rail and water", 8), ("pathways", "Pathways", 8),
          ("pathways/spans", "Pole line spans", 8), ("pathways/poles", "Poles", 8),
          ("legend", "Legend and notes", 7))  # fmt: skip
SPAN = "#7a7a7a"  # pole line spans and poles
FEEDER = {"F1": ("#1d1d1b", 0.9), "F2": ("#8b5a2b", 0.6)}
# downstream margin, dB: at least 3 dB, 0 to 3 dB, under 0
MARGIN_COLORS = (("3 dB or more", "#1baf7a"), ("0 to 3 dB", "#eda100"), ("under 0 dB", "#e34948"))


def _midway(pts) -> tuple[tuple[float, float], float]:
    """The middle of a polyline, and its direction there in degrees, turned to read upright."""
    total = sum(math.dist(a, b) for a, b in itertools.pairwise(pts))
    run = 0.0
    for a, b in itertools.pairwise(pts):
        step = math.dist(a, b)
        if run + step >= total / 2 and step:
            t = (total / 2 - run) / step
            turn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            if turn > 90:
                turn -= 180
            elif turn < -90:
                turn += 180
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), turn
        run += step
    return pts[0], 0.0


def _ticks(pts, every: float, half: float) -> list[tuple[tuple[float, float], ...]]:
    """Cross ties along a rail line: a short stroke square to it every ``every`` mm."""
    out: list[tuple[tuple[float, float], ...]] = []
    run, next_at = 0.0, every / 2
    for a, b in itertools.pairwise(pts):
        step = math.dist(a, b)
        while step and next_at <= run + step:
            t = (next_at - run) / step
            x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
            nx, ny = -(b[1] - a[1]) / step * half, (b[0] - a[0]) / step * half
            out.append(((x - nx, y - ny), (x + nx, y + ny)))
            next_at += every
        run += step
    return out


def _notice(year: str | None) -> str:
    from ...refsheets.layout import YEAR, notice

    return notice(year or YEAR)


def _offset(points, d: float) -> list[tuple[float, float]]:
    """A polyline moved ``d`` to its left, square at each corner (miter)."""
    if d == 0 or len(points) < 2:
        return list(points)
    out = []
    for i, p in enumerate(points):
        a = points[max(i - 1, 0)]
        b = points[min(i + 1, len(points) - 1)]
        if i in (0, len(points) - 1):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = math.hypot(dx, dy) or 1.0
            out.append((p[0] + dy / n * d, p[1] - dx / n * d))
            continue
        u = (p[0] - a[0], p[1] - a[1])
        v = (b[0] - p[0], b[1] - p[1])
        nu, nv = math.hypot(*u) or 1.0, math.hypot(*v) or 1.0
        n1 = (u[1] / nu, -u[0] / nu)
        n2 = (v[1] / nv, -v[0] / nv)
        m = (n1[0] + n2[0], n1[1] + n2[1])
        dot = 1 + n1[0] * n2[0] + n1[1] * n2[1]
        if dot < 0.1:
            out.append((p[0] + n1[0] * d, p[1] + n1[1] * d))
            continue
        out.append((p[0] + m[0] / dot * d, p[1] + m[1] / dot * d))
    return out


def route_plan(d: FtthDesign, *, scale: float = 5000, drops: bool = True, hub: str = "",
               year: str | None = None) -> Drawing:  # fmt: skip
    """The route plan of a design, at 1:``scale``, in mm on paper; with ``hub``, only that
    hub's area, cropped, with every FAT named.

    Parameters
    ----------
    d
        The design.
    scale
        The model length one paper length stands for.
    drops
        Whether to draw the drops.
    hub
        A hub's name, to draw its area alone.
    year
        The year of the notice; this release's when None.

    Returns
    -------
    Drawing
        The plan.
    """
    k = 1 / scale

    def pt(p) -> tuple[float, float]:
        return (round(p[0] * k, 3), round(p[1] * k, 3))

    items: list = []
    if hub and hub not in {h.name for h in d.fdhs}:
        from .classes import PonError

        raise PonError(f"{hub} is not a hub of the design.")
    for p in d.site.parcels:
        items.append(Polygon(tuple(pt(q) for q in p.outline), fill=USE_COLORS[p.use],
                             stroke="#d4d0c6",
                             width=0.08, layer="parcels", title=f"{p.id} {p.address}"))  # fmt: skip
    for s in d.site.streets:
        pts = tuple(pt(q) for q in s.points)
        if s.kind == "rail":
            items.append(Polyline(pts, stroke=RAIL, width=0.5, layer="features", title=s.name))
            items += [Polyline(tick, stroke=RAIL, width=0.15, layer="features")
                      for tick in _ticks(pts, 4.0, 0.9)]  # fmt: skip
        elif s.kind == "creek":
            items.append(Polyline(pts, stroke=_CREEK, width=0.8, layer="features", title=s.name))
        else:
            width = {"alley": 0.12, "local": 0.25}.get(s.kind, 0.45)
            items.append(Polyline(pts, stroke=STREET, width=width, dash=True, layer="streets",
                                  title=s.name))  # fmt: skip
    spans = [w for w in d.site.pathways if getattr(w, "kind", "") == "aerial"]
    for w in spans:
        items.append(Polyline(tuple(pt(q) for q in w.points), stroke=SPAN, width=0.12,
                              layer="pathways/spans", title=f"{w.name}: {w.a} to {w.b}, "
                              f"{w.length_m:.0f} m"))  # fmt: skip
    hue = {h.name: PALETTE[i % len(PALETTE)] for i, h in enumerate(d.fdhs)}
    fat_hub = {f.name: f.fdh for f in d.fats}
    lanes: dict[str, int] = {}
    for c in d.cables:
        pts = tuple(pt(q) for q in c.points)
        if c.level == "drop":
            if drops:
                items.append(Polyline(tuple(pts), stroke=hue[fat_hub[c.a]], width=0.08,
                                      layer="cables/drops", title=c.name))  # fmt: skip
            continue
        if c.level == "distribution":
            owner = c.a
            while owner not in hue:  # a branch spliced onto a branch, back to its hub
                owner = next(x.a for x in d.cables if x.name == owner)
            items.append(Polyline(tuple(pts), stroke=hue[owner], width=0.35,
                                  layer="cables/distribution",
                                  title=f"{c.name}: {c.fibers} fibers"))  # fmt: skip
            continue
        color, width = FEEDER[c.level]
        lane = max((lanes.get(e.key + c.level, 0) for e in c.edges), default=0)
        for e in c.edges:
            lanes[e.key + c.level] = lane + 1
        shift = lane * (width + 0.2) * (1 if c.level == "F1" else -1)
        items.append(
            Polyline(
                tuple(_offset(pts, shift)),
                stroke=color,
                width=width,
                layer=f"cables/{c.level.lower()}",
                title=f"{c.name}: {c.fibers} fibers, {c.length_m:.0f} m",
            )
        )
    for p in d.site.poles:
        x, y = pt((p.x_mm, p.y_mm))
        items.append(Circle(x, y, 0.22, fill=SPAN, stroke=SPAN, width=0.05,
                            layer="pathways/poles", title=p.tag))  # fmt: skip
    for f in d.fats:
        x, y = pt(f.point)
        items.append(
            Circle(
                x,
                y,
                0.45,
                fill="#ffffff",
                stroke=hue[f.fdh],
                width=0.18,
                layer="equipment/fats",
                title=f"{f.name}: {len(f.parcels)} drops",
            )
        )
        if hub and f.fdh == hub:
            items.append(Text(x, y + 0.9, f"{f.name.split('-')[1]} ({len(f.parcels)})", 1.1,
                              color=INK, valign="top", halo="#ffffff",
                              layer="equipment/labels"))  # fmt: skip
    for h in d.fdhs:
        x, y = pt(h.point)
        items.append(Rect(x - 1.6, y - 1.0, 3.2, 2.0, fill=hue[h.name], stroke=INK, width=0.2,
                          layer="equipment/fdhs", title=h.name))  # fmt: skip
        items.append(Text(x, y - 2.0, h.name, 1.8, color=INK, valign="bottom", halo="#ffffff",
                          layer="equipment/labels"))  # fmt: skip
    for s in d.splice_cases:
        x, y = pt(s.point)
        items.append(Polygon(((x, y - 1.3), (x + 1.3, y), (x, y + 1.3), (x - 1.3, y)),
                             fill="#ffffff", stroke=INK, width=0.25, layer="equipment/splices",
                             title=s.name))  # fmt: skip
        items.append(Text(x + 1.8, y + 1.8, s.name, 1.8, color=INK, anchor="start", valign="top",
                          halo="#ffffff", layer="equipment/labels"))  # fmt: skip
    co = next(b for b in d.site.buildings if b.name == "CO") if any(
        b.name == "CO" for b in d.site.buildings) else None  # fmt: skip
    if co is not None:
        pts = tuple(pt(q) for q in co.footprint)
        items.append(Polygon(pts, fill=INK, stroke=INK, width=0.2, layer="equipment/co",
                             title="Central office"))  # fmt: skip
        cx = sum(p[0] for p in pts) / len(pts)
        cy = max(p[1] for p in pts)
        items.append(Text(cx, cy + 1.2, "CO", 2.2, color=INK, valign="top",
                          layer="equipment/labels"))  # fmt: skip
    for s in d.site.streets:  # names last, over the cables, along the street's middle
        if s.kind == "alley":
            continue
        (x, y), turn = _midway([pt(q) for q in s.points])
        items.append(Text(x, y, s.name.upper(), 1.4,
                          color=_CREEK if s.kind == "creek" else MUTED, rotate=round(turn, 1),
                          halo="#ffffff", layer="streets/labels"))  # fmt: skip
    layers = {name: Layer(color=aci, label=label) for name, label, aci in LAYERS}
    dr = Drawing(title=f"Route plan: {hub or f'{len(d.onts)} parcels'}", stroke=0.2, layers=layers)
    if hub:
        from ...draw.shapes import Group

        served = {pid for f in d.fats if f.fdh == hub for pid in f.parcels}
        corners = [pt(q) for p in d.site.parcels if p.id in served for q in p.outline]
        x0, y0 = min(q[0] for q in corners) - 6, min(q[1] for q in corners) - 6
        x1, y1 = max(q[0] for q in corners) + 6, max(q[1] for q in corners) + 6
        items = [Group(tuple(it for it in items if _near(it, (x0, y0, x1, y1))),
                       clip=(x0, y0, x1 - x0, y1 - y0))]  # fmt: skip
        dr.add(*items)
        dr.view = (x0, y0, x1 - x0, y1 - y0)
    else:
        dr.add(*items)
        dr.fit(8)
    x, y, w, height = dr.view
    foot = y + height + 3
    lx = x + 4

    def room(need: float) -> None:
        nonlocal lx, foot
        if lx + need > x + w:
            lx, foot = x + 4, foot + 4

    for label, color, width in (("F1 feeder", *FEEDER["F1"]), ("F2 feeder", *FEEDER["F2"]),
                                ("Distribution (color by hub)", PALETTE[0], 0.35),
                                ("Drop", PALETTE[0], 0.08),
                                ("Street centerline", STREET, 0.3),
                                ("Rail line", RAIL, 0.5), ("Creek", _CREEK, 0.8),
                                *((("Pole line span", SPAN, 0.12),) if spans else ())):  # fmt: skip
        room(14 + 1.15 * len(label))
        dr.add(Line(lx, foot, lx + 8, foot, stroke=color, width=width, layer="legend",
                    dash=label.startswith("Street")))  # fmt: skip
        dr.add(Text(lx + 10, foot, label, 2.0, color=INK, anchor="start", layer="legend"))
        lx += 14 + 1.15 * len(label)
    for kind, label in (("fdh", "FDH"), ("splice", "Splice case"), ("fat", "FAT"),
                        *((("pole", "Pole"),) if d.site.poles else ())):  # fmt: skip
        room(8 + 1.15 * len(label))
        shape: Rect | Polygon | Circle
        if kind == "fdh":
            shape = Rect(
                lx, foot - 1, 3.2, 2, fill=PALETTE[0], stroke=INK, width=0.2, layer="legend"
            )
        elif kind == "splice":
            shape = Polygon(((lx + 1.3, foot - 1.3), (lx + 2.6, foot), (lx + 1.3, foot + 1.3),
                             (lx, foot)), fill="#ffffff", stroke=INK, width=0.25,
                            layer="legend")  # fmt: skip
        elif kind == "pole":
            shape = Circle(lx + 1.3, foot, 0.3, fill=SPAN, stroke=SPAN, width=0.05,
                           layer="legend")  # fmt: skip
        else:
            shape = Circle(
                lx + 1.3, foot, 0.45, fill="#ffffff", stroke=PALETTE[0], width=0.18, layer="legend"
            )
        dr.add(shape, Text(lx + 4.5, foot, label, 2.0, color=INK, anchor="start",
                           layer="legend"))  # fmt: skip
        lx += 8 + 1.15 * len(label)
    for use in ("residential", "commercial", "industrial", "central office"):
        label = f"{use.capitalize()} lot"
        room(8 + 1.15 * len(label))
        dr.add(Rect(lx, foot - 1, 3.2, 2, fill=USE_COLORS[use], stroke="#d4d0c6", width=0.1,
                    layer="legend"),
               Text(lx + 4.5, foot, label, 2.0, color=INK, anchor="start",
                    layer="legend"))  # fmt: skip
        lx += 8 + 1.15 * len(label)
    # a graphic scale about a third of the width, and a north arrow (y runs south: north up)
    bar_m = max((m for m in (50, 100, 200, 400, 800) if m * 1000 * k <= w / 3), default=50)
    sx, sy = x + 14, foot + 6
    seg = bar_m / 4 * 1000 * k
    for i in range(4):
        dr.add(Rect(sx + i * seg, sy, seg, 1.0, fill=INK if i % 2 == 0 else "#ffffff",
                    stroke=INK, width=0.15, layer="legend"))  # fmt: skip
        dr.add(Text(sx + i * seg, sy + 1.8, f"{i * bar_m // 4}", 1.6, color=INK, valign="top",
                    layer="legend"))  # fmt: skip
    dr.add(Text(sx + 4 * seg, sy + 1.8, f"{bar_m} m", 1.6, color=INK, valign="top",
                layer="legend"))  # fmt: skip
    dr.add(Text(sx - 2, sy + 0.5, f"1:{scale:g}", 2.0, color=INK, anchor="end", layer="legend"))
    nx, ny = sx + 4 * seg + 16, sy + 3
    dr.add(Polygon(((nx, ny - 4), (nx + 1.5, ny + 1), (nx, ny), (nx - 1.5, ny + 1)), fill=INK,
                   stroke=INK, width=0.1, layer="legend"),
           Text(nx, ny - 4.6, "N", 2.0, color=INK, valign="bottom", layer="legend"))  # fmt: skip
    counts = (f"{len(d.onts)} ONTs · {len(d.fats)} FATs · {len(d.fdhs)} FDHs · "
              f"{len(d.splice_cases)} splice cases · {len(d.splitters)} splitters · "
              f"{d.olts} OLTs")  # fmt: skip
    if hub:
        it = next(x for x in d.fdhs if x.name == hub)
        mine = sum(len(f.parcels) for f in d.fats if f.fdh == hub)
        counts = (f"{hub}: {mine} ONTs · {len(it.fats)} FATs · {len(it.splitters)} splitters · "
                  f"fed from {it.splice_case}")  # fmt: skip
    dr.add(Text(x + 4, sy + 7, counts, 2.0, color=INK, anchor="start", layer="legend"))
    note = (
        "Routes run pole to pole along the pole lines' spans; drops leave the strand at each FAT."
        if d.guide == "aerial"
        else "Routes follow street centerlines."
    )
    dr.add(Text(x + 4, sy + 11, note, 1.6, color=MUTED, anchor="start", layer="legend"),
           Text(x + 4, sy + 14, _notice(year), 1.6, color=MUTED, anchor="start",
                layer="legend"))  # fmt: skip
    dr.view = (x - 2, y - 2, w + 4, sy + 17 - y)
    return dr


def _near(it, box) -> bool:
    """Whether a shape has a point in ``box`` (x0, y0, x1, y1), or its line crosses it."""
    x0, y0, x1, y1 = box
    if hasattr(it, "points"):
        pts = it.points
    elif hasattr(it, "cx"):
        pts = ((it.cx, it.cy),)
    else:
        pts = ((it.x, it.y),)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return max(xs) >= x0 and min(xs) <= x1 and max(ys) >= y0 and min(ys) <= y1


# The PON tree's layers, bottom to top: its labels go over the boxes they name.
_TREE_LAYERS = ("fibers", "attenuators", "splitters", "outputs", "sites", "legend", "labels")


def _margin_color(margin_db: float) -> str:
    if margin_db >= 3:
        return MARGIN_COLORS[0][1]
    return MARGIN_COLORS[1][1] if margin_db >= 0 else MARGIN_COLORS[2][1]


def pon_tree(d: FtthDesign, budgets: dict[str, OntBudget] | None = None, *,
             year: str | None = None, links: bool = False) -> Drawing:  # fmt: skip
    """The PON tree: a row for each splitter from its OLT port (and its attenuator) through
    its F1, splice case, F2 and hub to its outputs, each output colored by its ONT's
    downstream margin (spare outputs gray), with the worst loss and margin of the splitter's
    ONTs.

    Parameters
    ----------
    d
        The design.
    budgets
        The ONTs' budgets, from ``d.budgets()`` when None.
    year
        The year of the notice; this release's when None.

    Returns
    -------
    Drawing
        The tree, in mm on paper.
    """
    b = budgets if budgets is not None else d.budgets()
    row, top = 6.0, 14.0
    cols = {"olt": 0.0, "sc": 58.0, "fdh": 98.0, "split": 138.0, "outs": 170.0}
    cable_of = {c.b: c for c in d.cables if c.level in ("F1", "F2")}
    hub = {h.name: h for h in d.fdhs}
    items: list = []
    head = [(cols["olt"], "OLT port"), (cols["olt"] + 22, "Attenuator"),
            (cols["olt"] + 38, "F1 to splice case"),
            (cols["sc"], "Splice case"), (cols["sc"] + 18, "F2 to hub"), (cols["fdh"], "Hub"),
            (cols["split"], "Splitter"), (cols["outs"], f"1:{d.split} outputs, by ONT margin"),
            (cols["outs"] + d.split * 2.2 + 4, "Worst ONT: loss / margin down")]  # fmt: skip
    for x, t in head:
        items.append(Text(x, top - 4, t, 2.0, color=MUTED, anchor="start", layer="labels"))
    spans: dict[str, list[float]] = {}
    for i, s in enumerate(d.splitters):
        y = top + i * row + row / 2
        h = hub[s.fdh]
        sc = h.splice_case
        spans.setdefault(s.olt_port.split("/")[0], []).append(y)
        spans.setdefault(sc, []).append(y)
        spans.setdefault(h.name, []).append(y)
        items.append(Line(cols["olt"] + 22, y, cols["split"], y, stroke=INK, width=0.25,
                          layer="fibers"))  # fmt: skip
        items.append(Text(cols["olt"] + 21, y, s.olt_port.split("/")[1], 1.8, color=INK,
                          anchor="end", layer="labels"))  # fmt: skip
        if s.attenuator_db:
            items.append(Rect(cols["olt"] + 24, y - 1.6, 9, 3.2, fill="#fff4e0", stroke=INK,
                              width=0.2, rx=0.4, layer="attenuators",
                              title=f"{s.attenuator_db:g} dB attenuator"))  # fmt: skip
            items.append(Text(cols["olt"] + 28.5, y, f"{s.attenuator_db:g} dB", 1.6, color=INK,
                              layer="labels"))  # fmt: skip
        go = Meta(href=f"#{page_anchor(s.name)}") if links else Meta()
        items.append(Rect(cols["split"], y - 2.2, 26, 4.4, fill="#ffffff", stroke=INK,
                          width=0.25, rx=0.6, layer="splitters", title=s.name,
                          meta=go))  # fmt: skip
        items.append(Text(cols["split"] + 13, y, s.name.split("/")[1] + f" 1:{d.split}", 1.8,
                          color=INK, layer="labels"))  # fmt: skip
        for k in range(d.split):
            x = cols["outs"] + k * 2.2
            if k < len(s.onts):
                o = s.onts[k]
                fill = _margin_color(b[o].downstream.sensitivity_margin_db)
                title = f"{o}: {b[o].downstream.max_loss_db:.2f} dB"
            else:
                fill, title = SPARE, "spare output"
            items.append(Rect(x, y - 1.6, 1.8, 3.2, fill=fill, stroke=None, layer="outputs",
                              title=title))  # fmt: skip
        worst = max(s.onts, key=lambda o: b[o].downstream.max_loss_db)
        wb = b[worst].downstream
        items.append(Text(cols["outs"] + d.split * 2.2 + 4, y,
                          f"{wb.max_loss_db:.1f} dB / {wb.sensitivity_margin_db:.1f} dB", 1.8,
                          color=INK, anchor="start", layer="labels"))  # fmt: skip
    for name, ys in spans.items():
        y0, y1 = min(ys) - row / 2 + 0.6, max(ys) + row / 2 - 0.6
        if name.startswith("OLT"):
            x, w, fill = cols["olt"], 16.0, "#1d1d1b"
            label, color = name, "#ffffff"
        elif name.startswith("SC"):
            x, w, fill = cols["sc"], 14.0, "#ffffff"
            f1 = cable_of[name]
            label, color = name, INK
            items.append(Text(cols["olt"] + 46, (y0 + y1) / 2 - 1.0,
                              f"{f1.name} · {f1.fibers}F · {f1.length_m:.0f} m", 1.8, color=INK,
                              halo="#ffffff", layer="labels"))  # fmt: skip
        else:
            x, w, fill = cols["fdh"], 14.0, PALETTE[[h.name for h in d.fdhs].index(name)
                                                    % len(PALETTE)]  # fmt: skip
            f2 = cable_of[name]
            label, color = name, INK
            items.append(Text(cols["sc"] + 27, (y0 + y1) / 2 - 1.0,
                              f"{f2.name} · {f2.fibers}F · {f2.length_m:.0f} m", 1.8, color=INK,
                              halo="#ffffff", layer="labels"))  # fmt: skip
        to = (
            "#ip-v4"
            if name.startswith("OLT")
            else "#route-plan"
            if name.startswith("SC")
            else f"#{page_anchor('plan-' + name)}"
        )
        items.append(Rect(x, y0, w, y1 - y0, fill=fill, stroke=INK, width=0.3, rx=0.8,
                          layer="sites", title=name,
                          meta=Meta(href=to) if links else Meta()))  # fmt: skip
        items.append(Text(x + w / 2, (y0 + y1) / 2, label, 2.0, color=color, rotate=90,
                          halo=None if color != INK else "#ffffff", layer="labels"))  # fmt: skip
    bottom = top + len(d.splitters) * row + 4
    lx = cols["outs"]
    for label, color in (*MARGIN_COLORS, ("spare", SPARE)):
        items.append(Rect(lx, bottom, 1.8, 3.2, fill=color, stroke=None, layer="legend"))
        items.append(Text(lx + 3, bottom + 1.6, label, 1.8, color=INK, anchor="start",
                          layer="legend"))  # fmt: skip
        lx += 6 + 1.0 * len(label)
    items.append(Text(cols["olt"], bottom + 1.6, f"{d.pon_class.upper()} · each row is one PON:"
                      " OLT port → F1 → splice case → F2 → hub → splitter", 1.8, color=INK,
                      anchor="start", layer="legend"))  # fmt: skip
    from .classes import path_class

    least = min(x.min_loss_db for x in b.values())
    floor = path_class(d.pon_class).min_loss_db
    if least < floor:
        items.append(Text(cols["olt"], bottom + 5, f"The least any path can lose is {least:.1f} dB,"
                          f" under the class floor of {floor:g} dB: plan an attenuator at the "
                          "OLT or a lower class.", 1.8, color="#a8551a", anchor="start",
                          layer="legend"))  # fmt: skip
    elif any(s.attenuator_db for s in d.splitters):
        items.append(Text(cols["olt"], bottom + 5, "With the attenuators at the OLT, the least "
                          f"any path can lose is {least:.1f} dB, over the class floor of "
                          f"{floor:g} dB.", 1.8, color=INK, anchor="start",
                          layer="legend"))  # fmt: skip
    items.append(Text(cols["olt"], bottom + 9, _notice(year), 1.6, color=MUTED, anchor="start",
                      layer="legend"))  # fmt: skip
    items.insert(0, Text(cols["olt"], 2, f"PON tree: {len(d.onts)} ONTs, {len(d.splitters)} "
                         f"splitters, {d.olts} OLTs", 3.2, color=INK, anchor="start",
                         valign="top", layer="labels"))  # fmt: skip
    dr = Drawing(title=f"PON tree: {len(d.splitters)} splitters on {d.olts} "
                       f"OLT{'s' if d.olts != 1 else ''}", stroke=0.25,
                 layers={name: Layer() for name in _TREE_LAYERS})  # fmt: skip
    dr.add(*items)
    return dr.fit(4)


def loss_chart(d: FtthDesign, budgets: dict[str, OntBudget] | None = None, *,
               step_db: float = 0.25, year: str | None = None) -> Drawing:  # fmt: skip
    """How many ONTs lose how much at most, downstream and upstream, in bins ``step_db``
    wide, against the class's range.

    Parameters
    ----------
    d
        The design.
    budgets
        The ONTs' budgets, from ``d.budgets()`` when None.
    step_db
        The width of a bin.
    year
        The year of the notice; this release's when None.

    Returns
    -------
    Drawing
        The chart.
    """
    from ...draw.chart import Axis, BarChart, Series
    from .classes import path_class

    b = budgets if budgets is not None else d.budgets()
    down = [x.downstream.max_loss_db for x in b.values()]
    up = [x.upstream.max_loss_db for x in b.values()]
    lo = math.floor(min(down + up) / step_db) * step_db
    hi = math.ceil(max(down + up) / step_db) * step_db
    edges = [lo + i * step_db for i in range(round((hi - lo) / step_db) + 1)]
    bins = [f"{a:.2f}" for a in edges[:-1]]

    def count(values) -> tuple[int, ...]:
        return tuple(
            sum(1 for v in values if a <= v < a + step_db or (v == hi and a + step_db == hi))
            for a in edges[:-1]
        )

    cls = path_class(d.pon_class)
    c = BarChart(tuple(bins), (Series("Downstream", count(down)), Series("Upstream", count(up))),
                 value_axis=Axis("ONTs"), category_title="Most loss on the path (dB, bin start)",
                 title=f"Worst-case loss of {len(b)} ONTs ({cls.slug})",
                 notes=(f"Class range {cls.min_loss_db:g} to {cls.max_loss_db:g} dB. Fiber, "
                        "splices, connectors, the G.671 most a splitter may lose, and margin.",
                        _notice(year)),
                 width_mm=200, height_mm=100)  # fmt: skip
    return c.drawing()


def page_anchor(name: str) -> str:
    """The anchor of a report page named for a part (``FDH-1/S5`` gives ``FDH-1-S5``).

    >>> page_anchor("FDH-1/S5"), page_anchor("plan-FDH-2")
    ('FDH-1-S5', 'plan-FDH-2')
    """
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")


def _back(x: float, y: float) -> list:
    """Links back to the report's main pages, right-aligned at (x, y)."""
    out = []
    for label, to in (("IP plan", "#ip-v4"), ("Route plan", "#route-plan"),
                      ("PON tree", "#pon-tree")):  # fmt: skip
        out.append(Text(x, y, f"{label} ›", 2.0, color="#1f5fa8", anchor="end", valign="top",
                        layer="legend", meta=Meta(href=to)))  # fmt: skip
        x -= 4 + 1.15 * len(label)
    return out


def _page(
    title: str,
    anchor: str,
    body: list,
    size: tuple[float, float],
    year,
    *,
    note: str = "",
    notice: bool = True,
) -> Drawing:
    """A report page: its title, the links back, the body placed below and the notice."""
    w, h = size
    dr = Drawing(title=title, anchor=anchor, stroke=0.25)
    dr.add(Text(10, 8, title, 3.6, color=INK, anchor="start", valign="top", layer="legend"))
    dr.add(*_back(w - 10, 8))
    dr.add(*body)
    if note:
        dr.add(Text(10, h - 11, note, 1.8, color=MUTED, anchor="start", layer="legend"))
    if notice:
        dr.add(Text(10, h - 7, _notice(year), 1.6, color=MUTED, anchor="start",
                    layer="legend"))  # fmt: skip
    dr.view = (0, 0, w, h)
    return dr


def splitter_sheet(d: FtthDesign, splitter: str, budgets: dict[str, OntBudget] | None = None,
                   *, year: str | None = None) -> Drawing:  # fmt: skip
    """One splitter's page of the report: each output's ONT, street address, lot use, FAT
    port, fiber length, loss and margin down, and address assignments; a spare output lists the
    addresses held for it.

    Parameters
    ----------
    d
        The design.
    splitter
        The splitter, by name (``FDH-1/S5``).
    budgets
        The budgets, from ``d.budgets()`` when None.
    year
        The year of the notice, the release's when None.

    Returns
    -------
    Drawing
        The page, 432 by 279 mm (tabloid, landscape), anchored ``page_anchor(splitter)``.

    Raises
    ------
    PonError
        No splitter has that name.
    """
    import ipaddress

    from ...draw.sheets import Column, Table
    from .classes import PonError

    s = next((x for x in d.splitters if x.name == splitter), None)
    if s is None:
        raise PonError(f"{splitter} is not a splitter of the design.")
    b = budgets if budgets is not None else d.budgets()
    onts = {o.name: o for o in d.onts}
    use = {p.id: p.use for p in d.site.parcels}
    olt, port = s.olt_port.split("/")
    v4 = {x.name: ipaddress.ip_network(x.network) for x in d.ip.subnets}
    v6 = {x.name: ipaddress.ip_network(x.network) for x in d.ip6.subnets} if d.ip6 else {}
    cols = [Column(h, w, "end" if h in ("Out", "Length (m)", "Loss (dB)", "Margin (dB)")
                   else "start")
            for h, w in (("Out", 10), ("ONT", 24), ("Street address", 34), ("Use", 22),
                         ("FAT/port", 20), ("Length (m)", 18), ("Loss (dB)", 16),
                         ("Margin (dB)", 18), ("Mgmt IPv4", 24), ("Mgmt IPv6", 48),
                         ("WAN IPv4", 24), ("Delegated prefix", 48))]  # fmt: skip
    rows = []
    for k in range(1, d.split + 1):
        if k <= len(s.onts):
            o = onts[s.onts[k - 1]]
            x = b[o.name].downstream
            rows.append((str(k), o.name, o.address, use.get(o.parcel, ""),
                         f"{o.fat}/{o.fat_port}", f"{o.length_m:.0f}",
                         f"{x.max_loss_db:.2f}", f"{x.sensitivity_margin_db:.2f}", o.ip, o.ip6,
                         o.wan, o.prefix))  # fmt: skip
            continue
        n = (int(port) - 1) * d.split + k - 1  # the addresses held for a spare output
        held6 = str(v6[f"{olt} ONT management"].network_address + 2 + n) if v6 else ""
        rows.append((str(k), "spare", "", "", "", "", "", "",
                     str(v4[f"{olt} ONT management"].network_address + 2 + n), held6,
                     str(v4[f"{olt} subscribers"].network_address + 2 + n), "held"))  # fmt: skip
    t = Table(f"{s.name} on {s.olt_port}", cols, rows, 2.2,
              [f"{len(s.onts)} of {d.split} outputs lit; spares keep the addresses their output"
               " will take."])  # fmt: skip
    hub = next(h for h in d.fdhs if h.name == s.fdh)
    att = f" · {s.attenuator_db:g} dB attenuator at the OLT" if s.attenuator_db else ""
    body = [*t.draw(10, 22),
            Text(10, 16, f"Fed from {hub.splice_case} · hub {hub.name}{att}", 2.0, color=INK,
                 anchor="start", layer="legend"),
            Text(150, 16, f"{hub.name} route plan ›", 2.0, color="#1f5fa8", anchor="start",
                 layer="legend",
                 meta=Meta(href=f"#{page_anchor('plan-' + hub.name)}"))]  # fmt: skip
    return _page(f"Splitter {s.name}", page_anchor(s.name), body, (432.0, 279.0), year)


def _fit(
    dr: Drawing, title: str, anchor: str, year, *, note: str = "", notice: bool = False
) -> Drawing:
    """A drawing set on a report page of its own size, with a margin for the title and notes."""
    from ...draw.shapes import Group
    from ...draw.transform import Transform

    x, y, w, h = dr.view
    body = [Group(tuple(dr.items), transform=Transform.translate(10 - x, 16 - y))]
    page = _page(title, anchor, body, (max(w + 20, 280.0), h + 30), year, note=note, notice=notice)
    page.layers = dict(dr.layers)
    return page


def report(d: FtthDesign, budgets: dict[str, OntBudget] | None = None, *,
           year: str | None = None) -> list[Drawing]:  # fmt: skip
    """The design as a linked report, a drawing a page: the route plan, the PON tree, the loss
    chart, the IPv4 and IPv6 address plans, the bill of materials, each hub's route plan and
    each splitter's sheet. In the PDF (``report_pdf``) every page links back to the main ones,
    each splitter and its outputs on the tree open the splitter's sheet (its street addresses
    and address assignments), each OLT the IP plan and each hub its route plan.

    Parameters
    ----------
    d
        The design.
    budgets
        The budgets, from ``d.budgets()`` when None.
    year
        The year of the notice, the release's when None.

    Returns
    -------
    list[Drawing]
        The pages, each with its ``anchor``.
    """
    from ..ipam.drawing import address_plan
    from .ftth import bom_table

    b = budgets if budgets is not None else d.budgets()
    pages = [
        _fit(route_plan(d, year=year), "Route plan", "route-plan", year),
        _fit(pon_tree(d, b, year=year, links=True), "PON tree", "pon-tree", year,
             note="Click a splitter or its outputs for its ONTs, street addresses and "
                  "addresses; an OLT for the IP plan; a hub for its route plan."),
        _fit(loss_chart(d, b), "Loss analysis", "losses", year),
        _fit(address_plan(d.ip, title=f"IPv4 address plan: {d.ip.parent}"), "IPv4 address plan",
             "ip-v4", year, notice=True),
    ]  # fmt: skip
    if d.ip6 is not None:
        pages.append(_fit(address_plan(d.ip6, title=f"IPv6 address plan: {d.ip6.parent}"),
                          "IPv6 address plan", "ip-v6", year, notice=True))  # fmt: skip
    t = bom_table(d)
    pages.append(_page("Bill of materials", "bom", t.draw(10, 18),
                       (max(t.width + 20, 280.0), t.height() + 34), year))  # fmt: skip
    for h in d.fdhs:
        pages.append(
            _fit(
                route_plan(d, hub=h.name, scale=2000, year=year),
                f"Route plan: {h.name}",
                page_anchor("plan-" + h.name),
                year,
            )
        )
    pages += [splitter_sheet(d, s.name, b, year=year) for s in d.splitters]
    return pages


def report_pdf(d: FtthDesign, budgets: dict[str, OntBudget] | None = None, *,
               year: str | None = None, invariant: bool = False) -> bytes:  # fmt: skip
    """The report (``report``) as one PDF, with an outline of its pages and the route plans'
    cabling levels on layers of their own.

    Parameters
    ----------
    d
        The design.
    budgets
        The budgets, from ``d.budgets()`` when None.
    year
        The year of the notice, the release's when None.
    invariant
        Whether to leave out the creation date and file id, for the same bytes every time.

    Returns
    -------
    bytes
        The PDF.
    """
    from ...draw.pdf import pdf_pages

    return pdf_pages(report(d, budgets, year=year), f"FTTH design: {len(d.onts)} ONTs",
                     outline=True, invariant=invariant, part_map=False,
                     keywords=(_notice(year),), subject="FTTH design report")  # fmt: skip
