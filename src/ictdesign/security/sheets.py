"""Door schedule, hardware set schedule and door plan: the sheets a door hardware package is
issued on, built on the shared table model (``draw.sheets.Table``), tags (``draw.tags``) and
walls (``spaces.walls``).

``door_schedule`` lists every opening of a ``security.schedule.Schedule``, one row each, with
its size, hand, materials, fire rating and hardware set. ``hardware_schedule`` lists each set's
items in DHI order under a heading that names the openings it serves. Both are ``Table``\\s, so
they draw on a sheet, split across sheets and write CSV:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> from ictdesign.security.schedule import Schedule
>>> s = Schedule(
...     openings=(
...         Opening("101", width_mm=915, height_mm=2134, handing="LH", hardware_set="01"),
...         Opening("S1", width_mm=1067, height_mm=2134, fire_rating_min=90, handing="RHR",
...                 hardware_set="02"),
...     ),
...     sets=(
...         HardwareSet("01", (Hardware("bored-lock", function="office", grade=2, finish="626"),
...                            Hardware("hinge", quantity=3, grade=1, finish="652"))),
...         HardwareSet("02", (Hardware("hinge", quantity=3, grade=1),
...                            Hardware("exit-device", function="exit-only", grade=1),
...                            Hardware("closer", grade=1))),
...     ),
... )
>>> doors = door_schedule(s)
>>> [c.label for c in doors.columns][4:7]
['Width (mm)', 'Height (mm)', 'Thickness (mm)']
>>> for row in doors.csv().splitlines()[1:]:
...     print(row)
101,,,1,915,2134,44.5,LH,hollow metal,hollow metal,,01
S1,,,1,1067,2134,44.5,RHR,hollow metal,hollow metal,90,02
>>> print(hardware_schedule(s).csv())
Group,Qty,Item,Function,Grade,Finish,Product,Note
Set 01: 101,3,Hinges,,1,652 (US26D),,
Set 01: 101,1,Bored (cylindrical) lock,Office or entry,2,626 (US26D),,
Set 02: S1,3,Hinges,,1,,,
Set 02: S1,1,Exit device,Exit only (no outside trim),1,,,
Set 02: S1,1,Closer,,1,,,
<BLANKLINE>

``door_plan`` draws a room's walls and door swings with each door's tag (a circle) and its
hardware set (a hexagon), placed clear of the swings and of each other:

>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import WallOpening, walls
>>> room = walls(rect(0, 0, 6000, 4500))
>>> d = door_plan(room, [WallOpening(4, 915, 2134, hinge="end", swing="in", tag="101")], s)
>>> sorted(t.text for t in d.items if type(t).__name__ == "Text")
['01', '101']
"""

from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.sheets import Column, Heading, Table
from ..draw.tags import Tag, place
from ..spaces.walls import Wall, WallOpening, plan_shapes
from .doors import category, finish, lock_function
from .schedule import Schedule

__all__ = ["door_plan", "door_schedule", "hardware_schedule"]

DOOR_COLUMNS = (
    Column("Door", 14, key="tag"),
    Column("From", 20, key="from"),
    Column("To", 20, key="to"),
    Column("Leaves", 13, "end", key="leaves"),
    Column("Width", 15, "end", unit="mm", key="width", format="g"),
    Column("Height", 18, "end", unit="mm", key="height", format="g"),
    Column("Thickness", 19, "end", unit="mm", key="thickness", format="g"),
    Column("Hand", 11, key="hand"),
    Column("Door type", 24, key="material"),
    Column("Frame", 24, key="frame"),
    Column("Fire rating", 24, "end", unit="min", key="rating"),
    Column("Set", 10, key="set"),
)

HARDWARE_COLUMNS = (
    Column("Qty", 9, "end", key="qty"),
    Column("Item", 40, key="item"),
    Column("Function", 30, key="function"),
    Column("Grade", 12, "end", key="grade"),
    Column("Finish", 24, key="finish"),
    Column("Product", 40, key="product"),
    Column("Note", 40, key="note"),
)


