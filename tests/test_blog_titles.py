"""Blog post titles are in sentence case (docs/contributing.md#milestone-posts)."""

import re
from pathlib import Path

import pytest

POSTS = sorted((Path(__file__).parent.parent / "docs" / "blog" / "posts").glob("*.md"))

# Proper names that keep their capital inside a title. Acronyms (PDF, GPU) need no entry.
NAMES = {"Division", "Inkscape", "NetBox", "Python", "Revit"}


def title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:]
    raise AssertionError(f"{path.name} has no title")


def offenders(text: str) -> list[str]:
    """Return the words of *text* that break sentence case."""
    words = re.sub(r"`[^`]*`", "`code`", text).split()
    bad = []
    for i, word in enumerate(words):
        bare = word.strip(",.;:()\"'")
        if not bare or not bare[0].isalpha() or word == "`code`":
            continue
        if i == 0:
            if not bare[0].isupper():
                bad.append(bare)
        elif bare[0].isupper() and bare[1:].islower() and bare not in NAMES:
            bad.append(bare)
    return bad


def test_offenders() -> None:
    assert offenders("0.1: metric-native pathway calculations") == []
    assert offenders("New Feature: Splice diagrams from NetBox") == ["Feature", "Splice"]
    assert offenders("new feature") == ["new"]
    assert offenders("Introducing TRACE: a draft for PDF and `ictutils`") == []


@pytest.mark.parametrize("path", POSTS, ids=[p.name for p in POSTS])
def test_sentence_case(path: Path) -> None:
    assert offenders(title(path)) == [], title(path)
