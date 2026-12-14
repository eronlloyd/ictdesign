Cable routing through tray pathways, phase 2b (#464): `pathways.detail` draws a layout's
pathways as installed: ladder and runway as rails and rungs, wire basket as its mesh, solid,
ventilated, channel, wireway and conduit, fittings with their rails, trapeze supports with
hanger rods (stands under a raised floor) and waterfalls at drop-outs, each in its material's
color with a legend (`pathway_plan`, `add_pathways`). Pathway products gain an optional
`material` (`components.MATERIALS`, `material_of`), defaulting to the carrier's usual finish.
