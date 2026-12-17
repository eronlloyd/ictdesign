"""Wall penetrations and windows (#730, phases V1 and V1b): where the duct banks of a site come
in through the walls of its hand holes and maintenance holes, the windows (knockouts) cast in
those walls to let them in, and what the windows' placement means for the racks, the cables
and the people working inside.

A ``Penetration`` is one duct route coming in through one wall: its ducts at their true size
and spacing, centered on the window that names the route (``Window.route``), or else spread
along the wall with the other routes through it, at the depth the route reaches the structure,
measured down from the ceiling (under a maintenance hole's neck and roof). ``penetrations``
lists them for a structure, ``knockouts`` proposes a window for each, and ``check`` says what
the windows get wrong:

>>> from dataclasses import replace
>>> from ictdesign.pathways.structures import Structure, Window
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus", structures=[Structure("MH-1", 0, 0, "mh-4x6x7-h20", "roadway")])
>>> site.pathways.append(DuctRoute("D-1", ((-40000, 0), (0, 0)), a="HQ", b="MH-1", ducts=4,
...                                rows=2, elevation_mm=-1100))
>>> [(p.route, p.wall, round(p.u_mm), round(p.z_mm), round(p.width_mm)) for p in
...  penetrations(site, "MH-1")]
[('D-1', 'west', 610, 795, 305)]
>>> [w.label for w in knockouts(site, "MH-1")]
['KO-1 knockout 475 × 475 mm']
>>> check(site, "MH-1")
[]

Windows of the wrong size, or in the wrong place, are found:

>>> mh = site.structures[0]
>>> site.structures[0] = replace(mh, windows=(Window("KO-1", "west", 610, 650, 460, 300,
...                                                   route="D-1"),))
>>> [p.kind for p in check(site, "MH-1")]
['outside']
>>> print(check(site, "MH-1")[0].message)
D-1 comes through MH-1's west wall 643 to 948 mm below the ceiling, outside KO-1 knockout \
460 × 300 mm (500 to 800 mm): enlarge or move the window, or core the wall.

Beyond the size and place of each window, ``check`` looks at what comes in through it: the
cables through a window need room to bend off the wall (their installed bend radius), and as
they turn in they must not sweep through the entry under the cover, where people climb in, nor
through the working space in front of the racked wall. ``vault_hardware.rack_wall`` racks a
wall with no windows where one is free, and ``vault_hardware.check`` keeps racks and closure
brackets clear of the windows in the wall it racks. ``spaces.site_plan.butterfly`` and
``vault_hardware.racking_drawing`` draw the windows; ``schedule`` lists every penetration
with its window, and ``wall_drawing`` draws one wall to scale, dimensioned for the precaster
and the crew that breaks the knockouts out. Distances are generic, typical of precast
makers and utility practice (``data/vault_hardware.toml``, needs validation).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .structures import Window

__all__ = [
    "PenetrationError",
    "Penetration",
    "penetrations",
    "knockouts",
    "sweep_mm",
    "Problem",
    "check",
    "SCHEDULE_HEADER",
    "schedule",
    "wall_drawing",
]

ROUND_MM = 25.0  # a proposed window's sides are rounded up to this
BEND_FACTOR = 15.0  # installed bend radius, in cable diameters, when a type gives none


class PenetrationError(ICTDesignError):
    """A wall or structure that has no penetrations to give."""


@dataclass(frozen=True, slots=True)
class Penetration:
    """A duct route coming in through a wall of a structure: the ``structure``'s tag, the
    ``route``'s name, the ``wall``, the center of its ducts ``u_mm`` along the wall from its
    left end, seen from inside, and ``z_mm`` below the ceiling, the ducts' ``width_mm`` and
    ``height_mm`` (outside to outside), their count, ``columns`` and ``rows``, outside
    diameter ``od_mm`` and center-to-center ``pitch_mm``, the ``window`` it comes in through
    (its tag; empty when the route names none) and the ``cables`` placed in its ducts."""

    structure: str
    route: str
    wall: str
    u_mm: float
    z_mm: float
    width_mm: float
    height_mm: float
    ducts: int
    columns: int
    rows: int
    od_mm: float
    pitch_mm: float
    window: str = ""
    cables: tuple[str, ...] = ()

    @property
    def box_mm(self) -> tuple[float, float, float, float]:
        """Its ducts' outside edges on the wall: left, right, top and bottom."""
        w, h = self.width_mm / 2, self.height_mm / 2
        return (self.u_mm - w, self.u_mm + w, self.z_mm - h, self.z_mm + h)

    def within(self, w: Window) -> bool:
        """Whether its ducts lie inside a window (on its own wall)."""
        u0, u1, z0, z1 = self.box_mm
        return w.wall == self.wall and _within((u0, z0), w) and _within((u1, z1), w)

    def duct_centers(self) -> tuple[tuple[str, float, float], ...]:
        """Each duct's position name and its center on the wall (``u``, ``z``), the top row
        first, left to right as seen from inside."""
        from .ductbank import position_name

        u0, _, z0, _ = self.box_mm
        out = []
        for i in range(self.ducts):
            r, c = divmod(i, self.columns)
            out.append((position_name(r, c), u0 + self.od_mm / 2 + c * self.pitch_mm,
                        z0 + self.od_mm / 2 + r * self.pitch_mm))  # fmt: skip
        return tuple(out)


