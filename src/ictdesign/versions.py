"""Versions of a design, kept in its own file: save one by name, list them, see what changed,
and go back. No git needed.

A package (``ictdesign.package``) holds the design as it is now. ``save`` adds a **version**: a
small record of what every file in it was, with a copy of each file that no earlier version has.
There are two kinds: a **checkpoint** is a save you may want to come back to, and an **issue**
is what was sent to someone, with its purpose.

>>> from ictdesign import package
>>> from ictdesign.spaces import placing
>>> room = placing.from_text("room TR-1, 12 ft x 10 ft\\n"
...                          "rack R1, generic-2-post-45u, facing south\\n"
...                          "  rear 24 in from north wall\\n  left 30 in from west wall")
>>> p = save(package.package("TR-1", room), "C01", purpose="For construction",
...          date="2026-12-25", by="Sam")
>>> moved = placing.place(room, "R1", ["left 36 in from west wall"])
>>> p = p.replace(moved)
>>> [(v.name, v.kind, v.purpose) for v in versions(p)]
[('C01', 'issue', 'For construction')]
>>> [c.message for c in diff(at(p, "C01"), p)]
['R1 moves 6 in east.']

Going back loses nothing. ``restore`` first saves what isn't in a version yet, then makes the
old state a version of its own:

>>> p = restore(p, "C01")
>>> [v.name for v in versions(p)]
['C01', 'Before restoring C01', 'Restored from C01']
>>> p.only("room-plan") == room
True

A version also closes a **round** of markups: ``rounds`` says which each one raised and settled,
and ``round_note`` writes the note for the next.

A version is known by its ``id``, a hash of its record, and each one names the ``id`` of the one
before, so ``check`` finds a version that was changed afterwards. A hash shows that something
changed, not who made it: it is not a signature.

The library never reads the clock or the account: ``date`` and ``by`` are what the caller gives.

This module is provisional: names may change before it is released.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from . import package as packages
from . import serialize
from .errors import ICTDesignError
from .package import Package
from .problems import Problem

if TYPE_CHECKING:
    from .draw.store import Revision

__all__ = ["Change", "Round", "Version", "VersionError", "at", "check", "diff", "find",
           "for_drawing", "restore", "round_note", "rounds", "save", "unsaved",
           "versions"]  # fmt: skip

FOLDER = packages.VERSIONS
_OBJECTS = FOLDER + "objects/"
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
MAX_NAME = 80
MAX_NOTE = 2_000


class VersionError(ICTDesignError):
    """A version that can't be made, isn't there, or was changed after it was saved."""


@dataclass(frozen=True, slots=True)
class Version:
    """One version: its ``name``, the ``purpose`` of an issue (one of
    ``draw.transmittal.PURPOSES``; a checkpoint has none), the ``date`` (ISO 8601, with a time or
    without), who it is ``by``, a ``note``, the ``id`` of the version before it (``parent``), and
    ``files``: the hash of what each file of the design held, by its path."""

    name: str
    purpose: str = ""
    date: str = ""
    by: str = ""
    note: str = ""
    parent: str = ""
    files: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        from .draw.transmittal import PURPOSES

        if not self.name.strip() or self.name != self.name.strip() or len(self.name) > MAX_NAME:
            raise VersionError(f"Give the version a name of 1 to {MAX_NAME} characters.")
        if any(ord(c) < 32 for c in self.name + self.by):
            raise VersionError("A version's name and who it is by are one line each.")
        if len(self.note) > MAX_NOTE or len(self.by) > MAX_NOTE:
            raise VersionError(f"Keep a version's note under {MAX_NOTE:,} characters.")
        if self.purpose and self.purpose not in PURPOSES:
            raise VersionError(f"“{self.purpose}” is not a purpose: use {', '.join(PURPOSES)}.")
        if self.date:
            try:
                datetime.fromisoformat(self.date)
            except ValueError:
                raise VersionError(
                    f"“{self.date}” is not a date: write it as 2026-12-25."
                ) from None
        if any(not _HASH.fullmatch(h) for h in (*self.files.values(), self.parent or _NONE)):
            raise VersionError("A version's hashes are sha256: and 64 digits.")
        if any(not _versioned(path) for path in self.files):
            raise VersionError("A version holds the design's own files only.")

    @property
    def kind(self) -> str:
        """``issue`` when it has a purpose, else ``checkpoint``."""
        return "issue" if self.purpose else "checkpoint"

    @property
    def said(self) -> str:
        """The version in a few words: ``issue C01, for construction, 2026-12-10, by Sam``."""
        purpose = self.purpose[:1].lower() + self.purpose[1:]
        by = f"by {self.by}" if self.by else ""
        return ", ".join(x for x in (f"{self.kind} {self.name}", purpose, self.date, by) if x)

    @property
    def id(self) -> str:
        """The hash of its record, which the next version names as its ``parent``."""
        return serialize.content_hash(self)

    @property
    def revision(self) -> Revision:
        """The version as a drawing's revision, for the title block and the drawing set of an
        issue."""
        from .draw.store import Revision

        return Revision(self.name, self.date, self.by, self.note, self.parent)


def _versioned(path: str) -> bool:
    """Whether a file is part of the design, rather than of the package or its versions."""
    path = path.casefold()
    return path not in (packages.MANIFEST, "mimetype") and not path.startswith(FOLDER)


_NONE = "sha256:" + "0" * 64


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between two states of a design, said in ``message``: the ``path`` of the
    file it is in, its ``kind`` and the ``item`` it is about, as the comparison of that kind of
    record gives them."""

    path: str
    kind: str
    item: str
    message: str


