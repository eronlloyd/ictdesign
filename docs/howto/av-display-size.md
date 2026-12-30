---
index: 380
group: "A/V"
summary: "a conference room's flat panel by the DISCAS methods, a lecture hall's projected image lowered for the front row, and the projector's throw and contrast against the room's light."
---

# Size a room's display from its farthest seat

[`av.display`](../reference/av/display.md) sizes an image the way AVIXA's DISCAS methods
(ANSI/AVIXA V202.01) do: from the farthest viewer and what they have to read, then checks
every seat of a seating plan against it, for distance, viewing angle and how far they look up.
This guide sizes a flat panel for a conference room and a projected image for a lecture hall,
picks the projector's throw and checks its contrast against the room's light (ANSI/AVIXA
V201.01).

The rooms come from [`av.rooms`](../reference/av/rooms.md), with their occupant load by the
building code (IBC 2021), and the seats from [`av.seating`](../reference/av/seating.md). Every
value from a standard or code is a planning value, pending validation (#411).

## A conference room's panel

A 6 m by 8 m conference room seats fourteen at one table, laid out by its room type's default
layout. A 65 in panel on the front wall is the first guess:

```pycon
>>> from ictdesign.av.display import Display, Image, check, image_height_mm, panel
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> # Wall 3 has the door; the walls are numbered from the front
>>> door = Opening(3, 915, 2135, name="Door", tag="2.104", hinge="end", swing="in")
>>> room = Room(
...     "Conference 2.104",
...     rect(0, 0, 6000, 8000),
...     type="conference",
...     seats=14,
...     openings=(door,),
...     number="2.104",
... )
>>> seats = arrange(room)
>>> seats.layout.name, len(seats.seats)
('Boardroom (one table)', 13)
>>> # Is 65 in large enough for the farthest seat?
>>> for p in check(seats, Display("TV", Image.from_diagonal(diagonal_in=65))):
...     print(p.message)
Conference 2.104: seat E1 is 6.88 m from TV; an image 809.4 mm high at 3 % element height reaches 4.86 m (basic decision making). Use an image at least 1147 mm high.

```

For basic decision making, reading a slide, the farthest viewer may sit 200 element heights
away, with the smallest text 3 % of the image height. Seat E1, at the end of the table, needs an
image 1147 mm high. `panel` finds the smallest generic flat panel at least that tall:

```pycon
>>> # The image height that text 3 % high needs, seen from 6.88 m
>>> round(image_height_mm(6880, element_height_pct=3), 1)
1146.7
>>> # The smallest stock panel at least that high
>>> big = panel(1147)
>>> big.diagonal_in, big.height_mm
(98.0, 1220.4)
>>> tv = Display("TV", Image.from_diagonal(diagonal_in=98))
>>> # An empty list: every seat can read it
>>> check(seats, tv)
[]

```

The room plan shows the panel on the front wall and its horizontal viewing area, 60 degrees
from the perpendicular at each edge of the image, out to the farthest seat and cut at the walls,
from [`av.drawings`](../reference/av/drawings.md):

```pycon
>>> from ictdesign.av.drawings import plan
>>> d = plan(room, seats, [tv])
```

<!-- output: d as av-conference-plan.svg -->
![Conference 2.104 in plan: a 98 in panel on the north wall tagged TV, a long table with six chairs down each side and one at the end, the door swinging in on the south wall, and a pale green viewing area fanning out from the panel to an arc past the last seat](images/av-conference-plan.svg)

## A lecture hall's projected image

A 10 m by 14 m lecture hall seats 96 in theater rows, with a 4.2 m ceiling. Its farthest seat
is about 12 m from the front wall, so the image has to be about 2 m high, taller than any flat
panel:

```pycon
>>> # A larger room, with a projector and a screen
>>> hall = Room(
...     "Lecture 1.120",
...     rect(0, 0, 10000, 14000),
...     type="lecture-hall",
...     seats=96,
...     ceiling_mm=4200,
... )
>>> rows = arrange(hall, "theater", seats=96)
>>> len(rows.seats), panel(2010)
(96, None)
>>> screen = Image.from_height(height_mm=2100)
>>> round(screen.width_mm, 1)
3733.3
>>> for p in check(rows, Display("S1", screen, kind="projection")):
...     print(p.severity, p.message)
warning Lecture 1.120: 10 seats (A1, A2, A3...) look up more than 30 degrees to the top of S1.

```

With the image's bottom at the default 1220 mm, the front row looks up too steeply to its top.
Lowering the screen to 1000 mm clears it, and still leaves the image above the seated heads in
front:

```pycon
>>> # Hang the screen lower, and nobody has to look up too far
>>> s1 = Display("S1", screen, kind="projection", bottom_mm=1000)
>>> check(rows, s1)
[]

```

Analytical decision making, where every pixel has to be seen, sizes far more strictly: one
pixel must subtend at least one arcminute at the farthest viewer. The same screen showing 4K
rows serves viewers only to 3.3 m:

```pycon
>>> from ictdesign.av.display import farthest_viewer_mm
>>> # How far back people may sit from a detailed image
>>> farthest_viewer_mm(2100, method="adm", vertical_px=2160)
3342.5

```

So a lecture hall is sized for basic decision making, with the detail work on screens nearer
the viewers.

## The projector's throw and contrast

The throw distance is the throw ratio times the image width. The contrast is what the
projector's light on the screen makes of the room's ambient light, and basic decision making
needs 15:1:

```pycon
>>> from ictdesign.av.display import check_contrast, projected_contrast, throw_distance_mm
>>> # How far from the screen the projector goes
>>> throw_distance_mm(screen.width_mm, throw_ratio=1.6)
5973.3
>>> # Contrast with the lights up, then dimmed
>>> for lux in (150, 50):
...     ratio = round(projected_contrast(7000, screen, ambient_lux=lux), 1)
...     print(lux, ratio, [p.message for p in check_contrast("P1", ratio, "bdm")])
150 6.9 ['P1: 6.9:1 contrast, below the 15:1 basic decision making needs.']
50 18.7 []

```

A 7000 lumen projector works with the hall's lights dimmed to 50 lx at the screen, not with
them at 150 lx. The display wall's elevation shows the screen with its bottom and size
dimensioned against the seated and standing eye heights:

```pycon
>>> from ictdesign.av.drawings import elevation
>>> d = elevation(hall, [s1])
```

<!-- output: d as av-lecture-elevation.svg -->
![The front wall of Lecture 1.120 from inside the hall: the projected image S1 as a blue rectangle 3733.3 mm wide and 2100 mm high, its bottom 1000 mm above the floor, the 4200 mm ceiling, and dashed lines at the seated and standing eye heights](images/av-lecture-elevation.svg)

To check that every row sees over the heads in front of it, draw the hall in section with
[Draw a section with lines of sight](section-views.md#sightlines-from-a-seating-plan). For the
room's whole set of drawings, the seating chart and the room schedule, see
[Draw an A/V room's plan, seating chart, elevation and schedule](av-room-drawings.md).
The farthest viewer of every generic flat panel, by each method, is on the
[*Display size from viewing distance*](../resources/reference-sheets.md#display-size-from-viewing-distance-discas-at-a-glance)
reference sheet, ready to print.