def _structure(site, tag: str):
    for s in site.structures:
        if s.tag == tag:
            if not s.below_grade:
                raise PenetrationError(f"{tag} is a {s.kind}, not below grade: it has no walls.")
            return s
    raise PenetrationError(f"{site.name} has no structure {tag!r}.")


def penetrations(site, structure: str) -> tuple[Penetration, ...]:
    """The duct routes coming in through the walls of one of a site's structures, at their
    true size and spacing.

    A route comes in centered on the window that names it, or else, with the other routes
    through the same wall that no window names, spread evenly along the wall in the site's
    order. Its ducts' top is where the route's formation reaches the structure (``top_mm``
    at that end, under the encasement's concrete when it is encased), measured down from the
    ceiling.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        The tag of one of its below-grade structures.

    Returns
    -------
    tuple[Penetration, ...]
        One for each route, in the site's order.

    Raises
    ------
    PenetrationError
        No such structure, or it is above grade.
    """
    from ..routing.site import assign_ducts
    from .ductbank import DEFAULT_COVER_MM, DEFAULT_SPACING_MM, OUTSIDE_DIAMETERS_MM
    from .underground import DuctRoute, formation

    s = _structure(site, structure)
    t = s.structure_type
    routes = [w for w in site.pathways if isinstance(w, DuctRoute) and s.tag in (w.a, w.b)]
    named = {wn.route: wn for wn in s.windows if wn.route}
    spread: dict[str, list[str]] = {}
    for w in routes:
        if w.name not in named:
            spread.setdefault(s.wall_of(w), []).append(w.name)
    occupied = assign_ducts(site) if routes else None
    out = []
    for w in routes:
        wall = s.wall_of(w)
        od, gap = OUTSIDE_DIAMETERS_MM[w.size], DEFAULT_SPACING_MM
        cols = math.ceil(w.ducts / w.rows)
        rows = math.ceil(w.ducts / cols)
        width, height = cols * od + (cols - 1) * gap, rows * od + (rows - 1) * gap
        cover = DEFAULT_COVER_MM if formation(w.formation).encased else 0.0
        top = s.grade_mm - w.top_mm(0.0 if w.a == s.tag else w.length_m) + cover - t.ceiling_mm
        wn = named.get(w.name)
        if wn is not None and wn.wall == wall:
            u = wn.u_mm
        else:
            names = spread.get(wall, [w.name])
            k = names.index(w.name) if w.name in names else 0
            u = s.wall_span_mm(wall) * (k + 1) / (len(names) + 1)
        cables = (
            sorted({n for v in occupied.occupants(w.name).values() for n in v}) if occupied else []
        )
        out.append(Penetration(s.tag, w.name, wall, round(u, 1), round(top + height / 2, 1),
                               round(width, 1), round(height, 1), w.ducts, cols, rows, od,
                               od + gap, wn.tag if wn is not None else "",
                               tuple(cables)))  # fmt: skip
    return tuple(out)