@dataclass(frozen=True, slots=True)
class Round:
    """What a version did to the markups since the one before it, by their numbers: those
    ``raised`` in it, those it ``settled`` (closed or declined), and those opened again
    (``reopened``)."""

    version: str
    raised: tuple[int, ...] = ()
    settled: tuple[int, ...] = ()
    reopened: tuple[int, ...] = ()


# --- what a design holds, hashed -----------------------------------------------------------------


def _hash(path: str, data: bytes) -> str:
    """The hash of a file: of a record's canonical JSON, and of any other file's bytes."""
    if path.endswith(packages.RECORD):
        return serialize.content_hash(json.loads(data))
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _object(path: str, digest: str) -> str:
    """Where the copy of a file is kept."""
    kind = ".json" if path.endswith(packages.RECORD) else ""
    return f"{_OBJECTS}{digest.removeprefix('sha256:')}{kind}"


def _now(p: Package) -> dict[str, bytes]:
    """The files of the design as it is, without the manifest and the versions."""
    return {path: data for path, data in packages.contents(p).items() if _versioned(path)}


# --- the versions --------------------------------------------------------------------------------


def _records(p: Package) -> dict[str, Version]:
    return {path: r for path, r in p.records.items()
            if path.startswith(FOLDER) and isinstance(r, Version)}  # fmt: skip


def versions(p: Package) -> list[Version]:
    """The versions in a package, the oldest first.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    list[Version]
        The versions.
    """
    return list(_records(p).values())


def find(p: Package, name: str) -> Version:
    """The version of that name.

    Parameters
    ----------
    p
        The package.
    name
        The version's name.

    Returns
    -------
    Version
        The version.

    Raises
    ------
    VersionError
        There is none.
    """
    found = versions(p)
    for v in found:
        if v.name == name:
            return v
    names = ", ".join(v.name for v in found) or "none yet"
    raise VersionError(f"There is no version “{name}”; the versions are {names}.")


def unsaved(p: Package) -> tuple[str, ...]:
    """The files that are not as the latest version has them, by path: changed, new or gone.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    tuple[str, ...]
        The paths; empty when the latest version holds it all.
    """
    now = {path: _hash(path, data) for path, data in _now(p).items()}
    found = versions(p)
    last = found[-1].files if found else {}
    return tuple(sorted(k for k in now.keys() | last.keys() if now.get(k) != last.get(k)))


def save(p: Package, name: str, *, purpose: str = "", date: str = "", by: str = "",
         note: str = "") -> Package:  # fmt: skip
    """The package with the design as it is now saved as a version.

    Parameters
    ----------
    p
        The package.
    name
        The version's name, not used yet.
    purpose
        What an issue is for, one of ``draw.transmittal.PURPOSES``. Without one the version is a
        checkpoint.
    date
        When, as ISO 8601.
    by
        Who saved it.
    note
        What it is, or what changed.

    Returns
    -------
    Package
        The package with one more version.

    Raises
    ------
    VersionError
        The name is taken, a value is not what it should be, or there is nothing to save.
    """
    had = _records(p)
    if any(v.name.casefold() == name.strip().casefold() for v in had.values()):
        raise VersionError(f"There is a version “{name.strip()}” already.")
    now = _now(p)
    if not now:
        raise VersionError("There is nothing in this design to save yet.")
    hashes = {path: _hash(path, data) for path, data in now.items()}
    last = list(had.values())[-1].id if had else ""
    version = Version(name.strip(), purpose, date, by.strip(), note.strip(), last, hashes)
    files = dict(p.files)
    for path, data in now.items():
        copy = _object(path, hashes[path])
        if copy not in files or not _fits(path, hashes[path], files[copy]):
            files[copy] = data
    number = max((int(m[1]) for m in map(_NUMBER.fullmatch, had) if m), default=0) + 1
    where = f"{FOLDER}{number:04d}{packages.RECORD}"
    return Package(p.name, {**p.records, where: version}, files)


