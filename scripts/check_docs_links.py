"""Fail when a link, anchor or image inside the built docs site leads nowhere.

    uv run zensical build --clean --strict     # the site, in site/
    uv run python scripts/check_docs_links.py  # then this check

The strict build checks the links written in a page's own Markdown, but not those in text it
includes from another file, such as the release notes, or in HTML from a template or a drawing.
This reads the pages as built, so it sees them all. Links to other sites are not followed. The
Docs workflow runs it after the strict build; a local build without the reference sheet
downloads (``scripts/refsheet_data.py --downloads``) skips the links to those."""

import argparse
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
HOST = "www.ictdesign.dev"
SKIPPED = {"preview"}  # built after this check, from the same pages
DOWNLOADS = "resources/sheets"
THEME_ANCHORS = {"only-light", "only-dark"}  # on images: which color scheme shows them


class Page(HTMLParser):
    """The anchors a page has, and the addresses it links to or loads."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.anchors: set[str] = set()
        self.links: list[str] = []
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value and (name == "id" or (tag == "a" and name == "name")):
                self.anchors.add(value)
            elif value and name in ("href", "src"):
                self.links.append(value)


def problems(site: Path) -> list[str]:
    """Each address in the site that leads nowhere, with the pages that link to it."""
    site = site.resolve()
    pages = {
        file: Page(file.read_text(encoding="utf-8"))
        for file in sorted(site.rglob("*.html"))
        if file.relative_to(site).parts[0] not in SKIPPED
    }
    downloads = (site / DOWNLOADS).is_dir()
    broken: dict[str, list[str]] = {}
    for file, page in pages.items():
        for link in dict.fromkeys(page.links):
            url = urlsplit(link)
            if url.scheme not in ("", "http", "https") or url.netloc not in ("", HOST):
                continue
            path, anchor = unquote(url.path), unquote(url.fragment)
            base = site if url.netloc or path.startswith("/") else file.parent
            target = (base / path.lstrip("/")).resolve() if path or url.netloc else file
            if target.is_dir():
                target /= "index.html"
            name = target.relative_to(site).as_posix() if target.is_relative_to(site) else link
            if name.split("/")[0] in SKIPPED or (name.startswith(DOWNLOADS) and not downloads):
                continue
            if not target.is_file():
                found = name
            elif anchor and target in pages and anchor not in pages[target].anchors | THEME_ANCHORS:
                found = f"{name}#{anchor}"
            else:
                continue
            broken.setdefault(found, []).append(file.relative_to(site).as_posix())
    return [
        f"{name} isn't there: linked from {', '.join(where[:3])}"
        + (f" and {len(where) - 3} more" if len(where) > 3 else "")
        for name, where in sorted(broken.items())
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=ROOT / "site", help="the built site (site/)")
    args = parser.parse_args(argv)
    if not (args.site / "index.html").is_file():
        print(f"No built site in {args.site}: run `zensical build` first", file=sys.stderr)
        return 2
    found = problems(args.site)
    for line in found:
        print(line, file=sys.stderr)
    if not found:
        print("Every link inside the site leads somewhere")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
