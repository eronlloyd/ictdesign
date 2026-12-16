"""Drawings of a site's outside plant (#670, phase 6): the OSP plan, the strand map of its aerial
plant and the straight-line diagram of one placed cable.

``site_plan`` draws a ``spaces.site.Site`` in plan, at full size on the site grid (mm, x east,
y south): the boundary, the buildings and site spaces, the structures at their size and the
poles, the duct routes as wide as their formation and labeled with their ducts, the spans of
strand dashed, the splice closures and the other buried utilities in their locate colors
(``pathways.locates``). ``strand_map`` draws the aerial plant alone, the way a pole line is
mapped: poles with their height and class, spans with their length, strand and tension section,
and each guy drawn out along its bearing to its anchor. ``straight_line`` straightens one placed
cable (``cabling.osp.Placement``) into a straight-line diagram: the structures it passes in
order, evenly spaced, each with its sequential length marks, the pathway and length between
them, how the cable goes there (duct, lashed and so on), the slack stored and the splice
closures where its reels break.

>>> from ictdesign.cabling.osp import Closure, Placement, Slack
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Guy, Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> site = Site("Campus", boundary=rect(-20000, -20000, 440000, 60000))
>>> site.buildings.append(SiteBuilding("HQ", rect(-15000, -10000, 12000, 20000)))
>>> site.structures += [Structure("HH-1", 50000, 0, "handhole-30x48x36-t22"),
...                     Structure("HH-2", 250000, 0, "handhole-30x48x36-t22")]
>>> site.poles += [Pole("P-1", 300000, 0, 12.2, guys=(Guy(7.0, 4.0, 180),)),
...                Pole("P-2", 350000, 0, 12.2), Pole("P-3", 400000, 0, 12.2)]
>>> site.pathways += [
...     DuctRoute("D-1", ((-3000, 0), (50000, 0)), a="HQ", b="HH-1", ducts=2, elevation_mm=-610),
...     DuctRoute("D-2", ((50000, 0), (250000, 0)), a="HH-1", b="HH-2", elevation_mm=-610),
...     DuctRoute("D-3", ((250000, 0), (300000, 0)), a="HH-2", b="P-1", elevation_mm=-610),
...     Span("S-1", ((300000, 0), (350000, 0)), a="P-1", b="P-2"),
...     Span("S-2", ((350000, 0), (400000, 0)), a="P-2", b="P-3")]
>>> site.cables.append(Placement("F-1", "loose-tube-144", ("D-1", "D-2", "D-3", "S-1", "S-2"),
...                              slack=(Slack("HH-2", 15),)))
>>> site.closures.append(Closure("SC-1", "HH-2"))
>>> d = site_plan(site)
>>> d.title, sorted({t.text for t in d.items if hasattr(t, "text")})[:4]
('Campus: outside plant plan', ['D-1 · 2 × 103 mm', 'D-2 · 1 × 103 mm', 'D-3 · 1 × 103 mm', 'HH-1'])
>>> m = strand_map(site)
>>> sorted(t.text for t in m.items if hasattr(t, "text") and t.text.startswith("S-"))
['S-1 · 50.0 m · 6M', 'S-2 · 50.0 m · 6M']
>>> s = straight_line(site, "F-1")
>>> [t.text for t in s.items if getattr(t, "style", "") == "sld-station"]
['HQ', 'HH-1', 'HH-2', 'P-1', 'P-2', 'P-3']
"""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from typing import TYPE_CHECKING

from ..draw import (
    INK,
    MUTED,
    Circle,
    Drawing,
    Line,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    standard_layers,
)
from ..draw.drawing import Layer
from ..errors import ICTDesignError
from ..geometry.plan import bounding_box

if TYPE_CHECKING:
    from ..cabling.osp import Placement
    from .site import Site

__all__ = ["SitePlanError", "SITE_STYLES", "site_plan", "strand_map", "straight_line"]

Point = tuple[float, float]

COMMUNICATION = "#ff8200"  # the locate color of communication plant (pathways.locates)

