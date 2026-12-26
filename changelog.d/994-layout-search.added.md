`planning.floor.search`: the best layouts of a room under a rule file. It tries hundreds of rows, pods,
MDAs and trays, lays the cables, checks every limit and ranks what is left by the goals, leaving out
pods where a tray is too full. It gives the most pods any layout could hold, runs on several processors
with the same result, reports progress, can be stopped, and goes on from kept results (#994).
