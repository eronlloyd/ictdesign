"""The report of a tray study read from a file (``routing.tray_records``), as a sheet set.

``tray_report(case)`` lays out: a summary with every problem in words, each tray tier's fill
against its limit at its worst stretch, and what was taken for granted; for each start rack, its
cables over the floor plan with the trays' cross-sections and as a Sankey diagram; the coils left
in the trays; how far each assembly has to reach; and the numbered tray nodes to write routes by.
``SheetSet.pdf`` writes it with every tray tier on layers of its own.

>>> from ictdesign.routing.tray_records import example, run
>>> report = tray_report(run(example()))
>>> for s in report.ordered():
...     print(s.number, s.title)
T-001 Summary
T-101 Cables from MDA
T-102 Cables from MDA, by distance
T-501 Slack coils
T-601 Cable lengths
T-901 Tray nodes
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .branch_views import branch_diagram, branch_plan, tray_node_plan
from .tray_coils import coil_views
from .tray_study import TierFill, tray_nodes

if TYPE_CHECKING:
    from ..draw.sheets import Project, SheetSet, Table
    from .tray_records import TrayCase

__all__ = ["tray_report", "fill_words", "length_rows"]

TEXT_MM = 2.6  # the tables' text on the sheet


def fill_words(f: TierFill) -> str:
    """Which limits a tray tier is over or under at its worst stretch, in words.

    >>> fill_words(TierFill("Row A", 1, 10, (), 30.0, 50.0, 25.0, 40.0, "dense", ""))
    'Under the limit, over the target'
    """
    if not f.cables:
        return "Empty"
    if f.limit_pct is None:
        return "No fill rule applies"
    limit = f"the limit for the grip on {f.limited_by}" if f.limited_by else "the limit"
    if f.fill_pct > f.limit_pct:
        return f"OVER {limit}"
    if f.status == "over":
        return f"Under {limit}, but stacked TOO DEEP"
    if not f.target_pct:
        return f"Under {limit}"
    dense = f.fill_pct > f.target_pct
    return f"Under {limit}{', over' if dense else ' and'} the target"


def length_rows(case: TrayCase) -> list[dict]:
    """A row for each assembly on each route, the shortest of its cables to spare first: the
    ``quantity``, the ``route_m`` along the trays with its slack, the longest ``drops_m`` inside
    the racks, and the ``needs_m`` they make, against the assembly's ``length_m``."""
    rows: dict[tuple[str, str], dict] = {}
    for r in case.reaches:
        now = rows.setdefault((r.assembly, r.route), {
            "assembly": r.assembly, "route": r.route, "quantity": 0, "route_m": r.route_m,
            "drops_m": 0.0, "needs_m": 0.0, "length_m": r.length_m, "spare_m": None,
            "result": "Cut to fit"})  # fmt: skip
        now["quantity"] += r.quantity
        if r.status == "decommissioning":  # nothing left to reach
            if not now["needs_m"]:
                now["result"] = "Coming out"
            continue
        if now["result"] == "Coming out":
            now["result"] = "Cut to fit"
        if r.needs_m > now["needs_m"]:
            now.update(drops_m=r.drops_m, needs_m=r.needs_m, spare_m=r.spare_m)
        if r.spare_m is not None:
            now["result"] = "TOO SHORT" if now["spare_m"] < 0 else "Reaches"
    return sorted(rows.values(), key=lambda x: (x["spare_m"] is None, x["spare_m"] or 0.0))


