---
index: 157
group: "Spaces and data halls"
summary: "saved layouts that name their building file and hall, listed by hall with their pods and fullest tray, and checked when the architect sends a newer model: what changed in the hall and which cabinets, trays and doors it affects."
---

# Check your layouts when the building changes

An architect sends the building's model more than once. By then you may have a layout for each hall, and
two or three options for one of them. This recipe keeps track of which layout belongs to which hall, and
says what a newer model does to each. The building's file is only read. It is all in
[`planning.floor.recheck`](../reference/planning/floor/recheck.md).

## A layout names its building

A hall that [`site_from_ifc`](one-hall.md) reads says where it is from, and so does every layout you plan in
it. [`hall-plan`](plan-a-hall.md) saves the same. `hall.building` holds:

- the building file's name, never the folder it is in;
- a fingerprint of the file, which tells a newer one from the same one;
- the story and the hall, by name and by their ids in the model.

This page runs without a file, so it draws the hall and says the same by hand. The hall has two columns and
a door at each end:

```pycon
>>> from ictdesign.ifc.guid import global_id
>>> from ictdesign.spaces.floor import BuildingRoom, Floor, Keepout, Layout, Space, floor_plan, rect
>>> # Every element in the building's model keeps one id for life
>>> def model_id(name):
...     return f"ifc:{global_id(name)}"
>>> def hall(file, *columns, door_y=800):
...     """The hall as one issue of the building's model has it."""
...     outline = rect(0, 0, 24000, 13000)
...     things = [
...         Keepout(name, rect(x, y, 400, 400), "column", source_id=model_id(name))
...         for name, x, y in columns
...     ]
...     for name, x, y in (("1-1", 24000, door_y), ("1-2", -200, 11000)):
...         things.append(Keepout(name, rect(x, y, 200, 1200), "door", source_id=model_id(name)))
...     room = Space("computer-room", "Data hall 1", outline, source_id=model_id("hall 1"))
...     floor = Floor("Data hall 1", outline, things, ceiling_mm=4000)
...     return Layout(floor, [room], building=BuildingRoom(file, story="Level 1", room=room.name))
>>> # The first issue: two columns and two doors
>>> first = hall("building.ifc", ("B1", 7800, 6300), ("B2", 15800, 6300))
```

[Rows fitted around the columns](rows-around-columns.md) fill it. Number the cabinets, and give each option a
name:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Lay out rows of cabinets in it, and number them
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(8, 26))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> layout = row_plans(Room.of(first), sizes)[0].place(first, cabinet)
>>> for n, p in enumerate(layout.racks, 1):
...     layout.racks[n - 1] = replace(p, rack=replace(p.rack, name=f"C{n:02d}"))
>>> layout.name = "Option A"
>>> # The layout remembers the file it was made in
>>> layout.building.file, layout.building.room, len(layout.racks)
('building.ifc', 'Data hall 1', 93)
```

A layout [mirrored into a second hall](mirror-a-hall.md) names that hall. Pass the first one's name with
`mirror(plan, room, of="Option A")`, and the second keeps it as `mirrored_from`.

## List the layouts of a building

`saved_layouts` reads a folder and the folders in it, by building and hall:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.recheck import saved_layouts
>>> from ictdesign.serialize import dumps
>>> # Save it with the other options
>>> Path("options").mkdir(exist_ok=True)
>>> _ = Path("options/a.json").write_text(dumps(layout), encoding="utf-8")
>>> [(s.building.room, s.layout.name, s.path.name) for s in saved_layouts("options")]
[('Data hall 1', 'Option A', 'a.json')]
```

The command prints the list as a table, with the number of pods and the fullest tray:

```sh
ictutils hall-check options
```

A layout has no cables in it, so `hall-plan` writes how full its trays are in `layouts.csv` beside it. A
layout that was changed after that is listed with no fill, since the number was for the layout it was.

## Check them in a newer model

The architect sends the building again. A column was added, another moved, and door 1-1 is farther south:

```pycon
>>> from ictdesign.planning.floor.recheck import recheck_in
>>> # The second issue: a column moved, one added, and a door moved
>>> second = hall(
...     "building-2.ifc", ("B1", 7800, 6300), ("B2", 16400, 6300), ("B3", 13700, 2400), door_y=3400
... )
>>> # What that does to the layout
>>> again = recheck_in(layout, second)
>>> print(again)
The building's file is newer.
Door 1-1 is moved 2.6 m south.
Column B3 is added.
Column B2 is moved 600 mm east.
The layout no longer fits:
- C18 stands on column B3.
- C19 stands on column B3.
- Door 1-1 opens onto the aisle between Row 2 and Row 4.
Note: Column B2 stands in the aisle between Row 4 and Row 6 and leaves 1,200 mm beside it. Check that against the hall's rules.
```

With files, `recheck(layout, "building-2.ifc")` finds the hall and does the same. It goes by the hall's id in
the model, so a renamed hall is still found, and by its name when the file was exported with new ids. If the
hall is gone, the error lists the halls there are.

[`overlay`](../reference/spaces/reissue.md) draws the changes over the layout in its new surroundings, as it
was in blue and as it is in red:

```pycon
>>> from ictdesign.spaces.reissue import overlay
>>> # Mark the changes on the plan
>>> d = overlay(floor_plan(again.layout, clearances=False, problems=False), again.changes)
```

<!-- output: d as building-changes.svg -->
![The hall in plan with six rows of cabinets. A new column, 2, stands on two cabinets of Row 2. Column B2, 3, moved 600 mm along the cold aisle, and door 1-1, 1, moved south to the end of the hot aisle](images/building-changes.svg)

What is checked, and what isn't:

| Checked | How |
|---|---|
| Cabinets, posts and reserved areas | Inside the walls, and not on a column, a door or anything else that stands on the floor |
| Trays, busways, pipes and supports | Clear of columns, ducts, beams and the ceiling, as in [the overhead section](overhead-section.md), and those [under a raised floor](plan-underfloor.md) clear of columns |
| Doors | One that opens onto a cabinet or an aisle and didn't before |
| Aisles beside a column | A note with the room left. The least an aisle may have is in the hall's rules, not in its layout, so [plan the hall again](plan-a-hall.md) to test it |

What was wrong before the change is left out, so that the list is only about the new model.

If the whole model was moved, `again.moved_mm` says how far, and `again.layout` went with it. That layout names
the newer file. Save it to go on from there, or plan the hall again if too much no longer fits.

The command checks every layout in the folder and writes them as they stand in the newer model. It ends with
an error code when one no longer fits:

```sh
ictutils hall-check options --building building-2.ifc -o options-2
```
