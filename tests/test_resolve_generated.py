"""Resolving conflicts in generated files (``scripts/resolve_generated.py``)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("resolve", ROOT / "scripts/resolve_generated.py")
resolve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolve)

CONFLICTED = """nav = [
<<<<<<< HEAD
  { "Lay out a hall" = "howto/a.md" },
=======
  { "Lay out a room" = "howto/b.md" },
>>>>>>> origin/release/0.6
  # reference: start
  { "Reference" = [
<<<<<<< HEAD
      { "cabling.a" = "reference/cabling/a.md" },
||||||| base
=======
      { "cabling.b" = "reference/cabling/b.md" },
>>>>>>> origin/release/0.6
  ] },
  # reference: end
]
"""


def test_conflicts_in_the_reference_block_take_our_side():
    text, left = resolve.resolve_nav_block(CONFLICTED)
    assert left == 1
    assert '"cabling.a"' in text and '"cabling.b"' not in text
    # The conflict outside the block is kept for a person to resolve.
    assert text.count("<<<<<<<") == 1 and '"howto/b.md"' in text


def test_a_file_without_conflicts_is_unchanged():
    clean = "a\n# reference: start\nb\n# reference: end\n"
    assert resolve.resolve_nav_block(clean) == (clean, 0)


def test_generated_pages_are_the_reference_pages_but_the_index():
    assert resolve.is_generated_page(Path("docs/reference/cabling/patching.md"))
    assert resolve.is_generated_page(Path("docs/reference/data/index.md"))
    assert not resolve.is_generated_page(Path("docs/reference/index.md"))
    assert not resolve.is_generated_page(Path("docs/howto/index.md"))
