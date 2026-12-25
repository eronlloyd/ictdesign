`planning.trays.fiber_scaling()` gives a fabric generation's fiber scaling factor: its compute
fabric's cables, lit fibers and tray area per MW of IT load, so fiber and tray rise in
proportion to the IT load as power and cooling do, with `demand(mw)` and
`mw_per_tray(width_in, depth_in, pile_in=...)`. The tier count is a step: `tier_limit()` and
`max_mw` give the most a fabric's switches serve in its tiers, and `demand()` adds a tier past
it. `by_fabric()` adds the front-end Ethernet and out-of-band fabrics, `rack_cables` and
`tbps_per_mw_per_tier` the counts per rack and the bandwidth per MW. `Derating` (and
`Derating.left_in_place()`) sizes the tray around abandoned cable and slack coils, in
`tray_capacity()` too, which now takes a `fabric_cord`, refuses coils tighter than the cord's
bend radius and counts the coils' weight (#705).
