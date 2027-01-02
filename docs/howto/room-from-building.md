---
index: 414
group: "Spaces and data halls"
summary: "start a telecom room from the architect's model, place racks in it, put them back in the building, and check them against the next issue."
---

# Plan a room from the building's model

An architect's model already has the telecom room: its size, its door and the column in it. This recipe starts a
[room plan](../reference/spaces/placing.md) from that room, places two racks, puts them back in the building's
layout, and checks them when the architect issues the model again. The library only reads the architect's file.

## Start from the room

[`ifc.site.site_from_ifc`](../reference/ifc/site.md) reads a floor from an IFC file. So that you can run this page
without a file, the floor here is drawn in Python instead. Its room is 4 m by 3 m:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> def level_1(*columns):
...     room = Space("telecommunications-room", "TR 1.01", rect(4000, 1500, 4000, 3000))
...     door = Keepout("D101", rect(6900, 4500, 900, 150), "door")
...     return Layout(Floor("Level 1", rect(0, 0, 9000, 6000), [door, *columns]), [room])
>>> building = level_1(Keepout("C2", rect(7600, 1500, 400, 400), "column"))

```

[`from_layout`](../reference/spaces/placing_layout.md) makes the plan. The column is a locked box, and
`to_verify` says what the model didn't:

```pycon
>>> from ictdesign.spaces import placing
>>> from ictdesign.spaces.placing_layout import from_layout, next_issue, to_layout
>>> start = from_layout(building, "TR 1.01")
>>> print(placing.to_text(start.plan))
room TR-1.01, 4000 mm x 3000 mm
door D101, south wall, 900 mm, 200 mm from east wall, swings in, hinge east
box C2, 400 mm x 400 mm, facing south
  right 0 in from east wall
  rear 0 in from north wall
lock C2, because it is a column in the building's model
>>> start.to_verify
('D101 is taken to swing in, with its hinges on the east side.',)

```

## Place the racks

Say where each rack stands. R1 is placed from the column, and R2 from R1:

```pycon
>>> plan = placing.add(
...     start.plan,
...     "rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in",
...     ["right 100 mm from C2 left", "rear 24 in from north wall"],
... )
>>> plan = placing.add(
...     plan,
...     "rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in",
...     ["right 6 in from R1 left", "front aligned with R1 front"],
... )
>>> placing.check(plan)
[]

```

## Put them back in the building

`to_layout` gives the building's layout with the racks in it, where sheets, the
[IFC export](ifc.md) and cable routing find them. The walls, doors and columns are the architect's, so they stay
as they were, whatever the plan says:

```pycon
>>> placed = to_layout(plan, start, building)
>>> placed.new
('R1', 'R2')
>>> [(p.rack.name, p.space.name, p.x_mm, p.y_mm) for p in placed.layout.racks]
[('R1', 'TR 1.01', 6980.0, 2109.6), ('R2', 'TR 1.01', 6307.6, 2109.6)]

```

The same floor, drawn whole:

```python
from ictdesign.spaces import placing
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.floor_plan import floor_plan
from ictdesign.spaces.placing_layout import from_layout, to_layout

building = Layout(
    Floor(
        "Level 1",
        rect(0, 0, 9000, 6000),
        [
            Keepout("D101", rect(6900, 4500, 900, 150), "door"),
            Keepout("C2", rect(7600, 1500, 400, 400), "column"),
        ],
    ),
    [Space("telecommunications-room", "TR 1.01", rect(4000, 1500, 4000, 3000))],
)
# The room as a plan, with its door and its column.
start = from_layout(building, "TR 1.01")
# Two racks: R1 beside the column, R2 beside R1.
plan = placing.add(
    start.plan,
    "rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in",
    ["right 100 mm from C2 left", "rear 24 in from north wall"],
)
plan = placing.add(
    plan,
    "rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in",
    ["right 6 in from R1 left", "front aligned with R1 front"],
)
# Back in the building, which is drawn whole.
drawing = floor_plan(to_layout(plan, start, building).layout)
```

<!-- output: drawing as room-from-building.svg -->
![Level 1 in plan: a telecommunications room in the middle of the floor, with a column in its northeast corner, racks R1 and R2 beside it with their clearances in front and behind, and a door in the south wall](images/room-from-building.svg)

To change something later, edit the plan and call `to_layout` again with the layout it gave. The racks move with
their devices, and a rack you took out of the plan goes. To place racks that are fitted out already, pass them
as `racks=[...]`; each is matched to the plan's rack by its name.

## Check the next issue of the model

In the next issue the column is 300 mm further west, and there is a new one. `next_issue` takes the plan to it:

```pycon
>>> newer = level_1(
...     Keepout("C2", rect(7300, 1500, 400, 400), "column"),
...     Keepout("C3", rect(6000, 2200, 300, 300), "column"),
... )
>>> issue = next_issue(plan, start, newer)
>>> for change in issue.comparison.changes:
...     if change.kind in ("added", "moved"):
...         print(change.message)
C2 moves 11 13/16 in west.
C3 is added: right 1700 mm from east wall and rear 700 mm from north wall.
R1 moves 11 13/16 in west, following C2.
R2 moves 11 13/16 in west, following R1.
>>> issue.fits
False
>>> for problem in issue.comparison.new:
...     print(problem)
error (overlap): C3 overlaps R2.

