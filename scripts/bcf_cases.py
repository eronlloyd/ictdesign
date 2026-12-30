"""Read buildingSMART's own BCF test files with ``ifc.bcf``, write each again and compare.

The files' license doesn't let us change or copy them here, so this fetches them, at a fixed
commit, into a cache folder, or reads a clone you have.

    python scripts/bcf_cases.py [path of a clone of buildingSMART/BCF-XML]

It ends with 1 when a file can't be read, or says something else once it is written and read again.
"""

import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

REPO = "https://github.com/buildingSMART/BCF-XML"
COMMIT = "bc48611d0d7a1587f028a2b69677a1aafd5cd0a8"  # 2023-11-28, branch release_3_0


def fetch(into: Path) -> Path:
    """A copy of the repository at ``COMMIT``."""
    if not (into / "Test Cases").is_dir():
        into.mkdir(parents=True, exist_ok=True)
        for args in (["init", "-q"], ["fetch", "-q", "--depth", "1", REPO, COMMIT],
                     ["checkout", "-q", "FETCH_HEAD"]):  # fmt: skip
            subprocess.run(["git", "-C", str(into), *args], check=True)
    return into


def run(tests: Path) -> tuple[int, list[str]]:
    """The number of files, and what is wrong with any."""
    from ictdesign.ifc.bcf import Bcf, BcfError, dumps_bcf, loads_bcf, read_bcf

    def complete(b: Bcf) -> Bcf:
        # Some of the files leave out the author, which both versions ask for.
        return replace(b, topics=tuple(replace(t, author=t.author or "nobody") for t in b.topics))

    count, wrong = 0, []
    for path in sorted(p for p in tests.rglob("*.bcf*") if p.suffix in (".bcf", ".bcfzip")):
        if path.read_bytes()[:2] != b"PK":
            continue  # a part of a file that is there unzipped too
        count += 1
        try:
            first = loads_bcf(dumps_bcf(complete(read_bcf(path)), "3.0"))
            again = loads_bcf(dumps_bcf(first, "3.0"))
            old = loads_bcf(dumps_bcf(first, "2.1"))
        except BcfError as e:
            wrong.append(f"{path.relative_to(tests)}: {e}")
            continue
        read = complete(read_bcf(path)).topics
        for a, b, c, d in zip(read, first.topics, again.topics, old.topics, strict=True):
            same = [replace(t, kind="", status="", server_id="", documents=(), viewpoints=())
                    for t in (a, b, d)]  # fmt: skip
            views = [[replace(v, guid="", camera=None) for v in t.viewpoints] for t in (a, b, d)]
            papers = [[replace(p, guid="") for p in t.documents] for t in (a, b, d)]
            if b != c or any(x[0] != y for x in (same, views, papers) for y in x):
                wrong.append(f"{path.relative_to(tests)}: {a.title} is not the same again")
    return count, wrong


def main(argv: list[str]) -> int:
    """Read the files and say what came of them."""
    clone = Path(argv[0]) if argv else fetch(Path(tempfile.gettempdir()) / f"bcf-{COMMIT[:12]}")
    count, wrong = run(clone / "Test Cases")
    for line in wrong:
        print(line)
    print(f"{count - len(wrong)} of {count} files read and written with nothing lost")
    return 1 if wrong or not count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
