"""The reference data that still has to be checked against its source, and what a check found.

Each row of the data files cites its ``source``. A row that nobody has compared with that source
yet says *needs validation* there. ``pending`` lists those rows from every file, so that one
person can open a data sheet and check everything that cites it:

>>> waiting = pending()
>>> track = next(i for i in waiting if i.id == "busway:support/track")
>>> track.file, track.fields["span_in"], track.planner
('busway.toml', 60, True)

Each item has the ``kind`` of source it cites first, one of ``kinds()``: a code, a standard, a
maker's own figures. It is empty when nobody has said yet, in ``data/source_kinds.toml``, what kind
the source is:

>>> track.kind, kind_of("NFPA 70 (2023) 250.94"), kind_of("A letter")
('maker', 'code', '')
>>> [k.slug for k in kinds()]
['code', 'ahj', 'owner', 'specification', 'standard', 'practice', 'maker']

The TOML files stay the master copy. An ``Answer`` says what the check found, and ``apply`` gives
the text of each file with the answers written into it, comments and layout kept, for a pull
request that a person reviews. It writes no file itself:

>>> right = Answer(track.id, track.fingerprint, checked="2027-01-04", where="section 2.2")
>>> text = apply([right])["busway.toml"]
>>> "checked 2027-01-04, section 2.2" in text
True

A value that is wrong is corrected by the name of its field:

>>> wrong = Answer(track.id, track.fingerprint, checked="2027-01-04", fields={"span_in": 48})
>>> "span_in = 48" in apply([wrong])["busway.toml"]
True

An item's ``fingerprint`` changes with anything in its row, so an answer to a row that has changed
since is refused, not applied to something nobody checked.
"""

import hashlib
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import resources
from typing import Any

from .data import rows as _data_rows
from .errors import ICTDesignError

__all__ = ["Answer", "Item", "Kind", "ValidationError", "apply", "kind_of", "kinds", "pending"]

_MARK = re.compile(r"needs validation(?:, pending)?( and (?=the licensing check))?", re.IGNORECASE)
_HEADER = re.compile(r"^(\[\[?)([A-Za-z0-9_.-]+)\]\]?\s*(?:#.*)?$")
_NAMES = ("slug", "point", "id", "key", "name")  # the first of these a row has names it

# The files whose figures decide a hall's plan: its rows, racks, supports, trays, power, cooling
# and loads. The planner also opens whole catalogs, such as raceway parts, that it doesn't use.
_PLANNER = frozenset({
    "bend_radius", "building_joints", "busway", "ceiling_assumptions", "clearances", "cooling",
    "hall_assumptions", "hall_door_security", "pathway_components", "planning", "rack_equipment",
    "racking", "racks", "raised_floors", "routing_rules", "row_services", "structural_loads",
    "strut", "support_rules", "tray_accessories", "tray_assemblies", "tray_bridges",
    "tray_fittings", "tray_joints", "tray_sections", "tray_sizes", "tray_supports", "way_in",
})  # fmt: skip


class ValidationError(ICTDesignError):
    """An answer can't be written into the data files."""


@dataclass(frozen=True)
class Kind:
    """A kind of source: a code, a standard, an owner's requirement.

    Attributes
    ----------
    slug
        Its key: ``standard``.
    name
        What to call it in a list: ``Industry standards``.
    about
        What belongs to it.
    """

    slug: str
    name: str
    about: str


@dataclass(frozen=True)
class Item:
    """One row that needs validation.

    Attributes
    ----------
    id
        The file, table and row: ``busway:support/track``. A row with no name has its place in
        the table instead, ``telco:group/#2``, which moves when a row is added before it.
    file
        The data file, from the data folder: ``provisions/nesc.toml``.
    table
        The table the row is in.
    line
        The line the row starts at, from 1.
    fields
        The row, without its ``source``. Each quantity's name carries its unit.
    source
        Where the values come from, as the row cites it.
    planner
        Whether the row is in a file whose figures decide a hall's plan.
    fingerprint
        A hash of the whole row, ``sha256:…``.
    kind
        The slug of the kind of source cited first, one of ``kinds()``, or empty when it isn't
        known.
    """

    id: str
    file: str
    table: str
    line: int
    fields: Mapping[str, Any]
    source: str
    planner: bool
    fingerprint: str
    kind: str = ""


