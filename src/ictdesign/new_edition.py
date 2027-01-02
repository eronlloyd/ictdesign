"""Step through a new edition of a standard: take the provisions of the edition before it, and say
of each row whether it is the same, changed or gone (#744).

A new edition changes a few clauses and renumbers many. Drafting it from nothing loses the review
each row already had, and copying the file says that nothing changed when nobody looked. Here each
provision of the old edition gets a step:

* ``copy``: the new edition asks the same, at the same clause or another;
* ``change``: it asks something else, in the provision or in one of its values;
* ``remove``: it no longer asks it.

``carry`` applies the steps and gives the new edition as a ``provisions.Document``. A step taken by
a person (``by``) who compared the row with the new edition validates it; any other leaves it
``proposed``. A provision with no step is carried over too, marked as not compared yet, so
``distill.unready`` stops a release until every row has been looked at. Page numbers belong to
an edition, so a row that is stepped through keeps none but the ``page`` its step gives.

>>> from ictdesign.provisions import document
>>> old = document("osha-1910-303")
>>> steps = [
...     Step("working-space/width", "copy", by="R. Lee"),
...     Step("working-space/projection", "copy", by="R. Lee"),
...     Step("working-space/projection", "change", name="projection_mm",
...          changes={"value": 150, "stated": "150 mm"}, by="R. Lee"),
...     Step("working-space/no-storage", "remove", why="Moved to another section"),
... ]
>>> d = carry(old, "2031", steps, source="An edition made up for this example")
>>> d.document.id, len(d.left), [p.point for p in d.removed]
('osha-1910-303:2031', 19, ['working-space/no-storage'])
>>> d.document.limit("working-space/projection", "projection_mm").value
150
>>> d.document["working-space/width"].status, d.document["working-space/depth"].status
('validated', 'proposed')

The steps are plain rows, so the work can stop and go on: ``step_csv`` writes a sheet with a line
for each provision and value of the old edition and the steps taken so far, and ``read_steps``
reads the filled sheet back. The library reads no standard and calls no model: a person, or an agent
the person lets read the text, compares the rows with it.

Provisional: names may change before 1.0.
"""

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any

from .data import DataError
from .provisions import Document, Provision, Value, from_dict

__all__ = ["ACTIONS", "Draft", "Step", "carry", "read_steps", "step_csv"]

ACTIONS = ("copy", "change", "remove")

_FIXED = {"document", "edition", "point", "values", "cases", "status", "validated_by"}
_ROW = tuple(f.name for f in fields(Provision) if f.name not in _FIXED)
_VALUE = tuple(f.name for f in fields(Value) if f.name not in {"status", "validated_by"})


@dataclass(frozen=True, slots=True)
class Step:
    """What a new edition does with one row: the ``point`` of the provision and the ``action``
    (one of ``ACTIONS``). ``name`` picks one of its values, with ``when`` if several have that name;
    a value with no step of its own goes with its provision, and a step for a value doesn't stand in
    for one for its provision. ``changes`` holds the new fields, such
    as ``{"clause": "5.2", "value": 1400}``: a ``copy`` may change the ``clause`` and ``page``
    alone. ``why`` is a note for the next reader, and ``by`` the person who compared the row with
    the new edition."""

    point: str
    action: str
    name: str = ""
    when: str = ""
    changes: Mapping[str, Any] = field(default_factory=dict)
    why: str = ""
    by: str = ""

    def __post_init__(self) -> None:
        where = self.label
        if self.action not in ACTIONS:
            raise DataError(f"{where}: the step is one of {', '.join(ACTIONS)}, not "
                            f"“{self.action}”.")  # fmt: skip
        known = _VALUE if self.name else _ROW
        allowed = {"copy": ("clause", "page"), "change": known, "remove": ()}[self.action]
        odd = [k for k in self.changes if k not in allowed]
        if odd:
            raise DataError(f"{where}: a {self.action} can't set {', '.join(odd)}"
                            f"{'; it sets ' + ', '.join(allowed) if allowed else ''}.")  # fmt: skip
        if self.action == "change" and not self.changes:
            raise DataError(f"{where}: a change says what changes.")

    @property
    def label(self) -> str:
        """The row it is about, for messages."""
        return " ".join(x for x in (self.point, self.name, f"({self.when})" if self.when else "")
                        if x)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Draft:
    """A new edition being drafted: the ``document`` as the steps make it, the provisions
    ``copied``, ``changed``, ``removed`` (as they were in the old edition) and ``added``, and those
    ``left`` to step through, in the order of the old edition."""

    document: Document
    copied: tuple[Provision, ...] = ()
    changed: tuple[Provision, ...] = ()
    removed: tuple[Provision, ...] = ()
    added: tuple[Provision, ...] = ()
    left: tuple[Provision, ...] = ()

    @property
    def done(self) -> bool:
        """Whether every provision of the old edition has a step."""
        return not self.left

    def __str__(self) -> str:
        counts = ", ".join(f"{len(getattr(self, k))} {k}" for k in
                           ("copied", "changed", "removed", "added", "left"))  # fmt: skip
        return f"{self.document.id}: {counts}"


