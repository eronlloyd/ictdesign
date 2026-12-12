"""No prose line in the docs starts with an issue number (docs/contributing.md#documentation).

Markdown reads a line that starts with ``#`` as a heading, so a wrapped line beginning
``#132),`` renders as a large heading in the middle of a paragraph.
"""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PAGES = sorted((ROOT / "docs").rglob("*.md")) + [ROOT / "README.md"]


def wrapped_issue_numbers(text: str) -> list[int]:
    """Return the line numbers, outside code blocks, that start with ``#`` and a digit."""
    found = []
    fence = None
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence = None if fence == marker else fence or marker
            continue
        if fence is None and re.match(r"#\d", stripped):
            found.append(number)
    return found


def test_wrapped_issue_numbers() -> None:
    assert wrapped_issue_numbers("tracked in\n#289.\n") == [2]
    assert wrapped_issue_numbers("```text\n#1\n```\n# Title\n") == []


def test_no_line_starts_with_an_issue_number() -> None:
    bad = {
        str(page.relative_to(ROOT)): lines
        for page in PAGES
        if (lines := wrapped_issue_numbers(page.read_text(encoding="utf-8")))
    }
    assert bad == {}
