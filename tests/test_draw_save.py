"""A drawing saves itself in the format its file name ends in."""

import pytest

from ictdesign.draw import Drawing, Rect, svg_file
from ictdesign.draw.drawing import DrawingError


@pytest.fixture
def drawing():
    return Drawing().add(Rect(0, 0, 100, 50)).fit(5)


@pytest.mark.parametrize(
    ("name", "start", "needs"),
    [
        ("plan.svg", b"<", None),
        ("plan.pdf", b"%PDF", "reportlab"),
        ("plan.PNG", b"\x89PNG", "PIL"),
        ("plan.dxf", b"  0\nSECTION", "ezdxf"),
    ],
)
def test_the_ending_chooses_the_format(drawing, tmp_path, name, start, needs):
    if needs:
        pytest.importorskip(needs)
    assert drawing.save(tmp_path / name) is None  # so a prompt shows nothing
    assert (tmp_path / name).read_bytes().replace(b"\r\n", b"\n").startswith(start)


def test_an_svg_is_the_one_svg_file_writes_and_replaces_the_old(drawing, tmp_path):
    path = tmp_path / "plan.svg"
    path.write_text("old")
    drawing.save(str(path))
    assert path.read_bytes() == svg_file(drawing)


@pytest.mark.parametrize("name", ["plan.jpg", "plan", ".svg"])
def test_another_ending_is_refused_and_writes_nothing(drawing, tmp_path, name):
    with pytest.raises(DrawingError, match=r"use \.svg, \.pdf, \.png or \.dxf"):
        drawing.save(tmp_path / name)
    assert not (tmp_path / name).exists()


def test_a_floor_plan_at_real_size_saves_as_a_picture(tmp_path):
    """A floor of 26 by 18 m is far past what 200 dots an inch allow."""
    from PIL import Image

    from ictdesign.draw.png import LONGEST_PX
    from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect

    d = floor_plan(Layout(Floor("Level 1", rect(0, 0, 18000, 26000))))
    d.save(tmp_path / "plan.png")
    with Image.open(tmp_path / "plan.png") as img:
        assert img.height == LONGEST_PX
        assert img.width == pytest.approx(LONGEST_PX * d.view[2] / d.view[3], abs=1)
