"""The public functions and classes of the library, searched by words: what ``api.find`` answers.

The index is read from the modules' source, so nothing is imported to build it and a module whose
optional dependency isn't installed is in it too."""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .stability import level

SITE = "https://www.ictdesign.dev/reference/"
PACKAGE = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class Entry:
    """A public function or class: its ``module``, ``name``, how it is called and its summary."""

    module: str
    name: str
    kind: str  # function or class
    signature: str
    summary: str
    words: frozenset[str]  # in its name, its module's path and its summary

    def to_dict(self) -> dict[str, str]:
        page = self.module.removeprefix("ictdesign.").replace(".", "/")
        return {"name": self.name, "kind": self.kind,
                "import": f"from {self.module} import {self.name}",
                "signature": self.signature, "summary": self.summary,
                "level": level(self.module),
                "docs": f"{SITE}{page}/index.md#{self.module}.{self.name}"}  # fmt: skip


def _words(text: str) -> list[str]:
    """The words of a text in lower case, a plural as its singular."""
    clean = "".join(c if c.isalnum() else " " for c in text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in clean.split()]  # fmt: skip


def _summary(node: ast.FunctionDef | ast.ClassDef) -> str:
    """The first paragraph of a docstring, on one line."""
    return " ".join((ast.get_docstring(node) or "").split("\n\n")[0].split())


def _signature(node: ast.FunctionDef | ast.ClassDef) -> str:
    """How it is called: a function's arguments, or a dataclass's fields."""
    if isinstance(node, ast.FunctionDef):
        returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        return f"{node.name}({ast.unparse(node.args)}){returns}"
    made = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"),
                None)  # fmt: skip
    if made:
        return f"{node.name}({ast.unparse(made.args).removeprefix('self').removeprefix(', ')})"
    marks = [ast.unparse(d) for d in node.decorator_list]
    if not any(m.startswith("dataclass") for m in marks):
        return node.name
    fields = [ast.unparse(n) for n in node.body
              if isinstance(n, ast.AnnAssign) and not ast.unparse(n.target).startswith("_")
              and not ast.unparse(n.annotation).startswith("ClassVar")]  # fmt: skip
    return f"{node.name}({', '.join(fields)})"


def _public(tree: ast.Module) -> set[str] | None:
    """The names in a module's ``__all__``, or None when it has none."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "__all__":
            return {n.value for n in ast.walk(node.value)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)}  # fmt: skip
    return None


def _entries(path: Path) -> Iterator[Entry]:
    parts = path.relative_to(PACKAGE.parent).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if len(parts) < 2 or any(p.startswith("_") for p in parts):
        return
    module = ".".join(parts)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    public = _public(tree)
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef | ast.ClassDef) or node.name.startswith("_"):
            continue
        if public is not None and node.name not in public:
            continue
        summary = _summary(node)
        # A class is named in capitals, so Entry and BudgetResult are split into words
        name = "".join(f" {c}" if c.isupper() else c for c in node.name)
        words = frozenset(_words(f"{' '.join(parts[1:])} {name} {node.name} {summary}"))
        kind = "class" if isinstance(node, ast.ClassDef) else "function"
        yield Entry(module, node.name, kind, _signature(node), summary, words)


@cache
def entries() -> tuple[Entry, ...]:
    """Every public function and class, in the order of its module. Worked out once."""
    return tuple(e for p in sorted(PACKAGE.rglob("*.py")) for e in _entries(p))


def search(text: str) -> list[Entry]:
    """What has any word of ``text``, those with the most of them first: then stable modules before
    provisional ones, those whose own name or module has them, and functions before classes. The
    modules that draw the reference sheets come last, since they only show what others work out."""
    asked = set(_words(text))
    found = []
    for e in entries():
        if hits := len(asked & e.words):
            named = len(asked & set(_words(f"{e.module} {e.name}")))
            sheet = ".refsheets" in e.module
            found.append((-hits, sheet, level(e.module) != "stable", -named, e.kind == "class",
                          e.module.count("."), e.module, e.name, e))  # fmt: skip
    found.sort(key=lambda row: row[:-1])
    return [row[-1] for row in found]