def _words(slug: str) -> str:
    return slug.replace("-", " ")


def door_schedule(schedule: Schedule, *, title: str = "Door schedule", size: float = 2.0) -> Table:
    """The door schedule: one row per opening, in the order the schedule lists them."""
    records = [
        {
            "tag": o.tag,
            "from": o.from_space,
            "to": o.to_space,
            "leaves": o.leaves,
            "width": o.width_mm,
            "height": o.height_mm,
            "thickness": o.thickness_mm,
            "hand": o.handing,
            "material": _words(o.material),
            "frame": _words(o.frame),
            "rating": o.fire_rating_min or None,
            "set": o.hardware_set,
        }
        for o in schedule.openings
    ]
    return Table.from_records(title, list(DOOR_COLUMNS), records, size=size)


def _finish(code: str) -> str:
    if not code:
        return ""
    f = finish(code)
    return f"{f.slug} ({f.us})" if f.us else f.slug


def hardware_schedule(
    schedule: Schedule, *, title: str = "Hardware sets", size: float = 2.0
) -> Table:
    """Each hardware set's items in DHI order, under a heading naming the set and the openings
    it serves; a set's note, and whether the fire alarm releases it, go in the table's notes."""
    records: list = []
    notes: list[str] = []
    for hs in schedule.sets:
        tags = ", ".join(o.tag for o in schedule.openings_for(hs.name)) or "no openings"
        records.append(Heading(f"Set {hs.name}: {tags}"))
        for h in hs.ordered:
            records.append(
                {
                    "qty": h.quantity,
                    "item": category(h.category).name,
                    "function": lock_function(h.function).name if h.function else "",
                    "grade": h.grade,
                    "finish": _finish(h.finish),
                    "product": h.product,
                    "note": "; ".join(x for x in (h.note, f"fail {h.fail}" if h.fail else "") if x),
                }
            )
        if hs.note:
            notes.append(f"Set {hs.name}: {hs.note}")
        if hs.fire_alarm_release:
            notes.append(f"Set {hs.name}: the fire alarm releases its electrified locks.")
    return Table.from_records(title, list(HARDWARE_COLUMNS), records, size=size, notes=notes)


def door_plan(
    room_walls: tuple[Wall, ...],
    openings: list[WallOpening],
    schedule: Schedule | None = None,
    *,
    title: str = "Door plan",
    tag_size: float = 250.0,
    wall_width: float = 100.0,
) -> Drawing:
    """A room's walls and door swings, each door tagged with its schedule tag in a circle and,
    when ``schedule`` gives its opening a set, the set in a hexagon, placed clear of every
    swing and wall. Plan units are mm."""
    by_number = {w.number: w for w in room_walls}
    sets = {o.tag: o.hardware_set for o in schedule.openings} if schedule else {}
    half = wall_width / 2
    obstacles: list[tuple[float, float, float, float]] = []
    for w in room_walls:
        (x1, y1), (x2, y2) = w.start, w.end
        obstacles.append((min(x1, x2) - half, min(y1, y2) - half,
                          max(x1, x2) + half, max(y1, y2) + half))  # fmt: skip
    tags: list[Tag] = []
    for o in openings:
        wall = by_number[o.wall]
        obstacles += [sw.box for sw in o.swings(wall)]
        if not o.tag:
            continue
        at = o.tag_point(wall, inset_mm=-2 * tag_size)
        tags.append(Tag(at, o.tag, layer="spaces/doors"))
        if sets.get(o.tag):
            tags.append(Tag(at, sets[o.tag], shape="hexagon", layer="spaces/doors"))
    placed = place(tags, size=tag_size, obstacles=tuple(obstacles))
    d = Drawing(units="mm", title=title, layers=standard_layers("spaces", "labels"))
    d.add(*plan_shapes(room_walls, openings, wall_width=wall_width))
    d.add(*(s for p in placed for s in p.shapes()))
    return d.fit(2 * tag_size)
