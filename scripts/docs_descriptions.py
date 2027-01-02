"""Give every page of the built docs site its own description, in its HTML and in ``llms.txt``.

    uv run zensical build --clean --strict       # the site, in site/
    uv run python scripts/docs_descriptions.py   # then the descriptions, in place

Search engines, link previews and agents choose a page by its description, and the build gives
every page outside the blog the site's own. This takes each page's description from what is
already written, so there is nothing more to keep up to date: the ``description`` or ``summary``
in the page's front matter, or else its first paragraph, which on an API reference page is the
first line of the module's docstring and on a data file's page the comment that opens the file.
It writes the description into the page's meta tags and after the page's link in ``llms.txt``. It
also takes the indents out of the page's menus, so that the content starts sooner for an agent
that keeps only the first part of a page. Last, it splits ``llms.txt`` into a short front page
and an index for each area (``scripts/docs_llms.py``). The Docs workflow runs it after the strict
build, and ``scripts/check_docs_weight.py`` then fails if a link in ``llms.txt`` has none."""

import argparse
import html
import re
import sys
from pathlib import Path

from docs_indexes import front_matter

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://www.ictdesign.dev/"
MAX_LENGTH = 200  # search results show about 160 characters, link previews about 200
LINK = re.compile(
    r"^(?P<link>- \[.*\]\(<" + re.escape(SITE_URL) + r"(?P<page>\S*?)index\.md>\))(?::.*)?$", re.M
)
META = re.compile(r'(<meta (?:name|property)="(?:og:|twitter:)?description" content=")[^"]*(")')
LEVEL = re.compile(r"^\*\*(Stable|Provisional)\*\*: its names ", re.M)
SOURCE_LINK = "[Source code:"  # what scripts/griffe_source.py puts after a module's summary


def plain(text: str) -> str:
    """Markdown as plain text on one line: links as their text, no emphasis or code marks."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[((?:\\.|[^\]\\])*)\]\((?:<[^>]*>|[^)]*)\)", r"\1", text)
    text = re.sub(r"\*\*|`|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])", "", text)
    text = re.sub(r"\\([^\w\s])", r"\1", text)
    text = re.sub(r"\s*\(#\d+[^)]*\)", "", text)  # issue numbers mean nothing to a new reader
    return " ".join(text.split())


def shorten(text: str, length: int = MAX_LENGTH) -> str:
    """As many whole sentences of ``text`` as fit in ``length``, or its first words if even
    the first sentence doesn't."""
    if len(text) <= length:
        return text
    ends = [m.start() for m in re.finditer(r"(?<=[.!?]) (?=[A-Z])", text[: length + 2])]
    if ends:
        return text[: ends[-1]]
    return text[: length - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def first_paragraph(markdown: str) -> str:
    """The first paragraph of prose in a page's Markdown copy, as plain text, or else the first
    in a ``text`` block, where a data file's page has its opening comment; empty if neither."""
    body = re.sub(r"^(```|~~~).*?^\1", "", markdown, flags=re.S | re.M)
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if not re.match(r"(?!\d+\. )[A-Za-z0-9`*\[(.]", block) or block.startswith(SOURCE_LINK):
            continue  # a heading, list, table, picture, quotation or HTML
        if LEVEL.match(block):
            continue  # how firm a module's names are, which says nothing of what it does
        text = plain(block)
        if len(text.split()) >= 4:
            return text
    note = re.search(r"^```text\n(.*?)(?:\n\n|\n```)", markdown, flags=re.S | re.M)
    return plain(note[1]) if note else ""


def source(page: str, docs: Path) -> Path | None:
    """The file in ``docs`` that the page at ``page`` (``howto/ifc/``, or ``""``) comes from."""
    path = docs / page
    found = (
        [path / "index.md"] if not page else [path.parent / f"{path.name}.md", path / "index.md"]
    )
    return next((p for p in found if p.is_file()), None)


def description(page: str, site: Path, docs: Path) -> str:
    """The description of the page at ``page``; empty when it has no words to take it from."""
    path = source(page, docs)
    head = front_matter(path.read_text(encoding="utf-8")) if path else {}
    text = head.get("description") or head.get("summary")
    if text:
        text = plain(text)
        return shorten(text[0].upper() + text[1:])
    return shorten(first_paragraph((site / page / "index.md").read_text(encoding="utf-8")))


def without_indents(page: str) -> str:
    """A page's HTML with no indents or empty lines in its menus, which show nothing and are half of
    what comes before the content. Scripts and the content stay as they are."""
    start, end = page.find("<nav"), page.find("<article")
    if not 0 <= start < end:
        return page
    parts = re.split(r"(<(?:script|style)\b.*?</(?:script|style)>)", page[start:end], flags=re.S)
    parts[::2] = [re.sub(r"\s*\n\s*", "\n", part) for part in parts[::2]]
    return page[:start] + "".join(parts) + page[end:]


def write(site: Path, docs: Path) -> tuple[int, list[str]]:
    """Write the descriptions into the site: how many, and the pages that have none."""
    llms = site / "llms.txt"
    missing = []
    done = 0

    def described(match: re.Match) -> str:
        nonlocal done
        page = match["page"]
        text = description(page, site, docs)
        if not text:
            missing.append(page)
            return match["link"]
        done += 1
        file = site / page / "index.html"
        content = html.escape(text)
        if page:  # the home page keeps the site's own description
            old = file.read_text(encoding="utf-8")
            new = without_indents(META.sub(lambda m: f"{m[1]}{content}{m[2]}", old))
            file.write_text(new, encoding="utf-8")
        return f"{match['link']}: {text}"

    llms.write_text(LINK.sub(described, llms.read_text(encoding="utf-8")), encoding="utf-8")
    return done, missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=ROOT / "site", help="the built site (site/)")
    args = parser.parse_args(argv)
    if not (args.site / "llms.txt").is_file():
        print(f"No built site in {args.site}: run `zensical build` first", file=sys.stderr)
        return 2
    done, missing = write(args.site, ROOT / "docs")
    print(f"Described {done} pages")
    from docs_llms import split  # here, since it takes the descriptions' helpers from this script

    sizes = split(args.site, ROOT / "docs")
    if sizes:
        print(f"Split llms.txt: {sizes['llms.txt'] / 1000:.0f} KB, and {len(sizes) - 1} indexes")
    for page in missing:
        print(f"{page}: no paragraph to describe it; give it a `description` in its front matter")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
