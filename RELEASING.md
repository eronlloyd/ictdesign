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
   - *Deployment branches and tags*: *Selected*, add the tag rules `v*` and `compat-v*`.
4. **Tag protection:** *Settings* → *Rules* → *Rulesets* → new tag ruleset for `v*` and
   `compat-v*` that restricts creation, update and deletion to you.
5. **The old name:** on the `ictdesigntools` PyPI project → *Publishing*, the only publisher is
   owner `eronlloyd`, repository `ictdesign`, workflow `release-compat.yml`, environment `pypi`.
   Remove any publisher that names repository `ictdesigntools`.

## Each release

1. Update `version` in `pyproject.toml` and `__version__` in `src/ictdesign/__init__.py`
   (`tests/test_version.py` fails if they differ),
   and the changelog; merge to `main`.
   For a minor version, which ends a milestone, add its post to the docs blog and update the
   roadmap (see *Milestone posts* in `docs/contributing.md`).
2. Tag the merge commit and push the tag: `git tag v0.0.1 && git push origin v0.0.1`.
3. The *Release* workflow builds, tests and checks the package, then waits.
4. Approve the *pypi* deployment in the run's page. The package is uploaded with attestations.
5. Check https://pypi.org/project/ictdesign/ and install it in a fresh environment.

A version can never be re-uploaded to PyPI, only yanked, so a bad release is fixed with a new
version.

## The old name, ictdesigntools

`compat/` holds `ictdesigntools`, the library's name before 0.5: a package that installs
`ictdesign` (`>=0.5,<1`) and forwards the old imports to it. Its dependency floats, so it needs
no release alongside `ictdesign`. CI tests it against every build. To release it, after a change
to `compat/`:

1. Update `version` in `compat/pyproject.toml`; merge to `main`.
2. Tag and push: `git tag compat-v0.5.0 && git push origin compat-v0.5.0`.
3. The *Release ictdesigntools (compat)* workflow tests the alias against `ictdesign` built from
   the same commit, builds the package, then waits for the *pypi* approval.
4. Check https://pypi.org/project/ictdesigntools/ and run `pip install ictdesigntools` in a fresh
   environment: it installs both, and `import ictdesigntools` warns.
