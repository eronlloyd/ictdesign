`ictdesign.routing`, the first phase of the routing engine for pathways and cables (#534,
phase 1): `build(layout)` turns a layout's pathway components into a graph in whole millimeters
with stable ids (ports at fitting mouths, runs, the ways through each fitting with their turn
and inside radius, risers, and drops into racks); `shortest(graph, a, b)` finds the cheapest
route between two racks by a total order (violations, cost, length, mated pairs, penetrations,
hops, then node ids), never turning back inside a fitting, doubling back at a node or passing
through a rack, never
taking a turn tighter than the cable's bend radius (`cable=` or `bend_radius_mm=`, from
`data/bend_radius.toml`) nor a square one, with each drop swept off the run and across the tray (one way for each
direction a cable can come from) and bent over its waterfall, and stamps
it with a SHA-256 of the layout, the graph and the algorithm version; `plan` and `iso` draw the
graph and its routes. `routing.catalog` holds the approved geometric test fixtures built so far
(G1 to G7, G9, B1, X0 to X3).
