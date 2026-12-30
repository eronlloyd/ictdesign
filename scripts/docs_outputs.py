"""Draw the output of every code example in the blog, the how-to guides and the design guides,
by running them.

A code block whose result is a drawing shows it: right after the block, an output marker
names the variable and the image file, and the image follows it::

    ```pycon
    >>> d = assembly_drawing(parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m"))
    ```

    <!-- output: d as duplex-line.svg -->
    ![An LC duplex patch cord, 3 m](../images/duplex-line.svg)

The image is written to the ``images`` folder beside the page (``docs/blog/images`` for a
post), or to a path from the page when the marker gives one (``../blog/images/x.svg``),
from the value the reader's own run of the page gives: the page's ``pycon`` blocks run in
order in one session, as ``tests/test_docs.py`` runs them, and a ``python`` block runs on
its own. A ``Drawing`` (or anything with a ``drawing()`` method, such as a ``Schematic`` or a
chart) is written with ``svg_file``; SVG text as it is, and PNG, GIF or PDF bytes (a marker naming
a ``.png``, ``.gif`` or ``.pdf``) as they are. A PDF is a file to download, so the page links to it
instead of showing it, and makes it with ``invariant=True`` so that each run gives the same bytes.

``missing()`` lists the blocks that draw something and show nothing: a block that leaves a
new drawing (or SVG text) in a variable needs a marker after it, or, when the drawing is
shown further on or is only an intermediate step, a marker that says so::

    <!-- output: none (shown after the next block) -->

    python scripts/docs_outputs.py           # write the images
    python scripts/docs_outputs.py --check   # exit 1 if an image is stale or a drawing unshown
"""

import argparse
import contextlib
import copy
import doctest
import os
import re
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

from ictdesign.draw import Drawing, Rect, svg_file

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ("docs/blog/posts", "docs/howto", "docs/intro/rooms", "docs/intro/splicing")
DESIGN_GUIDES = ROOT / "docs/resources/design-guides"  # a folder of pages for each guide
DOWNLOADS = ROOT / "docs" / "blog" / "files"
README = ROOT / "README.md"
BLOCK = re.compile(r"^( *)```(pycon|python)\n(.*?)^\1```\n", re.S | re.M)
MARKER = re.compile(
    r"\s*<!-- output: (?:([\w.\[\]]+) as ([\w./-]+\.(?:svg|png|gif|pdf))|none \(([^)]+)\)) -->"
)
IMAGE = re.compile(r'!\[[^\]]+\]\(([^)]+)\)|<img src="([^"]+)"')  # HTML to set a width
PDF_LINK = re.compile(r"\]\(([^)]+\.pdf)\)")


@dataclass
class Block:
    page: Path
    line: int
    kind: str  # pycon or python
    code: str
    markers: list[re.Match]  # one per drawing the block shows, or one "none"
    after: str  # the text after the block, up to the next block


def _markers(after: str) -> list[re.Match]:
    out, at = [], 0
    while m := MARKER.match(after, at):
        out.append(m)
        at = m.end()
    return out


def blocks(page: Path) -> list[Block]:
    text = page.read_text()
    found = list(BLOCK.finditer(text))
    out = []
    for k, m in enumerate(found):
        end = found[k + 1].start() if k + 1 < len(found) else len(text)
        after = text[m.end() : end]
        out.append(Block(page, text.count("\n", 0, m.start()) + 1, m.group(2),
                         textwrap.dedent(m.group(3)), _markers(after), after))  # fmt: skip
    return out


def pages() -> list[Path]:
    """The blog posts, how-to guides and design guides, and the README (its images, in
    ``docs/images/readme``, are linked by absolute URL so they show on PyPI too)."""
    found = [p for folder in FOLDERS for p in (ROOT / folder).glob("*.md")]
    return sorted([*found, *DESIGN_GUIDES.rglob("*.md")]) + [README]


def image_folder(page: Path) -> Path:
    return ROOT / "docs/blog/images" if page.parent.name == "posts" else page.parent / "images"