def _summary(case: TrayCase) -> list[Table]:
    from ..draw.sheets import Column, Heading, Table

    study = case.study
    text = [Column("No.", 12, "end"), Column("What is wrong", 194)]
    rows = [(str(i), p) for i, p in enumerate(case.problems, 1)]
    out = [Table("Problems", text, rows or [("", "None: no tray is over its limit, and every "
                                                 "cable reaches.")], TEXT_MM)]  # fmt: skip
    cols = [
        Column("Tray", 40), Column("Tray tier", 17, "middle"), Column("Cables", 19, "end"),
        Column("Fill", 17, "end", "%"), Column("Limit", 17, "end", "%"),
        Column("Target", 20, "end", "%"), Column("Verdict at its fullest", 76),
    ]  # fmt: skip

    def fills(phase: int | None) -> list[tuple[str, ...]]:
        got = sorted(study.fills(phase=phase),
                     key=lambda f: -f.fill_pct / (f.limit_pct or 100.0))  # fmt: skip
        return [(f.pathway, str(f.tier), f"{f.cables:,}", f"{f.fill_pct:.1f}",
                 "" if f.limit_pct is None else f"{f.limit_pct:.1f}",
                 "" if f.target_pct is None else f"{f.target_pct:g}", fill_words(f))
                for f in got if f.cables or phase is None]  # fmt: skip

    notes = [
        "Limit: the fill standard's, or less where a trunk's pulling grip has to pass over the "
        "cables already there."
    ]
    out.append(Table("Tray fill with everything in, the fullest first", cols, fills(None), TEXT_MM,
                     notes))  # fmt: skip
    r = case.records
    many = {a.name: 0 for a in r.assemblies}
    for x in study.loads:
        many[x.assembly] += x.quantity
    made = study.assemblies
    out.append(Table("Assemblies", [
        Column("Name", 40), Column("Cables", 19, "end"), Column("Cable", 21, "end", "mm"),
        Column("Pulling grip", 26, "end", "mm"), Column("Description", 100),
    ], [(a.name, f"{many[a.name]:,}", f"{made[a.name].cable.od_mm:.1f}",
         f"{made[a.name].grip_od_mm:.1f}" if made[a.name].grip_od_mm else "", a.build)
        for a in r.assemblies], TEXT_MM))  # fmt: skip
    if case.notes:
        rows = [(str(i), n) for i, n in enumerate(case.notes, 1)]
        text = [Column("No.", 12, "end"), Column("Note", 194)]
        out.append(Table("Taken for granted", text, rows, TEXT_MM))
    if len(study.phases) > 1:
        steps: list[tuple[str, ...] | Heading] = []
        for p in study.phases:
            steps += [Heading(f"After phase {p}"), *fills(p)]
        out.append(Table("Tray fill as each phase leaves it", cols, steps, TEXT_MM))
    return out


def _lengths(case: TrayCase) -> Table:
    from ..draw.sheets import Column, Table

    cols = [
        Column("Assembly", 46, key="assembly"), Column("Route", 52, key="route"),
        Column("Cables", 20, "end", key="quantity", format=",d"),
        Column("Along trays", 30, "end", "m", key="route_m", format=".2f"),
        Column("In racks", 26, "end", "m", key="drops_m", format=".2f"),
        Column("Needs", 22, "end", "m", key="needs_m", format=".2f"),
        Column("Length", 24, "end", "m", key="length_m"),
        Column("Spare", 22, "end", "m", key="spare_m", format=".2f"),
        Column("Result", 28, key="result"),
    ]  # fmt: skip
    slack = case.records.slack_mm / 1000
    notes = [
        f"Along trays: from rack top to rack top, with {slack:g} m of slack at each end.",
        "In racks: from the rack tops down to the ports, for the cable that needs most.",
    ]
    return Table.from_records("Cable lengths, the least to spare first", cols, length_rows(case),
                              size=TEXT_MM, notes=notes)  # fmt: skip


def tray_report(case: TrayCase, *, paper: str = "ANSI C", project: Project | None = None,
                densities: bool = True) -> SheetSet:  # fmt: skip
    """The report of a study as a sheet set.

    Parameters
    ----------
    case
        The study, run (``tray_records.run``).
    paper
        The sheets' size (``draw.sheets.paper``).
    project
        What the title blocks say; the hall's name when it is None.
    densities
        Whether the plans show each tray's fill from rack to rack too.

    Returns
    -------
    SheetSet
        The set; ``pages()`` draws it and ``pdf()`` writes it.
    """
    from ..draw.sheets import Project, Sheet, SheetSet, View, flow

    name = case.records.name
    project = project or Project(f"{name}: cable tray study", issue="Tray study", stamps=())
    ss = SheetSet(project, [], paper, cover=False, index_number="")
    area = ss.area

    def listed(first: str, title: str, tables: list[Table]) -> None:
        for k, placed in enumerate(flow(tables, area, gap=8.0)):
            more = " (continued)" if k else ""
            ss.sheets.append(Sheet(f"{first[:-2]}{int(first[-2:]) + k:02d}", title + more,
                                   tables=placed))  # fmt: skip

    listed("T-001", "Summary", _summary(case))
    n = 101
    for s in case.starts:
        tree = case.study.branches(s)
        for d, title in (
            (
                branch_plan(case.study.layout, tree, densities=densities, title=""),
                f"Cables from {s}",
            ),
            (branch_diagram(tree, title=""), f"Cables from {s}, by distance"),
        ):
            ss.sheets.append(Sheet(f"T-{n}", title, [View(d, area, "NTS")]))
            n += 1
    for k in range(0, len(case.piles), 6):
        d = coil_views(*case.piles[k : k + 6])
        ss.sheets.append(Sheet(f"T-{501 + k // 6}", "Slack coils", [View(d, area, "NTS")]))
    listed("T-601", "Cable lengths", [_lengths(case)])
    nodes = tray_node_plan(case.study.layout, tray_nodes(case.study.graph))
    ss.sheets.append(
        Sheet(
            "T-901",
            "Tray nodes",
            [View(nodes, area, "NTS")],
        )
    )
    return ss
