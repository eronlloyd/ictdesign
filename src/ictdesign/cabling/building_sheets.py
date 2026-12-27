"""The drawing set of a whole building: a plan of each floor, the riser and the schedules.

``sheet_set`` puts what a building's cabling has so far on numbered sheets: every floor with its
outlets, its tenants' demarcation points and drops and its riser sleeves, the riser diagram, and the
schedules behind them. It draws the floors as they are, so it is as useful for a first look with an
architect as for the issued set.

>>> from ictdesign.cabling.risers import place, propose
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> def level(n, *spaces):
...     return Layout(Floor(f"Level {n}", rect(0, 0, 20000, 9000), level=n,
...                         elevation_mm=(n - 1) * 4000), list(spaces))
>>> building = [
...     level(1, Space("equipment-room", "1E1", rect(0, 5000, 5000, 4000)),
...           Space("work-area", "101", rect(6000, 0, 9000, 9000), use="retail", tenant="Tea")),
...     level(2, Space("telecommunications-room", "2T1", rect(0, 6000, 3000, 3000)),
...           Space("work-area", "201", rect(6000, 0, 9000, 9000), use="office", tenant="Law"))]
>>> riser = propose(building)
>>> sheets = sheet_set(building, place("Corner House", building, riser), riser=riser)
>>> [(s.number, s.title) for s in sheets.sheets]  # doctest: +NORMALIZE_WHITESPACE
[('T-101', 'Level 1 telecommunications plan'), ('T-102', 'Level 2 telecommunications plan'),
 ('T-601', 'Backbone riser diagram'), ('T-602', 'Telecommunications schedules')]
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from ..draw import INK, Circle, Drawing, Line, Polygon, Rect, Text
from ..draw.sheets import (
    Legend,
    Project,
    Scale,
    Sheet,
    SheetSet,
    Table,
    View,
    flow,
    stroke_sample,
)
from .risers import Proposal
from .risers import schedule_table as strands_table
from .serving import schedule_table as served_table
from .tenants import Connection, connect, plan
from .tenants import schedule_table as tenants_table

if TYPE_CHECKING:
    from ..spaces.backbone import BuildingBackbone
    from ..spaces.floor import Layout

__all__ = ["sheet_set"]

_PLAN_NOTES = (
    "Outlets, demarcation points and riser sleeves are first positions, to coordinate with the "
    "architect, the furniture and the ceiling before they are issued for construction.",
    "Cable lengths are estimates, square to the building.",
)
_RISER_NOTES = (
    "Diagram, not to scale: the plans show where each sleeve goes through its floor.",
    "Seal every sleeve through a rated floor with a listed firestop system, the empty ones too.",
)


def _legend(plan_: Drawing, floor: Layout, connections: Sequence[Connection]) -> Legend | None:
    """The symbols a floor's plan uses, in its own colors."""
    entries: list[tuple[list, str]] = []
    if any(o.mounting not in ("floor", "ceiling") for o in floor.outlets):
        entries.append((_outlet(plan_), "Outlet on a wall"))
    if any(o.mounting == "floor" for o in floor.outlets):
        box = Rect(4.25, 0.75, 3.5, 3.5, fill="#ffffff", stroke=_color(plan_, "outlet"), width=0.2)
        entries.append(([box, *_outlet(plan_)], "Outlet in a floor box"))
    if any(o.mounting == "ceiling" for o in floor.outlets):
        ring = Circle(6, 2.5, 2.1, fill="#ffffff", stroke=_color(plan_, "outlet"), width=0.2)
        entries.append(([ring, *_outlet(plan_)], "Outlet at the ceiling"))
    if any(c.point for c in connections):
        color = _color(plan_, "demarc")
        frame = [Rect(6 - r, 2.5 - r, 2 * r, 2 * r, fill="none", stroke=color, width=0.2)
                 for r in (2.0, 1.5)]  # fmt: skip
        entries.append(([*frame, Text(6, 2.5, "D", 2.0, color=color)], "Tenant's demarcation"))
        entries.append((stroke_sample(_color(plan_, "drop")), "Drop to a tenant"))
    if floor.risers:
        color = _color(plan_, "riser")
        cross = [Line(4.6, 2.5, 7.4, 2.5, stroke=color, width=0.2),
                 Line(6, 1.1, 6, 3.9, stroke=color, width=0.2)]  # fmt: skip
        entries.append(([Circle(6, 2.5, 2.0, fill="none", stroke=color, width=0.2), *cross],
                        "Riser sleeve"))  # fmt: skip
    return Legend("Legend", entries) if entries else None


