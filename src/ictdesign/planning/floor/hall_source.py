"""Where a hall's file says what it says: a file that extends another, and the file and line of each
value (#980, #994).

A hall's file may hold only what differs from another one, for a variation or for a second hall of
the same kind::

    format = "ictdesign.hall-layout"
    schema = 1
    extends = "hall.toml"
    leave_out = ["racking"]

    [pods]
    sus = 6

What it gives is laid over the file it extends:

* a table, such as ``[pods]``, changes only the fields it gives;
* in a list of things with a ``name``, such as ``[[assembly]]`` or the columns of a room, an entry
  with the same name changes only the fields it gives, and one with a new name is added;
* any other list, such as ``[[cable]]``, takes the place of the whole list;
* ``leave_out`` names what isn't wanted from the other file: a table, a field of one
  (``"room.column_grid"``) or a thing by its name (``"area.Lift parking"``).

The files it names (its rules, its building model and its fabric maps) are found from the folder of
the file that names them. The file it extends may extend another in turn.

``read_source`` reads such a file, and ``Source.where`` says at which line of which file a value is,
so that an error can say it. ``planning.floor.hall_file.load`` uses both.

>>> at = lines_of('name = "Hall 1"\\n[room]\\ndoor = [\\n  {name = "Exit", x_mm = 0},\\n]\\n')
>>> at["room"], at["room.door[0].x_mm"]
(2, 4)
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .rules import RuleError

__all__ = ["Source", "lines_of", "read_source", "where"]

_BARE = re.compile(r"[A-Za-z0-9_-]+")
_PLAIN = re.compile(r"[^,\]}#\n]+")
_STRING = re.compile(
    r'"""(?:\\.|[^\\])*?"{3,5}|' r"'''.*?'{3,5}|" r'"(?:\\.|[^"\\\n])*"|' r"'[^'\n]*'", re.S
)
_PATH = re.compile(r"[\w-]+(?:\[\d+\]|\.[^.\[\]]+)*")
_LAST = re.compile(r"(?:\[\d+\]|\.[^.\[\]]+)$")
_UNKNOWN = re.compile(r"unknown field\(s\) ([^\s,]+)")


@dataclass(slots=True)
class _At:
    """The file and line of a value, and those of what is in it."""

    line: int
    file: str = ""
    of: dict[str | int, _At] = field(default_factory=dict)

    def each(self, under: str = "") -> Iterator[tuple[str, _At]]:
        """Every value under this one, named as errors name it: ``cable[0].quantity``."""
        for k, at in self.of.items():
            name = f"{under}[{k}]" if isinstance(k, int) else f"{under}.{k}" if under else k
            yield name, at
            yield from at.each(name)


class _Scan:
    """The line of every key in TOML that was read already, so it is known to be right."""

    def __init__(self, text: str, file: str = ""):
        self.text, self.file, self.i, self.line, self.seen = text, file, 0, 1, 0
        self.top = self._new()
        table = self.top
        while self._gap():
            if self.text[self.i] != "[":
                self._pair(table)
                continue
            many = self.text.startswith("[[", self.i)
            self.i += 1 + many
            keys = self._keys()
            self.i += 1 + many
            table = self.top
            for n, k in enumerate(keys, 1):
                table = table.of.setdefault(k, self._new())
                if many and n == len(keys):
                    table = table.of.setdefault(len(table.of), self._new())
                elif table.of and isinstance(last := next(reversed(table.of)), int):
                    table = table.of[last]

    def _new(self) -> _At:
        self.line += self.text.count("\n", self.seen, self.i)
        self.seen = self.i
        return _At(self.line, self.file)

    def _gap(self) -> bool:
        """Go over spaces, line ends, commas and comments; False at the end of the text."""
        while self.i < len(self.text):
            if self.text[self.i] == "#":
                end = self.text.find("\n", self.i)
                self.i = len(self.text) if end < 0 else end
            elif self.text[self.i] in " \t\r\n,":
                self.i += 1
            else:
                return True
        return False

    def _match(self, what: re.Pattern[str]) -> str:
        found = what.match(self.text, self.i)
        if found is None:  # not TOML after all: go on rather than stay here
            self.i += 1
            return ""
        self.i = found.end()
        return found.group()

    def _keys(self) -> list[str]:
        """The parts of a key such as ``a."b c".d``, up to what ends it."""
        out = []
        while self._gap():
            if self.text[self.i] in "\"'":
                out.append(tomllib.loads(f"k = {self._match(_STRING)}")["k"])
            else:
                out.append(self._match(_BARE))
            self._gap()
            if not self.text.startswith(".", self.i):
                break
            self.i += 1
        return out

    def _pair(self, table: _At) -> None:
        at = self._new()
        *under, key = self._keys()
        for k in under:
            table = table.of.setdefault(k, _At(at.line, self.file))
        table.of[key] = at
        self.i += 1  # the equals sign
        self._gap()
        self._value(at)

    def _value(self, at: _At) -> None:
        c = self.text[self.i]
        if c in "\"'":
            self._match(_STRING)
        elif c in "[{":
            self.i += 1
            while self._gap() and self.text[self.i] not in "]}":
                if c == "{":
                    self._pair(at)
                else:
                    at.of[len(at.of)] = item = self._new()
                    self._value(item)
            self.i += 1
        else:
            self._match(_PLAIN)


def lines_of(text: str) -> dict[str, int]:
    """The line of every value in a TOML text.

    Parameters
    ----------
    text
        TOML that ``tomllib`` reads.

    Returns
    -------
    dict[str, int]
        The line, counted from 1, by the value's name, such as ``cable[0].quantity``.
    """
    return {name: at.line for name, at in _Scan(text).top.each()}


@dataclass(frozen=True, slots=True)
class Source:
    """What a hall's file says, with the ``files`` it is from, the file itself first, and the
    ``places`` of its values: the file and line of each, by its name."""

    said: dict[str, Any]
    files: tuple[str, ...]
    places: dict[str, tuple[str, int]]

    def where(self, message: str) -> str:
        """The file and line a message is about.

        Parameters
        ----------
        message
            An error that starts with the name of a value: ``pods.sus: expected ...``.

        Returns
        -------
        str
            Such as ``hall.toml, line 12``; the file alone when no value is named.
        """
        return where(message, self.places) or self.files[0]


def where(message: str, places: Mapping[str, tuple[str, int]]) -> str:
    """As ``Source.where``, or nothing when the message names no value in ``places``."""
    name = message.partition(": ")[0]
    if name not in places and not _PATH.fullmatch(name):
        return ""
    if wrong := _UNKNOWN.search(message):
        name = f"{name}.{wrong[1]}" if name in places else wrong[1]
    while name:
        if name in places:
            file, line = places[name]
            return f"{file}, line {line}"
        shorter = _LAST.sub("", name)
        name = "" if shorter == name else shorter
    return ""


def read_source(path: Path, read: Callable[[str, str], dict[str, Any]],
                names_files: tuple[str, ...]) -> Source:  # fmt: skip
    """A hall's file, laid over the one it extends.

    Parameters
    ----------
    path
        The file.
    read
        Gives the table in the text of one file, from the text and the file's name; it raises
        ``RuleError`` when the text isn't a hall's file.
    names_files
        The fields that name other files, such as ``room.ifc``.

    Returns
    -------
    Source
        What it says, and where.

    Raises
    ------
    RuleError
        A file can't be read, extends itself, or leaves out what the other doesn't have.
    """
    said, at, files = _laid(path, read, names_files, ())
    places = {name: (a.file, a.line) for name, a in at.each()}
    for k, v in said.items():  # "block GPU" is how some errors name one of several
        if _named(v):
            places |= {f"{k} {x['name']}": places[f"{k}[{n}]"] for n, x in enumerate(v)}
    return Source(said, files, places)


def _named(v: Any) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) and "name" in x for x in v)


def _laid(path: Path, read: Callable[[str, str], dict[str, Any]], names_files: tuple[str, ...],
          seen: tuple[Path, ...]) -> tuple[dict[str, Any], _At, tuple[str, ...]]:  # fmt: skip
    here = path.resolve()
    if here in seen:
        raise RuleError(f"{path} extends itself, by way of {seen[-1].name}.")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise RuleError(f"{path} can't be read: {e}") from None
    said, at = read(text, str(path)), _Scan(text, str(path)).top
    base, without = said.pop("extends", None), said.pop("leave_out", [])

    def wrong(name: str, why: str) -> RuleError:
        return RuleError(f"{path}, line {at.of[name].line}: {name}: {why}")

    if base is None:
        if without:
            raise wrong("leave_out", "there is no file to leave it out of: give extends too.")
        return said, at, (str(path),)
    if not isinstance(base, str):
        raise wrong("extends", "it is the name of one file.")
    if not isinstance(without, list) or not all(isinstance(x, str) for x in without):
        raise wrong("leave_out", 'it is a list of names, such as ["racking", "room.column"].')
    if not (path.parent / base).is_file():
        raise wrong("extends", f"there is no file {path.parent / base}.")
    under, under_at, files = _laid(path.parent / base, read, names_files, (*seen, here))
    for name in names_files:
        _from_here(under, name.split("."), Path(base).parent)
    for name in without:
        if not _leave_out(under, under_at, name):
            raise wrong("leave_out", f"{base} has no {name}.")
    _lay(under, under_at, said, at)
    return under, under_at, (str(path), *files)


def _from_here(said: Any, name: list[str], folder: Path) -> None:
    """A file named in another folder, as this folder's file would name it."""
    for k in name[:-1]:
        said = said.get(k) if isinstance(said, dict) else None
    v = said.get(name[-1]) if isinstance(said, dict) else None
    if isinstance(v, str) and v:
        said[name[-1]] = (folder / v).as_posix()
    elif isinstance(v, list):
        said[name[-1]] = [(folder / x).as_posix() if isinstance(x, str) else x for x in v]


def _leave_out(said: Any, at: _At, name: str) -> bool:
    """Take what ``name`` names out of the file's data; False when it isn't there."""
    if isinstance(said, list):
        for n, x in enumerate(said):
            called = x.get("name") if isinstance(x, dict) else None
            if called == name:
                del said[n]
                left = [at.of[k] for k in range(len(said) + 1) if k != n]
                at.of = dict(enumerate(left))
                return True
            if called and name.startswith(f"{called}."):
                return _leave_out(x, at.of[n], name[len(called) + 1 :])
        return False
    if not isinstance(said, dict):
        return False
    if name in said:
        del said[name], at.of[name]
        return True
    first, _, rest = name.partition(".")
    return bool(rest) and first in said and _leave_out(said[first], at.of[first], rest)


def _lay(under: dict[str, Any], under_at: _At, over: dict[str, Any], over_at: _At) -> None:
    """Lay one table over another, and the places of its values with it."""
    for k, v in over.items():
        old, at = under.get(k), over_at.of[k]
        if isinstance(old, dict) and isinstance(v, dict):
            _lay(old, under_at.of[k], v, at)
        elif isinstance(old, list) and _named(old) and _named(v):
            names, places = [x["name"] for x in old], under_at.of[k]
            for n, x in enumerate(v):
                if x["name"] in names:
                    i = names.index(x["name"])
                    _lay(old[i], places.of[i], x, at.of[n])
                else:
                    places.of[len(old)] = at.of[n]
                    old.append(x)
        else:
            under[k], under_at.of[k] = v, at
