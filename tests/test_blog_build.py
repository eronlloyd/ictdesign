"""Unpublished blog posts stay out of the built site.

These build a small site with Zensical, using the blog and tags settings of the real
``zensical.toml``, from posts written for each case: drafts, posts dated in the future in each
form a date can take, posts minutes either side of the build (as at the daily 09:15 UTC
build), time zones, and front matter Zensical refuses. Each test says what it guards.

They need the docs dependencies (``uv sync --group docs``), so they skip without them; the
Docs workflow runs them before every build."""

import importlib.util
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("zensical")

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_blog_site = _load("check_blog_site")
docs_preview = _load("docs_preview")

CONFIG = (ROOT / "zensical.toml").read_text(encoding="utf-8")
NOW = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
# Room for the build to run between NOW and Zensical reading its clock.
MARGIN = timedelta(minutes=10)


def _iso(when: datetime) -> str:
    return f"{when:%Y-%m-%dT%H:%M:%S}"


# Each case: the date and draft lines of a post's front matter, and whether the post is out.
HIDDEN = {
    "draft-past": f"date: {_iso(NOW - timedelta(days=1))}\ndraft: true",
    "draft-future": f"date: {_iso(NOW + timedelta(days=2))}\ndraft: true",
    "future-datetime": f"date: {_iso(NOW + timedelta(days=2))}",
    "future-date-only": f"date: {NOW + timedelta(days=2):%Y-%m-%d}",
    "future-quoted": f'date: "{_iso(NOW + timedelta(days=2))}"',
    "future-space": f"date: {NOW + timedelta(days=2):%Y-%m-%d %H:%M:%S}",
    "future-created": f"date:\n  created: {_iso(NOW + timedelta(days=2))}",
    "future-utc-z": f"date: {_iso(NOW + timedelta(hours=2))}Z",
    # A post at 09:30 isn't out at the 09:15 build.
    "minutes-ahead": f"date: {_iso(NOW + MARGIN)}",
}
SHOWN = {
    "past": f"date: {_iso(NOW - timedelta(days=1))}",
    # A post at 09:00 is out at the 09:15 build.
    "minutes-ago": f"date: {_iso(NOW - MARGIN)}",
    # Midnight UTC today.
    "today-date-only": f"date: {NOW:%Y-%m-%d}",
    # Later today on the clock of a zone east of UTC, but already past in UTC.
    "past-in-utc": f"date: {_iso(NOW + timedelta(hours=2))}+05:00",
    "past-created": f"date:\n  created: {_iso(NOW - timedelta(days=1))}\n  updated: {_iso(NOW)}",
}


def _blog_config() -> str:
    """The real config's site_url and blog and tags sections, for a site of only a blog."""
    sections = re.split(r"(?m)^(?=\[)", CONFIG)
    kept = [
        s for s in sections if s.startswith(("[project.plugins.blog]", "[project.plugins.tags]"))
    ]
    assert len(kept) == 2, "zensical.toml needs [project.plugins.blog] and [project.plugins.tags]"
    url = tomllib.loads(CONFIG)["project"]["site_url"]
    return f'[project]\nsite_name = "blog"\nsite_url = "{url}"\n\n' + "".join(kept)


def _post(slug: str, front: str) -> str:
    return (
        f"---\n{front}\nslug: {slug}\ncategories:\n  - Progress\ntags:\n  - cabling\n---\n\n"
        f"# Post {slug}\n\nThe text of {slug}.\n\n<!-- more -->\n\nMore of {slug}.\n"
    )


def _write_docs(root: Path, posts: dict[str, str], config: str) -> None:
    posts_dir = root / "docs/blog/posts"
    posts_dir.mkdir(parents=True)
    (root / "docs/index.md").write_text("# Home\n", encoding="utf-8")
    (root / "docs/blog/index.md").write_text("# Blog\n", encoding="utf-8")
    (root / "docs/blog/tags.md").write_text("# Tags\n\n<!-- material/tags -->\n", "utf-8")
    for slug, front in posts.items():
        (posts_dir / f"{slug}.md").write_text(_post(slug, front), encoding="utf-8")
    (root / "zensical.toml").write_text(config, encoding="utf-8")


def _build(root: Path, config: str = "zensical.toml") -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "zensical", "build", "--clean", "--config-file", config]
    return subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)


def _site_files(site: Path) -> dict[Path, str]:
    """Every page, sitemap, feed and search index in ``site``, by path, leaving out /preview/."""
    return {
        f.relative_to(site): f.read_text(encoding="utf-8", errors="replace")
        for f in site.rglob("*")
        if f.is_file()
        and f.suffix in {".html", ".xml", ".json", ".txt"}
        and f.relative_to(site).parts[0] != "preview"
    }


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("blog")
    _write_docs(root, HIDDEN | SHOWN, _blog_config())
    result = _build(root)
    assert result.returncode == 0, result.stderr
    return root


