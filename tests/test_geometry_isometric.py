"""The isometric projection that cabinets and routes share."""

import math

import pytest

from ictdesign.draw import Polygon, Polyline
from ictdesign.geometry.isometric import isometric
from ictdesign.routing.catalog import hall
from ictdesign.routing.graph import build
from ictdesign.routing.views import iso
from ictdesign.spaces.rack_equipment import isometric_box


def test_a_length_along_an_axis_is_drawn_as_long_as_it_is():
    for p in ((1000, 0, 0), (0, 1000, 0), (0, 0, 1000)):
        assert math.hypot(*isometric(*p)) == pytest.approx(1000)


def test_a_cabinet_stands_in_its_outline_under_the_routes():
    layout = hall(1, 2)
    x0, y0, x1, y1 = layout.racks[0].box_mm
    d = iso(build(layout), layout=layout)
    outline = [i for i in d.items if isinstance(i, Polyline) and i.style == "rack-box"][:2]
    low, high = (sorted(i.points[:4]) for i in outline)
    tall = low[0][1] - high[0][1]
    solid = isometric_box((x1 - x0, tall, y1 - y0), (x0, -y1, 0), ("f", "s", "t"))
    front, _, top = (i.points for i in solid if isinstance(i, Polygon))
    for (x, y), (u, v) in zip(sorted(top), high, strict=True):
        assert (x, y) == pytest.approx((u, v), abs=0.01)
    assert all(any(math.dist(p, q) < 0.01 for q in low) for p in front[:2])  # on the floor
