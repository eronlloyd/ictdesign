<!-- claude-projects-attribution: {"github_login":"eronlloyd"} -->
<!--
Maintainer's agents: keep the line above, and put "Requested by <name>" on the first line of
the description. Everyone else: you can leave this comment as it is; it isn't shown.

Title: say what changes, with no issue number (it reads as this pull request's number).
Name the issues below: "Closes #51" when this finishes one, "Tracks #41" or "For #41" when it
is a step. "Depends on #N" first if it builds on another pull request. Never a claude.ai link.
-->

**Base branch:** `main` / `release/x.y` (the one the issue's umbrella names)
**Milestone:** the milestone of the issue this closes or tracks
**Issues:** Closes #

## What changes


## Tests

<!-- See "Testing" in docs/contributing.md. Bug fix or rule: paste the failing line from the
run before the fix and the passing line after it. Catalog rows: name the ids this adds or
approves. Drawing: show the image. Refactor: "no test edits". -->

- Red (before):
- Green (after):

## AI tools used

<!-- None, or which tools helped and with what. You are the author: you've read every line
and can explain it. -->

## Checklist

- [ ] Every commit is signed off (`git commit -s`), under the [DCO](https://developercertificate.org/)
- [ ] Tests for the change, and `uv run pytest -q` passes
- [ ] `uv run ruff check .`, `uv run ruff format .` and `uv run python scripts/typecheck.py` are clean
- [ ] A fragment in `changelog.d/` (not an edit to `CHANGELOG.md`), or the `no changelog` label
- [ ] Docs updated, and every code example in them runs as written, with exact output
- [ ] Blog posts and how-to guides: each drawing follows its code block, written by `scripts/docs_outputs.py`
- [ ] Reference sheets and docs images regenerated if they changed (`refsheet_data.py`, `docs_images.py`)
- [ ] New reference data has a `source` on every row, cites the document and clause, and quotes no standard's text
- [ ] No private claude.ai links, session trailers, or signed or token URLs in the diff, commits or this description
- [ ] After merging (maintainers): tick the boxes this completes in each issue it touches, and say what is still open
