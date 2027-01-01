"""The structural grid found from a floor's columns, and drawn over its plan."""

import re

import pytest

from ictdesign.draw import to_svg
from ictdesign.planning.floor.areas import FloorGrid, add_grid
from ictdesign.spaces.column_lines import LAYER, add_column_lines, column_lines
from ictdesign.spaces.floor import Floor, Grid, Keepout, Layout, floor_plan, rect
from ictdesign.spaces.structural import ColumnGrid


def _floor(*columns, grids=()):
    """A hall with a 400 mm column centered at each (name, x, y)."""
    kept = [Keepout(n, rect(x - 200, y - 200, 400, 400), "column") for n, x, y in columns]
    door = Keepout("Exit", rect(0, 1000, 100, 1000), "door")
    return Floor("Hall 1", rect(0, 0, 36000, 24000), [*kept, door], grids=grids)


def _names(floor):
    lines = column_lines(floor)
    return [x.name for x in lines.xs], [y.name for y in lines.ys]


def test_the_lines_of_a_made_grid_come_back():
    grid = ColumnGrid.even(36000, 24000, max_span_x_mm=9000, max_span_y_mm=8000)
    floor = Floor("Hall 1", rect(0, 0, 36000, 24000), grid.keepouts())
    lines = column_lines(floor)
    assert tuple(x.at_mm for x in lines.xs) == grid.xs_mm == (9000, 18000, 27000)
    assert tuple(y.at_mm for y in lines.ys) == grid.ys_mm == (8000, 16000)
    assert lines.xs[1].columns == ("A2", "B2")
    assert _names(floor) == (["1", "2", "3"], ["A", "B"])


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (("D7", "D8", "E7", "E8"), (["7", "8"], ["D", "E"])),
        (("d-7", "d-8", "e-7", "e-8"), (["7", "8"], ["D", "E"])),
        (("D7", "E7", "D8", "E8"), (["D", "E"], ["7", "8"])),  # letters along x
        (("C1", "C2", "C3", "C4"), (["1", "2"], ["A", "B"])),  # a count, not a grid
        (("D7", "D8", "E7", "Column 9"), (["1", "2"], ["A", "B"])),
        (("D7", "D8", "E8", "E7"), (["1", "2"], ["A", "B"])),  # they don't agree
    ],
)
def test_names_come_from_the_columns_where_they_agree(names, expected):
    at = ((9000, 8000), (18000, 8000), (9000, 16000), (18000, 16000))
    assert _names(_floor(*((n, *p) for n, p in zip(names, at, strict=True)))) == expected


def test_one_row_counted_with_a_c_is_not_line_c():
    assert _names(_floor(("C1", 9000, 8000), ("C2", 18000, 8000))) == (["1", "2"], ["A"])


def test_a_column_a_little_off_stays_on_its_line_and_one_far_off_has_its_own():
    lines = column_lines(_floor(("a", 9000, 8000), ("b", 18000, 8100), ("c", 27000, 8600)))
    assert [(y.at_mm, y.columns) for y in lines.ys] == [(8050, ("a", "b")), (8600, ("c",))]


def test_a_row_that_drifts_does_not_become_one_line():
    drift = [(str(i), 3000 * (i + 1), 8000 + 90 * i) for i in range(10)]
    for y in column_lines(_floor(*drift)).ys:
        assert all(abs(8000 + 90 * int(c) - y.at_mm) <= 100.1 for c in y.columns)


def test_a_floor_with_no_columns_has_no_grid():
    layout = Layout(_floor())
    assert not column_lines(layout.floor)
    d = floor_plan(layout)
    before = to_svg(d)
    assert to_svg(add_column_lines(d, layout)) == before


@pytest.mark.parametrize("visible", [True, False])
def test_the_grid_is_drawn_on_a_layer_that_can_be_hidden(visible):
    layout = Layout(_floor(("B2", 9000, 8000), ("B3", 18000, 8000)))
    svg = to_svg(add_column_lines(floor_plan(layout), layout, visible=visible))
    group = re.search(rf'<g [^>]*data-layer="{LAYER}"[^>]*>', svg)[0]
    assert 'inkscape:label="Structural grid"' in group
    assert ('display="none"' in group) is not visible
    assert "Line 3: 1 column, 9 m from line 2" in svg
    assert "Line B: 2 columns" in svg


def test_a_building_grid_the_floor_has_is_not_drawn_twice():
    layout = Layout(_floor(("A1", 9000, 8000), grids=(Grid(kind="columns", pitch_mm=9000),)))
    assert LAYER not in add_column_lines(floor_plan(layout), layout).layers


def test_the_bubbles_stand_clear_of_the_floor_tiles_and_the_title():
    layout = Layout(_floor(("A1", 300, 400), ("A2", 18000, 400)))
    d = add_grid(floor_plan(layout), layout, FloorGrid.of(layout))

    def texts(on):
        return [t for t, _, layer in d.walk() if hasattr(t, "text") and layer == on]

    tiles = min(t.y for t in texts("grid/floor-tiles"))
    add_column_lines(d, layout)
    bubbles = [t.y for t in texts(LAYER) if t.text in "12"]
    titles = [i.y for i, *_ in d.walk() if getattr(i, "text", "") == d.title]
    assert max(bubbles) + 250 < tiles
    assert max(titles) < min(bubbles) - 250
