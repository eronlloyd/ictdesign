"""Make a release's press kit, a feature catalog and a product sheet, from the docs' own examples.

Nothing in the kit is drawn by hand. Its words are in the kit's ``kit.toml``; each feature
page names a how-to or a post and one of the drawings it shows (its
``<!-- output: d as name.svg -->`` marker). The script takes that block and the fewest
earlier blocks of the same page it needs to run on its own, runs them as ``tests/test_docs.py``
does, and lays the code, its output and the drawing it makes on the page. So every example
in the kit runs as printed, in a fresh Python session, and is tested with the docs.

The pages are HTML, printed to PDF by a headless Chromium; the PDFs carry the kit's notice
(© <release year> ictdesign.dev · CC BY 4.0) in their footers and metadata::

    uv run --with playwright python scripts/press_kit.py docs/press/0.6
    uv run --with playwright python scripts/press_kit.py docs/press/0.6 --only ifc-site.svg

It needs a Chromium for Playwright (``uv run --with playwright playwright install chromium``,
or set ``CHROMIUM`` to a browser's path). ``--html`` keeps the HTML beside the PDFs, to look
at the layout in a browser.
"""

# ruff: noqa: E501 (the kit's pages are HTML written inline; wrapping the markup reads worse)

import argparse
import base64
import contextlib
import doctest
import html
import io
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_outputs

ROOT = docs_outputs.ROOT
NAVY, TEAL, INK, MUTED = "#0c2340", "#159a9c", "#1d2433", "#5c677d"
CODE_W_PT, CODE_H_PT = 345.0, 412.0  # the code box, inside its padding, in points
WIDE_W_PT = 425.0  # the code box when the code takes 64% of the page (long examples)


def layout(code: str, spread: bool = False) -> tuple[float, str]:
    """The code's font size and its layout: ``side`` (code beside the drawing), ``wide`` (a
    wider code box, when the side one would set it under 7 pt), or ``spread`` (the code in two
    columns on a page of its own and the drawing on the next, when neither sets it at 7 pt)."""
    if spread:  # the kit asks for two pages: the drawing gets a page to itself
        return min(9.0, code_size(code, 330.0, 2 * CODE_H_PT)), "spread"
    size, wide = code_size(code), code_size(code, WIDE_W_PT)
    if size >= 7:
        return size, "side"
    if wide >= 7:
        return wide, "wide"
    spread = code_size(code, 330.0, 2 * CODE_H_PT)  # two columns of code, a page to themselves
    return max((spread, "spread"), (wide, "wide"), (size, "side"))


