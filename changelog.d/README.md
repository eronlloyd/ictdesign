# Changelog fragments

Each change adds one file here instead of editing `CHANGELOG.md`, so pull requests never
conflict over the changelog. The release pull request collects them into the version's section
with `python scripts/changelog.py build X.Y.Z`, which deletes them.

- **Name:** `<issue>-<slug>.<section>.md`, such as `374-pon-classes.added.md`. Use `pr-<slug>`
  when no issue fits. The slug is lowercase words joined by hyphens.
- **Section:** `added`, `changed`, `deprecated`, `removed`, `fixed` or `security`, as in
  [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The release pull request may add
  `release-<version>.summary.md`, the paragraph that opens the version's section.
- **Text:** the entry exactly as it should read, wrapped at 100 columns, with issue numbers
  inline (`(#374, step 1)`), and without the leading `- `. One file is one entry; a pull request
  can add several.

Entries are listed by section, then by issue number. `python scripts/changelog.py preview`
prints the next version's section; `python scripts/changelog.py check` checks every file here,
and CI runs it on every pull request.
