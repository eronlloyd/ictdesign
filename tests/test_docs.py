"""The documentation stays true: its examples run, and the API reference is complete."""

import doctest
import importlib.util
import re
import subprocess
import sys
import textwrap
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted((ROOT / "docs").rglob("*.md")) + [ROOT / "README.md"]
PYCON = re.compile(r"```pycon\n(.*?)```", re.S)


PYTHON = re.compile(r"^( *)```python\n(.*?)^\1```", re.S | re.M)
SNIPPET = re.compile(r'^--8<-- "([^":]+):(\w+)"$', re.M)
DOWNLOADS = ROOT / "docs" / "blog" / "files"


def reader_folder(tmp_path: Path, monkeypatch) -> None:
    """Run an example where a reader would: in a folder of their own, holding the files the
    docs offer to download, not in a clone of the repository."""
    for f in DOWNLOADS.iterdir():
        (tmp_path / f.name).symlink_to(f)
    monkeypatch.chdir(tmp_path)


def snippet(match: re.Match) -> str:
    text = (ROOT / match.group(1)).read_text()
    name = match.group(2)
    return text.split(f"# --8<-- [start:{name}]\n")[1].split(f"# --8<-- [end:{name}]")[0]


@pytest.mark.parametrize("page", [p for p in PAGES if "```pycon" in p.read_text()],
                         ids=lambda p: str(p.relative_to(ROOT)))  # fmt: skip
