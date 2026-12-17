"""Check a pull request against the project's rules for titles, milestones and issue links.

    python scripts/pr_rules.py --event "$GITHUB_EVENT_PATH"   # in the PR rules workflow

The rules (docs/contributing.md, "Issues and pull requests" and "Parallel work"):

- **Title:** no issue number (``#504``), because it reads as the pull request's own number.
- **Issue:** the description names the issue it works on: ``Closes #504``, ``Tracks #504`` or
  ``for #504``. The ``no issue`` label skips this, for branch syncs and housekeeping.
- **Milestone:** the pull request has one, and it is the milestone of every issue in this
  repository that the description names and that has a milestone.
- **Shared files:** a pull request that edits a file in ``scripts/shared_files.txt`` carries the
  ``shared-file`` label, so the files many pull requests touch are edited by one at a time. This
  one is a warning, not a failure.

Pull requests from bots (Dependabot) are skipped. Needs ``GITHUB_TOKEN`` for the milestones of
linked issues and the list of changed files; without it those two checks are skipped. Exits 1
when a rule fails."""

import argparse
import fnmatch
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED_FILES = ROOT / "scripts" / "shared_files.txt"

TITLE_ISSUE_RE = re.compile(r"(?<![\w&])#\d+\b")
ISSUE_REF_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|tracks|for|part of)\s+"
    r"(?:(?P<repo>[\w.-]+/[\w.-]+))?#(?P<number>\d+)\b",
    re.I,
)


def title_problems(title: str) -> list[str]:
    """Problems with a pull request's title."""
    if TITLE_ISSUE_RE.search(title):
        return [
            "The title carries an issue number; it reads as the pull request's own number. "
            'Put it in the description instead ("Closes #N" or "Tracks #N").'
        ]
    return []


def linked_issues(body: str, repository: str) -> list[int]:
    """Numbers of the issues in ``repository`` that the description says it works on.

    HTML comments are left out, so the template's own example ("for #41") doesn't count."""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    found = []
    for m in ISSUE_REF_RE.finditer(text):
        repo = m.group("repo")
        if repo is None or repo.lower() == repository.lower():
            number = int(m.group("number"))
            if number not in found:
                found.append(number)
    return found


def mentions_an_issue(body: str) -> bool:
    """Whether the description names any issue it works on, in any repository."""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    return ISSUE_REF_RE.search(text) is not None


def milestone_problems(milestone: str | None, issue_milestones: dict[int, str | None]) -> list[str]:
    """Problems with the pull request's milestone, given its linked issues' milestones."""
    if not milestone:
        return ["The pull request has no milestone: set the milestone of the issue it works on."]
    return [
        f"The milestone is {milestone!r} but #{number} is in {theirs!r}: they must match."
        for number, theirs in issue_milestones.items()
        if theirs and theirs != milestone
    ]


def shared_patterns(text: str) -> list[str]:
    """The glob patterns in a shared files list: one a line, ``#`` starts a comment."""
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [line for line in lines if line]


def shared_files_touched(files: list[str], patterns: list[str]) -> list[str]:
    """The changed files that match a shared file pattern."""
    return [f for f in files if any(fnmatch.fnmatchcase(f, p) for p in patterns)]


def check(
    pr: dict,
    repository: str,
    issue_milestones: dict[int, str | None] | None = None,
    files: list[str] | None = None,
    patterns: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` for a pull request as the GitHub event gives it."""
    if pr.get("user", {}).get("type") == "Bot":
        return [], []
    labels = {label["name"] for label in pr.get("labels", [])}
    errors = title_problems(pr.get("title", ""))
    body = pr.get("body") or ""
    if "no issue" not in labels and not mentions_an_issue(body):
        errors.append(
            'The description names no issue: add "Closes #N", "Tracks #N" or "for #N", '
            "or the `no issue` label for a branch sync or housekeeping."
        )
    milestone = (pr.get("milestone") or {}).get("title")
    errors += milestone_problems(milestone, issue_milestones or {})
    warnings = []
    touched = shared_files_touched(files or [], patterns or [])
    if touched and "shared-file" not in labels:
        warnings.append(
            "Edits shared files without the `shared-file` label (one such pull request open at "
            "a time): " + ", ".join(touched)
        )
    return errors, warnings


def api(url: str, token: str):
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", type=Path, required=True, help="the pull_request event JSON")
    args = parser.parse_args(argv)
    event = json.loads(args.event.read_text(encoding="utf-8"))
    pr = event["pull_request"]
    repository = event["repository"]["full_name"]
    token = os.environ.get("GITHUB_TOKEN", "")
    api_root = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    issue_milestones: dict[int, str | None] = {}
    files: list[str] = []
    if token:
        for number in linked_issues(pr.get("body") or "", repository):
            issue = api(f"{api_root}/repos/{repository}/issues/{number}", token)
            if "pull_request" not in issue:
                issue_milestones[number] = (issue.get("milestone") or {}).get("title")
        page = 1
        while True:
            batch = api(
                f"{api_root}/repos/{repository}/pulls/{pr['number']}/files?per_page=100&page={page}",
                token,
            )
            files += [f["filename"] for f in batch]
            if len(batch) < 100:
                break
            page += 1
    patterns = []
    if SHARED_FILES.exists():
        patterns = shared_patterns(SHARED_FILES.read_text(encoding="utf-8"))
    errors, warnings = check(pr, repository, issue_milestones, files, patterns)
    for line in warnings:
        print(f"::warning::{line}")
    for line in errors:
        print(f"::error::{line}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
