Outside plant pulls and structure entries (#670, phase 1): `pathways.underground.pull_run`
turns a duct route into one `pathways.pull.Run` from structure to structure (straights, a rise
or drop for each change of level along its profile, and bends round its sweep radius), and
`pull_cables` pulls cables through its ducts both ways with the tension, sidewall pressure and
bend radius checks of `pathways.pull`. `entries` says by which wall of a hand hole,
maintenance hole or pull box each route comes in, and `check` now finds a formation wider than
its wall, formations that add up to more than one wall, and ducts that come in above a
structure's cover or below its floor.
