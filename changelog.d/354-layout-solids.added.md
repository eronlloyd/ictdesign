A layout as solids (#225; #354, step 11). `spaces.solids.solids(layout)` describes a
layout's 3D geometry once, as plain data with no dependency: each space, keepout and aisle
containment as an extrusion, each rack as a box turned to its facing, each straight pathway
run as a sweep, with the stable key, kind, name and attributes of what it stands for, in the
3D frame of `spaces.frame`. `planning.graphs.topologic_cells` is built on it, so its boxes
now sit in that frame: y runs north (it was mirrored, with plan y south) and z starts at the
floor's elevation.
