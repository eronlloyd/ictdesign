"""The home page shows the newest posts and releases: scripts/docs_home.py."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # the script imports its neighbors
spec = importlib.util.spec_from_file_location("docs_home", ROOT / "scripts/docs_home.py")
docs_home = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(docs_home)
finally:
    sys.path.remove(str(ROOT / "scripts"))


def _post(n: int) -> str:
    return (
        '<article class="md-post md-post--excerpt"><time datetime="x">December '
        f"{n}, 2026</time>"
        f'<h2 id="p"><a class="toclink" href="p{n}/">Post {n} &amp; more</a></h2>'
        f"<p>About\n<code>x</code> &lt; {n}.</p></article>"
    )


@pytest.fixture
def site(tmp_path):
    """A small built site with four posts and four releases, newest first."""
    for folder in ("blog", "releases"):
        (tmp_path / folder).mkdir()
    (tmp_path / "index.html").write_text('<p>Before</p><div id="latest"></div><p>After</p>')
    (tmp_path / "blog/index.html").write_text("".join(_post(n) for n in (9, 8, 7, 6)))
    (tmp_path / "releases/index.html").write_text(
        '<ul><li><a href="0.4.0/">0.4.0</a> (2026-12-11): See the <a href="/x/">release\n'
        "post</a>.</li>"
        + "".join(f'<li><a href="0.{n}.0/">0.{n}.0</a> (2026-12-05)</li>' for n in (3, 2, 1))
        + "</ul>"
    )
    return tmp_path


def test_the_home_page_shows_the_newest_posts_and_releases(site):
    assert docs_home.main(["--site", str(site)]) == 0
    home = (site / "index.html").read_text()
    assert home.startswith("<p>Before</p>")
    assert home.endswith("<p>After</p>")
    assert '<a href="blog/p9/">Post 9 &amp; more</a>' in home
    assert "<p>About x &lt; 7.</p>" in home
    assert "blog/p6/" not in home
    assert '<a href="releases/0.4.0/">0.4.0</a> (2026-12-11): See the release post.' in home
    assert "releases/0.2.0/" in home
    assert "releases/0.1.0/" not in home


def test_running_it_again_changes_nothing(site):
    docs_home.write(site)
    first = (site / "index.html").read_text()
    docs_home.write(site)
    assert (site / "index.html").read_text() == first


@pytest.mark.parametrize("page", ["index.html", "blog/index.html", "releases/index.html"])
def test_a_page_it_cannot_read_fails(site, page, capsys):
    (site / page).write_text("<p>Nothing here</p>")
    assert docs_home.main(["--site", str(site)]) == 1
    assert capsys.readouterr().err


def test_the_real_home_page_has_the_place_for_them():
    assert (ROOT / "docs/index.md").read_text(encoding="utf-8").count(
        '<div id="latest"></div>'
    ) == 1
