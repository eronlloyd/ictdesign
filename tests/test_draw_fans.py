import doctest

from ictdesign.draw import Drawing, fans
from ictdesign.draw.fans import fan_bands
from ictdesign.draw.svg import to_svg
from ictdesign.geometry.plan import area_and_centroid, visibility


def test_module_doctests():
    assert doctest.testmod(fans).failed == 0


def test_bands_tile_the_fan_without_overlap():
    rays = visibility((0, 0), radius_mm=10000, start_deg=0, end_deg=60, step_deg=1)
    shapes, styles = fan_bands((0, 0), rays, [(2000, "Near", "#111111"),
                                              (5000, "Mid", "#222222"),
                                              (10000, "Far", "#333333")])  # fmt: skip
    total = sum(area_and_centroid(s.points)[0] for s in shapes)
    whole = area_and_centroid(fan_bands((0, 0), rays, [(10000, "All", "#000")])[0][0].points)[0]
    assert total == abs(total) and abs(total - whole) / whole < 1e-9
    assert list(styles) == ["fan-near", "fan-mid", "fan-far"]


def test_a_wall_cuts_the_far_bands_short_and_svg_carries_opacity():
    wall = ((3000, -5000), (3000, 5000))
    rays = visibility((0, 0), [wall], radius_mm=10000, start_deg=-20, end_deg=20, step_deg=1)
    shapes, styles = fan_bands((0, 0), rays, [(2000, "Near", "#111111"),
                                              (8000, "Far", "#222222")], opacity=0.5)  # fmt: skip
    far = shapes[1]
    assert max(x for x, _ in far.points) <= 3000 + 1e-6
    d = Drawing(view=(0, -5000, 10000, 10000), styles=styles).add(*shapes)
    assert 'fill-opacity="0.5"' in to_svg(d)
