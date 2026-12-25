"""One file for a whole design: a ``*.ict`` package, opened and saved like an ``.odt``.

A design is usually more than one record: a room plan, what is in its racks, the markups on
it. A ``Package`` holds them together, and any other file that belongs with them. It takes two
forms that hold the same things:

* a **file**, ``TR-1.ict``, to keep, send and open: a zip archive (``save``, ``dumps``);
* a **folder** of the same files, for git and for editing by hand (``save_folder``).

``load`` opens either. The records inside are those of ``ictdesign.serialize``, as plain JSON.
The same design always gives the same bytes. The rules are the
`ictdesign format <https://ictdesign.dev/standards/format/>`_ standard.

>>> from ictdesign.design import Design, add_rack
>>> from ictdesign.spaces.placing import from_text
>>> room = from_text("room TR-1, 12 ft x 10 ft\\n"
...                  "rack R1, generic-2-post-45u, facing south\\n"
...                  "  rear 24 in from north wall\\n  left 30 in from west wall")
>>> racks = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
>>> p = package("TR-1", room, racks)
>>> list(p.records)
['design.ict.json', 'room-plan.ict.json']
>>> back = loads(dumps(p))
>>> back == p, back.only("room-plan") == room
(True, True)

``ictdesign.versions`` keeps earlier versions of the design in the same package, to list, compare
and go back to.

What a package holds that this version of the library can't read, it keeps as it is, so a design
made with a newer version loses nothing by being opened and saved here. ``unknown`` names those.

A package is untrusted data: names that would leave its folder are refused, and so is one that
unpacks to more than ``max_bytes``.

This module is provisional: names may change before it is released.
"""

import io
import json
import os
import re
import tomllib
import zipfile
import zlib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import serialize
from .errors import ICTDesignError
from .problems import Problem

__all__ = ["MANIFEST", "MAX_BYTES", "MEDIA_TYPE", "Package", "PackageError", "check", "contents",
           "dumps", "from_contents", "load", "loads", "package", "save", "save_folder",
           "update"]  # fmt: skip

MEDIA_TYPE = "application/vnd.ictdesign.package+zip"
MANIFEST = "ictdesign.toml"
FORMAT = "ictdesign.package"
SCHEMA = 1
VERSIONS = "versions/"  # where ictdesign.versions keeps its records and copies
RECORD = ".ict.json"  # how the name of a record's file ends
MAX_BYTES = 64 * 1024 * 1024
MAX_FILES = 10_000
MAX_DEPTH = 64  # of the objects and lists in a record
_TIME = (1980, 1, 1, 0, 0, 0)  # a zip's earliest: a package never says when it was saved
_BAD = re.compile(r'[\x00-\x1f\x7f\\:*?"<>|]')  # what one system or another won't have in a name


class PackageError(ICTDesignError):
    """A file that isn't a package this library can read, or a package that can't be written."""


@dataclass(frozen=True, slots=True)
class Package:
    """A design's ``name``, its ``records`` (the library's models) and its other ``files`` (as
    bytes), both by their path in the package. ``package`` makes one from models alone."""

    name: str = ""
    records: Mapping[str, Any] = field(default_factory=dict)
    files: Mapping[str, bytes] = field(default_factory=dict)

    def __post_init__(self):
        for path in self.records:
            if not path.endswith(RECORD):
                raise PackageError(f"{path}: the name of a record ends in {RECORD}.")
        both = [*self.records, *self.files]
        _check_paths([MANIFEST, "mimetype", *both])
        if any(c in self.name for c in "\r\n"):
            raise PackageError("A package's name is one line.")
        # In the order they are written, so that two packages with the same things are equal.
        object.__setattr__(self, "records", dict(sorted(self.records.items())))
        object.__setattr__(self, "files", dict(sorted(self.files.items())))

    def only(self, model: str) -> Any:
        """The package's one record of a model, by the model's name (``"room-plan"``), or None.

        Parameters
        ----------
        model
            The model's name, as in ``serialize.MODELS``.

        Returns
        -------
        object
            The model, or None when the package has none.

        Raises
        ------
        PackageError
            The package has more than one.
        """
        found = [p for p, r in self.records.items() if serialize.model_name(r) == model]
        if len(found) > 1:
            raise PackageError(f"There is more than one {model} here: {', '.join(found)}.")
        return self.records[found[0]] if found else None

    def replace(self, model: Any) -> "Package":
        """The package with a model in place of its one of the same kind, or added to it.

        Parameters
        ----------
        model
            The model.

        Returns
        -------
        Package
            The new package.

        Raises
        ------
        PackageError
            The package has more than one of that kind.
        """
        kind = serialize.model_name(model)
        self.only(kind)
        where = next((p for p, r in self.records.items() if serialize.model_name(r) == kind),
                     kind + RECORD)  # fmt: skip
        return replace(self, records={**self.records, where: model})

    @property
    def unknown(self) -> tuple[str, ...]:
        """The records kept as files because this version of the library doesn't know their
        model."""
        return tuple(p for p in self.files if p.endswith(RECORD))


