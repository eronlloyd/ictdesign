---
index: 390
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
>>> devices = [
...     Device("SP-1", "scheduler", wall=3, offset_mm=4000, outside=True),
...     Device("CP-1", "control", wall=1, offset_mm=7000),
...     Device("BB-1", "backbox", wall=1, offset_mm=4500),
...     Device("FB-1", "floor-box", position=(4500, 4000)),
... ]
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
