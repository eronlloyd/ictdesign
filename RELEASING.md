# Releasing

Releases go to [PyPI](https://pypi.org/project/ictdesign/) through GitHub Actions with
[trusted publishing](https://docs.pypi.org/trusted-publishers/): GitHub proves to PyPI which
workflow is running, so no PyPI token is ever created or stored.

## One-time setup (maintainer)

1. **PyPI account:** sign in at pypi.org with two-factor authentication on.
2. **Pending publisher:** PyPI → *Your account* → *Publishing* → *Add a new pending publisher*
   (GitHub tab):
   - PyPI project name: `ictdesign`
   - Owner: `eronlloyd` · Repository: `ictdesign`
   - Workflow name: `release.yml` · Environment name: `pypi`

   A pending publisher doesn't reserve the name: someone else can still register it until the
   first upload creates the project.
3. **GitHub environment:** repository *Settings* → *Environments* → *New environment* `pypi`:
   - *Required reviewers*: yourself, so every publish waits for your approval.
   - *Deployment branches and tags*: *Selected*, add the tag rule `v*`.
4. **Tag protection:** *Settings* → *Rules* → *Rulesets* → new tag ruleset for `v*` that
   restricts creation, update and deletion to you.

## Each release

A release is one pull request, merged by Eron; then a tag, pushed only once Eron has said in
words to release that version; then the upload to PyPI, which only Eron approves. Copy this
list into the release pull request's description:

1. **Milestone.** Move what is unfinished to the next milestone; every other issue in it is
   closed or has its boxes ticked.
2. **A minor version** (the end of a milestone): first merge `release/x.y` into `main` with a
   merge commit, then add the milestone's post to the docs blog and update the roadmap (see
   *Milestone posts* in `docs/contributing.md`). A post tagged with a package removes it from
   *Still to write* in `docs/blog/tags.md`: run `python scripts/docs_indexes.py`.
3. **Changelog.** Add `changelog.d/release-0-0-1.summary.md` for the paragraph that opens the
   section, check it with `python scripts/changelog.py preview`, then run
   `python scripts/changelog.py build 0.0.1 --date YYYY-MM-DD`: it writes the version's
   section in `CHANGELOG.md` and deletes the fragments. Say in the summary how many routing
   rule rows are still unvalidated:
   `uv run python -c "from ictdesign.routing.rules import unvalidated; print(len(unvalidated()))"`.
4. **Version.** Update `version` in `pyproject.toml`, and `__version__` and `__release_date__`
   in `src/ictdesign/__init__.py` (`tests/test_version.py` fails if they differ from each other
   and from the version's heading in the changelog). The release date's year is the year in
   the notice on reference sheets (© year ictdesign.dev · CC BY 4.0).
5. **Outputs that carry the version.** Run `scripts/refsheet_data.py` (the sheets on the
   Resources page and their data), `scripts/docs_outputs.py` (the README's images too) and
   `scripts/docs_images.py`.
6. **Release card.** In the release post's front matter, list two to four `highlights` (a
   label and a drawing each, the headline features first) for the picture the post shows when
   it is shared, then run `scripts/docs_cards.py` and look at
   `docs/blog/images/cards/<slug>.png` at about 500 px wide (see *Link preview cards* in
   `docs/contributing.md`). Its notice carries the post's year.
7. **Lock file.** If a local uv rewrote the `revision` in `uv.lock`, put it back.
8. **Checks.** `uv run pytest -q` (the docs doctests included) and CI are green. For a
   minor version, also [test an agent](docs/howto/test-an-agent.md) on the release branch
   (`--release git+https://github.com/eronlloyd/ictdesign@release/0.0`) and compare its score
   with the last release's. It doesn't hold the release.
9. **Merge** to `main`. On the merge commit, check the version, its changelog section, and that
   `changelog.d/` holds only its README: a pull request merged after the release pull request
   leaves its fragment there, and it belongs in this version's section.
10. **Tag** the merge commit right away, since the docs site has already deployed it:
    `git tag -a v0.0.1 -m "ictdesign 0.0.1" && git push origin v0.0.1`.
11. The *Release* workflow builds, tests and checks the package, then waits. Approve the *pypi*
    deployment in the run's page; the package is uploaded with attestations, and the *GitHub
    release* workflow publishes the version's changelog section as its notes.
12. Check https://pypi.org/project/ictdesign/ and install it in a fresh environment.
13. **Close** the milestone, and merge `main` into every open `release/*` branch.

A version can never be re-uploaded to PyPI, only yanked, so a bad release is fixed with a new
version.
