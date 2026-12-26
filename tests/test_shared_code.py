"""scripts/shared_code.py finds passages that two projects share."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from shared_code import shared, tokens

THEIRS = '''"""A docstring."""
x = 1


def area(width, height):  # a comment
    """Another."""
    return width * height + 2
'''


def test_docstrings_and_comments_are_left_out():
    words = [w for w, _ in tokens(THEIRS)]
    assert words[:3] == ["x", "=", "1"]
    assert not any("docstring" in w or "Another" in w or "comment" in w for w in words)


def test_a_copy_is_found_with_its_place():
    ours = "y = 2\n\ndef area(width, height):\n    return width * height + 2\n"
    assert shared(tokens(ours), {"a.py": tokens(THEIRS)}, 10) == [(14, 3, "a.py", 5)]


def test_a_renamed_copy_is_found_only_when_names_are_alike():
    ours = "def size(w, h):\n    return w * h + 7\n"
    assert shared(tokens(ours), {"a.py": tokens(THEIRS)}, 8) == []
    alike = {"a.py": tokens(THEIRS, renamed=True)}
    assert shared(tokens(ours, renamed=True), alike, 8) == [(14, 1, "a.py", 5)]
