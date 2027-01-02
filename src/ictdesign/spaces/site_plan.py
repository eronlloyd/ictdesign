"""Drawings of a site's outside plant (#670, phase 6): the OSP plan, the strand map of its aerial
plant and the straight-line diagram of one placed cable.

``site_plan`` draws a ``spaces.site.Site`` in plan, at full size on the site grid (mm, x east,
y south): the boundary, the buildings, their yards and the site spaces, the structures at their
size and the poles, the duct routes as wide as their formation and labeled with their ducts, the
spans of strand dashed, the splice closures and the other buried utilities in their locate colors
(``pathways.locates``). ``strand_map`` draws the aerial plant alone, the way a pole line is
mapped: poles with their height and class, spans with their length, strand and tension section,
and each guy drawn out along its bearing to its anchor. ``straight_line`` straightens one placed
cable (``cabling.osp.Placement``) into a straight-line diagram: the structures it passes in
order, evenly spaced, each with its sequential length marks, the pathway and length between
them, how the cable goes there (duct, lashed and so on), the slack stored and the splice
closures where its reels break. ``duct_profile`` draws a duct route down its stations, with
grade, the formation and the cover; ``butterfly`` unfolds a maintenance hole's or hand hole's
walls about its floor with each route's ducts where they come in, named by position and the
cables in them; ``pole_elevation`` draws a pole with its attachments and guys at their heights.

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
>>> b = butterfly(site, "HH-2")
>>> sorted(c.title for c in b.items if getattr(c, "style", "") == "duct")
['D-2 A1 (W1): F-1', 'D-3 A1 (E1): F-1']
>>> [t.text for t in duct_profile(site, "D-2").items if getattr(t, "text", "").startswith("cover")]
['cover 610', 'cover 610']
>>> pole_elevation(site, "P-1").title
'P-1: elevation'
"""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from typing import TYPE_CHECKING

from .. import data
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
from ..draw._clear import Texts
from ..draw.drawing import Layer
from ..draw.shapes import Meta
from ..errors import ICTDesignError
from ..geometry.plan import bounding_box
from ..precision import EPS
from .keys import item_key, pathway_key, space_key
from .site import YARD_KINDS

if TYPE_CHECKING:
    from ..cabling.osp import Placement
    from ..pathways.underground import DuctRoute
    from .site import Site

__all__ = ["SitePlanError", "SITE_STYLES", "LEGEND", "site_plan", "legend", "strand_map",
           "straight_line", "duct_profile", "butterfly", "pole_elevation"]  # fmt: skip

Point = tuple[float, float]

COMMUNICATION = "#ff8200"  # the locate color of communication plant (pathways.locates)

SITE_STYLES = {
    "boundary": Style(layer="spaces", stroke=INK, width=1.0, dash=True, fill="none"),
    "building": Style(layer="spaces", fill="#ecebe6", stroke=INK, width=1.0),
    "site-space": Style(layer="spaces", fill="#e6e1f6", stroke="#52514e", width=1.0),
    "street": Style(layer="spaces/streets", stroke="#e4e2dc", fill="none"),
    "yard": Style(layer="spaces/yards", fill="#f3f2ee", stroke="#52514e", width=1.0, dash=True),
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
    "duct-cables": Style(layer="pathways/labels", color=MUTED),  # over the walls' fill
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
    pts += [p for y in site.yards for p in y.outline]
    if site.zero_vaults:
        pts += [p for s in site.streets for p in s.points]
    pts += [s.point for s in site.structures] + [p.point for p in site.poles]
    pts += [p for w in site.pathways for p in w.points]
    return bounding_box(pts or [(0.0, 0.0)])


def _span(w) -> Polyline:
    return Polyline(tuple(w.points), style="span", title=f"Span {w.name}",
                    meta=Meta(pathway_key(w), "pathway"))  # fmt: skip


def _structure(d: Drawing, s, font: float, label: bool) -> None:
    meta = Meta(item_key(s), "structure")
    title = f"{s.tag}: {s.structure_type.label}"
    bx = bounding_box(s.outline())
    if max(bx[2] - bx[0], bx[3] - bx[1]) >= font:
        d.add(Polygon(s.outline(), style="structure", title=title, meta=meta))
    else:  # too small to see at the plan's scale: a symbol instead
        h = font * 0.5
        d.add(Rect(s.x_mm - h, s.y_mm - h, 2 * h, 2 * h, style="structure", title=title, meta=meta))
    if label:
        d.add(Text(s.x_mm, s.y_mm + font * 1.4, s.tag, font, style="structure-label"))


def _pole(d: Drawing, p, font: float, label: str) -> None:
    joint = any(a.kind in ("supply", "neutral") for a in p.attachments)
    d.add(Circle(p.x_mm, p.y_mm, font * 0.45, style="joint-use" if joint else "pole",
                 title=f"Pole {p.tag}, {p.length_m:g} m class {p.pole_class}",
                 meta=Meta(item_key(p), "pole")))  # fmt: skip
    if label:
        d.add(Text(p.x_mm, p.y_mm + font * 1.4, label, font, style="structure-label"))


def _part_way(points, share: float) -> tuple[Point, float]:
    """The point ``share`` of the way along a polyline and the direction of its segment there,
    degrees as read."""
    total = sum(math.dist(a, b) for a, b in itertools.pairwise(points))
    run = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        if run + seg >= total * share and seg > 0:
            t = (total * share - run) / seg
            deg = math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0]))
            if deg > 90 or deg < -90:
                deg += 180 if deg < 0 else -180
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), deg
        run += seg
    return points[0], 0.0


