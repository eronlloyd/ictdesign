`av.seating` lays seat layouts out in an A/V room, facing its front wall: theater rows of
chairs and classroom rows of tables in blocks between aisles, a boardroom table, a U-shape open
to the front and cabaret rounds, each from design-practice dimensions in
`data/av_seating.toml` that a plan can override. Fixed seating gets the wheelchair spaces of
2010 ADA Standards Table 221.2.1.1, each with a companion seat, at the aisle ends of the rear
rows; `assistive_listening_required` gives Table 219.3's receivers. `check` reports too few
places for the room's design seats, more than its occupant load, rows closer than IBC 2021
allows for their length, rows too long, and missing wheelchair spaces or companion seats.
Every code value is pending validation (#411, step 2).
