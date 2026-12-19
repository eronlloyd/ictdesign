"""Write the list of how-to guides on ``docs/howto/index.md`` from each guide's front matter.

    uv run python scripts/docs_indexes.py          # write it
    uv run python scripts/docs_indexes.py --check  # exit 1 if it is out of date

Each guide says where it goes on the list and what it covers, so a pull request that adds a
guide edits only its own page:

    ---
    index: 165
    summary: "faceplates and outlets with TIA-606 IDs, ..."
    ---

``index`` orders the list (leave gaps, so a new guide can go between two); ``summary`` follows
the guide's title, which is its first heading, or ``index_title`` when the list should name it
otherwise. The list goes between the ``how-to list`` markers; the rest of the page is written
by hand.
"""

import argparse
import re
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOWTO = ROOT / "docs/howto"
INDEX = HOWTO / "index.md"
START = re.compile(r"<!-- how-to list: start[^>]*-->\n")
END = "<!-- how-to list: end -->"


class HowtoListError(Exception):
    """A guide's front matter that the list can't use."""


def front_matter(text: str) -> dict[str, str]:
    """The ``key: value`` lines of a page's front matter, values unquoted."""
    if not text.startswith("---\n"):
        return {}
    head = text[4:].split("\n---\n", 1)[0]
    out = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1].replace('\\"', '"')
            out[key.strip()] = value
    return out


def title(text: str) -> str:
    """The page's first heading."""
    found = re.search(r"^# (.+)$", text, re.M)
    return found.group(1).strip() if found else ""


def entries(folder: Path = HOWTO) -> list[tuple[int, str, str, str]]:
    """Each guide on the list: (index, title, file name, summary), in list order."""
    out = []
    for path in sorted(folder.glob("*.md")):
        if path.name == "index.md":
            continue
        text = path.read_text(encoding="utf-8")
        fm = front_matter(text)
        if "index" not in fm or "summary" not in fm:
            raise HowtoListError(f"{path.name}: give `index` and `summary` in its front matter.")
        out.append((int(fm["index"]), fm.get("index_title") or title(text), path.name,
                    fm["summary"]))  # fmt: skip
    seen: dict[int, str] = {}
    for n, _, name, _ in out:
        if n in seen:
            raise HowtoListError(f"{name} and {seen[n]} both have index {n}; pick another.")
        seen[n] = name
    return sorted(out)


def block(found: list[tuple[int, str, str, str]]) -> str:
    """The list as Markdown, wrapped at 100 columns."""
    lines = []
    for _, name, file, summary in found:
        lines += textwrap.wrap(f"- [{name}]({file}): {summary}", 100, subsequent_indent="  ",
                               break_long_words=False, break_on_hyphens=False)  # fmt: skip
    return "\n".join(lines) + "\n"


def page(text: str, found: list[tuple[int, str, str, str]]) -> str:
    """The index page with its list written again."""
    m = START.search(text)
    end = text.find(END)
    if m is None or end < 0:
        raise HowtoListError(f"{INDEX.name} has no how-to list markers.")
    return text[: m.end()] + block(found) + text[end:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report a stale list; write none")
    args = parser.parse_args(argv)
    try:
        text = INDEX.read_text(encoding="utf-8")
        want = page(text, entries())
    except HowtoListError as e:
        print(e)
        return 1
    if want == text:
        return 0
    if args.check:
        print(f"Out of date: {INDEX.relative_to(ROOT)}. Run: uv run python scripts/docs_indexes.py")
        return 1
    INDEX.write_text(want, encoding="utf-8")
    print(f"Written: {INDEX.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
