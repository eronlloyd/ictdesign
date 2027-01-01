"""Find wording in the repository that is the same as a document's, such as a standard's.

    python scripts/copied_text.py ~/standards/excerpt.txt              # every tracked file
    python scripts/copied_text.py ~/standards/excerpt.txt --text body.md  # any text

Whoever holds the document runs this on their own computer, with its text in a file outside the
repository: a standard's text never goes in it. The document is only read. What is printed names
our file and line and how many words in a row are the same, never the words. A run of 8 words is
reported; letter case, punctuation and line breaks don't count. Exits 1 when it finds one, and 2
when it can't check."""

import argparse
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = 8  # words in a row that are no longer chance
LETTERS = 4  # of them that are words and not numbers, so a list of sizes isn't a find
SKIP = {".png", ".pdf", ".jpg", ".ico", ".ttf", ".woff2", ".gif", ".mp4", ".webm"}
WORD_RE = re.compile(r"[^\W_]+")
SPLIT_RE = re.compile(r"(?<=\w)-[ \t]*\r?\n\s*(?=\w)")  # a word cut at the end of a line

Run = tuple[str, ...]


def words(text: str) -> Iterator[tuple[str, int]]:
    """Each word in lower case, and the line it is on."""
    line = at = 0
    for m in WORD_RE.finditer(unicodedata.normalize("NFKC", text).replace("\u00ad", "")):
        line += m.string.count("\n", at, m.start())
        at = m.start()
        yield m.group().lower(), line + 1


def runs(text: str, size: int = RUN) -> set[Run]:
    """Every run of so many words in a document. A word cut at the end of a line counts both as
    one word and as two."""
    out: set[Run] = set()
    for form in (text, SPLIT_RE.sub("", text)):
        each = [w for w, _ in words(form)]
        out.update(tuple(each[i : i + size]) for i in range(len(each) - size + 1))
    return {r for r in out if sum(not w.isdecimal() for w in r) >= LETTERS}


def findings(name: str, text: str, known: set[Run], size: int = RUN) -> list[str]:
    """A line for each place in ``text`` with a run of ``known``, the longest run there is."""
    if not known:
        return []
    found = []
    each = list(words(text))
    i = 0
    while i <= len(each) - size:
        end = i
        while end <= len(each) - size and tuple(w for w, _ in each[end : end + size]) in known:
            end += 1
        if end > i:
            found.append(f"{name}:{each[i][1]}: {end - i + size - 1} words in a row are the same")
            i = end + size - 1
        else:
            i += 1
    return found


def tracked() -> Iterator[Path]:
    """The repository's text files."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True,
                           check=True).stdout  # fmt: skip
    for name in names.split("\0"):
        path = ROOT / name
        if name and path.suffix.lower() not in SKIP and path.is_file():
            yield path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("document", type=Path, help="its text, in a file outside the repository")
    parser.add_argument("--text", type=Path, help="check this file's text alone")
    args = parser.parse_args(argv)
    if args.document.resolve().is_relative_to(ROOT):
        print("Keep the document outside the repository: its text must not get into git.")
        return 2
    try:
        known = runs(args.document.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"The document can't be read as text: {type(e).__name__}.")
        return 2
    if not known:
        print(f"The document has no run of {RUN} words.")
        return 2
    found = []
    for path in [args.text] if args.text else tracked():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        name = str(path) if args.text else path.relative_to(ROOT).as_posix()
        found += findings(name, text, known)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
