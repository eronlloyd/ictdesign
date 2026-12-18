import ast
import importlib
import json
import re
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


# --- glossary ----------------------------------------------------------------------------------

BASELINE = ROOT / "tests" / "vocabulary_baseline.txt"
# Files that state the rule itself, and binaries and published posts, which the rule doesn't read.
NOT_READ = {"src/ictdesign/data/glossary.toml", "docs/topics/conventions.md",
            "tests/vocabulary_baseline.txt", "tests/test_conventions.py"}  # fmt: skip
TEXT = (".py", ".md", ".toml", ".txt")


def _misused() -> dict[str, int]:
    """Each tracked text file of the library, its docs, tests and scripts, with how many times
    it uses a glossary term in a wording the glossary says to avoid."""
    from ictdesign.conventions import glossary

    rx = [re.compile(p, re.IGNORECASE) for t in glossary() for p in t.avoid]
    files = subprocess.run(["git", "ls-files", "src", "docs", "tests", "scripts"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    out = {}
    for f in files:
        if f in NOT_READ or not f.endswith(TEXT) or f.startswith("docs/blog/"):
            continue
        text = (ROOT / f).read_text(encoding="utf-8")
        n = sum(len(r.findall(text)) for r in rx)
        if n:
            out[f] = n
    return out


def test_every_term_says_what_it_means_and_its_avoid_patterns_compile():
    from ictdesign.conventions import glossary

    for t in glossary():
        assert t.means and t.basis in ("standard", "convention"), t.slug
        for p in t.avoid:
            re.compile(p)


def test_no_new_misused_terms():
    """A file may use an avoided wording no more often than the baseline says; the baseline
    lists the uses that predate the rule and only shrinks."""
    allowed = {}
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            path, n = line.rsplit(" ", 1)
            allowed[path] = int(n)
    found = _misused()
    over = {f: n for f, n in found.items() if n > allowed.get(f, 0)}
    assert not over, (f"Avoided wordings from data/glossary.toml (say \"level\" for stacked tray; "
                      f"\"tier\" is a switch tier): {over}")  # fmt: skip
    stale = {f: (allowed[f], found.get(f, 0)) for f in allowed if found.get(f, 0) < allowed[f]}
    assert not stale, f"Fewer uses than tests/vocabulary_baseline.txt allows; lower it: {stale}"
