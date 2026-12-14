Development workflow (#380): `docs/contributing.md` describes the branches (`main` as the
trunk, `release/x.y` integration branches such as `release/0.6`), stacked and cross-repository
pull requests, squash merging and the checks; `RELEASING.md` has the whole release checklist;
the pull request template carries the attribution lines and the docs, outputs and private-link
checks. CI and the docs build run on pushes to `release/**`, and a *Hygiene* workflow and
`tests/test_private_links.py` find private claude.ai links in files, commits and pull request
descriptions.