def test_examples_in_the_docs_run(page, tmp_path, monkeypatch):
    reader_folder(tmp_path, monkeypatch)
    text = "\n".join(PYCON.findall(page.read_text()))
    parser = doctest.DocTestParser()
    test = parser.get_doctest(text, {}, page.name, str(page), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    runner.run(test)
    assert runner.failures == 0, f"{runner.failures} example(s) failed in {page.name}"


@pytest.mark.parametrize("page", [p for p in PAGES if "```python" in p.read_text()],
                         ids=lambda p: str(p.relative_to(ROOT)))  # fmt: skip
def test_python_blocks_in_the_docs_run(page, tmp_path, monkeypatch):
    """Every python block, with its snippets filled in, runs on its own as a reader would
    paste it; blocks of another library (schemdraw, compared on a topic page) are left out."""
    reader_folder(tmp_path, monkeypatch)
    blocks = [textwrap.dedent(m.group(2)) for m in PYTHON.finditer(page.read_text())]
    ours = [b for b in blocks if "ictdesign" in b and "schemdraw" not in b]
    assert ours or blocks, "No python block found"
    for block in ours:
        code = SNIPPET.sub(snippet, block)
        exec(compile(code, f"{page.name} python block", "exec"), {"__name__": "__docs__"})


def test_drawings_in_the_posts_and_guides_are_shown():
    """Every code block in a post or guide that draws something shows it, from an image
    that is what the block draws now (``python scripts/docs_outputs.py`` rewrites them)."""
    spec = importlib.util.spec_from_file_location("docs_outputs", ROOT / "scripts/docs_outputs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


GUIDES = ROOT / "docs/resources/design-guides"
VENDOR_GUIDES = ("gb300-cluster", "h100-cluster")


@pytest.mark.parametrize("page", sorted(GUIDES.rglob("*.md")), ids=lambda p: p.stem)
def test_design_guide_pages_are_listed_and_carry_the_notice(page):
    """A design guide's page is in the navigation, linked from its guide's index, checked by
    ``scripts/docs_outputs.py`` and ends with the notice; a guide on a vendor's system says it
    is independent."""
    spec = importlib.util.spec_from_file_location("docs_outputs", ROOT / "scripts/docs_outputs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert page in module.pages()
    assert f'"{page.relative_to(ROOT / "docs")}"' in (ROOT / "zensical.toml").read_text()
    last = page.read_text().rstrip().splitlines()[-1]
    assert re.match(r"© \d{4} ictdesign\.dev · CC BY 4\.0", last)
    if page.parent.name in VENDOR_GUIDES:
        assert "not written, reviewed or endorsed by" in last
    index = page.parent / "index.md"
    if page != index:
        assert f"({page.name})" in index.read_text()


def test_design_guides_print_no_raw_objects():
    """A call in a loop prints what it returns, such as a long ``PlacedRack(...)`` for each rack:
    the example gives it to ``_`` instead."""
    raw = [
        f"{page.relative_to(ROOT)}:{number}"
        for page in sorted(GUIDES.rglob("*.md"))
        for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1)
        if re.match(r"[A-Z]\w+\(\w+=", line)
    ]
    assert not raw, f"These lines show an object, not a result: {raw}"


def test_old_links_to_a_reference_sheet_still_work():
    """The sheets were listed on ``/resources/`` until 0.6.1: that page sends an anchor it does
    not have to the Reference sheets page, and the sheet files keep their addresses."""
    landing = (ROOT / "docs/resources/index.md").read_text()
    assert 'location.replace("reference-sheets/" + location.hash)' in landing
    sheets = (ROOT / "docs/resources/reference-sheets.md").read_text()
    assert "](sheets/bend-radius-letter.pdf)" in sheets


def test_api_reference_is_up_to_date():
    script = ROOT / "scripts" / "docs_reference.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True,
                            text=True)  # fmt: skip
    assert result.returncode == 0, result.stdout


def test_release_notes_come_from_the_changelog():
    sys.path.insert(0, str(ROOT / "scripts"))
    from release_notes import notes

    text = "# Changelog\n\n## 0.2.0 (2026-01-02)\n\n### Added\n- B\n\n## 0.1.0 (2026-01-01)\n- A\n"
    assert notes("v0.2.0", text) == "### Added\n- B\n"
    assert notes("0.1.0", text) == "- A\n"
    with pytest.raises(SystemExit):
        notes("0.3.0", text)
    assert notes("0.3.1").strip()  # the real changelog has every released version


def test_docs_images_are_up_to_date():
    """The images in the docs are what the example scripts draw now
    (``python scripts/docs_images.py`` rewrites them)."""
    spec = importlib.util.spec_from_file_location("docs_images", ROOT / "scripts/docs_images.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


@pytest.mark.parametrize(
    "script",
    [
        "channel/draw_channel.py",
        "racks/cabinet_views.py",
        "floor/data_hall.py",
        "catalog/make_catalog.py",
        "blog/milestones.py",
        "blog/splice_diagrams.py",
        "blog/assemblies.py",
        "blog/drawing_engine.py",
        "blog/layers.py",
        "schematic/single_line.py",
        "schematic/from_models.py",
        "schematic/feeder.py",
        "schematic/gallery.py",
        "schematic/class3.py",
        "schematic/bonding.py",
        "schematic/backbone.py",
        "schematic/network.py",
        "schematic/crossconnect.py",
        "schematic/ai_fabric.py",
        "guides/h100_cluster.py",
        "guides/gb300_cluster.py",
        "guides/telecom_room.py",
        "guides/pon_neighborhood.py",
        "guides/animation.py",
        "capacity/plan.py",
        "floor/sample_floors.py",
        "charts/charts.py",
        "blog/visual_diff.py",
        "blog/storing_drawings.py",
    ],
)
def test_examples_run(script, tmp_path, monkeypatch):
    import runpy

    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    argv = [script, str(out / "channel.svg")] if "channel" in script else [script, str(out)]
    if "catalog" in script:
        argv = [script, str(ROOT / "examples/catalog/skus.toml"), str(out)]
    out.mkdir()
    monkeypatch.setattr("sys.argv", argv)
    code = None
    try:
        runpy.run_path(str(ROOT / "examples" / script), run_name="__main__")
    except SystemExit as exc:
        code = exc.code
    assert not code
    assert any(out.iterdir())


def test_class3_layers():
    """The Class 3 downloads show layers: a cabling view with bonding and notes switched off,
    and one PDF whose two pages share a switch per layer."""
    import importlib.util

    file = ROOT / "examples/schematic/class3.py"
    spec = importlib.util.spec_from_file_location("class3", file)
    class3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(class3)
    cabling = class3.drawings()["class3-telecom-cabling.svg"]
    assert not cabling.layer("power").visible and not cabling.layer("notes").visible
    assert cabling.layer("cabling").visible and cabling.items == class3.telecom().drawing().items
    pytest.importorskip("reportlab")
    pdf = class3.pdf()
    assert pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") == 2
    assert b"(Bonding)" in pdf and b"(Power)" in pdf


def _undocumented() -> set[str]:
    """Public modules, classes and functions with no docstring of their own."""
    import importlib
    import inspect
    import pkgutil

    import ictdesign as pkg

    found = set()
    for info in pkgutil.walk_packages(pkg.__path__, "ictdesign."):
        if any(p.startswith("_") for p in info.name.split(".")):
            continue
        m = importlib.import_module(info.name)
        if not (m.__doc__ or "").strip():
            found.add(info.name)
        for n in getattr(m, "__all__", None) or [n for n in vars(m) if not n.startswith("_")]:
            o = getattr(m, n, None)
            if not (inspect.isclass(o) or inspect.isfunction(o)) or o.__module__ != m.__name__:
                continue
            doc = (o.__doc__ or "").strip()
            if not doc or (inspect.isclass(o) and doc.startswith(o.__name__ + "(")):
                found.add(f"{m.__name__}.{n}")  # a dataclass's generated signature is not one
    return found


def test_public_objects_have_docstrings():
    """Every public module, class and function has a docstring. tests/docstring_baseline.txt
    lists the ones written before this check: document them and take them off the list, never
    add to it."""
    baseline = set((ROOT / "tests/docstring_baseline.txt").read_text().split())
    missing = _undocumented()
    new = sorted(missing - baseline)
    assert not new, "Add a docstring to: " + ", ".join(new)
    done = sorted(baseline - missing)
    assert not done, "Documented now; remove from tests/docstring_baseline.txt: " + ", ".join(done)


POSTS = sorted((ROOT / "docs/blog/posts").glob("*.md"))


def _front(post: Path) -> str:
    return post.read_text().split("---")[1]


def _milestone(post: Path) -> bool:
    return "  - Milestones" in _front(post)


def _draft(post: Path) -> bool:
    return re.search(r"^draft: true$", _front(post), re.M) is not None


PUBLISHED = [p for p in POSTS if not _draft(p)]


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_never_say_draft_false(post):
    """A new post starts as `draft: true` and is published by the pull request that removes
    that line. `draft: false` would publish the post at once, even one dated in the future,
    since Zensical lets it override `draft_if_future_date`: that put the 0.5.3 posts on the
    site days early."""
    drafts = re.findall(r"^draft:.*$", _front(post), re.M)
    assert drafts in ([], ["draft: true"]), (
        "Say `draft: true` for a draft; to publish or schedule the post, remove the line"
    )


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_published_pages_dont_link_to_drafts(page):
    """A draft is left out of the site, so a link to it from a published page breaks the
    strict build: publish the draft first, or in the same pull request."""
    if page in POSTS and _draft(page):
        return
    text = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
    unpublished = {p.resolve() for p in POSTS if _draft(p)}
    drafts = [
        target
        for target in LINK.findall(text)
        if (page.parent / target.split("#")[0]).resolve() in unpublished
    ]
    assert not drafts, f"Links to draft posts: {', '.join(drafts)}"


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_have_an_author_an_excerpt_code_and_a_category(post):
    """Every post names its authors, marks its excerpt, shows code that runs (checked above)
    and is a milestone, new feature, research, article or announcement post (see the contributing
    guide)."""
    text, front = post.read_text(), _front(post)
    authors = (ROOT / "docs/blog/.authors.yml").read_text()
    names = re.findall(r"^\s+- (\S+)$", front.split("authors:")[1].split("categories:")[0], re.M)
    assert names, "Name the post's authors in its front matter"
    assert all(f"\n  {n}:" in authors for n in names), "Add the author to docs/blog/.authors.yml"
    assert "<!-- more -->" in text, "Mark the end of the excerpt with <!-- more -->"
    assert "```pycon" in text or "```console\n$ ictutils" in text, "Show sample code that runs"
    kinds = "Milestones|New features|Research|Articles|Announcements"
    assert re.search(rf"^  - ({kinds})$", front, re.M), "Categorize the post"


def test_post_categories_are_allowed():
    """Every category a post uses is one zensical.toml allows, and every allowed one is used."""
    allowed = re.search(r"categories_allowed = \[(.*?)\]", (ROOT / "zensical.toml").read_text())
    allowed = set(re.findall(r'"([^"]+)"', allowed[1]))
    used = set()
    for post in POSTS:
        block = _front(post).split("categories:")[1]
        for line in block.splitlines()[1:]:
            if not line.startswith("  - "):
                break
            used.add(line[4:].strip())
    assert used <= allowed, f"Allow these categories in zensical.toml: {used - allowed}"
    assert allowed <= used, f"No post uses these categories: {allowed - used}"


@pytest.mark.parametrize("post", [p for p in POSTS if _milestone(p)], ids=lambda p: p.name)
def test_milestone_posts_cover_what_they_should(post):
    """A milestone post gives its objectives, what it added, sample code and drawings."""
    text = post.read_text()
    for heading in ("## Objectives", "## Sample code", "## Graphical results"):
        assert f"\n{heading}\n" in text, f"Add a {heading!r} section"
    assert re.search(r"\n## What's (in it|new)", text), "Add a section on what the milestone added"
    assert re.search(r"!\[[^\]]+\]\([^)]+\.svg\)", text), "Show a drawing made with the library"


@pytest.mark.parametrize("post", [p for p in POSTS if not _milestone(p)], ids=lambda p: p.name)
def test_feature_posts_link_to_the_documentation(post):
    """A new feature post ends with where to learn more, linking into the reference docs."""
    text = post.read_text()
    assert "\n## Learn more\n" in text, "End with a 'Learn more' section"
    learn = text.split("\n## Learn more\n")[1]
    assert re.search(r"\]\(\.\./\.\./reference/", learn), "Link to the reference documentation"


CONSOLE = re.compile(r"```console\n(.*?)```", re.S)


@pytest.mark.parametrize("post", [p for p in POSTS if "```console" in p.read_text()],
                         ids=lambda p: p.name)  # fmt: skip
def test_commands_in_the_posts_print_what_they_show(post, tmp_path, monkeypatch):
    """Each `$ ictutils ...` in a post's console blocks prints what the post shows (``...``
    stands for lines left out), and `$ echo $?` gives its exit code. A post whose commands make
    their own files runs in an empty folder, so that they don't land in the repository."""
    text = post.read_text()
    monkeypatch.chdir(tmp_path if "hall-plan --example" in text else ROOT)
    monkeypatch.setenv("COLUMNS", "100")
    run_commands(CONSOLE.findall(text))


def test_commands_in_the_takeoff_guide_print_what_they_show(tmp_path, monkeypatch):
    """The guide's commands read the sheet its own Python writes, so that runs first."""
    page = ROOT / "docs" / "howto" / "recreate-drawing.md"
    monkeypatch.chdir(tmp_path)
    text = "\n".join(PYCON.findall(page.read_text()))
    test = doctest.DocTestParser().get_doctest(text, {}, page.name, str(page), 0)
    assert doctest.DocTestRunner(optionflags=doctest.ELLIPSIS).run(test).failed == 0
    run_commands(b for b in CONSOLE.findall(page.read_text()) if "$ ictutils" in b)


def test_commands_in_the_smart_drawings_guide_print_what_they_show(tmp_path, monkeypatch):
    page = ROOT / "docs" / "howto" / "smart-drawings.md"
    monkeypatch.chdir(tmp_path)
    text = "\n".join(PYCON.findall(page.read_text()))
    test = doctest.DocTestParser().get_doctest(text, {}, page.name, str(page), 0)
    assert doctest.DocTestRunner(optionflags=doctest.ELLIPSIS).run(test).failed == 0
    run_commands(b for b in CONSOLE.findall(page.read_text()) if "$ ictutils" in b)


def test_commands_in_the_tray_study_guide_print_what_they_show(tmp_path, monkeypatch):
    """One example reads an IFC model of the hall and a file with only its cables, made here."""
    pytest.importorskip("ifcopenshell")
    from dataclasses import replace

    from ictdesign.ifc import write_ifc
    from ictdesign.routing.tray_records import example, layout_of
    from ictdesign.serialize import dumps

    monkeypatch.chdir(tmp_path)
    write_ifc(layout_of(example()), "hall.ifc")
    bare = replace(example(), width_mm=0.0, depth_mm=0.0, racks=(), trays=())
    Path("cables.json").write_text(dumps(bare), encoding="utf-8")
    page = ROOT / "docs" / "howto" / "tray-study-file.md"
    log = page.read_text().partition("```text\ndate,")[2].partition("```")[0]
    Path("closed.csv").write_text("date," + log, encoding="utf-8")
    run_commands(CONSOLE.findall(page.read_text()))


def test_commands_in_the_hall_guide_print_what_they_show(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = ROOT / "docs" / "howto" / "plan-a-hall.md"
    run_commands(CONSOLE.findall(page.read_text()))


def test_commands_in_the_hall_size_guide_print_what_they_show(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = ROOT / "docs" / "howto" / "size-a-hall.md"
    # its own Python describes the storage that a command reads
    for block in (b for b in PYCON.findall(page.read_text()) if ".save(" in b):
        test = doctest.DocTestParser().get_doctest(block, {}, page.name, str(page), 0)
        assert doctest.DocTestRunner().run(test).failed == 0
    # what it says on the way, on standard error, isn't on the page
    run_commands(c.rstrip() + "\nPlanning ...\n" if "--column-span" in c else c
                 for c in CONSOLE.findall(page.read_text()))  # fmt: skip


def test_commands_in_the_scorecard_guide_print_what_they_show(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = ROOT / "docs" / "howto" / "compare-hall-layouts.md"
    run_commands(CONSOLE.findall(page.read_text()))


@pytest.mark.parametrize("name", ["check-a-hall-against-ocp", "hall-brief", "hall-ifc",
                                  "hall-netbox", "layout-as-a-template",
                                  "validate-a-design"])  # fmt: skip
def test_commands_in_a_guide_that_makes_its_files_print_what_they_show(name, tmp_path, monkeypatch):
    """The page's own Python writes the files that its commands read."""
    if name == "hall-ifc":
        pytest.importorskip("ifcopenshell")
    page = ROOT / "docs" / "howto" / f"{name}.md"
    monkeypatch.chdir(tmp_path)
    text = "\n".join(PYCON.findall(page.read_text()))
    test = doctest.DocTestParser().get_doctest(text, {}, page.name, str(page), 0)
    assert doctest.DocTestRunner(optionflags=doctest.ELLIPSIS).run(test).failed == 0
    run_commands(CONSOLE.findall(page.read_text()))


def run_commands(blocks) -> None:
    """Run the console blocks' commands in the current folder and check what they print."""
    import contextlib
    import io
    import shlex

    from ictdesign.cli import main

    checker = doctest.OutputChecker()
    code = None
    for block in blocks:
        for command in re.split(r"^(?=\$ )", block, flags=re.M):
            if not command.strip():
                continue
            line, _, expected = command.partition("\n")
            argv = shlex.split(line.removeprefix("$ "))
            to = None
            if ">" in argv:  # ictutils ... --json > file
                argv, to = argv[: argv.index(">")], argv[-1]
            if argv == ["echo", "$?"]:
                got = f"{code}\n"
            else:
                assert argv[0] == "ictutils", f"Only ictutils commands are run: {line}"
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(argv[1:], out=out, err=err)
                if to:
                    Path(to).write_text(out.getvalue(), encoding="utf-8")
                    continue
                got = out.getvalue() + err.getvalue()
            assert checker.check_output(expected, got, doctest.ELLIPSIS), (
                f"{line}\n--- expected ---\n{expected}--- got ---\n{got}"
            )


def test_every_milestone_has_a_post():
    """Each released minor version (x.y.0) ends a milestone, and has a post on the blog."""
    released = re.findall(
        r"^## (\d+)\.(\d+)\.0 \(\d{4}-", (ROOT / "CHANGELOG.md").read_text(), re.M
    )
    slugs = {
        re.search(r"^slug: (\S+)$", p.read_text(), re.M).group(1)
        for p in PUBLISHED
        if _milestone(p)
    }
    missing = [f"{a}.{b}" for a, b in released if not any(s.startswith(f"{a}-{b}-") for s in slugs)]
    assert not missing, f"Write a milestone post for {', '.join(missing)} in docs/blog/posts/"


LINK = re.compile(r"\]\(([^)\s]+)\)")
SHEET_DOWNLOADS = (ROOT / "docs" / "resources" / "sheets").resolve()


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_internal_links_resolve(page):
    """Every relative link in a hand-written page points at a file that exists (the strict docs
    build also checks anchors). The reference sheet downloads are drawn by the docs build
    (``scripts/refsheet_data.py --downloads``), not kept in git, so links to them are left to
    the build."""
    text = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
    broken = []
    for target in LINK.findall(text):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        path = target.split("#")[0]
        if path and (page.parent / path).resolve().is_relative_to(SHEET_DOWNLOADS):
            continue
        if path and not (page.parent / path).exists():
            broken.append(target)
    assert not broken, f"Broken links: {', '.join(broken)}"


def _date(post: Path) -> str:
    """The post's date, or its `created` date when it has an `updated` one too."""
    front = _front(post)
    found = re.search(r"^date: (\S+)$", front, re.M)
    return (found or re.search(r"^  created: (\S+)$", front, re.M)).group(1)


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_link_only_to_posts_dated_at_or_before_them(post):
    """A post dated in the future stays off the site until its date, so a post that links to
    a later one not yet out breaks the strict build the day it goes live. Links to posts
    already out are fine, whatever their dates."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    text = re.sub(r"```.*?```", "", post.read_text(), flags=re.S)
    later = []
    for target in LINK.findall(text):
        path = (post.parent / target.split("#")[0]).resolve()
        linked = next((p for p in POSTS if p.resolve() == path), None)
        if linked is not None and _date(linked) > max(_date(post), now):
            later.append(target)
    assert not later, f"Links to posts dated after this one: {', '.join(later)}"


def _tags(post: Path) -> list[str]:
    front = _front(post)
    if "\ntags:\n" not in front:
        return []
    return re.findall(r"^  - (\S+)$", front.split("\ntags:\n")[1], re.M)


PACKAGES = sorted(
    [p.name for p in (ROOT / "src/ictdesign").iterdir() if (p / "__init__.py").exists()] + ["cli"]
)


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_are_tagged_with_their_packages(post):
    """Every post carries a tag for each package it shows, named as the package is."""
    tags = _tags(post)
    assert tags, "Tag the post with the packages it's about (see the contributing guide)"
    unknown = sorted(set(tags) - set(PACKAGES))
    assert not unknown, f"Not a package: {', '.join(unknown)}; tags are {', '.join(PACKAGES)}"


def test_every_package_has_a_post_or_is_on_the_list():
    """docs/blog/tags.md lists the packages without a post; a package leaves that list with its
    first post, and zensical.toml allows exactly the packages as tags."""
    tagged = {t for p in PUBLISHED for t in _tags(p)}
    page = (ROOT / "docs/blog/tags.md").read_text()
    listed = set(re.findall(r"^\| `(\w+)` \|", page.split("## Still to write")[1], re.M))
    assert not listed & tagged, f"Has a post now; take off the list: {sorted(listed & tagged)}"
    missing = sorted(set(PACKAGES) - tagged - listed)
    assert not missing, f"No post: add to the 'Still to write' list: {', '.join(missing)}"
    allowed = re.search(r"tags_allowed = \[(.*?)\]", (ROOT / "zensical.toml").read_text(), re.S)
    assert sorted(re.findall(r'"(\w+)"', allowed.group(1))) == PACKAGES


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_snippets_are_intact(page):
    """A formatter can split `--8<--` in a python block; keep such blocks in fmt:off/on."""
    assert "--8 <" not in page.read_text(), "Restore '--8<--' and wrap the block in fmt:off/on"


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_have_a_description_and_a_link_card(post):
    """Every post has a description and a 1200 × 630 px link preview card that credits
    ictdesign.dev, drawn by ``python scripts/docs_cards.py`` (see the contributing guide)."""
    from PIL import Image

    front = _front(post)
    description = re.search(r'^description: "(.+)"$', front, re.M)
    assert description, 'Give the post a one-line description: "..." in its front matter'
    assert 40 <= len(description.group(1)) <= 220, "Keep the description to a sentence or two"
    slug = re.search(r"^slug: (\S+)$", front, re.M).group(1)
    card = ROOT / "docs/blog/images/cards" / f"{slug}.png"
    assert card.exists(), "Draw the post's card: uv run python scripts/docs_cards.py"
    with Image.open(card) as img:
        assert img.size == (1200, 630)
        assert img.text["Author"] == "ictdesign.dev"
        assert img.text["Copyright"].endswith("ictdesign.dev · CC BY 4.0")
        assert img.text["Title"] in post.read_text().replace("`", "")


def test_blog_lists_show_release_cards():
    """The theme's post excerpt is overridden so a release post (one with highlights) shows
    its release card in the blog's index, category and archive pages, linked to the post, and
    the page content is overridden so the post itself shows it under its title."""
    partial = (ROOT / "overrides/partials/post.html").read_text()
    assert "post.meta.highlights" in partial
    assert "'blog/images/cards/' ~ post.meta.slug ~ '.png'" in partial
    assert 'href="{{ post.url | url }}"' in partial and "alt=" in partial
    # and each release post shows it under its title
    content = (ROOT / "overrides/partials/content.html").read_text()
    assert "meta.highlights" in content and '"</h1>" ~ card' in content


def test_pages_have_open_graph_tags():
    """The theme override gives every page Open Graph and Twitter tags, with an absolute image
    URL: a post's own card, else the site's."""
    template = (ROOT / "overrides/main.html").read_text()
    config = (ROOT / "zensical.toml").read_text()
    assert 'custom_dir = "overrides"' in config
    assert 'site_url = "https://' in config
    for tag in ("og:title", "og:description", "og:image", "og:url", "twitter:card"):
        assert f'"{tag}"' in template
    assert '"blog/images/cards/" ~ meta.slug ~ ".png"' in template
    assert (ROOT / "docs/images/card.png").exists()


def test_howto_list_is_up_to_date():
    """The how-to list on ``docs/howto/index.md`` is written from each guide's front matter
    (``python scripts/docs_indexes.py`` rewrites it)."""
    result = subprocess.run([sys.executable, str(ROOT / "scripts/docs_indexes.py"), "--check"],
                            capture_output=True, text=True)  # fmt: skip
    assert result.returncode == 0, result.stdout


def test_howto_guides_have_the_same_groups_on_the_index_and_in_the_navigation():
    """A reader finds a guide under the same discipline on ``docs/howto/index.md`` and in the
    navigation, and every guide is under exactly one."""
    index = (ROOT / "docs/howto/index.md").read_text(encoding="utf-8")
    listed = index.split("<!-- how-to list: start")[1].split("<!-- how-to list: end")[0]
    on_index = [
        # The heading's name comes after its icon.
        (name.split(": ")[-1], re.findall(r"^- \[.*?\]\((\S+\.md)\):", part, re.M))
        for part in listed.split("\n## ")[1:]
        for name in [part.split("\n", 1)[0]]
    ]
    config = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))
    [tab] = [item["Guides"] for item in config["project"]["nav"]
             if isinstance(item, dict) and "Guides" in item]  # fmt: skip
    [guides] = [item["How-to guides"] for item in tab
                if isinstance(item, dict) and "How-to guides" in item]  # fmt: skip
    in_nav = [
        (name, [path.removeprefix("howto/") for g in group for path in g.values()])
        for section in guides if isinstance(section, dict)
        for name, group in section.items()
    ]  # fmt: skip
    assert on_index == in_nav
    files = sorted(f for _, group in in_nav for f in group)
    assert files == sorted(p.name for p in (ROOT / "docs/howto").glob("*.md")
                           if p.name != "index.md")  # fmt: skip


def test_still_to_write_lists_the_packages_without_a_post():
    """``scripts/docs_indexes.py`` writes the tags page's table from the published posts' tags,
    so a package drops off it with its first post and a new one joins it with no edit there."""
    spec = importlib.util.spec_from_file_location("docs_indexes", ROOT / "scripts/docs_indexes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.packages() == PACKAGES
    assert module.tagged() == {t for p in PUBLISHED for t in _tags(p)}
    assert set(module.PROPOSED) <= set(PACKAGES)