def carry(previous: Document, edition: str, steps: Iterable[Step] = (), *, source: str,
          name: str = "", url: str = "", added: Iterable[Provision] = ()) -> Draft:  # fmt: skip
    """The next edition of a document, from the steps taken so far.

    Parameters
    ----------
    previous
        The edition before it.
    edition
        The new edition.
    steps
        What the new edition does with each row; for two steps on one row, the later one counts. To
        remove a provision removes those under it too.
    source
        Where the new edition's rows come from.
    name
        The document's name, when it has changed.
    url
        The new edition's address, if it has one.
    added
        Provisions that only the new edition has; their document and edition are set here.

    Returns
    -------
    Draft
        The draft, release 0, and what is left to do.

    Raises
    ------
    DataError
        A step names a row the old edition doesn't have, or more than one; the edition is the old
        one; a provision is kept under one removed; or a changed row doesn't read.
    """
    if edition.strip().lower() == previous.edition.lower():
        raise DataError(f"{previous.id} is the edition to start from; give the new one.")
    rows: dict[str, Step] = {}
    of_values: dict[str, dict[int, Step]] = {}
    for s in steps:
        if s.point not in previous or previous[s.point].point != s.point:
            raise DataError(f"{previous.id} has no provision “{s.point}” to {s.action}.")
        if not s.name:
            rows[s.point] = s
            continue
        of_values.setdefault(s.point, {})[_which(previous[s.point], s)] = s
    gone = {
        p.point
        for p in previous
        if any(
            (row := rows.get(at)) is not None and row.action == "remove"
            for at in _and_above(p.point)
        )
    }
    kept: list[Provision] = []
    sorted_: dict[str, list[Provision]] = {k: [] for k in ("copied", "changed", "removed", "left")}
    for p in previous:
        row, own = rows.get(p.point), of_values.get(p.point, {})
        if p.point in gone:
            if row is not None and row.action != "remove":
                raise DataError(f"{p.id} is kept under a provision that is removed: remove it too, "
                                "or add it at another point.")  # fmt: skip
            sorted_["removed"].append(p)
            continue
        new = _stepped(p, edition, row, own, previous.edition)
        kept.append(new)
        if row is None:
            sorted_["left"].append(p)
        else:
            same = all(s.action == "copy" for s in (row, *own.values()))
            sorted_["copied" if same else "changed"].append(new)
    extra = tuple(replace(p, document=previous.slug, edition=edition) for p in added)
    draft = replace(previous, edition=edition, name=name or previous.name, source=source, url=url,
                    release=0, provisions=(*kept, *extra))  # fmt: skip
    # Read back as a file is, so what a change put in is held to the same rules.
    doc = from_dict(draft.to_dict(), draft.id)
    return Draft(doc, added=extra, **{k: tuple(v) for k, v in sorted_.items()})


def _and_above(point: str) -> list[str]:
    parts = point.split("/")
    return ["/".join(parts[:k]) for k in range(len(parts), 0, -1)]


def _which(p: Provision, s: Step) -> int:
    """Which of a provision's values a step is about."""
    found = [k for k, v in enumerate(p.values) if v.name == s.name and s.when in ("", v.when)]
    if len(found) == 1:
        return found[0]
    if not found:
        have = ", ".join(dict.fromkeys(v.name for v in p.values)) or "none"
        raise DataError(f"{p.id} has no value {s.label.removeprefix(s.point).strip()}; it has "
                        f"{have}.")  # fmt: skip
    raise DataError(f"{p.id} has {len(found)} values named {s.name}: give the step the when of "
                    "the one it is about.")  # fmt: skip


def _stepped(p: Provision, edition: str, row: Step | None, own: Mapping[int, Step],
             before: str) -> Provision:  # fmt: skip
    """A provision as the new edition has it."""
    values = []
    for k, v in enumerate(p.values):
        s = own.get(k, row)
        if s is not None and s.action == "remove":
            continue
        new = replace(v, status="proposed", validated_by="", page="" if s else v.page)
        if k in own and s is not None:
            # A value's old wording doesn't describe its new number.
            fresh: dict[str, Any] = {"stated": ""} if "value" in s.changes else {}
            new = replace(new, **{**fresh, **s.changes, **_noted(v.note, s)})
        values.append(new if s is None or not s.by else _checked(new, s.by))
    new_row = replace(p, edition=edition, values=tuple(values), status="proposed", validated_by="")
    if row is None:
        note = f"Carried over from the {before} edition; not compared with this one yet."
        return replace(new_row, note=f"{p.note} {note}".strip())
    # The row's own source cites the edition it was drafted from.
    cite = re.sub(rf"(?<!\w){re.escape(before)}(?!\w)", lambda _: edition, p.source)
    new_row = replace(new_row, **{"source": cite, "page": "", **row.changes, **_noted(p.note, row)})
    return _checked(new_row, row.by) if row.by else new_row


