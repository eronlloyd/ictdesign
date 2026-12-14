import doctest

import pytest

from ictdesign.draw import Drawing, to_svg
from ictdesign.draw import section as section_module
from ictdesign.draw.section import Section, SectionError, clip_ray


def test_module_doctests():
    assert doctest.testmod(section_module).failed == 0


def test_page_points_put_elevation_up_and_stretch_it():
    s = Section(vertical_scale=3, origin=(100, 50))
    assert s.page(0, 0) == (100.0, 50.0)
    assert s.page(10, 20) == (110.0, -10.0)
    with pytest.raises(SectionError):
        Section(vertical_scale=0)


def test_clip_ray_takes_the_nearest_obstruction_and_ignores_the_one_it_starts_in():
    boxes = [(1000, 0, 1200, 2000), (2000, 0, 2200, 2000), (2900, 900, 3100, 1100)]
    hit = clip_ray((3000, 1000), (0, 1000), boxes)
    assert (hit.index, hit.point) == (1, (2200.0, 1000.0))
    assert clip_ray((3000, 3000), (0, 3000), boxes) is None
    assert clip_ray((3000, 1000), (2500, 1000), boxes) is None  # stops short of every box


def test_a_ray_that_clears_reaches_its_end_and_a_blocked_one_stops():
    s = Section()
    line, hit = s.ray((0, 0), (100, 0))
    assert hit is None and (line.x2, line.y2) == (100.0, 0.0)
    line, hit = s.ray((0, 0), (100, 0), obstacles=[(50, -10, 60, 10)])
    assert hit is not None and (line.x2, line.y2) == (50.0, 0.0)


def test_level_reads_the_real_height_at_any_vertical_scale():
    for scale in (1, 2.5, 10):
        dim = Section(vertical_scale=scale).level(0, 1000, 1123.4)
        assert dim.text == "123.4 mm"
        assert abs(dim.y1 - dim.y2) == pytest.approx(123.4 * scale)
    assert Section().level(0, 5, 0, text="C = {:g}").text == "C = 5"


def test_a_section_writes_to_svg_pdf_and_dxf():
    s = Section(vertical_scale=2)
    line, _ = s.ray((3000, 1200), (0, 1300))
    d = (
        Drawing(stroke=10, font=100)
        .add(
            s.profile([(0, 0), (3000, 0), (3000, 300)]),
            line,
            s.mark(3000, 1200),
            s.level(3000, 0, 300),
        )
        .fit(100)
    )
    assert "<line" in to_svg(d) and "<circle" in to_svg(d)
    pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf

    assert b"LINE" in to_dxf(d)
    pytest.importorskip("reportlab")
    from ictdesign.draw.pdf import pdf_file

    assert pdf_file(d).startswith(b"%PDF")