def framed(d: Drawing) -> Drawing:
    """The drawing as a viewer shows it: a drawing whose content runs outside its view (or
    that keeps the default view) is shown fitted, with a margin, as zoom to fit would."""
    b = d.bounds()
    x, y, w, h = d.view
    inside = b and x <= b[0] and y <= b[1] and b[2] <= x + w and b[3] <= y + h
    if not b or (inside and d.view != Drawing().view):
        return d
    shown = copy.copy(d)
    return shown.fit(0.05 * max(b[2] - b[0], b[3] - b[1], 1.0))


def on_white(d: Drawing) -> Drawing:
    """The drawing on a white sheet the size of its view, so that it reads where the page
    around it is dark (GitHub, PyPI and a design guide in dark mode), as the docs' gallery
    shows it."""
    shown = copy.copy(d)
    shown.items = [Rect(*d.view, fill="#ffffff"), *d.items]
    return shown


def graphic(value, white: bool = False) -> bytes | None:
    """The SVG of a value that is a drawing, draws one, or is SVG text, or the bytes of a
    PNG (a page or region rendered by ``markups``), a GIF or a PDF; else None. With ``white``,
    a drawing is shown on a white sheet."""
    sheet = on_white if white else (lambda d: d)
    if isinstance(value, Drawing):
        return svg_file(sheet(framed(value)))
    draw = getattr(value, "drawing", None)
    if callable(draw) and type(value).__module__.startswith("ictdesign."):
        try:
            d = draw()
        except TypeError:
            return None
        return svg_file(sheet(framed(d))) if isinstance(d, Drawing) else None
    if isinstance(value, str) and value.lstrip().startswith(("<svg", "<?xml")):
        return value.encode()
    if isinstance(value, bytes) and value.lstrip().startswith((b"<svg", b"<?xml")):
        return value
    if isinstance(value, bytes) and value.startswith((b"\x89PNG", b"GIF8", b"%PDF")):  # as it is
        return value
    return None


def as_drawing(value) -> Drawing | None:
    """The drawing a value is or draws, framed as ``graphic`` frames it; else None (SVG text
    too)."""
    if isinstance(value, Drawing):
        return framed(value)
    draw = getattr(value, "drawing", None)
    if callable(draw) and type(value).__module__.startswith("ictdesign."):
        try:
            d = draw()
        except TypeError:
            return None
        return framed(d) if isinstance(d, Drawing) else None
    return None


def _drawn(before: dict[str, int], globs: dict) -> list[str]:
    """Names the block set to a drawing (new, or a new value)."""
    return [n for n, v in globs.items() if not n.startswith("_") and before.get(n) != id(v)
            and (isinstance(v, Drawing) or (callable(getattr(v, "drawing", None))
                 and type(v).__module__.startswith("ictdesign.schematic")) or
                 (isinstance(v, str) and v.lstrip().startswith("<svg")))]  # fmt: skip


def run(page: Path, drawings: dict[Path, Drawing] | None = None
        ) -> tuple[dict[Path, bytes], list[str]]:  # fmt: skip
    """Run a page's examples as a reader would: the images its markers name, and the blocks
    that draw without showing it. ``drawings``, when given, gets the drawing behind each
    image (``docs_cards.py`` puts a post's first on its link card)."""
    images: dict[Path, bytes] = {}
    unshown: list[str] = []
    globs: dict = {"__name__": "__docs__"}
    parser = doctest.DocTestParser()
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        for f in DOWNLOADS.iterdir():
            (Path(tmp) / f.name).symlink_to(f)
        os.chdir(tmp)
        try:
            for b in blocks(page):
                where = f"{page.relative_to(ROOT)}:{b.line}"
                if b.kind == "pycon":
                    space = globs
                    before = {n: id(v) for n, v in space.items()}
                    test = parser.get_doctest(b.code, space, page.name, str(page), b.line)
                    with open(os.devnull, "w") as quiet:
                        runner.run(test, out=quiet.write, clear_globs=False)
                    globs.update(test.globs)  # a DocTest runs in a copy of the session
                else:
                    if "ictdesign" not in b.code or "schemdraw" in b.code or "--8<--" in b.code:
                        continue
                    space = {"__name__": "__docs__"}
                    before = {}
                    try:
                        with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet):
                            exec(compile(b.code, where, "exec"), space)
                    except Exception as exc:
                        unshown.append(f"{where}: the block fails ({exc!r})")
                        continue
                drawn = _drawn(before, space)
                if not b.markers:
                    if drawn:
                        unshown.append(f"{where}: draws {', '.join(drawn)} and shows nothing")
                    continue
                linked = [Path(m.group(1) or m.group(2)).name for m in IMAGE.finditer(b.after)]
                linked += [Path(m.group(1)).name for m in PDF_LINK.finditer(b.after)]
                if b.after.count("<!-- output:") > len(b.markers):
                    unshown.append(f"{where}: a marker is not right after the block or the "
                                   "marker before it, so nothing reads it")  # fmt: skip
                for marker in b.markers:
                    name, file, _reason = marker.groups()
                    if name is None:
                        continue
                    try:
                        value = eval(name, space)
                    except (NameError, LookupError):
                        unshown.append(f"{where}: no “{name}” to show")
                        continue
                    data = graphic(value, white=page == README or DESIGN_GUIDES in page.parents)
                    if data is None:
                        unshown.append(f"{where}: “{name}” is not a drawing")
                        continue
                    if Path(file).name not in linked:
                        unshown.append(f"{where}: the marker names {file}, but nothing after it "
                                       "shows it or links to it")  # fmt: skip
                    # a bare name is in the page's images folder; a path is from the page
                    target = (page.parent / file) if "/" in file else image_folder(page) / file
                    images[target.resolve()] = data
                    if drawings is not None and (shown := as_drawing(value)) is not None:
                        drawings[target.resolve()] = shown
        finally:
            os.chdir(here)
    return images, unshown