def _label_along(d: Drawing, texts: Texts, points, text: str, font: float, style: str) -> None:
    """Label a line along it: over its middle, or where that would cover other text, under it,
    then nearer an end, then farther off."""
    options = []
    for rows in (1.1, 2.4, 3.7):  # from the line to the middle of the text, in heights
        for share in (0.5, 0.35, 0.65, 0.2, 0.8):
            (x, y), deg = _part_way(points, share)
            r = math.radians(deg)
            for side in (1, -1):  # above the line as read, then below
                off = font * rows * side
                options.append(Text(x - math.sin(r) * off, y - math.cos(r) * off, text,
                                    font * 0.85, rotate=deg, style=style))  # fmt: skip
    d.add(texts.place(options))


def _label_past_start(d: Drawing, points, text: str, font: float, style: str) -> None:
    """Label a line level, just past its start: clear of a route's label along it and of a
    route that crosses its middle (a utility's label)."""
    (x0, y0), (x1, y1) = points[0], points[1]
    seg = math.hypot(x1 - x0, y1 - y0) or 1.0
    ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
    size = font * 0.85
    w = len(text) * size * 0.6  # about the text's width
    back = abs(ux) * w / 2 + abs(uy) * size / 2 + font * 0.5
    d.add(Text(x0 - ux * back, y0 - uy * back + abs(ux) * font * 0.9 + size * 0.35, text, size,
               style=style))  # fmt: skip


