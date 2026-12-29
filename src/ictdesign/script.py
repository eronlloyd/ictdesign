"""Versions of a design written in Python: ``ictutils issue library.py C01``.

A design file such as ``library.py`` is run, and the layout it makes is kept with the file itself in
a ``*.ict`` package beside it, ``library.ict``. ``versions`` then saves, compares and restores both
at once, with no git: a version holds the words the design was written in and what they made.

``read`` gives the package as the design is now, with the versions saved before, and
``write_sources`` puts the files of a restored package back.

>>> import tempfile
>>> from ictdesign import versions
>>> folder = Path(tempfile.mkdtemp())
>>> _ = (folder / "library.py").write_text('''
... from ictdesign.spaces.floor import Floor, Layout, rect
... level = Layout(Floor("Level 1", rect(0, 0, 24000, 15000)))
... ''')
>>> p = versions.save(read(folder / "library.py"), "C01", date="2027-01-04", by="Sam")
>>> sorted(versions.at(p, "C01").files)
['library.py']
"""

import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

from . import package, serialize
from .errors import ICTDesignError
from .package import Package

SOURCES = (".py", ".toml", ".csv", ".ifc")  # what a design is written in or reads
NAMES = ("level", "layout", "design")  # what the layout is called, where a file makes several
DESIGN = "design" + package.RECORD  # where the package keeps it

# Runs the file as ``python library.py`` would, then saves the layout it made
_RUN = """
import runpy, sys
from ictdesign import serialize
from ictdesign.spaces.floor import Layout
script, to, *names = sys.argv[1:]
sys.argv = [script]
sys.path.insert(0, ".")
made = {n: v for n, v in runpy.run_path(script, run_name="__main__").items()
        if isinstance(v, Layout)}
one = next((made[n] for n in names if n in made), None)
if one is None and len({id(v) for v in made.values()}) == 1:
    one = next(iter(made.values()))
if one is None:
    sys.exit(f"it makes {len(made)} layouts; call the design's own “{names[0]}”."
             if made else f"it makes no layout; give it one named “{names[0]}”.")
with open(to, "w", encoding="utf-8") as f:
    f.write(serialize.dumps(one))
"""


class ScriptError(ICTDesignError):
    """A design file that fails, or that makes no layout."""


def package_path(path: str | Path) -> Path:
    """The ``*.ict`` file that keeps a design file's versions, beside it.

    Parameters
    ----------
    path
        The design file, such as ``library.py``.

    Returns
    -------
    Path
        Such as ``library.ict``.
    """
    return Path(path).with_suffix(".ict")


def _sources(folder: Path) -> dict[str, tuple[int, int]]:
    return {f.name: (f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(folder.iterdir())
            if f.suffix.lower() in SOURCES and not f.name.startswith(".") and f.is_file()
            }  # fmt: skip


def read(path: str | Path, *, broken: bool = False) -> Package:
    """A design file as a package: the layout it makes, the file and what lies beside it that it
    may read (Python, TOML, CSV and IFC files), and the versions saved before. Files the run
    itself writes are left out: they can be made again.

    Parameters
    ----------
    path
        The design file. It is run, as ``python library.py`` would run it.
    broken
        Whether a file that fails still gives a package, with its files and no layout.

    Returns
    -------
    Package
        The package, not yet saved.

    Raises
    ------
    ScriptError
        The file isn't there, fails, or makes no layout.
    """
    path = Path(path).resolve()
    if path.suffix != ".py" or not path.is_file():
        raise ScriptError(f"{path.name} is not a Python file here.")
    folder, before = path.parent, _sources(path.parent)
    held = package_path(path)
    old = package.load(held) if held.exists() else Package(path.stem)
    records = {k: r for k, r in old.records.items() if k.startswith(package.VERSIONS)}
    files = {k: f for k, f in old.files.items() if k.startswith(package.VERSIONS)}
    with tempfile.TemporaryDirectory() as tmp:
        made = Path(tmp) / "design.json"
        ran = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-c", _RUN, path.name, str(made), *NAMES],
            cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="replace", check=False)  # fmt: skip
        if ran.returncode == 0:
            records[DESIGN] = serialize.loads(made.read_text(encoding="utf-8"))
        elif not broken:
            said = ran.stderr.strip().splitlines() or ["it stopped."]
            raise ScriptError(f"{path.name}: {said[-1]}")
    after = _sources(folder)
    files |= {name: (folder / name).read_bytes() for name in before
              if after.get(name) == before[name]}  # fmt: skip
    return Package(old.name or path.stem, records, files)


def write_sources(p: Package, path: str | Path) -> list[str]:
    """Put a package's own files back beside the design file. A file the package doesn't have is
    left alone.

    Parameters
    ----------
    p
        The package, such as one ``versions.restore`` gives.
    path
        The design file.

    Returns
    -------
    list[str]
        The files that were different, and are now the package's.
    """
    folder, changed = Path(path).resolve().parent, []
    own: Mapping[str, bytes] = p.files
    for name, data in own.items():
        if "/" in name or Path(name).suffix.lower() not in SOURCES:
            continue
        file = folder / name
        if not file.is_file() or file.read_bytes() != data:
            file.write_bytes(data)
            changed.append(name)
    return changed


__all__ = [
    "DESIGN",
    "NAMES",
    "SOURCES",
    "ScriptError",
    "package_path",
    "read",
    "write_sources",
]
