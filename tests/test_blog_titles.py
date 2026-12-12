"""Blog post titles are in title case (docs/contributing.md#milestone-posts)."""

import re
from pathlib import Path

import pytest

POSTS = sorted((Path(__file__).parent.parent / "docs" / "blog" / "posts").glob("*.md"))

# Words left lowercase inside a title: articles, coordinating conjunctions, short prepositions.
MINOR = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "nor", "of", "on"}
MINOR |= {"or", "the", "to", "via", "vs"}
# Names written in lowercase on purpose.
NAMES = {"ictdesign"}


def title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:]
    raise AssertionError(f"{path.name} has no title")


def offenders(text: str) -> list[str]:
    """Return the words of *text* that break title case."""
    text = re.sub(r"`[^`]*`", "`code`", text)
    bad = []
    first = True
    for word in text.split():
        bare = word.strip(",.;:()\"'")
        for part in bare.split("-"):
            if not part or not part[0].isalpha() or part in NAMES or word == "`code`":
                continue
            if first or part.lower() not in MINOR:
                if not part[0].isupper():
                    bad.append(part)
            elif part != part.lower():
                bad.append(part)
        first = word.endswith(":")
    return bad


def test_offenders() -> None:
    assert offenders("0.1: Metric-Native Pathway Calculations") == []
    assert offenders("New feature: splice diagrams from code") == [
        "feature",
        "splice",
        "diagrams",
        "code",
    ]
    assert offenders("Splice Diagrams From Code") == ["From"]
    assert offenders("Introducing TRACE: a Draft") == ["a"]


@pytest.mark.parametrize("path", POSTS, ids=[p.name for p in POSTS])
def test_title_case(path: Path) -> None:
    assert offenders(title(path)) == [], title(path)
