"""Each page of the docs site gets its own description: scripts/docs_descriptions.py."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # it imports docs_indexes, as a script does
try:
    spec = importlib.util.spec_from_file_location("about", ROOT / "scripts/docs_descriptions.py")
    about = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(about)
finally:
    sys.path.remove(str(ROOT / "scripts"))


def test_the_first_paragraph_of_prose_describes_a_page():
    page = (
        "# `ictdesign.power.ups`\n\n![A one-line](<https://x.dev/a.svg>)\n\n- A list\n\n"
        "UPS and *batteries*, sized with [`runtime`](<https://x.dev/r/index.md>) (#324, step 3)."
        "\n\nMore.\n"
    )
    assert about.first_paragraph(page) == "UPS and batteries, sized with runtime."


def test_a_data_file_is_described_by_its_opening_comment():
    page = "# `ups.toml`\n\n```text\nUPS sizing:\nthe factors (#324).\n\nFields: x\n```\n\n1. IEC\n"
    assert about.first_paragraph(page) == "UPS sizing: the factors."


@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("One. Two.", "One. Two."),
        ("One is here. Two is over the limit.", "One is here."),
        ("A sentence with, no end in reach", "A sentence with…"),
    ],
)
def test_a_long_description_ends_at_a_sentence_or_a_word(text, short):
    assert about.shorten(text, 20) == short


def test_descriptions_go_into_the_page_and_llms_txt(tmp_path):
    site, docs = tmp_path / "site", tmp_path / "docs"
    head = '<meta name="description" content="Site."><meta property="og:description" content="S">'
    for page, text in {"": "Home page of the site.", "howto/ifc/": "Unused.", "bare/": "#"}.items():
        (site / page).mkdir(parents=True, exist_ok=True)
        (site / page / "index.html").write_text(head)
        (site / page / "index.md").write_text(text)
    (docs / "howto").mkdir(parents=True)
    (docs / "howto/ifc.md").write_text(
        '---\nindex: 1\nsummary: "racks & \\"tray\\"."\n---\n# IFC\n'
    )
    link = "- [Page](<https://www.ictdesign.dev/{}index.md>)"
    pages = ("", "howto/ifc/", "bare/")
    (site / "llms.txt").write_text("\n".join(link.format(p) for p in pages))

    for _ in range(2):  # a second run changes nothing
        assert about.write(site, docs) == (2, ["bare/"])
        assert (site / "llms.txt").read_text().splitlines() == [
            link.format("") + ": Home page of the site.",
            link.format("howto/ifc/") + ': Racks & "tray".',
            link.format("bare/"),
        ]
        html = (site / "howto/ifc/index.html").read_text()
        assert html.count('content="Racks &amp; &quot;tray&quot;."') == 2
        assert (site / "index.html").read_text() == head  # the home page keeps the site's own


def test_the_menus_lose_their_indents_and_nothing_else():
    script = "<script>\n    a = `\n    b`\n</script>"
    head, content = "<head>\n    <title>\n  T</title>", "<article>\n    <pre>  x\n    y</pre>"
    menu = "<nav>\n      <a>\n\n        One  two\n      </a>\n"
    page = f"{head}{menu}{script}\n    </nav>{content}"
    lighter = f"{head}<nav>\n<a>\nOne  two\n</a>\n{script}\n</nav>{content}"
    assert about.without_indents(page) == lighter
    assert about.without_indents(lighter) == lighter
    for other in ("<p>\n  no menu</p>", f"{content}\n  <nav>\n  </nav>"):
        assert about.without_indents(other) == other


def test_no_built_site(tmp_path):
    assert about.main(["--site", str(tmp_path)]) == 2