def _color(plan_: Drawing, style: str) -> str:
    return plan_.styles[style].stroke or INK


def _outlet(plan_: Drawing) -> list:
    return [Polygon(((4.6, 1.3), (7.4, 1.3), (6, 3.7)), fill="none",
                    stroke=_color(plan_, "outlet"), width=0.2)]  # fmt: skip


def sheet_set(layouts: Iterable[Layout], backbone: BuildingBackbone | None = None, *,
              connections: Iterable[Connection] | None = None, riser: Proposal | None = None,
              project: Project | None = None, paper: str = "ARCH D", tables: Iterable[Table] = (),
              year: str = "") -> SheetSet:  # fmt: skip
    """A building's telecommunications drawing set.

    T-101 on are the floor plans, the lowest first, T-601 is the riser diagram and T-602 on are the
    schedules: the backbone cables, the strands behind them, the tenants' connections and the rooms
    each telecommunications room serves, then ``tables``.

    Parameters
    ----------
    layouts
        The floors, the lowest first.
    backbone
        The building's backbone, as ``risers.place`` or ``spaces.backbone.building`` gives it; no
        riser diagram without one.
    connections
        The tenants' connections on all of the floors; those of ``tenants.connect`` when none are
        given.
    riser
        The proposal the backbone comes from, for the schedule of its strands.
    project
        What the title blocks say; the backbone's name, "Issued for review", by default. A project
        with no notice gets the library's.
    paper
        A ``draw.sheets.PAPER`` size.
    tables
        More schedules, such as ``spaces.uses.schedule_table``.
    year
        The notice's year; the release's by default.

    Returns
    -------
    SheetSet
        The set; ``pages()`` draws it and ``pdf()`` writes it.
    """
    from ..refsheets.layout import YEAR, notice

    floors = list(layouts)
    if project is None:
        project = Project(backbone.name if backbone else "Building", issue="Issued for review")
    if not project.notice:
        project = replace(project, notice=notice(year or YEAR))
    found = {lay.floor.name: list(connect(lay)) for lay in floors} if connections is None else {}
    for c in connections or ():
        found.setdefault(c.floor, []).append(c)

    out = SheetSet(project, [], paper)
    area = out.split(notes=True)[0]
    for i, lay in enumerate(floors, 1):
        mine = found.get(lay.floor.name, [])
        marked = [(o.x_mm - 300, o.y_mm - 300, o.x_mm + 1100, o.y_mm + 300) for o in lay.outlets]
        drawn = plan(lay, mine, title="", avoid=marked)  # room names clear of outlets and tags
        out.sheets.append(Sheet(f"T-1{i:02d}", f"{lay.floor.name} telecommunications plan",
                                [View(drawn, area, "fit", f"{lay.floor.name} plan", "1",
                                      ref=f"plan-{i}", min_text_mm=out.min_text_mm)],
                                notes=list(_PLAN_NOTES),
                                legend=_legend(drawn, lay, mine)))  # fmt: skip
    seq = 1
    if backbone is not None:
        from ..schematic.models import from_backbone

        diagram = from_backbone(backbone).drawing()
        out.sheets.append(Sheet("T-601", "Backbone riser diagram",
                                [View(diagram, area, _as_drawn(diagram, area),
                                      "Backbone riser diagram", "1", graphic_scale=False)],
                                notes=list(_RISER_NOTES)))  # fmt: skip
        seq = 2
    listed: list[Table] = []
    if backbone is not None:
        from ..spaces.backbone import schedule_table

        listed.append(schedule_table(backbone))
    if riser is not None:
        listed.append(strands_table(riser))
    if any(found.values()):
        listed.append(tenants_table([c for lay in floors for c in found.get(lay.floor.name, [])]))
    if any(s.kind == "work-area" for lay in floors for s in lay.spaces):
        listed.append(served_table(floors))
    for i, placed in enumerate(flow([*listed, *tables], out.area), seq):
        out.sheets.append(Sheet(f"T-6{i:02d}", "Telecommunications schedules", tables=placed))
    return out


def _as_drawn(diagram: Drawing, box: tuple[float, float, float, float]) -> Scale:
    """A diagram's scale on a sheet: as large as fits, but no more than twice as drawn, so its text
    stays in proportion."""
    _, _, w, h = diagram.view
    return Scale(max(w / box[2], h / (box[3] - View.TITLE_MM), 0.5), "NTS")
