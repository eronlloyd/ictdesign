import doctest

from ictdesign.av import drawings
from ictdesign.av.display import Display, Image
from ictdesign.av.drawings import elevation, plan, schedule
from ictdesign.av.rooms import Opening, Room
from ictdesign.av.seating import arrange
from ictdesign.draw import Dim, Polygon, Rect, to_svg
from ictdesign.spaces.floor import rect


def test_doctests():
    assert doctest.testmod(drawings).failed == 0


def _room(**kw):
    door = Opening(3, 915, 2135, name="Door", tag="101", hinge="end", swing="in")
    kw.setdefault("openings", (door,))
    return Room("Conf 101", rect(0, 0, 6000, 4500), number="101", seats=8, **kw)


def test_plan_draws_every_seat_and_cuts_the_viewing_area_at_the_walls():
    room = _room()
    seats = arrange(room, "boardroom", seats=8)
    screen = Display("D1", Image.from_diagonal(diagonal_in=75))
    d = plan(room, seats, [screen])
    chairs = [it for it in d.items if getattr(it, "style", "") in {"seat", "wheelchair"}]
    assert len(chairs) == seats.capacity
    (area,) = [it for it in d.items if getattr(it, "style", "") == "viewing"]
    assert all(0 <= x <= 6000 and 0 <= y <= 4500 for x, y in area.points)
    svg = to_svg(d)
    assert "D1" in svg and "101" in svg and "Conf 101" in svg
    bare = plan(room, seats, [screen], viewing_area=False)
    assert not any(getattr(it, "style", "") == "viewing" for it in bare.items)


def test_plan_of_an_empty_room_draws_walls_and_doors():
    d = plan(_room())
    layers = {getattr(it, "layer", "") for it in d.items}
    assert {"spaces/walls", "spaces/doors"} <= layers


def test_wheelchair_spaces_draw_as_their_own_box():
    room = Room("Hall", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160)
    seats = arrange(room, fixed=True)
    d = plan(room, seats)
    assert (
        sum(getattr(it, "style", "") == "wheelchair" for it in d.items)
        == len([s for s in seats.seats if s.kind == "wheelchair"])
        > 0
    )


def test_elevation_dimensions_a_display_and_leaves_others_out():
    room = _room()
    front = Display("D1", Image.from_diagonal(diagonal_in=75), bottom_mm=1000)
    side = Display("D2", Image.from_diagonal(diagonal_in=55), wall=2)
    e = elevation(room, [front, side])
    texts = {it.text for it in e.items if isinstance(it, Dim)}
    assert "1000 mm" in texts and "2700 mm" in texts
    assert sum(isinstance(it, Rect) and it.style == "image" for it in e.items) == 1
    door_wall = elevation(room, [front], wall=3)
    assert any(isinstance(it, Rect) and it.style == "opening" for it in door_wall.items)
    assert not any(isinstance(it, Rect) and it.style == "image" for it in door_wall.items)


def test_schedule_takes_rooms_alone_or_with_their_plans():
    room = _room()
    seats = arrange(room, "boardroom", seats=8)
    t = schedule([room, (room, seats, [Display("D1", Image.from_diagonal(diagonal_in=75))])])
    rows = t.csv().splitlines()[1:]
    assert rows[0].split(",")[-1] == "0" and rows[1].split(",")[-1] == "1"
    assert rows[0].split(",")[5] == "8"


def test_polygon_boxes_follow_the_seat_facing():
    box = drawings._box((0, 0), (1.0, 0.0), 400, 200, "seat")
    assert isinstance(box, Polygon)
    xs = sorted({x for x, _ in box.points})
    assert xs == [-100.0, 100.0]  # depth along the facing


def test_devices_on_the_plan_and_the_elevation():
    from ictdesign.av.devices import Device

    room = _room()
    devs = [
        Device("SP-1", "scheduler", wall=3, offset_mm=1500, outside=True),
        Device("CP-1", "control", wall=1, offset_mm=5000),
        Device("FB-1", "floor-box", position=(3000, 2250)),
    ]
    d = plan(room, devices=devs)
    boxes = [it for it in d.items if getattr(it, "style", "") == "device"]
    assert len(boxes) == 3
    assert sum(all(y > 4500 for _, y in b.points) for b in boxes) == 1  # outside the south wall
    svg = to_svg(d)
    assert all(n in svg for n in ("SP-1", "CP-1", "FB-1"))
    front = elevation(room, devices=devs)
    assert sum(isinstance(it, Rect) and it.style == "device" for it in front.items) == 1
    assert "1220 mm" in {it.text for it in front.items if isinstance(it, Dim)}
    south = elevation(room, devices=devs, wall=3)
    assert not any(isinstance(it, Rect) and it.style == "device" for it in south.items)


def test_seating_chart_numbers_every_seat_and_counts_accessible_places():
    from ictdesign.av.drawings import seating_chart

    room = Room("Hall", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160)
    seats = arrange(room, fixed=True)
    chart = seating_chart(room, seats)
    labels = {getattr(it, "text", "") for it in chart.items}
    assert {s.label for s in seats.seats} <= labels
    caption = max(labels, key=len)
    assert f"{seats.wheelchair_spaces} wheelchair spaces" in caption
    assert f"{seats.companion_seats} companion seats" in caption


def test_the_counts_sit_below_doors_that_swing_out():
    from ictdesign.av.drawings import plan, seating_chart
    from ictdesign.av.rooms import Opening, Room
    from ictdesign.av.seating import arrange
    from ictdesign.draw import Text
    from ictdesign.draw.drawing import shape_bounds
    from ictdesign.spaces.floor import rect

    door = Opening(3, 1830, 2135, offset_mm=1000, leaves=2, hinge="start", swing="out")
    room = Room("Lecture", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160,
                openings=(door,))  # fmt: skip
    seats = arrange(room)
    for d in (seating_chart(room, seats), plan(room, seats)):
        shapes = list(d.walk())
        caption = next(it for it, _, _ in shapes
                       if isinstance(it, Text) and it.text.startswith("Lecture ·"))  # fmt: skip
        lowest = max(b[3] for it, t, _ in shapes
                     if it is not caption and (b := shape_bounds(it, t, d.font)))  # fmt: skip
        # The door leaves swing out past the room's south wall (y = 16000), and the counts go
        # below them.
        assert lowest > 16000
        assert caption.y > lowest
