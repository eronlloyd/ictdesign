`planning.floor.way_in`: equipment's way in, from the loading dock to a data hall. It finds the ways through
a building's rooms, corridors and lifts, moves each load along them, and checks every door, corridor, turn,
ramp, step, lift and floor it passes. The shortest way that passes is used. When none does, it names the way
that needs the fewest changes, and each change. `ifc.ways.way_floors` reads the building's floors, lifts,
ramps and stairs from an IFC file, and `planning.floor.way_sheet` draws the route on a plan of each floor,
with a table of every place. `ictutils hall-plan` does it for a hall whose file has a `[way_in]` part, for
each phase of a phased hall ([guide](https://www.ictdesign.dev/howto/way-in-from-the-dock/)) (#994, #980).
