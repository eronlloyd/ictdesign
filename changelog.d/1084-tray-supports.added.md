**Pathways:** wall arms and center hangers for cable tray. `Pathway(held_by="wall-arm")` holds a tray
from the wall it runs along, and `"center-hanger"` by one rod through its middle, in place of
trapezes. They are drawn in plans, side views and 3D, counted in the parts list and written to IFC.
`pathways.tray_supports.choose` picks the lightest that holds a load, `spacing_m` says how far apart
they may be, and `check` compares each one's load with its maker's rating. The hall planner takes
`held_by` in `[trays]`. The guide
[Hold trays from a wall or one rod](https://docs.ictdesign.dev/howto/tray-supports/) shows it.
