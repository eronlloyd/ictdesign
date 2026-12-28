The hall planner lays out racking that stands on the floor:
[`planning.floor.racking`](https://www.ictdesign.dev/reference/planning/floor/racking/) puts posts
in gaps the rows keep for them (`Spacing.post_gap_mm`), beams over the aisles and corridors, and joists
under the trays and over containment doors, all clear of cabinets, aisles and the building's columns. It
sizes the steel for every tray's full rated load, never offers a choice that fails, and ranks the rest
by posts, steel and the load on a post. A `[racking]` table asks for it in `ictutils hall-plan`, and the
guide [Stand a whole hall's trays on racking](https://www.ictdesign.dev/howto/hall-racking/) shows it.
`Racking` also takes `joists` and beams left out (`broken`) (#1111).