def _streets(d: Drawing, site: Site, font: float) -> None:
    """The streets' rights of way, where a campus's zero vaults stand, each with its name."""
    half = {r["slug"]: float(r["half_m"]) * 1000 for r in data.rows("towns", "right_of_way")}
    for s in site.streets:
        d.add(Polyline(tuple(s.points), style="street", width=2 * half[s.kind],
                       title=f"Right of way of {s.name}"))  # fmt: skip
        at, deg = _part_way(s.points, 0.25)
        d.add(Text(*at, s.name, font, rotate=deg, style="space-label"))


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
    if site.zero_vaults:
        _streets(d, site, font)
    if site.boundary:
        d.add(Polygon(tuple(site.boundary), style="boundary", title="Site boundary"))
    for b in site.buildings:
        d.add(
            Polygon(
                tuple(b.footprint),
                style="building",
                title=f"Building {b.name}",
                meta=Meta(f"building:{b.name}", "building"),
            )
        )
        bx = bounding_box(b.footprint)
        d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, b.name, font * 1.2,
                   style="space-label"))  # fmt: skip
    for s in site.spaces:
        d.add(
            Polygon(
                tuple(s.outline),
                style="site-space",
                title=f"{s.abbreviation} {s.name}",
                meta=Meta(space_key(s), "space"),
            )
        )
        bx = bounding_box(s.outline)
        d.add(Text((bx[0] + bx[2]) / 2, bx[1] - font, f"{s.abbreviation} {s.name}", font,
                   style="space-label"))  # fmt: skip
    for y in site.yards:
        d.add(Polygon(tuple(y.outline), style="yard", title=f"{YARD_KINDS[y.kind]} {y.name}",
                      meta=Meta(f"yard:{y.name}", "space")))  # fmt: skip
        bx = bounding_box(y.outline)
        across, down = bx[2] - bx[0], bx[3] - bx[1]
        size = min(font, max(across, down) / (0.62 * max(len(y.name), 1)), min(across, down) * 0.7)
        d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, y.name, size,
                   rotate=90 if down > across else 0, style="space-label"))  # fmt: skip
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
                _label_past_start(d, u.points, f"{u.name} · {c.slug}", font, "note")
    along = []  # the pathways' labels, placed last, clear of the names of what they join
    for w in site.pathways:
        if isinstance(w, DuctRoute):
            d.add(
                Polyline(
                    tuple(w.points),
                    style="duct-route",
                    width=max(w.width_mm, font / 6),
                    title=f"Duct route {w.name}",
                    meta=Meta(pathway_key(w), "pathway"),
                )
            )
            along.append((w.points, f"{w.name} · {w.ducts} × {w.size} mm"))
        elif isinstance(w, Span):
            d.add(_span(w))
            along.append((w.points, f"{w.name} · {w.length_m:.1f} m"))
    for s in site.structures:
        _structure(d, s, font, labels)
    for p in site.poles:
        _pole(d, p, font, p.tag if labels else "")
    if labels:
        texts = Texts(font * 10, d)
        for points, text in along:
            _label_along(d, texts, points, text, font, "pathway-label")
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
                        meta=Meta(item_key(c), "closure"),
                    )
                )
    return d.fit(font * 3)


LEGEND = (
    ("structure", "Maintenance hole, hand hole or pedestal"),
    ("pole", "Pole"),
    ("joint-use", "Joint use pole (carries supply)"),
    ("guy", "Guy and anchor (strand map)"),
    ("closure", "Splice closure"),
    ("duct-route", "Duct route"),
    ("span", "Aerial span: strand between poles"),
)


