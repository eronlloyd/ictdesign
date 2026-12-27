"""Changelog fragments (``scripts/changelog.py``): their names, their order, and the section a
release writes from them."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("changelog", ROOT / "scripts/changelog.py")
changelog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(changelog)

CHANGELOG = f"""# Changelog

## Unreleased

{changelog.UNRELEASED_NOTE}

## 0.1.0 (2026-01-01)

<!-- --8<-- [start:v0-1-0] -->
The first [release](https://example.com/). It has more.

### Added
- First.
<!-- --8<-- [end:v0-1-0] -->
"""


def write(directory: Path, files: dict[str, str]) -> Path:
    directory.mkdir()
    for name, text in files.items():
        (directory / name).write_text(text)
    return directory


def test_the_repository_fragments_are_valid():
    assert changelog.problems() == []


def test_fragments_sort_by_section_then_issue(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {
        "README.md": "not a fragment",
        "pr-tidy.fixed.md": "Tidied.\n",
        "12-b.added.md": "Twelve.\n",
        "3-a.added.md": "Three, wrapped\nover two lines.\n",
        "release-0-2-0.summary.md": "A small release.\n",
    }))  # fmt: skip
    assert [f.name for f in found] == [
        "release-0-2-0.summary.md",
        "3-a.added.md",
        "12-b.added.md",
        "pr-tidy.fixed.md",
    ]
    assert changelog.render(found) == (
        "A small release.\n\n"
        "### Added\n- Three, wrapped\n  over two lines.\n- Twelve.\n\n"
        "### Fixed\n- Tidied.\n"
    )


def test_build_writes_the_version_above_the_last_release(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {"7-x.added.md": "X (#7).\n"}))
    text = changelog.build("v0.2.0", "2026-02-02", CHANGELOG, found)
    assert text == CHANGELOG.replace(
        "## 0.1.0",
        "## 0.2.0 (2026-02-02)\n\n<!-- --8<-- [start:v0-2-0] -->\n### Added\n- X (#7).\n"
        "<!-- --8<-- [end:v0-2-0] -->\n\n## 0.1.0",
    )
    with pytest.raises(SystemExit, match="already has"):
        changelog.build("0.2.0", "2026-02-02", text, found)


def test_the_first_release_goes_at_the_end(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {"7-x.added.md": "X (#7).\n"}))
    first = CHANGELOG.partition("## 0.1.0")[0]
    assert changelog.build("0.1.0", "2026-01-01", first, found) == (
        first + "## 0.1.0 (2026-01-01)\n\n<!-- --8<-- [start:v0-1-0] -->\n### Added\n- X (#7).\n"
        "<!-- --8<-- [end:v0-1-0] -->\n"
    )


def test_build_refuses_entries_left_under_unreleased(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {"7-x.added.md": "X.\n"}))
    stale = CHANGELOG.replace("## 0.1.0", "### Added\n- Old line.\n\n## 0.1.0")
    with pytest.raises(SystemExit, match="Unreleased"):
        changelog.build("0.2.0", "2026-02-02", stale, found)
    with pytest.raises(SystemExit, match="no fragments"):
        changelog.build("0.2.0", "2026-02-02", CHANGELOG, [])


@pytest.mark.parametrize(
    ("name", "text", "problem"),
    [
        ("pon-classes.added.md", "X.", "name it"),
        ("374-PON.added.md", "X.", "name it"),
        ("374-pon.new.md", "X.", "not one of"),
        ("374-pon.added.md", "  \n", "empty"),
        ("374-pon.added.md", "- X.", "without a bullet"),
    ],
)
def test_bad_fragments_are_reported(tmp_path, name, text, problem):
    found = changelog.problems(write(tmp_path / "d", {name: text}))
    assert len(found) == 1 and problem in found[0]
    with pytest.raises(SystemExit):
        changelog.fragments(tmp_path / "d")


def test_a_version_folder_waits_for_its_version(tmp_path):
    directory = write(tmp_path / "d", {"7-now.added.md": "Now.\n"})
    write(directory / "0.6", {"README.md": "not a fragment", "8-later.added.md": "Later.\n"})
    assert [f.name for f in changelog.fragments(directory, "0.5.3")] == ["7-now.added.md"]
    assert [f.name for f in changelog.fragments(directory, "v0.6.0")] == [
        "7-now.added.md",
        "8-later.added.md",
    ]
    assert len(changelog.fragments(directory)) == 2


def test_a_folder_not_named_for_a_version_is_reported(tmp_path):
    directory = write(tmp_path / "d", {})
    write(directory / "later", {"8-x.added.md": "X.\n"})
    assert "named for a version" in changelog.problems(directory)[0]


def test_the_release_pages_match_the_changelog():
    assert changelog.stale_pages() == []


def test_no_changelog_link_goes_to_the_retired_docs_address():
    assert "](https://docs.ictdesign.tools" not in (ROOT / "CHANGELOG.md").read_text("utf-8")


def test_each_version_gets_a_page_a_line_and_a_menu_entry(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {"7-x.added.md": "X (#7).\n"}))
    text = changelog.build("0.2.0", "2026-02-02", CHANGELOG, found)
    index, config = ("\n".join(["Top", *marks, "End", ""]) for marks in
                     (changelog.LIST_MARKS, changelog.NAV_MARKS))  # fmt: skip
    pages = changelog.release_pages(text, index, config)
    page = pages[changelog.RELEASES / "0.2.0.md"]
    assert "# Release notes: 0.2.0\n" in page
    assert page.endswith('--8<-- "CHANGELOG.md:v0-2-0"\n')
    listed = pages[changelog.RELEASES / "index.md"].splitlines()
    assert listed[2:4] == [
        "- [0.2.0](0.2.0.md) (2026-02-02)",
        "- [0.1.0](0.1.0.md) (2026-01-01): The first [release](https://example.com/).",
    ]
    assert '{ "0.2.0" = "releases/0.2.0.md" },\n    { "0.1.0"' in pages[changelog.CONFIG]
    # Writing the lists again changes nothing.
    assert changelog.release_pages(
        text, pages[changelog.RELEASES / "index.md"], pages[changelog.CONFIG]
    ) == pages  # fmt: skip


def test_a_version_without_markers_is_refused():
    with pytest.raises(SystemExit, match="markers"):
        changelog.release_pages(CHANGELOG.replace("[end:v0-1-0]", "[end]"), "", "")


def test_the_github_release_notes_leave_the_markers_out():
    spec = importlib.util.spec_from_file_location("notes", ROOT / "scripts/release_notes.py")
    notes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notes)
    body = notes.notes("0.1.0", CHANGELOG)
    assert body.startswith("The first [release]") and body.endswith("- First.\n")