# Drawings the README shows from other pages, copied onto white (as ``on_white`` does) so
# they read in dark mode: the README's name for each, and the image it copies.
README_GALLERY = {
    "data-hall.svg": "docs/howto/images/data-hall.svg",
    "trace-cassette.svg": "docs/blog/images/trace-cassette.svg",
    "h100-su-t-102.svg": "docs/blog/images/h100-su-t-102.svg",
    "splice-sheet.svg": "docs/blog/images/splice-sheet.svg",
    "power-single-line.svg": "docs/blog/images/power-single-line.svg",
    "roadm-passband-75.svg": "docs/howto/images/roadm-passband-75.svg",
    "topology-route.svg": "docs/blog/images/topology-route.svg",
    "camera-coverage.svg": "docs/howto/images/camera-coverage.svg",
    "door-plan.svg": "docs/howto/images/door-plan.svg",
    "av-room-plan.svg": "docs/howto/images/av-room-plan.svg",
}
SVG_OPEN = re.compile(
    rb'<svg viewBox="([-\d. ]+)"[^>]*>(?:<title>.*?</title>)?(?:<desc>.*?</desc>)?', re.S
)


def svg_on_white(svg: bytes) -> bytes:
    """An SVG file with a white sheet under its view, after its title and description."""
    m = SVG_OPEN.search(svg)
    x, y, w, h = m.group(1).decode().split()
    sheet = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#ffffff"/>'.encode()
    return svg[: m.end()] + sheet + svg[m.end() :]


def outputs() -> tuple[dict[Path, bytes], list[str]]:
    images: dict[Path, bytes] = {}
    unshown: list[str] = []
    readme = README.read_text()
    for name, source in README_GALLERY.items():
        images[ROOT / "docs/images/readme" / name] = svg_on_white((ROOT / source).read_bytes())
        if f"docs/images/readme/{name}" not in readme:
            unshown.append(f"README.md: shows no docs/images/readme/{name}")
    for page in pages():
        found, missing = run(page)
        images |= found
        unshown += missing
    return images, unshown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report stale images; write none")
    args = parser.parse_args(argv)
    images, unshown = outputs()
    stale = []
    for path, data in images.items():
        if path.exists() and path.read_bytes() == data:
            continue
        stale.append(path.relative_to(ROOT))
        if not args.check:
            path.write_bytes(data)
    verb = "out of date" if args.check else "written"
    for p in stale:
        print(f"{p}: {verb}")
    for u in unshown:
        print(u)
    print(f"{len(stale)} image(s) {verb}, {len(unshown)} drawing(s) not shown.")
    return 1 if (args.check and stale) or unshown else 0


if __name__ == "__main__":
    sys.exit(main())
