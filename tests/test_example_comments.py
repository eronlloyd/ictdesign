"""The docs' code examples say what they do, in short comments."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
TODO = ("docs/howto", "docs/blog")  # not commented yet: take a folder out when it is
ENOUGH = 8  # lines of code on a page, imports left out, that need a comment
BLOCK = re.compile(r"^ *```(pycon|python)\b[^\n]*\n(.*?)^ *```", re.DOTALL | re.MULTILINE)


def code_lines(text: str) -> list[str]:
    """The lines of a page's examples as a reader would type them, without imports or blanks."""
    found = []
    for language, block in BLOCK.findall(text):
        for raw in block.splitlines():
            line = raw.strip()
            if language == "pycon":
                if not line.startswith((">>>", "...")):
                    continue
                line = line[4:].strip()
            if line and not line.startswith(("import ", "from ")):
                found.append(line)
    return found


def is_comment(line: str) -> bool:
    return bool(re.search(r"(^|  )# (?!doctest:)", line))


PAGES = [
    page
    for page in [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    if not page.relative_to(ROOT).as_posix().startswith(TODO)
    and len(code_lines(page.read_text(encoding="utf-8"))) >= ENOUGH
]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_examples_are_commented(page):
    lines = code_lines(page.read_text(encoding="utf-8"))
    assert any(map(is_comment, lines)), (
        "Add short comments that say what the steps are for: see "
        "docs/contributing.md, Documentation"
    )


def test_what_counts_as_a_comment():
    page = "```pycon\n>>> import x\n>>> # Why\n>>> a = 1  # one\n1\n>>> b  # doctest: +SKIP\n```\n"
    assert [is_comment(line) for line in code_lines(page)] == [True, True, False]
