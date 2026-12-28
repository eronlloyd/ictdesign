"""Show the newest blog posts and releases on the home page of the built docs site.

    uv run zensical build --clean --strict   # the site, in site/
    uv run python scripts/docs_home.py       # then the home page, in place

The home page has an empty ``<div id="latest"></div>`` under *What's new*. This fills it from the
built site: the first posts of ``blog/index.html``, which has only the posts that are out, and the
first versions of ``releases/index.html``. The Docs workflow runs it after every build, the daily
one too, so a post shows on the home page on its date with no edit there. A build without it
(``zensical serve``) shows only the links to the blog and the releases."""

import argparse
import html
import re
import sys
from pathlib import Path

from docs_descriptions import shorten

ROOT = Path(__file__).resolve().parent.parent
POSTS = 3
RELEASES = 3
SLOT = re.compile(r'<div id="latest">.*?</div><!-- latest -->|<div id="latest"></div>', re.S)
ARTICLE = re.compile(r'<article class="md-post .*?</article>', re.S)
TITLE = re.compile(r'<h2[^>]*><a class="toclink" href="([^"]+)">(.*?)</a>', re.S)
DATE = re.compile(r"<time[^>]*>(.*?)</time>", re.S)
PARAGRAPH = re.compile(r"<p>(.*?)</p>", re.S)
RELEASE = re.compile(
    r'<li>\s*(?:<p>)?<a href="(\d[\w.]*/)">([^<]+)</a> \((\d{4}-\d\d-\d\d)\)(?::\s*(.*?))?'
    r"(?:</p>)?\s*</li>",
    re.S,
)


def plain(content: str) -> str:
    """HTML as text on one line, cut to a sentence or two, and safe to put in a page."""
    words = " ".join(html.unescape(re.sub(r"<[^>]+>", "", content)).split())
    return html.escape(shorten(words), quote=False)


def posts(blog: str) -> list[str]:
    """A card for each of the newest posts on the blog's first page, newest first."""
    cards = []
    for article in ARTICLE.findall(blog)[:POSTS]:
        title, date = TITLE.search(article), DATE.search(article)
        if title is None or date is None:
            raise ValueError("A post on the blog's first page has no title or date.")
        url = f"blog/{title[1].removeprefix('./')}"
        text = PARAGRAPH.search(article, title.end())
        lead = f"<p>{plain(text[1])}</p>" if text else ""
        cards.append(
            f'<li><p><strong><a href="{url}">{title[2]}</a></strong><br>'
            f"<small>{date[1].strip()}</small></p>{lead}</li>"
        )
    return cards


def releases(page: str) -> list[str]:
    """A line for each of the newest versions on the releases page, newest first."""
    lines = []
    for url, version, date, summary in RELEASE.findall(page)[:RELEASES]:
        text = f": {plain(summary)}" if summary else ""
        lines.append(f'<li><a href="releases/{url}">{version}</a> ({date}){text}</li>')
    return lines


def write(site: Path) -> tuple[int, int]:
    """Fill in the home page: how many posts and releases it shows. Running it again changes
    nothing. Raises ``ValueError`` if the home page has no place for them or there are none."""
    home = site / "index.html"
    text = home.read_text(encoding="utf-8")
    if len(SLOT.findall(text)) != 1:
        raise ValueError('The home page needs one <div id="latest"></div>.')
    cards = posts((site / "blog/index.html").read_text(encoding="utf-8"))
    lines = releases((site / "releases/index.html").read_text(encoding="utf-8"))
    if not cards or not lines:
        raise ValueError("Found no posts or no releases in the site: has its theme changed?")
    latest = (
        '<div id="latest"><section class="grid cards"><ul>'
        + "".join(cards)
        + "</ul></section><p><strong>Latest releases</strong></p><ul>"
        + "".join(lines)
        + "</ul></div><!-- latest -->"
    )
    home.write_text(SLOT.sub(lambda _: latest, text), encoding="utf-8")
    return len(cards), len(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=ROOT / "site", help="the built site (site/)")
    args = parser.parse_args(argv)
    if not (args.site / "index.html").is_file():
        print(f"No built site in {args.site}: run `zensical build` first", file=sys.stderr)
        return 2
    try:
        shown = write(args.site)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"The home page shows {shown[0]} posts and {shown[1]} releases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
