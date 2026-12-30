"""Write tests/stable_api.txt: every public name in the stable modules, with how it is called.

Run it after adding to a stable module. ``--check`` fails (exit 1) when the file is out of date.
A line that changes or goes needs the old name or argument kept for a release, with a warning
(``ictdesign._compat``); a line that is added is a promise to keep it.
"""

import argparse
import dataclasses
import importlib
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ictdesign.stability import is_public, stable_modules  # noqa: E402 (needs the path above)

FILE = ROOT / "tests" / "stable_api.txt"
KIND = inspect.Parameter


def call(fn) -> str:
    """How ``fn`` is called: its arguments' names, ``=`` after one that may be left out."""
    try:
        params = [*inspect.signature(fn).parameters.values()]
    except (TypeError, ValueError):
        return "(...)"
    out, star = [], False
    for p in params:
        if p.name in ("self", "cls") or p.name.startswith("_"):
            continue
        if p.kind is KIND.KEYWORD_ONLY and not star:
            out.append("*")
            star = True
        if p.kind is KIND.VAR_POSITIONAL:
            star = True
        name = {KIND.VAR_POSITIONAL: "*", KIND.VAR_KEYWORD: "**"}.get(p.kind, "") + p.name
        out.append(name + ("=" if p.default is not KIND.empty else ""))
    return f"({', '.join(out)})"


def members(cls) -> list[str]:
    """A class's public methods and properties. Left out are its deprecated ones, the fields that
    its constructor names, and what it inherits from a public class, which has its own lines."""
    out = []
    fields = (
        {f.name: f.init for f in dataclasses.fields(cls)} if dataclasses.is_dataclass(cls) else {}
    )
    mine = [c for c in cls.__mro__ if c is cls or c.__name__.startswith("_")]
    names = {n for c in mine if c.__module__.startswith("ictdesign") for n in vars(c)}
    for name in sorted(names | fields.keys()):
        if name.startswith("_") or fields.get(name):
            continue
        thing = inspect.getattr_static(cls, name, None)
        if isinstance(thing, property) and (thing.__doc__ or "").startswith("Deprecated"):
            continue
        if isinstance(thing, staticmethod | classmethod):
            thing = getattr(cls, name)
        out.append(name + (call(thing) if inspect.isroutine(thing) else ""))
    return out


def lines() -> list[str]:
    """One line for each public name, and for each part of a class."""
    out = []
    for path in stable_modules():
        module = importlib.import_module(path)
        for name in sorted(vars(module)):
            if not is_public(module, name):
                continue
            thing = getattr(module, name)
            if inspect.isclass(thing):
                own = call(thing) if dataclasses.is_dataclass(thing) else ""
                out.append(f"{path}.{name}{own}")
                out += [f"{path}.{name}.{m}" for m in members(thing)]
            else:
                out.append(f"{path}.{name}" + (call(thing) if inspect.isroutine(thing) else ""))
    return out


def main(check: bool) -> int:
    text = "\n".join(lines()) + "\n"
    if check:
        same = FILE.read_text(encoding="utf-8") == text
        if not same:
            print("tests/stable_api.txt is out of date: run scripts/stable_api.py.")
        return int(not same)
    FILE.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    sys.exit(main(parser.parse_args().check))
