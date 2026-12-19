import doctest

import pytest

from ictdesign.draw import Drawing, tags
from ictdesign.draw.svg import to_svg
from ictdesign.draw.tags import SHAPES, Tag, TagError, boxes_overlap, place


def test_module_doctests():
    assert doctest.testmod(tags).failed == 0


def test_tag_rejects_bad_shape_and_empty_text():
    with pytest.raises(TagError):
        Tag((0, 0), "1", shape="star")
    with pytest.raises(TagError):
        Tag((0, 0), "  ")


def test_tag_sits_on_its_point_when_free():
    (p,) = place([Tag((5, 7), "101")])
    assert p.center == (5, 7)
    assert not p.leader


def test_crowded_tags_never_overlap_and_get_leaders():
    ts = [Tag((i * 0.5, 0), str(100 + i)) for i in range(12)]
    placed = place(ts, size=2.5)
    assert len(placed) == 12
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            assert not boxes_overlap(a.box, b.box)
    assert any(p.leader for p in placed)


def test_obstacles_are_avoided():
    wall = (-10, -2, 10, 2)
    (p,) = place([Tag((0, 0), "D1")], obstacles=(wall,))
    assert not boxes_overlap(p.box, wall)
    assert p.leader


def test_no_room_raises():
    with pytest.raises(TagError, match="No room"):
        place([Tag((0, 0), "1")], obstacles=((-1000, -1000, 1000, 1000),), rings=2)
    with pytest.raises(TagError):
        place([Tag((0, 0), "1")], size=0)


@pytest.mark.parametrize("shape", SHAPES)
def test_every_shape_draws(shape):
    (p,) = place([Tag((0, 0), "S12", shape=shape, layer="security")])
    out = p.shapes()
    assert out[-1].text == "S12"
    assert {s.layer for s in out} == {"security/labels"}
    assert len(out) == (1 if shape == "none" else 2)
    assert "S12" in to_svg(Drawing().add(*out))


def test_leader_runs_from_frame_toward_point():
    a, b = place([Tag((0, 0), "1"), Tag((0, 0), "2")])
    *_, line, dot = b.shapes()
    assert type(line).__name__ == "Line"
    assert type(dot).__name__ == "Circle" and (dot.cx, dot.cy) == (0, 0)
    # Starts at the frame's edge, ends on the point in a dot.
    assert abs(line.x2) + abs(line.y2) < 1
    assert not boxes_overlap((line.x1, line.y1, line.x1, line.y1), a.box)
