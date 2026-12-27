"""The package icons in ``overrides/.icons/ict``: every area and discipline has one, and every icon
a page names exists (a name that doesn't is left in the page as text)."""

import re
import sys
import tomllib
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "overrides/.icons/ict"
sys.path.insert(0, str(ROOT / "scripts"))

import docs_indexes  # noqa: E402 (needs the scripts folder on the path)
import docs_reference  # noqa: E402 (needs the scripts folder on the path)

NAMES = {p.stem for p in ICONS.glob("*.svg")}
UPCOMING = {"modules", "osp", "supports"}  # for 0.7's areas and guides; no page needs them yet


def test_every_area_has_an_icon():
    assert set(docs_reference.AREAS) <= NAMES


def test_every_howto_group_has_an_icon():
    assert set(docs_indexes.GROUPS.values()) <= NAMES


def test_pages_name_icons_that_exist():
    used = {
        name
        for page in (ROOT / "docs").rglob("*.md")
        for name in re.findall(r":ict-([a-z]+):", page.read_text(encoding="utf-8"))
    }
    assert used <= NAMES
    assert NAMES - used <= UPCOMING


@pytest.mark.parametrize("name", sorted(NAMES))
def test_icons_take_the_pages_colors(name):
    text = (ICONS / f"{name}.svg").read_text(encoding="utf-8")
    assert ET.fromstring(text).get("viewBox") == "0 0 64 64"
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", text)  # a fixed color would vanish in one theme
    assert "ict-accent" in text


def test_the_site_has_its_logo_and_favicon():
    logo = (ROOT / "overrides/.icons/brand/logo.svg").read_text(encoding="utf-8")
    assert "brand-accent" in logo
    assert "currentColor" in logo
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", logo)
    theme = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))["project"]["theme"]
    assert theme["icon"]["logo"] == "brand/logo"
    assert (ROOT / "docs" / theme["favicon"]).is_file()
    assert (ROOT / "docs/images/brand/apple-touch-icon.png").is_file()