def knockouts(site, structure: str, *, kind: str = "knockout", rule_slug: str = "typical",
              start: int = 1) -> tuple[Window, ...]:  # fmt: skip
    """A window for each duct route coming in through a structure's walls: centered on its
    ducts, the rule's margin round them, each side rounded up to 25 mm, tagged ``KO-1``,
    ``KO-2`` ... (``W-1`` ... for cast-open windows), and naming its route. Give them to the
    structure as its ``windows`` to place them.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        The tag of one of its below-grade structures.
    kind
        ``knockout`` or ``window``.
    rule_slug
        The rule row of ``data/vault_hardware.toml``.
    start
        The first tag's number.

    Returns
    -------
    tuple[Window, ...]
        One for each route, in the site's order.
    """
    from .vault_hardware import IN_MM, rule

    margin = rule(rule_slug).window_margin_in * IN_MM
    prefix = "KO" if kind == "knockout" else "W"
    out = []
    for i, p in enumerate(penetrations(site, structure)):
        w = math.ceil((p.width_mm + 2 * margin) / ROUND_MM - EPS) * ROUND_MM
        h = math.ceil((p.height_mm + 2 * margin) / ROUND_MM - EPS) * ROUND_MM
        out.append(Window(f"{prefix}-{start + i}", p.wall, p.u_mm, p.z_mm, w, h, kind, p.route))
    return tuple(out)


def _bend_mm(site, names) -> float:
    from ..cabling.osp import osp_cable

    types = {c.name: c.cable for c in site.cables}
    out = 0.0
    for n in names:
        if n not in types:
            continue
        t = osp_cable(types[n])
        out = max(out, t.long_term_bend_radius_mm or BEND_FACTOR * t.od_mm)
    return out


def sweep_mm(s, wall: str, u0_mm: float, u1_mm: float, reach_mm: float) -> tuple[float, ...]:
    """The floor area in front of a stretch of wall, ``u0_mm`` to ``u1_mm`` along it, out to
    ``reach_mm`` into the structure: (x0, y0, x1, y1) on the structure's own plan, x along its
    length from the west wall and y across it from the north wall, as it faces unturned.

    >>> from ictdesign.pathways.structures import Structure
    >>> sweep_mm(Structure("MH-1", 0, 0, "mh-4x6x7-h20"), "south", 100, 400, 300)
    (1428.8, 919.2, 1728.8, 1219.2)
    """
    t = s.structure_type
    length, width = t.inside_length_mm, t.inside_width_mm
    reach = min(reach_mm, width if wall in ("north", "south") else length)
    u0, u1 = u0_mm, u1_mm
    box = {
        "north": (u0, 0.0, u1, reach),
        "south": (length - u1, width - reach, length - u0, width),
        "west": (0.0, width - u1, reach, width - u0),
        "east": (length - reach, u0, length, u1),
    }[wall]
    return tuple(round(v, 1) for v in box)


def _meets(a, b) -> bool:
    return a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS


def _entry(t) -> tuple[float, float, float, float] | None:
    """The cover's opening in the structure's plan, taken centered: where people climb in."""
    if not t.has_floor:
        return None
    lx, ly = t.inside_length_mm / 2, t.inside_width_mm / 2
    if t.round_cover:
        r = t.cover_diameter_mm / 2
        return (lx - r, ly - r, lx + r, ly + r)
    a, b = t.cover_length_mm / 2, t.cover_width_mm / 2
    return (lx - a, ly - b, lx + a, ly + b)


class Problem(BaseProblem):
    """Something wrong with a structure's windows or what comes in through them: its ``kind``
    (``edge``, ``overlap``, ``outside``, ``route``, ``unused``, ``bend``, ``entry``,
    ``work``), a ``message`` and what it concerns."""


