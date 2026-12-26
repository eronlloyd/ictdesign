"""Compare our modules with another project's source, to show that none of its code is in them.

    python scripts/shared_code.py path/to/other/project src/ictdesign/ifc/igz.py ...

It splits both into Python tokens, without comments, docstrings or layout, and lists each run of
tokens that is in both, longest first: as written (``same``), and with every name and value made
alike (``renamed``), which finds a passage whose names were changed. A person then reads the listed
passages side by side. Short runs are ordinary Python; a format's own key names show up too.

The records are in ``compliance/``. The other project's files are read, never run.
"""

from __future__ import annotations

import argparse
import io
import keyword
import tokenize
from collections import defaultdict
from pathlib import Path

SKIPPED = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
           tokenize.ENCODING, tokenize.ENDMARKER}  # fmt: skip
Token = tuple[str, int]


def tokens(text: str, *, renamed: bool = False) -> list[Token]:
    """The tokens of a file and their lines, without comments and docstrings. ``renamed`` makes
    names, numbers and strings alike."""
    out: list[Token] = []
    fresh = True  # at the start of a statement, where a lone string is a docstring
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        if t.type in SKIPPED:
            fresh = fresh or t.type in (tokenize.NEWLINE, tokenize.INDENT)
            continue
        if fresh and t.type == tokenize.STRING:
            continue
        fresh = False
        word = t.string
        if renamed and t.type == tokenize.NAME and not keyword.iskeyword(word):
            word = "name"
        elif renamed and t.type in (tokenize.NUMBER, tokenize.STRING):
            word = "value"
        out.append((word, t.start[0]))
    return out


def shared(ours: list[Token], theirs: dict[str, list[Token]],
           least: int) -> list[tuple[int, int, str, int]]:  # fmt: skip
    """The runs of ``least`` tokens or more in both: how long, our line, their file and line."""
    index = defaultdict(list)
    for name, there in theirs.items():
        for j in range(len(there) - least + 1):
            index[tuple(w for w, _ in there[j : j + least])].append((name, j))
    out, i = [], 0
    while i <= len(ours) - least:
        best = (0, "", 0)
        for name, j in index.get(tuple(w for w, _ in ours[i : i + least]), ()):
            there, n = theirs[name], least
            while (i + n < len(ours) and j + n < len(there)
                   and ours[i + n][0] == there[j + n][0]):  # fmt: skip
                n += 1
            best = max(best, (n, name, there[j][1]))
        if best[0]:
            out.append((best[0], ours[i][1], best[1], best[2]))
        i += max(best[0], 1)
    return sorted(out, key=lambda r: (-r[0], r[1]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project", type=Path, help="the other project's source")
    ap.add_argument("files", type=Path, nargs="+", help="our files")
    ap.add_argument("--same", type=int, default=12, help="the fewest tokens as written")
    ap.add_argument("--renamed", type=int, default=30, help="the fewest with names made alike")
    a = ap.parse_args()
    texts, unread = {}, 0
    for f in sorted(a.project.rglob("*.py")):
        try:
            text = f.read_text(encoding="utf-8")
            tokens(text)
        except (SyntaxError, UnicodeDecodeError, tokenize.TokenError):
            unread += 1
        else:
            texts[str(f.relative_to(a.project))] = text
    print(f"{len(texts)} files read, {unread} could not be read")
    for kind, least in (("same", a.same), ("renamed", a.renamed)):
        there = {n: tokens(t, renamed=kind == "renamed") for n, t in texts.items()}
        for f in a.files:
            here = tokens(f.read_text(encoding="utf-8"), renamed=kind == "renamed")
            runs = shared(here, there, least)
            print(f"{f}: {len(here)} tokens, {len(runs)} runs of {least} or more ({kind})")
            for n, line, name, at in runs:
                print(f"  {n:4} tokens  line {line}  {name}:{at}")


if __name__ == "__main__":
    main()
