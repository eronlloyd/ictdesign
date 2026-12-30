"""Issue a sheet set again, with what changed in clouds and each sheet's revisions found.

A set is drawn from its design, so the next issue is a new set. ``revise`` compares the two by sheet
number and gives the new one ready to issue. Each plan is as it is, in its own colors, with a cloud
round each place that changed and a triangle with the revision. The changed rows of its schedules
and its changed notes are clouded too. A sheet lists the revision only when something on it changed,
so nobody types ``Sheet.revisions``.

>>> from ictdesign.draw import Drawing, Rect
>>> from ictdesign.draw.sheets import Project, Revision, Sheet, SheetSet, View
>>> def issue(*racks):
...     hall = Drawing().add(Rect(0, 0, 9000, 6000, stroke="#000"), *(
...         Rect(x, 2000, 600, 1200, stroke="#000", title=name) for name, x in racks))
...     box = (20, 20, 400, 300)
...     return SheetSet(Project("Hall 1"), [
...         Sheet("T-101", "Plan", [View(hall, box, "1:50", "Plan", "1")]),
...         Sheet("T-102", "Room", [View(Drawing().add(hall.items[0]), box, "1:50", "Room", "1")]),
...     ], "ARCH D", [Revision("A", "2026-12-01", note="Issued for review")])
>>> again = revise(issue(("R1", 1000)), issue(("R1", 1000), ("R2", 1600)),
...                Revision("B", "2026-12-30", note="Rack R2"))
>>> [(s.number, s.revisions) for s in again.set.sheets]
[('T-101', ('A', 'B')), ('T-102', ('A',))]
>>> print(again.summary())
T-101: Plan: Added: R2

The gray picture that shows the old in blue and the new in red is still there for a review:
``draw.diff.compare(old, new).drawing()``.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from .diff import CLOUD, Box, ChangeCloud, compare, draw_clouds
from .drawing import shape_bounds
from .keynotes import keynote_list
from .shapes import Group, Text
from .sheets import Heading, Sheet, SheetError, SheetSet, Table, View
from .store import Revision

__all__ = ["Revised", "revise"]

_MORE = " (continued)"  # what a part of a schedule cut to fit has after its title
_GONE = "Removed in revision "  # how the note on a schedule's removed rows starts
_SETTINGS = {"title": "title", "number": "number", "box": "place", "crop": "crop",
             "north_deg": "north arrow", "graphic_scale": "graphic scale", "marks": "marks",
             "keynotes": "keynotes", "match_lines": "match lines",
             "min_text_mm": "text size", "turn_deg": "turn"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Revised:
    """A set issued again: the ``set`` to issue, what ``changed`` on each sheet by its number, and
    the numbers of the sheets that were ``added`` and ``removed``."""

    set: SheetSet
    changed: dict[str, tuple[str, ...]] = field(default_factory=dict)
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()

    def summary(self) -> str:
        """A line for each change, for a transmittal or a revision narrative.

        Returns
        -------
        str
            The lines, by sheet.
        """
        lines = [f"{n}: {what}" for n, whats in self.changed.items() for what in whats]
        lines += [f"{n}: new sheet" for n in self.added]
        lines += [f"{n}: removed" for n in self.removed]
        return "\n".join(lines) or "No changes."


def revise(old: SheetSet, new: SheetSet, revision: Revision) -> Revised:
    """The next issue of a set, with what changed in it clouded.

    The cover, the sheet index and the general sheet follow the others, so they are not compared.

    Parameters
    ----------
    old
        The set as last issued, with its ``revisions``.
    new
        The set as it is now.
    revision
        The revision to issue it at.

    Returns
    -------
    Revised
        The set to issue and what changed. ``old`` and ``new`` stay as they are.

    Raises
    ------
    SheetError
        ``old`` has no revision, or has this one already.
    DiffError
        A view's drawings are in different units.
    """
    names = tuple(r.name for r in old.revisions)
    if not names:
        raise SheetError("The old set has no revision, so its sheets can't say what they were "
                         "issued at. Give it one, such as Revision('A').")  # fmt: skip
    if revision.name in names:
        raise SheetError(f"The old set was already issued at revision {revision.name}.")
    apart = {n for n in (old.cover and old.cover_number, new.cover and new.cover_number,
                         old.index_number, new.index_number, old.general_number,
                         new.general_number) if n}  # fmt: skip
    before = {s.number: s for s in old.sheets}
    tables = _tables(old, new, revision.name)
    changed: dict[str, tuple[str, ...]] = {}
    added: list[str] = []
    sheets: list[Sheet] = []
    for sheet in new.sheets:
        if sheet.number in apart:
            sheets.append(sheet)
            continue
        was = before.get(sheet.number)
        if was is None:
            added.append(sheet.number)
            sheets.append(replace(sheet, revisions=(revision.name,)))
            continue
        found, whats = _sheet(old, was, new, sheet, revision.name, tables)
        issued = was.revisions or names
        if whats:
            changed[sheet.number] = tuple(whats)
            issued += (revision.name,)
        sheets.append(replace(found, revisions=issued))
    there = {s.number for s in new.sheets}
    removed = tuple(s.number for s in old.sheets if s.number not in there | apart)
    out = replace(new, sheets=sheets, revisions=[*old.revisions, revision])
    return Revised(out, changed, tuple(added), removed)


def _sheet(old: SheetSet, was: Sheet, new: SheetSet, now: Sheet, revision: str,
           tables: dict[tuple[str, int], tuple[Table, list[str]]]
           ) -> tuple[Sheet, list[str]]:  # fmt: skip
    """A sheet with its changes clouded, and what they are."""
    whats: list[str] = []
    if was.title != now.title:
        whats.append(f"Sheet title: {was.title} to {now.title}")
    if (before := old.on(was)._paper.name) != (after := new.on(now)._paper.name):
        whats.append(f"Paper: {before} to {after}")
    views, left = [], list(was.views)
    for n, v in enumerate(now.views):
        name = v.title or f"View {v.number or n + 1}"
        twin = _twin(v, left)
        if twin is None:
            whats.append(f"{name}: new view")
            area = v.content().bounds()
            clouds = (ChangeCloud(area, revision, "New view"),) if area else ()
            views.append(replace(v, changes=clouds))
            continue
        left.remove(twin)
        changes = [f"{said} changed" for key, said in _SETTINGS.items()
                   if getattr(twin, key) != getattr(v, key)]  # fmt: skip
        if twin.resolved(old.system) != v.resolved(new.system):
            changes.append("scale changed")
        diff = compare(twin.content(), v.content())
        changes += [f"{c.title}: {c.label}" for c in diff.changes]
        whats += [f"{name}: {c}" for c in changes]
        views.append(replace(v, changes=diff.clouds(revision)))
    whats += [f"{v.title or 'A view'}: removed" for v in left]

    placed = []
    for i, (table, x, y) in enumerate(now.tables):
        marked, said = tables[now.number, i]
        placed.append((marked, x, y))
        whats += [f"{table.title.removesuffix(_MORE)}: {s}" for s in said]
    aside = _aside(new.on(now), placed)
    placed = [(t, x + aside, y) for t, x, y in placed]
    gone = {t.title.removesuffix(_MORE) for t, _, _ in was.tables} - {
        t.title.removesuffix(_MORE) for s in new.sheets for t, _, _ in s.tables}  # fmt: skip
    whats += [f"{title}: removed" for title in sorted(gone)]

    # the notes, the legend and what else is on the sheet, where they are
    pages = [out._page(replace(s, title="", views=[], tables=[], items=_unclouded(s)), 2, 2)
             for out, s in ((old, was), (new, now))]  # fmt: skip
    rest = compare(*pages, ignore_layers=("frame",))
    whats += [f"{c.title}: {c.label}" for c in rest.changes]
    if _keynotes(old, was) != _keynotes(new, now):
        whats.append("Keynotes changed")
    words: list[Box] = [b for i, t, _ in pages[1].walk() if isinstance(i, Text)
                        if (b := shape_bounds(i, t, i.size))]  # fmt: skip
    drawn = draw_clouds(rest.clouds(revision), lambda x, y: (x, y), words)
    return replace(now, views=views, tables=placed, items=[*_unclouded(now), *drawn]), whats


def _aside(out: SheetSet, placed: Sequence[tuple[Table, float, float]]) -> float:
    """How far to move a sheet's tables to the right so that the triangles left of them stay on the
    sheet; nothing when the sheet has no room for it."""
    left, _, wide, _ = out.area
    over = max((left - (x - 4 * t.size) for t, x, _ in placed if t.marks), default=0.0)
    room = min((left + wide - x - t.width for t, x, _ in placed), default=0.0)
    return over if 0 < over <= room else 0.0


def _unclouded(sheet: Sheet) -> list[Any]:
    """A sheet's items without the clouds an earlier ``revise`` put on it."""
    return [i for i in sheet.items
            if not (isinstance(i, Group) and i.meta and i.meta.kind == CLOUD)]  # fmt: skip


