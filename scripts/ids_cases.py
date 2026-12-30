"""Run buildingSMART's own IDS test cases through ``ifc.ids`` and ``ifc.ids_check``.

The cases are CC BY-SA 4.0, so they aren't copied into this repository: this fetches them, at a
fixed commit, into a cache folder, or reads a clone you have.

    python scripts/ids_cases.py [path of a clone of buildingSMART/IDS]

Each case is an IDS file and an IFC model, named for what must come of it: ``pass-``, ``fail-``, or
``invalid-`` for an IDS file that itself is wrong. It ends with 1 when any comes out otherwise.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

REPO = "https://github.com/buildingSMART/IDS"
COMMIT = "600ff43819c98de7d5e7a541f63eee65929a18c4"  # 2026-12-23, IDS 1.0.0


def fetch(into: Path) -> Path:
    """A copy of the repository at ``COMMIT``."""
    if not (into / "Tests").is_dir():
        into.mkdir(parents=True, exist_ok=True)
        for args in (["init", "-q"], ["fetch", "-q", "--depth", "1", REPO, COMMIT],
                     ["checkout", "-q", "FETCH_HEAD"]):  # fmt: skip
            subprocess.run(["git", "-C", str(into), *args], check=True)
    return into


def run(tests: Path) -> tuple[int, list[str]]:
    """The number of cases, and those that came out wrong."""
    from ictdesign.ifc.ids import IdsError, check, dumps_ids, loads_ids, read_ids
    from ictdesign.ifc.ids_check import check_model

    count, wrong = 0, []
    for path in sorted(tests.rglob("*.ids")):
        want = path.name.split("-")[0]
        if want not in ("pass", "fail", "invalid"):
            continue
        count += 1
        try:
            ids = read_ids(path)
            found = [p.message for p in check(ids) if p.is_error]
            got = "invalid" if found else ""
            if loads_ids(dumps_ids(ids)) != ids:
                got = "changed when written"
        except IdsError as e:
            got, found = "invalid", [str(e)]
        if not got:
            report = check_model(path.with_suffix(".ifc"), ids)
            got = "pass" if report.passes else "fail"
            found = [p.message for p in report.problems()]
        if got != want:
            wrong.append(f"{path.relative_to(tests)}: {got} {found[:2]}")
    return count, wrong


def main(argv: list[str]) -> int:
    """Run the cases and say what came of them."""
    clone = Path(argv[0]) if argv else fetch(Path(tempfile.gettempdir()) / f"ids-{COMMIT[:12]}")
    count, wrong = run(clone / "Tests")
    for line in wrong:
        print(line)
    print(f"{count - len(wrong)} of {count} cases come out as they must")
    return 1 if wrong or not count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
