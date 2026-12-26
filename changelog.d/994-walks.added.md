`planning.floor.walks`: how far people walk from the farthest place in a hall to the nearest door, around
racks and columns, with every door open or one blocked, and the racks no walk reaches. `add_walk` draws
a walk on a floor plan. `planning.floor.open_floor` finds the largest rectangle of floor nothing needs.
Rule files gain the measures `walk_m`, `open_floor_m2` and `areas`, and can judge a layout with no
cables in it (#994).
