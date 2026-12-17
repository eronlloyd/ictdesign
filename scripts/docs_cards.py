"""Draw the link preview card of every blog post, and the site's own, with the library.

A post shared on LinkedIn, X or Slack shows its card (the page's ``og:image``, set by
``overrides/main.html``): the post's title, its category, and its lead drawing, the first
image in the post that the library draws (from the post's own examples, as
``docs_outputs.py`` runs them, or from ``docs_images.py``'s example scripts). A post without
one gets a card of its title and description. A post can choose another of its drawings
with ``card: ../images/<name>.svg`` in its front matter. The footer carries © the post's year
ictdesign.dev · CC BY 4.0, as the PNG's metadata does.

A release announcement gets a release card instead (``refsheets.cards.ReleaseCard``): its
version large, the rest of its title as the headline, and two to four highlights, each a
drawing with a label, listed in its front matter as the post links them (the lead first),
with the card's layout (``grid``, the default, ``hero`` or ``strip``)::

    card_layout: grid
    highlights:
      - Building models in IFC: ../images/milestone-0-6-ifc.svg
      - Door hardware: ../../howto/images/door-plan.svg
      - Tray fill: ../images/0-6-tray-fill.svg crop 0.1 0.15 0.6 0.6

A highlight can be any image the library draws for the docs, a how-to's included. ``crop``
and four fractions of the drawing (x, y, width, height) zoom its tile in on that part.

    python scripts/docs_cards.py           # write the cards
    python scripts/docs_cards.py --check   # exit 1 if a card is missing or out of date

Cards go to ``docs/blog/images/cards/<slug>.png``, and the site's to ``docs/images/card.png``.
"""

import argparse
import importlib.util
import re
import sys
from pathlib import Path

from ictdesign.draw import Drawing
from ictdesign.refsheets import LinkCard
from ictdesign.refsheets.cards import Highlight, ReleaseCard

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "docs/blog/posts"
CARDS = ROOT / "docs/blog/images/cards"
SITE_CARD = ROOT / "docs/images/card.png"
SITE_DRAWING = ROOT / "docs/howto/images/data-hall.svg"  # the site card's drawing
TITLE = re.compile(r"^# (.+)$", re.M)
HIGHLIGHT = re.compile(r"^ +- (.+?): *(\S+\.svg)(?: +crop +([\d. ]+))?$", re.M)


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def front(post: Path) -> dict[str, str]:
    """A post's front matter: its one-line keys, its first category and the year it was
    written (its ``date``, or ``date.created``)."""
    head = post.read_text().split("---")[1]
    out = dict(re.findall(r"^(\w+): *(.+)$", head, re.M))
    categories = re.search(r"^categories:\n +- (.+)$", head, re.M)
    out["category"] = categories.group(1) if categories else ""
    out["year"] = re.search(r"^ *(?:date|created): *(\d{4})", head, re.M).group(1)
    return {k: v.strip().strip('"') for k, v in out.items()}


def highlights(post: Path) -> list[tuple[str, str, tuple[float, ...] | None]]:
    """A release post's highlights, from its front matter: (label, image path from the post,
    crop or None)."""
    head = post.read_text().split("---")[1]
    block = re.search(r"^highlights:\n((?: +- .+\n)+)", head, re.M)
    if not block:
        return []
    return [(label.strip().strip('"'), path, tuple(map(float, crop.split())) if crop else None)
            for label, path, crop in HIGHLIGHT.findall(block.group(1))]  # fmt: skip


def card_path(post: Path) -> Path:
    return CARDS / f"{front(post)['slug']}.png"


def drawings(posts: list[Path]) -> dict[Path, Drawing]:
    """The drawing behind every image the posts could lead with: what the example scripts
    draw for the docs, and what each post's own examples draw."""
    found: dict[Path, Drawing] = {
        p.resolve(): d for p, d in _script("docs_images").images().items()
    }
    outputs = _script("docs_outputs")
    for post in posts:
        outputs.run(post, found)
    # a release card can show a how-to's drawing: run the pages that draw the ones still missing
    wanted = {(p.parent / src).resolve() for p in posts for _, src, _ in highlights(p)} - set(found)
    if wanted:
        names = {w.name for w in wanted}
        for page in sorted((ROOT / "docs/howto").glob("*.md")):
            shown = {Path(m.group(2)).name for m in outputs.MARKER.finditer(page.read_text())
                     if m.group(2)}  # fmt: skip
            if shown & names:
                outputs.run(page, found)
    return found


def lead(post: Path, found: dict[Path, Drawing]) -> Drawing | None:
    """The post's lead drawing: the image its front matter's ``card`` names (a path from the
    post, as its image links are), else its first image that the library draws."""
    chosen = front(post).get("card")
    if chosen:
        try:
            return found[(post.parent / chosen).resolve()]
        except KeyError:
            raise SystemExit(f"{post.name}: the library draws no {chosen} for its card") from None
    outputs = _script("docs_outputs")
    for m in outputs.IMAGE.finditer(post.read_text()):
        src = m.group(1) or m.group(2)
        d = found.get((post.parent / src).resolve())
        if d is not None:
            return d
    return None


def release_card(post: Path, found: dict[Path, Drawing], layout: str | None = None
                 ) -> ReleaseCard:  # fmt: skip
    """A release post's card: the version before its title's colon, the rest as the headline,
    and its highlights."""
    meta = front(post)
    title = TITLE.search(post.read_text()).group(1).strip().replace("`", "")
    version, _, headline = title.partition(": ")
    tiles = []
    for label, src, crop in highlights(post):
        d = found.get((post.parent / src).resolve())
        if d is None:
            raise SystemExit(f"{post.name}: the library draws no {src} for its highlight")
        tiles.append(Highlight(label, d, crop))
    return ReleaseCard(version, headline or title, tiles,
                       layout=layout or meta.get("card_layout", "grid"),
                       alt=f"ictdesign {title}. {meta.get('description', '')}".strip(),
                       year=meta["year"])  # fmt: skip


def card(post: Path, found: dict[Path, Drawing]) -> LinkCard | ReleaseCard:
    if highlights(post):
        return release_card(post, found)
    meta = front(post)
    title = TITLE.search(post.read_text()).group(1).strip().replace("`", "")
    kicker = "ictdesign blog" + (f" · {meta['category']}" if meta["category"] else "")
    return LinkCard(title, lead(post, found), kicker=kicker, lede=meta.get("description", ""),
                    alt=meta.get("description", ""), year=meta["year"])  # fmt: skip


def site_card(found: dict[Path, Drawing]) -> LinkCard:
    return LinkCard(
        "ictdesign: ICT design as code you can test",
        found.get(SITE_DRAWING.resolve()),
        kicker="www.ictdesign.dev",
        alt="Calculations, reference data and drawings for ICT design, in metric units.",
    )


def cards() -> dict[Path, bytes]:
    posts = sorted(POSTS.glob("*.md"))
    found = drawings(posts)
    out = {card_path(p): card(p, found).png() for p in posts}
    out[SITE_CARD] = site_card(found).png()
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report stale cards; write none")
    args = parser.parse_args(argv)
    CARDS.mkdir(parents=True, exist_ok=True)
    stale = []
    for path, data in cards().items():
        if path.exists() and path.read_bytes() == data:
            continue
        stale.append(path.relative_to(ROOT))
        if not args.check:
            path.write_bytes(data)
    verb = "out of date" if args.check else "written"
    for p in stale:
        print(f"{p}: {verb}")
    print(f"{len(stale)} card(s) {verb}.")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
