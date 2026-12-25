# Changelog fragments

Each change adds one file here instead of editing `CHANGELOG.md`, so pull requests never
conflict over the changelog. The release pull request collects them into the version's section
with `python scripts/changelog.py build X.Y.Z`, which deletes them.

Write a link to the docs in full (`https://www.ictdesign.dev/howto/ifc/`): the entry is read on
GitHub as well as on the docs site.

## What goes in the changelog

The changelog is for people who use the package. An entry describes a change to what
`pip install ictdesign` gives them, or to the documentation they read to use it:

- **In:** the API, its behavior and results, reference data, the command line, drawings and
  sheets the library makes, deprecations and removals, and new or rewritten guides, reference
  pages and reference sheets.
- **Out:** how the project is built and run: CI, tests, linters and their rules, release and
  contributor process, the docs site's hosting, build, deploy, scheduling, previews and page
  metadata, and blog posts themselves. Say these in the pull request and label it
  `no changelog`.
- **Never:** an address that isn't meant to be public (previews, staging, private claude.ai
  links, signed or token URLs), even if anyone with it could open it.

When in doubt, leave it out and say so in the pull request.

## Fragments

- **Name:** `<issue>-<slug>.<section>.md`, such as `374-pon-classes.added.md`. Use `pr-<slug>`
  when no issue fits. The slug is lowercase words joined by hyphens.
- **Section:** `added`, `changed`, `deprecated`, `removed`, `fixed` or `security`, as in
  [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The release pull request may add
  `release-<version>.summary.md`, the paragraph that opens the version's section.
- **Text:** the entry exactly as it should read, wrapped at 100 columns, with issue numbers
  inline (`(#374, step 1)`), and without the leading `- `. One file is one entry; a pull request
  can add several.

- **Folder:** a fragment for a later version than the next one goes in that version's folder,
  `changelog.d/x.y/`: work for a milestone that reached `main` before its release, such as the
  early 0.6 work in `changelog.d/0.6/`. `build 0.5.3` leaves it; `build 0.6.0` collects it.
  Work on a `release/x.y` branch needs no folder, since that branch reaches `main` only for
  its own release.

Entries are listed by section, then by issue number. `python scripts/changelog.py preview`
prints the next version's section; `python scripts/changelog.py check` checks every file here,
and CI runs it on every pull request.