_NUMBER = re.compile(rf"{FOLDER}(\d+){re.escape(packages.RECORD)}")


def at(p: Package, name: str) -> Package:
    """The design as a version has it, without the versions.

    Parameters
    ----------
    p
        The package.
    name
        The version's name.

    Returns
    -------
    Package
        The design as it was.

    Raises
    ------
    VersionError
        There is no such version, or the copy of one of its files is missing or was changed.
    """
    v = find(p, name)
    out: dict[str, bytes] = {}
    for path, digest in v.files.items():
        data = p.files.get(_object(path, digest))
        if data is None:
            raise VersionError(f"The copy of {path} in version {name} is missing.")
        if not _fits(path, digest, data):
            raise VersionError(f"The copy of {path} in version {name} was changed.")
        out[path] = data
    try:
        return packages.from_contents({**packages.contents(Package(p.name)), **out})
    except packages.PackageError as e:
        raise VersionError(f"Version {name} can't be opened. {e}") from None


def for_drawing(p: Package, name: str, *kinds: str) -> tuple[Any, ...]:
    """What a drawing of a version carries: give it as ``design`` to ``pdf_file``, ``svg_file``,
    ``SheetSet.pdf`` and the rest, and the file says which version it shows (``draw.embed``).

    >>> from ictdesign import package
    >>> from ictdesign.design import Design, add_rack
    >>> from ictdesign.draw import Drawing, Rect
    >>> from ictdesign.draw.embed import read_design
    >>> from ictdesign.draw.svg import svg_file
    >>> d = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
    >>> p = save(package.package("TR-1", d), "C01", purpose="For construction")
    >>> sheet = Drawing().add(Rect(0, 0, 60, 20))
    >>> back = read_design(svg_file(sheet, design=for_drawing(p, "C01")))
    >>> back.design == d, back.version == find(p, "C01")
    (True, True)

    Parameters
    ----------
    p
        The package.
    name
        The version's name.
    kinds
        The kinds of record to carry, by their names in ``serialize.MODELS`` (``"layout"``); all
        of them when none is given. Files that are no record, such as photos, are left out.

    Returns
    -------
    tuple
        The version's records and, last, the version.

    Raises
    ------
    VersionError
        There is no such version, it can't be opened, or it has no such record.
    """
    held = at(p, name).records.values()
    for kind in kinds:
        if not any(serialize.model_name(r) == kind for r in held):
            has = ", ".join(sorted({serialize.model_name(r) for r in held})) or "no records"
            raise VersionError(f"Version {name} has no {kind}: it has {has}.")
    out = [r for r in held if not kinds or serialize.model_name(r) in kinds]
    if not out:
        raise VersionError(f"Version {name} has no records for a drawing to carry.")
    return (*out, find(p, name))


def _fits(path: str, digest: str, data: bytes) -> bool:
    try:
        return _hash(path, data) == digest
    except (ValueError, RecursionError):
        return False


def _free(p: Package, name: str) -> str:
    """A name for a version that isn't taken: with a number after it when it is."""
    taken = {v.name.casefold() for v in versions(p)}
    n, out = 1, name[:MAX_NAME]
    while out.casefold() in taken:
        n += 1
        out = f"{name[: MAX_NAME - 6].rstrip()} ({n})"
    return out


