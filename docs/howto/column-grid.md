---
index: 103
group: "Spaces and data halls"
summary: "where a data hall's columns could stand when there is no structural model yet: a column grid fitted around the cabinets and corridors, the spans and column size as parameters to adjust, and first sizes for the columns and the members over them."
---

# Estimate where a data hall's columns stand

A hall is best planned around the room its architect and structural engineer have modeled:
[`ifc.site.site_from_ifc`](../reference/ifc/site.md) reads the columns from their IFC file. Early
on there is often no model, and the layout still has to leave room for columns. This recipe
estimates them with [`spaces.structural`](../reference/spaces/structural.md): it fits a column
grid around the cabinets and corridors, shows what each parameter does to the fit, and gives
first sizes for the columns and the roof members from the rules of thumb in
[`structural.toml`](../reference/data/structural.md).

Everything here is an estimate to start a conversation with the structural engineer, who
designs the building. Wind and seismic loads, foundations, connections and vibration are not
looked at. When the columns are fixed and the cabinets can move, use
[rows around a room's columns](rows-around-columns.md) instead.

## The layout the columns must fit

Two pods stand side by side. Each has eight lines of cabinets, a row of 20 on each side of a
main corridor, with 1.8 m aisles between the lines. The third and sixth lines hold the network
racks, six a row, and the rest of their positions are open. Cabinets are plain boxes, (x0, y0,
x1, y1) in mm from the hall's north-west corner, and so is the floor to keep clear:

```pycon
>>> W, D = 57000, 28200
>>> used = {2: 6, 5: 6}  # the network lines: 6 cabinets a row, the rest open
>>> # Eight lines of cabinets, in four blocks each
>>> cabinets = []
>>> for line in range(8):
...     y = 3000 + line * 3000
...     for start, step in ((13200, -600), (15600, 600), (40800, -600), (43200, 600)):
...         for k in range(used.get(line, 20)):
...             cabinets.append((start + k * step, y, start + k * step + 600, y + 1200))
>>> corridors = [
...     (13800, 0, 15600, D),
...     (27600, 0, 29400, D),
...     (41400, 0, 43200, D),
...     (0, 0, 1800, D),
...     (W - 1800, 0, W, D),
... ]
>>> aisles = [(0, 0, W, 3000), (0, D - 3000, W, D)]
>>> aisles += [(0, 4200 + k * 3000, W, 6000 + k * 3000) for k in range(7)]
>>> # Columns may stand in neither corridors nor aisles
>>> keep_clear = corridors + aisles
>>> len(cabinets)
528
```

With the aisles and corridors kept clear, a column can only stand in a line of cabinets, in a
position no cabinet uses.

## An even grid, and what it hits

The plainest estimate is a grid of equal spans. At 12 m or less each way it has eight interior
columns, and every one of them stands on a cabinet:

```pycon
>>> from ictdesign.spaces.structural import ColumnGrid, column_plan, hits
>>> # An even grid, with no span over 12 m
>>> even = ColumnGrid.even(W, D, max_span_x_mm=12000, max_span_y_mm=12000)
>>> even.spans_x_mm, even.spans_y_mm
((11400.0, 11400.0, 11400.0, 11400.0, 11400.0), (9400.0, 9400.0, 9400.0))
>>> # Columns in all, and cabinets they hit
>>> len(even.centers), len({cabinet for _, cabinet in hits(even, cabinets)})
(8, 8)
>>> d = column_plan(even, cabinets=cabinets, keep_clear=keep_clear, title="Even grid, 11.4 m by 9.4 m")
```

<!-- output: d as column-grid-even.svg -->
![The hall in plan: two pods of eight lines of cabinets, an even grid of two column lines one way and four the other, and a red cabinet under each of the eight columns](images/column-grid-even.svg)

## Fit the grid to the layout

[`fit_columns`](../reference/spaces/structural.md) moves the lines instead. Give it a range of
spans each way, and it chooses lines whose columns miss the cabinets and stay off the floor kept
clear. The walls carry the ends of the spans, and an end span may be as short as half the
shortest span unless `end_span_x_mm` or `end_span_y_mm` says otherwise:

```pycon
>>> from ictdesign.spaces.structural import fit_columns
>>> # Let the spans vary, and look for a grid that hits nothing
>>> fit = fit_columns(
...     W, D, cabinets=cabinets, keep_clear=keep_clear, span_x_mm=(9000, 15000), span_y_mm=(9000, 15000)
... )
>>> fit.ok
True
>>> fit.grid.spans_x_mm
(7200.0, 14200.0, 14200.0, 14200.0, 7200.0)
>>> fit.grid.spans_y_mm
(9300.0, 9600.0, 9300.0)
>>> fit.grid.names
('A1', 'A2', 'A3', 'A4', 'B1', 'B2', 'B3', 'B4')
>>> d = column_plan(fit, cabinets=cabinets, keep_clear=keep_clear, title="Fitted grid")
```

<!-- output: d as column-grid-fitted.svg -->
![The same hall with the fitted grid: the two column lines across run through the network lines, and all eight columns stand in open cabinet positions](images/column-grid-fitted.svg)

The columns now stand in the open positions of the network lines, 14.2 m apart along the rows.
A column on floor kept clear counts as a thousand cabinets, so a grid gives up cabinet positions
before it stands in a corridor. `fit.cabinets_hit` lists the cabinets lost and `fit.blocked` the
columns left on floor kept clear.

## Adjust the parameters

The fit is only as good as the freedom it is given. Shorter spans mean lighter steel, and here
they cost cabinets, because the open positions are too far apart for them:

```pycon
>>> # Tighter or looser spans, and what each finds
>>> for low, high in ((6000, 9000), (9000, 12000), (9000, 15000)):
...     f = fit_columns(
...         W,
...         D,
...         cabinets=cabinets,
...         keep_clear=keep_clear,
...         span_x_mm=(low, high),
...         span_y_mm=(9000, 15000),
...     )
...     print(
...         f"{low / 1000:g} to {high / 1000:g} m: {len(f.grid.centers)} columns, "
...         f"{len(f.cabinets_hit)} cabinets lost"
...     )
6 to 9 m: 12 columns, 4 cabinets lost
9 to 12 m: 8 columns, 2 cabinets lost
9 to 15 m: 8 columns, 0 cabinets lost
```

The other parameters work the same way:

- `equal_spans=True` holds the spans between lines equal each way, as most frames are built,
  and leaves only the end spans free.
- `column_mm` is the column's side with its finishes. A larger column needs a wider gap.
- `gap_mm` and `clear_gap_mm` keep a clear distance from cabinets and from floor kept clear.
- What counts as kept clear is yours to say. Leave the aisles out of `keep_clear` and columns
  may stand in them; add the paths of the trays and columns stay out from under them.

When no grid fits, change the layout instead: open a cabinet position, widen a corridor or move
the network racks, and fit again.

```pycon
>>> # Equal spans only
>>> same = fit_columns(W, D, cabinets=cabinets, keep_clear=keep_clear, equal_spans=True)
>>> same.grid.spans_x_mm, same.ok
((6000.0, 15000.0, 15000.0, 15000.0, 6000.0), True)
```

## First sizes for the structure

Longer spans put more on each column and need deeper members.
[`estimate`](../reference/spaces/structural.md) takes the loads of every level the columns carry
and sizes the busiest column. This hall has one story on a slab on grade, so its columns carry
the roof alone: 1.2 kN/m² assumed for the roof and its steel, 1.0 kN/m² assumed for the trays,
piping and busway hung from it, and the least roof live load of 0.96 kN/m² (20 lb/ft²). What hangs
has an input of its own, since it is the load the cabling design controls:

```pycon
>>> from ictdesign.spaces.structural import Level, estimate
>>> # A first size for the steel: what the roof weighs, in kN/m²
>>> roof = Level("Roof", dead_kn_m2=1.2, hung_kn_m2=1.0, roof_live_kn_m2=0.96)
>>> e = estimate(fit.grid, [roof], height_mm=7000, girders_along="y")
>>> # The area one column carries, and its load
>>> e.tributary_m2, e.combination, e.factored_kn_m2, e.load_kn
(134.19, '1.2D + 1.6Lr + 1.0L', 4.176, 560.4)
>>> # A column that carries it, and its size with fireproofing
>>> e.column.label, e.column.capacity_kn, e.finished_mm
('HSS 203 x 203 x 6.4 mm', 833.2, 303.2)
>>> e.girder_depth_mm, e.beam_depth_mm
(800.0, 600.0)
>>> e.notes
()
```

The busiest column carries half of each span around it. The load is factored by the strength
combination that gives the most, the lightest square hollow section that carries it at 7 m is
chosen, and 50 mm of cover on each face gives the finished size: 303 mm, well inside the 600 mm
the grid was fitted with. Joist girders along the 9.6 m lines would be about 800 mm deep and the
joists over the 14.2 m spans about 600 mm, which comes off the height left for the trays.

A hall on an upper floor is another matter. With a floor of 16.76 kN/m² (350 lb/ft²) of live
load over the columns, each one carries nearly nine times as much. Only the largest hollow
sections in the table carry that, and a concrete column finishes at the full 600 mm:

```pycon
>>> # Add a floor above, with a heavy live load
>>> floor = Level("Level 2", dead_kn_m2=5.0, live_kn_m2=16.76)
>>> upper = estimate(
...     fit.grid,
...     [roof, floor],
...     height_mm=7000,
...     column="concrete",
...     girder="plate-girder",
...     beam="composite-beam",
... )
>>> upper.combination, upper.load_kn
('1.2D + 1.6L + 0.5Lr', 4822.3)
>>> upper.column.label, upper.finished_mm
('500 mm square concrete', 600.0)
```

When the finished size comes out larger than the grid was fitted with, `notes` says so: fit
again with the larger `column_mm`.

The check looks at loads straight down alone, and a real column also bends and gets knocked. Give
`min_column_mm`, the least side of the column before its cover, to leave room for that. Snow goes on
the roof as `snow_kn_m2`, and the combination that gives the most is used, with the snow or with the
roof live load:

```pycon
>>> # A snowy site, and no column under 250 mm
>>> snowy = Level("Roof", dead_kn_m2=1.2, hung_kn_m2=1.0, roof_live_kn_m2=0.96, snow_kn_m2=2.5)
>>> e = estimate(fit.grid, [snowy], height_mm=7000, girders_along="y", min_column_mm=250)
>>> e.combination, e.load_kn
('1.2D + 1.0S + 1.0L', 689.7)
>>> e.column.label, e.finished_mm
('HSS 254 x 254 x 9.5 mm', 354.0)
```

Use the roof's snow load at the strength level, as ASCE 7-22 gives it. One worked out with an older
edition is lower, and needs that edition's factors.

## Start from a framing system

When nobody has said how the building is carried, start from a named system. Each row of `framing` in
[`structural.toml`](../reference/data/structural.md) has the members, the kind of column and the loads
to begin with:

```pycon
>>> from ictdesign.spaces.structural import framings
>>> # The same grid carried three ways, with 1.0 kN/m² hung
>>> for system in framings().values():
...     e = system.estimate(fit.grid, height_mm=7000, hung_kn_m2=1.0, girders_along="y")
...     print(f"{system.slug}: {e.load_kn:,.0f} kN, {e.column.label}")
joist-roof: 560 kN, HSS 203 x 203 x 6.4 mm
multistory-steel: 3,852 kN, HSS 356 x 356 x 12.7 mm
precast: 947 kN, 300 mm square concrete
```

Multistory steel has one more hall overhead, which is where its load comes from. Say how many floors
there are with `floors_above`, and what they carry with `live_kn_m2`.

## Hand the grid on

The fitted grid goes into a floor as keepouts, so
[`Layout.check`](../reference/spaces/floor.md) holds every rack off the columns, and into a hall
layout file as its `[columns]` table:

```pycon
>>> # The columns as obstacles for a layout, or as a table
>>> [k.name for k in fit.grid.keepouts()][:3]
['A1', 'A2', 'A3']
>>> fit.grid.columns_table(rows_along="x")
{'size_mm': 600.0, 'along_rows_mm': [7200.0, 21400.0, 35600.0, 49800.0], 'across_rows_mm': [9300.0, 18900.0]}
```

A hall layout file can also do the whole estimate for a room with no model:
[name the framing](room-shapes.md#size-the-columns) beside the longest span.

## Show the grid on a floor plan

Once columns stand on a floor, [`spaces.column_lines`](../reference/spaces/column_lines.md) finds the
grid they stand on, wherever they came from: this fit, a hall's file or an architect's model.
`add_column_lines` draws it over a floor plan, with each line's name in a bubble outside the walls:

```pycon
>>> from ictdesign.spaces.column_lines import add_column_lines, column_lines
>>> from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect
>>> # A floor with the fitted columns, and the lines found from them
>>> hall = Layout(Floor("Hall 1", rect(0, 0, W, D), fit.grid.keepouts()))
>>> lines = column_lines(hall.floor)
>>> [(line.name, line.at_mm, line.columns) for line in lines.ys]
[('A', 9300.0, ('A1', 'A2', 'A3', 'A4')), ('B', 18900.0, ('B1', 'B2', 'B3', 'B4'))]
>>> d = add_column_lines(floor_plan(hall, clearances=False), hall)
```

<!-- output: d as column-lines.svg -->
![The empty hall as a floor plan, with a dashed line through each line of columns: 1 to 4 in bubbles along the top, and A and B down the left side](images/column-lines.svg)

The lines take their names from the columns' own where those read as places on a grid, as here. Where
they don't, the lines are numbered from the west and lettered from the north, which may not match the
structural engineer's drawings. A column set a little off its line still counts as on it.

The grid is on a layer of its own, *Structural grid*, which a PDF viewer, Inkscape or a web page can
hide and show. Pass `visible=False` to start with it hidden.

## What the estimate leaves out

- Lateral design: wind and seismic loads, bracing and the frames that resist them.
- Foundations, connections, deflection, vibration and fire rating.
- Reduction of live load for area, and the column's own weight.
- Bending in the columns, and the rounded corners of a hollow section, which the manual's
  tables take a few percent of area for.
- Rooftop equipment, rain, ponding and snow that drifts: add them to the roof level's loads.

Every rule and factor has a row with its source in `structural.toml`. The member depths are from
Ruddy and Ioannides's *Rules of Thumb for Steel Design* (AISC) and the Steel Joist Institute's
*Properly Specifying Steel Joists*; the floor loads are as Linwood reports them in *Design
Parameters for Data Center Facilities* (STRUCTURE, January 2023); the load combinations, the
steel column and the concrete column follow ASCE 7, AISC 360 and ACI 318, to be confirmed against
the edition a project names.

## Learn more

- [Lay out a data hall](floor-plan.md): floors, keepouts and rows of racks.
- [Model a telecom room in IFC](ifc.md): start from the room model when there is one.
- [Route cables through a data hall's trays](tray-routing.md): the trays the columns must miss.
- [Plan a room whose columns are not known](room-shapes.md#estimate-the-columns): let the hall planner assume a grid.
