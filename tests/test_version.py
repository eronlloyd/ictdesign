import tomllib
from pathlib import Path

import ictdesign


def test_version_matches_pyproject():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    with pyproject.open("rb") as f:
        assert ictdesign.__version__ == tomllib.load(f)["project"]["version"]


def test_release_date_is_the_changelog_date_of_the_version():
    changelog = (Path(__file__).parents[1] / "CHANGELOG.md").read_text()
    assert f"## {ictdesign.__version__} ({ictdesign.__release_date__})" in changelog
