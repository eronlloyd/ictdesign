---
index: 118
group: "Spaces and data halls"
summary: "contain a floor plan's cold or hot aisles: the doors at each end, the blanking panels every open position needs, and checks against the corridors, room doors, trays, ceiling, sprinklers and columns."
---

# Close the cold or hot aisles

Containment keeps the cold air that cabinets draw in apart from the hot air they blow out. It also
takes room: its doors may swing into a corridor, its roof sits under the trays, and every open position
in a row needs a panel. [`spaces.containment`](../reference/spaces/containment.md) closes the aisles of
a floor plan and says what that takes. Nothing is closed unless you ask.

## Lay out some rows

Here are three rows of cabinets, two of which share a cold aisle. A column has taken one position in
Row 1, and Row 2 has one left open for later. Every size is an example:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> # A row of cabinets at the numbered places; a gap is a cabinet left out
>>> def row(n, y_mm, facing, places):
...     group = RackGroup(f"row-{n}", f"Row {n}")
...     return [PlacedRack(cabinet, 3000 + 600 * i, y_mm, facing, group) for i in places]
>>> column = Keepout("C1", rect(4850, 2350, 300, 300), "column")
>>> way_out = Keepout("Exit 1", rect(0, 3500, 100, 1000), "door")
>>> room = Layout(
...     Floor("Hall 1", rect(0, 0, 12_600, 10_400), [column, way_out], ceiling_mm=4000),
...     racks=row(1, 2000, "south", [0, 1, 2, 4, 5, 6, 7, 8, 9])
...     + row(2, 4900, "north", [0, 1, 2, 3, 4, 6, 7, 8, 9])
...     + row(3, 7800, "south", range(10)),
... )
```

## Close the cold aisles

`close_aisles` returns a copy with every cold aisle closed. `"hot"` closes the hot ones, and `rows` only
those between rows whose names match. The doors slide, or swing into the corridor with `swing=True`:

```pycon
>>> from ictdesign.spaces.containment import close_aisles, closures, open_rows
>>> from ictdesign.spaces.floor import floor_plan
>>> # Close the cold aisles, with doors that swing
>>> closed = close_aisles(room, "cold", swing=True)
>>> for c in closures(closed):
...     # Blank panels fill the gaps in each row
...     print(c.label, c.rows, [(b.row, b.width_mm) for b in c.blanks])
Cold aisle 1 ('Row 1', 'Row 2') [('Row 1', 600.0), ('Row 2', 600.0)]
>>> # Rows on a cold aisle that couldn't be closed
>>> open_rows(closed, "cold")
['Row 3']
>>> d = floor_plan(closed, clearances=False)
```

<!-- output: d as close-the-aisles.svg -->
![Three rows of cabinets in a room. The cold aisle between Row 1 and Row 2 is closed, with double doors swung open into the corridor at both ends, and a brown blanking panel by the column in Row 1 and at the open position in Row 2](images/close-the-aisles.svg)

Each panel closes one open position, on its own side of the aisle. Row 3 faces a wall, so it has no
aisle to close, and its cold side stays open to the room.

Where one row is longer than the other, the doors stand at the end of the shorter one, and
`Closure.outside` names the cabinets left past them.

## Check what it takes

`check_containment` measures the floor. Give it your own sizes for the corridor and for the way beside a
column inside an aisle:

```pycon
>>> from ictdesign.spaces.containment import check_containment
>>> # Check it with a wider corridor and more room beside columns
>>> for problem in check_containment(closed, corridor_mm=2100, beside_column_mm=1200):
...     print(problem.message)
Cold aisle 1 leaves 2085 mm at its west end with its door open; keep 2100 mm.
```

Doors that slide leave the corridor as it is. The check also keeps the floor in front of the room's doors
clear, 915 mm of it unless you give `door_way_mm`.

The heights are part of the layout's own check. A tray that crosses the aisle below the roof is a
problem, and so is a roof over the ceiling. A sprinkler or a light over the roof is a warning, since the
roof keeps its water or its light out of the aisle:

```pycon
>>> from dataclasses import replace
>>> # A sprinkler head right over the closed aisle
>>> head = Keepout("Head 4", rect(6000, 3900, 100, 100), "sprinkler", 3700, 3800)
>>> wet = replace(room, floor=replace(room.floor, keepouts=[*room.floor.keepouts, head]))
>>> for problem in close_aisles(wet, "cold", height_mm=4100).check():
...     if problem.kind == "height":
...         print(f"{problem.severity}: {problem.message}")
error: Cold aisle 1 is 4100 mm tall, over the 4000 mm clear height.
warning: Cold aisle 1 has a roof under Head 4: it keeps the water out of the aisle.
```

Whether an aisle may be closed under sprinklers, and which way its doors open, is for the fire
protection engineer and the authority having jurisdiction to decide.

## Count the doors on the way out

[A walk out of the hall](pods-and-trays.md#measure-the-walk-out-and-the-open-floor) says how many containment doors it goes through, and is as
long as it was:

```pycon
>>> from ictdesign.planning.floor.walks import walks
>>> # The way out, and the containment doors on it
>>> way = walks(closed).walk(6000, 4000)
>>> way.door, way.containment_doors
('Exit 1', 1)
>>> # Closing the aisle made the walk no longer
>>> way.length_m == walks(room).walk(6000, 4000).length_m
True
```

## Hang the roof and doors from racking

Where the containment can't hang from the building, [racking that stands on the floor](pod-racking.md)
carries its roof and doors on the same frame as the trays.

## Close them in a planned hall

[Plan a hall from one command](plan-a-hall.md) closes the aisles of every layout it finds when the
hall's file asks for it:

```toml
[containment]
aisle = "cold"      # or "hot"
height_mm = 2400    # the roof; the tallest cabinet's height when left out
swing = true        # doors that swing into the corridor; they slide if not
```

Doors narrower than their aisle take `door_mm`. [A crated cabinet or a lift](equipment-routes.md) has to
fit through them and under the roof.

The search is the same with and without it. The notes under the results count the aisles closed and the
panels they need, and name the first corridor, tray or column in the way.

An aisle whose roof would go over [an expansion joint of the building](building-expansion-joints.md) stays
open, and the notes name it.

In a hall that [mixes kinds of block](mixed-halls.md), an aisle between cabinets of different heights stays open
too, and the notes name both rows.
