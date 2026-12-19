`spaces.floor` is split by concern: the model stays in `spaces.floor`, its checks move to
`spaces.floor_checks`, the analysis before placing racks (`capacity`, `pack`, `Candidate`) to
`spaces.floor_capacity`, and the drawing (`floor_plan`, `PLAN_STYLES`, `ROUTE_COLORS`) to
`spaces.floor_plan`. Every name still imports from `spaces.floor`. `Layout`'s fields from other
packages (`containment`, `zones`, `heights`, `outlets`, `devices` and the rest) now carry their
types (#130).
