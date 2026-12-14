Pathways that change level: where a pathway ends over or under another of the same kind,
`pathways.components` adds a vertical outside bend, a riser and a vertical inside bend (or a
vertical tee where the riser lands part way along a run), swept round the pathway's radius.
Routes count them as turns for the bend radius check, plans draw their footprints and the
riser crossed, and IFC writes them as cable carrier fittings and a segment joined port to
port. Every fitting kind is a row of the new `data/tray_fittings.toml`, with its source
(`components.fitting_kinds`); `components.vertical_outline` gives a vertical bend's side view.