def package(name: str, *models: Any) -> Package:
    """A package of models, each in a file named after its kind (``room-plan.ict.json``).

    Parameters
    ----------
    name
        The design's name.
    models
        Models ``ictdesign.serialize`` writes, each of another kind. To keep two of one kind,
        make a ``Package`` and name their files.

    Returns
    -------
    Package
        The package.

    Raises
    ------
    PackageError
        Two models are of the same kind.
    """
    records: dict[str, Any] = {}
    for m in models:
        path = serialize.model_name(m) + RECORD
        if path in records:
            raise PackageError(f"Two models would be {path}: make a Package and name their files.")
        records[path] = m
    return Package(name, records)


def check(p: Package) -> list[Problem]:
    """Where the records of a package disagree: a rack of the design that the room plan doesn't
    have, or has as another type, and a markup on a rack that isn't there. Each record's own
    checks (``design.check``, ``spaces.placing.check``) are apart from this.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    list[Problem]
        What disagrees; empty when nothing does.
    """
    plan, design, markups = p.only("room-plan"), p.only("design"), p.only("markups")
    out = []
    here = {i.name: i.rack_type for i in plan.items if i.kind == "rack"} if plan else {}
    racks = {r.name: r.rack_type for r in design.racks} if design else {}
    if plan:
        for name, kind in racks.items():
            if name not in here:
                out.append(Problem("rack-not-in-room", f"Rack {name} is in the design and not in "
                                   f"room {plan.name}."))  # fmt: skip
            elif kind != here[name]:
                out.append(Problem("rack-type", f"Rack {name} is a {kind} in the design and a "
                                   f"{here[name]} in room {plan.name}."))  # fmt: skip
    if markups and (plan or design):
        out += [Problem("markup-rack", f"Markup {m.number} is on rack {m.rack}, which isn't here.")
                for m in markups.markups if m.rack and m.rack not in here | racks]  # fmt: skip
    return out


# --- names and contents --------------------------------------------------------------------------


def _check_paths(paths: list[str]) -> None:
    seen: dict[str, str] = {}
    for path in paths:
        parts = path.split("/")
        if _BAD.search(path) or any(
            not p or p in (".", "..") or p != p.strip() or p.endswith(".") for p in parts
        ):
            raise PackageError(f"“{path}” can't be the name of a file in a package.")
        # Some systems take A.json and a.json for one file, and no folder is also a file.
        if (folded := path.casefold()) in seen:
            raise PackageError(f"Two files in the package are named {seen[folded]}.")
        seen[folded] = path
    for path in paths:
        above = path.casefold()
        while "/" in above:
            above = above.rpartition("/")[0]
            if above in seen:
                raise PackageError(f"“{seen[above]}” is both a file and a folder.")


def _manifest(p: Package) -> bytes:
    # TOML's basic strings escape as JSON's do, but for DEL, which JSON leaves as it is.
    name = json.dumps(p.name, ensure_ascii=False).replace("\x7f", "\\u007f")
    return f'format = "{FORMAT}"\nschema = {SCHEMA}\nname = {name}\n'.encode()


def contents(p: Package) -> dict[str, bytes]:
    """The files of a package's folder form, by path: for a program that sends them some other
    way than as a file or a folder on disk.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    dict[str, bytes]
        Each file's bytes, the manifest first and the rest by path.
    """
    out = {path: serialize.dumps(r).encode() for path, r in p.records.items()}
    out |= {path: bytes(data) for path, data in p.files.items()}
    return {MANIFEST: _manifest(p), **dict(sorted(out.items()))}


