"""Resolve merge conflicts in generated files by generating them again.

    git merge origin/release/0.6          # stops with conflicts
    uv run python scripts/resolve_generated.py

A conflict in a file a script writes is never worth resolving by hand: take either side and
run the script. This does that for the files ``scripts/docs_reference.py`` writes, the API
and data reference pages under ``docs/reference/`` (all but ``docs/reference/index.md``) and
the Reference block of the navigation in ``zensical.toml``, between its markers. A conflict in
``zensical.toml`` outside that block, or in any other file, is left for you; resolve those,
then run this again. It stages what it resolves and leaves the commit to you.

Other generated files have their own scripts: ``scripts/docs_indexes.py`` (the how-to list
on ``docs/howto/index.md``, the guides' part of the navigation and the *Still to write* table on
``docs/blog/tags.md``),
``scripts/docs_outputs.py`` and
``scripts/docs_images.py`` (docs drawings and data), ``scripts/refsheet_data.py`` (reference
sheets), and ``ICTDESIGN_UPDATE_CONTRACTS=1 uv run pytest tests/test_contracts.py`` (contract
snapshots); after taking either side of those, run the script named.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = Path("docs/reference")
CONFIG = Path("zensical.toml")
START, END = "# reference: start", "# reference: end"


def git(*args: str, check: bool = True) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          check=check).stdout  # fmt: skip


def is_generated_page(path: Path) -> bool:
    """Whether ``scripts/docs_reference.py`` writes this file."""
    return path.suffix == ".md" and REF in path.parents and path != REF / "index.md"


def resolve_nav_block(text: str) -> tuple[str, int]:
    """``text`` with each conflict inside the Reference block resolved to our side.

    Returns the text and the number of conflicts left outside the block. Any side will do
    inside the block, because the block is written again afterward."""
    out: list[str] = []
    inside = False
    left = 0
    lines = iter(text.splitlines(keepends=True))
    for line in lines:
        if line.startswith("<<<<<<<"):
            ours, theirs, base, part = [], [], [], "ours"
            for inner in lines:
                if inner.startswith("|||||||"):
                    part = "base"
                elif inner.startswith("======="):
                    part = "theirs"
                elif inner.startswith(">>>>>>>"):
                    break
                else:
                    {"ours": ours, "theirs": theirs, "base": base}[part].append(inner)
            starts = any(START in x for x in ours)
            ends = any(END in x for x in ours)
            if inside or starts or ends:
                out += ours
                if starts and not ends:
                    inside = True
                elif ends:
                    inside = False
            else:
                left += 1
                out += [line, *ours, "=======\n", *theirs, ">>>>>>> theirs\n"]
            continue
        if START in line:
            inside = True
        elif END in line:
            inside = False
        out.append(line)
    return "".join(out), left


def main() -> int:
    conflicted = [Path(p) for p in git("diff", "--name-only", "--diff-filter=U").split()]
    by_hand = []
    for path in conflicted:
        if is_generated_page(path):
            git("checkout", "--theirs", "--", str(path))
            git("add", "--", str(path))
        elif path == CONFIG:
            text, left = resolve_nav_block((ROOT / CONFIG).read_text(encoding="utf-8"))
            (ROOT / CONFIG).write_text(text, encoding="utf-8")
            if left:
                by_hand.append(f"{CONFIG} ({left} conflict(s) outside the Reference block)")
            else:
                git("add", "--", str(CONFIG))
        else:
            by_hand.append(str(path))
    if by_hand:
        print("Resolve these by hand, then run this again:")
        for name in by_hand:
            print(f"  {name}")
        return 1
    result = subprocess.run([sys.executable, "scripts/docs_reference.py"], cwd=ROOT, check=False)
    if result.returncode:
        return result.returncode
    git("add", "--all", "--", str(REF), str(CONFIG))
    print("Generated files resolved and staged; check `git status`, then commit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
