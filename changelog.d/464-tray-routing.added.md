Cable routing through tray pathways, phase 1 (#464): `pathways.routing` routes named cables
(`Cable`, one cable or a bundle) between racks through a layout's pathways, lists the segments,
fittings and waterfalls each passes by their `pathways.components` keys, and works out the fill
of every stretch of tray between drop-outs. Stretches over their limit are `fill` errors and
those over the initial-installation target (or a designer's `dense_pct`) are `dense-fill`
warnings; `CablePlan.schedule()` gives a cable schedule and `fill_plan` draws the floor plan
shaded by fill. A how-to guide, *Route cables through a data hall's trays*, walks through it.