def _name(data: bytes) -> str:
    """The name in a manifest, once it is known to be one this library reads."""
    try:
        body = tomllib.loads(data.decode("utf-8").replace("\r\n", "\n"))
    except (ValueError, RecursionError) as e:
        raise PackageError(f"{MANIFEST} can't be read: {e}") from None
    if body.pop("format", None) != FORMAT:
        raise PackageError(f"{MANIFEST} is not a package's: its format should be {FORMAT}.")
    schema = body.pop("schema", None)
    if type(schema) is not int or schema < 1:
        raise PackageError(f"{MANIFEST}: schema should be a version number.")
    if schema > SCHEMA:
        raise PackageError(f"This package is in schema {schema}; this version of ictdesign reads "
                           f"up to {SCHEMA}.")  # fmt: skip
    name = body.pop("name", "")
    if not isinstance(name, str):
        raise PackageError(f"{MANIFEST}: name should be text.")
    if body:
        raise PackageError(f"{MANIFEST}: unknown field(s) {', '.join(sorted(body))}.")
    return name


def _too_deep(text: str) -> bool:
    depth = 0
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|[\[{]|[\]}]', text):
        if token[0] in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif token[0] in "]}":
            depth -= 1
    return False


def _record(path: str, data: bytes) -> Any:
    """The model in a record, or None when this library doesn't know it."""
    try:
        text = data.decode("utf-8")
        if _too_deep(text):
            raise PackageError(f"{path}: it is nested more than {MAX_DEPTH} deep.")
        body = json.loads(text)
        said = body.get("format") if isinstance(body, dict) else None
        if not isinstance(said, str) or not said:
            raise PackageError(f"{path}: it doesn't say its format.")
        try:
            serialize.model_name(body)
        except serialize.SerializationError:
            return None
        return serialize.loads(text)
    except PackageError:
        raise
    except ValueError as e:
        raise PackageError(f"{path}: {e}") from None


def from_contents(files: Mapping[str, bytes]) -> Package:
    """A package from the files of its folder form, as ``contents`` gives them.

    Parameters
    ----------
    files
        Each file's bytes by its path. A ``mimetype`` may be among them.

    Returns
    -------
    Package
        The package.

    Raises
    ------
    PackageError
        The files don't make a package, or one is damaged or of a newer schema.
    """
    left = dict(files)
    _check_paths(list(left))
    if MANIFEST not in left:
        raise PackageError(f"There is no {MANIFEST} here, so this is not a package.")
    if left.pop("mimetype", MEDIA_TYPE.encode()).strip() != MEDIA_TYPE.encode():
        raise PackageError("This is a file of another kind.")
    name = _name(left.pop(MANIFEST))
    records, others = {}, {}
    for path, data in left.items():
        made = _record(path, data) if path.endswith(RECORD) else None
        if made is None:
            others[path] = data
        else:
            records[path] = made
    return Package(name, records, others)


# --- as a file -----------------------------------------------------------------------------------


