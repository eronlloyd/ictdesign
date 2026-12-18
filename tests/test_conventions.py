import ast
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ictdesign import api, data
from ictdesign.conventions import (
    AREAS,
    ConventionError,
    Override,
    Profile,
    apply,
    convention,
    conventions,
    profile,
    profiles,
    rules,
)
from ictdesign.problems import Problem

ROOT = Path(__file__).resolve().parent.parent
ALL = conventions()


def _tests_in(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}


@pytest.mark.parametrize("c", ALL, ids=lambda c: c.slug)
def test_every_convention_is_enforced_by_something_that_exists(c):
    assert c.enforced_by, f"{c.slug} names nothing that enforces it"
    for path in c.checks():
        module, _, name = path.rpartition(".")
        assert hasattr(importlib.import_module(module), name), path
    for test in c.tests():
        file, _, name = test.partition("::")
        assert (ROOT / file).exists(), test
        assert name in _tests_in(ROOT / file), test


@pytest.mark.parametrize("c", ALL, ids=lambda c: c.slug)
def test_every_convention_names_real_data_and_a_dated_source(c):
    assert c.area in AREAS
    for name in c.data:
        assert data.load(name), name
    assert len(c.captured) == 10 and c.captured.startswith("20")
    if c.basis == "convention":
        assert "convention" in c.source  # a practice says so; it is never passed off as a standard


def test_a_problem_kind_belongs_to_one_convention():
    kinds = [k for c in ALL for k in c.kinds]
    assert len(kinds) == len(set(kinds))


def test_profiles_name_known_levels_and_conventions():
    for p in profiles():
        assert p.conventions in ("", "error", "warning", "off")
        for slug, level in p.levels:
            convention(slug)
            assert level in ("error", "warning", "off")


def _found():
    return [
        Problem("waterfall-front", "R1's lip is 60 mm off the face.", ("R1",), "warning"),
        Problem("fitting-overlap", "T2 is too short.", ("T2",), "warning"),
        Problem("fitting-overlap", "T3 is too short.", ("T3",), "warning"),
        Problem("overlap", "Two devices share U10.", (0, 1), "error"),
    ]


def test_default_profile_keeps_each_checks_own_level_and_names_the_convention():
    r = apply(_found())
    assert [p.severity for p in r.problems] == ["warning", "warning", "warning", "error"]
    assert "convention waterfall-front" in r.problems[0].source
    assert r.problems[3].source == ""  # a problem of no convention passes as it is


def test_strict_makes_conventions_errors_and_standards_only_turns_them_off():
    assert [p.severity for p in apply(_found(), profile="strict").problems][:3] == ["error"] * 3
    r = apply(_found(), profile="standards-only")
    assert [p.kind for p in r.problems] == ["overlap"]
    assert r.off == ("waterfall-front", "swept-fittings")


def test_a_profile_can_set_one_rule():
    one = Profile("hall", "One rule", levels=(("swept-fittings", "error"),))
    assert [p.severity for p in apply(_found(), profile=one).problems] == [
        "warning", "error", "error", "error"]  # fmt: skip


def test_an_override_waives_only_what_it_covers_and_keeps_its_reason():
    o = Override("swept-fittings", "Existing tray, kept as built.", ("T2",))
    r = apply(_found(), overrides=[o])
    assert [p.refs for p in r.problems] == [("R1",), ("T3",), (0, 1)]
    assert r.report()[-1] == "waived: swept-fittings waived for T2: Existing tray, kept as built."
    whole = apply(_found(), overrides=[Override("swept-fittings", "Kept as built.")])
    assert len(whole.waived) == 2


def test_an_override_needs_a_reason_and_a_known_convention():
    with pytest.raises(ConventionError, match="needs a reason"):
        Override("swept-fittings", "  ")
    with pytest.raises(ConventionError, match="Unknown convention"):
        Override("no-such-rule", "Because.")


def test_a_convention_for_other_designs_is_left_out():
    r = apply(_found(), context="outside-plant")
    assert "waterfall-front" in r.off
    assert [p.kind for p in r.problems] == ["fitting-overlap", "fitting-overlap", "overlap"]


def test_unknown_names_are_refused():
    with pytest.raises(ConventionError):
        profile("lenient")
    with pytest.raises(ConventionError):
        conventions("plumbing")
    with pytest.raises(ConventionError):
        apply([], profile="lenient")


def test_rules_are_plain_json_and_reach_the_api():
    assert json.loads(json.dumps(rules())) == rules()
    assert api.rules("conventions") == rules()
    slugs = [c["slug"] for area in rules()["conventions"].values() for c in area]
    assert sorted(slugs) == sorted(c.slug for c in ALL)


def test_the_conventions_page_is_up_to_date():
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "docs_conventions.py"),
                           "--check"], capture_output=True, text=True)  # fmt: skip
    assert done.returncode == 0, done.stdout
