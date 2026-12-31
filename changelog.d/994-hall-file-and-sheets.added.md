A hall's file may extend another with `extends` and say only what differs, a mistake in it is named with its file and
line, and it has a JSON Schema for editors
([`planning.floor.hall_source`](https://www.ictdesign.dev/reference/planning/floor/hall_source/),
[`hall_schema`](https://www.ictdesign.dev/reference/planning/floor/hall_schema/)).
[`check_columns`](https://www.ictdesign.dev/reference/planning/floor/column_checks/) and `ictutils hall-check --columns`
say which cabinets, trays and aisles a column is in the way of, in a layout drawn by hand or read from a model. The hall's
drawing set gains a sheet for its areas and the way its rows run, a sheet for its longest walks
([`floor_sheets`](https://www.ictdesign.dev/reference/planning/floor/floor_sheets/)), and a PDF layer for the fill of each
tray tier (#994, #980).
