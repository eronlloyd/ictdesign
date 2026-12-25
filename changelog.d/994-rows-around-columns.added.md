`planning.floor.rows`: rows of cabinets fitted around a room's columns, doors and walls. `Room.of`
takes the room from an IFC model or a column grid, `Spacing` holds the aisle, corridor and row sizes
(or reads them from a rule file), and `row_plans` finds the lines and rows that hold the most
cabinets, to the millimeter. `RowPlan.place` puts them on the layout. A how-to guide,
[Fit rows of cabinets around a room's columns](https://docs.ictdesign.dev/howto/rows-around-columns/),
goes with it (#994).
