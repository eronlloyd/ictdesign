Plan quantities in `spaces` carry `_mm` in their names: `PlacedRack.x_mm`, `.y_mm`, `.size_mm`
and `.box_mm`; `Grid.origin_mm`, `.pitch_mm` and `.pitch_y_mm`; `Candidate.y_mm`, `.x0_mm`,
`.x1_mm`, `.width_mm` and `.depth_mm`; the `Frame` from `rack_views.frame` (`width_mm`,
`depth_mm`, `height_mm`, `front_rail_mm`, `rear_rail_mm`, `base_mm`); `Layout.row(gap_mm=)`,
`capacity(step_mm=)` and `pack(step_mm=)`; and `hall.top_mm()` and `Containment.top_mm()`. The
old names still work, as keyword arguments and attributes, with a `DeprecationWarning`, and go
in 0.6. The units guide documents plan coordinates and NetBox-style `length_unit` as the two
exceptions (#129).
