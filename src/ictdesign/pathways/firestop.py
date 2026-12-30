"""Firestop where the horizontal pathway passes through fire-rated barriers (#571, step 7).

A ``RatedBarrier`` is a fire-rated wall (a line on the plan) or floor (an area of it), with its
hourly rating and its construction (``data/firestop.toml``). ``penetrations`` finds every place
the layout's cabling passes through one: where a ``spaces.floor.Pathway`` crosses a rated wall,
and every ``pathways.drops.Sleeve`` on a rated wall or floor (sleeves, slots, cores and
poke-throughs). Each penetration gets the UL firestop system category it needs, from the
barrier's construction and what passes through: ``W-L-3xxx`` for cables through a framed gypsum
wall, ``C-AJ-4xxx`` for a cable tray through concrete. The designer picks a listed system of
that category with an F rating of at least the barrier's rating; the library never names a
maker's system.

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("Level 2", rect(0, 0, 20000, 10000)))
>>> lay.barriers.append(RatedBarrier("Corridor wall", ((10000, 0), (10000, 10000)), 1))
>>> lay.pathways.append(Pathway("T-1", ((2000, 5000), (18000, 5000))))
>>> [p] = penetrations(lay)
>>> p.tag, p.penetrant, p.category, p.f_rating_h, p.sleeve
('FS-1', 'cable-tray', 'W-L-4xxx', 1.0, '')
>>> [x.kind for x in check(lay)]
['sleeve']
>>> lay.pathway_items.append(Sleeve("S-1", 10000, 5000, kind="slot", width_mm=350,
...                                 depth_mm=150, rated=True))
>>> check(lay)
[]
"""

import csv
import io
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ..data import rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..spaces.floor import Layout, Pathway

if TYPE_CHECKING:
    from .drops import Sleeve

__all__ = ["KINDS", "FirestopError", "Construction", "Penetrant", "constructions",
           "construction", "penetrants", "penetrant", "RatedBarrier", "Penetration",
           "penetrations", "unsleeved", "Problem", "check", "SCHEDULE_HEADER", "schedule",
           "schedule_csv", "schedule_table"]  # fmt: skip

KINDS = ("wall", "floor")
_TOUCH_MM = 0.5  # nearer to a wall's line than this is on it
_SLEEVE_TOL_MM = 300.0  # how near a sleeve must be to a crossing to be its opening


class FirestopError(ICTDesignError):
    """A barrier, construction or penetrant the library doesn't have."""


@dataclass(frozen=True, slots=True)
class Construction:
    """What a rated barrier is built of, and the letters of the UL system category for it as a
    wall and as a floor (empty where it can't be one)."""

    slug: str
    name: str
    wall: str
    floor: str
    source: str


@dataclass(frozen=True, slots=True)
class Penetrant:
    """What passes through a barrier, and its UL system series (1000, 2000, 3000, 4000)."""

    slug: str
    name: str
    series: int
    source: str


@cache
def _constructions() -> dict[str, Construction]:
    return {r["slug"]: Construction(r["slug"], r["name"], r.get("wall", ""), r.get("floor", ""),
                                    r["source"])
            for r in rows("firestop", "construction")}  # fmt: skip


@cache
def _penetrants() -> dict[str, Penetrant]:
    return {r["slug"]: Penetrant(r["slug"], r["name"], int(r["series"]), r["source"])
            for r in rows("firestop", "penetrant")}  # fmt: skip


def constructions() -> tuple[Construction, ...]:
    """Every barrier construction of ``data/firestop.toml``.

    Returns
    -------
    tuple[Construction, ...]
        The constructions.
    """
    return tuple(_constructions().values())


def construction(slug: str) -> Construction:
    """A construction by its slug.

    Parameters
    ----------
    slug
        The slug.

    Returns
    -------
    Construction
        The construction.

    Raises
    ------
    FirestopError
        There is no such construction.
    """
    try:
        return _constructions()[slug]
    except KeyError:
        raise FirestopError(
            f"Unknown construction {slug!r}; one of {', '.join(_constructions())}."
        ) from None


def penetrants() -> tuple[Penetrant, ...]:
    """Every penetrant of ``data/firestop.toml``.

    Returns
    -------
    tuple[Penetrant, ...]
        The penetrants.
    """
    return tuple(_penetrants().values())


