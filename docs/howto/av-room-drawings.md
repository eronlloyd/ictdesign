# Draw an A/V room's plan, elevation and schedule

[`av.drawings`](../reference/av/drawings.md) draws the room sheets of an A/V design from the
room ([`av.rooms`](../reference/av/rooms.md)), its seating plan
([`av.seating`](../reference/av/seating.md)) and its displays
([`av.display`](../reference/av/display.md)): the room plan, the elevation of the display
wall and the room schedule. Each is a drawing or table in millimeters, ready to place on a
sheet with [`draw.sheets`](../reference/draw/sheets.md), as
[drawing sets](drawing-sets.md) shows. The section through the rows is
[`av.sightlines.section`](section-views.md#sightlines-from-a-seating-plan).

## The room plan

`plan` draws the walls with the door cut in and swinging, the seats facing the way they face,
the tables, each display on its wall with a tag, and the horizontal viewing area in front of
each display, out to its farthest viewer and cut at the walls:

```pycon
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.drawings import elevation, plan, schedule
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
>>> d = plan(room, seats, [screen])
```

<!-- output: d as av-room-plan.svg -->
![A training room in plan: walls with a door swinging in on the south wall, three rows of two tables with two chairs each, display D1 on the north wall with its hexagon tag, and a pale green viewing area fanning out from the display to an arc past the last row](images/av-room-plan.svg)

## The display wall

`elevation` draws the front wall (or the wall named) from inside the room: its openings, each
display on it with the height of its image's bottom and the image's size, and the seated and
standing eye heights that [`av.display.check`](../reference/av/display.md) measures viewing
angles from:

```pycon
>>> d = elevation(room, [screen])
```

<!-- output: d as av-room-elevation.svg -->
![The north wall from inside the room: the display's image as a blue rectangle with its width, height and the 1220 mm height of its bottom dimensioned, the 2700 mm ceiling, and dashed red lines at the seated and standing eye heights](images/av-room-elevation.svg)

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
