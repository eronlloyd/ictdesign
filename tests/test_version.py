import tomllib
from pathlib import Path

import ictdesign


def test_version_matches_pyproject():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    with pyproject.open("rb") as f:
        assert ictdesign.__version__ == tomllib.load(f)["project"]["version"]