def code_size(code: str, width_pt: float = CODE_W_PT, height_pt: float = CODE_H_PT) -> float:
    """The largest font size, in points, from 9 down to 6, at which the code fits its box
    with long lines wrapped (a monospace character is about 0.6 em wide); 0 if none does."""
    for tenths in range(90, 59, -5):
        size = tenths / 10
        per_row = int(width_pt / (0.6 * size))
        rows = sum(max(1, -(-len(line) // per_row)) for line in code.splitlines())
        if rows * 1.2 * size <= height_pt:
            return size
    return 0.0


def _title(page: Path) -> str:
    """A page's title, its first heading."""
    return next(line[2:].strip() for line in page.read_text().splitlines() if line.startswith("# "))


@dataclass
class Example:
    """A feature's code as a reader runs it, and the drawing it makes."""

    code: str  # pycon, prompts and output as the docs show them; a python block's output
    # follows it, each line marked with OUT
    svg: bytes
    blocks: int  # how many of the page's blocks it takes


OUT = "\x00"  # marks a line a python block printed


def _session(blocks: list[docs_outputs.Block], page: Path) -> tuple[dict, int, list[str]]:
    """Run blocks in one fresh session: the session, how many examples failed, and what each
    python block printed (empty for a pycon block, whose output is in its text)."""
    globs: dict = {"__name__": "__docs__"}
    printed: list[str] = []
    parser = doctest.DocTestParser()
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    failed = 0
    for b in blocks:
        if b.kind == "pycon":
            test = parser.get_doctest(b.code, globs, page.name, str(page), b.line)
            failed += runner.run(test, out=io.StringIO().write, clear_globs=False).failed
            globs.update(test.globs)
            printed.append("")
        else:
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out):
                    exec(compile(b.code, f"{page}:{b.line}", "exec"), globs)
            except Exception:
                failed += 1
            printed.append(out.getvalue())
    return globs, failed, printed


VIEWBOX = re.compile(rb'viewBox="([-\d.e ]+)"')


def cropped(svg: bytes, crop: str) -> bytes:
    """The SVG zoomed in on part of its view: ``crop`` is four fractions of the view, x, y,
    width and height (as a release card's highlights crop)."""
    fx, fy, fw, fh = (float(v) for v in crop.split())
    m = VIEWBOX.search(svg)
    if m is None:
        return svg
    x, y, w, h = (float(v) for v in m.group(1).split())
    box = f'viewBox="{x + fx * w:g} {y + fy * h:g} {fw * w:g} {fh * h:g}"'.encode()
    svg = svg[: m.start()] + box + svg[m.end() :]
    start = svg.index(b"<svg")
    end = svg.index(b">", start)  # the root's size would keep the whole sheet's aspect
    root = re.sub(rb'\s(?:width|height)="[^"]*"', b"", svg[start:end])
    return svg[:start] + root + svg[end:]


def example(page: Path, image: str, crop: str = "") -> Example:
    """The code that draws ``image`` on ``page``: its block and the fewest earlier blocks
    (the nearest ones) it needs to run in a fresh session, with the drawing it makes."""
    found = docs_outputs.blocks(page)
    for k, b in enumerate(found):  # noqa: B007 (k is the found block, used after the loop)
        marker = next((m for m in b.markers if m.group(2) and Path(m.group(2)).name == image), None)
        if marker is not None:
            break
    else:
        raise SystemExit(f"{page.relative_to(ROOT)} shows no {image}")
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        for f in docs_outputs.DOWNLOADS.iterdir():
            (Path(tmp) / f.name).symlink_to(f)
        os.chdir(tmp)
        try:
            for j in range(k, -1, -1):
                globs, failed, printed = _session(found[j : k + 1], page)
                if failed == 0:
                    break
            else:
                raise SystemExit(f"{page.relative_to(ROOT)}: the block showing {image} fails")
            svg = docs_outputs.graphic(eval(marker.group(1), globs), white=True)
        finally:
            os.chdir(here)
    if svg is None:
        raise SystemExit(f"{page.relative_to(ROOT)}: {marker.group(1)} is not a drawing")
    if crop:
        svg = cropped(svg, crop)
    parts = []
    for b, said in zip(found[j : k + 1], printed, strict=True):
        for line in b.code.strip("\n").splitlines():
            prompt = line.startswith((">>> ", "... ")) or line in (">>>", "...")
            parts.append(line if b.kind == "python" or prompt else OUT + line)
        parts += [OUT + line for line in said.rstrip("\n").splitlines()]
    code = "\n".join(parts)
    return Example(code, svg, k + 1 - j)


def _pycon(code: str) -> str:
    """The session as HTML: prompts dimmed, output in its own color."""
    out = []
    for line in code.splitlines():
        if line.startswith(OUT):
            out.append(f'<span class="out">{html.escape(line[1:])}</span>')
        elif line.startswith((">>> ", "... ")) or line in (">>>", "..."):
            out.append(f'<span class="ps">{html.escape(line[:4])}</span>{html.escape(line[4:])}')
        else:
            out.append(html.escape(line))  # a python block's code
    return "\n".join(out)


def _img(svg: bytes, alt: str) -> str:
    """An SVG drawing, or a PNG a markups example renders, as an inline image."""
    data = base64.b64encode(svg).decode()
    kind = "png" if svg.startswith(b"\x89PNG") else "svg+xml"
    return f'<img src="data:image/{kind};base64,{data}" alt="{html.escape(alt)}">'


CSS = f"""
@page {{ margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: "Inter", "Helvetica Neue", Arial, sans-serif; color: {INK}; }}
.page {{ position: relative; overflow: hidden; page-break-after: always; padding: 0.45in 0.55in 0.6in; }}
.landscape {{ width: 11in; height: 8.5in; }}
.portrait {{ width: 8.5in; height: 11in; }}
.area {{ color: {TEAL}; font-size: 9pt; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; }}
h1 {{ color: {NAVY}; font-size: 22pt; margin: 2pt 0 4pt; }}
h2 {{ color: {NAVY}; font-size: 15pt; margin: 0 0 6pt; }}
.lede {{ font-size: 11pt; color: {MUTED}; margin: 0 0 10pt; max-width: 8.6in; }}
.body {{ display: grid; grid-template-columns: 52% 48%; gap: 0.22in; height: 6.0in; }}
.body.wide {{ grid-template-columns: 64% 36%; }}
.body.spread, .body.single {{ grid-template-columns: 100%; }}
.body.spread pre {{ column-count: 2; column-gap: 0.3in; column-fill: auto; }}
pre {{ margin: 0; padding: 8pt 10pt; background: #f4f6f9; border-left: 3pt solid {TEAL}; font-family: "JetBrains Mono", "DejaVu Sans Mono", Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.2; overflow: hidden; height: 100%; }}
.ps {{ color: #9aa3b2; }} .out {{ color: #2b6f3f; }}
.label {{ font-size: 7.5pt; color: {MUTED}; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 3pt; }}
.figure {{ display: flex; flex-direction: column; min-height: 0; }}
.figure .frame {{ flex: 1; min-height: 0; border: 0.75pt solid #d5dae3; display: flex; align-items: center; justify-content: center; padding: 6pt; background: #fff; }}
.figure img {{ max-width: 100%; max-height: 100%; }}
.footer {{ position: absolute; left: 0.55in; right: 0.55in; bottom: 0.25in; font-size: 7pt; color: {MUTED}; display: flex; justify-content: space-between; border-top: 0.5pt solid #d5dae3; padding-top: 4pt; }}
.cover {{ background: {NAVY}; color: #fff; }}
.cover h1 {{ color: #fff; font-size: 40pt; margin-top: 0.2in; }}
.cover .card {{ display: block; width: 5.2in; margin: 0 0 0.2in; border: 0.75pt solid #3a4f6e; }}
.cover .sub {{ color: {TEAL}; font-size: 18pt; font-weight: 600; }}
.cover p {{ font-size: 12pt; max-width: 7.5in; color: #d8e1ee; }}
.cover .footer {{ color: #b8c4d6; border-color: #3a4f6e; }}
.areas {{ columns: 3; column-gap: 0.3in; font-size: 9.5pt; }}
.areas section {{ break-inside: avoid; margin-bottom: 10pt; }}
.areas h3 {{ color: {TEAL}; font-size: 10pt; margin: 0 0 3pt; text-transform: uppercase; letter-spacing: 0.06em; }}
.areas ul {{ margin: 0; padding-left: 12pt; }} .areas li {{ margin: 1pt 0; }}
.areas.compact {{ font-size: 8pt; column-gap: 0.2in; }} .areas.compact section {{ margin-bottom: 5pt; }}
.areas.compact h3 {{ font-size: 8.5pt; }} .areas.compact li {{ margin: 0; }}
.toc {{ columns: 2; column-gap: 0.4in; font-size: 10pt; }}
.toc div {{ display: flex; gap: 6pt; break-inside: avoid; padding: 2.5pt 0; border-bottom: 0.5pt dotted #c7ced9; }}
.toc .t {{ flex: 1; }} .toc .a {{ color: {TEAL}; font-size: 8pt; width: 1.45in; text-transform: uppercase; }}
.pillars {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin: 8pt 0 10pt; }}
.pillars div {{ background: #f4f6f9; border-top: 3pt solid {TEAL}; padding: 6pt 8pt; font-size: 8.5pt; }}
.pillars b {{ display: block; color: {NAVY}; font-size: 10.5pt; margin-bottom: 2pt; }}
.pictures {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8pt; height: 2.2in; margin-bottom: 8pt; }}
.pictures .frame {{ border: 0.75pt solid #d5dae3; display: flex; align-items: center; justify-content: center; padding: 4pt; }}
.pictures img {{ max-width: 100%; max-height: 100%; }}
.pictures figcaption {{ font-size: 7.5pt; color: {MUTED}; margin-top: 2pt; }}
.pictures figure {{ margin: 0; display: flex; flex-direction: column; min-height: 0; }}
.pictures figure .frame {{ flex: 1; min-height: 0; }}
.install {{ font-family: "DejaVu Sans Mono", Menlo, monospace; background: {NAVY}; color: #fff; padding: 6pt 10pt; font-size: 10pt; display: inline-block; }}
.small {{ font-size: 7.5pt; color: {MUTED}; }}
"""


def _footer(kit: dict, notice: str, left: str, page: int | None = None) -> str:
    right = f"{page}" if page is not None else ""
    return f'<div class="footer"><span>{html.escape(left)} · {kit["url"]}</span><span>All drawings generated by the ictdesign library from code · {html.escape(notice)}</span><span>{right}</span></div>'


def _numbers(examples: list[tuple[dict, Example]], first: int) -> list[int]:
    """Each feature's first page number: a spread takes two pages."""
    out, at = [], first
    for f, ex in examples:
        out.append(at)
        at += 2 if layout(ex.code, f.get("spread", False))[1] == "spread" else 1
    return out


def _card(kit: dict) -> str:
    """The release post's link card, on the cover, if the kit names it."""
    if not kit.get("card"):
        return ""
    data = base64.b64encode((ROOT / kit["card"]).read_bytes()).decode()
    return f'<img class="card" src="data:image/png;base64,{data}" alt="The {kit["version"]} release card">'


def _areas(kit: dict, cls: str = "areas") -> str:
    parts = []
    for a in kit["area"]:
        items = "".join(f"<li>{html.escape(i)}</li>" for i in a["items"])
        parts.append(f"<section><h3>{html.escape(a['name'])}</h3><ul>{items}</ul></section>")
    return f'<div class="{cls}">{"".join(parts)}</div>'


def catalog(kit: dict, examples: list[tuple[dict, Example]], notice: str, commit: str) -> str:
    v = kit["version"].rsplit(".", 1)[0] if kit["version"].endswith(".0") else kit["version"]
    name = f"ictdesign {v} feature catalog"
    first = 4  # cover, what's new, contents, then the features
    pages = [
        f"""<div class="page landscape cover">{_card(kit)}<div class="sub">ictdesign {v}</div>
        <h1>Feature catalog</h1>
        <p>{html.escape(kit["headline"])}. {len(examples)} features, each shown with the code that
        runs it and the drawing it makes. Every example is taken from the documentation, where it
        runs as a test; nothing on these pages was drawn by hand.</p>
        <p><span class="install">pip install "ictdesign[ifc]=={kit["version"]}"</span></p>
        <p class="small" style="color:#b8c4d6">Examples run against ictdesign commit {commit}, the code that ships as {kit["version"]}. Python 3.14, Apache 2.0. {html.escape(kit["trademarks"])}</p>
        {_footer(kit, notice, kit["repo"])}</div>""",
        f"""<div class="page landscape"><div class="area">What's new</div><h1>{html.escape(kit["headline"])}</h1>
        <p class="lede">{html.escape(kit["lede"])}</p>{_areas(kit)}{_footer(kit, notice, name, 2)}</div>""",
    ]
    toc = "".join(
        f'<div><span class="a">{html.escape(f["area"])}</span><span class="t">{html.escape(f["title"])}</span><span>{n}</span></div>'
        for (f, _), n in zip(examples, _numbers(examples, first), strict=True)
    )
    pages.append(f"""<div class="page landscape"><div class="area">Contents</div><h1>In this catalog</h1>
        <div class="toc">{toc}</div>{_footer(kit, notice, name, 3)}</div>""")
    for (f, ex), number in zip(examples, _numbers(examples, first), strict=True):
        size, how = layout(ex.code, f.get("spread", False))
        source = _title(ROOT / f["page"])
        head = f"""<div class="area">{html.escape(f["area"])}</div>
        <h1>{html.escape(f["title"])}</h1><p class="lede">{html.escape(f["text"])}</p>"""
        code = f"""<div class="label">Code and output, from <i>{html.escape(source)}</i></div>
        <pre style="font-size:{size:.2f}pt">{_pycon(ex.code)}</pre>"""
        drawing = f"""<div class="label">The drawing it makes</div><div class="frame">{_img(ex.svg, f["title"])}</div>"""
        if how == "spread":
            pages.append(f"""<div class="page landscape">{head}<div class="body spread"><div class="figure">{code}</div></div>
            {_footer(kit, notice, name, number)}</div>""")
            pages.append(f"""<div class="page landscape">{head}<div class="body single"><div class="figure">{drawing}</div></div>
            {_footer(kit, notice, name, number + 1)}</div>""")
            continue
        pages.append(f"""<div class="page landscape">{head}
        <div class="body{" wide" if how == "wide" else ""}"><div class="figure">{code}</div>
        <div class="figure">{drawing}</div></div>
        {_footer(kit, notice, name, number)}</div>""")
    return _html(name, "".join(pages))


def product_sheet(kit: dict, examples: list[tuple[dict, Example]], notice: str) -> str:
    v = kit["version"].removesuffix(".0")
    pillars = "".join(
        f"<div><b>{html.escape(p['title'])}</b>{html.escape(p['text'])}</div>"
        for p in kit["pillar"]
    )
    chosen = [e for e in examples if e[0]["image"] in kit.get("product_pictures", [])] or examples[
        :3
    ]
    pictures = "".join(
        f'<figure><div class="frame">{_img(ex.svg, f["title"])}</div><figcaption>{html.escape(f["title"])}</figcaption></figure>'
        for f, ex in chosen[:3]
    )
    body = f"""<div class="page portrait"><div class="area">ictdesign {v} · open-source Python library</div>
    <h1 style="font-size:26pt">ictdesign</h1><h2>{html.escape(kit["tagline"])}</h2>
    <p class="lede" style="font-size:10pt">{html.escape(kit["lede"])}</p><div class="pillars">{pillars}</div>
    <div class="pictures">{pictures}</div><div class="area" style="margin-bottom:4pt">New in {v}</div>{_areas(kit, "areas compact")}
    <p style="text-align:center;margin:10pt 0 4pt"><span class="install">pip install ictdesign=={kit["version"]}</span></p>
    <p style="text-align:center;font-size:9.5pt;line-height:1.5;margin:0 0 8pt">Docs: {kit["url"]}<br>Code: {kit["repo"]}<br>License: Apache 2.0</p>
    <p class="small">{html.escape(kit["trademarks"])}</p>
    {_footer(kit, notice, f"ictdesign {v} product sheet")}</div>"""
    return _html(f"ictdesign {v} product sheet", body)


def _html(title: str, body: str) -> str:
    return f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>{CSS}</style></head><body>{body}</body></html>'


def _pdf(page_html: str, out: Path, landscape: bool, meta: dict[str, str], when: datetime) -> None:
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader, PdfWriter

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "page.html"
        src.write_text(page_html)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
            page = browser.new_page()
            page.goto(src.as_uri(), wait_until="load")
            raw = page.pdf(format="Letter", landscape=landscape, print_background=True,
                           prefer_css_page_size=False)  # fmt: skip
            browser.close()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(raw)))
    stamp = when.strftime("D:%Y%m%d%H%M%S+00'00'")
    writer.metadata = {
        "/CreationDate": stamp,
        "/ModDate": stamp,
        **{f"/{k}": v for k, v in meta.items()},
    }
    with out.open("wb") as fh:
        writer.write(fh)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="the kit's folder, holding kit.toml")
    parser.add_argument("--only", help="comma-separated images: make the catalog of these alone")
    parser.add_argument("--html", action="store_true", help="keep the pages' HTML too")
    args = parser.parse_args(argv)
    folder = args.folder.resolve()
    kit = tomllib.loads((folder / "kit.toml").read_text())
    when: date = kit["release_date"]
    notice = f"© {when.year} ictdesign.dev · CC BY 4.0"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
    wanted = set(args.only.split(",")) if args.only else None
    examples = []
    for f in kit["feature"]:
        if wanted and f["image"] not in wanted:
            continue
        ex = example(ROOT / f["page"], f["image"], f.get("crop", ""))
        lines = ex.code.count("\n") + 1
        if not layout(ex.code)[0]:
            raise SystemExit(f"{f['image']}: {lines} lines of code, more than a page holds")
        print(f"{f['image']}: {ex.blocks} block(s), {lines} lines")
        examples.append((f, ex))
    v = kit["version"].removesuffix(".0")
    stamp = datetime(when.year, when.month, when.day)
    common = {"Author": "ictdesign.dev", "Creator": "ictdesign.dev", "Producer": "ictdesign.dev",
              "Keywords": notice}  # fmt: skip
    docs = [
        (f"ictdesign-{v}-feature-catalog", catalog(kit, examples, notice, commit), True,
         {"Title": f"ictdesign {v} feature catalog", "Subject": f"The features new in ictdesign {v}, each with code and its output"}),
        (f"ictdesign-{v}-product-sheet", product_sheet(kit, examples, notice), False,
         {"Title": f"ictdesign {v} product sheet", "Subject": f"ictdesign {v} on one page"}),
    ]  # fmt: skip
    for stem, page_html, landscape, meta in docs:
        if args.html:
            (folder / f"{stem}.html").write_text(page_html)
        _pdf(page_html, folder / f"{stem}.pdf", landscape, common | meta, stamp)
        print(f"wrote {(folder / stem).relative_to(ROOT)}.pdf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
