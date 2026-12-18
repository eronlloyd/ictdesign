`planning.trays.fiber_scaling()` gives a fabric generation's fiber scaling factor: its compute
fabric's cables, fibers and tray area per MW of IT load, so fiber and tray rise in proportion
to the IT load as power and cooling do, with `demand(mw)` and `mw_per_tray(width_in, depth_in)`.
`Derating` sizes the tray around abandoned cable and slack coils, in `tray_capacity()` too
(#705).
