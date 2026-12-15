"""The settings that keep unpublished blog posts off the live site, in zensical.toml and the
Docs workflow. Each test says what it guards."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOG = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))["project"]["plugins"][
    "blog"
]
WORKFLOW = (ROOT / ".github/workflows/docs.yml").read_text(encoding="utf-8")


def test_future_posts_are_left_out():
    """Guards scheduling: without `draft_if_future_date = true` every scheduled post is
    published at once."""
    assert BLOG.get("draft_if_future_date") is True


def test_drafts_are_not_included():
    """Guards drafts: Zensical's `draft = true` means include drafts in the build (as in
    Material for MkDocs), so the live config never sets it, nor `draft_on_serve` (which only
    affects `zensical serve`)."""
    assert "draft" not in BLOG
    assert "draft_on_serve" not in BLOG


def test_post_urls_are_what_check_blog_site_expects():
    """Guards scripts/check_blog_site.py, which works out each post's address as
    blog/<yyyy>/<mm>/<dd>/<slug>: change both together."""
    assert BLOG.get("blog_dir") == "blog"
    assert BLOG.get("post_url_format") == "{date}/{slug}"
    assert "post_url_date_format" not in BLOG


def _steps(job: str) -> list[str]:
    body = WORKFLOW.split(f"\n  {job}:\n", 1)[1]
    body = re.split(r"\n  \w[\w-]*:\n", body, maxsplit=1)[0]
    return re.findall(r"^\s+- (?:if: .*\n\s+)?(?:continue-on-error: .*\n\s+)?(.+)$", body, re.M)


def test_docs_workflow_checks_the_site_before_deploying():
    """Guards the order of the Docs build: the blog tests, the strict build, the check of the
    built site, then the preview into site/preview/ and the upload, so a site that shows an
    unpublished post never deploys."""
    steps = _steps("build")
    order = [
        "tests/test_blog_build.py",
        "zensical build --clean --strict",
        "scripts/check_blog_site.py",
        "scripts/docs_preview.py",
        "upload-pages-artifact",
    ]
    where = [next(i for i, step in enumerate(steps) if key in step) for key in order]
    assert where == sorted(where), steps


def test_docs_workflow_publishes_scheduled_posts_daily_and_checks_the_live_site():
    """Guards the schedule (posts go out with the 09:15 UTC build after their date) and the
    smoke check of the live site after each deploy."""
    assert 'cron: "15 9 * * *"' in WORKFLOW
    assert "needs: deploy" in WORKFLOW.split("\n  smoke:\n", 1)[1]
    assert "check_blog_site.py --live https://www.ictdesign.dev/" in WORKFLOW
