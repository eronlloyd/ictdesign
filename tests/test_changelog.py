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

- First.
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
        "## 0.1.0", "## 0.2.0 (2026-02-02)\n\n### Added\n- X (#7).\n\n## 0.1.0"
    )
    with pytest.raises(SystemExit, match="already has"):
        changelog.build("0.2.0", "2026-02-02", text, found)


def test_the_first_release_goes_at_the_end(tmp_path):
    found = changelog.fragments(write(tmp_path / "d", {"7-x.added.md": "X (#7).\n"}))
    first = CHANGELOG.partition("## 0.1.0")[0]
    assert changelog.build("0.1.0", "2026-01-01", first, found) == (
        first + "## 0.1.0 (2026-01-01)\n\n### Added\n- X (#7).\n"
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