@pytest.mark.parametrize("slug", sorted(HIDDEN))
def test_unpublished_post_is_nowhere_in_the_site(site, slug):
    """Guards: a draft or a post dated after the build never reaches a page, the blog index,
    an archive, category or tag page, the sitemap or the search index, in any date form."""
    found = [str(path) for path, text in _site_files(site / "site").items() if slug in text]
    assert not found, f"{slug} is in {', '.join(found)}"
    assert not list((site / "site/blog").rglob(slug))


@pytest.mark.parametrize("slug", sorted(SHOWN))
def test_published_post_is_in_the_index_sitemap_and_search(site, slug):
    """Guards the other side: a post whose date has come is out, so the date check doesn't
    hold back posts at the daily build or misread a time zone."""
    files = _site_files(site / "site")
    assert slug in files[Path("blog/index.html")]
    assert slug in files[Path("sitemap.xml")]
    assert slug in files[Path("search.json")]
    assert list((site / "site/blog").rglob(slug))


def test_check_blog_site_agrees_with_zensical(site):
    """Guards scripts/check_blog_site.py: for every case it calls a post unpublished exactly
    when Zensical leaves it out, and finds nothing to report in this site."""
    posts = sorted((site / "docs/blog/posts").glob("*.md"))
    paths = check_blog_site.unpublished(posts, NOW)
    assert {p.rsplit("/", 1)[1] for p in paths} == set(HIDDEN)
    assert check_blog_site.leaks(site / "site", paths) == []


def test_draft_false_publishes_a_future_post(tmp_path):
    """Guards why posts never say `draft: false`: Zensical lets it override
    `draft_if_future_date` and publishes the post at once, which put the 0.5.3 posts on the
    site days early. check_blog_site.py catches it. If Zensical changes this, this test fails:
    then the rule in tests/test_docs.py can be relaxed."""
    future = {"scheduled": f"date: {_iso(NOW + timedelta(days=2))}\ndraft: false"}
    _write_docs(tmp_path, future, _blog_config())
    assert _build(tmp_path).returncode == 0
    assert list((tmp_path / "site/blog").rglob("scheduled"))
    paths = check_blog_site.unpublished(sorted((tmp_path / "docs/blog/posts").glob("*.md")), NOW)
    assert any("scheduled" in leak for leak in check_blog_site.leaks(tmp_path / "site", paths))


@pytest.mark.parametrize("value", ["yes", '"true"', "True", "1"])
def test_build_refuses_a_draft_that_isnt_true_or_false(tmp_path, value):
    """Guards against a draft key that reads as a draft but isn't: Zensical stops the build on
    anything but a YAML boolean, so a typo can't publish a post."""
    _write_docs(
        tmp_path, {"odd": f"date: {_iso(NOW - timedelta(days=1))}\ndraft: {value}"}, _blog_config()
    )
    result = _build(tmp_path)
    assert result.returncode != 0
    assert "draft must be a Boolean" in result.stderr


def test_preview_shows_every_post_marked_noindex_without_a_sitemap(tmp_path):
    """Guards scripts/docs_preview.py: the preview has the unpublished posts, every page of it
    says noindex and shows the banner, it has no sitemap, and the live site beside it still
    has none of the unpublished posts and doesn't name /preview/. The live site is built
    first and the preview into it, as the Docs workflow does."""
    site = tmp_path
    _write_docs(site, HIDDEN | SHOWN, _blog_config())
    assert _build(site).returncode == 0
    preview = site / "zensical.preview.toml"
    preview.write_text(docs_preview.preview_config(_blog_config()), encoding="utf-8")
    try:
        result = _build(site, preview.name)
    finally:
        preview.unlink()
    assert result.returncode == 0, result.stderr
    out = site / docs_preview.SITE_DIR
    docs_preview.mark_site(out)
    for slug in HIDDEN | SHOWN:
        assert list((out / "blog").rglob(slug)), f"{slug} isn't in the preview"
    pages = list(out.rglob("*.html"))
    assert pages
    for page in pages:
        html = page.read_text(encoding="utf-8")
        assert docs_preview.ROBOTS in html, f"{page} isn't noindex"
        assert docs_preview.BANNER in html, f"{page} has no preview banner"
    assert not list(out.glob("sitemap*"))
    live = _site_files(site / "site")
    assert not any("/preview/" in text for text in live.values())
    for slug in HIDDEN:
        assert not any(slug in text for text in live.values())