def legend(*, font_mm: float = 4.0, utilities: bool = True,
           title: str = "Outside plant symbols") -> Drawing:  # fmt: skip
    """The symbols of ``site_plan`` and ``strand_map`` as a plan large enough to draw its
    structures as symbols shows them, each beside its name, then the other utilities in their
    locate colors (``pathways.locates.colors``), for a plan's legend or a reference sheet.

    >>> d = legend()
    >>> [t.text for t in d.items if type(t).__name__ == "Text"][:3]
    ['Maintenance hole, hand hole or pedestal', 'Pole', 'Joint use pole (carries supply)']

    Parameters
    ----------
    font_mm
        The text size: the plan's, which sizes every symbol.
    utilities
        Whether to show the utilities' colors too.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The legend, in mm.
    """
    from ..pathways.locates import colors

    f = font_mm
    styles = {k: replace(v, width=f / 12) if v.width is not None else v
              for k, v in SITE_STYLES.items()}  # fmt: skip
    d = Drawing(units="mm", font=f, stroke=f / 12, styles=styles, layers=_layers(), title=title,
                desc="The symbols of an outside plant plan.")  # fmt: skip
    row, line = f * 2.4, f * 6
    rows: list[tuple[str, str]] = list(LEGEND)
    if utilities:
        rows += [(f"utility:{c.slug}", f"{c.marks.split(',')[0]} ({c.color})")
                 for c in colors() if c.utility]  # fmt: skip
    for k, (kind, label) in enumerate(rows):
        y, mid = k * row, line / 2
        if kind == "structure":
            d.add(Rect(mid - f * 0.5, y - f * 0.5, f, f, style="structure", title=label))
        elif kind in ("pole", "joint-use"):
            d.add(Circle(mid, y, f * 0.45, style=kind, title=label))
        elif kind == "guy":
            d.add(Line(f * 0.6, y, line - f * 0.3, y, style="guy", title=label))
            d.add(Circle(f * 0.6, y, f * 0.45, style="pole", title="Pole"))
            d.add(Rect(line - f * 0.6, y - f * 0.3, f * 0.6, f * 0.6, style="anchor",
                       title="Anchor"))  # fmt: skip
        elif kind == "closure":
            r = f * 0.5
            d.add(Polygon(((mid, y - r), (mid + r, y), (mid, y + r), (mid - r, y)),
                          style="closure", title=label))  # fmt: skip
        elif kind == "duct-route":
            d.add(Polyline(((0.0, y), (line, y)), style="duct-route", width=f / 6, title=label))
        elif kind == "span":
            d.add(Polyline(((0.0, y), (line, y)), style="span", title=label))
        else:
            c = next(c for c in colors() if f"utility:{c.slug}" == kind)
            d.add(Polyline(((0.0, y), (line, y)), stroke=c.hex, width=f / 8, dash=True,
                           layer="utilities", title=label))  # fmt: skip
        d.add(Text(line + f, y, label, f, anchor="start", style="structure-label"))
    return d.fit(f)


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
        d.add(_span(w))
    for p in site.poles:
        for g in p.guys:
            ux, uy = g.direction
            lead = g.lead_m * 1000
            ax, ay = p.x_mm + ux * lead, p.y_mm + uy * lead
            d.add(Line(p.x_mm, p.y_mm, ax, ay, style="guy", title=f"Guy on {p.tag}"))
            d.add(Rect(ax - font * 0.3, ay - font * 0.3, font * 0.6, font * 0.6, style="anchor",
                       title=f"Anchor, {g.lead_m:g} m lead"))  # fmt: skip
            # the lead past the anchor, away from the pole and its label
            d.add(Text(ax + ux * font * 2, ay + uy * font * 2 + font * 0.3, f"{g.lead_m:g} m",
                       font * 0.8, style="note"))  # fmt: skip
        _pole(d, p, font, f"{p.tag} · {p.length_m:g}-{p.pole_class}")
    texts = Texts(font * 10, d)
    for w in spans:
        section = f" · {w.section}" if w.section else ""
        _label_along(d, texts, w.points,
                     f"{w.name} · {w.length_m:.1f} m · {w.strand.upper()}{section}",
                     font, "pathway-label")  # fmt: skip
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
                     f"{sum(s.length_m for s in segs):.0f} m of pathway."
                     if segs else f"Straight-line diagram of cable {p.name}: {n} places, "
                     "measured at its stations.")  # fmt: skip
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
    if p.stations:  # measured, not routed: the length between marks, no pathway
        for i, (one, two) in enumerate(itertools.pairwise(ms)):
            d.add(Line(xs[i], y, xs[i + 1], y, style="sld-line", title="measured"))
            d.add(Text((xs[i] + xs[i + 1]) / 2, y + 4.0,
                       f"{two.arrive_m - one.leave_m:.1f} m · measured", font * 0.8,
                       style="sld-mark"))  # fmt: skip
    poles = {q.tag for q in site.poles}
    stored: dict[str, dict[str, float]] = {}  # length of each kind of slack at each place
    for sk in p.slack:
        kinds = stored.setdefault(sk.at, {})
        kinds[sk.kind] = kinds.get(sk.kind, 0.0) + sk.length_m
    for m in ms if p.stations else ():
        if m.leave_m - m.arrive_m > EPS:
            stored.setdefault(m.at, {})["coil"] = m.leave_m - m.arrive_m
    slack = {at: [f"{m:g} m {'closure slack' if k == 'closure' else k}" for k, m in kinds.items()]
             for at, kinds in stored.items()}  # fmt: skip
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
            d.add(Text(x, y + 20.5, " + ".join(slack[m.at]), font * 0.8, style="sld-mark"))
        if m.at in breaks:
            d.add(Polygon(((x, y - 15.5), (x + 2.2, y - 13.3), (x, y - 11.1), (x - 2.2, y - 13.3)),
                          style="closure", title=f"Splice closure at {m.at}"))  # fmt: skip
    return d.fit(6.0)


def _route(site: Site, route):
    from ..pathways.underground import DuctRoute

    if isinstance(route, DuctRoute):
        return route
    for w in site.pathways:
        if isinstance(w, DuctRoute) and w.name == route:
            return w
    raise SitePlanError(f"{site.name} has no duct route {route!r}.")


