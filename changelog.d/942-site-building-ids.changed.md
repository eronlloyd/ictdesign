The CSV schedules of structures, duct routes, spans, backbone cables, tenant drops, risers, rooms
served and splices, and the labels of a dressed rack, start with an `Id` column: the part's id, the
same as on its drawings. Read the columns by name. `cabling.splices.schedule_csv` ends its lines with
`\n` like the others, no longer with `\r\n` (#942).
