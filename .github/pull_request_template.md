<!-- claude-projects-attribution: {"github_login":"eronlloyd"} -->
Requested by Eron

<!-- Name the issues this works on: "for #41", or "closes #51" when it finishes one. Base: main,
or the milestone's release/x.y branch. "Depends on #N" first if it builds on another PR.
Claude: keep the two lines above as they are. Others: delete them. Never a claude.ai link. -->

## What changes


## Tests

<!-- See "Testing" in docs/contributing.md. Bug fix or rule: paste the failing line from the
run before the fix and the passing line after it. Catalog rows: name the ids this adds or
approves. Drawing: show the image. Refactor: "no test edits". -->

- Red (before):
- Green (after):

## Checklist

- [ ] Tests for the change, and `uv run pytest -q` passes
- [ ] `uv run ruff check .`, `uv run ruff format .` and `uv run python scripts/typecheck.py` are clean
- [ ] A fragment in `changelog.d/` (not an edit to `CHANGELOG.md`), or the `no changelog` label
- [ ] Docs updated, and every code example in them runs as written, with exact output
- [ ] Blog posts and how-to guides: each drawing follows its code block, written by `scripts/docs_outputs.py`
- [ ] Reference sheets and docs images regenerated if they changed (`refsheet_data.py`, `docs_images.py`)
- [ ] New reference data has a `source` on every row
- [ ] No private claude.ai links, session trailers, or signed or token URLs in the diff, commits or this description
- [ ] After merging: tick the boxes this completes in each issue it touches, and say what is still open
