Expansion joints of the building in a planned hall. `ifc.building_joints` finds one that a building model
names, or that Revit has in its category Expansion Joints, and notes an element named as a gap, a gap in the
slab or two close lines of columns as a likely one to confirm; a `[[joint]]` in the hall's file gives one,
or says that a likely one isn't. `planning.floor.hall_joints` lists what goes over it and checks it. No row,
racking or closed aisle's roof goes over a joint, the most pods that fit is worked out with it, and each
tray over it gets an expansion splice, bonding jumpers and a support on each side in the parts list. A joint
that moves more than the splice takes is an error. The joint is on the plans, the overhead section, the
results and the structural engineer's sheet
([guide](https://www.ictdesign.dev/howto/building-expansion-joints/)) (#994, #980).