def check(site, structure: str | None = None, *, rule_slug: str = "typical") -> list[Problem]:
    """What is wrong with the windows of a site's structures (one, or every below-grade one)
    and what comes in through them.

    * ``edge``: a window off its wall, or closer than the rule's edge distance to a corner,
      the ceiling or the floor.
    * ``overlap``: two windows closer together than the edge distance.
    * ``route``: a window names a route that does not come in through its wall.
    * ``outside``: where a structure has windows, a route's ducts with less than the rule's
      margin inside the window that names it, or not in any window at all.
    * ``unused``: a cast-open window that no route comes in through, to be closed (a knockout
      no route uses is simply left in).
    * ``bend``: the room in front of a wall, across the structure, is less than the installed
      bend radius of the cables coming in through it.
    * ``entry``: the cables turning in off a wall sweep through the entry under the cover
      (a maintenance hole's), a warning.
    * ``work``: they sweep through the rule's working space in front of the racked wall
      (``vault_hardware.rack_wall``), a warning.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        A structure's tag (None: every below-grade structure).
    rule_slug
        The rule row of ``data/vault_hardware.toml``.

    Returns
    -------
    list[Problem]
        What is wrong; empty when nothing is.
    """
    from .vault_hardware import IN_MM, RACKED_KINDS, rack_wall, rule

    lim = rule(rule_slug)
    edge, margin = lim.min_window_edge_in * IN_MM, lim.window_margin_in * IN_MM
    work = lim.work_zone_in * IN_MM
    tags = [structure] if structure else [s.tag for s in site.structures if s.below_grade]
    out: list[Problem] = []
    for tag in tags:
        s = _structure(site, tag)
        t = s.structure_type
        pens = penetrations(site, tag)
        by_tag = {wn.tag: wn for wn in s.windows}
        for wn in s.windows:
            u0, u1, z0, z1 = wn.box_mm
            span = s.wall_span_mm(wn.wall)
            if u0 < -EPS or u1 > span + EPS or z0 < -EPS or z1 > t.inside_depth_mm + EPS:
                why = "runs off the wall"
            elif min(u0, span - u1, z0, t.inside_depth_mm - z1) < edge - EPS:
                why = f"is less than {edge:.0f} mm from a corner, the ceiling or the floor"
            else:
                why = ""
            if why:
                out.append(Problem("edge", f"{wn.label} in {tag}'s {wn.wall} wall {why}.",
                                   (tag, wn.tag), source=lim.source))  # fmt: skip
        for i, a in enumerate(s.windows):
            for b in s.windows[i + 1 :]:
                if a.wall != b.wall:
                    continue
                gap_u = abs(a.u_mm - b.u_mm) - (a.width_mm + b.width_mm) / 2
                gap_z = abs(a.z_mm - b.z_mm) - (a.height_mm + b.height_mm) / 2
                if max(gap_u, gap_z) < edge - EPS:
                    out.append(Problem(
                        "overlap",
                        f"{a.tag} and {b.tag} in {tag}'s {a.wall} wall are less than {edge:.0f} "
                        "mm apart.",
                        (tag, a.tag, b.tag), source=lim.source,
                    ))  # fmt: skip
        walls_of = {p.route: p.wall for p in pens}
        for wn in s.windows:
            if wn.route and walls_of.get(wn.route) != wn.wall:
                where = (f"comes in through the {walls_of[wn.route]} wall" if wn.route in walls_of
                         else f"does not reach {tag}")  # fmt: skip
                out.append(Problem("route", f"{wn.tag} is for {wn.route}, which {where}.",
                                   (tag, wn.tag)))  # fmt: skip
        if s.windows:
            for p in pens:
                pu0, pu1, pz0, pz1 = p.box_mm
                wn = by_tag.get(p.window)
                if wn is None:
                    inside = [w for w in s.windows_in(p.wall) if p.within(w)]
                    wn = inside[0] if inside else None
                if wn is None:
                    out.append(Problem(
                        "outside",
                        f"{p.route} comes through {tag}'s {p.wall} wall in no window: add one "
                        "or core the wall.",
                        (tag, p.route), source=lim.source,
                    ))  # fmt: skip
                    continue
                u0, u1, z0, z1 = wn.box_mm
                if (pu0 - margin < u0 - EPS or pu1 + margin > u1 + EPS
                        or pz0 - margin < z0 - EPS or pz1 + margin > z1 + EPS):  # fmt: skip
                    out.append(Problem(
                        "outside",
                        f"{p.route} comes through {tag}'s {p.wall} wall {pz0:.0f} to {pz1:.0f} mm "
                        f"below the ceiling, outside {wn.label} ({z0:.0f} to {z1:.0f} mm): "
                        "enlarge or move the window, or core the wall.",
                        (tag, p.route, wn.tag), source=lim.source,
                    ))  # fmt: skip
            used = {p.window for p in pens} | {
                w.tag for p in pens for w in s.windows_in(p.wall) if p.within(w)
            }
            for wn in s.windows:
                if wn.kind == "window" and wn.tag not in used:
                    out.append(Problem(
                        "unused",
                        f"No duct comes in through {wn.label} in {tag}'s {wn.wall} wall: close "
                        "it.",
                        (tag, wn.tag), severity="warning",
                    ))  # fmt: skip
        racked = None
        if t.kind in RACKED_KINDS and any(p.cables for p in pens):
            racked = rack_wall(site, tag, rule_slug=rule_slug)
        entry = _entry(t)
        for p in pens:
            bend = _bend_mm(site, p.cables)
            if not bend:
                continue
            room = t.inside_width_mm if p.wall in ("north", "south") else t.inside_length_mm
            if bend > room + EPS:
                out.append(Problem(
                    "bend",
                    f"The cables through {tag}'s {p.wall} wall need {bend:.0f} mm to bend off "
                    f"it; {tag} is {room:.0f} mm across.",
                    (tag, p.route), source="Cable types' installed bend radius",
                ))  # fmt: skip
            pu0, pu1, *_ = p.box_mm
            zone = sweep_mm(s, p.wall, pu0, pu1, bend)
            if entry and _meets(zone, entry):
                out.append(Problem(
                    "entry",
                    f"The cables of {p.route} turn in off {tag}'s {p.wall} wall through the "
                    "entry under the cover: keep them clear of the climb, or move the window.",
                    (tag, p.route), severity="warning", source=lim.source,
                ))  # fmt: skip
            if racked is not None and racked.wall != p.wall:
                ends = racked.positions_mm
                rk = racked.rack.width_mm / 2
                front = sweep_mm(s, racked.wall, ends[0] - rk, ends[-1] + rk, work)
                if _meets(zone, front):
                    out.append(Problem(
                        "work",
                        f"The cables of {p.route} turn in off {tag}'s {p.wall} wall through the "
                        f"{work:.0f} mm of working space in front of the racked {racked.wall} "
                        "wall: route them along the walls to the racks.",
                        (tag, p.route), severity="warning", source=lim.source,
                    ))  # fmt: skip
    return out


