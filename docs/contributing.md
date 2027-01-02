# Contributing

Contributions are welcome through pull requests on
[GitHub](https://github.com/eronlloyd/ictdesign).

Everyone taking part follows the
[Code of Conduct](https://github.com/eronlloyd/ictdesign/blob/main/CODE_OF_CONDUCT.md). Report
a security problem privately, as the
[security policy](https://github.com/eronlloyd/ictdesign/blob/main/SECURITY.md) explains, not
in a public issue. For questions, see
[getting help](https://github.com/eronlloyd/ictdesign/blob/main/SUPPORT.md). How the project
is run, and who decides, is in
[governance](https://github.com/eronlloyd/ictdesign/blob/main/GOVERNANCE.md).

## Contributor terms

- **Sign off every commit.** Contributions are accepted under the
  [Developer Certificate of Origin](https://developercertificate.org/) (DCO): by adding a
  `Signed-off-by: Your Name <you@example.com>` line to each commit, with `git commit -s`, you
  certify that you wrote the change, or have the right to submit it, under the project's
  licenses. The *DCO* check fails a pull request from a fork whose commits lack the line;
  `git commit --amend -s` or `git rebase --signoff main` adds it to commits you already made.
- **Licenses.** Code you contribute is licensed under the
  [Apache License 2.0](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE), like the rest of
  the library. Text, data and layout that appear in the documentation or in the reference
  sheets the library draws are also licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), so the project can publish them
  as it publishes its own
  ([docs](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE-docs.md),
  [sheets](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE-sheets.md)). You keep the
  copyright in what you write.
- **Credit.** The project publishes as *ictdesign.dev*: generated sheets carry
  `© <year> ictdesign.dev · CC BY 4.0`, and `NOTICE` names the ictdesign.dev contributors.
  The Git history records who wrote what.
- **No copied material.** Don't submit text, tables or code you don't have the right to
  license this way: a standard's text, a course manual, a vendor's code or a project under an
  incompatible license (see [standards and sources](#standards-and-sources)). If you hold a
  standard, [check your change against it](#check-for-copied-wording) on your own computer.

## AI-assisted contributions

Much of the library is written with coding agents, and you're welcome to use one. The person
who opens the pull request is its author:

- Sign off the commits yourself; an agent can't certify the DCO for you.
- Say in the description which tool helped, and with what (*Claude Code wrote the tests; I
  wrote the data rows from the data sheet*).
- Read every line before you ask for review, and be ready to explain it. A reviewer may ask
  you to walk through a calculation.
- The same rules apply as to any change: cited data, no standard text, tests that would fail
  without the change. Agents are good at inventing plausible numbers and sources; check each
  one against the document.

Pull requests that look generated and unreviewed (wrong files, invented citations, no
response to review) are closed with a pointer to this guide.

## Set up

```sh
git clone https://github.com/eronlloyd/ictdesign
cd ictdesign
uv sync
uv run pytest -q
```

[uv](https://docs.astral.sh/uv/) installs the Python version in `.python-version` and every
dependency from `uv.lock`. The whole suite takes a few minutes;
`uv run pytest tests/test_<module>.py` runs one file while you work.

## Your first pull request

1. **Find an issue.** Issues labeled
   [`good first issue`](https://github.com/eronlloyd/ictdesign/labels/good%20first%20issue)
   are small and self-contained. For anything bigger, or anything without an issue, open one
   first (or ask in [Discussions](https://github.com/eronlloyd/ictdesign/discussions)), so the design
   is agreed before you write code.
2. **Claim it.** Comment on the issue that you'd like to work on it. A maintainer assigns it
   to you and adds the `claimed` label; maintainers' own agents don't start on a claimed issue.
   If there's no news from you for 14 days, the issue may be released for someone else.
3. **Fork and branch.** Fork the repository, clone your fork, and branch from the base the
   issue names: `main` for fixes and anything not tied to a milestone, or the milestone's
   `release/x.y` branch when the issue's umbrella says its work targets that branch (see
   [branches and merging](#branches-and-merging)).
4. **Make the change**, with tests and a changelog fragment, and run the four commands of the
   [coding standard](#coding-standard) before you push. Sign off each commit (`git commit -s`).
5. **Open the pull request** against the base from step 3, fill in the template, and leave
   *Allow edits by maintainers* ticked so a reviewer can push a small fix.
6. **Keep it current.** `release/x.y` branches move quickly. If your pull request falls
   behind or conflicts, merge the base into your branch (don't rebase a branch that is under
   review).

CI runs on your pull request once a maintainer approves the run (GitHub holds workflows from
outside contributors until then). When a check fails, its log names the test. The ones that
surprise newcomers:

- `tests/test_draw_visual.py` compares drawings with golden images
  ([visual tests](#visual-tests)).
- The reference sheet and docs image tests compare generated files: rerun
  `scripts/refsheet_data.py`, `scripts/docs_images.py` or `scripts/docs_outputs.py` and commit
  what they write, never an edit by hand.
- `tests/test_spelling.py` wants American spelling, and `tests/test_units_in_names.py` wants
  a unit in every quantity's name.
- *Fragments* wants a file in `changelog.d/`; *Hygiene* rejects private claude.ai links.
- Some files are edited by many pull requests at once (the `zensical.toml` navigation,
  generated indexes, a package's `__init__.py` re-exports). A maintainer may label a pull
  request that edits them `shared-file` and merge those one at a time, so expect a short wait
  or a merge of the base there.

## Coding standard

This standard applies to every contributor, human or agent. Ruff enforces the mechanical part
of it, configured in `pyproject.toml`, and CI runs the same checks on every pull request. Before
you push:

```sh
uv run ruff check .
uv run ruff format .
uv run python scripts/typecheck.py
uv run pytest -q
```

`uv run ruff check --fix .` fixes most findings. Ruff's version is pinned in `uv.lock`, so use
`uv run ruff`, not a global install, or your results can differ from CI's.

### What ruff checks

| Rules | What they catch |
| --- | --- |
| `E`, `W`, `F` | Style errors and real mistakes: unused names, undefined names, shadowing |
| `I` | Import order: standard library, third party, then this package |
| `B`, `PIE`, `SIM`, `C4` | Likely bugs and needless code: mutable defaults, needless `else`, comprehensions |
| `UP` | Syntax older than Python 3.12, the oldest supported |
| `N` | PEP 8 names. Single capitals for notation (`G` for a graph, `L` for a length) are allowed |
| `PT` | pytest style: tuple `parametrize` names, no asserts in `except` |
| `T20` | `print()` in the library. Scripts, examples and tests may print |
| `TID253` | An optional dependency (`ezdxf`, `matplotlib`, `PIL`, `reportlab`, `networkx`, `numpy`, `sympy`) imported at module level in the library |
| `RUF` | Unused unpacked names, `itertools.pairwise`, unused `noqa`, ambiguous `and`/`or` |
| `D` | Docstrings in the library, NumPy convention: a docstring on every public module, class and function, a summary ending in a period, and well-formed `Parameters`, `Returns` and other sections |

The rules left out, and why, are commented in `pyproject.toml`. Lines are 100 characters.
Code blocks in Markdown are formatted too, so keep `pycon` examples formatter-clean.

### Type checking

The package ships `py.typed`, so its annotations are a promise to anyone who type-checks
against it. CI runs mypy, configured in `pyproject.toml`, through `scripts/typecheck.py`, which
compares each file's errors with `scripts/mypy_baseline.txt`. The baseline counted the errors
in code written before the check; it has been empty since 0.6.1 and may not grow, so a type error
fails CI. Fix it; don't add it to the baseline.

`uv run mypy` lists the errors themselves. Annotate every public function's parameters and
return value: `tests/test_annotations.py` fails on one without a type. Take `Iterable` for what
you go through once and `Sequence` for the rest, so callers may pass a list or a tuple.

A new module is also checked with `mypy --strict`. The modules written before that are listed in
`scripts/mypy_lenient.txt`, a list that only shrinks: `uv run python scripts/typecheck.py --update`
takes out the ones that are clean.

### Private names

A name that starts with `_` is private to its package (`spaces`, `draw`, `cabling`, …). Modules
of the same package may share it; another package may not import it, and
`tests/test_imports.py` fails if one does. When another package needs a helper, make it public,
with a docstring, where it belongs: plan geometry is in `geometry.plan`, for example.

### Suppressing a finding

Prefer fixing the code. When a finding is wrong for one line, add `# noqa: CODE` with the
reason after it, such as `# noqa: B008 (the default is immutable)`. Never a bare `# noqa`, and never
a file-wide one.

### Hand-aligned lines

`ruff format` lays out most code, but a statement whose layout carries meaning may keep a
trailing `# fmt: skip`, and the formatter leaves it as written: a data table aligned in
columns, a call whose arguments read as rows, a long message split where the sentence breaks,
an `__all__` grouped by topic. Ruff's `RUF028` is off because the formatter honors the comment
on the statement's last line. Use it when the alignment helps a reader, not to keep a line the
formatter would reflow just as clearly, and never on a whole block or file (`# fmt: off`).
Lines under `# fmt: skip` still keep to 100 characters, which `ruff check` enforces.

### American spelling

Write American English everywhere: names, docstrings, comments, error messages, data files and
the documentation. One spelling keeps the key terms consistent and searchable, so it is always
*fiber* (not *fibre*), *meter*, *liter*, *center*, *color*, *gray*, *aluminum*, *catalog*,
*neighbor*, *modeled*, *labeled*, and *-ize* verbs (*summarize*, *utilization*).

Ruff has no spelling rule, so `tests/test_spelling.py` checks it with the rest of the tests. It
reads every tracked text file, splits identifiers into words (`fibre_loss_db` and `FibreError`
both give *fibre*) and fails on any British spelling it knows, with the American one to use.
When a British spelling must stay as written, such as the exact title of a published standard
or a name defined by another project, add the line to `ALLOWED` in that test with the reason.
Add a word to its lists when you find one it misses.

### Conventions ruff can't check

These are how the library is already written. Reviewers check them.

- **No runtime dependencies.** The core uses only the standard library. PDF and DXF output,
  and anything else optional, import their dependency inside the function that needs it, and
  raise an `ImportError` that names the extra to install (see `draw/dxf.py`).
- **Keyword-only quantities.** After the first one or two subject arguments (the channel, the
  conductor and its current), quantities and options are keyword-only: put `*` before them, as
  in `loop_ohm(c, length_m, *, temperature_c=20.0, sets=1)`. A call then names its units
  (`temperature_c=75`), so a person or an agent can't swap two numbers by position.
- **Units in every name.** `length_km`, `loss_db`, `od_mm`: see
  [units and naming](topics/units.md). Work in metric; imperial is for input and display.
- **Cited data in TOML.** Reference values live in `ictdesign/data`, one file per product
  family or published table, with a `source` on every row. Never type a table into a `.py`
  file. See [reference data and citations](topics/data.md).
- **Locality of concern.** A module owns its data file, its errors and its drawing helpers.
  The module that reads a data file is the only one that knows its layout; others call its
  functions. Keep a feature in one module, or one subpackage, rather than spread across
  layers, and put its tests in the matching `tests/test_<module>.py`.
- **Frozen values.** Inputs and results are `@dataclass(frozen=True, slots=True)`. A plain
  `@dataclass` is for a model you build up step by step (`Drawing`, `Layout`, `Rack`).
- **Clear errors.** A module that validates input raises its own subclass of `ValueError`
  (`FiberError`, `GridError`), with a message that says what is wrong and how to fix it.
  A design that breaks a rule is not an error: see
  [errors and problems](topics/errors-and-problems.md).
  Read someone else's JSON or TOML with `ictdesign._reading`, and look up a slug with
  `ictdesign.errors.pick`, so that bad input always raises one of the library's own errors.
- **Shared tables.** A cached function that returns a `dict` or `list` is also `@read_only`
  (`ictdesign._frozen`), since every caller gets the same one.
- **New fields.** A field added to a public dataclass goes at the end or is keyword-only, so that
  a call by position keeps its meaning.
- **One problem shape.** A check reports what it finds as
  [`ictdesign.problems.Problem`](reference/problems.md)s (or a module's subclass naming its
  kinds): a `kind`, a `message` that says what to change, `refs` to what was checked, a
  `severity` (`error` or `warning`) and the `source` of the rule.
- **One meaning for `check`.** A function named `check` returns a list of problems, and nothing
  else. One that works out figures too is named for its result, such as `rack_report`, or is
  `calculate`. A check of a layout goes in the list in `ictdesign.spaces.review`, so that
  `Layout.review()` runs it; `tests/test_review.py` fails until it does.
- **Deprecations.** A public rename keeps the old name for one minor release, warning with
  `DeprecationWarning` (`ictdesign._compat.renamed` and `alias`), and removes it in the next.
- **NetBox names.** Racks, ports, cables and their fields follow the NetBox DCIM model.
- **Public API.** A name without a leading underscore is public: give it type hints and a
  docstring. Where a module has `__all__`, only what is in it is public; keep it grouped by
  topic. Start a name with an underscore unless someone outside the module needs it: it is easy
  to make a name public later, and slow to take one back.
- **Stable and provisional.** Each public module is at one of two levels
  ([API stability](topics/stability.md)), listed in `ictdesign.stability`. A new module starts as
  provisional. `tests/stable_api.txt` holds every name of the stable ones and how it is called:
  after adding to one, run `uv run python scripts/stable_api.py`. A line that goes or changes
  there needs the old name to work for a release first.
- **NumPy docstrings.** A one-line summary, then `Parameters`, `Returns`, `Raises` and
  `Examples` as they apply. Examples are `>>>` doctests, run in CI, so their output is exact.
  Ruff's `D` rules check the sections; the summary may wrap onto a second line and says what
  the function gives (*The fiber's loss in dB.*), not a command.
- **Tests and changelog.** Every change adds tests ([testing](#testing)) and a changelog
  fragment: a file in
  [`changelog.d/`](https://github.com/eronlloyd/ictdesign/blob/main/changelog.d/README.md),
  never an edit to `CHANGELOG.md`, so pull requests don't conflict. The changelog covers what
  the package and its user docs change, not how the project is built or run, and never a
  non-public address ([what goes in](https://github.com/eronlloyd/ictdesign/blob/main/changelog.d/README.md#what-goes-in-the-changelog)).
  A change with nothing for users to read (a test, CI or docs-site fix) carries the
  `no changelog` label instead.

## Testing

Tests come first wherever a test can say what the code must do before the code exists. Agent
threads can't be watched as they work, so a pull request shows the proof.

1. **Bug fixes: test first, always.** The first commit adds a test that fails on the bug; the
   next commit fixes it. The pull request's *Tests* section pastes the failing line from the
   first run and the passing line from the second.
2. **Rules and calculations: test first.** Before writing a check or a formula, add its limit
   cases (just under, exactly at and just over each limit, using
   [`ictdesign.precision`](reference/precision.md)) and one hand calculation with the clause it
   comes from. Red, then green, both shown in the pull request.
3. **Engines and packages: an approved test catalog.** A new engine or package (routing, A/V,
   security, style) lists numbered test rows in its plan issue. A row starts *Proposed* and
   becomes *Approved* when Eron approves it. Each row is one test named for its id
   (`test_g3_...`); a row still Proposed runs as `pytest.mark.xfail(strict=True)`, so it can't
   turn green unnoticed.
4. **Drawings and sheets: test after, and look.** Make the drawing, look at it, then commit
   its golden; the pull request shows the image. Pair each golden with at least one rule
   (labels don't overlap, nothing crosses the border), so the meaning is tested and not only
   the pixels.
5. **Refactors don't edit tests.** A refactor passes the existing tests unchanged. A pull
   request that has to change tests is not a refactor, and says why.
6. **Never weaken a test to get green.** Don't loosen a tolerance, delete an assertion, skip a
   test or regenerate a golden without saying why in the pull request.
   [`tests/test_precision.py`](https://github.com/eronlloyd/ictdesign/blob/main/tests/test_precision.py)
   and the type-check baseline already enforce part of this.

What is not required: red and green for every helper, a coverage percentage, or tests first
for docs, posts and data rows.

### Writing tests that last

- **Test meaning, not counts.** Assert what a number stands for (every preset cites a source,
  names are unique) rather than `len(PRESETS) == 41`, which breaks when a row is added.
- **Find, don't list.** A test that covers every data file or every tool discovers them, so a
  new one is covered without editing a shared list.
- **Contracts change on purpose.** `tests/contracts/mcp/` holds what an MCP client sees:
  each tool's input and output schema in `tools/<name>.json`, and the resources, prompts and
  the table, rule and model names in `server.json`. A change fails `tests/test_contracts.py` until you rewrite it with
  `ICTDESIGN_UPDATE_CONTRACTS=1 uv run pytest tests/test_contracts.py` and add a changelog
  fragment that says what changed for users. The saved models' JSON schemas in
  `src/ictdesign/schemas/` are their own snapshot, checked by `tests/test_serialize.py`.
- **Run in parallel.** CI runs `pytest -n auto`; keep tests independent of order, and write
  files only under `tmp_path`.

## Design conventions

When a reviewer corrects or refines a design, the fix isn't done until the library keeps the
rule, so the next person or agent gets it from the library and not from a conversation. In the
pull request that makes the fix:

1. **State the rule** in one sentence.
2. **Capture it** in the form that fits: a data row with its `source` (a value or a choice), a
   check whose test fails on the old design (an "always" or a "never"), or a worked example with
   a golden test and a before and after image (a judgment about quality).
3. **Register it** in [`data/conventions.toml`](reference/data/conventions.md): its rule, its
   `basis` (`standard` when a code or standard backs it, `convention` when it is our practice,
   with a source that says so), the Problem `kinds` its checks raise and what enforces it.
   Run `uv run python scripts/docs_conventions.py` to rewrite the
   [design conventions](topics/conventions.md) page.
4. **List it** in the pull request body under *Conventions captured*, and on issue #763.

Conventions warn by default, and a project can change them with a profile or an override that
gives its reason ([`ictdesign.conventions`](reference/conventions.md)). This practice and the
registry are provisional and under review: they may change before 1.0.

## Data

Cite every row, as described in [reference data and citations](topics/data.md).

### Standards and sources

Most numbers in ictdesign come from standards that their publishers sell. The library cites
them; it never copies them:

- **Cite, don't quote.** A data row or a docstring names the document, edition and clause or
  table. Never paste a standard's text, reproduce its tables or figures, or paraphrase a clause
  closely enough to stand in for it, in code, data, docs, issues or pull requests.
- **Public first.** Prefer sources anyone can read (ITU-T Recommendations, data sheets, MSA
  specifications). A value from a standard that isn't freely available is marked provisional
  and tracked in an issue with the
  [`needs-validation`](https://github.com/eronlloyd/ictdesign/labels/needs-validation) label until a second reader checks it.
- **No course material.** Don't use course manuals, exam questions or training slides.
- **No borrowed code.** Don't copy code from a project whose license isn't compatible with
  Apache-2.0, and name any compatible source you adapt in the pull request (and in `NOTICE`).

#### Check for copied wording

If you hold a standard, or any other document, check that none of its wording got into the
repository. Save its text in a file outside the repository and run, on your own computer:

```sh
uv run python scripts/copied_text.py ~/standards/excerpt.txt
```

It lists each place in our files with 8 words in a row that are also in the document: the file, the
line and how many words. Letter case, punctuation and line breaks don't count. It never prints or
keeps the document's text, and it refuses a file inside the repository. Add `--text body.md` to check
one file, such as a pull request's description. Don't give a standard's text to a coding agent, and
don't run this where others can read the file.

### Clean room: OTDR files

The `.sor` reader is built clean room ([#153](https://github.com/eronlloyd/ictdesign/issues/153)).
A researcher writes [`data/sor.toml`](reference/data/sor.md) from allowed inputs only; the
implementer codes `optical/otdr/` against the merged table, never the researcher's notes.

- **Allowed:** OpenSOD and OTDRFile (Apache-2.0), sor-format (CC BY 4.0), Wikipedia, vendor
  manuals and knowledge-base pages, the bytes of sample files, what Fiberizer or another vendor
  program shows, and other parsers' output run as black boxes outside the repository.
- **Forbidden:** SR-4731 itself and any summary of it; the source, tests and issue threads of
  pyOTDR, cljotdr, pubOTDR, otdrs and otdrparser; code from a project whose license is not
  Apache-2.0 compatible.
- A row is `confirmed` only when two independent sources agree and one of them is file bytes.
- Every commit that touches `data/sor.toml` or `optical/otdr/` ends with a
  `Clean-room-inputs:` trailer listing what was read.

### File formats learned from another program

[`ifc.igz`](reference/ifc/igz.md) and [`ifc.igz_library`](reference/ifc/igz_library.md) write the
files of IngeTrazo, which is GPL-3.0-or-later and has no written specification. Its source may be
read to learn what a file holds. None of its code, tests or components may be copied or adapted.

- Write from the facts of the format, with only the names a file needs to open.
- Before a change to these modules merges, compare them with the program's source with
  `scripts/shared_code.py`, read the passages it lists side by side, and update the record in
  [`compliance/igz.md`](https://github.com/eronlloyd/ictdesign/blob/main/compliance/igz.md).
- Code that runs inside IngeTrazo goes in its own repository, under the GPL.

## Visual tests

`tests/test_draw_visual.py` draws a set of reference drawings (every shape, text, components,
layers, a theme, charts, a network, a sheet and a revision diff) as small PNGs and compares
them with the golden images in `tests/visual/`. A case fails when more than 0.2% of its pixels
change; the failure names the image it drew and an overlay of the two (gray in both, blue only
in the golden image, red only in the new one).

When a change is meant to alter how drawings look, regenerate the golden images, look at them,
and commit them with the change so the review shows the difference:

```sh
ICTDESIGN_UPDATE_GOLDEN=1 uv run pytest tests/test_draw_visual.py
```

Add a case there for a new shape, output feature or look.

## NetBox round trips

[`tests/test_netbox_roundtrip.py`](https://github.com/eronlloyd/ictdesign/blob/main/tests/test_netbox_roundtrip.py)
loads each GPU cluster generation into a live NetBox and reads it back. Its cases carry the
`netbox` marker and are deselected unless you ask for them, so `uv run pytest -q` skips them.
With a NetBox you can write to:

```sh
NETBOX_URL=http://localhost:8000 NETBOX_TOKEN=... uv run pytest --netbox=one  # the representative
NETBOX_URL=http://localhost:8000 NETBOX_TOKEN=... uv run pytest --netbox=all  # every generation
```

The *NetBox round trip* workflow doesn't run on pull requests. It runs every generation
nightly on `main` and on each `release/*` branch, in the *Release* workflow, which won't
publish until they pass, and on demand: run it from the Actions tab on any branch (scope `one`
or `all`) before merging a change to the data model, serialization or the NetBox export. A
case skips when its site is already in the NetBox, so use a fresh one.
[#303](https://github.com/eronlloyd/ictdesign/issues/303) has why one generation stands in
for the rest, and when to revisit that.

## Documentation

The documentation is built with [Zensical](https://zensical.org/) from `docs/` and the
docstrings:

```sh
uv sync --group docs
uv run zensical serve
```

- After adding or removing a module, run `uv run python scripts/docs_reference.py` to update
  the API reference pages and navigation. CI checks that they're up to date.
- A new how-to guide lists itself: give it `group` (its discipline, one of `GROUPS` in the
  script), `index` (its place in the group; leave gaps) and `summary` (what it covers, after its
  title) in its front matter, then run `uv run python scripts/docs_indexes.py`, which writes the
  list on `docs/howto/index.md` and the same groups in the navigation. CI checks that both are up
  to date.
- The site is for agents too. The build writes `llms.txt`, which lists the pages, and a Markdown
  copy of each page outside the blog (`index.md` at the page's address). An agent's tools cut a long
  file short, so the script below leaves a front page under 30 KB and moves the rest to an
  `llms.txt` in each area's folder. The list of which module to use, on `docs/reference/index.md`,
  is written by hand and goes on that front page. After a build,
  `uv run python scripts/docs_descriptions.py` takes the indents out of the menus and gives each
  page its description, in `llms.txt` and in the page's meta tags: the `description` or `summary`
  in its front matter, or else its first paragraph, so open a page by saying what it covers. Then
  `uv run python scripts/check_docs_weight.py` checks that every page is listed and described
  and that no page or menu is too heavy. If a page reaches the limit, split it.
- The home page's newest posts and releases aren't written by hand. After a build,
  `uv run python scripts/docs_home.py` fills them in from the built blog and releases pages, and
  the daily build does the same, so a post shows there on its date.
- `uv run python scripts/check_docs_links.py` follows every link inside the built site. The strict
  build misses links in text that a page includes from another file, such as the changelog: write
  those in full (`https://www.ictdesign.dev/howto/ifc/`), so they work on GitHub too.
- Every code example in the docs must run as a reader would run it, and be correct: in a
  folder of their own with the package installed, not in a clone of the repository. Import
  only from `ictdesign` and its dependencies, never from `examples/` or through
  `sys.path`, and name a file the docs offer to download by its bare name (`hall-rev-A.json`),
  as it lands in the reader's folder. A `python` block runs on its own, so give it its
  imports, including around a `--8<--` snippet. Show output exactly as Python prints it.
  The site hides the `>>>` of a `pycon` block and leaves its output out when a reader copies it, so
  keep both in the source.
- Comment the examples where it teaches something: what a step is for, why a number was chosen, what
  an empty result means. Keep a comment short, ideally one line, on a line of its own above the code
  (`>>> # An empty list means no findings`), and don't repeat what the code already says.
- The tests run them: `pycon` sessions page by page, and `python` blocks one at a time (with
  their snippets filled in), each in an empty folder holding the files in
  `docs/blog/files/`. A block that shows another library (schemdraw, on its topic page) is
  left out.
- Images in the docs are drawn by the scripts in `examples/`. After a change that alters a
  drawing, run `uv run python scripts/docs_images.py` to redraw them. The tests fail while any
  image is out of date, and they also run every example script.
- In a blog post, a how-to guide or a design guide, a code block whose result is a drawing
  shows it, right after the block. Put an output marker after the block, naming the variable (or an item,
  `pages[2]`) and the image file, then the image:

  ```text
  <!-- output: d as feeder-start.svg -->
  ![The start of the feeder schematic: the utility, a 400 A breaker, ...](images/feeder-start.svg)
  ```

  `uv run python scripts/docs_outputs.py` runs each page's examples as a reader would and
  writes the images the markers name, into the `images` folder beside the page
  (`docs/blog/images` for a post). A drawing that runs outside its view is shown fitted, as
  a viewer's zoom to fit would. The tests fail when an image is out of date, and when a block
  leaves a new drawing (a `Drawing`, a schematic, a chart or SVG text) in a variable with no
  marker after it. When a block's drawing is shown elsewhere, or is a step that shows nothing
  yet, say so instead: `<!-- output: none (the SVG of the drawing above) -->`.
- A design guide is a folder of pages in `docs/resources/design-guides/`, listed on its
  `index.md` and in the navigation in `zensical.toml`. It takes one system from its concepts to a
  finished design. Each guide has its own page or section of fundamentals that a reader new to the
  topic can follow, written around its own system, even where another guide covers the same ideas:
  nobody should have to leave a guide to follow it. Keep a passage that is word for word the same in
  one snippet file that each guide includes. Say why each choice is made and which choices are the
  guide's own. Where the design has cords, end with a catalog of their assemblies. Close each page
  with its sources and the notice. Figures that explain an idea come from a script in
  `examples/guides/`; everything else is drawn by the page's code. A guide on a vendor's system
  cites its documents without copying them and says that it is independent.
- The README follows the same rules, so PyPI shows what the code draws: its examples run as
  tests, and `scripts/docs_outputs.py` writes its images to `docs/images/readme`, on white so
  they read in dark mode, with its gallery's copies of drawings from other pages. Link them by
  absolute URL (`https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/...`)
  so they show on PyPI, and use `<img src="..." width="...">` for one that needs a width.
- Don't let a wrapped line start with an issue number (`#132`): Markdown reads it as a
  heading. Move the break so the number stays on the line before; `tests/test_markdown_lines.py`
  checks every page.
- A blog post marked `draft: true`, or dated in the future, is left out of the live site until
  it's published. To read one before then, run `uv run zensical serve` on your machine, which
  shows drafts and future posts. A merged draft is public in the repository, so keep anything
  private out of it.

### Package icons

Each package has an icon, an SVG in
[`overrides/.icons/ict`](https://github.com/eronlloyd/ictdesign/tree/main/overrides/.icons/ict).
Write `:ict-spaces:` in a page to show one. Use them where a reader picks between areas of the
library, such as an index or an area's title, and always beside the area's name. An icon is drawn
on a 64-unit grid in the text's color, with one part in the accent.

### What goes on this site

This site is for a reader who wants to look something up or get a task done: reference sheets,
how-to guides, design guides and posts. A separate training site is for a reader who wants to
build a skill: lessons in order, exercises, grading and progress. If the reader has to answer
something, it belongs there. Each fact lives once, on this site, and lessons link to it, so a
correction is made in one place.

## Milestone posts

Every milestone ends with a post on the [blog](blog/index.md), so people who might use the
library can see what it does and where it's going. Write it as part of the milestone's
release (a progress update is welcome while a long milestone is under way):

- Put it in `docs/blog/posts/`, named `<date>-<version>-<topic>.md`, with front matter giving
  its `date`, `authors` (from `docs/blog/.authors.yml`), `categories` (`Milestones`, plus
  `Progress` for an update before the release) and a `slug`. Put `<!-- more -->` after the
  opening paragraph, which is the excerpt on the blog's index.
- Title it in sentence case: capitalize only the first word and proper names, also after a
  colon (*0.4: connections, from port to port*), and keep code, such as `ictutils`, as
  written. `tests/test_blog_titles.py` checks it.
- Cover four things, each under its own heading: the milestone's **objectives**, the
  **functionality** it added, **sample code** with its output, and **graphical results**:
  drawings or charts made with the library.
- Write sample code as `pycon` sessions. Like every page in the docs, they're run as tests,
  so the output shown must be what the library returns.
- Draw the images with the library, from a function in `examples/blog/milestones.py` (or
  another example script) listed in `scripts/docs_images.py`, so they're redrawn when the code
  changes. Reusing an image from another page is fine.
- Update the [roadmap](roadmap.md) and its tracking issue
  ([#149](https://github.com/eronlloyd/ictdesign/issues/149)) to match.

### Link preview cards

A post shared on LinkedIn, X, Slack or Mastodon shows a preview card: a 1200 × 630 px picture
with the post's title and its lead drawing, and under it the post's title and description.
`overrides/main.html` writes the Open Graph and Twitter tags for every page, with absolute
URLs from `site_url`.

- Give every post a `description` in its front matter: one or two sentences, under about 200
  characters, that say what a reader gets from it. It's the card's text and the page's meta
  description.
- Run `uv run python scripts/docs_cards.py` after adding a post or changing its title or lead
  drawing. It draws the card with [`refsheets.cards`](reference/refsheets/cards.md) into
  `docs/blog/images/cards/<slug>.png`: the post's title, its category, its first image that
  the library draws (from its examples or `scripts/docs_images.py`) and the footer
  "© <year> ictdesign.dev · CC BY 4.0", with the year the post was written. A post with no
  such image gets a card of its title and description. To lead with another drawing, name it
  in the front matter as the post links it: `card: ../images/compare-hall.svg`.
- A release announcement (a *Milestones* post for a version) gets a release card instead,
  drawn with `ReleaseCard`: like a video's thumbnail, it says at a glance what the release
  brings, with the version large, the rest of the post's title as the headline, and two to four
  highlights, each a drawing the release makes with a label of a few words. List them in the
  front matter, the lead first, as the post links them; any image the library draws for the
  docs will do, a how-to's included. `crop` and four fractions of the drawing (x, y, width,
  height) zoom a tile in on part of it, such as a plan inside its sheet's frame. The layout is
  `grid` (the default), `hero` (the lead large) or `strip` (the tiles in a row):

  ```yaml
  card_layout: grid
  highlights:
    - Building models in IFC: ../images/milestone-0-6-ifc.svg crop 0.1 0.12 0.8 0.76
    - Doors and security hardware: ../../howto/images/door-plan.svg
  ```

  The post shows the card under its title (`overrides/partials/content.html`), and the blog's
  index, category and archive pages show it above the post's excerpt
  (`overrides/partials/post.html`). Pick drawings that read at a feed's size, about 500 px
  wide: bold shapes and color, not a whole sheet of fine lines. Keep each label to two short
  lines, and look at the card before merging.
- `tests/test_docs.py` fails while a post has no description or no card.
- LinkedIn keeps a card for days after a page is first shared. After changing a published
  post's card, refresh it in LinkedIn's [Post Inspector](https://www.linkedin.com/post-inspector/).

## Publish a post

A new post starts as a draft: put `draft: true` in its front matter, after the `slug`, and
merge it like any other page. Zensical leaves drafts out of the site.

- Preview drafts with `uv run zensical serve`, which shows them.
- Publish by a pull request that removes the `draft: true` line. The site updates when it
  merges.
- Never write `draft: false`: Zensical lets it override the date check below, so it publishes
  a post at once, even one dated in the future. `tests/test_docs.py` fails on it, and the Docs
  workflow fails before deploying a site that shows a draft or a post dated in the future
  (`scripts/check_blog_site.py`). Before that build, it runs `tests/test_blog_build.py`, which
  builds small blogs with our blog settings and checks every kind of draft and future date
  stays out of the pages, sitemap and search index, and `tests/test_blog_config.py`, which
  checks those settings. After each deploy, the same script checks the live site with
  `--live`.
- To schedule instead, give the post a future `date` in the same pull request. A post dated in
  the future stays off the site (`draft_if_future_date` in `zensical.toml`) until the daily
  docs build at 09:15 UTC after its date. Times are UTC, since the build compares them with
  its own clock. To publish sooner, run the Docs workflow by hand (**Actions → Docs → Run
  workflow**).
- Link to a draft only from other drafts: a link from a published page breaks the strict
  build, and `tests/test_docs.py` checks it. Publish the linked post first, or in the same
  pull request. A scheduled post can link to one scheduled at or before it.
- Drafts don't count as posts for the "Still to write" table on the tags page or for
  milestone posts. A scheduled post does count, from the pull request that schedules it.
- GitHub turns off scheduled workflows after 60 days with no activity in the repository, so a
  post scheduled further out needs a push, or a manual run, before then.

## Cross linking

Link generously, as Django's documentation does, so a reader can always go one step deeper or
one step back:

- The first mention of a module, data file, guide or post on a page links to it: a module to
  its reference page, a data file to its page under *Data files*.
- A blog post links to the reference pages, how-to guides and tutorial it draws on, and to
  related posts; a guide or tutorial links back to the post that introduces its feature.
- Posts that build on each other link both ways, and every post ends with links to read on
  (**What's next** or **Learn more**).
- Use relative links to the `.md` file (`../../reference/cabling/splices.md`), so the build
  checks them: `tests/test_docs.py` fails on a link to a missing page, and the strict build on
  a missing anchor.

## Feature posts

Every package of the library (`pathways`, `cabling`, `optical`, `copper`, `spaces`, `network`,
`draw`, `parts`, `geometry`, `data`, and the `ictutils` command line, `cli`) should have at
least one post on the blog. Key features, chosen by the maintainer, get a *New features* post
of their own: what the feature is for, and enough code and output for a reader to understand
it. Name it `<date>-<feature>.md`, with the category `New features`, and:

- Title it in sentence case, as a milestone post is (*New feature: splice diagrams from code*).

- Open with the feature's purpose: the problem it solves and for whom. Credit and link any
  standard, proposal or prior work it follows.
- Walk through it in `pycon` sessions, as in a tutorial, explaining what each step shows.
- When it shows off the drawing engine, show its output: images drawn by an example script
  listed in `scripts/docs_images.py`, and any PDF it makes, written by the same script into
  `docs/blog/files/`.
- End with a **Learn more** section linking to the reference pages and guides for it.
- Show command-line use as `console` blocks: each `$ ictutils ...` line is run as a test and
  must print what the block shows (`...` stands for lines left out), and `$ echo $?` shows
  the exit code.

### Research posts

A *Research* post takes the library past a single feature, to a worked design problem from
practice: a drawing set, a study or a comparison, built from published sources and the
library's own models. Name it `<date>-<topic>.md`, with the category `Research`, and:

- Open with the question or brief, and cite and link the standards, vendor guides and other
  sources it relies on, saying which facts come from them and which are assumed.
- Show how the library answers it, in `pycon` sessions where code helps, and its output:
  images and any PDF drawn by an example script listed in `scripts/docs_images.py`.
- Say plainly where it stops: what is invented, unverified or left to a designer.
- End with a **Learn more** section, as a feature post does.

### Articles

An *Article* discusses an idea behind the library rather than a feature of it: why ICT
design belongs in code, how a format was chosen, what a standard leaves open. Name it
`<date>-<topic>.md`, with the category `Articles`, and:

- Keep every claim about the library true of the version the docs are built from, and make
  no promises of dates for planned work: link the [roadmap](roadmap.md) instead.
- Back the argument with `pycon` sessions that run, and show the drawing each one makes, as
  in any post.
- End with a **Learn more** section, as a feature post does.

### Announcements

An *Announcement* introduces the library, or a part of it, to people who haven't met it yet,
for a launch or a press kit. Name it `<date>-<topic>.md`, with the category `Announcements`,
and:

- Open with what the library is and who it's for, in a sentence or two.
- Show a few short `pycon` sessions that run, and the drawing each one makes, as in any post.
- Keep every claim true of the version the docs are built from; announce only what a released
  milestone has shipped, and link the [roadmap](roadmap.md) for what's next, without dates.
- Keep links that change while a kit is reviewed (press kit files) as reference-style links
  at the end of the post, so they're updated in one place.
- End with a **Learn more** section, as a feature post does.

### Package tags

Tag every post, milestone posts included, with the packages it's about, by their names under
`src/ictdesign` (`cli` for the command line):

```yaml
tags:
  - spaces
  - draw
```

Tag a package only when the post shows it in code or drawings, not when it's just mentioned.
[Posts by package](blog/tags.md) lists the posts under each tag, and a table of the packages
still without one. `uv run python scripts/docs_indexes.py` writes that table from the
published posts' tags, so a package leaves it with its first post and the tags page needs no
edit; the post proposed for a package with none is in the script's `PROPOSED`, and the next post
for every package is on the [roadmap](roadmap.md#blog-posts). `tests/test_docs.py` checks that
every post has a tag, that each tag is a package, and that the table is up to date; the build
rejects a tag missing from `tags_allowed` in `zensical.toml`.

### Living posts

A feature that keeps growing, such as `ictutils`, gets a *living post*: one post updated as
the feature grows, rather than a new post each time. Give it `date: created:` and `updated:`
in its front matter, say near the top that it's kept up to date, and end it with an
**Updates** list, newest first, noting what was added and when. Bump `updated` with each
change.

## Reviewing

Every pull request is reviewed before it merges. Today the lead maintainer reviews and merges
everything (see [governance](https://github.com/eronlloyd/ictdesign/blob/main/GOVERNANCE.md));
[`CODEOWNERS`](https://github.com/eronlloyd/ictdesign/blob/main/.github/CODEOWNERS) names who reviews which paths, so
adding a maintainer for an area is one line there. A pull request needs one approving
review from a code owner.

Response times are best effort: a first response on an issue or pull request within 7 days, a
review within 14. A pull request whose author hasn't answered review for 30 days is closed; it
can be reopened at any time.

Reviewers check, beyond what CI checks:

- **Data.** Every new or changed row has a `source` naming the document, edition and clause or
  table, or the data sheet and its revision; the value matches it; nothing is quoted from a
  standard; values that couldn't be checked are marked provisional, with a `needs-validation`
  issue.
- **Numbers.** Units in every name; keyword-only quantities; a test that checks one result
  against a hand calculation; tests at each limit, just inside and just outside; tolerances
  from the library's shared constants, not new literal epsilons.
- **Generated files.** Golden images, reference sheets and docs images were regenerated by
  their scripts and look right; open the changed images.
- **API.** Public names have type hints and a docstring with a doctest; renames keep a
  deprecated alias; a fragment says what changed for users; no new runtime dependency in the
  core.
- **Workflows.** Any change under `.github/` is read line by line: no `pull_request_target`,
  no new secrets or permissions, actions pinned by commit SHA.
- **Authorship.** Commits are signed off, the description says which AI tools helped, and the
  author can explain the change.

## Branches and merging

`main` is the trunk: every patch release is tagged on it, and the docs site deploys from it.

- **Feature branches.** Work happens on a short-lived branch (in a fork for outside
  contributors; `claude/…` for the maintainer's agents) and reaches `main` through a pull
  request. One branch has one open pull request; after it merges, the branch starts again from
  the latest base for the next one.
- **Integration branches** (until 0.6.0; see "Parallel work" below). A milestone that changes
  the API, or won't be ready for the next patch release, gets a `release/x.y` branch cut from
  `main` (now `release/0.6`, for IFC, PON and power). Pull requests for that milestone target
  it, as its umbrella issue says. Fixes go to `main` first; `main` is merged into `release/x.y`
  after every patch release, through a pull request from a feature branch. When the milestone
  is done, one pull request merges `release/x.y` into `main`, the release follows, and the
  branch is deleted after the tag.
- **Depending on another pull request.** Branch from its branch, open yours as a draft
  against the same base with `Depends on #N` at the top, and once #N merges, merge the base
  into yours and mark it ready. Never target another feature branch.
- **Work across repositories** lands in `ictdesign` first; the app's pull request then pins
  the new version or a git revision, and says so.
- **Merging.** The lead maintainer merges every pull request. Feature pull requests are squash
  merged, so each is one commit on its base; the two branch-to-branch merges (`main` into
  `release/x.y` and back) use a merge commit. A ruleset on `main` and `release/*` requires a
  pull request, green checks and a code owner's approval; the lead maintainer's bypass covers
  their own and their agents' pull requests, which they can't approve themselves.
- **Checks.** *CI* (lint, types, tests on every supported Python in parallel, which run the
  doctests and check the reference sheets, the docs tests in a job of their own, which run the
  examples and check the docs images, and the build), *Docs* (strict build, API reference),
  *Changelog* (fragments) and *Hygiene* (no private claude.ai links in commits or the
  description, DCO sign-offs on commits from forks, and a security check of the workflows) run
  on every pull request; all but Hygiene also run on pushes to `main` and `release/**`. A new
  push to a pull request cancels its older runs. A pull request that changes only changelog
  fragments or GitHub settings skips the docs tests' steps (the job still reports), and one
  that changes neither the docs nor the code doesn't build the site.
- **No private links.** claude.ai session, project, chat and artifact links open only for
  their owner and leak IDs: never put them in files, commit messages, pull requests, issues or
  comments, and leave out session trailers. Describe a private document in words.

## Issues and pull requests

Milestones are the release plan: an issue belongs to the milestone of the version that will
ship it, and a version is ready when its milestone has no open issues. Each piece of
milestone work has an umbrella issue with a checkbox per step, the branch its pull requests
target, and links to its step issues. The release pull request moves what is unfinished to
the next milestone, and the milestone closes after the tag.

Issues track many small details, and they get lost unless the checklists stay current:

- A pull request names the issues it works on (`for #41`, or `closes #51` when it finishes one).
- When it merges, tick the boxes it completes in each of those issues. Tick an item only when
  it is on `main` or the milestone's `release/x.y` branch, not when it is planned.
- Where a pull request finishes most of an issue, say in the issue what is still open, as a
  short checklist, rather than leaving the reader to work it out.
- Close an issue once every box is ticked, or move what is left to a new issue or a later
  milestone.

The *PR rules* check (`scripts/pr_rules.py`) holds a pull request to the rest: no issue number
in its title (it reads as the pull request's own number), an issue named in its description
(`Closes #N`, `Tracks #N` or `for #N`; the `no issue` label for a branch sync or
housekeeping), and a milestone that is the milestone of that issue.

## Parallel work

Many pull requests are open at once, so work is cut to stay out of each other's files.

- **Claim before you start.** Assign the issue to yourself and add the `claimed` label. A
  claimed issue is someone's; ask in the issue before working on it too. Drop the label when
  you stop, and say in the issue what is done.
- **One area, one pull request at a time.** The areas are the top-level packages under
  `src/ictdesign/` (`routing`, `ifc`, `spaces`, `draw`, `network`, `cabling`, `av`, `security`
  and so on) and the docs site. Two pull requests in the same area wait for each other, or the
  second builds on the first ("Depending on another pull request", above).
- **Shared files.** The files most pull requests would otherwise edit are listed in
  `scripts/shared_files.txt`. A pull request that edits one carries the `shared-file` label,
  and only one such pull request is open in the repository at a time; the *PR rules* check
  warns when the label is missing. Prefer a new file to a shared one: a new module rather than
  an edit to a package's `__init__.py`, a fragment rather than `CHANGELOG.md`, a generated
  page rather than a hand-written list. As files stop being shared, take them off the list.
- **Stacks.** Build at most three pull requests on each other. When the bottom one merges,
  GitHub retargets the next to the base; its owner merges the base into it once and checks it
  is green before asking for a merge ("Merging a wave of pull requests", below).
- **Outside pull requests first.** When a pull request from a contributor and one from the
  maintainer's agents touch the same files, the contributor's merges first.
- **After 0.6.0** all work targets `main`, with unreleased packages marked provisional and
  their fragments in `changelog.d/x.y/`; `release/0.7` merges into `main` once, and from then
  a `release/x.y` branch is cut only when a release's freeze starts, so branches don't drift
  apart and need syncing.

## Merging a wave of pull requests

Before a release, dozens of pull requests wait at once. Every push to one of them runs about
ten check jobs, and the runners take only so many at a time, so a push that isn't needed
delays every other pull request's checks. Merging the base into all open pull requests after
each merge restarts every check and can stall the queue for hours. During a wave:

- **Open new pull requests as drafts.** CI and the docs site build skip a draft, so it takes
  no runner time. Leave it a draft until whoever posts the merge order asks for it; batches of
  about five are marked ready for review as earlier ones merge, and marking one ready runs its
  checks. Pull requests already open stay as they are.
- **Push only to fix something.** Push to an open pull request only for a real conflict with
  its base or a real red check, never to bring it up to date. Checks are not strict: a pull
  request that is green and has no conflict can merge as it is.
- **Never merge the base just to stay current.** Merge it only when GitHub reports a conflict,
  or when a check fails because of something that merged since.
- **Stacks move once.** When the bottom of a stack merges, the thread or person that owns the
  stack merges the base into the next one, once. Nobody else touches the stack.
- **Generated files have one owner.** When docs images, visual digests, indexes or baselines
  need regenerating after several merges, their owner regenerates them in one fix pull
  request, says so where the merge order is posted, and nobody opens a second one.
- **Merge in a posted order.** The merge order is posted before the wave starts; Eron merges
  in that order, one stack at a time, and waits for the base's checks on the last merge
  before starting the next stack. A conflict between two pull requests is fixed by one owning
  thread, named next to the order.
- **Leave the checks alone.** *docs-tests* is a required check like the others. Never re-run
  a green check, and re-run a red one only when its failure is unrelated to the change (a
  network timeout), once.

## Releases

See [RELEASING.md](https://github.com/eronlloyd/ictdesign/blob/main/RELEASING.md).