def _noted(note: str, s: Step) -> dict[str, Any]:
    """The row's note with the step's reason added to it."""
    if not s.why:
        return {}
    return {"note": f"{s.changes.get('note', note)} {s.why}".strip()}


def _checked[Row: (Provision, Value)](row: Row, by: str) -> Row:
    return replace(row, status="validated", validated_by=by)


_COLUMNS = ("point", "name", "when", "summary", "value", "stated", "clause", "page", "step",
            "new_value", "new_stated", "new_clause", "new_page", "new_summary", "why",
            "by")  # fmt: skip
_NEW = {"new_value": "value", "new_stated": "stated", "new_clause": "clause", "new_page": "page",
        "new_summary": "summary"}  # fmt: skip


def step_csv(previous: Document, steps: Iterable[Step] = ()) -> str:
    """The sheet to step through an edition on: a line for each provision of the old edition and,
    under it, one for each of its values, with the steps taken so far.

    Fill in ``step`` (``copy``, ``change`` or ``remove``), what is new in the ``new_`` columns,
    ``why`` and ``by``. A value's line can stay empty: it then goes with its provision. A change to
    another field needs a ``Step`` in code, and the sheet refuses to drop one.

    Parameters
    ----------
    previous
        The old edition.
    steps
        The steps taken so far.

    Returns
    -------
    str
        The CSV text.

    Raises
    ------
    DataError
        A step names a row the document doesn't have, or changes a field the sheet has no column
        for.
    """
    taken: dict[tuple[str, int], Step] = {}
    for s in steps:
        if s.point not in previous:
            raise DataError(f"{previous.id} has no provision “{s.point}” to {s.action}.")
        if odd := set(s.changes) - set(_NEW.values()):
            raise DataError(f"{s.label}: the sheet has no column for {', '.join(sorted(odd))}.")
        taken[s.point, _which(previous[s.point], s) if s.name else -1] = s
    out = io.StringIO()
    w = csv.DictWriter(out, _COLUMNS, lineterminator="\n", restval="")
    w.writeheader()
    for p in previous:
        rows = [(-1, {"point": p.point, "summary": p.summary, "clause": p.clause, "page": p.page})]
        rows += [(k, {"point": p.point, "name": v.name, "when": v.when, "value": str(v.value),
                      "stated": v.stated, "clause": v.clause, "page": v.page})
                 for k, v in enumerate(p.values)]  # fmt: skip
        for k, row in rows:
            took = taken.get((p.point, k))
            filled = {} if took is None else {
                "step": took.action, "why": took.why, "by": took.by,
                **{c: str(took.changes[f]) for c, f in _NEW.items()
                   if f in took.changes}}  # fmt: skip
            w.writerow({**row, **filled})
    return out.getvalue()


def read_steps(sheet: str) -> list[Step]:
    """The steps on a filled sheet (``step_csv``). Lines with no step are left out.

    Parameters
    ----------
    sheet
        The CSV text.

    Returns
    -------
    list[Step]
        The steps, in the order of the sheet.

    Raises
    ------
    DataError
        A column is missing, a line has something new but no step, or a step doesn't read.
    """
    rows = csv.DictReader(io.StringIO(sheet))
    if lacks := [c for c in ("point", "name", "when", "step") if c not in (rows.fieldnames or ())]:
        raise DataError(f"The sheet has no column {', '.join(lacks)}.")
    out = []
    for n, row in enumerate(rows, 2):
        cell = {k: (v or "").strip() for k, v in row.items() if k}
        new: dict[str, Any] = {f: cell[c] for c, f in _NEW.items() if cell.get(c)}
        action = cell["step"].lower()
        if not action:
            if new:
                raise DataError(f"Line {n}, {cell['point']}: something is new, but the step is "
                                "empty.")  # fmt: skip
            continue
        if "value" in new:
            new["value"] = _number(str(new["value"]))
        try:
            out.append(Step(cell["point"], action, cell["name"], cell["when"], new,
                            cell.get("why", ""), cell.get("by", "")))  # fmt: skip
        except DataError as e:
            raise DataError(f"Line {n}: {e}") from None
    return out


def _number(text: str) -> float | int | str:
    try:
        x = float(text)
    except ValueError:
        return text  # an expression
    return int(x) if x.is_integer() else x
