"""Write the data behind every reference sheet into the docs, for readers to download and link.

For each sheet of ``refsheets.SHEETS`` this writes ``docs/howto/data/<sheet>.json`` (every
table, with fields, units, sources, the notice and what is still to be verified) and
``docs/howto/data/<sheet>-<table>.csv`` for each table, with the library's version.
``tests/test_refsheets.py`` checks that they match the library, at the version they name.

    python scripts/refsheet_data.py           # write the files
    python scripts/refsheet_data.py --check   # exit 1 if a file is stale or missing
"""

import argparse
import sys
from pathlib import Path

from ictdesign.refsheets import SHEETS, sheet

OUT = Path(__file__).resolve().parent.parent / "docs" / "howto" / "data"


def files() -> dict[Path, bytes]:
    """Each file to write and its bytes."""
    out: dict[Path, bytes] = {}
    for slug in SHEETS:
        s = sheet(slug)
        out[OUT / f"{slug}.json"] = s.data_json()
        for t in s.data:
            out[OUT / f"{slug}-{t.name}.csv"] = t.csv()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if a file is stale")
    args = ap.parse_args()
    want = files()
    stale = [p for p, b in want.items() if not p.exists() or p.read_bytes() != b]
    if args.check:
        for p in stale:
            print(f"stale: {p.relative_to(OUT.parent.parent.parent)}")
        return 1 if stale else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for p in stale:
        p.write_bytes(want[p])
    print(f"{len(stale)} file(s) written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
