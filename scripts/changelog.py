"""Changelog fragments: one file per change in ``changelog.d/``, assembled at release.

    python scripts/changelog.py preview                 # the next version's section
    python scripts/changelog.py check                   # every fragment's name and text
    python scripts/changelog.py check --base origin/main  # and this branch adds one
    python scripts/changelog.py build 0.5.3             # write the section, delete fragments
    python scripts/changelog.py build 0.5.3 --date 2026-12-23
    python scripts/changelog.py pages               # write the release notes pages again

A pull request never edits ``CHANGELOG.md``: it adds ``changelog.d/<issue>-<slug>.<section>.md``
(``pr-<slug>`` when no issue fits), whose text is one changelog entry as it should read. Two
pull requests never write the same file, so they never conflict. The release pull request runs
``build``, which writes the version's heading and its sections above the last release and
deletes the fragments; fragments in a version folder (``changelog.d/0.6/``) wait for that
version. See ``changelog.d/README.md``.

The docs site shows each version's section on a page of its own, ``docs/releases/<version>.md``.
``build`` writes that page, its line in the list on ``docs/releases/index.md`` and its entry in
the navigation in ``zensical.toml``; ``check`` fails when they don't match the changelog. A page
includes its section by the ``--8<--`` markers around it, so the text is kept only once."""

import argparse
import datetime
import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
FRAGMENTS = ROOT / "changelog.d"
RELEASES = ROOT / "docs/releases"
CONFIG = ROOT / "zensical.toml"
LIST_MARKS = (
    "<!-- releases: start (written by scripts/changelog.py) -->",
    "<!-- releases: end -->",
)
NAV_MARKS = ("  # releases: start (written by scripts/changelog.py)", "  # releases: end")

#: Keep a Changelog's sections, in the order a release lists them. ``summary`` is the release's
#: opening paragraph, written by the release pull request; it is prose, not a bullet.
SECTIONS = ("summary", "added", "changed", "deprecated", "removed", "fixed", "security")
NAME_RE = re.compile(r"^(?P<ref>\d+|pr|release)-(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)"
                     r"\.(?P<section>[a-z]+)\.md$")  # fmt: skip
#: The only text allowed under ``## Unreleased`` once entries live in fragments.
UNRELEASED_NOTE = (  # compared with its spaces and line breaks collapsed
    "Entries for the next version are files in "
    "[`changelog.d/`](https://github.com/eronlloyd/ictdesign/tree/main/changelog.d), collected "
    "here at release. Work for a later milestone that is already in the package, such as the "
    "early IFC, PON and power work in 0.5.2, waits in that version's folder "
    "(`changelog.d/0.6/`) and is provisional until that version."
)
#: Files in ``changelog.d/`` that aren't fragments.
NOT_FRAGMENTS = {"README.md", ".gitkeep"}
VERSION_RE = re.compile(r"^## \d+\.\d+\.\d+ \(", re.M)
#: A released version's heading, and its section between the markers that its page includes.
RELEASED_RE = re.compile(
    r"^## (?P<version>\d+\.\d+\.\d+) \((?P<date>[\d-]+)\)\n\n"
    r"<!-- --8<-- \[start:(?P<name>[\w-]+)\] -->\n(?P<body>.*?)\n"
    r"<!-- --8<-- \[end:(?P=name)\] -->$",
    re.M | re.S,
)


#: A folder ``changelog.d/x.y/`` holds fragments that wait for version x.y, such as work for
#: a milestone that reached ``main`` early: a patch release before it leaves them alone.
FOLDER_RE = re.compile(r"^\d+\.\d+$")


@dataclass(frozen=True)
class Fragment:
    path: Path
    name: str
    ref: str
    slug: str
    section: str
    text: str

    @property
    def order(self) -> tuple:
        """Issues by number, then ``pr`` and ``release`` ones, each by slug."""
        number = int(self.ref) if self.ref.isdigit() else sys.maxsize
        return (number, self.ref, self.slug)

    def entry(self) -> str:
        """The fragment as it reads in the changelog: a bullet whose later lines are indented,
        or the paragraph itself for a ``summary``."""
        lines = self.text.strip().splitlines()
        if self.section == "summary":
            return "\n".join(lines)
        rest = [f"  {line}" if line.strip() else "" for line in lines[1:]]
        return "\n".join([f"- {lines[0]}", *rest])


