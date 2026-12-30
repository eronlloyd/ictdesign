"""The stable modules keep their names, and every public name has a level."""

import importlib.util
import pkgutil
import re
from pathlib import Path

import pytest

import ictdesign
from ictdesign import stability, units
from ictdesign.stability import StabilityError, is_public, level, stable_modules

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("stable_api", HERE.parent / "scripts/stable_api.py")
stable_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stable_api)


def test_nothing_goes_from_a_stable_module():
    was = set((HERE / "stable_api.txt").read_text(encoding="utf-8").splitlines())
    now = set(stable_api.lines())
    gone = sorted(was - now)
    assert not gone, (
        "These names of stable modules went, or are called differently. Keep the old name or "
        "argument working for a release, with a warning (ictdesign._compat), then run "
        "scripts/stable_api.py:\n" + "\n".join(gone[:40])
    )
    new = sorted(now - was)
    assert not new, "Run scripts/stable_api.py to add these:\n" + "\n".join(new[:40])


def test_stable_modules_exist():
    found = {m.name for m in pkgutil.walk_packages(ictdesign.__path__, "ictdesign.")}
    assert set(stable_modules()) <= found
    assert not [m for m in stable_modules() if re.search(r"\._", m)]


def test_level_of_each_kind_of_thing():
    from ictdesign.planning.floor import search
    from ictdesign.spaces.floor import Layout

    assert level(units) == level(units.mm_to_in) == level("ictdesign.units.mm_to_in") == "stable"
    assert (
        level(Layout) == level(Layout.place) == level("ictdesign.spaces.floor.Layout") == "stable"
    )
    assert level(search) == level("ictdesign.planning.floor.search") == "provisional"


@pytest.mark.parametrize(
    "name",
    ["ictdesign.nothing", "ictdesign.units.nothing", "ictdesign._compat", "json", "",
     "ictdesign.units._INCH", "ictdesign.units.Decimal"],
)  # fmt: skip
def test_what_has_no_level(name):
    with pytest.raises(StabilityError):
        level(name)


def test_an_imported_name_is_not_public():
    assert not is_public(stability, "ICTDesignError")
    assert not is_public(stability, "_STABLE")
    assert is_public(stability, "level")