SITE_STYLES = {
    "boundary": Style(layer="spaces", stroke=INK, width=1.0, dash=True, fill="none"),
    "building": Style(layer="spaces", fill="#ecebe6", stroke=INK, width=1.0),
    "site-space": Style(layer="spaces", fill="#e6e1f6", stroke="#52514e", width=1.0),
    "space-label": Style(layer="spaces/labels", color="#3d3c39"),
    "duct-route": Style(layer="pathways/underground", stroke=COMMUNICATION, width=1.0),
    "span": Style(layer="pathways/aerial", stroke=INK, width=1.0, dash=True),
    "structure": Style(layer="pathways/structures", fill="#ffffff", stroke=INK, width=1.0),
    "pole": Style(layer="pathways/structures", fill="#ffffff", stroke=INK, width=1.0),
    "joint-use": Style(layer="pathways/structures", fill=INK, stroke=INK, width=1.0),
    "guy": Style(layer="pathways/structures", stroke="#52514e", width=1.0),
    "anchor": Style(layer="pathways/structures", fill="#52514e", stroke="#52514e", width=1.0),
    "closure": Style(layer="cabling", fill="#ffd8a8", stroke="#d9480f", width=1.0),
    "pathway-label": Style(layer="pathways/labels", color=INK),
    "structure-label": Style(layer="pathways/labels", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "sld-line": Style(layer="cabling", stroke=COMMUNICATION, width=1.0),
    "sld-aerial": Style(layer="cabling", stroke=COMMUNICATION, width=1.0, dash=True),
    "sld-station": Style(layer="pathways/labels", color=INK),
    "sld-mark": Style(layer="cabling/labels", color=MUTED),
    "sld-segment": Style(layer="cabling/labels", color=INK),
    "slack": Style(layer="cabling", fill="none", stroke=COMMUNICATION, width=1.0),
}


class SitePlanError(ICTDesignError):
    """A drawing the site can't give: a cable it doesn't place."""


def _layers() -> dict[str, Layer]:
    return standard_layers(utilities=Layer(30, label="Other utilities"))


def _drawing(site: Site, title: str, desc: str, extent: tuple[float, float, float, float]):
    w = max(extent[2] - extent[0], extent[3] - extent[1], 1.0)
    font = max(w / 90, 200.0)
    styles = dict(SITE_STYLES)
    for k, s in list(styles.items()):
        if s.width is not None:  # line widths in proportion to the drawing, as fonts are
            styles[k] = replace(s, width=font / 12)
    d = Drawing(units="mm", font=font, stroke=font / 12, styles=styles, layers=_layers(),
                title=title, desc=desc)  # fmt: skip
    return d, font


def _extent(site: Site) -> tuple[float, float, float, float]:
    pts: list[Point] = list(site.boundary)
    pts += [p for b in site.buildings for p in b.footprint]
    pts += [p for s in site.spaces for p in s.outline]
    pts += [s.point for s in site.structures] + [p.point for p in site.poles]
    pts += [p for w in site.pathways for p in w.points]
    return bounding_box(pts or [(0.0, 0.0)])


def _structure(d: Drawing, s, font: float, label: bool) -> None:
    title = f"{s.tag}: {s.structure_type.label}"
    bx = bounding_box(s.outline())
    if max(bx[2] - bx[0], bx[3] - bx[1]) >= font:
        d.add(Polygon(s.outline(), style="structure", title=title))
    else:  # too small to see at the plan's scale: a symbol instead
        h = font * 0.5
        d.add(Rect(s.x_mm - h, s.y_mm - h, 2 * h, 2 * h, style="structure", title=title))
    if label:
        d.add(Text(s.x_mm, s.y_mm + font * 1.4, s.tag, font, style="structure-label"))


def _pole(d: Drawing, p, font: float, label: str) -> None:
    joint = any(a.kind in ("supply", "neutral") for a in p.attachments)
    d.add(Circle(p.x_mm, p.y_mm, font * 0.45, style="joint-use" if joint else "pole",
                 title=f"Pole {p.tag}, {p.length_m:g} m class {p.pole_class}"))  # fmt: skip
    if label:
        d.add(Text(p.x_mm, p.y_mm + font * 1.4, label, font, style="structure-label"))


def _mid(points) -> tuple[Point, float]:
    """The middle of a polyline and the direction of its segment there, degrees as read."""
    total = sum(math.dist(a, b) for a, b in itertools.pairwise(points))
    run = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        if run + seg >= total / 2 and seg > 0:
            t = (total / 2 - run) / seg
            deg = math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0]))
            if deg > 90 or deg < -90:
                deg += 180 if deg < 0 else -180
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), deg
        run += seg
    return points[0], 0.0


def _label_along(d: Drawing, points, text: str, font: float, style: str) -> None:
    (x, y), deg = _mid(points)
    r = math.radians(deg)
    off = font * 1.1  # above the line as read
    d.add(Text(x - math.sin(r) * off, y - math.cos(r) * off, text, font * 0.85, rotate=deg,
               style=style))  # fmt: skip


