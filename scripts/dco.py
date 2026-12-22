"""Check that commits carry a Developer Certificate of Origin sign-off.

    python scripts/dco.py --commits main..HEAD

Every commit other than a merge needs a ``Signed-off-by: Name <email>`` line naming its
author's email, as ``git commit -s`` writes it (docs/contributing.md, *Contributor terms*).
The Hygiene workflow runs this on pull requests from forks. Exits 1 when a commit lacks it."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIGNOFF_RE = re.compile(r"^Signed-off-by:\s*.+?<([^<>\s]+)>\s*$", re.M | re.I)


def signed_off(message: str, author_email: str) -> bool:
    """Whether ``message`` has a sign-off line with ``author_email``."""
    emails = {m.group(1).lower() for m in SIGNOFF_RE.finditer(message)}
    return author_email.lower() in emails


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--commits", required=True, help="check the commits in this range")
    args = parser.parse_args(argv)
    missing = []
    for sha in git("rev-list", "--no-merges", args.commits).split():
        email = git("log", "-1", "--format=%ae", sha).strip()
        if not signed_off(git("log", "-1", "--format=%B", sha), email):
            subject = git("log", "-1", "--format=%s", sha).strip()
            missing.append(f"commit {sha[:9]} ({email}): {subject}")
    for line in missing:
        print(f"no Signed-off-by for the author: {line}")
    if missing:
        print("Sign off with `git commit --amend -s` or `git rebase --signoff <base>`.")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
