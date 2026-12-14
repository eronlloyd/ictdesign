Cable routing through tray pathways, phase 2c (#464): bend radius. `route_cables` checks every
turn a cable takes at a fitting against the cable's least installed bend radius
(`routing.bend_radius`, from the new `data/bend_radius.toml` citing ANSI/TIA-568.2-D and
568.3-D, pending validation) and the fitting's inside radius (`components.fitting_radius`: the
product's optional `radius_in`, else 12 in for tray and a square junction for runway), with bend
radius kits given by fitting or pathway (`radius_kits`); a drop-out from an open overhead tray
with no waterfall is a `drop` warning. `RoutedCable.bends` and `drops` list where each cable
turns and drops. `pathways.detail` sweeps each bend's inside rail round at its radius and draws
radius kits.
