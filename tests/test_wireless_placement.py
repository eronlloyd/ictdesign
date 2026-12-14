import doctest

import pytest

from ictdesign.network.wireless import placement as mod
from ictdesign.network.wireless.das import parse
from ictdesign.network.wireless.placement import (
    PlacedAntenna,
    Placement,
    PlacementError,
    inside,
)

TREE = parse("BDA 30dBm/1 > split:2(ant:ceiling-omni:A1 | ant:ceiling-omni:A2)")
SQUARE = ((0, 0), (10000, 0), (10000, 10000), (0, 10000))


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_inside():
    assert inside((5000, 5000), SQUARE)
    assert inside((0, 5000), SQUARE) and inside((10000, 10000), SQUARE)
    assert not inside((10001, 5000), SQUARE)
    ell = ((0, 0), (10000, 0), (10000, 4000), (4000, 4000), (4000, 10000), (0, 10000))
    assert inside((2000, 8000), ell) and not inside((8000, 8000), ell)


def test_check_finds_unplaced_unknown_and_off_floor():
    p = Placement((PlacedAntenna("A1", 5000, 5000), PlacedAntenna("X", 20000, 5000)))
    kinds = [(x.kind, x.refs) for x in p.check(TREE, outline=SQUARE)]
    assert kinds == [("unplaced", ("A2",)), ("unknown", ("X",)), ("position", ("X",))]


def test_bad_placements():
    with pytest.raises(PlacementError):
        Placement((PlacedAntenna("A1", 0, 0), PlacedAntenna("A1", 1, 1)))
    with pytest.raises(PlacementError):
        PlacedAntenna("A1", 0, 0, height_m=-1)
    with pytest.raises(PlacementError):
        Placement(()).antenna("A1")
    assert PlacedAntenna("A1", 1, 2).point == (1, 2)