def _keynotes(out: SheetSet, sheet: Sheet) -> list[Any]:
    return keynote_list(out.keynotes, out.sheet_keynotes(sheet)) if out.keynotes else []


def _twin(view: View, others: Sequence[View]) -> View | None:
    """The view of the last issue that this one was: by its ``ref``, its number, then its title."""
    for key in ("ref", "number", "title"):
        mine = getattr(view, key)
        found = next((v for v in others if mine and getattr(v, key) == mine), None)
        if found:
            return found
    return others[0] if len(others) == 1 and not (view.ref or view.number or view.title) else None


def _tables(old: SheetSet, new: SheetSet, revision: str
            ) -> dict[tuple[str, int], tuple[Table, list[str]]]:  # fmt: skip
    """Each table of the new set, by its sheet and its place on it, with its changed rows marked,
    and what changed. The parts of a schedule cut to fit are compared as one, so a row that went
    from one part to the next has not changed."""
    was: dict[str, list[Table]] = {}
    for s in old.sheets:
        for t, _, _ in s.tables:
            was.setdefault(t.title.removesuffix(_MORE), []).append(t)
    now: dict[str, list[tuple[tuple[str, int], Table]]] = {}
    for s in new.sheets:
        for i, (t, _, _) in enumerate(s.tables):
            now.setdefault(t.title.removesuffix(_MORE), []).append(((s.number, i), t))
    out: dict[tuple[str, int], tuple[Table, list[str]]] = {}
    for title, parts in now.items():
        before = was.get(title, [])
        same = bool(before) and _headings(before[0]) == _headings(parts[0][1])
        rows = [tuple(r) for t in before for r in t.rows if not isinstance(r, Heading)]
        mine = [tuple(r) for _, t in parts for r in t.rows if not isinstance(r, Heading)]
        wide = _key(rows, mine, len(parts[0][1].columns))
        there = Counter(rows)
        keys = {r[:wide] for r in rows}
        gone = [r[:wide] for r in rows if r[:wide] not in {m[:wide] for m in mine}]
        for k, (at, t) in enumerate(parts):
            marks, said = [], []
            for r in t.rows:
                if isinstance(r, Heading) or (same and there[tuple(r)]):
                    marks.append("")
                    if not isinstance(r, Heading):
                        there[tuple(r)] -= 1
                    continue
                marks.append(revision)
                if same:
                    kind = "changed" if tuple(r)[:wide] in keys else "added"
                    said.append(f"{_named(tuple(r)[:wide])} {kind}")
            if not same:
                said = ["new schedule" if not before else "other columns"]
            notes = list(t.notes)
            if same and k < len(before) and notes != _typed(before[k]):
                said.append("notes changed")
            if same and gone and k == len(parts) - 1:
                listed = ", ".join(_named(g) for g in gone)
                notes.append(f"{_GONE}{revision}: {listed}.")
                said += [f"{_named(g)} removed" for g in gone]
            changed = any(marks)
            out[at] = replace(t, marks=marks if changed else [], notes=notes), said
    return out


def _typed(t: Table) -> list[str]:
    """A table's notes without the ones ``revise`` adds."""
    return [n for n in t.notes if not n.startswith(_GONE)]


def _headings(t: Table) -> list[str]:
    return [c.heading for c in t.columns]


def _key(old: Iterable[tuple[Any, ...]], new: Iterable[tuple[Any, ...]], columns: int) -> int:
    """How many of the first columns it takes to tell a table's rows apart."""
    old, new = list(old), list(new)
    return next((n for n in range(1, columns)
                 if all(len({r[:n] for r in rows}) == len(rows) for rows in (old, new))),
                columns)  # fmt: skip


def _named(key: tuple[Any, ...]) -> str:
    return " ".join(str(k) for k in key if str(k))
