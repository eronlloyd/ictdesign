Cable routing through tray pathways, phase 2d (#464): cable dams. At each drop-out,
`route_cables` finds the cables running on past it that the dropping cables leave across (in a
tray with lanes, those in the lanes between theirs and the drop's side) and warns with a
`cable-dam` problem where their bundle is deeper than `dam_pct` of the tray's depth (50% by
default, a design heuristic).
