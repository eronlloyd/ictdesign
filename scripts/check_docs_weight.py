"""Fail when the built docs site gets hard to read for an agent or a slow connection.

    uv run zensical build --clean --strict      # the site, in site/
    uv run python scripts/docs_descriptions.py  # each page's description
    uv run python scripts/check_docs_weight.py  # then this check, and a summary

Agents fetch a page and often keep only its first part, so a page whose menus come to more than
its content can reach them as menus alone. This checks that no page is over ``MAX_PAGE_KB``, that
no page has over ``MAX_MENU_KB`` of HTML before its content, that ``robots.txt`` and ``llms.txt``
are there, and that every page outside the blog has a Markdown copy which ``llms.txt``, or an
area's index that it links to, lists with a description. The front page of the list is held to
``MAX_LLMS_KB`` and an area's index to ``MAX_INDEX_KB`` (``scripts/docs_descriptions.py`` writes
them, so run that first). The Docs workflow runs it after the strict build. When a limit is
reached, split the page or shorten the menu rather than raise it."""

import argparse
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_PAGE_KB = 450
MAX_MENU_KB = 120
MAX_LLMS_KB = 30  # an agent's tools cut a longer file short
MAX_INDEX_KB = 40
SITE_URL = "https://www.ictdesign.dev/"
SKIPPED = {"blog", "preview"}  # the blog has its own index; the preview is not for agents


def pages(site: Path) -> dict[str, tuple[float, float]]:
    """Each page's size and the size of what comes before its content, in KB (1000 bytes)."""
    found = {}
    for file in sorted(site.rglob("index.html")):
        rel = file.relative_to(site)
        if rel.parts[0] == "preview":
            continue
        html = file.read_bytes()
        content = html.find(b"<article")
        if content >= 0:
            found[rel.as_posix()] = (len(html) / 1000, content / 1000)
    return found


def problems(site: Path) -> list[str]:
    """What is wrong with the built site in ``site``, one line each."""
    found = [
        f"{name} is missing" for name in ("robots.txt", "llms.txt") if not (site / name).is_file()
    ]
    for page, (page_kb, menu_kb) in pages(site).items():
        if page_kb > MAX_PAGE_KB:
            found.append(f"{page} is {page_kb:.0f} KB, over {MAX_PAGE_KB}")
        if menu_kb > MAX_MENU_KB:
            found.append(f"{page} has {menu_kb:.0f} KB before its content, over {MAX_MENU_KB}")
    llms = site / "llms.txt"
    text = llms.read_text(encoding="utf-8") if llms.is_file() else ""
    if (kb := len(text.encode()) / 1000) > MAX_LLMS_KB:
        found.append(f"llms.txt is {kb:.0f} KB, over {MAX_LLMS_KB}")
    for path in sorted(set(re.findall(re.escape(SITE_URL) + r"([^>)\s]+/llms\.txt)", text))):
        if (site / path).is_file():
            index = (site / path).read_text(encoding="utf-8")
            if (kb := len(index.encode()) / 1000) > MAX_INDEX_KB:
                found.append(f"{path} is {kb:.0f} KB, over {MAX_INDEX_KB}")
            text += "\n" + index
        else:
            found.append(f"llms.txt lists {path}, which isn't there")
    listed = set(re.findall(re.escape(SITE_URL) + r"([^>)\s]*index\.md)", text))
    found += [
        f"llms.txt lists {p}, which isn't there" for p in sorted(listed) if not (site / p).is_file()
    ]
    found += [
        f"llms.txt has no description of {p}"
        for p in re.findall(
            re.escape(SITE_URL) + r"([^>)\s]*index\.md)>?\)(?: \(\w+\))?$", text, re.M
        )
    ]
    if text:
        wanted = {
            p.removesuffix("html") + "md" for p in pages(site) if p.split("/")[0] not in SKIPPED
        }
        found += [f"llms.txt doesn't list {p}" for p in sorted(wanted - listed)]
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=ROOT / "site", help="the built site (site/)")
    args = parser.parse_args(argv)
    sizes = pages(args.site)
    if not sizes:
        print(f"No built site in {args.site}: run `zensical build` first", file=sys.stderr)
        return 2
    print(
        f"{len(sizes)} pages; median {statistics.median(s for s, _ in sizes.values()):.0f} KB, "
        f"{statistics.median(m for _, m in sizes.values()):.0f} KB of it before the content"
    )
    for page, (page_kb, menu_kb) in sorted(sizes.items(), key=lambda item: -item[1][0])[:5]:
        print(f"  {page_kb:4.0f} KB  {page} ({menu_kb:.0f} KB before the content)")
    found = problems(args.site)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