def restore(p: Package, name: str, *, date: str = "", by: str = "") -> Package:
    """The package with the design as a version has it. What is not in a version yet is saved as
    a checkpoint first, and the restored state is a new checkpoint, so nothing is lost and no
    version changes.

    Parameters
    ----------
    p
        The package.
    name
        The version to go back to.
    date
        When, as ISO 8601, for the new checkpoints.
    by
        Who, for the new checkpoints.

    Returns
    -------
    Package
        The restored package.

    Raises
    ------
    VersionError
        There is no such version, or it can't be opened.
    """
    then = at(p, name)
    if unsaved(p) and _now(p):
        p = save(p, _free(p, f"Before restoring {name}"), date=date, by=by)
    records = {k: r for k, r in p.records.items() if not _versioned(k)}
    files = {k: f for k, f in p.files.items() if not _versioned(k)}
    out = Package(p.name, {**records, **then.records}, {**files, **then.files})
    return save(out, _free(p, f"Restored from {name}"), date=date, by=by)


def check(p: Package) -> list[Problem]:
    """What is wrong with the versions of a package: one that doesn't follow the one before it,
    two of one name, or a copy that is missing or was changed.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    list[Problem]
        What is wrong; empty when nothing is.
    """
    out: list[Problem] = []
    last, names = "", set()
    for v in versions(p):
        if v.parent != last:
            out.append(Problem("version-chain", f"Version {v.name} doesn't follow the one before "
                               "it: one of them was changed or taken out.", (v.name,)))  # fmt: skip
        if v.name.casefold() in names:
            out.append(Problem("version-name", f"Two versions are named {v.name}.", (v.name,)))
        names.add(v.name.casefold())
        last = v.id
        for path, digest in v.files.items():
            data = p.files.get(_object(path, digest))
            if data is None or not _fits(path, digest, data):
                what = "is missing" if data is None else "was changed"
                out.append(Problem("version-copy", f"The copy of {path} in version {v.name} "
                                   f"{what}.", (v.name, path)))  # fmt: skip
    return out


# --- rounds of markups ---------------------------------------------------------------------------


def rounds(p: Package) -> list[Round]:
    """Which markups each version raised and settled, the oldest version first. A markup's round
    is worked out from what the versions hold, so it can't disagree with them.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    list[Round]
        One for each version.

    Raises
    ------
    VersionError
        The copy of a version's markups is missing or was changed.
    """
    out: list[Round] = []
    before: dict[int, bool] = {}
    read: dict[str, dict[int, bool]] = {}
    for v in versions(p):
        now: dict[int, bool] = {}
        for path, digest in v.files.items():
            if not path.endswith(packages.RECORD):
                continue
            if digest not in read:
                read[digest] = _open_markups(p, v, path, digest)
            now |= read[digest]
        out.append(_round(v.name, before, now))
        before = now
    return out


def round_note(p: Package) -> str:
    """A note for the next version, from what was done to the markups since the last one, such as
    "Settles markups 4, 5 and 7. Raises 8.".

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    str
        The note; empty when nothing was raised or settled.
    """
    had = versions(p)
    before: dict[int, bool] = {}
    if had:
        for path, digest in had[-1].files.items():
            if path.endswith(packages.RECORD):
                before |= _open_markups(p, had[-1], path, digest)
    found = _one(p, "markups")
    r = _round("", before, {m.number: m.open for m in found[1].markups} if found else {})
    said: list[str] = []
    for verb, numbers in (("Settles", r.settled), ("Opens again", r.reopened),
                          ("Raises", r.raised)):  # fmt: skip
        still = [n for n in numbers if verb != "Raises" or n not in r.settled]
        if still:
            noun = "" if said else "markup " if len(still) == 1 else "markups "
            said.append(f"{verb} {noun}{_list(still)}.")
    return " ".join(said)


def _round(name: str, before: dict[int, bool], now: dict[int, bool]) -> Round:
    return Round(
        name,
        tuple(n for n in now if n not in before),
        tuple(n for n, is_open in now.items() if not is_open and before.get(n, True)),
        tuple(n for n, is_open in now.items() if is_open and not before.get(n, True)),
    )


def _open_markups(p: Package, v: Version, path: str, digest: str) -> dict[int, bool]:
    """The markups in a version's copy of a record, by number, and whether each is open; none when
    it is a record of something else."""
    data = p.files.get(_object(path, digest))
    if data is None or not _fits(path, digest, data):
        raise VersionError(f"The copy of {path} in version {v.name} is missing or was changed.")
    if json.loads(data).get("format") != "ictdesign.markups":
        return {}
    record = serialize.loads(data.decode("utf-8"))
    return {m.number: m.open for m in getattr(record, "markups", ())}


def _list(numbers: list[int]) -> str:
    *most, last = map(str, numbers)
    return f"{', '.join(most)} and {last}" if most else last


# --- what changed --------------------------------------------------------------------------------


