"""Fail when the built live site shows a blog post that isn't out yet.

    uv run zensical build --clean --strict    # the live site, in site/
    uv run python scripts/check_blog_site.py  # then this check

    uv run python scripts/check_blog_site.py --live https://www.ictdesign.dev/  # after deploying

A post is out once it has no ``draft: true`` and its ``date`` has come, by the clock of the
machine that runs this (UTC on the runners, as for the build). This looks for each post that
isn't out in every page, feed, sitemap and search index of ``site/``, leaving out the
``site/preview/`` copy, which shows them on purpose. The Docs workflow runs it after the strict
build, before anything deploys.

Zensical keeps an unpublished post out only while its front matter leaves ``draft`` unset or
says ``draft: true``: a post that says ``draft: false`` is published at once, even with a future
date, since that overrides ``draft_if_future_date``. This check catches that, and any other
change to how the build treats drafts.

With ``--live``, it checks the deployed site instead: each post that isn't out must answer 404,
and the live sitemap and search index must not name it. The Docs workflow runs that after each
deploy, retrying while the CDN still serves the pages it had before."""

import argparse
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "docs/blog/posts"
SITE_DIR = ROOT / "site"
PREVIEW = "preview"
QUOTES = "\"'"
SUFFIXES = {".html", ".md", ".xml", ".json", ".txt"}


def front_matter(text: str) -> str:
    """The front matter of a post's Markdown text, without its ``---`` lines."""
    parts = text.split("---", 2)
    return parts[1] if len(parts) == 3 and not parts[0].strip() else ""


def post_info(text: str) -> tuple[str, datetime, bool]:
    """A post's URL path under the site (``blog/2026/12/21/physical-channel``), its date and
    whether it's marked ``draft: true``. The path follows ``post_url_format = "{date}/{slug}"``
    in ``zensical.toml``."""
    front = front_matter(text)
    date = re.search(r"^date:[ \t]*(\S.*?)[ \t]*$", front, re.M) or re.search(
        r"^date:[ \t]*\n[ \t]+created:[ \t]*(\S.*?)[ \t]*$", front, re.M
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


def fetch(url: str) -> tuple[int, str]:
    """The HTTP status and text of ``url``, past any cache (a query string busts it)."""
    request = urllib.request.Request(
        f"{url}?check={time.time_ns()}", headers={"User-Agent": "check_blog_site"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, ""


def live_leaks(
    base: str, paths: dict[str, str], get: Callable[[str], tuple[int, str]] = fetch
) -> list[str]:
    """Each place on the deployed site at ``base`` that shows one of ``paths``."""
    base = base.rstrip("/") + "/"
    if not base.startswith("https://"):
        raise ValueError("the live site's address must start with https://")
    found = []
    for path, reason in sorted(paths.items()):
        status, _ = get(f"{base}{path}/")
        if status != 404:
            found.append(f"{base}{path}/ answers {status}, not 404: {reason}")
    for name in ("sitemap.xml", "search.json"):
        status, text = get(base + name)
        if status != 200:
            found.append(f"{base}{name} answers {status}, not 200")
            continue
        for path in sorted(paths):
            if f"{path}/" in text:
                found.append(f"{base}{name} names {path}/: {paths[path]}")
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
    parser.add_argument("--live", metavar="URL", help="check the deployed site at URL instead")
    parser.add_argument("--attempts", type=int, default=1, help="with --live, tries before failing")
    parser.add_argument("--wait", type=float, default=60, help="with --live, seconds between tries")
    args = parser.parse_args(argv)
    if args.live:
        now = args.now or datetime.now(UTC).replace(tzinfo=None)
        paths = unpublished(sorted(args.posts.glob("*.md")), now)
        for attempt in range(1, args.attempts + 1):
            found = live_leaks(args.live, paths)
            if not found:
                print(f"Blog: none of the {len(paths)} unpublished post(s) are on {args.live}")
                return 0
            if attempt < args.attempts:
                print(f"Try {attempt}: {len(found)} leak(s), retrying", file=sys.stderr)
                time.sleep(args.wait)
        for line in found:
            print(line, file=sys.stderr)
        return 1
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
