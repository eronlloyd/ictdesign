"""Changelog fragments: one file per change in ``changelog.d/``, assembled at release.

    python scripts/changelog.py preview                 # the next version's section
    python scripts/changelog.py check                   # every fragment's name and text
    python scripts/changelog.py check --base origin/main  # and this branch adds one
    python scripts/changelog.py build 0.5.3             # write the section, delete fragments
    python scripts/changelog.py build 0.5.3 --date 2026-12-23

A pull request never edits ``CHANGELOG.md``: it adds ``changelog.d/<issue>-<slug>.<section>.md``
(``pr-<slug>`` when no issue fits), whose text is one changelog entry as it should read. Two
pull requests never write the same file, so they never conflict. The release pull request runs
``build``, which writes the version's heading and its sections above the last release and
deletes the fragments; fragments in a version folder (``changelog.d/0.6/``) wait for that
version. See ``changelog.d/README.md``."""

import argparse
import datetime
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
FRAGMENTS = ROOT / "changelog.d"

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
    section = f"## {version} ({date})\n\n{render(found)}"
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
    args = parser.parse_args(argv)

    if args.command == "preview":
        sys.stdout.write(render(fragments(version=args.version or "")))
    elif args.command == "check":
        errors = problems()
        if args.base:
            changed, added = added_since(args.base)
            if any(n.startswith("src/") for n in changed) and not added:
                errors.append("This branch changes src/ but adds no fragment to changelog.d/ "
                              "(or label the pull request 'no changelog').")  # fmt: skip
        for error in errors:
            print(error)
        return 1 if errors else 0
    else:
        found = fragments(version=args.version)
        CHANGELOG.write_text(build(args.version, args.date, CHANGELOG.read_text(), found))
        for fragment in found:
            fragment.path.unlink()
            folder = fragment.path.parent
            if folder != FRAGMENTS and not any(folder.iterdir()):
                folder.rmdir()
        print(f"Wrote {args.version} from {len(found)} fragments; deleted them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