```

R1 and R2 went along, because you placed them from the column. Move R2 to the other side of C3, and hand the plan
over to the new floor:

```pycon
>>> fixed = placing.place(issue.plan, "R2", ["right 6 in from C3 left"])
>>> placing.check(fixed)
[]
>>> to_layout(fixed, issue.start, newer, racks=placed.layout.racks).new
('R1', 'R2')

```

`racks=placed.layout.racks` brings the racks of the last issue with their devices. Keep `issue.start` and the
plan for the issue after this one.

## Plan a room at an angle

A room in a wing often stands at an angle to the rest of the building. Its plan is drawn square all the same:
the building is turned until two of the room's walls run up and across the page, and the plan's north wall is the
one that faces nearest to north. This wing stands at 30 degrees, with the room in its corner:

```pycon
>>> room = ((3000, 1000), (6464.1, 3000), (4964.1, 5598.1), (1500, 3598.1))
>>> door = ((2019.6, 3898.1), (2799, 4348.1), (2724, 4478), (1944.6, 4028))
>>> hall = ((3000, 1000), (10794.2, 5500), (8294.2, 9830.1), (500, 5330.1))
>>> wing = Layout(
...     Floor("East wing", hall, [Keepout("D102", door, "door")]),
...     [Space("telecommunications-room", "TR 1.02", room)],
... )
>>> start = from_layout(wing, "TR 1.02")
>>> # Place R1 from the room's own walls.
>>> plan = placing.add(
...     start.plan,
...     "rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in",
...     ["right 600 mm from east wall", "rear 24 in from north wall"],
... )
>>> placing.check(plan)
[]
>>> d = placing.drawing(plan)

```

<!-- output: d as room-at-an-angle.svg -->
![TR 1.02 drawn square, 4 m by 3 m: rack R1 near the northeast corner with its clearances in front and behind, and door D102 in the south wall](images/room-at-an-angle.svg)

The N on the drawing is the plan's north, and `to_verify` says how far that is from the building's.
`turned_deg` is how far the building was turned, clockwise, and `in_building` gives a place in the plan as the
building has it, such as the room's northeast corner:

```pycon
>>> start.to_verify[0]
"The plan's north is 30 degrees east of the building's."
>>> start.turned_deg
-30.0
>>> start.in_building((4000, 0))
(6464.102, 3000.0)

```

`to_layout` gives the whole floor turned as far, since a rack in a layout faces one of four ways. Its
`turned_deg` says so, and [`write_ifc_beside`](../reference/ifc/beside.md) puts the racks at the building's own
angle in the file you send the architect. The building's floor tiles and column lines can't be turned with it, and
neither can racks and trays of the building's own model. They are listed in `left_out`. Racks you placed
elsewhere on the floor can't be turned either, so `to_layout` stops with the reason: plan rooms at different
angles in layouts of their own.

## What it doesn't do

A room in which no two walls are square to each other is refused with the reason. Plan it in the
[layout](../reference/spaces/floor.md) instead. A room that isn't a rectangle keeps its shape, and its walls are
numbered for the statements to name. Rules, guides, locks and reasons stay with the plan:
[keep a placement that breaks a rule](rules-set-aside.md) shows how to put them on a sheet.
[Place racks by statements](place-racks-by-statements.md) has the other statements, floor tiles and trays.
