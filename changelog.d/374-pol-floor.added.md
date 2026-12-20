`network.pon.pol` lays out a passive optical LAN on a floor plan: ONTs at the work areas or in
zone enclosures, splitters and the smallest fixed attenuators in the telecommunications room,
PoE from the ONTs, and each fiber and copper length estimated from the plan. `pol.switched`
lays out the switched LAN for the same outlets, and `pol.compare` sweeps the POL options
against it; `planning.sweep`'s `pareto`, `rank` and `table` now read any option with
settings, scores and problems. The product sizes in `data/pol.toml` are typical planning
values, marked as needing validation.
