`pathways.trace_routes` puts routed cables back in their TRACE record: each connection's pathways,
length with slack and what its assembly has to spare (`trace_routes`), the patching schedule with
them (`route_schedule`, `route_schedule_csv`), a warning for each assembly too short for its way
(`check_lengths`), and every breakout's trunk and legs as schedule rows (`breakouts_from_trace`,
`breakout_schedule`). `rack_sheet(doc, racks, routes=...)` writes each route on its cable's badge or
flag and in the sheet's schedule (#464).