def duct_profile(site: Site, route: DuctRoute | str, *, vertical_scale: float = 10.0,
                 title: str | None = None) -> Drawing:  # fmt: skip
    """A duct route's profile: finished grade and the formation's top and bottom along its
    stations, heights stretched ``vertical_scale`` times so the cover reads, with the station,
    grade and cover at each profile point, and the below-grade structures at its ends drawn to
    their inside depth.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    route
        A ``pathways.underground.DuctRoute`` of the site, or its name.
    vertical_scale
        How many times heights are stretched.
    title
        The drawing's title; the route's name and "profile" when None.

    Returns
    -------
    Drawing
        The profile: stations across in mm, heights up (page y down), stretched.

    Raises
    ------
    SitePlanError
        The site has no such duct route.
    """
    from ..draw.section import Section
    from ..pathways.underground import profile_points

    w = _route(site, route)
    pts = profile_points(site, w)
    sec = Section(vertical_scale=vertical_scale)
    length = w.length_m * 1000
    font = max(length / 110, 150.0)
    d, font = _drawing(site, title or f"{w.name}: profile",
                       f"Profile of duct route {w.name}, {w.length_m:g} m, heights "
                       f"{vertical_scale:g} times.", (0, 0, length, 0))  # fmt: skip
    d.styles["grade"] = Style(layer="spaces", stroke=INK, width=font / 10)
    d.styles["formation"] = Style(
        layer="pathways/underground",
        fill=COMMUNICATION,
        stroke=COMMUNICATION,
        width=font / 12,
        opacity=0.35,
    )
    d.add(sec.profile([(p.station_m * 1000, p.grade_mm) for p in pts], style="grade"))
    top = [sec.page(p.station_m * 1000, p.top_mm) for p in pts]
    bottom = [sec.page(p.station_m * 1000, p.top_mm - w.depth_mm) for p in pts]
    d.add(Polygon(tuple(top + bottom[::-1]), style="formation", title=f"Duct route {w.name}"))
    low = min(p.top_mm - w.depth_mm for p in pts)
    for tag, station in ((w.a, 0.0), (w.b, length)):
        x = next((k for k in site.structures if k.tag == tag), None)
        if x is not None and x.below_grade:
            t = x.structure_type
            half = t.inside_length_mm / 2
            x0, y0 = sec.page(station - half, x.grade_mm)
            x1, y1 = sec.page(station + half, x.grade_mm - t.inside_depth_mm)
            d.add(Rect(x0, y0, x1 - x0, y1 - y0, style="structure", title=x.tag))
            low = min(low, x.grade_mm - t.inside_depth_mm)
        if tag:
            gx, gy = sec.page(station, max(p.grade_mm for p in pts))
            d.add(Text(gx, gy - font * 1.6, tag, font, style="structure-label"))
    _, base = sec.page(0, low)
    base += font * 2
    for p in pts:
        x, _ = sec.page(p.station_m * 1000, 0)
        d.add(Line(x, base - font * 0.6, x, base, style="guy"))
        d.add(Text(x, base + font * 1.0, f"{p.station_m:g} m", font * 0.8, style="note"))
        d.add(Text(x, base + font * 2.1, f"cover {p.cover_mm:.0f}", font * 0.8,
                   style="pathway-label"))  # fmt: skip
    lx, _ = sec.page(0, 0)
    d.add(Text(lx, base + font * 3.6, f"Heights {vertical_scale:g} × lengths", font * 0.8,
               anchor="start", style="note"))  # fmt: skip
    return d.fit(font * 3)


def _structure_of(site: Site, tag: str):
    for s in site.structures:
        if s.tag == tag:
            return s
    raise SitePlanError(f"{site.name} has no structure {tag!r}.")


def _wall(s, w) -> str:
    """The wall of structure ``s`` that duct route ``w`` comes in through."""
    return s.wall_of(w)


