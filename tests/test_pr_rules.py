"""The pull request rules check (``scripts/pr_rules.py``)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pr_rules", ROOT / "scripts/pr_rules.py")
pr_rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_rules)

REPO = "eronlloyd/ictdesign"


def pr(title="Add the PON planner", body="Closes #374", milestone="0.6", labels=(), user="User"):
    return {
        "title": title,
        "body": body,
        "milestone": {"title": milestone} if milestone else None,
        "labels": [{"name": name} for name in labels],
        "user": {"type": user},
    }


def test_a_good_pull_request_passes():
    assert pr_rules.check(pr(), REPO, {374: "0.6"}) == ([], [])


def test_an_issue_number_in_the_title_fails():
    errors, _ = pr_rules.check(pr(title="Add the PON planner (#374)"), REPO)
    assert len(errors) == 1 and "title" in errors[0]
    # An HTML entity or a word with # in it is not an issue number.
    assert pr_rules.title_problems("Use C# style &#39;quotes&#39;") == []


def test_the_description_must_name_an_issue_unless_labeled():
    assert pr_rules.check(pr(body="Tidy up."), REPO)[0]
    assert pr_rules.check(pr(body="Tidy up.", labels=["no issue"]), REPO) == ([], [])
    # The template's example inside its HTML comment doesn't count.
    assert pr_rules.check(pr(body='<!-- "for #41", or "closes #51" -->\nTidy up.'), REPO)[0]


def test_issue_links_in_this_repository_are_found():
    body = "Closes #12, tracks #380 and for eronlloyd/ictdesigntools#77.\nPart of #12."
    assert pr_rules.linked_issues(body, REPO) == [12, 380]
    assert pr_rules.linked_issues("Fixes eronlloyd/ictdesign#5", REPO) == [5]


def test_the_milestone_must_be_set_and_match_the_issue():
    assert pr_rules.check(pr(milestone=None), REPO)[0]
    errors, _ = pr_rules.check(pr(milestone="0.7"), REPO, {374: "0.6"})
    assert errors == ["The milestone is '0.7' but #374 is in '0.6': they must match."]
    # An issue with no milestone doesn't constrain the pull request.
    assert pr_rules.check(pr(), REPO, {374: None}) == ([], [])


def test_shared_files_without_the_label_warn():
    patterns = pr_rules.shared_patterns("# comment\nzensical.toml\ntests/contracts/*.json  # x\n")
    assert patterns == ["zensical.toml", "tests/contracts/*.json"]
    files = ["zensical.toml", "src/ictdesign/pon/plan.py", "tests/contracts/routing.json"]
    errors, warnings = pr_rules.check(pr(), REPO, {}, files, patterns)
    assert errors == [] and "zensical.toml, tests/contracts/routing.json" in warnings[0]
    assert pr_rules.check(pr(labels=["shared-file"]), REPO, {}, files, patterns) == ([], [])


def test_bots_are_skipped():
    assert pr_rules.check(pr(title="Bump uv (#1)", body="", milestone=None, user="Bot"), REPO) == (
        [],
        [],
    )


def test_the_shared_files_list_names_files_that_exist():
    patterns = pr_rules.shared_patterns((ROOT / "scripts/shared_files.txt").read_text())
    for pattern in patterns:
        assert list(ROOT.glob(pattern.replace("**", "*"))), pattern
