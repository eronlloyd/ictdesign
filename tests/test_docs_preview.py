"""The docs preview build (``scripts/docs_preview.py``): its config and how it marks pages."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("docs_preview", ROOT / "scripts/docs_preview.py")
docs_preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_preview)


def test_preview_config_from_the_real_config():
    text = (ROOT / "zensical.toml").read_text(encoding="utf-8")
    live = tomllib.loads(text)["project"]
    preview = tomllib.loads(docs_preview.preview_config(text))["project"]
    assert preview["site_url"] == "https://www.ictdesign.dev/preview/"
    assert preview["site_dir"] == "site/preview"
    blog = preview["plugins"]["blog"]
    assert blog["draft"] is True
    assert blog["draft_if_future_date"] is False
    # Everything else is the live site's.
    assert preview["nav"] == live["nav"]
    assert blog["post_url_format"] == live["plugins"]["blog"]["post_url_format"]


def test_preview_config_replaces_the_live_draft_settings():
    text = (
        'site_url = "https://example.org/"\n\n[project.plugins.blog]\ndraft = false\n'
        'draft_if_future_date = true\nblog_dir = "blog"\n\n[project.plugins.tags]\ndraft = 1\n'
    )
    preview = tomllib.loads(docs_preview.preview_config(text))
    assert preview["site_url"] == "https://example.org/preview/"
    assert preview["project"]["plugins"]["blog"] == {
        "draft": True,
        "draft_if_future_date": False,
        "blog_dir": "blog",
    }
    assert preview["project"]["plugins"]["tags"] == {"draft": 1}  # other sections untouched


def test_preview_config_needs_site_url_and_blog():
    with pytest.raises(ValueError, match="site_url"):
        docs_preview.preview_config("[project.plugins.blog]\n")


def test_mark_site(tmp_path):
    page = tmp_path / "blog" / "index.html"
    page.parent.mkdir()
    page.write_text('<html><head><title>t</title></head><body class="x"><p>Hi</p></body></html>')
    (tmp_path / "sitemap.xml").write_text("<urlset/>")
    (tmp_path / "sitemap.xml.gz").write_bytes(b"")
    assert docs_preview.mark_site(tmp_path) == 1
    html = page.read_text()
    assert html.startswith(f"<html><head>\n{docs_preview.ROBOTS}<title>")
    assert f'<body class="x">{docs_preview.BANNER}<p>' in html
    assert not list(tmp_path.glob("sitemap*"))
