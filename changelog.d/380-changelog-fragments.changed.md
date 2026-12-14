Changelog entries are now fragments (#380): a pull request adds one file to `changelog.d/`
instead of editing `CHANGELOG.md`, so pull requests stop conflicting over it.
`scripts/changelog.py` previews the next version, checks the fragments (CI fails a pull
request that changes `src/` without one, unless it is labeled `no changelog`), and at release
writes the version's section and deletes them.