def diff(old: Package, new: Package) -> list[Change]:
    """What is different in ``new``, in words: what moved in the room or on the floor, which
    devices and cables came and went, which markups and tracked items were left or closed.
    Records of other kinds, and other files, are only said to be different. Versions are left
    out.

    Parameters
    ----------
    old
        The design as it was, as ``at`` gives it.
    new
        The design as it is.

    Returns
    -------
    list[Change]
        The differences; empty when there are none.
    """
    out: list[Change] = []
    was, now = _now(old), _now(new)
    told = set()
    for model, tell in _TELL.items():
        a, b = _one(old, model), _one(new, model)
        if a and b:
            told |= {a[0], b[0]}
            said = tell(a[1], b[1])
            if not said and _plain(a[1], b[1]) != b[1]:
                said = [("changed", "", f"{b[0]} is different in its details.")]
            out += [Change(b[0], *c) for c in said]
    for path in sorted(was.keys() | now.keys()):
        if path in told:
            continue
        kind = "removed" if path not in now else "added" if path not in was else "changed"
        if kind == "changed" and _hash(path, was[path]) == _hash(path, now[path]):
            continue
        word = "different" if kind == "changed" else kind
        out.append(Change(path, kind, "", f"{path} is {word}."))
    return out


def _plain(a: Any, b: Any) -> Any:
    """``a`` with the edit count of ``b``, which on its own is no difference."""
    return replace(a, revision=b.revision) if hasattr(a, "revision") else a


def _one(p: Package, model: str) -> tuple[str, Any] | None:
    """The one record of a model outside the versions and where it is; None if there isn't one."""
    found = [(k, r) for k, r in p.records.items()
             if _versioned(k) and serialize.model_name(r) == model]  # fmt: skip
    return found[0] if len(found) == 1 else None


def _room(a: Any, b: Any) -> list[tuple[str, str, str]]:
    from .spaces.placing import compare

    named = [] if a.name == b.name else [("renamed", b.name, f"The room is now named {b.name}.")]
    return named + [(c.kind, c.item, c.message) for c in compare(a, b).changes]


def _floor(a: Any, b: Any) -> list[tuple[str, str, str]]:
    from .spaces.layout_changes import compare

    return [(c.kind, c.name, c.message) for c in compare(a, b)]


def _racks(a: Any, b: Any) -> list[tuple[str, str, str]]:
    from .design import compare

    return [(c.kind, c.item, c.message) for c in compare(a, b)]


def _markups(a: Any, b: Any) -> list[tuple[str, str, str]]:
    old, new = ({m.number: m for m in x.markups} for x in (a, b))
    out = [("removed", str(n), f"Markup {n} is deleted.") for n in old if n not in new]
    for n, m in new.items():
        said = f": “{m.comment}”" if m.comment else ""
        if n not in old:
            out.append(("added", str(n), f"Markup {n} is added{said}."))
            continue
        was = old[n]
        if was.status != m.status:
            what = {"open": "opened again", "waiting": "waiting for an answer"}.get(
                m.status, m.status
            )
            out.append(("changed", str(n), f"Markup {n} is {what}."))
        if more := len(m.replies) - len(was.replies):
            noun = "reply" if abs(more) == 1 else "replies"
            count = f"{abs(more)} {'more' if more > 0 else 'fewer'} {noun}"
            out.append(("changed", str(n), f"Markup {n} has {count}."))
        if was.comment != m.comment:
            out.append(("changed", str(n), f"Markup {n} now says “{m.comment}”."))
        if was.points_mm != m.points_mm:
            out.append(("moved", str(n), f"Markup {n} moves."))
    return out


def _tracked(a: Any, b: Any) -> list[tuple[str, str, str]]:
    old = {i.number: i for i in a.items}
    out = [("removed", str(n), f"Item {n} is taken out.")
           for n in sorted(old.keys() - {i.number for i in b.items})]  # fmt: skip
    for i in b.items:
        n, was = str(i.number), old.get(i.number)
        if was is None:
            out.append(("added", n, f"Item {n} is added: “{i.title}”"))
        elif was.status != i.status:
            out.append(("changed", n, f"Item {n} is {i.status}."))
        elif was != i:
            out.append(("changed", n, f"Item {n} has news: its history is different."))
    return out


_TELL = {"room-plan": _room, "layout": _floor, "design": _racks, "markups": _markups,
         "tracker": _tracked}  # fmt: skip