def _within(pt, w: Window) -> bool:
    u0, u1, z0, z1 = w.box_mm
    return u0 - EPS <= pt[0] <= u1 + EPS and z0 - EPS <= pt[1] <= z1 + EPS


SCHEDULE_HEADER = ("Structure", "Wall", "Window", "Route", "Ducts", "From left (mm)",
                   "Below ceiling (mm)", "Opening W×H (mm)", "Cables")  # fmt: skip


def schedule(site, structure: str | None = None) -> list[tuple]:
    """The penetration schedule: a row for each duct route coming in through a wall of a
    site's structures (one, or every below-grade one), with the columns of
    ``SCHEDULE_HEADER``: the window it comes in through (empty: cored), its ducts, where
    their center is on the wall, the opening (the window's, or the ducts' own size where the
    wall is cored) and the cables placed in them; then a row for each window no route uses.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        A structure's tag (None: every below-grade structure).

    Returns
    -------
    list[tuple]
        The rows.

    >>> from ictdesign.pathways.structures import Structure
    >>> from ictdesign.pathways.underground import DuctRoute
    >>> from ictdesign.spaces.site import Site
    >>> site = Site("Campus", structures=[Structure("MH-1", 0, 0, "mh-4x6x7-h20", "roadway")])
    >>> site.pathways.append(DuctRoute("D-1", ((-40000, 0), (0, 0)), a="HQ", b="MH-1", ducts=4,
    ...                                rows=2, elevation_mm=-1100))
    >>> schedule(site)
    [('MH-1', 'west', '', 'D-1', '4 × 103 mm, 2 rows', '610', '795', '305 × 305', '')]
    """
    tags = [structure] if structure else [s.tag for s in site.structures if s.below_grade]
    out: list[tuple] = []
    for tag in tags:
        s = _structure(site, tag)
        pens = penetrations(site, tag)
        used = set()
        for p in pens:
            wn = next((w for w in s.windows if w.tag == p.window), None) or next(
                (w for w in s.windows_in(p.wall) if p.within(w)), None
            )
            if wn is not None:
                used.add(wn.tag)
            size = (wn.width_mm, wn.height_mm) if wn else (p.width_mm, p.height_mm)
            route = next(w for w in site.pathways if getattr(w, "name", "") == p.route)
            rows = f", {p.rows} rows" if p.rows > 1 else ""
            out.append((tag, p.wall, wn.tag if wn else "", p.route,
                        f"{p.ducts} × {route.size} mm{rows}", f"{p.u_mm:.0f}", f"{p.z_mm:.0f}",
                        f"{size[0]:.0f} × {size[1]:.0f}", ", ".join(p.cables)))  # fmt: skip
        for wn in s.windows:
            if wn.tag not in used:
                out.append((tag, wn.wall, wn.tag, "", "", f"{wn.u_mm:.0f}", f"{wn.z_mm:.0f}",
                            f"{wn.width_mm:.0f} × {wn.height_mm:.0f}",
                            "left in" if wn.kind == "knockout" else "close it"))  # fmt: skip
    return out


