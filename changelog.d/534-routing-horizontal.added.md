`ictdesign.routing.horizontal` routes horizontal cabling from telecommunications rooms to the
outlets of `cabling.horizontal`, phase 3h of the routing engine: ceiling zones with their
assumptions (`data/ceiling_assumptions.toml`: heights, clearance above the ceiling, access,
plenum, grid pitch and costs, each given by the zone or assumed and always reported), J-hook
runs given only by their ends and laid out on an orthogonal grid round keep-outs and light
fixtures, hooks hung at ends, turns and within the support spacing, cables sweeping round their least
bend radius at every turn (no square corners, drawn as sweeps), generated branch runs to
each outlet sized to their cables, the room with the shorter link where an outlet names
none, link lengths held to the permanent link limit, and hook capacity checks.
`routing.views.horizontal_plan` draws the result. Catalog fixtures H1 to H5, H7, H8, H11 and
H13.
