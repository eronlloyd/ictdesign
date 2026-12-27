`planning.floor.doors`: what each door of a hall is for (`check-in`, `emergency` or `equipment`) and who may
use it. `check_doors` reports a hall with no check-in door or several, a door that opens onto an aisle or a
cabinet, one too far off the middle of its corridor, one in a wall that should have none, and a check-in door
too narrow for cabinets. `pod_walks` measures the walk from the check-in door to every pod, and a rule
file can limit it with `check_in_walk_m`. A hall's file says all this in `[doors]`; `ictutils hall-plan` and the
`hall_plan` tool report it, and plans show each door's use and access. `Keepout` has `uses` and `access`. A how-to
guide, [Say what each door of a hall is for](https://docs.ictdesign.dev/howto/hall-doors/), goes with it
(#980, #994).
