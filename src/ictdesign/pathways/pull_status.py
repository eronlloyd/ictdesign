"""The status of each section of conduit between pull points, for drawings to show.

A cable is pulled through one section at a time: from an end of the run or a pull box to the next.
``pulls`` lists the sections of a layout's conduit, each with its length, what its bends add up to
and a ``status``: ``ok``, ``too-many-bends`` or ``too-long``, by the same rules as
``pathways.drops.check``.

>>> from ictdesign.pathways.drops import PullBox
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9000), ceiling_mm=3900))
>>> way = ((500, 500), (3000, 500), (3000, 3000), (6000, 3000), (6000, 8000), (11000, 8000))
>>> hall.pathways.append(Pathway("C-1", way, 55.8, 2700, product="conduit:emt-53"))
>>> [(p.start, p.end, p.bends_deg, p.status) for p in pulls(hall)]
[('C-1 start', 'C-1 end', 360.0, 'too-many-bends')]
>>> hall.pathway_items.append(PullBox("PB-1", 4500, 3000, "C-1"))
>>> [(p.start, p.end, p.bends_deg, p.status) for p in pulls(hall)]
[('C-1 start', 'PB-1', 180.0, 'ok'), ('PB-1', 'C-1 end', 180.0, 'ok')]

Every piece of conduit carries its section's figures in its data, on the plan
(``pathways.detail``) and in the model (``ifc.model``, as ``ICT_Pull``): ``pull_status``,
``pull_bends_deg`` and ``pull_length_m``. A rule of a style file (``draw.styles``) picks by any of
them, so a drawing can flag the sections past the limit, or past one of your own:

>>> [(r.name, r.when) for r in pull_style().renderers[0].rules]
[('Too many bends', "pull_status = 'too-many-bends'"), ('Too long', "pull_status = 'too-long'")]
>>> [(r.name, r.when) for r in pull_style(over_deg=90).renderers[0].rules]
[('Over 90° of bends', 'pull_bends_deg > 90')]

``pull_tensions`` works out the tension of pulling given cables through each section, from both ends
(``pathways.pull``), with the lengths, climbs and elbows read from the layout:

>>> from ictdesign.cabling.cables import CableLine
>>> for t in pull_tensions(hall, [CableLine.of("cat6a", 24)]):
...     print(t.section.end, [round(n) for n in (t.result.forward_tension_n,
...                                              t.result.backward_tension_n)], t.feed_from)
PB-1 [65, 56] PB-1
C-1 end [89, 123] PB-1
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Literal

from ..precision import EPS

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..draw.styles import StyleSheet
    from ..spaces.floor import Layout, Pathway
    from .components import Component
    from .pull import PullResult, Run

__all__ = ["Pull", "PullTension", "pull_data", "pull_run", "pull_style", "pull_tensions", "pulls"]

Status = Literal["ok", "too-many-bends", "too-long"]
FLAG = "#c92a2a"
_FLAG_LONG = "#e8590c"


@dataclass(frozen=True, slots=True)
class Pull:
    """One section of a conduit run, from one pull point to the next.

    Attributes
    ----------
    run
        The pathways of the run it is part of, from end to end.
    start
        Where it starts: a pull box's tag, or an end of the run (``C-1 start``).
    end
        Where it ends.
    length_m
        Its length, with that of its climbs.
    bends_deg
        What its bends add up to.
    max_bends_deg
        The most they may.
    max_length_m
        The longest it may be; None where no rule sets one.
    status
        ``ok``, ``too-many-bends``, or ``too-long`` for one whose bends are within the limit.
    pieces
        The parts of pathways it goes through: each one's name, and which of its stretches between
        pull boxes, from 0 at its first point.
    """

    run: tuple[str, ...]
    start: str
    end: str
    length_m: float
    bends_deg: float
    max_bends_deg: float
    max_length_m: float | None
    status: Status
    pieces: tuple[tuple[str, int], ...]


def pulls(layout: Layout, *, rules_slug: str = "tia-569") -> tuple[Pull, ...]:
    """Every section of a layout's conduit between pull points, with its status.

    Parameters
    ----------
    layout
        The floor layout.
    rules_slug
        The ``drops.rules`` row telecom conduit is held to. Power conduit is held to the NEC's
        360° between pull points, and to no length.

    Returns
    -------
    tuple[Pull, ...]
        The sections, run by run.
    """
    from .drops import _pull_runs, rules
    from .pull import NEC_MAX_BENDS_DEG

    r = rules(rules_slug)
    power = {w.name for w in layout.pathways if w.service == "power"}
    out = []
    for run, sections in _pull_runs(layout):
        most_deg = NEC_MAX_BENDS_DEG if run[0] in power else r.max_bends_deg
        most_m = None if run[0] in power else r.max_pull_m
        for (start, end, length_m, bends_deg), pieces in sections:
            status: Status = "ok"
            if bends_deg > most_deg + EPS:
                status = "too-many-bends"
            elif most_m is not None and length_m > most_m + EPS:
                status = "too-long"
            out.append(Pull(run, start, end, length_m, bends_deg, most_deg, most_m, status, pieces))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class PullTension:
    """What it takes to pull cables through one section, from each end.

    Attributes
    ----------
    section
        The section.
    result
        The pull (``pull.PullResult``), whose end A is the section's ``start`` and end B its
        ``end``: the tension each way, the limit that governs, and whether it passes.
    """

    section: Pull
    result: PullResult

    @property
    def feed_from(self) -> str:
        """The end to feed the cables in at, for the lower tension."""
        return self.section.start if self.result.best_is_forward else self.section.end


def pull_run(layout: Layout, section: Pull, *, friction: float | None = None) -> Run:
    """A section as the straights, bends and climbs its tension is worked out from.

    A straight is measured from corner to corner, and a bend taken at the radius of its elbow's
    centerline. A sloping climb counts as the level length it covers and the height it gains,
    which pull the same as the slope does.

    Parameters
    ----------
    layout
        The floor layout.
    section
        One of its ``pulls``.
    friction
        The coefficient of friction; ``pull.DEFAULT_FRICTION`` when None.

    Returns
    -------
    pull.Run
        The run, from the section's ``start``.
    """
    from .bends import _run, bends
    from .components import carrier_of, sweep_radius
    from .drops import PullBox
    from .pull import DEFAULT_FRICTION, Run, Section

    ways = {w.name: w for w in layout.pathways}
    boxes = {b.tag: b for b in layout.pathway_items if isinstance(b, PullBox)}
    on = {name for name, _ in section.pieces}

    def box(tag: str) -> PullBox | None:
        b = boxes.get(tag)
        return b if b is not None and b.pathway in on else None

    a, b = box(section.start), box(section.end)
    _, _, stretches = _run(layout, section.run)

    def end_of(name: str, at: tuple[float, float]) -> tuple[float, float, float]:
        """An end of the run: down at the floor where its pathway rises from there."""
        w = ways[name]
        low = w.foot_mm is not None and math.dist(at, w.points[0]) <= EPS
        return (*at, w.foot_mm if low and w.foot_mm is not None else w.elevation_mm)

    corners = [end_of(section.run[0], stretches[0][2]) if a is None
               else (a.x_mm, a.y_mm, ways[a.pathway].elevation_mm)]  # fmt: skip
    found = bends(layout, section.run, start=None if a is None else a.tag,
                  end=None if b is None else b.tag)  # fmt: skip
    corners += [bend.at for bend in found]
    corners.append(end_of(section.run[-1], stretches[-1][3]) if b is None
                   else (b.x_mm, b.y_mm, ways[b.pathway].elevation_mm))  # fmt: skip
    out: list[Section] = []
    for i, (p, q) in enumerate(pairwise(corners)):
        flat_mm, rise_mm = math.dist(p[:2], q[:2]), q[2] - p[2]
        if flat_mm > EPS:
            out.append(Section.straight(flat_mm / 1000))
        if abs(rise_mm) > EPS:
            out.append((Section.up if rise_mm > 0 else Section.down)(abs(rise_mm) / 1000))
        if i < len(found):
            w = ways[found[i].pathway]
            carrier, made = carrier_of(w)
            inside_mm = sweep_radius(w, carrier, made, found[i].at[:2])[0]
            out.append(Section.bend(found[i].turn_deg, (inside_mm + made.outer_mm / 2) / 1000))
    return Run(tuple(out), DEFAULT_FRICTION if friction is None else friction)


def pull_tensions(layout: Layout, lines: Sequence[CableLine], *,
                  sections: Sequence[Pull] | None = None,
                  friction: float | None = None) -> tuple[PullTension, ...]:  # fmt: skip
    """The tension of pulling cables through conduit, section by section, from each end.

    Parameters
    ----------
    layout
        The floor layout.
    lines
        The cables pulled together.
    sections
        The sections to pull them through; all of the layout's ``pulls`` when None.
    friction
        The coefficient of friction; ``pull.DEFAULT_FRICTION``, with lubricant, when None.

    Returns
    -------
    tuple[PullTension, ...]
        The pulls. A section whose size changes along it is taken at its narrowest.
    """
    from .components import carrier_of
    from .pull import pull

    bore = {w.name: carrier_of(w)[1].width_mm for w in layout.pathways}
    return tuple(
        PullTension(p, pull(f"{p.start} to {p.end}", lines, min(bore[n] for n, _ in p.pieces),
                            pull_run(layout, p, friction=friction)))
        for p in (pulls(layout) if sections is None else sections))  # fmt: skip


def pull_data(layout: Layout, parts: Sequence[Component]) -> dict[str, Pull]:
    """The section each piece of conduit is in.

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pieces (``components.components``).

    Returns
    -------
    dict[str, Pull]
        The section, by the piece's key. Supports, and where three or more runs meet, aren't in it.
    """
    if not any(c.carrier == "conduit" for c in parts):
        return {}
    of = {piece: p for p in pulls(layout) for piece in p.pieces}
    ways = {w.name: w for w in layout.pathways}
    stops = _stops(layout)
    out = {}
    for c in parts:
        if c.carrier != "conduit" or c.kind in ("support", "riser-support", "tee", "cross"):
            continue
        x, y = (sum(p[i] for p in c.points) / len(c.points) for i in (0, 1))
        at_mm = _nearest_mm(ways[c.pathway], (x, y))
        before = sum(s < at_mm - EPS for s in stops.get(c.pathway, ()))
        out[c.key] = of[c.pathway, before]
    return out


def _stops(layout: Layout) -> dict[str, list[float]]:
    """How far along each pathway its pull boxes stand."""
    from .components import _pull_points

    ways = {w.name: w for w in layout.pathways}
    return {name: [_nearest_mm(ways[name], p) for p in points]
            for name, points in _pull_points(layout).items()}  # fmt: skip


def _nearest_mm(w: Pathway, at: tuple[float, float]) -> float:
    """How far along a pathway the place nearest a point is."""
    best, walked = (math.inf, 0.0), 0.0
    for a, b in pairwise(w.points):
        size = math.dist(a, b)
        if size <= EPS:
            continue
        u = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
        t = min(max((at[0] - a[0]) * u[0] + (at[1] - a[1]) * u[1], 0.0), size)
        off = math.dist(at, (a[0] + u[0] * t, a[1] + u[1] * t))
        if off < best[0] - EPS:
            best = (off, walked + t)
        walked += size
    return best[1]


def pull_style(over_deg: float | None = None) -> StyleSheet:
    """A style file that flags sections of conduit, for a plan (``draw.styles.apply_style``), a 3D
    view (``ifc.view.model_view``'s ``style``) or an IFC file.

    Parameters
    ----------
    over_deg
        Flag each section whose bends come to more than this. When None, flag those whose
        ``status`` isn't ``ok``.

    Returns
    -------
    draw.styles.StyleSheet
        The style file, to use as it is or to change.
    """
    from ..draw import Style
    from ..draw.shapes import Material
    from ..draw.styles import Rule, RuleBased, StyleSheet

    def flag(color: str) -> Style:
        return Style(fill=color, stroke=color, width=20.0, layer="pathways/carriers",
                     material=Material(color))  # fmt: skip

    rules: tuple[Rule, ...]
    if over_deg is None:
        rules = (Rule("Too many bends", flag(FLAG), "pull_status = 'too-many-bends'"),
                 Rule("Too long", flag(_FLAG_LONG), "pull_status = 'too-long'"))  # fmt: skip
    else:
        rules = (
            Rule(f"Over {over_deg:g}° of bends", flag(FLAG), f"pull_bends_deg > {over_deg:g}"),
        )
    return StyleSheet(name="Conduit between pull points", renderers=(RuleBased("pulls", rules),))
