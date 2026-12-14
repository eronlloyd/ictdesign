"""Room drawings for A/V design: the room plan with its seats, tables, displays and their
viewing area, the elevation of a display wall, and the room schedule, as ``draw`` drawings and
tables for a ``draw.sheets.SheetSet``.

``plan`` draws a room in plan (mm, y down the page, as ``spaces.floor``): its walls with the
doors cut in and swinging (``spaces.walls.plan_shapes``), the seats of a seating plan facing
the way they face, wheelchair spaces, tables, each display on its wall with a tag, and the
horizontal viewing area in front of each display out to its farthest viewer, cut at the room's
walls:

>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> door = Opening(3, 915, 2135, name="Door", tag="2.110", hinge="end", swing="in")
>>> room = Room("Training 2.110", rect(0, 0, 9000, 9000), type="training", seats=12,
...             openings=(door,), number="2.110")  # fmt: skip
>>> seats = arrange(room, "classroom", seats=12)
>>> screen = Display("D1", Image.from_diagonal(diagonal_in=98))
>>> d = plan(room, seats, [screen])
>>> sorted({getattr(it, "style", "") for it in d.items} - {""})
['display', 'seat', 'table', 'viewing']

``elevation`` draws one wall seen from inside the room, floor to ceiling: its openings, each
display on it with the height of its image's bottom dimensioned, and the seated and standing
eye heights the viewing checks use:

>>> e = elevation(room, [screen])
>>> sorted(it.text for it in e.items if type(it).__name__ == "Dim")
['1220 mm', '1220.4 mm', '2169.5 mm', '2700 mm']

``schedule`` is the room schedule, one row per room, with the seats from its seating plan
when one is given and the displays on it:

>>> print(schedule([(room, seats, [screen])]).csv())
Room,Name,Type,Area (m²),Ceiling (mm),Seats,Occupant load (people),Displays
2.110,Training 2.110,Training room,81.0,2700,12,59,1
<BLANKLINE>

Every value from practice or a standard is pending validation (#411).
"""

from collections.abc import Sequence
from math import cos, radians, sin

from ..draw import Circle, Dim, Drawing, Line, Polygon, Rect, Style, Text
from ..draw.sheets import Column, Table, clip
from ..draw.tags import Tag, place
from ..spaces.walls import plan_shapes
from .display import Display, _place, viewing
from .rooms import Room
from .seating import SeatingPlan, _Frame

__all__ = ["WHEELCHAIR_SPACE_MM", "elevation", "plan", "schedule"]

# A wheelchair space for a forward or rear approach, width by depth (2010 ADA Standards
# 802.1.2, pending validation, #411).
WHEELCHAIR_SPACE_MM = (915.0, 1220.0)
SEAT_MM = 460.0  # drawing only: the chair drawn at each seat

STYLES = {
    "seat": Style(fill="#ffffff", stroke="#555555"),
    "wheelchair": Style(fill="#e8f0fb", stroke="#1f5fa8"),
    "table": Style(fill="#f2efe8", stroke="#555555"),
    "display": Style(stroke="#1f5fa8", width=80),
    "viewing": Style(fill="#2e7d32", stroke="#2e7d32", opacity=0.08, dash=True),
    "image": Style(fill="#dce8f7", stroke="#1f5fa8", width=20),
    "opening": Style(fill="#f7f7f5", stroke="#8a8a8a"),
    "eye": Style(stroke="#c62828", dash=True),
    "floor": Style(stroke="#444444", width=30),
}


def _drawing(title: str) -> Drawing:
    return Drawing(title=title, stroke=12, font=140, styles=dict(STYLES))


