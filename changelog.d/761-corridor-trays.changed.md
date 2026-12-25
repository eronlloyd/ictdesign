Hall templates now default to a 6 ft corridor with one 30 in backbone tray down its middle, a
separate 24 in tray over each half-row meeting it, and 6 ft aisles between the rows (row pitch
2,899 mm). `HallTemplate.corridor_trays = 2` puts a backbone along each edge of the corridor
instead, each half-row teeing into its side, with a tie near the spine row
(`corridor_bend_radius_mm` sets their sweep). `check` warns on a corridor or row aisle under
6 ft (`corridor-tray` and `row-aisle` conventions), and its fitting-clearance warning sizes the
corridor for whichever layout the template uses.
