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
>>> [c.label for c in doors.columns][4:8]
['Width (mm)', 'Height (mm)', 'Thickness (mm)', 'Size (ft-in)']
>>> print(doors.rows[1][7])
3'-6" × 7'-0" × 1-3/4"
>>> for r in doors.rows:
...     print(",".join(r[:7] + r[8:]))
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

``camera_schedule`` lists the cameras of a coverage layout (``security.coverage``), one row
each: resolution, field of view, mount, facing, the stretch of floor (m) where it serves each
observation task, and, given ``recording.Stream``\\s, its bit rate and storage:

>>> from ictdesign.security.coverage import Placement
>>> from ictdesign.security.recording import Stream
>>> from ictdesign.security.video import Camera, Mount
>>> cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
>>> c1 = Placement(cam, Mount(height_m=3.0, tilt_deg=15), (300, 300), facing_deg=-45)
>>> t = camera_schedule([c1], streams=[Stream("C1", mbps=6, retention_days=30)])
>>> [c.label for c in t.columns][6:10]
['Identify (m)', 'Recognize (m)', 'Observe (m)', 'Detect (m)']
>>> print(t.csv().splitlines()[1])
C1,2560 x 1440,90,3,15,-45,1.2-4.9,4.9-10.1,10.1-20.4,20.4-51.2,6,1.94
"""

from collections.abc import Iterable
from math import hypot
from typing import TYPE_CHECKING

from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.sheets import Column, Heading, Table
from ..draw.tags import Tag, place
from ..spaces.walls import Wall, WallOpening, plan_shapes
from .doors import category, finish, lock_function
from .schedule import Schedule
from .video import DORI

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .coverage import Placement
    from .recording import Stream


__all__ = ["camera_schedule", "door_plan", "door_schedule", "hardware_schedule"]

DOOR_COLUMNS = (
    Column("Door", 14, key="tag"),
    Column("From", 20, key="from"),
    Column("To", 20, key="to"),
    Column("Leaves", 13, "end", key="leaves"),
    Column("Width", 15, "end", unit="mm", key="width", format="g"),
    Column("Height", 18, "end", unit="mm", key="height", format="g"),
    Column("Thickness", 19, "end", unit="mm", key="thickness", format="g"),
    Column("Size", 30, unit="ft-in", key="size_in"),
    Column("Hand", 11, key="hand"),
    Column("Door type", 24, key="material"),
    Column("Frame", 24, key="frame"),
    Column("Fire rating", 24, "end", unit="min", key="rating"),
    Column("Set", 10, key="set"),
)

CAMERA_COLUMNS = (
    Column("Camera", 16, key="camera"),
    Column("Resolution", 28, unit="px", key="resolution"),
    Column("HFOV", 14, "end", unit="deg", key="hfov", format="g"),
    Column("Height", 14, "end", unit="m", key="height", format="g"),
    Column("Tilt", 12, "end", unit="deg", key="tilt", format="g"),
    Column("Facing", 14, "end", unit="deg", key="facing", format="g"),
    *(Column(t.capitalize(), 20, "end", unit="m", key=t) for t in DORI[::-1]),
    Column("Bit rate", 16, "end", unit="Mbit/s", key="mbps", format="g"),
    Column("Storage", 16, "end", unit="TB", key="storage", format=".2f"),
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


def _inches(mm: float) -> str:
    """``mm`` in feet and inches to the nearest eighth, as door schedules write sizes."""
    eighths = round(mm / 25.4 * 8)
    whole, frac = divmod(eighths, 8)
    if frac:
        n, d = frac, 8
        while n % 2 == 0:
            n, d = n // 2, d // 2
        part = f"{n}/{d}"
    else:
        part = ""
    if whole >= 12:
        feet, inch = divmod(whole, 12)
        return f"{feet}'-{inch}{'-' + part if part else ''}\""
    if not whole:
        return f'{part or 0}"'
    return f'{whole}{"-" + part if part else ""}"'


def door_schedule(
    schedule: Schedule, *, title: str = "Door schedule", size: float = 2.0, inches: bool = True
) -> Table:
    """The door schedule: one row per opening, in the order the schedule lists them. Sizes are
    in mm, with their nominal equivalent in feet and inches (to the nearest eighth) beside them
    unless ``inches`` is false."""
    records = [
        {
            "tag": o.tag,
            "from": o.from_space,
            "to": o.to_space,
            "leaves": o.leaves,
            "width": o.width_mm,
            "height": o.height_mm,
            "thickness": o.thickness_mm,
            "size_in": " × ".join(_inches(v) for v in (o.width_mm, o.height_mm, o.thickness_mm)),
            "hand": o.handing,
            "material": _words(o.material),
            "frame": _words(o.frame),
            "rating": o.fire_rating_min or None,
            "set": o.hardware_set,
        }
        for o in schedule.openings
    ]
    columns = [c for c in DOOR_COLUMNS if inches or c.key != "size_in"]
    return Table.from_records(title, columns, records, size=size)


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
        if o.tag:
            at = o.tag_point(wall, inset_mm=-2 * tag_size)
            tags.append(Tag(at, o.tag, layer="spaces/doors"))
    placed = place(tags, size=tag_size, obstacles=tuple(obstacles))
    # Each set's hexagon goes beside its door's tag, on the far side from the door, so the door
    # tag's leader never runs through it; the door tags and their leaders are obstacles.
    taken = list(obstacles) + [p.box for p in placed]
    for p in placed:
        if p.leader:
            (ax, ay), (cx, cy) = p.tag.at, p.center
            taken.append((min(ax, cx), min(ay, cy), max(ax, cx), max(ay, cy)))
    hexes: list[Tag] = []
    for p in placed:
        name = sets.get(p.tag.text)
        if not name:
            continue
        (ax, ay), (cx, cy) = p.tag.at, p.center
        dx, dy = cx - ax, cy - ay
        n = hypot(dx, dy) or 1.0
        ux, uy = (dx / n, dy / n) if p.leader else (0.0, 1.0)
        step = p.half_w * 2 + tag_size * 0.4
        hexes.append(Tag((cx + ux * step, cy + uy * step), name, shape="hexagon",
                         layer="spaces/doors"))  # fmt: skip
    placed += place(hexes, size=tag_size, obstacles=tuple(taken))
    d = Drawing(units="mm", title=title, layers=standard_layers("spaces", "labels"))
    d.add(*plan_shapes(room_walls, openings, wall_width=wall_width))
    d.add(*(s for p in placed for s in p.shapes()))
    return d.fit(2 * tag_size)


def camera_schedule(
    placements: "Iterable[Placement]",
    *,
    streams: "Iterable[Stream]" = (),
    title: str = "Camera schedule",
    size: float = 2.0,
) -> Table:
    """The camera schedule: one row per ``coverage.Placement``, in order, with the stretch of
    floor (m) it serves each DORI task at, and the bit rate and storage of its stream from
    ``streams`` (``recording.Stream``, matched by camera name; blank where none)."""
    from .coverage import bands

    by_name = {s.camera: s for s in streams}
    records = []
    for p in placements:
        served = {t: f"{a / 1000:.1f}-{b / 1000:.1f}" for t, a, b in bands(p)}
        s = by_name.get(p.name)
        records.append(
            {
                "camera": p.name,
                "resolution": f"{p.camera.h_px} x {p.camera.v_px}",
                "hfov": round(p.camera.hfov_deg, 1),
                "height": p.mount.height_m,
                "tilt": p.mount.tilt_deg,
                "facing": p.facing_deg,
                **served,
                "mbps": s.mbps if s else None,
                "storage": s.storage_tb if s else None,
            }
        )
    return Table.from_records(title, list(CAMERA_COLUMNS), records, size=size)
