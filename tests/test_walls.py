import doctest

import pytest

from ictdesign.spaces import walls as walls_module
from ictdesign.spaces.floor import rect
from ictdesign.spaces.walls import WallError, WallOpening, shared_run_mm, walls


def test_module_doctests():
    assert doctest.testmod(walls_module).failed == 0


def test_sides_either_way_round_and_for_an_l():
    assert [w.side for w in walls(tuple(reversed(rect(0, 0, 4000, 3000))))] == [
        "south", "east", "north", "west"]  # fmt: skip
    ell = ((0, 0), (8000, 0), (8000, 4000), (4000, 4000), (4000, 7000), (0, 7000))
    assert [w.side for w in walls(ell)] == ["north", "east", "south", "east", "south", "west"]


def test_opening_position_fit_and_jambs():
    w = walls(rect(0, 0, 5000, 4000))[0]
    centered = WallOpening(1, 1000, 2100)
    assert centered.start_mm(w) == 2000
    assert centered.jambs(w) == ((2000.0, 0.0), (3000.0, 0.0))
    assert centered.fits(w, 2700)
    assert not WallOpening(1, 1000, 2100, offset_mm=4500).fits(w, 2700)
    assert not WallOpening(1, 1000, 2100, sill_mm=900).fits(w, 2700)
    assert WallOpening(1, 900, 2100, tag="101A").label == "101A"


@pytest.mark.parametrize(
    "kwargs",
    [{"kind": "hatch"}, {"width_mm": 0}, {"leaves": 3}, {"hinge": "left"}, {"swing": "away"}],
)
def test_bad_openings_are_refused(kwargs):
    with pytest.raises(WallError):
        WallOpening(**({"wall": 1, "width_mm": 900, "height_mm": 2100} | kwargs))


def test_walls_need_three_points_and_runs_need_one_line():
    with pytest.raises(WallError):
        walls(((0, 0), (1, 0)))
    a = walls(rect(0, 0, 4000, 4000))[1]
    assert shared_run_mm(a, walls(rect(5000, 0, 4000, 4000))[3]) == 0.0
