"""The sizes of telecommunications spaces on a floor plan (#571, step 11): telecommunications
rooms (TRs), equipment and entrance rooms and telecommunications enclosures (TEs), each held
to the floor area it serves.

A space serves the work areas whose ``served_by`` is it, and those holding an outlet whose
``served_from`` names it; a TR or TE that no work area names, alone of its kind on the floor,
serves the whole floor. ``check`` holds each space to ``data/room_sizing.toml``: a TR to the
least inside dimensions for its served area, and to the most one TR may serve; an equipment or
entrance room to its least area for the work area it serves; a TE to the most it may serve;
and a TR or equipment room to the least clear height.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, 3000, 2000))
>>> office = Space("work-area", "Office", rect(0, 0, 30000, 14000), served_by=tr)
>>> lay = Layout(Floor("Level 2", rect(0, 0, 36000, 20000)), spaces=[tr, office])
>>> served_m2(lay, tr)
420.0
>>> [p.message for p in check(lay)]
['TR-2 is 3 m x 2 m; a TR serving 420 m² is at least 3 m x 2.2 m.']
"""

import csv
import io
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ..data import rows
from ..geometry.plan import bounding_box, inside
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from .floor import Layout, Space


__all__ = ["TRSize", "Rules", "tr_sizes", "rules", "tr_size", "served_m2", "dimensions_mm",
           "Problem", "check", "SCHEDULE_HEADER", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip

SIZED = ("telecommunications-room", "telecommunications-enclosure", "equipment-room",
         "entrance-room")  # fmt: skip


@dataclass(frozen=True, slots=True)
class TRSize:
    """The least inside dimensions of a TR serving up to ``max_served_m2``."""

    slug: str
    max_served_m2: float
    width_mm: float
    depth_mm: float
    source: str


@dataclass(frozen=True, slots=True)
class Rules:
    """The other sizes ``check`` uses."""

    slug: str
    min_height_mm: float
    er_min_m2: float
    er_area_pct: float
    te_max_served_m2: float
    source: str


@cache
def tr_sizes() -> tuple[TRSize, ...]:
    """The TR sizes of ``data/room_sizing.toml``, smallest served area first.

    Returns
    -------
    tuple[TRSize, ...]
        The sizes.
    """
    found = [TRSize(r["slug"], float(r["max_served_m2"]), float(r["width_mm"]),
                    float(r["depth_mm"]), r["source"])
             for r in rows("room_sizing", "tr_size")]  # fmt: skip
    return tuple(sorted(found, key=lambda t: t.max_served_m2))


@cache
def rules(slug: str = "tia-569") -> Rules:
    """The sizing rules of ``data/room_sizing.toml``.

    Parameters
    ----------
    slug
        The rule row.

    Returns
    -------
    Rules
        The rules.
    """
    r = next(r for r in rows("room_sizing", "rule") if r["slug"] == slug)
    return Rules(r["slug"], float(r["min_height_mm"]), float(r["er_min_m2"]),
                 float(r["er_area_pct"]), float(r["te_max_served_m2"]), r["source"])  # fmt: skip


def tr_size(area_m2: float) -> TRSize | None:
    """The least TR for a served area: None past the most one TR may serve.

    Parameters
    ----------
    area_m2
        The served floor area.

    Returns
    -------
    TRSize or None
        The size.

    >>> tr_size(700).depth_mm
    2800.0
    """
    return next((t for t in tr_sizes() if area_m2 <= t.max_served_m2), None)


def dimensions_mm(space: "Space") -> tuple[float, float]:
    """A space's extent, the shorter side first.

    Parameters
    ----------
    space
        A ``spaces.floor.Space``.

    Returns
    -------
    tuple[float, float]
        The sides, in mm.
    """
    x0, y0, x1, y1 = bounding_box(space.outline)
    a, b = x1 - x0, y1 - y0
    return (min(a, b), max(a, b))


def _centroid(space) -> tuple[float, float]:
    x0, y0, x1, y1 = bounding_box(space.outline)
    return (x0 + x1) / 2, (y0 + y1) / 2


def served_m2(layout: "Layout", space: "Space") -> float:
    """The floor area a space serves: the work areas whose ``served_by`` is it or that hold an
    outlet served from it; for a TR or TE that none names and that is alone of its kind on the
    floor, the floor's whole area.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    space
        The space.

    Returns
    -------
    float
        The area, in m², to 0.1 m².
    """
    mine = [o for o in layout.outlets if o.served_from == space.name]
    from_outlets = {s.name for s in layout.spaces if s.kind == "work-area"
                    for o in mine if inside((o.x_mm, o.y_mm), s.outline)}  # fmt: skip
    areas = [s for s in layout.spaces if s.kind == "work-area"
             and (s.served_by is space or s.name in from_outlets)]  # fmt: skip
    if areas:
        return round(sum(s.area_m2 for s in areas), 1)
    named = any(s.served_by is not None for s in layout.spaces if s.kind == "work-area")
    alone = sum(s.kind == space.kind for s in layout.spaces) == 1
    if space.kind in SIZED[:2] and alone and not named:
        return round(layout.floor.area_m2, 1)
    return 0.0


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A space too small or serving too much: its ``kind`` (``size``, ``served``, ``height``),
    a ``message`` and the space's name (``refs``)."""


def _height(layout, s) -> float:
    return (s.ceiling_mm if s.ceiling_mm is not None else layout.floor.ceiling_mm) - s.floor_mm


def _m(mm: float) -> str:
    return f"{mm / 1000:g} m"


def check(layout: "Layout", rule: str = "tia-569") -> list[Problem]:
    """Which telecommunications spaces of the layout are too small, or serve too much: a TR
    smaller than its served area needs or serving more than one TR may (add a room), an
    equipment or entrance room under its least area, a TE serving more than one TE may, and a TR
    or equipment room lower than the least clear height (a warning).

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    rule
        The rule row of ``data/room_sizing.toml``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    r = rules(rule)
    out: list[Problem] = []
    for s in layout.spaces:
        if s.kind not in SIZED:
            continue
        served = served_m2(layout, s)
        if s.kind == "telecommunications-room":
            t = tr_size(served)
            if t is None:
                most = tr_sizes()[-1].max_served_m2
                out.append(Problem("served", f"{s.name} serves {served:g} m²; one TR serves at "
                                   f"most {most:g} m², so add a room.", (s.name,)))  # fmt: skip
                t = tr_sizes()[-1]
            have, need = (
                dimensions_mm(s),
                (min(t.width_mm, t.depth_mm), max(t.width_mm, t.depth_mm)),
            )
            if have[0] < need[0] or have[1] < need[1]:
                out.append(Problem("size", f"{s.name} is {_m(have[1])} x {_m(have[0])}; a TR "
                                   f"serving {served:g} m² is at least {_m(need[1])} x "
                                   f"{_m(need[0])}.", (s.name,)))  # fmt: skip
        elif s.kind == "telecommunications-enclosure":
            if served > r.te_max_served_m2:
                out.append(Problem("served", f"{s.name} serves {served:g} m²; a TE serves at "
                                   f"most {r.te_max_served_m2:g} m².", (s.name,)))  # fmt: skip
        else:
            need_m2 = max(r.er_min_m2, round(served * r.er_area_pct / 100, 1))
            if s.area_m2 < need_m2:
                out.append(Problem("size", f"{s.name} is {s.area_m2:g} m²; it needs at least "
                                   f"{need_m2:g} m².", (s.name,)))  # fmt: skip
        if s.kind != "telecommunications-enclosure" and _height(layout, s) < r.min_height_mm:
            out.append(Problem("height", f"{s.name} has {_m(_height(layout, s))} clear; it "
                               f"needs {_m(r.min_height_mm)}.", (s.name,), "warning"))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Space", "Kind", "Size (m)", "Area (m²)", "Serves (m²)", "Needs", "Status")


def _needs(layout, s, r: Rules) -> str:
    served = served_m2(layout, s)
    if s.kind == "telecommunications-room":
        t = tr_size(served) or tr_sizes()[-1]
        return f"{_m(max(t.width_mm, t.depth_mm))} x {_m(min(t.width_mm, t.depth_mm))}"
    if s.kind == "telecommunications-enclosure":
        return f"serves {r.te_max_served_m2:g} m² or less"
    return f"{max(r.er_min_m2, round(served * r.er_area_pct / 100, 1)):g} m²"


def schedule(layout: "Layout", rule: str = "tia-569") -> list[tuple]:
    """The room sizing schedule: a row for each TR, TE, equipment and entrance room, with the
    columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    rule
        The rule row.

    Returns
    -------
    list[tuple]
        The rows.
    """
    r = rules(rule)
    problems = check(layout, rule)
    out = []
    for s in layout.spaces:
        if s.kind not in SIZED:
            continue
        a, b = dimensions_mm(s)
        mine = [p for p in problems if s.name in p.refs]
        status = ", ".join(p.kind for p in mine) if mine else "ok"
        out.append((s.name, s.kind.replace("-", " "), f"{b / 1000:g} x {a / 1000:g}",
                    f"{s.area_m2:g}", f"{served_m2(layout, s):g}", _needs(layout, s, r),
                    status))  # fmt: skip
    return out


def schedule_csv(layout: "Layout") -> str:
    """The room sizing schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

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
    layout: "Layout", *, text_mm: float = 2.0, title: str = "Room sizing"
) -> "Table":
    """The room sizing schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    draw.sheets.Table
        The schedule.
    """
    from ..draw.sheets import Column, Table

    cols = [Column("Space", 20), Column("Kind", 50), Column("Size (m)", 22),
            Column("Area (m²)", 18, "end"), Column("Serves (m²)", 20, "end"), Column("Needs", 40),
            Column("Status", 22)]  # fmt: skip
    note = "Sizes after ANSI/TIA-569 as specifications reproduce it (needs validation)."
    return Table(title, cols, schedule(layout), text_mm, notes=[note])