def penetrant(slug: str) -> Penetrant:
    """A penetrant by its slug.

    Parameters
    ----------
    slug
        The slug.

    Returns
    -------
    Penetrant
        The penetrant.

    Raises
    ------
    FirestopError
        There is no such penetrant.

    >>> penetrant("cables").series
    3000
    """
    try:
        return _penetrants()[slug]
    except KeyError:
        raise FirestopError(
            f"Unknown penetrant {slug!r}; one of {', '.join(_penetrants())}."
        ) from None


@dataclass
class RatedBarrier:
    """A fire-rated barrier: a ``wall`` along ``points`` on the plan, or a ``floor`` over the area
    ``points`` encloses, rated ``rating_h`` hours, built of ``construction`` (a slug of
    ``constructions``; ``gypsum`` for a wall and ``concrete`` for a floor by default)."""

    name: str
    points: tuple[tuple[float, float], ...]
    rating_h: float = 1.0
    construction: str = ""
    kind: str = "wall"

    def __post_init__(self):
        if self.kind not in KINDS:
            raise FirestopError(f"{self.name}: a barrier is a wall or a floor.")
        if self.rating_h <= 0:
            raise FirestopError(f"{self.name}: a rated barrier has a rating above 0 h.")
        if len(self.points) < (2 if self.kind == "wall" else 3):
            raise FirestopError(f"{self.name}: a wall runs between two points or more; a floor "
                                "encloses an area of three or more.")  # fmt: skip
        if not self.construction:
            self.construction = "gypsum" if self.kind == "wall" else "concrete"
        c = construction(self.construction)
        if not (c.wall if self.kind == "wall" else c.floor):
            raise FirestopError(f"{self.name}: a {c.name.lower()} can't be a {self.kind}.")

    def category(self, what: str) -> str:
        """The UL system category for ``what`` (a penetrant slug) through it: ``W-L-3xxx``.

        Parameters
        ----------
        what
            The penetrant's slug.

        Returns
        -------
        str
            The category.
        """
        c = construction(self.construction)
        letters = c.wall if self.kind == "wall" else c.floor
        return f"{letters}-{penetrant(what).series // 1000}xxx"


@dataclass(frozen=True, slots=True)
class Penetration:
    """One place cabling passes through a rated barrier: its ``tag`` (FS-1 on), the ``barrier``,
    the point, what passes (``via``: a pathway's name or a sleeve's tag), the ``penetrant``, the
    UL system ``category`` it needs, the least F rating (the barrier's) and the ``sleeve`` that
    is its opening (empty when none is)."""

    tag: str
    barrier: str
    x_mm: float
    y_mm: float
    via: str
    penetrant: str
    category: str
    f_rating_h: float
    sleeve: str
    note: str = ""


def _cross(a, b, c, d) -> tuple[float, float] | None:
    """Where segment a-b crosses segment c-d, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < EPS:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
        return (round(a[0] + t * r[0], 3), round(a[1] + t * r[1], 3))
    return None


def _through(path, wall) -> list[tuple[float, float]]:
    """Where a path of plan points goes from one side of a wall to the other. A path that only
    touches the wall, runs along it, or passes its end doesn't go through it."""
    found: list[tuple[float, float]] = []
    for (cx, cy), (dx, dy) in itertools.pairwise(wall):
        ux, uy = dx - cx, dy - cy
        length = math.hypot(ux, uy)
        if length < EPS:
            continue
        before = None  # the last point off the wall's line, and how far off it was
        on = None  # the last point since then that is on it
        for x, y in path:
            off = (ux * (y - cy) - uy * (x - cx)) / length
            if abs(off) < _TOUCH_MM:
                on = (x, y)
                continue
            if before is not None and before[2] * off < 0:
                t = before[2] / (before[2] - off)
                px, py = on or (before[0] + t * (x - before[0]), before[1] + t * (y - before[1]))
                along = (ux * (px - cx) + uy * (py - cy)) / length
                # A bend of the wall is part of it; only its two ends are free.
                first = _TOUCH_MM if (cx, cy) == wall[0] else -_TOUCH_MM
                last = _TOUCH_MM if (dx, dy) == wall[-1] else -_TOUCH_MM
                at = (round(px, 3), round(py, 3))
                if first < along < length - last and at not in found:
                    found.append(at)
            before, on = (x, y, off), None
    return found


