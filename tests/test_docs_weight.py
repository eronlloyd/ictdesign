"""The docs site stays readable by agents: scripts/check_docs_weight.py, the source links that
stand in for embedded code, and the preview without Markdown copies."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


weight = _load("check_docs_weight")


@pytest.fixture
def site(tmp_path):
    """A small site that passes: a home page, a guide and a blog post."""
    for page in ("", "howto/tray/", "blog/post/"):
        (tmp_path / page).mkdir(parents=True, exist_ok=True)
        (tmp_path / page / "index.html").write_text("<nav></nav><article>Text</article>")
    for page in ("", "howto/tray/"):
        (tmp_path / page / "index.md").write_text("Text")
    (tmp_path / "robots.txt").write_text("User-agent: *\n")
    links = [
        f"- [Page](<{weight.SITE_URL}{p}index.md>): What it covers." for p in ("", "howto/tray/")
    ]
    (tmp_path / "llms.txt").write_text("\n".join(links))
    return tmp_path


def test_a_light_site_passes(site):
    assert weight.problems(site) == []
    assert weight.main(["--site", str(site)]) == 0


def test_a_heavy_page_fails(site):
    text = "<article>" + "x" * (weight.MAX_PAGE_KB * 1000)
    (site / "howto/tray/index.html").write_text(text)
    assert [p for p in weight.problems(site) if "howto/tray/index.html is" in p]


def test_a_long_menu_before_the_content_fails(site):
    text = "<nav>" + "x" * (weight.MAX_MENU_KB * 1000) + "</nav><article>Text</article>"
    (site / "howto/tray/index.html").write_text(text)
    assert [p for p in weight.problems(site) if "before its content" in p]


def test_a_page_missing_from_llms_txt_fails(site):
    (site / "topics").mkdir()
    (site / "topics/index.html").write_text("<article>Text</article>")
    assert weight.problems(site) == ["llms.txt doesn't list topics/index.md"]


def test_a_page_without_a_description_fails(site):
    text = (site / "llms.txt").read_text()
    (site / "llms.txt").write_text(text.removesuffix(": What it covers."))
    assert weight.problems(site) == ["llms.txt has no description of howto/tray/index.md"]


def test_a_dead_link_in_llms_txt_fails(site):
    (site / "howto/tray/index.md").unlink()
    assert weight.problems(site) == ["llms.txt lists howto/tray/index.md, which isn't there"]


@pytest.mark.parametrize("name", ["robots.txt", "llms.txt"])
def test_a_missing_file_fails(site, name):
    (site / name).unlink()
    assert f"{name} is missing" in weight.problems(site)


def test_no_built_site(tmp_path):
    assert weight.main(["--site", str(tmp_path)]) == 2


def test_the_preview_writes_no_markdown_copies():
    """The preview shows drafts, and a Markdown page can't carry noindex."""
    text = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    preview = tomllib.loads(_load("docs_preview").preview_config(text))
    assert preview["project"]["plugins"]["llmstxt"]["enabled"] is False


def test_the_source_link_follows_the_summary():
    pytest.importorskip("griffe")
    source = _load("griffe_source")
    link = f"[Source code: `src/a.py`]({source.BLOB}src/a.py)"
    assert source.with_link("Summary.\n\nMore.", "src/a.py") == f"Summary.\n\n{link}\n\nMore."
    assert source.with_link("", "src/a.py") == link
