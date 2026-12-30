"""Whether two polygons share area, against a count of points inside both."""

import math
import random

import pytest

from ictdesign.geometry.plan import inside, polygons_overlap

ELL = [(0, 0), (9, 0), (9, 4), (5, 4), (5, 9), (0, 9)]


def moved(poly, dx, dy):
    return [(x + dx, y + dy) for x, y in poly]


def star(rng, cx, cy):
    """A simple polygon, seldom convex: corners at rising angles, at any distance."""
    n = rng.randint(3, 9)
    angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(n))
    return [(cx + r * math.cos(a), cy + r * math.sin(a))
            for a in angles for r in [rng.uniform(10, 50)]]  # fmt: skip


def test_touching_is_not_overlapping():
    square = [(5, 4), (9, 4), (9, 9), (5, 9)]
    assert not polygons_overlap(ELL, square)
    assert not polygons_overlap(square[::-1], ELL)
    assert polygons_overlap(ELL, moved(square, -0.1, 0))
    assert not polygons_overlap(ELL, moved(square, -0.1, 0), tol=0.2)
    assert not polygons_overlap(ELL, moved(ELL, 20, 0))


def test_one_inside_the_other_or_the_same():
    assert polygons_overlap(ELL, ELL)
    assert polygons_overlap(ELL, [(1, 1), (2, 1), (2, 2), (1, 2)])


def test_crossing_with_no_corner_inside():
    wide = [(0, 4), (10, 4), (10, 6), (0, 6)]
    tall = [(4, 0), (6, 0), (6, 10), (4, 10)]
    assert polygons_overlap(wide, tall)


@pytest.mark.parametrize("seed", range(60))
def test_agrees_with_points_inside_both(seed):
    rng = random.Random(seed)
    a = star(rng, 0, 0)
    b = star(rng, rng.uniform(-70, 70), rng.uniform(-70, 70))
    both = any(inside((x, y), a) and inside((x, y), b)
               for x in range(-60, 61, 2) for y in range(-60, 61, 2))  # fmt: skip
    if both:
        assert polygons_overlap(a, b)
    else:  # what the points missed is thin
        assert not polygons_overlap(a, b, tol=12)
    assert polygons_overlap(a, b) == polygons_overlap(b, a)
