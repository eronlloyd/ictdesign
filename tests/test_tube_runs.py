"""Tube cables in space: their bends, the microducts that leave them and their parts in a model."""

import math
from itertools import pairwise

import pytest

from ictdesign.ifc.tubes import tube_elements
from ictdesign.pathways.blown_fiber import BlownFiberError
from ictdesign.pathways.microducts import Product
from ictdesign.pathways.tube_runs import (
    TubeRun,
    between,
    centerline,
    frames,
    length_mm,
    peel,
    tube_line,
)

SEVEN = Product.make("fp", 7, microduct="8.5-6", jacket="riser")
RUN = TubeRun("T1", SEVEN, ((0, 0, 2700), (3000, 0, 2700)))
OUT = ((1300, 0, 2700), (1300, 0, 1200))


def test_a_corner_is_turned_round_the_makers_radius():
    run = TubeRun("T1", SEVEN, ((0, 0, 0), (2000, 0, 0), (2000, 0, 2000)))
    r = 16 * 25.4  # 16 in supported
    assert run.radius_mm == pytest.approx(r)
    # two straights less a tangent each, and a quarter turn; drawn in chords, a hair shorter
    assert length_mm(run) == pytest.approx(4000 - 2 * r + math.pi * r / 2, rel=1e-3)
    assert all(math.dist(p, (2000 - r, 0, r)) == pytest.approx(r) for p in centerline(run)[1:-1])


def test_two_corners_too_close_to_turn_are_refused():
    with pytest.raises(BlownFiberError, match="can't turn"):
        centerline(TubeRun("T1", SEVEN, ((0, 0, 0), (1000, 0, 0), (1000, 500, 0), (2000, 500, 0))))


def test_the_part_of_a_line_between_two_distances():
    line = ((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (100.0, 100.0, 0.0))
    assert between(line, 50, 150) == ((50, 0, 0), (100, 0, 0), (100, 50, 0))


@pytest.mark.parametrize("end", [(3000, 0, 0), (0, 3000, 0), (0, 0, 3000), (2000, 2000, 0)])
def test_the_tubes_keep_their_places_whichever_way_the_cable_runs(end):
    run = TubeRun("T1", SEVEN, ((0, 0, 0), end))
    line = centerline(run)
    for right, up in frames(line):
        assert math.hypot(*right) == pytest.approx(1) and math.hypot(*up) == pytest.approx(1)
        assert sum(a * b for a, b in zip(right, up, strict=True)) == pytest.approx(0)
    at = [tube_line(run, n, line)[0] for n in range(1, 8)]
    assert min(math.dist(a, b) for i, a in enumerate(at) for b in at[:i]) == pytest.approx(8.5)


def test_tubes_led_away_lie_beside_each_other_all_the_way():
    _, drops = peel(RUN, 1000, (2, 3, 4), OUT)
    assert [d.name for d in drops] == ["T1:2", "T1:3", "T1:4"]
    ends = [d.points[-1] for d in drops]
    assert [math.dist(a, b) for a, b in pairwise(ends)] == pytest.approx([8.5, 8.5])
    assert all(d.radius_mm == pytest.approx(3 * 25.4) for d in drops)  # a single tube's own


@pytest.mark.parametrize(("at_mm", "tubes", "said"), [
    (1000, (8,), "8 can't leave"), (1000, (), "None can't leave"),
    (2900, (2,), "open it sooner"), (100, (2,), "would turn away"),
])  # fmt: skip
def test_what_cant_be_peeled_off_is_refused(at_mm, tubes, said):
    with pytest.raises(BlownFiberError, match=said):
        peel(RUN, at_mm, tubes, OUT)


def test_a_tube_leaves_once_and_never_in_a_bend():
    opened, _ = peel(RUN, 1000, (2,), OUT)
    with pytest.raises(BlownFiberError, match="2 can't leave"):
        peel(opened, 2000, (2,), OUT)
    bent = TubeRun("T1", SEVEN, ((0, 0, 0), (2000, 0, 0), (2000, 0, 2000)))
    with pytest.raises(BlownFiberError, match="straight stretch"):
        peel(bent, 1500, (2,), OUT)


def volume(geometry):
    """Of a closed mesh, from its triangles: more than 0 when every face looks out."""
    total = 0.0
    for outer, holes in geometry.faces:
        for loop in (outer, *holes):
            a, *rest = [geometry.points[i] for i in loop]
            for b, c in pairwise(rest):
                total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                          + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6  # fmt: skip
    return total


def test_the_parts_of_an_opened_tube_cable():
    opened, drops = peel(RUN, 1000, (2,), OUT)
    parts = tube_elements([opened, *drops])
    names = [p.name for p in parts]
    assert names.count("T1, oversheath") == 2  # before the opening and after it
    assert sum(n.startswith("T1, microduct") for n in names) == 7  # one of them a stub
    assert names[-1] == "T1:2"
    assert len({p.key for p in parts}) == len(parts)


def test_a_microduct_is_a_hollow_solid_with_every_face_looking_out():
    single = Product.make("md", microduct="8.5-6", jacket="riser")
    (part,) = tube_elements([TubeRun("D1", single, ((0, 0, 0), (1000, 0, 0)))])
    ring = 12 / 2 * math.sin(2 * math.pi / 12)  # a circle of radius 1, drawn with 12 sides
    assert volume(part.geometry[0]) == pytest.approx(1000 * ring * (4.25**2 - 3**2), rel=1e-3)
