---
index: 390
group: "A/V"
summary: "the room plan with seats, tables, displays, devices and the viewing area, the seating chart, the display wall's elevation, and the room schedule."
---

# Draw an A/V room's plan, seating chart, elevation and schedule

[`av.drawings`](../reference/av/drawings.md) draws the room sheets of an A/V design from the
room ([`av.rooms`](../reference/av/rooms.md)), its seating plan
([`av.seating`](../reference/av/seating.md)), its displays
([`av.display`](../reference/av/display.md)) and its devices
([`av.devices`](../reference/av/devices.md)): the room plan, the seating chart, the
elevation of the display wall and the room schedule. Each is a drawing or table in millimeters, ready to place on a
sheet with [`draw.sheets`](../reference/draw/sheets.md), as
[drawing sets](drawing-sets.md) shows. The section through the rows is
[`av.sightlines.section`](section-views.md#sightlines-from-a-seating-plan).

## The room plan

`plan` draws the walls with the door cut in and swinging, the seats facing the way they face,
the tables, each display on its wall with a tag, the devices with theirs (a scheduling panel
outside beside the door, a control panel, a backbox behind the display and a floor box), and
the horizontal viewing area in front of each display, out to its farthest viewer and cut at
the walls:

```pycon
>>> from ictdesign.av.devices import Device, check
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.drawings import elevation, plan, schedule, seating_chart
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> # Wall 3 has the door; the walls are numbered from the front
>>> door = Opening(3, 915, 2135, name="Door", tag="2.110", hinge="end", swing="in")
>>> room = Room(
...     "Training 2.110",
...     rect(0, 0, 9000, 9000),
...     type="training",
...     seats=12,
...     openings=(door,),
...     number="2.110",
... )
>>> seats = arrange(room, "classroom", seats=12)
>>> screen = Display("D1", Image.from_diagonal(diagonal_in=98))
>>> # Panels go on a wall, at a distance along it; a floor box has a place
>>> devices = [
...     Device("SP-1", "scheduler", wall=3, offset_mm=4000, outside=True),
...     Device("CP-1", "control", wall=1, offset_mm=7000),
...     Device("BB-1", "backbox", wall=1, offset_mm=4500),
...     Device("FB-1", "floor-box", position=(4500, 4000)),
... ]
>>> # An empty list: nothing overlaps or blocks the door
>>> check(room, devices)
[]
>>> d = plan(room, seats, [screen], devices=devices)
```

<!-- output: d as av-room-plan.svg -->
![A training room in plan: walls with a door swinging in on the south wall and scheduling panel SP-1 outside beside it, three rows of two tables with two chairs each, display D1 on the north wall with its hexagon tag, control panel CP-1 and backbox BB-1 on that wall, floor box FB-1 between the tables, and a pale green viewing area fanning out from the display to an arc past the last row](images/av-room-plan.svg)

`check` from [`av.devices`](../reference/av/devices.md) finds a device off its wall or
outside the room, and a panel whose top is above the high forward reach of the 2010 ADA
Standards (308.2.1).

## The seating chart

`seating_chart` numbers every seat by its row and number, marks wheelchair spaces and
companion seats, and counts them under the room:

```pycon
>>> d = seating_chart(room, seats)
```

<!-- output: d as av-seating-chart.svg -->
![The training room's seating chart: each chair labeled A1 to C4 behind its table, the door, and "Training 2.110 · 12 seats" under the room](images/av-seating-chart.svg)

## The display wall

`elevation` draws the front wall (or the wall named) from inside the room: its openings, each
display on it with the height of its image's bottom and the image's size, and the seated and
standing eye heights that [`av.display.check`](../reference/av/display.md) measures viewing
angles from, and the devices on the room side of the wall with their tops dimensioned. The
display's mount and backbox are drawn dashed behind it, and with a control panel on the wall the
forward reach range is shaded, from [`draw.elevations`](../reference/draw/elevations.md), the
same elevation view the security door elevations use:

```pycon
>>> d = elevation(room, [screen], devices=devices)
```

<!-- output: d as av-room-elevation.svg -->
![The north wall from inside the room: the display's image as a blue rectangle with its width, height and the 1220 mm height of its bottom dimensioned, the 2700 mm ceiling, dashed red lines at the seated and standing eye heights, control panel CP-1 with its top at 1220 mm and backbox BB-1 with its top at 520 mm, the display's mount and backbox dashed behind its image, and the forward reach range from 380 to 1220 mm shaded green](images/av-room-elevation.svg)

## The room schedule

`schedule` gives the room schedule as a [`draw.sheets.Table`](../reference/draw/sheets.md),
one row per room, with the seats from its seating plan when one is given:

```pycon
>>> from ictdesign.draw import Drawing
>>> # A schedule takes as many rooms as you give it
>>> table = schedule([(room, seats, [screen])])
>>> print(table.csv())
Room,Name,Type,Area (m²),Ceiling (mm),Seats,Occupant load (people),Displays
2.110,Training 2.110,Training room,81.0,2700,12,59,1
<BLANKLINE>
>>> d = Drawing(title="Room schedule").add(*table.draw(0, 0)).fit(4)
```

<!-- output: d as av-room-schedule.svg -->
![A room schedule with one row for Training 2.110: type, area, ceiling, seats, occupant load and displays](images/av-room-schedule.svg)

Every value from practice or a standard is pending validation (#411).

## Seat blocks, speaker grids and posts as arrays

A lecture hall's seats, a grid of ceiling speakers or the posts of a fence are one symbol placed
many times. [`draw.arrays`](../reference/draw/arrays.md) places a `Component` as one array
(a `Group` of `Use`s), so SVG writes the symbol once and DXF inserts its block once per item,
and every item carries its own tag. `rows` lays out a seat block, straight or curved about the
front, with aisles and theater row letters (no I or O); `grid` places a ceiling grid; `along`
repeats a symbol along a path:

```pycon
>>> from ictdesign.draw import Circle, Component, Drawing, Line, Rect, Text
>>> from ictdesign.draw.arrays import along, grid, rows
>>> # Draw each symbol once, in millimeters round its own center
>>> chair = Component(
...     "chair",
...     (
...         Rect(-230, -200, 460, 400, fill="#ffffff", stroke="#555555", width=20),
...         Rect(-230, 150, 460, 80, fill="#555555", stroke="#555555", width=20),
...     ),
... )
>>> speaker = Component(
...     "ceiling-speaker",
...     (
...         Circle(0, 0, 150, fill="#ffffff", stroke="#1f5fa8", width=25),
...         Line(-100, -100, 100, 100, stroke="#1f5fa8", width=20),
...         Line(-100, 100, 100, -100, stroke="#1f5fa8", width=20),
...     ),
... )
>>> post = Component("post", (Circle(0, 0, 80, fill="#333333"),))
>>> # Seats in six rows, wider at the back, with an aisle after every fifth
>>> hall = rows(
...     chair,
...     (2930, 3000),
...     [10, 10, 11, 11, 12, 12],
...     seat_mm=560,
...     row_mm=950,
...     aisles={5: 1100},
...     radius_mm=12000,
...     layer="av/seating",
... )
>>> # Speakers in a grid, and posts along a line
>>> ceiling = grid(
...     speaker, (1500, 1500), cols=4, rows=3, dx=3200, dy=3000, prefix="SPK-", layer="av/audio"
... )
>>> rail = along(post, [(0, 9500), (12000, 9500)], spacing_mm=1500, prefix="P")
>>> # Every copy has its own number
>>> len(hall.items), hall.items[0].meta.id, hall.items[-1].meta.id
(66, 'A1', 'F12')
>>> [u.meta.id for u in ceiling.items][-2:], len(rail.items)
(['SPK-11', 'SPK-12'], 9)
>>> d = (
...     Drawing(title="Lecture hall arrays")
...     .add(
...         Rect(0, 0, 12000, 10000, stroke="#000000", width=40),
...         hall,
...         ceiling,
...         rail,
...         *(Text(u.transform.e, u.transform.f - 260, u.meta.id, 160) for u in ceiling.items),
...         *(
...             Text(u.transform.e - 500, u.transform.f, u.meta.id[0], 220, color="#555555")
...             for u in hall.items
...             if u.meta.id[1:] == "1"
...         ),
...         Text(
...             6000,
...             10600,
...             "66 seats in six curved rows (A to F), 12 ceiling speakers, 9 rail posts",
...             300,
...         ),
...     )
...     .fit(400)
... )

```

<!-- output: d as av-arrays.svg -->
![A lecture hall with six curved rows of seats split by an aisle, a 4 by 3 grid of tagged ceiling speakers over them, and a row of rail posts along the back wall](images/av-arrays.svg)

Each seat's tag is its `Meta` id, row letter and number from the left, so a seating chart, a
schedule or a page can name it.

## Viewing cones and speaker coverage

A display's viewing cone, a ceiling speaker's coverage circle or a loudspeaker's cone in
section is a sector: [`draw.fans.sectors`](../reference/draw/fans.md) draws one in bands of
distance, each an annular sector, translucent so overlaps read, with its angle labeled. SVG and
PDF draw the fill see-through, and DXF writes it as a solid hatch with the same transparency, so
the overlaps read in CAD too:

```pycon
>>> from ictdesign.draw import Drawing, Line, Rect, Text
>>> from ictdesign.draw.fans import sectors
>>> # The room, with a display on its front wall
>>> room = Drawing(title="Viewing and coverage").add(
...     Rect(0, 0, 9000, 7000, stroke="#000000", width=40),
...     Line(3000, 60, 6000, 60, stroke="#1f5fa8", width=80),
... )
>>> # Three bands of distance, over the 120° in front of the display
>>> view, looks = sectors(
...     (4500, 60),
...     210,
...     330,
...     [
...         (2400, "Too close", "#d73027"),
...         (5200, "Viewing area", "#1a9850"),
...     ],
...     start_mm=900,
...     prefix="view",
...     text_mm=260,
... )
>>> room.styles.update(looks)
>>> room = room.add(*view)
>>> # A full circle for each speaker
>>> for i, (x, y) in enumerate([(2500, 4600), (6500, 4600)], 1):
...     cover, looks = sectors((x, y), 0, 360, [(2200, "Coverage", "#1f5fa8")], prefix=f"spk{i}")
...     room.styles.update(looks)
...     room = room.add(*cover, Text(x, y, f"SPK-{i}", 220))
>>> [s.title for s in view if hasattr(s, "points")], view[-1].text
(['Too close', 'Viewing area'], '120°')
>>> room = room.add(
...     Text(4500, 1300, "Too close: 0.9 to 2.4 m", 200), Text(1700, 1900, "Viewing area to 5.2 m", 200)
... )
>>> room = room.add(
...     Text(
...         4500,
...         7600,
...         "Display D1 with its 120° viewing cone in bands; two "
...         "ceiling speakers' 2.2 m coverage circles overlap at the middle",
...         220,
...     )
... ).fit(400)

```

<!-- output: room as av-sectors.svg -->
![A room with a display on the north wall, its 120 degree viewing cone banded red near the wall and green beyond, and two translucent blue speaker coverage circles overlapping in the middle of the room](images/av-sectors.svg)