def dumps(p: Package) -> bytes:
    """A package as the bytes of a ``*.ict`` file: the same package, the same bytes.

    Parameters
    ----------
    p
        The package.

    Returns
    -------
    bytes
        The file's bytes.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        # First and uncompressed, so that a program can tell the file by its opening bytes.
        for path, data in {"mimetype": MEDIA_TYPE.encode(), **contents(p)}.items():
            info = zipfile.ZipInfo(path, _TIME)
            info.create_system, info.external_attr = 3, 0o644 << 16
            z.writestr(info, data)  # not compressed: that could differ between machines
    return out.getvalue()


def save(p: Package, path: str | Path) -> None:
    """Write a package to a ``*.ict`` file.

    Parameters
    ----------
    p
        The package.
    path
        The file.
    """
    Path(path).write_bytes(dumps(p))


def loads(data: bytes, *, max_bytes: int = MAX_BYTES) -> Package:
    """A package from the bytes of a ``*.ict`` file.

    Parameters
    ----------
    data
        The file's bytes.
    max_bytes
        The most it may unpack to.

    Returns
    -------
    Package
        The package.

    Raises
    ------
    PackageError
        It is not a package, it is damaged or too big, or it is of a newer schema.
    """
    found: dict[str, bytes] = {}
    left = max_bytes
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = [i for i in z.infolist() if not i.is_dir()]
            if len(entries) > MAX_FILES:
                raise PackageError(f"This package holds more than {MAX_FILES:,} files.")
            _check_paths([i.filename for i in entries])
            for i in entries:
                if i.flag_bits & 1:
                    raise PackageError("This package is encrypted, which the format has no "
                                       "rules for.")  # fmt: skip
                if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise PackageError(f"{i.filename} is compressed in a way packages don't use.")
                with z.open(i) as f:
                    found[i.filename] = f.read(left + 1)
                left -= len(found[i.filename])
                if left < 0:
                    raise PackageError(f"This package unpacks to more than {max_bytes:,} bytes.")
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError) as e:
        raise PackageError(f"This is not a package, or it is damaged: {e}") from None
    return from_contents(found)


# --- as a folder ---------------------------------------------------------------------------------


def save_folder(p: Package, path: str | Path) -> list[Path]:
    """Write a package as a folder of its files, for git or to edit by hand.

    Parameters
    ----------
    p
        The package.
    path
        The folder: a new one, or an empty one.

    Returns
    -------
    list[Path]
        The files written.

    Raises
    ------
    PackageError
        There is something in the folder already.
    """
    folder = Path(path)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise PackageError(f"{folder} is not empty: give a new folder.")
    out = []
    for name, data in contents(p).items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        out.append(file)
    return out


def load(path: str | Path, *, max_bytes: int = MAX_BYTES) -> Package:
    """A package from a ``*.ict`` file or from a folder. In a folder, files and folders whose
    names start with a dot are left out.

    Parameters
    ----------
    path
        The file or folder.
    max_bytes
        The most it may hold.

    Returns
    -------
    Package
        The package.

    Raises
    ------
    PackageError
        It is not a package, or a folder has a link in it, which could lead out of it.
    """
    path = Path(path)
    if not path.is_dir():
        return loads(path.read_bytes(), max_bytes=max_bytes)
    found: dict[str, bytes] = {}
    left = max_bytes
    for folder, folders, names in path.walk():
        folders[:] = sorted(f for f in folders if not f.startswith("."))
        for file in [folder / n for n in [*folders, *sorted(names)] if not n.startswith(".")]:
            if file.is_symlink():
                raise PackageError(f"{file} is a link: a package holds its own files.")
            if not file.is_file():
                continue
            if (left := left - file.stat().st_size) < 0 or len(found) >= MAX_FILES:
                raise PackageError(f"{path} holds more than a package may.")
            found[file.relative_to(path).as_posix()] = file.read_bytes()
    return from_contents(found)


def update(p: Package, path: str | Path) -> None:
    """Save a package over the ``*.ict`` file or the folder it was loaded from. In a folder, only
    what is different is written, versions before anything is changed or deleted, and names that
    start with a dot are left alone.

    Parameters
    ----------
    p
        The package.
    path
        The file or folder.

    Raises
    ------
    PackageError
        What is there now is not a package.
    """
    path = Path(path)
    if not path.is_dir():
        path = path.resolve()  # a link stays a link
        new = path.with_name(f".{path.name}.new")
        new.write_bytes(dumps(p))
        if path.exists():
            new.chmod(path.stat().st_mode & 0o777)
        os.replace(new, path)
        return
    was = load(path)
    old, now = {**was.records, **was.files}, {**p.records, **p.files}
    data = contents(p)
    write = [name for name in now if name not in old or old[name] != now[name]]
    write += [MANIFEST] if was.name != p.name else []
    write.sort(key=lambda name: not name.startswith(VERSIONS))
    gone = old.keys() - now.keys()
    for name in write:
        if gone and not name.startswith(VERSIONS):
            _delete(path, gone)
            gone = set()
        file = path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data[name])
    _delete(path, gone)


def _delete(folder: Path, names: set[str]) -> None:
    """Delete files of a folder, and the folders that leaves empty."""
    for name in names:
        file = folder / name
        file.unlink()
        for above in file.relative_to(folder).parents:
            if above == Path() or any((folder / above).iterdir()):
                break
            (folder / above).rmdir()
