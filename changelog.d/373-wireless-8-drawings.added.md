Wireless and DAS, step 8 (#373): drawings and docs. `schematic.rf.block_diagram()` draws a DAS tree
left to right from its levels: the composite power at every block's input, each coax run with its
loss, each antenna with its EIRP per channel, problems from `das.check()` numbered in red, and an
amplifier named in `optical` drawn as an RF over fiber link. `network.wireless.heatmap` draws a
coverage grid on its floor in bands from the threshold up (under it in the status color for a
problem, over it in steps of one blue), cells merged into strips, with walls, antennas, critical
areas and the legend in an open corner: `heat_map()` on its own, or `heat_layer()` passed to
`spaces.floor.floor_plan(coverage=...)`. A how-to guide, *Design a public safety DAS on one floor*,
and a post on coverage and the drawings.
