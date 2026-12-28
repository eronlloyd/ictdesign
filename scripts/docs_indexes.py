"""Write the list of how-to guides on ``docs/howto/index.md``, and their part of the navigation
in ``zensical.toml``, from each guide's front matter, and the *Still to write* table on
``docs/blog/tags.md`` from the posts' tags.

    uv run python scripts/docs_indexes.py          # write it
    uv run python scripts/docs_indexes.py --check  # exit 1 if it is out of date

Each guide says where it goes on the list and what it covers, so a pull request that adds a
guide edits only its own page:

    ---
    index: 165
    group: "Cabling and fiber"
    summary: "faceplates and outlets with TIA-606 IDs, ..."
    ---

``group`` is the discipline it is listed under, one of ``GROUPS``; ``index`` orders the guides of
a group (leave gaps, so a new guide can go between two); ``summary`` follows
the guide's title, which is its first heading, or ``index_title`` when the list should name it
otherwise. The list goes between the ``how-to list`` markers; the rest of the page is written
by hand. The navigation has the same groups and guides, between the ``# how-to`` markers of
``zensical.toml``.

The *Still to write* table lists every package that no published post is tagged with, and the
post proposed for it from ``PROPOSED`` below; a package leaves the table with its first post,
with no edit to the tags page.
"""

import argparse
import re
import sys
import textwrap
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
HOWTO = ROOT / "docs/howto"
INDEX = HOWTO / "index.md"
START = re.compile(r"<!-- how-to list: start[^>]*-->\n")
END = "<!-- how-to list: end -->"
CONFIG = ROOT / "zensical.toml"
NAV_START, NAV_END = "    # how-to: start\n", "    # how-to: end\n"
# The disciplines the guides are listed under, in order, each with its icon in
# overrides/.icons/ict. A guide's ``group`` names one.
GROUPS = {
    "Cabling and fiber": "cabling",
    "Pathways": "pathways",
    "Outside plant": "osp",
    "Spaces and data halls": "spaces",
    "Power and bonding": "power",
    "Networks and PON": "network",
    "Wireless": "wireless",
    "Security": "security",
    "A/V": "av",
    "Drawings and sheets": "draw",
    "Automation and agents": "terminal",
}


TAGS = ROOT / "docs/blog/tags.md"
POSTS = ROOT / "docs/blog/posts"
PACKAGES_DIR = ROOT / "src/ictdesign"
TAGS_START = "<!-- still to write: start (written by scripts/docs_indexes.py) -->\n"
TAGS_END = "<!-- still to write: end -->"
# The next post proposed for a package with none yet (the roadmap has the rest).
PROPOSED = {
    "geometry": "Cable cross-sections with `geometry.packing`",
    "supports": "How much does a trapeze hold? From the rods to the anchors (#1099, content plan "
    "#1109)",
    "takeoff": "Recreate a drawing from a PDF: finding racks on a bare sheet (#717, content plan "
    "#718)",
    "markups": "Comments that know what they point at: markups tied to sheets and parts (#445)",
    "modules": "Stamp a pod: modules of repeatable infrastructure (#548, content plan #549)",
    "ui": "Run the commands from a web page, with nothing to type (#1228)",
    "underlay": "Reading a civil sheet: from Civil 3D linework to a site model (#743, "
    "content plan #745)",
}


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


class Guide(NamedTuple):
    """A guide on the list."""

    index: int
    title: str
    file: str
    summary: str
    group: str


def entries(folder: Path = HOWTO) -> list[Guide]:
    """Each guide on the list, in the order of its index."""
    out = []
    for path in sorted(folder.glob("*.md")):
        if path.name == "index.md":
            continue
        text = path.read_text(encoding="utf-8")
        fm = front_matter(text)
        if not {"index", "group", "summary"} <= set(fm):
            raise HowtoListError(
                f"{path.name}: give `index`, `group` and `summary` in its front matter."
            )
        if fm["group"] not in GROUPS:
            raise HowtoListError(
                f"{path.name}: no group {fm['group']!r}; use one of {', '.join(GROUPS)}, or add "
                "it to GROUPS in scripts/docs_indexes.py."
            )
        name = fm.get("index_title") or title(text)
        out.append(Guide(int(fm["index"]), name, path.name, fm["summary"], fm["group"]))
    seen: dict[int, str] = {}
    for g in out:
        if g.index in seen:
            raise HowtoListError(
                f"{g.file} and {seen[g.index]} both have index {g.index}; pick another."
            )
        seen[g.index] = g.file
    return sorted(out)


