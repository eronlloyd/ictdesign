`ictdesign.routing.assign` routes many cables at once in one greedy pass: largest cables
first, each routed once on the fill the cables before it left (no rip-up), each run's fill
checked with `pathways.tray` or `pathways.conduit` as cables land, a congestion cost that
spreads cables over parallel pathways, and for each cable that finds no route an
irreducible set of rules (`fill`, `stacking-depth`, `bend-radius` or a hard rule) that blocks
it. `routing.views.fills` draws runs by fill. Catalog fixtures F1 to F5 and a
`stacking-depth` row in `data/routing_rules.toml` (pending validation).
