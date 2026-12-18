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

import math
from typing import TYPE_CHECKING

from ...draw.drawing import INK, MUTED, Drawing
from ...draw.graph import PALETTE
from ...draw.shapes import Circle, Line, Polygon, Polyline, Rect, Text

if TYPE_CHECKING:
    from .budget import OntBudget
    from .ftth import FtthDesign

__all__ = ["route_plan", "pon_tree", "loss_chart", "MARGIN_COLORS"]

PARCEL, STREET, SPARE = "#ece9e2", "#b9b6ad", "#d9d7d0"
FEEDER = {"F1": ("#1d1d1b", 0.9), "F2": ("#8b5a2b", 0.6)}
# downstream margin, dB: at least 3 dB, 0 to 3 dB, under 0
MARGIN_COLORS = (("3 dB or more", "#1baf7a"), ("0 to 3 dB", "#eda100"), ("under 0 dB", "#e34948"))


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
        items.append(Polygon(tuple(pt(q) for q in p.outline), fill=PARCEL, stroke="#d4d0c6",
                             width=0.08, layer="parcels", title=f"{p.id} {p.address}"))  # fmt: skip
    for s in d.site.streets:
        pts = tuple(pt(q) for q in s.points)
        items.append(Polyline(pts, stroke=STREET, width=0.25 if s.kind == "local" else 0.45,
                              dash=True, layer="streets", title=s.name))  # fmt: skip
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
    for s in d.site.streets:  # names last, over the cables
        (x0, y0), (x1, y1) = pt(s.points[0]), pt(s.points[1])
        if abs(x1 - x0) >= abs(y1 - y0):
            items.append(Text(x0 + 2, y0 - 0.6, s.name.upper(), 1.4, color=MUTED, anchor="start",
                              valign="bottom", halo="#ffffff", layer="streets/labels"))  # fmt: skip
        else:
            items.append(Text(x0 - 0.6, y0 + 2, s.name.upper(), 1.4, color=MUTED, anchor="end",
                              valign="bottom", rotate=-90, halo="#ffffff",
                              layer="streets/labels"))  # fmt: skip
    dr = Drawing(title=f"Route plan: {hub or f'{len(d.site.parcels)} parcels'}", stroke=0.2)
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
                                ("Street centerline", STREET, 0.3)):  # fmt: skip
        room(14 + 1.15 * len(label))
        dr.add(Line(lx, foot, lx + 8, foot, stroke=color, width=width, layer="legend",
                    dash=label.startswith("Street")))  # fmt: skip
        dr.add(Text(lx + 10, foot, label, 2.0, color=INK, anchor="start", layer="legend"))
        lx += 14 + 1.15 * len(label)
    for kind, label in (("fdh", "FDH"), ("splice", "Splice case"), ("fat", "FAT")):
        room(8 + 1.15 * len(label))
        shape: Rect | Polygon | Circle
        if kind == "fdh":
            shape = Rect(lx, foot - 1, 3.2, 2, fill=PALETTE[0], stroke=INK, width=0.2)
        elif kind == "splice":
            shape = Polygon(((lx + 1.3, foot - 1.3), (lx + 2.6, foot), (lx + 1.3, foot + 1.3),
                             (lx, foot)), fill="#ffffff", stroke=INK, width=0.25)  # fmt: skip
        else:
            shape = Circle(lx + 1.3, foot, 0.45, fill="#ffffff", stroke=PALETTE[0], width=0.18)
        dr.add(shape, Text(lx + 4.5, foot, label, 2.0, color=INK, anchor="start",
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
    dr.add(Text(x + 4, sy + 11, "Routes follow street centerlines; pathways (aerial, "
                "underground) come later.", 1.6, color=MUTED, anchor="start", layer="legend"),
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


def _margin_color(margin_db: float) -> str:
    if margin_db >= 3:
        return MARGIN_COLORS[0][1]
    return MARGIN_COLORS[1][1] if margin_db >= 0 else MARGIN_COLORS[2][1]


def pon_tree(d: FtthDesign, budgets: dict[str, OntBudget] | None = None, *,
             year: str | None = None) -> Drawing:  # fmt: skip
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
        items.append(Rect(cols["split"], y - 2.2, 26, 4.4, fill="#ffffff", stroke=INK,
                          width=0.25, rx=0.6, layer="splitters", title=s.name))  # fmt: skip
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
        items.append(Rect(x, y0, w, y1 - y0, fill=fill, stroke=INK, width=0.3, rx=0.8,
                          layer="sites", title=name))  # fmt: skip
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
                       f"OLT{'s' if d.olts != 1 else ''}", stroke=0.25)  # fmt: skip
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