def files(directory: Path) -> list[Path]:
    """The fragment files in ``directory`` and in its version folders."""
    found = []
    for path in sorted(directory.iterdir()) if directory.is_dir() else []:
        if path.is_dir() and FOLDER_RE.match(path.name):
            found += [p for p in sorted(path.iterdir()) if p.name not in NOT_FRAGMENTS]
        elif path.name not in NOT_FRAGMENTS:
            found.append(path)
    return found


def problems(directory: Path = FRAGMENTS) -> list[str]:
    """What is wrong with the fragments in ``directory``, one line each; empty when none."""
    found = []
    for path in files(directory):
        where = f"changelog.d/{path.relative_to(directory).as_posix()}"
        if path.is_dir():
            found.append(f"{where}: a folder in changelog.d/ is named for a version, such as 0.6")
            continue
        match = NAME_RE.match(path.name)
        if not match:
            found.append(f"{where}: name it <issue>-<slug>.<section>.md, such as "
                         "374-pon-classes.added.md")  # fmt: skip
            continue
        if match["section"] not in SECTIONS:
            found.append(f"{where}: section {match['section']!r} is not one of "
                         f"{', '.join(SECTIONS)}")  # fmt: skip
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            found.append(f"{where}: empty")
        elif text.lstrip().startswith(("- ", "* ", "#")):
            found.append(f"{where}: write the entry's text alone, without a bullet or heading")
    return found


def fragments(directory: Path = FRAGMENTS, version: str | None = None) -> list[Fragment]:
    """The fragments for the next release, in the order the changelog lists them: those at
    the top of ``directory``, and those in its folder for ``version``'s x.y (``0.6`` for
    0.6.0), if it has one. ``version=None`` takes every folder."""
    errors = problems(directory)
    if errors:
        raise SystemExit("\n".join(errors))
    wanted = None if version is None else ".".join(version.removeprefix("v").split(".")[:2])
    found = []
    for path in files(directory):
        folder = path.parent.name if path.parent != directory else None
        if folder is not None and wanted is not None and folder != wanted:
            continue
        match = NAME_RE.match(path.name)
        found.append(Fragment(path, path.name, match["ref"], match["slug"], match["section"],
                              path.read_text(encoding="utf-8")))  # fmt: skip
    return sorted(found, key=lambda f: (SECTIONS.index(f.section), f.order))


def render(found: list[Fragment]) -> str:
    """The body of a version's section: the summary, then ``### Added`` and the rest."""
    parts = []
    for section in SECTIONS:
        entries = [f.entry() for f in found if f.section == section]
        if not entries:
            continue
        if section == "summary":
            parts.append("\n\n".join(entries))
        else:
            parts.append(f"### {section.capitalize()}\n" + "\n".join(entries))
    return "\n\n".join(parts) + "\n"


def section_name(version: str) -> str:
    """The name of a version's section in its markers: ``v0-6-0`` for 0.6.0."""
    return "v" + version.replace(".", "-")


def opening(body: str) -> str:
    """The first sentence of a section's summary, on one line; empty when the section starts
    with a heading."""
    first = body.strip().split("\n\n", 1)[0]
    if first.startswith("#"):
        return ""
    return re.split(r"(?<=\.) (?=[A-Z])", " ".join(first.split()), maxsplit=1)[0]


def between(text: str, marks: tuple[str, str], inside: str) -> str:
    """``text`` with ``inside`` written between the two marker lines."""
    start, end = marks
    if text.count(start) != 1 or text.count(end) != 1:
        raise SystemExit(f"Expected one {start.strip()!r} and one {end.strip()!r}.")
    head, _, rest = text.partition(start)
    return f"{head}{start}\n{inside}{end}{rest.partition(end)[2]}"


def release_pages(changelog: str, index: str, config: str) -> dict[Path, str]:
    """The release notes as the docs show them, from the changelog's text: a page for each
    version, and the index page and the site's configuration with their lists written again."""
    released = list(RELEASED_RE.finditer(changelog))
    if len(released) != len(VERSION_RE.findall(changelog)):
        raise SystemExit("A version in CHANGELOG.md lacks the --8<-- markers around its section.")
    out, lines, nav = {}, [], []
    for m in released:
        version, date = m["version"], m["date"]
        out[RELEASES / f"{version}.md"] = (
            "---\n"
            f'description: "What changed in ictdesign {version}, released {date}."\n'
            "---\n\n"
            "<!-- Written by scripts/changelog.py from CHANGELOG.md: don't edit this page. -->\n\n"
            f"# Release notes: {version}\n\n"
            f"## Released {date}\n\n"
            f'--8<-- "CHANGELOG.md:{m["name"]}"\n'
        )
        about = opening(m["body"])
        lines += textwrap.wrap(
            f"- [{version}]({version}.md) ({date})" + (f": {about}" if about else ""),
            100, subsequent_indent="  ", break_long_words=False, break_on_hyphens=False,
        )  # fmt: skip
        nav.append(f'    {{ "{version}" = "releases/{version}.md" }},')
    out[RELEASES / "index.md"] = between(index, LIST_MARKS, "\n".join(lines) + "\n")
    out[CONFIG] = between(config, NAV_MARKS, "\n".join(nav) + "\n")
    return out


