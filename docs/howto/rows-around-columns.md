---
index: 105
group: "Spaces and data halls"
summary: "a room's columns and doors from its IFC file or a column grid, the aisles, corridors and row lengths to keep, and the lines and rows that hold the most cabinets around them, drawn as a floor plan."
---

# Fit rows of cabinets around a room's columns

A room's columns, doors and walls don't move, so the cabinets have to. This recipe gives
[`planning.floor.rows`](../reference/planning/floor/rows.md) a room and the sizes to keep, and it
finds the aisles, corridors and rows that hold the most cabinets.

## Start from the room

[`site_from_ifc`](../reference/ifc/site.md) reads a room's walls, columns and doors from the model
the architect and engineer keep, and can take
[one hall out of a whole building](one-hall.md). With no model yet, a
[column grid](column-grid.md) stands in for it. This room is 38 by 20 m, with columns every 12.5 by
10 m, a way in on the west wall and an emergency exit on the east:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> from ictdesign.spaces.structural import ColumnGrid
>>> # Columns, spread evenly
>>> grid = ColumnGrid.even(38000, 20000, max_span_x_mm=13000, max_span_y_mm=10000, column_mm=400)
>>> # Two doors
>>> doors = [
...     Keepout("Way in", rect(0, 800, 100, 1800), "door"),
...     Keepout("Exit", rect(37900, 17600, 100, 1200), "door"),
... ]
>>> # The empty hall
>>> hall = Layout(Floor("Hall 1", rect(0, 0, 38000, 20000), grid.keepouts() + doors))
```

`Room.of` takes what the search needs from it. The rows run along x here; `Room.of(hall, "y")`
turns them:

```pycon
>>> from ictdesign.planning.floor.rows import Room
>>> # Read the room from it
>>> room = Room.of(hall)
>>> room.length_mm, room.width_mm, len(room.columns), [d.name for d in room.doors]
(38000, 20000, 2, ['Way in', 'Exit'])
```

The rows run square to the axes. The room itself may have [corners missing or slanted
walls](room-shapes.md): a row then ends where the clear way along its wall begins.

## Give the sizes to keep

`Spacing` holds the least and the widest aisle and corridor, and the fewest and the most cabinets
in a row:

```pycon
>>> from ictdesign.planning.floor.rows import Spacing
>>> # Smallest and largest sizes it may use
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> # The rest has defaults
>>> sizes.beside_column_mm, sizes.wall_mm, sizes.door_swing_mm, sizes.cabinet_mm
(1200, 1200, 610, (600, 1070))
```

The rest have defaults: the way kept beside a column in an aisle and along the walls, the room a
cabinet's doors need to swing, and the cabinet's own size.

## Fit the rows

`row_plans` gives the best rows for each way the lines can stand, the most cabinets first:

```pycon
>>> from ictdesign.planning.floor.rows import row_plans
>>> # Try every way to lay out the rows
>>> plans = row_plans(room, sizes)
>>> # Lines, cabinets and what the columns cost
>>> for p in plans:
...     print(
...         len(p.lines),
...         "lines,",
...         [r.cabinets for r in p.rows],
...         "a line,",
...         p.cabinets,
...         "cabinets,",
...         p.lost,
...         "lost",
...     )
5 lines, [10, 17, 26] a line, 261 cabinets, 4 lost
4 lines, [10, 17, 26] a line, 212 cabinets, 0 lost
```

The fifth line costs four positions where the columns stand, and still holds 49 cabinets more than
four clear lines. With no doors a sixth line would fit, but it would stand in front of one.

`place` puts a rack in every position, to draw or to check like any other layout:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Pick a cabinet
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> # Put the first plan on the floor
>>> placed = plans[0].place(hall, cabinet)
>>> # An empty list: it all fits
>>> [p.message for p in placed.check() if p.kind in ("floor", "keepout", "overlap")]
[]
>>> # Draw it
>>> d = floor_plan(placed, clearances=False, problems=False)
```

<!-- output: d as rows-around-columns.svg -->
![The hall in plan: five lines of cabinets, each cut into three rows by two corridors, with two positions left open in the third line in front of each of the two columns, and both doors clear](images/rows-around-columns.svg)

The lines alternate, front to front and rear to rear. No column stands in the path of the tray over
a line, and no line stands in front of a door. Each doorway is a gap in the
wall with its name, or its number when the IFC model has one.

