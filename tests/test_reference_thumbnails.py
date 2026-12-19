"""The API reference's front page shows a thumbnail for every area, each opening that area."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "docs" / "reference" / "index.md"
CARD = re.compile(r"\[!\[[^\]]+\]\(images/(\w+)\.svg\)\]\((\w+)/index\.md\)")


def _script(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_area_has_a_card_that_opens_it():
    areas = _script(ROOT / "scripts" / "docs_reference.py").AREAS
    cards = CARD.findall(INDEX.read_text(encoding="utf-8"))
    assert [image for image, _ in cards] == areas
    assert all(image == page for image, page in cards)
    for area in areas:
        assert (ROOT / "docs" / "reference" / area / "index.md").exists()
        assert (ROOT / "docs" / "reference" / "images" / f"{area}.svg").exists()


def test_thumbnails_share_one_frame_and_carry_the_credit():
    thumbs = _script(ROOT / "examples" / "reference" / "thumbnails.py")
    areas = _script(ROOT / "scripts" / "docs_reference.py").AREAS
    assert list(thumbs.AREAS) == areas
    drawings = thumbs.drawings()
    assert {d.view for d in drawings.values()} == {(0.0, 0.0, thumbs.WIDTH_MM, thumbs.HEIGHT_MM)}
    for name, data in thumbs.files().items():
        assert b"<dc:creator>ictdesign.dev</dc:creator>" in data, name
        assert b"ictdesign.dev \xc2\xb7 CC BY 4.0" in data, name


def test_a_thumbnail_fits_its_drawing_inside_the_padding():
    from ictdesign.draw import Drawing, Rect

    thumbs = _script(ROOT / "examples" / "reference" / "thumbnails.py")
    wide = Drawing(view=(10, 20, 400, 100)).add(Rect(10, 20, 400, 100, fill="#257de0"))
    d = thumbs.thumbnail(wide, "A wide box")
    x0, _, x1, _ = d.bounds()
    assert (x0, x1) == (0.0, thumbs.WIDTH_MM)  # the white frame
    box = Drawing().add(*d.items[1:]).bounds()
    assert round(box[0], 9) == thumbs.PAD_MM and round(box[2], 9) == thumbs.WIDTH_MM - thumbs.PAD_MM
    assert round((box[1] + box[3]) / 2, 9) == thumbs.HEIGHT_MM / 2  # centered in height


def test_the_area_cards_are_written_from_the_script():
    script = _script(ROOT / "scripts" / "docs_reference.py")
    assert list(script.CARDS) == script.AREAS
    text = INDEX.read_text(encoding="utf-8")
    assert script.index_page(text) == text, "Run: uv run python scripts/docs_reference.py"
