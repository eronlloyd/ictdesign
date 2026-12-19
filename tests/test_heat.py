"""Heat grids (draw.heat, #419) and camera pixel density (security.coverage)."""

import pytest

from ictdesign.draw.heat import HeatError, StepScale, heat_grid, legend, legend_entries
from ictdesign.geometry.plan import area_and_centroid

SCALE = StepScale((10, 20), ("#eee", "#999", "#333"), "dB")


def test_scale_steps_and_names():
    assert [SCALE.step(v) for v in (5, 10, 15, 20, 99)] == [0, 1, 1, 2, 2]
    assert SCALE.names() == ["Under 10 dB", "10 to 20 dB", "20 dB or more"]
    assert StepScale((), ("#000",), "x").names() == ["Any x"]
    assert StepScale((1,), ("#000", "#fff"), labels=("Low", "High")).names() == ["Low", "High"]
    for bad in [
        ((1, 2), ("#000",)),
        ((2, 1), ("#0", "#1", "#2")),
        ((1,), ("#0", "#1"), "", ("a",)),
    ]:
        with pytest.raises(HeatError):
            StepScale(*bad)


def test_cells_of_one_step_merge_along_a_row_and_clip_to_the_polygon():
    square = ((0, 0), (4000, 0), (4000, 2000), (0, 2000))
    shapes, styles = heat_grid(square, 1000, lambda x, y: 15.0, SCALE)
    assert len(shapes) == 2  # one strip a row
    assert {s.style for s in shapes} == {"heat-1"} and set(styles) == {"heat-0", "heat-1", "heat-2"}
    tri = ((0, 0), (4000, 0), (0, 4000))
    shapes, _ = heat_grid(tri, 1000, lambda x, y: x / 100, SCALE)
    total = sum(area_and_centroid(s.points)[0] for s in shapes)
    assert total == pytest.approx(8_000_000)  # the triangle's area: cells are cut at its edge
    assert {s.title for s in shapes} == {"Under 10 dB", "10 to 20 dB", "20 dB or more"}


def test_none_leaves_a_cell_out_and_origin_aligns_cells():
    square = ((0, 0), (3000, 0), (3000, 1000), (0, 1000))
    shapes, _ = heat_grid(square, 1000, lambda x, y: None if x < 1000 else 30, SCALE)
    (only,) = shapes
    assert min(x for x, _ in only.points) == 1000
    shifted, _ = heat_grid(square, 1000, lambda x, y: 30, SCALE, origin=(500, 0))
    assert sorted({x for s in shifted for x, _ in s.points}) == [0, 3000]  # clipped to the box
    with pytest.raises(HeatError):
        heat_grid(square, 0, lambda x, y: 1, SCALE)
    with pytest.raises(HeatError):
        heat_grid(((0, 0), (1, 1)), 1, lambda x, y: 1, SCALE)


def test_legends_list_the_highest_step_first():
    assert next(t for _, t in legend_entries(SCALE)) == "20 dB or more"
    shapes = legend(SCALE, 0, 0, 100, title="Level")
    assert shapes[0].text == "Level" and len(shapes) == 7


def test_pixel_density_takes_the_best_camera_and_stops_at_walls():
    from ictdesign.security.coverage import Placement, dori_scale, pixel_density
    from ictdesign.security.video import Camera, Mount

    cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
    near = Placement(cam, Mount(height_m=3.0, tilt_deg=15), (0, 0), facing_deg=-45)
    far = Placement(cam, Mount(height_m=3.0, tilt_deg=15), (-5000, -5000), facing_deg=-45)
    one = pixel_density([far], (3000, 3000))
    both = pixel_density([far, near], (3000, 3000))
    assert both > one > 0
    wall = [((2000, 0), (0, 2000))]
    assert pixel_density([near], (3000, 3000), occluders=wall) is None
    assert pixel_density([near], (-3000, 3000)) is None  # outside its view
    scale = dori_scale()
    assert scale.step(both) >= scale.step(one) and scale.unit == "px/m"