def butterfly(site: Site, structure: str, *, title: str | None = None,
              font_mm: float | None = None) -> Drawing:  # fmt: skip
    """A maintenance hole's or hand hole's butterfly: its floor in plan with each wall
    unfolded out from the floor's edge, seen from inside, the ceiling at the wall's outer edge,
    the windows (knockouts, dashed) cast in it, and on each wall the ducts of every route that
    comes in through it (``pathways.penetrations``), at their depth below the ceiling, each
    named by its ID on the wall (``pathways.penetrations.duct_ids``: ``W1``, the west wall's
    first duct) and the cables ``routing.site.assign_ducts`` puts there.
    Ducts too small to hold their names at the drawing's text size are drawn larger, with the
    window round them, and a bank too large for its wall at that size is squeezed to fit inside
    it: a schematic, not to scale. The cables in each duct are listed beside the south wall.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        The tag of one of its below-grade structures.
    title
        The drawing's title; the structure's tag and "butterfly" when None.
    font_mm
        The text size, in the structure's mm; a fourteenth of its floor's short side when
        None. A larger size keeps the labels legible where the butterfly is drawn small.

    Returns
    -------
    Drawing
        The butterfly, in mm.

    Raises
    ------
    SitePlanError
        The site has no such structure.
    """
    from ..pathways.ductbank import position_name
    from ..pathways.penetrations import duct_ids, penetrations
    from ..pathways.underground import DuctRoute
    from ..routing.site import assign_ducts

    s = _structure_of(site, structure)
    t = s.structure_type
    length, width, depth = t.inside_length_mm, t.inside_width_mm, t.inside_depth_mm
    d, font = _drawing(site, title or f"{s.tag}: butterfly",
                       f"Butterfly of {s.tag}, {t.label}: walls unfolded about the floor, "
                       "seen from inside.", (0, 0, length + 2 * depth, 0))  # fmt: skip
    font = font_mm or max(min(length, width) / 14, 25.0)
    d.font = font
    for k, v in list(d.styles.items()):
        if v.width is not None:
            d.styles[k] = replace(v, width=font / 12)
    d.styles["wall"] = Style(layer="pathways/structures", fill="#f4f3ef", stroke=INK,
                             width=font / 10)  # fmt: skip
    d.styles["duct"] = Style(layer="pathways/underground", fill="#ffffff",
                             stroke=COMMUNICATION, width=font / 8)  # fmt: skip
    for kind in ("knockout", "window"):
        d.styles[f"window-{kind}"] = Style(layer="pathways/structures", fill="#ffffff",
                                           stroke=INK, width=font / 12,
                                           dash=kind == "knockout")  # fmt: skip
    # the floor at (0, 0)-(length, width); each wall: (x, y, w, h) on the page, and where a
    # point along it (from its left, seen from inside) and below grade lands
    walls = {
        "north": (0.0, -depth, length, depth, lambda u, z: (u, -depth + z)),
        "south": (0.0, width, length, depth, lambda u, z: (length - u, width + depth - z)),
        "west": (-depth, 0.0, depth, width, lambda u, z: (-depth + z, width - u)),
        "east": (length, 0.0, depth, width, lambda u, z: (length + depth - z, u)),
    }
    d.add(Rect(0, 0, length, width, style="structure", title=f"{s.tag} floor"))
    d.add(Text(length / 2, width / 2, f"{s.tag}\n{t.label}", font, style="structure-label"))
    for name, (x, y, ww, hh, _) in walls.items():
        d.add(Rect(x, y, ww, hh, style="wall", title=f"{s.tag} {name} wall"))
        lx, ly = (x + ww / 2, y + hh + font * 1.2 if name == "south" else y - font)
        d.add(Text(lx, ly, f"{name.capitalize()} wall", font * 0.8, style="note"))
    first_duct = len(d.items)  # windows go in here, under the ducts
    occupied = assign_ducts(site)
    routes = [w for w in site.pathways if isinstance(w, DuctRoute) and s.tag in (w.a, w.b)]
    pens = {p.route: p for p in penetrations(site, s.tag)}
    ids = duct_ids(site, s.tag)
    occupants: list[tuple[str, str, str, str]] = []
    drawn: dict[str, tuple[float, float, float, float]] = {}  # window tag: (u, z, w, h) drawn
    for w in routes:
        wall = _wall(s, w)
        *_, at = walls[wall]
        span = length if wall in ("north", "south") else width
        p = pens[w.name]
        od, cols, rows_n = p.od_mm, p.columns, p.rows
        names = occupied.occupants(w.name)
        listed = {pos: sorted({n for k, v in names.items() if k.split("/")[0] == pos for n in v})
                  for pos in (position_name(*divmod(i, cols)) for i in range(w.ducts))}  # fmt: skip
        # each duct drawn at least large enough to hold its position name, at its true pitch
        # where that fits; a bank too wide or deep for the wall is squeezed to fit inside it
        dd = max(od, font * 1.3)
        pitch_u = max(p.pitch_mm, dd + font * 0.4)
        pitch_z = max(p.pitch_mm, dd + font * 0.4)
        if cols > 1 and (cols - 1) * pitch_u + dd > span:
            pitch_u = max((span - dd) / (cols - 1), dd)
        if rows_n > 1 and (rows_n - 1) * pitch_z + dd > depth:
            pitch_z = max((depth - dd) / (rows_n - 1), dd)
        bw, bh = (cols - 1) * pitch_u + dd, (rows_n - 1) * pitch_z + dd
        uc = min(max(p.u_mm, bw / 2), span - bw / 2)
        zc = min(max(p.z_mm, bh / 2), depth - bh / 2)
        # the window this route comes in through, scaled about its ducts as they are drawn
        for wn in s.windows_in(wall):
            if wn.tag == p.window or (not p.window and p.within(wn)):
                ku, kz = bw / p.width_mm, bh / p.height_mm
                drawn[wn.tag] = (uc + (wn.u_mm - p.u_mm) * ku, zc + (wn.z_mm - p.z_mm) * kz,
                                 wn.width_mm * ku, wn.height_mm * kz)  # fmt: skip
        for i in range(w.ducts):
            r, c = divmod(i, cols)
            u, z = uc - bw / 2 + dd / 2 + c * pitch_u, zc - bh / 2 + dd / 2 + r * pitch_z
            px, py = at(u, z)
            pos = position_name(r, c)
            inside = listed[pos]
            d.add(
                Circle(
                    px,
                    py,
                    dd / 2,
                    style="duct",
                    title=f"{w.name} {pos} ({ids[(w.name, pos)]})"
                    + (f": {', '.join(inside)}" if inside else ""),
                )
            )
            d.add(Text(px, py, ids[(w.name, pos)], font * 0.6, style="pathway-label"))
            if inside:
                occupants.append((ids[(w.name, pos)], w.name, pos, ", ".join(inside)))
        # the route's name beside its ducts and window, on the floor's side of them (under
        # them on the page on an end wall)
        box = [(uc - bw / 2, zc - bh / 2), (uc + bw / 2, zc + bh / 2)]
        if p.window in drawn:
            u, z, ww, hh = drawn[p.window]
            box += [(u - ww / 2, z - hh / 2), (u + ww / 2, z + hh / 2)]
        xs, ys = zip(*(at(u, z) for u, z in box), strict=True)
        cx = (min(xs) + max(xs)) / 2
        cy = min(ys) - font * 0.8 if wall == "south" else max(ys) + font * 0.9
        label = w.name + (f" · {p.window}" if p.window else "")
        d.add(Text(cx, cy, label, font * 0.8, style="pathway-label"))
    # the windows (knockouts) in the walls, under the ducts
    for wn in s.windows:
        *_, at = walls[wn.wall]
        span = length if wn.wall in ("north", "south") else width
        u, z, ww, hh = drawn.get(wn.tag, (wn.u_mm, wn.z_mm, wn.width_mm, wn.height_mm))
        u0, u1 = max(u - ww / 2, 0.0), min(u + ww / 2, span)
        z0, z1 = max(z - hh / 2, 0.0), min(z + hh / 2, depth)
        (ax, ay), (bx, by) = at(u0, z0), at(u1, z1)
        d.items.insert(first_duct, Rect(min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay),
                                        style=f"window-{wn.kind}", title=wn.label))  # fmt: skip
        if wn.tag not in drawn:
            mx, my = at(u, z)
            d.add(Text(mx, my, wn.tag, font * 0.6, style="note"))
    # the cables in each duct, listed in the open corner beside the south wall
    x, y = length + font, width + font * 1.5
    if occupants:
        d.add(Text(x, y, "Cables in ducts", font * 0.8, anchor="start", style="note"))
    for did, name, pos, cables in occupants:
        y += font * 1.3
        d.add(Text(x, y, f"{did} ({name} {pos}): {cables}", font * 0.8, anchor="start",
                   style="duct-cables"))  # fmt: skip
    return d.fit(font * 3)


