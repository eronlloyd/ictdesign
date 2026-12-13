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

1. Collect the changelog: `python scripts/changelog.py build 0.0.1 --date YYYY-MM-DD` writes
   the version's section in `CHANGELOG.md` from the fragments in `changelog.d/` and deletes
   them (`preview` shows it first). Add `changelog.d/release-0-0-1.summary.md` first for the
   paragraph that opens the section.
   Update `version` in `pyproject.toml`, and `__version__` and `__release_date__` in
   `src/ictdesign/__init__.py` (`tests/test_version.py` fails if they differ from each other
   and from the version's heading in the changelog); the release date's year is the year in
   the notice on reference sheets. Merge to `main`, then check that the merge commit's
   `changelog.d/` holds only its README: a pull request merged after the release pull request
   leaves its fragment there, and it belongs in this version's section.
   For a minor version, which ends a milestone, add its post to the docs blog and update the
   roadmap (see *Milestone posts* in `docs/contributing.md`).
2. Tag the merge commit and push the tag: `git tag v0.0.1 && git push origin v0.0.1`.
3. The *Release* workflow builds, tests and checks the package, then waits.
4. Approve the *pypi* deployment in the run's page. The package is uploaded with attestations.
5. Check https://pypi.org/project/ictdesign/ and install it in a fresh environment.

A version can never be re-uploaded to PyPI, only yanked, so a bad release is fixed with a new
version.
