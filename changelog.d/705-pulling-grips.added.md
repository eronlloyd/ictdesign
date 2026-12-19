`pathways.grips`: pulling grips on pre-terminated fiber trunks, from makers' published sizes in
`data/pulling_grips.toml` or a conservative estimate from the connectors a grip holds
(`grip_od_mm`), and the most fill a tray (`pulled_fill`) or sleeve (`sleeve_fill`) can take and
still let the grip pass. `planning.trays.tray_capacity(pulled=True)` holds a trunked MDA route to
that fill, with `grip_od_mm` from the assembly's data sheet and `headroom_mm` above the rail.
