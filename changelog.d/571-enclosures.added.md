New `cabling.enclosures` places fiber splice closures, wall-mount telecommunications enclosures
(TEs) and zone distribution area (ZDA) enclosures on the floor plan, in the new
`Layout.enclosures`, from generic types in the new `data/enclosures.toml`. `check` counts a
splice closure's splices (from a `SplicePlan` or a number) against its trays and its cables
against its entries, and a TE's or ZDA's served jacks against its ports and a ZDA's against the
288 connections TIA-942 allows (needs validation); it also flags one outside a space of its kind
and one served from a space that may not serve it. The enclosure schedule comes as a table and
CSV, and `floor_plan` draws each enclosure with its use against its capacity (`enclosures=True`)
(#571, step 10).
