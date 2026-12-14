Floor plans name their parts as IFC does (#354, step 16). `spaces.floor.floor_plan` gives
each rack, space, keepout and pathway run a `Meta` with its `spaces.keys` key as the id and
`ifc_guid` data: the GlobalId `ifc.ifc_model` writes for it (a run lists its segments, split
where it meets a fitting, or its J-hooks). The SVG carries them as `data-id` and
`data-ifc-guid`, `draw.store` keeps them and `draw.diff` groups changes by them. A rack with
no facility ID or name is keyed by its grid location, so it gets the GlobalId but no id, and
a move is still found as one.