def unsleeved(layout: Layout, path: Sequence[tuple[float, float]]) -> list[
        tuple[RatedBarrier, tuple[float, float]]]:  # fmt: skip
    """Where cables on ``path`` would go through a rated wall with no opening for them: no sleeve
    or slot of the layout is within 300 mm.

    A path that only touches a wall, runs along it, or passes its end doesn't go through it.

    Parameters
    ----------
    layout
        The floor layout, with its ``barriers`` and its sleeves.
    path
        The points the cables go through on the plan, in mm.

    Returns
    -------
    list[tuple[RatedBarrier, tuple[float, float]]]
        Each wall and the point on it, wall by wall.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> wall = RatedBarrier("TR wall", ((3000, 0), (3000, 4000)))
    >>> lay = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)), barriers=[wall])
    >>> [(b.name, at) for b, at in unsleeved(lay, [(1000, 2000), (8000, 2000)])]
    [('TR wall', (3000.0, 2000.0))]
    >>> unsleeved(lay, [(1000, 5000), (8000, 5000)])  # past the end of the wall
    []
    """
    from .drops import Sleeve

    sleeves = [s for s in layout.pathway_items if isinstance(s, Sleeve) and s.barrier == "wall"]
    return [
        (b, (x, y))
        for b in layout.barriers
        if b.kind == "wall"
        for x, y in _through(path, b.points)
        if not any(abs(s.x_mm - x) + abs(s.y_mm - y) <= _SLEEVE_TOL_MM for s in sleeves)
    ]


