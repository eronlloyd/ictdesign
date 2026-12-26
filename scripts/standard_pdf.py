"""Print the TRACE standard's page as a PDF, for readers and crawlers that take a whole document.

The PDF has the page's own text, with its tables, headings as bookmarks and links in full, and
the notice (© <release year> ictdesign.dev · CC BY 4.0) in its footer and metadata::

    uv run --with playwright python scripts/standard_pdf.py

Run it after any change to ``docs/standards/trace.md``: the PDF's metadata holds a digest of the
page it was made from, and ``tests/test_standard_pdf.py`` fails when the two differ. It needs a
Chromium for Playwright (``uv run --with playwright playwright install chromium``, or set
``CHROMIUM`` to a browser's path) and the ``docs`` group's Markdown.
"""

import hashlib
import html
import io
import os
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin

from ictdesign.cabling import trace
from ictdesign.refsheets import layout

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs/standards/trace.md"
OUT = PAGE.with_name(f"trace-{trace.VERSION}.pdf")
SITE = "https://www.ictdesign.dev/"
DIGEST = "/SourceSHA256"

CSS = """
body { font: 10pt/1.45 "DejaVu Sans", sans-serif; color: #1d2433; }
h1 { font-size: 20pt; line-height: 1.2; color: #0c2340; }
h2 { font-size: 14pt; color: #0c2340; margin-top: 1.6em; }
h1, h2, h3 { break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: #14607a; text-decoration: none; }
code { font: 0.9em "DejaVu Sans Mono", monospace; overflow-wrap: anywhere; }
table { border-collapse: collapse; width: 100%; font-size: 8.5pt; margin: 1em 0; }
th, td { border: 0.5pt solid #b8c0cc; padding: 4pt 6pt; text-align: left; vertical-align: top; }
th { background: #eef2f6; }
tr { break-inside: avoid; }
dt { font-weight: normal; margin-top: 0.7em; break-after: avoid; }
.admonition { border-left: 3pt solid #159a9c; background: #f3f7f8; padding: 4pt 10pt; }
.admonition-title { font-weight: bold; }
"""


def digest(page: str) -> str:
    """The digest of the page's Markdown that the PDF records."""
    return hashlib.sha256(page.encode()).hexdigest()


def full_links(body: str) -> str:
    """The page's HTML with each relative link pointing at the live site."""

    def full(m: re.Match) -> str:
        url = urljoin(f"{SITE}standards/", html.unescape(m[1]))
        if url.startswith(SITE):  # a page's address on the site is its folder
            url = re.sub(r"(?:index)?\.md(?=#|$)", lambda s: "" if "index" in s[0] else "/", url)
        return f'href="{html.escape(url)}"'

    return re.sub(r'href="(?!#)([^"]+)"', full, body)


def page_html(page: str) -> tuple[str, str]:
    """The page's title and its HTML, ready to print."""
    import markdown

    page = page.replace(f"[PDF]({OUT.name}) · ", f"[Web page]({PAGE.name}) · ")
    body = markdown.markdown(
        page, extensions=["admonition", "attr_list", "def_list", "tables", "toc"]
    )
    title = re.search(r"^# (.+)$", page, re.MULTILINE)[1]
    return title, (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
                   f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
                   f"<body>{full_links(body)}</body></html>")  # fmt: skip


def main() -> int:
    """Write the PDF."""
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader, PdfWriter

    page = PAGE.read_text(encoding="utf-8")
    title, source = page_html(page)
    notice = layout.notice()
    footer = ('<div style="font: 7pt sans-serif; color: #5c677d; width: 100%; padding: 0 18mm;'
              f' display: flex; justify-content: space-between"><span>{html.escape(notice)}</span>'
              '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span>'
              "</div>")  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        src = Path(tmp) / "page.html"
        src.write_text(source, encoding="utf-8")
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        tab = browser.new_page()
        tab.goto(src.as_uri(), wait_until="load")
        raw = tab.pdf(format="Letter", print_background=True, tagged=True, outline=True,
                      display_header_footer=True, header_template="<span></span>",
                      footer_template=footer,
                      margin={"top": "18mm", "bottom": "20mm", "left": "18mm",
                              "right": "18mm"})  # fmt: skip
        browser.close()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(raw)))
    now = datetime.now(UTC).strftime("D:%Y%m%d%H%M%S+00'00'")
    writer.metadata = {
        "/Title": title, "/Author": "ictdesign.dev", "/Creator": "ictdesign.dev",
        "/Producer": "ictdesign.dev", "/Subject": notice, "/CreationDate": now, "/ModDate": now,
        DIGEST: digest(page),
    }  # fmt: skip
    writer.write(OUT)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(writer.pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
