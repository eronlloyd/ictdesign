Rear-door coolers and coolant loops in a planned hall. `rear_door` under `[power]` puts a cooler
behind each cabinet it names: every row keeps the floor it needs, so the search says how many pods
the doors cost, and each door takes the heat that the coolant leaves, up to `rear_door_kw`.
`[[service]]` takes `water-supply` and `water-return` for the building's water to the doors and
cooling units, and checks each pipe's size. `planning.floor.coolant_loops` gives the heat, flow
and smallest pipe of each pod's loops, which `ictutils hall-plan` draws as `layout-1-loops.svg`.
`Served.densities` gives each row's heat per meter, and `spaces.cooling.pipe_limit` what a pipe
carries at its fastest. The doors are in the loads, the phases, the building model and the
hand-off sheets, and every value left out is listed as assumed. The guide [Cool a planned hall
with rear doors](https://www.ictdesign.dev/howto/rear-doors-and-coolant-loops/) shows it (#937).
