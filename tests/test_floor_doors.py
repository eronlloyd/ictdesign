"""Doors on a floor plan that are known only by their opening."""

import pytest

from ictdesign.draw import Line, Polygon, Text
from ictdesign.geometry.plan import bounding_box
from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect

ROOM = rect(0, 0, 8000, 6000)


@pytest.mark.parametrize(
    ("box", "inward"),
    [((0, 2000, 100, 1000), (1, 0)), ((7900, 2000, 100, 1000), (-1, 0)),
     ((-250, 2000, 250, 1000), (1, 0)), ((3000, 0, 1000, 100), (0, 1)),
     ((3000, 6000, 1000, 250), (0, -1))],
)  # fmt: skip
def test_a_door_is_a_gap_in_its_wall_with_its_name_inside(box, inward):
    door = Keepout("Way in", rect(*box), "door")
    wall = Keepout("Wall", rect(-250, -250, 8500, 250), "wall")
    d = floor_plan(Layout(Floor("Room", ROOM, [door, wall])))
    parts = [p for p, *_ in d.walk()]
    gap = next(p for p in parts if isinstance(p, Polygon) and p.style == "keepout-door")
    x0, y0, x1, y1 = bounding_box(gap.points)
    edge = {(1, 0): x0 <= -60 and x1 >= 60, (-1, 0): x0 <= 7940 and x1 >= 8060,
            (0, 1): y0 <= -60 and y1 >= 60, (0, -1): y0 <= 5940 and y1 >= 6060}  # fmt: skip
    assert edge[inward]  # the wall's own line is covered
    assert sum(isinstance(p, Line) and p.style == "door-jamb" for p in parts) == 2
    name = next(p for p in parts if isinstance(p, Text) and p.style == "door-label")
    assert name.text == "Way in"
    assert 0 < name.x < 8000 and 0 < name.y < 6000
    assert (name.x - 4000) * inward[0] <= 0 and (name.y - 3000) * inward[1] <= 0
    # over the wall it is in, and named in the legend
    order = [p.style for p in parts if isinstance(p, Polygon)]
    assert order.index("keepout-door") > order.index("keepout")
    said = {p.text for p in parts if isinstance(p, Text)}
    assert {"Doorway", "Keepout"} <= said


@pytest.mark.parametrize(
    ("name", "tagged"), [("1-104", True), ("Single door 1000 x 2134:12", False)]
)
def test_a_door_between_two_rooms_is_a_gap_tagged_with_its_number(name, tagged):
    door = Keepout(name, rect(3000, 2000, 100, 900), "door")
    parts = [p for p, *_ in floor_plan(Layout(Floor("Room", ROOM, [door]))).walk()]
    styles = [p.style for p in parts if isinstance(p, (Polygon, Text))]
    assert "keepout-door" in styles
    assert "door-mark" not in styles
    assert ("door-label" in styles) == tagged
    assert "Keepout" not in {p.text for p in parts if isinstance(p, Text)}


@pytest.mark.parametrize(
    ("box", "outward"),
    [((0, 2000, 100, 1000), (-1, 0)), ((7900, 2000, 100, 1000), (1, 0)),
     ((3000, 0, 1000, 100), (0, -1)), ((3000, 5900, 1000, 100), (0, 1))],
)  # fmt: skip
@pytest.mark.parametrize(
    ("name", "uses", "leaves"),
    [("Exit", (), True), ("Fire-exit 2", (), True), ("D1", (), False),
     ("Exiting hall", (), False), ("D2", ("emergency",), True),
     ("Exit", ("check-in", "equipment"), False)],
)  # fmt: skip
def test_an_exits_arrow_points_out(box, outward, name, uses, leaves):
    door = Keepout(name, rect(*box), "door", uses=uses)
    parts = [p for p, *_ in floor_plan(Layout(Floor("Room", ROOM, [door]))).walk()]
    tip, *back = next(
        p.points for p in parts if isinstance(p, Polygon) and p.style.startswith("door-mark")
    )
    way = [tip[i] - (back[0][i] + back[1][i]) / 2 for i in (0, 1)]
    assert way == [v * (300 if leaves else -300) for v in outward]
    assert all(0 < x < 8000 and 0 < y < 6000 for x, y in (tip, *back))  # it stays in the room
