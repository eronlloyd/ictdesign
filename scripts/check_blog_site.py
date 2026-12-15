"""Fail when the built live site shows a blog post that isn't out yet.

    uv run zensical build --clean --strict    # the live site, in site/
    uv run python scripts/check_blog_site.py  # then this check

A post is out once it has no ``draft: true`` and its ``date`` has come, by the clock of the
machine that runs this (UTC on the runners, as for the build). This looks for each post that
isn't out in every page, feed, sitemap and search index of ``site/``, leaving out the
``site/preview/`` copy, which shows them on purpose. The Docs workflow runs it after the strict
build, before anything deploys.

Zensical keeps an unpublished post out only while its front matter leaves ``draft`` unset or
says ``draft: true``: a post that says ``draft: false`` is published at once, even with a future
date, since that overrides ``draft_if_future_date``. This check catches that, and any other
change to how the build treats drafts."""

import argparse
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "docs/blog/posts"
SITE_DIR = ROOT / "site"
PREVIEW = "preview"
QUOTES = "\"'"
SUFFIXES = {".html", ".xml", ".json", ".txt"}


def front_matter(text: str) -> str:
    """The front matter of a post's Markdown text, without its ``---`` lines."""
    parts = text.split("---", 2)
    return parts[1] if len(parts) == 3 and not parts[0].strip() else ""


def post_info(text: str) -> tuple[str, datetime, bool]:
    """A post's URL path under the site (``blog/2026/12/21/physical-channel``), its date and
    whether it's marked ``draft: true``. The path follows ``post_url_format = "{date}/{slug}"``
    in ``zensical.toml``."""
    front = front_matter(text)
    date = re.search(r"^date:[ \t]*(\S+)", front, re.M) or re.search(
        r"^date:\s*\n\s+created:\s*(\S+)", front, re.M
    )
    slug = re.search(r"^slug:[ \t]*(\S+)", front, re.M)
    if date is None or slug is None:
        raise ValueError("a post needs a date and a slug in its front matter")
    when = datetime.fromisoformat(date.group(1).strip(QUOTES))
    if when.tzinfo is not None:
        when = when.astimezone(UTC).replace(tzinfo=None)
    path = f"blog/{when:%Y/%m/%d}/{slug.group(1).strip(QUOTES)}"
    draft = re.search(r"^draft:\s*true\s*$", front, re.M) is not None
    return path, when, draft


def unpublished(posts: list[Path], now: datetime) -> dict[str, str]:
    """The URL path of each post that isn't out at ``now`` (naive UTC), with the reason."""
    out = {}
    for post in posts:
        path, when, draft = post_info(post.read_text(encoding="utf-8"))
        if draft:
            out[path] = f"{post.name} is a draft"
        elif when > now:
            out[path] = f"{post.name} is dated {when:%Y-%m-%dT%H:%M}, after {now:%Y-%m-%dT%H:%M}"
    return out


def leaks(site: Path, paths: dict[str, str]) -> list[str]:
    """Each place in ``site`` (but not its preview copy) that shows one of ``paths``."""
    found = []
    for path, reason in sorted(paths.items()):
        if (site / path).exists():
            found.append(f"{path}/ is in the site: {reason}")
    pattern = re.compile("|".join(re.escape(p + "/") for p in sorted(paths)) or r"(?!)")
    for file in sorted(site.rglob("*")):
        rel = file.relative_to(site)
        if rel.parts and rel.parts[0] == PREVIEW:
            continue
        if not file.is_file() or file.suffix not in SUFFIXES:
            continue
        for path in sorted(
            set(pattern.findall(file.read_text(encoding="utf-8", errors="replace")))
        ):
            found.append(f"{rel} links to {path}: {paths[path[:-1]]}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=SITE_DIR, help="the built site (site/)")
    parser.add_argument("--posts", type=Path, default=POSTS_DIR, help="the posts' Markdown")
    parser.add_argument(
        "--now",
        type=datetime.fromisoformat,
        default=None,
        help="the time to check at, in UTC (default: now)",
    )
    args = parser.parse_args(argv)
    if not (args.site / "index.html").exists():
        print(f"No built site in {args.site}: run `zensical build` first", file=sys.stderr)
        return 2
    now = args.now or datetime.now(UTC).replace(tzinfo=None)
    paths = unpublished(sorted(args.posts.glob("*.md")), now)
    found = leaks(args.site, paths)
    for line in found:
        print(line, file=sys.stderr)
    if found:
        print(f"{len(found)} place(s) show posts that aren't out yet", file=sys.stderr)
        return 1
    print(f"Blog: none of the {len(paths)} unpublished post(s) are in {args.site}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
