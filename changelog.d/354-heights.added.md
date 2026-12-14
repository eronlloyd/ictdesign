Rack and space heights (#224; #354, step 10). `spaces.racks.rack_height(rack_type)` gives a
rack's outer height and where it comes from: `published` (its `outer_height_mm`) or
`derived` (its units of 44.45 mm plus a 100 mm allowance, `FRAME_ALLOWANCE_MM`). The rack
views, `spaces.hall` checks, `planning.graphs.topologic_cells` and the IFC export all take
it from there, and `topologic_cells` no longer assumes 2000 mm for a rack with no published
height (a 45U frame is now 2100.25 mm). `Layout.ceiling(space)` gives a space's clear
height, its own or the floor's: rack heights are checked against the space they stand in,
and Topologic cells and IFC spaces take their heights from it. `Layout.check` warns
(kind `derived-height`) once per rack type whose height a 3D export would derive.
