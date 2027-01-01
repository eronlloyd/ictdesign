A planned hall's coolant mains, tap boxes and air handlers.
[`planning.floor.mains`](https://www.ictdesign.dev/reference/planning/floor/mains/) joins each row's pipes to its pod's
cooling units, sized for the flow and clear of trays, busways, columns and hangers;
[`pathways.tap_boxes`](https://www.ictdesign.dev/reference/pathways/tap_boxes/) hangs one box on the busway for each
circuit, and names a busway with no room for one;
[`planning.floor.air_handlers`](https://www.ictdesign.dev/reference/planning/floor/air_handlers/) finds how many units of
the capacity you give take the heat that the coolant leaves, and stands them along the walls. All are on the plan, the
sheets, the engineers' hand-off and the IFC model, and in the loads, phases and quantities. Busways and pipes now keep
clear of the building's columns: they move aside in their row, or the layout is left out and counted. Joining cabinets to
what runs over them is faster
([guide](https://www.ictdesign.dev/howto/power-and-cool-a-planned-hall/)) (#994, #980).
