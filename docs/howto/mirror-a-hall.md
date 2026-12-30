---
index: 106
group: "Spaces and data halls"
summary: "a data hall's rows mirrored into the building's other hall, what that hall's own doors and columns have against them, and one layout fitted to both halls at once."
---

# Mirror a hall's layout into another hall

Data halls often come in pairs, one the mirror image of the other. The first gets a layout and the
second gets the same one, reversed. But the second hall is seldom a perfect mirror, and what is
different shows up late. This recipe mirrors a layout with
[`planning.floor.mirror`](../reference/planning/floor/mirror.md), finds what doesn't fit, and then
fits both halls together.

## Take both halls out of the building

Here is a building with a hall either side of an operations area. Hall 2 is a mirror image of hall 1,
except that its way in stands further south:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.structural import ColumnGrid
>>> # The columns of the first hall, then the second's, mirrored
>>> grid = ColumnGrid.even(38000, 20000, max_span_x_mm=13000, max_span_y_mm=10000, column_mm=400)
>>> columns = grid.keepouts() + [
...     Keepout(f"{k.name} east", tuple((86000 - x, y) for x, y in k.outline), "column")
...     for k in grid.keepouts()
... ]
>>> walls = [
...     Keepout("Hall 1 wall", rect(38000, 0, 200, 20000), "wall"),
...     Keepout("Hall 2 wall", rect(47800, 0, 200, 20000), "wall"),
... ]
>>> # The doors, which aren't all mirrored
>>> doors = [
...     Keepout("1-1", rect(38000, 800, 200, 1800), "door"),
...     Keepout("1-2", rect(-200, 17600, 200, 1200), "door"),
...     Keepout("2-1", rect(47800, 4200, 200, 1800), "door"),
...     Keepout("2-2", rect(86000, 17600, 200, 1200), "door"),
... ]
>>> # Two halls with an office between them
>>> rooms = [
...     Space("computer-room", "Data hall 1", rect(0, 0, 38000, 20000)),
...     Space("other", "Operations", rect(38200, 0, 9600, 20000)),
...     Space("computer-room", "Data hall 2", rect(48000, 0, 38000, 20000)),
... ]
>>> floor = Floor("Level 1", rect(0, 0, 86000, 20000), columns + walls + doors)
>>> building = Layout(floor, rooms, name="Building A")
```

[`crop`](one-hall.md) takes each hall out of it, as `site_from_ifc("building.ifc", space="Data hall 1")`
does from an IFC file:

```pycon
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> # Take each hall out as a room
>>> one = Room.of(building.crop("Data hall 1"))
>>> two = Room.of(building.crop("Data hall 2"))
```

## Mirror the first hall's rows

[Fit the first hall](rows-around-columns.md), then mirror its plan into the second. The halls stand
side by side, so the building's x is reversed; for one hall north of the other, pass `"y"`:

```pycon
>>> from ictdesign.planning.floor.mirror import mirror, misfits, row_plans_for_both
>>> # Plan the first, then mirror it into the second
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> first = row_plans(one, sizes)[0]
>>> second = mirror(first, two)
>>> # The same rows, the other way round
>>> [r.cabinets for r in first.rows], [r.cabinets for r in second.rows]
([10, 17, 26], [26, 17, 10])
>>> first.cabinets, second.cabinets
(261, 261)
```

`misfits` checks a plan against the room it is in: doors, columns in aisles, corridors and tray
paths, and the sizes themselves. The first hall has none. In the second, a line now stands in front of
the way in:

```pycon
>>> # It fits the first hall, but not the second
>>> misfits(first)
[]
>>> for p in misfits(second):
...     print(p.message)
Line 2 stands 0.398 m into the opening of door 2-1.
```

## Fit both halls at once

`row_plans_for_both` looks for rows that suit both rooms. It runs the same exact search with the doors
and columns of the two halls together, and gives a pair of plans that stay mirror images:

```pycon
>>> # Plan for both at once, and it fits both
>>> a, b = row_plans_for_both(one, two, sizes)[0]
>>> len(a.lines), a.cabinets, b.cabinets
(5, 261, 261)
>>> misfits(a), misfits(b)
([], [])
```

Both halls hold as many cabinets as the first did alone. Every line has moved south to clear door 2-1:

```pycon
>>> # How far each line moved, in millimeters
>>> [y.y_mm - x.y_mm for x, y in zip(first.lines, a.lines)]
[398, 398, 398, 398, 398]
```

When a pair does hold less than the first hall alone, the difference is the price of what doesn't
mirror, and a reason to ask the architect to move that door.

Both plans go on the building's own layout, since each hall keeps its place in it. A prefix tells
their rows apart:

```pycon
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Place both plans in the building
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> placed = a.place(building, cabinet, prefix="H1 ")
>>> placed = b.place(placed, cabinet, prefix="H2 ")
>>> [p.message for p in placed.check() if p.kind in ("floor", "keepout", "overlap")]
[]
>>> d = floor_plan(placed, clearances=False, problems=False)
```

<!-- output: d as mirror-a-hall.svg -->
![Both halls in plan, mirror images of each other, each with its lines of cabinets clear of all four doors](images/mirror-a-hall.svg)

## Number the second hall

Line 1, row 1 and the first position of the second hall are the mirror images of the first hall's, so
the same number means the same cabinet in both. To count from the same corner of the building instead:

```pycon
>>> from dataclasses import replace
>>> # Rows counted from the same side in both halls
>>> same_way = replace(b, rows_from_far=False)
>>> b.positions()[0][3][0] > same_way.positions()[0][3][0]
True
```

A mirrored layout doesn't mirror the cabinets themselves. Fronts face the mirrored way, but door
hinges, power inlets and ports stay on the side where the maker put them.

[Pods, MDAs and trays](pods-and-trays.md) dealt onto the two plans are mirror images too, with the
same names, as long as the halls' columns take the same positions.

Give `mirror` the first layout's name, as in `mirror(first, two, of="Hall 1, option A")`, and the layout
placed on the second plan says so in `mirrored_from`. It names
[its own hall in the building's file](building-changes.md) too.

An [expansion joint of the building](building-expansion-joints.md) stays where it is and isn't mirrored:
`misfits` names each line and row that would stand over the second hall's own.