def _box(center, facing, w: float, depth: float, style: str) -> Polygon:
    """A box ``w`` across ``facing`` and ``depth`` along it, centered on ``center``."""
    fx, fy = facing
    sx, sy = -fy, fx
    cx, cy = center
    pts = [
        (cx + i * sx * w / 2 + j * fx * depth / 2, cy + i * sy * w / 2 + j * fy * depth / 2)
        for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    return Polygon(tuple((round(x, 1) + 0.0, round(y, 1) + 0.0) for x, y in pts), style=style)


def _bbox(room: Room) -> tuple[float, float, float, float]:
    xs, ys = [x for x, _ in room.outline], [y for _, y in room.outline]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _viewing_area(frame: _Frame, d: Display) -> Polygon:
    """The horizontal viewing area in front of a display: straight out from its image edges,
    widening by the largest horizontal angle either side, out to its farthest viewer (or the
    far wall when its category has none)."""
    left, right = _place(frame, d)
    reach = d.farthest_viewer_mm() or frame.d1
    a = radians(viewing().max_horizontal_deg)
    steps = 12
    pts = [frame.plan(left, 0.0)]
    pts += [frame.plan(left - reach * sin(a * k / steps), reach * cos(a * k / steps))
            for k in range(steps, -1, -1)]  # fmt: skip
    pts += [frame.plan(right + reach * sin(a * k / steps), reach * cos(a * k / steps))
            for k in range(steps + 1)]  # fmt: skip
    pts.append(frame.plan(right, 0.0))
    return Polygon(tuple(pts), style="viewing")


def plan(
    room: Room,
    seating: SeatingPlan | None = None,
    displays: Sequence[Display] = (),
    *,
    viewing_area: bool = True,
) -> Drawing:
    """A room in plan as a fitted ``draw.Drawing`` in mm: walls and doors, the seats and
    tables of ``seating``, each display on its wall with its tag, and (``viewing_area``) the
    horizontal viewing area in front of each display, cut at the room's bounding box."""
    d = _drawing(f"{room.name}: plan")
    box = _bbox(room)
    for disp in displays:
        f = _Frame(room, disp.wall)
        if viewing_area:
            d.add(*clip(_viewing_area(f, disp), box))
    obstacles = []
    if seating is not None:
        for t in seating.tables:
            if t.round:
                d.add(Circle(*t.center, t.width_mm / 2, style="table"))
            else:
                d.add(_box(t.center, (-t.axis[1], t.axis[0]), t.width_mm, t.depth_mm, "table"))
        for s in seating.seats:
            if s.kind == "wheelchair":
                w, depth = WHEELCHAIR_SPACE_MM
                d.add(_box(s.position, s.facing, w, depth, "wheelchair"))
            else:
                d.add(_box(s.position, s.facing, SEAT_MM, SEAT_MM, "seat"))
            h = SEAT_MM / 2
            obstacles.append((s.position[0] - h, s.position[1] - h, s.position[0] + h,
                              s.position[1] + h))  # fmt: skip
        for row in seating.rows:
            first = min((s for s in seating.seats if s.row == row), key=lambda s: s.number)
            fx, fy = first.facing
            x, y = first.position[0] + fy * SEAT_MM * 1.4, first.position[1] - fx * SEAT_MM * 1.4
            d.add(Text(x, y, row, 220, valign="middle"))
    d.add(*plan_shapes(room.walls, room.openings))
    tags = []
    for disp in displays:
        f = _Frame(room, disp.wall)
        left, right = _place(f, disp)
        (x1, y1), (x2, y2) = f.plan(left, 60.0), f.plan(right, 60.0)
        d.add(Line(x1, y1, x2, y2, style="display"))
        tags.append(Tag(f.plan((left + right) / 2, 600.0), disp.name, shape="hexagon"))
    tags += [Tag(o.tag_point(room.wall(o.wall)), o.tag) for o in room.openings if o.tag]
    for p in place(tags, size=220, obstacles=tuple(obstacles)):
        d.add(*p.shapes())
    x0, y0, w, h = box
    facts = [room.name, f"{room.area_m2:g} m²"]
    if seating is not None:
        facts.append(f"{seating.capacity} seats")
    if room.occupant_load is not None:
        facts.append(f"occupant load {room.occupant_load}")
    d.add(Text(x0, y0 + h + 600, " · ".join(facts), 260, anchor="start"))
    return d.fit(400)


def elevation(room: Room, displays: Sequence[Display] = (), *, wall: int | None = None) -> Drawing:
    """A wall seen from inside the room, as a fitted ``draw.Drawing`` in mm (x along the wall
    from its start, up the page from the floor): the floor and ceiling, the wall's openings,
    each display on it (``displays`` on other walls are left out) with the height of its
    image's bottom, the image's width and height, and the seated and standing eye heights."""
    number = room.front_wall if wall is None else wall
    w = room.wall(number)
    f = _Frame(room, number)
    length, ceiling = f.length_mm, room.ceiling_mm
    d = _drawing(f"{room.name}: wall {number} elevation")

    def page(s: float, z: float) -> tuple[float, float]:
        return (round(s, 1) + 0.0, round(-z, 1) + 0.0)

    for o in room.openings:
        if o.wall != number:
            continue
        s = o.start_mm(w)
        x, y = page(s, o.sill_mm + o.height_mm)
        d.add(Rect(x, y, o.width_mm, o.height_mm, style="opening"))
    v = viewing()
    for z, label in ((v.seated_eye_mm, "seated eye"), (v.standing_eye_mm, "standing eye")):
        (x1, y), (x2, _) = page(0, z), page(length, z)
        d.add(Line(x1, y, x2, y, style="eye"), Text(x2 + 150, y, label, 160, anchor="start",
                                                     valign="middle"))  # fmt: skip
    for disp in displays:
        if (disp.wall if disp.wall is not None else room.front_wall) != number:
            continue
        left, right = _place(f, disp)
        x, y = page(left, disp.top_mm)
        d.add(Rect(x, y, disp.image.width_mm, disp.image.height_mm, style="image"))
        d.add(Text((left + right) / 2, -(disp.bottom_mm + disp.top_mm) / 2, disp.name, 260,
                   valign="middle"))  # fmt: skip
        bx, by = page(left, 0)
        _, ty = page(left, disp.bottom_mm)
        d.add(Dim(bx, by, bx, ty, f"{disp.bottom_mm:g} mm", -300, vertical=True))
        _, top = page(right, disp.top_mm)
        d.add(Dim(left, top, right, top, f"{round(disp.image.width_mm, 1):g} mm", 300))
        d.add(Dim(right, ty, right, top, f"{round(disp.image.height_mm, 1):g} mm", 300,
                  vertical=True))  # fmt: skip
    (x0, fy), (x1, _) = page(0, 0), page(length, 0)
    _, cy = page(0, ceiling)
    d.add(Line(x0, fy, x1, fy, style="floor"), Line(x0, cy, x1, cy, style="floor"))
    d.add(Line(x0, fy, x0, cy, style="floor"), Line(x1, fy, x1, cy, style="floor"))
    d.add(Dim(x0, fy, x0, cy, f"{ceiling:g} mm", -500, vertical=True))
    return d.fit(400)


def schedule(
    rooms: Sequence[Room | tuple[Room, SeatingPlan | None, Sequence[Display]]],
    *,
    title: str = "Room schedule",
) -> Table:
    """The room schedule: a row per room (or per ``(room, seating plan, displays)``), with its
    number, name, type, area, ceiling, seats (the plan's capacity, or the room's design
    seats), occupant load and display count."""
    cols = [
        Column("Room", 18, key="number"),
        Column("Name", 40, key="name"),
        Column("Type", 30, key="type"),
        Column("Area", 18, "end", unit="m²", key="area", format=".1f"),
        Column("Ceiling", 18, "end", unit="mm", key="ceiling", format=".0f"),
        Column("Seats", 14, "end", key="seats"),
        Column("Occupant load", 26, "end", unit="people", key="load"),
        Column("Displays", 16, "end", key="displays"),
    ]
    records = []
    for entry in rooms:
        room, seating, shown = entry if isinstance(entry, tuple) else (entry, None, ())
        records.append({
            "number": room.number,
            "name": room.name,
            "type": room.room_type.name,
            "area": room.area_m2,
            "ceiling": room.ceiling_mm,
            "seats": seating.capacity if seating is not None else room.seats,
            "load": room.occupant_load,
            "displays": len(shown),
        })  # fmt: skip
    return Table.from_records(title, cols, records)