def grouped(found: list[Guide]) -> list[tuple[str, list[Guide]]]:
    """The guides under each group that has any, in the order of ``GROUPS``."""
    out = [(name, [g for g in found if g.group == name]) for name in GROUPS]
    return [(name, guides) for name, guides in out if guides]


def block(found: list[Guide]) -> str:
    """The list as Markdown, a heading for each group, wrapped at 100 columns."""
    parts = []
    for name, guides in grouped(found):
        lines = [f"## :ict-{GROUPS[name]}: {name}", ""]
        for g in guides:
            lines += textwrap.wrap(f"- [{g.title}]({g.file}): {g.summary}", 100,
                                   subsequent_indent="  ", break_long_words=False,
                                   break_on_hyphens=False)  # fmt: skip
        parts.append("\n".join(lines) + "\n")
    return "\n" + "\n".join(parts) + "\n"


def nav(found: list[Guide]) -> str:
    """The guides' part of the *Guides* tab, a section for each group."""
    lines = ['    { "How-to guides" = [', '      "howto/index.md",']
    for name, guides in grouped(found):
        lines.append(f'      {{ "{name}" = [')
        lines += [f'        {{ "{g.title.replace("`", "")}" = "howto/{g.file}" }},' for g in guides]
        lines.append("      ] },")
    return "\n".join([*lines, "    ] },"]) + "\n"


def config(text: str) -> str:
    """``zensical.toml`` with the guides' part of the navigation written again."""
    start, end = text.find(NAV_START), text.find(NAV_END)
    if start < 0 or end < 0:
        raise HowtoListError(f"{CONFIG.name} has no how-to markers.")
    return text[: start + len(NAV_START)] + nav(entries()) + text[end:]


def page(text: str, found: list[Guide]) -> str:
    """The index page with its list written again."""
    m = START.search(text)
    end = text.find(END)
    if m is None or end < 0:
        raise HowtoListError(f"{INDEX.name} has no how-to list markers.")
    return text[: m.end()] + block(found) + text[end:]


def packages() -> list[str]:
    """The library's packages, as posts tag them (the command line is ``cli``)."""
    found = [p.name for p in PACKAGES_DIR.iterdir() if (p / "__init__.py").exists()]
    return sorted(found + ["cli"])


def tagged(folder: Path = POSTS) -> set[str]:
    """The tags of every published post (one without ``draft: true``)."""
    out: set[str] = set()
    for post in folder.glob("*.md"):
        head = post.read_text(encoding="utf-8").split("---")[1]
        if re.search(r"^draft: true$", head, re.M) or "\ntags:\n" not in head:
            continue
        out |= set(re.findall(r"^  - (\S+)$", head.split("\ntags:\n")[1], re.M))
    return out


def still_to_write() -> str:
    """The *Still to write* table: each package with no published post, and its proposal."""
    rows = ["| Package | Post proposed |", "| --- | --- |"]
    for name in sorted(set(packages()) - tagged()):
        proposal = PROPOSED.get(name, "On the [roadmap](../roadmap.md#blog-posts)")
        rows.append(f"| `{name}` | {proposal} |")
    return "\n".join(rows) + "\n"


def tags_page(text: str) -> str:
    """The tags page with its *Still to write* table written again."""
    start, end = text.find(TAGS_START), text.find(TAGS_END)
    if start < 0 or end < 0:
        raise HowtoListError(f"{TAGS.name} has no still-to-write markers.")
    return text[: start + len(TAGS_START)] + "\n" + still_to_write() + "\n" + text[end:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report a stale list; write none")
    args = parser.parse_args(argv)
    stale = 0
    for path, write in ((INDEX, lambda t: page(t, entries())), (CONFIG, config), (TAGS, tags_page)):
        try:
            text = path.read_text(encoding="utf-8")
            want = write(text)
        except HowtoListError as e:
            print(e)
            return 1
        if want == text:
            continue
        rel = path.relative_to(ROOT)
        if args.check:
            print(f"Out of date: {rel}. Run: uv run python scripts/docs_indexes.py")
            stale = 1
            continue
        path.write_text(want, encoding="utf-8")
        print(f"Written: {rel}")
    return stale


if __name__ == "__main__":
    sys.exit(main())