def wall_drawing(site, structure: str, wall: str, *, title: str | None = None):
    """One wall of a structure in elevation, seen from inside, to scale: its windows
    (knockouts dashed) and the ducts of each route coming in through it, at their true size
    and depth, each window dimensioned from the wall's left end and from the ceiling, with its
    size, and the wall's length and depth.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    structure
        The tag of one of its below-grade structures.
    wall
        One of ``pathways.structures.WALLS``.
    title
        A title over it (None: the structure, the wall and "penetrations").

    Returns
    -------
    Drawing
        The drawing, in mm.

    >>> from ictdesign.pathways.structures import Structure
    >>> from ictdesign.spaces.site import Site
    >>> site = Site("Campus", structures=[Structure("MH-1", 0, 0, "mh-4x6x7-h20")])
    >>> wall_drawing(site, "MH-1", "north").title
    'MH-1 north wall penetrations'
    """
    from ..draw import INK, MUTED, Circle, Dim, Drawing, Rect, Text

    s = _structure(site, structure)
    t = s.structure_type
    span, depth = s.wall_span_mm(wall), t.inside_depth_mm
    font = max(min(span, depth) / 22, 20.0)
    small = font * 0.8
    title = title or f"{s.tag} {wall} wall penetrations"
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=font / 25, font=font, title=title)
    d.add(Rect(0, 0, span, depth, fill="#ecebe6", stroke=INK, width=font / 12))
    d.add(Text(span / 2, depth + font * 1.4, f"{wall.capitalize()} wall, seen from inside",
               small, color=MUTED))  # fmt: skip
    windows = s.windows_in(wall)
    for wn in windows:
        u0, _, z0, _ = wn.box_mm
        d.add(Rect(u0, z0, wn.width_mm, wn.height_mm, fill="#ffffff", stroke=INK,
                   width=font / 16, dash=wn.kind == "knockout", title=wn.label))  # fmt: skip
    pens = [p for p in penetrations(site, s.tag) if p.wall == wall]
    for p in pens:
        for pos, u, z in p.duct_centers():
            d.add(Circle(u, z, p.od_mm / 2, fill="#ffffff", stroke="#e07a00", width=font / 12,
                         title=f"{p.route} {pos}"))  # fmt: skip
        low = max([p.box_mm[3]] + [w.box_mm[3] for w in windows if p.within(w)])
        d.add(Text(p.u_mm, low + small * 1.3, p.route, small, color=INK))
    # each window: its tag and size over it, then from the left end and the ceiling
    for i, wn in enumerate(sorted(windows, key=lambda w: w.u_mm)):
        u0, u1, z0, _ = wn.box_mm
        d.add(Text(wn.u_mm, z0 - small * 0.6, f"{wn.tag} {wn.width_mm:.0f} × {wn.height_mm:.0f}",
                   small, color=INK))  # fmt: skip
        d.add(Dim(0, 0, u0, 0, f"{u0:.0f}", offset=font * (1.5 + 1.6 * i), size=small))
        d.add(Dim(u1, 0, u1, z0, f"{z0:.0f}", offset=font * 1.2, vertical=True, size=small))
    rows = max(len(windows), 1)
    d.add(Dim(0, 0, span, 0, f"{span:.0f}", offset=font * (1.5 + 1.6 * rows), size=small))
    d.add(Dim(0, 0, 0, depth, f"{depth:.0f}", offset=-font * 1.5, vertical=True, size=small))
    top = -font * (4.6 + 1.6 * rows)
    d.add(Text(0, top + font * 0.6, title, font * 1.2, anchor="start", color=INK))
    top -= font * 1.2
    d.view = (-font * 4, top, span + font * (6 + 1.6 * rows), depth - top + font * 3)
    return d
