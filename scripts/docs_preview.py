"""Build the preview copy of the docs site, with draft and future-dated blog posts, at /preview/.

    uv run zensical build --clean --strict    # the live site, in site/
    uv run python scripts/docs_preview.py     # then the preview, in site/preview/

A post with ``draft: true``, or dated in the future, is left out of the live site, so its URL
there is a 404 until it's published. The preview builds the same docs with those posts in, so
a post can be read at its address with ``/preview/`` in front before it goes live. The preview
is public to anyone with the address, as the post's text already is in the repository, but
every page carries ``noindex``, it has no sitemap, and the live site doesn't link to it. Each
page shows a banner saying it's a preview. The Docs workflow runs this on every deploy."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "zensical.toml"
PREVIEW_CONFIG = ROOT / "zensical.preview.toml"  # generated, and ignored by git
SITE_DIR = "site/preview"
ROBOTS = '<meta name="robots" content="noindex, nofollow">'
BANNER = (
    '<div style="background:#b45309;color:#fff;font:600 0.8rem/1.6 sans-serif;'
    'padding:0.4rem 1rem;text-align:center">Preview, with draft and scheduled blog posts: '
    'not the published site. <a style="color:#fff;text-decoration:underline" '
    'href="https://www.ictdesign.dev/">Go to ictdesign.dev</a></div>'
)
BLOG_HEADER = "[project.plugins.blog]"
LLMS_HEADER = "[project.plugins.llmstxt]"
BLOG_DRAFT_RE = re.compile(r"^(draft|draft_on_serve|draft_if_future_date)\s*=.*$")


def preview_config(text: str) -> str:
    """``zensical.toml``'s text, changed to build the preview: drafts and future-dated posts in,
    under ``/preview/``, into ``site/preview``."""
    lines = text.splitlines()
    site_url = [i for i, line in enumerate(lines) if line.startswith("site_url = ")]
    blog = [i for i, line in enumerate(lines) if line.strip() == BLOG_HEADER]
    if len(site_url) != 1 or len(blog) != 1:
        raise ValueError(f"expected one site_url and one {BLOG_HEADER} in the config")
    url = lines[site_url[0]].split("=", 1)[1].strip().strip('"').rstrip("/")
    lines[site_url[0]] = f'site_url = "{url}/preview/"\nsite_dir = "{SITE_DIR}"'
    out = []
    in_blog = False
    for line in lines:
        if line.startswith("["):
            in_blog = line.strip() == BLOG_HEADER
        if in_blog and BLOG_DRAFT_RE.match(line):
            continue  # the preview's own settings replace the live site's
        out.append(line)
        if line.strip() == BLOG_HEADER:
            out += ["draft = true", "draft_if_future_date = false"]
        if line.strip() == LLMS_HEADER:
            out.append("enabled = false")  # a Markdown page can't carry noindex
    return "\n".join(out) + "\n"


def mark_page(html: str) -> str:
    """A page's HTML with ``noindex`` in its head and the preview banner at the top of its body."""
    html = html.replace("<head>", f"<head>\n{ROBOTS}", 1)
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + BANNER, html, count=1)


def mark_site(site: Path) -> int:
    """Mark every page in ``site`` and remove its sitemap; returns the number of pages."""
    pages = sorted(site.rglob("*.html"))
    for page in pages:
        page.write_text(mark_page(page.read_text(encoding="utf-8")), encoding="utf-8")
    for sitemap in site.glob("sitemap.xml*"):
        sitemap.unlink()
    return len(pages)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    PREVIEW_CONFIG.write_text(preview_config(CONFIG.read_text(encoding="utf-8")), "utf-8")
    try:
        build = [
            sys.executable,
            "-m",
            "zensical",
            "build",
            "--clean",
            "--config-file",
            str(PREVIEW_CONFIG),
        ]
        subprocess.run(build, cwd=ROOT, check=True)
    finally:
        PREVIEW_CONFIG.unlink()
    count = mark_site(ROOT / SITE_DIR)
    print(f"Preview: {count} pages in {SITE_DIR}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
