`security.sheets` issues a door hardware package: `door_schedule` (one row per opening, with
size, hand, door type, frame, fire rating and set), `hardware_schedule` (each set's items in
DHI order under a heading naming its openings, with set notes and fire alarm release), both as
`draw.sheets.Table`s that draw, split across sheets and write CSV, and `door_plan`, a room's
walls and door swings with door and hardware set tags (#412).
