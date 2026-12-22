"""The press kits in docs/press/<version>/: every feature names a drawing the docs show.

``scripts/press_kit.py`` runs the examples and lays out the PDFs; that needs a browser, so it
is run by hand before a release. These checks are the cheap part: the kit's words name pages
and drawings that exist, so the next run of the script finds every example.
"""

import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import docs_outputs  # noqa: E402 (a script, found once its folder is on the path)

KITS = sorted((ROOT / "docs" / "press").glob("*/kit.toml"))


def _load(path: Path) -> dict:
    return tomllib.loads(path.read_text())


def test_there_is_a_kit():
    assert KITS, "no docs/press/<version>/kit.toml"


@pytest.mark.parametrize("path", KITS, ids=lambda p: p.parent.name)
def test_kit_names_drawings_the_docs_show(path):
    kit = _load(path)
    assert kit["version"].startswith(path.parent.name)
    images = []
    for f in kit["feature"]:
        page = ROOT / f["page"]
        assert page.exists(), f["page"]
        shown = {
            Path(m.group(2)).name
            for b in docs_outputs.blocks(page)
            for m in b.markers
            if m.group(2)
        }
        assert f["image"] in shown, f"{f['page']} shows no {f['image']}"
        assert f["area"] in {a["name"] for a in kit["area"]}, f["area"]
        images.append(f["image"])
    assert len(images) == len(set(images)), "a drawing is in the kit twice"
    assert set(kit.get("product_pictures", [])) <= set(images)
    assert (ROOT / kit["card"]).exists()


@pytest.mark.parametrize("path", KITS, ids=lambda p: p.parent.name)
def test_kit_pdfs_carry_the_notice(path):
    from pypdf import PdfReader

    kit = _load(path)
    notice = f"© {kit['release_date'].year} ictdesign.dev · CC BY 4.0"
    v = kit["version"].removesuffix(".0")
    for name in ("feature-catalog", "product-sheet"):
        pdf = path.parent / f"ictdesign-{v}-{name}.pdf"
        assert pdf.exists(), pdf.name
        reader = PdfReader(pdf)
        assert reader.metadata["/Keywords"] == notice
        assert reader.metadata["/Producer"] == "ictdesign.dev"
        assert notice in reader.pages[-1].extract_text()
