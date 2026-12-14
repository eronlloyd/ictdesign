`av.sightlines` works sightlines over a seating rake: `Row`s in section (from a seating plan
and a display with `rows`, or by hand), `c_values` for how far each row's sightline to the
lowest image line clears the eyes in front, `rake` for the floor of each row that gives a
C-value (in buildable riser steps, never stepping down), and `check` for rows `blocked` by the
head in front and rows under the least C-value, for seats in line or staggered. The least
C-values are design-practice defaults in `data/av_seating.toml`, pending validation; the
section drawing comes with the drawing engine's section view (#411, step 4; #419).
