`draw.sheets.Table` is the one table model for every schedule (door, hardware set, camera, room
and equipment schedules): a `Column` takes a `unit` (printed in its heading), a record `key` and
a number `format`; `Table.from_records` fills a table from dicts; a `Heading` row groups the rows
under it and is repeated, continued, when a table is split across sheets, never left alone at
the foot of one; and `Table.csv` writes the table as CSV (#419).
