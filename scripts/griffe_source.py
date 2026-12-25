"""A Griffe extension for the docs build: link each module's page to its source on GitHub.

The reference pages leave the code itself out (``show_source = false`` in ``zensical.toml``),
because it made them several times larger than what they say. This adds a link after the first
paragraph of each module's docstring instead."""

from pathlib import Path

from griffe import Docstring, Extension, Module

ROOT = Path(__file__).resolve().parents[1]
BLOB = "https://github.com/eronlloyd/ictdesign/blob/main/"


def with_link(text: str, path: str) -> str:
    """``text`` with a link to the file at ``path`` (from the repository's root) after its
    first paragraph."""
    summary, _, rest = text.strip().partition("\n\n")
    return "\n\n".join(p for p in (summary, f"[Source code: `{path}`]({BLOB}{path})", rest) if p)


class SourceLinks(Extension):
    def on_module(self, *, mod: Module, **kwargs) -> None:
        file = mod.filepath
        if not isinstance(file, Path) or not file.resolve().is_relative_to(ROOT):
            return
        path = file.resolve().relative_to(ROOT).as_posix()
        text = mod.docstring.value if mod.docstring is not None else ""
        if mod.docstring is None:
            mod.docstring = Docstring(with_link(text, path), parent=mod)
        else:
            mod.docstring.value = with_link(text, path)