@dataclass(frozen=True)
class Answer:
    """What a check of one row found.

    Attributes
    ----------
    id
        The item's ``id``.
    fingerprint
        The item's ``fingerprint`` when it was checked.
    checked
        The day of the check, ``2027-01-04``.
    where
        The page, section or clause that was read.
    fields
        The fields that were wrong, with their right values. Empty when the row is right.
    """

    id: str
    fingerprint: str
    checked: str
    where: str = ""
    fields: Mapping[str, Any] = field(default_factory=dict)


def kinds() -> tuple[Kind, ...]:
    """The kinds of source, from ``data/source_kinds.toml``.

    Returns
    -------
    tuple[Kind, ...]
        The kinds, in the order to list them.
    """
    return tuple(Kind(r["slug"], r["name"], r["about"]) for r in _data_rows("source_kinds", "kind"))


def kind_of(source: str) -> str:
    """The kind of the document that a row's ``source`` cites first.

    Parameters
    ----------
    source
        The source, as a data row gives it.

    Returns
    -------
    str
        The slug of one of ``kinds()``, or an empty string when no row of
        ``data/source_kinds.toml`` fits.
    """
    text = source.casefold()
    return next((kind for start, kind in _starts() if text.startswith(start)), "")


@cache
def _starts() -> list[tuple[str, str]]:
    """How sources begin and the kind each means, the longest first."""
    found = [
        (start.casefold(), r["kind"])
        for r in _data_rows("source_kinds", "document")
        for start in r["starts"]
    ]
    return sorted(found, key=lambda f: -len(f[0]))


def pending() -> list[Item]:
    """Every row of the data files whose source says *needs validation*.

    Returns
    -------
    list[Item]
        The rows that a hall's plan depends on first, then by file and line.
    """
    found = [i for name, text in _files().items() for i in _items(name, text)]
    return sorted(found, key=lambda i: (not i.planner, i.file, i.line))


def apply(answers: Iterable[Answer]) -> dict[str, str]:
    """The data files with the answers written into them.

    In each row, *needs validation* becomes *checked* with the day and the place read, and the
    fields the answer names get their new values. Nothing is written to disk.

    Parameters
    ----------
    answers
        At most one answer for each row.

    Returns
    -------
    dict[str, str]
        The new text of each file that changes, by its name.

    Raises
    ------
    ValidationError
        A row isn't pending, has changed since it was checked or is answered twice, or a value
        can't take the place of the one there.
    """
    answers = list(answers)
    for name, n in Counter(a.id for a in answers).items():
        if n > 1:
            raise ValidationError(f"{name} is answered {n} times.")
    items = {i.id: i for i in pending()}
    by_file: dict[str, list[tuple[Item, Answer]]] = {}
    for a in answers:
        item = items.get(a.id)
        if item is None:
            raise ValidationError(f"{a.id} is not waiting for validation.")
        if item.fingerprint != a.fingerprint:
            raise ValidationError(f"{a.id} has changed since it was checked: check it again.")
        by_file.setdefault(item.file, []).append((item, a))
    return {name: _write(name, found) for name, found in sorted(by_file.items())}


@cache
def _files() -> dict[str, str]:
    """The text of every data file, by its path from the data folder."""

    def walk(folder: Any, prefix: str) -> Iterator[tuple[str, str]]:
        for entry in sorted(folder.iterdir(), key=lambda e: e.name):
            if entry.is_dir():
                yield from walk(entry, f"{prefix}{entry.name}/")
            elif entry.name.endswith(".toml"):
                yield prefix + entry.name, entry.read_text(encoding="utf-8")

    return dict(walk(resources.files("ictdesign.data"), ""))


def _items(file: str, text: str) -> list[Item]:
    stem = file.removesuffix(".toml")
    rows = [r for r in _rows(file, text) if _MARK.search(str(r[2].get("source", "")))]
    names = Counter((table, _name(row)) for table, _, row, _ in rows)
    found = []
    for table, place, row, line in rows:
        name = _name(row)
        if name is None or names[table, name] > 1:
            name = f"{name or ''}#{place}"
        found.append(Item(
            id=f"{stem}:{table}/{name}" if place else f"{stem}:{table}",
            file=file, table=table, line=line, source=row["source"],
            fields={k: v for k, v in row.items() if k != "source"},
            planner=stem in _PLANNER, fingerprint=_fingerprint(row),
            kind=kind_of(row["source"]),
        ))  # fmt: skip
    return found


def _name(row: Mapping[str, Any]) -> str | None:
    return next((str(row[k]) for k in _NAMES if row.get(k)), None)


