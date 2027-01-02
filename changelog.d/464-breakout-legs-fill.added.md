`route_cables(..., breakouts=...)` counts a breakout in the trays as it lies there: its trunk as far
as the fan-out, then each leg (`leg_od_mm` across) to its own rack. The fills, lanes, bend, drop-out
and support checks see the legs too, and `CablePlan.laid` lists them (#464).
