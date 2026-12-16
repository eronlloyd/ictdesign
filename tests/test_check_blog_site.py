"""Tests for scripts/check_blog_site.py, which keeps unpublished posts off the built site."""

import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "check_blog_site", ROOT / "scripts/check_blog_site.py"
)
check_blog_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_blog_site)

NOW = datetime(2026, 12, 15, 15, 0)


def _post(folder: Path, name: str, front: str) -> Path:
    path = folder / name
    path.write_text(f"---\n{front}---\n\n# Title\n", encoding="utf-8")
    return path


def _posts(folder: Path) -> list[Path]:
    folder.mkdir()
    return [
        _post(folder, "out.md", "date: 2026-12-13T09:00:00\nslug: out\n"),
        _post(folder, "nested.md", "date:\n  created: 2026-12-07T14:00:00\nslug: nested\n"),
        _post(folder, "later.md", "date: 2026-12-21T09:00:00\nslug: later\n"),
        _post(folder, "draft.md", "date: 2026-12-01T09:00:00\nslug: draft\ndraft: true\n"),
        _post(folder, "today.md", "date: 2026-12-15T15:01:00\nslug: today\n"),
    ]


def test_post_info_reads_the_url_date_and_draft():
    text = "---\ndate:\n  created: 2026-12-07T14:00:00\nslug: ictutils\ndraft: true\n---\n"
    path, when, draft = check_blog_site.post_info(text)
    assert path == "blog/2026/12/07/ictutils"
    assert when == datetime(2026, 12, 7, 14, 0)
    assert draft


def test_unpublished_holds_drafts_and_posts_dated_after_now(tmp_path):
    paths = check_blog_site.unpublished(_posts(tmp_path / "posts"), NOW)
    assert sorted(paths) == [
        "blog/2026/12/01/draft",
        "blog/2026/12/15/today",
        "blog/2026/12/21/later",
    ]


def test_a_draft_false_post_dated_later_is_still_unpublished(tmp_path):
    """`draft: false` doesn't make a future post out: the check goes by the date."""
    folder = tmp_path / "posts"
    folder.mkdir()
    post = _post(folder, "p.md", "date: 2026-12-21T09:00:00\nslug: p\ndraft: false\n")
    assert list(check_blog_site.unpublished([post], NOW)) == ["blog/2026/12/21/p"]


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "blog/2026/12/13/out").mkdir(parents=True)
    (site / "index.html").write_text('<a href="blog/2026/12/13/out/">Out</a>', encoding="utf-8")
    return site


def test_main_passes_a_site_without_unpublished_posts(tmp_path, capsys):
    _posts(tmp_path / "posts")
    site = _site(tmp_path)
    (site / "preview/blog/2026/12/21/later").mkdir(parents=True)
    (site / "preview/sitemap.xml").write_text("blog/2026/12/21/later/", encoding="utf-8")
    args = ["--site", str(site), "--posts", str(tmp_path / "posts"), "--now", NOW.isoformat()]
    assert check_blog_site.main(args) == 0
    assert "none of the" in capsys.readouterr().out


def test_main_fails_on_a_future_post_in_the_site(tmp_path, capsys):
    _posts(tmp_path / "posts")
    site = _site(tmp_path)
    (site / "blog/2026/12/21/later").mkdir(parents=True)
    (site / "sitemap.xml").write_text("<loc>https://x/blog/2026/12/21/later/</loc>", "utf-8")
    args = ["--site", str(site), "--posts", str(tmp_path / "posts"), "--now", NOW.isoformat()]
    assert check_blog_site.main(args) == 1
    err = capsys.readouterr().err
    assert "blog/2026/12/21/later/ is in the site" in err
    assert "sitemap.xml links to blog/2026/12/21/later/" in err


def test_main_needs_a_built_site(tmp_path):
    _posts(tmp_path / "posts")
    args = [
        "--site",
        str(tmp_path / "none"),
        "--posts",
        str(tmp_path / "posts"),
        "--now",
        NOW.isoformat(),
    ]
    assert check_blog_site.main(args) == 2


def _fake_site(pages: dict[str, tuple[int, str]]):
    def get(url: str) -> tuple[int, str]:
        return pages.get(url, (404, ""))

    return get


def test_live_leaks_passes_a_site_that_404s_unpublished_posts():
    paths = {"blog/2026/12/21/later": "later.md is dated later"}
    get = _fake_site(
        {
            "https://x.dev/sitemap.xml": (200, "<loc>https://x.dev/blog/2026/12/13/out/</loc>"),
            "https://x.dev/search.json": (200, '{"items": []}'),
        }
    )
    assert check_blog_site.live_leaks("https://x.dev", paths, get) == []


def test_live_leaks_finds_a_live_post_and_its_sitemap_entry():
    paths = {"blog/2026/12/21/later": "later.md is dated later"}
    get = _fake_site(
        {
            "https://x.dev/blog/2026/12/21/later/": (200, "<html>"),
            "https://x.dev/sitemap.xml": (200, "<loc>https://x.dev/blog/2026/12/21/later/</loc>"),
            "https://x.dev/search.json": (500, ""),
        }
    )
    found = check_blog_site.live_leaks("https://x.dev/", paths, get)
    assert found == [
        "https://x.dev/blog/2026/12/21/later/ answers 200, not 404: later.md is dated later",
        "https://x.dev/sitemap.xml names blog/2026/12/21/later/: later.md is dated later",
        "https://x.dev/search.json answers 500, not 200",
    ]


def test_live_leaks_needs_https():
    with pytest.raises(ValueError, match="https"):
        check_blog_site.live_leaks("http://x.dev", {}, _fake_site({}))
