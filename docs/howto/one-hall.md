---
index: 104
group: "Spaces and data halls"
summary: "one data hall taken out of a whole building's IFC file with its own columns, walls and doors, laid out on its own, and several layouts kept for one building, each in the building's coordinates."
---

# Plan one hall out of a whole building

An architect's model often holds the whole building: data halls, offices, storerooms, several
stories. A layout belongs to one of those rooms. This recipe takes a hall out of the building, with
only the columns, walls and doors that touch it, and plans it on its own.

## Read one space from the IFC file

`site_from_ifc("building.ifc", space="Data hall 1")` reads one room
([`ifc.site`](../reference/ifc/site.md)). It takes the space's name, its long name (where Revit keeps
a room's name; its number is the name) or its GlobalId, and finds the room on whatever story it is.
When no space or more than one has that name, the error lists the choices. `rooms_in("building.ifc")`
lists every room with its story and GlobalId, to choose from. The file is only read, never changed.

To read every floor at once, with what each room is for, see
[Read a mixed-use building floor by floor](mixed-use-building.md).

The rest of this recipe starts from a building drawn here, so that it runs without a file. Two halls
stand either side of an operations area, each with a column grid and a door in each end wall:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.structural import ColumnGrid
>>> # The columns of both halls
>>> grid = ColumnGrid.even(38000, 20000, max_span_x_mm=13000, max_span_y_mm=10000, column_mm=400)
>>> columns = grid.keepouts() + [
...     Keepout(f"{k.name} east", tuple((x + 48000, y) for x, y in k.outline), "column")
...     for k in grid.keepouts()
... ]
>>> walls = [
...     Keepout("Hall 1 wall", rect(38000, 0, 200, 20000), "wall"),
...     Keepout("Hall 2 wall", rect(47800, 0, 200, 20000), "wall"),
... ]
>>> # Two doors for each hall
>>> doors = [
...     Keepout("1-1", rect(38000, 800, 200, 1800), "door"),
...     Keepout("1-2", rect(-200, 17600, 200, 1200), "door"),
...     Keepout("2-1", rect(47800, 800, 200, 1800), "door"),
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
>>> d = floor_plan(building)
```

<!-- output: d as one-hall-building.svg -->
![The whole floor in plan: two data halls with an operations area between them, four doorways and two columns in each hall](images/one-hall-building.svg)

## Crop the building to the hall

[`Layout.crop`](../reference/spaces/floor.md) gives the room as a layout of its own. It is what
`site_from_ifc` does once it has read the story:

```pycon
>>> # Take one hall out, with what is in it and round it
>>> hall = building.crop("Data hall 1")
>>> [(k.kind, k.name) for k in hall.floor.keepouts]
[('column', 'A1'), ('column', 'A2'), ('wall', 'Hall 1 wall'), ('door', '1-1'), ('door', '1-2')]
```

Columns, shafts and overhead services stay when they reach into the room; a column buried in the
wall doesn't. Walls stay when they stand around it, and doors when they are in those walls. A
door between two halls belongs to both ([`spaces.floor_crop`](../reference/spaces/floor_crop.md) has
the exact distances).

If the model has no spaces, crop to an outline instead:

```pycon
>>> # Or cut along an outline
>>> outlined = building.crop(rect(0, 0, 38000, 20000), name="Data hall 1")
>>> outlined.floor.keepouts == hall.floor.keepouts
True
```

## Lay it out

The hall is a layout like any other, so [`row_plans`](rows-around-columns.md) can fit rows around
its columns:

```pycon
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Plan the hall on its own
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> plans = row_plans(Room.of(hall), sizes)
>>> [(len(p.lines), p.cabinets) for p in plans]
[(5, 261), (4, 212)]
>>> d = floor_plan(plans[0].place(hall, cabinet), clearances=False, problems=False)
```

<!-- output: d as one-hall-rows.svg -->
![Data hall 1 alone: five lines of cabinets around its two columns, clear of doors 1-1 and 1-2, with nothing of the rest of the building](images/one-hall-rows.svg)

## Keep several layouts for one building

Each crop is a copy, so one hall can hold several options and the other halls and the building
stay as they were. Name each one:

```pycon
>>> # Each plan becomes a layout; the building stays empty
>>> options = [
...     p.place(building.crop("Data hall 1", name=f"Hall 1, {len(p.lines)} lines"), cabinet)
...     for p in plans
... ]
>>> [(o.name, len(o.racks)) for o in options], len(building.racks)
([('Hall 1, 5 lines', 261), ('Hall 1, 4 lines', 212)], 0)
```

A hall keeps its place in the building. The second hall's racks start 48 m east, where the
architect has the room, so each layout [written beside the building's model](hall-ifc.md)
lines up with it and with the other hall:

```pycon
>>> # The second hall keeps its place in the building
>>> second = building.crop("Data hall 2")
>>> placed = row_plans(Room.of(second), sizes)[0].place(second, cabinet)
>>> second.floor.bounds
(48000, 0, 86000, 20000)
>>> min(r.x_mm for r in placed.racks) > 48000
True
```

When the second hall is the first one's mirror image,
[mirror the layout into it](mirror-a-hall.md) instead.

A hall read with `site_from_ifc` names its building file and room, and a saved layout keeps that. So you
can [list the layouts of a building and check them](building-changes.md) when the architect sends a newer
model.

## Plan the hall without the whole model

An architect's model can be large, and reading it takes [IfcOpenShell](ifc.md). Read the hall once and
save it. The saved hall is a small JSON file with everything the plan needs from the model:

```pycon
>>> from pathlib import Path
>>> from ictdesign.serialize import dumps, loads
>>> # The empty hall, as it was read
>>> _ = Path("data-hall-2.json").write_text(dumps(second), encoding="utf-8")
>>> loads(Path("data-hall-2.json").read_text(encoding="utf-8")) == second
True
```

[A hall's file](plan-a-hall.md) then names it in place of the model:

```toml
[room]
saved = "data-hall-2.json"
```

The saved hall remembers which building, story and room it came from, so its layouts can still be
checked against a newer model. Only [the way in from the dock](way-in-from-the-dock.md) needs the model
itself, because it goes through the rest of the building.

The rest of the building still matters to a hall: its equipment comes in from the dock.
[Get equipment from the dock to the hall](way-in-from-the-dock.md) finds the way through the corridors
and lifts, and what stops a load on it.

Crop the building before adding outlets, devices or containment. A crop can't tell which room those
belong to, so it stops and says so instead of leaving them out.

A long building may have [an expansion joint](building-expansion-joints.md) through a hall. It is read with
the room when the model names one, and a gap in the slab or two close lines of columns are noted as a
likely one.
