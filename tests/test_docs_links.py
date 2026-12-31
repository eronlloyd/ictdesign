"""The built docs site has no dead links: scripts/check_docs_links.py."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("links", ROOT / "scripts/check_docs_links.py")
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)
# a page of the docs site, by its address; reference and release pages are written by the build too
SITE_LINK = re.compile(r"https://(www|docs)\.ictdesign\.dev/([\w./-]*(?:/|\.json))")


@pytest.fixture
def site(tmp_path):
    """A small site whose links all work: ``write`` adds a page."""

    def write(page: str, html: str) -> None:
        (tmp_path / page).mkdir(parents=True, exist_ok=True)
        (tmp_path / page / "index.html").write_text(html)

    write("", '<a href="howto/tray/#fill">Tray</a> <img src="logo.svg#only-light">')
    write("howto/tray", '<h2 id="fill">Fill</h2> <a href="../../">Home</a> <a href="#fill">Up</a>')
    (tmp_path / "logo.svg").write_text("<svg/>")
    return tmp_path, write


def test_working_links_pass(site):
    folder, _ = site
    assert links.problems(folder) == []
    assert links.main(["--site", str(folder)]) == 0


@pytest.mark.parametrize(
    ("link", "problem"),
    [
        ("docs/howto/ifc.md", "releases/docs/howto/ifc.md"),
        ("../howto/tray/#gone", "howto/tray/index.html#gone"),
        ("/missing.png", "missing.png"),
        ("https://www.ictdesign.dev/missing/", "missing"),
        ("#gone", "releases/index.html#gone"),
    ],
)
def test_a_dead_link_is_reported_with_its_page(site, link, problem):
    folder, write = site
    write("releases", f'<a href="{link}">Link</a>')
    assert links.problems(folder) == [f"{problem} isn't there: linked from releases/index.html"]
    assert links.main(["--site", str(folder)]) == 1


def test_other_sites_the_preview_and_missing_downloads_are_left_alone(site):
    folder, write = site
    write("resources", '<a href="https://example.com/x">X</a> <a href="sheets/poe.pdf">PDF</a>')
    write("preview", '<a href="gone/">Draft</a>')
    assert links.problems(folder) == []
    (folder / "resources/sheets").mkdir()  # downloads were built, so a missing one counts
    assert len(links.problems(folder)) == 1


def test_no_built_site(tmp_path):
    assert links.main(["--site", str(tmp_path)]) == 2


def test_links_to_the_site_from_the_code_and_the_change_notes_go_somewhere():
    """They are read on GitHub and in an editor, where the built site's check never looks."""
    docs, dead = ROOT / "docs", []
    files = [*(ROOT / "changelog.d").glob("*.md"), *(ROOT / "src").rglob("*.py")]
    for file in files:
        for host, page in SITE_LINK.findall(file.read_text(encoding="utf-8")):
            path = docs / page.strip("/")
            if host != "www" or not (
                path.with_suffix(".md").is_file() or (path / "index.md").is_file() or path.is_file()
            ):
                dead.append(f"{file.relative_to(ROOT)}: https://{host}.ictdesign.dev/{page}")
    assert not dead
