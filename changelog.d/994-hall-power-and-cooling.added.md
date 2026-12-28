`ictutils hall-plan` plans a hall's power and cooling. `[power]` gives each kind of cabinet its load: every
pod then keeps floor places for its cooling units, every row gets the busways it needs, and the notes say
how many pods that costs. `[[service]]` runs a coolant pipe, busway, DC busbar or power tray over the rows,
at the distance behind the cabinets' front and the height you give. `planning.floor.hall_services` checks
the coolant of each row against its pipes and takes a hose, whips and a bundle to every cabinet, and
`layout-1-power.svg` shows each pod's load and heat with what is still assumed. The structural loads, the
phases, the parts list and the building model have all of it. The guide
[Power and cool a planned hall](https://docs.ictdesign.dev/howto/power-and-cool-a-planned-hall/) goes with
it (#994, #1139, #980).