def expected_pages() -> dict[Path, str]:
    """``release_pages`` for the repository's own files."""
    index = RELEASES / "index.md"
    return release_pages(*(p.read_text(encoding="utf-8") for p in (CHANGELOG, index, CONFIG)))


def write_pages() -> None:
    for path, text in expected_pages().items():
        path.write_text(text, encoding="utf-8")


def stale_pages() -> list[str]:
    """The release notes pages and lists that don't match the changelog, one line each."""
    return [
        f"{path.relative_to(ROOT)} is out of date: run `python scripts/changelog.py pages`."
        for path, text in expected_pages().items()
        if not path.is_file() or path.read_text(encoding="utf-8") != text
    ]


def build(version: str, date: str, text: str, found: list[Fragment]) -> str:
    """``text`` (the changelog) with the section for ``version`` written above the last
    release. Refuses when there are no fragments, when the version is already there, or when
    entries still sit under ``## Unreleased``."""
    version = version.removeprefix("v")
    if not found:
        raise SystemExit("changelog.d/ has no fragments: nothing to release.")
    if re.search(rf"^## {re.escape(version)} \(", text, re.M):
        raise SystemExit(f"CHANGELOG.md already has a section for {version}.")
    last = VERSION_RE.search(text)
    at = last.start() if last else len(text)  # the first release goes at the end
    head = text[:at]
    unreleased = " ".join(head.partition("## Unreleased")[2].split())
    unreleased = unreleased.replace(" ".join(UNRELEASED_NOTE.split()), "").strip()
    if unreleased:
        raise SystemExit("Entries sit under ## Unreleased in CHANGELOG.md: move each into a "
                         "fragment in changelog.d/ first.")  # fmt: skip
    name = section_name(version)
    section = (
        f"## {version} ({date})\n\n<!-- --8<-- [start:{name}] -->\n{render(found)}"
        f"<!-- --8<-- [end:{name}] -->\n"
    )
    head = head.rstrip("\n") + "\n\n"
    return head + section + ("\n" + text[at:] if last else "")


def added_since(base: str) -> tuple[list[str], list[str]]:
    """The files this branch changes since ``base``, and the fragments it adds."""

    def names(*args: str) -> list[str]:
        out = subprocess.run(["git", "diff", "--name-only", *args, f"{base}...HEAD"], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout  # fmt: skip
        return out.split()

    added = [n for n in names("--diff-filter=A") if n.startswith("changelog.d/")]
    return names(), [n for n in added if Path(n).name not in NOT_FRAGMENTS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview", help="print the next version's section")
    preview.add_argument("version", nargs="?", help="only the folders for this version")
    check = commands.add_parser("check", help="check every fragment")
    check.add_argument("--base", help="also require a fragment for a change to src/")
    release = commands.add_parser("build", help="write a version's section")
    release.add_argument("version")
    release.add_argument("--date", default=datetime.date.today().isoformat())
    commands.add_parser("pages", help="write the release notes pages of the docs")
    args = parser.parse_args(argv)

    if args.command == "preview":
        sys.stdout.write(render(fragments(version=args.version or "")))
    elif args.command == "check":
        errors = problems() + stale_pages()
        if args.base:
            changed, added = added_since(args.base)
            if any(n.startswith("src/") for n in changed) and not added:
                errors.append("This branch changes src/ but adds no fragment to changelog.d/ "
                              "(or label the pull request 'no changelog').")  # fmt: skip
        for error in errors:
            print(error)
        return 1 if errors else 0
    elif args.command == "pages":
        write_pages()
    else:
        found = fragments(version=args.version)
        CHANGELOG.write_text(build(args.version, args.date, CHANGELOG.read_text(), found))
        for fragment in found:
            fragment.path.unlink()
            folder = fragment.path.parent
            if folder != FRAGMENTS and not any(folder.iterdir()):
                folder.rmdir()
        write_pages()
        print(f"Wrote {args.version} from {len(found)} fragments; deleted them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
