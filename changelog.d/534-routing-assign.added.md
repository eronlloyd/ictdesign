`ictdesign.routing.assign` routes many cables at once: largest cables first, each run's
fill checked with `pathways.tray` or `pathways.conduit` as cables land, a congestion cost
that spreads cables over parallel pathways, and for each cable that finds no route the
smallest set of rules (`fill`, `stacking-depth`, `bend-radius` or a hard rule) that blocks
it. `routing.views.fills` draws runs by fill. Catalog fixtures F1 to F5 and a
`stacking-depth` row in `data/routing_rules.toml` (pending validation).
