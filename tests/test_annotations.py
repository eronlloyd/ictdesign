"""Every public function says what it takes and gives: the package ships ``py.typed`` (#282)."""

import ast
from collections.abc import Iterator
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "ictdesign"
DUNDERS = {"__init__", "__call__"}


def untyped(body: list[ast.stmt], prefix: str = "") -> Iterator[str]:
    """What the public functions and methods in ``body`` leave without a type."""
    for n in body:
        if isinstance(n, ast.ClassDef) and not n.name.startswith("_"):
            yield from untyped(n.body, f"{prefix}{n.name}.")
        elif isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and (
            not n.name.startswith("_") or n.name in DUNDERS
        ):
            a = n.args
            for arg in (*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg):
                if arg and arg.annotation is None and arg.arg not in ("self", "cls"):
                    yield f"{prefix}{n.name}({arg.arg}), line {arg.lineno}"
            if n.returns is None and n.name != "__init__":
                yield f"{prefix}{n.name} -> ?, line {n.lineno}"


def test_public_functions_are_annotated():
    found = [
        f"{path.relative_to(SRC)}: {what}"
        for path in sorted(SRC.rglob("*.py"))
        if not any(p.startswith("_") and p != "__init__.py" for p in path.relative_to(SRC).parts)
        for what in untyped(ast.parse(path.read_text(encoding="utf-8")).body)
    ]
    assert not found, "Give these a type:\n" + "\n".join(found)


def test_the_check_sees_what_is_missing():
    code = "class A:\n    def f(self, x, *, y: int): ...\ndef g(*a: int, **kw) -> int: ...\n"
    assert list(untyped(ast.parse(code).body)) == [
        "A.f(x), line 2", "A.f -> ?, line 2", "g(kw), line 3"]  # fmt: skip
    assert not list(untyped(ast.parse("def _h(x): ...").body))