def _fingerprint(row: Mapping[str, Any]) -> str:
    text = json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def _rows(file: str, text: str) -> list[tuple[str, int, dict[str, Any], int]]:
    """Each table with a header of its own: its name, its place among the file's tables of that name
    from 1 (0 for a single table), its contents and its line."""
    data = tomllib.loads(text)
    found, places, seen = [], Counter[str](), Counter[str]()
    for line, header in enumerate(text.splitlines(), 1):
        match = _HEADER.match(header)
        if not match:
            continue
        table, array = match[2], match[1] == "[["
        places[table] += 1
        seen[table] += 1
        for child in [t for t in places if t.startswith(table + ".")]:
            del places[child]  # a nested array starts again in each row
        row: Any = data
        parts = table.split(".")
        for n, part in enumerate(parts, 1):
            row = row[part]
            if isinstance(row, list):
                row = row[places[".".join(parts[:n])] - 1]
        found.append((table, seen[table] if array else 0, row, line))
    return found


def _write(file: str, answers: list[tuple[Item, Answer]]) -> str:
    text = _files()[file]
    lines = text.splitlines(keepends=True)
    headers = [n for n, line in enumerate(lines) if _HEADER.match(line)] + [len(lines)]
    expected = []
    for item, answer in answers:
        stop = next(n for n in headers if n >= item.line)
        source = item.source
        for mark in reversed(list(_MARK.finditer(source))):
            source = source[: mark.start()] + _checked(answer, mark) + source[mark.end() :]
        if "source" in answer.fields:
            raise ValidationError(f"{item.id}: a source is corrected by hand.")
        new = {**answer.fields, "source": source}
        for key, value in new.items():
            old = item.source if key == "source" else item.fields.get(key)
            if key != "source" and key not in item.fields:
                raise ValidationError(f"{item.id} has no field {key}.")
            if not _same_kind(old, value):
                raise ValidationError(f"{item.id}: {key} can't become {value!r}.")
            _replace(lines, item, stop, key, old, value)
        expected.append((item, {**item.fields, **new}))
    changed = "".join(lines)
    rows = {line: row for _, _, row, line in _rows(file, changed)}
    for item, row in expected:  # read back what was written, as text edits can go wrong
        if rows.get(item.line) != row:
            raise ValidationError(f"{item.id} can't be changed here: edit {file} by hand.")
    return changed


def _checked(answer: Answer, mark: re.Match[str]) -> str:
    try:
        day = date.fromisoformat(answer.checked).isoformat()
    except ValueError:
        raise ValidationError(f"{answer.id}: {answer.checked!r} is not a date.") from None
    where = " ".join(answer.where.split())
    if _MARK.search(where):
        raise ValidationError(f"{answer.id}: say where it was checked.")
    text = f"checked {day}, {where}" if where else f"checked {day}"
    return f"{text}; needs " if mark[1] else text


def _same_kind(old: Any, new: Any) -> bool:
    """Whether a corrected value may take the old one's place: a number for a number, and the
    like. Tables and lists are edited by hand."""
    if isinstance(old, bool) or isinstance(new, bool):
        return isinstance(old, bool) and isinstance(new, bool)
    if isinstance(old, int | float):
        return isinstance(new, int | float) and abs(new) < float("inf")
    return isinstance(old, str) and isinstance(new, str)


def _replace(lines: list[str], item: Item, stop: int, key: str, old: Any, new: Any) -> None:
    """Put ``new`` in the row's ``key = value`` line, keeping a comment after it."""
    start = re.compile(rf"\s*{re.escape(key)}\s*=\s*")
    for n in range(item.line, stop):
        match = start.match(lines[n])
        if match:
            break
    else:
        raise ValidationError(f"{item.id}: {key} is not on a line of its own in {item.file}.")
    rest = lines[n][match.end() :]
    for end in range(1, len(rest.rstrip()) + 1):  # up to the end of the value, before a comment
        if end < len(rest) and not rest[end].isspace() and rest[end] != "#":
            continue
        try:
            if tomllib.loads(f"v = {rest[:end]}") == {"v": old}:
                break
        except tomllib.TOMLDecodeError:
            continue
    else:
        raise ValidationError(f"{item.id}: {key} is not on one line in {item.file}.")
    lines[n] = lines[n][: match.end()] + _toml(new) + rest[end:]


def _toml(value: Any) -> str:
    """A number, a boolean or one line of text, as TOML."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    return json.dumps(value)