def _pole_of(site: Site, tag: str):
    for p in site.poles:
        if p.tag == tag:
            return p
    raise SitePlanError(f"{site.name} has no pole {tag!r}.")


def pole_elevation(site: Site, pole: str, *, title: str | None = None) -> Drawing:
    """A pole's attachment elevation: the pole from its butt, set below grade, to its top,
    with every attachment at its height above grade (other owners' and the site's spans'
    strands, by ``Span.heights_m``) and its guys at their heights, each labeled with its
    height in m, and the pole's length, class and setting depth.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pole
        The tag of one of its poles.
    title
        The drawing's title; the pole's tag and "elevation" when None.

    Returns
    -------
    Drawing
        The elevation, in mm, grade at y = 0 and up the page.

    Raises
    ------
    SitePlanError
        The site has no such pole.
    """
    from ..pathways.aerial import Span

    p = _pole_of(site, pole)
    top, butt = p.height_m * 1000, -p.setting_depth_m * 1000
    d, font = _drawing(site, title or f"{p.tag}: elevation",
                       f"Attachment elevation of pole {p.tag}: {p.length_m:g} m class "
                       f"{p.pole_class}.", (0, butt, 0, top))  # fmt: skip
    font = max(p.length_m * 1000 / 45, 120.0)
    d.font = font
    for k, v in list(d.styles.items()):
        if v.width is not None:
            d.styles[k] = replace(v, width=font / 12)
    d.styles["ground"] = Style(layer="spaces", stroke=INK, width=font / 8)
    d.styles["supply"] = Style(layer="power", stroke="#e4002b", width=font / 5)
    d.styles["communication"] = Style(layer="cabling", stroke=COMMUNICATION, width=font / 5)
    half_top, half_butt = font * 0.5, font * 0.75  # tapered, not to scale across
    d.add(Polygon(((-half_butt, -butt), (half_butt, -butt), (half_top, -top), (-half_top, -top)),
                  style="pole", title=f"Pole {p.tag}"))  # fmt: skip
    d.add(Line(-font * 8, 0, font * 8, 0, style="ground", title="Grade"))
    d.add(Text(-font * 8, font * 1.2, "Grade", font * 0.8, anchor="start", style="note"))
    d.add(Text(half_butt + font * 0.5, -butt / 2, f"set {p.setting_depth_m:.2f} m",
               font * 0.8, anchor="start", style="note"))  # fmt: skip
    d.add(Text(0, -top - font * 1.5, f"{p.tag} · {p.length_m:g} m class {p.pole_class}", font,
               style="structure-label"))  # fmt: skip
    rows: list[tuple[float, str, str]] = []
    for a in p.attachments:
        owner = f" · {a.owner}" if a.owner else ""
        rows.append((a.height_m, a.kind, a.label or f"{a.kind}{owner}"))
    strands: dict[tuple[float, str], list[str]] = {}  # spans that meet at one height, on one line
    for w in site.pathways:
        if isinstance(w, Span) and w.heights_m and p.tag in (w.a, w.b):
            h = w.heights_m[0] if w.a == p.tag else w.heights_m[1]
            strands.setdefault((h, w.strand.upper()), []).append(w.name)
    rows += [(h, "communication", f"strand {size} ({', '.join(names)})")
             for (h, size), names in strands.items()]  # fmt: skip
    below = -math.inf  # the last label's height: one close under it moves down clear of it
    for h, kind, label in sorted(rows, reverse=True):
        y = -h * 1000
        below = max(y, below + font)
        style = "supply" if kind in ("supply", "neutral", "streetlight") else "communication"
        d.add(Line(-font * 4, y, font * 4, y, style=style, title=f"{label} at {h:.2f} m"))
        d.add(Text(font * 4.4, below, f"{h:.2f} m  {label}", font * 0.8, anchor="start",
                   style="pathway-label"))  # fmt: skip
    for g in p.guys:
        y = -g.height_m * 1000
        sign = -1 if g.direction[0] < 0 else 1
        d.add(Line(0, y, sign * font * 6, 0, style="guy", title=f"Guy at {g.height_m:g} m"))
        # a line below the grade label, which sits on the same side when the guy runs west
        d.add(Text(sign * font * 6, font * 2.4, f"guy {g.height_m:g} m, lead {g.lead_m:g} m",
                   font * 0.7, style="note"))  # fmt: skip
    return d.fit(font * 3)
