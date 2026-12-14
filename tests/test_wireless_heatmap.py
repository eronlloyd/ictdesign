import doctest

import pytest

from ictdesign.draw import to_svg
from ictdesign.network.wireless import heatmap as mod
from ictdesign.network.wireless.coverage import coverage
from ictdesign.network.wireless.das import parse
from ictdesign.network.wireless.heatmap import (
    BAND_COLORS,
    UNDER_COLOR,
    HeatMapError,
    band_edges,
    bands,
    heat_layer,
    heat_map,
)
from ictdesign.network.wireless.materials import Wall
from ictdesign.network.wireless.placement import PlacedAntenna, Placement

TREE = parse("BDA 0dBm/4 > coax:1/2:20 > split:2(ant:ceiling-omni:A1 | ant:ceiling-omni:A2)")
PLACED = Placement((PlacedAntenna("A1", 8_000, 6_000), PlacedAntenna("A2", 32_000, 6_000)))
L_SHAPE = ((0, 0), (40_000, 0), (40_000, 12_000), (20_000, 12_000), (20_000, 30_000),
           (0, 30_000))  # fmt: skip


def test_doctests():
    assert doctest.testmod(mod).failed == 0


def test_bands_and_their_names():
    table = bands(band_edges(-95, step_db=10, count=2))
    assert [b.name for b in table] == [
        "Under −95 dBm", "−95 to −85 dBm", "−85 dBm or more",
    ]  # fmt: skip
    assert table[0].color == UNDER_COLOR and table[-1].color == BAND_COLORS[-1]
    assert [b.color for b in bands([-95, -85, -75, -65])[1:]] == list(BAND_COLORS)
    with pytest.raises(HeatMapError):
        bands([-85, -95])
    with pytest.raises(HeatMapError):
        band_edges(-95, count=9)


def test_cells_merge_into_strips_and_every_band_is_drawn():
    cov = coverage(TREE, PLACED, mhz=860, outline=L_SHAPE, cell_mm=1000)
    group = heat_layer(cov, L_SHAPE, threshold_dbm=-60, legend=False)
    fills = [it for it in group.items if getattr(it, "layer", "") == "spaces/coverage"]
    assert len(fills) < len(cov.cells) / 4
    area = sum(it.w * it.h for it in fills if hasattr(it, "w")) / 1e6
    assert area == pytest.approx(cov.area_m2, rel=1e-6)  # a rectangle-cell floor: all strips
    used = {it.fill for it in fills}
    edges = list(band_edges(-60))
    expect = {bands(edges)[sum(c.dbm >= e for e in edges)].color for c in cov.cells}
    assert used == expect


def test_clipped_cells_are_drawn_as_their_part_on_the_floor():
    slant = ((0, 0), (20_500, 0), (10_000, 10_500), (0, 10_500))
    cov = coverage(TREE, PLACED, mhz=860, outline=slant, cell_mm=1000)
    group = heat_layer(cov, slant, threshold_dbm=-95, legend=False)
    polys = [it for it in group.items if getattr(it, "layer", "") == "spaces/coverage"
             and hasattr(it, "points")]  # fmt: skip
    assert polys


def test_legend_goes_in_an_open_corner():
    cov = coverage(TREE, PLACED, mhz=860, outline=L_SHAPE, cell_mm=1000)
    group = heat_layer(cov, L_SHAPE, threshold_dbm=-95)
    frame = next(it for it in group.items if getattr(it, "layer", "") == "notes")
    assert frame.x >= 20_000 and frame.y >= 12_000  # the L's open southeast corner
    square = ((0, 0), (20_000, 0), (20_000, 20_000), (0, 20_000))
    cov = coverage(TREE, PLACED, mhz=860, outline=square, cell_mm=2000)
    group = heat_layer(cov, square, threshold_dbm=-95)
    frame = next(it for it in group.items if getattr(it, "layer", "") == "notes")
    assert frame.x > 20_000  # no corner is open: beside the plan


def test_heat_map_draws_walls_antennas_and_the_share():
    walls = [Wall((20_000, 0), (20_000, 12_000), loss_db=10, name="Corridor wall")]
    crit = [((1000, 20_000), (9000, 20_000), (9000, 28_000), (1000, 28_000))]
    cov = coverage(TREE, PLACED, mhz=860, outline=L_SHAPE, walls=walls, cell_mm=1000,
                   critical=crit)  # fmt: skip
    svg = to_svg(heat_map(cov, L_SHAPE, threshold_dbm=-95, walls=walls, placement=PLACED,
                          critical=crit))  # fmt: skip
    for text in ("A1", "A2", "Corridor wall", "Critical area", "Downlink at 860 MHz", "5 m",
                 "of the floor at −95 dBm or more", "multi-wall"):  # fmt: skip
        assert text in svg, text
    with pytest.raises(HeatMapError):
        heat_layer(cov, ((0, 0), (5000, 0), (5000, 5000)), threshold_dbm=-95)


def test_floor_plan_takes_a_heat_layer():
    from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect

    outline = rect(0, 0, 12_000, 9_600)
    lay = Layout(Floor("Room 101", outline))
    placed = Placement((PlacedAntenna("A1", 3_000, 3_000), PlacedAntenna("A2", 9_000, 6_000)))
    cov = coverage(TREE, placed, mhz=860, outline=outline, cell_mm=600)
    svg = to_svg(floor_plan(lay, coverage=heat_layer(cov, outline, threshold_dbm=-95,
                                                     placement=placed)))  # fmt: skip
    assert "Downlink at 860 MHz" in svg and "A2" in svg