Under these sizes the search is exact. It places to the millimeter and leaves out nothing, so a
line it doesn't find doesn't fit. Next, [deal pods, MDAs and trays onto the rows](pods-and-trays.md).

When the building has a second hall like this one, [mirror the rows into it](mirror-a-hall.md).

## Check a layout you drew yourself

The search keeps clear of every column. A layout you drew by hand, or read from a building model, was never
searched. [`check_columns`](../reference/planning/floor/column_checks.md) finds each cabinet on a column, each tray, busway
or pipe that runs into one, and each aisle that is too narrow beside one:

```pycon
>>> from ictdesign.planning.floor.column_checks import check_columns
>>> from ictdesign.spaces.floor import Pathway
>>> # Two rows by hand, with a column in the first and one in the aisle
>>> columns = [
...     Keepout("C1", rect(3500, 2800, 400, 400), "column"),
...     Keepout("C2", rect(6500, 3800, 400, 400), "column"),
... ]
>>> mine = Layout(Floor("By hand", rect(0, 0, 9000, 8000), columns))
>>> for n in range(10):
...     _ = mine.place(
...         Rack(cabinet.rack_type, name=f"A{n + 1:02}"), 1500 + n * 600, 2000, facing="south"
...     )
...     _ = mine.place(
...         Rack(cabinet.rack_type, name=f"B{n + 1:02}"), 1500 + n * 600, 4900, facing="north"
...     )
>>> # A tray down the middle of the first row
>>> mine.pathways.append(Pathway("Tray A", ((1500, 2950), (7500, 2950)), 300))
>>> # What the columns are in the way of
>>> for hit in check_columns(mine):
...     print(hit)
A04 stands 270 mm into column C1.
Tray A runs 300 mm into column C1.
The aisle between the row of A01 and the row of B01 has 730 mm beside column C2: keep 1,200 mm.
>>> # Draw it
>>> d = floor_plan(mine, clearances=False, problems=False)
```

<!-- output: d as check-columns.svg -->
![Two rows of ten cabinets with an aisle between them: one column stands in the first row and under its tray, another in the middle of the aisle](images/check-columns.svg)

The least clear way beside a column is the search's own, 1,200 mm. `beside_column_mm` changes it, and `rules` takes it from
[a rule file](#keep-the-sizes-in-a-rule-file). `ictutils hall-check layout.json --columns` does the same for a saved layout, or for
a building model: its exit code is 1 when a column is in the way.

## Count something other than cabinets

A row may only be worth the whole units it holds. `worth` says what a row of so many cabinets
counts for, and `pairs` keeps an even number of rows, so that each has a main corridor at one end:

```pycon
>>> # Now in pairs of rows, counting only full tens
>>> units = row_plans(room, sizes, pairs=True, worth=lambda cabinets: cabinets // 10)
>>> # The cabinets in each row
>>> [r.cabinets for r in units[0].rows]
[10, 10, 10, 20]
```

That is five units a line, where the first plan's rows hold four. For pods, `PodRacks.worth` in
[the next recipe](pods-and-trays.md) counts their units and leaves room for their network racks.

## Keep the sizes in a rule file

The same sizes can be settings in a [rule file](layout-rules.md), each with its reason and who has to
agree before it changes. `Spacing.of` reads them, and names every one that is missing:

```pycon
>>> from ictdesign.planning.floor.rules import RuleError, loads
>>> # A rule file that leaves things out
>>> rules = loads("""
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Hall 1"
...
... [[setting]]
... id = "aisle-min"
... name = "Narrowest aisle"
... value = 1829
... unit = "mm"
... basis = "owner"
... tied_to = "ANSI/TIA-569-E, 900 mm in front of a rack: wider"
... why = "Two people pass with a cart"
... ask = "owner"
... """)
>>> # It names what is missing
>>> try:
...     Spacing.of(rules)
... except RuleError as e:
...     print(e)
aisle-max: missing; the search for rows needs it
corridor-max: missing; the search for rows needs it
corridor-min: missing; the search for rows needs it
row-max: missing; the search for rows needs it
row-min: missing; the search for rows needs it
```

`beside-column`, `wall`, `door-swing`, `column-gap` and `tray-gap` may be set too, and so may
`beside-area`, the floor kept clear between a cabinet and [a reserved area](reserve-floor-areas.md).