def _near_line(p, pts, tol: float) -> bool:
    for a, b in itertools.pairwise(pts):
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        n2 = dx * dx + dy * dy
        t = 0.0 if n2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n2))
        if (p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2 <= tol * tol:
            return True
    return False


def _pathway_penetrant(layout: Layout, w) -> str:
    from .components import carrier_of

    carrier, prod = carrier_of(w)
    if carrier == "conduit":
        return "nonmetallic-conduit" if prod.conduit.startswith("pvc") else "metallic-conduit"
    if carrier == "jhook":
        return "cables"
    return "cable-tray"


def _takes_tray(s: "Sleeve", w: Pathway) -> bool:
    """Whether a wall opening is a slot large enough for the tray itself to go through."""
    from .components import carrier_of

    tray = carrier_of(w)[1]
    return s.kind == "slot" and s.width_mm > tray.outer_mm and s.depth_mm > tray.depth_mm


def penetrations(layout: Layout) -> list[Penetration]:
    """Every place the layout's cabling passes through a rated barrier, tagged FS-1 on: each
    pathway crossing a rated wall (its sleeve, if one is within 300 mm of the crossing: a tray
    goes through a slot larger than it, and only its cables through a smaller opening), then
    each sleeve on a rated wall or floor that no pathway crossing already counts.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Penetration]
        The penetrations.
    """
    from .drops import Sleeve, cables_of

    sleeves = [s for s in layout.pathway_items if isinstance(s, Sleeve)]
    used: set[str] = set()
    found: list[tuple] = []
    for b in layout.barriers:
        if b.kind != "wall":
            continue
        for w in layout.pathways:
            for a1, a2 in itertools.pairwise(w.points):
                for c1, c2 in itertools.pairwise(b.points):
                    p = _cross(a1, a2, c1, c2)
                    if p is None:
                        continue
                    s = next((s for s in sleeves if s.barrier == "wall" and s.tag not in used
                              and abs(s.x_mm - p[0]) + abs(s.y_mm - p[1]) <= _SLEEVE_TOL_MM),
                             None)  # fmt: skip
                    if s is not None:
                        used.add(s.tag)
                    what = _pathway_penetrant(layout, w)
                    if s is not None and what == "cable-tray" and not _takes_tray(s, w):
                        what = "cables"  # the tray stops either side; its cables pass the sleeve
                    found.append((b, p, w.name, what, s.tag if s else ""))
    from ..network.wireless.placement import inside

    for s in sleeves:
        if s.tag in used:
            continue
        for b in layout.barriers:
            on = (_near_line((s.x_mm, s.y_mm), b.points, _SLEEVE_TOL_MM) if b.kind == "wall"
                  else inside((s.x_mm, s.y_mm), b.points))  # fmt: skip
            if b.kind != s.barrier or not on:
                continue
            what = "cables" if cables_of(layout, s.outlets) or s.extra else "metallic-conduit"
            found.append((b, (s.x_mm, s.y_mm), s.tag, what, s.tag))
            break
    out = []
    for n, (b, p, via, what, sleeve) in enumerate(found, 1):
        note = "listed poke-through device" if any(
            s.tag == sleeve and s.kind == "poke-through" for s in sleeves) else ""  # fmt: skip
        out.append(Penetration(f"FS-{n}", b.name, p[0], p[1], via, what, b.category(what),
                               float(b.rating_h), sleeve, note))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with firestop: its ``kind`` (``sleeve``, ``unrated``, ``rated``), a
    ``message`` and what it concerns (``refs``: penetration, pathway and sleeve tags)."""


def check(layout: Layout) -> list[Problem]:
    """What is wrong with the layout's penetrations of rated barriers: a pathway that crosses a
    rated wall with no sleeve or opening there (an error), a sleeve on a rated barrier that
    isn't marked ``rated`` (an error: it would get no firestop), and a sleeve marked ``rated``
    on no rated barrier of the layout (a warning).

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .drops import Sleeve

    out: list[Problem] = []
    found = penetrations(layout)
    ratings = {b.name: b.rating_h for b in layout.barriers}
    for p in found:
        if not p.sleeve:
            msg = (f"{p.via} crosses the {ratings[p.barrier]:g} h {p.barrier} at "
                   f"({p.x_mm:g}, {p.y_mm:g}) with no sleeve or opening there.")  # fmt: skip
            out.append(Problem("sleeve", msg, (p.tag, p.via)))
    by_sleeve = {p.sleeve: p.tag for p in found if p.sleeve}
    for s in layout.pathway_items:
        if not isinstance(s, Sleeve):
            continue
        if s.tag in by_sleeve and not s.rated:
            out.append(Problem(
                "unrated", f"{s.kind.capitalize()} {s.tag} is in a rated barrier but not "
                "marked rated, so it gets no firestop.", (by_sleeve[s.tag], s.tag)))  # fmt: skip
        if s.rated and s.tag not in by_sleeve:
            out.append(Problem(
                "rated", f"{s.kind.capitalize()} {s.tag} is marked rated but is on no rated "
                "barrier of the layout.", (s.tag,), "warning"))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Tag", "Barrier", "Rating (h)", "Location (mm)", "Through", "Penetrant",
                   "System category", "F rating (h)", "Opening")  # fmt: skip


def schedule(layout: Layout) -> list[tuple]:
    """The firestop schedule: a row for each penetration, with the columns of
    ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[tuple]
        The rows.
    """
    ratings = {b.name: b.rating_h for b in layout.barriers}
    return [
        (p.tag, p.barrier, f"{ratings[p.barrier]:g}", f"{p.x_mm:g}, {p.y_mm:g}", p.via,
         penetrant(p.penetrant).name, p.note or p.category, f"{p.f_rating_h:g} or more",
         p.sleeve or "none")
        for p in penetrations(layout)
    ]  # fmt: skip


def schedule_csv(layout: Layout) -> str:
    """The firestop schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(layout))
    return buffer.getvalue()


def schedule_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "Firestop schedule"
) -> Table:
    """The firestop schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Tag", 12), Column("Barrier", 34), Column("Rating", 14, "end"),
            Column("Location", 30), Column("Through", 16), Column("Penetrant", 34),
            Column("System", 42), Column("F rating", 22), Column("Opening", 16)]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        (r[0], r[1], f"{r[2]} h", f"{r[3]} mm", r[4], r[5], r[6], r[7].replace(" or more", " h+"),
         r[8])
        for r in schedule(layout)
    ]  # fmt: skip
    note = ("System categories follow UL's through-penetration numbering (XHEZ): pick a listed "
            "system of the category with an F rating at least the barrier's (needs "
            "validation).")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])
