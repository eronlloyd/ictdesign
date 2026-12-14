New `spaces.sizing` sizes telecommunications spaces for the floor area they serve (the work
areas that name them as `served_by` or hold an outlet served from them, or the whole floor for
a lone room): `check` holds a TR to the least inside dimensions for its served area and the most
one TR may serve, an equipment or entrance room to its least area, a TE to the most it may serve,
and a TR or equipment room to the least clear height, from the new `data/room_sizing.toml`
(ANSI/TIA-569 as specifications reproduce it, needs validation). The sizing schedule comes as a
table and CSV, and `floor_plan(sizing=True)` outlines each room that fails with what it needs
(#571, step 11).