def site_plan(site: Site, *, utilities: bool = True, closures: bool = True, labels: bool = True,
              title: str | None = None) -> Drawing:  # fmt: skip
    """The site's outside plant plan, at full size on the site grid.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    utilities
        Whether to draw the other buried utilities, in their locate colors.
    closures
        Whether to mark the splice closures.
    labels
        Whether to label the structures, poles and pathways.
    title
        The drawing's title; the site's name and "outside plant plan" when None.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..pathways.aerial import Span
    from ..pathways.underground import DuctRoute

    ext = _extent(site)
    d, font = _drawing(site, title or f"{site.name}: outside plant plan",
                       f"Outside plant plan of {site.name}: {len(site.structures)} structures, "
                       f"{len(site.poles)} poles, {len(site.pathways)} pathways.", ext)  # fmt: skip
    if site.boundary:
        d.add(Polygon(tuple(site.boundary), style="boundary", title="Site boundary"))
    for b in site.buildings:
        d.add(Polygon(tuple(b.footprint), style="building", title=f"Building {b.name}"))
        bx = bounding_box(b.footprint)
        d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, b.name, font * 1.2,
                   style="space-label"))  # fmt: skip
    for s in site.spaces:
        d.add(Polygon(tuple(s.outline), style="site-space", title=f"{s.abbreviation} {s.name}"))
        bx = bounding_box(s.outline)
        d.add(Text((bx[0] + bx[2]) / 2, bx[1] - font, f"{s.abbreviation} {s.name}", font,
                   style="space-label"))  # fmt: skip
    if utilities:
        for u in site.utilities:
            c = u.color
            d.add(
                Polyline(
                    tuple(u.points),
                    stroke=c.hex,
                    width=max(u.size_mm, font / 8),
                    dash=True,
                    layer="utilities",
                    title=f"{u.name}: {c.marks.split(',')[0].lower()} ({c.color})",
                )
            )
            if labels:
                _label_along(d, u.points, f"{u.name} · {c.slug}", font, "note")
    for w in site.pathways:
        if isinstance(w, DuctRoute):
            d.add(
                Polyline(
                    tuple(w.points),
                    style="duct-route",
                    width=max(w.width_mm, font / 6),
                    title=f"Duct route {w.name}",
                )
            )
            if labels:
                _label_along(d, w.points, f"{w.name} · {w.ducts} × {w.size} mm", font,
                             "pathway-label")  # fmt: skip
        elif isinstance(w, Span):
            d.add(Polyline(tuple(w.points), style="span", title=f"Span {w.name}"))
            if labels:
                _label_along(d, w.points, f"{w.name} · {w.length_m:.1f} m", font,
                             "pathway-label")  # fmt: skip
    for s in site.structures:
        _structure(d, s, font, labels)
    for p in site.poles:
        _pole(d, p, font, p.tag if labels else "")
    if closures:
        at = {s.tag: s.point for s in site.structures} | {p.tag: p.point for p in site.poles}
        for c in site.closures:
            if c.at in at:
                x, y = at[c.at]
                r = font * 0.5
                d.add(
                    Polygon(
                        (
                            (x, y - r - font * 0.6),
                            (x + r, y - font * 0.6),
                            (x, y + r - font * 0.6),
                            (x - r, y - font * 0.6),
                        ),
                        style="closure",
                        title=f"Splice closure {c.tag} at {c.at}",
                    )
                )
    return d.fit(font * 3)


def strand_map(site: Site, *, title: str | None = None) -> Drawing:
    """The site's aerial plant, mapped as a pole line: the poles with their tag, height and
    class (filled where supply shares the pole), the spans with their length and strand, and
    each guy drawn out along its bearing to its anchor, with its lead.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    title
        The drawing's title; the site's name and "strand map" when None.

    Returns
    -------
    Drawing
        The map, in mm.
    """
    from ..pathways.aerial import Span

    spans = [w for w in site.pathways if isinstance(w, Span)]
    pts = [p.point for p in site.poles] + [q for w in spans for q in w.points]
    ext = bounding_box(pts or [(0.0, 0.0)])
    d, font = _drawing(site, title or f"{site.name}: strand map",
                       f"Strand map of {site.name}: {len(site.poles)} poles, {len(spans)} "
                       "spans.", ext)  # fmt: skip
    for w in spans:
        d.add(Polyline(tuple(w.points), style="span", title=f"Span {w.name}"))
        section = f" · {w.section}" if w.section else ""
        _label_along(d, w.points, f"{w.name} · {w.length_m:.1f} m · {w.strand.upper()}{section}",
                     font, "pathway-label")  # fmt: skip
    for p in site.poles:
        for g in p.guys:
            ux, uy = g.direction
            lead = g.lead_m * 1000
            ax, ay = p.x_mm + ux * lead, p.y_mm + uy * lead
            d.add(Line(p.x_mm, p.y_mm, ax, ay, style="guy", title=f"Guy on {p.tag}"))
            d.add(Rect(ax - font * 0.3, ay - font * 0.3, font * 0.6, font * 0.6, style="anchor",
                       title=f"Anchor, {g.lead_m:g} m lead"))  # fmt: skip
            d.add(Text(ax, ay + font * 1.2, f"{g.lead_m:g} m", font * 0.8, style="note"))
        _pole(d, p, font, f"{p.tag} · {p.length_m:g}-{p.pole_class}")
    return d.fit(font * 3)


def _placement(site: Site, placement) -> Placement:
    if not isinstance(placement, str):
        return placement
    for p in site.cables:
        if p.name == placement:
            return p
    raise SitePlanError(f"{site.name} places no cable {placement!r}; it places "
                        f"{', '.join(p.name for p in site.cables) or 'none'}.")  # fmt: skip


def straight_line(site: Site, placement: Placement | str, *, title: str | None = None) -> Drawing:
    """A placed cable's straight-line diagram: the structures it passes, in order and evenly
    spaced along a line, each named, with the cable's sequential length marks arriving and
    leaving; between them the pathway, its length and how the cable goes (solid in duct,
    dashed on poles); a loop where slack is stored, with its length; and a closure where a
    reel ends and the next begins.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    placement
        A ``cabling.osp.Placement`` of the site, or its name.
    title
        The drawing's title; the cable's name and type when None.

    Returns
    -------
    Drawing
        The diagram, in mm on paper.

    Raises
    ------
    SitePlanError
        The site places no such cable.
    """
    from ..cabling.osp import marks, reels, segments

    p = _placement(site, placement)
    segs = segments(site, p)
    ms = marks(site, p)
    pitch, font = 40.0, 3.0
    y = 20.0
    n = len(ms)
    d = Drawing(units="mm", font=font, stroke=0.35, styles=dict(SITE_STYLES), layers=_layers(),
                title=title or f"{p.name}: {p.type.label}",
                desc=f"Straight-line diagram of cable {p.name}: {n} structures, "
                     f"{segs and sum(s.length_m for s in segs):.0f} m of pathway.")  # fmt: skip
    for k in ("sld-line", "sld-aerial", "structure", "pole", "closure", "slack"):
        d.styles[k] = replace(d.styles[k], width=0.5 if k.startswith("sld") else 0.3)
    xs = [10.0 + pitch * i for i in range(n)]
    for i, s in enumerate(segs):
        style = "sld-line" if s.placement in ("duct", "microduct", "buried") else "sld-aerial"
        d.add(Line(xs[i], y, xs[i + 1], y, style=style, title=f"{s.pathway}: {s.placement}"))
        mid = (xs[i] + xs[i + 1]) / 2
        d.add(Text(mid, y - 3.5, s.pathway, font, style="sld-segment"))
        d.add(Text(mid, y + 4.0, f"{s.length_m:.1f} m · {s.placement}", font * 0.8,
                   style="sld-mark"))  # fmt: skip
    poles = {q.tag for q in site.poles}
    slack: dict[str, float] = {}
    for sk in p.slack:
        slack[sk.at] = slack.get(sk.at, 0.0) + sk.length_m
    breaks = {r.b for r in reels(site, p)[:-1]} | {c.at for c in site.closures}
    for i, m in enumerate(ms):
        x = xs[i]
        if m.at in poles:
            d.add(Circle(x, y, 1.6, style="pole", title=f"Pole {m.at}"))
        else:
            d.add(Rect(x - 1.8, y - 1.4, 3.6, 2.8, style="structure", title=m.at))
        d.add(Text(x, y - 9.0, m.at, font, style="sld-station"))
        marking = (f"{m.arrive_m:.0f} m" if abs(m.leave_m - m.arrive_m) < 0.5
                   else f"{m.arrive_m:.0f} / {m.leave_m:.0f} m")  # fmt: skip
        d.add(Text(x, y + 9.0, marking, font * 0.8, style="sld-mark"))
        if m.at in slack:
            d.add(Circle(x, y + 15.0, 2.5, style="slack", title=f"Slack at {m.at}"))
            d.add(Text(x, y + 20.5, f"{slack[m.at]:g} m slack", font * 0.8, style="sld-mark"))
        if m.at in breaks:
            d.add(Polygon(((x, y - 15.5), (x + 2.2, y - 13.3), (x, y - 11.1), (x - 2.2, y - 13.3)),
                          style="closure", title=f"Splice closure at {m.at}"))  # fmt: skip
    return d.fit(6.0)
