---
index: 415
group: "Spaces and data halls"
summary: "lay out a telecom room by saying where each rack and tray stands, move one and see the rest follow, and check clearances."
---

# Place racks by statements

A rack's place is usually said, not measured from a corner: 6 in from the next rack, its front in line with it. A
[room plan](../reference/spaces/placing.md) keeps those statements instead of coordinates, so they are still true
after something moves. Print the
[reference sheet of the statements](../resources/reference-sheets.md#placing-racks-by-statements) to have
them at hand.

## Write the room

Give the room, its door, and each item with the statements that place it indented under it. A rack has two: one side
to side, one front to back.

```pycon
>>> from ictdesign.spaces import placing
>>> # R2 is placed from R1, so it goes where R1 goes
>>> plan = placing.from_text("""
... room TR-1, 12 ft x 10 ft
... door D1, south wall, 36 in, 12 in from east wall, swings in, hinge east
... rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   rear 24 in from north wall
...   left 30 in from west wall
... rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   left 6 in from R1 right
...   front aligned with R1 front
... """)
>>> d = placing.drawing(plan)
```

<!-- output: d as racks-by-statements.svg -->
![Room TR-1, 12 ft by 10 ft, in plan: racks R1 and R2 side by side 24 in from the north wall, 6 in apart, each with its clearance in front and behind, and door D1 in the south wall](images/racks-by-statements.svg)

`positions` gives each item's west, north, east and south edges in mm:

```pycon
>>> print([round(mm) for mm in placing.positions(plan)["R2"]])
[1434, 610, 1954, 990]
```

## Move one, and see what follows

`place` replaces the statement along the same direction, and `compare` says what the change does:

```pycon
>>> # The new statement takes the place of "left 30 in from west wall"
>>> moved = placing.place(plan, "R1", ["left 36 in from west wall"])
>>> for change in placing.compare(plan, moved).changes:
...     print(change.message)
R1 moves 6 in east.
R2 moves 6 in east, following R1.
```

## Check it

Nothing is moved to satisfy a rule. `check` says what falls short, and by how much. `keep` adds a distance of your own
to the clearances:

```pycon
>>> # 84 in leaves room to bring a cabinet in
>>> wide = placing.keep(plan, "R1 front 84 in from south wall")
>>> for problem in placing.check(wide):
...     print(problem)
warning (keep): R1 front is 81 1/16 in from south wall, 2 15/16 in short of the 84 in you asked to keep.
```

If you accept it, say why with `because`, and the reason stays with the plan: see
[Keep a placement that breaks a rule](rules-set-aside.md).

## Lay the racks out on floor tiles

`lay_tiles` takes the size of a tile and where the northwest corner of one of them is. Racks can then line up with a
column of tiles (`tile AC`), a row (`tile 05`) or one tile (`tile AC05`):

```pycon
>>> # The first whole tile starts 12 in from the west wall and 6 in from the north wall
>>> tiled = placing.lay_tiles(plan, "24 in x 24 in, AA01 at 12 in from west wall, 6 in from north wall")
>>> # The rack's front goes on a joint, so the tile in front of it lifts out
>>> tiled = placing.place(
...     tiled, "R1", ["left aligned with tile AB west", "front aligned with tile 02 south"]
... )
>>> d = placing.drawing(tiled)
```

<!-- output: d as racks-on-tiles.svg -->
![The same room with its floor tiles named along two edges: rack R1's west side on the west edge of column AB, and its front on the south edge of row 02, with R2 in line beside it](images/racks-on-tiles.svg)

A `guide` works the same way without tiles: `placing.guide(plan, "G1, 48 in from north wall")`, then
`front aligned with G1`.

## Run a tray over them

A tray is a straight run that faces the way it goes. It has three statements: one for each end, and one across it. A run
with a turn in it is two trays, the second placed from the first. Left and right are as you see them
facing its front, as for a rack:

```pycon
>>> # T1 comes in from the west wall, over the racks
>>> trays = placing.add(
...     plan,
...     "tray T1, ladder, 12 in wide, 90 in above floor, facing east",
...     ["rear 0 in from west wall", "front aligned with R2 right", "center aligned with R1 middle"],
... )
>>> # T2 starts at T1's south side, which is its left, and runs to the south wall
>>> trays = placing.add(
...     trays,
...     "tray T2, ladder, 12 in wide, 90 in above floor, facing south",
...     ["rear aligned with T1 left", "front 0 in from south wall", "right aligned with T1 front"],
... )
>>> d = placing.drawing(trays)
```

<!-- output: d as trays-by-statements.svg -->
![The same room with tray T1 running east from the west wall over racks R1 and R2, and tray T2 running south from its end to the south wall](images/trays-by-statements.svg)

The tray is checked against the height of each rack under it. At 80 in it would run into these:

```pycon
>>> # Each statement stays as it is; only the height changes
>>> low = placing.from_text(placing.to_text(trays).replace("90 in above", "80 in above"))
>>> for problem in placing.check(low):
...     print(problem)
error (overlap): T1 is 80 in above the floor and runs into R1, which is 82 11/16 in tall.
error (overlap): T1 is 80 in above the floor and runs into R2, which is 82 11/16 in tall.
error (overlap): T2 is 80 in above the floor and runs into R2, which is 82 11/16 in tall.
```

## Draw a room that isn't a rectangle

Give an `outline`: the corners in order, each east and south of the room's northwest corner. The walls are numbered from
the first corner, and a statement can name one by its number:

```pycon
>>> # Wall 3 is the one that faces north into the larger part of the room
>>> corner = placing.from_text("""
... room TR-2, 16 ft x 12 ft
... outline 0 in x 0 in, 16 ft x 0 in, 16 ft x 7 ft, 10 ft x 7 ft, 10 ft x 12 ft, 0 in x 12 ft
... door D1, wall 5, 36 in, 12 in from west end, swings in, hinge west
... rack R1, generic-2-post-45u, facing south, clearance front 36 in
...   front 40 in from wall 3
...   right 24 in from east wall
... """)
>>> d = placing.drawing(corner)
```

<!-- output: d as racks-in-an-l-room.svg -->
![An L-shaped room with its walls numbered: rack R1 near the east wall, its front 40 in from wall 3, and door D1 in the wall at the south](images/racks-in-an-l-room.svg)

## Lock what is settled, and save the plan

An edit that would move a locked item is refused, also when it moves something the item is placed from. `to_text` writes
the plan back, so it can be read, compared and edited as text:

```pycon
>>> settled = placing.lock(moved, "R1", "anchored to the floor")
>>> print(placing.to_text(settled))
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from east wall, swings in, hinge east
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 36 in from west wall
  rear 24 in from north wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 6 in from R1 right
  front aligned with R1 front
lock R1, because anchored to the floor
```

## Next

- [Plan a room from the building's model](room-from-building.md) starts from the architect's IFC file instead of a
  typed room.
- [Keep versions of a design in its file](design-versions.md) shows how a saved plan changes over time.
